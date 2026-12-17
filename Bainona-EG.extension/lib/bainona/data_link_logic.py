# -*- coding: utf-8 -*-
"""Pure Data Link grid decisions over detached collector dictionaries.

Column identity includes owner scope. Element ids stay text throughout; no
Revit/WPF objects or Sheet Studio helpers are used here.
"""
import re
import unicodedata
import json

try:
    text_type = unicode
    integer_types = (int, long)
except NameError:
    text_type = str
    integer_types = (int,)


FIXED_FIELDS = ('element_id', 'category', 'family', 'type')
TYPE_COLUMN = 'type|instance'
TYPE_SPEC = dict(key='type', owner='instance', name='Family : Type',
                 storage='ElementId', data_type='', group='Identity')
BLANK = u'(blank)'
_DIGIT_SPLIT = re.compile(u'(\\d+)', re.UNICODE)
LINK_PREFIX = u'link:'


def row_key(row):
    """Host keys stay compatible; link keys encode BOTH actual UniqueIds.

    A JSON pair avoids delimiter collisions and keeps ids as lossless text in
    DataTables, immutable requests and workbook originals. Never use this key
    as a Document.GetElement argument before splitting it.
    """
    uid, link = _text(row.get('unique_id')), _text(row.get('link_unique_id'))
    return LINK_PREFIX + _text(json.dumps([link, uid], ensure_ascii=False,
                              separators=(',', ':'))) if link else uid


def split_row_key(key):
    key = _text(key)
    if not key.startswith(LINK_PREFIX):
        return u'', key
    pair = json.loads(key[len(LINK_PREFIX):])
    if (not isinstance(pair, list) or len(pair) != 2 or
            any(not isinstance(v, text_type) or not v for v in pair)):
        raise ValueError('Invalid linked row identity')
    return tuple(pair)


def is_linked(row):
    # Fail closed even for a malformed serialized link identity in a request.
    return bool(row.get('link_unique_id') or row.get('is_linked') or
                _text(row.get('unique_id')).startswith(LINK_PREFIX))


def _text(value):
    return u'' if value is None else text_type(value)


def _fold(value):
    value = _text(value)
    return value.casefold() if hasattr(value, 'casefold') else value.lower()


def _natural_key(value):
    # Tagged chunks remain comparable under both Python 2 and Python 3.
    # str.isdecimal / int() on non-ASCII digits are not reliable on IronPython
    # 2.7, so each \d run (ASCII or Arabic-Indic) is converted per character.
    return tuple(_digit_chunk(part) for part in _DIGIT_SPLIT.split(_fold(value)))


def _digit_chunk(part):
    if part and _DIGIT_SPLIT.match(part):
        try:
            if not part.strip(u'0123456789'):
                return (1, int(part))
            return (1, int(u''.join(text_type(unicodedata.decimal(ch)) for ch in part)))
        except (TypeError, ValueError):
            pass
    return (0, part)


def column_id(spec):
    """The same parameter on an instance and a type is two columns."""
    return u'{0}|{1}'.format(spec['key'], spec['owner'])


def with_type_spec(specs):
    """The fixed type selector is separate from optional parameter columns."""
    return [dict(TYPE_SPEC)] + [s for s in specs if column_id(s) != TYPE_COLUMN]


def type_choices(records, sort_keys=None):
    """Natural, exact labels; duplicate names and suffix collisions stay unique.

    records are (family, type name, text id). No Revit objects cross this seam.
    Returns canonical choices and the original names for ambiguity diagnostics.
    """
    names = dict((_text(tid), u'{0} : {1}'.format(family, name))
                 for family, name, tid in records)
    labels = dict(names)
    groups = {}
    for tid, label in labels.items():
        groups.setdefault(label, set()).add(tid)
    collisions = [label for label, ids in groups.items() if len(ids) > 1]
    while collisions:
        # Move every colliding group simultaneously, as in the original full
        # catalogue passes. Revisit only affected labels, including literal
        # suffix names which may collide with a newly disambiguated label.
        duplicates = [tid for label in collisions for tid in groups.pop(label)]
        touched = set()
        for tid in duplicates:
            labels[tid] += u' [{0}]'.format(tid)
            label = labels[tid]
            groups.setdefault(label, set()).add(tid)
            touched.add(label)
        collisions = [label for label in touched if len(groups[label]) > 1]
    keys = sort_keys if sort_keys is not None else {}
    for label in labels.values():
        keys[label] = (_natural_key(label), label)
    ordered = sorted(labels, key=lambda tid: (keys[labels[tid]], int(tid)))
    return ([(labels[tid], tid) for tid in ordered],
            [(names[tid], tid) for tid in ordered])


