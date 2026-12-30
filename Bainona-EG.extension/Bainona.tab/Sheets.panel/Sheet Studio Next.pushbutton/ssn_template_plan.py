# -*- coding: utf-8 -*-
"""Export into a template: what goes into each column of the user's own workbook. Pure Python, no Revit or WPF.

A column's source: u'' (left empty), u'keep' (the template's first list row: its formula or constant), a sheet field,
'model' (the Revit file name), 'row' (1, 2, 3), a sheet parameter key or u'project:<name>'. Templates are saved per user.
"""
import os

from bainona.name_tokens import sanitize_filename
from bainona.sheet_studio_logic import counted, load_json, preference_path, save_json
import ssn_link_logic as logic

try:
    text_type = unicode
    string_types = (str, unicode)  # noqa: F821 -- IronPython 2.7
except NameError:
    text_type = str
    string_types = (str,)

PREFERENCE = 'sheet_studio_templates'
KEEP, ROW, MODEL, PROJECT = u'keep', u'row', u'model', u'project:'
FIXED = ((u'number', u'Sheet number'), (u'name', u'Sheet name'), (u'title_block', u'Title block'),
         (u'current_revision', u'Current revision'), (u'revision_date', u'Revision date'),
         (u'revisions', u'Revisions on sheet'), (u'views', u'Views'), (MODEL, u'Revit file name'),
         (ROW, u'Running number 1, 2, 3'))
FIXED_KEYS = tuple(key for key, unused in FIXED)
EMPTY_LABEL, KEEP_LABEL, FORMULA_LABEL = u'(left empty)', u'As in the first row', u'Formula (kept)'
# TIDP headers that are not parameters.
TIDP_FIXED = ((u'Document Description', u'name'), (u'Sequential Number', u'number'), (u'Reference Sheet Model', MODEL))


def _text(value):
    """Text, or None for anything that is not."""
    return text_type(value) if isinstance(value, string_types) else None


# ------------------------------------------------------------------ choices
def options(targets, project, formula=False):
    """[(source, label)] for one column's combo; the keep label says what keeping means there."""
    found = [(u'', EMPTY_LABEL), (KEEP, FORMULA_LABEL if formula else KEEP_LABEL)] + list(FIXED)
    found += [(item[0], item[1]) for item in targets]
    found += [(key, u'Project Information: ' + key[len(PROJECT):]) for key in sorted(project or ())]
    return found


def _project_pairs(project):
    return [(key, key[len(PROJECT):]) for key in sorted(project or ())]


def _exact(header, pairs):
    wanted = logic.clean(header).lower()
    return next((key for key, name in pairs if logic.clean(name).lower() == wanted), u'')


def suggest(columns, targets, project, taken=()):
    """{header: source}. Never keep for a constant: a sample value must not be exported silently.

    taken: number / name already given to a column that is not in columns.
    """
    targets = [(item[0], item[1]) for item in targets]
    infos = _project_pairs(project)
    result, used = {}, set(taken)
    fields = dict((label.lower(), label) for unused, label in logic.FIELDS)
    for column in columns:
        header = column['header']
        if column.get('formula'):
            result[header] = KEEP
            continue
        fixed = next((source for label, source in TIDP_FIXED if logic.same_text(header, label)), None)
        if fixed and fixed not in used:
            result[header] = fixed
            used.add(fixed)
            continue
        label = next((fields[key] for key in fields if logic.same_text(header, key)), None)
        if label is None:
            continue
        if label == u'Type' and logic.clean(column.get('sample')).upper() == logic.SHEET_TYPE:
            result[header] = KEEP
        else:
            result[header] = logic.suggest_parameter(label, targets) or logic.suggest_parameter(label, infos)
    for key, wanted in ((u'number', logic.NUMBER_HEADERS), (u'name', logic.NAME_HEADERS)):
        if key in used:
            continue
        free = [column['header'] for column in columns if column['header'] not in result]
        header = next((found for text in wanted for found in free if logic.same_text(found, text)), None)
        if header is not None:
            result[header] = key
            used.add(key)
    for column in columns:
        header = column['header']
        if header not in result:
            result[header] = _exact(header, targets) or _exact(header, infos)
    return result


def ready(sources):
    """The copy needs at least the number or the name of each sheet."""
    chosen = set(sources.values())
    return u'number' in chosen or u'name' in chosen


def revit_keys(sources):
    """The sheet parameters to read from Revit for these sources."""
    return sorted(set(source for source in sources.values()
                      if source and source != KEEP and source not in FIXED_KEYS and not source.startswith(PROJECT)))


# ------------------------------------------------------------------ saved templates
def _item(value):
    if not isinstance(value, dict):
        return None
    name, path = logic.clean(_text(value.get('name'))), _text(value.get('path'))
    if not name or not path or not path.strip():
        return None
    row = value.get('header_row')
    row = row if isinstance(row, int) and not isinstance(row, bool) and row > 0 else 0
    columns, seen = [], set()
    for column in value.get('columns') if isinstance(value.get('columns'), list) else []:
        if not isinstance(column, dict):
            continue
        header, source = _text(column.get('header')), _text(column.get('source'))
        if header and header not in seen:
            seen.add(header)
            columns.append({'header': header, 'source': source or u''})
    return {'name': name, 'path': path.strip(), 'tab': _text(value.get('tab')) or u'', 'header_row': row,
            'columns': columns}


