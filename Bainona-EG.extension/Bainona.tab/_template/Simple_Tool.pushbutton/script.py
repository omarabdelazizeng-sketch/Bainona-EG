# -*- coding: utf-8 -*-
# <TOOL_NAME> -- <ONE_LINE_DESCRIPTION>
# Author: Omar Abdelaziz

__title__  = '<TOOL_NAME>'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = <DATE>

<DESCRIPTION>
"""

# =============================================================================
# IMPORTS
# =============================================================================

import traceback

from Autodesk.Revit.DB import Transaction
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument   # noqa: F821
doc    = uidoc.Document

output.print_md('**[STEP 1] Imports -- OK**')


# =============================================================================
# HELPERS  (add tool-specific helpers here)
# =============================================================================


# =============================================================================
# MAIN
# =============================================================================

def main():

    # [1] Validate
    # Example: check document type, selection, etc.

    # [2] Do work
    t = Transaction(doc, '<TOOL_NAME>')
    try:
        t.Start()
        # --- Revit writes here ---
        t.Commit()
    except Exception as ex:
        if t.HasStarted():
            try: t.RollBack()
            except Exception: pass
        output.print_md('**[ERROR]** {0}'.format(str(ex)))
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('<TOOL_NAME>', str(ex))
        return

    # [3] Report
    output.print_md('**Done.**')
    TaskDialog.Show('<TOOL_NAME>', 'Complete.')


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
