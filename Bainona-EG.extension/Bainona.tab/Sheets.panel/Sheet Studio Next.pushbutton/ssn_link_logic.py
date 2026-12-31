# -*- coding: utf-8 -*-
"""Excel rows versus model sheets. Pure Python: no Revit, WPF or file access.

One link, two kinds of workbook: a TIDP (it has a table named TIDP; the sheet
number is its Sequential Number and each model takes only its own rows) or any
list whose columns were matched once. Both go through the same compare(). It only
proposes: the default tick is on for safe proposals and off for anything a person
has to decide. Nothing is ever proposed for deletion.
"""
import re

from bainona.name_tokens import revit_name_error
from bainona.sheet_studio_logic import counted, hidden_characters, natural_sort_key

try:
    text_type = unicode
except NameError:
    text_type = str

TIDP, LIST = 'tidp', 'list'
TABLE = u'TIDP'
SHEET_TYPE = u'DWG'
NO_MODEL = u'(no model name)'

# The TIDP fields that are Revit parameters in the team models.
FIELDS = (('project_code', u'Project Code'), ('originator', u'Originator'), ('volume', u'Volume'),
          ('level', u'Level'), ('type', u'Type'), ('discipline', u'Discipline'))
FIELD_LABELS = dict(FIELDS)
# The team models keep the Originator in Project Information > Author.
PARAMETER_ALIASES = {u'originator': u'author'}
COLUMNS = FIELDS + (('document', u'Document Number'), ('name', u'Document Description'),
                    ('number', u'Sequential Number'), ('model', u'Reference Sheet Model'))

GROUP_NEW = 'New'
GROUP_CHANGED = 'Changed'
GROUP_LINK = 'Matched, not linked'
GROUP_OTHER = 'Same number, other drawing'
GROUP_NUMBER = 'Number changed'
GROUP_GONE = 'Not in Excel'
GROUP_PROBLEM = 'Problem'
GROUPS = (GROUP_NEW, GROUP_CHANGED, GROUP_LINK, GROUP_NUMBER, GROUP_OTHER, GROUP_PROBLEM, GROUP_GONE)

MOVED = u'Same name, new number. Tick only if it is the same drawing'

_SPLIT_MODELS = re.compile(u'[&;,\\n\\r]+')
_NOT_WORD = re.compile(u'[\\W_]+', re.UNICODE)
_EXCEL_ERRORS = (u'#N/A', u'#REF!', u'#VALUE!', u'#NAME?', u'#DIV/0!', u'#NULL!', u'#NUM!', u'#SPILL!', u'#CALC!')

# Header texts that usually mean the sheet number and the sheet name, best first.
NUMBER_HEADERS = (u'sheet number', u'sheet no', u'drawing number', u'drawing no', u'dwg no', u'sheet', u'number', u'no')
NAME_HEADERS = (u'sheet name', u'sheet title', u'drawing title', u'drawing name', u'title', u'name', u'description')
YES_WORDS, NO_WORDS = (u'yes', u'1', u'true', u'y', u'x'), (u'no', u'0', u'false', u'n')
HEADER_ROWS = 40  # The header row is looked for in the first rows only.


class LinkError(Exception):
    """A message the user can act on."""


def clean(value):
    """One line, no outer spaces (headers and names carry line breaks)."""
    return u' '.join((u'' if value is None else text_type(value)).split())


def same_text(left, right):
    """Same words: case, spaces and punctuation aside ("A -B" is "A - B")."""
    return _words(left) == _words(right)


def _words(value):
    return _NOT_WORD.sub(u' ', clean(value).lower()).strip()


def model_names(value):
    """Names in one Reference Sheet Model cell; a cell can name two models."""
    names = []
    for part in _SPLIT_MODELS.split(u'' if value is None else text_type(value)):
        part = clean(part)
        if part and part not in names:
            names.append(part)
    return names or [NO_MODEL]


