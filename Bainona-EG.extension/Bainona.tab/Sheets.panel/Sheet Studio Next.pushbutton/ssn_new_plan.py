# -*- coding: utf-8 -*-
"""Pure planning for New sheets. No Revit, no WPF.

An item is one sheet to make, before it has a number:
    {'key', 'tokens', 'views': [ids], 'number', 'name', 'title_block', 'problems': [text]}
'number' and 'name' are None when they come from the start number and the name
pattern. plan_rows turns items into rows with a reason when one cannot be made.
"""
from bainona.name_tokens import render_tokens
from bainona.sheet_actions_logic import increment_number, with_reasons

try:
    text_type = unicode
except NameError:
    text_type = str

MAX_ROWS = 500
NAME_TOKENS = {'levels': ('Level Name', 'Level Elevation'), 'views': ('View Name', 'View Type')}
DEFAULT_NAMES = {'levels': u'{Level Name}', 'views': u'{View Name}'}
HEADERS = {'number': (u'sheet number', u'number', u'sheet no', u'sheet no.', u'sheet_number'),
           'name': (u'sheet name', u'name', u'sheet title', u'sheet_name'),
           'title_block': (u'title block', u'titleblock', u'title_block'),
           'views': (u'views', u'view', u'placed views', u'view names')}
TEMPLATE_HEADERS = (u'Sheet Number', u'Sheet Name', u'Title Block', u'Views')


def _text(value):
    return u'' if value is None else text_type(value)


# ==================================================================== items
def _item(key, views=(), tokens=None, **more):
    item = {'key': key, 'views': list(views), 'tokens': dict(tokens or {}), 'number': None, 'name': None,
            'title_block': None, 'problems': []}
    item.update(more)
    return item


def count_items(count):
    return [_item(('row', index)) for index in range(int(count))]


def level_items(levels):
    return [_item(('level', level['id']), tokens={'Level Name': level['name'], 'Level Elevation': level['elevation_text']})
            for level in levels]


def view_items(views, one_each=True):
    """One sheet per view, or one sheet with all of them (named after the first)."""
    groups = [[view] for view in views] if one_each else [list(views)] if views else []
    return [_item(('view', group[0]['id']) if one_each else ('row', 0), [view['id'] for view in group],
                  {'View Name': group[0]['name'], 'View Type': group[0]['type']}) for group in groups]


# ==================================================================== Excel
def table_rows(book, order=()):
    """(tab name, rows) from read_workbook's {tab: [[text]]}. The tab called Sheets comes first.

    rows: [{'line', 'number', 'name', 'title_block', 'views': [names]}]; ValueError when no tab fits.
    """
    tabs = [name for name in order if name in book] or sorted(book)
    tabs.sort(key=lambda name: name.strip().lower() != u'sheets')
    for tab in tabs:
        for top, header in enumerate(book[tab][:20]):
            words = [_text(cell).strip().lower() for cell in header]
            columns = dict((field, next((words.index(name) for name in names if name in words), None))
                           for field, names in HEADERS.items())
            if columns['number'] is not None and columns['name'] is not None:
                return tab, _read_rows(book[tab], top, columns)
    raise ValueError(u'No tab has the columns Sheet Number and Sheet Name.')


def _read_rows(grid, top, columns):
    rows = []
    for index in range(top + 1, len(grid)):
        cells = grid[index]

        def cell(field):
            column = columns[field]
            return _text(cells[column]).strip() if column is not None and column < len(cells) else u''
        row = dict((field, cell(field)) for field in columns)
        if any(row.values()):
            row['line'] = index + 1
            # Only | or a new line separates views: view names contain commas.
            row['views'] = [name.strip() for name in row['views'].replace(u'\n', u'|').split(u'|') if name.strip()]
            rows.append(row)
    return rows


def find_title_block(text, types):
    """The type id for 'Family : Type', or for a family or type name that only one type has."""
    wanted = text.strip().lower()
    parts = [(item['id'], item['label'].lower()) for item in types]
    found = [tid for tid, label in parts if label == wanted]
    if not found:
        found = [tid for tid, label in parts if wanted in [part.strip() for part in label.split(u' : ')]]
    if len(found) == 1:
        return found[0]
    raise ValueError(u'Title block "{0}" is not loaded in this model.'.format(text) if not found else
                     u'{0} title blocks are called "{1}": write Family : Type.'.format(len(found), text))


def find_view(text, views):
    """The view id for a view name, or for 'Floor Plan: Level 1' when several views share the name."""
    wanted = text.strip().lower()
    found = [view for view in views if view['name'].lower() == wanted]
    if not found:
        found = [view for view in views if u'{0}: {1}'.format(view['type'], view['name']).lower() == wanted]
    if not found:
        raise ValueError(u'View "{0}" is not in this model.'.format(text))
    free = [view for view in found if view['again'] or not view['sheets']]
    if not free:
        raise ValueError(u'View "{0}" is already on sheet {1}.'.format(text, u', '.join(found[0]['sheets'])))
    if len(free) > 1:
        raise ValueError(u'Several views are called "{0}": write the type first, for example {1}: {2}.'.format(
            text, free[0]['type'], free[0]['name']))
    return free[0]['id']


