# -*- coding: utf-8 -*-
"""Sheet Studio: make new sheets and convert placeholders. Call ONLY from Execute (via ssn_writes.run).

The rows were planned in the window; numbers are checked again here against the
model as it is now. A sheet that cannot be made leaves nothing behind. A view that
Revit does not place is named in the report.
"""
import json

from Autodesk.Revit import DB

from bainona.ids import id_int, make_id
from bainona.sheet_actions_logic import with_reasons
from bainona.sheet_data import _name
from bec_sheet_engine import match_viewport_title
from ssn_apply import _blocked_reason, _blocks, _fresh_rows, _label
from ssn_duplicate import (VIEW_OPTIONS, _copy_schedules, _copy_title_blocks, _copy_values, _copy_viewports,
                           _source_elements)
from ssn_new_plan import pack_boxes, pick_slot, runs_over
from ssn_writes import finish, has_collections, new_report, run_group, set_number_and_name, skip, step

A1 = (0.0, 0.0, 2.76, 1.95)  # Feet: where views go on a sheet without a title block.


def _title_block_id(doc, type_id):
    """ElementId for a type id; None and 'template' mean that no new one is placed."""
    if type_id in (None, 'template'):
        return DB.ElementId.InvalidElementId
    symbol = doc.GetElement(make_id(int(type_id)))
    if (not isinstance(symbol, DB.FamilySymbol) or symbol.Category is None
            or id_int(symbol.Category.Id) != int(DB.BuiltInCategory.OST_TitleBlocks)):
        raise ValueError(u'the title block type no longer exists')
    return symbol.Id


def _template(doc, data):
    """The template sheet, or None. Stops everything when it cannot be read or copied."""
    if data['template_id'] is None:
        return None
    sheet = doc.GetElement(make_id(int(data['template_id'])))
    if not isinstance(sheet, DB.ViewSheet) or sheet.IsPlaceholder:
        raise ValueError(u'The template sheet no longer exists. Refresh and try again.')
    reason = _blocked_reason(doc, _source_elements(doc, sheet, data['mode'], data['legends'], data['schedules']))
    if reason:
        raise ValueError(u'The template sheet {0} cannot be copied: {1}'.format(_label(sheet), reason))
    return sheet


def _dress(doc, sheet, template, title_block, data, notes):
    """Give the sheet what the template has. The title block type itself was placed on creation."""
    if template is None:
        return
    if title_block == 'template':
        _copy_title_blocks(doc, template, sheet)
    _copy_viewports(doc, template, sheet, data['mode'], data['legends'], notes)
    if data['schedules']:
        _copy_schedules(doc, template, sheet)
    if data['values']:
        _copy_values(template, sheet, notes)


def _slots(doc, template):
    """Where the template sheet has its views (legends stay out), top left first."""
    if template is None:
        return []
    found = []
    for viewport_id in template.GetAllViewports():
        viewport = doc.GetElement(viewport_id)
        view = doc.GetElement(viewport.ViewId)
        if view is not None and view.ViewType != DB.ViewType.Legend:
            center = viewport.GetBoxCenter()
            found.append({'viewport': viewport, 'type': str(view.ViewType), 'order': (-round(center.Y, 1), center.X)})
    return sorted(found, key=lambda slot: slot['order'])


def _place_in_slot(placed, slot):
    source = slot['viewport']
    if placed.GetTypeId() != source.GetTypeId():
        placed.ChangeTypeId(source.GetTypeId())
    if placed.Rotation != source.Rotation:
        placed.Rotation = source.Rotation
    placed.SetBoxCenter(source.GetBoxCenter())
    match_viewport_title(source, placed)


def _box(item, sheet):
    """(left, bottom, right, top) of a placed view or schedule on its sheet."""
    box = item.GetBoxOutline() if isinstance(item, DB.Viewport) else item.get_BoundingBox(sheet)
    low, high = ((box.MinimumPoint, box.MaximumPoint) if isinstance(item, DB.Viewport) else (box.Min, box.Max))
    return low.X, low.Y, high.X, high.Y


def _area(doc, sheet):
    boxes = [block.get_BoundingBox(sheet) for block in _blocks(doc, sheet)]
    boxes = [box for box in boxes if box is not None]
    if not boxes:
        return A1
    return (min(box.Min.X for box in boxes), min(box.Min.Y for box in boxes),
            max(box.Max.X for box in boxes), max(box.Max.Y for box in boxes))


