# -*- coding: utf-8 -*-
"""Sheet Studio writes. Call ONLY after the modal window has returned.

No preferences, saves, synchronisation or coordinate publication here. The
caller keeps failed edits in memory and stops the loop on unresolved status.
"""
import uuid
from Autodesk.Revit import DB
from bainona.ids import id_int, make_id
from bainona.transactions import commit, assimilate, safe_rollback
from bainona.sheet_data import (_parameter_readers, _parameter_key, edit_keys,
                               is_yesno, _name, collect_sheet_rows)
from bainona.sheet_studio_logic import validate_sheet_edits, counted, unplaced_delete_candidates
from bec_sheet_csv import param_value_string

# Keep native wrappers alive if Revit defers failure handling. The script exits
# without opening another modal window or starting another transaction.
_unresolved_handles = []

try:
    text_type = unicode
except NameError:
    text_type = str


class UnresolvedTransaction(Exception):
    pass


def _report():
    return {'summary': '', 'details': [], 'unresolved': False,
            'applied_edits': [], 'new_ids': [], 'skipped': {}, 'deleted_ids': [], 'deleted_view_ids': []}


def _tag(sheet):
    return u'{0} — {1} [id {2}]'.format(sheet.SheetNumber, _name(sheet), id_int(sheet.Id))


def _skip(report, sid, label, reason):
    report['skipped'][sid] = reason
    report['details'].append(u'{0}: skipped — {1}'.format(label, reason))


def _status(tx):
    return tx.GetStatus() if tx is not None else DB.TransactionStatus.Uninitialized


def _rollback(tx):
    """Do not conflate Pending, failed rollback and confirmed rollback."""
    if tx is None:
        return
    state = _status(tx)
    if state == DB.TransactionStatus.Pending:
        _unresolved_handles.append(tx)
        raise UnresolvedTransaction('Revit transaction is Pending; its final outcome is unresolved.')
    if state == DB.TransactionStatus.Started:
        safe_rollback(tx)
        if _status(tx) != DB.TransactionStatus.RolledBack:
            _unresolved_handles.append(tx)
            raise UnresolvedTransaction('Revit did not confirm rollback (status: {0}).'.format(_status(tx)))
    elif state not in (DB.TransactionStatus.Uninitialized, DB.TransactionStatus.Committed,
                       DB.TransactionStatus.RolledBack):
        _unresolved_handles.append(tx)
        raise UnresolvedTransaction('Unexpected transaction status: {0}; rollback is unconfirmed.'.format(state))


def _commit(tx):
    try:
        commit(tx)
    except Exception:
        if _status(tx) == DB.TransactionStatus.Pending:
            _unresolved_handles.append(tx)
            raise UnresolvedTransaction('Revit returned Pending; do not continue until failure handling finishes.')
        raise


class _Failures(DB.IFailuresPreprocessor):
    def __init__(self, details):
        self.details = details

    def PreprocessFailures(self, accessor):
        has_error = False
        for failure in accessor.GetFailureMessages():
            self.details.append(u'Revit: ' + failure.GetDescriptionText())
            if failure.GetSeverity() == DB.FailureSeverity.Error:
                has_error = True
        return (DB.FailureProcessingResult.ProceedWithRollBack if has_error
                else DB.FailureProcessingResult.Continue)


def _start(doc, name, details):
    tx = DB.Transaction(doc, name)
    try:
        if tx.Start() != DB.TransactionStatus.Started:
            raise RuntimeError('Could not start ' + name)
        options = tx.GetFailureHandlingOptions()
        options.SetFailuresPreprocessor(_Failures(details))
        options.SetClearAfterRollback(True)
        options.SetForcedModalHandling(True)
        tx.SetFailureHandlingOptions(options)
    except Exception:
        _rollback(tx)
        raise
    return tx


def _group(doc, name):
    group = DB.TransactionGroup(doc, name)
    try:
        if group.Start() != DB.TransactionStatus.Started:
            raise RuntimeError('Could not start ' + name)
    except Exception:
        _rollback(group)
        raise
    return group


def _assimilate(group):
    try:
        assimilate(group)
    except Exception:
        if _status(group) == DB.TransactionStatus.Pending:
            raise UnresolvedTransaction('Transaction group completion is Pending; outcome unresolved.')
        raise


