# -*- coding: utf-8 -*-
# bainona/worksets.py  --  Worksharing, workset, save/sync utilities.
# Moved from oa_utils.py. Import from here in new tools.

from Autodesk.Revit.DB import (
    FilteredWorksetCollector,
    SaveOptions,
    SynchronizeWithCentralOptions,
    TransactWithCentralOptions,
    WorksetKind,
)


def get_user_worksets(doc, output):
    """
    Returns a dict { workset_name: WorksetId } for every user workset.
    Returns an empty dict when the model is not workshared or the collector fails.
    """
    if not doc.IsWorkshared:
        return {}
    try:
        collector = FilteredWorksetCollector(doc).OfKind(WorksetKind.UserWorkset)
        return {ws.Name: ws.Id for ws in collector.ToWorksets()}
    except Exception as ex:
        output.print_md('&nbsp;&nbsp;&nbsp;[WARN] Could not read worksets: {0}'.format(str(ex)))
        return {}


def get_save_method(doc):
    """
    Returns 'sync' or 'save' based on the state of an already-open document.

    Rules:
      not workshared                     -> 'save'
      workshared + detached              -> 'save'  (central link broken)
      workshared + not detached          -> 'sync'
    """
    if not doc.IsWorkshared:
        return 'save'
    if hasattr(doc, 'IsDetached') and doc.IsDetached:
        return 'save'
    return 'sync'


def do_save(doc):
    """
    Plain local save. Use when get_save_method() returns 'save'.
    """
    opts         = SaveOptions()
    opts.Compact = False
    doc.Save(opts)


# Kept as the default so existing callers (Family Reloader, Batch SP Import,
# Standards Manager) sync with the exact comment they always have.
DEFAULT_SYNC_COMMENT = 'Reload families -- Bainona-EG'


def do_sync(doc, output, comment=None):
    """
    Syncs the local copy back to central. Use when get_save_method() returns 'sync'.
    Works for both network centrals and cloud (ACC / BIM 360) workshared models.

    `comment` is the message written to the sync history. Pass a tool-specific
    string -- it is what a coordinator sees in the model's sync log. Defaults
    to DEFAULT_SYNC_COMMENT for back-compatibility with existing callers.

    RelinquishOwnership is intentionally skipped -- SynchronizeWithCentral
    handles relinquishing internally; calling it explicitly throws a managed
    exception when no elements are explicitly borrowed.
    """
    output.print_md('&nbsp;&nbsp;&nbsp;[sync-1] Building sync options...')
    transact_opts     = TransactWithCentralOptions()
    sync_opts         = SynchronizeWithCentralOptions()
    sync_opts.Comment = comment or DEFAULT_SYNC_COMMENT
    sync_opts.Compact = False

    output.print_md('&nbsp;&nbsp;&nbsp;[sync-2] Calling SynchronizeWithCentral...')
    doc.SynchronizeWithCentral(transact_opts, sync_opts)
    output.print_md('&nbsp;&nbsp;&nbsp;[sync-3] Sync complete.')
