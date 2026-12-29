# -*- coding: utf-8 -*-
"""Sheet Studio: duplicate sheets. Call ONLY from Execute (via ssn_writes.run).

Title blocks are copied as elements, so every one of them keeps its type, place
and values. Anything that cannot be copied is named in the report; a view whose
copy cannot be placed is removed again, never left loose in the model.
"""
from Autodesk.Revit import DB
from System.Collections.Generic import List

from bainona.ids import id_int, make_id
from bainona.sheet_actions_logic import plan_duplicates
from bainona.sheet_data import _name, _parameter_key, edit_keys
from bec_sheet_engine import match_viewport_title
from ssn_apply import _blocked_reason, _blocks, _fresh_rows, _label
from ssn_writes import finish, has_collections, new_report, run_group, set_number_and_name, skip, step

VIEW_OPTIONS = {'empty': None, 'views': 'Duplicate', 'detailing': 'WithDetailing', 'dependent': 'AsDependent'}

try:
    text_type = unicode
except NameError:
    text_type = str


def _schedules(doc, sheet):
    return [inst for inst in DB.FilteredElementCollector(doc, sheet.Id).OfClass(DB.ScheduleSheetInstance)
            if not inst.IsTitleblockRevisionSchedule]


def _source_elements(doc, sheet, mode, legends, schedules):
    """Everything the copy reads or places again; checked for other users before writing."""
    found = [sheet] + _blocks(doc, sheet)
    if sheet.IsPlaceholder:
        return found
    for viewport_id in sheet.GetAllViewports():
        view = doc.GetElement(doc.GetElement(viewport_id).ViewId)
        if view is not None and (legends if view.ViewType == DB.ViewType.Legend else mode != 'empty'):
            found.append(view)
    if schedules:
        found.extend(doc.GetElement(inst.ScheduleId) for inst in _schedules(doc, sheet))
    return [element for element in found if element is not None]


def _raw(param):
    storage = param.StorageType
    if storage == DB.StorageType.String:
        return param.AsString() or u''
    if storage == DB.StorageType.Integer:
        return param.AsInteger()
    if storage == DB.StorageType.Double:
        return param.AsDouble()
    return id_int(param.AsElementId())


def _copy_values(source, target, notes):
    """Sheet parameters by identity (built-in id, GUID or project parameter id), never by name."""
    keys = edit_keys()
    skipped = set([keys['number'], keys['name']])
    collection = getattr(DB.BuiltInParameter, 'SHEET_COLLECTION', None)
    if collection is not None:
        skipped.add('builtin:' + str(int(collection)))
    targets = dict((_parameter_key(p), p) for p in target.Parameters)
    for param in source.Parameters:
        key = _parameter_key(param)
        if key in skipped or param.IsReadOnly or not param.HasValue or param.StorageType == getattr(DB.StorageType, 'None'):
            continue
        other = targets.get(key)
        try:
            if other is None or other.IsReadOnly:
                raise ValueError(u'read-only on the copy')
            value = _raw(param)
            if other.HasValue and _raw(other) == value:
                continue
            other.Set(param.AsElementId() if param.StorageType == DB.StorageType.ElementId else value)
            if _raw(other) != value:
                raise ValueError(u'Revit kept another value')
        except Exception as ex:
            notes.append(u'"{0}" not copied ({1})'.format(param.Definition.Name, ex))


def _copy_title_blocks(doc, source, target):
    blocks = _blocks(doc, source)
    if not blocks:
        return
    ids = List[DB.ElementId]()
    for block in blocks:
        ids.Add(block.Id)
    DB.ElementTransformUtils.CopyElements(source, ids, target, DB.Transform.Identity, DB.CopyPasteOptions())
    if len(_blocks(doc, target)) != len(blocks):
        raise ValueError(u'the title block could not be copied')


def _copy_revisions(doc, source, target, notes):
    """Issued revisions stay off the copy: Revit does not let anyone take them off again."""
    ids, issued = List[DB.ElementId](), 0
    for rid in source.GetAdditionalRevisionIds():
        if doc.GetElement(rid).Issued:
            issued += 1
        else:
            ids.Add(rid)
    target.SetAdditionalRevisionIds(ids)
    if issued:
        notes.append(u'{0} issued revision(s) not copied'.format(issued))


def _aligned_center(doc, source_viewport, view_id):
    """Box centre that puts the drawing itself where the source shows it.

    A copy can have a smaller outline (no detailing, tighter annotation crop), so equal box
    centres would move the drawing on the sheet. Outlines are in the view's own paper feet.
    """
    center = source_viewport.GetBoxCenter()
    old, new = doc.GetElement(source_viewport.ViewId).Outline, doc.GetElement(view_id).Outline
    du = 0.5 * ((new.Min.U + new.Max.U) - (old.Min.U + old.Max.U))
    dv = 0.5 * ((new.Min.V + new.Max.V) - (old.Min.V + old.Max.V))
    if source_viewport.Rotation == DB.ViewportRotation.Clockwise:
        du, dv = dv, -du
    elif source_viewport.Rotation == DB.ViewportRotation.Counterclockwise:
        du, dv = -dv, du
    return DB.XYZ(center.X + du, center.Y + dv, center.Z)


