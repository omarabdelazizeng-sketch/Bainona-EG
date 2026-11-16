# -*- coding: utf-8 -*-
"""Deterministic path planner, Windows filename sanitiser, and collision detector.

Resolves file paths from token templates per source row, enforces Windows path
and filename rules, checks path length budgets with companion headroom, detects
case-insensitive full-path collisions, and applies existing-file policies.

Pure-Python module for Sheet Studio P2a+. No Revit API or WPF dependencies.
"""
import copy
import os
import posixpath
import re
import unicodedata
import uuid

from bainona.name_tokens import (
    render_tokens,
    sanitize_filename,
    WINDOWS_FORBIDDEN,
    WINDOWS_RESERVED,
)

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


# Existing-file policy enum
POLICY_OVERWRITE = 'overwrite'
POLICY_SKIP = 'skip'
POLICY_SUFFIX = 'suffix'
VALID_POLICIES = (POLICY_OVERWRITE, POLICY_SKIP, POLICY_SUFFIX)

# Path budget defaults
DEFAULT_PATH_BUDGET = 240
# 0: the export adapter checks each DWG's real xref names (views on the
# sheet) and fails only that job; a blanket reserve here blocked whole runs.
DEFAULT_DWG_HEADROOM = 0

FORMAT_EXTENSIONS = {
    'pdf': '.pdf',
    'dwg': '.dwg',
    'dgn': '.dgn',
    'dwf': '.dwf',
    'image': '.png',
    'nwc': '.nwc',
    'ifc': '.ifc',
    'xlsx': '.xlsx',
    'schedules': '.xlsx',
}


def _text(val):
    return u'' if val is None else text_type(val)


def _clean_id(val):
    if val is None:
        raise ValueError('Member id cannot be None.')
    if isinstance(val, bool):
        raise ValueError('Member id cannot be a boolean.')
    return int(val)


def normalize_rel_path(path):
    """Normalize a relative path using forward slashes, stripping leading/trailing slashes."""
    p = _text(path).replace('\\', '/').strip()
    # Collapse multiple slashes
    parts = [part for part in p.split('/') if part and part != '.']
    return '/'.join(parts)


def validate_relative_folder(folder):
    """Validate a relative folder path against Windows and security rules.

    Returns (is_valid, normalized_folder, error_message).
    Rejects absolute paths, drive letters, '..', reserved names, and forbidden chars.
    """
    raw = _text(folder).strip()
    if not raw:
        return True, '', ''

    # Check drive letters (e.g. C: or D:)
    if re.match(r'^[a-zA-Z]:', raw):
        return False, raw, "Folder path cannot contain a drive letter: '{0}'.".format(raw)

    # Check leading slashes (absolute paths)
    if raw.startswith('/') or raw.startswith('\\'):
        return False, raw, "Folder path must be relative, not absolute: '{0}'.".format(raw)

    norm = raw.replace('\\', '/')
    segments = norm.split('/')
    cleaned_segments = []

    for seg in segments:
        seg = seg.strip()
        if not seg or seg == '.':
            continue
        if seg == '..':
            return False, raw, "Folder path cannot contain parent directory traversal ('..'): '{0}'.".format(raw)

        # Check Windows forbidden characters in directory names
        # Note: slash/backslash was already split
        forbidden_in_seg = [c for c in seg if c in WINDOWS_FORBIDDEN or unicodedata.category(c) == 'Cc']
        if forbidden_in_seg:
            return False, raw, (
                "Folder component '{0}' contains prohibited characters: {1}"
            ).format(seg, u', '.join(sorted(set(forbidden_in_seg))))

        # Trailing dots/spaces in Windows directory names are illegal
        if seg.endswith(' ') or seg.endswith('.'):
            return False, raw, "Folder component '{0}' cannot end with a dot or space.".format(seg)

        # Windows reserved device names cannot be directory names
        seg_stem = seg.split('.', 1)[0].upper()
        if seg_stem in WINDOWS_RESERVED:
            return False, raw, "Folder component '{0}' is a Windows reserved device name.".format(seg)

        cleaned_segments.append(seg)

    result = '/'.join(cleaned_segments)
    return True, result, ''


def sanitize_stem(value, replacement='_', fallback='unnamed'):
    """Sanitize a file name stem under Windows rules.

    Strips forbidden characters and control characters, strips trailing dots/spaces,
    prefixes reserved device names, and falls back to a safe default if empty.
    """
    raw = _text(value)
    if not raw.strip(' .'):
        return fallback

    clean = sanitize_filename(raw, replacement=replacement)
    if not clean or clean == replacement:
        if not clean.strip(' .'):
            clean = fallback
    # Check reserved name on entire stem
    stem_base = clean.split('.', 1)[0].upper()
    if stem_base in WINDOWS_RESERVED:
        clean = replacement + clean
    return clean


