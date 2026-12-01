# -*- coding: utf-8 -*-
"""Existing Views operations, dispatched only after the modal window closes."""
from Autodesk.Revit import DB
from bainona.ids import make_id
from bainona.transactions import commit, safe_rollback, CommitFailed, TransactionStatus
from vm_writers import apply_row_to_view
from vm_operations import rename_views
from vm_tabs_api import editable


def execute_views(doc, action, payload, output):
    transaction = DB.Transaction(doc, 'Bainona: View Manager -- {0}'.format(action))
    messages = []
    try:
        transaction.Start()
        if action == 'rename':
            views = [doc.GetElement(make_id(i)) for i in payload['ids']]
            for view in views:
                editable(doc, view)
            renamed, errors = rename_views(doc, views, payload['prefix'], payload['suffix'],
                                           messages, payload['new_name'])
            messages.append('Renamed: {0}; errors: {1}'.format(renamed, errors))
        else:
            for row in payload['rows']:
                try:
                    view = doc.GetElement(make_id(row['ElementId']))
                    editable(doc, view)
                    reasons = apply_row_to_view(view, row, payload['templates'], payload['scope_boxes'],
                                                payload['originals'][row['ElementId']])
                    messages.append(u'[{0}] {1}{2}'.format('WARN' if reasons else 'OK',
                                    row['ViewName'], ': ' + '; '.join(reasons) if reasons else ''))
                except Exception as ex:
                    messages.append(u'[FAILED] {0}: {1}'.format(row['ViewName'], ex))
        commit(transaction)
    except Exception as ex:
        if isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending:
            output.print_md(u'**[UNRESOLVED] Views transaction Pending: {0}**'.format(ex))
            return {'safe': False, 'committed': False}
        safe_rollback(transaction)
        output.print_md(u'**[FAILED] Views transaction did not commit: {0}**'.format(ex))
        return {'safe': True, 'committed': False}
    for message in messages:
        output.print_md(message)
    return {'safe': True, 'committed': True}
