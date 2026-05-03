# -*- coding: ascii -*-
# ramp_logic.py -- Revit API helpers for Ramp Builder. No UI here.

import clr
clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')

import math

from System.Collections.Generic import List as NetList

from Autodesk.Revit.DB import (
    CurveArray,
    CurveElement,
    CurveLoop,
    FilteredElementCollector,
    Floor,
    FloorType,
    Line,
    Level,
    Transaction,
    UnitUtils,
    XYZ,
)
from Autodesk.Revit.UI.Selection import ISelectionFilter, ObjectType

try:
    from Autodesk.Revit.DB import SpecTypeId
    _USE_FORGE = True
except ImportError:
    _USE_FORGE = False
    from Autodesk.Revit.DB import UnitType


def _to_internal(doc, display_value):
    units = doc.GetUnits()
    if _USE_FORGE:
        fmt_opts = units.GetFormatOptions(SpecTypeId.Length)
        return UnitUtils.ConvertToInternalUnits(display_value, fmt_opts.GetUnitTypeId())
    else:
        fmt_opts = units.GetFormatOptions(UnitType.UT_Length)
        return UnitUtils.ConvertToInternalUnits(display_value, fmt_opts.DisplayUnits)


def from_internal(doc, internal_value):
    units = doc.GetUnits()
    if _USE_FORGE:
        fmt_opts = units.GetFormatOptions(SpecTypeId.Length)
        return UnitUtils.ConvertFromInternalUnits(internal_value, fmt_opts.GetUnitTypeId())
    else:
        fmt_opts = units.GetFormatOptions(UnitType.UT_Length)
        return UnitUtils.ConvertFromInternalUnits(internal_value, fmt_opts.DisplayUnits)


class _CurveElementFilter(ISelectionFilter):
    def AllowElement(self, element):
        return isinstance(element, CurveElement)

    def AllowReference(self, reference, point):
        return False


def get_floor_types(doc):
    types = list(FilteredElementCollector(doc).OfClass(FloorType).ToElements())
    return [t for t in types if t.IsValidObject]


def pick_lines(uidoc):
    try:
        refs = uidoc.Selection.PickObjects(
            ObjectType.Element,
            _CurveElementFilter(),
            'Pick ramp path lines (press Finish or Escape)'
        )
        doc = uidoc.Document
        return [doc.GetElement(r.ElementId) for r in refs]
    except Exception:
        return []


def create_ramp(doc, lines, width_display, start_elev_display, end_elev_display,
                align, floor_type_id, level_id):
    """
    Creates a sloped floor (ramp) along the first selected model line.
    align: -1=left edge, 0=center, 1=right edge (line position relative to ramp)
    Elevations and width in document display units.
    Returns (floor_element, total_length_display, error_message).
    """
    try:
        width       = _to_internal(doc, width_display)
        start_elev  = _to_internal(doc, start_elev_display)
        end_elev    = _to_internal(doc, end_elev_display)

        level   = doc.GetElement(level_id)
        level_z = level.Elevation if level else 0.0

        curve = lines[0].GeometryCurve
        p1    = curve.GetEndPoint(0)
        p2    = curve.GetEndPoint(1)

        # Direction along ramp (XY only)
        dx, dy = p2.X - p1.X, p2.Y - p1.Y
        length = math.sqrt(dx * dx + dy * dy)
        if length < 1e-6:
            return None, 0.0, 'Line has zero length.'

        dir_x, dir_y = dx / length, dy / length
        perp_x, perp_y = -dir_y, dir_x  # 90-degree left of direction

        # Alignment offsets (how much the floor extends each side of the line)
        if align == 0:       # center
            off_left  = width / 2.0
            off_right = width / 2.0
        elif align == -1:    # line is left edge
            off_left  = 0.0
            off_right = width
        else:                # line is right edge
            off_left  = width
            off_right = 0.0

        z = level_z
        c0 = XYZ(p1.X - perp_x * off_left,  p1.Y - perp_y * off_left,  z)
        c1 = XYZ(p1.X + perp_x * off_right, p1.Y + perp_y * off_right, z)
        c2 = XYZ(p2.X + perp_x * off_right, p2.Y + perp_y * off_right, z)
        c3 = XYZ(p2.X - perp_x * off_left,  p2.Y - perp_y * off_left,  z)

        curve_loop = CurveLoop()
        curve_loop.Append(Line.CreateBound(c0, c1))
        curve_loop.Append(Line.CreateBound(c1, c2))
        curve_loop.Append(Line.CreateBound(c2, c3))
        curve_loop.Append(Line.CreateBound(c3, c0))

        floor = None
        t = Transaction(doc, 'Ramp Builder -- Create Ramp')
        try:
            t.Start()

            # Build a proper .NET IList<CurveLoop> — Python list is not accepted
            curve_loop_list = NetList[CurveLoop]()
            curve_loop_list.Add(curve_loop)

            try:
                # Revit 2022+ API
                floor = Floor.Create(doc, curve_loop_list, floor_type_id, level_id)
            except Exception:
                # Pre-2022 fallback: NewFloor takes CurveArray, not CurveLoop
                ca = CurveArray()
                ca.Append(Line.CreateBound(c0, c1))
                ca.Append(Line.CreateBound(c1, c2))
                ca.Append(Line.CreateBound(c2, c3))
                ca.Append(Line.CreateBound(c3, c0))
                floor = doc.Create.NewFloor(ca, doc.GetElement(floor_type_id), level, False)

            # Regenerate before accessing SlabShapeEditor — vertices are empty otherwise
            doc.Regenerate()

            # Apply slope via SlabShapeEditor
            try:
                slab_editor = floor.GetSlabShapeEditor()
            except AttributeError:
                slab_editor = getattr(floor, 'SlabShapeEditor', None)

            if slab_editor is not None:
                slab_editor.Enable()
                doc.Regenerate()  # second regenerate needed after Enable()

                start_offset = start_elev - level_z
                end_offset   = end_elev   - level_z

                for vertex in slab_editor.SlabShapeVertices:
                    pos   = vertex.Position
                    dot   = (pos.X - p1.X) * dir_x + (pos.Y - p1.Y) * dir_y
                    ratio = max(0.0, min(1.0, dot / length))
                    slab_editor.ModifySubElement(
                        vertex,
                        start_offset + ratio * (end_offset - start_offset)
                    )

            t.Commit()

        except Exception as ex:
            if t.HasStarted():
                try:
                    t.RollBack()
                except Exception:
                    pass
            return None, 0.0, str(ex)

        length_display = from_internal(doc, length)
        return floor, length_display, ''

    except Exception as ex:
        return None, 0.0, str(ex)