def excel_items(rows, types, views):
    items = []
    for row in rows:
        problems, found, title_block = [], [], None
        if row['title_block']:
            try:
                title_block = find_title_block(row['title_block'], types)
            except ValueError as ex:
                problems.append(text_type(ex))
        for name in row['views']:
            try:
                found.append(find_view(name, views))
            except ValueError as ex:
                problems.append(text_type(ex))
        items.append(_item(('line', row['line']), found, number=row['number'], name=row['name'],
                           title_block=title_block, problems=problems))
    return items


# ==================================================================== rows
def free_number(number, rows):
    """The number itself, or the next one no sheet outside a Sheet Collection uses."""
    used = set(_text(row.get('number')) for row in rows if row.get('collection_id', -1) in (None, -1))
    for offset in range(len(used) + 1):
        candidate = number if not offset else increment_number(number, offset)
        if candidate not in used:
            return candidate
    return number


def plan_rows(items, options, existing_rows, has_collections, views=(), typed=None):
    """One row per item: {'key', 'number', 'name', 'title_block', 'view_ids', 'collection_id', 'reason'}.

    options: start, step, name (pattern), title_block (used where the item names none).
    typed: {(key, 'number' | 'name'): text} typed in the list; the other rows keep their numbers.
    """
    typed = typed or {}
    start, step = _text(options.get('start')).strip(), int(options.get('step') or 1)
    by_id = dict((view['id'], view) for view in views)
    counter, planned, first_use = 0, [], {}
    for index, item in enumerate(items):
        key, problems = item['key'], list(item['problems'])
        number = item['number']
        if number is None:
            number = u'' if not start else start if not counter else increment_number(start, counter * step)
            counter += 1
        number = _text(typed.get((key, 'number'), number)).strip()
        name = typed.get((key, 'name'), item['name'])
        if name is None:
            try:
                name = render_tokens(options.get('name'), {'number': number, 'token_values': item['tokens']},
                                     index, 1, 1, 0)
            except ValueError as ex:
                name = u''
                problems.append(text_type(ex))
        for vid in item['views']:
            view = by_id.get(vid)
            if view is None or view['again']:
                continue
            if vid in first_use:
                problems.append(u'View "{0}" is also on {1} in this list.'.format(view['name'], first_use[vid]))
            else:
                first_use[vid] = number
        planned.append({'key': key, 'number': number, 'name': _text(name).strip(), 'view_ids': list(item['views']),
                        'title_block': options.get('title_block') if item['title_block'] is None else item['title_block'],
                        'collection_id': -1, 'problems': problems})
    # New sheets belong to no Sheet Collection, so only such sheets can clash.
    return with_reasons(planned, existing_rows, has_collections)


def most_used_title_block(rows, types):
    """The loaded type most sheets have; the first one when no sheet has any; None without types."""
    counts = dict((item['id'], 0) for item in types)
    for row in rows:
        for block in row.get('title_blocks') or ():
            if block['type_id'] in counts:
                counts[block['type_id']] += 1
    return max(types, key=lambda item: counts[item['id']])['id'] if types else None


def pack_boxes(sizes, area, gap=0.06):
    """Centres (x, y) for boxes laid out in rows, left to right and top to bottom, as one block
    in the middle of area (left, bottom, right, top). Nothing overlaps; too much runs over the edge."""
    left, bottom, right, top = area
    shelves, width = [], 0
    for index, (w, h) in enumerate(sizes):
        if not shelves or width + gap + w > right - left:
            shelves.append([])
            width = -gap
        shelves[-1].append(index)
        width += gap + w
    heights = [max(sizes[index][1] for index in shelf) for shelf in shelves]
    y = 0.5 * (bottom + top) + 0.5 * (sum(heights) + gap * (len(shelves) - 1))
    centres = [None] * len(sizes)
    for shelf, height in zip(shelves, heights):
        x = 0.5 * (left + right) - 0.5 * (sum(sizes[index][0] for index in shelf) + gap * (len(shelf) - 1))
        for index in shelf:
            centres[index] = (x + 0.5 * sizes[index][0], y - 0.5 * height)
            x += sizes[index][0] + gap
        y -= height + gap
    return centres


def runs_over(sizes, centres, area, tolerance=0.01):
    """True when a box at its centre is not wholly inside area."""
    left, bottom, right, top = area
    return any(x - 0.5 * w < left - tolerance or x + 0.5 * w > right + tolerance or
               y - 0.5 * h < bottom - tolerance or y + 0.5 * h > top + tolerance
               for (w, h), (x, y) in zip(sizes, centres))


def pick_slot(slots, view_type):
    """Index of the template viewport to use: one with the same kind of view first, else the first left."""
    if not slots:
        return None
    return next((index for index, slot in enumerate(slots) if slot['type'] == view_type), 0)
