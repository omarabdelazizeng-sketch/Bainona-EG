# -*- coding: utf-8 -*-
"""P7 literal text operations on detached loaded rows. No Revit/WPF access.

Preview reads staged text first; Stage uses the existing StagedEdits API and
retains its original raw/HasValue baseline, validation and Apply wire format.
"""
from bainona import data_link_logic as logic
from bainona import data_link_values as values

MATCHES = ('contains', 'exact', 'starts', 'ends', 'empty', 'not_empty')
ACTIONS = ('replace', 'prefix', 'suffix', 'clear', 'set')


def _comparison(value, case_sensitive):
    value = values.text(value)
    if case_sensitive:
        return value
    # Simple lowercase, never casefold/normalization. Keep one character per
    # character so match offsets still address the original Unicode string.
    # Expanding lowercase mappings (e.g. dotted capital I) stay literal.
    return u''.join(ch.lower() if len(ch.lower()) == 1 else ch for ch in value)


def column_reason(spec):
    if spec is None:
        return u'Excluded: row identity, not a parameter'
    storage = values.kind(spec)
    if storage != 'String':
        return u'Excluded: {0}; text operations require String storage'.format(storage or 'unsupported storage')
    return u''


def column_options(specs, column_ids):
    by_id = dict((logic.column_id(spec), spec) for spec in specs)
    result, seen = [], set()
    for col in column_ids:
        if col in seen:
            continue
        seen.add(col)
        spec = by_id.get(col)
        # Row identity fields are not offered as parameter columns.
        if spec is None and col in logic.FIXED_FIELDS + ('status',):
            continue
        reason = column_reason(spec)
        result.append(dict(id=col, label=logic.spec_label(spec) if spec else col,
                           eligible=not bool(reason), reason=reason or u'String · {0}'.format(spec['owner'])))
    return result


def _validate(match, action, needle):
    if match not in MATCHES or action not in ACTIONS:
        raise ValueError('Choose a match and an action')
    if match in ('contains', 'starts', 'ends') and not values.text(needle):
        raise ValueError('Enter Find text, or choose Is empty / Is not empty')


def transform(current, match, needle, action, replacement=u'', case_sensitive=False):
    """Return (matched, proposed text). All matching is literal, not regex.

    Empty means exactly zero characters (None displays empty); whitespace is
    text. Contains replaces non-overlapping occurrences, Starts/Ends replace
    just the matched edge. Exact/empty tests replace the whole value.
    Prefix/Suffix avoid adding an already present edge with the chosen case rule.
    """
    _validate(match, action, needle)
    current, needle, replacement = [values.text(v) for v in (current, needle, replacement)]
    haystack, target = [_comparison(v, case_sensitive) for v in (current, needle)]
    matched = {'contains': lambda: target in haystack,
               'exact': lambda: haystack == target,
               'starts': lambda: haystack.startswith(target),
               'ends': lambda: haystack.endswith(target),
               'empty': lambda: not current,
               'not_empty': lambda: bool(current)}[match]()
    if not matched:
        return False, current
    if action == 'clear':
        return True, u''
    if action == 'set':
        return True, replacement
    if action in ('prefix', 'suffix'):
        edge = _comparison(replacement, case_sensitive)
        present = haystack.startswith(edge) if action == 'prefix' else haystack.endswith(edge)
        return True, current if present else (replacement + current if action == 'prefix' else current + replacement)
    if match == 'contains':
        parts, start = [], 0
        while True:
            index = haystack.find(target, start)
            if index < 0:
                parts.append(current[start:])
                break
            parts.extend((current[start:index], replacement))
            start = index + len(needle)
        return True, u''.join(parts)
    if match == 'starts':
        return True, replacement + current[len(needle):]
    if match == 'ends':
        return True, current[:-len(needle)] + replacement
    return True, replacement


def current_text(staging, row, col):
    edit = staging.edits.get((row['unique_id'], col))
    return values.text(edit['text'] if edit else row['cells'][col].get('display'))


def _readonly(row, spec, cell):
    return (row.get('error') or (u'Linked element' if row.get('is_linked') else u'') or
            (u'New rows are review-only until Apply' if row.get('is_new') else u'') or
            spec.get('schedule_readonly') or
            (u'Read-only spatial information' if spec.get('spatial_readonly') else u'') or
            (cell.get('reason') or u'Read-only cell' if not cell.get('editable') else u''))


def preview(staging, rows, column_ids, match, needle=u'', action='replace', replacement=u'',
            case_sensitive=False, ticked_only=False, ticked_ids=()):
    """Scope is loaded rows, including search-hidden rows; zero ticks = zero.

    Non-text columns/cells and missing cells never acquire synthetic strings.
    Matched counts include readonly/non-clearable cells; every matched cell is
    listed with its outcome. All counts are cells except scoped_rows.
    """
    _validate(match, action, needle)
    counts = dict(scoped_rows=0, matched=0, will_change=0, readonly=0,
                  unchanged=0, cannot_clear=0, missing=0, excluded_cells=0)
    options = column_options(list(staging.specs.values()), column_ids)
    selected = [item['id'] for item in options if item['eligible']]
    if not selected:
        raise ValueError('Choose at least one String parameter column')
    result = dict(cells=[], counts=counts, excluded_columns=[item for item in options if not item['eligible']],
                  action=action)
    ticked, seen = set(ticked_ids), set()
    for row in rows:
        uid = row.get('unique_id')
        if not uid or uid in seen or (ticked_only and uid not in ticked):
            continue
        seen.add(uid)
        counts['scoped_rows'] += 1
        for col in selected:
            cell = row.get('cells', {}).get(col)
            if cell is None:
                counts['missing'] += 1
                continue
            if cell.get('storage') != 'String':
                counts['excluded_cells'] += 1
                continue
            spec = staging.specs[col]
            current = current_text(staging, row, col)
            matched, proposed = transform(current, match, needle, action, replacement, case_sensitive)
            if not matched:
                continue
            counts['matched'] += 1
            reason = _readonly(row, spec, cell)
            if reason:
                status = 'readonly'
            elif action == 'clear' and not cell.get('can_clear', False):
                status, reason = 'cannot_clear', u'This parameter does not support clearing'
            elif current == proposed:
                status, reason = 'unchanged', u'Already matches the proposed value'
            else:
                status, reason = 'change', u''
            counts['will_change' if status == 'change' else status] += 1
            result['cells'].append(dict(unique_id=uid, column_id=col,
                element=values.text(row.get('element_id') or uid), column=logic.spec_label(spec),
                current=current, new=proposed, status=status, reason=reason))
    return result


def stage_preview(result, staging):
    """Reject stale previews before any mutation, then validate once per batch."""
    changes = [record for record in result['cells'] if record['status'] == 'change']
    for record in changes:
        uid, col = record['unique_id'], record['column_id']
        row = staging.rows.get(uid, {})
        cell = row.get('cells', {}).get(col)
        spec = staging.specs.get(col)
        if (cell is None or column_reason(spec) or cell.get('storage') != 'String' or
                _readonly(row, spec, cell) or current_text(staging, row, col) != record['current'] or
                (result['action'] == 'clear' and not cell.get('can_clear', False))):
            raise ValueError('Preview is stale. Preview again before staging.')
    for record in changes:
        staging.stage(record['unique_id'], record['column_id'], record['new'], validate=False)
    staging.validate()
    return len(changes)
