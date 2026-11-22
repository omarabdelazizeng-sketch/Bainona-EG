# -*- coding: utf-8 -*-
"""Pure helpers for Family Reloader batch family thumbnail generation (FT-1).

Compatible with IronPython 2.7 (Revit runtime) and CPython 3 (offline tests).
No Revit API imports here; all logic is deterministic and testable offline.
"""

from __future__ import print_function

import datetime
import io
import json
import os
import re
import shutil
import sys

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)


# -----------------------------------------------------------------------------
# CONSTANTS & POLICIES
# -----------------------------------------------------------------------------

MODE_COPY = 'copy'
MODE_OVERWRITE = 'overwrite'
VALID_MODES = (MODE_COPY, MODE_OVERWRITE)

DEFAULT_PREFERRED_VIEW = 'Thumbnail'
DEFAULT_FALLBACK_VIEW = '{3D}'

STYLE_SHADED = 'Shaded'
STYLE_REALISTIC = 'Realistic'
STYLE_HIDDEN_LINE = 'Hidden line'
STYLE_CONSISTENT_COLORS = 'Consistent colours'
VALID_STYLES = (STYLE_SHADED, STYLE_REALISTIC, STYLE_HIDDEN_LINE, STYLE_CONSISTENT_COLORS)

DETAIL_FINE = 'Fine'
DETAIL_MEDIUM = 'Medium'
DETAIL_COARSE = 'Coarse'
VALID_DETAIL_LEVELS = (DETAIL_FINE, DETAIL_MEDIUM, DETAIL_COARSE)

_BACKUP_PATTERN = re.compile(r'\.\d{4}\.rfa$', re.IGNORECASE)

DEFAULT_SETTINGS = {
    'version': 1,
    'source_folder': '',
    'include_subfolders': True,
    'mode': MODE_COPY,
    'output_folder': '',
    'preferred_view_name': DEFAULT_PREFERRED_VIEW,
    'visual_style': STYLE_SHADED,
    'detail_level': DETAIL_FINE,
    'fit_view': True,
    'hide_annotations_and_ref_planes': True,
}


def _text(val):
    if val is None:
        return u''
    if isinstance(val, text_type):
        return val
    try:
        return text_type(val)
    except Exception:
        try:
            return text_type(str(val), 'utf-8')
        except Exception:
            return text_type(str(val))


def is_revit_backup_file(filename):
    """Return True if filename matches Revit's backup convention: Family.0001.rfa."""
    return bool(_BACKUP_PATTERN.search(_text(filename)))


def format_file_size(size_bytes):
    """Format bytes into readable size string: B, KB, or MB."""
    if size_bytes is None:
        return u'0 B'
    try:
        sb = float(size_bytes)
    except (TypeError, ValueError):
        return u'0 B'

    if sb < 1024.0:
        return u'{0:.0f} B'.format(sb)
    if sb < 1024.0 * 1024.0:
        return u'{0:.1f} KB'.format(sb / 1024.0)
    return u'{0:.1f} MB'.format(sb / (1024.0 * 1024.0))


# -----------------------------------------------------------------------------
# SETTINGS PERSISTENCE
# -----------------------------------------------------------------------------

def get_default_settings_file():
    appdata = os.environ.get('APPDATA', '')
    return os.path.join(appdata, 'Bainona', 'family_thumbnail.json')


def load_settings(settings_file=None):
    """Load settings from JSON; return defaults on any read/parse error."""
    path = settings_file or get_default_settings_file()
    result = dict(DEFAULT_SETTINGS)

    if not os.path.isfile(path):
        return result

    try:
        with io.open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, dict):
            for k, v in data.items():
                if k in DEFAULT_SETTINGS:
                    result[k] = v
    except Exception:
        return dict(DEFAULT_SETTINGS)

    return result


