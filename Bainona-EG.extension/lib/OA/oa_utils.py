# -*- coding: utf-8 -*-
"""
oa_utils.py
===========
Shared utility library for OA-Tools.
Place this file in OA-Tools.extension/lib/

All functions here are used by 2+ buttons — single-use helpers stay
in their own script.py (see Section 18 of OA-TOOLS_STANDARDS.md).

Author  : Omar Abdelaziz
Version : 1.0
"""

import os

# Absolute path to this file → used to locate sibling assets in lib/
_LIB_PATH   = os.path.dirname(os.path.abspath(__file__))
_STYLES_PATH = os.path.join(_LIB_PATH, 'OAStyles.xaml')


# =============================================================================
# UI — STYLE UTILITIES
# =============================================================================

def apply_oa_styles(window):
    """
    Merges OAStyles.xaml into the WPF Window's resource dictionary.

    Call this immediately after wpf.LoadComponent(self, ...) inside every
    OA-Tools window __init__.  After the merge:
      - All implicit styles (TextBlock, TextBox, etc.) apply automatically.
      - All DynamicResource references in the XAML resolve correctly.

    Args:
        window: the WPF Window instance (self inside the window class).
    """
    from System.Windows import ResourceDictionary
    from System          import Uri, UriKind

    rd        = ResourceDictionary()
    rd.Source = Uri(_STYLES_PATH, UriKind.Absolute)
    window.Resources.MergedDictionaries.Add(rd)


# =============================================================================
# REVIT — SHARED COLLECTOR HELPERS
# =============================================================================

def get_all_sheets(doc):
    """
    Returns all ViewSheet elements in the document, sorted by sheet number.
    Returns an empty list if none are found.
    """
    from Autodesk.Revit.DB import FilteredElementCollector, ViewSheet
    sheets = (
        FilteredElementCollector(doc)
        .OfClass(ViewSheet)
        .WhereElementIsNotElementType()
        .ToElements()
    )
    return sorted(sheets, key=lambda s: s.SheetNumber)


def get_all_levels(doc):
    """
    Returns all Level elements in the document, sorted by elevation
    (lowest first). Returns an empty list if none are found.
    """
    from Autodesk.Revit.DB import FilteredElementCollector, Level
    levels = (
        FilteredElementCollector(doc)
        .OfClass(Level)
        .WhereElementIsNotElementType()
        .ToElements()
    )
    return sorted(levels, key=lambda lvl: lvl.Elevation)


# =============================================================================
# FORMATTING HELPERS
# =============================================================================

def format_sheet_number(number):
    """
    Pads a sheet number string for consistent sorting.
    e.g. 'A-3' → 'A-003'  (up to 3-digit numeric suffix)
    Returns the original string unchanged if it cannot be parsed.
    """
    parts = number.rsplit('-', 1)
    if len(parts) == 2:
        try:
            return '{0}-{1:03d}'.format(parts[0], int(parts[1]))
        except ValueError:
            pass
    return number
