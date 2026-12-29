# -*- coding: utf-8 -*-
# Standards Manager -- batch-push office standards to many project files at
# once (Line Weights, Line Patterns, Object Styles, View Templates, ...).
# Author: Omar Abdelaziz

__title__  = 'Standards Manager'
__author__ = 'Omar Abdelaziz'

# Modeless window + ExternalEvent + a background automation thread: the
# IronPython engine must stay alive after main() returns so the window's
# callbacks and the watcher keep working.
__persistentengine__ = True

__doc__ = """Version = 1.2.0.0
Date    = 14.10.2026

Pick one office-standard source file, tick which standards to push, add the
target projects, then click Run. The tool opens each target, drives Revit's
Transfer Project Standards dialog automatically (Check None -> tick exactly
the requested standards -> OK), saves/syncs and closes it. If a file's dialog
can't be driven safely it pauses for a manual step. Several standards (Line
Weights above all -- CF-3772) have no Revit API, so Transfer Project Standards
is the only route; which dialog row(s) each checklist item ticks is defined
in standards_catalog.py.

_____________________________________________________________________
Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- AUDIT. Closing the window cancels the batch, abandons the current file
  unsaved, and stops the watcher thread; targets already open in Revit are skipped without saving or closing;
  source document cannot be a target and Copy-from requires exact name match and read-back verification;
  Duplicate Types prompt is handled by clicking Overwrite (error if prompt cannot be answered); Stop uses an
  independent slot and finishes the current file normally before stopping; watcher only drives dialogs owned
  by this Revit process; failed local copy creation skips with an error row instead of opening central directly;
  failed sync reported as an error; save verified before counting done; Field Atlas Blue theme.
- [29.06.2026] 1.2.0.0 -- FEATURE (was v2.1 and v2.2). Generalized into a multi-select "Update
                          Standards" checklist (Line Weights, Line Patterns, Line Styles, Fill
                          Patterns, Filled Region Types, Materials, Object Styles, View Templates,
                          Filters, Text/Dimension Styles, View Tags, Browser Organization). The
                          same-day rename to Standards Manager and the move out of its pulldown
                          wrapper to a plain pushbutton (old v2.2) changed no behaviour.
- [29.06.2026] 1.1.0.0 -- FEATURE (was v2.0). Full automation: the Transfer Project Standards dialog
                          is driven by UI Automation, with a fail-safe manual fallback.
- [29.06.2026] 1.0.0.0 -- Initial release (was v1.0). Update Line Weights, with a manual per-file
                          Transfer.

_____________________________________________________________________
"""

# =============================================================================
# IMPORTS
# =============================================================================

import clr
clr.AddReference('PresentationFramework')   # System.Windows.Interop lives here
clr.AddReference('WindowsBase')

from Autodesk.Revit.UI import ExternalEvent
from System.Windows.Interop import WindowInteropHelper

from pyrevit import script as pyscript

from lw_window import OA_LineWeightsWindow
from lw_handler import LineWeightsHandler

output = pyscript.get_output()
uiapp  = __revit__   # noqa: F821  (UIApplication)


# =============================================================================
# MAIN
# =============================================================================

def main():
    handler   = LineWeightsHandler()
    ext_event = ExternalEvent.Create(handler)
    handler.ext_event = ext_event

    window = OA_LineWeightsWindow(handler, ext_event)
    handler.window = window

    # Root the modeless window to the Revit main window (z-order + lifetime).
    try:
        WindowInteropHelper(window).Owner = uiapp.MainWindowHandle
    except Exception:
        pass

    output.print_md('## Standards Manager')
    output.print_md('Pick a **source** file, tick which **standards** to push, '
                    'add **target** files, then click **Run**. Progress is '
                    'logged below.')

    window.Show()


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
