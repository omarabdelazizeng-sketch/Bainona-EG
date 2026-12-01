# -*- coding: utf-8 -*-
"""Versioned Sheet Studio export profiles, detached from Revit and WPF."""
import copy
import io
import json
import os
import tempfile

from bainona.name_tokens import sanitize_filename
from bainona.export_queue import DEFAULT_TEMPLATE, VIEW_TEMPLATE
from bainona.folder_tree import FolderTreeProfile, validate_profile

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)


OFFICE_DEFAULT = 'Office default'
SCHEMA_VERSION = 1

DEFAULT_FOLDER_BY_FORMAT = {
    'pdf': '02 PDF',
    'dwg': '01 CAD',
    'dgn': '01 CAD',
    'dwf': '03 DWF',
    'image': '04 Images',
    'nwc': '05 Models',
    'ifc': '05 Models',
    'schedules': '06 Schedules',
}


def default_profile():
    return {'formats': ['pdf'],
            'pdf_options': {'mode': 'per_sheet', 'group_parameter': 'current_revision',
                            'color_depth': 'Color', 'processing': 'Vector',
                            'raster_quality': 'High',
                            'hide_crop_boundaries': True, 'hide_scope_boxes': True,
                            'hide_reference_plane': True,
                            'hide_unreferenced_view_tags': True},
            'dwg_options': {'dwg_setup_name': '', 'export_xrefs': True,
                            'clean_viewport_frames': False,
                            'clean_outside_titleblock': False},
            'dgn_options': {'dgn_setup_name': '', 'export_xrefs': True},
            'dwf_options': {'dwf_image_quality': 'High', 'export_object_data': True},
            'image_options': {'image_type': 'PNG', 'image_resolution': 'DPI_300'},
            'nwc_options': {'export_links': True, 'coordinates': 'Shared'},
            'ifc_options': {'ifc_version': 'IFC4', 'export_base_quantities': False,
                            'ids_check': False, 'ids_path': ''},
            'schedules_options': {'placed_schedules': True},
            'issue_options': {'record': False, 'purpose': 'Tender', 'issued_to': ''},
            'name_template': DEFAULT_TEMPLATE,
            'name_templates': {'sheets': DEFAULT_TEMPLATE, 'views': VIEW_TEMPLATE},
            'separator': ' - ',
            'folder_by_format': dict(DEFAULT_FOLDER_BY_FORMAT),
            'folder_tree': FolderTreeProfile(folder_templates=['01 CAD', '02 PDF', '03 DWF', '04 Images', '05 Models', '06 Schedules'],
                                              format_defaults=dict(DEFAULT_FOLDER_BY_FORMAT)).to_dict(),
            'subfolder_per_format': True, 'root': '', 'existing_policy': 'overwrite',
            'report_csv': True, 'open_folder': False}


def profile_directory(base_dir=None):
    return base_dir or os.path.join(os.environ.get('APPDATA', os.path.expanduser('~')),
                                    'Bainona', 'sheet_studio', 'profiles')


def _profile_name(name):
    if not isinstance(name, string_types) or not name.strip():
        raise ValueError('Enter a profile name.')
    name = name.strip()
    if name in ('.', '..') or sanitize_filename(name) != name or name.startswith('.'):
        raise ValueError('Profile name contains characters that cannot be used in a filename.')
    if len(name) > 100:
        raise ValueError('Profile name must be 100 characters or fewer.')
    return name


def _path(name, base_dir):
    return os.path.join(profile_directory(base_dir), _profile_name(name) + '.json')