def _finish_failure(report, group, tx, ex):
    if isinstance(ex, UnresolvedTransaction):
        _unresolved_handles.extend([handle for handle in (group, tx) if handle is not None])
        report['unresolved'] = True
        report['details'].append(text_type(ex))
        report['summary'] = 'Unresolved Revit transaction — stopped; applied counts are unconfirmed'
        return
    try:
        _rollback(tx)
        _rollback(group)
    except UnresolvedTransaction as rollback_ex:
        report['unresolved'] = True
        report['details'].append(text_type(rollback_ex))
    report['details'].append(text_type(ex))
    if report['unresolved']:
        report['summary'] = 'Unresolved Revit transaction — stopped; applied counts are unconfirmed'
    else:
        report['applied_edits'] = []
        report['new_ids'] = []
        report['deleted_ids'] = []
        report['deleted_view_ids'] = []
        report['summary'] = 'Operation rolled back — no changes applied'


def _blocks(doc, sheet):
    return list(DB.FilteredElementCollector(doc, sheet.Id)
                .OfCategory(DB.BuiltInCategory.OST_TitleBlocks).WhereElementIsNotElementType())


def _editable(doc, elements):
    """Ownership is checked BEFORE opening a transaction (local cache caveat).

    A stale worksharing cache cannot prove ownership; native write errors remain
    row failures. We never borrow, synchronise or relinquish on the user's behalf.
    """
    if doc.IsReadOnly:
        return 'document is read-only'
    seen = set()
    for element in elements:
        if element is None:
            return 'an element no longer exists'
        eid = id_int(element.Id)
        if eid in seen:
            continue
        seen.add(eid)
        if not element.IsValidObject:
            return 'element {0} is no longer valid'.format(eid)
        if id_int(element.GroupId) not in (None, -1):
            return 'element {0} belongs to a group'.format(eid)
        if not doc.IsWorkshared:
            continue
        status = DB.WorksharingUtils.GetCheckoutStatus(doc, element.Id)
        if status == DB.CheckoutStatus.OwnedByOtherUser:
            owner = DB.WorksharingUtils.GetWorksharingTooltipInfo(doc, element.Id).Owner or 'another user'
            return 'owned by {0} (element {1})'.format(owner, eid)
        if hasattr(DB.WorksharingUtils, 'GetModelUpdatesStatus'):
            update = DB.WorksharingUtils.GetModelUpdatesStatus(doc, element.Id)
            if update in (DB.ModelUpdatesStatus.UpdatedInCentral, DB.ModelUpdatesStatus.DeletedInCentral):
                return 'element {0} is not current with central ({1})'.format(eid, update)
        workset = doc.GetWorksetTable().GetWorkset(element.WorksetId)
        if workset is not None and workset.Owner and workset.Owner.lower() != doc.Application.Username.lower():
            return 'workset owned by {0} (element {1})'.format(workset.Owner, eid)
    return ''


def _resolve(doc, sheet, key):
    reader = _parameter_readers(doc, [key]).get(key)
    param = sheet.get_Parameter(reader) if reader is not None else None
    if param is None:
        raise ValueError('parameter {0} is unavailable on this sheet'.format(key))
    if param.IsReadOnly:
        raise ValueError('parameter {0} is read-only'.format(key))
    return param


def _read_value(doc, sheet, key):
    keys = edit_keys()
    if key == keys['number']:
        return sheet.SheetNumber
    if key == keys['name']:
        return _name(sheet)
    if key == keys['title_block']:
        return sorted(id_int(block.GetTypeId()) for block in _blocks(doc, sheet))
    return param_value_string(_resolve(doc, sheet, key))


def _double_text_matches(doc, param, text):
    """An equivalent value is a successful no-op; an invalid unit string is not."""
    if doc is None:
        return False
    try:
        import clr
        from System import Double
        definition = param.Definition
        spec = definition.GetDataType() if hasattr(definition, 'GetDataType') else definition.GetSpecTypeId()
        parsed = clr.Reference[Double]()
        ok = DB.UnitFormatUtils.TryParse(doc.GetUnits(), spec, text, parsed)
        return bool(ok) and _same_raw(parsed.Value, param.AsDouble())
    except Exception:
        # Failure to prove equivalence cannot turn a refused parse into success.
        return False


def _write_param(param, value, doc=None):
    """Blank means clear; never interpret an empty cell as 'no change'."""
    text = '' if value is None else text_type(value)
    if param.StorageType == DB.StorageType.String:
        if param.Set(text) is False and (param.AsString() or '') != text:
            raise ValueError('Revit refused the text value')
    elif text == '':
        # Revit supports unset values only on suitable shared parameters.
        # No conversion to zero: that would silently change the user's meaning.
        if not hasattr(param, 'ClearValue') or not param.ClearValue():
            raise ValueError('Revit cannot clear this numeric/reference parameter')
    elif param.StorageType == DB.StorageType.Double:
        if not param.SetValueString(text) and not _double_text_matches(doc, param, text):
            raise ValueError('Revit could not parse value "{0}" in project units'.format(text))
    elif param.StorageType == DB.StorageType.Integer:
        if is_yesno(param):
            low = text.strip().lower()
            if low not in ('0', '1', 'yes', 'no', 'true', 'false'):
                raise ValueError('Yes/No requires Yes or No (0/1)')
            number = 1 if low in ('1', 'yes', 'true') else 0
        else:
            number = int(text)
        if param.Set(number) is False and param.AsInteger() != number:
            raise ValueError('Revit refused the integer value')
    elif param.StorageType == DB.StorageType.ElementId:
        if param.Set(make_id(int(text))) is False and id_int(param.AsElementId()) != int(text):
            raise ValueError('Revit refused the element reference')
    else:
        raise ValueError('Unsupported parameter storage type')


