# -*- coding: utf-8 -*-
# Match Title -- PLACEHOLDER (implemented in Phase C).
# Author: Omar Abdelaziz

__title__  = 'Match\nTitle'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 0.0 (placeholder)

Match Title is not implemented yet -- it arrives in a later update.
"""

from Autodesk.Revit.UI import TaskDialog


def main():
    TaskDialog.Show(
        'Match Title',
        'Coming soon.\n\n'
        'This tool will match viewport title offsets across sheets.')


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