def _place_views(doc, sheet, view_ids, template, notes):
    """Views take the template's places first; the rest go side by side in the middle of the sheet."""
    slots, loose, count = _slots(doc, template), [], 0
    for vid in view_ids:
        view = doc.GetElement(make_id(int(vid)))
        if not isinstance(view, DB.View) or view.IsTemplate:
            notes.append(u'a view no longer exists')
            continue
        if isinstance(view, DB.ViewSchedule):
            loose.append(DB.ScheduleSheetInstance.Create(doc, sheet.Id, view.Id, DB.XYZ.Zero))
            count += 1
            continue
        placed = (DB.Viewport.Create(doc, sheet.Id, view.Id, DB.XYZ.Zero)
                  if DB.Viewport.CanAddViewToSheet(doc, sheet.Id, view.Id) else None)
        if placed is None:
            notes.append(u'view "{0}" not placed: it is empty or already on a sheet'.format(_name(view)))
            continue
        count += 1
        index = pick_slot(slots, str(view.ViewType))
        if index is None:
            loose.append(placed)
        else:
            _place_in_slot(placed, slots.pop(index))
    if view_ids and not count:
        raise ValueError(notes[0])
    if not loose:
        return
    doc.Regenerate()
    boxes = [_box(item, sheet) for item in loose]
    sizes, area = [(box[2] - box[0], box[3] - box[1]) for box in boxes], _area(doc, sheet)
    centres = pack_boxes(sizes, area)
    if runs_over(sizes, centres, area):
        notes.append(u'the views are too big for the sheet, so some run over its edge')
    for item, box, (x, y) in zip(loose, boxes, centres):
        move = DB.XYZ(x - 0.5 * (box[0] + box[2]), y - 0.5 * (box[1] + box[3]), 0)
        if isinstance(item, DB.Viewport):
            item.SetBoxCenter(item.GetBoxCenter() + move)
        else:
            item.Point = item.Point + move


def _create(doc, row, template, data, notes):
    if data['kind'] == 'placeholders':
        sheet = DB.ViewSheet.CreatePlaceholder(doc)
    else:
        sheet = DB.ViewSheet.Create(doc, _title_block_id(doc, row['title_block']))
    # A blank name keeps Revit's own default ("Unnamed").
    set_number_and_name(doc, sheet, row['number'], row['name'] or None)
    if data['kind'] != 'placeholders':
        _dress(doc, sheet, template, row['title_block'], data, notes)
        _place_views(doc, sheet, row['view_ids'], template, notes)
    doc.Regenerate()
    if sheet.SheetNumber != row['number']:
        raise ValueError(u'number read-back differs')
    return id_int(sheet.Id)


def _convert(doc, sheet, template, data, notes):
    number, name = sheet.SheetNumber, _name(sheet)
    sheet.ConvertToRealSheet(_title_block_id(doc, data['title_block']))
    doc.Regenerate()
    _dress(doc, sheet, template, data['title_block'], data, notes)
    doc.Regenerate()
    if sheet.IsPlaceholder or (sheet.SheetNumber, _name(sheet)) != (number, name):
        raise ValueError(u'Revit did not convert it')
    return id_int(sheet.Id)


def _run(doc, title, verb, noun, work):
    """work: [(label, reason or '', operation(notes) -> sheet id)] as one undo step."""
    report = new_report()
    remarks = []

    def operation():
        for label, reason, make in work:
            if reason:
                skip(report, label, reason)
                continue
            notes = []
            new_id = step(doc, report, label, lambda make=make, notes=notes: make(notes))
            if new_id is not None:
                report['new_ids'].append(new_id)
                remarks.extend(u'{0}: {1}'.format(label, note) for note in notes)
    run_group(doc, title, report, operation)
    finish(report, verb, noun)
    if report['new_ids'] and remarks:
        report['details'].extend(remarks)
        report['summary'] += u' · {0} to check ({1})'.format(len(remarks), remarks[0])
    return report


def create(doc, payload):
    data = json.loads(payload)
    if data['mode'] not in VIEW_OPTIONS or not data['rows']:
        raise ValueError('New sheet options are invalid.')
    placeholders = data['kind'] == 'placeholders'
    template = None if placeholders else _template(doc, data)
    collections = has_collections()
    rows = [dict(row, collection_id=-1) for row in data['rows']]
    with_reasons(rows, _fresh_rows(doc, collections), collections)
    work = []
    for row in rows:
        views = [doc.GetElement(make_id(int(vid))) for vid in row['view_ids']]
        reason = row['reason'] or _blocked_reason(doc, [view for view in views if view is not None])
        work.append((u'{0} {1}'.format('Placeholder' if placeholders else 'Sheet', row['number']), reason,
                     lambda notes, row=row: _create(doc, row, template, data, notes)))
    return _run(doc, 'Sheet Studio: New placeholders' if placeholders else 'Sheet Studio: New sheets',
                u'Created', 'placeholder' if placeholders else 'sheet', work)


def convert(doc, payload):
    data = json.loads(payload)
    if data['mode'] not in VIEW_OPTIONS or not data['rows']:
        raise ValueError('Convert options are invalid.')
    template = _template(doc, data)
    work = []
    for row in data['rows']:
        sheet = doc.GetElement(make_id(int(row['key'])))
        if not isinstance(sheet, DB.ViewSheet) or not sheet.IsPlaceholder:
            work.append((row['number'], u'it is no longer a placeholder', None))
            continue
        work.append((_label(sheet), _blocked_reason(doc, [sheet]),
                     lambda notes, sheet=sheet: _convert(doc, sheet, template, data, notes)))
    return _run(doc, 'Sheet Studio: Convert placeholders', u'Converted', 'placeholder', work)