def _raw(param):
    if not param.HasValue:
        return None
    if param.StorageType == DB.StorageType.String:
        return param.AsString() or ''
    if param.StorageType == DB.StorageType.Integer:
        return param.AsInteger()
    if param.StorageType == DB.StorageType.Double:
        return param.AsDouble()
    if param.StorageType == DB.StorageType.ElementId:
        return id_int(param.AsElementId())
    return param_value_string(param)


def _same_raw(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return abs(a-b) <= max(1e-9, abs(a)*1e-9)
    return a == b


def _write_cell(doc, sheet, edit, notes):
    key, value = edit['key'], edit['value']
    keys = edit_keys()
    if key == keys['name']:
        sheet.Name = text_type(value)
        return text_type(value)
    if key == keys['title_block']:
        blocks = _blocks(doc, sheet)
        if not blocks:
            raise ValueError('sheet has 0 title blocks; no type changed')
        type_id = make_id(value)
        typ = doc.GetElement(type_id)
        if typ is None or not isinstance(typ, DB.FamilySymbol) or id_int(typ.Category.Id) != int(DB.BuiltInCategory.OST_TitleBlocks):
            raise ValueError('title block type no longer exists or is invalid')
        for block in blocks:
            new_id = block.ChangeTypeId(type_id)
            changed = doc.GetElement(new_id) if id_int(new_id) not in (None, -1) else block
            if changed is None or id_int(changed.GetTypeId()) != int(value):
                raise ValueError('title block type read-back did not match')
        if len(blocks) > 1:
            notes.append('{0}: all {1} title blocks changed'.format(_tag(sheet), len(blocks)))
        return sorted([int(value)]*len(blocks))
    param = _resolve(doc, sheet, key)
    _write_param(param, value, doc)
    return _raw(param)


def _verify_cell(doc, sheet, edit, expected):
    if edit['key'] in (edit_keys()['name'], edit_keys()['title_block']):
        actual = _read_value(doc, sheet, edit['key'])
    else:
        actual = _raw(_resolve(doc, sheet, edit['key']))
    if not _same_raw(actual, expected):
        raise ValueError('post-regeneration read-back differs for {0}'.format(edit['key']))


def apply_edits(doc, edits):
    """One atomic renumber transaction, then independent per-sheet subtransactions."""
    report = _report()
    if not edits:
        report['summary'] = 'No staged edits'
        return report
    keys = edit_keys()
    grouped, sheets, originals = {}, {}, {}
    for edit in edits:
        sid = int(edit['id'])
        grouped.setdefault(sid, []).append(dict(edit))
    # Recollect all numbers (including placeholders) immediately before writing.
    snapshot_rows = collect_sheet_rows(doc)
    has_collections = hasattr(DB.ViewSheet, 'SheetCollectionId') and hasattr(DB, 'SheetCollection')
    for sid, cells in grouped.items():
        sheet = doc.GetElement(make_id(sid))
        label = _tag(sheet) if isinstance(sheet, DB.ViewSheet) else 'Sheet id {0}'.format(sid)
        try:
            if not isinstance(sheet, DB.ViewSheet):
                raise ValueError('sheet no longer exists')
            if any(edit.get('unique_id') != sheet.UniqueId for edit in cells):
                raise ValueError('sheet identity changed; refresh and restage')
            reason = _editable(doc, [sheet] + _blocks(doc, sheet))
            if reason:
                raise ValueError(reason)
            for edit in cells:
                current = _read_value(doc, sheet, edit['key'])
                original = edit.get('original')
                if edit['key'] == keys['title_block']:
                    original = sorted(original or [])
                if current != original:
                    raise ValueError('stale edit for {0}: model changed; refresh and restage'.format(edit['key']))
                if edit['key'] != keys['title_block']:
                    _resolve(doc, sheet, edit['key'])
            sheets[sid] = sheet
            originals[sid] = label
        except Exception as ex:
            _skip(report, sid, label, text_type(ex))
    accepted = [e for e in edits if int(e['id']) in sheets]
    errors = validate_sheet_edits(snapshot_rows, accepted, has_collections, keys['number'], keys['name'])
    # If a skipped row held a destination number in a swap, revalidation catches
    # the conflict. ALL coupled renumbers are held; other valid cells may apply.
    renumber = [e for e in accepted if e['key'] == keys['number']]
    if any(key == keys['number'] for sid, key in errors):
        for edit in renumber:
            _skip(report, edit['id'], originals[edit['id']],
                  errors.get((edit['id'], keys['number']), 'coupled renumber blocked by another number conflict'))
        renumber = []
    invalid = set(errors)
    for (sid, key), reason in errors.items():
        report['details'].append('Sheet {0}, {1}: {2}'.format(sid, key, reason))
    independent = dict((sid, [e for e in cells if e['key'] != keys['number']
                              and (sid, e['key']) not in invalid])
                       for sid, cells in grouped.items() if sid in sheets)
    group = tx = None
    staged_commits, committed_values, committed_notes = [], {}, []
    try:
        group = _group(doc, 'Sheet Studio: Apply edits')
        if renumber:
            tx = _start(doc, 'Sheet Studio: Renumber sheets', report['details'])
            try:
                taken = set(row['number'] for row in snapshot_rows)
                taken.update(text_type(e['value']).strip() for e in renumber)
                stamp = uuid.uuid4().hex
                for i, edit in enumerate(renumber):
                    temp = 'SS-TMP-{0}-{1}'.format(stamp, i)
                    while temp in taken:
                        temp += '-'
                    taken.add(temp)
                    sheets[edit['id']].SheetNumber = temp
                for edit in renumber:
                    sheets[edit['id']].SheetNumber = text_type(edit['value']).strip()
                doc.Regenerate()
                for edit in renumber:
                    if sheets[edit['id']].SheetNumber != text_type(edit['value']).strip():
                        raise ValueError('number read-back mismatch for sheet {0}'.format(edit['id']))
                _commit(tx)
                staged_commits.extend(renumber)
                for edit in renumber:
                    committed_values[(edit['id'], edit['key'])] = text_type(edit['value']).strip()
            except UnresolvedTransaction:
                raise
            except Exception as ex:
                _rollback(tx)
                report['details'].append('Entire renumber rolled back: ' + text_type(ex))
            tx = None
        if any(independent.values()):
            tx = _start(doc, 'Sheet Studio: Write sheet values', report['details'])
            row_commits, row_values, row_notes = [], {}, []
            for sid in sorted(independent):
                cells = independent[sid]
                if not cells:
                    continue
                sub = DB.SubTransaction(doc)
                try:
                    if sub.Start() != DB.TransactionStatus.Started:
                        raise ValueError('Could not start per-sheet subtransaction')
                    cell_notes = []
                    expected = [_write_cell(doc, sheets[sid], edit, cell_notes) for edit in cells]
                    doc.Regenerate()
                    for edit, value in zip(cells, expected):
                        _verify_cell(doc, sheets[sid], edit, value)
                    _commit(sub)
                    row_commits.extend(cells)
                    row_notes.extend(cell_notes)
                    for edit, value in zip(cells, expected):
                        row_values[(sid, edit['key'])] = value
                except UnresolvedTransaction:
                    raise
                except Exception as ex:
                    _rollback(sub)
                    _skip(report, sid, originals[sid], text_type(ex))
            try:
                _commit(tx)
                staged_commits.extend(row_commits)
                committed_values.update(row_values)
                committed_notes.extend(row_notes)
            except UnresolvedTransaction:
                raise
            except Exception as ex:
                _rollback(tx)
                report['details'].append('Sheet values transaction rolled back: ' + text_type(ex))
            tx = None
        # Read again after native transaction commit, while the group can still
        # roll back every committed child transaction on a mismatch.
        for edit in staged_commits:
            expected = committed_values[(edit['id'], edit['key'])]
            if edit['key'] == keys['number']:
                if sheets[edit['id']].SheetNumber != expected:
                    raise ValueError('committed sheet number read-back mismatch')
            else:
                _verify_cell(doc, sheets[edit['id']], edit, expected)
        _assimilate(group)
        report['details'].extend(committed_notes)
        report['applied_edits'] = [{'id': e['id'], 'key': e['key']} for e in staged_commits]
        report['summary'] = counted(len(staged_commits), 'edit') + ' applied'
        if report['skipped']:
            reasons = sorted(set(reason.split(' (element ', 1)[0]
                                 for reason in report['skipped'].values()))
            shown = [reason[:120] for reason in reasons[:2]]
            if len(reasons) > 2:
                shown.append('+{0} more; see details'.format(len(reasons)-2))
            report['summary'] += u' · {0} skipped ({1})'.format(len(report['skipped']), '; '.join(shown))
        if len(staged_commits) < len(edits):
            remaining = len(edits)-len(staged_commits)
            report['summary'] += u' · ' + counted(remaining, 'edit') + (' remains staged' if remaining == 1 else ' remain staged')
        return report
    except Exception as ex:
        _finish_failure(report, group, tx, ex)
        return report


def _delete_touched(doc, sheet):
    touched = [sheet]
    touched.extend(list(DB.FilteredElementCollector(doc, sheet.Id).WhereElementIsNotElementType()))
    touched.extend(doc.GetElement(i) for i in sheet.GetAllPlacedViews())
    for inst in DB.FilteredElementCollector(doc, sheet.Id).OfClass(DB.ScheduleSheetInstance):
        if not inst.IsTitleblockRevisionSchedule:
            touched.append(doc.GetElement(inst.ScheduleId))
    for saved in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheetSet):
        if any(id_int(view.Id) == id_int(sheet.Id) for view in saved.Views):
            touched.append(saved)
    return touched


