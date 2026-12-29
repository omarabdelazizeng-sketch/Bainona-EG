# -*- coding: utf-8 -*-
"""Version = 1.0.0.0
Date    = 22.11.2026

Merge duplicate annotation/graphic styles and delete unused styles.
Duplicate groups are suggestions; review the replacement you choose.

How-To:
1. Choose a kind, search, and review usage within the stated scan scope.
2. Choose Replace with for each source, or tick unused styles for purge.
3. Review the staged plan and pattern warning. Click the action twice to confirm.
4. Review the per-source report. Undo restores the completed action.

Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
- [22.11.2026] pending test -- Initial tool; verified per source before deletion.
"""
import os

from bainona.ids import id_int, make_id
from bainona.transactions import commit, assimilate, safe_rollback, CommitFailed
from bainona.merge_purge_logic import (
    KINDS, style_row, validate_plan, validate_deleted_ids, owned_internal_ids, text_type)

__title__ = 'Merge & Purge Styles'
__author__ = 'Omar Abdelaziz'

# Set by _main, or by the offline fake-API tests. Importing this file does no work.
DB = None
_pending_handles = []

REGION_SLOTS = ('ForegroundPatternId', 'BackgroundPatternId')
MATERIAL_SLOTS = ('SurfaceForegroundPatternId', 'SurfaceBackgroundPatternId',
                  'CutForegroundPatternId', 'CutBackgroundPatternId')


def _name(element):
    try:
        return text_type(element.Name)
    except Exception:
        return text_type(DB.Element.Name.__get__(element))


def _collect(doc, class_name):
    # Same OfClass collectors as bec_rename_engine._scan_anno_styles / patterns.
    # Its rename scanners omit rows and swallow scan errors; deletion cannot.
    cls = getattr(DB, class_name, None)
    if cls is None:
        raise RuntimeError('This Revit version does not expose {0}.'.format(class_name))
    return list(DB.FilteredElementCollector(doc).OfClass(cls))


def _rgb(color):
    return (int(color.Red), int(color.Green), int(color.Blue))


def _parameters_signature(element):
    # Exact built-in parameter values include font/size/bold/italic/width/color
    # and the many dimension options, without relying on translated labels.
    # Identity/metadata differences may cause conservative false negatives.
    ignored = set(int(getattr(DB.BuiltInParameter, key)) for key in (
        'SYMBOL_NAME_PARAM', 'ALL_MODEL_TYPE_NAME')
        if hasattr(DB.BuiltInParameter, key))
    values = []
    for parameter in element.Parameters:
        pid = id_int(parameter.Id)
        if pid is None or pid >= 0 or pid in ignored:
            continue
        storage = parameter.StorageType
        value = None
        if parameter.HasValue:
            if storage == DB.StorageType.String:
                value = parameter.AsString()
            elif storage == DB.StorageType.Double:
                value = parameter.AsDouble()
            elif storage == DB.StorageType.Integer:
                value = parameter.AsInteger()
            elif storage == DB.StorageType.ElementId:
                value = id_int(parameter.AsElementId())
        values.append((pid, text_type(storage), bool(parameter.HasValue), value))
    return tuple(sorted(values)) if values else None


def _signature(element, kind):
    if kind in ('text', 'dimension'):
        return _parameters_signature(element)
    if kind == 'filled_region':
        return (id_int(element.ForegroundPatternId), _rgb(element.ForegroundPatternColor),
                id_int(element.BackgroundPatternId), _rgb(element.BackgroundPatternColor),
                bool(element.IsMasking), int(element.LineWeight))
    if kind == 'line_pattern':
        return tuple((text_type(s.Type), float(s.Length))
                     for s in element.GetLinePattern().GetSegments())
    if kind == 'fill_pattern':
        pattern = element.GetFillPattern()
        grids = tuple((float(g.Angle), float(g.Offset), float(g.Shift),
                       float(g.Origin.U), float(g.Origin.V),
                       tuple(float(v) for v in g.GetSegments()))
                      for g in pattern.GetFillGrids())
        return (text_type(pattern.Target), text_type(pattern.HostOrientation),
                bool(pattern.IsSolidFill), grids)
    return None


