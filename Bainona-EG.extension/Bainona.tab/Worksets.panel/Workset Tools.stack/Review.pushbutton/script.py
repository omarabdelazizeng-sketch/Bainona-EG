# -*- coding: utf-8 -*-
# Review, 1.1.0.0, 25.12.2026 -- ported tool, generated from its own source; see the panel README
# Author: Islam Abohadia

__title__  = 'Review'
__author__ = 'Islam Abohadia'
__doc__ = """Elements on the wrong workset, and the ones approved to stay.
Opens the Review page of the Workset Manager.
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
