# -*- coding: utf-8 -*-
"""Sheet Studio: delete sheets. Call ONLY from Execute (via ssn_writes.run).

Views and schedules placed on a deleted sheet must survive, unless the user
ticked "also delete the views left unplaced". That list is an exact approval:
each view is checked again against the live model and nothing else may go with it.
"""
from Autodesk.Revit import DB

from bainona.ids import id_int, make_id
from bainona.sheet_data import _name, collect_sheet_rows
from bainona.sheet_studio_logic import counted, unplaced_delete_candidates
from bainona.transactions import commit, safe_rollback
from ssn_apply import _blocked_reason, _label
from ssn_writes import finish, new_report, run_group, skip, step

try:
    text_type = unicode
except NameError:
    text_type = str


def _switch_active(uidoc, deleting):
    """Leave a view that is about to be deleted. Must run BEFORE any transaction.

    Returns '' or the reason it was not possible."""
    if id_int(uidoc.ActiveView.Id) not in deleting:
        return u''
    doc = uidoc.Document
    candidates = [doc.GetElement(opened.ViewId) for opened in uidoc.GetOpenUIViews()]
    candidates.extend(DB.FilteredElementCollector(doc).OfClass(DB.ViewPlan))
    errors = []
    for view in candidates:
        if view is None or view.IsTemplate or id_int(view.Id) in deleting:
            continue
        try:
            uidoc.ActiveView = view
            if id_int(uidoc.ActiveView.Id) not in deleting:
                return u''
        except Exception as ex:
            errors.append(text_type(ex))
    return u'it is the active sheet and Revit could not switch to another view' + (
        u' ({0})'.format(errors[0]) if errors else u'')


def _placed_definitions(doc, sheet):
    ids = set(id_int(i) for i in sheet.GetAllPlacedViews())
    for inst in DB.FilteredElementCollector(doc, sheet.Id).OfClass(DB.ScheduleSheetInstance):
        if not inst.IsTitleblockRevisionSchedule:
            ids.add(id_int(inst.ScheduleId))
    return ids


def _touched(doc, sheet, saved_sets):
    found = [sheet] + list(DB.FilteredElementCollector(doc, sheet.Id).WhereElementIsNotElementType())
    found.extend(doc.GetElement(make_id(vid)) for vid in _placed_definitions(doc, sheet))
    found.extend(saved for saved, members in saved_sets if id_int(sheet.Id) in members)
    return [element for element in found if element is not None]


def _is_placed(doc, vid):
    return (any(id_int(v.ViewId) == vid for v in DB.FilteredElementCollector(doc).OfClass(DB.Viewport)) or
            any(id_int(s.ScheduleId) == vid for s in
                DB.FilteredElementCollector(doc).OfClass(DB.ScheduleSheetInstance)))


def _delete_sheet(doc, sheet):
    sid = id_int(sheet.Id)
    placed = _placed_definitions(doc, sheet)
    removed = set(id_int(i) for i in doc.Delete(sheet.Id))
    if sid not in removed or doc.GetElement(make_id(sid)) is not None:
        raise ValueError(u'Revit did not delete it')
    if any(doc.GetElement(make_id(vid)) is None for vid in placed):
        raise ValueError(u'deleting it would also delete a view or schedule placed on it')
    return sid


def _delete_views(doc, approved, all_views, report):
    """Inside the sheets' transaction. Returns the ids of the deleted views."""
    allowed, labels = set(), {}
    for vid in sorted(approved):
        view = doc.GetElement(make_id(vid))
        reason = u''
        if not isinstance(view, DB.View) or isinstance(view, DB.ViewSheet) or view.IsTemplate:
            reason = u'it is no longer available'
        elif _is_placed(doc, vid):
            reason = u'it is still on a sheet'
        else:
            # Dependents include the view's marker, which lives in another view.
            others = [doc.GetElement(i) for i in view.GetDependentElements(None)]
            others.extend(DB.FilteredElementCollector(doc, view.Id).WhereElementIsNotElementType())
            reason = _blocked_reason(doc, [view] + [element for element in others if element is not None])
        if reason:
            report['kept'].append(u'View {0}: kept, {1}'.format(_name(view) if view else vid, reason))
        else:
            allowed.add(vid)
            labels[vid] = _name(view)
    deleted = set()
    for vid in sorted(allowed):
        if vid in deleted:
            continue  # Already gone as an approved dependent of another view.
        sub = DB.SubTransaction(doc)
        try:
            sub.Start()
            removed = set(id_int(i) for i in doc.Delete(make_id(vid)))
            if vid not in removed:
                raise ValueError(u'Revit did not delete it')
            if (removed & all_views) - allowed:
                raise ValueError(u'deleting it would also delete a view you did not approve')
            commit(sub)
            deleted.update(removed & all_views)
        except Exception as ex:
            safe_rollback(sub)
            report['kept'].append(u'View {0}: kept, {1}'.format(labels[vid], ex))
    return deleted


def delete(uidoc, request):
    """('delete', sheet ids, approved view ids)."""
    unused, sheet_ids, view_ids = request
    doc = uidoc.Document
    report = new_report()
    report['kept'] = []
    ids = set(int(sid) for sid in sheet_ids)
    requested = set(int(vid) for vid in view_ids)
    approved, all_views = set(), set()
    if requested:
        rows = [row for row in collect_sheet_rows(doc) if row['id'] in ids]
        approved = requested & set(item['id'] for item in unplaced_delete_candidates(rows))
        all_views = set(id_int(view.Id) for view in DB.FilteredElementCollector(doc).OfClass(DB.View))
        report['kept'].extend(u'View id {0}: kept, it is on another sheet now'.format(vid)
                              for vid in sorted(requested - approved))
    switch_error = _switch_active(uidoc, ids | approved)
    active = id_int(uidoc.ActiveView.Id)
    if active in approved:
        approved.discard(active)
        report['kept'].append(u'View id {0}: kept, it is the active view'.format(active))
    saved_sets = [(saved, set(id_int(view.Id) for view in saved.Views))
                  for saved in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheetSet)]
    sheets = []
    for sid in sorted(ids):
        sheet = doc.GetElement(make_id(sid))
        if not isinstance(sheet, DB.ViewSheet):
            skip(report, u'Sheet id {0}'.format(sid), u'it no longer exists')
            continue
        reason = switch_error if sid == active else _blocked_reason(doc, _touched(doc, sheet, saved_sets))
        if reason:
            skip(report, _label(sheet), reason)
        else:
            sheets.append(sheet)
    deleted_views = set()

    def operation():
        for sheet in sheets:
            step(doc, report, _label(sheet), lambda sheet=sheet: _delete_sheet(doc, sheet))
        if approved and report['done']:
            doc.Regenerate()
            deleted_views.update(_delete_views(doc, approved, all_views, report))
    run_group(doc, 'Sheet Studio: Delete sheets', report, operation)
    finish(report, u'Deleted')
    if deleted_views:
        report['summary'] += u' · {0} deleted'.format(counted(len(deleted_views), 'view'))
    if report['kept']:
        report['details'].extend(report['kept'])
        report['summary'] += u' · {0} kept'.format(counted(len(report['kept']), 'view'))
    return report
