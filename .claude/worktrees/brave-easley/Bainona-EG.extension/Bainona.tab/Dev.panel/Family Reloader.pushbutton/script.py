# -*- coding: ascii -*-
# Reload Families Across Projects
# Author: Omar Abdelaziz

__title__  = 'Family\nReloader'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.2
Date    = 17.03.2026

_____________________________________________________________________
Description:

Reload multiple families across multiple Revit projects at once.
Opens each project, reloads the selected families, saves or syncs
to central, then closes the file.

_____________________________________________________________________
How-To:

1. Click the button.
2. Select one or more RFA family files.
3. Select one or more RVT project files.
4. Review the confirmation and click Yes.
5. Done -- check the output panel for the full report.

_____________________________________________________________________
TODO:
[FEATURE] - Improve the UI (progress bar per project)
[FEATURE] - Dry-run mode (report without saving)

_____________________________________________________________________
Last Updates:
- [17.03.2026] v1.2 -- Extracted shared helpers to lib/oa_utils.py,
                       added _dlg_confirm, fixed step numbering
- [17.03.2026] v1.1 -- Added workshare detection and ownership check
- [17.03.2026] v1.0 -- Initial release

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import os
import traceback

from Autodesk.Revit.DB import (
    Transaction,
    OpenOptions,
    ModelPathUtils,
    IFamilyLoadOptions,
    FamilySource,
)
from Autodesk.Revit.UI import (
    TaskDialog,
    TaskDialogCommonButtons,
    TaskDialogResult,
)
from pyrevit import script as pyscript
from oa_utils import (
    pick_files,
    get_save_method,
    do_save,
    do_sync,
    get_family_owner,
)

output = pyscript.get_output()
logger = pyscript.get_logger()
app    = __revit__.Application  # noqa: F821

output.print_md('**[STEP 1] Imports -- OK**')


# =============================================================================
# STEP 2 -- FAMILY LOAD OPTIONS
# =============================================================================
# Tells Revit to always overwrite the existing family without prompting.

class OverwriteFamily(IFamilyLoadOptions):

    def OnFamilyFound(self, familyInUse, overwriteParameterValues):
        overwriteParameterValues = True
        return True

    def OnSharedFamilyFound(self, sharedFamily, familyInUse, source, overwriteParameterValues):
        source = FamilySource.Family
        overwriteParameterValues = True
        return True

LOAD_OPTS = OverwriteFamily()

output.print_md('**[STEP 2] Family load options ready -- OK**')


# =============================================================================
# STEP 3 -- DIALOG HELPER
# =============================================================================

