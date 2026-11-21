# -*- coding: utf-8 -*-
"""Pure renumbering and ordering logic for Bainona Renumber.

Compatible with IronPython 2.7 (Revit 2022-2026) and CPython 3 (offline checks).
No Revit imports at module level so tests run offline without Revit or UI packages.
"""
import math
import unicodedata

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)

from bainona.name_tokens import TOKEN_PATTERN, render_tokens
from bainona.data_link_logic import _natural_key, _sort_key, cell_text


def _text(val):
    if val is None:
        return u''
    if isinstance(val, text_type):
        return val
    try:
        return text_type(val)
    except Exception:
        try:
            return unicode(str(val), 'utf-8', 'replace')
        except Exception:
            return text_type(str(val))


def _int_value(val, default=0):
    if val is None:
        return default
    try:
        return int(val)
    except (ValueError, TypeError):
        return default


# =============================================================================
# NUMBER BUILDER & FORMATTING
# =============================================================================

def validate_format_options(options):
    """Validate prefix, start, step, pad, suffix, token_pattern, separator.

    Raises ValueError on invalid options (e.g. negative start, zero step).
    """
    if not isinstance(options, dict):
        raise ValueError('Options must be a dictionary.')

    start = options.get('start', 1)
    try:
        start_int = int(start)
    except (ValueError, TypeError):
        raise ValueError('Start value must be an integer: {0!r}'.format(start))
    if start_int < 0:
        raise ValueError('Start value cannot be negative: {0}'.format(start_int))

    step = options.get('step', 1)
    try:
        step_int = int(step)
    except (ValueError, TypeError):
        raise ValueError('Step value must be an integer: {0!r}'.format(step))
    if step_int == 0:
        raise ValueError('Step cannot be zero.')

    pad = options.get('pad', 0)
    try:
        pad_int = int(pad)
    except (ValueError, TypeError):
        raise ValueError('Zero-pad width must be an integer: {0!r}'.format(pad))
    if pad_int < 0 or pad_int > 32:
        raise ValueError('Zero-pad width must be between 0 and 32: {0}'.format(pad_int))

    return {
        'prefix': _text(options.get('prefix', u'')),
        'suffix': _text(options.get('suffix', u'')),
        'start': start_int,
        'step': step_int,
        'pad': pad_int,
        'separator': _text(options.get('separator', u'')),
        'token_pattern': _text(options.get('token_pattern', u'')),
        'group_by': _text(options.get('group_by', u'')),
        'target_type': options.get('target_type', 'String'),
    }


def populate_row_tokens(row, extra_values=None):
    """Ensure row['token_values'] has friendly names for Level, Type, etc."""
    values = dict(row.get('token_values', {}))
    if extra_values:
        values.update(extra_values)

    if 'category' in row and 'Category' not in values:
        values['Category'] = _text(row['category'])
    if 'family' in row and 'Family' not in values:
        values['Family'] = _text(row['family'])
    if 'type' in row and 'Type' not in values:
        values['Type'] = _text(row['type'])
    if 'element_id' in row and 'ElementId' not in values:
        values['ElementId'] = _text(row['element_id'])

    # Expose cells by both spec key and clean param name
    cells = row.get('cells', {})
    for cell_key, cell in cells.items():
        disp = cell.get('display', u'')
        spec_id = cell_key.split('|')[0]
        values[spec_id] = disp
        name = cell.get('name')
        if name:
            values[name] = disp

    row_copy = dict(row)
    row_copy['token_values'] = values
    return row_copy


def format_number(row, counter, options):
    """Format single new value for row given current counter and options."""
    if counter < 0:
        raise ValueError('Counter value cannot be negative: {0}'.format(counter))

    target_type = options.get('target_type', 'String')
    pad = options.get('pad', 0)
    separator = options.get('separator', u'')
    prefix = options.get('prefix', u'')
    suffix = options.get('suffix', u'')
    token_pattern = options.get('token_pattern', u'')

    if target_type == 'Integer':
        # Integer target parameter: only integer values are valid
        return int(counter)

    num_str = _text(counter).zfill(pad) if pad > 0 else _text(counter)

    row_with_tokens = populate_row_tokens(row)

    # Render prefix if it contains braces
    prefix_str = render_tokens(prefix, row_with_tokens) if '{' in prefix else prefix

    # Render token pattern
    token_str = u''
    if token_pattern:
        token_str = render_tokens(token_pattern, row_with_tokens)

    # Render suffix if it contains braces
    suffix_str = render_tokens(suffix, row_with_tokens) if '{' in suffix else suffix

    if separator:
        parts = [p for p in (prefix_str, token_str, num_str, suffix_str) if p]
        return separator.join(parts)
    return prefix_str + token_str + num_str + suffix_str