def tidp_rows(table):
    """Detached DWG rows from Book.table(); other Types are not sheets."""
    index = {}
    for position, header in enumerate(table['headers']):
        index.setdefault(clean(header).lower(), position)
    missing = [label for key, label in COLUMNS if label.lower() not in index]
    if missing:
        raise LinkError(u'The TIDP table has no column: {0}.'.format(u', '.join(missing)))
    rows = []
    for excel_row, values in table['rows']:
        raw = dict((key, values[index[label.lower()]]) for key, label in COLUMNS)
        row = dict((key, clean(raw[key])) for key, label in COLUMNS)
        if row['type'].upper() != SHEET_TYPE:
            continue
        row['row'] = excel_row
        row['models'] = model_names(raw['model'])
        rows.append(row)
    return rows


# ------------------------------------------------------------------ any other list
def is_excel_error(value):
    return value.upper() in _EXCEL_ERRORS


def headers_of(values):
    """[(header, column index)] of one row; a repeated header gets a number."""
    found, used = [], {}
    for index, value in enumerate(values):
        text = clean(value)
        if not text:
            continue
        used[text.lower()] = used.get(text.lower(), 0) + 1
        if used[text.lower()] > 1:
            text = u'{0} ({1})'.format(text, used[text.lower()])
        found.append((text, index))
    return found


def _best_header(headers, wanted):
    """The header that fits the earliest wanted text, or ''."""
    by_words = {}
    for header, unused in headers:
        by_words.setdefault(_words(header), header)
    return next((by_words[text] for text in wanted if text in by_words), u'')


def find_header_row(grid):
    """Excel row number of the header: names a sheet number column, else the fullest row."""
    best, best_score = 0, 0
    for number, values in grid[:HEADER_ROWS]:
        headers = headers_of(values)
        score = len(headers) + (100 if len(headers) > 1 and _best_header(headers, NUMBER_HEADERS) else 0) + (
            100 if len(headers) > 1 and _best_header(headers, NAME_HEADERS) else 0)
        if score > best_score:
            best, best_score = number, score
    return best


def looks_like_list(grid):
    """The header row names both a sheet number and a sheet name column (a cover page does not)."""
    headers = headers_of(dict(grid).get(find_header_row(grid), ()))
    return bool(_best_header(headers, NUMBER_HEADERS) and _best_header(headers, NAME_HEADERS))


def list_columns(grid, header_row):
    """[(header, first value under it)] for the match list."""
    values = dict(grid)
    result = []
    for header, index in headers_of(values.get(header_row, ())):
        sample = next((clean(row[index]) for number, row in grid
                       if number > header_row and index < len(row) and clean(row[index])), u'')
        result.append((header, sample))
    return result


def suggest_columns(headers, options):
    """{header: key} for headers that mean the number, the name or a parameter of the same name."""
    pairs = [(header, 0) for header in headers]
    result = {}
    for key, wanted in (('number', NUMBER_HEADERS), ('name', NAME_HEADERS)):
        header = _best_header([pair for pair in pairs if pair[0] not in result], wanted)
        if header:
            result[header] = key
    names = {}
    for key, name in options:
        names.setdefault(clean(name).lower(), key)
    for header in headers:
        key = names.get(header.lower())
        if key and header not in result and key not in result.values():
            result[header] = key
    return result


def _list_value(text, kind):
    """(value, what is wrong with it) for one cell that goes to a parameter."""
    if is_excel_error(text):
        return u'', u'an Excel error ({0})'.format(text)
    if text and kind == 'yesno':
        if text.lower() in YES_WORDS:
            return u'Yes', u''
        return (u'No', u'') if text.lower() in NO_WORDS else (u'', u'"{0}", not Yes or No'.format(text))
    if text and kind == 'whole' and not re.match(u'^-?[0-9]+$', text):
        return u'', u'"{0}", not a whole number'.format(text)
    return text, u''


def list_rows(grid, link):
    """Rows of an ordinary list, in the form compare() reads. Raises when a matched column is gone."""
    header_row = link['header_row']
    index = dict(headers_of(dict(grid).get(header_row, ())))
    missing = [column['header'] for column in link['columns'] if column['header'] not in index]
    if missing:
        raise LinkError(u'Row {0} of the tab "{1}" has no column: {2}. Match the columns again.'.format(
            header_row, link['tab'], u', '.join(missing)))
    rows = []
    for number, values in grid:
        if number <= header_row:
            continue
        cells = dict((column['key'], clean(values[index[column['header']]])
                      if index[column['header']] < len(values) else u'') for column in link['columns'])
        if not any(cells.values()):
            continue
        row = {'row': number, 'models': [], 'errors': [], 'number': cells.get('number', u''),
               'name': cells.get('name', u'')}
        for column in link['columns']:
            if column['key'] not in ('number', 'name'):
                value, wrong = _list_value(cells[column['key']], column['kind'])
                row[column['key']] = value
                if wrong:
                    row['errors'].append(u'{0} is {1}'.format(column['header'], wrong))
        rows.append(row)
    return rows


