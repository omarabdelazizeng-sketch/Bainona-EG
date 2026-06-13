# -*- coding: utf-8 -*-
# View Manager -- Batch-edit view properties across the entire model
# Author: Omar Abdelaziz

__title__   = 'View\nManager'
__author__  = 'Omar Abdelaziz'
__doc__     = """Version = 1.3
Date    = 13.06.2026

_____________________________________________________________________
Description:

Batch-edit view properties across the entire model in a
spreadsheet-style DataGrid. Every editable property (Detail Level,
Discipline, Scale, View Template, Visual Style, Title on Sheet,
Crop View, Crop Region Visible, Section Box, Far Clipping) is exposed
as a column. All changes are committed in one bulk undo-able
Transaction.

_____________________________________________________________________
How-To:

1. Click the button -- the View Manager window opens.
2. Edit any cell (ComboBox, TextBox, or CheckBox).
3. A gold dot marks each row with pending changes; the status bar
   tracks the total count.
4. Click Apply Changes to commit everything in a single transaction.
5. Assign a View Template directly in the View Template column.

_____________________________________________________________________
TODO:
- [FEATURE] Save / Load V/S Sets

_____________________________________________________________________
Last Updates:
- [13.06.2026] v1.3 -- Removed the separate View Templates tab (the View
                       Template column already covers it), dropped the
                       Workset / Author / Edited By columns, added a
                       per-row "modified" dot, and restyled the type-filter
                       pills + rename dialog to the light UI theme.
- [11.04.2026] v1.2 -- Split into focused modules (vm_constants, vm_readers,
                       vm_writers, vm_operations, vm_tables, vm_window, vm_dialogs).
                       Fixed double collector call in _load_templates_grid.
                       Fixed _confirm() to use MessageBoxResult enum (not string).
                       Removed dead clr import from OA_DuplicateDialog.ShowDialog().
- [10.04.2026] v1.1 -- Extracted shared collectors to lib/oa_utils.py,
                       fixed missing get_user_worksets def (SyntaxError bug),
                       structural cleanup to match project standard
- [10.04.2026] v1.0 -- Initial release (Phase 1)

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
logger = pyscript.get_logger()
uidoc  = __revit__.ActiveUIDocument   # noqa: F821
doc    = uidoc.Document
app    = __revit__.Application        # noqa: F821

output.print_md('**[STEP 1] Imports -- OK**')


# =============================================================================
# STEP 2 -- MAIN
# =============================================================================

def main():

    # [2-A] Launch window
    output.print_md('**[2-A] Launching View Manager...**')
    try:
        window = OA_ViewManagerWindow()
    except Exception as ex:
        output.print_md('**[ERROR] [2-A] Could not create window:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('BEC Error', str(ex))
        return

    output.print_md('**[2-A] Window created -- OK**')
    window.ShowDialog()
    output.print_md('**[2-A] View Manager closed.**')


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
