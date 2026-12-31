# -*- coding: utf-8 -*-
"""Sheet Studio -- write staged cell edits. Handler side: call ONLY from Execute.

One TransactionGroup ("Sheet Studio: apply edits") = one undo step.
- Every sheet is read again from the model; nothing from the window is trusted.
- A cell whose value changed in Revit after the grid read it is not written (it stays
  staged, red); every comparison runs before the first write.
- Sheet numbers are re-validated against the CURRENT numbers of every sheet
  (placeholders included) and written in ONE transaction, via temporary numbers
  first so swaps work. If any renumber is blocked, every renumber is held.
- Every other edit runs in one transaction per sheet, so one failing sheet never
  undoes another. Every value is read back before the commit.
- Every edit ends in report['applied'] or report['failed'] -- nothing is
  skipped silently.
A Pending commit is raised (CommitFailed) so the handler stops all further work.
"""
import uuid

from Autodesk.Revit import DB
from System.Collections.Generic import List

from bainona.ids import id_int, make_id
from bainona.sheet_data import _parameter_readers, _name, is_yesno
from bainona.sheet_studio_logic import validate_sheet_edits, counted
from bainona.transactions import commit, assimilate, safe_rollback, CommitFailed, TransactionStatus
from bec_sheet_csv import param_value_string

GROUP_NAME = 'Sheet Studio: apply edits'
FIELD_LABELS = {'number': 'Sheet number', 'name': 'Sheet name',
                'title_block': 'Title block', 'revisions': 'Revisions on sheet'}

# Native wrappers of a Pending transaction must stay alive until Revit resolves it.
_unresolved_handles = []

try:
    text_type = unicode
except NameError:
    text_type = str


def _pending(ex):
    return isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending


class _Failures(DB.IFailuresPreprocessor):
    """Records every Revit failure message; an error rolls the transaction back.

    Warnings are left to Revit (never deleted in bulk)."""

    def __init__(self, messages):
        self.messages = messages

    def PreprocessFailures(self, accessor):
        has_error = False
        for failure in accessor.GetFailureMessages():
            self.messages.append(failure.GetDescriptionText())
            if failure.GetSeverity() != DB.FailureSeverity.Warning:
                has_error = True
        return (DB.FailureProcessingResult.ProceedWithRollBack if has_error
                else DB.FailureProcessingResult.Continue)


def _start(doc, name, messages):
    tx = DB.Transaction(doc, name)
    if tx.Start() != DB.TransactionStatus.Started:
        raise RuntimeError(u'Revit did not start "{0}"'.format(name))
    try:
        options = tx.GetFailureHandlingOptions()
        options.SetFailuresPreprocessor(_Failures(messages))
        options.SetClearAfterRollback(True)
        tx.SetFailureHandlingOptions(options)
    except Exception:
        # The caller never receives this transaction, so it must not stay open.
        safe_rollback(tx)
        raise
    return tx


def _reason(ex, messages):
    text = text_type(ex)
    if messages:
        text += u' Revit: ' + u'; '.join(messages[:3])
    return text


def _blocks(doc, sheet):
    # By owner, as the snapshot does: a collector on the view would miss a hidden title block.
    return list(DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_TitleBlocks)
                .WhereElementIsNotElementType().WherePasses(DB.ElementOwnerViewFilter(sheet.Id)))


def _blocked_reason(doc, elements):
    """Checked BEFORE any transaction. Never borrows or synchronises for the user."""
    if doc.IsReadOnly:
        return u'the model is read-only'
    if not doc.IsWorkshared:
        return u''
    for element in elements:
        status = DB.WorksharingUtils.GetCheckoutStatus(doc, element.Id)
        if status == DB.CheckoutStatus.OwnedByOtherUser:
            owner = DB.WorksharingUtils.GetWorksharingTooltipInfo(doc, element.Id).Owner or u'another user'
            return u'element {0} is borrowed by {1}'.format(id_int(element.Id), owner)
        if hasattr(DB.WorksharingUtils, 'GetModelUpdatesStatus'):
            update = DB.WorksharingUtils.GetModelUpdatesStatus(doc, element.Id)
            if update in (DB.ModelUpdatesStatus.UpdatedInCentral, DB.ModelUpdatesStatus.DeletedInCentral):
                return u'element {0} is not current with central -- Reload Latest first'.format(id_int(element.Id))
    return u''


