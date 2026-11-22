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
Also includes a Family Library to export active project loadable families
to disk and browse/load library families into the project.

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
How-To (Batch Reload):

1. Click the button.
2. Select one or more RFA family files.
3. Add project files (.rvt) and/or click "Add Open" to include projects
   currently open in Revit.
4. Click "Reload Families" and let the tool reload, save/sync, and
   close each file-based project (open projects stay open).
5. Review the summary in the pyRevit output panel.

How-To (Export to library):

1. Click "Library..." in the window (opens Family Library).
2. Pick target folder, subfolder option, and existing-file policy (Skip/Overwrite/Suffix).
3. Tick families or categories, then click "Export Families".

How-To (Load from library):

1. In Family Library, switch to "Load from Library" and pick a library folder.
2. Filter by category or search, tick families, and click "Load Selected".

How-To (Family Health):

1. In Family Library, switch to "Health" tab to inspect all families in the project.
2. Filter by category, search, toggle "Problems only", or click summary metrics.
3. Click "Export to Excel..." for a full audit report, or tick families and click "Select Instances".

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

- [22.11.2026] pending test -- FEATURE. Export active project loadable families to a folder library, browse/load families from library, and read-only Family Health report with Excel export and instance selection.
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

from bainona.transactions import commit, safe_rollback, CommitFailed
import os

