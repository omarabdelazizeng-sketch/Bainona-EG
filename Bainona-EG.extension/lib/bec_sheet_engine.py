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
#   copy_grid_extents(...)              -- copy 2D grid extents from a reference
#   center_in_titleblock(...)           -- centre viewports in the title block
#   copy_crop_from_reference(...)       -- copy viewport position from a reference
#   match_titles_from_reference(...)    -- copy viewport title offsets
#   match_viewport_title(ref, tgt)      -- copy viewport title offset (no tx)
#   get_sheet_layout(doc, sheet)        -- read a template sheet's layout
#   place_views_on_sheet(...)           -- place views at slots / stack (no tx)
#   place_template_extras(...)          -- re-place legends + schedules (no tx)
#   duplicate_sheet(...)                -- duplicate a sheet + contents (no tx)
#   create_placeholder(...)             -- create a placeholder sheet (no tx)
#   convert_placeholder(...)            -- replace a placeholder with a real sheet (subtransaction)
#   copy_sheet_contents(...)            -- copy views / legends / schedules (no tx)

from bainona.ids import id_int, make_id
from bainona.transactions import commit, safe_rollback
import clr

from Autodesk.Revit.DB import (
    BuiltInCategory,
    DatumEnds,
    DatumExtentType,
    Element,
    ElementId,
    FilteredElementCollector,
    IntersectionResultArray,
    Line,
    ScheduleSheetInstance,
    SetComparisonResult,
    StorageType,
    SubTransaction,
    Transaction,
    UnitTypeId,
    UnitUtils,
    ViewDuplicateOption,
    Viewport,
    ViewSheet,
    ViewType,
    XYZ,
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
        return 'id {0}'.format(id_int(view.Id))


def _grid_name(grid):
    # Grids are datum elements -- prefer Element.Name.GetValue per house rule.
    try:
        return Element.Name.GetValue(grid)
    except Exception:
        return 'id {0}'.format(id_int(grid.Id))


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
# SHARED PAIRING HELPER  (reference element -> target elements)
# =============================================================================
# Generic over "reference -> targets": a candidate is eligible when its
# signature (computed by key_func) equals the reference's signature. Not
# grid-specific -- Position Crop and Match Title reuse this in Phase C with
# their own key_func (e.g. over a sheet's main viewport's view type).

def pair_targets(reference, candidates, key_func):
    """Filter `candidates` to those whose key_func signature matches `reference`.

    key_func(element) -> hashable signature.

    Returns (matched, unmatched) where:
        matched   = list of candidates with key == reference key
        unmatched = list of (candidate, reason) for the rest
    """
    ref_key = key_func(reference)
    matched = []
    unmatched = []
    for c in candidates:
        try:
            k = key_func(c)
        except Exception as ex:
            unmatched.append((c, 'eligibility check failed: {0}'.format(ex)))
            continue
        if k == ref_key:
            matched.append(c)
        else:
            unmatched.append((c, 'does not match reference type/orientation'))
    return matched, unmatched


def view_type_orientation_key(view):
    """Eligibility signature for grid-extent copy: view type + orientation.

    Plans share an orientation (look-down), so all plans of the same ViewType
    pair together; sections/elevations pair only with same-direction views.
    """
    try:
        vt = str(view.ViewType)
    except Exception:
        vt = '?'
    return (vt, _view_orientation_key(view))


def _view_orientation_key(view):
    try:
        d = view.ViewDirection
        return (round(d.X, 3), round(d.Y, 3), round(d.Z, 3))
    except Exception:
        return (0.0, 0.0, 0.0)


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

        commit(t)
        report['committed'] = True
    except Exception:
        safe_rollback(t)
        raise

    return report


# =============================================================================
# COPY MODE HELPERS  (Phase B)
# =============================================================================

def _project_point_to_line(p, origin, unit_dir):
    """Closest point on the infinite line (origin, unit_dir) to point p."""
    t = (p - origin).DotProduct(unit_dir)
    return origin + unit_dir.Multiply(t)


def _grid_curve_map(view, doc):
    """{grid_id_int: Line} for every straight grid with a 2D curve in `view`.

    Returns (curve_map, skipped) where skipped is [(grid_name, reason)] for
    grids present but unusable (curved, or no curve in this view)."""
    curve_map = {}
    skipped = []
    grids = (FilteredElementCollector(doc, view.Id)
             .OfCategory(BuiltInCategory.OST_Grids)
             .WhereElementIsNotElementType()
             .ToElements())
    for g in grids:
        gname = _grid_name(g)
        curves = g.GetCurvesInView(DatumExtentType.ViewSpecific, view)
        if curves is None or curves.Count == 0:
            skipped.append((gname, 'no curve in reference view'))
            continue
        crv = curves[0]
        if not isinstance(crv, Line):
            skipped.append((gname, 'curved grid (arc/spline) -- not supported in v1'))
            continue
        curve_map[id_int(g.Id)] = crv
    return curve_map, skipped


def _crop_size(edges):
    """Rough (sorted) bounding-box dimensions of a crop CurveLoop, or None."""
    if not edges:
        return None
    xs, ys, zs = [], [], []
    try:
        for c in edges:
            for i in (0, 1):
                p = c.GetEndPoint(i)
                xs.append(p.X)
                ys.append(p.Y)
                zs.append(p.Z)
    except Exception:
        return None
    if not xs:
        return None
    dims = [max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)]
    return tuple(sorted(round(d, 6) for d in dims))