def normalise(data):
    """The saved templates; bad data never raises, names are unique (case aside)."""
    store = {'v': 1, 'last': u'', 'items': []}
    if not isinstance(data, dict):
        return store
    seen = {}
    for value in data.get('items') if isinstance(data.get('items'), list) else []:
        item = _item(value)
        if item is not None and item['name'].lower() not in seen:
            seen[item['name'].lower()] = item['name']
            store['items'].append(item)
    last = _text(data.get('last'))
    store['last'] = seen.get(last.lower(), u'') if last else u''
    return store


def find(store, name):
    wanted = (name or u'').lower()
    return next((item for item in store['items'] if item['name'].lower() == wanted), None) if wanted else None


def save(store, item, old_name=u''):
    """A new store with item in it, last used; the same name (or the name it had) is replaced."""
    item = _item(item)
    if item is None:
        raise ValueError(u'not a template')
    names = set(name.lower() for name in (item['name'], old_name or u'') if name)
    items, placed = [], False
    for found in store['items']:
        if found['name'].lower() in names:
            if not placed:
                items.append(item)
                placed = True
        else:
            items.append(found)
    if not placed:
        items.append(item)
    return {'v': 1, 'last': item['name'], 'items': items}


def name_problem(name, items, own):
    """'' or why this name cannot be used; own is the template being edited."""
    name = logic.clean(name)
    if not name:
        return u'Give the template a name.'
    if any(item is not own and item['name'].lower() == name.lower() for item in items):
        return u'Another template is called "{0}". Choose another name.'.format(name)
    return u''


def remove(store, name):
    items = [item for item in store['items'] if item['name'].lower() != (name or u'').lower()]
    last = store['last'] if store['last'].lower() != (name or u'').lower() else u''
    return {'v': 1, 'last': last, 'items': items}


def free_name(names, wanted):
    """wanted, or "wanted (2)" when another template has that name."""
    taken = set(name.lower() for name in names)
    name, number = wanted, 1
    while name.lower() in taken:
        number += 1
        name = u'{0} ({1})'.format(wanted, number)
    return name


def load_store():
    try:
        return normalise(load_json(preference_path(PREFERENCE), None))
    except EnvironmentError:
        return normalise(None)


def save_store(store):
    """'' or why the templates could not be saved."""
    try:
        return save_json(preference_path(PREFERENCE), store) or u''
    except EnvironmentError as ex:
        return u'{0}'.format(ex)


# ------------------------------------------------------------------ the file now
def match(template, description):
    """(the file's columns with their saved source, [saved headers gone from the file], [headers not saved])."""
    saved = dict((column['header'], column['source']) for column in template['columns'])
    headers = [column['header'] for column in description['columns']]
    columns = [dict(column, source=saved.get(column['header'], u'')) for column in description['columns']]
    gone = [column['header'] for column in template['columns'] if column['header'] not in headers]
    return columns, gone, [header for header in headers if header not in saved]


def merge(sheets, found, model, project):
    """One dict per sheet still in the model: the grid's values, the Revit ones, the file name, Project Information."""
    rows = []
    for sheet in sheets:
        values = found.get(text_type(sheet['id']))
        if values is None:
            continue  # Deleted meanwhile.
        row = dict(sheet)
        row.update(values)
        row.update(project or {})
        row[MODEL] = model
        rows.append(row)
    return rows


def build(description, sources, sheets):
    """(values, keep) for ssn_template_xlsx.fill: {letter: text} per sheet, the letters that keep the first row."""
    letters = [(column['letter'], sources.get(column['header'], u'')) for column in description['columns']]
    keep = set(letter for letter, source in letters if source == KEEP)
    used = [(letter, source) for letter, source in letters if source and source != KEEP]
    values = []
    for index, sheet in enumerate(sheets):
        row = {}
        for letter, source in used:
            value = text_type(index + 1) if source == ROW else sheet.get(source)
            row[letter] = u'' if value is None else text_type(value)  # Line breaks stay.
        values.append(row)
    return values, keep


def status(count, description):
    text = u"{0} {1} into tab '{2}'".format(counted(count, 'sheet'), u'goes' if count == 1 else u'go',
                                             description['tab'])
    rows = description.get('rows') or 0
    if rows:
        text += u' · {0} {1} replaced'.format(counted(rows, 'sample row'), u'is' if rows == 1 else u'are')
    return text


def template_name(path):
    return os.path.splitext((path or u'').replace(u'\\', u'/').split(u'/')[-1])[0]


def file_name(model, name, date):
    return sanitize_filename(u'{0} {1} {2}'.format(model, name, date), replacement='_') + u'.xlsx'


def same_file(left, right):
    def key(path):
        return os.path.normcase(os.path.normpath((path or u'').replace(u'/', u'\\'))).lower()
    return key(left) == key(right)