def link_fields(link):
    """[(field in a row, label, target parameter key)] beyond number and name."""
    if link['kind'] == TIDP:
        return [(field, label, link['params'][field]) for field, label in FIELDS if field in link['params']]
    return [(column['key'], column['label'], column['key']) for column in link['columns']
            if column['key'] not in ('number', 'name')]


def _written(link):
    """The fields that are written on sheets; Project Information is only compared."""
    return [item for item in link_fields(link) if not item[2].startswith('project:')]


def count_values(rows, key):
    """[(value, rows)] for the link dialog, in natural order."""
    counts = {}
    for row in rows:
        for value in (row['models'] if key == 'models' else [row[key]]):
            counts[value] = counts.get(value, 0) + 1
    return sorted(counts.items(), key=lambda pair: natural_sort_key(pair[0]))


def suggest_models(rows, model_title):
    """The model name(s) in the TIDP that this Revit file carries in its own name."""
    title = clean(model_title).lower()
    found = [name for name, count in count_values(rows, 'models')
             if name != NO_MODEL and len(name) > 5 and title.startswith(name.lower())]
    if not found and len(title) > 5:
        found = [name for name, count in count_values(rows, 'models') if name.lower() == title]
    return found


def suggest_parameter(label, options):
    """Best target for one TIDP field among [(key, name)], or ''."""
    wanted = PARAMETER_ALIASES.get(label.lower(), label.lower())
    exact = [key for key, name in options if clean(name).lower() == wanted]
    if exact:
        return exact[0]
    # Office parameters carry a prefix: "BEC_TTLB Volume", "BEC_Document Type".
    ending = [(len(name), name, key) for key, name in options
              if re.split(u'[_\\s]+', clean(name).lower())[-len(wanted.split()):] == wanted.split()
              and re.match(u'^(BEC|IMK)[_ ]', clean(name), re.IGNORECASE)]
    return sorted(ending)[0][2] if ending else u''


def normalise_link(value):
    """Validate a stored link; None when it is not one this version can read."""
    if (not isinstance(value, dict) or value.get('v') != 1 or value.get('kind') not in (TIDP, LIST)
            or not value.get('path') or not value.get('id')):
        return None
    header_row = value.get('header_row')
    link = {'v': 1, 'kind': value['kind'], 'id': text_type(value['id']), 'path': text_type(value['path']).strip(),
            'table': clean(value.get('table')) or TABLE, 'tab': text_type(value.get('tab') or u''),
            'header_row': int(header_row) if header_row else 0,
            'title_block': text_type(value.get('title_block') or u''),
            'synced': text_type(value.get('synced') or u''), 'stamp': text_type(value.get('stamp') or u'')}
    columns = value.get('columns')
    link['columns'] = [dict((name, text_type(column.get(name) or u'')) for name in ('key', 'label', 'header', 'kind'))
                       for column in (columns if isinstance(columns, list) else [])
                       if isinstance(column, dict) and column.get('key') and column.get('header')]
    if link['kind'] == LIST and not (link['tab'] and link['header_row']
                                     and any(column['key'] == 'number' for column in link['columns'])):
        return None
    for key in ('models', 'known_models', 'disciplines'):
        items = value.get(key)
        link[key] = [text_type(item) for item in items] if isinstance(items, list) else []
    params = value.get('params')
    link['params'] = dict((field, text_type(target)) for field, target in
                          (params.items() if isinstance(params, dict) else [])
                          if field in FIELD_LABELS and target)
    return link


def in_scope(row, link):
    if link['kind'] == LIST:
        return True
    return (any(name in link['models'] for name in row['models'])
            and (not link['disciplines'] or row['discipline'] in link['disciplines']))


