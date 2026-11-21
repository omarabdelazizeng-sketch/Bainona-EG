# -*- coding: utf-8 -*-
"""Smart Filter Visualize pure logic: color schemes, palettes, and override tracking.

Pure Python module without Revit/WPF imports, executable under IronPython 2.7
and CPython 3. Handles palette generation (random with stable seeds, two-color
gradients, 24 preset colors), value-to-color assignment, and persistent
override tracking in %APPDATA%\\Bainona\\smart_filter\\visualize.json.
"""
from __future__ import print_function

import io
import json
import math
import os
import random
import tempfile
import unicodedata

from bainona import data_link_logic as dl_logic

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


# 24 Preset high-contrast colours for the inline custom colour picker
PRESET_COLORS = (
    u'#E53935', u'#D81B60', u'#8E24AA', u'#5E35B1', u'#3949AB', u'#1E88E5',
    u'#039BE5', u'#00ACC1', u'#00897B', u'#43A047', u'#7CB342', u'#C0CA33',
    u'#FDD835', u'#FFB300', u'#FB8C00', u'#F4511E', u'#6D4C41', u'#757575',
    u'#546E7A', u'#28588C', u'#1D63B8', u'#3D72B0', u'#86CFA8', u'#F0B07E'
)

DEFAULT_GRADIENT_START = u'#1D63B8'
DEFAULT_GRADIENT_END = u'#FFB300'
BLANK_COLOR = u'#9E9E9E'
DEFAULT_SEED = 42


def _text(val):
    return u'' if val is None else text_type(val)


# =============================================================================
# COLOR CONVERSIONS & MATH
# =============================================================================

def normalize_hex(hex_str, default=u'#000000'):
    """Normalize hex string to uppercase #RRGGBB format."""
    s = _text(hex_str).strip()
    if not s:
        return default
    if s.startswith(u'#'):
        s = s[1:]
    if len(s) == 3:
        s = u''.join(ch * 2 for ch in s)
    if len(s) != 6:
        return default
    try:
        int(s, 16)
        return u'#' + s.upper()
    except ValueError:
        return default


def hex_to_rgb(hex_str):
    """Convert hex string (#RRGGBB or RRGGBB) to (r, g, b) integers (0-255)."""
    norm = normalize_hex(hex_str)[1:]
    r = int(norm[0:2], 16)
    g = int(norm[2:4], 16)
    b = int(norm[4:6], 16)
    return r, g, b


def rgb_to_hex(r, g, b):
    """Convert (r, g, b) integers to #RRGGBB uppercase string."""
    r = max(0, min(255, int(round(r))))
    g = max(0, min(255, int(round(g))))
    b = max(0, min(255, int(round(b))))
    return u'#{0:02X}{1:02X}{2:02X}'.format(r, g, b)


def hsv_to_rgb(h, s, v):
    """Convert HSV (0..1 floats) to (r, g, b) ints (0-255)."""
    if s == 0.0:
        val = int(round(v * 255))
        return val, val, val
    i = int(h * 6.0)
    f = (h * 6.0) - i
    p = v * (1.0 - s)
    q = v * (1.0 - s * f)
    t = v * (1.0 - s * (1.0 - f))
    i = i % 6
    if i == 0:
        r, g, b = v, t, p
    elif i == 1:
        r, g, b = q, v, p
    elif i == 2:
        r, g, b = p, v, t
    elif i == 3:
        r, g, b = p, q, v
    elif i == 4:
        r, g, b = t, p, v
    else:
        r, g, b = v, p, q
    return int(round(r * 255)), int(round(g * 255)), int(round(b * 255))


def interpolate_color(hex_start, hex_end, factor):
    """Linearly interpolate between two hex colours with factor in [0.0, 1.0]."""
    factor = max(0.0, min(1.0, float(factor)))
    r1, g1, b1 = hex_to_rgb(hex_start)
    r2, g2, b2 = hex_to_rgb(hex_end)
    r = r1 + (r2 - r1) * factor
    g = g1 + (g2 - g1) * factor
    b = b1 + (b2 - b1) * factor
    return rgb_to_hex(r, g, b)


# =============================================================================
# PALETTE GENERATION
# =============================================================================

