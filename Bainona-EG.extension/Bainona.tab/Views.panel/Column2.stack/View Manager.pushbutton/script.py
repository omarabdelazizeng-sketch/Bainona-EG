# -*- coding: utf-8 -*-
# View Manager -- Batch-edit view properties across the entire model
# Author: Omar Abdelaziz

__title__   = 'View\nManager'
__author__  = 'Omar Abdelaziz'
__doc__     = """Version = 1.1.1.0
Date    = 14.10.2026

_____________________________________________________________________
Description:

Batch-edit view properties across the entire model in a
spreadsheet-style DataGrid. Every editable property (Detail Level,
Discipline, Scale, View Template, Visual Style, Title on Sheet,
Crop View, Crop Region Visible, Annotation Crop, Section Box,
Scope Box, Far Clipping) is exposed as a column. All changes are
committed in one bulk undo-able Transaction.

_____________________________________________________________________
How-To:

1. Click the button -- the View Manager window opens.
2. Edit any cell (ComboBox, TextBox, or CheckBox).
3. A marker dot marks each row with pending changes; the status bar
   tracks the total count.
4. Click Apply Changes to commit everything in a single transaction.
5. Assign a View Template directly in the View Template column.

_____________________________________________________________________
TODO:
- [FEATURE] Save / Load V/S Sets

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe).
- [14.11.2026] pending test -- Write only edited cells, apply the view template first, and
  report incompatible templates while continuing other edits.
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- FIX. Correct style and discipline labels, skip
                               unknown values, validate CSV matches and
                               values, report failed writes, confirm
                               discarded edits, and search literal symbols.
- [06.07.2026] 1.1.1.0 -- FIX (was v1.4). Audit pass: fixed silent per-row edit loss on unsupported
                          view types (Sheets, Schedules, Legends) and the Rename dialog styling (it
                          now inherits OABaseWindow). Docs now list Annotation Crop / Scope Box;
                          load-time log noise dropped.
- [13.06.2026] 1.1.0.0 -- FEATURE (was v1.3). Removed the separate View Templates tab, dropped the
                          Workset / Author / Edited By columns, added a per-row "modified" dot, and
                          restyled the type-filter pills and the rename dialog to the light UI
                          theme.
- [10.04.2026] 1.0.0.0 -- Initial release (was v1.0 to v1.2). Phase 1. Over 10-11.04.2026 the shared
                          collectors were extracted to lib/oa_utils.py, a missing get_user_worksets
                          def (a SyntaxError) was fixed, and the code was split into focused modules
                          (vm_constants, vm_readers, vm_writers, vm_operations, vm_tables,
                          vm_window, vm_dialogs).

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import traceback

from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from vm_window import OA_ViewManagerWindow

output = pyscript.get_output()


# =============================================================================
# STEP 2 -- MAIN
# =============================================================================

def main():

    # [2-A] Launch window
    try:
        window = OA_ViewManagerWindow()
    except Exception as ex:
        output.print_md('**[ERROR] [2-A] Could not create window:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('BEC Error', str(ex))
        return

    window.ShowDialog()


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