def _field_label(doc, sid, field):
    """The name a person knows the field by; its key only when the parameter cannot be read."""
    if field in FIELD_LABELS:
        return FIELD_LABELS[field]
    try:
        return _parameter(doc, doc.GetElement(make_id(sid)), field, check=False).Definition.Name
    except Exception:
        return field


def _label(sheet):
    return u'{0} - {1}'.format(sheet.SheetNumber, _name(sheet))


# ------------------------------------------------------------------ changed in Revit since the list was read
STALE = u'changed in Revit since the list was read (now "{0}"): check it, then Apply again'
_YES, _NO = (u'1', u'yes', u'true'), (u'0', u'no', u'false')


def _ids(values):
    return tuple(sorted(set(int(v) for v in values or ())))


def _ids_now(doc, sheet, field):
    """As the snapshot holds them: the set of title block type ids / the additional revision ids."""
    if field == 'title_block':
        return _ids(id_int(block.GetTypeId()) for block in _blocks(doc, sheet))
    return _ids(id_int(i) for i in sheet.GetAdditionalRevisionIds())


def _ids_text(doc, field, ids):
    labels = []
    for rid in ids:
        element = doc.GetElement(make_id(rid))
        if element is None:
            labels.append(u'{0}'.format(rid))
        elif field == 'title_block':
            labels.append(u'{0} : {1}'.format(element.FamilyName, _name(element)))
        else:
            try:
                labels.append(u'{0}'.format(element.RevisionNumber))
            except Exception:
                # Per-sheet numbering has no project-wide number (as sheet_data.collect_revisions).
                labels.append(u'Seq {0}'.format(element.SequenceNumber))
    return u', '.join(labels) or (u'(None)' if field == 'title_block' else u'—')


def _flag(text):
    low = text.strip().lower()
    return True if low in _YES else False if low in _NO else None


def _text_now(doc, sheet, field):
    """(shown, forms, flag): the value as sheet_data reads it for the snapshot, every form a
    caller may hold it in (Excel sync holds Yes/No as words), and the Yes/No state or None.
    None: the parameter is not on this sheet."""
    if field == 'number':
        return sheet.SheetNumber, (sheet.SheetNumber,), None
    if field == 'name':
        name = _name(sheet)
        return name, (name,), None
    reader = _parameter_readers(doc, [field]).get(field)
    param = sheet.get_Parameter(reader) if reader is not None else None
    if param is None:
        return None  # Writing it gives the exact reason.
    shown = param_value_string(param)
    if param.StorageType == DB.StorageType.Integer and is_yesno(param):
        flag = param.AsInteger() == 1
        return shown, (shown, u'Yes' if flag else u'No'), flag
    return shown, (shown,), None


def _freshness(doc, sheet, field, value, original):
    """Compare the value the grid had with the model as it is now, before anything is written.
    None: write it. True: the model already has the new value. Text: why it is not written."""
    if original is None:
        return None  # The caller sent no original: today's behaviour.
    if field in ('title_block', 'revisions'):
        now = _ids_now(doc, sheet, field)
        if now == _ids(original):
            return None
        if now == ((int(value),) if field == 'title_block' else _ids(value)):
            return True
        return STALE.format(_ids_text(doc, field, now))
    now = _text_now(doc, sheet, field)
    if now is None:
        return None
    shown, forms, flag = now
    if text_type(original) in forms:
        return None
    new = u'' if value is None else text_type(value)
    if field == 'number':
        new = new.strip()
    if new in forms or (flag is not None and _flag(new) == flag):
        return True
    return STALE.format(shown)


