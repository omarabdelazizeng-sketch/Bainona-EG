# -*- coding: utf-8 -*-
"""Detached decisions for View Manager's template and range workspaces.

No Revit/WPF imports. Range elevations and offsets use internal feet; the UI
adapter alone formats/parses project units or millimetres.
"""
import math

from bainona.name_tokens import revit_name_error

try:
    text_type = unicode
except NameError:
    text_type = str

PLAN_TYPES = ('FloorPlan', 'CeilingPlan', 'EngineeringPlan', 'AreaPlan')
FILTER_MODES = ('Add only missing', 'Add and overwrite same filter', 'Replace all')
TRANSFER_KEYS = ('categories', 'filters', 'links', 'range', 'detail', 'scale', 'style')
PLANES = ('Top', 'Cut', 'Bottom', 'Depth')


def ranges_equal(actual, expected, tolerance=1e-7):
    return all(actual[p][0] == expected[p][0] and
               abs(actual[p][1] - expected[p][1]) <= tolerance for p in PLANES)


def name_error(name, occupied=()):
    error = revit_name_error(name)
    if error:
        return error
    if text_type(name).strip() != name:
        return 'Name cannot start or end with whitespace.'
    if name.lower() in set(text_type(n).lower() for n in occupied):
        return 'Name already exists.'
    return ''


def unique_name(base, occupied):
    error = revit_name_error(base)
    if error:
        raise ValueError(error)
    base = base.strip()
    names = set(text_type(n).lower() for n in occupied)
    candidate, index = base, 2
    while candidate.lower() in names:
        candidate = u'{0} ({1})'.format(base, index)
        index += 1
    return candidate


def scale_value(text):
    text = text_type(text).strip()
    if text.startswith('1:'):
        text = text[2:].strip()
    if not text.isdigit() or not 1 <= int(text) <= 24000:
        raise ValueError('Scale must be a whole number from 1 to 24000 (or 1:N).')
    return int(text)


def compatible(source, target):
    # Revit ViewType distinguishes floor, structural and reflected plans.
    # Do not infer compatibility from the broad "plan" UI label.
    return source['type'] == target['type'] and source['id'] != target['id']


def filter_plan(source_ids, target_ids, mode):
    if mode not in FILTER_MODES:
        raise ValueError('Unknown filter mode.')
    source_ids, target_ids = list(source_ids), list(target_ids)
    existing = set(target_ids)
    return {
        'remove': target_ids if mode == FILTER_MODES[2] else [],
        'add': source_ids if mode == FILTER_MODES[2] else [i for i in source_ids if i not in existing],
        'copy': [i for i in source_ids if mode != FILTER_MODES[0] or i not in existing],
    }


def transfer_plan(source, target, options, mode=FILTER_MODES[0]):
    """Return explicit operations, preview text, and blocking reasons per target.

    Snapshots carry id/type, filter ids, scalar display values, category/link
    counts and capabilities. 'Write' means a setter will run, even if unchanged.
    """
    errors, lines, operations = [], [], {}
    if not compatible(source, target):
        errors.append('Choose a different template of the same view type family.')
    for key in TRANSFER_KEYS:
        if not options.get(key):
            continue
        if not source.get('can_' + key, True) or not target.get('can_' + key, True):
            errors.append('{0} is unavailable for this source/target.'.format(key))
            continue
        if key == 'range' and (source['type'] not in PLAN_TYPES or target['type'] not in PLAN_TYPES):
            errors.append('View range requires plan templates.')
        elif key == 'filters':
            plan = filter_plan(source.get('filters', []), target.get('filters', []), mode)
            operations[key] = plan
            lines.append('Filters: remove {0}, add {1}, copy settings {2} ({3})'.format(
                len(plan['remove']), len(plan['add']), len(plan['copy']), mode))
        elif key in ('categories', 'links'):
            count = source.get(key + '_count', 0)
            operations[key] = count
            lines.append('Write {0}: {1}'.format(key, count))
        else:
            operations[key] = source.get(key)
            lines.append(u'{0}: {1} -> {2}'.format(key, target.get(key, ''), source.get(key, 'source range')))
    if not operations and not errors:
        errors.append('Select at least one setting to copy.')
    return {'operations': operations, 'preview': lines, 'errors': errors}


def resolve_plane(level, offset, levels, current=None, plane='Top'):
    if offset is None:
        raise ValueError('Enter an offset.')
    offset = float(offset)
    if math.isnan(offset) or math.isinf(offset):
        raise ValueError('Offset must be finite.')
    if level == 'Unlimited':
        if plane == 'Cut':
            raise ValueError('Cut plane cannot be unlimited.')
        return float('inf') if plane == 'Top' else -float('inf')
    if level == 'Current':
        if current is None:
            raise ValueError('No associated level; choose an explicit level.')
        elevation = current
    elif level in ('Level above', 'Level below'):
        if current is None:
            raise ValueError('Relative adjacent levels need an associated level; choose an explicit level.')
        candidates = [z for z in levels.values() if (z > current if level == 'Level above' else z < current)]
        if not candidates:
            raise ValueError('No {0}; choose an explicit level.'.format(level.lower()))
        elevation = min(candidates) if level == 'Level above' else max(candidates)
    elif level in levels:
        elevation = levels[level]
    else:
        raise ValueError('Choose an existing level.')
    return elevation + offset


def validate_range(planes, levels, current=None, reflected=False):
    errors, heights = [], {}
    for plane in PLANES:
        try:
            level, offset = planes[plane]
            if reflected and plane == 'Depth' and level == 'Unlimited':
                heights[plane] = float('inf')
            else:
                heights[plane] = resolve_plane(level, offset, levels, current, plane)
        except (ValueError, TypeError, KeyError) as ex:
            errors.append('{0}: {1}'.format(plane, ex))
    if errors:
        return errors
    if heights['Cut'] > heights['Top'] + 1e-8:
        errors.append('Cut plane is above Top.')
    if heights['Bottom'] > heights['Cut'] + 1e-8:
        errors.append('Bottom is above Cut plane.')
    # Reflected ceiling plans look upward: Revit requires depth above Top.
    if reflected:
        if heights['Depth'] < heights['Top'] - 1e-8:
            errors.append('Upward plan View depth is below Top.')
    elif heights['Depth'] > heights['Bottom'] + 1e-8:
        errors.append('View depth is above Bottom.')
    return errors