def new_model_names(rows, link):
    """Model names added to the TIDP since it was linked; nobody has decided on them."""
    if link['kind'] == LIST:
        return []
    known = set(link['known_models']) | set(link['models'])
    return sorted(set(name for row in rows for name in row['models'] if name not in known))


def make_record(unique_id, row, link):
    """What was last taken from the workbook for one sheet."""
    values = dict((field, row[field]) for field, label, target in _written(link) if row[field])
    if row['name']:
        values['name'] = row['name']
    return {'v': 1, 'uid': unique_id, 'link': link['id'], 'number': row['number'], 'values': values}


def valid_record(sheet, link):
    """A record copied along with a duplicated sheet belongs to the other sheet, and one
    from another workbook says nothing about this one."""
    record = sheet.get('record')
    if (isinstance(record, dict) and record.get('v') == 1 and record.get('uid') == sheet['unique_id']
            and record.get('link') == link['id']
            and isinstance(record.get('values'), dict) and record.get('number')):
        return record
    return None


def _labels(link):
    """What the workbook calls the sheet number and the sheet name."""
    if link['kind'] == TIDP:
        return u'Sequential Number', u'Document Description'
    headers = dict((column['key'], column['header']) for column in link['columns'])
    return headers['number'], headers.get('name', u'Sheet name')


def row_problems(row, link):
    problems = []
    number_label, name_label = _labels(link)
    if not row['number'].replace(u'-', u'').strip():
        problems.append(u'"{0}" is empty in Excel'.format(number_label))
    elif is_excel_error(row['number']):
        problems.append(u'"{0}" is an Excel error ({1})'.format(number_label, row['number']))
    else:
        error = revit_name_error(row['number'], field=number_label)
        if error:
            problems.append(error)
    if is_excel_error(row['name']):
        problems.append(u'"{0}" is an Excel error ({1})'.format(name_label, row['name']))
    else:
        error = revit_name_error(row['name'], allow_blank=link['kind'] == LIST, field=name_label)
        if error:
            problems.append(error)
    if hidden_characters(row['number']) or hidden_characters(row['name']):
        problems.append(u'The number or name contains hidden characters')
    return problems


def _usual_digits(rows):
    """Digits in nearly all numbers; an Excel NUMBER cell loses its leading zeros."""
    lengths = {}
    for row in rows:
        if row['number'].isdigit():
            lengths[len(row['number'])] = lengths.get(len(row['number']), 0) + 1
    best = max(lengths, key=lambda length: lengths[length]) if lengths else 0
    return best if lengths and lengths[best] >= 0.9 * len(rows) else 0


def _outliers(rows):
    """field -> the usual value, when nearly all rows agree on one."""
    usual = {}
    for field in ('project_code', 'originator', 'discipline'):
        counts = sorted(count_values(rows, field), key=lambda pair: -pair[1])
        if len(counts) > 1 and counts[0][1] >= 0.9 * len(rows):
            usual[field] = counts[0][0]
    return usual


def _row_notes(row, usual, project_values, link):
    if link['kind'] == LIST:
        return list(row['errors'])
    notes = []
    for field, value in sorted(usual.items()):
        if row[field] != value:
            notes.append(u'{0} is "{1}", the other rows have "{2}"'.format(FIELD_LABELS[field], row[field], value))
    joined = u'-'.join(row[field] for field, label in FIELDS) + u'-' + row['number']
    if row['document'] and row['document'] != joined:
        notes.append(u'Document Number "{0}" does not match its fields'.format(row['document']))
    for field, target in sorted(link['params'].items()):
        if target.startswith('project:'):
            current = project_values.get(target)
            if current is None:
                notes.append(u'{0}: "{1}" is not in Project Information'.format(
                    FIELD_LABELS[field], target[len('project:'):]))
            elif row[field] and clean(current) != row[field]:
                notes.append(u'{0}: Project Information has "{1}", the TIDP has "{2}"'.format(
                    FIELD_LABELS[field], current, row[field]))
    return notes