def _internal_ids(element):
    """The type's own category-less sub-elements that Revit deletes with it."""
    try:
        dependents = element.GetDependentElements(None)
    except Exception:  # noqa: BLE001 -- older API / fake: fall back to the strict set
        return []
    doc = element.Document
    triples = []
    for eid in dependents:
        dep = doc.GetElement(eid)
        if dep is not None:
            try:
                name = text_type(DB.Element.Name.__get__(dep) or '')
            except Exception:  # noqa: BLE001 -- unreadable name: treat as named (excluded)
                name = None
            triples.append((id_int(eid), dep.GetType().Name, dep.Category is not None, name))
    return owned_internal_ids(id_int(element.Id), triples)


def _definitions(doc, kind):
    rows = []
    if kind == 'line_style':
        lines = doc.Settings.Categories.get_Item(DB.BuiltInCategory.OST_Lines)
        for category in lines.SubCategories:
            gs = category.GetGraphicsStyle(DB.GraphicsStyleType.Projection)
            if gs is None:
                raise RuntimeError('Line style has no Projection GraphicsStyle.')
            cid, sid = id_int(category.Id), id_int(gs.Id)
            name = text_type(category.Name)
            builtin = cid < 0 or sid < 0 or (name.startswith('<') and name.endswith('>'))
            weight = category.GetLineWeight(DB.GraphicsStyleType.Projection)
            signature = (_rgb(category.LineColor), int(weight) if weight is not None else None,
                         id_int(category.GetLinePatternId(DB.GraphicsStyleType.Projection)))
            row = style_row(kind, sid, name, 0, builtin, signature)
            allowed = [cid, sid]
            cut = category.GetGraphicsStyle(DB.GraphicsStyleType.Cut)
            if cut is not None:
                allowed.append(id_int(cut.Id))
            row.update(delete_id=cid, allowed_ids=allowed)
            rows.append(row)
        return rows
    classes = dict(text='TextNoteType', dimension='DimensionType',
                   filled_region='FilledRegionType', line_pattern='LinePatternElement',
                   fill_pattern='FillPatternElement')
    for element in _collect(doc, classes[kind]):
        sid = id_int(element.Id)
        subtype, builtin = None, sid < 0
        if kind == 'dimension':
            if not hasattr(element, 'StyleType'):
                raise RuntimeError('DimensionType.StyleType unavailable; scan stopped.')
            subtype = text_type(element.StyleType)
        elif kind == 'fill_pattern':
            pattern = element.GetFillPattern()
            subtype, builtin = text_type(pattern.Target), builtin or pattern.IsSolidFill
        try:
            signature = _signature(element, kind)
        except Exception:
            # A missing definition only disables signature matching, NEVER usage scanning.
            signature = None
        row = style_row(kind, sid, _name(element), 0, builtin, signature, subtype)
        row.update(delete_id=sid, allowed_ids=[sid] + _internal_ids(element))
        rows.append(row)
    if kind == 'line_pattern':
        sid = id_int(DB.LinePatternElement.GetSolidPatternId())
        if not any(r['id'] == sid for r in rows):
            row = style_row(kind, sid, '<Solid>', 0, True, ('solid',))
            row.update(delete_id=sid, allowed_ids=[sid])
            rows.append(row)
    return rows


def _categories(doc):
    seen, pending = set(), list(doc.Settings.Categories)
    while pending:
        category = pending.pop()
        cid = id_int(category.Id)
        if cid in seen:
            continue
        seen.add(cid)
        yield category
        pending.extend(list(category.SubCategories))


