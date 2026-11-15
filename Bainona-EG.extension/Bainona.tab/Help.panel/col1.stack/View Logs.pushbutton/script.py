# -*- coding: utf-8 -*-
# View Logs -- opens the Bainona-EG log folder in Explorer
# Author: Omar Abdelaziz

__title__  = 'View Logs'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = 14.10.2026

Opens the %APPDATA%\\Bainona-EG\\ folder in Windows Explorer
so you can inspect or copy errors.log.

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [25.05.2026] 1.0.0.0 -- Initial release (was v1.0). Opens the Bainona-EG log folder in Explorer.

_____________________________________________________________________
"""

import os
import subprocess

from bainona.errors import get_log_path

_LOG_DIR = os.path.dirname(get_log_path())


def main():
    if not os.path.isdir(_LOG_DIR):
        os.makedirs(_LOG_DIR)
    subprocess.Popen(['explorer', _LOG_DIR])


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