def _crops_match(ref_edges, tv_edges, tol=1e-3):
    """True if the two annotation crops are the same size (within tol)."""
    rs = _crop_size(ref_edges)
    ts = _crop_size(tv_edges)
    if rs is None or ts is None:
        return False
    return all(abs(a - b) < tol for a, b in zip(rs, ts))


def _copy_one_grid(grid, ref_line, target_view):
    """Apply the reference grid's extent endpoints to the same grid in
    `target_view`. Endpoints are projected onto the target grid's own axis, so
    the result is coincidence-safe even across differing view planes.

    Returns (copied_bool, reason_or_None)."""
    tcurves = grid.GetCurvesInView(DatumExtentType.ViewSpecific, target_view)
    if tcurves is None or tcurves.Count == 0:
        return False, 'grid not shown in target view'
    tcrv = tcurves[0]
    if not isinstance(tcrv, Line):
        return False, 'curved grid (arc/spline) -- not supported in v1'

    a0 = tcrv.GetEndPoint(0)
    d = tcrv.GetEndPoint(1) - a0
    if d.GetLength() < _LENGTH_TOL:
        return False, 'degenerate grid line in target'
    d = d.Normalize()

    p0 = _project_point_to_line(ref_line.GetEndPoint(0), a0, d)
    p1 = _project_point_to_line(ref_line.GetEndPoint(1), a0, d)
    if p0.DistanceTo(p1) < _LENGTH_TOL:
        return False, 'copied extent collapsed to a point'

    new_line = Line.CreateBound(p0, p1)
    grid.SetDatumExtentType(DatumEnds.End0, target_view, DatumExtentType.ViewSpecific)
    grid.SetDatumExtentType(DatumEnds.End1, target_view, DatumExtentType.ViewSpecific)
    grid.SetCurveInView(DatumExtentType.ViewSpecific, target_view, new_line)
    return True, None


# =============================================================================
# PUBLIC OP -- Phase B: copy-from-reference
# =============================================================================

