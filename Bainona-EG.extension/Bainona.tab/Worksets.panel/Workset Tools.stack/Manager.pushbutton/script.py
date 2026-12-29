# -*- coding: utf-8 -*-
# Manage, 1.0.0.0, 25.12.2026 -- ported tool, generated from its own source; see the panel README
# Author: Islam Abohadia

__title__  = 'Manage'
__author__ = 'Islam Abohadia'
__doc__ = """Worksets, claims, workset filters, review and activity in one window.
Stays open while you work.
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
