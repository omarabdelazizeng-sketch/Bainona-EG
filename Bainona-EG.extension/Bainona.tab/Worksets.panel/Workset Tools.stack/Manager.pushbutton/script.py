# -*- coding: utf-8 -*-
# Manage -- ported tool, generated from its own source; see the panel README
# Author: Islam Abohadia

__title__  = 'Manage'
__author__ = 'Islam Abohadia'
__doc__ = """Version = 1.0.0.0
Date    = 17.12.2026
_____________________________________________________________________
Description:

Create, rename, delete, claim and check out worksets, move elements by
category, and set the rules (workset filters) that decide where new
elements go. The window stays open while you work in Revit.

_____________________________________________________________________
How-To:

1. Worksets page: select a workset, then use the buttons on the right.
2. By category page: pick a workset for a family or type, then Apply.
3. Review page: see what is on the wrong workset; move it or approve it.
4. Workset filters page: pick categories and rules or types, choose the target, Save.
5. Synchronize shares your filters, claims and approvals with the team.

_____________________________________________________________________
Notes:

* Filters, claims and approvals are stored in the model, one record per user.
* A claim never locks anything; Make editable does.
* Elements a teammate has checked out are skipped.

_____________________________________________________________________
Last Updates:
- [17.12.2026] pending test -- Filters, claims and approvals are shared with the author's own plugin. Data from earlier test versions is not read.
- [17.12.2026] pending test -- Rules offer every type parameter and the Shared Site of links. Tooltips show on greyed-out buttons. Button renamed to Manage.
- [16.12.2026] pending test -- Stays open while you work. New pages: By category, Review. Filters can match exact types. Replaces Quick Status.
- [15.12.2026] 1.0.0.0 -- Initial release, pending test.
"""

from pyrevit import forms

import bws_manager

if __revit__.ActiveUIDocument is None:
    forms.alert('Open a model first.', exitscript=True)


def main():
    bws_manager.open_manager(__revit__)


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