def copy_grid_extents(doc, reference_view, target_views, fallback_on_mismatch=True):
    """Copy each grid's per-view 2D extents from `reference_view` to every
    eligible target view.

    Eligibility (view type + orientation) is enforced via pair_targets;
    ineligible targets are reported, never edited. Because each grid is the
    same model element in every view, copied endpoints lie on the target grid's
    axis (coincidence-safe).

    Crop-mismatch guardrail: if a target's annotation crop differs in size from
    the reference's, the copied extents would not reach the target's own crop.
    Such targets are reported; when fallback_on_mismatch is True and the target
    has a usable crop, the reach-the-crop op (Phase A) is applied to that target
    instead of the copy.

    Returns a report dict:
        reference_view      : str
        targets_matched     : int
        targets_skipped     : list[(view_name, reason)]   -- ineligible
        grids_copied        : int
        grids_fallback      : int   -- reach-the-crop applied due to mismatch
        grids_skipped       : list[(view_name, grid_name, reason)]
        crop_mismatch_views : list[view_name]
        committed           : bool
    """
    report = {
        'reference_view': _view_name(reference_view),
        'targets_matched': 0,
        'targets_skipped': [],
        'grids_copied': 0,
        'grids_fallback': 0,
        'grids_skipped': [],
        'crop_mismatch_views': [],
        'committed': False,
    }

    matched, unmatched = pair_targets(
        reference_view, target_views, view_type_orientation_key)
    for v, reason in unmatched:
        report['targets_skipped'].append((_view_name(v), reason))

    if not matched:
        report['committed'] = True   # nothing to do, but not an error
        return report

    ref_curves, ref_skipped = _grid_curve_map(reference_view, doc)
    ref_name = _view_name(reference_view)
    for gname, reason in ref_skipped:
        report['grids_skipped'].append((ref_name, gname, 'reference: ' + reason))

    t = Transaction(doc, 'Copy Grid Extents')
    try:
        t.Start()
        ref_edges = _annotation_crop_edges(reference_view)

        for tv in matched:
            report['targets_matched'] += 1
            tvname = _view_name(tv)
            tv_edges = _annotation_crop_edges(tv)
            mismatch = not _crops_match(ref_edges, tv_edges)

            if mismatch and fallback_on_mismatch and tv_edges:
                # reach-the-crop fallback for this target
                report['crop_mismatch_views'].append(tvname)
                grids = (FilteredElementCollector(doc, tv.Id)
                         .OfCategory(BuiltInCategory.OST_Grids)
                         .WhereElementIsNotElementType()
                         .ToElements())
                for grid in grids:
                    gname = _grid_name(grid)
                    try:
                        ok, reason = _align_one_grid(grid, tv, tv_edges)
                        if ok:
                            report['grids_fallback'] += 1
                        else:
                            report['grids_skipped'].append((tvname, gname, reason))
                    except Exception as ex:
                        report['grids_skipped'].append((tvname, gname, str(ex)))
                continue

            if mismatch:
                # warn only -- copy anyway (no usable crop, or fallback off)
                report['crop_mismatch_views'].append(tvname)

            for grid_id, ref_line in ref_curves.items():
                grid = doc.GetElement(make_id(grid_id))
                gname = _grid_name(grid) if grid is not None else 'id {0}'.format(grid_id)
                if grid is None:
                    report['grids_skipped'].append((tvname, gname, 'grid no longer exists'))
                    continue
                try:
                    ok, reason = _copy_one_grid(grid, ref_line, tv)
                    if ok:
                        report['grids_copied'] += 1
                    else:
                        report['grids_skipped'].append((tvname, gname, reason))
                except Exception as ex:
                    report['grids_skipped'].append((tvname, gname, str(ex)))

        commit(t)
        report['committed'] = True
    except Exception:
        safe_rollback(t)
        raise

    return report


# =============================================================================
# SHEET / VIEWPORT HELPERS  (Phase C)
# =============================================================================

def _sheet_label(sheet):
    try:
        return '{0} - {1}'.format(sheet.SheetNumber, sheet.Name)
    except Exception:
        return 'id {0}'.format(id_int(sheet.Id))


def _sheet_title_block(doc, sheet):
    """Return (title_block_instance, reason). reason is set (and the instance
    None) when the sheet has zero or more than one title block."""
    tbs = (FilteredElementCollector(doc, sheet.Id)
           .OfCategory(BuiltInCategory.OST_TitleBlocks)
           .WhereElementIsNotElementType()
           .ToElements())
    if not tbs:
        return None, 'no title block on sheet'
    if len(tbs) > 1:
        return None, 'multiple title blocks on sheet'
    return tbs[0], None


def _title_block_center(title_block, sheet):
    """Centre of the title block bounding box in sheet coordinates, or None."""
    bb = title_block.get_BoundingBox(sheet)
    if bb is None:
        return None
    return (bb.Min + bb.Max).Multiply(0.5)


def _sheet_viewports(doc, sheet):
    vps = []
    for vid in sheet.GetAllViewports():
        vp = doc.GetElement(vid)
        if vp is not None:
            vps.append(vp)
    return vps


def _viewport_type(doc, viewport):
    """View-type string of the view a viewport hosts (pairing key)."""
    v = doc.GetElement(viewport.ViewId)
    try:
        return str(v.ViewType)
    except Exception:
        return None


def _label_width(viewport):
    """Rendered title width on the sheet via GetLabelOutline(), or None."""
    try:
        ol = viewport.GetLabelOutline()
        if ol is None:
            return None
        w = ol.MaximumPoint.X - ol.MinimumPoint.X
        if w < 0:
            return None
        return w
    except Exception:
        return None


# =============================================================================
# PUBLIC OP -- Position Crop (moves the VIEWPORT, not the crop region)
# =============================================================================

