# -*- coding: utf-8 -*-
# bec_sheet_engine.py -- Shared Revit logic for the Bainona "Sheets" panel tools.
# Author: Omar Abdelaziz
#
# All Revit work for the Sheets-panel tools lives here. Windows stay dumb:
# script.py calls these functions AFTER ShowDialog() returns, in a proper
# Revit API context. No WPF / no UI in this module.
#
# Public API
# ----------
#   mm_to_internal(value_mm)            -- fixed-mm -> internal feet
#   internal_to_mm(value_ft)            -- internal feet -> mm
#   align_grids_to_crop(doc, views)     -- Phase A: reach-the-crop grid extents
#
# Phased build -- copy mode, pairing helper, viewport ops added in later phases.

import clr

from Autodesk.Revit.DB import (
    BuiltInCategory,
    DatumEnds,
    DatumExtentType,
    Element,
    FilteredElementCollector,
    IntersectionResultArray,
    Line,
    SetComparisonResult,
    Transaction,
    UnitTypeId,
    UnitUtils,
)

# Tolerances in internal units (feet).
_POINT_TOL = 1e-6        # dedup distance for intersection points
_LENGTH_TOL = 1e-9       # degenerate-length guard


# =============================================================================
# UNITS  (fixed-mm inputs, independent of the document's display units)
# =============================================================================
# pychilizer.units converts against the *document* display units, which is
# wrong for our UI fields that are always millimetres. These two helpers pin
# the unit to millimetres explicitly, as the spec requires.

def mm_to_internal(value_mm):
    """Convert a millimetre value to Revit internal units (feet)."""
    return UnitUtils.ConvertToInternalUnits(value_mm, UnitTypeId.Millimeters)


def internal_to_mm(value_ft):
    """Convert a Revit internal-units (feet) value to millimetres."""
    return UnitUtils.ConvertFromInternalUnits(value_ft, UnitTypeId.Millimeters)


# =============================================================================
# NAME HELPERS
# =============================================================================

def _view_name(view):
    try:
        return view.Name
    except Exception:
        return 'id {0}'.format(view.Id.IntegerValue)


def _grid_name(grid):
    # Grids are datum elements -- prefer Element.Name.GetValue per house rule.
    try:
        return Element.Name.GetValue(grid)
    except Exception:
        return 'id {0}'.format(grid.Id.IntegerValue)


# =============================================================================
# GEOMETRY HELPERS
# =============================================================================

def _annotation_crop_edges(view):
    """Return the annotation crop boundary as a list of bounded Curves, or None
    if the annotation crop is off / unavailable for this view."""
    try:
        mgr = view.GetCropRegionShapeManager()
        loop = mgr.GetAnnotationCropShape()
    except Exception:
        return None
    if loop is None:
        return None
    edges = []
    try:
        for crv in loop:
            edges.append(crv)
    except Exception:
        return None
    if not edges:
        return None
    return edges


def _contains_point(pts, p):
    for q in pts:
        if q.DistanceTo(p) < _POINT_TOL:
            return True
    return False


def _intersect_unbound_with_edges(grid_unbound, edges):
    """Intersect an unbounded grid line with each crop edge; return the distinct
    boundary XYZ points (a straight grid crossing a rectangle yields two)."""
    pts = []
    for edge in edges:
        res_ref = clr.Reference[IntersectionResultArray]()
        try:
            comparison = grid_unbound.Intersect(edge, res_ref)
        except Exception:
            continue
        if comparison != SetComparisonResult.Overlap:
            continue
        arr = res_ref.Value
        if arr is None:
            continue
        for i in range(arr.Size):
            p = arr.get_Item(i).XYZPoint
            if not _contains_point(pts, p):
                pts.append(p)
    return pts


def _farthest_pair(pts):
    """Return the two most distant points (guards against corner double-hits)."""
    best = (pts[0], pts[1])
    best_d = pts[0].DistanceTo(pts[1])
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            d = pts[i].DistanceTo(pts[j])
            if d > best_d:
                best_d = d
                best = (pts[i], pts[j])
    return best


