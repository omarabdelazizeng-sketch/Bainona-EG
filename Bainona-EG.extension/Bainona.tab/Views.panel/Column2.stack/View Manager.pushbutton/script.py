# -*- coding: utf-8 -*-
# View Manager -- Batch-edit view properties across the entire model
# Author: Omar Abdelaziz

__title__   = 'View\nManager'
__author__  = 'Omar Abdelaziz'
__doc__     = """Version = 1.1.1.0
Date    = 14.10.2026

_____________________________________________________________________
Description:

Batch-edit view properties across the entire model in a
spreadsheet-style DataGrid. Every editable property (Detail Level,
Discipline, Scale, View Template, Visual Style, Title on Sheet,
Crop View, Crop Region Visible, Annotation Crop, Section Box,
Scope Box, Far Clipping) is exposed as a column. All changes are
committed in one bulk undo-able Transaction. The template and range tabs
add staged template management, settings transfer and plan range editing.

_____________________________________________________________________
How-To:

1. Open View Manager; use Views as before to edit properties or import CSV.
2. In View Templates, tick rows for Duplicate, Delete or Rename; edit names,
   scale, detail level and discipline inline. Used templates require the
   inline "also remove from N views" consent before staging a delete.
3. In Template Transfer, choose a source and tick compatible targets, select
   settings and a filter mode, then review each target preview.
4. In View Range, edit plan views or plan templates; tick rows to batch-set
   one column. Offsets default to mm; project-unit display is also available.
   Template-controlled rows are read-only. Red invalid rows are not written.
5. Apply acts on the active tab after the dialog closes, then reopens it.
   Transfer and Range isolate target failures and give one Undo per batch.
6. Reload all tabs discards staged edits after confirmation. Cancel writes
   nothing. Restart Revit fully before testing the new shared module.

_____________________________________________________________________
TODO:
- [FEATURE] Save / Load V/S Sets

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

- [21.11.2026] pending test -- Add View Templates, Template Transfer and View Range tabs with staged edits and per-target reports.
- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe).
- [14.11.2026] pending test -- Write only edited cells, apply the view template first, and
  report incompatible templates while continuing other edits.
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- FIX. Correct style and discipline labels, skip
                               unknown values, validate CSV matches and
                               values, report failed writes, confirm
                               discarded edits, and search literal symbols.
- [06.07.2026] 1.1.1.0 -- FIX (was v1.4). Audit pass: fixed silent per-row edit loss on unsupported
                          view types (Sheets, Schedules, Legends) and the Rename dialog styling (it
                          now inherits OABaseWindow). Docs now list Annotation Crop / Scope Box;
                          load-time log noise dropped.
- [13.06.2026] 1.1.0.0 -- FEATURE (was v1.3). Removed the separate View Templates tab, dropped the
                          Workset / Author / Edited By columns, added a per-row "modified" dot, and
                          restyled the type-filter pills and the rename dialog to the light UI
                          theme.
- [10.04.2026] 1.0.0.0 -- Initial release (was v1.0 to v1.2). Phase 1. Over 10-11.04.2026 the shared
                          collectors were extracted to lib/oa_utils.py, a missing get_user_worksets
                          def (a SyntaxError) was fixed, and the code was split into focused modules
                          (vm_constants, vm_readers, vm_writers, vm_operations, vm_tables,
                          vm_window, vm_dialogs).

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import traceback

from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from vm_window import OA_ViewManagerWindow
from vm_actions import execute_views
from vm_tabs_api import execute as execute_tabs

output = pyscript.get_output()


# =============================================================================
# STEP 2 -- MAIN
# =============================================================================

def main():
    session = {}
    doc = __revit__.ActiveUIDocument.Document  # noqa: F821
    while True:
        try:
            window = OA_ViewManagerWindow(session)
        except Exception as ex:
            output.print_md('**[ERROR] Could not create View Manager:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('Bainona Error', str(ex))
            return
        window.ShowDialog()
        action = window.result_action
        if not action:
            return
        session = window.result_session
        if action == 'reload':
            continue
        # No Transaction or TransactionGroup ever encloses ShowDialog().
        if action in ('views', 'rename'):
            result = execute_views(doc, action, window.result_payload, output)
            if not result['safe']:
                return  # Pending is unresolved; never start another transaction.
            if result['committed']:
                session.pop('views', None)
                session.pop('view_originals', None)
        else:
            result = execute_tabs(doc, action, window.result_payload, output)
            if not result['safe']:
                return
            key = {'templates': 'templates', 'ranges': 'ranges'}.get(action)
            if key:
                session[key] = [r for r in session[key] if int(r['Id']) not in result['applied']]
            elif action == 'transfer':
                session['transfer']['checked'] = [i for i in session['transfer']['checked'] if i not in result['applied']]


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