def _fresh_rows(doc, has_collections):
    rows = []
    for sheet in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet):
        rows.append({'id': id_int(sheet.Id), 'number': sheet.SheetNumber, 'name': _name(sheet),
                     'collection_id': id_int(sheet.SheetCollectionId) if has_collections else -1})
    return rows


# ------------------------------------------------------------------ cell writes
def _parameter(doc, sheet, key, check=True):
    reader = _parameter_readers(doc, [key]).get(key)
    param = sheet.get_Parameter(reader) if reader is not None else None
    if param is None:
        raise ValueError(u'the parameter is not on this sheet')
    if check and param.IsReadOnly:
        raise ValueError(u'the parameter is read-only')
    return param


def _write_parameter(param, value):
    """Returns the raw value to read back. Blank clears; never 'no change'."""
    text = u'' if value is None else text_type(value)
    storage = param.StorageType
    if storage == DB.StorageType.String:
        param.Set(text)
        return ('text', text)
    if text.strip() == u'':
        if not hasattr(param, 'ClearValue') or not param.ClearValue():
            raise ValueError(u'Revit cannot clear this value (number / reference parameter)')
        return ('cleared', None)
    if storage == DB.StorageType.Integer:
        if is_yesno(param):
            low = text.strip().lower()
            if low not in (u'0', u'1', u'yes', u'no', u'true', u'false'):
                raise ValueError(u'Yes/No needs Yes or No')
            number = 1 if low in (u'1', u'yes', u'true') else 0
        else:
            try:
                number = int(text.strip())
            except ValueError:
                raise ValueError(u'"{0}" is not a whole number'.format(text))
        param.Set(number)
        return ('int', number)
    if storage == DB.StorageType.Double:
        if not param.SetValueString(text):
            raise ValueError(u'Revit could not read "{0}" in project units'.format(text))
        return ('double', param.AsDouble())
    if storage == DB.StorageType.ElementId:
        try:
            number = int(text.strip())
        except ValueError:
            raise ValueError(u'"{0}" is not an element id'.format(text))
        param.Set(make_id(number))
        return ('id', number)
    raise ValueError(u'unsupported parameter type')


def _check_parameter(param, expected):
    kind, value = expected
    if kind == 'text':
        ok = (param.AsString() or u'') == value
    elif kind == 'cleared':
        ok = not param.HasValue
    elif kind == 'int':
        ok = param.AsInteger() == value
    elif kind == 'double':
        ok = abs(param.AsDouble() - value) <= max(1e-9, abs(value) * 1e-9)
    else:
        ok = id_int(param.AsElementId()) == value
    if not ok:
        raise ValueError(u'read-back differs (Revit shows "{0}")'.format(param_value_string(param)))


def _write_title_block(doc, sheet, value):
    blocks = _blocks(doc, sheet)
    if not blocks:
        raise ValueError(u'the sheet has no title block')
    type_id = make_id(int(value))
    typ = doc.GetElement(type_id)
    if (not isinstance(typ, DB.FamilySymbol) or typ.Category is None
            or id_int(typ.Category.Id) != int(DB.BuiltInCategory.OST_TitleBlocks)):
        raise ValueError(u'the title block type no longer exists')
    for block in blocks:
        block.ChangeTypeId(type_id)
    return int(value)


def _check_title_block(doc, sheet, expected):
    types = set(id_int(block.GetTypeId()) for block in _blocks(doc, sheet))
    if types != set([expected]):
        raise ValueError(u'title block read-back differs')


def _write_revisions(doc, sheet, value):
    wanted = sorted(set(int(v) for v in value or ()))
    current = set(id_int(i) for i in sheet.GetAdditionalRevisionIds())
    ids = List[DB.ElementId]()
    for rid in wanted:
        if not isinstance(doc.GetElement(make_id(rid)), DB.Revision):
            raise ValueError(u'revision {0} no longer exists'.format(rid))
        ids.Add(make_id(rid))
    # The API accepts this change; Revit's own dialog does not, so neither do we.
    for rid in current.symmetric_difference(wanted):
        revision = doc.GetElement(make_id(rid))
        if revision is not None and revision.Issued:
            raise ValueError(u'revision {0} is issued; an issued revision cannot be added or removed'.format(
                revision.SequenceNumber))
    sheet.SetAdditionalRevisionIds(ids)
    return wanted


