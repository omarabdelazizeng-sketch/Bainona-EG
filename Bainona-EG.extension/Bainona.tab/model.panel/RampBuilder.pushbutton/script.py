# -*- coding: ascii -*-
__title__  = 'Ramp\nBuilder'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 5.0
Date    = 10.05.2026

Creates a single sloped floor along one or more connected model lines or curves.
Supports arcs, splines, and straight lines.
Cross-sections are kept perfectly horizontal using DrawPoint per tessellated row.

TO-DO:
- Add slope input from UI
- Add width input from UI
- Add level input from UI
- Add support for walls
- Add drawing ramps from 2 unparallel lines
"""

import os
import math
import traceback

import clr
clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')

from System.Collections.Generic import List as NetList
from Autodesk.Revit.DB import CurveElement, CurveLoop, Floor, Line, Transaction, UnitUtils, XYZ
from Autodesk.Revit.UI import TaskDialog
from Autodesk.Revit.UI.Selection import ISelectionFilter, ObjectType

# Target spacing between sample points on curves (200 mm in feet).
_CURVE_SAMPLE_SPACING = 0.200 / 0.3048

lib_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'lib'))
if lib_path not in __import__('sys').path:
    __import__('sys').path.append(lib_path)

from floor_window import FloorFromLineWindow
from report_window import RampReportWindow

try:
    from Autodesk.Revit.DB import SpecTypeId
    _USE_FORGE = True
except ImportError:
    _USE_FORGE = False
    from Autodesk.Revit.DB import UnitType

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document


# =============================================================================
# UNIT HELPERS
# =============================================================================

def _from_internal(v):
    units = doc.GetUnits()
    if _USE_FORGE:
        fmt = units.GetFormatOptions(SpecTypeId.Length)
        return UnitUtils.ConvertFromInternalUnits(v, fmt.GetUnitTypeId())
    else:
        fmt = units.GetFormatOptions(UnitType.UT_Length)
        return UnitUtils.ConvertFromInternalUnits(v, fmt.DisplayUnits)


def _get_unit_label():
    units = doc.GetUnits()
    try:
        fmt = units.GetFormatOptions(SpecTypeId.Length)
        s   = fmt.GetUnitTypeId().TypeId.lower()
        if 'millimeter' in s: return 'mm'
        if 'centimeter' in s: return 'cm'
        if 'meter'      in s: return 'm'
        if 'foot' in s or 'feet' in s: return 'ft'
        if 'inch'       in s: return 'in'
        return 'm'
    except Exception:
        return 'm'


# =============================================================================
# SELECTION FILTER
# =============================================================================

class _CurveElementFilter(ISelectionFilter):
    def AllowElement(self, element):
        return isinstance(element, CurveElement)
    def AllowReference(self, reference, point):
        return False


# =============================================================================
# CHAIN SORT
# =============================================================================

def _sort_chain(elems):
    """Sort curve elements end-to-end. Returns [(elem, flipped), ...]."""
    if len(elems) <= 1:
        return [(e, False) for e in elems]

    remaining = list(elems)
    chain = [(remaining.pop(0), False)]

    while remaining:
        last_elem, last_flipped = chain[-1]
        c = last_elem.GeometryCurve
        tail = c.GetEndPoint(0) if last_flipped else c.GetEndPoint(1)

        best_i, best_d, best_flip = 0, float('inf'), False
        for i, e in enumerate(remaining):
            c2 = e.GeometryCurve
            d0 = tail.DistanceTo(c2.GetEndPoint(0))
            d1 = tail.DistanceTo(c2.GetEndPoint(1))
            if d0 < best_d:
                best_d, best_i, best_flip = d0, i, False
            if d1 < best_d:
                best_d, best_i, best_flip = d1, i, True
        chain.append((remaining.pop(best_i), best_flip))

    return chain


# =============================================================================
# CURVE SAMPLING
# =============================================================================

def _tessellate_curve(curve, spacing=_CURVE_SAMPLE_SPACING):
    """Return XYZ samples along a curve at ~spacing intervals.

    Straight lines get exactly 2 points. Curved elements use Evaluate()
    at finer intervals for smooth boundaries. Falls back to Tessellate().
    """
    try:
        from Autodesk.Revit.DB import Line as _RvtLine
        if isinstance(curve, _RvtLine):
            return [curve.GetEndPoint(0), curve.GetEndPoint(1)]
    except Exception:
        pass

    default_pts = list(curve.Tessellate())
    arc_len = sum(
        math.sqrt((default_pts[i].X - default_pts[i-1].X) ** 2 +
                  (default_pts[i].Y - default_pts[i-1].Y) ** 2)
        for i in range(1, len(default_pts))
    )

    n = max(4, int(math.ceil(arc_len / spacing)))
    pts = []
    try:
        for i in range(n + 1):
            t = float(i) / n
            pts.append(curve.Evaluate(t, True))
    except Exception:
        pts = []

    return pts if len(pts) >= 2 else default_pts


# =============================================================================
# PATH TESSELLATION AND OFFSET
# =============================================================================

def _build_path_data(chain, off_l, off_r, level_z):
    """Tessellate the full path and compute per-point left/right offsets.

    Returns (path_pts, left_pts, right_pts, cum_dists, total_len).
    All points have Z = level_z (flat boundary; slope applied via DrawPoint).
    """
    raw = []

    for elem, flipped in chain:
        tess = _tessellate_curve(elem.GeometryCurve)
        if flipped:
            tess = list(reversed(tess))
        for pt in tess:
            if raw:
                prev = raw[-1]
                if (pt.X - prev.X) ** 2 + (pt.Y - prev.Y) ** 2 < 1e-12:
                    continue
            raw.append(pt)

    if not raw:
        return [], [], [], [], 0.0

    cum = [0.0]
    for i in range(1, len(raw)):
        d = math.sqrt((raw[i].X - raw[i-1].X) ** 2 + (raw[i].Y - raw[i-1].Y) ** 2)
        cum.append(cum[-1] + d)
    total_len = cum[-1]

    path_pts  = []
    left_pts  = []
    right_pts = []
    n = len(raw)

    for i, pt in enumerate(raw):
        if i == 0:
            dx = raw[1].X - pt.X if n > 1 else 1.0
            dy = raw[1].Y - pt.Y if n > 1 else 0.0
        elif i == n - 1:
            dx = pt.X - raw[i - 1].X
            dy = pt.Y - raw[i - 1].Y
        else:
            dx = raw[i + 1].X - raw[i - 1].X
            dy = raw[i + 1].Y - raw[i - 1].Y

        L = math.sqrt(dx * dx + dy * dy)
        tx, ty = (dx / L, dy / L) if L > 1e-9 else (1.0, 0.0)
        nx, ny = -ty, tx

        path_pts.append( XYZ(pt.X,              pt.Y,              level_z))
        left_pts.append( XYZ(pt.X - nx * off_l, pt.Y - ny * off_l, level_z))
        right_pts.append(XYZ(pt.X + nx * off_r, pt.Y + ny * off_r, level_z))

    return path_pts, left_pts, right_pts, cum, total_len


# =============================================================================
# BOUNDARY LOOP
# =============================================================================

def _build_loop(left_pts, right_pts):
    """Assemble a closed CurveLoop from tessellated left/right point lists."""
    MIN_EDGE = 1e-4
    loop = CurveLoop()
    n = len(left_pts)

    def _add(a, b):
        if a.DistanceTo(b) >= MIN_EDGE:
            loop.Append(Line.CreateBound(a, b))

    _add(right_pts[0], left_pts[0])
    for i in range(n - 1):
        _add(left_pts[i], left_pts[i + 1])
    _add(left_pts[n - 1], right_pts[n - 1])
    for i in range(n - 1, 0, -1):
        _add(right_pts[i], right_pts[i - 1])

    return loop


# =============================================================================
# SLOPE APPLICATION
# =============================================================================

def _draw_point(slab, xyz):
    """Call DrawPoint (Revit 2020+), fall back to AddPoint for older API."""
    try:
        slab.DrawPoint(xyz)
    except AttributeError:
        try:
            slab.AddPoint(xyz)
        except Exception:
            pass
    except Exception:
        pass


# =============================================================================
# MAIN
# =============================================================================

def main():
    # [1] Pick path elements — window is NOT open yet (no Hide/Show needed)
    try:
        refs  = uidoc.Selection.PickObjects(
            ObjectType.Element, _CurveElementFilter(),
            'Pick ramp path lines/curves — press Finish when done')
        elems = [doc.GetElement(r.ElementId) for r in refs]
        if not elems:
            return
    except Exception:
        return

    # [2] Settings window
    window = FloorFromLineWindow(doc)
    window.ShowDialog()

    if window.result_action != 'create':
        return

    if not window.result_floor_type_id:
        TaskDialog.Show('Ramp Builder', 'No floor type selected.')
        return
    if not window.result_base_level_id or not window.result_top_level_id:
        TaskDialog.Show('Ramp Builder', 'Base or top level not selected.')
        return

    # [3] Build the single floor
    try:
        width    = window.result_width
        base_off = window.result_base_offset
        top_off  = window.result_top_offset
        align    = window.result_align
        type_id  = window.result_floor_type_id
        level_id = window.result_base_level_id

        base_lv   = doc.GetElement(level_id)
        top_lv    = doc.GetElement(window.result_top_level_id)
        base_elev = base_lv.Elevation + base_off
        top_elev  = top_lv.Elevation  + top_off
        level_z   = base_lv.Elevation

        if align == 0:
            off_l = off_r = width / 2.0
        elif align == -1:
            off_l, off_r = width, 0.0
        else:
            off_l, off_r = 0.0, width

        chain = _sort_chain(elems)

        path_pts, left_pts, right_pts, cum_dists, total_len = \
            _build_path_data(chain, off_l, off_r, level_z)

        if not path_pts or total_len < 1e-6:
            TaskDialog.Show('Ramp Builder', 'Selected path has zero length.')
            return

        loop  = _build_loop(left_pts, right_pts)
        loops = NetList[CurveLoop]()
        loops.Add(loop)

        t = Transaction(doc, 'Ramp Builder')
        try:
            t.Start()

            floor = Floor.Create(doc, loops, type_id, level_id)
            doc.Regenerate()

            try:
                slab = floor.GetSlabShapeEditor()
            except AttributeError:
                slab = getattr(floor, 'SlabShapeEditor', None)

            if slab is None:
                t.Commit()
                TaskDialog.Show('Ramp Builder',
                    'Floor created flat — SlabShapeEditor is not available '
                    'for the selected floor type.')
                return

            slab.Enable()
            doc.Regenerate()

            for path_pt, left_pt, right_pt, cum_d in \
                    zip(path_pts, left_pts, right_pts, cum_dists):
                ratio = max(0.0, min(1.0, cum_d / total_len))
                Z     = base_elev + ratio * (top_elev - base_elev)
                _draw_point(slab, XYZ(path_pt.X,  path_pt.Y,  Z))
                _draw_point(slab, XYZ(left_pt.X,  left_pt.Y,  Z))
                _draw_point(slab, XYZ(right_pt.X, right_pt.Y, Z))

            t.Commit()

            if window.result_standard:
                std      = window.result_standard
                unit     = _get_unit_label()
                length_d = _from_internal(total_len)
                rise_d   = _from_internal(abs(top_elev - base_elev))
                width_d  = _from_internal(window.result_width)
                passed, results = std.check_ramp(length_d, rise_d, width_d, unit)
                RampReportWindow(std.CodeName, passed, results).ShowDialog()

        except Exception as ex:
            if t.HasStarted():
                try:
                    t.RollBack()
                except Exception:
                    pass
            TaskDialog.Show('Ramp Builder',
                'Floor creation failed:\n\n{0}'.format(traceback.format_exc()))

    except Exception:
        TaskDialog.Show('Ramp Builder',
            'Setup failed:\n\n{0}'.format(traceback.format_exc()))


if __name__ == '__main__':
    main()