def _placed_definitions(doc, sheet):
    ids = set(id_int(eid) for eid in sheet.GetAllPlacedViews())
    for inst in DB.FilteredElementCollector(doc, sheet.Id).OfClass(DB.ScheduleSheetInstance):
        if not inst.IsTitleblockRevisionSchedule:
            ids.add(id_int(inst.ScheduleId))
    return ids


def _switch_active(uidoc, deleting):
    """ActiveView assignment is synchronous and MUST precede transactions."""
    active = uidoc.ActiveView
    if id_int(active.Id) not in deleting:
        return ''
    doc = uidoc.Document
    candidates = []
    for opened in uidoc.GetOpenUIViews():
        if id_int(opened.ViewId) not in deleting:
            candidates.append(doc.GetElement(opened.ViewId))
    candidates.extend(DB.FilteredElementCollector(doc).OfClass(DB.ViewPlan))
    errors = []
    for view in candidates:
        if view is None or view.IsTemplate or id_int(view.Id) in deleting:
            continue
        try:
            uidoc.ActiveView = view
            if id_int(uidoc.ActiveView.Id) not in deleting:
                return ''
        except Exception as ex:
            errors.append(text_type(ex))
    return 'active sheet could not be switched to a safe view' + (': ' + '; '.join(errors) if errors else '')


