# -*- coding: utf-8 -*-
# About -- shows extension version, Revit version, and PyRevit version
# Author: Omar Abdelaziz

__title__  = 'About'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = 14.10.2026

Shows the current extension version, Revit version, and PyRevit version.

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Correct the source-path comment and check the displayed extension version against VERSION.md.
- [25.05.2026] 1.0.0.0 -- Initial release (was v1.0). Shows the extension, Revit and pyRevit
                          versions.

_____________________________________________________________________
"""

import os

from Autodesk.Revit.UI import TaskDialog, TaskDialogCommonButtons

_REPO_URL = 'https://github.com/omarabdelazizeng-sketch/Bainona-EG'

# __file__ = .../Dev.panel/Column1.stack/About Bainona.pushbutton/script.py
# 4 levels up  →  Bainona-EG.extension/
_VERSION_FILE = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'VERSION.md')
)


# =============================================================================
# HELPERS
# =============================================================================

def _read_version():
    try:
        with open(_VERSION_FILE, 'r') as f:
            return f.read().strip()
    except Exception:
        return 'unknown'


def _get_pyrevit_version():
    try:
        from pyrevit import versionmgr
        return str(versionmgr.get_pyrevit_version())
    except Exception:
        return 'unknown'


# =============================================================================
# MAIN
# =============================================================================

def main():
    try:
        app      = __revit__.Application   # noqa: F821
        rev_ver  = app.VersionNumber
        username = app.Username
    except Exception:
        rev_ver  = 'unknown'
        username = 'unknown'

    ext_ver = _read_version()
    pvt_ver = _get_pyrevit_version()

    dlg = TaskDialog('About Bainona-EG')
    dlg.MainInstruction = 'Bainona-EG  v{0}'.format(ext_ver)
    dlg.MainContent = (
        'Revit Version  :  {0}\n'
        'PyRevit Version:  {1}\n'
        'User           :  {2}\n\n'
        'Author     :  Omar Abdelaziz\n'
        'Repository :  {3}'
    ).format(rev_ver, pvt_ver, username, _REPO_URL)
    dlg.CommonButtons = TaskDialogCommonButtons.Close
    dlg.Show()


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
