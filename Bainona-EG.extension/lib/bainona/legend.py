# -*- coding: utf-8 -*-
# bainona/legend.py -- shared helpers for the Template legend builders
# (Annotation Legend, Symbol & Detail Catalog, Model Type Legend).
# Author: Omar Abdelaziz
#
# These tools all share the same skeleton: pick a point, collect every element
# of one kind, then draw a graphic sample + a text label cascading down the
# view, with optional multi-column wrapping. The repeated plumbing lives here.
#
# IronPython 2.7. No f-strings, no print(). All Revit writes happen inside a
# Transaction opened by the calling script.py (never inside a WPF ShowDialog).

import clr  # noqa: F401  (kept for parity with other lib modules)

from Autodesk.Revit.DB import (
    BuiltInParameter,
    ElementTypeGroup,
    FilteredElementCollector,
    TextNote,
    TextNoteType,
    UnitFormatUtils,
    UnitUtils,
    XYZ,
)
from Autodesk.Revit import Exceptions


# =============================================================================
# UNIT CONVERSION
# =============================================================================
# All tool dialogs collect distances in millimetres. We convert straight from
# mm to Revit internal units (feet) so the result is independent of the
# project's display-unit setting. Version-guarded for the 2021 API split
# (UnitTypeId / ForgeTypeId) vs. the legacy DisplayUnitType enum.

def mm_to_internal(value_mm):
    """Convert a millimetre value to Revit internal units (decimal feet)."""
    try:
        from Autodesk.Revit.DB import UnitTypeId          # 2021+
        return UnitUtils.ConvertToInternalUnits(float(value_mm), UnitTypeId.Millimeters)
    except Exception:
        from Autodesk.Revit.DB import DisplayUnitType      # pre-2021
        return UnitUtils.ConvertToInternalUnits(
            float(value_mm), DisplayUnitType.DUT_MILLIMETERS)


def length_to_display_string(doc, internal_value):
    """Format an internal length using the project's own length units, e.g.
    '250 mm' or '0' 9 3/4\"'. Used for the wall/floor build-up descriptions."""
    try:
        units = doc.GetUnits()
        try:
            from Autodesk.Revit.DB import SpecTypeId        # 2022+
            fmt = units.GetFormatOptions(SpecTypeId.Length)
        except Exception:
            from Autodesk.Revit.DB import UnitType          # pre-2022
            fmt = units.GetFormatOptions(UnitType.UT_Length)
        return UnitFormatUtils.Format(units, _spec_or_unit(fmt), internal_value, False)
    except Exception:
        # Last-resort fallback: raw feet rounded to 3 dp.
        return '{0:.3f}'.format(internal_value)


def _spec_or_unit(format_options):
    """Return the spec/unit identifier UnitFormatUtils.Format expects, across
    API versions. 2022+ takes a ForgeTypeId, older takes a UnitType enum."""
    try:
        return format_options.GetUnitTypeId()        # ForgeTypeId (2021+)
    except Exception:
        try:
            return format_options.DisplayUnits        # UnitType (pre-2021)
        except Exception:
            from Autodesk.Revit.DB import SpecTypeId
            return SpecTypeId.Length


# =============================================================================
# TEXT STYLES (the "font" picker source)
# =============================================================================
# In Revit the font face / size / bold all live on the TextNoteType, so the
# "choose a font" UX is really "choose a text style". These helpers feed the
# label-style combo box present in all three tools.

def get_text_note_types(doc):
    """Return {type name -> TextNoteType}, sorted by name when iterated via
    sorted(dict). Skips any type whose name cannot be read."""
    result = {}
    for tnt in FilteredElementCollector(doc).OfClass(TextNoteType):
        try:
            name = tnt.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM).AsString()
        except Exception:
            name = None
        if name:
            result[name] = tnt
    return result


def get_default_text_type_id(doc):
    """ElementId of the document's default TextNoteType (label fallback)."""
    return doc.GetDefaultElementTypeId(ElementTypeGroup.TextNoteType)


# =============================================================================
# VIEW SCALE
# =============================================================================