def center_in_titleblock(doc, sheets, offset_x_mm, offset_y_mm):
    """Centre each sheet's single viewport in its title block bounding box,
    plus an (x, y) mm offset that compensates for the title strip.

    Single-main-viewport only: sheets with zero or more than one viewport are
    skipped + reported (never stack viewports). No / multiple title blocks are
    also skipped + reported.

    Returns: {op, moved, skipped:[(sheet_label, reason)], committed}
    """
    report = {'op': 'center', 'moved': 0, 'skipped': [], 'committed': False}
    dx = mm_to_internal(offset_x_mm)
    dy = mm_to_internal(offset_y_mm)

    t = Transaction(doc, 'Position Crop -- Center in Title Block')
    try:
        t.Start()
        for sheet in sheets:
            label = _sheet_label(sheet)
            tb, reason = _sheet_title_block(doc, sheet)
            if tb is None:
                report['skipped'].append((label, reason))
                continue
            center = _title_block_center(tb, sheet)
            if center is None:
                report['skipped'].append((label, 'title block has no bounding box'))
                continue
            vps = _sheet_viewports(doc, sheet)
            if len(vps) == 0:
                report['skipped'].append((label, 'no viewport on sheet'))
                continue
            if len(vps) > 1:
                report['skipped'].append((label, 'multiple viewports -- ambiguous'))
                continue
            try:
                vps[0].SetBoxCenter(XYZ(center.X + dx, center.Y + dy, 0.0))
                report['moved'] += 1
            except Exception as ex:
                report['skipped'].append((label, str(ex)))
        commit(t)
        report['committed'] = True
    except Exception:
        safe_rollback(t)
        raise
    return report


def copy_crop_from_reference(doc, reference_sheet, target_sheets):
    """Copy the reference viewport's box centre (relative to its title block)
    onto eligible target viewports.

    Eligibility is by viewport view type via the shared pair_targets helper.
    A target is skipped + reported when it has no / multiple title blocks, or
    zero / more than one viewport of the reference's view type.

    Returns: {op, reference_sheet, moved, skipped:[(label, reason)], committed}
    """
    report = {'op': 'copy', 'reference_sheet': _sheet_label(reference_sheet),
              'moved': 0, 'skipped': [], 'committed': False}

    tb_ref, r = _sheet_title_block(doc, reference_sheet)
    if tb_ref is None:
        report['skipped'].append((report['reference_sheet'], 'reference: ' + r))
        report['committed'] = True
        return report
    ref_center = _title_block_center(tb_ref, reference_sheet)
    ref_vps = _sheet_viewports(doc, reference_sheet)
    if len(ref_vps) != 1:
        report['skipped'].append(
            (report['reference_sheet'], 'reference must have exactly one viewport'))
        report['committed'] = True
        return report
    vp_ref = ref_vps[0]
    if ref_center is None:
        report['skipped'].append(
            (report['reference_sheet'], 'reference title block has no bounding box'))
        report['committed'] = True
        return report
    ref_offset = vp_ref.GetBoxCenter() - ref_center
    key_func = lambda v: _viewport_type(doc, v)

    t = Transaction(doc, 'Position Crop -- Copy From Reference')
    try:
        t.Start()
        for sheet in target_sheets:
            label = _sheet_label(sheet)
            tb, reason = _sheet_title_block(doc, sheet)
            if tb is None:
                report['skipped'].append((label, reason))
                continue
            center = _title_block_center(tb, sheet)
            if center is None:
                report['skipped'].append((label, 'title block has no bounding box'))
                continue
            vps = _sheet_viewports(doc, sheet)
            matched, _unmatched = pair_targets(vp_ref, vps, key_func)
            if len(matched) == 0:
                report['skipped'].append((label, 'no viewport of matching type'))
                continue
            if len(matched) > 1:
                report['skipped'].append((label, 'multiple viewports of matching type'))
                continue
            try:
                matched[0].SetBoxCenter(center + ref_offset)
                report['moved'] += 1
            except Exception as ex:
                report['skipped'].append((label, str(ex)))
        commit(t)
        report['committed'] = True
    except Exception:
        safe_rollback(t)
        raise
    return report


# =============================================================================
# PUBLIC OP -- Match Title (moves the viewport TITLE offset)
# =============================================================================