def generate_sample(options, row=None, count=3):
    """Generate a sample string preview, e.g. 'D-L06-001, D-L06-002, …'."""
    opts = validate_format_options(options)
    sample_row = row or {
        'category': u'Doors',
        'type': u'Single-Flush 0915x2134mm',
        'family': u'Single-Flush',
        'token_values': {
            'Level': u'L06',
            'Type Mark': u'D01',
            'Mark': u'101',
        }
    }
    samples = []
    counter = opts['start']
    for _ in range(count):
        try:
            samples.append(format_number(sample_row, counter, opts))
            counter += opts['step']
            if counter < 0:
                break
        except Exception:
            break
    if not samples:
        return u''
    return u', '.join(_text(s) for s in samples) + u', \u2026'


def _row_group_key(row, group_by):
    if not group_by or group_by.lower() in ('none', ''):
        return None
    # Check token_values
    tv = row.get('token_values', {})
    if group_by in tv:
        return _text(tv[group_by])
    # Check fixed fields
    lower_k = group_by.lower()
    if lower_k in row:
        return _text(row[lower_k])
    # Check cells
    cells = row.get('cells', {})
    for ck, c in cells.items():
        if ck == group_by or ck.split('|')[0] == group_by or c.get('name') == group_by:
            return _text(c.get('display', u''))
    return u''


def render(rows_in_order, options):
    """Render new numbers for rows in order, applying group restart.

    Returns list of tuples: (unique_id, new_value)
    """
    opts = validate_format_options(options)
    group_by = opts.get('group_by')
    start = opts['start']
    step = opts['step']

    result = []
    current_counter = start
    current_group_val = None

    for i, row in enumerate(rows_in_order):
        uid = _text(row.get('unique_id', u''))
        if group_by and group_by.lower() not in ('none', ''):
            g_val = _row_group_key(row, group_by)
            if current_group_val is None or g_val != current_group_val:
                current_group_val = g_val
                current_counter = start
            elif i > 0:
                current_counter += step
        else:
            if i > 0:
                current_counter += step

        new_val = format_number(row, current_counter, opts)
        result.append((uid, new_val))

    return result


# =============================================================================
# ORDERING HELPERS
# =============================================================================

def _extract_coords(pt):
    """Convert (x, y), (x, y, z), dict or XYZ object to (x, y, z) floats."""
    if pt is None:
        return (0.0, 0.0, 0.0)
    if hasattr(pt, 'X') and hasattr(pt, 'Y'):
        return (float(pt.X), float(pt.Y), float(getattr(pt, 'Z', 0.0)))
    if isinstance(pt, dict):
        return (float(pt.get('x', pt.get('X', 0.0))),
                float(pt.get('y', pt.get('Y', 0.0))),
                float(pt.get('z', pt.get('Z', 0.0))))
    if isinstance(pt, (list, tuple)):
        x = float(pt[0]) if len(pt) > 0 else 0.0
        y = float(pt[1]) if len(pt) > 1 else 0.0
        z = float(pt[2]) if len(pt) > 2 else 0.0
        return (x, y, z)
    return (0.0, 0.0, 0.0)


def _dist_sq(p1, p2):
    dx = p1[0] - p2[0]
    dy = p1[1] - p2[1]
    dz = p1[2] - p2[2]
    return dx * dx + dy * dy + dz * dz


def _dist(p1, p2):
    return math.sqrt(_dist_sq(p1, p2))