def save_settings(settings, settings_file=None):
    """Atomically save settings dict to JSON file."""
    path = settings_file or get_default_settings_file()
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        try:
            os.makedirs(folder)
        except Exception:
            pass

    to_write = dict(DEFAULT_SETTINGS)
    if isinstance(settings, dict):
        to_write.update(settings)

    tmp_path = path + '.tmp'
    try:
        content = json.dumps(to_write, indent=2, ensure_ascii=False)
        with io.open(tmp_path, 'w', encoding='utf-8') as f:
            f.write(_text(content))

        if hasattr(os, 'replace'):
            os.replace(tmp_path, path)
        else:
            if os.path.exists(path):
                os.remove(path)
            os.rename(tmp_path, path)
        return True
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        return False


# -----------------------------------------------------------------------------
# BACKUP & PATH HELPERS
# -----------------------------------------------------------------------------

def make_backup_folder_name(timestamp=None):
    """Format backup directory name: _thumbnail_backup_<yyyymmdd-HHMMSS>."""
    if not timestamp:
        timestamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    return u'_thumbnail_backup_{0}'.format(_text(timestamp))


def compute_relative_path(path, base_folder=None):
    """Compute relative sub-path of file within base_folder, or basename if not under base."""
    p_norm = os.path.abspath(path)
    if base_folder:
        b_norm = os.path.abspath(base_folder)
        try:
            rel = os.path.relpath(p_norm, b_norm)
            if not rel.startswith('..') and rel != '.':
                return rel
        except Exception:
            pass
    return os.path.basename(p_norm)


def plan_thumbnail_jobs(rfa_paths,
                        output_folder=None,
                        mode=MODE_COPY,
                        source_folder=None,
                        run_timestamp=None,
                        is_writable_fn=None,
                        file_exists_fn=None):
    """Plan thumbnail processing jobs for a list of .rfa file paths.

    Rules:
    - Skip Revit backups (*.0001.rfa) with reason 'Revit backup file'.
    - In overwrite mode:
      - Skip read-only files with reason 'Read-only file'.
      - Backup path = <source_folder>/_thumbnail_backup_<yyyymmdd-HHMMSS>/<relative path>
        (one backup folder per run). If source_folder is not given, <file dir> is used.
      - Target path = original path.
    - In copy mode:
      - Target path = <output folder>/<same relative sub-folders>/<name>.rfa.
      - Backup path = None (originals are never modified).
    """
    if is_writable_fn is None:
        is_writable_fn = lambda p: os.access(p, os.W_OK)
    if file_exists_fn is None:
        file_exists_fn = os.path.exists

    backup_folder_name = make_backup_folder_name(run_timestamp)
    norm_base = os.path.abspath(source_folder) if source_folder else None
    norm_out = os.path.abspath(output_folder) if output_folder else None

    jobs = []
    for raw_p in rfa_paths:
        src = os.path.abspath(raw_p)
        fname = os.path.basename(src)
        rel_path = compute_relative_path(src, norm_base)

        # 1. Skip Revit backups
        if is_revit_backup_file(fname):
            jobs.append({
                'source_path': src,
                'target_path': None,
                'backup_path': None,
                'rel_path': rel_path,
                'status': 'skip',
                'skip_reason': 'Revit backup file',
            })
            continue

        # 2. Overwrite mode
        if mode == MODE_OVERWRITE:
            # Determine backup folder root: source_folder if provided, else file's directory
            backup_root = norm_base if norm_base else os.path.dirname(src)
            backup_p = os.path.join(backup_root, backup_folder_name, rel_path)

            # Check if source file is read-only
            if not is_writable_fn(src):
                jobs.append({
                    'source_path': src,
                    'target_path': src,
                    'backup_path': backup_p,
                    'rel_path': rel_path,
                    'status': 'skip',
                    'skip_reason': 'Read-only file',
                })
                continue

            jobs.append({
                'source_path': src,
                'target_path': src,
                'backup_path': backup_p,
                'rel_path': rel_path,
                'status': 'ready',
                'skip_reason': '',
            })
            continue

        # 3. Copy mode (default)
        target_p = os.path.join(norm_out, rel_path) if norm_out else None
        jobs.append({
            'source_path': src,
            'target_path': target_p,
            'backup_path': None,
            'rel_path': rel_path,
            'status': 'ready',
            'skip_reason': '',
        })

    return jobs