def match_titles_from_reference(doc, reference_sheet, target_sheets):
    """Copy the reference viewport's LabelOffset / LabelLineLength onto every
    matching-type viewport on each target sheet.

    Horizontal length compensation (v1): the title's centreline is kept at the
    reference's relative position regardless of view-name length -- the X offset
    is shifted by half the difference between the reference's and this title's
    rendered widths (measured via GetLabelOutline()).

    Returns: {reference_sheet, titles_matched, sheets_skipped:[(label, reason)],
              committed}
    """
    report = {'reference_sheet': _sheet_label(reference_sheet),
              'titles_matched': 0, 'sheets_skipped': [], 'committed': False}

    ref_vps = _sheet_viewports(doc, reference_sheet)
    if len(ref_vps) != 1:
        report['sheets_skipped'].append(
            (report['reference_sheet'], 'reference must have exactly one viewport'))
        report['committed'] = False
        return report
    vp_ref = ref_vps[0]
    ref_offset = vp_ref.LabelOffset
    ref_len = vp_ref.LabelLineLength
    ref_width = _label_width(vp_ref)
    key_func = lambda v: _viewport_type(doc, v)

    t = Transaction(doc, 'Match Title')
    try:
        t.Start()
        for sheet in target_sheets:
            label = _sheet_label(sheet)
            vps = _sheet_viewports(doc, sheet)
            matched, _unmatched = pair_targets(vp_ref, vps, key_func)
            if not matched:
                report['sheets_skipped'].append((label, 'no viewport of matching type'))
                continue
            for vp in matched:
                try:
                    this_width = _label_width(vp)
                    if ref_width is not None and this_width is not None:
                        # keep title centreline at the reference's relative X
                        new_x = ref_offset.X + 0.5 * (ref_width - this_width)
                    else:
                        new_x = ref_offset.X
                    vp.LabelOffset = XYZ(new_x, ref_offset.Y, ref_offset.Z)
                    try:
                        vp.LabelLineLength = ref_len
                    except Exception as ex:
                        report['sheets_skipped'].append(
                            (label, 'title offset applied; label line length failed: {0}'.format(str(ex))))
                    report['titles_matched'] += 1
                except Exception as ex:
                    report['sheets_skipped'].append((label, str(ex)))
        commit(t)
        report['committed'] = True
    except Exception:
        safe_rollback(t)
        raise
    return report


# =============================================================================
# PUBLIC OP -- Sheet Creator: template layout
# =============================================================================
# Unlike the ops above, these three do NOT own a transaction: Sheet Creator
# calls them per-card inside its single bulk "create sheets" transaction.

def get_sheet_layout(doc, template_sheet):
    """Read a template sheet's layout for reuse on new sheets.

    Returns a dict (all coordinates in sheet space):
      slots     -- [XYZ] box centres of the plain (non-legend) viewports,
                   sorted in reading order (top row first, left to right)
      legends   -- [(legend_view_id_int, XYZ box centre)]
      schedules -- [(schedule_view_id_int, XYZ origin)], title-block revision
                   schedules excluded

    Read-only: safe to call outside a transaction.
    """
    slots = []
    legends = []
    for vp in _sheet_viewports(doc, template_sheet):
        view = doc.GetElement(vp.ViewId)
        if view is None:
            continue
        try:
            center = vp.GetBoxCenter()
        except Exception:
            continue
        try:
            is_legend = (view.ViewType == ViewType.Legend)
        except Exception:
            is_legend = False
        if is_legend:
            legends.append((id_int(view.Id), center))
        else:
            slots.append(center)
    slots.sort(key=lambda p: (-p.Y, p.X))

    schedules = []
    try:
        insts = (FilteredElementCollector(doc, template_sheet.Id)
                 .OfClass(ScheduleSheetInstance)
                 .ToElements())
        for inst in insts:
            try:
                if inst.IsTitleblockRevisionSchedule:
                    continue
            except Exception:
                pass
            try:
                schedules.append((id_int(inst.ScheduleId), inst.Point))
            except Exception:
                pass
    except Exception:
        pass
    return {'slots': slots, 'legends': legends, 'schedules': schedules}


# Simple two-column stack fallback (sheet feet) -- kept identical to the
# original Sheet Creator v1 layout so stack mode is unchanged.
_STACK_X0 = 0.5
_STACK_Y0 = 1.6
_STACK_DX = 1.4
_STACK_DY = 0.9
_STACK_COLS = 2


def _stack_point(index):
    col = index % _STACK_COLS
    row = index // _STACK_COLS
    return XYZ(_STACK_X0 + col * _STACK_DX, _STACK_Y0 - row * _STACK_DY, 0.0)


