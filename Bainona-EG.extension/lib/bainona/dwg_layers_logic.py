# -*- coding: utf-8 -*-
"""DWG Layers logic: row models, sorting, filtering, diffing, and profiles.

Pure Python logic compatible with both IronPython 2.7 and CPython 3.
Does not import Revit API or WPF so it can be thoroughly tested offline.
"""

from __future__ import print_function

import io
import json
import os
import re
import tempfile

try:
    STRING_TYPES = (basestring,)  # noqa: F821  IronPython 2.7
except NameError:
    STRING_TYPES = (str,)

try:
    text_type = unicode  # noqa: F821  IronPython 2.7
except NameError:
    text_type = str

try:
    long_type = long  # noqa: F821  IronPython 2.7
except NameError:
    long_type = int

INT_TYPES = (int, long_type)

SCHEMA_VERSION = 1
DEFAULT_FOLDER_NAME = 'dwg_layers'


# =============================================================================
# COLOUR & WEIGHT PARSING
# =============================================================================

def parse_colour(val):
    """Parse a colour specification into an (R, G, B) tuple or None.

    Accepts:
      - None, '', 'none', 'by layer', 'bylayer' -> None
      - (r, g, b) or [r, g, b] iterable of 3 ints 0-255 -> (r, g, b)
      - '#RRGGBB' or '#RGB' hex string -> (r, g, b)
      - 'r, g, b' decimal string -> (r, g, b)

    Raises ValueError on invalid formats or numbers outside 0-255.
    """
    if val is None:
        return None

    if isinstance(val, STRING_TYPES):
        s = val.strip()
        if not s:
            return None
        lower = s.lower()
        if lower in ('none', 'by layer', 'bylayer', 'by_layer', 'default'):
            return None

        # Hex format '#RRGGBB' or '#RGB'
        if s.startswith('#'):
            hex_part = s[1:].strip()
            if len(hex_part) == 6:
                try:
                    r = int(hex_part[0:2], 16)
                    g = int(hex_part[2:4], 16)
                    b = int(hex_part[4:6], 16)
                    return (r, g, b)
                except ValueError:
                    raise ValueError('Invalid hex colour string: {0}'.format(val))
            elif len(hex_part) == 3:
                try:
                    r = int(hex_part[0] * 2, 16)
                    g = int(hex_part[1] * 2, 16)
                    b = int(hex_part[2] * 2, 16)
                    return (r, g, b)
                except ValueError:
                    raise ValueError('Invalid hex colour string: {0}'.format(val))
            else:
                raise ValueError('Hex colour must be 3 or 6 hex digits: {0}'.format(val))

        # 'r, g, b' decimal format
        if ',' in s:
            parts = [p.strip() for p in s.split(',')]
            if len(parts) == 3:
                try:
                    r = int(parts[0])
                    g = int(parts[1])
                    b = int(parts[2])
                    if 0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255:
                        return (r, g, b)
                    raise ValueError('RGB components must be between 0 and 255: {0}'.format(val))
                except ValueError as ex:
                    if 'RGB components' in str(ex):
                        raise
                    raise ValueError('Invalid RGB decimal string: {0}'.format(val))
            else:
                raise ValueError('RGB string must have 3 comma-separated values: {0}'.format(val))

        raise ValueError('Unrecognised colour format: {0}'.format(val))

    if isinstance(val, (tuple, list)):
        if len(val) == 3:
            try:
                r, g, b = int(val[0]), int(val[1]), int(val[2])
                if 0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255:
                    return (r, g, b)
                raise ValueError('RGB components must be between 0 and 255: {0}'.format(val))
            except (ValueError, TypeError):
                raise ValueError('RGB list components must be integers 0-255: {0}'.format(val))
        raise ValueError('RGB sequence must have exactly 3 items: {0}'.format(val))

    raise ValueError('Unsupported colour type: {0}'.format(type(val)))


def format_colour_hex(colour):
    """Format an (R, G, B) tuple as '#RRGGBB', or '' if None."""
    if colour is None:
        return ''
    return '#{0:02X}{1:02X}{2:02X}'.format(colour[0], colour[1], colour[2])


def format_colour_rgb(colour):
    """Format an (R, G, B) tuple as 'r, g, b', or '' if None."""
    if colour is None:
        return ''
    return '{0}, {1}, {2}'.format(colour[0], colour[1], colour[2])


