# -*- coding: utf-8 -*-
"""Data Link v1 profile schema and UTF-8 persistence, independent of Revit/WPF."""
import io
import json
import os
import tempfile

from bainona.data_link_logic import column_id
from bainona.name_tokens import sanitize_filename

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


def _text_ids(values, field, warnings):
    if not isinstance(values, (list, tuple)):
        warnings.append(u'{0} must be a list; cleared'.format(field))
        return []
    result, seen = [], set()
    invalid = False
    for value in values:
        if not isinstance(value, string_types):
            invalid = True
        elif value not in seen:
            result.append(text_type(value))
            seen.add(value)
    if invalid:
        warnings.append(u'Non-text ids in {0} were dropped'.format(field))
    return result


def normalise_profile(data):
    """Return a fresh v1 dictionary and a list of user-facing recovery warnings."""
    warnings = []
    if not isinstance(data, dict):
        data = {}
        warnings.append(u'Invalid profile; defaults restored')
    version = data.get('version', 1)
    if (not isinstance(version, bool) and
            isinstance(version, integer_types + (float,)) and version > 1):
        raise ValueError('Profile was saved by a newer Data Link')
    if isinstance(version, bool) or version != 1:
        warnings.append(u'Unknown profile version; using version 1')
    profile = {'version': 1, 'name': u'', 'scope': 'model',
               'rows_mode': 'instances', 'category_ids': [], 'column_ids': []}
    if isinstance(data.get('name', u''), string_types):
        profile['name'] = text_type(data.get('name', u''))
    else:
        warnings.append(u'Invalid profile name; cleared')
    for field, choices in (('scope', ('model', 'view', 'selection')),
                           ('rows_mode', ('instances', 'types'))):
        value = data.get(field, profile[field])
        if isinstance(value, string_types) and value in choices:
            profile[field] = text_type(value)
        else:
            warnings.append(u'Unknown {0}; using {1}'.format(field, profile[field]))
    for field in ('category_ids', 'column_ids'):
        profile[field] = _text_ids(data.get(field, []), field, warnings)
    if 'include_links' in data or 'link_unique_ids' in data:
        include = data.get('include_links', False)
        profile['include_links'] = include if isinstance(include, bool) else False
        if not isinstance(include, bool):
            warnings.append(u'Invalid linked-model toggle; disabled')
        profile['link_unique_ids'] = _text_ids(data.get('link_unique_ids', []), 'link_unique_ids', warnings)
    return profile, warnings


def _ensure_folder(folder):
    if not os.path.isdir(folder):
        try:
            os.makedirs(folder)
        except OSError:
            if not os.path.isdir(folder):
                raise


def profiles_dir():
    """Create the per-user profile folder only when requested."""
    root = os.environ.get('APPDATA') or os.path.expanduser('~')
    folder = os.path.join(root, 'Bainona', 'data_link', 'profiles')
    _ensure_folder(folder)
    return folder


def list_profiles(folder=None):
    """Sorted (display name, path) pairs; broken profiles remain selectable.

    Use the saved name when readable, otherwise the filename stem. Loading a
    broken/newer file then gives the UI its explicit error rather than hiding it.
    """
    folder = profiles_dir() if folder is None else folder
    if not os.path.isdir(folder):
        return []
    result = []
    for filename in os.listdir(folder):
        path = os.path.join(folder, filename)
        if not filename.lower().endswith('.json') or not os.path.isfile(path):
            continue
        name = text_type(os.path.splitext(filename)[0])
        try:
            profile, _warnings = load_profile(path)
            name = profile['name'] or name
        except ValueError:
            pass  # Retain the file; load_profile reports why it cannot be used.
        result.append((name, path))
    return sorted(result, key=lambda item: (item[0].lower(), item[0], item[1]))


def save_profile(profile, path):
    """Atomically publish UTF-8 JSON; propagate failures and keep the old file.

    IronPython lacks os.replace. Windows File.Replace handles an existing file
    atomically; os.rename handles a new path (or replacement on POSIX).
    """
    profile, _warnings = normalise_profile(profile)
    content = text_type(json.dumps(profile, ensure_ascii=False, indent=2))
    path = os.path.abspath(path)
    folder = os.path.dirname(path)
    _ensure_folder(folder)
    handle, temporary = tempfile.mkstemp(prefix='.data-link-', suffix='.tmp', dir=folder)
    os.close(handle)
    try:
        with io.open(temporary, 'w', encoding='utf-8') as stream:
            stream.write(content)
        if hasattr(os, 'replace'):
            os.replace(temporary, path)
        elif os.name == 'nt' and os.path.exists(path):
            from System.IO import File
            File.Replace(temporary, path, None)
        else:
            os.rename(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def load_profile(path):
    """Return (profile, warnings); malformed JSON/UTF-8 names the source file."""
    try:
        with io.open(path, 'r', encoding='utf-8') as stream:
            data = json.load(stream)
    except (ValueError, UnicodeError):
        raise ValueError(u'Invalid profile JSON: {0}'.format(os.path.basename(path)))
    return normalise_profile(data)


def delete_profile(path):
    os.remove(path)


def safe_profile_filename(name):
    """A safe filename stem (no .json suffix), preserving Arabic/leading zeros."""
    name = text_type(name).strip() if isinstance(name, string_types) else u''
    return sanitize_filename(name if name.rstrip(' .') else u'Profile')


def apply_profile(profile, available_categories, available_specs):
    """Resolve in profile order; report missing ids without display-name guesses.

    missing_report is {'category_ids': [...], 'column_ids': [...]} so callers can
    count omissions and still show the exact missing identities when requested.
    """
    profile, _warnings = normalise_profile(profile)
    categories = set(item['id'] for item in available_categories)
    columns = set(column_id(spec) for spec in available_specs)
    found_categories = [key for key in profile['category_ids'] if key in categories]
    found_columns = [key for key in profile['column_ids'] if key in columns]
    missing = {'category_ids': [key for key in profile['category_ids'] if key not in categories],
               'column_ids': [key for key in profile['column_ids'] if key not in columns]}
    return found_categories, found_columns, missing
