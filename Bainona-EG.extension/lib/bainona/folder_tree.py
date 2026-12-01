# -*- coding: utf-8 -*-
"""Versioned folder tree profile schema, token resolver, and tolerant JSON store.

Handles versioned output folder trees, per-format defaults, per-source UniqueId overrides,
date/project/issue/sheet tokens with explicit empty-value rules, relative path validation,
empty folder creation lists, schema upgrades, and tolerant bad-JSON recovery.

Pure-Python module for Sheet Studio P2a+. No Revit API or WPF dependencies.
"""
import copy
import json
import os
import re
import sys
import unicodedata

from bainona.name_tokens import (
    TOKEN_PATTERN,
    WINDOWS_FORBIDDEN,
    WINDOWS_RESERVED,
    sanitize_filename,
)
from bainona.path_planner import validate_relative_folder, normalize_rel_path

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


FOLDER_TREE_SCHEMA_VERSION = 1

# Explicit empty-value rules for tokens in folder names
EMPTY_RULE_OMIT = 'omit_segment'
EMPTY_RULE_FALLBACK = 'fallback'
EMPTY_RULE_ERROR = 'error'
VALID_EMPTY_RULES = (EMPTY_RULE_OMIT, EMPTY_RULE_FALLBACK, EMPTY_RULE_ERROR)

DEFAULT_EMPTY_FALLBACK = 'Unassigned'

DEFAULT_TEMPLATES = [
    '{yyyy}-{MM}-{dd} {Purpose}',
    '{yyyy}-{MM}-{dd} {Purpose}/PDF',
    '{yyyy}-{MM}-{dd} {Purpose}/DWG',
    '{yyyy}-{MM}-{dd} {Purpose}/IFC',
    '{yyyy}-{MM}-{dd} {Purpose}/Excel',
]

DEFAULT_FORMAT_DEFAULTS = {
    'pdf': '{yyyy}-{MM}-{dd} {Purpose}/PDF',
    'dwg': '{yyyy}-{MM}-{dd} {Purpose}/DWG',
    'dgn': '{yyyy}-{MM}-{dd} {Purpose}/DWG',
    'dwf': '{yyyy}-{MM}-{dd} {Purpose}/DWG',
    'image': '{yyyy}-{MM}-{dd} {Purpose}/Images',
    'nwc': '{yyyy}-{MM}-{dd} {Purpose}/Navisworks',
    'ifc': '{yyyy}-{MM}-{dd} {Purpose}/IFC',
    'xlsx': '{yyyy}-{MM}-{dd} {Purpose}/Excel',
}


def _text(val):
    return u'' if val is None else text_type(val)


def sanitize_folder_segment(segment, replacement='_'):
    """Sanitize a single directory name segment under Windows rules."""
    seg = _text(segment).strip().rstrip(' .')
    if not seg:
        return ''
    clean = sanitize_filename(seg, replacement=replacement)
    # Check reserved name
    base = clean.split('.', 1)[0].upper()
    if base in WINDOWS_RESERVED:
        clean = replacement + clean
    return clean


class FolderTreeProfile(object):
    """Versioned profile configuration for output folder trees."""

    def __init__(self, name='Default', schema_version=FOLDER_TREE_SCHEMA_VERSION,
                 folder_templates=None, format_defaults=None, source_overrides=None,
                 empty_folders=None, empty_value_rule=EMPTY_RULE_OMIT,
                 empty_token_fallback=DEFAULT_EMPTY_FALLBACK):
        self.name = _text(name) or 'Default'
        self.schema_version = int(schema_version)
        self.folder_templates = list(folder_templates if folder_templates is not None else DEFAULT_TEMPLATES)
        self.format_defaults = dict(format_defaults if format_defaults is not None else DEFAULT_FORMAT_DEFAULTS)
        self.source_overrides = dict(source_overrides or {})
        self.empty_folders = list(empty_folders or [])

        rule = _text(empty_value_rule)
        if rule not in VALID_EMPTY_RULES:
            rule = EMPTY_RULE_OMIT
        self.empty_value_rule = rule
        self.empty_token_fallback = _text(empty_token_fallback) or DEFAULT_EMPTY_FALLBACK

    def to_dict(self):
        return {
            'schema_version': self.schema_version,
            'name': self.name,
            'folder_templates': list(self.folder_templates),
            'format_defaults': copy.deepcopy(self.format_defaults),
            'source_overrides': copy.deepcopy(self.source_overrides),
            'empty_folders': list(self.empty_folders),
            'empty_value_rule': self.empty_value_rule,
            'empty_token_fallback': self.empty_token_fallback,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            name=data.get('name', 'Default'),
            schema_version=data.get('schema_version', FOLDER_TREE_SCHEMA_VERSION),
            folder_templates=data.get('folder_templates'),
            format_defaults=data.get('format_defaults'),
            source_overrides=data.get('source_overrides'),
            empty_folders=data.get('empty_folders'),
            empty_value_rule=data.get('empty_value_rule', EMPTY_RULE_OMIT),
            empty_token_fallback=data.get('empty_token_fallback', DEFAULT_EMPTY_FALLBACK),
        )


