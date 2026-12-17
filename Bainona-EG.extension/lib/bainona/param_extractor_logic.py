# -*- coding: utf-8 -*-
"""Parameter Extractor pure business logic, profile schema and formatting.

Independent of Revit and WPF. Compatible with Python 2.7 (IronPython) and Python 3.
"""
import copy
import io
import json
import math
import os
import tempfile

from bainona.name_tokens import sanitize_filename

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


# =============================================================================
# EXTRACTABLE PROPERTIES CATALOGUE
# =============================================================================

GROUPS = ('Location', 'Curve', 'Bounding box', 'Identity', 'Orientation', 'Relationships')

COORDINATE_SYSTEMS = ('internal', 'project', 'shared')
DEFAULT_COORD_SYSTEM = 'internal'

LENGTH_UNITS = ('mm', 'm', 'ft')
DEFAULT_LENGTH_UNIT = 'mm'

ANGLE_UNITS = ('deg',)
DEFAULT_ANGLE_UNIT = 'deg'

FEET_TO_MM = 304.8
FEET_TO_M = 0.3048
FEET_TO_FT = 1.0

# Catalogue definition:
# id: unique identifier
# label: human-readable name
# group: one of GROUPS
# unit_kind: 'length' | 'angle' | None
# value_type: 'length' | 'angle' | 'id' | 'flag' | 'text'
# coord_system: True if coordinate system (internal/project/shared) applies
CATALOGUE = [
    # Location
    {
        'id': 'location_point_x',
        'label': u'Location point X',
        'group': 'Location',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },
    {
        'id': 'location_point_y',
        'label': u'Location point Y',
        'group': 'Location',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },
    {
        'id': 'location_point_z',
        'label': u'Location point Z',
        'group': 'Location',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },

    # Curve
    {
        'id': 'curve_start_x',
        'label': u'Curve start X',
        'group': 'Curve',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },
    {
        'id': 'curve_start_y',
        'label': u'Curve start Y',
        'group': 'Curve',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },
    {
        'id': 'curve_start_z',
        'label': u'Curve start Z',
        'group': 'Curve',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },
    {
        'id': 'curve_end_x',
        'label': u'Curve end X',
        'group': 'Curve',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },
    {
        'id': 'curve_end_y',
        'label': u'Curve end Y',
        'group': 'Curve',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },
    {
        'id': 'curve_end_z',
        'label': u'Curve end Z',
        'group': 'Curve',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },
    {
        'id': 'curve_length',
        'label': u'Curve length',
        'group': 'Curve',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': False,
    },

    # Bounding box
    {
        'id': 'bounding_box_min_x',
        'label': u'Bounding box min X',
        'group': 'Bounding box',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },
    {
        'id': 'bounding_box_min_y',
        'label': u'Bounding box min Y',
        'group': 'Bounding box',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },
    {
        'id': 'bounding_box_min_z',
        'label': u'Bounding box min Z',
        'group': 'Bounding box',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },
    {
        'id': 'bounding_box_max_x',
        'label': u'Bounding box max X',
        'group': 'Bounding box',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },
    {
        'id': 'bounding_box_max_y',
        'label': u'Bounding box max Y',
        'group': 'Bounding box',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },
    {
        'id': 'bounding_box_max_z',
        'label': u'Bounding box max Z',
        'group': 'Bounding box',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': True,
    },
    {
        'id': 'bounding_box_width',
        'label': u'Bounding box width',
        'group': 'Bounding box',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': False,
    },
    {
        'id': 'bounding_box_depth',
        'label': u'Bounding box depth',
        'group': 'Bounding box',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': False,
    },
    {
        'id': 'bounding_box_height',
        'label': u'Bounding box height',
        'group': 'Bounding box',
        'unit_kind': 'length',
        'value_type': 'length',
        'coord_system': False,
    },

    # Identity
    {
        'id': 'element_id',
        'label': u'Element ID',
        'group': 'Identity',
        'unit_kind': None,
        'value_type': 'id',
        'coord_system': False,
    },
    {
        'id': 'unique_id',
        'label': u'UniqueId',
        'group': 'Identity',
        'unit_kind': None,
        'value_type': 'text',
        'coord_system': False,
    },

    # Orientation
    {
        'id': 'facing_flipped',
        'label': u'Facing flipped',
        'group': 'Orientation',
        'unit_kind': None,
        'value_type': 'flag',
        'coord_system': False,
    },
    {
        'id': 'hand_flipped',
        'label': u'Hand flipped',
        'group': 'Orientation',
        'unit_kind': None,
        'value_type': 'flag',
        'coord_system': False,
    },
    {
        'id': 'mirrored',
        'label': u'Mirrored',
        'group': 'Orientation',
        'unit_kind': None,
        'value_type': 'flag',
        'coord_system': False,
    },
    {
        'id': 'rotation_angle',
        'label': u'Rotation angle',
        'group': 'Orientation',
        'unit_kind': 'angle',
        'value_type': 'angle',
        'coord_system': False,
    },

    # Relationships
    {
        'id': 'level_name',
        'label': u'Level name',
        'group': 'Relationships',
        'unit_kind': None,
        'value_type': 'text',
        'coord_system': False,
    },
    {
        'id': 'host_id',
        'label': u'Host element id',
        'group': 'Relationships',
        'unit_kind': None,
        'value_type': 'id',
        'coord_system': False,
    },
]