def parse_type_label(label, cell):
    """Exact name mapping followed by THIS element's valid-type check."""
    label = _text(label)
    matches = set(_text(tid) for name, tid in cell.get('catalogue', cell.get('choices', ()))
                  if name == label)
    aliases = set(_text(tid) for name, tid in cell.get('type_names', ()) if name == label)
    if len(matches) > 1 or (not matches and len(aliases) > 1):
        return None, False, u'ambiguous type name'
    if not matches:
        return None, False, u'Unknown type name'
    tid = next(iter(matches))
    if tid not in set(_text(cid) for cid in cell.get('valid_type_ids', ())):
        return None, False, u'Type is not valid for this element'
    return tid, False, u''


def write_plan(edits):
    """Stable type-first phases. Type transactions finish before parameter work."""
    return ([e for e in edits if e['column_id'] == TYPE_COLUMN],
            [e for e in edits if e['column_id'] != TYPE_COLUMN])


def spec_label(spec):
    if spec.get('schedule_heading'):
        return _text(spec['name'])
    return _text(spec['name']) + (u' · Type' if spec['owner'] == 'type' else u'')


def default_column_ids(specs):
    """Fixed row fields are always visible; parameters require a user choice."""
    return []


def order_specs(specs, chosen_ids):
    """Return only chosen specs, in user order, once per column identity."""
    by_id = {}
    for spec in specs:
        by_id.setdefault(column_id(spec), spec)
    result, seen = [], set()
    for key in chosen_ids:
        if key in by_id and key not in seen:
            result.append(by_id[key])
            seen.add(key)
    return result


def cell_text(row, column):
    """Display only: absent parameters do not acquire a synthetic value."""
    if column == 'source':
        return _text(row.get('source') or (u'Linked model' if is_linked(row) else u'This model'))
    if column in FIXED_FIELDS or column == 'status':
        return _text(row.get(column))
    return _text(row.get('cells', {}).get(column, {}).get('display'))


def cell_state(row, column):
    """Readonly takes precedence over value/empty for an existing cell.

    Fixed row fields have no parameter editability metadata: they are value,
    empty or absent. The UI decides which fixed fields have a separate editor.
    """
    if is_linked(row):
        return 'readonly'
    if column == 'source':
        return 'value'
    if column in FIXED_FIELDS or column == 'status':
        if column not in row:
            return 'absent'
        return 'value' if cell_text(row, column) else 'empty'
    cell = row.get('cells', {}).get(column)
    if cell is None:
        return 'absent'
    if not cell['editable']:
        return 'readonly'
    return 'value' if cell['has_value'] and cell_text(row, column) else 'empty'


def search_rows(rows, query, column_ids):
    """Case-insensitive literal substring search of each visible column."""
    query = _fold(query).strip()
    if not query:
        return list(rows)
    columns = FIXED_FIELDS + ('source',) + tuple(column_ids)
    return [row for row in rows
            if any(query in _fold(cell_text(row, column)) for column in columns)]


def filter_rows(rows, filters):
    """OR within a column, AND across columns; an empty allowed set matches none."""
    return [row for row in rows
            if all((cell_text(row, column) or BLANK) in values
                   for column, values in (filters or {}).items())]


