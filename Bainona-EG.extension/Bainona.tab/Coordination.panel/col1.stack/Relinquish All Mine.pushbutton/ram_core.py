# -*- coding: utf-8 -*-
# ram_core.py -- release everything ONE user holds in ONE central model.
# Author: Omar Abdelaziz
#
# Shared by script.py (normal run, the current Revit user) and by
# ram_other_user.py (the second Revit started under a colleague's username).
# It takes the Application and a log callable, so it never depends on a
# pyRevit output window being open.
#
# How: make a fresh LOCAL copy of the central in %TEMP%, open it with all
# worksets closed, synchronize with every relinquish option, close it and
# delete the copy -- what a person does by hand. In a newly started Revit
# the first open sometimes crashes inside Revit ("catch
# SelectedPartitionsForEdit", 17.12.2026), so a second fresh local is tried,
# and opening the central file itself is the last fallback.

import os
import shutil
import tempfile
import time
import traceback
import uuid

from Autodesk.Revit.DB import (
    DetachFromCentralOption,
    ModelPathUtils,
    OpenOptions,
    RelinquishOptions,
    SynchronizeWithCentralOptions,
    TransactWithCentralOptions,
    WorksetConfiguration,
    WorksetConfigurationOption,
    WorksharingUtils,
)

from ram_files import classify, open_paths, first_line, base_name

# Temporary local copies live here, one sub-folder per model, deleted after.
TEMP_ROOT = os.path.join(tempfile.gettempdir(), 'Bainona_RAM')
LOCAL_TRIES = 2       # fresh local copies tried before opening the central itself
RETRY_PAUSE = 2       # seconds between tries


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


def _error_text(ex):
    """First line of the error plus the .NET inner exception, when there is one."""
    text = first_line(ex)
    inner = getattr(ex, 'InnerException', None)
    if inner is None:
        clr_ex = getattr(ex, 'clsException', None)
        inner = getattr(clr_ex, 'InnerException', None) if clr_ex is not None else None
    if inner is not None:
        try:
            text = '{0} ({1})'.format(text, first_line(inner))
        except Exception:
            pass
    return text


def _remove_folder(folder, log):
    if not folder or not os.path.isdir(folder):
        return
    try:
        shutil.rmtree(folder)
    except Exception as ex:
        log('&nbsp;&nbsp;[WARN] Could not delete the temporary copy {0}: {1}'.format(
            folder, first_line(ex)))


def _open_new_local(app, model_path, path, log):
    """Copy the central to a fresh local in TEMP_ROOT and open it.

    Returns (doc, folder). Raises when the copy or the open fails; the
    folder is removed then.
    """
    folder = os.path.join(TEMP_ROOT, uuid.uuid4().hex[:12])
    os.makedirs(folder)
    local = os.path.join(folder, base_name(path))
    try:
        local_path = ModelPathUtils.ConvertUserVisiblePathToModelPath(local)
        WorksharingUtils.CreateNewLocal(model_path, local_path)
        doc = app.OpenDocumentFile(local_path, _open_options())
    except Exception:
        _remove_folder(folder, log)
        raise
    return doc, folder


def _sync_and_close(doc, path, compact, comment, how, log):
    try:
        if not doc.IsWorkshared:
            return 'Skipped', 'Not workshared'
        doc.SynchronizeWithCentral(TransactWithCentralOptions(),
                                   _sync_options(compact, comment))
        return 'Released', 'Synchronized{0}{1}'.format(
            ' + compacted' if compact else '', how)
    except Exception as ex:
        log('```\n{0}\n```'.format(traceback.format_exc()))
        return 'Failed', 'Sync failed: {0}'.format(_error_text(ex))
    finally:
        try:
            doc.Close(False)
        except Exception as ex:
            log('&nbsp;&nbsp;[WARN] Could not close {0}: {1}'.format(
                base_name(path), first_line(ex)))


def relinquish_one(app, path, compact, comment, log):
    """Release, via a temporary local copy (central-direct as fallback).

    Returns (outcome, detail); outcome is 'Released', 'Skipped' or 'Failed'.
    `log(text)` receives markdown (tracebacks, warnings).
    """
    # Re-check now: the session may have changed since the window closed.
    check = classify(path, open_paths(app))
    if not check.ready:
        return 'Skipped', check.status

    try:
        model_path = ModelPathUtils.ConvertUserVisiblePathToModelPath(path)
    except Exception as ex:
        return 'Failed', 'Invalid path: {0}'.format(first_line(ex))

    # 1. A fresh local copy: nothing else can have it open. Tried twice: in a
    # newly started Revit the FIRST open sometimes crashes inside Revit
    # ("catch SelectedPartitionsForEdit", local or central alike) and the
    # next open of the same file works (journals 17.12.2026).
    local_error = None
    doc = folder = None
    for attempt in range(1, LOCAL_TRIES + 1):
        try:
            doc, folder = _open_new_local(app, model_path, path, log)
            break
        except Exception as ex:
            local_error = _error_text(ex)
            log('Local copy of {0}, try {1} of {2} failed:\n```\n{3}\n```'.format(
                base_name(path), attempt, LOCAL_TRIES, traceback.format_exc()))
            time.sleep(RETRY_PAUSE)
    if folder is not None:
        if doc is None:
            _remove_folder(folder, log)
            return 'Failed', 'Revit returned no document for the local copy'
        try:
            how = '' if attempt == 1 else ' (local copy, try {0})'.format(attempt)
            return _sync_and_close(doc, path, compact, comment, how, log)
        finally:
            _remove_folder(folder, log)

    # 2. Fallback: the central itself. OpenDocumentFile hands back the
    # EXISTING document when the file is already open (or loaded as a link).
    # Closing that would throw away the user's work, so never close it.
    before = list(app.Documents)
    try:
        doc = app.OpenDocumentFile(model_path, _open_options())
    except Exception as ex:
        log('```\n{0}\n```'.format(traceback.format_exc()))
        return 'Failed', 'Open failed: {0} (local copy: {1})'.format(
            _error_text(ex), local_error)

    if doc is None:
        return 'Failed', 'Revit returned no document'

    if doc.IsLinked or _was_open(doc, before):
        return 'Skipped', 'Already open in this session: left open, nothing done'

    return _sync_and_close(doc, path, compact, comment, ' (central opened directly)', log)