CATALOGUE_BY_ID = dict((p['id'], p) for p in CATALOGUE)


def get_property(prop_id):
    """Return catalogue property dict by id or None."""
    return CATALOGUE_BY_ID.get(prop_id)


def search_properties(query, properties=None):
    """Filter properties whose label, id, or group contains query string."""
    items = CATALOGUE if properties is None else properties
    if not query:
        return list(items)
    term = text_type(query).strip().lower()
    return [
        p for p in items
        if term in p['label'].lower() or term in p['id'].lower() or term in p['group'].lower()
    ]


# =============================================================================
# TARGET PARAMETER COMPATIBILITY & VALUE FORMATTING
# =============================================================================

def is_target_compatible(prop_def, param_spec):
    """Return True if param_spec is eligible to receive prop_def's value.

    Rules:
    - Must be an instance parameter ('owner' == 'instance')
    - Must be writable (not readonly)
    - StorageType Double: only for length and angle properties
    - StorageType Integer: only for id and flag properties
    - StorageType String: accepts any property formatted as text
    """
    if not isinstance(prop_def, dict) or not isinstance(param_spec, dict):
        return False
    if param_spec.get('owner') != 'instance':
        return False
    if param_spec.get('readonly', False) is True:
        return False

    storage = param_spec.get('storage')
    val_type = prop_def.get('value_type')

    if storage == 'Double':
        return val_type in ('length', 'angle')
    if storage == 'Integer':
        return val_type in ('id', 'flag')
    if storage == 'String':
        return True
    return False


def format_extracted_value(raw_val, prop_def, target_storage, unit='mm', decimals=2):
    """Format raw value into the exact representation expected by target parameter.

    Parameters:
    - raw_val: raw property value:
        - length: float (feet in Revit internal coordinates)
        - angle: float (degrees in plan)
        - id: int or string
        - flag: bool
        - text: string
    - prop_def: property catalogue dict
    - target_storage: 'Double' | 'Integer' | 'String'
    - unit: 'mm' | 'm' | 'ft' | 'deg' (for length/angle text formatting)
    - decimals: integer decimals (0..8)

    Returns:
    - float if target_storage == 'Double' (raw feet for length; raw radians for angle)
    - int if target_storage == 'Integer' (0/1 for flags; integer id for ids)
    - unicode/str if target_storage == 'String' (formatted string in chosen unit/decimals)
    - None if raw_val is None
    """
    if raw_val is None:
        return None

    val_type = prop_def.get('value_type') if isinstance(prop_def, dict) else None
    decimals = max(0, min(8, int(decimals))) if decimals is not None else 0

    if target_storage == 'Double':
        if val_type == 'length':
            # Raw feet for Revit DB
            return float(raw_val)
        if val_type == 'angle':
            # In Revit DB, internal angle unit is radians. Raw input is degrees.
            return float(raw_val) * (math.pi / 180.0)
        return float(raw_val)

    if target_storage == 'Integer':
        if val_type == 'flag':
            return 1 if bool(raw_val) else 0
        if val_type == 'id':
            try:
                return int(raw_val)
            except (ValueError, TypeError):
                return 0
        try:
            return int(raw_val)
        except (ValueError, TypeError):
            return 0

    if target_storage == 'String':
        if val_type == 'length':
            val_feet = float(raw_val)
            if unit == 'mm':
                v = val_feet * FEET_TO_MM
            elif unit == 'm':
                v = val_feet * FEET_TO_M
            elif unit == 'ft':
                v = val_feet * FEET_TO_FT
            else:
                v = val_feet * FEET_TO_MM
            return u'{0:.{1}f}'.format(v, decimals)

        if val_type == 'angle':
            v_deg = float(raw_val)
            return u'{0:.{1}f}'.format(v_deg, decimals)

        if val_type == 'flag':
            return u'Yes' if bool(raw_val) else u'No'

        if val_type == 'id':
            return text_type(raw_val)

        return text_type(raw_val)

    # Fallback to string
    return text_type(raw_val)