def _place(doc, target, view_id, source_viewport):
    """Place a view like its source viewport. False when Revit cannot place it (an empty view)."""
    if not DB.Viewport.CanAddViewToSheet(doc, target.Id, view_id):
        return False
    placed = DB.Viewport.Create(doc, target.Id, view_id, source_viewport.GetBoxCenter())
    if placed is None:
        return False
    if placed.GetTypeId() != source_viewport.GetTypeId():
        placed.ChangeTypeId(source_viewport.GetTypeId())
    if placed.Rotation != source_viewport.Rotation:
        placed.Rotation = source_viewport.Rotation
    doc.Regenerate()
    placed.SetBoxCenter(_aligned_center(doc, source_viewport, view_id))
    match_viewport_title(source_viewport, placed)
    return True


def _copy_viewports(doc, source, target, mode, legends, notes):
    option_name = VIEW_OPTIONS[mode]
    option = getattr(DB.ViewDuplicateOption, option_name) if option_name else None
    for viewport_id in source.GetAllViewports():
        viewport = doc.GetElement(viewport_id)
        view = doc.GetElement(viewport.ViewId)
        if view is None:
            continue
        if view.ViewType == DB.ViewType.Legend:
            if legends and not _place(doc, target, view.Id, viewport):
                notes.append(u'legend "{0}" could not be placed'.format(_name(view)))
            continue
        if option is None:
            continue
        if not view.CanViewBeDuplicated(option):
            notes.append(u'view "{0}" not copied: Revit cannot duplicate it this way'.format(_name(view)))
            continue
        copy_id = view.Duplicate(option)
        doc.Regenerate()
        if not _place(doc, target, copy_id, viewport):
            doc.Delete(copy_id)
            notes.append(u'view "{0}" not copied: its copy is empty in this mode, and Revit does not '
                         u'place an empty view'.format(_name(view)))


def _copy_schedules(doc, source, target):
    """Copied as elements: Revit refuses to create the later parts of some split schedules again."""
    instances = _schedules(doc, source)
    if not instances:
        return
    ids = List[DB.ElementId]()
    for inst in instances:
        ids.Add(inst.Id)
    DB.ElementTransformUtils.CopyElements(source, ids, target, DB.Transform.Identity, DB.CopyPasteOptions())
    shown = lambda sheet: sorted(id_int(inst.ScheduleId) for inst in _schedules(doc, sheet))
    if shown(target) != shown(source):
        raise ValueError(u'the schedules could not be copied')


def _copy(doc, source, item, mode, legends, schedules, revisions, values, notes):
    if source.IsPlaceholder:
        target = DB.ViewSheet.CreatePlaceholder(doc)
    else:
        target = DB.ViewSheet.Create(doc, DB.ElementId.InvalidElementId)
    set_number_and_name(doc, target, item['number'], item['name'], item['collection_id'])
    if not source.IsPlaceholder:
        _copy_title_blocks(doc, source, target)
        _copy_viewports(doc, source, target, mode, legends, notes)
        if schedules:
            _copy_schedules(doc, source, target)
    if revisions:
        _copy_revisions(doc, source, target, notes)
    if values:
        _copy_values(source, target, notes)
    doc.Regenerate()
    if target.SheetNumber != item['number']:
        raise ValueError(u'number read-back differs')
    return id_int(target.Id)


def duplicate(doc, request):
    """('duplicate', source ids, copies, mode, suffix, legends, schedules, revisions, values)."""
    unused, source_ids, copies, mode, suffix, legends, schedules, revisions, values = request
    if mode not in VIEW_OPTIONS or not 1 <= int(copies) <= 10:
        raise ValueError('Duplicate options are invalid.')
    report = new_report()
    collections = has_collections()
    fresh = _fresh_rows(doc, collections)
    by_id = dict((row['id'], row) for row in fresh)
    sources, rows, labels = {}, [], {}
    for sid in source_ids:
        sheet = doc.GetElement(make_id(int(sid)))
        if not isinstance(sheet, DB.ViewSheet):
            skip(report, u'Sheet id {0}'.format(sid), u'it no longer exists')
            continue
        label = _label(sheet)
        reason = _blocked_reason(doc, _source_elements(doc, sheet, mode, legends, schedules))
        if reason:
            skip(report, label, reason)
            continue
        sources[int(sid)], labels[int(sid)] = sheet, label
        rows.append(by_id[int(sid)])
    planned = plan_duplicates(rows, copies, suffix, fresh, collections)

    def operation():
        for item in planned:
            sid = item['source_id']
            label = u'{0} to {1}'.format(labels[sid], item['number'])
            if item['reason']:
                skip(report, label, item['reason'])
                continue
            notes = []
            new_id = step(doc, report, label, lambda item=item, sid=sid, notes=notes: _copy(
                doc, sources[sid], item, mode, legends, schedules, revisions, values, notes))
            if new_id is not None:
                report['new_ids'].append(new_id)
                report['notes'].extend(u'{0}: {1}'.format(item['number'], note) for note in notes)
    report['notes'] = []
    run_group(doc, 'Sheet Studio: Duplicate sheets', report, operation)
    finish(report, u'Duplicated')
    if report['new_ids'] and report['notes']:
        report['details'].extend(report['notes'])
        report['summary'] += u' · {0} not copied ({1})'.format(len(report['notes']), report['notes'][0])
    return report
