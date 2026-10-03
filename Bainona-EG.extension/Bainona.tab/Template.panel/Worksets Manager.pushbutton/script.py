# -*- coding: utf-8 -*-
# Worksets Manager -- bulk create / import / export / rename user worksets.
# Author: Omar Abdelaziz

__title__  = 'Worksets Manager'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 0.9
Date    = 03.10.2026
_____________________________________________________________________
Description:

Manage the model's user worksets in bulk from one editable grid, instead
of one at a time in Revit's Worksets dialog.

- Create worksets: Add Workset, or Import List (.xlsx / .csv / .txt) then
  Add Missing.
- Standards check: Import List flags worksets that are not on your office
  list and shows list names missing from the model. It never deletes and
  stages nothing by itself.
- Export the worksets to .xlsx / .csv / .txt (the same format Import reads).
- Rename: edit names in the grid, or find / replace / prefix / suffix on
  the ticked rows (the same rules as Renamer > Worksets).
- Visible in all views: toggle Revit's default per workset.

Everything is STAGED (gold cells) until Apply. Apply previews the changes,
runs them as ONE Undo step, and reports only what it verified on the model
afterwards.

_____________________________________________________________________
How-To:

1. Open a workshared model and click the button.
2. Stage changes: edit names, tick rows + Stage Rename, Add Workset,
   Import List + Add Missing, toggle Visible in all views.
3. Click Apply Changes, check the preview, confirm.
4. Synchronize with Central so other users get the changes.

_____________________________________________________________________
Notes:

- Workshared models only.
- Renames run through temporary names, so swaps (A <-> B) and reusing a
  name another row gives up both work in one Apply.
- Renaming or changing a workset checks it out to you. Worksets owned by
  someone else are skipped and named in the report.
- Excel turns a name like 01 into the number 1. Format the name column as
  Text (exported files already are).
- Coming in v1.0: workset per link, safe delete (always moves elements),
  and per-view workset visibility.
_____________________________________________________________________
"""

TOOL_VERSION = '0.9'


# =============================================================================
# IMPORTS
# =============================================================================

import os
import traceback

from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

import wm_engine
from wm_window import OA_WorksetsManagerWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document


# =============================================================================
# REPORT
# =============================================================================

def _print_report(report):
    if report.aborted:
        text = report.aborted
        if report.now_owned:
            # Checkout is not part of Undo -- say what is now held.
            text += (u'\n\nNote: these worksets were checked out to you before the stop: '
                     u'{0}. Synchronize with Central (or relinquish) to release '
                     u'them.'.format(u', '.join(report.now_owned)))
        output.print_md('**[STOPPED] Nothing was changed.**')
        output.print_md(u'```\n{0}\n```'.format(text))
        TaskDialog.Show(__title__, text)
        return

    output.print_md('### Result')
    for line in report.done:
        output.print_md(u'&nbsp;&nbsp;&nbsp;[OK] {0}'.format(line))
    for line in report.skipped:
        output.print_md(u'&nbsp;&nbsp;&nbsp;[SKIP] {0}'.format(line))
    for line in report.failed:
        output.print_md(u'&nbsp;&nbsp;&nbsp;**[ERROR] {0}**'.format(line))

    notes = []
    if report.now_owned:
        notes.append(u'You now own: {0}. Synchronize with Central to share the '
                     u'changes and release them.'.format(u', '.join(report.now_owned)))
    else:
        notes.append(u'Synchronize with Central so other users get the changes.')
    if report.failed:
        notes.append(u'Some changes did not verify. Undo "Worksets Manager" '
                     u'(one step) reverts the whole Apply.')
    for n in notes:
        output.print_md(u'> {0}'.format(n))

    summary = u'{0} change(s) applied and verified.'.format(len(report.done))
    if report.skipped:
        summary += u'\n{0} skipped (owned by someone else).'.format(len(report.skipped))
    if report.failed:
        summary += u'\n{0} did NOT verify -- see the output panel.'.format(len(report.failed))
    TaskDialog.Show(__title__, summary + u'\n\n' + u'\n'.join(notes))


# =============================================================================
# MAIN
# =============================================================================

def main():
    output.print_md('## Worksets Manager v{0}'.format(TOOL_VERSION))
    output.print_md('`{0}`'.format(os.path.abspath(__file__)))

    if doc.IsFamilyDocument or not doc.IsWorkshared:
        output.print_md('**[SKIP] This model is not workshared -- it has no worksets.**')
        TaskDialog.Show(__title__,
                        'This model is not workshared, so it has no worksets to manage.\n\n'
                        'Enable worksharing first (Collaborate > Worksets), then run '
                        'the tool again.')
        return

    output.print_md('**[1] Reading worksets...**')
    rows = wm_engine.collect_rows(doc)
    output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0} user workset(s)'.format(len(rows)))

    try:
        window = OA_WorksetsManagerWindow(rows, doc.Title, TOOL_VERSION)
        window.ShowDialog()
    except Exception:
        output.print_md('**[ERROR] UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show(__title__, 'UI failed to load (see output panel).')
        return

    if window.result_action != 'apply':
        output.print_md('**[SKIP] Closed without applying.**')
        return

    output.print_md('**[2] Applying...**')
    report = wm_engine.execute(doc, window.result_changeset, output)
    _print_report(report)


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