from Autodesk.Revit.DB import (
    Transaction,
    TransactionStatus,
    OpenOptions,
    ModelPathUtils,
    IFamilyLoadOptions,
    FamilySource,
    SaveAsOptions,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import forms
from pyrevit import script as pyscript
from oa_utils import (
    get_save_method,
    do_save,
    do_sync,
    get_family_owner,
    is_family_in_doc,
    progress_bar,
)
from bainona.ids import make_id
from bainona.family_library_logic import (
    build_export_target_path,
    resolve_existing_file_policy,
)
from fr_window import OA_FamilyReloaderWindow
from fl_window import OA_FamilyLibraryWindow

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
# STEP 4c -- FAMILY LIBRARY: EXPORT TO FOLDER LIBRARY
# =============================================================================

def execute_export(doc, params):
    """
    Export ticked loadable families from doc to the chosen target library folder.
    NO transaction open:
      fam_doc = doc.EditFamily(family)
      fam_doc.SaveAs(path, SaveAsOptions() with OverwriteExistingFile only when policy is Overwrite)
      always fam_doc.Close(False) in a finally
    One family's failure is reported and the run continues.
    Progress in pyRevit output (output.update_progress).
    Report table: family, category, result (Saved / Skipped existing / Failed + reason), path.
    """
    target_folder  = params['target_folder']
    use_subfolders = params['use_subfolders']
    policy         = params['policy']
    family_ids     = params['family_ids']

    output.print_md('---')
    output.print_md('## Export Families to Library')
    output.print_md('**Target folder:** `{0}` | **Policy:** `{1}` | **Subfolders:** `{2}`'.format(
        target_folder, policy, use_subfolders))

    results = []
    total = len(family_ids)

    for idx, fid in enumerate(family_ids, 1):
        try:
            output.update_progress(idx, total)
        except Exception:
            pass

        try:
            fam_el = doc.GetElement(make_id(fid))
        except Exception:
            fam_el = None

        if not fam_el:
            results.append({
                'name': 'Unknown ({0})'.format(fid),
                'category': 'Unknown',
                'result': 'Failed: family element not found',
                'path': ''
            })
            continue

        fam_name = fam_el.Name
        cat_name = fam_el.FamilyCategory.Name if fam_el.FamilyCategory else u'(root)'

        # Plan target path and evaluate conflict policy
        target_path = build_export_target_path(target_folder, cat_name, fam_name, use_subfolders=use_subfolders)
        eff_path, eff_action = resolve_existing_file_policy(target_path, policy=policy)

        if eff_action == 'skip':
            output.print_md('&nbsp;&nbsp;[SKIP] {0} ({1}) -- already exists on disk'.format(fam_name, cat_name))
            results.append({
                'name': fam_name,
                'category': cat_name,
                'result': 'Skipped existing',
                'path': eff_path
            })
            continue

        fam_doc = None
        try:
            fam_doc = doc.EditFamily(fam_el)
            save_opts = SaveAsOptions()
            save_opts.OverwriteExistingFile = (eff_action == 'overwrite')

            pdir = os.path.dirname(eff_path)
            if pdir and not os.path.exists(pdir):
                try:
                    os.makedirs(pdir)
                except Exception:
                    pass

            fam_doc.SaveAs(eff_path, save_opts)
            output.print_md('&nbsp;&nbsp;[OK] Saved {0} &rarr; `{1}`'.format(fam_name, eff_path))
            results.append({
                'name': fam_name,
                'category': cat_name,
                'result': 'Saved',
                'path': eff_path
            })
        except Exception as ex:
            err_msg = str(ex).split('\n')[0]
            output.print_md('&nbsp;&nbsp;[ERROR] Failed {0}: {1}'.format(fam_name, err_msg))
            results.append({
                'name': fam_name,
                'category': cat_name,
                'result': 'Failed: {0}'.format(err_msg),
                'path': eff_path
            })
        finally:
            if fam_doc:
                try:
                    fam_doc.Close(False)
                except Exception:
                    pass

    # Print summary table
    output.print_md('---')
    output.print_md(
        '### Export Summary\n\n'
        '| Family | Category | Result | Path |\n'
        '|---|---|---|---|\n' +
        '\n'.join('| {0} | {1} | {2} | `{3}` |'.format(
            r['name'], r['category'], r['result'], r['path']
        ) for r in results)
    )

    return results


# =============================================================================
# STEP 4d -- FAMILY LIBRARY: LOAD FROM FOLDER LIBRARY
# =============================================================================

def execute_load_from_library(doc, params):
    """
    Load chosen families from disk into doc.
    One transaction per family: "Family Reloader: load from library"
    Reuses LOAD_OPTS (OverwriteFamily) so loaded families that already exist
    follow the same overwrite-parameter-values choice the reload workflow uses.
    Uses bainona.transactions commit / safe_rollback; a Pending commit stops the run.
    Report: loaded / updated / unchanged / failed.
    """
    rfa_paths = params['rfa_paths']

    output.print_md('---')
    output.print_md('## Load Families from Library')

    results = []
    total = len(rfa_paths)

    for idx, rfa in enumerate(rfa_paths, 1):
        try:
            output.update_progress(idx, total)
        except Exception:
            pass

        fam_name = os.path.splitext(os.path.basename(rfa))[0]
        output.print_md('&nbsp;&nbsp;&nbsp;Loading: {0}'.format(fam_name))

        if doc.IsWorkshared:
            owner = get_family_owner(doc, fam_name, output)
            if owner:
                msg = 'Locked by "{0}"'.format(owner)
                output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[LOCKED] {0}'.format(msg))
                results.append({'name': fam_name, 'status': 'failed', 'detail': msg, 'path': rfa})
                continue

        already_in_doc = is_family_in_doc(doc, fam_name)

        t = Transaction(doc, 'Family Reloader: load from library')
        try:
            t.Start()
            loaded = doc.LoadFamily(rfa, LOAD_OPTS)
            if isinstance(loaded, tuple):
                loaded = loaded[0]
            commit(t)

            if loaded:
                if already_in_doc:
                    output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[OK] Updated (was already in project)')
                    results.append({'name': fam_name, 'status': 'updated', 'detail': 'updated existing', 'path': rfa})
                else:
                    output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[LOADED] Loaded fresh into project')
                    results.append({'name': fam_name, 'status': 'loaded', 'detail': 'loaded new', 'path': rfa})
            else:
                output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[UNCHANGED] Already up-to-date (no changes detected)')
                results.append({'name': fam_name, 'status': 'unchanged', 'detail': 'already up-to-date', 'path': rfa})

        except CommitFailed as cf:
            msg = str(cf).split('\n')[0]
            if cf.status == TransactionStatus.Pending:
                # Pending: Revit still owns the outcome; no rollback, no further API calls.
                results.append({'name': fam_name, 'status': 'failed', 'detail': 'Pending (unresolved)', 'path': rfa})
                output.print_md('**[HALTED]** Transaction status is Pending. Halting library load.')
                break
            safe_rollback(t)
            output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[ERROR] Commit failed: {0}'.format(msg))
            results.append({'name': fam_name, 'status': 'failed', 'detail': msg, 'path': rfa})
        except Exception as ex:
            safe_rollback(t)
            msg = str(ex).split('\n')[0]
            output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;[ERROR] {0}'.format(msg))
            results.append({'name': fam_name, 'status': 'failed', 'detail': msg, 'path': rfa})

    # Summary table
    output.print_md('---')
    output.print_md(
        '### Load Summary\n\n'
        '| Family | Status | Detail | Path |\n'
        '|---|---|---|---|\n' +
        '\n'.join('| {0} | {1} | {2} | `{3}` |'.format(
            r['name'], r['status'].upper(), r['detail'], r['path']
        ) for r in results)
    )

    return results


# =============================================================================
# STEP 4e -- EXECUTE BATCH RELOAD WORKFLOW
# =============================================================================

def run_reload_workflow(params):
    """Execute the multi-project reload workflow."""
    rfa_paths = params['rfa_paths']
    rvt_paths = params['rvt_paths']
    open_docs = params.get('open_docs', [])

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


# =============================================================================
# STEP 5 -- MAIN WITH MODAL REOPEN LOOP
# =============================================================================

def main():
    output.print_md('## Family Reloader')

    # Collect currently-open project documents to offer in the UI
    open_revit_docs = []
    try:
        for d in app.Documents:
            if not d.IsFamilyDocument and not d.IsLinked:
                open_revit_docs.append(d)
    except Exception as ex:
        output.print_md('[WARN] Could not enumerate open documents: {0}'.format(str(ex)))

    active_doc = None
    try:
        if hasattr(__revit__, 'ActiveUIDocument') and __revit__.ActiveUIDocument:
            active_doc = __revit__.ActiveUIDocument.Document
    except Exception:
        pass

    current_mode = 'reloader'
    lib_status   = None
    lib_tab      = 0

    while current_mode:
        if current_mode == 'reloader':
            output.print_md('**Launching UI Dashboard...**')
            ui_window = OA_FamilyReloaderWindow(open_revit_docs=open_revit_docs)
            ui_window.ShowDialog()

            if ui_window.result_action == 'open_library':
                current_mode = 'library'
                continue

            if not ui_window.result_params:
                output.print_md('**[SKIP] User cancelled the operation.**')
                break

            run_reload_workflow(ui_window.result_params)
            break

        elif current_mode == 'library':
            if not active_doc:
                forms.alert('No active project document found. Open a project to use the Family Library.', title=__title__)
                break

            lib_win = OA_FamilyLibraryWindow(doc=active_doc, status_message=lib_status, initial_tab=lib_tab)
            lib_win.ShowDialog()

            if not lib_win.result_action:
                break

            if lib_win.result_action == 'back_to_reloader':
                current_mode = 'reloader'
                continue

            if lib_win.result_action == 'export':
                lib_tab = 0
                results = execute_export(active_doc, lib_win.result_params)
                saved   = sum(1 for r in results if r['result'] == 'Saved')
                skipped = sum(1 for r in results if r['result'] == 'Skipped existing')
                failed  = sum(1 for r in results if r['result'].startswith('Failed'))
                lib_status = "Export finished: {0} saved, {1} skipped, {2} failed.".format(saved, skipped, failed)
                continue

            if lib_win.result_action == 'load':
                lib_tab = 1
                results   = execute_load_from_library(active_doc, lib_win.result_params)
                loaded    = sum(1 for r in results if r['status'] == 'loaded')
                updated   = sum(1 for r in results if r['status'] == 'updated')
                unchanged = sum(1 for r in results if r['status'] == 'unchanged')
                failed    = sum(1 for r in results if r['status'] == 'failed')
                lib_status = "Load finished: {0} loaded, {1} updated, {2} unchanged, {3} failed.".format(
                    loaded, updated, unchanged, failed)
                continue

            if lib_win.result_action == 'select_instances':
                lib_tab = 2
                family_ids = lib_win.result_params.get('family_ids', [])
                try:
                    from bainona.family_health_collector import collect_instance_ids_for_families
                    from System.Collections.Generic import List
                    from Autodesk.Revit.DB import ElementId

                    inst_ids = collect_instance_ids_for_families(active_doc, family_ids)
                    uidoc = None
                    try:
                        if hasattr(__revit__, 'ActiveUIDocument') and __revit__.ActiveUIDocument:
                            uidoc = __revit__.ActiveUIDocument
                    except Exception:
                        pass

                    if uidoc:
                        elem_id_list = List[ElementId](inst_ids)
                        uidoc.Selection.SetElementIds(elem_id_list)
                    lib_status = "Selected {0} instance(s) from {1} family/families in the project.".format(
                        len(inst_ids), len(family_ids)
                    )
                except Exception as ex:
                    lib_status = "Select instances error: {0}".format(str(ex))
                continue


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