def _changes(row, sheet, link):
    """([change], [note]) for the values that differ on one sheet."""
    record = valid_record(sheet, link)
    base = record['values'] if record and record['number'] == row['number'] else {}
    changes, notes = [], []
    for field, label, key in [('name', u'Name', 'name')] + _written(link):
        wanted = row[field]
        current = sheet['name'] if field == 'name' else sheet['values'].get(key)
        if not wanted:
            continue  # A blank Excel cell never clears a value in the model.
        if current is None or (field != 'name' and key in sheet.get('readonly', ())):
            notes.append(u'{0} cannot be written on this sheet'.format(label))
            continue
        if clean(current) == wanted:
            continue
        if field not in base:
            # Never taken from Excel before: a value already there was typed.
            side = 'unknown' if clean(current) else 'Excel'
        elif clean(base[field]) == clean(current):
            side = 'Excel'
        elif clean(base[field]) == wanted:
            side = 'Revit'
        else:
            side = 'both'
        changes.append({'field': field, 'label': label, 'key': key, 'old': current, 'new': wanted, 'side': side})
    return changes, notes


def describe(changes):
    return u'; '.join(u'{0}: "{1}" → "{2}"'.format(c['label'], c['old'], c['new']) if clean(c['old'])
                      else u'{0}: "{1}"'.format(c['label'], c['new']) for c in changes)


def _elsewhere_note(sheets):
    if not sheets:
        return []
    return [u'Not linked, same name: sheet {0}'.format(u', '.join(s['number'] for s in sheets[:4]))]


def _item(group, row=None, sheet=None, changes=(), notes=(), tick=False, can_apply=True):
    return {'group': group, 'row': row, 'sheet': sheet, 'changes': list(changes), 'notes': list(notes),
            'tick': bool(tick and can_apply), 'can_apply': can_apply}


def _number_item(row, sheet, link, notes):
    changes, change_notes = _changes(row, sheet, link)
    changes.insert(0, {'field': 'number', 'label': u'Number', 'key': 'number',
                       'old': sheet['number'], 'new': row['number'], 'side': 'Excel'})
    return _item(GROUP_NUMBER, row, sheet, changes, notes + change_notes)


def _tail_digits(number):
    match = re.search(u'([0-9]{6})$', number)
    return match.group(1) if match and match.group(1) != number else u''


def _moved(rows, sheets, link):
    """{id(row): sheet} for linked drawings whose name now stands beside another number.

    One drawing put into the middle of a list shifts every number under it. Matched by
    number alone, each of those sheets would be offered the name of another drawing.
    """
    by_name, by_number, linked = {}, {}, {}
    for row in rows:
        by_name.setdefault(_words(row['name']), []).append(row)
        by_number.setdefault(row['number'], []).append(row)
    for sheet in sheets:
        record = valid_record(sheet, link)
        if record and record['number'] == clean(sheet['number']) and _words(record['values'].get('name')):
            linked.setdefault(_words(record['values']['name']), []).append(sheet)
    moved = {}
    for name, found in linked.items():
        targets = by_name.get(name, [])
        if len(found) == 1 and len(targets) == 1 and targets[0]['number'] != clean(found[0]['number']):
            moved[id(targets[0])] = found[0]
    return moved


