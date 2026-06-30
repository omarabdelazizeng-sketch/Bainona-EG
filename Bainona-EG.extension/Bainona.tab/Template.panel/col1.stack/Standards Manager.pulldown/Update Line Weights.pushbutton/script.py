# -*- coding: utf-8 -*-
# Update Line Weights -- batch-push one office Line Weights table to many files.
# Author: Omar Abdelaziz

__title__  = 'Update Line Weights'
__author__ = 'Omar Abdelaziz'

# Modeless window + ExternalEvent + a background automation thread: the
# IronPython engine must stay alive after main() returns so the window's
# callbacks and the watcher keep working.
__persistentengine__ = True

__doc__ = """Version = 2.0
Date    = 29.06.2026

Pick one office-standard source file and the target projects, then click Run.
The tool opens each target, drives Revit's Transfer Project Standards dialog
automatically (Check None -> tick only Line Weights -> OK), saves/syncs and
closes it. If a file's dialog can't be driven safely it pauses for a manual
step. The global Line Weights table has no Revit API (CF-3772), so Transfer
Project Standards is the only route.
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

    output.print_md('## Update Line Weights')
    output.print_md('Pick a **source** standard + **target** files in the window, '
                    'then click **Run**. Progress is logged below.')

    window.Show()


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