def _dlg_confirm(rfa_count, rvt_count):
    """Shows the pre-flight confirmation dialog. Returns True if Yes."""
    fam_word = 'family'  if rfa_count == 1 else 'families'
    prj_word = 'project' if rvt_count == 1 else 'projects'
    try:
        dlg = TaskDialog('Confirm')
        dlg.MainInstruction = 'Review before applying changes'
        dlg.MainContent = (
            'Reload {0} {1} into {2} {3}.\n\n'
            'Each project will be opened, updated, saved and closed.\n\n'
            'Continue?'
        ).format(rfa_count, fam_word, rvt_count, prj_word)
        dlg.CommonButtons = TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No
        if dlg.Show() != TaskDialogResult.Yes:
            output.print_md('**[SKIP] User chose not to proceed.**')
            return False
        return True
    except Exception as ex:
        output.print_md('**[ERROR] Confirmation dialog failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return False

output.print_md('**[STEP 3] Dialog helper ready -- OK**')


# =============================================================================
# STEP 4 -- RELOAD FAMILIES INTO AN OPEN DOCUMENT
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
            owner = get_family_owner(doc, name, output)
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
                # LoadFamily returns False when the family is already up to date.
                # It does NOT mean the family is absent from the project.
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

output.print_md('**[STEP 4] Family reloader ready -- OK**')


# =============================================================================
# STEP 5 -- PROCESS ONE PROJECT FILE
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

    # [5a] Open ----------------------------------------------------------------
    output.print_md('&nbsp;&nbsp;[5a] Opening...')
    try:
        doc = app.OpenDocumentFile(model_path, open_opts)
    except Exception as ex:
        return [], save_method, '[5a] Open failed: ' + str(ex).split('\n')[0]

    # [5a-check] Revit returns the in-memory object when the file is already
    # loaded as a Revit Link. Transactions are illegal on linked docs -- skip.
    if doc.IsLinked:
        output.print_md(
            '&nbsp;&nbsp;[5a] [SKIP] File is loaded as a Revit Link in another '
            'open project. Close the host project first, then re-run.'
        )
        # Do NOT call doc.Close() -- the host project owns this object.
        return [], 'linked', '[5a] Skipped: file is a Revit Link in another open document'

    try:
        # [5b] Detect save method ---------------------------------------------
        output.print_md('&nbsp;&nbsp;[5b] Detecting save method...')
        is_ws  = doc.IsWorkshared
        is_det = doc.IsDetached if hasattr(doc, 'IsDetached') else 'N/A'
        output.print_md('&nbsp;&nbsp;[5b] IsWorkshared={0}  IsDetached={1}'.format(is_ws, is_det))
        save_method = get_save_method(doc)
        output.print_md('&nbsp;&nbsp;[5b] Method: {0}'.format(save_method))

        # [5c] Reload families ------------------------------------------------
        output.print_md('&nbsp;&nbsp;[5c] Reloading families...')
        results = reload_families(doc, rfa_paths)

        # [5d] Save or Sync ---------------------------------------------------
        output.print_md('&nbsp;&nbsp;[5d] Saving ({0})...'.format(save_method))
        try:
            if save_method == 'sync':
                do_sync(doc, output)
            else:
                do_save(doc)
            output.print_md('&nbsp;&nbsp;[5d] Save OK')
        except Exception as ex:
            return results, save_method, '[5d] Save failed: ' + str(ex).split('\n')[0]

        return results, save_method, None

    finally:
        # [5e] Always close ---------------------------------------------------
        output.print_md('&nbsp;&nbsp;[5e] Closing...')
        try:
            doc.Close(False)
            output.print_md('&nbsp;&nbsp;[5e] Closed OK')
        except Exception:
            pass

output.print_md('**[STEP 5] Project processor ready -- OK**')


# =============================================================================
# STEP 6 -- MAIN
# =============================================================================

def main():

    output.print_md('## Reload Families')

    # [6-A] Pick families -----------------------------------------------------
    output.print_md('**[6-A] Select family files...**')
    rfa_paths = pick_files(
        'Step 1 of 2 -- Select Family Files (RFA)',
        'Revit Family Files (*.rfa)|*.rfa',
    )
    if not rfa_paths:
        TaskDialog.Show('Reload Families', 'No families selected. Cancelled.')
        return
    output.print_md('**[6-A] Families selected:** {0}'.format(
        ', '.join(os.path.basename(f) for f in rfa_paths)))

    # [6-B] Pick projects -----------------------------------------------------
    output.print_md('**[6-B] Select project files...**')
    rvt_paths = pick_files(
        'Step 2 of 2 -- Select Project Files (RVT)',
        'Revit Project Files (*.rvt)|*.rvt',
    )
    if not rvt_paths:
        TaskDialog.Show('Reload Families', 'No projects selected. Cancelled.')
        return
    output.print_md('**[6-B] Projects selected:** {0}'.format(
        ', '.join(os.path.basename(f) for f in rvt_paths)))

    # [6-C] Confirmation ------------------------------------------------------
    output.print_md('**[6-C] Showing confirmation dialog...**')
    if not _dlg_confirm(len(rfa_paths), len(rvt_paths)):
        return

    # [6-D] Process each project ----------------------------------------------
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

    # [6-E] Summary -----------------------------------------------------------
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