def order_along_line(points, a, b, tolerance=None):
    """Order points along segment a->b by distance from a.

    `points` can be a list of (item, pt), list of pt, or dict {item: pt}.
    Filters elements whose point lies within tolerance band if tolerance is set.
    Returns list of items (or pts) ordered from a to b.
    """
    a_pt = _extract_coords(a)
    b_pt = _extract_coords(b)

    vx = b_pt[0] - a_pt[0]
    vy = b_pt[1] - a_pt[1]
    vz = b_pt[2] - a_pt[2]
    line_len_sq = vx * vx + vy * vy + vz * vz
    line_len = math.sqrt(line_len_sq)

    if isinstance(points, dict):
        entries = list(points.items())
    elif points and isinstance(points[0], (list, tuple)) and len(points[0]) == 2:
        entries = list(points)
    else:
        entries = [(p, p) for p in points]

    tol = float(tolerance) if tolerance is not None and float(tolerance) >= 0 else None

    scored = []
    for idx, (item, pt) in enumerate(entries):
        p_pt = _extract_coords(pt)
        if line_len <= 1e-9:
            # Degenerate line (a == b): sort by straight distance from a
            d = _dist(p_pt, a_pt)
            if tol is None or d <= tol:
                scored.append((d, 0.0, idx, item))
            continue

        # Vector AP
        apx = p_pt[0] - a_pt[0]
        apy = p_pt[1] - a_pt[1]
        apz = p_pt[2] - a_pt[2]

        # Projection parameter t on infinite line
        t = (apx * vx + apy * vy + apz * vz) / line_len_sq
        proj_x = a_pt[0] + t * vx
        proj_y = a_pt[1] + t * vy
        proj_z = a_pt[2] + t * vz
        proj_pt = (proj_x, proj_y, proj_z)

        perp_dist = _dist(p_pt, proj_pt)
        dist_from_a = t * line_len

        if tol is not None and perp_dist > tol:
            continue

        scored.append((dist_from_a, perp_dist, idx, item))

    scored.sort(key=lambda x: (x[0], x[1], x[2]))
    return [x[3] for x in scored]


def order_along_polyline(points, vertices, tolerance=None):
    """Order points along polyline vertices by cumulative distance from start.

    Filters points within tolerance of any segment if tolerance is provided.
    Returns list of items in order along the polyline.
    """
    if len(vertices) < 2:
        if len(vertices) == 1:
            return order_along_line(points, vertices[0], vertices[0], tolerance)
        return [p[0] if isinstance(p, (list, tuple)) and len(p) == 2 else p for p in points]

    v_pts = [_extract_coords(v) for v in vertices]
    segments = []
    cum_lens = [0.0]
    total_len = 0.0

    for i in range(len(v_pts) - 1):
        s_a = v_pts[i]
        s_b = v_pts[i + 1]
        slen = _dist(s_a, s_b)
        segments.append((s_a, s_b, slen))
        total_len += slen
        cum_lens.append(total_len)

    if isinstance(points, dict):
        entries = list(points.items())
    elif points and isinstance(points[0], (list, tuple)) and len(points[0]) == 2:
        entries = list(points)
    else:
        entries = [(p, p) for p in points]

    tol = float(tolerance) if tolerance is not None and float(tolerance) >= 0 else None
    scored = []

    for idx, (item, pt) in enumerate(entries):
        p_pt = _extract_coords(pt)
        best_seg_dist = None
        best_total_dist = None

        for s_idx, (s_a, s_b, slen) in enumerate(segments):
            if slen <= 1e-9:
                d = _dist(p_pt, s_a)
                p_dist = 0.0
            else:
                vx = s_b[0] - s_a[0]
                vy = s_b[1] - s_a[1]
                vz = s_b[2] - s_a[2]
                apx = p_pt[0] - s_a[0]
                apy = p_pt[1] - s_a[1]
                apz = p_pt[2] - s_a[2]
                t = (apx * vx + apy * vy + apz * vz) / (slen * slen)
                t_clamped = max(0.0, min(1.0, t))
                closest = (s_a[0] + t_clamped * vx,
                           s_a[1] + t_clamped * vy,
                           s_a[2] + t_clamped * vz)
                d = _dist(p_pt, closest)
                p_dist = t_clamped * slen

            if best_seg_dist is None or d < best_seg_dist:
                best_seg_dist = d
                best_total_dist = cum_lens[s_idx] + p_dist

        if tol is not None and best_seg_dist is not None and best_seg_dist > tol:
            continue

        scored.append((best_total_dist, best_seg_dist, idx, item))

    scored.sort(key=lambda x: (x[0], x[1], x[2]))
    return [x[3] for x in scored]


