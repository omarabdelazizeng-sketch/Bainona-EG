# -*- coding: utf-8 -*-
"""P1b writer. Call only from DataLinkHandler.Execute, never a WPF callback.

No warning is removed. A commit rejection retries whole ELEMENTS in halves.
Pending leaves the API alone (including no refresh/rollback/dispose); retained
handles keep its transaction/group alive until Revit finishes failure handling.
"""
import math
import json
from collections import OrderedDict

from bainona import data_link_collect as collect
from bainona import data_link_logic as logic
from bainona import data_link_values as values
from bainona import data_link_rooms as rooms
from bainona.ids import id_int, make_id
from bainona.transactions import commit, assimilate, safe_rollback, CommitFailed, TransactionStatus

_pending_handles = []
CHUNK_SIZE = 100


def has_unresolved():
    """A Pending run is latched for this Revit process; reopening cannot retry."""
    return bool(_pending_handles)


class _Stop(Exception):
    def __init__(self, message, pending=False):
        Exception.__init__(self, message)
        self.pending = pending


class _CellProblem(Exception):
    pass


def _refuse_link(edit):
    """Identity is the authority, independent of cached cell permissions."""
    if logic.is_linked(edit) or values.text(edit.get('_resolved_uid')).startswith(logic.LINK_PREFIX):
        raise _CellProblem('Linked element')


def _raw(param):
    storage = str(param.StorageType)
    if storage == 'Double':
        return float(param.AsDouble())
    if storage == 'Integer':
        return int(param.AsInteger())
    if storage == 'ElementId':
        return values.text(id_int(param.AsElementId()))
    if storage == 'String':
        return values.text(param.AsString())
    raise _CellProblem('Unsupported parameter storage')


def _equal(actual, wanted, storage, absolute=0.0):
    if storage == 'Double':
        a, b = float(actual), float(wanted)
        return not (math.isnan(a) or math.isnan(b) or math.isinf(a) or math.isinf(b)) and abs(a-b) <= max(absolute, 1e-9 * max(abs(a), abs(b), 1e-300))
    if storage == 'Integer':
        return int(actual) == int(wanted)
    return actual == wanted


def _readback_equal(actual, wanted, storage):
    # Absorb arithmetic residue around zero only during write verification.
    # Preserve strict relative comparison for export/staging concurrency checks
    # and meaningful very small values (e.g. 1e-12 is still distinct from zero).
    return _equal(actual, wanted, storage, absolute=1e-14)


def _guard(doc, edit, spec):
    """Re-resolve row AND type by UniqueId; no cached Parameter permission."""
    _refuse_link(edit)
    from Autodesk.Revit import DB
    if getattr(doc, 'IsLinked', False):
        raise _CellProblem('Linked document is read-only')
    if spec.get('spatial_readonly'):
        raise _CellProblem('Read-only spatial information')
    if spec.get('schedule_readonly'):
        raise _CellProblem(spec['schedule_readonly'])
    element = doc.GetElement(edit.get('_resolved_uid', edit['unique_id']))
    if element is None:
        raise _CellProblem('Element no longer exists')
    owner = element
    if spec['owner'] == 'type':
        type_uid = edit.get('type_unique_id')
        if not type_uid:
            raise _CellProblem('Missing original type identity; reload rows')
        owner = doc.GetElement(type_uid)
        current_type = element if isinstance(element, DB.ElementType) else doc.GetElement(element.GetTypeId())
        if owner is None or current_type is None or current_type.UniqueId != type_uid:
            raise _CellProblem('Element type changed since staging; reload rows')
    if doc.IsWorkshared:
        for target in (element, owner):
            if DB.WorksharingUtils.GetCheckoutStatus(doc, target.Id) == DB.CheckoutStatus.OwnedByOtherUser:
                raise _CellProblem('Owned by another user')
    param = collect.resolve_parameter(doc, owner, spec)
    if param is None:
        raise _CellProblem('Parameter is no longer on this element')
    if str(param.StorageType) != spec['storage']:
        raise _CellProblem('Parameter storage changed; reload columns')
    if param.IsReadOnly:
        raise _CellProblem('Read-only, formula or key-schedule controlled in Revit')
    if hasattr(param, 'GetAssociatedGlobalParameter') and id_int(param.GetAssociatedGlobalParameter()) not in (None, -1):
        raise _CellProblem('Driven by a global parameter')
    if (id_int(getattr(owner, 'GroupId', None)) not in (None, -1)
            and not getattr(param.Definition, 'VariesAcrossGroups', False)):
        raise _CellProblem('Group parameter cannot vary by group instance')
    return owner, param