def parse_weight(val):
    """Parse a Revit line weight (1-16) or None (By layer).

    Raises ValueError if val is not None and not an integer in 1-16.
    """
    if val is None:
        return None
    if isinstance(val, STRING_TYPES):
        s = val.strip()
        if not s or s.lower() in ('none', 'by layer', 'bylayer', 'by_layer', 'default', '0', '-1'):
            return None
        try:
            w = int(s)
        except ValueError:
            raise ValueError('Line weight must be an integer: {0}'.format(val))
    elif isinstance(val, INT_TYPES):
        w = int(val)
        if w in (0, -1):
            return None
    else:
        raise ValueError('Unsupported weight type: {0}'.format(type(val)))

    if 1 <= w <= 16:
        return w
    raise ValueError('Line weight must be between 1 and 16: {0}'.format(val))


# =============================================================================
# LAYER ROW MODEL
# =============================================================================

class DwgLayerRow(object):
    """Represents a single CAD layer for display, editing, and staging."""

    def __init__(self, dwg_type_id, dwg_name, layer_name, subcategory_id,
                 visible=True, colour=None, weight=None, is_selected=False):
        self.dwg_type_id = dwg_type_id
        self.dwg_name = text_type(dwg_name or u'')
        self.layer_name = text_type(layer_name or u'')
        self.subcategory_id = text_type(subcategory_id or u'')
        self.visible = bool(visible)
        self.colour = parse_colour(colour)
        self.weight = parse_weight(weight)
        self.is_selected = bool(is_selected)

    def to_dict(self):
        """Serialize row to dictionary."""
        return {
            'dwg_type_id': self.dwg_type_id,
            'dwg_name': self.dwg_name,
            'layer_name': self.layer_name,
            'subcategory_id': self.subcategory_id,
            'visible': self.visible,
            'colour': self.colour,
            'weight': self.weight,
            'is_selected': self.is_selected,
        }

    @classmethod
    def from_dict(cls, data):
        """Create row from dictionary."""
        return cls(
            dwg_type_id=data.get('dwg_type_id'),
            dwg_name=data.get('dwg_name'),
            layer_name=data.get('layer_name'),
            subcategory_id=data.get('subcategory_id'),
            visible=data.get('visible', True),
            colour=data.get('colour'),
            weight=data.get('weight'),
            is_selected=data.get('is_selected', False),
        )

    def clone(self):
        """Create a deep copy of this row."""
        return DwgLayerRow(
            dwg_type_id=self.dwg_type_id,
            dwg_name=self.dwg_name,
            layer_name=self.layer_name,
            subcategory_id=self.subcategory_id,
            visible=self.visible,
            colour=self.colour,
            weight=self.weight,
            is_selected=self.is_selected,
        )

    def __repr__(self):
        return (
            '<DwgLayerRow dwg="{0}" layer="{1}" subcat="{2}" visible={3} '
            'colour={4} weight={5}>'
        ).format(self.dwg_name, self.layer_name, self.subcategory_id,
                 self.visible, self.colour, self.weight)


# =============================================================================
# NATURAL SORTING
# =============================================================================

def natural_sort_key(text):
    """Return a key for natural (alphanumeric) sorting.

    Separates digit sequences and converts them to integers, lowercases text,
    so that 'Layer-2' sorts before 'Layer-10'.
    """
    if text is None:
        return []
    s = text_type(text)
    chunks = re.split(r'(\d+)', s)
    key = []
    for chunk in chunks:
        if not chunk:
            continue
        if chunk.isdigit():
            key.append((0, int(chunk)))
        else:
            key.append((1, chunk.lower()))
    return key


def sort_layers(rows):
    """Sort layer rows by DWG name natural sort key, then layer name natural sort key."""
    return sorted(rows, key=lambda r: (natural_sort_key(r.dwg_name), natural_sort_key(r.layer_name)))


# =============================================================================
# SEARCH & FILTERING
# =============================================================================

def filter_layers(rows, search_text=None, dwg_filter=None, visibility_filter=None):
    """Filter layer rows by literal search and criteria.

    - search_text: literal case-insensitive substring matched against layer_name or dwg_name.
    - dwg_filter: None, 'All', or specific DWG name / dwg_type_id.
    - visibility_filter: None, 'all', 'visible' (visible only), or 'hidden' (hidden only).
    """
    results = []
    search_lower = text_type(search_text).strip().lower() if search_text else None

    # Normalise DWG filter
    dwg_target = None
    if dwg_filter is not None:
        dwg_s = text_type(dwg_filter).strip()
        if dwg_s and dwg_s.lower() not in ('all', '<all>', 'all dwgs'):
            dwg_target = dwg_s

    # Normalise visibility filter
    vis_target = None
    if visibility_filter is not None:
        vf = text_type(visibility_filter).strip().lower()
        if vf in ('visible', 'visible only', 'visible_only', 'shown'):
            vis_target = True
        elif vf in ('hidden', 'hidden only', 'hidden_only', 'hide'):
            vis_target = False

    for row in rows:
        # Check DWG filter
        if dwg_target is not None:
            if row.dwg_name != dwg_target and text_type(row.dwg_type_id) != dwg_target:
                continue

        # Check visibility filter
        if vis_target is not None:
            if row.visible != vis_target:
                continue

        # Check search text
        if search_lower:
            if (search_lower not in row.layer_name.lower() and
                    search_lower not in row.dwg_name.lower()):
                continue

        results.append(row)

    return results


