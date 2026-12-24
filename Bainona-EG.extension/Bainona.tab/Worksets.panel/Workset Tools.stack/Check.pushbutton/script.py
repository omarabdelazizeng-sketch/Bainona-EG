# -*- coding: utf-8 -*-
# Check -- ported tool, generated from its own source; see the panel README
# Author: Islam Abohadia

__title__  = 'Check'
__author__ = 'Islam Abohadia'
__doc__ = """Version = 1.0.0.0
Date    = 17.12.2026
_____________________________________________________________________
Description:

Looks for elements on the wrong workset now: the same check that runs
after you open or sync the model.

_____________________________________________________________________
How-To:

1. Click the button; a notice shows the result.
2. Expand the notice to show or transfer each element.
3. Transfer moves them all; Approve all keeps them where they are.

_____________________________________________________________________
Notes:

* When the watcher is not running, the Review page opens instead.

_____________________________________________________________________
Last Updates:
- [17.12.2026] pending test -- Uses the new filter rules. Button renamed to Check.
- [16.12.2026] 1.0.0.0 -- Initial release, pending test.
"""

from pyrevit import forms

import bws_common as common
import bws_manager

if __revit__.ActiveUIDocument is None:
    forms.alert('Open a model first.', exitscript=True)


def main():
    action = common.shared_get('CHECK_WORKSETS')
    if action is not None and common.watcher_running():
        action.Invoke()
    else:
        bws_manager.open_manager(__revit__, 4)


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