def _usage_map(doc, kind):
    """All in-scope users, no per-user error suppression. Counts mean slots for patterns."""
    uses = {}

    def add(sid, owner, slot, style=None):
        if sid is None:
            raise RuntimeError('Unreadable style identity; scan stopped.')
        uses.setdefault(sid, []).append((owner, slot, style))

    if kind in ('text', 'dimension', 'filled_region'):
        cls = dict(text='TextNote', dimension='Dimension', filled_region='FilledRegion')[kind]
        for element in _collect(doc, cls):
            add(id_int(element.GetTypeId()), element, 'type')
    elif kind == 'line_style':
        for curve in _collect(doc, 'CurveElement'):
            style = curve.LineStyle
            if style is None:
                raise RuntimeError('CurveElement has no readable LineStyle; scan stopped.')
            add(id_int(style.Id), curve, 'line')
    elif kind == 'line_pattern':
        for category in _categories(doc):
            for style in (DB.GraphicsStyleType.Projection, DB.GraphicsStyleType.Cut):
                # InvalidElementId explicitly means no stored slot (API contract).
                sid = id_int(category.GetLinePatternId(style))
                if sid == -1:
                    continue
                add(sid, category, 'category', style)
    elif kind == 'fill_pattern':
        for cls, slots in (('FilledRegionType', REGION_SLOTS), ('Material', MATERIAL_SLOTS)):
            for owner in _collect(doc, cls):
                for slot in slots:
                    if not hasattr(owner, slot):
                        raise RuntimeError('{0}.{1} unavailable; scan stopped.'.format(cls, slot))
                    sid = id_int(getattr(owner, slot))
                    if sid == -1:
                        continue
                    add(sid, owner, slot)
    return uses


def _scan_kind(doc, kind):
    rows = _definitions(doc, kind)
    uses = _usage_map(doc, kind)
    for row in rows:
        row['usage_count'] = len(uses.get(row['id'], []))
    return rows


def _scan(doc):
    rows, errors = [], []
    for kind in KINDS:
        try:
            rows.extend(_scan_kind(doc, kind))
        except Exception as ex:
            errors.append('{0}: {1}'.format(kind, text_type(ex)))
    return rows, errors


def _ref_ids(ref):
    owner, slot, style = ref
    if slot == 'category':
        # Categories are not Elements. The associated GraphicsStyle is an Element.
        gs = owner.GetGraphicsStyle(style)
        return [id_int(gs.Id)] if gs is not None else [id_int(owner.Id)]
    return [id_int(owner.Id)]


def _assert_editable(doc, ids):
    if not doc.IsWorkshared:
        return
    blocked = []
    for eid in sorted(set(ids)):
        if eid is None:
            raise RuntimeError('Unknown ownership identity; source skipped.')
        if eid <= 0:
            continue
        status = DB.WorksharingUtils.GetCheckoutStatus(doc, make_id(eid))
        if status == DB.CheckoutStatus.OwnedByOtherUser:
            blocked.append(eid)
    if blocked:
        raise RuntimeError('Not merged/deleted: {0} element(s) owned by others: {1}'.format(
            len(blocked), ', '.join(text_type(i) for i in blocked)))


def _read_ref(ref):
    owner, slot, style = ref
    if slot == 'type':
        return id_int(owner.GetTypeId())
    if slot == 'line':
        return id_int(owner.LineStyle.Id)
    if slot == 'category':
        return id_int(owner.GetLinePatternId(style))
    return id_int(getattr(owner, slot))


def _replace(doc, refs, target):
    tid = make_id(target['id'])
    for ref in refs:
        owner, slot, style = ref
        if slot == 'type':
            new_id = id_int(owner.ChangeTypeId(tid))
            if new_id not in (None, -1):
                raise RuntimeError('Unexpected replacement element; source rolled back.')
        elif slot == 'line':
            owner.LineStyle = doc.GetElement(tid)
        elif slot == 'category':
            owner.SetLinePatternId(tid, style)
        else:
            setattr(owner, slot, tid)


def _rollback(tx):
    safe_rollback(tx)
    try:
        return tx.GetStatus() in (DB.TransactionStatus.RolledBack, DB.TransactionStatus.Uninitialized)
    except Exception:
        return False


def _halt_pending(group, tx, reports):
    # No GetStatus, rollback, dispose, assimilation, refresh, or window reads here.
    _pending_handles.extend([group, tx])
    for report in reports:
        if report['result'] == 'Merged' or report['result'] == 'Deleted':
            report['result'] += ' within unresolved group; final outcome unknown'
    return reports, True