def compare(all_rows, sheets, link, project_values=None):
    """Return {'items': [...], 'in_sync': n, 'in_scope': n, 'out_of_scope': n}.

    sheets: [{id, unique_id, number, name, values {key: text}, readonly [key],
    record, is_placeholder}]. Keys are the Sheet Studio parameter keys.
    all_rows: from tidp_rows() or list_rows().
    """
    project_values = project_values or {}
    rows = [row for row in all_rows if in_scope(row, link)]
    usual = _outliers(rows) if link['kind'] == TIDP else {}
    digits = _usual_digits(rows) if link['kind'] == TIDP else 0
    by_number, items, in_sync = {}, [], 0
    for sheet in sheets:
        by_number.setdefault(clean(sheet['number']), []).append(sheet)
    repeated = {}
    for row in rows:
        repeated.setdefault(row['number'], []).append(row)
    # Unlinked sheets by name: the same drawing may sit under another number.
    unlinked_names = {}
    for sheet in sheets:
        if not valid_record(sheet, link) and _words(sheet['name']):
            unlinked_names.setdefault(_words(sheet['name']), []).append(sheet)
    matched, waiting = set(), []
    moved = _moved(rows, sheets, link)
    leaving = set(sheet['id'] for sheet in moved.values())
    for row in rows:
        notes = _row_notes(row, usual, project_values, link)
        problems = row_problems(row, link)
        if not problems and row['number'].isdigit() and len(row['number']) < digits:
            problems.append(u'Sequential Number {0} has {1} digits, the others have {2}'.format(
                row['number'], len(row['number']), digits))
        others = [str(other['row']) for other in repeated[row['number']] if other is not row]
        if others and not problems:
            problems.append(u'Number {0} is also on row {1}'.format(row['number'], u', '.join(others)))
        found = by_number.get(row['number'], [])
        if id(row) in moved and not problems:
            sheet = moved[id(row)]
            matched.add(sheet['id'])
            if found:
                notes.append(u'Sheet {0} "{1}" has that number now'.format(found[0]['number'], found[0]['name']))
            items.append(_number_item(row, sheet, link, [MOVED] + notes))
            continue
        held = [sheet for sheet in found if sheet['id'] in leaving]
        if held and not problems:
            found = [sheet for sheet in found if sheet['id'] not in leaving]
            notes.append(u'Sheet {0} "{1}" has this number now: tick its new number too'.format(
                held[0]['number'], held[0]['name']))
        matched.update(sheet['id'] for sheet in found)
        if len(found) > 1:
            problems.append(u'{0} in this model have the number {1}'.format(
                counted(len(found), 'sheet'), row['number']))
        if problems:
            items.append(_item(GROUP_PROBLEM, row, found[0] if len(found) == 1 else None,
                               notes=problems + notes, can_apply=False))
        elif not found:
            waiting.append((row, notes, bool(held)))
        else:
            sheet = found[0]
            record = valid_record(sheet, link)
            linked = record is not None and record['number'] == row['number']
            changes, change_notes = _changes(row, sheet, link)
            notes = notes + change_notes
            if sheet.get('is_placeholder'):
                notes.append(u'This sheet is a placeholder')
            for change in changes:
                if change['side'] == 'both':
                    notes.append(u'{0} changed in Revit and in Excel'.format(change['label']))
                elif change['side'] == 'Revit':
                    notes.append(u'{0} changed in Revit, not in Excel'.format(change['label']))
                elif change['side'] == 'unknown' and linked:
                    notes.append(u'{0} already had a value in Revit'.format(change['label']))
            if linked:
                if changes:
                    items.append(_item(GROUP_CHANGED, row, sheet, changes, notes,
                                       tick=all(c['side'] == 'Excel' for c in changes)))
                else:
                    in_sync += 1
            elif not row['name'] or same_text(sheet['name'], row['name']):
                # Filling a blank is safe; replacing a value someone typed is not.
                items.append(_item(GROUP_LINK, row, sheet, changes, notes,
                                   tick=not any(clean(c['old']) for c in changes)))
            else:
                extra = [u'Never linked, and the names differ: check that it is the same drawing']
                extra += _elsewhere_note(unlinked_names.get(_words(row['name']), []))
                items.append(_item(GROUP_OTHER, row, sheet, changes, notes + extra))
    # A linked sheet whose number is no longer on a row may have been renumbered.
    loose = [sheet for sheet in sheets if sheet['id'] not in matched and valid_record(sheet, link)]
    waiting_names, loose_names, waiting_words = {}, {}, {}
    for row, notes, held in waiting:
        waiting_names[clean(row['name']).lower()] = waiting_names.get(clean(row['name']).lower(), 0) + 1
        waiting_words[_words(row['name'])] = waiting_words.get(_words(row['name']), 0) + 1
    for sheet in loose:
        key = clean(valid_record(sheet, link)['values'].get('name')).lower()
        loose_names[key] = loose_names.get(key, 0) + 1
    taken = set()
    for row, notes, held in waiting:
        name = clean(row['name']).lower()
        candidates = [s for s in loose if s['id'] not in taken
                      and valid_record(s, link)['number'] == row['number']]
        reason = u'Renumbered in Revit; Excel still has {0}'.format(row['number'])
        if len(candidates) != 1:
            candidates = []
            if not name:
                pass  # Without a name there is nothing to recognise the drawing by.
            elif waiting_names[name] == 1 and loose_names.get(name) == 1:
                candidates = [s for s in loose if s['id'] not in taken
                              and clean(valid_record(s, link)['values'].get('name')).lower() == name]
                reason = MOVED
            else:
                free = [s for s in unlinked_names.get(_words(row['name']), [])
                        if s['id'] not in matched and s['id'] not in taken]
                if len(free) == 1 and waiting_words[_words(row['name'])] == 1:
                    candidates = free
                    reason = u'Never linked: a sheet with this name has another number. ' \
                             u'Tick only if it is the same drawing'
        if len(candidates) == 1:
            sheet = candidates[0]
            taken.add(sheet['id'])
            items.append(_number_item(row, sheet, link, [reason] + notes))
        else:
            # Never create a drawing twice: an unlinked sheet with its name waits for a person.
            same_name = unlinked_names.get(_words(row['name']), [])
            items.append(_item(GROUP_NEW, row, notes=notes + _elsewhere_note(same_name),
                               tick=not same_name and not held))
    elsewhere = {}
    for row in all_rows:
        elsewhere.setdefault(row['number'], []).append(row)
    for sheet in sheets:
        if sheet['id'] in matched or sheet['id'] in taken:
            continue
        notes = [u'Was linked; its row is no longer in Excel'] if valid_record(sheet, link) else []
        for row in elsewhere.get(sheet['number'], [])[:1]:
            notes.append(u'Excel row {0} has this number for {1}'.format(row['row'], u', '.join(row['models'])))
        tail = _tail_digits(sheet['number']) if link['kind'] == TIDP else u''
        if tail and tail in repeated:
            notes.append(u'Ends with {0}: Excel row {1} "{2}"'.format(
                tail, repeated[tail][0]['row'], repeated[tail][0]['name']))
        items.append(_item(GROUP_GONE, sheet=sheet, notes=notes, can_apply=False))
    order = dict((group, position) for position, group in enumerate(GROUPS))
    items.sort(key=lambda item: (order[item['group']],
                                 natural_sort_key((item['row'] or item['sheet'])['number']),
                                 item['row']['row'] if item['row'] else 0))
    return {'items': items, 'in_sync': in_sync, 'in_scope': len(rows), 'out_of_scope': len(all_rows) - len(rows)}