def _type_guard(doc, edit, catalogue=None, type_labels=None):
    """Fresh permission, exact label and per-element validity at Apply/import."""
    _refuse_link(edit)
    element = doc.GetElement(edit.get('_resolved_uid', edit['unique_id']))
    if element is None:
        raise _CellProblem('Element no longer exists')
    choices, names = catalogue if catalogue is not None else collect.type_catalogue(doc)
    cell = collect.type_cell(doc, element, choices, names, type_labels)
    if not cell['editable']:
        raise _CellProblem(cell['reason'])
    desired, unused, problem = logic.parse_type_label(edit['text'], cell)
    if problem:
        raise _CellProblem(problem)
    current = cell['raw']
    if current != desired and current != edit['original_raw']:
        raise _CellProblem('Element type changed since staging; reload and review')
    return element, desired, cell


def _change_type(doc, edit, catalogue, output, record, type_labels):
    """A single-element type transaction, with no parameters in that transaction."""
    from Autodesk.Revit import DB
    from Autodesk.Revit.Exceptions import RegenerationFailedException
    element, desired, cell = _type_guard(doc, edit, catalogue, type_labels)
    detail = dict(old_type=cell['display'], new_type=edit['text'], replaced=False,
                  old_element_id=values.text(id_int(element.Id)))
    record.update(detail)
    if cell['raw'] == desired:
        return 'skipped', 'Already matches', detail, values.text(element.UniqueId)
    uid = values.text(element.UniqueId)
    tx = DB.Transaction(doc, 'Data Link: Change type {0}'.format(detail['old_element_id']))
    try:
        if tx.Start() != TransactionStatus.Started:
            raise _Stop('Could not start type transaction')
        options = tx.GetFailureHandlingOptions()
        logger = _logger(output)
        tx.SetFailureHandlingOptions(options.SetFailuresPreprocessor(logger))
        # Do not retain or dereference the old object after ChangeTypeId.
        new_id = element.ChangeTypeId(make_id(desired))
        doc.Regenerate()
        current = doc.GetElement(uid)
        replaced = id_int(new_id) not in (None, -1)
        if replaced:
            current = doc.GetElement(new_id)
        if current is None or not getattr(current, 'IsValidObject', True):
            raise _CellProblem('Replacement element could not be re-resolved')
        if values.text(id_int(current.GetTypeId())) != desired:
            raise _CellProblem('Type read-back mismatch')
        resolved_uid = values.text(current.UniqueId)
        detail.update(replaced=replaced or resolved_uid != uid,
                      new_element_id=values.text(id_int(current.Id)), resolved_unique_id=resolved_uid)
        record.update(detail)
        _commit(tx, 'Data Link: Change type')
        current = doc.GetElement(resolved_uid)
        if current is None or values.text(id_int(current.GetTypeId())) != desired:
            raise _Stop('Post-commit type read-back mismatch; Apply group rolled back')
        edit['_desired'], edit['_resolved_uid'] = desired, resolved_uid
        return 'committed', u'', detail, resolved_uid
    except RegenerationFailedException:
        safe_rollback(tx)
        raise
    except Exception as ex:
        if ((isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending)
                or (isinstance(ex, _Stop) and ex.pending)):
            _pending_handles.append(tx)
            raise _Stop('Unresolved type transaction (Pending)', True)
        if isinstance(ex, _Stop):
            safe_rollback(tx)
            raise
        _rollback(tx)
        return 'rolled_back', values.text(ex), detail, uid


