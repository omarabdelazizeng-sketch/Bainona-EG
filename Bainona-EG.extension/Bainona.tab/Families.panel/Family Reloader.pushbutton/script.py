# -*- coding: utf-8 -*-
# Family Reloader
# Author: Omar Abdelaziz

__title__  = 'Family\nReloader'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.1.0
Date    = 14.10.2026

_____________________________________________________________________
Description:

Reload one or more RFA family files into multiple Revit projects at
once. Works with both file-based (closed) and already-open projects.

For each file-based project the tool will:
  - Check the file is not read-only before opening.
  - Open the RVT, detect whether to save locally or sync to central.
  - Reload every selected family in its own transaction.
  - Save / sync and close the project automatically.

For each already-open project the tool will:
  - Reload families in place (no open/close overhead).
  - Save / sync the document (it stays open after processing).

In both cases a per-family status distinguishes:
  [OK]    -- family existed and was updated.
  [ADDED] -- family was not in the project; it has been added.
  [SKIP]  -- family existed but had no changes.
  [LOCKED]-- family is checked out by another user (workshared only).

_____________________________________________________________________
How-To:

1. Click the button.
2. Select one or more RFA family files.
3. Add project files (.rvt) and/or click "Add Open" to include
   projects currently open in Revit.
4. Click "Reload Families".
5. Check the output panel for the detailed report and summary table.

_____________________________________________________________________
TODO:
[FEATURE] Dry-run mode -- report what would change without saving

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- FIX. Read the LoadFamily result flag so declined
                               loads are reported as skipped.
- [14.11.2026] pending test -- AUDIT. Field Atlas Blue theme on the window; unused import removed.
- [06.07.2026] 1.0.1.0 -- FIX (was v1.3). Audit pass: the OverwriteFamily out-parameters are now
                          assigned through .Value so an overwrite actually takes effect on families
                          already in use. Dead imports and log scaffolding dropped, docs refreshed.
- [17.03.2026] 1.0.0.0 -- Initial release (was v1.0 to v1.2). Reloads RFA families into many
                          projects, file-based or already open. The same-day build-up (old v1.1 and
                          v1.2) added workshare detection and the ownership check, extracted the
                          shared helpers to lib/oa_utils.py, added _dlg_confirm and fixed the step
                          numbering.

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

from bainona.transactions import commit, safe_rollback
import os

