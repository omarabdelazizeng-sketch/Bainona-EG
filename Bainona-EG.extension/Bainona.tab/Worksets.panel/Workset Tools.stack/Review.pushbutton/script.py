# -*- coding: utf-8 -*-
# Review -- ported tool, generated from its own source; see the panel README
# Author: Islam Abohadia

__title__  = 'Review'
__author__ = 'Islam Abohadia'
__doc__ = """Version = 1.0.0.0
Date    = 17.12.2026
_____________________________________________________________________
Description:

The elements on the wrong workset (red) and the ones approved to stay
(green). Opens Workset Manager on its Review page.

_____________________________________________________________________
How-To:

1. Pick a workset, or All worksets, at the top left.
2. Show finds an element in a view. Press it again for the next view.
3. Move to target puts the selected red elements on the workset of their filter.
4. Approve keeps them where they are; they are not reported again.

_____________________________________________________________________
Notes:

* Needs at least one workset filter with a target workset.

_____________________________________________________________________
Last Updates:
- [17.12.2026] pending test -- Uses the new filter rules. Button renamed to Review.
- [16.12.2026] 1.0.0.0 -- Initial release, pending test.
"""

from pyrevit import forms

import bws_manager

if __revit__.ActiveUIDocument is None:
    forms.alert('Open a model first.', exitscript=True)


def main():
    bws_manager.open_manager(__revit__, 4)


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
