# -*- coding: utf-8 -*-
# Check, 1.0.0.0, 25.12.2026 -- ported tool, generated from its own source; see the panel README
# Author: Islam Abohadia

__title__  = 'Check'
__author__ = 'Islam Abohadia'
__doc__ = """Look for elements on the wrong workset now.
A notice lists them: transfer, review or approve them.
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
