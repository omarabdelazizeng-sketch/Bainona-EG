# -*- coding: utf-8 -*-
# ram_core.py -- open, sync-with-relinquish and close ONE central model.
# Author: Omar Abdelaziz
#
# Shared by script.py (normal run, the current Revit user) and by
# ram_other_user.py (the second Revit started under a colleague's username).
# It takes the Application and a log callable, so it never depends on a
# pyRevit output window being open.

import traceback

from Autodesk.Revit.DB import (
    DetachFromCentralOption,
    ModelPathUtils,
    OpenOptions,
    RelinquishOptions,
    SynchronizeWithCentralOptions,
    TransactWithCentralOptions,
    WorksetConfiguration,
    WorksetConfigurationOption,
)

from ram_files import classify, open_paths, first_line, base_name


def _open_options():
    opts = OpenOptions()
    opts.Audit = False
    # Stay attached to central -- a detached copy owns nothing to release.
    opts.DetachFromCentralOption = DetachFromCentralOption.DoNotDetach
    # Closed worksets load almost no geometry, so even big centrals open fast.
    opts.SetOpenWorksetsConfiguration(
        WorksetConfiguration(WorksetConfigurationOption.CloseAllWorksets))
    return opts


def _sync_options(compact, comment):
    relinquish = RelinquishOptions(True)          # True = everything
    relinquish.CheckedOutElements = True
    relinquish.UserWorksets = True
    relinquish.StandardWorksets = True
    relinquish.ViewWorksets = True
    relinquish.FamilyWorksets = True

    sync = SynchronizeWithCentralOptions()
    sync.SetRelinquishOptions(relinquish)
    sync.Compact = bool(compact)
    sync.SaveLocalBefore = False
    sync.SaveLocalAfter = False
    sync.Comment = comment
    return sync


def _was_open(doc, before):
    for d in before:
        try:
            if d.Equals(doc):
                return True
        except Exception:
            continue
    return False


def relinquish_one(app, path, compact, comment, log):
    """Open, sync-with-relinquish, close. Returns (outcome, detail).

    outcome is 'Released', 'Skipped' or 'Failed'. `log(text)` receives
    markdown (tracebacks, warnings).
    """
    # Re-check now: the session may have changed since the window closed.
    check = classify(path, open_paths(app))
    if not check.ready:
        return 'Skipped', check.status

    try:
        model_path = ModelPathUtils.ConvertUserVisiblePathToModelPath(path)
    except Exception as ex:
        return 'Failed', 'Invalid path: {0}'.format(first_line(ex))

    # OpenDocumentFile hands back the EXISTING document when the file is
    # already open (or loaded as a link). Closing that would throw away the
    # user's work, so remember what was open and never close it.
    before = list(app.Documents)

    try:
        doc = app.OpenDocumentFile(model_path, _open_options())
    except Exception as ex:
        log('```\n{0}\n```'.format(traceback.format_exc()))
        return 'Failed', 'Open failed: {0}'.format(first_line(ex))

    if doc is None:
        return 'Failed', 'Revit returned no document'

    if doc.IsLinked or _was_open(doc, before):
        return 'Skipped', 'Already open in this session: left open, nothing done'

    try:
        if not doc.IsWorkshared:
            return 'Skipped', 'Not workshared'
        doc.SynchronizeWithCentral(TransactWithCentralOptions(),
                                   _sync_options(compact, comment))
        return 'Released', 'Synchronized{0}'.format(' + compacted' if compact else '')
    except Exception as ex:
        log('```\n{0}\n```'.format(traceback.format_exc()))
        return 'Failed', 'Sync failed: {0}'.format(first_line(ex))
    finally:
        try:
            doc.Close(False)
        except Exception as ex:
            log('&nbsp;&nbsp;[WARN] Could not close {0}: {1}'.format(
                base_name(path), first_line(ex)))
