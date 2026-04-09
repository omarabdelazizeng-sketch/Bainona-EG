# -*- coding: ascii -*-
# Reload Families Across Projects
# Author: Omar Abdelaziz

__title__  = 'Family Reloader'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.1
Date    = 17.03.2026

_____________________________________________________________________
Description:

'Reload multiple families Across Projects at once.'
_____________________________________________________________________
How-To:

1. Select Required RFA Files.

2. Select Required RVT Files.

_____________________________________________________________________
TODO:
[FEATURE] - Improve The UI
_____________________________________________________________________
Last Updates:
- [24.03.2026] Added Description

_____________________________________________________________________
"""



# =============================================================================
# STEP 1 --
# ???????????????????
# ???????? ???? ? ???
# ?? ??  ?????? ? ??? IMPORTS
# =============================================================================
# If you get an error here, a required Revit API class name is wrong for your
# Revit version.

import os
import traceback

import clr
clr.AddReference('System.Windows.Forms')
from System.Windows.Forms import OpenFileDialog, DialogResult

from Autodesk.Revit.DB import (
    Transaction,
    OpenOptions,
    SaveOptions,
    ModelPathUtils,
    IFamilyLoadOptions,
    FamilySource,
    WorksharingUtils,
    SynchronizeWithCentralOptions,
    TransactWithCentralOptions,
    FilteredElementCollector,
    Family,
)
from Autodesk.Revit.DB import CheckoutStatus
from Autodesk.Revit.UI import (
    TaskDialog,
    TaskDialogCommonButtons,
    TaskDialogResult,
)
from pyrevit import script as pyscript

output = pyscript.get_output()
logger = pyscript.get_logger()
app    = __revit__.Application  # noqa: F821  injected by pyrevit

output.print_md('**[STEP 1] Imports -- OK**')


# =============================================================================
# STEP 2 -- FILE PICKER HELPER
# =============================================================================
# Opens a standard Windows file picker.
# Returns a list of selected paths, or an empty list if cancelled.

def pick_files(title, file_filter):
    dlg             = OpenFileDialog()
    dlg.Title       = title
    dlg.Filter      = file_filter
    dlg.Multiselect = True
    if dlg.ShowDialog() == DialogResult.OK:
        return list(dlg.FileNames)
    return []

output.print_md('**[STEP 2] File picker ready -- OK**')


# =============================================================================
# STEP 3 -- FAMILY LOAD OPTIONS
# =============================================================================
# Tells Revit to always overwrite the existing family without asking.

class OverwriteFamily(IFamilyLoadOptions):

    def OnFamilyFound(self, familyInUse, overwriteParameterValues):
        overwriteParameterValues = True
        return True

    def OnSharedFamilyFound(self, sharedFamily, familyInUse, source, overwriteParameterValues):
        source = FamilySource.Family
        overwriteParameterValues = True
        return True

LOAD_OPTS = OverwriteFamily()

output.print_md('**[STEP 3] Family load options ready -- OK**')


# =============================================================================
# STEP 4 -- DETECT SAVE METHOD (after the doc is already open)
# =============================================================================
# We check AFTER opening because file metadata (BasicFileInfo) is unreliable --
# a copied or moved file still has a CentralPath baked in even if the central
# no longer exists.
#
# Rules:
#   doc.IsWorkshared == False  -->  plain Save
#   doc.IsWorkshared == True
#     doc.IsDetached == True   -->  plain Save  (central link is broken)
#     doc.IsDetached == False  -->  Sync to Central

def get_save_method(doc):
    """
    Returns the string 'sync' or 'save' based on the open document state.
    """
    if not doc.IsWorkshared:
        return 'save'
    # IsDetached is set by Revit at open time -- reliable
    if hasattr(doc, 'IsDetached') and doc.IsDetached:
        return 'save'
    return 'sync'

output.print_md('**[STEP 4] Save method detector ready -- OK**')


# =============================================================================
# STEP 5 -- OWNERSHIP CHECK (workshared docs only)
# =============================================================================
# Before reloading a family that already exists in the project, we check if
# another user has it checked out. If they do we skip it and report who owns it.

def get_family_owner(doc, family_name):
    """
    Returns the owner username if the family is locked by another user.
    Returns None if it is free, or if the family is not yet in the project.
    """
    try:
        collector = FilteredElementCollector(doc).OfClass(Family).ToElements()
        match = None
        for f in collector:
            if f.Name.lower() == family_name.lower():
                match = f
                break

        if match is None:
            return None  # not in project yet -- no lock possible

        status = WorksharingUtils.GetCheckoutStatus(doc, match.Id)
        if status == CheckoutStatus.OwnedByOtherUser:
            info = WorksharingUtils.GetWorksharingTooltipInfo(doc, match.Id)
            return info.Owner if info.Owner else 'another user'
        return None

    except Exception as ex:
        logger.warning('Ownership check failed for {0}: {1}'.format(family_name, ex))
        return None  # if check fails, let the transaction attempt it

output.print_md('**[STEP 5] Ownership checker ready -- OK**')


# =============================================================================
# STEP 6 -- RELOAD FAMILIES INTO AN OPEN DOCUMENT
# =============================================================================
# One transaction per family so a failure on one does not roll back the others.

def reload_families(doc, rfa_paths):
    """
    Attempts to reload each RFA into doc.
    Returns a list of result dicts:
      { 'name': str, 'status': 'ok'|'skip'|'locked'|'error', 'detail': str }
    """
    results = []

    for rfa in rfa_paths:
        name = os.path.splitext(os.path.basename(rfa))[0]
        output.print_md('&nbsp;&nbsp;&nbsp;Loading: {0}'.format(name))

        # -- ownership check (workshared only) --------------------------------
        if doc.IsWorkshared:
            owner = get_family_owner(doc, name)
            if owner:
                msg = 'Locked by "{0}"'.format(owner)
                output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[LOCKED] {0}'.format(msg))
                results.append({'name': name, 'status': 'locked', 'detail': msg})
                continue

        # -- reload in its own transaction ------------------------------------
        t = Transaction(doc, 'Reload {0}'.format(name))
        try:
            t.Start()
            loaded = doc.LoadFamily(rfa, LOAD_OPTS)
            t.Commit()
            if loaded:
                output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[OK] Reloaded')
                results.append({'name': name, 'status': 'ok', 'detail': ''})
            else:
                # LoadFamily returns False when the family exists in the project
                # but is already at the same version (nothing changed on disk).
                # It does NOT mean the family is absent.
                output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[SKIP] Already up-to-date (no changes detected)')
                results.append({'name': name, 'status': 'skip', 'detail': 'already up-to-date'})
        except Exception as ex:
            try:
                t.RollBack()
            except Exception:
                pass
            msg = str(ex).split('\n')[0]
            output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[ERROR] {0}'.format(msg))
            results.append({'name': name, 'status': 'error', 'detail': msg})

    return results

output.print_md('**[STEP 6] Family reloader ready -- OK**')


# =============================================================================
# STEP 7 -- SAVE OR SYNC
# =============================================================================

def do_save(doc):
    """ Plain local save. """
    opts         = SaveOptions()
    opts.Compact = False
    doc.Save(opts)

def do_sync(doc):
    """ Sync local copy back to central. """
    # RelinquishOwnership is NOT called here -- the script does not borrow
    # any elements explicitly, so calling it throws a managed exception.
    # SynchronizeWithCentral handles relinquishing internally.
    output.print_md('&nbsp;&nbsp;&nbsp;[8d-1] Building sync options...')
    transact_opts     = TransactWithCentralOptions()
    sync_opts         = SynchronizeWithCentralOptions()
    sync_opts.Comment = 'Reload families -- ef-pyrevit'
    sync_opts.Compact = False

    output.print_md('&nbsp;&nbsp;&nbsp;[8d-2] Calling SynchronizeWithCentral...')
    doc.SynchronizeWithCentral(transact_opts, sync_opts)
    output.print_md('&nbsp;&nbsp;&nbsp;[8d-3] Sync complete.')

output.print_md('**[STEP 7] Save/Sync functions ready -- OK**')


# =============================================================================
# STEP 8 -- PROCESS ONE PROJECT FILE
# =============================================================================

def process_project(rvt_path, rfa_paths):
    """
    Opens the project, reloads families, saves/syncs, closes.
    Returns (results list, save_method string, error string or None).
    """
    model_path  = ModelPathUtils.ConvertUserVisiblePathToModelPath(rvt_path)
    open_opts   = OpenOptions()
    open_opts.Audit = False

    doc         = None
    save_method = 'unknown'

    # -- 8a: Open ------------------------------------------------------------
    output.print_md('&nbsp;&nbsp;[8a] Opening...')
    try:
        doc = app.OpenDocumentFile(model_path, open_opts)
    except Exception as ex:
        return [], save_method, '[8a] Open failed: ' + str(ex).split('\n')[0]

    # -- 8a-check: Revit returns the in-memory object when the file is already
    # loaded as a Revit Link in another open project. Transactions are illegal
    # on linked documents, so we must detect and skip it immediately.
    if doc.IsLinked:
        output.print_md(
            '&nbsp;&nbsp;[8a] [SKIP] This file is currently loaded as a Revit Link '
            'in another open project. Close the host project first, then re-run.'
        )
        # Do NOT call doc.Close() -- we did not open it; the host project owns it.
        return [], 'linked', '[8a] Skipped: file is a Revit Link in another open document'

    try:
        # -- 8b: Detect save method ------------------------------------------
        output.print_md('&nbsp;&nbsp;[8b] Detecting save method...')
        is_ws  = doc.IsWorkshared
        is_det = doc.IsDetached if hasattr(doc, 'IsDetached') else 'N/A'
        output.print_md('&nbsp;&nbsp;[8b] IsWorkshared={0}  IsDetached={1}'.format(is_ws, is_det))
        save_method = get_save_method(doc)
        output.print_md('&nbsp;&nbsp;[8b] Method: {0}'.format(save_method))

        # -- 8c: Reload families ---------------------------------------------
        output.print_md('&nbsp;&nbsp;[8c] Reloading families...')
        results = reload_families(doc, rfa_paths)

        # -- 8d: Save or Sync ------------------------------------------------
        output.print_md('&nbsp;&nbsp;[8d] Saving ({0})...'.format(save_method))
        try:
            if save_method == 'sync':
                do_sync(doc)
            else:
                do_save(doc)
            output.print_md('&nbsp;&nbsp;[8d] Save OK')
        except Exception as ex:
            return results, save_method, '[8d] Save failed: ' + str(ex).split('\n')[0]

        return results, save_method, None

    finally:
        # -- 8e: Always close ------------------------------------------------
        output.print_md('&nbsp;&nbsp;[8e] Closing...')
        try:
            doc.Close(False)
            output.print_md('&nbsp;&nbsp;[8e] Closed OK')
        except Exception:
            pass

output.print_md('**[STEP 8] Project processor ready -- OK**')


# =============================================================================
# STEP 9 -- MAIN
# =============================================================================

def main():

    # -- Pick families --------------------------------------------------------
    output.print_md('## Reload Families')
    rfa_paths = pick_files(
        'Step 1 of 2 -- Select Family Files (RFA)',
        'Revit Family Files (*.rfa)|*.rfa',
    )
    if not rfa_paths:
        TaskDialog.Show('Reload Families', 'No families selected. Cancelled.')
        return
    output.print_md('**Families selected:** {0}'.format(
        ', '.join(os.path.basename(f) for f in rfa_paths)))

    # -- Pick projects --------------------------------------------------------
    rvt_paths = pick_files(
        'Step 2 of 2 -- Select Project Files (RVT)',
        'Revit Project Files (*.rvt)|*.rvt',
    )
    if not rvt_paths:
        TaskDialog.Show('Reload Families', 'No projects selected. Cancelled.')
        return
    output.print_md('**Projects selected:** {0}'.format(
        ', '.join(os.path.basename(f) for f in rvt_paths)))

    # -- Confirm --------------------------------------------------------------
    fam_word = 'family'  if len(rfa_paths) == 1 else 'families'
    prj_word = 'project' if len(rvt_paths) == 1 else 'projects'
    dlg = TaskDialog('Confirm')
    dlg.MainContent = (
        'Reload {0} {1} into {2} {3}.\n\n'
        'Projects will be opened, updated, saved and closed.\n\n'
        'Continue?'
    ).format(len(rfa_paths), fam_word, len(rvt_paths), prj_word)
    dlg.CommonButtons = TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No
    if dlg.Show() != TaskDialogResult.Yes:
        return

    # -- Process each project -------------------------------------------------
    total = {'ok': 0, 'skip': 0, 'locked': 0, 'error': 0, 'linked': 0}

    for idx, rvt in enumerate(rvt_paths, 1):
        prj_name = os.path.basename(rvt)
        output.print_md('---')
        output.print_md('### [{0}/{1}] {2}'.format(idx, len(rvt_paths), prj_name))

        results, save_method, prj_error = process_project(rvt, rfa_paths)

        if prj_error:
            if save_method == 'linked':
                output.print_md('**[SKIP]** {0}'.format(prj_error))
                total['linked'] += 1
            else:
                output.print_md('**[ERROR]** {0}'.format(prj_error))
                total['error'] += 1
            continue

        sync_note = ' (synced to central)' if save_method == 'sync' else ' (saved locally)'
        output.print_md('**Done{0}**'.format(sync_note))

        for r in results:
            total[r['status']] = total.get(r['status'], 0) + 1

    # -- Summary --------------------------------------------------------------
    output.print_md('---')
    output.print_md(
        '## Summary\n'
        '| Status | Count |\n'
        '|---|---|\n'
        '| [OK] Reloaded       | {0} |\n'
        '| [SKIP] Skipped      | {1} |\n'
        '| [LOCKED] Locked     | {2} |\n'
        '| [SKIP] Linked files | {3} |\n'
        '| [ERROR] Errors      | {4} |\n'
        '| Projects total      | {5} |'.format(
            total['ok'],
            total['skip'],
            total['locked'],
            total['linked'],
            total['error'],
            len(rvt_paths),
        )
    )

    TaskDialog.Show(
        'Reload Families -- Done',
        'Projects : {0}\n'
        '[OK]     Reloaded     : {1}\n'
        '[SKIP]   Skipped      : {2}\n'
        '[LOCKED] Locked       : {3}\n'
        '[SKIP]   Linked files : {4}\n'
        '[ERROR]  Errors       : {5}\n\n'
        'Check the pyRevit output panel for details.'.format(
            len(rvt_paths),
            total['ok'],
            total['skip'],
            total['locked'],
            total['linked'],
            total['error'],
        )
    )


if __name__ == '__main__':
    main()