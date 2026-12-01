# -*- coding: utf-8 -*-
"""Room Views' detached naming and geometry (feet, radians, no Revit imports)."""
import math

from bainona.name_tokens import render_tokens, revit_name_error, text_type

MM_PER_FOOT = 304.8
LABELS = {'Compass': ('N', 'E', 'S', 'W'),
          'Letters': ('A', 'B', 'C', 'D'), 'Numbers': ('1', '2', '3', '4')}
KINDS = ('callout', 'elevation', 'section')
DEFAULT_PATTERNS = {'callout': '{Number} - {Name} - Plan',
                    'elevation': '{Number} - {Name} - {Dir}',
                    'section': '{Number} - {Name} - Section {Dir}'}


CALLOUT_NAME_HINTS = ('callout', 'enlarged')


def callout_type_valid(choice, host_ids):
    """True when the callout type is valid for every host plan id given.

    choice.valid_hosts is the set of plan ids Revit accepts it for
    (ViewSection.IsViewFamilyTypeValidForCallout); None means unknown = accept.
    """
    if choice is None:
        return False
    valid = getattr(choice, 'valid_hosts', None)
    if valid is None:
        return True
    return all(h in valid for h in host_ids)


def default_callout_type(choices, host_ids, host_type_ids=()):
    """Pick the default callout type for the chosen host plans.

    Among the types valid for every host: a Floor Plan type named like
    'Callout'/'Enlarged', else a host plan's own type, else the first Floor
    Plan type, else the first Detail type. None when no type is valid.
    """
    valid = [c for c in choices if callout_type_valid(c, host_ids)]
    plans = [c for c in valid if getattr(c, 'family', None) == 'FloorPlan']
    for c in plans:
        name = text_type(getattr(c, 'type_name', None) or c.label).lower()
        if any(hint in name for hint in CALLOUT_NAME_HINTS):
            return c
    host_types = set(host_type_ids or ())
    for c in plans:
        if c.key in host_types:
            return c
    if plans:
        return plans[0]
    details = [c for c in valid if getattr(c, 'family', None) == 'Detail']
    return details[0] if details else None


def nonnegative_mm(value, label='Offset'):
    if value is None or isinstance(value, bool):
        raise ValueError('{0} must be a non-negative number in mm.'.format(label))
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        raise ValueError('{0} must be a non-negative number in mm.'.format(label))
    if math.isnan(result) or math.isinf(result) or result < 0:
        raise ValueError('{0} must be a finite non-negative number in mm.'.format(label))
    return result


def unique_name(desired, existing):
    """Return (resolved name, collision); include templates in existing."""
    used = set(text_type(n).lower() for n in existing)
    return _available_name(desired, used)


def _available_name(desired, used):
    if desired.lower() not in used:
        return desired, False
    number = 2
    while True:
        candidate = u'{0} ({1})'.format(desired, number)
        if candidate.lower() not in used:
            return candidate, True
        number += 1


def build_name(pattern, room, direction='', index=0):
    row = {'number': room.get('number', ''), 'name': room.get('name', ''),
           'token_values': {'Level': room.get('level', ''), 'Dir': direction}}
    name = render_tokens(pattern, row, index=index).strip()
    error = revit_name_error(name, field='View name')
    if error:
        raise ValueError(error)
    return name


def preview_names(rooms, settings, existing=()):
    """Room order, then kind, then direction; {#} counts all requested views."""
    used = set(text_type(n).lower() for n in existing)
    result = []
    labels = LABELS[settings.get('labels', 'Compass')]
    for room in rooms:
        directions = {'callout': [''],
                      'elevation': [labels[i] for i in settings.get('directions', [0, 1, 2, 3])],
                      'section': ['Long', 'Short']}
        for kind in KINDS:
            if not settings[kind]['enabled']:
                continue
            for direction in directions[kind]:
                raw = build_name(settings[kind]['pattern'], room, direction, len(result))
                name, collision = _available_name(raw, used)
                used.add(name.lower())
                result.append({'room_id': room['id'], 'kind': kind, 'dir': direction,
                               'requested': raw, 'name': name, 'collision': collision})
    return result


def longest_edge_angle(segments):
    """Segments are point lists; ties independent of boundary winding/order."""
    candidates = []
    for segment in segments:
        if len(segment) < 2:
            continue
        dx = segment[-1][0] - segment[0][0]
        dy = segment[-1][1] - segment[0][1]
        length = math.hypot(dx, dy)
        if length > 1e-8:
            angle = (math.atan2(dy, dx) + math.pi / 2) % math.pi - math.pi / 2
            candidates.append((round(length, 8), -abs(angle), angle))
    if not candidates:
        raise ValueError('Room has no usable boundary edge.')
    return max(candidates)[2]


def elevation_directions(segments, rotation=0.0, align='Project north'):
    """N/E/S/W clockwise. In room mode N is perpendicular to longest edge.

    Project north is model +Y (not true north). rotation is an extra CCW angle.
    """
    if align not in ('Project north', 'Longest edge'):
        raise ValueError('Unknown direction alignment.')
    angle = rotation + (longest_edge_angle(segments) if align == 'Longest edge' else 0.0)
    c, s = math.cos(angle), math.sin(angle)
    return [(-s, c), (c, s), (s, -c), (-c, -s)]


def crop_box(minimum, maximum, offset_mm):
    """Model-axis XY rectangle; input feet, output (minimum, maximum) feet."""
    if len(minimum) != 3 or len(maximum) != 3 or any(
            maximum[i] < minimum[i] for i in range(3)):
        raise ValueError('Invalid room bounding box.')
    pad = nonnegative_mm(offset_mm) / MM_PER_FOOT
    if maximum[0] <= minimum[0] or maximum[1] <= minimum[1]:
        raise ValueError('Room crop has zero width or height.')
    return ((minimum[0] - pad, minimum[1] - pad, minimum[2]),
            (maximum[0] + pad, maximum[1] + pad, maximum[2]))


def projected_extents(points, origin, axis):
    values = [(p[0] - origin[0]) * axis[0] +
              (p[1] - origin[1]) * axis[1] for p in points]
    if not values:
        raise ValueError('Room has no boundary points.')
    return min(values), max(values)


def section_box(points, origin, along, bottom, top, offset_mm):
    """Right-handed section frame; cut at room location, looking perpendicular.

    Full projected room extent plus offset supplies far depth beyond the cut.
    """
    pad = nonnegative_mm(offset_mm) / MM_PER_FOOT
    length = math.hypot(along[0], along[1])
    if length < 1e-8 or top <= bottom:
        raise ValueError('Invalid section axis or room height.')
    x = (along[0] / length, along[1] / length)
    z = (x[1], -x[0])
    left, right = projected_extents(points, origin, x)
    near, far = projected_extents(points, origin, z)
    if right - left < 1e-6 or far - near < 1e-6:
        raise ValueError('Room section has zero extent.')
    return {'x': (x[0], x[1], 0), 'y': (0, 0, 1), 'z': (z[0], z[1], 0),
            'min': (left - pad, bottom - origin[2] - pad, 0),
            'max': (right + pad, top - origin[2] + pad, far - near + pad)}
