# -*- coding: utf-8 -*-
# HTML Window Test -- checks that a tool window can be HTML/CSS/JS (WebView2)
# Author: Omar Abdelaziz

__title__  = 'HTML Window Test'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = 19.10.2026

Opens a test window drawn in HTML/CSS/JS inside WebView2 -- the Chromium
control pyRevit 7 ships for its own output window -- instead of WPF/XAML.
It lists this model's levels and views with the OAStyles colours.

Read-only. No button writes to Revit: each one closes the window, and the
output panel reports what came back, how long the window took to open, the
bridge round-trip time and the memory the browser used.

Shift+click opens it with the browser DevTools (F12) and right-click menu.

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. "pending test" marks a
release not yet confirmed in Revit.

- [19.10.2026] pending test -- FEATURE. First release: the test window plus the shared
                          lib/bainona/webview.py (OAHtmlWindow), which needs a FULL Revit
                          restart. The same window code was run live in Revit 2023 through
                          the pyRevit agent on 19.10.2026; the button itself has not run.

_____________________________________________________________________
"""

import os
import traceback

from System.Diagnostics import Process, Stopwatch

from Autodesk.Revit.DB import (
    Element,
    ElementId,
    FilteredElementCollector,
    Level,
    View,
    ViewType,
    Viewport,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import EXEC_PARAMS
from pyrevit import script as pyscript

from bainona.webview import OAHtmlWindow, runtime_version

TOOL_VERSION = '1.0.0.0'
RUNTIME_URL = 'https://go.microsoft.com/fwlink/p/?LinkId=2124703'
WEB_DIR = os.path.join(os.path.dirname(__file__), 'web')
_VERSION_FILE = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'VERSION.md'))

output = pyscript.get_output()
uiapp = __revit__                       # noqa: F821
uidoc = uiapp.ActiveUIDocument

_SKIP_VIEW_TYPES = (ViewType.Undefined, ViewType.ProjectBrowser, ViewType.SystemBrowser,
                    ViewType.Internal, ViewType.DrawingSheet)


# =============================================================================
# HELPERS (all read-only)
# =============================================================================

def _extension_version():
    try:
        with open(_VERSION_FILE, 'r') as f:
            return f.read().strip()
    except (IOError, OSError):
        return 'unknown'


def _collect_rows(doc):
    """Levels and views as plain dicts for the page."""
    on_sheet = set(vp.ViewId.IntegerValue
                   for vp in FilteredElementCollector(doc).OfClass(Viewport))
    levels_with_plan = set()
    rows = []
    for v in FilteredElementCollector(doc).OfClass(View):
        if v.IsTemplate or v.ViewType in _SKIP_VIEW_TYPES:
            continue
        level_name = ''
        if v.GenLevel is not None:
            level_name = v.GenLevel.Name
            levels_with_plan.add(v.GenLevel.Id.IntegerValue)
        placed = v.Id.IntegerValue in on_sheet
        rows.append({'id': v.Id.IntegerValue, 'name': v.Name, 'kind': 'View',
                     'detail': str(v.ViewType), 'level': level_name,
                     'status': 'On sheet' if placed else 'Not on sheet',
                     'tone': 'ok' if placed else 'warn'})
    for lvl in FilteredElementCollector(doc).OfClass(Level):
        lvl_type = doc.GetElement(lvl.GetTypeId())
        has_plan = lvl.Id.IntegerValue in levels_with_plan
        rows.append({'id': lvl.Id.IntegerValue, 'name': lvl.Name, 'kind': 'Level',
                     'detail': Element.Name.GetValue(lvl_type) if lvl_type else '',
                     'level': lvl.Name,
                     'status': 'Has plan' if has_plan else 'No plan',
                     'tone': 'ok' if has_plan else 'err'})
    return rows


def _browser_processes(pids):
    """Which of these msedgewebview2.exe process ids are still running, and
    their private memory: (count, MB). Not WMI -- it throws on .NET 8."""
    count, private = 0, 0.0
    for pid in pids:
        try:
            proc = Process.GetProcessById(pid)
            if proc.HasExited or proc.ProcessName.lower() != 'msedgewebview2':
                continue
            count += 1
            private += proc.PrivateMemorySize64 / 1048576.0
        except Exception:
            continue                    # exited between listing and reading
    return count, round(private, 1)


def _revit_private_mb():
    proc = Process.GetCurrentProcess()
    proc.Refresh()
    return round(proc.PrivateMemorySize64 / 1048576.0, 1)


def _ms(timings, label):
    for name, ms in timings:
        if name == label:
            return ms
    return None


# =============================================================================
# MAIN
# =============================================================================

def main():
    # [1] VALIDATE
    if uidoc is None:
        TaskDialog.Show(__title__, 'Open a model first.')
        return
    doc = uidoc.Document

    runtime = runtime_version()
    if runtime is None:
        TaskDialog.Show(
            __title__,
            'This window needs the Microsoft Edge WebView2 Runtime, which was not '
            'found (or pyRevit is older than 7 and does not ship the WebView2 SDK).\n\n'
            'Install the Evergreen Runtime from:\n{0}\n\n'
            'pyRevit 7 output windows need the same runtime.'.format(RUNTIME_URL))
        return

    output.print_md('**{0} {1}** -- extension {2} -- `{3}`'.format(
        __title__, TOOL_VERSION, _extension_version(), os.path.abspath(__file__)))

    # [2] READ the model (no transaction anywhere in this tool)
    clock = Stopwatch.StartNew()
    rows = _collect_rows(doc)
    read_ms = round(clock.Elapsed.TotalMilliseconds, 1)
    modified_before = doc.IsModified
    revit_before = _revit_private_mb()

    # [3] SHOW the HTML window -- handlers only answer the page, never write
    try:
        win = OAHtmlWindow(__title__, WEB_DIR,
                           data={'model': doc.Title, 'read_ms': read_ms, 'rows': rows},
                           owner_hwnd=uiapp.MainWindowHandle,
                           revit_version=uiapp.Application.VersionNumber,
                           dev_tools=EXEC_PARAMS.config_mode)
    except Exception as ex:
        output.print_md('**[ERROR]** {0}'.format(traceback.format_exc()))
        TaskDialog.Show(__title__, 'Could not build the HTML window:\n{0}'.format(ex))
        return

    probe = {'pids': []}

    def on_ping(msg):
        win.post({'type': 'pong', 't0': msg.get('t0'), 'seq': msg.get('seq')})

    def on_measured(msg):
        probe['page'] = msg
        probe['pids'] = win.browser_process_ids()
        probe['browser_open'] = _browser_processes(probe['pids'])
        probe['revit_open'] = _revit_private_mb()
        win.run_js('window.htmlTest.toast("Python called this through ExecuteScriptAsync")',
                   lambda value: probe.__setitem__('run_js', value))

    win.on('ping', on_ping)
    win.on('measured', on_measured)
    action = win.show_dialog()

    # [4] AFTER ShowDialog(): this is where a real tool does its Revit work.
    ids = (win.result_data or {}).get('ids') or []
    picked = []
    for i in ids:
        el = doc.GetElement(ElementId(int(i)))
        picked.append((int(i), el.Name if el is not None else '(missing)',
                       el.GetType().Name if el is not None else ''))
    # No waiting here: the browser exits on its own (under 2 s on Revit 2023,
    # about 6.5 s on 2025), and a sleep would freeze Revit meanwhile.
    browser_after = _browser_processes(probe['pids'])

    # [5] REPORT
    t = win.timings
    shown, ready = _ms(t, 'show_dialog'), _ms(t, 'page_ready')
    output.print_md('### Result')
    output.print_md('- Button: **{0}** with {1} selected row(s)'.format(
        action if action else 'closed / cancelled', len(ids)))
    for i, name, cls in picked:
        output.print_md('    - `{0}` {1} ({2}) -- resolved with doc.GetElement after the window closed'.format(
            i, name, cls))
    output.print_md('- Document modified: before **{0}**, after **{1}** (no transaction was opened)'.format(
        modified_before, doc.IsModified))

    output.print_md('### Cost')
    if shown is not None and ready is not None:
        output.print_md('- Open to page ready: **{0:.0f} ms**'.format(ready - shown))
    output.print_md('- WebView2 Runtime {0}, profile `{1}`'.format(win.browser_version or runtime,
                                                                 win.profile_dir))
    if 'browser_open' in probe:
        output.print_md('- Browser while open: {0} processes, {1} MB private'.format(*probe['browser_open']))
        output.print_md('- Revit private memory: {0} MB before, {1} MB while open, {2} MB after'.format(
            revit_before, probe['revit_open'], _revit_private_mb()))
    output.print_md('- Browser right after closing: {0} of {1} processes still running '
                    '(they exit on their own within seconds)'.format(browser_after[0], len(probe['pids'])))

    output.print_md('### Bridge')
    page = probe.get('page')
    if page:
        output.print_md('- JS -> Python -> JS round trip: **{0:.1f} ms** avg, {1:.1f} ms max ({2} pings)'.format(
            page.get('rtt_avg', 0), page.get('rtt_max', 0), page.get('rtt_n', 0)))
        output.print_md('- Page size {0} x {1} CSS px at {2}x DPI'.format(
            page.get('w'), page.get('h'), page.get('dpr')))
    output.print_md('- ExecuteScriptAsync returned: `{0}`'.format(probe.get('run_js')))

    output.print_md('### Timings (ms since the window object was built)')
    output.print_md('\n'.join('- {0}: {1}'.format(label, ms) for label, ms in t))

    if win.errors:
        output.print_md('### Errors inside the window')
        for err in win.errors:
            output.print_md('```\n{0}\n```'.format(err))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
