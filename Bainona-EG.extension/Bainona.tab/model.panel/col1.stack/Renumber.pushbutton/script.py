# -*- coding: utf-8 -*-
__title__ = 'Renumber'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Date    = 21.11.2026

Number any elements in an order you control (by pick, line, path or sort).

How-To:
1. Choose a scope and tick categories.
2. Select a target parameter (String or Integer).
3. Configure number format (prefix, start, step, pad, suffix, tokens).
4. Choose an ordering mode (Pick, Along a line, Along a path, or Automatic sort).
5. Preview and click Apply.

Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
- [21.11.2026] pending test -- First build: number elements by pick order, line, path or sort with live preview
"""

import os
import sys

from pyrevit import script
from Autodesk.Revit import DB
from Autodesk.Revit import Exceptions
from Autodesk.Revit.UI import TaskDialog
from Autodesk.Revit.UI.Selection import ObjectType, ISelectionFilter

from bainona.ids import id_int, make_id
from bainona.transactions import commit, assimilate, safe_rollback, CommitFailed, TransactionStatus
from bainona.renumber_logic import (
    keep_pick_order,
    order_along_line,
    order_along_polyline,
)
from rn_window import OA_RenumberWindow


def _failures_preprocessor(details):
    """IFailuresPreprocessor that logs warnings without popping Revit dialogs."""
    class _Failures(DB.IFailuresPreprocessor):
        def PreprocessFailures(self, accessor):
            has_error = False
            for failure in accessor.GetFailureMessages():
                details.append(u'Revit: ' + failure.GetDescriptionText())
                if failure.GetSeverity() == DB.FailureSeverity.Error:
                    has_error = True
            return (DB.FailureProcessingResult.ProceedWithRollBack if has_error
                    else DB.FailureProcessingResult.Continue)

    return _Failures()


class _CategorySelectionFilter(ISelectionFilter):
    """Only allow picking elements belonging to the ticked categories."""
    def __init__(self, allowed_cat_ids):
        self.allowed_cat_ids = set()
        for cid in allowed_cat_ids:
            try:
                self.allowed_cat_ids.add(int(cid))
            except (ValueError, TypeError):
                pass

    def AllowElement(self, elem):
        if elem and elem.Category:
            cid = id_int(elem.Category.Id)
            return cid in self.allowed_cat_ids
        return False

    def AllowReference(self, ref, point):
        return False


def _element_location_point(elem):
    """Extract location coordinates (LocationPoint, LocationCurve midpoint, or bbox centre)."""
    loc = getattr(elem, 'Location', None)
    if loc is not None:
        if hasattr(loc, 'Point') and loc.Point is not None:
            p = loc.Point
            return (p.X, p.Y, getattr(p, 'Z', 0.0))
        if hasattr(loc, 'Curve') and loc.Curve is not None:
            c = loc.Curve
            p = c.Evaluate(0.5, True)
            return (p.X, p.Y, getattr(p, 'Z', 0.0))
    bb = elem.get_BoundingBox(None)
    if bb is not None:
        min_p = bb.Min
        max_p = bb.Max
        return ((min_p.X + max_p.X) * 0.5,
                (min_p.Y + max_p.Y) * 0.5,
                (min_p.Z + max_p.Z) * 0.5)
    return None


def _resolve_target_param(doc, elem, target_spec):
    from System import Enum, Guid
    key = target_spec.get('key', '')
    owner = target_spec.get('owner', 'instance')
    target = elem
    if owner == 'type':
        type_id = elem.GetTypeId()
        if type_id is None or id_int(type_id) in (None, -1):
            return None, 'No type available'
        target = doc.GetElement(type_id)
        if target is None:
            return None, 'Type element not found'

    kind, identity = key.split(':', 1)
    param = None
    if kind == 'builtin':
        bip = Enum.ToObject(DB.BuiltInParameter, int(identity))
        param = target.get_Parameter(bip)
    elif kind == 'guid':
        guid = Guid(identity)
        param = target.get_Parameter(guid)
    elif kind == 'parameter':
        pe = doc.GetElement(make_id(identity))
        if isinstance(pe, DB.ParameterElement):
            param = target.get_Parameter(pe.GetDefinition())

    # Never fall back to LookupParameter(name): two parameters can share a
    # name, and a write by name can land on the wrong one (CLAUDE.md contract).
    if param is None:
        return None, 'Parameter not on this element'
    return param, None


def _order_elements_along_line(doc, uidoc, session_state, pt1, pt2, tol):
    ticked_cats = set(session_state.get('ticked_category_ids', []))
    collector = DB.FilteredElementCollector(doc, uidoc.ActiveView.Id).WhereElementIsNotElementType()
    points = []
    for elem in collector:
        if elem.Category and str(id_int(elem.Category.Id)) in ticked_cats:
            pt = _element_location_point(elem)
            if pt is not None:
                points.append((str(elem.UniqueId), pt))

    a = (pt1.X, pt1.Y, pt1.Z)
    b = (pt2.X, pt2.Y, pt2.Z)
    return order_along_line(points, a, b, tolerance=tol)


def _order_elements_along_polyline(doc, uidoc, session_state, vertices, tol):
    ticked_cats = set(session_state.get('ticked_category_ids', []))
    collector = DB.FilteredElementCollector(doc, uidoc.ActiveView.Id).WhereElementIsNotElementType()
    points = []
    for elem in collector:
        if elem.Category and str(id_int(elem.Category.Id)) in ticked_cats:
            pt = _element_location_point(elem)
            if pt is not None:
                points.append((str(elem.UniqueId), pt))

    v_coords = [(v.X, v.Y, getattr(v, 'Z', 0.0)) for v in vertices]
    return order_along_polyline(points, v_coords, tolerance=tol)


def _apply_renumber(doc, items_to_apply, target_spec, output, is_clear=False):
    target_storage = target_spec.get('storage', 'String')
    target_owner = target_spec.get('owner', 'instance')

    tg = DB.TransactionGroup(doc, "Renumber")
    tg.Start()

    results = []
    failures_log = []
    BATCH_SIZE = 100

    try:
        for i in range(0, len(items_to_apply), BATCH_SIZE):
            batch = items_to_apply[i:i + BATCH_SIZE]
            batch_num = (i // BATCH_SIZE) + 1
            tx = DB.Transaction(doc, "Renumber batch {0}".format(batch_num))
            options = tx.GetFailureHandlingOptions()
            options.SetFailuresPreprocessor(_failures_preprocessor(failures_log))
            options.SetClearAfterRollback(True)
            tx.SetFailureHandlingOptions(options)

            tx.Start()
            for item in batch:
                uid = item.get('unique_id')
                new_val = item.get('new_value')
                old_val = item.get('current_value', '')
                elem_id = item.get('element_id', '')
                cat_name = item.get('category', '')

                # 1. Re-resolve element by UniqueId
                elem = doc.GetElement(uid)
                if elem is None:
                    results.append((elem_id, cat_name, old_val, new_val, 'Skipped: Element no longer exists'))
                    continue

                # 2. Check worksharing editability
                if doc.IsWorkshared:
                    checkout = DB.WorksharingUtils.GetCheckoutStatus(doc, elem.Id)
                    if checkout == DB.CheckoutStatus.OwnedByOtherUser:
                        results.append((elem_id, cat_name, old_val, new_val, 'Skipped: Owned by another user'))
                        continue

                param, err = _resolve_target_param(doc, elem, target_spec)
                if param is None:
                    results.append((elem_id, cat_name, old_val, new_val, 'Skipped: ' + (err or 'Parameter not found')))
                    continue

                if param.IsReadOnly:
                    results.append((elem_id, cat_name, old_val, new_val, 'Skipped: Parameter is read-only'))
                    continue

                # 3. Set the value
                try:
                    if target_storage == 'Integer':
                        int_val = int(new_val) if new_val is not None and str(new_val) != '' else 0
                        param.Set(int_val)
                        read_back = str(param.AsInteger())
                    else:
                        str_val = unicode(new_val) if new_val is not None else u''
                        param.Set(str_val)
                        read_back = param.AsString() or u''
                except (ValueError, TypeError):
                    results.append((elem_id, cat_name, old_val, new_val, 'Skipped: Non-numeric value for Integer parameter'))
                    continue
                except Exception as ex:
                    results.append((elem_id, cat_name, old_val, new_val, 'Skipped: ' + str(ex)))
                    continue

                # 4. Read back and compare with what was asked for
                expected = (str(int_val) if target_storage == 'Integer' else str_val)
                if read_back != expected:
                    results.append((elem_id, cat_name, old_val, read_back,
                                    'Value did not stick (asked {0})'.format(expected)))
                    continue
                action_label = 'Cleared' if is_clear else 'Renumbered'
                results.append((elem_id, cat_name, old_val, read_back, action_label))

            commit(tx)

        assimilate(tg)

    except Exception as ex:
        if isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending:
            # Pending: Revit still owns the outcome. No rollback, no further API calls.
            results = [(r[0], r[1], r[2], r[3], 'Unresolved (Pending)' if r[4] in ('Renumbered', 'Cleared') else r[4])
                       for r in results]
            output.print_md('**[STOPPED] A Renumber commit is Pending (unresolved failures). '
                            'Resolve them in Revit; the result is not known yet.**')
        else:
            safe_rollback(tg)
            # The whole group rolled back: nothing above was saved, whatever the rows say.
            results = [(r[0], r[1], r[2], r[3], 'Rolled back' if r[4] in ('Renumbered', 'Cleared') else r[4])
                       for r in results]
            output.print_md('**[ERROR] Renumber failed and was rolled back; nothing was saved: {0}**'.format(ex))

    # PyRevit report table
    action_title = 'Clear Values Summary' if is_clear else 'Renumber Summary'
    output.print_md('## ' + action_title)
    table_data = [[r[0], r[1], r[2], r[3], r[4]] for r in results]
    output.print_table(
        table_data=table_data,
        title=action_title,
        columns=['Element ID', 'Category', 'Old Value', 'New Value', 'Status']
    )

    success_tag = 'Cleared' if is_clear else 'Renumbered'
    success_count = sum(1 for r in results if r[4] == success_tag)
    skipped_count = len(results) - success_count
    output.print_md(
        '**{0}:** {1} &nbsp;|&nbsp; **Skipped:** {2}'.format(success_tag, success_count, skipped_count)
    )
    if failures_log:
        output.print_md('### Revit Warnings\n' + '\n'.join('- ' + f for f in failures_log[:10]))


def main():
    output = script.get_output()
    output.print_md('Renumber | Version = 1.0.0.0 | `{0}`'.format(os.path.abspath(__file__)))

    doc = __revit__.ActiveUIDocument.Document
    uidoc = __revit__.ActiveUIDocument

    session_state = {}

    while True:
        window = OA_RenumberWindow(doc, uidoc, session_state)
        dialog_res = window.ShowDialog()
        action = window.result_action
        session_state = window.get_session_state()

        if not action:
            break

        if action == 'pick':
            active_view = uidoc.ActiveView
            if active_view is None or active_view.ViewType in (
                    DB.ViewType.Schedule, DB.ViewType.DrawingSheet,
                    DB.ViewType.Report, DB.ViewType.SystemBrowser):
                TaskDialog.Show(__title__,
                                'Picking elements requires a model view (Plan, Section, Elevation, or 3D).\n'
                                'Active view is a schedule or sheet.')
                continue

            ticked_cats = session_state.get('ticked_category_ids', [])
            sel_filter = _CategorySelectionFilter(ticked_cats)
            picked = list(session_state.get('picked_ids', []))

            try:
                while True:
                    ref = uidoc.Selection.PickObject(
                        ObjectType.Element,
                        sel_filter,
                        "Pick elements in order — Esc to finish"
                    )
                    if ref is not None:
                        elem = doc.GetElement(ref.ElementId)
                        if elem is not None:
                            uid = str(elem.UniqueId)
                            if uid not in picked:
                                picked.append(uid)
            except Exceptions.OperationCanceledException:
                pass
            except Exception:
                pass

            session_state['picked_ids'] = keep_pick_order(picked)
            session_state['ordering_mode'] = 'pick'
            continue

        elif action == 'line':
            active_view = uidoc.ActiveView
            if active_view is None or active_view.ViewType in (
                    DB.ViewType.Schedule, DB.ViewType.DrawingSheet,
                    DB.ViewType.Report, DB.ViewType.SystemBrowser):
                TaskDialog.Show(__title__,
                                'Drawing a line requires a plan or model view.\n'
                                'Active view is a schedule or sheet.')
                continue

            try:
                pt1 = uidoc.Selection.PickPoint("Click first point of line — Esc to cancel")
                pt2 = uidoc.Selection.PickPoint("Click second point of line — Esc to cancel")
            except Exceptions.OperationCanceledException:
                pt1, pt2 = None, None
            except Exception:
                pt1, pt2 = None, None

            if pt1 is not None and pt2 is not None:
                tol = 500.0
                ordered_ids = _order_elements_along_line(doc, uidoc, session_state, pt1, pt2, tol)
                session_state['line_ordered_ids'] = ordered_ids
                session_state['ordering_mode'] = 'line'
            continue

        elif action == 'path':
            active_view = uidoc.ActiveView
            if active_view is None or active_view.ViewType in (
                    DB.ViewType.Schedule, DB.ViewType.DrawingSheet,
                    DB.ViewType.Report, DB.ViewType.SystemBrowser):
                TaskDialog.Show(__title__,
                                'Drawing a path requires a plan or model view.\n'
                                'Active view is a schedule or sheet.')
                continue

            vertices = []
            try:
                p0 = uidoc.Selection.PickPoint("Click first point of path — Esc to cancel")
                if p0 is not None:
                    vertices.append(p0)
                    while True:
                        p = uidoc.Selection.PickPoint("Click next point of path — Esc to finish")
                        if p is not None:
                            vertices.append(p)
            except Exceptions.OperationCanceledException:
                pass
            except Exception:
                pass

            if len(vertices) >= 2:
                tol = 500.0
                ordered_ids = _order_elements_along_polyline(doc, uidoc, session_state, vertices, tol)
                session_state['path_ordered_ids'] = ordered_ids
                session_state['ordering_mode'] = 'path'
            continue

        elif action == 'apply':
            items = window.result_payload.get('items', [])
            spec = window.result_payload.get('target_spec', {})
            _apply_renumber(doc, items, spec, output, is_clear=False)
            break

        elif action == 'clear':
            items = window.result_payload.get('items', [])
            spec = window.result_payload.get('target_spec', {})
            _apply_renumber(doc, items, spec, output, is_clear=True)
            break


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