def format_extension(fmt, custom_extension=None, options=None):
    """Return standard lowercase file extension including dot for a format."""
    fmt_str = _text(fmt).lower()
    if isinstance(custom_extension, dict) and options is None:
        options = custom_extension
        custom_extension = None

    if custom_extension:
        ext = _text(custom_extension).strip()
        if ext and not ext.startswith('.'):
            ext = '.' + ext
        return ext.lower()

    if options and isinstance(options, dict):
        if fmt_str == 'image':
            img_type = str(options.get('file_type', options.get('image_type', options.get('format', '')))).strip().lower()
            if img_type in ('jpg', 'jpeg'):
                return '.jpg'
            elif img_type in ('tif', 'tiff'):
                return '.tif'
            elif img_type == 'png':
                return '.png'

    return FORMAT_EXTENSIONS.get(fmt_str, '.' + fmt_str)


class PlannedFile(object):
    """A single planned output file with full path, state, and validation status."""

    def __init__(self, file_id=None, source_id=0, fmt='pdf', folder='',
                 stem='', extension='.pdf', is_primary=True,
                 expected_companions='none', action='export'):
        self.file_id = _text(file_id) if file_id else uuid.uuid4().hex
        self.source_id = _clean_id(source_id)
        self.format = _text(fmt).lower()
        self.folder = normalize_rel_path(folder)
        self.stem = _text(stem)
        ext = _text(extension).lower()
        if ext and not ext.startswith('.'):
            ext = '.' + ext
        self.extension = ext
        self.is_primary = bool(is_primary)
        self.expected_companions = _text(expected_companions)
        self.action = _text(action)

        self.problems = []
        # Non-blocking notes (e.g. skipped because the file already exists).
        self.notes = []
        self.has_collision = False

    @property
    def filename(self):
        return self.stem + self.extension

    @property
    def full_path(self):
        if self.folder:
            return self.folder + '/' + self.filename
        return self.filename

    @property
    def norm_full_path(self):
        """Case-insensitive canonical key for full-path comparison."""
        return self.full_path.lower()

    def add_problem(self, message):
        msg = _text(message)
        if msg and msg not in self.problems:
            self.problems.append(msg)

    def to_dict(self):
        return {
            'file_id': self.file_id,
            'source_id': self.source_id,
            'format': self.format,
            'folder': self.folder,
            'stem': self.stem,
            'filename': self.filename,
            'extension': self.extension,
            'full_path': self.full_path,
            'is_primary': self.is_primary,
            'expected_companions': self.expected_companions,
            'action': self.action,
            'problems': list(self.problems),
            'notes': list(self.notes),
            'has_collision': self.has_collision,
        }


class ExportPlan(object):
    """Complete planned export run with file records, collision index, and validation."""

    def __init__(self, planned_files=None, collisions=None, problems=None):
        self.planned_files = list(planned_files or [])
        self.collisions = dict(collisions or {})
        self.problems = list(problems or [])

    @property
    def total_files(self):
        return len(self.planned_files)

    @property
    def is_valid(self):
        """True if there are zero full-path collisions and no blocking problems."""
        if self.collisions:
            return False
        return not any(pf.problems for pf in self.planned_files)

    @property
    def by_format(self):
        counts = {}
        for pf in self.planned_files:
            counts[pf.format] = counts.get(pf.format, 0) + 1
        return counts

    def get_file(self, file_id):
        for pf in self.planned_files:
            if pf.file_id == file_id:
                return pf
        return None

    def files_by_format(self, fmt):
        f = _text(fmt).lower()
        return [pf for pf in self.planned_files if pf.format == f]

    def summary(self):
        return {
            'total_files': self.total_files,
            'is_valid': self.is_valid,
            'collision_count': len(self.collisions),
            'problem_count': sum(len(pf.problems) for pf in self.planned_files) + len(self.problems),
            'by_format': self.by_format,
        }

    def to_dict(self):
        return {
            'summary': self.summary(),
            'is_valid': self.is_valid,
            'planned_files': [pf.to_dict() for pf in self.planned_files],
            'collisions': copy.deepcopy(self.collisions),
            'problems': list(self.problems),
        }


def _resolve_stem_for_row(template, row, row_index=0, fallback='unnamed'):
    """Render template tokens and sanitize the result for Windows."""
    try:
        raw_rendered = render_tokens(template, row, index=row_index)
        stem = sanitize_stem(raw_rendered, fallback=fallback)
        return stem, None
    except Exception as ex:
        err = "Token error rendering '{0}': {1}".format(template, _text(ex))
        stem = sanitize_stem(fallback, fallback=fallback)
        return stem, err