# =============================================================================
# TARGET-VIEW SCOPE
# =============================================================================

def dwg_types_in_view(instances, view_id, visible_instance_ids):
    """Return the DWG type ids that have at least one instance in a view.

    - instances: iterable of dicts {'id', 'type_id', 'view_specific', 'owner_view_id'}.
    - visible_instance_ids: ids of the ImportInstances a view-filtered collector
      returned for view_id.
    A view-specific import belongs only to its owner view; a model-placed one
    belongs to a view when the view's collector returned it.
    """
    visible = set(visible_instance_ids or [])
    result = set()
    for inst in instances:
        if inst.get('view_specific'):
            if inst.get('owner_view_id') == view_id:
                result.add(inst['type_id'])
        elif inst['id'] in visible:
            result.add(inst['type_id'])
    return result


def scope_rows_to_dwgs(rows, dwg_type_ids):
    """Keep only rows whose DWG is in dwg_type_ids (None = no scoping)."""
    if dwg_type_ids is None:
        return list(rows)
    return [r for r in rows if r.dwg_type_id in dwg_type_ids]


def scope_changes_to_dwgs(changes, dwg_type_ids):
    """Keep only staged changes whose DWG is in dwg_type_ids (None = no scoping)."""
    if dwg_type_ids is None:
        return list(changes)
    return [c for c in changes if c.get('dwg_type_id') in dwg_type_ids]


# =============================================================================
# STAGED CHANGES & DIFF
# =============================================================================

def compute_diff(original_rows, current_rows):
    """Compute staged changes between original state and current state.

    Matches rows by subcategory_id (or fallback (dwg_type_id, layer_name)).
    Returns a list of change dictionaries for rows that have changed.
    """
    # Key original rows by subcategory_id
    orig_map = {}
    for r in original_rows:
        key = r.subcategory_id if r.subcategory_id else (r.dwg_type_id, r.layer_name)
        orig_map[key] = r

    changes = []
    for curr in current_rows:
        key = curr.subcategory_id if curr.subcategory_id else (curr.dwg_type_id, curr.layer_name)
        orig = orig_map.get(key)
        if orig is None:
            # New row treated as changed
            changes.append({
                'subcategory_id': curr.subcategory_id,
                'dwg_type_id': curr.dwg_type_id,
                'dwg_name': curr.dwg_name,
                'layer_name': curr.layer_name,
                'visible_changed': True,
                'visible': curr.visible,
                'colour_changed': True,
                'colour': curr.colour,
                'weight_changed': True,
                'weight': curr.weight,
                'is_reset': False,
            })
            continue

        vis_changed = (curr.visible != orig.visible)
        col_changed = (curr.colour != orig.colour)
        wt_changed = (curr.weight != orig.weight)

        if vis_changed or col_changed or wt_changed:
            is_reset = (curr.colour is None and curr.weight is None and
                        (orig.colour is not None or orig.weight is not None))
            changes.append({
                'subcategory_id': curr.subcategory_id,
                'dwg_type_id': curr.dwg_type_id,
                'dwg_name': curr.dwg_name,
                'layer_name': curr.layer_name,
                'visible_changed': vis_changed,
                'visible': curr.visible,
                'colour_changed': col_changed,
                'colour': curr.colour,
                'weight_changed': wt_changed,
                'weight': curr.weight,
                'is_reset': is_reset,
            })

    return changes


# =============================================================================
# PROFILES (JSON v1)
# =============================================================================

def profile_directory(base_dir=None):
    """Return the directory path for DWG layer profiles."""
    if base_dir:
        return base_dir
    appdata = os.environ.get('APPDATA') or os.path.expanduser('~')
    return os.path.join(appdata, 'Bainona', DEFAULT_FOLDER_NAME)


