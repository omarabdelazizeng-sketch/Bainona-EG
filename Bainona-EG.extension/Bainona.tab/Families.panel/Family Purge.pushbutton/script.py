# -*- coding: utf-8 -*-
# Family Purge
# Author: Omar Abdelaziz

__title__  = 'Family Purge'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.1
Date    = 29.12.2026

_____________________________________________________________________
Description:

Find the families that make models and family files heavy, then clean
them inside or delete the unused ones.

The scan measures every family on a throwaway copy: its size now, and
its size after removing the unused content inside it (materials, nested
families, line patterns ...). Nothing in the model changes while it scans.
  - Open models stay open and are not saved.
  - Closed models are opened detached with all worksets open, read, and
    closed without saving.
  - Family files (.rfa) are opened, read, and closed without saving.
A family locked by another user, changed in central, or open in the
Family Editor is shown but never changed. Rebar shapes show their size
only: Revit does not allow cleaning them.

_____________________________________________________________________
How-To:

1. Click the button. The open models are listed, the active one ticked.
2. Click "Add files..." or "Add folder..." to include closed models or
   family files.
3. Click Scan and wait. "Stop after this family" keeps what was measured.
4. Sort by Size or Saves, filter with the chips, and tick families.
   Shift-click a tick box to tick a range; click the tick box of a
   highlighted row to tick every highlighted row; Space does the same.
5. Click Clean inside or Delete unused and confirm the list.
6. Read the result line. "Open backup folder" shows the originals.

_____________________________________________________________________
Last Updates:
- [29.12.2026] pending test -- A Revit warning no longer opens a window that stops a scan, a clean or a delete; after a clean or delete the warnings are listed. A family with one item Revit refuses to delete can be cleaned. A rounding difference in a measured volume or area no longer refuses a clean.
- [28.12.2026] pending test -- Rebar shapes show their size only: Revit refuses to load them back, and a rebar shape .rfa made the scan hang. Any Revit error in a clean or delete now rolls it back without a dialog.
- [28.12.2026] pending test -- Initial tool: scan open models, closed models and family files; measure every family before and after a trial clean on a throwaway copy; clean inside or delete unused families with a backup first.
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number.

_____________________________________________________________________
"""

import os

from pyrevit import script as pyscript

from bainona.errors import report_error
from bainona.family_purge_logic import ACT_CLEAN, ACT_DELETE, refresh_row, run_summary

from fp_family import QuietWarnings
from fp_scan import open_sources, make_sources, scan
from fp_window import FamilyPurgeWindow
from fp_progress import FamilyPurgeProgress
import fp_purge

TOOL_VERSION = '1.0.0.1'
MAX_WARNINGS = 10       # different warnings listed after a clean or delete

output = pyscript.get_output()
uiapp = __revit__   # noqa: F821
app = uiapp.Application

_LOG_STATE = {'started': False}


def log(text):
    """Print to the pyRevit output only when there is something to say."""
    if not text:
        return
    if not _LOG_STATE['started']:
        _LOG_STATE['started'] = True
        # Version and path first: the ribbon tooltip is cached and proves nothing.
        output.print_md('## Family Purge')
        output.print_md('Tool {0} &middot; Revit {1} &middot; `{2}`'.format(
            TOOL_VERSION, app.VersionNumber, os.path.abspath(__file__)))
    output.print_md(text)


def _owner_handle():
    try:
        return uiapp.MainWindowHandle
    except Exception:
        return None


def _sources_of(rows):
    """The distinct sources of the rows, in the order they first appear."""
    seen = set()
    found = []
    for row in rows:
        if id(row.Source) not in seen:
            seen.add(id(row.Source))
            found.append(row.Source)
    return found


def _log_warnings(seen):
    """Revit warnings that opened no window during a clean or delete, most frequent first."""
    found = sorted(seen.items(), key=lambda item: -item[1])
    lines = [u'- {0}: {1} ({2} times)'.format(title, text, times)
             for (title, text), times in found[:MAX_WARNINGS]]
    if len(found) > MAX_WARNINGS:
        lines.append(u'- and {0} other warnings'.format(len(found) - MAX_WARNINGS))
    if lines:
        log(u'**Revit warnings while this ran** (nothing was stopped by them):\n\n' + u'\n'.join(lines))


def _run_scan(picked, use_cache):
    progress = FamilyPurgeProgress(u'Scanning families', _owner_handle())
    progress.Show()
    try:
        with QuietWarnings(app):        # throwaway copies: their warnings mean nothing to the user
            rows, notes = scan(app, picked, progress, use_cache=use_cache, log=log)
    finally:
        progress.finish()
    return rows, u' '.join(notes)


def _run_action(action, targets, all_rows, state):
    title = u'Cleaning families' if action == ACT_CLEAN else u'Deleting unused families'
    progress = FamilyPurgeProgress(title, _owner_handle())
    progress.Show()
    try:
        with QuietWarnings(app) as quiet:
            result = fp_purge.run(app, action, _sources_of(targets), targets, progress, log) or {}
    finally:
        progress.finish()
    _log_warnings(quiet.seen)
    for row in all_rows:
        refresh_row(row)
    banner = run_summary(targets, action)['text']
    if result.get('stopped'):
        banner += u'. Stopped before the end'
    if result.get('message'):
        banner = u'{0} ({1})'.format(result['message'], banner)
    folder = result.get('backup_folder') or u''
    if folder:
        state['backup_folder'] = folder
    return banner


def main():
    uidoc = uiapp.ActiveUIDocument
    active = uidoc.Document if uidoc is not None else None
    sources = open_sources(app, active)
    rows = None
    state = {}
    banner = u''

    while True:
        # No Revit work while the window is open: it only collects the choice.
        window = FamilyPurgeWindow(sources, rows=rows, state=state, banner=banner,
                                   make_sources=lambda paths: make_sources(app, paths))
        window.ShowDialog()

        action = window.result_action
        state = dict(window.state or {})
        sources = state.get('sources') or sources
        if action is None:
            return

        if action in ('scan', 'rescan'):
            picked = list(window.result_sources or [])
            if not picked:
                continue
            try:
                rows, banner = _run_scan(picked, use_cache=(action == 'scan'))
            except Exception as ex:
                report_error('Scanning families', ex, output, __title__)
                return

        elif action in (ACT_CLEAN, ACT_DELETE):
            targets = list(window.result_rows or [])
            if not targets:
                continue
            try:
                banner = _run_action(action, targets, rows or [], state)
            except Exception as ex:
                report_error('Changing families', ex, output, __title__)
                return

        else:
            return


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
