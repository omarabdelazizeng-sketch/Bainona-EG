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

from _window import <TOOL_NAME>Window   # noqa: replace with actual window class name

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument   # noqa: F821
doc    = uidoc.Document

output.print_md('**[STEP 1] Imports -- OK**')


# =============================================================================
# MAIN
# =============================================================================

def main():

    # [1] Show window -- collect user input only, NO Revit writes inside
    output.print_md('**[1] Launching window...**')
    try:
        window = <TOOL_NAME>Window(doc)
    except Exception as ex:
        output.print_md('**[ERROR] Could not create window:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('<TOOL_NAME>', str(ex))
        return

    window.ShowDialog()

    if window.result_params is None:
        output.print_md('**[SKIP] Cancelled.**')
        return

    # [2] Read results from window
    # e.g. my_param = window.result_params['key']

    # [3] Do Revit work here (proper API context, outside ShowDialog)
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

    # [4] Report
    output.print_md('**Done.**')


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
