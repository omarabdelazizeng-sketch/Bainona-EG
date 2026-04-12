# -*- coding: ascii -*-
# View Manager -- Batch-edit view properties across the entire model
# Author: Omar Abdelaziz

__title__   = 'View\nManager'
__author__  = 'Omar Abdelaziz'
__doc__     = """Version = 2.0
Date    = 12.04.2026

_____________________________________________________________________
Description:

Batch-edit view properties across the entire model in a
spreadsheet-style DataGrid. Every editable property (Detail Level,
Discipline, Scale, View Template, Visual Style, Workset, Title on
Sheet, Crop View, Crop Region Visible, Section Box, Far Clipping) is
exposed as a column. Author and Edited By are shown read-only.
Modified rows are highlighted in amber. All changes are committed in
one bulk undo-able Transaction.

_____________________________________________________________________
How-To:

1. Click the button -- the View Manager window opens (resizable).
2. Edit any cell (ComboBox or TextBox). Modified rows turn amber.
3. The status bar tracks how many rows have pending changes.
4. Click Apply Changes to commit everything in a single transaction.
5. Use the View Templates tab to batch-assign or clear templates.

_____________________________________________________________________
TODO:
- [FEATURE] Phase 3: Export / Import CSV
- [FEATURE] Phase 3: Save / Load V/S Sets
- [FEATURE] Phase 3: Sun Path column (3D only)

_____________________________________________________________________
Last Updates:
- [12.04.2026] v2.0 -- Phase 2: resizable window, minimize/maximize,
                       per-row dirty amber highlight (_IsDirty column),
                       Far Clipping column, Author + Edited By read-only
                       columns. Bug fixes: sys.exit() crash, dr.get()
                       AttributeError, NO_LEVEL_LABEL for associated level.
- [11.04.2026] v1.2 -- Split into focused modules (vm_constants, vm_readers,
                       vm_writers, vm_operations, vm_tables, vm_window, vm_dialogs).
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
        TaskDialog.Show('OA-Tools Error', str(ex))
        return

    output.print_md('**[2-A] Window created -- OK**')
    window.ShowDialog()
    output.print_md('**[2-A] View Manager closed.**')


if __name__ == '__main__':
    main()
