# -*- coding: utf-8 -*-
# Model Health -- read-only health check of the open model (38 checks, score 0-100),
# one-click safe fixes, HTML / Excel report (English or Arabic), score over time.
# Author: Walid Qasim

__title__  = 'Model Health'
__author__ = 'Walid Qasim'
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

1. Click Model Health. The first time, choose what to check and
   press SAVE & SCAN.
2. Click an area card or a check to see its elements; Select / Show /
   Isolate / Copy IDs.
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
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. "pending test" marks a
release not yet confirmed in Revit. Failed attempts are counted
until the next confirmed version resets them.

- [14.12.2026] 1.0.0.0 -- Initial release, pending test. Moved from the
  stand-alone Model Health add-in into Bainona-EG (QA panel), Bainona look.

_____________________________________________________________________
"""

# =============================================================================
# IMPORTS
# =============================================================================

import traceback

from pyrevit import revit, script as pyscript

from System.Collections.Generic import List
from Autodesk.Revit.DB import ElementId, ElementType, Transaction, ViewType
from Autodesk.Revit.UI import TaskDialog

from bainona.ids import id_int, make_id
from bainona.transactions import commit, safe_rollback
from bainona import health_fixes as hf

import mh_window

TOOL_VERSION = '1.0.0.0'

_NO_ISOLATE_VIEWS = tuple(getattr(ViewType, n) for n in (
    'DrawingSheet', 'Schedule', 'ColumnSchedule', 'PanelSchedule', 'ProjectBrowser', 'SystemBrowser',
    'Internal', 'Undefined', 'Report', 'CostReport', 'LoadsReport', 'PresureLossReport', 'Legend')
    if hasattr(ViewType, n))


# =============================================================================
# WORK DONE OUTSIDE THE WINDOW (needs a transaction)
# =============================================================================

def _isolate(doc, uidoc, ints):
    view = doc.ActiveView
    if view is None or view.IsTemplate or view.ViewType in _NO_ISOLATE_VIEWS:
        return u'Isolate works in a model view - open a plan, section or 3D view first.'
    ids = List[ElementId]()
    vid = id_int(view.Id)
    for n in ints:
        try:
            e = doc.GetElement(make_id(n))
        except Exception:
            e = None
        if e is None or isinstance(e, ElementType):
            continue
        owner = id_int(e.OwnerViewId)
        if owner not in (-1, vid):
            continue                                    # drawn in another view
        try:
            if not e.CanBeHidden(view):
                continue
        except Exception:
            continue
        ids.Add(e.Id)
    if ids.Count == 0:
        return u'None of these elements can be isolated in the active view.'
    t = Transaction(doc, u'Model Health - Isolate -- Bainona-EG')
    try:
        t.Start()
        view.IsolateElementsTemporary(ids)
        commit(t)
    except Exception as ex:
        safe_rollback(t)
        return u'Isolate failed: %s' % ex
    try:
        uidoc.Selection.SetElementIds(ids)
        uidoc.RefreshActiveView()
    except Exception:
        pass
    return None


def _fix(doc, plan, items, output):
    """Returns (message, rescan)."""
    try:
        n, messages = hf.run(doc, plan, items)
    except Exception as ex:
        output.print_md(u'**Model Health - fix "%s" failed (nothing was changed):**' % plan.title)
        output.print_md(u'```\n%s\n```' % traceback.format_exc())
        return u'Fix failed - nothing was changed: %s' % ex, False
    if messages:
        output.print_md(u'**Model Health - Revit reported while fixing "%s":**' % plan.title)
        for m in messages[:50]:
            output.print_md(u'- ' + m)
    if not n:
        return u'Nothing was changed - the items were already fine or Revit refused them.', False
    what = u'workset(s)' if plan.id == 'D5' else u'element(s)'
    return u'Fixed: %d %s. Ctrl+Z in Revit undoes it. Scanning again ...' % (n, what), True


# =============================================================================
# MAIN
# =============================================================================

def main():
    doc = revit.doc
    uidoc = revit.uidoc
    output = pyscript.get_output()
    if doc is None or doc.IsFamilyDocument:
        TaskDialog.Show('Model Health', 'Open a project model first (family files are not checked).')
        return

    state, message, autoscan = None, None, False
    while True:
        window = mh_window.ModelHealthWindow(doc, uidoc, TOOL_VERSION, state, message, autoscan)
        window.ShowDialog()
        state = window.state()
        action = window.result_action
        message, autoscan = None, False
        if not action:
            break

        if action[0] == 'isolate':
            problem = _isolate(doc, uidoc, action[1])
            if problem is None:
                break                   # leave the window closed so the view can be looked at
            message = problem

        elif action[0] == 'fix':
            message, autoscan = _fix(doc, action[1], action[2], output)


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