def _check_revisions(sheet, expected):
    actual = sorted(id_int(i) for i in sheet.GetAdditionalRevisionIds())
    if actual != expected:
        raise ValueError(u'revisions read-back differs')


def _write_cell(doc, sheet, field, value):
    if field == 'name':
        sheet.Name = text_type(value)
        return text_type(value)
    if field == 'title_block':
        return _write_title_block(doc, sheet, value)
    if field == 'revisions':
        return _write_revisions(doc, sheet, value)
    return _write_parameter(_parameter(doc, sheet, field), value)


def _check_cell(doc, sheet, field, expected):
    if field == 'name':
        if _name(sheet) != expected:
            raise ValueError(u'name read-back differs')
    elif field == 'title_block':
        _check_title_block(doc, sheet, expected)
    elif field == 'revisions':
        _check_revisions(sheet, expected)
    else:
        reader = _parameter_readers(doc, [field]).get(field)
        _check_parameter(sheet.get_Parameter(reader), expected)


# ------------------------------------------------------------------ main entry
def apply_edits(doc, edits):
    """edits = ((sheet_id, field, value[, original]), ...). Returns a plain report dict:
    applied [(sid, field)], failed [(sid, field, reason)], stale [(sid, field)], summary, details.

    original = the value the grid had, in the snapshot's form (sheet_data). When the model
    no longer has it, that cell is not written; when the model already has the new value,
    it counts as applied. Every comparison runs before the first write."""
    report = {'applied': [], 'failed': [], 'stale': [], 'details': [], 'summary': u''}

    def fail(sid, field, reason, label=None):
        report['failed'].append((sid, field, reason))
        report['details'].append(u'{0} / {1}: {2}'.format(label or u'Sheet id {0}'.format(sid),
                                                         _field_label(doc, sid, field), reason))

    by_sheet, sheets, labels, originals = {}, {}, {}, {}
    for edit in edits:
        sid, field, value = int(edit[0]), edit[1], edit[2]
        by_sheet.setdefault(sid, []).append((field, value))
        originals[(sid, field)] = edit[3] if len(edit) > 3 else None
    stale_numbers = []
    for sid, cells in sorted(by_sheet.items()):
        sheet = doc.GetElement(make_id(sid))
        if not isinstance(sheet, DB.ViewSheet):
            for field, unused in cells:
                fail(sid, field, u'the sheet no longer exists -- Refresh')
            continue
        labels[sid] = _label(sheet)
        touched = [sheet] + (_blocks(doc, sheet) if any(f == 'title_block' for f, v in cells) else [])
        reason = _blocked_reason(doc, touched)
        if reason:
            for field, unused in cells:
                fail(sid, field, reason, labels[sid])
            continue
        sheets[sid] = sheet
        kept = []
        for field, value in cells:
            try:
                verdict = _freshness(doc, sheet, field, value, originals[(sid, field)])
            except Exception as ex:
                verdict = u'could not read the current value ({0})'.format(text_type(ex))
            if verdict is True:
                report['applied'].append((sid, field))
            elif verdict:
                fail(sid, field, verdict, labels[sid])
                report['stale'].append((sid, field))
                if field == 'number':
                    stale_numbers.append((sid, verdict))
            else:
                kept.append((field, value))
        by_sheet[sid] = kept

    # Numbers and names: validated again against the model as it is NOW.
    has_collections = hasattr(DB, 'SheetCollection') and hasattr(DB.ViewSheet, 'SheetCollectionId')
    naming = [{'id': sid, 'key': field, 'value': value}
              for sid in sheets for field, value in by_sheet[sid] if field in ('number', 'name')]
    errors = validate_sheet_edits(_fresh_rows(doc, has_collections), naming, has_collections, block_hidden=True)
    renumber = [(sid, text_type(value).strip()) for sid in sorted(sheets)
                for field, value in by_sheet[sid] if field == 'number']
    # A number changed in Revit is a blocked renumber: every renumber is held (all or nothing).
    number_errors = stale_numbers + [(sid, reason) for (sid, key), reason in errors.items() if key == 'number']
    if number_errors:
        first = number_errors[0][1]
        for sid, unused in renumber:
            reason = errors.get((sid, 'number')) or u'held: another renumber is blocked ({0})'.format(first)
            fail(sid, 'number', reason, labels[sid])
        renumber = []

    already = len(report['applied'])  # Already in the model: nothing written for these.
    group = DB.TransactionGroup(doc, GROUP_NAME)
    if group.Start() != DB.TransactionStatus.Started:
        raise RuntimeError(u'Revit did not start "{0}"'.format(GROUP_NAME))
    try:
        if renumber:
            _renumber(doc, sheets, renumber, labels, report, fail)
        for sid in sorted(sheets):
            cells = [(field, value) for field, value in by_sheet[sid] if field != 'number']
            blocked = [(f, v) for f, v in cells if (sid, f) in errors]
            for field, unused in blocked:
                fail(sid, field, errors[(sid, field)], labels[sid])
            cells = [(f, v) for f, v in cells if (sid, f) not in errors]
            if cells:
                _write_sheet(doc, sheets[sid], sid, cells, labels[sid], report, fail)
        if len(report['applied']) > already:
            assimilate(group)
        else:
            safe_rollback(group)
    except Exception as ex:
        if _pending(ex):
            _unresolved_handles.append(group)
            raise
        safe_rollback(group)
        raise
    applied, failed = len(report['applied']), len(report['failed'])
    report['summary'] = (u'{0} applied'.format(counted(applied, 'change')) +
                         (u' · {0} failed -- still staged, see the red cells'.format(failed) if failed else u''))
    return report