def place_views_on_sheet(doc, sheet, view_ids, slots=None):
    """Place views (int ids) on a sheet. With `slots`, the i-th view lands on
    the i-th slot centre; views beyond the slot count (or all of them when
    slots is None/empty) fall back to the two-column stack.

    Caller owns the transaction. Returns (placed, errors:[str]).
    """
    placed = 0
    errors = []
    slots = slots or []
    stack_i = 0
    for i, vid in enumerate(view_ids):
        view_id = make_id(vid)
        try:
            if not Viewport.CanAddViewToSheet(doc, sheet.Id, view_id):
                errors.append(
                    'view id {0} cannot be placed (already on a sheet or unsupported)'.format(vid))
                continue
            if i < len(slots):
                pt = slots[i]
            else:
                pt = _stack_point(stack_i)
            Viewport.Create(doc, sheet.Id, view_id, pt)
            placed += 1
            if i >= len(slots):
                stack_i += 1
        except Exception as ex:
            errors.append('view id {0} -- {1}'.format(vid, str(ex)))
    return placed, errors


def place_template_extras(doc, sheet, layout, keep_legends, keep_schedules):
    """Recreate a template's legends / schedules on a new sheet at the same
    positions. `layout` comes from get_sheet_layout().

    Caller owns the transaction. Returns (placed, errors:[str]).
    """
    placed = 0
    errors = []
    if keep_legends:
        for vid, center in layout.get('legends', []):
            view_id = make_id(vid)
            try:
                if Viewport.CanAddViewToSheet(doc, sheet.Id, view_id):
                    Viewport.Create(doc, sheet.Id, view_id, center)
                    placed += 1
                else:
                    errors.append('legend id {0} cannot be placed on this sheet'.format(vid))
            except Exception as ex:
                errors.append('legend id {0} -- {1}'.format(vid, str(ex)))
    if keep_schedules:
        for sid, origin in layout.get('schedules', []):
            try:
                ScheduleSheetInstance.Create(doc, sheet.Id, make_id(sid), origin)
                placed += 1
            except Exception as ex:
                errors.append('schedule id {0} -- {1}'.format(sid, str(ex)))
    return placed, errors


# =============================================================================
# PUBLIC OP -- Sheet Manager: duplicate sheet (no tx -- caller owns it)
# =============================================================================

def _copy_instance_params(src, dst, errors):
    """Copy writable instance-parameter values from one FamilyInstance to
    another (title blocks). Failures are reported per parameter, not fatal."""
    for p in src.Parameters:
        try:
            name = p.Definition.Name
        except Exception:
            continue
        try:
            if p.IsReadOnly:
                continue
            st = p.StorageType
            q = dst.LookupParameter(name)
            if q is None or q.IsReadOnly:
                continue
            if st == StorageType.String:
                v = p.AsString()
                if v is not None:
                    q.Set(v)
            elif st == StorageType.Integer:
                q.Set(p.AsInteger())
            elif st == StorageType.Double:
                q.Set(p.AsDouble())
            elif st == StorageType.ElementId:
                q.Set(p.AsElementId())
        except Exception as ex:
            errors.append(u'title block param "{0}" -- {1}'.format(name, str(ex)))


def _sheet_title_block_instances(doc, sheet):
    return list(FilteredElementCollector(doc, sheet.Id)
                .OfCategory(BuiltInCategory.OST_TitleBlocks)
                .WhereElementIsNotElementType()
                .ToElements())


