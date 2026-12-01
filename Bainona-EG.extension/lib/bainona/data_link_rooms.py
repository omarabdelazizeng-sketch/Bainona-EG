# -*- coding: utf-8 -*-
"""P4 spatial rows. Pure decisions first; Revit adapters run only in Execute.

Fixed parameters use documented BuiltInParameter identities, never labels.
Creation requests are detached JSON carried by the existing immutable edit wire.
"""
import json
from bainona import data_link_logic as logic
from bainona import data_link_values as values
from bainona.ids import id_int

CREATE_COLUMN = 'create|instance'
NUMBER = 'builtin:-1006901|instance'
NAME = 'builtin:-1006900|instance'
LEVEL = 'builtin:-1006916|instance'
PHASE = 'builtin:-1012112|instance'
AREA = 'builtin:-1006902|instance'
DEPARTMENT = 'builtin:-1006907|instance'
READ_ONLY = (LEVEL, PHASE, AREA)
CATEGORY_IDS = {'rooms': '-2000160', 'spaces': '-2003600'}


def fixed_specs(mode):
    records = [(NUMBER, 'Number', 'String'), (NAME, 'Name', 'String'),
               (LEVEL, 'Level', 'ElementId'), (PHASE, 'Phase', 'ElementId'),
               (AREA, 'Area', 'Double')]
    if mode == 'rooms':
        records.append((DEPARTMENT, 'Department', 'String'))
    return [dict(key=col.split('|')[0], owner='instance', name=name,
                 storage=storage, data_type='', group='Rooms & Spaces',
                 spatial_readonly=col in READ_ONLY) for col, name, storage in records]


def chosen_specs(specs, columns, mode):
    actual = dict((logic.column_id(s), s) for s in specs)
    fixed = [dict(actual.get(logic.column_id(s), s), name=s['name'],
                  spatial_readonly=s['spatial_readonly']) for s in fixed_specs(mode)]
    keys = set(logic.column_id(s) for s in fixed)
    return fixed + [s for s in logic.order_specs(specs, columns)
                    if logic.column_id(s) not in keys and logic.column_id(s) != logic.TYPE_COLUMN]


def status(placed, area, redundant=False, not_enclosed=False):
    if not placed:
        return 'Unplaced'
    # The warning also lists the winning room. Only zero-area members lose.
    if area == 0 and redundant:
        return 'Redundant'
    # A warning involving a positive-area winner must not override its geometry.
    if area == 0:
        return 'Not enclosed'
    return 'Placed'


def duplicate_key(phase, number, name):
    # Exact names/phase, preserve leading zeros and Arabic text.
    return (values.text(phase), values.text(number), values.text(name))


def validate_new(record, phases, levels, occupied):
    """Validate and reserve file order, INCLUDING otherwise invalid first rows."""
    errors = []
    phase = record.get('phase', '')
    matches = [pid for name, pid in phases if name == phase]
    if len(matches) != 1:
        errors.append('Phase is required and must match one phase name exactly')
    params = record.get('parameters', {})
    number, name = params.get(NUMBER, ''), params.get(NAME, '')
    if not number.strip():
        errors.append('Number is required')
    if not name.strip():
        errors.append('Name is required')
    if record.get('level') and record['level'] not in levels:
        errors.append('Level must be blank or match a level name exactly')
    key = duplicate_key(phase, number, name)
    if key in occupied:
        errors.append('Number + Name already exists in this phase (model or earlier file row)')
    occupied.add(key)
    if record.get('mode') not in CATEGORY_IDS:
        errors.append('Unknown room/space mode')
    return matches[0] if len(matches) == 1 else '', errors


def staged_row(record, specs):
    """New rows are review-only until Apply; edit the file and reimport to revise."""
    cells = {}
    displays = dict(record['parameters'])
    displays.update({PHASE: record['phase'], LEVEL: record.get('level', ''), AREA: ''})
    for spec in specs:
        col = logic.column_id(spec)
        cells[col] = dict(raw=None, display=displays.get(col, ''), has_value=False,
                          editable=False, storage=spec['storage'],
                          reason='New Excel row: clear and reimport to revise before creation')
    return dict(unique_id=record['unique_id'], element_id='', category_id=CATEGORY_IDS[record['mode']],
                category=record['mode'].title(), family='', type='', type_id='', type_unique_id='',
                is_type=False, has_geometry=False, is_new=True, cells=cells, status='New (unplaced)')