def _align_one_grid(grid, view, edges):
    """Align a single grid's 2D extent in `view` to the crop `edges`.

    Returns (aligned_bool, reason_or_None). The new endpoints are produced by
    intersecting the grid's OWN infinite axis with the crop edges, so they lie
    on the grid axis (GOTCHA 1 -- coincidence-safe by construction).
    """
    curves = grid.GetCurvesInView(DatumExtentType.ViewSpecific, view)
    if curves is None or curves.Count == 0:
        return False, 'no curve in view'

    crv = curves[0]
    if not isinstance(crv, Line):
        return False, 'curved grid (arc/spline) -- not supported in v1'

    p0 = crv.GetEndPoint(0)
    p1 = crv.GetEndPoint(1)
    direction = p1 - p0
    if direction.GetLength() < _LENGTH_TOL:
        return False, 'degenerate grid line'
    direction = direction.Normalize()

    grid_unbound = Line.CreateUnbound(p0, direction)
    pts = _intersect_unbound_with_edges(grid_unbound, edges)
    if len(pts) < 2:
        return False, 'grid does not cross the crop region'

    a, b = _farthest_pair(pts)
    if a.DistanceTo(b) < _LENGTH_TOL:
        return False, 'crop intersection collapsed to a point'

    new_line = Line.CreateBound(a, b)

    # GOTCHA 2 -- a grid end left in Model mode is driven by the 3D extent and
    # will not respond. Force both ends to ViewSpecific before editing the 2D
    # extent in this view.
    grid.SetDatumExtentType(DatumEnds.End0, view, DatumExtentType.ViewSpecific)
    grid.SetDatumExtentType(DatumEnds.End1, view, DatumExtentType.ViewSpecific)
    grid.SetCurveInView(DatumExtentType.ViewSpecific, view, new_line)
    return True, None


# =============================================================================
# PUBLIC OP -- Phase A: reach-the-crop
# =============================================================================

def align_grids_to_crop(doc, views):
    """Align every straight grid's per-view 2D extents to each view's annotation
    crop boundary.

    views : iterable of View

    Returns a report dict:
        views_processed : int        -- views that had a crop AND grids
        grids_aligned   : int
        views_skipped   : list[(view_name, reason)]
        grids_skipped   : list[(view_name, grid_name, reason)]
        committed       : bool

    All edits run inside one transaction (one undo step). Each grid is wrapped
    in try/except -- one failure never aborts the rest, and every skip records a
    reason (never swallowed silently).
    """
    report = {
        'views_processed': 0,
        'grids_aligned': 0,
        'views_skipped': [],
        'grids_skipped': [],
        'committed': False,
    }

    t = Transaction(doc, 'Align Grids to Crop')
    try:
        t.Start()
        for view in views:
            vname = _view_name(view)

            edges = _annotation_crop_edges(view)
            if not edges:
                report['views_skipped'].append(
                    (vname, 'annotation crop is off or unavailable'))
                continue

            grids = (FilteredElementCollector(doc, view.Id)
                     .OfCategory(BuiltInCategory.OST_Grids)
                     .WhereElementIsNotElementType()
                     .ToElements())
            if not grids:
                report['views_skipped'].append((vname, 'no grids visible in view'))
                continue

            report['views_processed'] += 1
            for grid in grids:
                gname = _grid_name(grid)
                try:
                    aligned, reason = _align_one_grid(grid, view, edges)
                    if aligned:
                        report['grids_aligned'] += 1
                    else:
                        report['grids_skipped'].append((vname, gname, reason))
                except Exception as ex:
                    report['grids_skipped'].append((vname, gname, str(ex)))

        t.Commit()
        report['committed'] = True
    except Exception:
        if t.HasStarted():
            try:
                t.RollBack()
            except Exception:
                pass
        raise

    return report