def _view_is_placed(doc, vid):
    """Use live placements after sheet subtransactions, including schedules."""
    for inst in DB.FilteredElementCollector(doc).OfClass(DB.Viewport):
        if id_int(inst.ViewId) == vid:
            return True
    for inst in DB.FilteredElementCollector(doc).OfClass(DB.ScheduleSheetInstance):
        if id_int(inst.ScheduleId) == vid:
            return True
    return False


def _delete_unplaced_views(doc, approved, all_view_ids, report):
    """Inside the sheets' transaction; deny unexpected view/sheet cascades."""
    allowed, labels = set(), {}
    for vid in sorted(approved):
        view = doc.GetElement(make_id(vid))
        reason = ''
        if not isinstance(view, DB.View) or isinstance(view, DB.ViewSheet) or view.IsTemplate:
            reason = 'view is unavailable or is not eligible'
        elif _view_is_placed(doc, vid):
            reason = 'view is still placed on a sheet'
        else:
            touched = [view] + list(DB.FilteredElementCollector(doc, view.Id).WhereElementIsNotElementType())
            reason = _editable(doc, touched)
        if reason:
            report['details'].append('View id {0}: kept — {1}'.format(vid, reason))
        else:
            allowed.add(vid)
            labels[vid] = _name(view)
    deleted = set()
    for vid in sorted(allowed):
        if vid in deleted:  # already removed as an explicitly allowed dependent
            continue
        sub = DB.SubTransaction(doc)
        try:
            sub.Start()
            removed = set(id_int(eid) for eid in doc.Delete(make_id(vid)))
            removed_views = removed.intersection(all_view_ids)
            if vid not in removed or doc.GetElement(make_id(vid)) is not None:
                raise ValueError('view deletion read-back failed')
            if removed_views - allowed:
                raise ValueError('deletion would also remove an unapproved view or sheet')
            _commit(sub)
            deleted.update(removed_views)
        except UnresolvedTransaction:
            raise
        except Exception as ex:
            _rollback(sub)
            report['details'].append('View id {0}: kept — {1}'.format(vid, text_type(ex)))
    return deleted, [u'Deleted view {0} [id {1}]'.format(labels[vid], vid) for vid in sorted(deleted)]


