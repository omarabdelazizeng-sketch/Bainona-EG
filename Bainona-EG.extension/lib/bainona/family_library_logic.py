# -*- coding: utf-8 -*-
"""Pure helpers for Family Reloader family library export and import.

Compatible with IronPython 2.7 (Revit runtime) and CPython 3 (offline tests).
No Revit API imports here; all logic is deterministic and testable offline.
"""

from __future__ import print_function

import datetime
import io
import json
import os
import re
import sys
import unicodedata

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)


# -----------------------------------------------------------------------------
# CONSTANTS & SAFE FILENAME RULES
# -----------------------------------------------------------------------------

# Windows forbidden characters in file/directory names: < > : " / \ | ? *
WINDOWS_FORBIDDEN = frozenset(u'<>:"/\\|?*')

# Windows reserved device names (case-insensitive)
WINDOWS_RESERVED = frozenset(
    [u'CON', u'PRN', u'AUX', u'NUL'] +
    [u'COM{0}'.format(i) for i in range(1, 10)] +
    [u'LPT{0}'.format(i) for i in range(1, 10)]
)

# Existing-file policies
POLICY_SKIP = 'skip'
POLICY_OVERWRITE = 'overwrite'
POLICY_SUFFIX = 'suffix'
VALID_POLICIES = (POLICY_SKIP, POLICY_OVERWRITE, POLICY_SUFFIX)