def copy_sheet_contents(doc, source_sheet, target_sheet, opts):
    """Copy a sheet's placeable content onto another sheet at the same
    positions. opts (all bool): duplicate_views (View.Duplicate WithDetailing),
    keep_legends (same legend re-placed), keep_schedules (same schedule
    re-placed, revision schedules skipped).

    Shared by duplicate_sheet and convert_placeholder. Caller owns the
    transaction. Returns errors:[str]."""
    errors = []
    for vp in _sheet_viewports(doc, source_sheet):
        view = doc.GetElement(vp.ViewId)
        if view is None:
            continue
        try:
            center = vp.GetBoxCenter()
        except Exception:
            continue
        try:
            is_legend = (view.ViewType == ViewType.Legend)
        except Exception:
            is_legend = False
        if is_legend:
            if not opts.get('keep_legends'):
                continue
            try:
                if Viewport.CanAddViewToSheet(doc, target_sheet.Id, view.Id):
                    Viewport.Create(doc, target_sheet.Id, view.Id, center)
                else:
                    errors.append(u'legend "{0}" cannot be placed'.format(_view_name(view)))
            except Exception as ex:
                errors.append(u'legend "{0}" -- {1}'.format(_view_name(view), str(ex)))
        else:
            if not opts.get('duplicate_views'):
                continue
            dup_id = None
            try:
                dup_id = view.Duplicate(ViewDuplicateOption.WithDetailing)
                Viewport.Create(doc, target_sheet.Id, dup_id, center)
            except Exception as ex:
                if dup_id is not None:
                    try:
                        doc.Delete(dup_id)
                    except Exception as cleanup_ex:
                        errors.append(u'view copy id {0} cleanup failed -- {1}'.format(
                            id_int(dup_id), str(cleanup_ex)))
                errors.append(u'view "{0}" -- {1}'.format(_view_name(view), str(ex)))

    if opts.get('keep_schedules'):
        try:
            insts = (FilteredElementCollector(doc, source_sheet.Id)
                     .OfClass(ScheduleSheetInstance)
                     .ToElements())
            for inst in insts:
                try:
                    if inst.IsTitleblockRevisionSchedule:
                        continue
                except Exception as ex:
                    errors.append('could not read schedule revision status -- {0}'.format(str(ex)))
                try:
                    ScheduleSheetInstance.Create(
                        doc, target_sheet.Id, inst.ScheduleId, inst.Point)
                except Exception as ex:
                    errors.append('schedule id {0} -- {1}'.format(
                        id_int(inst.ScheduleId), str(ex)))
        except Exception as ex:
            errors.append('could not copy schedules -- {0}'.format(str(ex)))
    return errors


def duplicate_sheet(doc, source_sheet, opts, taken_numbers):
    """Duplicate `source_sheet` once (same title block type; number = source
    number de-duplicated with '*' against `taken_numbers`, which the new
    number is added to; same name).

    opts (all bool):
      duplicate_views -- View.Duplicate(WithDetailing) each plain view and
                         place the copy at the source viewport centre
      keep_legends    -- re-place the same legends at the same centres
      keep_schedules  -- re-place the same schedules (revision schedules skipped)
      copy_revisions  -- copy the additional-revision set
      copy_tb_params  -- copy title block instance parameter values

    Caller owns the transaction. Returns (new_sheet, errors:[str]).
    """
    errors = []

    tbs = _sheet_title_block_instances(doc, source_sheet)
    tb_type_id = ElementId.InvalidElementId
    if tbs:
        try:
            tb_type_id = tbs[0].GetTypeId()
        except Exception:
            pass
    new_sheet = ViewSheet.Create(doc, tb_type_id)

    num = source_sheet.SheetNumber
    guard = 0
    while num in taken_numbers and guard < 200:
        num += '*'
        guard += 1
    try:
        new_sheet.SheetNumber = num
        taken_numbers.add(num)
    except Exception as ex:
        taken_numbers.add(new_sheet.SheetNumber)
        errors.append('number -- {0}'.format(str(ex)))
    try:
        new_sheet.Name = source_sheet.Name
    except Exception as ex:
        errors.append('name -- {0}'.format(str(ex)))

    errors.extend(copy_sheet_contents(doc, source_sheet, new_sheet, opts))

    if opts.get('copy_revisions'):
        try:
            new_sheet.SetAdditionalRevisionIds(
                source_sheet.GetAdditionalRevisionIds())
        except Exception as ex:
            errors.append('revisions -- {0}'.format(str(ex)))

    if opts.get('copy_tb_params') and tbs:
        try:
            doc.Regenerate()          # make the new title block queryable
        except Exception:
            pass
        new_tbs = _sheet_title_block_instances(doc, new_sheet)
        if new_tbs:
            _copy_instance_params(tbs[0], new_tbs[0], errors)
        else:
            errors.append('title block params -- no title block on the copy')

    return new_sheet, errors


# =============================================================================
# PUBLIC OP -- placeholder sheets (caller owns the outer transaction)
# =============================================================================

def get_placeholder_sheets(doc):
    """All placeholder ViewSheets, sorted by number. Read-only."""
    sheets = (FilteredElementCollector(doc)
              .OfClass(ViewSheet)
              .ToElements())
    ph = [s for s in sheets if s.IsPlaceholder]
    return sorted(ph, key=lambda s: s.SheetNumber)


def _set_sheet_number(sheet, number, taken_numbers, errors):
    guard = 0
    num = number
    while num in taken_numbers and guard < 200:
        num += u'*'
        guard += 1
    try:
        sheet.SheetNumber = num
        taken_numbers.add(num)
    except Exception as ex:
        taken_numbers.add(sheet.SheetNumber)
        errors.append(u'number "{0}" -- {1}'.format(number, str(ex)))