def _atomic_json_write(path, data):
    """Write data as JSON to path atomically across IronPython and CPython."""
    directory = os.path.dirname(path)
    if not os.path.isdir(directory):
        os.makedirs(directory)
    handle, temporary = tempfile.mkstemp(prefix='.dwgl-', suffix='.tmp', dir=directory)
    os.close(handle)
    try:
        with io.open(temporary, 'w', encoding='utf-8') as stream:
            content = json.dumps(data, ensure_ascii=False, indent=2)
            stream.write(text_type(content))
            stream.flush()

        if hasattr(os, 'replace'):
            os.replace(temporary, path)
        elif os.path.exists(path):
            try:
                from System.IO import File
                File.Replace(temporary, path, None)
            except Exception:
                os.remove(path)
                os.rename(temporary, path)
        else:
            os.rename(temporary, path)
    finally:
        if os.path.exists(temporary):
            try:
                os.remove(temporary)
            except Exception:
                pass


def create_profile(source_dwg_name, rows):
    """Create a profile JSON v1 dict from rows belonging to a DWG.

    Saves layer visibility, colour, and weight keyed by layer name.
    """
    layers_dict = {}
    for r in rows:
        if source_dwg_name and r.dwg_name != source_dwg_name:
            continue
        layers_dict[r.layer_name] = {
            'visible': r.visible,
            'colour': list(r.colour) if r.colour is not None else None,
            'weight': r.weight,
        }

    return {
        'version': SCHEMA_VERSION,
        'source_dwg': text_type(source_dwg_name or u''),
        'layers': layers_dict,
    }


def apply_profile(profile_data, target_rows):
    """Apply profile settings to target rows by matching layer names.

    Matching is case-insensitive.
    Returns: (updated_rows, matched_layer_names, unmatched_profile_layers)
    """
    if not isinstance(profile_data, dict):
        raise ValueError('Profile data must be a dictionary')

    layers = profile_data.get('layers', {})
    if not isinstance(layers, dict):
        raise ValueError('Profile layers must be a dictionary')

    # Build lookup map: lower_layer_name -> (original_profile_name, layer_spec)
    profile_lookup = {}
    for name, spec in layers.items():
        profile_lookup[text_type(name).strip().lower()] = (name, spec)

    matched_profile_names = set()
    updated_rows = []

    for r in target_rows:
        r_clone = r.clone()
        key = r.layer_name.strip().lower()
        if key in profile_lookup:
            orig_pname, spec = profile_lookup[key]
            matched_profile_names.add(orig_pname)
            if 'visible' in spec:
                r_clone.visible = bool(spec['visible'])
            if 'colour' in spec:
                r_clone.colour = parse_colour(spec['colour'])
            if 'weight' in spec:
                r_clone.weight = parse_weight(spec['weight'])
        updated_rows.append(r_clone)

    # Determine unmatched profile layers
    all_profile_names = set(layers.keys())
    unmatched_profile_layers = sorted(list(all_profile_names - matched_profile_names),
                                      key=natural_sort_key)
    matched_list = sorted(list(matched_profile_names), key=natural_sort_key)

    return updated_rows, matched_list, unmatched_profile_layers


def save_profile(name, profile_data, base_dir=None):
    """Save a profile JSON file atomically in the profile directory."""
    name_clean = text_type(name).strip()
    if not name_clean:
        raise ValueError('Profile name cannot be empty')

    # Sanitize file name
    safe_name = re.sub(r'[\\/*?:"<>|]', '_', name_clean)
    if not safe_name.lower().endswith('.json'):
        safe_name += '.json'

    target_dir = profile_directory(base_dir)
    target_path = os.path.join(target_dir, safe_name)
    _atomic_json_write(target_path, profile_data)
    return target_path


def load_profile(name_or_path, base_dir=None):
    """Load a profile JSON file by name or absolute path."""
    if os.path.isabs(name_or_path):
        target_path = name_or_path
    else:
        name_clean = text_type(name_or_path).strip()
        if not name_clean.lower().endswith('.json'):
            name_clean += '.json'
        target_dir = profile_directory(base_dir)
        target_path = os.path.join(target_dir, name_clean)

    if not os.path.isfile(target_path):
        raise IOError('Profile file not found: {0}'.format(target_path))

    with io.open(target_path, 'r', encoding='utf-8') as stream:
        data = json.load(stream)

    if not isinstance(data, dict) or 'layers' not in data:
        raise ValueError('Invalid DWG layer profile file format: {0}'.format(target_path))

    return data


def list_profiles(base_dir=None):
    """List available profile names (without .json extension)."""
    target_dir = profile_directory(base_dir)
    if not os.path.isdir(target_dir):
        return []

    names = []
    for entry in os.listdir(target_dir):
        if entry.lower().endswith('.json') and not entry.startswith('.'):
            names.append(entry[:-5])

    return sorted(names, key=natural_sort_key)