# =============================================================================
# MAPPING MODEL SCHEMA
# =============================================================================

def normalise_mapping(mapping):
    """Validate and normalise a single mapping dict.

    Returns (clean_mapping, warnings).
    """
    warnings = []
    if not isinstance(mapping, dict):
        return None, [u'Mapping must be a dictionary']

    prop_id = mapping.get('property_id')
    if not isinstance(prop_id, string_types) or prop_id not in CATALOGUE_BY_ID:
        return None, [u'Unknown property_id: {0}'.format(prop_id)]

    prop_def = CATALOGUE_BY_ID[prop_id]

    # Coordinate system
    coord_system = mapping.get('coordinate_system', DEFAULT_COORD_SYSTEM)
    if prop_def['coord_system']:
        if coord_system not in COORDINATE_SYSTEMS:
            warnings.append(u'Unknown coordinate_system "{0}"; defaulted to internal'.format(coord_system))
            coord_system = DEFAULT_COORD_SYSTEM
    else:
        coord_system = DEFAULT_COORD_SYSTEM

    # Target column id (e.g. 'builtin:-1001156|instance')
    target = mapping.get('target', u'')
    if not isinstance(target, string_types) or not target.strip():
        warnings.append(u'Mapping for {0} has empty target'.format(prop_id))
        target = u''
    else:
        target = text_type(target).strip()

    # Decimals
    try:
        decimals = int(mapping.get('decimals', 2))
        decimals = max(0, min(8, decimals))
    except (ValueError, TypeError):
        warnings.append(u'Invalid decimals; defaulted to 2')
        decimals = 2

    # Unit
    unit = mapping.get('unit')
    if prop_def['unit_kind'] == 'length':
        if unit not in LENGTH_UNITS:
            warnings.append(u'Unknown length unit "{0}"; defaulted to mm'.format(unit))
            unit = DEFAULT_LENGTH_UNIT
    elif prop_def['unit_kind'] == 'angle':
        if unit not in ANGLE_UNITS:
            unit = DEFAULT_ANGLE_UNIT
    else:
        unit = u''

    clean = {
        'property_id': prop_id,
        'coordinate_system': coord_system,
        'target': target,
        'decimals': decimals,
        'unit': unit,
    }
    return clean, warnings


# =============================================================================
# PROFILE SCHEMA & PERSISTENCE (JSON v1)
# =============================================================================