def create_placeholder(doc, number, name, taken_numbers):
    """Create one placeholder sheet with the given number / name (number
    de-duplicated with '*'). Caller owns the transaction.
    Returns (placeholder, errors:[str])."""
    errors = []
    ph = ViewSheet.CreatePlaceholder(doc)
    if number:
        _set_sheet_number(ph, number, taken_numbers, errors)
    else:
        taken_numbers.add(ph.SheetNumber)
    if name:
        try:
            ph.Name = name
        except Exception as ex:
            errors.append(u'name "{0}" -- {1}'.format(name, str(ex)))
    return ph, errors


def _snapshot_writable_params(el):
    """{name: (StorageType, raw value)} for writable simple params."""
    snap = {}
    for p in el.Parameters:
        try:
            name = p.Definition.Name
            if not name or name in ('Sheet Number', 'Sheet Name'):
                continue
            if p.IsReadOnly or not p.HasValue:
                continue
            st = p.StorageType
            if st == StorageType.String:
                snap[name] = (st, p.AsString())
            elif st == StorageType.Integer:
                snap[name] = (st, p.AsInteger())
            elif st == StorageType.Double:
                snap[name] = (st, p.AsDouble())
        except Exception:
            pass
    return snap


def _restore_params(el, snap, errors):
    for name, (st, value) in snap.items():
        try:
            q = el.LookupParameter(name)
            if q is None or q.IsReadOnly or value is None:
                continue
            q.Set(value)
        except Exception as ex:
            errors.append(u'param "{0}" -- {1}'.format(name, str(ex)))


def convert_placeholder(doc, placeholder, titleblock_id, template_id, opts,
                        taken_numbers):
    """Turn a placeholder into a real sheet (SheetGen's own strategy -- there
    is no direct API conversion): snapshot number / name / simple parameter
    values, DELETE the placeholder (freeing its number), create a real sheet
    with `titleblock_id` (or no title block when None), restore everything,
    then optionally populate content from a template sheet via
    copy_sheet_contents (opts: duplicate_views / keep_legends / keep_schedules).

    Caller owns the outer transaction; each conversion uses a SubTransaction.
    Returns (new_sheet, errors:[str])."""
    sub = SubTransaction(doc)
    original_numbers = set(taken_numbers)
    try:
        sub.Start()
        errors = []
        number = placeholder.SheetNumber
        name   = placeholder.Name
        snap   = _snapshot_writable_params(placeholder)
        taken_numbers.discard(number)

        doc.Delete(placeholder.Id)

        tb = make_id(titleblock_id) if titleblock_id else ElementId.InvalidElementId
        sheet = ViewSheet.Create(doc, tb)
        _set_sheet_number(sheet, number, taken_numbers, errors)
        try:
            sheet.Name = name
        except Exception as ex:
            errors.append(u'name -- {0}'.format(str(ex)))
        _restore_params(sheet, snap, errors)

        if template_id:
            template = doc.GetElement(make_id(template_id))
            if template is not None:
                errors.extend(copy_sheet_contents(doc, template, sheet, opts))
            else:
                errors.append('template sheet unavailable -- created empty')
        commit(sub)
        return sheet, errors
    except Exception:
        safe_rollback(sub)
        taken_numbers.clear()
        taken_numbers.update(original_numbers)
        raise


def match_viewport_title(vp_ref, vp_target):
    """Copy reference viewport title offset and line length onto a target viewport.

    Does not open a transaction -- caller manages its own transaction context.
    Uses horizontal length compensation via _label_width.

    Returns:
        tuple (success: bool, message: str)
    """
    try:
        ref_offset = vp_ref.LabelOffset
        ref_len = vp_ref.LabelLineLength
        ref_width = _label_width(vp_ref)
        this_width = _label_width(vp_target)

        if ref_width is not None and this_width is not None:
            new_x = ref_offset.X + 0.5 * (ref_width - this_width)
        else:
            new_x = ref_offset.X

        vp_target.LabelOffset = XYZ(new_x, ref_offset.Y, ref_offset.Z)
        try:
            vp_target.LabelLineLength = ref_len
        except Exception as ex:
            return True, 'offset applied; line length failed: {0}'.format(str(ex))
        return True, 'matched'
    except Exception as ex:
        return False, str(ex)