def _run_action(doc, action, payload, snapshot):
    """Called ONLY after ShowDialog returns. One source is an atomic transaction."""
    if action not in ('merge', 'purge'):
        raise ValueError('Unknown action.')
    index = dict((r['id'], r) for r in snapshot)
    if action == 'merge':
        validate_plan(snapshot, payload)
        jobs = list(payload)
    else:
        if len(set(payload)) != len(payload):
            raise ValueError('Repeated purge source.')
        jobs = []
        for sid in payload:
            row = index.get(sid)
            if row is None or row['is_builtin'] or row['usage_count'] != 0:
                raise ValueError('Only scanned, unused, non-built-in styles can be purged.')
            jobs.append(dict(source=sid, target=None))
    if not jobs:
        return [], False
    reports = []
    for job in jobs:
        original, target_old = index[job['source']], index.get(job['target'])
        reports.append(dict(source='{0} [{1}]'.format(original['name'], original['id']),
                            target=('{0} [{1}]'.format(target_old['name'], target_old['id'])
                                    if target_old else '-'), moved=0, result='Not run'))
    group = DB.TransactionGroup(doc, 'Merge & Purge Styles: {0}'.format(action))
    try:
        if group.Start() != DB.TransactionStatus.Started:
            raise RuntimeError('Transaction group did not start.')
        for position, job in enumerate(jobs):
            original = index[job['source']]
            target_old = index.get(job['target'])
            report = reports[position]
            tx = DB.Transaction(doc, 'Merge & Purge Styles: {0} [{1}]'.format(action, original['id']))
            try:
                if tx.Start() != DB.TransactionStatus.Started:
                    raise RuntimeError('Source transaction did not start.')
                # Re-resolve definitions and re-count INSIDE this source transaction.
                current = dict((r['id'], r) for r in _scan_kind(doc, original['kind']))
                source = current.get(original['id'])
                if source is None or source['is_builtin']:
                    raise RuntimeError('Source missing or protected; rescan required.')
                if source['name'] != original['name'] or source['subtype'] != original['subtype']:
                    raise RuntimeError('Source changed since preview; rescan required.')
                if source['signature'] != original['signature']:
                    raise RuntimeError('Source definition changed since preview; rescan required.')
                refs = _usage_map(doc, source['kind']).get(source['id'], [])
                ids = list(source['allowed_ids'])
                for ref in refs:
                    ids.extend(_ref_ids(ref))
                _assert_editable(doc, ids)
                if action == 'merge':
                    target = current.get(job['target'])
                    if target is None or target['name'] != target_old['name']:
                        raise RuntimeError('Target changed since preview; rescan required.')
                    if target['signature'] != target_old['signature']:
                        raise RuntimeError('Target definition changed since preview; rescan required.')
                    validate_plan([source, target], [job])
                    _replace(doc, refs, target)
                    doc.Regenerate()
                    remaining = len(_usage_map(doc, source['kind']).get(source['id'], []))
                    if remaining:
                        raise RuntimeError('still used by {0}'.format(remaining))
                    if any(_read_ref(ref) != target['id'] for ref in refs):
                        raise RuntimeError('Replacement read-back failed; source rolled back.')
                elif refs:
                    raise RuntimeError('still used by {0}'.format(len(refs)))
                else:
                    doc.Regenerate()
                    remaining = len(_usage_map(doc, source['kind']).get(source['id'], []))
                    if remaining:
                        raise RuntimeError('still used by {0}'.format(remaining))
                deleted = [id_int(eid) for eid in doc.Delete(make_id(source['delete_id']))]
                validate_deleted_ids(source['delete_id'], deleted, source['allowed_ids'])
                # Delete must never consume the target or any moved user.
                if action == 'merge':
                    doc.Regenerate()
                    if any(_read_ref(ref) != target['id'] for ref in refs):
                        raise RuntimeError('Post-delete read-back failed; source rolled back.')
                # Explicit name: the shared helper otherwise calls GetName AFTER
                # Commit, which would itself be an API call following Pending.
                commit(tx, 'Merge & Purge Styles: source')
                report.update(moved=len(refs) if action == 'merge' else 0,
                              result='Merged' if action == 'merge' else 'Deleted')
            except CommitFailed as ex:
                if ex.status == DB.TransactionStatus.Pending:
                    report['result'] = 'Pending; unresolved. Batch stopped; no further API calls.'
                    return _halt_pending(group, tx, reports)
                if not _rollback(tx):
                    report['result'] = 'Rollback unresolved; batch stopped.'
                    return _halt_pending(group, tx, reports)
                report['result'] = 'Not applied: {0}'.format(text_type(ex))
            except Exception as ex:
                # Regeneration failure forbids further reads; roll back and stop.
                if ex.__class__.__name__ == 'RegenerationFailedException':
                    if not _rollback(tx) or not _rollback(group):
                        report['result'] = 'Regeneration failed; rollback unresolved.'
                        return _halt_pending(group, tx, reports)
                    for previous in reports:
                        previous.update(moved=0, result='Action rolled back: regeneration failed.')
                    return reports, True
                if not _rollback(tx):
                    report['result'] = 'Rollback unresolved; batch stopped: {0}'.format(text_type(ex))
                    return _halt_pending(group, tx, reports)
                report['result'] = 'Not applied: {0}'.format(text_type(ex))
        assimilate(group, 'Merge & Purge Styles: {0}'.format(action))
    except CommitFailed as ex:
        if ex.status == DB.TransactionStatus.Pending:
            return _halt_pending(group, None, reports)
        if not _rollback(group):
            for report in reports:
                report['result'] = 'Action finalization and rollback unresolved.'
            return _halt_pending(group, None, reports)
        for report in reports:
            report.update(moved=0, result='Action not finalized: {0}'.format(text_type(ex)))
    except Exception as ex:
        if not _rollback(group):
            for report in reports:
                report['result'] = 'Action rollback unresolved: {0}'.format(text_type(ex))
            return _halt_pending(group, None, reports)
        for report in reports:
            report.update(moved=0, result='Action rolled back: {0}'.format(text_type(ex)))
    return reports, False


