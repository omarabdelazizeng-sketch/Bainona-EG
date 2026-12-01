# -*- coding: utf-8 -*-
__title__  = 'Ramp\nBuilder'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.2.2.0
Date    = 14.10.2026

Builds a sloped floor as a ramp. Two ways in:

  Centreline + Width     Pick a path, give it one width and one slope. The
                         boundary is offset from the path and mitered at
                         corners.

  Boundary + Slope Path  Pick the closed outline of the ramp -- any shape, the
                         width can vary -- then pick one line per slope segment
                         along the fall. Type a slope per segment and let the
                         tool solve one of them so the ramp lands exactly on
                         the top level. This is the car-ramp case: shallow
                         transition, steep main run, shallow transition.

Cross-sections stay horizontal in both modes: elevation is a function of
distance along the ramp only.

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them. "pending test" marks a release
not yet confirmed in Revit.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe)
- [14.11.2026] pending test -- Geometry guards: roll back floor if shape points are rejected or editor unavailable; read back vertex elevations; use ProjectElevation for levels and rise; robust chaining with open-chain endpoint start and gap/branch rejection; axis continuity and collinearity checks; non-arc curve rebuild rejection; corrected inside/outside corner guard; separate post-commit report errors.
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- Report achieved rise and narrowest width, mark unmeasured width as unchecked, clarify input units, and reject invalid offsets.
- [26.08.2026] pending test -- FEATURE (was v6.0, PR #103). Boundary + Slope Path mode: build a ramp
                               from its closed outline (the width can vary) with more than one slope
                               segment and a solve-for-top-level segment. Open question: DrawPoint
                               on arc floor edges.
- [20.07.2026] 1.2.2.0 -- FIX (was v5.1, PR #98). Corners between straight legs are mitered, so a
                          right-angle turn keeps its full width and no longer cuts diagonally or
                          folds. Very sharp hairpins are capped, and a corner that cannot be built
                          is reported up front.
- [10.06.2026] 1.2.1.0 -- FIX (was v5.0). Load crash fixed by declaring UTF-8 on the source files.
- [10.05.2026] 1.2.0.0 -- FEATURE (was v5.0). Compliance report window replaces the output-panel
                          report, plus a standards toggle.
- [09.05.2026] 1.1.0.0 -- FEATURE (was v4.0). Rebuilt with curved paths, slope applied through shape
                          points (DrawPoint), and a design-standard compliance check.
- [04.05.2026] 1.0.0.0 -- Initial release (was v1.0). First release of the ramp button.

_____________________________________________________________________
"""
from bainona.ids import id_int
from bainona.transactions import commit, safe_rollback
import math
import traceback

import clr
clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')

from pyrevit import forms, script as pyscript

from System.Collections.Generic import List as NetList
from Autodesk.Revit.DB import CurveElement, CurveLoop, Floor, Line, Transaction, UnitUtils, XYZ
from Autodesk.Revit.UI import (TaskDialog, TaskDialogCommonButtons,
                               TaskDialogResult)
from Autodesk.Revit.UI.Selection import ISelectionFilter, ObjectType

_MODE_PATH     = 'Centreline + Width'
_MODE_BOUNDARY = 'Boundary + Slope Path'

# Cap on how far a mitered corner may extend, as a multiple of the offset.
# Stops a near-180 degree hairpin from throwing the boundary out to infinity.
_MITER_LIMIT = 4.0

import rb_geometry as geo
from rb_geometry import CURVE_SAMPLE_SPACING as _CURVE_SAMPLE_SPACING

# Shared pure helpers live in rb_geometry so boundary mode can use them too.
_sort_chain       = geo.sort_chain
_tessellate_curve = geo.tessellate_curve
_unit_2d          = geo.unit_2d

from boundary_window import BoundaryRampWindow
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
# PATH TESSELLATION AND OFFSET
# =============================================================================

def _corner_normal(t_in, t_out):
    """Offset direction at a vertex between two unit tangents.

    Returns a vector that is NOT unit length: it is the bisector of the two
    segment normals scaled by 1 / cos(half-turn), so that offsetting a point
    by `normal * distance` lands on the intersection of the two offset lines
    (a proper miter joint). On a straight run this collapses to the plain unit
    normal, so tessellated curves behave exactly as before.
    """
    n_in  = (-t_in[1],  t_in[0])
    n_out = (-t_out[1], t_out[0])

    m = _unit_2d(n_in[0] + n_out[0], n_in[1] + n_out[1])
    if m is None:
        # 180 degree reversal -- no miter exists, fall back to a square end.
        return n_out

    cos_half = m[0] * n_out[0] + m[1] * n_out[1]
    scale = _MITER_LIMIT if cos_half < 1e-6 else min(1.0 / cos_half, _MITER_LIMIT)
    return m[0] * scale, m[1] * scale


_find_tight_corner = geo.find_tight_corner


def _build_path_data(chain, off_l, off_r, level_z):
    """Tessellate the full path and compute per-point left/right offsets.

    Returns (path_pts, left_pts, right_pts, cum_dists, total_len, tight).
    `tight` is None, or the corner report from _find_tight_corner.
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
        return [], [], [], [], 0.0, None

    cum = [0.0]
    for i in range(1, len(raw)):
        d = math.sqrt((raw[i].X - raw[i-1].X) ** 2 + (raw[i].Y - raw[i-1].Y) ** 2)
        cum.append(cum[-1] + d)
    total_len = cum[-1]

    n = len(raw)

    # Per-point (incoming, outgoing) unit tangents. At the ends both are the
    # single adjoining segment, which gives a square start/end cap.
    seg = []
    for i in range(1, n):
        t = _unit_2d(raw[i].X - raw[i-1].X, raw[i].Y - raw[i-1].Y)
        seg.append(t or (seg[-1] if seg else (1.0, 0.0)))

    if not seg:
        seg = [(1.0, 0.0)]

    tangents = []
    for i in range(n):
        t_in  = seg[i - 1] if i > 0     else seg[0]
        t_out = seg[i]     if i < n - 1 else seg[-1]
        tangents.append((t_in, t_out))

    path_pts  = []
    left_pts  = []
    right_pts = []

    for i, pt in enumerate(raw):
        t_in, t_out = tangents[i]
        nx, ny = _corner_normal(t_in, t_out)

        path_pts.append( XYZ(pt.X,              pt.Y,              level_z))
        left_pts.append( XYZ(pt.X - nx * off_l, pt.Y - ny * off_l, level_z))
        right_pts.append(XYZ(pt.X + nx * off_r, pt.Y + ny * off_r, level_z))

    tight = _find_tight_corner(raw, tangents, off_l, off_r)

    return path_pts, left_pts, right_pts, cum, total_len, tight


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

def _draw_point(slab, xyz, level_z=None):
    """Add one slab shape point. Returns True if Revit accepted it, False if None or failed."""
    try:
        res = slab.DrawPoint(xyz)
        if res is not None:
            return True
    except AttributeError:
        try:
            res = slab.AddPoint(xyz)
            if res is not None:
                return True
        except Exception:
            pass
    except Exception:
        pass

    # If DrawPoint returned None, check if an existing vertex sits at (xyz.X, xyz.Y)
    if level_z is not None:
        try:
            for v in slab.SlabShapeVertices:
                p = v.Position
                if abs(p.X - xyz.X) < 1e-3 and abs(p.Y - xyz.Y) < 1e-3:
                    offset = xyz.Z - level_z
                    slab.ModifySubElement(v, offset)
                    return True
        except Exception:
            pass

    return False


def _verify_shape(slab, requested_points, level_z):
    """Read back the slab's shape vertices; return [(point, reason)] that did not stick.

    A vertex counts when one lies within 0.05 ft in plan and its Z matches the
    requested elevation to 0.01 ft. The Z is accepted either as an absolute
    elevation or as an offset from the unshaped slab top (level_z), so the
    check does not depend on which convention SlabShapeVertex.Position uses.
    """
    positions = []
    try:
        for v in slab.SlabShapeVertices:
            positions.append(v.Position)
    except Exception:
        pass
    bad = []
    for pt in requested_points:
        best_dz = None
        for v_pos in positions:
            if math.hypot(v_pos.X - pt.X, v_pos.Y - pt.Y) > 0.05:
                continue
            dz = min(abs(v_pos.Z - pt.Z), abs(v_pos.Z - (pt.Z - level_z)))
            if best_dz is None or dz < best_dz:
                best_dz = dz
        if best_dz is None:
            bad.append((pt, 'vertex not found on slab'))
        elif best_dz > 0.01:
            bad.append((pt, 'elevation did not stick (diff={0:.4f} ft)'.format(best_dz)))
    return bad


def _format_rejected_points_msg(rejected_points, unit, from_internal):
    """Message describing rejected shape points when floor is rolled back."""
    lines = [
        'Floor creation rolled back: {0} shape point{1} rejected by Revit.\n'
        'No flat floor was committed.\n\nRejected points:'.format(
            len(rejected_points), 's were' if len(rejected_points) > 1 else ' was')
    ]
    for pt, reason in rejected_points[:10]:
        lines.append('  • ({0:.2f}, {1:.2f}) {2}: {3}'.format(
            from_internal(pt.X), from_internal(pt.Y), unit, reason))
    if len(rejected_points) > 10:
        lines.append('  ... and {0} more.'.format(len(rejected_points) - 10))
    lines.append('\nIf the boundary has curved edges, tick "Replace curved boundary '
                 'edges with straight segments" and build it again.')
    return '\n'.join(lines)


# =============================================================================
# MODE 1: CENTRELINE + WIDTH
# =============================================================================

def _run_path_mode():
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
        base_proj = getattr(base_lv, 'ProjectElevation', getattr(base_lv, 'Elevation', 0.0))
        top_proj  = getattr(top_lv, 'ProjectElevation', getattr(top_lv, 'Elevation', 0.0))
        base_elev = base_proj + base_off
        top_elev  = top_proj  + top_off
        level_z   = base_proj

        if align == 0:
            off_l = off_r = width / 2.0
        elif align == -1:
            off_l, off_r = width, 0.0
        else:
            off_l, off_r = 0.0, width

        try:
            chain = _sort_chain(elems)
        except Exception as chain_err:
            TaskDialog.Show('Ramp Builder', str(chain_err))
            return

        path_pts, left_pts, right_pts, cum_dists, total_len, tight = \
            _build_path_data(chain, off_l, off_r, level_z)

        if not path_pts or total_len < 1e-6:
            TaskDialog.Show('Ramp Builder', 'Selected path has zero length.')
            return

        if tight is not None:
            idx, needed, avail = tight
            unit = _get_unit_label()
            TaskDialog.Show('Ramp Builder',
                'The ramp is too wide for the corner at point {0}.\n\n'
                'That corner needs {1:.0f} {3} of straight run on each side to '
                'turn without the floor boundary folding over itself, but only '
                '{2:.0f} {3} is available.\n\n'
                'Reduce the width, move the corner further from its neighbours, '
                'or use a filleted (arc) corner.'.format(
                    idx + 1, _from_internal(needed), _from_internal(avail), unit))
            return

        loop  = _build_loop(left_pts, right_pts)
        loops = NetList[CurveLoop]()
        loops.Add(loop)

        t = Transaction(doc, 'Ramp Builder')
        floor_created = False
        created_floor_id = None
        try:
            t.Start()

            floor = Floor.Create(doc, loops, type_id, level_id)
            doc.Regenerate()

            try:
                slab = floor.GetSlabShapeEditor()
            except AttributeError:
                slab = getattr(floor, 'SlabShapeEditor', None)

            if slab is None:
                safe_rollback(t)
                TaskDialog.Show('Ramp Builder',
                    'Floor creation rolled back: SlabShapeEditor is not available '
                    'for the selected floor type. No flat floor was committed.')
                return

            slab.Enable()
            doc.Regenerate()

            requested_points = []
            for path_pt, left_pt, right_pt, cum_d in \
                    zip(path_pts, left_pts, right_pts, cum_dists):
                ratio = max(0.0, min(1.0, cum_d / total_len))
                Z     = base_elev + ratio * (top_elev - base_elev)
                for pt in (path_pt, left_pt, right_pt):
                    requested_points.append(XYZ(pt.X, pt.Y, Z))

            rejected_points = []
            for pt in requested_points:
                if not _draw_point(slab, pt, level_z):
                    rejected_points.append((pt, 'DrawPoint returned null'))

            # Post-shaping verification: read back vertex elevations
            if not rejected_points:
                doc.Regenerate()
                rejected_points = _verify_shape(slab, requested_points, level_z)
            if rejected_points:
                safe_rollback(t)
                unit = _get_unit_label()
                TaskDialog.Show('Ramp Builder',
                                _format_rejected_points_msg(rejected_points, unit, _from_internal))
                return

            commit(t)
            floor_created = True
            created_floor_id = floor.Id

        except Exception as ex:
            if not floor_created:
                safe_rollback(t)
                TaskDialog.Show('Ramp Builder',
                    'Floor creation failed:\n\n{0}'.format(traceback.format_exc()))
                return

        # AFTER floor is committed -- compliance report errors only
        if floor_created and window.result_standard:
            try:
                std      = window.result_standard
                unit     = _get_unit_label()
                length_d = _from_internal(total_len)
                rise_d   = _from_internal(abs(top_elev - base_elev))
                width_d  = _from_internal(window.result_width)
                passed, results = std.check_ramp(length_d, rise_d, width_d, unit)
                RampReportWindow(std.CodeName, passed, results).ShowDialog()
            except Exception:
                TaskDialog.Show('Ramp Builder',
                    'Floor {0} was created successfully, but the compliance '
                    'report failed:\n\n{1}'.format(
                        id_int(created_floor_id), traceback.format_exc()))

    except Exception:
        TaskDialog.Show('Ramp Builder',
            'Setup failed:\n\n{0}'.format(traceback.format_exc()))


# =============================================================================
# MODE 2: BOUNDARY + SLOPE PATH
# =============================================================================

def _ask_yes_no(message):
    """Yes/No confirmation. True only on an explicit Yes."""
    return TaskDialog.Show(
        'Ramp Builder', message,
        TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No
    ) == TaskDialogResult.Yes


def _closure_message(gaps):
    unit = _get_unit_label()
    worst = max(gaps, key=lambda g: g[1])
    lines = [
        'The outline does not close: {0} gap{1} found.'.format(
            len(gaps), '' if len(gaps) == 1 else 's'),
        '',
        'The widest is {0:.1f} {1}, near x={2:.1f}, y={3:.1f} {1}.'.format(
            _from_internal(worst[1]), unit,
            _from_internal(worst[2]), _from_internal(worst[3])),
        '',
        'Join the outline up and pick it again. Gaps under {0:.0f} {1} are '
        'closed for you automatically.'.format(
            _from_internal(geo.CLOSURE_TOL), unit),
    ]
    return '\n'.join(lines)


def _run_boundary_mode():
    # [1] Both picks happen before any window opens -- PickObjects cannot run
    #     while a WPF dialog is modal.
    try:
        b_refs = uidoc.Selection.PickObjects(
            ObjectType.Element, _CurveElementFilter(),
            'Pick the closed outline of the ramp - press Finish when done')
        b_elems = [doc.GetElement(r.ElementId) for r in b_refs]
    except Exception:
        return

    if not b_elems:
        return

    try:
        a_refs = uidoc.Selection.PickObjects(
            ObjectType.Element, _CurveElementFilter(),
            'Pick the slope axis - one line per slope, end to end')
        a_elems = [doc.GetElement(r.ElementId) for r in a_refs]
    except Exception:
        return

    if not a_elems:
        return

    try:
        # [2] The outline has to close before Floor.Create will look at it.
        try:
            b_chain = _sort_chain(b_elems)
        except Exception as b_err:
            TaskDialog.Show('Ramp Builder', str(b_err))
            return

        gaps = geo.find_closure_gaps(b_chain)
        if gaps:
            TaskDialog.Show('Ramp Builder', _closure_message(gaps))
            return

        # [3] Reduce the axis to an origin, a direction and one length per slope.
        try:
            a_chain = _sort_chain(a_elems)
        except Exception as a_err:
            TaskDialog.Show('Ramp Builder', str(a_err))
            return

        origin, direction, seg_lengths, err = geo.axis_from_chain(a_chain)
        if err:
            TaskDialog.Show('Ramp Builder', err)
            return

        # [4] Settings window. No Revit writes happen inside ShowDialog.
        window = BoundaryRampWindow(doc, seg_lengths)
        window.ShowDialog()
        if window.result_action != 'create':
            return

        # The axis direction follows how the lines were drawn and picked, which
        # the user cannot see. The window lets them say which end is the base;
        # honour it by walking the axis from the other end.
        if window.result_reverse:
            total = sum(seg_lengths)
            origin = (origin[0] + direction[0] * total,
                      origin[1] + direction[1] * total)
            direction = (-direction[0], -direction[1])
            seg_lengths = list(reversed(seg_lengths))

        base_lv   = doc.GetElement(window.result_base_level_id)
        top_lv    = doc.GetElement(window.result_top_level_id)
        base_proj = getattr(base_lv, 'ProjectElevation', getattr(base_lv, 'Elevation', 0.0))
        top_proj  = getattr(top_lv, 'ProjectElevation', getattr(top_lv, 'Elevation', 0.0))
        base_elev = base_proj + window.result_base_offset
        top_elev  = top_proj  + window.result_top_offset
        level_z   = base_proj

        prof = geo.Profile(seg_lengths, window.result_slopes, base_elev,
                           clamp_outside=window.result_clamp_outside)

        # RB-6: If not polygonising, verify that all boundary curves are Lines or Arcs
        if not window.result_polygonise:
            from Autodesk.Revit.DB import Arc, Line
            for i, (elem, _flipped) in enumerate(b_chain):
                c = elem.GeometryCurve
                if not isinstance(c, (Line, Arc)):
                    TaskDialog.Show('Ramp Builder',
                        'Outline segment {0} is a {1}. Ramp Builder supports '
                        'straight lines and circular arcs only.\n\n'
                        'Tick "Replace curved boundary edges with straight segments" '
                        'or redraw the curve as an arc.'.format(
                            i + 1, type(c).__name__))
                    return

        # [5] Sample the outline, then force a point row on every slope break
        #     so Revit cannot round the crease off.
        poly = geo.boundary_points_xy(b_chain)
        if len(poly) < 3:
            TaskDialog.Show('Ramp Builder',
                'The outline did not resolve into a usable shape.')
            return

        breaks = prof.interior_breaks()
        poly = geo.insert_break_points(poly, origin, direction, breaks)
        inner, min_width = geo.collect_interior_points(
            poly, origin, direction, breaks)

        # [6] Warn when the axis does not cover the ramp.
        s_min, s_max = geo.station_range(poly, origin, direction)
        tol  = geo.CLOSURE_TOL
        unit = _get_unit_label()
        short_start = s_min < -tol
        short_end   = s_max > prof.total_length + tol
        if short_start or short_end:
            over = max(abs(min(s_min, 0.0)),
                       max(s_max - prof.total_length, 0.0))
            if window.result_clamp_outside:
                tail = ('That part will sit flat, like a landing, because you '
                        'asked to keep the ramp level past the ends of the axis.')
            else:
                tail = ('That part will keep climbing at the end slope. Tick '
                        '"Keep the ramp flat past the ends of the slope axis" '
                        'if you wanted a landing there instead.')
            if not _ask_yes_no(
                    'The slope axis is shorter than the ramp: the outline runs '
                    '{0:.2f} {1} past it.\n\n{2}\n\nBuild it anyway?'.format(
                        _from_internal(over), unit, tail)):
                return

        total_pts = len(poly) + len(inner)
        if total_pts > 4000:
            if not _ask_yes_no(
                    'This ramp needs {0} shape points, which will take a while '
                    'and may make the floor slow to work with.\n\n'
                    'Build it anyway?'.format(total_pts)):
                return

        # [7] Build.
        loop  = geo.build_boundary_loop(
            b_chain, level_z, polygonise=window.result_polygonise)
        loops = NetList[CurveLoop]()
        loops.Add(loop)

        t = Transaction(doc, 'Ramp Builder - Boundary')
        floor_created = False
        created_floor_id = None
        try:
            t.Start()

            floor = Floor.Create(doc, loops, window.result_floor_type_id,
                                 window.result_base_level_id)
            doc.Regenerate()

            try:
                slab = floor.GetSlabShapeEditor()
            except AttributeError:
                slab = getattr(floor, 'SlabShapeEditor', None)

            if slab is None:
                safe_rollback(t)
                TaskDialog.Show('Ramp Builder',
                    'Floor creation rolled back: SlabShapeEditor is not available '
                    'for the selected floor type. No flat floor was committed.')
                return

            slab.Enable()
            doc.Regenerate()

            requested_points = []
            for x, y in poly:
                z = prof.z_at(geo.station(x, y, origin, direction))
                requested_points.append(XYZ(x, y, z))
            for x, y, s in inner:
                requested_points.append(XYZ(x, y, prof.z_at(s)))

            rejected_points = []
            for pt in requested_points:
                if not _draw_point(slab, pt, level_z):
                    rejected_points.append((pt, 'DrawPoint returned null'))

            # Post-shaping verification: read back vertex elevations
            if not rejected_points:
                doc.Regenerate()
                rejected_points = _verify_shape(slab, requested_points, level_z)
            if rejected_points:
                safe_rollback(t)
                unit = _get_unit_label()
                TaskDialog.Show('Ramp Builder',
                                _format_rejected_points_msg(rejected_points, unit, _from_internal))
                return

            commit(t)
            floor_created = True
            created_floor_id = floor.Id

        except Exception:
            if not floor_created:
                safe_rollback(t)
                TaskDialog.Show('Ramp Builder', _floor_failure_message())
                return

        # AFTER floor is committed -- compliance report errors only
        if floor_created and window.result_standard:
            try:
                std = window.result_standard
                segs = [(_from_internal(L), m)
                        for L, m in zip(seg_lengths, window.result_slopes)]
                width_d = (_from_internal(min_width)
                           if min_width is not None else None)
                passed, results = std.check_ramp_profile(
                    segs, width_d, _from_internal(abs(prof.total_rise)),
                    unit)
                target_rise = top_elev - base_elev
                if abs(prof.total_rise - target_rise) > geo.EPS:
                    pyscript.get_output().print_md(
                        'Target mismatch: achieved rise {0:.2f} {1}; target '
                        'rise {2:.2f} {1}; difference {3:.2f} {1}.'.format(
                            _from_internal(prof.total_rise), unit,
                            _from_internal(target_rise),
                            _from_internal(prof.total_rise - target_rise)))
                RampReportWindow(std.CodeName, passed, results).ShowDialog()
            except Exception:
                TaskDialog.Show('Ramp Builder',
                    'Floor {0} was created successfully, but the compliance '
                    'report failed:\n\n{1}'.format(
                        id_int(created_floor_id), traceback.format_exc()))

    except Exception:
        TaskDialog.Show('Ramp Builder',
            'Setup failed:\n\n{0}'.format(traceback.format_exc()))


def _floor_failure_message():
    """Translate the usual Floor.Create rejections into plain language."""
    tb = traceback.format_exc()
    low = tb.lower()
    if 'self-intersect' in low or 'intersect' in low:
        hint = ('The outline appears to cross itself. Check for overlapping '
                'or doubled-up lines along the edge.')
    elif 'planar' in low or 'coplanar' in low:
        hint = ('The outline is not flat. Ramp Builder flattens it to the base '
                'level, so this usually means two edges sit on top of each '
                'other in plan.')
    elif 'closed' in low or 'loop' in low:
        hint = ('Revit would not accept the outline as a closed loop. Check '
                'for a doubled-up or zero-length edge.')
    else:
        hint = 'Revit rejected the outline.'
    return '{0}\n\n{1}'.format(hint, tb)


# =============================================================================
# ENTRY POINT
# =============================================================================

def main():
    """Ask how the ramp is being defined, then hand off.

    The mode has to be settled before anything is picked: each mode picks
    different things, and picking cannot happen once a WPF dialog is open.
    """
    choice = forms.CommandSwitchWindow.show(
        [_MODE_PATH, _MODE_BOUNDARY],
        message='How do you want to define this ramp?')

    if choice == _MODE_PATH:
        _run_path_mode()
    elif choice == _MODE_BOUNDARY:
        _run_boundary_mode()


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