def validate_profile(profile_or_dict):
    """Validate profile structure and return a list of human-readable problem sentences."""
    data = profile_or_dict.to_dict() if hasattr(profile_or_dict, 'to_dict') else dict(profile_or_dict)
    problems = []

    templates = data.get('folder_templates', [])
    if not isinstance(templates, list):
        problems.append("Profile 'folder_templates' must be a list of paths.")
    else:
        seen = set()
        for tpl in templates:
            try:
                norm = checked_folder(tpl)
                if norm.lower() in seen:
                    raise ValueError('Duplicate folder template.')
                seen.add(norm.lower())
            except ValueError as ex:
                problems.append("Folder template '{0}' is invalid: {1}".format(tpl, ex))

    defaults = data.get('format_defaults', {})
    if not isinstance(defaults, dict):
        problems.append("Profile 'format_defaults' must be a dictionary.")
    else:
        for fmt, tpl in defaults.items():
            try:
                checked_folder(tpl)
            except ValueError as ex:
                problems.append("Format default for '{0}' is invalid: {1}".format(fmt, ex))

    overrides = data.get('source_overrides', {})
    if not isinstance(overrides, dict):
        problems.append("Profile 'source_overrides' must be a dictionary.")
    else:
        for uid, tpl in overrides.items():
            try:
                checked_folder(tpl)
            except ValueError as ex:
                problems.append("Source override for '{0}' is invalid: {1}".format(uid, ex))

    empty_dirs = data.get('empty_folders', [])
    if not isinstance(empty_dirs, list):
        problems.append("Profile 'empty_folders' must be a list of paths.")
    else:
        for tpl in empty_dirs:
            try:
                checked_folder(tpl)
            except ValueError as ex:
                problems.append("Empty folder '{0}' is invalid: {1}".format(tpl, ex))

    rule = data.get('empty_value_rule')
    if rule not in VALID_EMPTY_RULES:
        problems.append("Profile 'empty_value_rule' must be one of {0}.".format(VALID_EMPTY_RULES))

    return problems


def resolve_folder_template(template, context_tokens=None, row=None,
                            empty_value_rule=EMPTY_RULE_OMIT,
                            empty_token_fallback=DEFAULT_EMPTY_FALLBACK):
    """Resolve a folder template with token values applying the empty-value rule.

    Segments are resolved individually.
    - EMPTY_RULE_OMIT: if a segment becomes empty due to empty tokens, it is omitted.
    - EMPTY_RULE_FALLBACK: empty token values are replaced with empty_token_fallback.
    - EMPTY_RULE_ERROR: raises ValueError if any token resolves to an empty value.
    """
    tpl = checked_folder(template)
    if not tpl:
        return ''

    # Combine context tokens with row tokens if provided
    combined_values = dict(context_tokens or {})
    if row:
        combined_values.update(row.get('token_values', {}))
        combined_values.update(row.get('params', {}))
        if 'number' in row:
            combined_values['Sheet Number'] = row['number']
            combined_values['Number'] = row['number']
        if 'name' in row:
            combined_values['Sheet Name'] = row['name']
            combined_values['Name'] = row['name']

    segments = tpl.split('/')
    resolved_segments = []

    for seg in segments:
        seg = seg.strip()
        if not seg:
            continue

        had_tokens = bool(TOKEN_PATTERN.search(seg))

        def replace_token(match):
            token_name = match.group(1).strip()
            val = combined_values.get(token_name)
            if isinstance(val, (list, tuple, dict)):
                raise ValueError('Ambiguous token {{{0}}}; use its labelled parameter identity.'.format(token_name))
            val_str = _text(val).strip() if val is not None else u''

            if not val_str:
                if empty_value_rule == EMPTY_RULE_ERROR:
                    raise ValueError("Token {{{0}}} resolved to an empty value in folder '{1}'."
                                     .format(token_name, template))
                elif empty_value_rule == EMPTY_RULE_FALLBACK:
                    return empty_token_fallback
                else:
                    # For OMIT rule, return empty string
                    return u''
            return val_str

        resolved_seg = TOKEN_PATTERN.sub(replace_token, seg).strip()

        # If rule was OMIT and segment became empty after having tokens: omit this segment
        if had_tokens and not resolved_seg and empty_value_rule == EMPTY_RULE_OMIT:
            continue

        clean_seg = sanitize_folder_segment(resolved_seg)
        if clean_seg:
            resolved_segments.append(clean_seg)

    result = '/'.join(resolved_segments)
    ok, norm, err = validate_relative_folder(result)
    if not ok:
        raise ValueError("Resolved folder '{0}' failed validation: {1}".format(result, err))
    return norm