def _print_report(output, reports):
    output.print_table(
        table_data=[[r['source'], r['target'], r['moved'], r['result']] for r in reports],
        columns=['Source', 'Target', 'Moved users / slots', 'Result'],
        title='Merge & Purge Styles')


def _main():
    global DB
    from Autodesk.Revit import DB
    from pyrevit import script as pyscript
    from mp_window import MergePurgeWindow
    output = pyscript.get_output()
    output.print_md('**Merge & Purge Styles 1.0.0.0 (pending test)**')
    output.print_md('Loaded: `{0}`'.format(os.path.abspath(__file__)))
    uidoc = __revit__.ActiveUIDocument  # noqa: F821
    if uidoc is None:
        output.print_md('Open a project document first.')
        return
    doc = uidoc.Document
    if doc.IsFamilyDocument or doc.IsReadOnly:
        output.print_md('Open an editable project document first.')
        return
    state, status = {}, 'Review the scan scope before staging any deletion.'
    while True:
        rows, errors = _scan(doc)
        window = MergePurgeWindow(rows, state, status, errors)
        window.ShowDialog()
        state = window.session_state
        if not window.result_action:
            return
        try:
            reports, stopped = _run_action(doc, window.result_action, window.result_payload, rows)
        except Exception as ex:
            status = 'No action applied: {0}'.format(text_type(ex))
            continue
        _print_report(output, reports)
        if stopped:
            output.print_md('**Batch stopped. Resolve Revit failure processing before reopening the tool. '
                            'The final outcome may be unresolved; inspect the report.**')
            return  # No refresh, document reads or dialog reopen after Pending.
        done = sum(1 for r in reports if r['result'] in ('Merged', 'Deleted'))
        status = '{0} of {1} styles applied. Review the per-source output report.'.format(done, len(reports))
        # Keep only failed jobs, avoiding an accidental second click on successful sources.
        successful = set(window.result_payload[i]['source'] if window.result_action == 'merge'
                         else window.result_payload[i] for i, r in enumerate(reports)
                         if r['result'] in ('Merged', 'Deleted'))
        state['plan'] = [p for p in state.get('plan', []) if p['source'] not in successful]
        state['purge'] = [sid for sid in state.get('purge', []) if sid not in successful]


if __name__ == '__main__':
    _main()