def _desired(doc, edit, spec, param, choices):
    from Autodesk.Revit import DB
    parsed, clear, problem = values.parse(edit['text'], spec,
                                          {'can_clear': collect.can_clear(doc, param)}, choices)
    if problem:
        raise _CellProblem(problem)
    if spec['storage'] == 'Double' and not clear:
        # IronPython's out-parameter overload returns (bool, double).
        # Pass the live spec, never a guessed length or a stripped unit suffix.
        actual_spec = param.Definition.GetDataType()
        if values.text(actual_spec.TypeId) != spec.get('data_type', ''):
            raise _CellProblem('Parameter spec changed; reload columns')
        result = DB.UnitFormatUtils.TryParse(doc.GetUnits(), actual_spec, edit['text'])
        if not result[0]:
            raise _CellProblem('Cannot parse quantity in document units: ' + edit['text'])
        parsed = float(result[1])
        if math.isnan(parsed) or math.isinf(parsed):
            raise _CellProblem('Quantity must be finite')
    return parsed, clear


def _check_original(edit, param, spec, desired, clear):
    current = _raw(param)
    has_value = bool(param.HasValue)
    if (not has_value if clear else has_value and _equal(current, desired, spec['storage'])):
        return False
    if (has_value != edit['original_has_value'] or
            (has_value and not _equal(current, edit['original_raw'], spec['storage']))):
        raise _CellProblem('Changed in Revit since staging; reload and review')
    return True


def _rollback(tx):
    safe_rollback(tx)
    state = tx.GetStatus()
    if state == TransactionStatus.Pending:
        _pending_handles.append(tx)
        raise _Stop('Unresolved transaction (Pending)', True)
    if state != TransactionStatus.RolledBack:
        raise _Stop('Rollback could not be verified')


def _commit(tx, name):
    commit(tx, name)
    # Revit finalizers may change GetStatus after Commit returned Committed.
    status = tx.GetStatus()
    if status != TransactionStatus.Committed:
        raise CommitFailed(name, status)


def _logger(output):
    from Autodesk.Revit import DB

    class LoggingFailuresPreprocessor(DB.IFailuresPreprocessor):
        def PreprocessFailures(self, accessor):  # noqa: N802
            try:
                for message in accessor.GetFailureMessages():
                    _print(output, u'[REVIT] {0}: {1}'.format(message.GetSeverity(), message.GetDescriptionText()))
            except Exception:
                pass  # Logging cannot interfere with Revit's failure UI.
            return DB.FailureProcessingResult.Continue
    return LoggingFailuresPreprocessor()


def _print(output, message):
    if output is not None:
        try:
            # Escape HTML in model text before sending it to pyRevit output.
            output.print_md(values.text(message).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))
        except Exception:
            pass


def _set_parameter(doc, param, spec, desired, clear):
    """Shared typed setter/read-back for existing cells AND new spatial rows."""
    accepted = (param.ClearValue() if clear else
                param.Set(make_id(desired)) if spec['storage'] == 'ElementId' else param.Set(desired))
    if accepted is False:
        raise _CellProblem('Revit rejected the value')
    doc.Regenerate()
    if not (not param.HasValue if clear else
            param.HasValue and _readback_equal(_raw(param), desired, spec['storage'])):
        raise _CellProblem('Read-back mismatch; cell rolled back')


def _fresh_choices(doc, rows, specs):
    """Re-collect positive references; preserve only observed negative choices."""
    choices, unused = collect.element_id_choices(doc, rows, specs)
    for spec in specs:
        col = logic.column_id(spec)
        negatives = [(name, cid) for name, cid in spec.get('choices', ()) if int(cid) < 0]
        if negatives:
            choices[col] = list(set(choices.get(col, ())) | set(negatives))
    return choices


