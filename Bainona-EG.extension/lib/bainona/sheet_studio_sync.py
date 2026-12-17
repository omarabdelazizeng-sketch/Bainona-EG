# -*- coding: utf-8 -*-
"""Revit-free Sheet Studio logic: Excel link diff and rename preview.

No Revit, WPF or package imports; runs under IronPython 2.7 and CPython 3.
"""
from bainona.name_tokens import revit_name_error
from bainona.sheet_studio_logic import hidden_characters, natural_sort_key

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)


def normalise_number(value):
    """Cell value -> stripped unicode. Whole floats lose '.0'; text keeps zeros."""
    if value is None or isinstance(value, bool):
        return u'' if value is None else text_type(value)
    if isinstance(value, float):
        if value == value and value not in (float('inf'), float('-inf')) and value == int(value):
            return text_type(int(value))
        return text_type(repr(value))
    if not isinstance(value, string_types):
        value = text_type(value)
    return text_type(value).strip()


def _header_key(header):
    return normalise_number(header).lower()


def _cell(row, header, headers):
    """Read a cell by its mapped header; exact first, then trimmed/case-blind."""
    if header in row:
        return row[header]
    actual = headers.get(_header_key(header))
    return row.get(actual) if actual is not None else None


def _is_blank_row(row):
    return all(normalise_number(v) == u'' for k, v in row.items() if k != '_row')


def diff_excel_rows(excel_rows, sheets, mapping):
    """Compare linked Excel rows with model sheets.

    A row with a hidden Sheet ID (mapping 'unique_id') matches that sheet even
    if its number changed; an unknown ID is a problem, never a new sheet. Rows
    with a blank ID match by number, or by (collection, number) when mapping
    has 'collection'. Never produces deletes or clears: sheets absent from Excel are reported in
    `missing`, and a blank Excel cell is ignored rather than treated as a change.
    """
    result = {'new': [], 'changed': [], 'missing': [], 'problems': [], 'unchanged_count': 0}
    number_header = mapping.get('number')
    headers = {}
    for row in excel_rows:  # before dropping blank rows: a column can exist with every cell empty
        for key in row:
            if key != '_row':
                headers.setdefault(_header_key(key), key)
    rows = [r for r in excel_rows if not _is_blank_row(r)]
    if number_header is None or _header_key(number_header) not in headers:
        result['problems'].append({'row': None, 'number': u'', 'message': u'Sheet number column "{0}" was not found in the Excel file.'.format(normalise_number(number_header))})
        return result

    use_coll = 'collection' in mapping
    if use_coll and _header_key(mapping['collection']) not in headers:
        # A missing column is not a blank collection: matching on it would create duplicates.
        result['problems'].append({'row': None, 'number': u'', 'message': u'Sheet collection column "{0}" was not found in the Excel file.'.format(normalise_number(mapping['collection']))})
        return result
    uid_header = mapping.get('unique_id')
    has_uid = uid_header is not None and _header_key(uid_header) in headers

    def value(row, field):
        return normalise_number(_cell(row, mapping[field], headers))

    def sheet_key(sheet):
        coll = normalise_number(sheet.get('collection')) if use_coll else u''
        return (coll, normalise_number(sheet.get('number')))

    def label(key):
        return u'{0} / {1}'.format(key[0], key[1]) if use_coll else key[1]

    def tagged(item, key):
        item['number'] = key[1]
        if use_coll:
            item['collection'] = key[0]
        return item

    def problem(row, key, message):
        result['problems'].append(tagged({'row': row.get('_row'), 'message': message}, key))

    def changes_for(row, sheet, fields):
        found = []
        for field in fields:
            new, old = value(row, field), normalise_number(sheet.get(field))
            if new != u'' and new != old:
                found.append((field, old, new))
        return found

    def singles(groups, what):
        """Report every copy of a repeated key/ID; return {key: (row, rkey)}."""
        out = {}
        for gkey, copies in groups.items():
            if len(copies) == 1:
                out[gkey] = copies[0]
                continue
            rows_text = u', '.join(text_type(c[0].get('_row')) for c in copies)
            for row, rkey in copies:
                shown = label(rkey) if what == 'Sheet number' else gkey
                problem(row, rkey, u'{0} "{1}" appears {2} times in Excel (rows {3}); none applied.'.format(
                    what, shown, len(copies), rows_text))
        return out

    by_uid, by_key = {}, {}
    for row in rows:
        uid = normalise_number(_cell(row, uid_header, headers)) if has_uid else u''
        rkey = (value(row, 'collection') if use_coll else u'', value(row, 'number'))
        if uid:
            by_uid.setdefault(uid, []).append((row, rkey))
        elif rkey[1] == u'':
            problem(row, rkey, u'Sheet number is blank; row skipped.')
        else:
            by_key.setdefault(rkey, []).append((row, rkey))

    sheets_by_key, sheets_by_uid = {}, {}
    for sheet in sheets:
        sheets_by_key.setdefault(sheet_key(sheet), []).append(sheet)
        uid = normalise_number(sheet.get('unique_id'))
        if uid:
            sheets_by_uid[uid] = sheet

    # Sheets whose ID appears in Excel at all (even on rejected duplicate rows) are present, not missing.
    present = set(sheets_by_uid[u].get('id') for u in by_uid if u in sheets_by_uid)
    claimed = {}        # sheet id -> final key; a sheet matched by ID is never matched by number
    targets = {}        # final key -> rows that would give a sheet that key (new or renumbered)
    pending = []        # (row, sheet or None, final key)
    for uid, (row, rkey) in singles(by_uid, 'Sheet ID').items():
        sheet = sheets_by_uid.get(uid)
        if sheet is None:
            problem(row, rkey, u'Sheet ID not found in this model (deleted, or file from another model); row skipped.')
            continue
        old = sheet_key(sheet)
        final = (rkey[0] or old[0], rkey[1] or old[1])
        claimed[sheet.get('id')] = final
        if final != old:
            if any(s.get('id') != sheet.get('id') for s in sheets_by_key.get(final, [])):
                problem(row, final, u'Sheet number "{0}" is already used by another sheet; row skipped.'.format(label(final)))
                continue
            targets.setdefault(final, []).append(row)
        pending.append((row, sheet, final))

    for key, (row, rkey) in singles(by_key, 'Sheet number').items():
        matches = sheets_by_key.get(key, [])
        if any(s.get('id') in claimed for s in matches):
            problem(row, key, u'Sheet number "{0}" is already used by another sheet (matched by its Sheet ID); row skipped.'.format(label(key)))
        elif len(matches) > 1:
            problem(row, key, u'{0} sheets in the model have number "{1}"; row skipped.'.format(len(matches), label(key)))
        elif matches:
            pending.append((row, matches[0], key))
        else:
            targets.setdefault(key, []).append(row)
            pending.append((row, None, key))

    clashing = set()
    for key, owners in targets.items():
        if len(owners) > 1:
            rows_text = u', '.join(text_type(r.get('_row')) for r in owners)
            for row in owners:
                clashing.add(id(row))
                problem(row, key, u'Sheet number "{0}" would be given to {1} rows (rows {2}); none applied.'.format(
                    label(key), len(owners), rows_text))

    value_fields = [f for f in mapping if f not in ('number', 'collection', 'unique_id')]
    for row, sheet, key in pending:
        if id(row) in clashing:
            continue
        if sheet is None:
            values = dict((f, value(row, f)) for f in mapping
                          if f not in ('number', 'unique_id') and value(row, f) != u'')
            result['new'].append(tagged({'row': row.get('_row'), 'values': values}, key))
            continue
        # Only an ID match can change the number/collection; a number match is key-equal.
        fields = [f for f in mapping if f != 'unique_id'] if sheet.get('id') in claimed else value_fields
        changes = changes_for(row, sheet, fields)
        if changes:
            result['changed'].append(tagged({'row': row.get('_row'), 'id': sheet.get('id'), 'changes': changes}, key))
        else:
            result['unchanged_count'] += 1

    for key, matches in sheets_by_key.items():
        if key in by_key:
            continue
        for sheet in matches:
            if sheet.get('id') not in claimed and sheet.get('id') not in present:
                item = {'id': sheet.get('id'), 'number': sheet.get('number'), 'name': sheet.get('name')}
                if use_coll:
                    item['collection'] = sheet.get('collection')
                result['missing'].append(item)

    def order(item):
        return (natural_sort_key(item.get('collection', u'')), natural_sort_key(item['number']))
    for key in ('new', 'changed', 'missing'):
        result[key].sort(key=order)
    result['problems'].sort(key=lambda item: (order(item), item['row'] or 0))
    return result