# -----------------------------------------------------------------------------
# VIEW CHOICE RULE
# -----------------------------------------------------------------------------

def _view_prop(view, attr_name, default=None):
    """Retrieve attribute or dict key from view object."""
    if isinstance(view, dict):
        return view.get(attr_name, default)
    return getattr(view, attr_name, default)


def _is_3d_view(view):
    """Check if view is a non-template 3D view."""
    is_template = _view_prop(view, 'IsTemplate', False)
    if is_template:
        return False

    is_3d = _view_prop(view, 'Is3D', None)
    if is_3d is not None:
        return bool(is_3d)

    vtype = _view_prop(view, 'ViewType', None)
    if vtype is not None:
        vt_str = _text(vtype)
        if vt_str == 'ThreeD' or vt_str.endswith('.ThreeD'):
            return True

    cls_name = getattr(view.__class__, '__name__', '')
    if 'View3D' in cls_name:
        return True

    return False


def choose_thumbnail_view(views, preferred_name=DEFAULT_PREFERRED_VIEW):
    """Determine which 3D view to use for the thumbnail preview.

    Rule:
    1. Named 3D view if present matching preferred_name (case-insensitive).
    2. Fallback to default 3D view '{3D}' (case-insensitive).
    3. Fallback: create a temporary isometric 3D view.

    Returns:
        tuple (choice_kind, view):
            - ('named', view)
            - ('default_3d', view)
            - ('create_temp', None)
    """
    pref_target = _text(preferred_name).strip().lower() if preferred_name else u''
    fallback_target = DEFAULT_FALLBACK_VIEW.lower()

    threed_views = []
    for v in (views or []):
        if _is_3d_view(v):
            threed_views.append(v)

    # 1. Match preferred name (non-empty)
    if pref_target:
        for v in threed_views:
            vname = _text(_view_prop(v, 'Name', '')).strip().lower()
            if vname == pref_target:
                return ('named', v)

    # 2. Match {3D}
    for v in threed_views:
        vname = _text(_view_prop(v, 'Name', '')).strip().lower()
        if vname == fallback_target:
            return ('default_3d', v)

    # 3. Create temporary 3D view
    return ('create_temp', None)


# -----------------------------------------------------------------------------
# BACKUP & CLEANUP OPERATIONS
# -----------------------------------------------------------------------------

def backup_original_file(source_path, backup_path):
    """Copy source file to backup path and verify byte size.

    Returns:
        (ok, error_msg_or_none)
    """
    try:
        bdir = os.path.dirname(backup_path)
        if bdir and not os.path.isdir(bdir):
            os.makedirs(bdir)

        shutil.copy2(source_path, backup_path)

        src_size = os.path.getsize(source_path)
        bak_size = os.path.getsize(backup_path)
        if src_size != bak_size:
            return (False, u"Backup size mismatch: source={0} B, backup={1} B".format(src_size, bak_size))

        return (True, None)
    except Exception as ex:
        return (False, _text(ex))


def list_revit_backups(target_path):
    """Names of <name>.<4 digits>.rfa files next to target_path (call BEFORE SaveAs)."""
    if not target_path:
        return set()
    parent = os.path.dirname(os.path.abspath(target_path))
    if not os.path.isdir(parent):
        return set()
    stem = os.path.splitext(os.path.basename(target_path))[0]
    pattern = re.compile(r'^' + re.escape(stem) + r'\.\d{4}\.rfa$', re.IGNORECASE)
    return set(f for f in os.listdir(parent) if pattern.match(f))


