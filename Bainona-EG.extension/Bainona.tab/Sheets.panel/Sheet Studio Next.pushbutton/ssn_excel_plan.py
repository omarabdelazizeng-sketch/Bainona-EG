# -*- coding: utf-8 -*-
"""The sheet list as an Excel file and back. Pure Python: no Revit or WPF.

The file carries a hidden copy of what was exported. On import a cell counts as
edited only when it differs from that copy, so a file that is a week old never puts
back values that were changed in Revit since. A value changed in both places is for
a person to decide. Files from the earlier Sheet Studio have no such copy: there,
every difference is shown.
"""
import os
import re

from bainona.xlsx_core import WorksheetSpec, write_workbook
from ssn_link_reader import MAX_COLUMNS, Book, ReadError

try:
    text_type = unicode
except NameError:
    text_type = str

TAB, BASE = u'Sheets', u'_exported'
ID, KEYS = u'unique_id', u'_keys'
GREY = 9  # xlsx_core cell style: format Text, read-only.
WIDTHS = {'number': 18, 'name': 38, 'title_block': 34}
NOT_OURS = (u'This is not a sheet list exported by Sheet Studio, or its hidden row of column names is gone. Export the list '
            u'again. For a list of your own, use Excel > Link a workbook.')
READY, ASK, PROBLEM = 'ready', 'ask', 'problem'

# What an .xlsx cannot hold is left out by the writer (bainona.xlsx_core.escape_xml).
_NOT_IN_EXCEL = re.compile(u'[^\t\n\r\u0020-\uD7FF\uE000-\uFFFD]')


def plain(value):
    """A model value the way it comes back from Excel."""
    text = _NOT_IN_EXCEL.sub(u'', u'' if value is None else text_type(value))
    return text.replace(u'\r\n', u'\n').replace(u'\r', u'\n')


# ==================================================================== export
def build(columns, rows, title, now):
    """(worksheets, meta) for xlsx_core.

    columns: [{'key', 'label', 'readonly', 'options'}]; rows: [{'unique_id', 'values': {key: text},
    'readonly': set of keys}], in the order shown.
    """
    keys = [column['key'] for column in columns]
    grey = dict(((index + 1, place + 1), GREY)  # Row 0 is the row of keys, column 0 the id.
                for index, row in enumerate(rows) for place, key in enumerate(keys) if key in row['readonly'])
    values = [[row['unique_id']] + [row['values'].get(key, u'') for key in keys] for row in rows]
    sheet = WorksheetSpec(
        name=TAB, headers=[u'Id (do not change)'] + [column['label'] for column in columns],
        rows=[[KEYS] + keys] + values, hidden_rows=[0], cell_styles=grey, text_cells=True,
        column_widths=dict([(0, 6)] + [(place + 1, WIDTHS.get(key, 20)) for place, key in enumerate(keys)]),
        read_only_cols=set([0]) | set(place + 1 for place, column in enumerate(columns) if column['readonly']),
        validations=dict((place + 1, column['options']) for place, column in enumerate(columns)
                         if column['options'] and not column['readonly']))
    base = WorksheetSpec(name=BASE, headers=[ID] + keys, rows=values, hidden=True, freeze_header=False)
    return [sheet, base], {'schema_version': 2, 'model_title': title, 'export_time': now}


def write(path, columns, rows, title, now):
    """Write next to the target first: a failed export never damages the file that was there."""
    if len(columns) >= MAX_COLUMNS:
        raise ReadError(u'Too many columns: an exported list holds {0}. Hide some and export again.'.format(MAX_COLUMNS - 1))
    sheets, meta = build(columns, rows, title, now)
    temporary = path + u'.tmp'
    try:
        write_workbook(temporary, sheets, meta=meta)
    except Exception as ex:
        if os.path.isfile(temporary):
            os.remove(temporary)
        raise ReadError(u'The file could not be written: {0}'.format(ex))
    try:
        if os.path.isfile(path):
            os.remove(path)  # Fails while the file is open in Excel.
    except EnvironmentError:
        os.remove(temporary)
        raise ReadError(u'"{0}" could not be replaced. Close it in Excel, or choose another name.'.format(
            os.path.basename(path)))
    os.rename(temporary, path)


# ==================================================================== import
def _keyed(rows):
    """{unique id: {key: text}} of the hidden copy."""
    if not rows:
        return None
    keys = [value.strip() for value in rows[0][1]]
    if ID not in keys:
        return None
    place = keys.index(ID)
    return dict((values[place], dict((key, value) for key, value in zip(keys, values) if key and key != ID))
                for unused, values in rows[1:])


def _split(grid):
    """(row number of the labels, keys, labels, rows with sheets)."""
    marked = next((item for item in grid if any(value.strip() == KEYS for value in item[1])), None)
    if marked is None:
        raise ReadError(NOT_OURS)
    keys = [ID if value.strip() == KEYS else value.strip() for value in marked[1]]
    labels = grid[0][1]
    return keys, labels, [item for item in grid[1:] if item is not marked]


