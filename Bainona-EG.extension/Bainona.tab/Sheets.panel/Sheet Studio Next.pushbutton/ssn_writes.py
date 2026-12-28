# -*- coding: utf-8 -*-
"""Sheet Studio toolbar writes: New sheet, Duplicate, Delete. Call ONLY from Execute.

Rename is not here: it goes through ssn_apply like every other number edit, so
there is one renumber path. Each action is one TransactionGroup = one undo step
with one SubTransaction per sheet, so one refused sheet never undoes another.

run() returns {'summary', 'details', 'new_ids'}; details name every sheet that
was skipped and everything that was not copied.
"""
from Autodesk.Revit import DB

from bainona.ids import id_int, make_id
from bainona.sheet_actions_logic import plan_new
from bainona.sheet_studio_logic import counted
from bainona.transactions import commit, assimilate, safe_rollback
from ssn_apply import _fresh_rows, _pending, _reason, _start, _unresolved_handles

ACTIONS = ('new_sheets', 'duplicate', 'delete')

try:
    text_type = unicode
except NameError:
    text_type = str


def has_collections():
    return hasattr(DB, 'SheetCollection') and hasattr(DB.ViewSheet, 'SheetCollectionId')


def new_report():
    return {'done': [], 'skipped': [], 'details': [], 'new_ids': [], 'summary': u''}


def skip(report, label, reason):
    report['skipped'].append((label, reason))
    report['details'].append(u'{0}: skipped, {1}'.format(label, reason))


def step(doc, report, label, operation):
    """One sheet in its own SubTransaction. Returns the result, or None when it was skipped."""
    sub = DB.SubTransaction(doc)
    try:
        sub.Start()
        result = operation()
        commit(sub, label)
        report['done'].append(result)
        return result
    except Exception as ex:
        safe_rollback(sub)
        skip(report, label, text_type(ex))
        return None


def run_group(doc, title, report, operation):
    """Run operation() in one Transaction inside one group; keep it only if a sheet changed."""
    messages = []
    tx = None
    group = DB.TransactionGroup(doc, title)
    if group.Start() != DB.TransactionStatus.Started:
        raise RuntimeError(u'Revit did not start "{0}"'.format(title))
    try:
        tx = _start(doc, title, messages)
        operation()
        if report['done']:
            commit(tx)
            assimilate(group)
        else:
            safe_rollback(tx)
            safe_rollback(group)
    except Exception as ex:
        if _pending(ex):
            _unresolved_handles.extend([group, tx])
            raise
        if tx is not None:
            safe_rollback(tx)
        safe_rollback(group)
        raise RuntimeError(u'nothing was changed. ' + _reason(ex, messages))


def finish(report, verb, noun='sheet'):
    """Footer text: what was done, what was skipped and the first reason."""
    parts = [u'{0} {1}'.format(verb, counted(len(report['done']), noun)) if report['done']
             else u'No sheets {0}'.format(verb.lower())]
    if report['skipped']:
        parts.append(u'{0} skipped ({1}: {2})'.format(len(report['skipped']), *report['skipped'][0]))
    report['summary'] = u' · '.join(parts)
    return report


def set_number_and_name(doc, sheet, number, name, collection_id=-1):
    """Collection first: the number only has to be unique inside it."""
    if has_collections() and collection_id not in (None, -1):
        sheet.SheetCollectionId = make_id(collection_id)
    sheet.SheetNumber = number
    if name is not None:
        sheet.Name = name
    if sheet.SheetNumber != number:
        raise ValueError(u'number read-back differs')


def _new_sheets(doc, request):
    unused, count, start, name, type_id = request
    report = new_report()
    if not 1 <= int(count) <= 200:
        raise ValueError('The count must be from 1 to 200.')
    tb_id = DB.ElementId.InvalidElementId
    if type_id is not None:
        tb_id = make_id(int(type_id))
        typ = doc.GetElement(tb_id)
        if (not isinstance(typ, DB.FamilySymbol) or typ.Category is None
                or id_int(typ.Category.Id) != int(DB.BuiltInCategory.OST_TitleBlocks)):
            raise ValueError('The chosen title block type no longer exists. Refresh and try again.')
    collections = has_collections()
    planned = plan_new(start, count, name, _fresh_rows(doc, collections), collections)

    def create(item):
        sheet = DB.ViewSheet.Create(doc, tb_id)
        # A blank name keeps Revit's own default ("Unnamed").
        set_number_and_name(doc, sheet, item['number'], item['name'] or None)
        return id_int(sheet.Id)

    def operation():
        for item in planned:
            label = u'Sheet {0}'.format(item['number'])
            if item['reason']:
                skip(report, label, item['reason'])
                continue
            new_id = step(doc, report, label, lambda item=item: create(item))
            if new_id is not None:
                report['new_ids'].append(new_id)
    run_group(doc, 'Sheet Studio: New sheets', report, operation)
    return finish(report, u'Created')


def run(uidoc, request):
    """Apply one toolbar request (plain values only) and return its report."""
    action = request[0] if request else None
    if action not in ACTIONS:
        raise ValueError('Unknown Sheet Studio action request.')
    if uidoc.Document.IsReadOnly:
        raise ValueError('The model is read-only.')
    if action == 'new_sheets':
        return _new_sheets(uidoc.Document, request)
    if action == 'duplicate':
        import ssn_duplicate
        return ssn_duplicate.duplicate(uidoc.Document, request)
    import ssn_delete
    return ssn_delete.delete(uidoc, request)
