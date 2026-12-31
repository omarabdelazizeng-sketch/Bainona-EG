# -*- coding: utf-8 -*-
"""Sheet Studio -- Revisions page writes: New revision and Remove clouds. Call ONLY from Execute (ssn_writes.run).

Both return the usual {'summary', 'details', 'new_ids'}; new_ids stays empty because it means new
SHEETS to the window (it would change the ticks). A rolled back removal raises, so the footer shows
an error and not a success; a Pending outcome raises CommitFailed(Pending) so the handler stops.
"""
import json

from bainona.revision_clouds_logic import remove_revision_clouds, TX_NAME
from bainona.revisions_engine import create_revision, UnresolvedTransaction
from bainona.transactions import CommitFailed, TransactionStatus

try:
    text_type = unicode
except NameError:
    text_type = str


def new_revision(doc, argument):
    """argument: JSON text {'description', 'date', 'issued_to', 'issued_by'}."""
    data = json.loads(argument)
    try:
        rid = create_revision(doc, description=data.get('description') or u'', date=data.get('date') or u'',
                              issued_to=data.get('issued_to') or u'', issued_by=data.get('issued_by') or u'')
    except UnresolvedTransaction:
        raise CommitFailed(u'Sheet Studio: Create Revision', TransactionStatus.Pending)
    label = data.get('description') or data.get('date') or u'(no description)'
    return {'summary': u'Created revision: {0}'.format(label), 'details': [], 'new_ids': [], 'revision_id': rid}


def remove_clouds(doc, argument):
    """argument: JSON text {'cloud_ids': [...], 'keep_on_sheets': bool}. The ids are the whole truth."""
    data = json.loads(argument)
    payload = {'cloud_ids': [int(cid) for cid in data.get('cloud_ids') or ()],
               'keep_on_sheets': bool(data.get('keep_on_sheets', True)), 'delete_tags': True}
    report = remove_revision_clouds(doc, payload)
    if report.get('unresolved'):
        raise CommitFailed(TX_NAME, TransactionStatus.Pending)
    if report.get('rolled_back'):
        raise RuntimeError(report['summary'])
    return {'summary': report['summary'], 'details': list(report['details']), 'new_ids': []}