def _renumber(doc, sheets, renumber, labels, report, fail):
    messages = []
    tx = _start(doc, 'Sheet Studio: renumber sheets', messages)
    try:
        taken = set(s.SheetNumber for s in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet))
        taken.update(number for unused, number in renumber)
        stamp = uuid.uuid4().hex[:8]
        for index, (sid, unused) in enumerate(renumber):
            temp = u'SS-TMP-{0}-{1}'.format(stamp, index)
            while temp in taken:
                temp += u'-'
            taken.add(temp)
            sheets[sid].SheetNumber = temp
        for sid, number in renumber:
            sheets[sid].SheetNumber = number
        doc.Regenerate()
        for sid, number in renumber:
            if sheets[sid].SheetNumber != number:
                raise ValueError(u'number read-back differs')
        commit(tx)
        report['applied'].extend((sid, 'number') for sid, unused in renumber)
    except Exception as ex:
        if _pending(ex):
            _unresolved_handles.append(tx)
            raise
        safe_rollback(tx)
        reason = u'renumber rolled back: ' + _reason(ex, messages)
        for sid, unused in renumber:
            fail(sid, 'number', reason, labels[sid])


def _write_sheet(doc, sheet, sid, cells, label, report, fail):
    messages = []
    tx = _start(doc, u'Sheet Studio: edit sheet {0}'.format(sheet.SheetNumber), messages)
    try:
        expected = [(field, _write_cell(doc, sheet, field, value)) for field, value in cells]
        doc.Regenerate()
        for field, value in expected:
            _check_cell(doc, sheet, field, value)
        commit(tx)
        report['applied'].extend((sid, field) for field, unused in cells)
    except Exception as ex:
        if _pending(ex):
            _unresolved_handles.append(tx)
            raise
        safe_rollback(tx)
        reason = _reason(ex, messages)
        for field, unused in cells:
            fail(sid, field, reason, label)