def distinct_values(rows, column):
    values = set(cell_text(row, column) for row in rows)
    blank = u'' in values
    values.discard(u'')
    # Text breaks natural-key ties deterministically (e.g. D02 and D2).
    result = sorted(values, key=lambda value: (_natural_key(value), value))
    return ([BLANK] if blank else []) + result


def _sort_key(row, column):
    cell = row.get('cells', {}).get(column, {}) if column not in FIXED_FIELDS else {}
    raw = cell.get('raw')
    if (cell.get('storage') in ('Double', 'Integer') and
            isinstance(raw, integer_types + (float,)) and not isinstance(raw, bool)):
        return (0, raw)
    return (1, _natural_key(cell_text(row, column)))


def sort_rows(rows, column, descending=False):
    """Stable natural/raw-numeric sort; blanks stay last in either direction."""
    filled, blanks = [], []
    for row in rows:
        (filled if cell_text(row, column) else blanks).append(row)
    return sorted(filled, key=lambda row: _sort_key(row, column),
                  reverse=descending) + blanks


def category_tree(categories, query=u'', hide_unchecked=False, checked_ids=()):
    """Group matching category dictionaries without changing collector data."""
    query, checked = _fold(query).strip(), set(checked_ids)
    groups = {'model': [], 'annotation': []}
    for category in categories:
        kind = category['kind']
        if (kind in groups and query in _fold(category['name']) and
                (not hide_unchecked or category['id'] in checked)):
            groups[kind].append(category)
    return [{'kind': kind, 'label': label,
             'items': sorted(groups[kind], key=lambda item: _natural_key(item['name']))}
            for kind, label in (('model', u'Model'), ('annotation', u'Annotation'))
            if groups[kind]]


def tick_range(ordered_ids, anchor_id, clicked_id):
    ordered_ids = list(ordered_ids)
    if anchor_id not in ordered_ids or clicked_id not in ordered_ids:
        return [clicked_id]
    start, end = sorted((ordered_ids.index(anchor_id), ordered_ids.index(clicked_id)))
    return ordered_ids[start:end + 1]


def capabilities(rows, view):
    """Eligibility of ticked rows, never active-view geometry inference.

    Mixed ticks enable actions for the eligible subset. The Revit handler must
    re-resolve and use non-type rows (and geometry rows for spatial actions).
    Section Box uses/creates its own 3D view, even from a template or 2D view.
    """
    rows = list(rows)
    if not rows:
        return dict((action, (False, u'Tick rows first'))
                    for action in ('select', 'show', 'isolate', 'section_box'))
    if any(is_linked(row) for row in rows):
        return dict((action, (False, u'Linked element: model actions are unavailable in v1; untick linked rows'))
                    for action in ('select', 'show', 'isolate', 'section_box'))
    instances = [row for row in rows if not row['is_type'] and not row.get('is_new')]
    has_geometry = any(row['has_geometry'] for row in instances)
    selection = (True, u'') if instances else (False, u'Types cannot be selected in the model')
    spatial = (True, u'') if has_geometry else (False, u'Tick rows with geometry')
    isolate = spatial
    if has_geometry:
        if view.get('is_template', False):
            isolate = (False, u'Temporary isolate is unavailable in view templates')
        elif not view.get('can_temp_vis', False):
            isolate = (False, u'This view cannot temporarily isolate elements')
    return {'select': selection, 'show': selection,
            'isolate': isolate, 'section_box': spatial}


def status_text(total_rows, shown_rows, ticked, staged=0):
    """Footer counts, including the filtered total and optional staged cells."""
    noun = u'row' if total_rows == 1 else u'rows'
    if shown_rows == total_rows:
        label = u'{0:,} {1}'.format(total_rows, noun)
    else:
        label = u'Showing {0:,} of {1:,} {2}'.format(shown_rows, total_rows, noun)
    label += u' · {0:,} ticked'.format(ticked)
    if staged > 0:
        label += u' · {0:,} {1} staged'.format(staged, u'cell' if staged == 1 else u'cells')
    return label