def delete_sheets(uidoc, ids, delete_view_ids=None):
    report = _report()
    doc = uidoc.Document
    ids = set(int(sid) for sid in ids)
    # Exact IDs from the OFF-by-default checkbox, never discover extra deletions.
    requested_views = set(int(vid) for vid in (delete_view_ids or []))
    live_candidates, all_view_ids = set(), set()
    if requested_views:
        live_rows = [r for r in collect_sheet_rows(doc) if r['id'] in ids]
        live_candidates = set(item['id'] for item in unplaced_delete_candidates(live_rows)) & requested_views
        all_view_ids = set(id_int(view.Id) for view in DB.FilteredElementCollector(doc).OfClass(DB.View))
        for vid in sorted(requested_views - live_candidates):
            report['details'].append('View id {0}: kept — placement evidence changed or is incomplete'.format(vid))
    switch_error = _switch_active(uidoc, ids | live_candidates)
    active_id = id_int(uidoc.ActiveView.Id)
    if active_id in live_candidates:
        live_candidates.remove(active_id)
        report['details'].append('View id {0}: kept — {1}'.format(active_id, switch_error or 'active view'))
    sheets = []
    for sid in sorted(ids):
        sheet = doc.GetElement(make_id(sid))
        if not isinstance(sheet, DB.ViewSheet):
            _skip(report, sid, 'Sheet id {0}'.format(sid), 'sheet no longer exists')
            continue
        try:
            reason = switch_error if sid == id_int(uidoc.ActiveView.Id) else _editable(doc, _delete_touched(doc, sheet))
        except Exception as ex:
            reason = 'could not verify editability: ' + text_type(ex)
        if reason:
            _skip(report, sid, _tag(sheet), reason)
        else:
            sheets.append(sheet)
    group = tx = None
    deleted, preserve_ids, deleted_notes = [], set(), []
    try:
        group = _group(doc, 'Sheet Studio: Delete sheets')
        tx = _start(doc, 'Sheet Studio: Delete sheets', report['details'])
        for sheet in sheets:
            sid, tag = id_int(sheet.Id), _tag(sheet)
            sub = DB.SubTransaction(doc)
            try:
                sub.Start()
                source_views = _placed_definitions(doc, sheet)
                removed = set(id_int(eid) for eid in doc.Delete(sheet.Id))
                if sid not in removed or doc.GetElement(make_id(sid)) is not None:
                    raise ValueError('delete read-back failed')
                if any(doc.GetElement(make_id(vid)) is None for vid in source_views):
                    raise ValueError('delete would remove a placed view/schedule definition; sheet deletion rolled back')
                _commit(sub)
                deleted.append(sid)
                preserve_ids.update(source_views)
                deleted_notes.append('Deleted ' + tag)
            except UnresolvedTransaction:
                raise
            except Exception as ex:
                _rollback(sub)
                _skip(report, sid, tag, text_type(ex))
        deleted_views, view_notes = set(), []
        if live_candidates:
            doc.Regenerate()
            # _view_is_placed catches views on sheets whose deletion was skipped.
            deleted_views, view_notes = _delete_unplaced_views(doc, live_candidates, all_view_ids, report)
        _commit(tx)
        tx = None
        if any(doc.GetElement(make_id(sid)) is not None for sid in deleted):
            raise ValueError('committed delete read-back failed')
        if any(doc.GetElement(make_id(vid)) is None for vid in preserve_ids - deleted_views):
            raise ValueError('a committed delete removed a view/schedule definition')
        if any(doc.GetElement(make_id(vid)) is not None for vid in deleted_views):
            raise ValueError('committed view deletion read-back failed')
        _assimilate(group)
        report['details'].extend(deleted_notes)
        report['details'].extend(view_notes)
        report['deleted_ids'] = deleted
        report['deleted_view_ids'] = sorted(deleted_views)
        report['summary'] = u'{0} deleted · {1} deleted · {2} skipped'.format(
            counted(len(deleted), 'sheet'), counted(len(deleted_views), 'view'), counted(len(report['skipped']), 'sheet'))
        if requested_views:
            report['summary'] += u' · {0} kept'.format(counted(len(requested_views - deleted_views), 'requested view'))
    except Exception as ex:
        _finish_failure(report, group, tx, ex)
    return report