def generate_random_palette(count, seed=DEFAULT_SEED):
    """Generate count visually distinct, reproducible colours using fixed seed."""
    if count <= 0:
        return []
    # Use golden ratio hue distribution for maximum contrast
    golden_ratio = 0.618033988749895
    rng = random.Random(seed)
    base_hue = rng.random()
    palette = []
    for i in range(count):
        hue = (base_hue + i * golden_ratio) % 1.0
        # Varied saturation and value to prevent washed out or muddy tones
        sat = 0.65 + (i % 3) * 0.10
        val = 0.85 - (i % 2) * 0.10
        r, g, b = hsv_to_rgb(hue, sat, val)
        palette.append(rgb_to_hex(r, g, b))
    return palette


def generate_gradient_palette(count, start_hex=DEFAULT_GRADIENT_START, end_hex=DEFAULT_GRADIENT_END):
    """Generate count colours interpolated between start_hex and end_hex."""
    if count <= 0:
        return []
    if count == 1:
        return [normalize_hex(start_hex)]
    start = normalize_hex(start_hex)
    end = normalize_hex(end_hex)
    palette = []
    step = 1.0 / float(count - 1)
    for i in range(count):
        palette.append(interpolate_color(start, end, i * step))
    return palette


# =============================================================================
# DISTINCT VALUES & COLOR ASSIGNMENT
# =============================================================================

def build_distinct_values_list(rows, column_id, specs=None):
    """Return distinct display values, natural-sorted with (blank) first, plus counts and raw values.

    Returns list of dicts:
      [{'value': display_str, 'count': n, 'raw': raw_val_or_none, 'is_blank': bool}, ...]
    """
    counts = {}
    raw_map = {}
    spec = None
    if specs:
        for s in specs:
            if dl_logic.column_id(s) == column_id:
                spec = s
                break

    for row in rows:
        val = dl_logic.cell_text(row, column_id)
        if not val or val == dl_logic.BLANK:
            display_val = dl_logic.BLANK
            raw_val = None
        else:
            display_val = val
            cell = row.get('cells', {}).get(column_id, {})
            raw_val = cell.get('raw')
        counts[display_val] = counts.get(display_val, 0) + 1
        if display_val not in raw_map and raw_val is not None:
            raw_map[display_val] = raw_val

    # Distinct values with data_link_logic natural sort, (blank) first
    all_values = set(counts.keys())
    has_blank = dl_logic.BLANK in all_values
    non_blank = [v for v in all_values if v != dl_logic.BLANK]
    sorted_values = sorted(non_blank, key=lambda v: (dl_logic._natural_key(v), v))
    ordered_values = ([dl_logic.BLANK] if has_blank else []) + sorted_values

    result = []
    for val in ordered_values:
        result.append({
            'value': val,
            'count': counts.get(val, 0),
            'raw': raw_map.get(val),
            'is_blank': val == dl_logic.BLANK
        })
    return result