def _verify_created(doc, edit, by_col):
    element = doc.GetElement(edit['_resolved_uid'])
    if element is None or element.Location is not None:
        raise _Stop('Created unplaced element could not be re-resolved')
    phase = collect.resolve_parameter(doc, element, dict(key=rooms.PHASE.split('|')[0], owner='instance'))
    if phase is None or _raw(phase) != edit['_creation']['phase_id']:
        raise _Stop('Created element phase read-back mismatch')
    for col, desired, clear in edit['_checks']:
        spec = by_col[col]
        owner, param = _guard(doc, dict(unique_id=edit['_resolved_uid']), spec)
        if not (not param.HasValue if clear else
                param.HasValue and _readback_equal(_raw(param), desired, spec['storage'])):
            raise _Stop('Created parameter post-commit read-back mismatch')


def _create_chunk(doc, chunk, by_col, choices, output, report, mark):
    from Autodesk.Revit import DB
    from Autodesk.Revit.Exceptions import RegenerationFailedException
    tx = DB.Transaction(doc, 'Data Link: Create {0} unplaced rows'.format(len(chunk)))
    try:
        if tx.Start() != TransactionStatus.Started:
            raise _Stop('Could not start creation chunk')
        options = tx.GetFailureHandlingOptions()
        logger = _logger(output)
        tx.SetFailureHandlingOptions(options.SetFailuresPreprocessor(logger))
        for edit in chunk:
            record = edit['_creation']
            phase = doc.GetElement(make_id(record['phase_id']))
            if not isinstance(phase, DB.Phase) or collect._name(phase) != record['phase']:
                raise _CellProblem('Phase changed since import; reimport the file')
            factory = doc.Create
            method = getattr(factory, 'NewRoom' if record['mode'] == 'rooms' else 'NewSpace', None)
            if method is None:
                raise _CellProblem('Unplaced creation is unavailable in this Revit version')
            element = method(phase)
            if element is None:
                raise _CellProblem('Revit did not create an unplaced element')
            uid = values.text(element.UniqueId)
            edit['_resolved_uid'], edit['_checks'] = uid, []
            for col, text in sorted(record['parameters'].items()):
                spec = by_col.get(col)
                if spec is None or spec['owner'] != 'instance' or col in rooms.READ_ONLY or col == logic.TYPE_COLUMN:
                    raise _CellProblem('Unsupported creation parameter: ' + col)
                owner, param = _guard(doc, dict(unique_id=uid), spec)
                desired, clear = _desired(doc, {'text': text}, spec, param, choices.get(col, ()))
                _set_parameter(doc, param, spec, desired, clear)
                edit['_checks'].append((col, desired, clear))
        _commit(tx, 'Data Link: Create unplaced chunk')
        # Counts and ids are provisional until group assimilation too.
        for edit in chunk:
            _verify_created(doc, edit, by_col)
            element = doc.GetElement(edit['_resolved_uid'])
            detail = dict(source_unique_id=edit['unique_id'], unique_id=edit['_resolved_uid'],
                          element_id=values.text(id_int(element.Id)), mode=edit['_creation']['mode'])
            report['created'].append(detail)
            mark([edit], 'committed', 'Created unplaced element ' + detail['element_id'])
    except RegenerationFailedException:
        safe_rollback(tx)
        raise
    except Exception as ex:
        if ((isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending) or
                (isinstance(ex, _Stop) and ex.pending)):
            _pending_handles.append(tx)
            raise _Stop('Unresolved creation transaction (Pending)', True)
        if isinstance(ex, _Stop):
            safe_rollback(tx)
            raise
        _rollback(tx)
        if len(chunk) == 1:
            mark(chunk, 'rolled_back', ex, True)
        else:
            report['retries'] += 1
            middle = len(chunk) // 2
            _create_chunk(doc, chunk[:middle], by_col, choices, output, report, mark)
            _create_chunk(doc, chunk[middle:], by_col, choices, output, report, mark)