def folder_assignment(profile, source_row, fmt, subfolder_per_format=True):
    """Return (template, rule); retain legacy UniqueId-only overrides on restore."""
    uid = _text(source_row.get('unique_id') or source_row.get('id') or '')
    fmt_key = _text(fmt).lower()
    key = uid + '|' + fmt_key
    if uid and key in profile.source_overrides:
        return profile.source_overrides[key], 'Override'
    if uid and uid in profile.source_overrides:
        return profile.source_overrides[uid], 'Override (legacy)'
    if subfolder_per_format and fmt_key in profile.format_defaults:
        return profile.format_defaults[fmt_key], 'Format default'
    return '', 'Root'


def resolve_folder_for_source(profile, source_row, fmt, context_tokens=None,
                              subfolder_per_format=True):
    """Resolve override > enabled format default > root, including empty overrides."""
    template, _ = folder_assignment(profile, source_row, fmt, subfolder_per_format)

    return resolve_folder_template(
        template,
        context_tokens=context_tokens,
        row=source_row,
        empty_value_rule=profile.empty_value_rule,
        empty_token_fallback=profile.empty_token_fallback,
    )


def checked_folder(value, template=True):
    """Validate BEFORE normalising, so absolute paths cannot become relative."""
    if not isinstance(value, string_types):
        raise ValueError('Folder names must be text.')
    if template and any('/' in m.group(1) or '\\' in m.group(1) for m in TOKEN_PATTERN.finditer(value)):
        raise ValueError('Use a parameter identity token for folder tokens containing a slash.')
    masked = TOKEN_PATTERN.sub('Token', value) if template else value
    if template and ('{' in masked or '}' in masked):
        raise ValueError('A folder token has an unmatched or empty brace.')
    # Identity tokens may contain a colon; that colon is syntax, not a path.
    ok, _, error = validate_relative_folder(masked)
    if not ok:
        raise ValueError(error)
    for segment in value.replace('\\', '/').split('/'):
        if segment and (segment != segment.rstrip(' .') or segment == '.'):
            raise ValueError('Folder names cannot end with a dot or space.')
    return normalize_rel_path(value)


def folder_paths(profile):
    """All configured templates and their parents, root excluded."""
    paths = set()
    for path in (profile.folder_templates + profile.empty_folders +
                 list(profile.format_defaults.values()) + list(profile.source_overrides.values())):
        parts = checked_folder(path).split('/')
        for i in range(1, len(parts) + 1):
            if parts[0]:
                paths.add('/'.join(parts[:i]))
    return sorted(paths, key=lambda path: path.lower())


