# -*- coding: utf-8 -*-
# Report Bug -- shows last log entries and links to GitHub Issues
# Author: Omar Abdelaziz

__title__  = 'Report Bug'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = 14.10.2026

Opens a dialog with the last log entries and a direct link to the
GitHub Issues page so you can report a bug with full context.

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Keep only the requested tail lines in memory when reading the error log.
- [25.05.2026] 1.0.0.0 -- Initial release (was v1.0). Shows the last log entries and links to the
                          GitHub Issues page.

_____________________________________________________________________
"""

import os
import subprocess
from collections import deque

from Autodesk.Revit.UI import (
    TaskDialog,
    TaskDialogCommonButtons,
    TaskDialogCommandLinkId,
    TaskDialogResult,
)
from bainona.errors import get_log_path

_LOG_FILE   = get_log_path()
_LOG_DIR    = os.path.dirname(_LOG_FILE)
_ISSUES_URL = (
    'https://github.com/omarabdelazizeng-sketch/Bainona-EG/issues/new'
    '?labels=bug'
)


# =============================================================================
# HELPERS
# =============================================================================

def _read_last_lines(n=25):
    """Return the last n lines of errors.log as a single string."""
    try:
        if not os.path.isfile(_LOG_FILE):
            return '(no log file yet -- no errors have been recorded)'
        with open(_LOG_FILE, 'r') as f:
            lines = deque(f, maxlen=n)
        tail = ''.join(lines).strip()
        return tail if tail else '(log file is empty)'
    except Exception:
        return '(could not read log)'


def _get_revit_context():
    try:
        app = __revit__.Application   # noqa: F821
        return app.VersionNumber, app.Username
    except Exception:
        return 'unknown', 'unknown'


# =============================================================================
# MAIN
# =============================================================================

def main():
    rev_ver, username = _get_revit_context()
    log_snippet       = _read_last_lines(25)

    dlg = TaskDialog('Bainona-EG -- Report a Bug')
    dlg.MainInstruction = 'Report a bug'
    dlg.MainContent = (
        'Revit {0}  |  User: {1}\n\n'
        'Last log entries:\n'
        '{2}'
    ).format(rev_ver, username, log_snippet)

    dlg.AddCommandLink(
        TaskDialogCommandLinkId.CommandLink1,
        'Open GitHub Issues',
        'Opens the new-issue form in your browser. '
        'Copy the log lines above and paste them into the issue body.',
    )
    dlg.AddCommandLink(
        TaskDialogCommandLinkId.CommandLink2,
        'Open Log Folder',
        'Opens %APPDATA%\\Bainona-EG\\ in Explorer so you can '
        'attach the full errors.log to your report.',
    )
    dlg.CommonButtons = TaskDialogCommonButtons.Close

    result = dlg.Show()

    if result == TaskDialogResult.CommandLink1:
        subprocess.Popen(['start', '', _ISSUES_URL], shell=True)
    elif result == TaskDialogResult.CommandLink2:
        if not os.path.isdir(_LOG_DIR):
            os.makedirs(_LOG_DIR)
        subprocess.Popen(['explorer', _LOG_DIR])


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
