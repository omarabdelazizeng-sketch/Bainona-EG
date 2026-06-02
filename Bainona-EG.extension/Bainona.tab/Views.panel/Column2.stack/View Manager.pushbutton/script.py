# -*- coding: ascii -*-
# View Manager -- Batch-edit view properties across the entire model
# Author: Omar Abdelaziz

__title__   = 'View\nManager'
__author__  = 'Omar Abdelaziz'
__doc__     = """Description:

Batch-edit view properties across the entire model in a
spreadsheet-style DataGrid. Every editable property (Detail Level,
Discipline, Scale, View Template, Visual Style, Workset, Title on
Sheet, Crop View, Crop Region Visible, Section Box) is exposed as a
column. All changes are committed in one bulk undo-able Transaction.
_____________________________________________________________________
How-To:

1. Click the button -- the View Manager window opens.
2. Edit any cell (ComboBox, TextBox, or CheckBox).
3. The status bar tracks how many rows have pending changes.
4. Click Apply Changes to commit everything in a single transaction.
5. Use the View Templates tab to batch-assign or clear templates.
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
    from bainona.errors import run_tool
    run_tool(main, __title__)
