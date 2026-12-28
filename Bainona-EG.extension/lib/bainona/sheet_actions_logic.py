# -*- coding: utf-8 -*-
"""Pure planning for the Sheet Studio toolbar: new, duplicate, rename, revisions.

No Revit, no WPF. The dialogs and the writers call the SAME functions (the
writer with rows read again from the model), so a preview and its write can
never judge a number differently. Number checks are Sheet Collection aware:
with collections, (collection id, number) must be unique, not the number alone.
"""
import re

from bainona.name_tokens import modify_names
from bainona.new_sheets import validate_planned_rows
from bainona.sheet_studio_logic import validate_sheet_edits

try:
    text_type = unicode
except NameError:
    text_type = str

RENAME_MODES = ('prefix', 'suffix', 'replace', 'set')


def _text(value):
    return u'' if value is None else text_type(value)


def increment_number(value, offset=1):
    """Raise the trailing digits, keeping their width; without digits append the offset."""
    value = _text(value)
    match = re.match(u'^(.*?)([0-9]+)$', value)
    if match:
        return u'{0}{1:0{2}d}'.format(match.group(1), int(match.group(2)) + offset, len(match.group(2)))
    return u'{0}{1}'.format(value, offset)


def _with_reasons(planned, existing_rows, has_collections, check_names=True):
    validate_planned_rows(planned, existing_rows, has_collections)
    for item in planned:
        item['reason'] = u' '.join(_text(p) for p in item.pop('problems')
                                   if check_names or not p.startswith('Sheet name'))
    return planned


def plan_new(start, count, name, existing_rows, has_collections):
    """[{'number', 'name', 'collection_id', 'reason'}]; reason is empty when the sheet can be made.

    New sheets belong to no Sheet Collection, so only such sheets can clash.
    """
    start, name = _text(start).strip(), _text(name).strip()
    planned = [{'number': increment_number(start, index) if start else u'', 'name': name, 'collection_id': -1}
               for index in range(int(count))]
    return _with_reasons(planned, existing_rows, has_collections)


def plan_duplicates(rows, copies, suffix, existing_rows, has_collections):
    """One entry per copy, in row order. Copies stay in the source's Sheet Collection."""
    planned = []
    for row in rows:
        for index in range(int(copies)):
            number = _text(row.get('number')) + _text(suffix) + (u'-{0}'.format(index + 1) if index else u'')
            planned.append({'source_id': row['id'], 'number': number.strip(), 'name': _text(row.get('name')),
                            'collection_id': row.get('collection_id', -1)})
    # The name is the source's own: an odd legacy name must not stop the copy.
    return _with_reasons(planned, existing_rows, has_collections, check_names=False)


def plan_rename(rows, all_rows, has_collections, field, mode, options, unticked=()):
    """Preview a bulk rename of sheet numbers or names.

    options: text (prefix / suffix / the 'set' template), find, replace,
    match_case, start, step, pad. 'set' accepts {Sheet Number}, {Sheet Name},
    {#} and any {parameter} in row['token_values'].
    Unticked rows keep their value: they take no counter number and their
    current number still counts as used.
    Status: 'ok' | 'unchanged' | 'blocked' (see reason) | 'skipped' (unticked).
    """
    if field not in ('number', 'name'):
        raise ValueError(u'Unknown field: {0}'.format(field))
    if mode not in RENAME_MODES:
        raise ValueError(u'Unknown rename mode: {0}'.format(mode))
    options = options or {}
    unticked = set(unticked)
    text = _text(options.get('text'))
    used = [row for row in rows if row['id'] not in unticked]
    if mode == 'replace':
        preview = modify_names(used, field, 'find_replace', {
            'find': options.get('find'), 'replace': options.get('replace'),
            'case_sensitive': bool(options.get('match_case'))})
    elif mode == 'set':
        preview = modify_names(used, field, 'tokens', {
            'template': text, 'start': options.get('start', 1), 'step': options.get('step', 1),
            'pad': options.get('pad', 0)})
    else:
        preview = modify_names(used, field, 'prefix_suffix', {mode: text})
    by_id, edits = {}, []
    for item in preview:
        new = item['new'].strip()
        entry = {'id': item['id'], 'old': item['old'], 'new': new, 'status': 'ok', 'reason': u''}
        if item['new'] == item['old'] and not (item['error'] and mode == 'set'):
            # An untouched legacy value is never an error, whatever it contains.
            # (In 'set' mode the error can be an unknown token, so it is shown.)
            entry['status'], entry['new'] = 'unchanged', item['old']
        elif item['error'] or not new:
            entry['status'], entry['reason'] = 'blocked', _text(item['error']) or u'The name would be empty.'
        else:
            edits.append({'id': item['id'], 'key': field, 'value': new})
        by_id[item['id']] = entry
    errors = validate_sheet_edits(all_rows, edits, has_collections, block_hidden=True)
    for edit in edits:
        reason = errors.get((edit['id'], field))
        if reason:
            by_id[edit['id']].update({'status': 'blocked', 'reason': reason})
    result = []
    for row in rows:
        old = _text(row.get(field))
        result.append(by_id.get(row['id']) or {'id': row['id'], 'old': old, 'new': old,
                                               'status': 'skipped', 'reason': u''})
    return result


def change_revisions(additional, cloud, add=(), remove=()):
    """This sheet's own 'additional' revisions after adding / removing only the given ones.

    A revision on a cloud is already on the sheet, so it is never added again.
    Every other revision of the sheet is kept.
    """
    return tuple(sorted((set(additional) | (set(add) - set(cloud))) - set(remove)))


def delete_effects(rows):
    """What happens to the views and schedules on each sheet when ALL these sheets are deleted.

    [{'number', 'name', 'unplaced': [names], 'elsewhere': [names]}]
    """
    deleting = set(row['id'] for row in rows)
    result = []
    for row in rows:
        effect = {'number': row.get('number', u''), 'name': row.get('name', u''), 'unplaced': [], 'elsewhere': []}
        for item in row.get('placed_contents', []):
            sheets = set(item.get('sheet_ids') or [row['id']])
            effect['unplaced' if sheets <= deleting else 'elsewhere'].append(item.get('label', u''))
        result.append(effect)
    return result