def order_automatic(rows, keys):
    """Natural sort by up to 3 columns. Blanks stay last.

    `keys` can be a list of column names/keys, or (column_name, descending) tuples.
    """
    if not keys:
        return list(rows)

    active_keys = keys[:3]

    def _row_val(row, k):
        if isinstance(k, (tuple, list)):
            k_name = k[0]
        else:
            k_name = k

        # Try cell_text or direct key
        text = cell_text(row, k_name)
        if text:
            return text
        tv = row.get('token_values', {})
        if k_name in tv:
            return _text(tv[k_name])
        if k_name in row:
            return _text(row[k_name])
        return u''

    # Python sort is stable: apply in reverse order of precedence
    sorted_rows = list(rows)
    for k in reversed(active_keys):
        desc = False
        k_name = k
        if isinstance(k, (tuple, list)):
            k_name = k[0]
            desc = bool(k[1]) if len(k) > 1 else False

        filled = []
        blanks = []
        for r in sorted_rows:
            v = _row_val(r, k_name)
            if v:
                filled.append((_natural_key(v), r))
            else:
                blanks.append(r)
        filled.sort(key=lambda x: x[0], reverse=desc)
        sorted_rows = [x[1] for x in filled] + blanks

    return sorted_rows


def keep_pick_order(ids):
    """Deduplicate elements while preserving the exact original pick order."""
    seen = set()
    ordered = []
    for item in ids:
        val = _text(item)
        if val not in seen:
            seen.add(val)
            ordered.append(item)
    return ordered


# =============================================================================
# CONFLICT CHECK
# =============================================================================

def check_conflicts(renumber_items, existing_items=None):
    """Detect internal duplicates and collisions with existing elements in category.

    renumber_items: list of dicts with {'unique_id', 'new_value', 'category_id'}
    existing_items: optional list of dicts with {'unique_id', 'current_value', 'category_id'}
                    for elements in the same category not being renumbered.

    Returns dict:
      'internal': {(category_id, new_value): [unique_id, ...]}
      'external': {(category_id, new_value): {'renumbered': [uid, ...], 'existing': [uid, ...]}}
      'has_conflicts': bool
    """
    internal_groups = {}
    for item in renumber_items:
        uid = _text(item.get('unique_id', u''))
        val = _text(item.get('new_value', u''))
        cat = _text(item.get('category_id', u''))
        if not val:
            continue
        key = (cat, val)
        internal_groups.setdefault(key, []).append(uid)

    internal_dups = {k: uids for k, uids in internal_groups.items() if len(uids) > 1}

    # External duplicates: collision with elements NOT being renumbered
    existing_groups = {}
    if existing_items:
        renumber_uids = set(_text(item.get('unique_id', u'')) for item in renumber_items)
        for item in existing_items:
            uid = _text(item.get('unique_id', u''))
            if uid in renumber_uids:
                continue
            val = _text(item.get('current_value', u''))
            cat = _text(item.get('category_id', u''))
            if not val:
                continue
            key = (cat, val)
            existing_groups.setdefault(key, []).append(uid)

    external_dups = {}
    for key, ren_uids in internal_groups.items():
        if key in existing_groups:
            external_dups[key] = {
                'renumbered': ren_uids,
                'existing': existing_groups[key],
            }

    has_conflicts = bool(internal_dups or external_dups)
    return {
        'internal': internal_dups,
        'external': external_dups,
        'has_conflicts': has_conflicts,
    }


def compute_row_status(unique_id, category_id, new_value, is_readonly=False,
                       checkout_status=None, conflicts=None):
    """Determine UI row status: 'OK', 'Duplicate', 'Read-only', or 'Owned by other user'."""
    if checkout_status in ('OwnedByOtherUser', 'owned_by_other_user', 'Owned by other user'):
        return 'Owned by other user'
    if is_readonly:
        return 'Read-only'

    if conflicts and new_value:
        key = (_text(category_id), _text(new_value))
        if key in conflicts.get('internal', {}) or key in conflicts.get('external', {}):
            return 'Duplicate'

    return 'OK'