def _copy_tb_params(doc, source, target):
    """Identity-based adapter: engine's name-based helper stays unused."""
    source_blocks, target_blocks = _blocks(doc, source), _blocks(doc, target)
    if not source_blocks:
        return []
    if len(source_blocks) != 1 or len(target_blocks) != 1:
        raise ValueError('copy title block parameters requires exactly one source and one target title block')
    src, dst = source_blocks[0], target_blocks[0]
    target_params = dict((_parameter_key(param), param) for param in dst.Parameters)
    expected = []
    excluded = set([edit_keys()['number'], edit_keys()['name']])
    for name in ('ELEM_TYPE_PARAM', 'ELEM_FAMILY_PARAM', 'ELEM_FAMILY_AND_TYPE_PARAM', 'SYMBOL_ID_PARAM'):
        bip = getattr(DB.BuiltInParameter, name, None)
        if bip is not None:
            excluded.add('builtin:' + str(int(bip)))
    for param in src.Parameters:
        if param.IsReadOnly or not param.HasValue:
            continue
        key = _parameter_key(param)
        if key in excluded:
            continue
        # Nonshared family parameter ids belong to the family definition, not
        # the project's ParameterElement namespace. Source and destination use
        # the SAME family/type; compare identities on their own Parameters.
        q = target_params.get(key)
        if q is None or q.IsReadOnly:
            raise ValueError('title block parameter cannot be copied by identity: ' + key)
        if q.StorageType != param.StorageType:
            raise ValueError('title block parameter storage mismatch: ' + key)
        source_value = _raw(param)
        if _same_raw(_raw(q), source_value):
            expected.append((id_int(dst.Id), key, source_value))
            continue
        if param.StorageType == DB.StorageType.Double:
            # This is an exact internal-to-internal copy, not user text. Parsing
            # AsValueString here would lose precision at the project rounding.
            if q.Set(param.AsDouble()) is False and not _same_raw(_raw(q), source_value):
                raise ValueError('title block double copy refused: ' + key)
        elif param.StorageType == DB.StorageType.ElementId:
            if q.Set(param.AsElementId()) is False and id_int(q.AsElementId()) != id_int(param.AsElementId()):
                raise ValueError('title block reference copy refused: ' + key)
        else:
            _write_param(q, source_value, doc)
        expected.append((id_int(dst.Id), key, source_value))
    return expected


def _verify_tb_copy(doc, expected):
    by_block = {}
    for block_id, key, value in expected:
        if block_id not in by_block:
            block = doc.GetElement(make_id(block_id))
            if block is None:
                raise ValueError('copied title block no longer exists')
            by_block[block_id] = dict((_parameter_key(param), param) for param in block.Parameters)
        param = by_block[block_id].get(key)
        if param is None or not _same_raw(_raw(param), value):
            raise ValueError('copied title block parameter read-back differs: ' + key)


def _duplicate_views(doc, source, target, mode):
    options = {'with_detailing': DB.ViewDuplicateOption.WithDetailing,
               'without_detailing': DB.ViewDuplicateOption.Duplicate,
               'as_dependent': DB.ViewDuplicateOption.AsDependent}
    option = options[mode]
    for viewport_id in source.GetAllViewports():
        viewport = doc.GetElement(viewport_id)
        view = doc.GetElement(viewport.ViewId)
        if view is None or view.ViewType == DB.ViewType.Legend:
            continue
        if not view.CanViewBeDuplicated(option):
            raise ValueError('view "{0}" cannot be duplicated in this mode'.format(_name(view)))
        duplicate_id = view.Duplicate(option)
        DB.Viewport.Create(doc, target.Id, duplicate_id, viewport.GetBoxCenter())


def _copy_sheet_instance_params(source, target):
    """Copy writable instance parameters from source sheet to target sheet."""
    for p in source.Parameters:
        try:
            if p.IsReadOnly:
                continue
            name = p.Definition.Name
            if not name or name in ('Sheet Number', 'Sheet Name'):
                continue
            q = target.LookupParameter(name)
            if q is None or q.IsReadOnly:
                continue
            st = p.StorageType
            if st == DB.StorageType.String:
                v = p.AsString()
                if v is not None:
                    q.Set(v)
            elif st == DB.StorageType.Integer:
                q.Set(p.AsInteger())
            elif st == DB.StorageType.Double:
                q.Set(p.AsDouble())
            elif st == DB.StorageType.ElementId:
                q.Set(p.AsElementId())
        except Exception:
            pass