def _normalise(settings):
    if not isinstance(settings, dict):
        raise ValueError('Profile settings must be an object.')
    result = default_profile()
    # Older P2b profiles have a sheet pattern only. Preserve it on migration.
    if 'name_templates' not in settings and isinstance(settings.get('name_template'), string_types):
        result['name_templates']['sheets'] = settings['name_template']
    for key, default in list(result.items()):
        if key not in settings:
            continue
        value = settings[key]
        if key == 'folder_tree':
            if not isinstance(value, dict):
                raise ValueError('Profile folder tree must be an object.')
            # Validate raw types before the schema constructor can coerce them.
            tree_data = copy.deepcopy(default)
            tree_data.update(copy.deepcopy(value))
            # Trees saved before a format existed lack its default folder;
            # add the missing ones so new formats do not land in the root.
            if isinstance(tree_data.get('format_defaults'), dict):
                merged = dict(DEFAULT_FOLDER_BY_FORMAT)
                merged.update(tree_data['format_defaults'])
                templates = tree_data.get('folder_templates')
                if isinstance(templates, list):
                    for fmt in sorted(DEFAULT_FOLDER_BY_FORMAT):
                        if fmt not in tree_data['format_defaults'] and merged[fmt] not in templates:
                            templates.append(merged[fmt])
                tree_data['format_defaults'] = merged
            problems = validate_profile(tree_data)
            if problems:
                raise ValueError('\n'.join(problems))
            result[key] = FolderTreeProfile.from_dict(tree_data).to_dict()
            continue
        if isinstance(default, dict):
            if not isinstance(value, dict):
                raise ValueError('Profile field {0} must be an object.'.format(key))
            for subkey, subdefault in default.items():
                if subkey in value:
                    subvalue = value[subkey]
                    if isinstance(subdefault, bool) and not isinstance(subvalue, bool):
                        raise ValueError('Profile field {0}.{1} must be boolean.'.format(key, subkey))
                    if isinstance(subdefault, string_types) and not isinstance(subvalue, string_types):
                        raise ValueError('Profile field {0}.{1} must be text.'.format(key, subkey))
                    result[key][subkey] = copy.deepcopy(subvalue)
        elif isinstance(default, bool):
            if not isinstance(value, bool):
                raise ValueError('Profile field {0} must be boolean.'.format(key))
            result[key] = value
        elif isinstance(default, string_types):
            if not isinstance(value, string_types):
                raise ValueError('Profile field {0} must be text.'.format(key))
            result[key] = value
        elif key == 'formats':
            if not isinstance(value, list) or any(fmt not in DEFAULT_FOLDER_BY_FORMAT for fmt in value):
                raise ValueError('Profile formats contain an unknown format.')
            result[key] = []
            for fmt in value:
                if fmt not in result[key]:
                    result[key].append(fmt)
    if 'folder_tree' not in settings:
        folders = result['folder_by_format']
        result['folder_tree'] = FolderTreeProfile(
            folder_templates=sorted(set(v for v in folders.values() if v)),
            format_defaults=folders).to_dict()
    # This legacy alias always represents sheets; switching the source tab is
    # presentation state and must not mark a saved profile dirty.
    result['name_template'] = result['name_templates']['sheets']
    if result['existing_policy'] not in ('overwrite', 'skip', 'suffix'):
        raise ValueError('Profile existing-file policy is invalid.')
    if result['pdf_options']['mode'] not in ('per_sheet', 'combined', 'grouped'):
        raise ValueError('Profile PDF mode is invalid.')
    if not result['pdf_options']['group_parameter']:
        result['pdf_options']['group_parameter'] = 'current_revision'
    colour = result['pdf_options']['color_depth'].strip().lower()
    colour_aliases = {'color': 'Color', 'colour': 'Color', 'grayscale': 'Grayscale',
                      'greyscale': 'Grayscale', 'blackline': 'Blackline',
                      'black and white': 'Blackline', 'black & white': 'Blackline'}
    if colour not in colour_aliases:
        raise ValueError('Profile PDF colour setting is invalid.')
    result['pdf_options']['color_depth'] = colour_aliases[colour]
    if result['pdf_options']['raster_quality'] not in ('Low', 'Medium', 'High', 'Presentation'):
        raise ValueError('Profile raster quality setting is invalid.')
    # Profiles saved before this option existed keep the 'Vector' default above.
    processing = result['pdf_options']['processing'].strip().lower()
    if processing not in ('vector', 'raster'):
        raise ValueError('Profile PDF processing setting is invalid.')
    result['pdf_options']['processing'] = processing.capitalize()
    return result


def profile_is_dirty(settings, saved):
    """Compare canonical detached settings, ignoring dict order and legacy alias."""
    return _normalise(settings) != _normalise(saved)


def profile_caption(name, settings, saved):
    return name + (' *' if profile_is_dirty(settings, saved) else '')