def plan_export_files(items, existing_policy=POLICY_OVERWRITE, existing_files=None,
                      max_path_length=DEFAULT_PATH_BUDGET, dwg_headroom=DEFAULT_DWG_HEADROOM,
                      root=''):
    """Build an ExportPlan for a sequence of export file specifications.

    Parameters
    ----------
    items : list of dict
        Each dict specifies:
        - 'row': source row dict (id, number, name, token_values, params)
        - 'format': export format ('pdf', 'dwg', etc.)
        - 'name_template': token template for primary filename stem
        - 'folder': relative target folder (or token template for folder)
        - 'extension': optional explicit extension
        - 'expected_companions': optional companion specification
        - 'is_primary': bool (default True)
    existing_policy : str
        'overwrite', 'skip', or 'suffix'
    existing_files : set or callable, optional
        Set of existing normalized full paths, or a callable `exists(full_path)`
    max_path_length : int
        Maximum permitted path length (default 240)
    dwg_headroom : int
        Extra characters reserved for DWG/DGN xref companion filenames (default 0)
    root : str
        Absolute issue root folder. Its length (plus one separator) counts
        toward max_path_length, because Windows limits the FULL path.
    """
    if existing_policy not in VALID_POLICIES:
        raise ValueError('Invalid existing_policy {0!r}. Must be one of {1}'.format(
            existing_policy, VALID_POLICIES))

    # Helper to check if a full path exists
    def _path_exists(rel_path):
        if existing_files is None:
            return False
        if callable(existing_files):
            return bool(existing_files(rel_path))
        norm = normalize_rel_path(rel_path).lower()
        return norm in existing_files

    planned = []
    plan_problems = []

    # First pass: build planned file objects and validate folders and tokens
    for idx, item in enumerate(items):
        row = item.get('row') or {}
        sid = _clean_id(row.get('id', idx))
        fmt = _text(item.get('format', 'pdf')).lower()
        name_tpl = item.get('name_template', '{Sheet Number}')
        raw_folder = item.get('folder', '')
        ext = format_extension(fmt, item.get('extension'), options=item.get('options'))
        is_primary = item.get('is_primary', True)
        comp_status = item.get('expected_companions',
                               'companions pending' if fmt in ('dwg', 'dgn') else 'none')

        # Validate folder
        ok_folder, clean_folder, folder_err = validate_relative_folder(raw_folder)

        # Resolve filename stem
        stem, token_err = _resolve_stem_for_row(name_tpl, row, row_index=idx,
                                                fallback='sheet_{0}'.format(sid))

        pf = PlannedFile(
            file_id=uuid.uuid4().hex,
            source_id=sid,
            fmt=fmt,
            folder=clean_folder,
            stem=stem,
            extension=ext,
            is_primary=is_primary,
            expected_companions=comp_status,
            action='export',
        )

        if folder_err:
            pf.add_problem(folder_err)
        if token_err:
            pf.add_problem(token_err)

        planned.append(pf)

    # Second pass: apply existing-file policy (overwrite / skip / suffix)
    # Track paths claimed by files in this batch so far
    claimed_paths = {}

    for pf in planned:
        cur_path = pf.full_path
        cur_norm = cur_path.lower()

        if _path_exists(cur_path):
            if existing_policy == POLICY_SKIP:
                pf.action = 'skip'
                pf.notes.append(u"File already exists on disk (skipped by policy): '{0}'.".format(cur_path))
            elif existing_policy == POLICY_SUFFIX:
                base_stem = pf.stem
                counter = 2
                while True:
                    candidate_stem = "{0} ({1})".format(base_stem, counter)
                    candidate_name = candidate_stem + pf.extension
                    candidate_full = (pf.folder + '/' + candidate_name) if pf.folder else candidate_name
                    cand_norm = candidate_full.lower()
                    if not _path_exists(candidate_full) and cand_norm not in claimed_paths:
                        pf.stem = candidate_stem
                        break
                    counter += 1

        claimed_paths[pf.norm_full_path] = pf.file_id

    # Third pass: case-insensitive FULL-PATH collision detection
    # Same name in different folders is completely fine.
    by_norm_path = {}
    for pf in planned:
        if pf.action == 'skip':
            continue
        key = pf.norm_full_path
        by_norm_path.setdefault(key, []).append(pf)

    collisions = {}
    for norm_path, matches in by_norm_path.items():
        if len(matches) > 1:
            colliding_ids = [m.file_id for m in matches]
            collisions[norm_path] = colliding_ids
            for m in matches:
                m.has_collision = True
                m.add_problem(
                    "Full path collision: '{0}' is targeted by multiple files in this export run."
                    .format(m.full_path)
                )

    # Fourth pass: path-length budget check on the absolute path
    root_text = _text(root).rstrip('/\\')
    root_len = len(root_text) + 1 if root_text else 0
    for pf in planned:
        path_len = root_len + len(pf.full_path)
        is_dwg_type = pf.format in ('dwg', 'dgn')
        headroom = dwg_headroom if is_dwg_type else 0
        budget = max_path_length - headroom

        if path_len > budget:
            headroom_msg = " (including {0} chars reserved for DWG companions)".format(headroom) if headroom else ""
            pf.add_problem(
                "Path length ({0} chars) exceeds budget of {1} chars{2}: '{3}'."
                .format(path_len, budget, headroom_msg, pf.full_path)
            )

    return ExportPlan(planned_files=planned, collisions=collisions, problems=plan_problems)