def duplicate_sheets(doc, ids, options):
    import bec_sheet_engine
    report = _report()
    copies = int(options.get('copies', 1))
    mode = options.get('duplicate_option', 'with_detailing')
    if not 1 <= copies <= 10 or mode not in ('with_detailing', 'without_detailing', 'as_dependent'):
        report['summary'] = 'Duplicate options are invalid'
        return report
    sources = []
    for sid in sorted(set(int(sid) for sid in ids)):
        source = doc.GetElement(make_id(sid))
        if not isinstance(source, DB.ViewSheet):
            _skip(report, sid, 'Sheet id {0}'.format(sid), 'real source sheet no longer exists')
            continue
        try:
            if source.IsPlaceholder:
                touched = [source]
            else:
                touched = [source] + _blocks(doc, source)
                touched.extend(doc.GetElement(eid) for eid in source.GetAllPlacedViews())
                # AsDependent changes the source's dependent-view relationship;
                # shared legends/schedules may acquire placement state.
                if options.get('keep_schedules'):
                    for inst in DB.FilteredElementCollector(doc, source.Id).OfClass(DB.ScheduleSheetInstance):
                        if not inst.IsTitleblockRevisionSchedule:
                            touched.append(doc.GetElement(inst.ScheduleId))
            reason = _editable(doc, touched)
        except Exception as ex:
            reason = 'could not verify editability: ' + text_type(ex)
        if reason:
            _skip(report, sid, _tag(source), reason)
        else:
            sources.append(source)
    taken = set(sheet.SheetNumber for sheet in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet))
    # Engine de-duplicates globally, which is conservatively valid even when
    # identical numbers are permitted in different Sheet Collections.
    opts = dict((key, bool(options.get(key))) for key in ('keep_legends', 'keep_schedules', 'copy_revisions'))
    opts.update({'duplicate_views': False, 'copy_tb_params': False})
    group = tx = None
    new_ids, copied_tb_values, copied_notes = [], [], []
    try:
        group = _group(doc, 'Sheet Studio: Duplicate sheets')
        tx = _start(doc, 'Sheet Studio: Duplicate sheets', report['details'])
        for source in sources:
            for copy_index in range(copies):
                sub = DB.SubTransaction(doc)
                previous_taken = set(taken)
                try:
                    sub.Start()
                    if source.IsPlaceholder:
                        target = DB.ViewSheet.CreatePlaceholder(doc)
                        num = source.SheetNumber
                        guard = 0
                        while num in taken and guard < 200:
                            num += u'*'
                            guard += 1
                        target.SheetNumber = num
                        taken.add(num)
                        target.Name = source.Name
                        if hasattr(source, 'SheetCollectionId') and id_int(source.SheetCollectionId) not in (None, -1):
                            target.SheetCollectionId = source.SheetCollectionId
                        _copy_sheet_instance_params(source, target)
                        doc.Regenerate()
                        if doc.GetElement(target.Id) is None:
                            raise ValueError('duplicate placeholder read-back failed')
                        new_id = id_int(target.Id)
                        _commit(sub)
                        new_ids.append(new_id)
                        copy_notes = ['Created placeholder {0} from {1}'.format(_tag(target), _tag(source))]
                        copied_notes.extend(copy_notes)
                    else:
                        target, errors = bec_sheet_engine.duplicate_sheet(doc, source, opts, taken)
                        if errors:
                            raise ValueError('; '.join(errors))
                        source_blocks = _blocks(doc, source)
                        copy_notes = []
                        if len(source_blocks) > 1 and not options.get('copy_titleblock_params'):
                            copy_notes.append('{0}: source has {1} title blocks; engine duplicates the first type only'
                                              .format(_tag(source), len(source_blocks)))
                        if hasattr(source, 'SheetCollectionId') and id_int(source.SheetCollectionId) not in (None, -1):
                            target.SheetCollectionId = source.SheetCollectionId
                        _duplicate_views(doc, source, target, mode)
                        expected_tb = []
                        if options.get('copy_titleblock_params'):
                            doc.Regenerate()
                            expected_tb = _copy_tb_params(doc, source, target)
                        doc.Regenerate()
                        _verify_tb_copy(doc, expected_tb)
                        if doc.GetElement(target.Id) is None:
                            raise ValueError('duplicate read-back failed')
                        new_id = id_int(target.Id)
                        _commit(sub)
                        new_ids.append(new_id)
                        copied_tb_values.extend(expected_tb)
                        copy_notes.append('Created {0} from {1}'.format(_tag(target), _tag(source)))
                        copied_notes.extend(copy_notes)
                except UnresolvedTransaction:
                    raise
                except Exception as ex:
                    _rollback(sub)
                    taken.clear()
                    taken.update(previous_taken)
                    _skip(report, id_int(source.Id), _tag(source),
                          'copy {0}: {1}'.format(copy_index+1, text_type(ex)))
        _commit(tx)
        tx = None
        if any(not isinstance(doc.GetElement(make_id(sid)), DB.ViewSheet) for sid in new_ids):
            raise ValueError('committed duplicate read-back failed')
        _verify_tb_copy(doc, copied_tb_values)
        _assimilate(group)
        report['details'].extend(copied_notes)
        report['new_ids'] = new_ids
        report['summary'] = u'{0} duplicated · {1} skipped'.format(
            counted(len(new_ids), 'sheet'), counted(len(report['skipped']), 'source row'))
    except Exception as ex:
        _finish_failure(report, group, tx, ex)
    return report