def creation_edit(record):
    return dict(unique_id=record['unique_id'], column_id=CREATE_COLUMN,
                text=json.dumps(record, ensure_ascii=False, sort_keys=True),
                original_raw='', original_has_value=False, type_unique_id='')


def collect_ids(doc, mode):
    from Autodesk.Revit import DB
    category = DB.BuiltInCategory.OST_Rooms if mode == 'rooms' else DB.BuiltInCategory.OST_MEPSpaces
    return list(DB.FilteredElementCollector(doc).OfCategory(category).WhereElementIsNotElementType().ToElementIds())


def context(doc, mode):
    """All phases and all rows, independent of UI filters, for duplicate guards."""
    from Autodesk.Revit import DB
    from bainona import data_link_collect as collect
    specs = fixed_specs(mode)
    rows = collect.read_rows(doc, collect_ids(doc, mode), specs, 'instances')
    if any(r.get('error') or any(col not in r['cells'] for col in (PHASE, NUMBER, NAME)) for r in rows):
        raise ValueError('Cannot prove duplicate guard: a room/space identity could not be read')
    phases = [(collect._name(p), values.text(id_int(p.Id))) for p in doc.Phases]
    phase_names = dict((pid, name) for name, pid in phases)
    if any(r['cells'][PHASE]['raw'] not in phase_names for r in rows):
        raise ValueError('Cannot prove duplicate guard: a room/space phase could not be resolved')
    occupied = set(duplicate_key(phase_names[r['cells'][PHASE]['raw']],
                  r['cells'][NUMBER]['raw'], r['cells'][NAME]['raw']) for r in rows)
    return dict(phases=phases, levels=[collect._name(level) for level in
                DB.FilteredElementCollector(doc).OfClass(DB.Level)], occupied=occupied)


def decorate(doc, rows, mode):
    """Warning definition ids only. Never infer redundancy from warning text."""
    from Autodesk.Revit import DB
    failures = getattr(getattr(DB, 'BuiltInFailures', None), 'RoomFailures', None)
    suffix = 'Rooms' if mode == 'rooms' else 'Spaces'
    redundant, unenclosed = set(), set()
    note = ''
    try:
        red_ids = [getattr(failures, n) for n in ('RoomsInSameRegion', 'RoomsInSameRegion' + suffix)
                   if hasattr(failures, n)]
        open_ids = [getattr(failures, n) for n in ('RoomNotEnclosed', 'RoomNotEnclosed' + suffix)
                    if hasattr(failures, n)]
        if not red_ids:
            raise ValueError('Redundant-room warning ids are unavailable')
        for warning in doc.GetWarnings():
            fid = warning.GetFailureDefinitionId()
            target = redundant if any(fid == key for key in red_ids) else (
                     unenclosed if any(fid == key for key in open_ids) else None)
            if target is not None:
                target.update(values.text(id_int(eid)) for eid in warning.GetFailingElements())
    except Exception as ex:
        redundant.clear()
        unenclosed.clear()
        note = 'Redundant status unavailable; Not enclosed is derived from Location/Area only: ' + values.text(ex)
    for row in rows:
        if row.get('error') or row.get('is_new'):
            continue
        element = doc.GetElement(row['unique_id'])
        if element is None:
            row['error'] = 'Element no longer exists'
            continue
        row['status'] = status(element.Location is not None, element.Area,
                               row['element_id'] in redundant, row['element_id'] in unenclosed)
        row['not_enclosed_warning'] = row['element_id'] in unenclosed
        for col in READ_ONLY:
            cell = row['cells'].get(col)
            if cell is not None:
                cell.update(editable=False, reason='Read-only spatial information')
    return note
