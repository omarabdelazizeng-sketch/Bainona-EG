# -*- coding: utf-8 -*-
"""Sheet Studio toolbar writes: New sheet, Convert, Duplicate, Delete, Excel link, revisions. Call ONLY from Execute.

Rename is not here: it goes through ssn_apply like every other number edit, so
there is one renumber path. Each action is one TransactionGroup = one undo step
with one SubTransaction per sheet, so one refused sheet never undoes another.

run() returns {'summary', 'details', 'new_ids'}; details name every sheet that
was skipped and everything that was not copied.
"""
from Autodesk.Revit import DB

from bainona.ids import make_id
from bainona.sheet_studio_logic import counted
from bainona.transactions import commit, assimilate, safe_rollback
from ssn_apply import _pending, _reason, _start, _unresolved_handles

ACTIONS = ('new_sheets', 'convert', 'duplicate', 'delete', 'link_save', 'link_remove', 'link_sync',
           'revision_new', 'clouds_remove')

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
             else u'No {0}s {1}'.format(noun, verb.lower())]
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


def run(uidoc, request):
    """Apply one toolbar request (plain values only) and return its report."""
    action = request[0] if request else None
    if action not in ACTIONS:
        raise ValueError('Unknown Sheet Studio action request.')
    if uidoc.Document.IsReadOnly:
        raise ValueError('The model is read-only.')
    if action in ('new_sheets', 'convert'):
        import ssn_new_writes
        work = ssn_new_writes.create if action == 'new_sheets' else ssn_new_writes.convert
        return work(uidoc.Document, request[1])
    if action in ('revision_new', 'clouds_remove'):
        import ssn_revisions_writes
        work = ssn_revisions_writes.new_revision if action == 'revision_new' else ssn_revisions_writes.remove_clouds
        return work(uidoc.Document, request[1])
    if action.startswith('link_'):
        import ssn_link_writes
        if action == 'link_remove':
            return ssn_link_writes.remove(uidoc.Document)
        return (ssn_link_writes.save if action == 'link_save' else ssn_link_writes.sync)(uidoc.Document, request[1])
    if action == 'duplicate':
        import ssn_duplicate
        return ssn_duplicate.duplicate(uidoc.Document, request)
    import ssn_delete
    return ssn_delete.delete(uidoc, request)
