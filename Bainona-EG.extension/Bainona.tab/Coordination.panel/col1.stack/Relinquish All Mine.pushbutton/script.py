# -*- coding: utf-8 -*-
# Relinquish All Mine -- release everything you borrowed in many central models.
# Author: Omar Abdelaziz

__title__  = 'Relinquish All Mine'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = 19.11.2026

Batch "Relinquish All Mine" for workshared central models, with no project
open. Each ticked central is opened with all worksets closed, synchronized
with every relinquish option on (borrowed elements, user / standard / view /
family worksets), then closed.

Works the same way as the RelinquishAllMineTool add-in (C#, Revit 2020-2025),
written from scratch as a pyRevit tool. No Revit version is hard-coded, so it
runs in every Revit pyRevit runs in (2024, 2025, 2026, 2027).

Last Updates:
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

from Autodesk.Revit.DB import (
    DetachFromCentralOption,
    ModelPathUtils,
    OpenOptions,
    RelinquishOptions,
    SynchronizeWithCentralOptions,
    TransactWithCentralOptions,
    WorksetConfiguration,
    WorksetConfigurationOption,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from ram_files import classify, open_paths, first_line, base_name
from ram_window import RelinquishAllMineWindow

output = pyscript.get_output()

# Works with no document open (bundle.yaml: context: zero-doc), so take the
# Application, never ActiveUIDocument -- that is None on the start screen.
app = __revit__.Application   # noqa: F821

TOOL_VERSION = '1.0.0.0'


# =============================================================================
# ONE MODEL
# =============================================================================

def _open_options():
    opts = OpenOptions()
    opts.Audit = False
    # Stay attached to central -- a detached copy owns nothing to release.
    opts.DetachFromCentralOption = DetachFromCentralOption.DoNotDetach
    # Closed worksets load almost no geometry, so even big centrals open fast.
    opts.SetOpenWorksetsConfiguration(
        WorksetConfiguration(WorksetConfigurationOption.CloseAllWorksets))
    return opts


def _sync_options(compact, comment):
    relinquish = RelinquishOptions(True)          # True = everything
    relinquish.CheckedOutElements = True
    relinquish.UserWorksets = True
    relinquish.StandardWorksets = True
    relinquish.ViewWorksets = True
    relinquish.FamilyWorksets = True

    sync = SynchronizeWithCentralOptions()
    sync.SetRelinquishOptions(relinquish)
    sync.Compact = bool(compact)
    sync.SaveLocalBefore = False
    sync.SaveLocalAfter = False
    sync.Comment = comment
    return sync


def _was_open(doc, before):
    for d in before:
        try:
            if d.Equals(doc):
                return True
        except Exception:
            continue
    return False


def relinquish_one(path, compact, comment):
    """Open, sync-with-relinquish, close. Returns (outcome, detail).

    outcome is 'Released', 'Skipped' or 'Failed'.
    """
    # Re-check now: the session may have changed since the window closed.
    check = classify(path, open_paths(app))
    if not check.ready:
        return 'Skipped', check.status

    try:
        model_path = ModelPathUtils.ConvertUserVisiblePathToModelPath(path)
    except Exception as ex:
        return 'Failed', 'Invalid path: {0}'.format(first_line(ex))

    # OpenDocumentFile hands back the EXISTING document when the file is
    # already open (or loaded as a link). Closing that would throw away the
    # user's work, so remember what was open and never close it.
    before = list(app.Documents)

    try:
        doc = app.OpenDocumentFile(model_path, _open_options())
    except Exception as ex:
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return 'Failed', 'Open failed: {0}'.format(first_line(ex))

    if doc is None:
        return 'Failed', 'Revit returned no document'

    if doc.IsLinked or _was_open(doc, before):
        return 'Skipped', 'Already open in this session: left open, nothing done'

    try:
        if not doc.IsWorkshared:
            return 'Skipped', 'Not workshared'
        doc.SynchronizeWithCentral(TransactWithCentralOptions(),
                                   _sync_options(compact, comment))
        return 'Released', 'Synchronized{0}'.format(' + compacted' if compact else '')
    except Exception as ex:
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return 'Failed', 'Sync failed: {0}'.format(first_line(ex))
    finally:
        try:
            doc.Close(False)
        except Exception as ex:
            output.print_md('&nbsp;&nbsp;[WARN] Could not close {0}: {1}'.format(
                base_name(path), first_line(ex)))


# =============================================================================
# MAIN
# =============================================================================

def _md_cell(text):
    return (text or '').replace('|', '/').replace('\n', ' ')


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
            outcome, detail = relinquish_one(path, compact, comment)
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