def build_plan(items, link):
    """What the ticked items ask for, as plain values for ssn_link_writes."""
    create, edits, records = [], [], []
    targets = dict((target, field) for field, label, target in _written(link))
    for item in items:
        if not item['can_apply']:
            continue
        row, sheet = item['row'], item['sheet']
        if sheet is None:
            create.append({'number': row['number'], 'name': row['name'], 'fields': targets,
                           'values': dict((target, row[field]) for target, field in targets.items() if row[field]),
                           'record': make_record(u'', row, link)})
            continue
        for change in item['changes']:
            # 'old': the value compare_info read; ssn_apply refuses the cell if Revit has changed since.
            edits.append({'id': sheet['id'], 'field': change['key'], 'value': change['new'], 'old': change['old']})
        records.append({'id': sheet['id'], 'unique_id': sheet['unique_id'],
                        'fields': [change['key'] for change in item['changes']],
                        'record': make_record(sheet['unique_id'], row, link)})
    return {'create': create, 'edits': edits, 'records': records}


def finished_records(records, applied):
    """Only sheets whose every edit was written become linked. applied: [(sheet id, field)]."""
    applied = set(applied)
    return [record for record in records
            if all((record['id'], field) in applied for field in record['fields'])]


def summary(result):
    counts = dict((group, 0) for group in GROUPS)
    for item in result['items']:
        counts[item['group']] += 1
    text = counted(result['in_scope'], 'row')
    if result['out_of_scope']:
        text += u' for this model ({0} for other models)'.format(result['out_of_scope'])
    parts = [text, u'{0} already the same'.format(result['in_sync'])]
    parts += [counted(counts[group], 'problem') if group == GROUP_PROBLEM else
              u'{0} {1}'.format(counts[group], group[0].lower() + group[1:]) for group in GROUPS if counts[group]]
    return u' · '.join(parts)