from Autodesk.Revit.DB import (
    Transaction,
    OpenOptions,
    ModelPathUtils,
    IFamilyLoadOptions,
    FamilySource,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript
from oa_utils import (
    get_save_method,
    do_save,
    do_sync,
    get_family_owner,
    is_family_in_doc,
    progress_bar,
)
from fr_window import OA_FamilyReloaderWindow

output = pyscript.get_output()
app    = __revit__.Application  # noqa: F821


# =============================================================================
# FAMILY LOAD OPTIONS
# =============================================================================
# Tells Revit to always overwrite the existing family without prompting.
# NOTE: familyInUse/overwriteParameterValues/source are .NET `out` params --
# IronPython represents them as Reference objects, so they must be set via
# `.Value`, not by reassigning the local name (see Builder Work Manager's
# _OverwriteLoadOptions for the same pattern).

class OverwriteFamily(IFamilyLoadOptions):

    def OnFamilyFound(self, familyInUse, overwriteParameterValues):
        overwriteParameterValues.Value = True
        return True

    def OnSharedFamilyFound(self, sharedFamily, familyInUse, source, overwriteParameterValues):
        source.Value = FamilySource.Family
        overwriteParameterValues.Value = True
        return True

LOAD_OPTS = OverwriteFamily()


# =============================================================================
# STEP 3 -- RELOAD FAMILIES INTO AN OPEN DOCUMENT
# =============================================================================
# One transaction per family so a failure on one does not roll back the others.

def reload_families(doc, rfa_paths):
    """
    Attempts to reload each RFA into doc.
    Returns a list of result dicts:
      { 'name': str, 'status': 'ok'|'added'|'skip'|'locked'|'error', 'detail': str }
    """
    results = []

    for rfa in rfa_paths:
        name = os.path.splitext(os.path.basename(rfa))[0]
        output.print_md('&nbsp;&nbsp;&nbsp;Loading: {0}'.format(name))

        # -- ownership check (workshared only) --------------------------------
        if doc.IsWorkshared:
            owner = get_family_owner(doc, name, output)
            if owner:
                msg = 'Locked by "{0}"'.format(owner)
                output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[LOCKED] {0}'.format(msg))
                results.append({'name': name, 'status': 'locked', 'detail': msg})
                continue

        # -- snapshot: is the family already in the project? ------------------
        already_in_doc = is_family_in_doc(doc, name)

        # -- reload in its own transaction ------------------------------------
        t = Transaction(doc, 'Reload {0}'.format(name))
        try:
            t.Start()
            loaded = doc.LoadFamily(rfa, LOAD_OPTS)
            if isinstance(loaded, tuple):
                loaded = loaded[0]
            commit(t)
            if loaded:
                if already_in_doc:
                    output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[OK] Reloaded (updated)')
                    results.append({'name': name, 'status': 'ok', 'detail': ''})
                else:
                    output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[ADDED] Added to project (was not previously loaded)')
                    results.append({'name': name, 'status': 'added', 'detail': ''})
            else:
                output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[SKIP] Already up-to-date (no changes detected)')
                results.append({'name': name, 'status': 'skip', 'detail': 'already up-to-date'})
        except Exception as ex:
            safe_rollback(t)
            msg = str(ex).split('\n')[0]
            output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[ERROR] {0}'.format(msg))
            results.append({'name': name, 'status': 'error', 'detail': msg})

    return results


# =============================================================================
# STEP 4 -- PROCESS ONE PROJECT FILE
# =============================================================================

def process_project(rvt_path, rfa_paths):
    """
    Opens the project, reloads families, saves/syncs, then closes.
    Returns (results list, save_method string, error string or None).
    """
    model_path        = ModelPathUtils.ConvertUserVisiblePathToModelPath(rvt_path)
    open_opts         = OpenOptions()
    open_opts.Audit   = False
    doc               = None
    save_method       = 'unknown'

    # [pre] Read-only check -- bail early so we never open a file we can't save
    if not os.access(rvt_path, os.W_OK):
        return [], 'read-only', '[pre] File is read-only -- cannot save after reload.'

    # [4a] Open ----------------------------------------------------------------
    output.print_md('&nbsp;&nbsp;[4a] Opening...')
    try:
        doc = app.OpenDocumentFile(model_path, open_opts)
    except Exception as ex:
        return [], save_method, '[4a] Open failed: ' + str(ex).split('\n')[0]

    # [4a-check] Revit returns the in-memory object when the file is already
    # loaded as a Revit Link. Transactions are illegal on linked docs -- skip.
    if doc.IsLinked:
        output.print_md(
            '&nbsp;&nbsp;[4a] [SKIP] File is loaded as a Revit Link in another '
            'open project. Close the host project first, then re-run.'
        )
        # Do NOT call doc.Close() -- the host project owns this object.
        return [], 'linked', '[4a] Skipped: file is a Revit Link in another open document'

    try:
        # [4b] Detect save method ---------------------------------------------
        output.print_md('&nbsp;&nbsp;[4b] Detecting save method...')
        is_ws  = doc.IsWorkshared
        is_det = doc.IsDetached if hasattr(doc, 'IsDetached') else 'N/A'
        output.print_md('&nbsp;&nbsp;[4b] IsWorkshared={0}  IsDetached={1}'.format(is_ws, is_det))
        save_method = get_save_method(doc)
        output.print_md('&nbsp;&nbsp;[4b] Method: {0}'.format(save_method))

        # [4c] Reload families ------------------------------------------------
        output.print_md('&nbsp;&nbsp;[4c] Reloading families...')
        results = reload_families(doc, rfa_paths)

        # [4d] Save or Sync ---------------------------------------------------
        output.print_md('&nbsp;&nbsp;[4d] Saving ({0})...'.format(save_method))
        try:
            if save_method == 'sync':
                do_sync(doc, output)
            else:
                do_save(doc)
            output.print_md('&nbsp;&nbsp;[4d] Save OK')
        except Exception as ex:
            return results, save_method, '[4d] Save failed: ' + str(ex).split('\n')[0]

        return results, save_method, None

    finally:
        # [4e] Always close ---------------------------------------------------
        output.print_md('&nbsp;&nbsp;[4e] Closing...')
        try:
            doc.Close(False)
            output.print_md('&nbsp;&nbsp;[4e] Closed OK')
        except Exception:
            pass


# =============================================================================
# STEP 4b -- PROCESS AN ALREADY-OPEN DOCUMENT
# =============================================================================
# Skips the open/close lifecycle -- the caller must NOT close the document.

def process_open_doc(doc, rfa_paths):
    """
    Reloads families into an already-open document, then saves/syncs in place.
    The document is left open after processing.
    Returns (results list, save_method string, error string or None).
    """
    save_method = get_save_method(doc)
    output.print_md('&nbsp;&nbsp;[open-a] Save method: {0}'.format(save_method))

    output.print_md('&nbsp;&nbsp;[open-b] Reloading families...')
    results = reload_families(doc, rfa_paths)

    output.print_md('&nbsp;&nbsp;[open-c] Saving ({0})...'.format(save_method))
    try:
        if save_method == 'sync':
            do_sync(doc, output)
        else:
            do_save(doc)
        output.print_md('&nbsp;&nbsp;[open-c] Save OK')
    except Exception as ex:
        return results, save_method, '[open-c] Save failed: ' + str(ex).split('\n')[0]

    return results, save_method, None


# =============================================================================
# STEP 5 -- MAIN
# =============================================================================

def main():

    output.print_md('## Reload Families')

    # Collect currently-open project documents to offer in the UI
    open_revit_docs = []
    try:
        for d in app.Documents:
            if not d.IsFamilyDocument and not d.IsLinked:
                open_revit_docs.append(d)
    except Exception as ex:
        output.print_md('[WARN] Could not enumerate open documents: {0}'.format(str(ex)))

    output.print_md('**Launching UI Dashboard...**')
    ui_window = OA_FamilyReloaderWindow(open_revit_docs=open_revit_docs)
    ui_window.ShowDialog()

    if not ui_window.result_params:
        output.print_md('**[SKIP] User cancelled the operation.**')
        return

    rfa_paths = ui_window.result_params['rfa_paths']
    rvt_paths = ui_window.result_params['rvt_paths']
    open_docs = ui_window.result_params.get('open_docs', [])

    output.print_md('**Families selected:** {0}'.format(
        ', '.join(os.path.basename(f) for f in rfa_paths)))
    if rvt_paths:
        output.print_md('**Projects (file):** {0}'.format(
            ', '.join(os.path.basename(f) for f in rvt_paths)))
    if open_docs:
        output.print_md('**Projects (open):** {0}'.format(
            ', '.join(os.path.basename(d.PathName) if d.PathName else d.Title for d in open_docs)))

    total         = {'ok': 0, 'added': 0, 'skip': 0, 'locked': 0, 'error': 0, 'linked': 0, 'read_only': 0}
    project_count  = 0
    total_projects = len(open_docs) + len(rvt_paths)

    with progress_bar('Reloading families') as pb:
        pb.update_progress(0, total_projects)
        # [5-A] Process already-open documents --------------------------------
        for doc in open_docs:
            if pb.cancelled:
                break
            prj_name = os.path.basename(doc.PathName) if doc.PathName else doc.Title
            project_count += 1
            pb.title = 'Reloading: {0}  ({{value}} of {{max_value}})'.format(prj_name)
            pb.update_progress(project_count, total_projects)
            output.print_md('---')
            output.print_md('### [Open] {0}'.format(prj_name))

            results, save_method, prj_error = process_open_doc(doc, rfa_paths)

            if prj_error:
                output.print_md('**[ERROR]** {0}'.format(prj_error))
                total['error'] += 1
                continue

            sync_note = ' (synced to central)' if save_method == 'sync' else ' (saved locally)'
            output.print_md('**Done{0}**'.format(sync_note))
            for r in results:
                total[r['status']] = total.get(r['status'], 0) + 1

        # [5-B] Process file-based projects -----------------------------------
        for idx, rvt in enumerate(rvt_paths, 1):
            if pb.cancelled:
                break
            prj_name = os.path.basename(rvt)
            project_count += 1
            pb.title = 'Reloading: {0}  ({{value}} of {{max_value}})'.format(prj_name)
            pb.update_progress(project_count, total_projects)
            output.print_md('---')
            output.print_md('### [{0}/{1}] {2}'.format(idx, len(rvt_paths), prj_name))

            results, save_method, prj_error = process_project(rvt, rfa_paths)

            if prj_error:
                if save_method == 'linked':
                    output.print_md('**[SKIP]** {0}'.format(prj_error))
                    total['linked'] += 1
                elif save_method == 'read-only':
                    output.print_md('**[SKIP]** {0}'.format(prj_error))
                    total['read_only'] += 1
                else:
                    output.print_md('**[ERROR]** {0}'.format(prj_error))
                    total['error'] += 1
                continue

            sync_note = ' (synced to central)' if save_method == 'sync' else ' (saved locally)'
            output.print_md('**Done{0}**'.format(sync_note))
            for r in results:
                total[r['status']] = total.get(r['status'], 0) + 1

    # [5-C] Summary -----------------------------------------------------------
    output.print_md('---')
    output.print_md(
        '## Summary\n'
        '| Status | Count |\n'
        '|---|---|\n'
        '| [OK] Reloaded (updated)   | {0} |\n'
        '| [ADDED] Added (new)       | {1} |\n'
        '| [SKIP] Already up-to-date | {2} |\n'
        '| [LOCKED] Locked           | {3} |\n'
        '| [SKIP] Linked files       | {4} |\n'
        '| [SKIP] Read-only files    | {5} |\n'
        '| [ERROR] Errors            | {6} |\n'
        '| Projects total            | {7} |'.format(
            total['ok'],
            total['added'],
            total['skip'],
            total['locked'],
            total['linked'],
            total['read_only'],
            total['error'],
            project_count,
        )
    )

    TaskDialog.Show(
        'Reload Families -- Done',
        'Projects      : {0}\n'
        '[OK]    Reloaded  : {1}\n'
        '[ADDED] Added     : {2}\n'
        '[SKIP]  Skipped   : {3}\n'
        '[LOCKED] Locked   : {4}\n'
        '[SKIP]  Linked    : {5}\n'
        '[SKIP]  Read-only : {6}\n'
        '[ERROR] Errors    : {7}\n\n'
        'Check the pyRevit output panel for details.'.format(
            project_count,
            total['ok'],
            total['added'],
            total['skip'],
            total['locked'],
            total['linked'],
            total['read_only'],
            total['error'],
        )
    )


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