def normalise_profile(data):
    """Validate and normalise a Profile dict.

    Returns (clean_profile, warnings).
    """
    warnings = []
    if not isinstance(data, dict):
        data = {}
        warnings.append(u'Invalid profile structure; restored defaults')

    version = data.get('version', 1)
    if (not isinstance(version, bool) and
            isinstance(version, integer_types + (float,)) and version > 1):
        raise ValueError('Profile was saved by a newer Parameter Extractor')
    if isinstance(version, bool) or version != 1:
        warnings.append(u'Unknown profile version; using version 1')

    profile = {
        'version': 1,
        'name': u'',
        'scope': 'model',
        'category_ids': [],
        'mappings': [],
    }

    # Name
    raw_name = data.get('name', u'')
    if isinstance(raw_name, string_types):
        profile['name'] = text_type(raw_name).strip()
    else:
        warnings.append(u'Invalid profile name; cleared')

    # Scope
    scope = data.get('scope', 'model')
    if scope in ('model', 'view', 'selection'):
        profile['scope'] = text_type(scope)
    else:
        warnings.append(u'Unknown scope "{0}"; using "model"'.format(scope))
        profile['scope'] = 'model'

    # Category IDs
    raw_cats = data.get('category_ids', [])
    if isinstance(raw_cats, (list, tuple)):
        clean_cats, seen = [], set()
        for cid in raw_cats:
            if isinstance(cid, (string_types, integer_types)):
                cid_str = text_type(cid).strip()
                if cid_str and cid_str not in seen:
                    clean_cats.append(cid_str)
                    seen.add(cid_str)
        profile['category_ids'] = clean_cats
    else:
        warnings.append(u'category_ids must be a list; cleared')

    # Mappings
    raw_maps = data.get('mappings', [])
    if isinstance(raw_maps, (list, tuple)):
        clean_maps = []
        for m in raw_maps:
            clean_m, m_warns = normalise_mapping(m)
            if clean_m:
                clean_maps.append(clean_m)
            warnings.extend(m_warns)
        profile['mappings'] = clean_maps
    else:
        warnings.append(u'mappings must be a list; cleared')

    return profile, warnings


def _ensure_folder(folder):
    if not os.path.isdir(folder):
        try:
            os.makedirs(folder)
        except OSError:
            if not os.path.isdir(folder):
                raise


def profiles_dir(folder=None):
    """Return default profiles folder path (%APPDATA%\\Bainona\\param_extractor)."""
    if folder:
        _ensure_folder(folder)
        return folder
    root = os.environ.get('APPDATA') or os.path.expanduser('~')
    path = os.path.join(root, 'Bainona', 'param_extractor')
    _ensure_folder(path)
    return path


def safe_profile_filename(name):
    """Generate a filesystem-safe profile filename stem (without .json)."""
    name = text_type(name).strip() if isinstance(name, string_types) else u''
    return sanitize_filename(name if name.rstrip(' .') else u'Profile')


def list_profiles(folder=None):
    """Return list of (profile_name, file_path) sorted by name."""
    folder = profiles_dir(folder)
    if not os.path.isdir(folder):
        return []
    result = []
    for filename in os.listdir(folder):
        if not filename.lower().endswith('.json'):
            continue
        path = os.path.join(folder, filename)
        if not os.path.isfile(path):
            continue
        stem = text_type(os.path.splitext(filename)[0])
        try:
            profile, _ = load_profile(path)
            disp_name = profile.get('name') or stem
        except Exception:
            disp_name = stem
        result.append((disp_name, path))
    return sorted(result, key=lambda item: (item[0].lower(), item[0], item[1]))


def save_profile(profile, path):
    """Atomically save profile to path as UTF-8 JSON."""
    profile, _ = normalise_profile(profile)
    content = text_type(json.dumps(profile, ensure_ascii=False, indent=2))
    path = os.path.abspath(path)
    folder = os.path.dirname(path)
    _ensure_folder(folder)

    handle, temporary = tempfile.mkstemp(prefix='.pe-', suffix='.tmp', dir=folder)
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
            try:
                os.remove(temporary)
            except Exception:
                pass


def load_profile(path):
    """Load profile from JSON file. Returns (profile, warnings)."""
    try:
        with io.open(path, 'r', encoding='utf-8') as stream:
            data = json.load(stream)
    except (ValueError, UnicodeError):
        raise ValueError(u'Invalid profile JSON: {0}'.format(os.path.basename(path)))
    return normalise_profile(data)


def delete_profile(path):
    """Delete a profile file."""
    if os.path.isfile(path):
        os.remove(path)