# Default settings
DEFAULT_SETTINGS = {
    'version': 1,
    'last_export_folder': '',
    'last_library_folder': '',
    'category_subfolders': True,
    'existing_file_policy': POLICY_SKIP,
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


def sanitize_filename(name, replacement=u'_', max_len=200):
    """Sanitize a family or category name for safe Windows path usage.

    Rules:
    - Replaces Windows-forbidden chars (<>:"/\\|?*) and control chars with replacement.
    - Preserves Unicode letters (e.g. Arabic, accents).
    - Strips trailing dots and whitespace.
    - Prefixes reserved device names (CON, PRN, etc.) with replacement.
    - Limits stem length to max_len (default 200).
    - Falls back to replacement if result is empty.
    """
    raw = _text(name)
    rep = _text(replacement)
    if not rep:
        rep = u'_'

    cleaned = []
    for c in raw:
        if c in WINDOWS_FORBIDDEN or unicodedata.category(c) == 'Cc' or ord(c) < 32:
            cleaned.append(rep)
        else:
            cleaned.append(c)

    res = u''.join(cleaned).rstrip(u' .')
    if not res:
        res = rep

    # Reserved names check (compare stem before first dot)
    stem = res.split(u'.', 1)[0].upper()
    if stem in WINDOWS_RESERVED:
        res = rep + res

    # Max length constraint
    if max_len and len(res) > max_len:
        res = res[:max_len].rstrip(u' .')
        if not res:
            res = rep
        # Check reserved again if truncation created a reserved name
        stem = res.split(u'.', 1)[0].upper()
        if stem in WINDOWS_RESERVED:
            res = rep + res

    return res


# -----------------------------------------------------------------------------
# TARGET PATH BUILDER
# -----------------------------------------------------------------------------

def build_export_target_path(base_folder, category_name, family_name, use_subfolders=True):
    """Build the destination .rfa path: <base>/[<Category>/]<Family>.rfa.

    Both category and family names are sanitized for Windows.
    """
    base = _text(base_folder)
    cat = sanitize_filename(category_name or u'(root)')
    fam = sanitize_filename(family_name or u'Family')

    filename = fam + u'.rfa'
    if use_subfolders:
        return os.path.join(base, cat, filename)
    return os.path.join(base, filename)


# -----------------------------------------------------------------------------
# EXISTING FILE CONFLICT POLICY RESOLVER
# -----------------------------------------------------------------------------

def resolve_existing_file_policy(target_path, policy=POLICY_SKIP, today_str=None, file_exists_fn=None):
    """Determine the effective target path and action for an export candidate.

    Args:
        target_path (str): Intended full file path.
        policy (str): One of 'skip', 'overwrite', or 'suffix'.
        today_str (str): Date string in 'YYYY-MM-DD' format (defaults to today).
        file_exists_fn (callable): Predicate returning bool if path exists.
                                  Defaults to os.path.exists.

    Returns:
        (resolved_path, action):
            action is one of:
            - 'save'      : Path is free or suffix resolved; proceed with SaveAs (OverwriteExistingFile=False).
            - 'overwrite' : File exists; proceed with SaveAs (OverwriteExistingFile=True).
            - 'skip'      : File exists and policy is 'skip'; do not save.
    """
    if file_exists_fn is None:
        file_exists_fn = os.path.exists

    norm_path = os.path.abspath(target_path)

    if not file_exists_fn(norm_path):
        return (norm_path, 'save')

    # File exists: apply policy
    if policy == POLICY_SKIP:
        return (norm_path, 'skip')

    if policy == POLICY_OVERWRITE:
        return (norm_path, 'overwrite')

    if policy == POLICY_SUFFIX:
        folder, filename = os.path.split(norm_path)
        stem, ext = os.path.splitext(filename)
        if not today_str:
            today_str = datetime.date.today().strftime('%Y-%m-%d')

        # First suffix candidate: "Stem (YYYY-MM-DD).rfa"
        cand_name = u'{0} ({1}){2}'.format(stem, today_str, ext)
        cand_path = os.path.join(folder, cand_name)
        if not file_exists_fn(cand_path):
            return (cand_path, 'save')

        # Subsequent collisions: "Stem (YYYY-MM-DD) (2).rfa", (3), ...
        counter = 2
        while counter < 1000:
            cand_name = u'{0} ({1}) ({2}){3}'.format(stem, today_str, counter, ext)
            cand_path = os.path.join(folder, cand_name)
            if not file_exists_fn(cand_path):
                return (cand_path, 'save')
            counter += 1

        return (cand_path, 'save')

    # Unknown policy fallback to skip
    return (norm_path, 'skip')


# -----------------------------------------------------------------------------
# REVIT BACKUP FILE DETECTION
# -----------------------------------------------------------------------------

_BACKUP_PATTERN = re.compile(r'\.\d{4}\.rfa$', re.IGNORECASE)


def is_revit_backup_file(filename):
    """Return True if filename matches Revit's backup convention: FamilyName.0001.rfa."""
    return bool(_BACKUP_PATTERN.search(_text(filename)))


# -----------------------------------------------------------------------------
# FILE SIZE FORMATTER
# -----------------------------------------------------------------------------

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
# LIBRARY FOLDER SCANNER
# -----------------------------------------------------------------------------

def scan_library_folder(folder_path, loaded_family_names=None):
    """Walk folder_path and collect all .rfa families.

    Category = first sub-folder name under folder_path, or '(root)' if at top level.
    Family name = file stem.
    Revit backup files (*.0001.rfa) are ignored.

    Args:
        folder_path (str): Root directory of library.
        loaded_family_names (iterable of str): Family names loaded in current doc.

    Returns:
        list of dict: Each dict contains:
            family_name   (str)
            category      (str)
            path          (str)
            size          (int)
            size_str      (str)
            modified      (float)
            modified_str  (str)
            is_loaded     (bool)
            is_loaded_str (str) - 'Yes' or 'No'
    """
    if not folder_path or not os.path.isdir(folder_path):
        return []

    loaded_set = set()
    if loaded_family_names:
        for name in loaded_family_names:
            loaded_set.add(_text(name).lower())

    results = []
    norm_folder = os.path.abspath(folder_path)

    for root, dirs, files in os.walk(norm_folder):
        rel = os.path.relpath(root, norm_folder)
        if rel == '.' or not rel:
            category = u'(root)'
        else:
            category = rel.replace('\\', '/').split('/')[0]

        for fname in sorted(files):
            ftext = _text(fname)
            if not ftext.lower().endswith(u'.rfa'):
                continue
            if is_revit_backup_file(ftext):
                continue

            full_path = os.path.join(root, fname)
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

            is_loaded = stem.lower() in loaded_set

            results.append({
                'family_name': stem,
                'category': category,
                'path': full_path,
                'size': size,
                'size_str': format_file_size(size),
                'modified': mtime,
                'modified_str': mtime_str,
                'is_loaded': is_loaded,
                'is_loaded_str': u'Yes' if is_loaded else u'No',
            })

    results.sort(key=lambda x: (x['category'].lower(), x['family_name'].lower()))
    return results


# -----------------------------------------------------------------------------
# FILTERING
# -----------------------------------------------------------------------------

def filter_library_items(items, query=None, category=None):
    """Filter scanned library items by search query and category.

    Query is a case-insensitive literal substring match against family_name or category.
    Category filters by exact category match; '(All)' or empty string matches all.
    """
    if not items:
        return []

    q = _text(query).strip().lower() if query else u''
    cat = _text(category).strip() if category else u''
    if cat in (u'(All)', u'', u'All'):
        cat = None

    filtered = []
    for item in items:
        if cat is not None and item['category'].lower() != cat.lower():
            continue
        if q:
            match_fam = q in item['family_name'].lower()
            match_cat = q in item['category'].lower()
            if not (match_fam or match_cat):
                continue
        filtered.append(item)

    return filtered


def is_family_loaded(family_name, loaded_family_names):
    """Case-insensitive check if family_name is in loaded_family_names."""
    if not family_name or not loaded_family_names:
        return False
    target = _text(family_name).lower()
    return target in (n.lower() for n in loaded_family_names)


# -----------------------------------------------------------------------------
# SETTINGS PERSISTENCE
# -----------------------------------------------------------------------------

def get_default_settings_file():
    appdata = os.environ.get('APPDATA', '')
    return os.path.join(appdata, 'Bainona', 'family_library.json')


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