def save_as_name(name, existing_names, overwrite=False):
    """Resolve Windows case-insensitive duplicates; explicit overwrite is required."""
    name = _profile_name(name)
    if name.lower() == OFFICE_DEFAULT.lower():
        raise ValueError('Office default is built in. Choose another name.')
    match = next((old for old in existing_names if old.lower() == name.lower()), None)
    if match and not overwrite:
        raise ValueError('A profile with that name already exists.')
    return match or name


def normalize_profile(settings):
    """Return safe known settings and a visible recovery message for UI/session use."""
    try:
        return _normalise(settings), ''
    except (ValueError, TypeError, AttributeError) as ex:
        return default_profile(), 'Invalid export settings; defaults restored. {0}'.format(ex)


def _atomic_json(path, data):
    directory = os.path.dirname(path)
    if not os.path.isdir(directory):
        os.makedirs(directory)
    handle, temporary = tempfile.mkstemp(prefix='.profile-', suffix='.tmp', dir=directory)
    os.close(handle)
    try:
        with io.open(temporary, 'w', encoding='utf-8') as stream:
            stream.write(text_type(json.dumps(data, ensure_ascii=False, indent=2)))
            stream.flush()
        if hasattr(os, 'replace'):
            os.replace(temporary, path)
        elif os.path.exists(path):
            # IronPython 2.7 on Windows has no os.replace; File.Replace is an
            # atomic same-volume replacement and keeps the previous file on error.
            from System.IO import File
            File.Replace(temporary, path, None)
        else:
            os.rename(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def list_profiles(base_dir=None):
    directory = profile_directory(base_dir)
    names = []
    if os.path.isdir(directory):
        for filename in os.listdir(directory):
            if filename.lower().endswith('.json') and not filename.startswith('.'):
                name = filename[:-5]
                if name.lower() != OFFICE_DEFAULT.lower():
                    names.append(name)
    return [OFFICE_DEFAULT] + sorted(names, key=lambda name: name.lower())


def load_profile(name=OFFICE_DEFAULT, base_dir=None):
    """Return (settings, visible status message); malformed files use defaults."""
    if name.lower() == OFFICE_DEFAULT.lower():
        return default_profile(), ''
    try:
        with io.open(_path(name, base_dir), 'r', encoding='utf-8') as stream:
            data = json.load(stream)
        if data.get('version') != SCHEMA_VERSION:
            raise ValueError('Unsupported profile version.')
        return _normalise(data.get('settings')), ''
    except (ValueError, TypeError, EnvironmentError, AttributeError) as ex:
        return default_profile(), 'Could not load profile "{0}"; defaults restored. {1}'.format(name, ex)


def save_profile(name, settings, base_dir=None):
    name = _profile_name(name)
    if name.lower() == OFFICE_DEFAULT.lower():
        raise ValueError('Office default is built in. Use Save As to create a profile.')
    name = save_as_name(name, list_profiles(base_dir), overwrite=True)
    settings = _normalise(settings)
    _atomic_json(_path(name, base_dir), {'version': SCHEMA_VERSION, 'name': name,
                                       'settings': settings})
    set_last_profile(name, base_dir)
    return name


def delete_profile(name, base_dir=None):
    if _profile_name(name).lower() == OFFICE_DEFAULT.lower():
        raise ValueError('Office default cannot be deleted.')
    os.remove(_path(name, base_dir))
    last_name, _, _ = load_last_profile(base_dir)
    if last_name == name:
        set_last_profile(OFFICE_DEFAULT, base_dir)


def set_last_profile(name, base_dir=None):
    name = _profile_name(name)
    _atomic_json(os.path.join(profile_directory(base_dir), '.last-used.json'),
                 {'version': SCHEMA_VERSION, 'name': name})


def load_last_profile(base_dir=None):
    """Return (name, settings, message), falling back visibly for corrupt JSON."""
    path = os.path.join(profile_directory(base_dir), '.last-used.json')
    if not os.path.isfile(path):
        return OFFICE_DEFAULT, default_profile(), ''
    try:
        with io.open(path, 'r', encoding='utf-8') as stream:
            data = json.load(stream)
        name = _profile_name(data.get('name'))
    except (ValueError, TypeError, EnvironmentError, AttributeError) as ex:
        return OFFICE_DEFAULT, default_profile(), 'Could not restore last profile; defaults restored. {0}'.format(ex)
    settings, message = load_profile(name, base_dir)
    return name, settings, message
