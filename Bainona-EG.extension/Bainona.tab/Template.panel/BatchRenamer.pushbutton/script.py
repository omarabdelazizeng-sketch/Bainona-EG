# -*- coding: utf-8 -*-
# Batch Renamer -- rename Shared Params / Patterns / Families / View
# Templates / Project Params in batch (Find & Replace, Add Prefix, Add Suffix).
# Author: Omar Abdelaziz

__title__  = 'Batch\nRenamer'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 0.1 (skeleton)
Date    = 20.05.2026
_____________________________________________________________________
Description:

Bulk rename project content using Find & Replace, Add Prefix, or
Add Suffix. Covers Shared Parameters, Line Patterns, Fill Patterns,
Loaded Families, View Templates, and Project Parameters.

Three screens in one window:
  1. Setup  -- pick operation, categories, SP file source
  2. Review -- per-category tabs with checkbox preview of new names
  3. Results -- log of every rename / error + summary

_____________________________________________________________________
Status:

Step 1 only -- window opens, mode toggle works, CLOSE works. No
scan / no transactions / no file I/O wired yet.
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

from pyrevit import script as pyscript

from br_window import OA_BatchRenamerWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document


# =============================================================================
# STEP 2 -- SHOW WINDOW
# =============================================================================

output.print_md('**Batch Renamer -- opening window**')

window = OA_BatchRenamerWindow()
window.ShowDialog()

output.print_md('**Window closed.** (action = {0})'.format(window.result_action))

if window.result_action == 'scan':
    s = window.result_settings
    output.print_md('**Settings captured:**')
    for k, v in sorted(s.items()):
        output.print_md('  `{0}` = `{1}`'.format(k, v))