def import_profile(source_path, target_folder=None, mode='replace'):
    """Import an external profile file into the profile folder.

    Modes:
    - 'replace': overwrites existing profile with same name.
    - 'append': if profile with same name exists, renames to 'Name (1)', 'Name (2)', etc.

    Returns (target_path, imported_profile).
    """
    if mode not in ('replace', 'append'):
        raise ValueError('Unknown import mode: {0}'.format(mode))

    profile, _ = load_profile(source_path)
    folder = profiles_dir(target_folder)
    base_name = profile.get('name') or text_type(os.path.splitext(os.path.basename(source_path))[0])

    if mode == 'replace':
        dest_filename = safe_profile_filename(base_name) + '.json'
        dest_path = os.path.join(folder, dest_filename)
        profile['name'] = base_name
        save_profile(profile, dest_path)
        return dest_path, profile

    # Append mode: ensure unique filename & profile name
    candidate_name = base_name
    candidate_filename = safe_profile_filename(candidate_name) + '.json'
    candidate_path = os.path.join(folder, candidate_filename)
    counter = 1
    while os.path.exists(candidate_path):
        candidate_name = u'{0} ({1})'.format(base_name, counter)
        candidate_filename = safe_profile_filename(candidate_name) + '.json'
        candidate_path = os.path.join(folder, candidate_filename)
        counter += 1

    profile['name'] = candidate_name
    save_profile(profile, candidate_path)
    return candidate_path, profile


def export_profile(profile, target_path):
    """Export profile to destination path."""
    save_profile(profile, target_path)


def restore_state(state, available_categories, available_params):
    """Return detached session choices and notices for stale categories/mappings.

    Targets must still be writable, compatible instance parameters. Never let the
    window's dropdown default silently redirect a restored mapping to another target.
    Other payload options are copied unchanged; no profile files are read or saved.
    """
    restored = copy.deepcopy(state)
    notices = []
    if restored.get('scope') not in ('model', 'view', 'selection'):
        restored['scope'] = 'model'
        notices.append(u'Previous scope is unavailable; using whole model.')

    category_ids = set(text_type(c['id']) for c in available_categories)
    selected_ids = [text_type(cid) for cid in restored.get('category_ids', [])]
    restored['category_ids'] = [cid for cid in selected_ids if cid in category_ids]
    missing_cats = [cid for cid in selected_ids if cid not in category_ids]
    if missing_cats:
        notices.append(u'Dropped unavailable categories: {0}.'.format(u', '.join(missing_cats)))

    params = dict((u'{0}|{1}'.format(p['key'], p.get('owner', '')), p)
                  for p in available_params if p.get('key'))
    mappings = []
    for mapping in restored.get('mappings', []):
        prop_id = mapping.get('property_id')
        prop = get_property(prop_id)
        target = mapping.get('target', u'')
        if prop is None:
            notices.append(u'Dropped mapping: property "{0}" is unavailable.'.format(prop_id))
        elif target not in params or not is_target_compatible(prop, params[target]):
            notices.append(u'Dropped mapping "{0}" -> "{1}": target is unavailable or incompatible.'.format(
                prop_id, target))
        else:
            mappings.append(mapping)
    restored['mappings'] = mappings
    return restored, notices


def apply_profile_to_available(profile, available_categories, available_params):
    """Match profile categories and mappings against document's available options.

    Parameters:
    - profile: normalised profile dict
    - available_categories: list of {'id': str, 'name': str, ...}
    - available_params: list of {'key': str, 'owner': str, ...}

    Returns:
    (matched_cat_ids, valid_mappings, missing_report)
    where missing_report is {'category_ids': [...], 'mappings': [...]}
    """
    profile, _ = normalise_profile(profile)
    cat_id_set = set(item['id'] for item in available_categories if 'id' in item)

    matched_cat_ids = [cid for cid in profile['category_ids'] if cid in cat_id_set]
    missing_cat_ids = [cid for cid in profile['category_ids'] if cid not in cat_id_set]

    # Available parameter keys: 'key|owner' or 'key'
    param_keys = set()
    for p in available_params:
        k = p.get('key', '')
        owner = p.get('owner', '')
        if k and owner:
            param_keys.add(u'{0}|{1}'.format(k, owner))
        if k:
            param_keys.add(k)

    valid_mappings = []
    missing_mappings = []

    for m in profile['mappings']:
        target = m.get('target', '')
        if target in param_keys:
            valid_mappings.append(m)
        else:
            missing_mappings.append(m)

    missing_report = {
        'category_ids': missing_cat_ids,
        'mappings': missing_mappings,
    }
    return matched_cat_ids, valid_mappings, missing_report