def view_scale_factor(view):
    """Return view.Scale / 100.0, guarded so a zero / missing scale never
    collapses every offset to nothing (returns 1.0 in that case)."""
    try:
        scale = float(view.Scale)
        if scale <= 0:
            return 1.0
        return scale / 100.0
    except Exception:
        return 1.0


# =============================================================================
# POINT PICKING  (call from script.py, never from inside ShowDialog)
# =============================================================================

def pick_point(uidoc, title='Pick insertion point'):
    """Prompt the user to pick a point in the active view.

    Returns an XYZ, or None if the user cancelled or the view cannot host a
    pick. A friendly alert is shown for the 'wrong view type' case (drafting
    views need a work plane; model views must be plan/section/elevation).
    """
    from pyrevit import forms
    with forms.WarningBar(title=title):
        try:
            return uidoc.Selection.PickPoint()
        except Exceptions.OperationCanceledException:
            return None
        except Exceptions.InvalidOperationException as ex:
            forms.alert(
                'Cannot pick a point on this view.\n\n'
                'Revit said: {0}\n\n'
                'If this is a Drafting View, set a work plane via '
                'Architecture > Work Plane > Set, then re-run.\n'
                'Otherwise switch to a Drafting View, Legend, Plan, '
                'Section or Elevation view.'.format(ex.Message),
                ok=True)
            return None


# =============================================================================
# LABEL PLACEMENT
# =============================================================================

def place_label(doc, view_id, point, text, type_id, gap=0.0, bold=False,
                all_caps=False):
    """Create a TextNote at point shifted right by `gap` (internal units).

    Returns the new TextNote. `bold` / `all_caps` apply formatted-text flags
    on top of whatever the chosen TextNoteType already defines.
    """
    if gap:
        point = point.Add(XYZ(gap, 0, 0))
    note = TextNote.Create(doc, view_id, point, text, type_id)
    if bold or all_caps:
        try:
            ft = note.GetFormattedText()
            if bold:
                ft.SetBoldStatus(True)
            if all_caps:
                ft.SetAllCapsStatus(True)
            note.SetFormattedText(ft)
        except Exception:
            pass
    return note


# =============================================================================
# LAYOUT CURSOR  (vertical cascade + multi-column wrapping)
# =============================================================================

class LayoutCursor(object):
    """Tracks the current placement point as rows are laid out top-to-bottom,
    wrapping into a new column once a column's accumulated drop exceeds
    `max_drop`. All distances are in internal units (feet).

    Usage::

        cur = LayoutCursor(origin, col_width=internal, max_drop=internal)
        for item in items:
            pt = cur.point          # place graphic + label at pt
            cur.advance(row_drop)   # move down; auto-wraps to next column
    """

    def __init__(self, origin, col_width, max_drop):
        self._origin   = origin
        self._x        = origin.X
        self._y        = origin.Y
        self._z        = origin.Z
        self._col_width = col_width
        self._max_drop  = max_drop if (max_drop and max_drop > 0) else None
        self._dropped   = 0.0

    @property
    def point(self):
        return XYZ(self._x, self._y, self._z)

    def advance(self, drop):
        """Move the cursor down by `drop`. If the column budget is exceeded,
        start a fresh column at the original Y."""
        self._y -= drop
        self._dropped += drop
        if self._max_drop is not None and self._dropped >= self._max_drop:
            self._x += self._col_width
            self._y = self._origin.Y
            self._dropped = 0.0


# =============================================================================
# COLLECTION HELPERS
# =============================================================================

def symbol_family_name(symbol):
    """Family name of a FamilySymbol / annotation symbol type, or '' on fail."""
    try:
        return symbol.get_Parameter(
            BuiltInParameter.SYMBOL_FAMILY_NAME_PARAM).AsString() or ''
    except Exception:
        return ''


def symbol_type_name(symbol):
    """Type name of a FamilySymbol / annotation symbol type, or '' on fail."""
    try:
        return symbol.get_Parameter(
            BuiltInParameter.SYMBOL_NAME_PARAM).AsString() or ''
    except Exception:
        return ''


def activate_symbol(symbol):
    """Activate a FamilySymbol so it can be placed (must be inside a TX)."""
    try:
        if not symbol.IsActive:
            symbol.Activate()
    except Exception:
        pass