def _renamed(old, mode, text, find, replace):
    if mode == 'prefix':
        return text + old
    if mode == 'suffix':
        return old + text
    if mode == 'replace':
        return old.replace(find, replace) if find else old
    if mode == 'set':
        return text
    raise ValueError(u'Unknown rename mode: {0}'.format(mode))


def rename_preview(items, field, mode, text, find=u'', replace=u'', other_numbers=()):
    """Preview a bulk rename of sheet numbers or names.

    Status per item: 'ok', 'unchanged', 'empty', 'hidden', 'invalid'
    (characters Revit refuses), or 'duplicate' (numbers only: two results
    equal, or equal to a sheet number outside `items`). Comparison uses the
    stripped result, matching the writer's whitespace cleanup.
    """
    if field not in ('number', 'name'):
        raise ValueError(u'Unknown field: {0}'.format(field))
    text, find, replace = (normalise_text(v) for v in (text, find, replace))
    out = []
    for item in items:
        old = normalise_text(item.get(field))
        out.append({'id': item.get('id'), 'old': old, 'new': _renamed(old, mode, text, find, replace), 'status': 'ok'})
    counts = {}
    if field == 'number':
        for entry in out:
            key = entry['new'].strip()
            counts[key] = counts.get(key, 0) + 1
    others = set(normalise_text(n).strip() for n in other_numbers)
    label = 'Sheet number' if field == 'number' else 'Sheet name'
    for entry in out:
        new = entry['new']
        if new == entry['old']:
            entry['status'] = 'unchanged'
        elif not new.strip():
            entry['status'] = 'empty'
        elif hidden_characters(new):
            entry['status'] = 'hidden'
        elif revit_name_error(new, allow_blank=True, field=label):
            entry['status'] = 'invalid'
        elif field == 'number' and (counts[new.strip()] > 1 or new.strip() in others):
            entry['status'] = 'duplicate'
    return out


def normalise_text(value):
    """Unicode without stripping (rename keeps user spacing until the writer)."""
    return u'' if value is None else text_type(value)