def read(path):
    """The file as {'keys', 'labels', 'rows': [(excel row, unique id, {key: text}, {key: text} or None)], 'has_base'}."""
    book = Book(path)
    grid = book.grid(TAB)
    if not grid:
        raise ReadError(NOT_OURS)
    keys, labels, found = _split(grid)
    twice = sorted(set(labels[place] or key for place, key in enumerate(keys) if key and keys.count(key) > 1))
    if twice:
        raise ReadError(u'This column is in the file twice: {0}. Delete one and import again.'.format(u', '.join(twice)))
    base = _keyed(book.grid(BASE)) if BASE in book.tabs else None
    meta = dict((values[0], values[1]) for unused, values in book.grid(u'_meta') or [])
    place = keys.index(ID)
    rows = []
    for number, values in found:
        unique_id = values[place].strip()
        rows.append((number, unique_id, dict((key, value) for key, value in zip(keys, values) if key and key != ID),
                     (base or {}).get(unique_id)))
    return {'keys': [key for key in keys if key and key != ID],
            'labels': dict((key, labels[index]) for index, key in enumerate(keys) if key),
            'rows': rows, 'has_base': base is not None,
            'title': meta.get(u'model_title', u''), 'exported': meta.get(u'export_time', u'')}


def with_aliases(data, aliases):
    """The earlier Sheet Studio wrote parameter keys for number, name and title block."""
    def renamed(values):
        return None if values is None else dict((aliases.get(key, key), value) for key, value in values.items())
    return dict(data, keys=[aliases.get(key, key) for key in data['keys']],
                labels=dict((aliases.get(key, key), label) for key, label in data['labels'].items()),
                rows=[(number, unique_id, renamed(values), renamed(base))
                      for number, unique_id, values, base in data['rows']])


def _edited(key, values, base):
    """True when this cell differs from what was exported; without a copy every cell may."""
    return base is None or key not in base or plain(values[key]) != plain(base[key])


def edited_keys(data):
    """Columns with at least one edited cell, in file order: these have to be read from the model."""
    return [key for key in data['keys'] if any(key in values and _edited(key, values, base)
                                               for unused, unused2, values, base in data['rows'])]


def compare(data, sheets, convert, known):
    """What the file asks for: [{'kind', 'tick', 'id', 'field', 'value', 'number', 'label', 'now', 'new', 'note'}].

    sheets: {unique id: {'id', 'number', 'values': {key: text}, 'readonly': set}}. convert(sheet, field, text) gives
    the value to stage, None when nothing changes, or raises ValueError with the reason. known: keys that are columns of this model.
    """
    items, seen = [], set()
    if data['rows'] and not any(unique_id in sheets for unused, unique_id, unused2, unused3 in data['rows']):
        raise ReadError(u'None of the sheets in this file are in this model. It was exported from "{0}".'.format(
            data['title'] or u'another model'))

    def add(kind, number, label, note, **extra):
        item = {'kind': kind, 'tick': False, 'id': None, 'field': None, 'value': None, 'number': number,
                'label': label, 'now': u'', 'new': u'', 'note': note}
        item.update(extra)
        items.append(item)

    edited = edited_keys(data)
    for key in edited:
        if key not in known:
            add(PROBLEM, u'', data['labels'].get(key) or key, u'This column does not exist in this model')
    for row_number, unique_id, values, base in data['rows']:
        sheet = sheets.get(unique_id)
        shown = plain(values.get('number', u''))
        if sheet is None or unique_id in seen:
            add(PROBLEM, shown, u'Row {0}'.format(row_number),
                u'This sheet is already on another row; this row is not used' if unique_id in seen else
                u'This sheet is not in this model any more' if unique_id else
                u'A new row: import only changes sheets that exist. Use New sheet > From an Excel list')
            continue
        seen.add(unique_id)
        for key in edited:
            if key not in known or key not in values or not _edited(key, values, base):
                continue
            new, now = plain(values[key]), plain(sheet['values'].get(key, u''))
            if key == 'number':
                new = new.strip()
            if new == now:
                continue
            detail = {'id': sheet['id'], 'field': key, 'now': now, 'new': new}
            label = data['labels'].get(key) or key
            if key in sheet['readonly']:
                if base is not None:  # Without a copy, a grey cell may simply be older than the model.
                    add(PROBLEM, sheet['number'], label, u'Read-only in Revit', **detail)
                continue
            try:
                value = convert(sheet, key, new)
            except ValueError as ex:
                add(PROBLEM, sheet['number'], label, text_type(ex), **detail)
                continue
            if value is None:
                continue
            both = base is not None and key in base and plain(base[key]) != now
            note = (u'Changed in Revit too since the export (it was "{0}")'.format(plain(base[key])) if both else
                    u'' if base is not None else u'Different from Revit')
            add(ASK if note else READY, sheet['number'], label, note, value=value, tick=not both, **detail)
    return items