def apply(doc, edits, specs, output):
    """Return one final outcome per requested cell, plus counts/retry/stop data.

    edits is StagedEdits.payload(); specs are detached collector specs. A type
    parameter repeated on multiple rows is written once and reported on every row.
    """
    from Autodesk.Revit import DB
    from Autodesk.Revit.Exceptions import RegenerationFailedException
    edits = values.thaw_edits(edits)
    by_col = dict((logic.column_id(spec), spec) for spec in specs)
    report = {'cells': [], 'retries': 0, 'stopped': False, 'unresolved': False, 'replacements': {}, 'created': []}
    records = {}
    for edit in edits:
        record = dict(unique_id=edit['unique_id'], column_id=edit['column_id'],
                      text=edit['text'], status='unresolved', reason='Not processed', problem=False)
        records[(edit['unique_id'], edit['column_id'])] = record
        report['cells'].append(record)
    if has_unresolved():
        report.update(stopped=True, unresolved=True,
                      stop_reason='Earlier Pending Apply is unresolved. Resolve failures and restart Revit.')
        report['counts'] = dict(committed=0, rolled_back=0, skipped=0, unresolved=len(edits))
        for record in report['cells']:
            record['reason'] = report['stop_reason']
        _print(output, report['stop_reason'])
        return report

    def mark(items, status, reason=u'', problem=False):
        for edit in items:
            record = records[(edit['unique_id'], edit['column_id'])]
            record.update(status=status, reason=values.text(reason), problem=problem)

    # Reject before ANY element lookup, catalogue read, creation or transaction.
    # Covers type changes and forged creation requests as well as parameters.
    eligible = []
    for edit in edits:
        try:
            _refuse_link(edit)
            eligible.append(edit)
        except _CellProblem as ex:
            mark([edit], 'skipped', ex, True)
    edits = eligible
    if not edits:
        report['counts'] = dict(committed=0, rolled_back=0, skipped=len(report['cells']), unresolved=0)
        return report

    group = None
    try:
        creation_edits = [e for e in edits if e['column_id'] == rooms.CREATE_COLUMN]
        valid_creations, contexts = [], {}
        for edit in creation_edits:
            try:
                if getattr(doc, 'IsLinked', False) or getattr(doc, 'IsReadOnly', False):
                    raise _CellProblem('Document is read-only')
                record = json.loads(edit['text'])
                mode = record['mode']
                if mode not in rooms.CATEGORY_IDS:
                    raise _CellProblem('Unknown room/space mode')
                if mode not in contexts:
                    contexts[mode] = rooms.context(doc, mode)
                ctx = contexts[mode]
                phase_id, problems = rooms.validate_new(record, ctx['phases'], ctx['levels'], ctx['occupied'])
                if problems or phase_id != record.get('phase_id'):
                    raise _CellProblem('; '.join(problems) or 'Phase identity changed since import')
                edit['_creation'] = record
                valid_creations.append(edit)
            except RegenerationFailedException:
                raise
            except Exception as ex:
                mark([edit], 'skipped', ex, True)
        if valid_creations:
            creation_choices = _fresh_choices(doc, [], specs)
            group = DB.TransactionGroup(doc, 'Data Link: Apply')
            if group.Start() != TransactionStatus.Started:
                raise _Stop('Could not start Apply transaction group')
            for index in range(0, len(valid_creations), CHUNK_SIZE):
                _create_chunk(doc, valid_creations[index:index + CHUNK_SIZE], by_col, creation_choices, output, report, mark)
        type_edits, parameter_edits = logic.write_plan([e for e in edits if e['column_id'] != rooms.CREATE_COLUMN])
        changing = set(e['unique_id'] for e in type_edits)
        parameters_by_uid = {}
        for edit in parameter_edits:
            parameters_by_uid.setdefault(edit['unique_id'], []).append(edit)
        blocked = set()
        # Preserve the three-way check BEFORE our intentional type changes.
        # New-type values are re-baselined only after this check succeeds.
        for edit in parameter_edits:
            if edit['unique_id'] not in changing:
                continue
            try:
                spec = by_col[edit['column_id']]
                owner, param = _guard(doc, edit, spec)
                if (bool(param.HasValue) != edit['original_has_value'] or
                        (param.HasValue and not _equal(_raw(param), edit['original_raw'], spec['storage']))):
                    raise _CellProblem('Changed in Revit since staging; reload and review')
            except RegenerationFailedException:
                raise
            except Exception as ex:
                blocked.add((edit['unique_id'], edit['column_id']))
                mark([edit], 'skipped', ex, True)
        if type_edits:
            catalogue = collect.type_catalogue(doc)
            type_labels = dict((tid, label) for label, tid in catalogue[0])
            if group is None:
                group = DB.TransactionGroup(doc, 'Data Link: Apply')
                if group.Start() != TransactionStatus.Started:
                    raise _Stop('Could not start Apply transaction group')
            for edit in type_edits:
                uid = edit['unique_id']
                same_row = parameters_by_uid.get(uid, ())
                records[(uid, edit['column_id'])].update(
                    old_type=type_labels.get(edit['original_raw'], edit['original_raw']),
                    new_type=edit['text'], replaced=False)
                try:
                    if edit['column_id'] not in by_col:
                        raise _CellProblem('Column no longer exists')
                    status, reason, detail, resolved = _change_type(doc, edit, catalogue, output,
                                                                  records[(uid, edit['column_id'])], type_labels)
                    records[(uid, edit['column_id'])].update(detail)
                    mark([edit], status, reason, status == 'rolled_back')
                    if status == 'committed' or reason == 'Already matches':
                        if resolved != uid:
                            report['replacements'][uid] = resolved
                        element = doc.GetElement(resolved)
                        typ = doc.GetElement(element.GetTypeId())
                        for param_edit in same_row:
                            param_edit['_resolved_uid'] = resolved
                            param_edit['type_unique_id'] = values.text(typ.UniqueId)
                            param_edit['_type_applied'] = True
                    else:
                        blocked.update((uid, e['column_id']) for e in same_row)
                except (RegenerationFailedException, _Stop) as ex:
                    mark([edit], 'unresolved' if getattr(ex, 'pending', False) else 'rolled_back', ex, True)
                    raise
                except Exception as ex:
                    if records[(uid, edit['column_id'])]['status'] == 'committed':
                        raise _Stop('Changed type could not be re-resolved; Apply group rolled back: {0}'.format(ex))
                    mark([edit], 'skipped', ex, True)
                    blocked.update((uid, e['column_id']) for e in same_row)
            for edit in parameter_edits:
                if (edit['unique_id'], edit['column_id']) in blocked:
                    if records[(edit['unique_id'], edit['column_id'])]['status'] == 'unresolved':
                        mark([edit], 'skipped', 'Type change failed; parameter edit not attempted', True)
        parameter_edits = [e for e in parameter_edits if (e['unique_id'], e['column_id']) not in blocked]
        # Refresh choice names on the API thread, including observed negative ids.
        # This prevents stale dropdown names resolving to deleted/replaced ids.
        row_ids = [doc.GetElement(e.get('_resolved_uid', e['unique_id'])) for e in parameter_edits]
        row_ids = [element.Id for element in row_ids if element is not None]
        rows = collect.read_rows(doc, row_ids, specs, 'instances')
        choices = _fresh_choices(doc, rows, specs)
        targets = OrderedDict()
        for edit in parameter_edits:
            spec = by_col.get(edit['column_id'])
            try:
                if spec is None:
                    raise _CellProblem('Column no longer exists')
                owner, param = _guard(doc, edit, spec)
                if edit.get('_type_applied'):
                    edit['original_raw'], edit['original_has_value'] = _raw(param), bool(param.HasValue)
                desired, clear = _desired(doc, edit, spec, param, choices.get(edit['column_id'], ()))
                if not _check_original(edit, param, spec, desired, clear):
                    mark([edit], 'skipped', 'Already matches')
                    continue
                edit['_desired'], edit['_clear'] = desired, clear
                target = targets.setdefault(values.text(owner.UniqueId), OrderedDict())
                target.setdefault(edit['column_id'], []).append(edit)
            except RegenerationFailedException:
                raise
            except Exception as ex:
                mark([edit], 'skipped', ex, True)
        # Defend against crafted requests bypassing the grid conflict check.
        for target in targets.values():
            for col, cells in list(target.items()):
                if len(set((e['_clear'], e['_desired']) for e in cells)) > 1:
                    mark(cells, 'skipped', 'Conflicting staged values for the same type', True)
                    del target[col]
        chunks = [target for target in targets.values() if target]
        if chunks and group is None:
            group = DB.TransactionGroup(doc, 'Data Link: Apply')
            if group.Start() != TransactionStatus.Started:
                raise _Stop('Could not start Apply transaction group')

        def run_chunk(chunk):
            # The active handles live in the outer scope for Pending retention.
            nonlocal_handles = [None, None]
            attempted = [e for target in chunk for cells in target.values() for e in cells]
            local_results, verified, touched = [], [], []
            tx_local = DB.Transaction(doc, 'Data Link: Apply {0} elements'.format(len(chunk)))
            nonlocal_handles[0] = tx_local
            try:
                if tx_local.Start() != TransactionStatus.Started:
                    raise _Stop('Could not start Apply chunk')
                options = tx_local.GetFailureHandlingOptions()
                logger = _logger(output)
                tx_local.SetFailureHandlingOptions(options.SetFailuresPreprocessor(logger))
                for target in chunk:
                    for col, cells in target.items():
                        spec = by_col[col]
                        eligible = []
                        for edit in cells:
                            try:
                                owner, param = _guard(doc, edit, spec)
                                if _check_original(edit, param, spec, edit['_desired'], edit['_clear']):
                                    eligible.append(edit)
                                else:
                                    local_results.append(([edit], 'skipped', 'Already matches', False))
                            except RegenerationFailedException:
                                raise
                            except Exception as ex:
                                local_results.append(([edit], 'skipped', values.text(ex), True))
                        if not eligible:
                            continue
                        first = eligible[0]
                        sub_local = DB.SubTransaction(doc)
                        nonlocal_handles[1] = sub_local
                        try:
                            if sub_local.Start() != TransactionStatus.Started:
                                raise _Stop('Could not start cell transaction')
                            owner, param = _guard(doc, first, spec)
                            touched.extend(eligible)
                            desired, clear = first['_desired'], first['_clear']
                            _set_parameter(doc, param, spec, desired, clear)
                            _commit(sub_local, 'Data Link: cell')
                            local_results.append((eligible, 'committed', u'', False))
                            verified.append((first, eligible, spec))
                        except RegenerationFailedException:
                            # Do not inspect the corrupted document; only abort.
                            safe_rollback(sub_local)
                            raise
                        except CommitFailed as ex:
                            if ex.status == TransactionStatus.Pending:
                                raise _Stop('Unresolved cell transaction (Pending)', True)
                            _rollback(sub_local)
                            local_results.append((eligible, 'rolled_back', values.text(ex), True))
                        except _Stop:
                            raise
                        except Exception as ex:
                            _rollback(sub_local)
                            local_results.append((eligible, 'rolled_back', values.text(ex), True))
                        nonlocal_handles[1] = None
                _commit(tx_local, 'Data Link: Apply chunk')
                for items, status, reason, problem in local_results:
                    mark(items, status, reason, problem)
                # Commit may regenerate / alter values. Never claim success from
                # just a pre-commit read. On mismatch abort the enclosing group.
                for first, aliases, spec in verified:
                    owner, param = _guard(doc, first, spec)
                    if not (not param.HasValue if first['_clear'] else
                            param.HasValue and _readback_equal(_raw(param), first['_desired'], spec['storage'])):
                        raise _Stop('Post-commit read-back mismatch; Apply group rolled back')
            except RegenerationFailedException:
                try:
                    _rollback(tx_local)
                    mark(touched, 'rolled_back', 'Regeneration failed; Apply stopped', True)
                except _Stop as stop:
                    if stop.pending:
                        raise
                raise
            except _Stop as ex:
                if ex.pending:
                    _pending_handles.extend([h for h in nonlocal_handles if h is not None])
                else:
                    safe_rollback(tx_local)
                raise
            except Exception as ex:
                if isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending:
                    _pending_handles.append(tx_local)
                    raise _Stop('Unresolved chunk transaction (Pending)', True)
                _rollback(tx_local)
                if len(chunk) == 1:
                    mark(attempted, 'rolled_back', ex, True)
                    for items, status, reason, problem in local_results:
                        if status != 'committed':
                            mark(items, status, reason, problem)
                else:
                    report['retries'] += 1
                    middle = len(chunk) // 2
                    run_chunk(chunk[:middle])
                    run_chunk(chunk[middle:])

        for index in range(0, len(chunks), CHUNK_SIZE):
            run_chunk(chunks[index:index + CHUNK_SIZE])
        if group is not None:
            # A later chunk can drive a parameter written in an earlier chunk.
            # Verify the FINAL values before preserving the whole Apply group.
            checked = set()
            for edit in edits:
                if records[(edit['unique_id'], edit['column_id'])]['status'] != 'committed':
                    continue
                if edit['column_id'] == rooms.CREATE_COLUMN:
                    _verify_created(doc, edit, by_col)
                    continue
                spec = by_col[edit['column_id']]
                if edit['column_id'] == logic.TYPE_COLUMN:
                    element = doc.GetElement(edit.get('_resolved_uid', edit['unique_id']))
                    if element is None or values.text(id_int(element.GetTypeId())) != edit['_desired']:
                        raise _Stop('Final type read-back mismatch; Apply group rolled back')
                    continue
                owner, param = _guard(doc, edit, spec)
                key = (values.text(owner.UniqueId), edit['column_id'])
                if key in checked:
                    continue
                checked.add(key)
                if not (not param.HasValue if edit['_clear'] else
                        param.HasValue and _readback_equal(_raw(param), edit['_desired'], spec['storage'])):
                    raise _Stop('Final read-back mismatch; Apply group rolled back')
            assimilate(group, 'Data Link: Apply')
            status = group.GetStatus()
            if status != TransactionStatus.Committed:
                raise CommitFailed('Data Link: Apply', status)
    except Exception as ex:
        pending = ((isinstance(ex, _Stop) and ex.pending) or
                   (isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending))
        report['stopped'] = True
        report['unresolved'] = True
        if pending:
            # NO further API calls, reads, refresh or cleanup after Pending.
            if group is not None:
                _pending_handles.append(group)
            for record in report['cells']:
                if record['status'] in ('committed', 'unresolved'):
                    record.update(status='unresolved', reason='Pending: Apply group outcome unresolved')
        else:
            report['replacements'].clear()
            rolled_back = False
            if group is not None:
                try:
                    _rollback(group)
                    rolled_back = True
                except Exception:
                    pass
            for record in report['cells']:
                if record['status'] == 'committed':
                    record.update(status='rolled_back' if rolled_back else 'unresolved', reason=values.text(ex))
                elif record['status'] == 'unresolved':
                    record['reason'] = u'Not attempted: {0}'.format(ex)
        report['stop_reason'] = values.text(ex)
    # Never expose provisional ids from a Pending or rolled-back group.
    committed_sources = set(c['unique_id'] for c in report['cells'] if c['status'] == 'committed')
    report['created'] = [r for r in report['created'] if r['source_unique_id'] in committed_sources]
    report['counts'] = dict((status, sum(1 for cell in report['cells'] if cell['status'] == status))
                            for status in ('committed', 'rolled_back', 'skipped', 'unresolved'))
    _print(output, u'Data Link Apply: {0}'.format(report['counts']))
    for cell in report['cells']:
        if cell['column_id'] == logic.TYPE_COLUMN:
            detail = u'{0} -> {1}; replaced {2}'.format(cell.get('old_type', '?'),
                cell.get('new_type', cell['text']), 'yes' if cell.get('replaced') else 'no')
            if cell.get('replaced'):
                detail += u'; element {0} -> {1}; row re-resolved to {2}'.format(
                    cell.get('old_element_id', '?'), cell.get('new_element_id', '?'),
                    cell.get('resolved_unique_id', '?'))
            cell['reason'] = (cell['reason'] + u'; ' if cell['reason'] else u'') + detail
        _print(output, u'{0} | {1} | {2} | {3}'.format(cell['status'], cell['unique_id'], cell['column_id'], cell['reason']))
    return report
