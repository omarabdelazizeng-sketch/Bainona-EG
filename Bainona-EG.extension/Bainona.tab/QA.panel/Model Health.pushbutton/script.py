# -*- coding: utf-8 -*-
# Model Health -- read-only health check of the open model (38 checks, score 0-100),
# one-click safe fixes, HTML / Excel report (English or Arabic), score over time.
# Author: Walid Qasim

__title__  = 'Model Health'
__author__ = 'Walid Qasim'
__persistentengine__ = True
__doc__ = """Version = 1.0.0.0
Date    = 14.12.2026
_____________________________________________________________________
Description:

Health check of the open model: 38 checks in 8 areas (file and
coordinates, warnings, rooms, links and CAD, worksets and datums,
views and templates, families and groups, cleanup and purge),
scored 0 - 100. The scan is READ ONLY - nothing in the model changes.

One-click fixes for the safe items (pins, workset moves, unused
templates / filters / groups / IMPORT line patterns, purge). Every
fix shows its list first and is ONE Revit undo step.

Export: HTML report (print to PDF from the browser) + Excel file,
in English or Arabic. Every scan is saved: History shows the score
over time.

_____________________________________________________________________
How-To:

1. Click Model Health (the window stays open while you work in Revit;
   click the button again to bring it to the front). The first time, choose what to check and
   press SAVE & SCAN.
2. Click an area card or a check to see its elements; Select / Show /
   Section Box / Isolate / Copy IDs (click an Element ID to show it).
3. FIX (one check) or FIX SAFE ITEMS (pins + workset moves): tick the
   items, confirm. The model is scanned again after the fix.
4. EXPORT writes the report; HISTORY shows the score over time.

_____________________________________________________________________
Notes:

* Scans and settings: %APPDATA%\\Bainona\\health\\<model>\\
* Office standards: Settings > STANDARDS (can point to a shared file).
* Elements owned by others / changed in central are never touched -
  they are listed as skipped.
* Never fixed automatically: unplaced rooms, empty sheets, imported
  CAD, overlaps / warnings, materials, images, default view names.

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. "pending test" marks a
release not yet confirmed in Revit. Failed attempts are counted
until the next confirmed version resets them.

- [17.12.2026] pending test -- Show / Section Box use one reusable 3D view "Model Health";
  click an Element ID to show it.
- [17.12.2026] pending test -- The window is modeless: Revit stays usable while it
  is open. Scan, fixes, Select / Show / Isolate run through one ExternalEvent.
- [14.12.2026] 1.0.0.0 -- Initial release, pending test. Moved from the
  stand-alone Model Health add-in into Bainona-EG (QA panel), Bainona look.

_____________________________________________________________________
"""

# =============================================================================
# MAIN -- modeless window: Revit stays usable while it is open.
# All Revit work runs in mh_handler through ONE ExternalEvent (Smart Filter pattern).
# =============================================================================

TOOL_VERSION = '1.0.0.0'


def main():
    from pyrevit import revit, script as pyscript
    from pyrevit.coreutils import envvars
    from System import AppDomain
    from System.Windows.Interop import WindowInteropHelper
    from Autodesk.Revit.UI import ExternalEvent, TaskDialog

    import mh_session
    from mh_handler import ModelHealthHandler
    from mh_window import ModelHealthWindow

    generation = envvars.get_pyrevit_env_var(envvars.SESSIONUUID_ENVVAR)
    domain = AppDomain.CurrentDomain
    old = mh_session.current(domain, generation)
    if old is not None:
        mh_session.focus(old)          # one window at a time: bring it to the front
        return

    doc = revit.doc
    if doc is None or doc.IsFamilyDocument:
        TaskDialog.Show('Model Health', 'Open a project model first (family files are not checked).')
        return

    uiapp = __revit__  # noqa: F821
    handler = ModelHealthHandler(uiapp, pyscript.get_output())
    handler.ext_event = ExternalEvent.Create(handler)
    window = None
    try:
        window = ModelHealthWindow(handler, TOOL_VERSION, generation)
        handler.window = window
        WindowInteropHelper(window).Owner = uiapp.MainWindowHandle
        handler.subscribe(uiapp)
        mh_session.retain(domain, window)
        window.Show()
    except Exception:
        if window is not None:
            window.Close()
        handler.dispose()
        raise


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)