def edit_folder(profile, path='', name=None, action='add'):
    """Return a detached tree with subtree references renamed/deleted atomically.

    Delete changes configuration only; affected defaults/overrides go to root.
    """
    result = FolderTreeProfile.from_dict(profile.to_dict())
    path = checked_folder(path)
    paths = folder_paths(result)
    if action in ('rename', 'delete') and (not path or path not in paths):
        raise ValueError('Select a folder below the issue root.')
    if action == 'delete':
        target = ''
    else:
        if not name or '/' in name or '\\' in name:
            raise ValueError('Enter one folder name; select its parent in the tree.')
        segment = checked_folder(name)
        if not segment:
            raise ValueError('Enter a folder name.')
        parent = path.rsplit('/', 1)[0] if action == 'rename' and '/' in path else '' if action == 'rename' else path
        target = (parent + '/' if parent else '') + segment
        if any(p.lower() == target.lower() and p != path for p in paths):
            raise ValueError('A folder with that name already exists.')
    if action == 'add':
        result.folder_templates.append(target)
        return result

    def replaced(value):
        if value == path or value.startswith(path + '/'):
            return target + value[len(path):] if target else ''
        return value

    # Materialise implicit parent nodes so renaming an ancestor preserves it.
    result.folder_templates = [replaced(p) for p in paths if replaced(p)]
    result.empty_folders = [replaced(p) for p in result.empty_folders if replaced(p)]
    result.format_defaults = dict((k, replaced(v)) for k, v in result.format_defaults.items())
    result.source_overrides = dict((k, replaced(v)) for k, v in result.source_overrides.items())
    return result


def creation_paths(root, relative_folders, relative_files=None):
    """Preflight every directory under root, including existing junction targets.

    No directories are created here. The caller must recheck immediately before mkdir.
    """
    if not root or not os.path.isabs(root):
        raise ValueError('Choose an absolute export folder.')
    base = os.path.normcase(os.path.realpath(root))
    prefix = base.rstrip(os.sep) + os.sep
    files = set(checked_folder(p, template=False).lower() for p in relative_files or [])
    result = []
    for relative in relative_folders:
        relative = checked_folder(relative, template=False)
        parts = relative.split('/') if relative else []
        if any('/'.join(parts[:i]).lower() in files for i in range(1, len(parts) + 1)):
            raise ValueError('An output file and folder share a path: ' + relative)
        full = os.path.realpath(os.path.join(root, relative.replace('/', os.sep)))
        if sys.platform == 'cli' and os.name == 'nt':
            # IronPython's Python 2 ntpath.realpath may only call abspath.
            # Refuse directory junctions below the chosen root on that runtime.
            from System.IO import File, FileAttributes
            cursor = os.path.abspath(root)
            for part in parts:
                cursor = os.path.join(cursor, part)
                if (os.path.exists(cursor) and
                        (File.GetAttributes(cursor) & FileAttributes.ReparsePoint) == FileAttributes.ReparsePoint):
                    raise ValueError('Folder traverses a directory junction: ' + relative)
        norm = os.path.normcase(full)
        if norm != base and not norm.startswith(prefix):
            raise ValueError('Folder escapes the issue root: ' + relative)
        if os.path.isfile(full):
            raise ValueError('A file already occupies the folder: ' + relative)
        result.append(full)
    return result


def make_folders(path, created=None):
    """Create the missing directories of an absolute path, one level at a time.

    Returns the list of directories THIS call really created, outermost first.
    A level that already exists, or that another process created in between,
    is not listed. Any other failure raises, but every level made so far is
    already in `created` (pass your own list to keep it across the raise).
    A drive root or a UNC share is never created.
    """
    if created is None:
        created = []
    path = os.path.normpath(path)
    missing = []
    cursor = path
    while not os.path.isdir(cursor):
        parent = os.path.dirname(cursor)
        if parent == cursor or not parent:
            break  # drive root / UNC share: never try to create it
        missing.append(cursor)
        cursor = parent
    for level in reversed(missing):
        try:
            os.mkdir(level)
        except OSError:
            if not os.path.isdir(level):
                raise
            continue
        created.append(level)
    return created


def remove_empty_folders(created):
    """Remove the given directories if empty, deepest first. Returns those removed.

    Uses os.rmdir only, so a folder holding anything is kept; touches nothing
    outside the list; missing paths and symlinks are skipped; OSError/IOError
    (not empty, locked) is ignored.
    """
    removed = []
    for path in sorted(set(os.path.normpath(p) for p in created or []), key=len, reverse=True):
        try:
            if os.path.islink(path) or not os.path.isdir(path):
                continue
            os.rmdir(path)
            removed.append(path)
        except (OSError, IOError):
            continue
    return removed