def assign_colors(distinct_items, scheme=u'random', start_hex=DEFAULT_GRADIENT_START,
                  end_hex=DEFAULT_GRADIENT_END, seed=DEFAULT_SEED, custom_map=None):
    """Assign colors to distinct items based on chosen scheme.

    Scheme options:
      - 'random': stable seed-based palette.
      - 'gradient': two-color gradient. For numeric columns, sorted by raw numeric value.
      - 'custom': uses custom_map (value -> hex), falling back to random palette.

    Returns list of dicts:
      [{'value': str, 'count': int, 'color': '#RRGGBB', 'raw': raw}, ...]
    """
    if not distinct_items:
        return []

    count = len(distinct_items)
    custom_map = custom_map or {}

    if scheme == u'gradient':
        # Check if items have numeric raw values
        has_numeric = any(item.get('raw') is not None and isinstance(item.get('raw'), (int, float)) and not isinstance(item.get('raw'), bool)
                          for item in distinct_items)
        if has_numeric:
            # Sort non-blank items by raw numeric value
            blanks = [it for it in distinct_items if it.get('is_blank')]
            non_blanks = [it for it in distinct_items if not it.get('is_blank')]

            def _num_key(it):
                r = it.get('raw')
                if isinstance(r, (int, float)) and not isinstance(r, bool):
                    return (0, float(r))
                return (1, dl_logic._natural_key(it.get('value', u'')))

            sorted_non_blanks = sorted(non_blanks, key=_num_key)
            grad_palette = generate_gradient_palette(len(sorted_non_blanks), start_hex, end_hex)
            assigned = []
            for b in blanks:
                assigned.append({
                    'value': b['value'],
                    'count': b['count'],
                    'color': BLANK_COLOR,
                    'raw': b.get('raw')
                })
            for it, color in zip(sorted_non_blanks, grad_palette):
                assigned.append({
                    'value': it['value'],
                    'count': it['count'],
                    'color': color,
                    'raw': it.get('raw')
                })
            return assigned
        else:
            grad_palette = generate_gradient_palette(count, start_hex, end_hex)
            assigned = []
            for it, color in zip(distinct_items, grad_palette):
                c = BLANK_COLOR if it.get('is_blank') else color
                assigned.append({
                    'value': it['value'],
                    'count': it['count'],
                    'color': c,
                    'raw': it.get('raw')
                })
            return assigned

    elif scheme == u'custom':
        assigned = []
        rand_palette = generate_random_palette(count, seed)
        for i, it in enumerate(distinct_items):
            val = it['value']
            if val in custom_map:
                color = normalize_hex(custom_map[val])
            elif it.get('is_blank'):
                color = BLANK_COLOR
            else:
                color = rand_palette[i]
            assigned.append({
                'value': val,
                'count': it['count'],
                'color': color,
                'raw': it.get('raw')
            })
        return assigned

    else:
        # Default 'random' scheme
        rand_palette = generate_random_palette(count, seed)
        assigned = []
        for i, it in enumerate(distinct_items):
            color = BLANK_COLOR if it.get('is_blank') else rand_palette[i]
            assigned.append({
                'value': it['value'],
                'count': it['count'],
                'color': color,
                'raw': it.get('raw')
            })
        return assigned


# =============================================================================
# PERSISTENT OVERRIDE TRACKING (%APPDATA%\Bainona\smart_filter\visualize.json)
# =============================================================================

def get_visualize_storage_path():
    appdata = os.environ.get('APPDATA')
    if not appdata:
        appdata = os.path.expanduser('~')
    folder = os.path.join(appdata, 'Bainona', 'smart_filter')
    if not os.path.exists(folder):
        try:
            os.makedirs(folder)
        except Exception:
            pass
    return os.path.join(folder, 'visualize.json')


def load_visualize_records(file_path=None):
    """Load dictionary of view overrides from visualize.json.

    Structure:
      {
        "views": {
          "<view_id_str>": [element_id_int, ...]
        }
      }
    """
    path = file_path or get_visualize_storage_path()
    if not os.path.exists(path):
        return {'views': {}}
    try:
        with io.open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            if isinstance(data, dict) and 'views' in data:
                return data
            elif isinstance(data, dict):
                return {'views': data}
    except Exception:
        pass
    return {'views': {}}


def save_visualize_records(records, file_path=None):
    """Atomically save visualize records dict to visualize.json."""
    path = file_path or get_visualize_storage_path()
    directory = os.path.dirname(path)
    if directory and not os.path.exists(directory):
        try:
            os.makedirs(directory)
        except Exception:
            pass

    tf = tempfile.NamedTemporaryFile('w', dir=directory, delete=False, encoding='utf-8')
    temp_path = tf.name
    try:
        content = json.dumps(records, indent=2, ensure_ascii=False)
        tf.write(content)
        tf.close()
        if os.path.exists(path):
            os.remove(path)
        os.rename(temp_path, path)
        return True
    except Exception:
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except Exception:
            pass
        return False


def record_view_overrides(view_id_str, element_id_ints, file_path=None):
    """Record element IDs coloured in view_id_str."""
    records = load_visualize_records(file_path)
    views = records.setdefault('views', {})
    existing = set(views.get(view_id_str, []))
    existing.update(element_id_ints)
    views[view_id_str] = sorted(list(existing))
    save_visualize_records(records, file_path)


def clear_view_overrides(view_id_strs=None, file_path=None):
    """Remove recorded element IDs for given view_id_strs (or all if None).

    Returns dict of {view_id_str: [cleared_element_id_ints]}.
    """
    records = load_visualize_records(file_path)
    views = records.get('views', {})
    cleared = {}
    if view_id_strs is None:
        cleared = dict(views)
        records['views'] = {}
    else:
        for vid in view_id_strs:
            vid_str = _text(vid)
            if vid_str in views:
                cleared[vid_str] = views.pop(vid_str)
    save_visualize_records(records, file_path)
    return cleared
