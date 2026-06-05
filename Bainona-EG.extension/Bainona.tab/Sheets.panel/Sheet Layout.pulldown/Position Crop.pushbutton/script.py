# -*- coding: utf-8 -*-
# Position Crop -- PLACEHOLDER (implemented in Phase C).
# Author: Omar Abdelaziz

__title__  = 'Position\nCrop'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 0.0 (placeholder)

Position Crop is not implemented yet -- it arrives in a later update.
"""

from Autodesk.Revit.UI import TaskDialog


def main():
    TaskDialog.Show(
        'Position Crop',
        'Coming soon.\n\n'
        'This tool will move viewport crops on sheets '
        '(centre in title block / copy from a reference sheet).')


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