def cleanup_revit_backups(target_path, min_mtime=None, before=None):
    """Delete Revit's .0001.rfa backup files next to target_path created during run.

    Only removes files matching <name>.<4 digits>.rfa. Pass ``before`` (the
    list_revit_backups() snapshot taken before SaveAs) to remove exactly the
    new ones: Revit's backup is the OLD file renamed, so it keeps the old
    modified time and the min_mtime test alone misses it.
    """
    if not target_path:
        return []

    parent = os.path.dirname(os.path.abspath(target_path))
    if not os.path.isdir(parent):
        return []

    stem = os.path.splitext(os.path.basename(target_path))[0]
    pattern = re.compile(r'^' + re.escape(stem) + r'\.\d{4}\.rfa$', re.IGNORECASE)

    removed = []
    try:
        for fname in os.listdir(parent):
            if pattern.match(fname):
                fpath = os.path.join(parent, fname)
                if before is not None:
                    if fname not in before:
                        try:
                            os.remove(fpath)
                            removed.append(fpath)
                        except Exception:
                            pass
                    continue
                try:
                    mtime = os.path.getmtime(fpath)
                    # File must be modified on or after run timestamp (with 1s leeway)
                    if min_mtime is None or mtime >= (min_mtime - 1.0):
                        os.remove(fpath)
                        removed.append(fpath)
                except Exception:
                    pass
    except Exception:
        pass

    return removed


# -----------------------------------------------------------------------------
# FOLDER SCANNER & FILTER FOR UI
# -----------------------------------------------------------------------------

def scan_thumbnail_folder(folder_path, include_subfolders=True):
    """Scan folder_path for all .rfa files (excluding backups).

    Returns list of dicts:
        family_name (str)
        path (str)
        rel_path (str)
        size (int)
        size_str (str)
        modified (float)
        modified_str (str)
        is_writable (bool)
        status_str (str)
    """
    if not folder_path or not os.path.isdir(folder_path):
        return []

    norm_folder = os.path.abspath(folder_path)
    results = []

    if include_subfolders:
        walker = os.walk(norm_folder)
    else:
        try:
            entries = os.listdir(norm_folder)
            files = [e for e in entries if os.path.isfile(os.path.join(norm_folder, e))]
            walker = [(norm_folder, [], files)]
        except Exception:
            walker = []

    for root, dirs, files in walker:
        for fname in sorted(files):
            ftext = _text(fname)
            if not ftext.lower().endswith(u'.rfa'):
                continue
            if is_revit_backup_file(ftext):
                continue

            full_path = os.path.join(root, fname)
            rel_path = compute_relative_path(full_path, norm_folder)
            stem = os.path.splitext(ftext)[0]

            try:
                size = os.path.getsize(full_path)
            except Exception:
                size = 0

            try:
                mtime = os.path.getmtime(full_path)
            except Exception:
                mtime = 0.0

            mtime_str = u''
            if mtime > 0:
                try:
                    dt = datetime.datetime.fromtimestamp(mtime)
                    mtime_str = dt.strftime('%Y-%m-%d %H:%M')
                except Exception:
                    mtime_str = u''

            is_writable = os.access(full_path, os.W_OK)
            status_str = u'Ready' if is_writable else u'Read-only'

            results.append({
                'family_name': stem,
                'path': full_path,
                'rel_path': rel_path,
                'size': size,
                'size_str': format_file_size(size),
                'modified': mtime,
                'modified_str': mtime_str,
                'is_writable': is_writable,
                'status_str': status_str,
            })

    results.sort(key=lambda x: x['rel_path'].lower())
    return results


def filter_thumbnail_items(items, query=None):
    """Filter scanned thumbnail items by case-insensitive query against family name or rel_path."""
    if not items:
        return []
    q = _text(query).strip().lower() if query else u''
    if not q:
        return list(items)

    filtered = []
    for item in items:
        match_fam = q in item['family_name'].lower()
        match_rel = q in item['rel_path'].lower()
        if match_fam or match_rel:
            filtered.append(item)
    return filtered
