# -*- coding: utf-8 -*-
# Relinquish All Mine -- release everything you borrowed in many central models.
# Author: Omar Abdelaziz

__title__  = 'Relinquish All Mine'
__author__ = 'Omar Abdelaziz'
# "For another user" leaves an Idling watcher running after this script ends
# (ram_other_user._watch_child); the engine must stay alive for it.
__persistentengine__ = True
__doc__    = """Version = 1.1.2.0
Date    = 25.12.2026

Batch "Relinquish All Mine" for workshared central models, with no project
open. For each ticked central a temporary local copy is opened with all
worksets closed, synchronized with every relinquish option on (borrowed
elements, user / standard / view / family worksets), closed and deleted.

Works the same way as the RelinquishAllMineTool add-in (C#, Revit 2020-2025),
written from scratch as a pyRevit tool. No Revit version is hard-coded, so it
runs in every Revit pyRevit runs in (2024, 2025, 2026, 2027).

Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [25.12.2026] 1.1.2.0 -- For another user now works on a PC whose Revit.ini has no Username line (it stopped with "Revit.ini has 0 Username= lines"). The line is added for the second Revit and removed again afterwards. Tested in Revit 2024 with the line missing and with the whole [Partitions] section missing: test user's 3 levels + 1 workset released both times.
- [17.12.2026] 1.1.1.0 -- Each model is now released from a temporary LOCAL copy (made in %TEMP%, deleted after) instead of opening the central itself, and a failed open is retried: a second fresh local copy, then the central directly. Fixes For another user failing with "A managed exception was thrown by Revit": in the newly started second Revit the FIRST open sometimes crashes inside Revit and the next one works. Errors now include the inner exception. Tested in Revit 2024: a real office central released for a colleague through the local copy (18 s), and a test user's 3 levels + 1 workset released; the temp folder was empty afterwards.
- [16.12.2026] 1.1.1.0 -- For another user can now tick models that are open or linked in this Revit (it runs in a second Revit with nothing open); your own Relinquish skips them and says so. Status column shows its full text as a tooltip.
- [16.12.2026] 1.1.0.0 -- For another user: releases a colleague's borrowed elements through a second Revit started under their username, behind a password. Tested in Revit 2024: test user's 3 levels + 1 workset released, Revit.ini name restored, second Revit exited by itself.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
- [19.11.2026] pending test -- First release. Open/sync/close sequence of the
               add-in, plus: a central saved in another Revit version is never
               opened (syncing it would upgrade it); a picked local copy is
               shown as "runs on its central" and left unticked; models open
               in this session are skipped, and a document that was already
               open is never closed; mapped-drive and UNC spellings of one file
               are recognised as the same file; remembered files are not read
               until Re-check; folder scan; Compact off by default.
"""

import os
import time
import traceback

from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from ram_core import relinquish_one
from ram_files import first_line, base_name
from ram_other_user import start_other_user_job
from ram_window import RelinquishAllMineWindow

output = pyscript.get_output()

# Works with no document open (bundle.yaml: context: zero-doc), so take the
# Application, never ActiveUIDocument -- that is None on the start screen.
app = __revit__.Application   # noqa: F821

TOOL_VERSION = '1.1.2.0'


# =============================================================================
# MAIN
# =============================================================================

def _md_cell(text):
    return (text or '').replace('|', '/').replace('\n', ' ')


def _run_for_other_user(as_user, paths, compact, comment):
    """Hand the ticked models to a second Revit started under `as_user`."""
    output.print_md('Releasing for **{0}** through a second Revit'.format(as_user))
    output.print_md('{0} model(s), Compact: {1}, extra comment: "{2}"'.format(
        len(paths), 'on' if compact else 'off', comment))
    started = start_other_user_job(app, paths, as_user, compact, comment,
                                   output.print_md, uiapp=__revit__)   # noqa: F821
    if not started:
        TaskDialog.Show('Relinquish All Mine',
                        'Nothing was started. The pyRevit output window says why.')
        return
    output.print_md('A second Revit window opens and closes by itself; do not use it. '
                    'You get a summary here when it finishes.')


def main():

    # [1] VALIDATE -- nothing to check up front: the tool needs no open model.
    #     Every per-file condition is checked in the window and again per file.

    # [2] WINDOW -- no Revit writes inside ShowDialog()
    window = RelinquishAllMineWindow(app)
    window.ShowDialog()
    window.save_state()

    paths = window.result_paths
    if not paths:
        return
    compact = window.result_compact
    comment = window.result_comment

    # [3] RUN -- after the window has closed
    output.print_md('## Relinquish All Mine')
    # Version + file path first: the ribbon tooltip is cached and cannot prove
    # which copy of the code is loaded (see Link to All Sites v3.3).
    output.print_md('Tool {0}{1}Revit {2}{1}user **{3}**{1}`{4}`'.format(
        TOOL_VERSION, ' &middot; ', app.VersionNumber, app.Username,
        os.path.abspath(__file__)))

    if window.result_action == 'other_user':
        _run_for_other_user(window.result_other_user, paths, compact, comment)
        return

    output.print_md('{0} model(s), Compact: {1}, comment: "{2}"'.format(
        len(paths), 'on' if compact else 'off', comment))

    results = []
    total = len(paths)
    for i, path in enumerate(paths):
        name = base_name(path)
        output.update_progress(i, total)
        output.print_md('**[{0}/{1}] {2}**'.format(i + 1, total, name))
        start = time.time()
        try:
            outcome, detail = relinquish_one(app, path, compact, comment, output.print_md)
        except Exception as ex:
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            outcome, detail = 'Failed', first_line(ex)
        seconds = time.time() - start
        output.print_md('&nbsp;&nbsp;{0} -- {1} ({2:.0f} s)'.format(outcome, detail, seconds))
        results.append((name, outcome, detail, seconds, path))
    output.update_progress(total, total)

    # [4] REPORT
    released = len([r for r in results if r[1] == 'Released'])
    skipped = len([r for r in results if r[1] == 'Skipped'])
    failed = len([r for r in results if r[1] == 'Failed'])

    lines = ['| Model | Result | Detail | Time (s) | Path |',
             '|---|---|---|---:|---|']
    for name, outcome, detail, seconds, path in results:
        lines.append('| {0} | {1} | {2} | {3:.0f} | {4} |'.format(
            _md_cell(name), outcome, _md_cell(detail), seconds, _md_cell(path)))
    output.print_md('### Summary')
    output.print_md('\n'.join(lines))

    summary = 'Released: {0}\nSkipped: {1}\nFailed: {2}'.format(released, skipped, failed)
    if skipped or failed:
        summary += '\n\nThe pyRevit output window lists the reason for each one.'
    TaskDialog.Show('Relinquish All Mine', summary)


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