def get_folders_to_create(planned_folders):
    """Relative folders to create on disk: the planned ones plus their parents.

    Only folders that will receive a planned file are returned (sorted, unique,
    root excluded). Configured templates, format defaults, source overrides and
    the profile's empty_folders never create anything. An invalid folder raises
    ValueError.
    """
    result = set()
    for fld in planned_folders or []:
        norm = checked_folder(fld, template=False)
        if not norm:
            continue
        parts = norm.split('/')
        for i in range(1, len(parts) + 1):
            result.add('/'.join(parts[:i]))
    return sorted(result)


def restore_profile_json(data_or_str):
    """Tolerantly restore a FolderTreeProfile from JSON string or dict.

    Handles bad JSON, corrupt data, older schema versions, and missing fields.
    Never raises an unhandled exception.
    """
    if isinstance(data_or_str, string_types):
        try:
            parsed = json.loads(data_or_str)
        except Exception:
            # Corrupted JSON: return clean default profile
            return FolderTreeProfile()
    elif isinstance(data_or_str, dict):
        parsed = dict(data_or_str)
    else:
        return FolderTreeProfile()

    if not isinstance(parsed, dict):
        return FolderTreeProfile()

    # Version upgrade path
    ver = parsed.get('schema_version', 0)
    if not isinstance(ver, integer_types) or isinstance(ver, bool):
        ver = 0
    if ver < FOLDER_TREE_SCHEMA_VERSION:
        # Migrate older fields if any
        if 'templates' in parsed and 'folder_templates' not in parsed:
            parsed['folder_templates'] = parsed.pop('templates')
        if 'defaults' in parsed and 'format_defaults' not in parsed:
            parsed['format_defaults'] = parsed.pop('defaults')
        parsed['schema_version'] = FOLDER_TREE_SCHEMA_VERSION

    # Tolerantly fill missing or corrupted fields
    name = _text(parsed.get('name')) or 'Default'
    templates = parsed.get('folder_templates')
    if not isinstance(templates, list):
        templates = DEFAULT_TEMPLATES

    fmt_defaults = parsed.get('format_defaults')
    if not isinstance(fmt_defaults, dict):
        fmt_defaults = DEFAULT_FORMAT_DEFAULTS

    overrides = parsed.get('source_overrides')
    if not isinstance(overrides, dict):
        overrides = {}

    empty_dirs = parsed.get('empty_folders')
    if not isinstance(empty_dirs, list):
        empty_dirs = []

    rule = parsed.get('empty_value_rule')
    if rule not in VALID_EMPTY_RULES:
        rule = EMPTY_RULE_OMIT

    fallback = _text(parsed.get('empty_token_fallback')) or DEFAULT_EMPTY_FALLBACK

    def safe_path(value):
        try:
            return checked_folder(value)
        except ValueError:
            return None

    def safe_list(values):
        clean, seen = [], set()
        for value in values:
            norm = safe_path(value)
            if norm is not None and norm.lower() not in seen:
                clean.append(norm)
                seen.add(norm.lower())
        return clean

    templates = safe_list(templates)
    empty_dirs = safe_list(empty_dirs)
    fmt_defaults = dict((_text(k).lower(), safe_path(v)) for k, v in fmt_defaults.items()
                        if safe_path(v) is not None)
    overrides = dict((_text(k), safe_path(v)) for k, v in overrides.items()
                     if safe_path(v) is not None)

    return FolderTreeProfile(
        name=name,
        schema_version=FOLDER_TREE_SCHEMA_VERSION,
        folder_templates=templates,
        format_defaults=fmt_defaults,
        source_overrides=overrides,
        empty_folders=empty_dirs,
        empty_value_rule=rule,
        empty_token_fallback=fallback,
    )


def save_profile(profile, path):
    """Serialize profile to JSON file with UTF-8 encoding."""
    path = os.path.abspath(path)
    parent = os.path.dirname(path)
    if not os.path.exists(parent):
        os.makedirs(parent)

    payload = json.dumps(profile.to_dict(), indent=2, ensure_ascii=False)
    payload_bytes = payload.encode('utf-8') if isinstance(payload, text_type) else payload
    with open(path, 'wb') as fp:
        fp.write(payload_bytes)


def load_profile(path):
    """Load profile from path using tolerant JSON restore."""
    if not os.path.exists(path):
        return FolderTreeProfile()
    try:
        with open(path, 'rb') as fp:
            raw = fp.read().decode('utf-8')
        return restore_profile_json(raw)
    except Exception:
        return FolderTreeProfile()
