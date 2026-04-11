# -*- coding: ascii -*-
# Views From Levels -- generate plan views per level per discipline
# Author: Omar Abdelaziz

__title__  = 'Views From\nLevels'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0
Date    = 11.04.2026

_____________________________________________________________________
Description:

Automates the creation of plan views (Floor, Ceiling, Structural)
for each level in the model. Configure a discipline table with names,
prefixes/suffixes, plan types, and view templates -- then Generate.

All views are created in a single undo-able action.
Save the discipline setup as a preset to reuse on future projects.

_____________________________________________________________________
How-To:

1. Click the button -- the Views From Levels window opens.
2. Check the levels you want views for (left panel).
3. Configure the discipline table (right panel):
   - Tick the disciplines you need.
   - Set Prefix / Suffix for the view name: {Prefix}{Level}{Suffix}
   - Tick FP / CP / SP for Floor Plan / Ceiling Plan / Structural Plan.
   - Assign a View Template from the dropdown.
4. Click Generate.
5. Optionally save the discipline setup as a preset for next time.

_____________________________________________________________________
TODO:
- [FEATURE] Phase 2: Support Area Plans
- [FEATURE] Phase 2: Workset assignment per discipline
- [FEATURE] Phase 3: Place generated views on sheets automatically

_____________________________________________________________________
Last Updates:
- [11.04.2026] v1.0 -- Initial release

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import traceback

from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from vfl_window import OA_ViewsFromLevelsWindow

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
    output.print_md('**[2-A] Launching Views From Levels...**')
    try:
        window = OA_ViewsFromLevelsWindow()
    except Exception as ex:
        output.print_md('**[ERROR] [2-A] Could not create window:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('OA-Tools Error', str(ex))
        return

    output.print_md('**[2-A] Window created -- OK**')
    window.ShowDialog()
    output.print_md('**[2-A] Views From Levels closed.**')


if __name__ == '__main__':
    main()
