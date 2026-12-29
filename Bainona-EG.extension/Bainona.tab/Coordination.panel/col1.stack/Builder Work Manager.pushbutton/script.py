# -*- coding: utf-8 -*-
# Builder Work Manager -- detect MEP-vs-structural clashes and place cutting voids
# Author: Omar Abdelaziz

from __future__ import division

__title__  = 'Builder Work\nManager'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.2.0.0
Date    = 14.10.2026
_____________________________________________________________________
Description:

Detects clashes between MEP elements in a LINKED model (ducts, pipes,
cable trays, conduits, flex duct/pipe) and structural elements in the
HOST (current) document, shows them in a preview grid for review, then
places a single void family at each selected clash -- aligned to the
MEP run, sized to the MEP cross-section + clearance -- and cuts the
structural element via InstanceVoidCutUtils. Each void is numbered,
stamped with metadata, and (for wide wall openings) flagged for a
lintel. Finally builds a "Bainona - Builder Work Manager" schedule listing
every placed void.

_____________________________________________________________________
Run from the STRUCTURAL model:

Revit will not let you modify linked elements. The openings have to be
created in the file that owns the structural elements -- so load the
MEP model as a link, open the STRUCTURAL model, and run this button
from there.

_____________________________________________________________________
Void family (auto-loaded -- no pre-load needed):

On launch the tool loads one bundled Generic Model family if it is not
already in the project and pre-selects it in the dialog:
   "Bainona_Opening_Void"  -- Opening Width / Opening Height /
                              Opening Depth, plus metadata + lintel
                              shared parameters.
Drop the authored .rfa into the families/ folder beside this script
(see families/FAMILY_SPEC.md for the exact spec and the bundled
shared-parameter file).

You can still pick your OWN Generic Model family from the dialog and
override the three size parameter names. Any void family must be
non-hosted, have its origin at the CENTER of the void, and tick "Cut
with Voids When Loaded". For the size/metadata columns to populate the
schedule, the parameters must be SHARED parameters.

_____________________________________________________________________
Sizing rules:

- Rectangular MEP (rect duct, cable tray): flat clearance per side.
- Round MEP (pipe, conduit, round duct, flex): clearance looked up by
  outer-diameter band (configurable in the dialog).
- Insulation on a pipe/duct is added to the outer dimension (2x
  thickness). Internal duct lining is NOT added (it does not change the
  outer size).
- Round MEP is sized as a square box (W = H = OD + clearance) for v1; a
  true circular family is a documented v2 TODO.

_____________________________________________________________________
Openings, lintels, and the schedule:

- Each void gets Opening Mark = "{prefix}{NNN}" (3-digit, continues past
  any existing marks on a re-run), Opening Status = "Pending", and is
  stamped with Host Category / Host Name / MEP Category / MEP Size /
  Linked File.
- Wall openings whose width is at or above the lintel threshold are
  flagged Has Lintel = Yes with Lintel Width = opening width + 300 mm
  and Lintel Height = the dialog value. This is a flag-and-size only --
  no beam is modelled in v1.
- The "Bainona - Builder Work Manager" schedule is filtered to our openings
  (Opening Status not empty) and sorted by Host Name then Opening Mark.
  Re-running updates the existing schedule instead of duplicating it.

_____________________________________________________________________
Re-run safety:

Every placed void is tagged Comments = "OA_CLASH_OPENING". On a re-run
the script collects all existing tagged voids and skips any clash whose
midpoint is within ~15 mm of an existing tag. Safe to run repeatedly.

_____________________________________________________________________
Notes:

- Cable trays use their rectangular Width x Height; conduits are round.
- Flex duct/pipe direction is approximated from the run's endpoints.
- Openings are upright/orthogonal boxes (rotated only in plan to follow the
  run's heading, never tilted). Each void is sized to the bounding box of the
  run's path through the host, so sloped and vertical runs are still fully
  enclosed without tilting the family (Revit refuses to tilt instances).
- Foundations and in-place families may refuse InstanceVoidCutUtils;
  those are logged and must be cut manually.

_____________________________________________________________________
TODO:
[FEATURE] - True circular void family for round MEP (v2)
[FEATURE] - Model an actual lintel beam (v2)
[FEATURE] - Merge nearby openings into one
[FEATURE] - IFC-linked MEP support
[FEATURE] - CAD / PDF link clash sources

_____________________________________________________________________
Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight. Groups you closed stay closed.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe)
- [14.11.2026] pending test -- Sized rectangular services by their real width and height
  mapped to in-plane axes instead of a square; split multiple host crossings into separate
  openings; deduplicated clashes by host ID, position, and size; projected lintel width
  along wall direction; nearest level compares against ProjectElevation.
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- AUDIT. Field Atlas Blue theme on both windows. Un-merge in the
  preview now really changes what is placed (it used to place the merged opening anyway); an
  empty mark prefix continues numbering instead of restarting at 001; a cancelled placement
  reports how many openings were not placed; unused imports removed.
- [01.06.2026] 1.2.0.0 -- FEATURE (was v2.1). Single Bainona_Opening_Void family; tiered OD
                          clearance; insulation handling; mark numbering + metadata; lintel flag;
                          richer filtered/sorted schedule; persisted settings.
- [31.05.2026] 1.1.0.0 -- FEATURE (was v2.0). Preview grid, broader MEP, round void, schedule.
- [15.05.2026] 1.0.0.0 -- Initial release (was v1.0). Ported from the Dynamo OA_ClashOpenings node.

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

from bainona.ids import id_int, make_id
from bainona.transactions import commit, safe_rollback, CommitFailed
import math
import os
import traceback

import clr

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    Element,
    ElementId,
    FilteredElementCollector,
    FamilySource,
    FamilySymbol,
    GeometryInstance,
    IFamilyLoadOptions,
    InstanceVoidCutUtils,
    LocationCurve,
    Options,
    RevitLinkInstance,
    Solid,
    SolidCurveIntersectionOptions,
    Transaction,
    ViewDetailLevel,
    XYZ,
)
from Autodesk.Revit.DB.Electrical import CableTray, Conduit
from Autodesk.Revit.DB.Mechanical import Duct, FlexDuct, DuctInsulation
from Autodesk.Revit.DB.Plumbing import Pipe, FlexPipe, PipeInsulation
from Autodesk.Revit.DB.Structure import StructuralType
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from oa_utils import (get_all_levels, nearest_level, get_or_create_schedule,
                      iter_with_progress)
from bainona.params import set_param
from co_window import (
    LinkChoice, FamilyChoice, ClashResult,
    OA_ClashOpeningsWindow, OA_ClashResultsWindow,
)

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document

output.print_md('**[STEP 1] Imports -- OK**')


# =============================================================================
# CONFIG
# =============================================================================

# Void family instance parameters -- defaults; the three size names are
# overridable by the UI text fields. The void box is driven by these.
DEFAULT_PARAM_WIDTH  = 'Opening Width'    # local X
DEFAULT_PARAM_HEIGHT = 'Opening Height'   # local Z
DEFAULT_PARAM_DEPTH  = 'Opening Depth'    # local Y (through the host)

# Metadata + lintel parameters the tool stamps (fixed -- must match the family
# shared-parameter contract; see families/FAMILY_SPEC.md).
PARAM_MARK       = 'Opening Mark'
PARAM_STATUS     = 'Opening Status'
PARAM_HOST_CAT   = 'Host Category'
PARAM_HOST_NAME  = 'Host Name'
PARAM_MEP_CAT    = 'MEP Category'
PARAM_MEP_SIZE   = 'MEP Size'
PARAM_LINKED     = 'Linked File'
PARAM_HAS_LINTEL = 'Has Lintel'
PARAM_LINTEL_W   = 'Lintel Width'
PARAM_LINTEL_H   = 'Lintel Height'

STATUS_PENDING   = 'Pending'

# 1 inch added each side along Depth so the void always pokes through both faces
DEPTH_EXTRA_FT = 1.0 / 12.0

MM_TO_FT = 1.0 / 304.8

# Lintel bearing added to each side of the opening width (150 mm per side)
LINTEL_BEARING_FT = 300.0 * MM_TO_FT

# Tag written to each placed void's Comments parameter
COMMENTS_TAG = 'OA_CLASH_OPENING'

# Re-run skip tolerance: two voids whose midpoints are within this distance
# are considered the same clash. 0.05 ft = ~15 mm.
SKIP_TOLERANCE_FT = 0.05

# ---- Dialog fallback defaults (overridden by persisted config + user) -------
# Flat catch-all clearance applied to every MEP element unless a more specific
# rule fires (round OD band, or a per-category rectangular override).
DEFAULT_CLEARANCE_MM       = 50.0     # per side, all categories by default

# Round-MEP clearance by outer-diameter band. Each entry is (max_OD_mm, per-side
# clearance_mm); the final band uses max_OD_mm = None as the catch-all.
DEFAULT_ROUND_BANDS_MM = [
    (50.0,   25.0),
    (110.0,  40.0),
    (200.0,  50.0),
    (315.0,  65.0),
    (None,   75.0),
]

DEFAULT_MARK_PREFIX        = 'OPN-'
DEFAULT_NUMBER_START       = 1
DEFAULT_ENABLE_LINTEL      = True
DEFAULT_LINTEL_THRESHOLD_MM = 300.0
DEFAULT_LINTEL_HEIGHT_MM    = 200.0

# Merge nearby openings: combine clashes through the SAME host and of the SAME
# MEP kind whose openings sit within the gap (edge-to-edge, per axis) into one
# bounding opening. The cap prevents a cluster collapsing into an oversized
# opening (0 == no cap).
DEFAULT_ENABLE_MERGE       = True
DEFAULT_MERGE_GAP_MM       = 100.0
DEFAULT_MERGE_MAX_MM       = 1500.0

# Report schedule
SCHEDULE_NAME = u'Bainona - Builder Work Manager'

# Bundled opening family auto-loaded if missing. Drop the authored .rfa
# (see families/FAMILY_SPEC.md) into the families/ folder beside this script.
FAMILIES_DIR = os.path.join(os.path.dirname(__file__), 'families')
BUNDLED_FAMILY_NAME = 'Bainona_Opening_Void'
BUNDLED_FAMILY_FILE = 'Bainona_Opening_Void.rfa'

# MEP categories swept in the link. (class, display kind)
MEP_CLASSES = [
    (Duct,      'Duct'),        # rect or round -- resolved per element
    (Pipe,      'Pipe'),
    (CableTray, 'Cable Tray'),
    (Conduit,   'Conduit'),
    (FlexDuct,  'Flex Duct'),
    (FlexPipe,  'Flex Pipe'),
]

# Insulation classes swept in the link to grow the host outer dimension.
# DuctLining is intentionally excluded -- it is internal and does not change
# the outer size.
INSULATION_CLASSES = [PipeInsulation, DuctInsulation]

# Diameter BuiltInParameters tried in order for round MEP sections.
DIAMETER_BIPS = [
    BuiltInParameter.RBS_PIPE_DIAMETER_PARAM,
    BuiltInParameter.RBS_PIPE_OUTER_DIAMETER,
    BuiltInParameter.RBS_PIPE_INNER_DIAM_PARAM,
    BuiltInParameter.RBS_CONDUIT_DIAMETER_PARAM,
    BuiltInParameter.RBS_CURVE_DIAMETER_PARAM,
]

# Structural categories processed (host doc)
STRUCT_CATEGORIES = [
    BuiltInCategory.OST_Walls,
    BuiltInCategory.OST_Floors,
    BuiltInCategory.OST_StructuralFraming,
    BuiltInCategory.OST_StructuralColumns,
    BuiltInCategory.OST_StructuralFoundation,
]

# Host category name that supports lintels
WALL_CATEGORY_NAME = 'Walls'


# =============================================================================
# STEP 2 -- GEOMETRY HELPERS (lifted from OA_ClashOpenings_Dynamo.py)
# =============================================================================

def collect_solids(geom_obj, sink):
    """Recursively collect non-empty Solids from a geometry object."""
    if isinstance(geom_obj, Solid):
        if geom_obj.Volume > 1e-9:
            sink.append(geom_obj)
    elif isinstance(geom_obj, GeometryInstance):
        for g in geom_obj.GetInstanceGeometry():
            collect_solids(g, sink)


def get_element_solids(element):
    opts = Options()
    opts.DetailLevel = ViewDetailLevel.Fine
    opts.IncludeNonVisibleObjects = False
    opts.ComputeReferences = False
    geom = element.get_Geometry(opts)
    out = []
    if geom is None:
        return out
    for g in geom:
        collect_solids(g, out)
    return out


def find_curve_solid_intersection(curve, solids):
    """
    Returns a list of (midpoint, depth_along_curve, entry_pt, exit_pt) tuples,
    one per contiguous inside interval of the curve passing through any of the
    pre-extracted `solids`, or an empty list if no intersection. Solids are passed
    in (cached once per structural element) rather than re-extracted here.
    """
    if not solids:
        return []

    opts = SolidCurveIntersectionOptions()
    p0 = curve.GetEndPoint(0)
    p1 = curve.GetEndPoint(1)
    total_len = p0.DistanceTo(p1)
    if total_len < 1e-9:
        return []
    curve_dir = (p1 - p0).Normalize()

    intervals = []
    for solid in solids:
        try:
            result = solid.IntersectWithCurve(curve, opts)
            if result is None:
                continue
            for i in range(result.SegmentCount):
                seg = result.GetCurveSegment(i)
                a = seg.GetEndPoint(0)
                b = seg.GetEndPoint(1)
                t0 = (a - p0).DotProduct(curve_dir)
                t1 = (b - p0).DotProduct(curve_dir)
                t_s = max(0.0, min(t0, t1))
                t_e = min(total_len, max(t0, t1))
                if t_e - t_s > 1e-6:
                    intervals.append((t_s, t_e))
        except Exception:
            continue

    if not intervals:
        return []

    intervals.sort(key=lambda item: item[0])
    merged = []
    cur_s, cur_e = intervals[0]
    for s, e in intervals[1:]:
        if s <= cur_e + 1e-4:
            if e > cur_e:
                cur_e = e
        else:
            merged.append((cur_s, cur_e))
            cur_s, cur_e = s, e
    merged.append((cur_s, cur_e))

    hits = []
    for s, e in merged:
        entry = p0 + curve_dir * s
        exit_ = p0 + curve_dir * e
        mid   = (entry + exit_) * 0.5
        hits.append((mid, e - s, entry, exit_))
    return hits


def bbox_quick_reject(curve_p0, curve_p1, bbox, buffer_ft):
    """True = no chance of intersection. Cheap AABB test."""
    if bbox is None:
        return True
    bb_min = bbox.Min - XYZ(buffer_ft, buffer_ft, buffer_ft)
    bb_max = bbox.Max + XYZ(buffer_ft, buffer_ft, buffer_ft)
    if max(curve_p0.X, curve_p1.X) < bb_min.X: return True
    if min(curve_p0.X, curve_p1.X) > bb_max.X: return True
    if max(curve_p0.Y, curve_p1.Y) < bb_min.Y: return True
    if min(curve_p0.Y, curve_p1.Y) > bb_max.Y: return True
    if max(curve_p0.Z, curve_p1.Z) < bb_min.Z: return True
    if min(curve_p0.Z, curve_p1.Z) > bb_max.Z: return True
    return False


def place_void(midpoint, void_symbol):
    """
    Place an axis-aligned void at midpoint. NO rotation is applied -- the void's
    local X/Y/Z stay aligned to global X/Y/Z, and it is sized to the GLOBAL
    axis-aligned bounding box of the run's path through the host (see
    detect_clashes), so it fully encloses horizontal, sloped and vertical runs
    without ever calling ElementTransformUtils.RotateElement.

    Why no rotation at all: Revit refuses to tilt a family instance ("Can't
    rotate element into this position"), and for this family it rejected even
    in-plane (vertical-axis) rotation. Avoiding RotateElement entirely is the
    only reliable approach; an axis-aligned box is a perfectly good opening for
    round MEP (and acceptably generous for the rare diagonal rectangular run).
    """
    inst = doc.Create.NewFamilyInstance(
        midpoint, void_symbol, StructuralType.NonStructural
    )
    doc.Regenerate()
    return inst


def _try_double_param(elem, bip):
    """Read a BuiltInParameter as a positive double, or return None."""
    try:
        p = elem.get_Parameter(bip)
        if p is not None:
            v = p.AsDouble()
            if v > 1e-9:
                return v
    except Exception:
        pass
    return None


def _connector_diameter(mep_elem):
    """Extract diameter from the element's ConnectorManager (radius * 2)."""
    try:
        mgr = mep_elem.ConnectorManager
        if mgr is None:
            return None
        for conn in mgr.Connectors:
            try:
                r = conn.Radius
                if r > 1e-9:
                    return 2.0 * r
            except Exception:
                continue
    except Exception:
        pass
    return None


def _round_diameter(mep_elem):
    """
    Best-effort round-section diameter (ft) for pipes, conduits, round ducts,
    and flex runs. Tries the direct .Diameter property, then a list of
    BuiltInParameters, then the ConnectorManager radius, then a name-based
    parameter scan. Returns None if nothing positive is found.
    """
    try:
        d = float(mep_elem.Diameter)
        if d > 1e-9:
            return d
    except Exception:
        pass

    for bip in DIAMETER_BIPS:
        d = _try_double_param(mep_elem, bip)
        if d:
            return d

    d = _connector_diameter(mep_elem)
    if d:
        return d

    # Name-based search: any parameter containing "diameter" or "radius"
    try:
        for p in mep_elem.Parameters:
            try:
                pname = p.Definition.Name.lower()
                v = p.AsDouble()
                if v <= 1e-9:
                    continue
                if 'diameter' in pname:
                    return v
                if 'radius' in pname:
                    return 2.0 * v
            except Exception:
                continue
    except Exception:
        pass
    return None


def get_mep_section(mep_elem, kind):
    """
    Return (width_ft, height_ft, is_round) bare cross-section, or None if it
    cannot be derived.

      Duct       -- rectangular Width x Height, else round diameter
      Cable Tray -- rectangular Width x Height
      Pipe / Conduit / Flex Duct / Flex Pipe -- round diameter
    """
    try:
        if kind == 'Duct':
            try:
                w = float(mep_elem.Width)
                h = float(mep_elem.Height)
                if w > 1e-9 and h > 1e-9:
                    return (w, h, False)
            except Exception:
                pass
            d = _round_diameter(mep_elem)
            if d:
                return (d, d, True)

        elif kind == 'Cable Tray':
            try:
                w = float(mep_elem.Width)
                h = float(mep_elem.Height)
                if w > 1e-9 and h > 1e-9:
                    return (w, h, False)
            except Exception:
                pass

        else:
            # Pipe, Conduit, Flex Duct, Flex Pipe -- round
            d = _round_diameter(mep_elem)
            if d:
                return (d, d, True)

        # Could not derive -- log so the user can diagnose
        try:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;**[WARN]** Could not read section for '
                '{0} id {1} -- skipping'.format(kind, mep_elem.Id))
        except Exception:
            pass
        return None
    except Exception:
        return None


def get_mep_cross_section_axes(mep_elem, link_transform, mep_dir):
    """
    Returns (width_vec, height_vec) unit vectors in host model coordinates
    representing the width and height directions of the MEP element.
    """
    try:
        cm = getattr(mep_elem, 'ConnectorManager', None)
        if cm is not None:
            conns = getattr(cm, 'Connectors', None)
            if conns:
                for conn in conns:
                    cs = getattr(conn, 'CoordinateSystem', None)
                    if cs is not None:
                        bx = getattr(cs, 'BasisX', None)
                        by = getattr(cs, 'BasisY', None)
                        if bx is not None and by is not None:
                            wx = link_transform.OfVector(bx).Normalize()
                            wy = link_transform.OfVector(by).Normalize()
                            return (wx, wy)
    except Exception:
        pass
    # Fallback from mep_dir
    if abs(mep_dir.Z) < 0.99:
        w_vec = mep_dir.CrossProduct(XYZ.BasisZ).Normalize()
        h_vec = XYZ.BasisZ
    else:
        w_vec = XYZ.BasisX
        h_vec = mep_dir.CrossProduct(w_vec).Normalize()
    return (w_vec, h_vec)


def _round_clearance_for(od_mm, bands):
    """Per-side clearance (ft) for a round section of outer diameter od_mm,
    looked up against the (max_od_mm, clearance_ft) bands (catch-all last)."""
    for max_od, clr_ft in bands:
        if max_od is None or od_mm <= max_od:
            return clr_ft
    return bands[-1][1]


def _clearance_for(kind, is_round, od_mm, clearances):
    """Per-side clearance (ft). Resolution order:
      - round section  -> OD-band lookup;
      - rectangular    -> per-category override if set, else the flat Default.
    'duct' / 'other' are None when the user left the override blank."""
    if is_round:
        return _round_clearance_for(od_mm, clearances['round_bands'])
    if kind == 'Duct' and clearances.get('duct') is not None:
        return clearances['duct']
    if kind == 'Cable Tray' and clearances.get('other') is not None:
        return clearances['other']
    return clearances['default']


def _mep_size_text(w_ft, h_ft, is_round):
    """Human-readable bare MEP cross-section, e.g. '200 x 100 mm' or
    'Ø 50 mm'."""
    if is_round:
        return u'Ø {0:.0f} mm'.format(w_ft / MM_TO_FT)
    return u'{0:.0f} x {1:.0f} mm'.format(w_ft / MM_TO_FT, h_ft / MM_TO_FT)


def _host_name(se):
    """Type/name of a structural element, resolving the FamilySymbol Name
    overload ambiguity via clr.Convert(... Element)."""
    try:
        tid = se.GetTypeId()
        if tid is not None and tid != ElementId.InvalidElementId:
            te = doc.GetElement(tid)
            if te is not None:
                return clr.Convert(te, Element).Name
    except Exception:
        pass
    try:
        return clr.Convert(se, Element).Name
    except Exception:
        return '?'


# =============================================================================
# STEP 3 -- DATA COLLECTION (read-only, runs before ShowDialog)
# =============================================================================

def _list_mep_link_instances():
    """
    Returns a list of LinkChoice for every loaded RevitLinkInstance that
    contains at least one element of any swept MEP category.
    """
    out = []
    all_links = (FilteredElementCollector(doc)
                 .OfClass(RevitLinkInstance)
                 .ToElements())
    for inst in all_links:
        try:
            link_doc = inst.GetLinkDocument()
        except Exception:
            link_doc = None
        if link_doc is None:
            continue  # link not loaded

        has_mep = False
        for cls, _kind in MEP_CLASSES:
            try:
                if (FilteredElementCollector(link_doc)
                        .OfClass(cls)
                        .WhereElementIsNotElementType()
                        .FirstElement() is not None):
                    has_mep = True
                    break
            except Exception:
                continue
        if not has_mep:
            continue

        try:
            name = inst.Name
        except Exception:
            name = 'Link id {0}'.format(id_int(inst.Id))
        out.append(LinkChoice(name, id_int(inst.Id)))

    out.sort(key=lambda c: c.Name.lower())
    return out


def _symbol_type_name(sym):
    """
    Returns the FamilySymbol's type name.

    In IronPython 2.7, `sym.Name` on a FamilySymbol raises 'Ambiguous match
    found' because Element.Name overloads with another Name in the inheritance
    chain. clr.Convert casts the instance back to Element so the property
    resolves unambiguously -- this is the canonical pyRevit workaround.
    """
    try:
        return clr.Convert(sym, Element).Name
    except Exception:
        try:
            p = sym.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
            if p is not None:
                return p.AsString() or '<unnamed>'
        except Exception:
            pass
        return '<unnamed>'


def _find_symbol_id_by_family(family_name):
    """First Generic Model FamilySymbol id for a given family name, or None."""
    syms = (FilteredElementCollector(doc)
            .OfClass(FamilySymbol)
            .OfCategory(BuiltInCategory.OST_GenericModel)
            .ToElements())
    for s in syms:
        try:
            if s.Family and s.Family.Name == family_name:
                return id_int(s.Id)
        except Exception:
            continue
    return None


class _OverwriteLoadOptions(IFamilyLoadOptions):
    """Always overwrite the in-project family with the file being loaded, so a
    re-authored bundled family takes effect on the next run without the user
    having to do a manual Load Family -> Overwrite."""
    def OnFamilyFound(self, familyInUse, overwriteParameterValues):
        overwriteParameterValues.Value = True
        return True

    def OnSharedFamilyFound(self, sharedFamily, familyInUse, source,
                            overwriteParameterValues):
        source.Value = FamilySource.Family
        overwriteParameterValues.Value = True
        return True


def _ensure_bundled_family():
    """
    Load -- and FORCE-RELOAD -- the bundled Bainona_Opening_Void family from the
    families/ folder so the latest authored version is always the one used. A
    re-authored .rfa therefore takes effect on the next run with no manual Load
    Family step (this is what previously caused "I updated the family but nothing
    changed"). Returns the FamilySymbol id to pre-select, or None.

    A missing .rfa falls back to whatever copy is already in the project (or to
    other loaded Generic Model families). LoadFamily is a Revit write, so this
    runs in its own transaction in script.py (never inside ShowDialog).
    """
    path = os.path.join(FAMILIES_DIR, BUNDLED_FAMILY_FILE)
    if not os.path.exists(path):
        return _find_symbol_id_by_family(BUNDLED_FAMILY_NAME)

    t = Transaction(doc, 'Builder Work Manager -- Load opening family')
    success_messages = []
    try:
        t.Start()
        try:
            doc.LoadFamily(path, _OverwriteLoadOptions())
            success_messages.append('&nbsp;&nbsp;&nbsp;[OK] Loaded/updated bundled family '
                            '`{0}` from families/'.format(BUNDLED_FAMILY_NAME))
        except Exception as ex:
            output.print_md('&nbsp;&nbsp;&nbsp;**[WARN]** Could not load '
                            '`{0}`: {1}'.format(BUNDLED_FAMILY_NAME, ex))
        commit(t)
        for message in success_messages:
            output.print_md(message)
    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[WARN] Bundled family transaction failed:** {0}'.format(ex))

    return _find_symbol_id_by_family(BUNDLED_FAMILY_NAME)


def _list_void_family_symbols():
    """
    Returns a list of FamilyChoice for every Generic Model FamilySymbol in
    the doc. The script does not pre-filter by parameter contract because
    the size params are *instance* parameters that don't appear on the
    FamilySymbol -- a wrong pick just produces an un-sized void (which the
    user notices immediately) rather than a crash.
    """
    out = []
    symbols = (FilteredElementCollector(doc)
               .OfClass(FamilySymbol)
               .OfCategory(BuiltInCategory.OST_GenericModel)
               .ToElements())
    for sym in symbols:
        try:
            fam_name = sym.Family.Name
        except Exception:
            fam_name = '<unknown family>'
        type_name = _symbol_type_name(sym)
        label = '{0} : {1}'.format(fam_name, type_name)
        out.append(FamilyChoice(label, id_int(sym.Id)))

    out.sort(key=lambda c: c.Name.lower())
    return out


def _collect_existing_void_data(prefix):
    """
    Single pass over Generic Model instances tagged Comments == COMMENTS_TAG.
    Returns (locations, max_mark_number):
      locations        -- list of XYZ midpoints for re-run proximity dedup.
      max_mark_number  -- highest integer N seen in an Opening Mark that begins
                          with `prefix` (so a re-run continues the sequence
                          instead of colliding).
    """
    locations = []
    max_num   = 0
    instances = (FilteredElementCollector(doc)
                 .OfCategory(BuiltInCategory.OST_GenericModel)
                 .WhereElementIsNotElementType()
                 .ToElements())
    for v in instances:
        try:
            cp = v.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
        except Exception:
            cp = None
        if cp is None:
            continue
        try:
            val = cp.AsString() or ''
        except Exception:
            val = ''
        if val != COMMENTS_TAG:
            continue

        try:
            loc = v.Location
            pt  = getattr(loc, 'Point', None)
        except Exception:
            pt = None
        if pt is not None:
            locations.append(pt)

        try:
            mp   = v.LookupParameter(PARAM_MARK)
            mval = mp.AsString() if mp is not None else None
        except Exception:
            mval = None
        if mval and (not prefix or mval.startswith(prefix)):
            # Empty prefix: the whole mark must be a plain number.
            try:
                num = int(mval[len(prefix):])
                if num > max_num:
                    max_num = num
            except Exception:
                pass

    return (locations, max_num)


def _build_insulation_map(link_doc):
    """
    {host_element_id_int: max_thickness_ft} from PipeInsulation / DuctInsulation
    in the link. Used to grow the host outer dimension by 2x thickness so the
    opening clears the insulated run. Internal duct lining is excluded.
    """
    out = {}
    for cls in INSULATION_CLASSES:
        try:
            elems = (FilteredElementCollector(link_doc).OfClass(cls)
                     .WhereElementIsNotElementType().ToElements())
        except Exception:
            elems = []
        for ins in elems:
            try:
                hid = ins.HostElementId
                if hid is None or hid == ElementId.InvalidElementId:
                    continue
                thk = float(ins.Thickness)
                if thk <= 1e-9:
                    continue
                key = id_int(hid)
                if thk > out.get(key, 0.0):
                    out[key] = thk
            except Exception:
                continue
    return out


# =============================================================================
# MERGE -- combine nearby openings (same host + same MEP kind) into one box
# =============================================================================

def _box_of(cr):
    """(cx, cy, cz, full_x, full_y, full_z) for a clash's axis-aligned box."""
    m = cr.midpoint
    return (m.X, m.Y, m.Z, cr.opening_w_ft, cr.depth_ft, cr.opening_h_ft)


def _boxes_near(a, b, gap):
    """True if two axis-aligned boxes are within `gap` edge-to-edge on EVERY
    axis (i.e. growing each box by gap/2 would make them overlap)."""
    if abs(a[0] - b[0]) > 0.5 * (a[3] + b[3]) + gap:
        return False
    if abs(a[1] - b[1]) > 0.5 * (a[4] + b[4]) + gap:
        return False
    if abs(a[2] - b[2]) > 0.5 * (a[5] + b[5]) + gap:
        return False
    return True


def _uf_find(parent, i):
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


def _uf_union(parent, i, j):
    ri, rj = _uf_find(parent, i), _uf_find(parent, j)
    if ri != rj:
        parent[ri] = rj


def _merged_size_text(grp):
    """Summarise member MEP sizes, e.g. '3 x Ø 110 mm' or 'Ø 50 mm, 2 x Ø 80 mm'."""
    counts, order = {}, []
    for c in grp:
        s = c.MepSizeText
        if s not in counts:
            counts[s] = 0
            order.append(s)
        counts[s] += 1
    parts = []
    for s in order:
        n = counts[s]
        parts.append(u'{0} x {1}'.format(n, s) if n > 1 else s)
    return u', '.join(parts)


def _make_merged(grp, max_ft, levels):
    """Build one ClashResult sized to the union AABB of `grp`. Returns None when
    the merged in-plane face would exceed max_ft (cap > 0) -- caller keeps the
    members separate in that case."""
    minx = min(c.midpoint.X - 0.5 * c.opening_w_ft for c in grp)
    maxx = max(c.midpoint.X + 0.5 * c.opening_w_ft for c in grp)
    miny = min(c.midpoint.Y - 0.5 * c.depth_ft     for c in grp)
    maxy = max(c.midpoint.Y + 0.5 * c.depth_ft     for c in grp)
    minz = min(c.midpoint.Z - 0.5 * c.opening_h_ft for c in grp)
    maxz = max(c.midpoint.Z + 0.5 * c.opening_h_ft for c in grp)
    w, d, h = (maxx - minx), (maxy - miny), (maxz - minz)
    if max_ft > 0 and max(w, h) > max_ft:
        return None

    cx, cy, cz = 0.5 * (minx + maxx), 0.5 * (miny + maxy), 0.5 * (minz + maxz)
    base = grp[0]
    cr = ClashResult()
    cr.MepKind      = base.MepKind
    cr.MepId        = base.MepId
    cr.HostCategory = base.HostCategory
    cr.HostId       = base.HostId
    cr.HostName     = base.HostName
    cr.LinkedFile   = base.LinkedFile
    cr.MepSizeText  = _merged_size_text(grp)
    cr.Shape        = 'rect'
    cr.Width_mm     = w / MM_TO_FT
    cr.Height_mm    = h / MM_TO_FT
    cr.Diameter_mm  = w / MM_TO_FT
    cr.Depth_mm     = d / MM_TO_FT
    lv = nearest_level(doc, cz, levels)
    cr.Level        = lv.Name if lv else u'—'
    cr.level_id     = lv.Id if lv else ElementId.InvalidElementId
    cr.midpoint     = XYZ(cx, cy, cz)
    cr.mep_dir      = base.mep_dir
    cr.host_elem    = base.host_elem
    cr.opening_w_ft = w
    cr.opening_h_ft = h
    cr.depth_ft     = d
    cr.is_merged     = True
    cr.merged_count  = len(grp)
    cr.merge_members = list(grp)
    cr.set_display()
    return cr


def merge_clashes(clashes, gap_ft, max_ft, levels):
    """Combine clashes through the SAME host element and of the SAME MEP kind
    whose openings sit within gap_ft into one bounding opening. Clusters whose
    merged face would exceed max_ft (when > 0) are left un-merged. Order within
    a host is preserved loosely; returns a new list. (merged, source) counts are
    logged by the caller via the is_merged flag.)"""
    if not clashes:
        return clashes

    buckets = {}
    for cr in clashes:
        buckets.setdefault((cr.HostId, cr.MepKind), []).append(cr)

    result = []
    for key in buckets:
        members = buckets[key]
        if len(members) == 1:
            result.append(members[0])
            continue

        boxes  = [_box_of(c) for c in members]
        parent = list(range(len(members)))
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                if _boxes_near(boxes[i], boxes[j], gap_ft):
                    _uf_union(parent, i, j)

        clusters = {}
        for i in range(len(members)):
            clusters.setdefault(_uf_find(parent, i), []).append(members[i])

        for root in clusters:
            grp = clusters[root]
            if len(grp) == 1:
                result.append(grp[0])
            else:
                merged = _make_merged(grp, max_ft, levels)
                if merged is None:
                    result.extend(grp)      # exceeds cap -> keep separate
                else:
                    result.append(merged)
    return result


# =============================================================================
# STEP 4-A -- DETECTION (read-only; runs between the two ShowDialog calls)
# =============================================================================

def detect_clashes(link_inst, clearances, levels):
    """
    Read-only sweep: iterate every MEP run in the link, test against every
    structural element in the host, and build a ClashResult per intersection.
    No transaction is opened here -- nothing is written.

    Within-pass de-duplication only (two runs hitting the same spot collapse to
    one). Skipping clashes that match an ALREADY-PLACED void is done by the
    caller AFTER merging, because merging shifts an opening's midpoint to the
    cluster centre -- so the existing-void check must see the post-merge point.

    Performance: each structural element's bounding box and solids are
    extracted ONCE into struct_cache, not re-extracted per MEP run.

    Returns (clashes, within_pass_skipped, errors).
    """
    clashes = []
    skipped = 0
    errors  = []

    link_doc = link_inst.GetLinkDocument()
    if link_doc is None:
        errors.append('MEP link is not loaded.')
        return (clashes, skipped, errors)

    try:
        link_name = link_inst.Name
    except Exception:
        link_name = '?'

    try:
        link_transform = link_inst.GetTotalTransform()
    except Exception as ex:
        errors.append('GetTotalTransform failed: {0}'.format(ex))
        return (clashes, skipped, errors)

    # ---- Insulation thickness per host run ----
    insulation_map = _build_insulation_map(link_doc)
    if insulation_map:
        output.print_md('**[Detect] Insulation on {0} MEP run(s) -- added to '
                        'outer size**'.format(len(insulation_map)))

    # ---- MEP items across all swept categories ----
    mep_items = []
    counts = []
    for cls, kind in MEP_CLASSES:
        try:
            elems = list(FilteredElementCollector(link_doc).OfClass(cls)
                         .WhereElementIsNotElementType().ToElements())
        except Exception:
            elems = []
        if elems:
            counts.append('{0}: {1}'.format(kind, len(elems)))
        for e in elems:
            mep_items.append((e, kind))
    output.print_md('**[Detect] MEP collected -- {0}**'
                    .format(', '.join(counts) if counts else 'none'))

    # ---- Structural cache: bbox now (cheap), solids lazily on first bbox hit ----
    # Each entry is a mutable [elem, bbox, solids_or_None]. Bounding boxes are
    # cheap and computed up front; solids are extracted at most once per element
    # and only for elements a run actually gets near -- so a wall hit by N runs
    # tessellates once, and walls no run reaches never tessellate at all.
    struct_cache = []
    per_cat = []
    for cat in STRUCT_CATEGORIES:
        elems = (FilteredElementCollector(doc).OfCategory(cat)
                 .WhereElementIsNotElementType().ToElements())
        n = 0
        for se in elems:
            try:
                bb = se.get_BoundingBox(None)
            except Exception:
                bb = None
            struct_cache.append([se, bb, None])
            n += 1
        per_cat.append('{0}: {1}'.format(str(cat).split('.')[-1], n))
    output.print_md('**[Detect] Structural cached -- {0} total ({1})**'
                    .format(len(struct_cache), ', '.join(per_cat)))

    if not mep_items or not struct_cache:
        return (clashes, skipped, errors)

    # Within-pass dedup only: two runs intersecting the same spot collapse to
    # one clash. Existing placed voids are filtered out by the caller post-merge.
    seen = []

    for mep_elem, kind in mep_items:
        try:
            loc = mep_elem.Location
            if not isinstance(loc, LocationCurve):
                continue

            section = get_mep_section(mep_elem, kind)
            if section is None:
                continue
            w_bare, h_bare, is_round = section
            mep_size_text = _mep_size_text(w_bare, h_bare, is_round)

            # Insulation grows the outer dimension (2x thickness).
            thk = insulation_map.get(id_int(mep_elem.Id), 0.0)
            w_eff = w_bare + 2.0 * thk
            h_eff = h_bare + 2.0 * thk

            od_mm     = (w_eff / MM_TO_FT) if is_round else 0.0
            clearance = _clearance_for(kind, is_round, od_mm, clearances)
            sec       = max(w_eff, h_eff)
            cross_ft  = sec + 2.0 * clearance

            curve = loc.Curve.CreateTransformed(link_transform)
            cp0 = curve.GetEndPoint(0)
            cp1 = curve.GetEndPoint(1)
            if cp0.DistanceTo(cp1) < 1e-9:
                continue
            mep_dir = (cp1 - cp0).Normalize()
            buffer_ft = clearance + 1.0

            if is_round:
                w_half = 0.5 * sec + clearance
                h_half = 0.5 * sec + clearance
                half_x = w_half * math.sqrt(max(0.0, 1.0 - mep_dir.X * mep_dir.X))
                half_y = w_half * math.sqrt(max(0.0, 1.0 - mep_dir.Y * mep_dir.Y))
                half_z = w_half * math.sqrt(max(0.0, 1.0 - mep_dir.Z * mep_dir.Z))
            else:
                w_half = 0.5 * w_eff + clearance
                h_half = 0.5 * h_eff + clearance
                w_vec, h_vec = get_mep_cross_section_axes(mep_elem, link_transform, mep_dir)
                half_x = abs(w_vec.X) * w_half + abs(h_vec.X) * h_half
                half_y = abs(w_vec.Y) * w_half + abs(h_vec.Y) * h_half
                half_z = abs(w_vec.Z) * w_half + abs(h_vec.Z) * h_half

            for entry in struct_cache:
                se, bb = entry[0], entry[1]
                try:
                    if bbox_quick_reject(cp0, cp1, bb, buffer_ft):
                        continue
                    if entry[2] is None:                 # lazy solid extraction
                        entry[2] = get_element_solids(se)
                    hits = find_curve_solid_intersection(curve, entry[2])
                    if not hits:
                        continue

                    for hit in hits:
                        midpt, depth, _entry, _exit = hit
                        seg = _exit - _entry

                        opening_w = abs(seg.X) + 2.0 * (half_x + abs(mep_dir.X) * DEPTH_EXTRA_FT)
                        opening_d = abs(seg.Y) + 2.0 * (half_y + abs(mep_dir.Y) * DEPTH_EXTRA_FT)
                        opening_h = abs(seg.Z) + 2.0 * (half_z + abs(mep_dir.Z) * DEPTH_EXTRA_FT)

                        host_id = id_int(se.Id)
                        dup = False
                        for prev_host_id, prev_pt, prev_w, prev_d, prev_h in seen:
                            if prev_host_id == host_id and midpt.DistanceTo(prev_pt) < SKIP_TOLERANCE_FT:
                                if (abs(opening_w - prev_w) < 1e-3
                                        and abs(opening_d - prev_d) < 1e-3
                                        and abs(opening_h - prev_h) < 1e-3):
                                    dup = True
                                    break
                        if dup:
                            skipped += 1
                            continue
                        seen.append((host_id, midpt, opening_w, opening_d, opening_h))

                        lv = nearest_level(doc, midpt.Z, levels)

                        cr = ClashResult()
                        cr.MepKind      = kind
                        cr.MepId        = id_int(mep_elem.Id)
                        cr.HostCategory = se.Category.Name if se.Category else '?'
                        cr.HostId       = host_id
                        cr.HostName     = _host_name(se)
                        cr.LinkedFile   = link_name
                        cr.MepSizeText  = mep_size_text
                        cr.Shape        = 'round' if is_round else 'rect'
                        if is_round:
                            cr.Width_mm     = opening_w / MM_TO_FT
                            cr.Height_mm    = opening_h / MM_TO_FT
                            cr.Diameter_mm  = cross_ft / MM_TO_FT
                        else:
                            cr.Width_mm     = (2.0 * w_half) / MM_TO_FT
                            cr.Height_mm    = (2.0 * h_half) / MM_TO_FT
                            cr.Diameter_mm  = (2.0 * max(w_half, h_half)) / MM_TO_FT
                        cr.Depth_mm     = depth / MM_TO_FT
                        cr.Level        = lv.Name if lv else u'—'
                        cr.level_id     = lv.Id if lv else ElementId.InvalidElementId
                        cr.midpoint     = midpt
                        cr.mep_dir      = mep_dir
                        cr.host_elem    = se
                        cr.opening_w_ft = opening_w
                        cr.opening_h_ft = opening_h
                        cr.depth_ft     = opening_d
                        cr.set_display()
                        clashes.append(cr)

                except Exception as se_err:
                    errors.append('struct {0}: {1}'.format(se.Id, se_err))

        except Exception as mep_err:
            try:
                mep_id = mep_elem.Id
            except Exception:
                mep_id = '?'
            errors.append('mep {0}: {1}'.format(mep_id, mep_err))

    return (clashes, skipped, errors)


# =============================================================================
# STEP 4-B -- PLACEMENT (single transaction; runs after preview ShowDialog)
# =============================================================================

def _stamp_text(void_inst, name, value, warn):
    """set_param a text value; append a one-line note to `warn` on failure."""
    ok, msg = set_param(void_inst, name, value if value is not None else '')
    if not ok:
        warn.append('{0}={1}'.format(name, msg))


def _apply_size(void_inst, params, cr):
    """
    Set the three size params, regenerate, THEN verify the values stuck.
    Returns a list of failure strings (empty list == success).

    Critical Revit behaviour: Parameter.Set() on a geometry-driving instance
    parameter returns True, but the parameter does NOT report the new value via
    AsDouble() until the document is regenerated. So the read-back verification
    must happen AFTER doc.Regenerate(), never immediately after Set() -- doing it
    too early falsely reports "value did not stick" for a perfectly good void.
    """
    targets = [(params['w'], cr.opening_w_ft),
               (params['h'], cr.opening_h_ft),
               (params['d'], cr.depth_ft)]
    fails = []
    for nm, val in targets:
        p = void_inst.LookupParameter(nm)
        if p is None:
            fails.append('{0}=not found'.format(nm))
            continue
        if p.IsReadOnly:
            fails.append('{0}=read-only'.format(nm))
            continue
        try:
            p.Set(float(val))
        except Exception as ex:
            fails.append('{0}=Set raised {1}'.format(nm, ex))
    if fails:
        return fails

    doc.Regenerate()   # geometry-driving params report new value only post-regen

    for nm, val in targets:
        p = void_inst.LookupParameter(nm)
        if p is None:
            continue
        try:
            actual = p.AsDouble()
            if abs(actual - float(val)) > 1e-3:
                fails.append('{0}=did not stick (wanted {1:.4f} ft, got {2:.4f} ft)'
                             .format(nm, float(val), actual))
        except Exception:
            pass
    return fails


def get_opening_width_along_wall(cr):
    """
    Returns the opening width in feet projected along the wall direction.
    If the host element is not a wall or direction cannot be determined,
    falls back to cr.opening_w_ft.
    """
    wall = getattr(cr, 'host_elem', None)
    if wall is None:
        return cr.opening_w_ft

    wall_dir = None
    try:
        loc = getattr(wall, 'Location', None)
        if isinstance(loc, LocationCurve) and loc.Curve:
            c = loc.Curve
            p0 = c.GetEndPoint(0)
            p1 = c.GetEndPoint(1)
            v = XYZ(p1.X - p0.X, p1.Y - p0.Y, 0.0)
            if v.GetLength() > 1e-6:
                wall_dir = v.Normalize()
    except Exception:
        pass

    if wall_dir is None:
        try:
            orient = getattr(wall, 'Orientation', None)
            if orient:
                v = XYZ(-orient.Y, orient.X, 0.0)
                if v.GetLength() > 1e-6:
                    wall_dir = v.Normalize()
        except Exception:
            pass

    if wall_dir is None:
        return cr.opening_w_ft

    # Projection of the opening's horizontal extents onto the wall direction
    return abs(wall_dir.X) * cr.opening_w_ft + abs(wall_dir.Y) * cr.depth_ft


def place_selected(selected, symbol, params, meta):
    """
    Single-transaction: place + tag + size + stamp metadata + flag lintel + cut
    a void for each selected ClashResult, then build the report schedule.

    meta keys: mark_prefix, start_number, enable_lintel,
               lintel_threshold_ft, lintel_height_ft.

    Returns (created, failed, log, schedule, skip_report, not_placed).
    not_placed = selected openings never reached because the user cancelled
    the progress bar.
    skip_report is a list of (mep_id, host_id, host_cat, reason) for clashes the
    tool could NOT cut -- the "could not place/cut" bucket of the skip report.
    """
    created = 0
    failed  = 0
    processed = 0
    log     = []
    skip_report = []
    schedule = None
    n = meta['start_number']

    t = Transaction(doc, 'Builder Work Manager -- Create voids')
    try:
        t.Start()

        if not symbol.IsActive:
            symbol.Activate()
            doc.Regenerate()

        for cr in iter_with_progress(selected, 'Placing clash openings'):
            processed += 1
            try:
                void_inst = place_void(cr.midpoint, symbol)
                doc.Regenerate()

                # Tag with Comments so re-runs detect us
                try:
                    cp = void_inst.get_Parameter(
                        BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
                    if cp is not None and not cp.IsReadOnly:
                        cp.Set(COMMENTS_TAG)
                except Exception:
                    pass  # tag is opportunistic; missing tag != failure

                # ---- Size the void (set -> regenerate -> verify) ----
                # An unsized void keeps its family default and is useless, so if
                # sizing genuinely fails we delete it and count it as a failure
                # rather than cut the host at the wrong size. _apply_size does the
                # read-back AFTER regeneration (see its docstring).
                fails = _apply_size(void_inst, params, cr)
                if fails:
                    log.append('PARAM FAIL void {0} -- removed (not cut): {1}'
                               .format(void_inst.Id, '; '.join(fails)))
                    try:
                        doc.Delete(void_inst.Id)
                    except Exception as del_err:
                        log.append('  (could not delete unsized void {0}: {1})'
                                   .format(void_inst.Id, del_err))
                    skip_report.append((cr.MepId, cr.HostId, cr.HostCategory,
                                        'size param failed: ' + '; '.join(fails)))
                    failed += 1
                    continue

                # ---- Stamp metadata + flag lintel (non-fatal if missing) ----
                mark = '{0}{1:03d}'.format(meta['mark_prefix'], n)
                warn = []
                _stamp_text(void_inst, PARAM_MARK,      mark,           warn)
                _stamp_text(void_inst, PARAM_STATUS,    STATUS_PENDING, warn)
                _stamp_text(void_inst, PARAM_HOST_CAT,  cr.HostCategory, warn)
                _stamp_text(void_inst, PARAM_HOST_NAME, cr.HostName,    warn)
                _stamp_text(void_inst, PARAM_MEP_CAT,   cr.MepKind,     warn)
                _stamp_text(void_inst, PARAM_MEP_SIZE,  cr.MepSizeText, warn)
                _stamp_text(void_inst, PARAM_LINKED,    cr.LinkedFile,  warn)

                wall_w = get_opening_width_along_wall(cr)
                has_lintel = (meta['enable_lintel']
                              and cr.HostCategory == WALL_CATEGORY_NAME
                              and wall_w >= meta['lintel_threshold_ft'])
                ok_l, msg_l = set_param(void_inst, PARAM_HAS_LINTEL,
                                        1 if has_lintel else 0)
                if not ok_l:
                    warn.append('{0}={1}'.format(PARAM_HAS_LINTEL, msg_l))
                if has_lintel:
                    lw = wall_w + LINTEL_BEARING_FT
                    ok_lw, msg_lw = set_param(void_inst, PARAM_LINTEL_W, lw)
                    ok_lh, msg_lh = set_param(void_inst, PARAM_LINTEL_H,
                                              meta['lintel_height_ft'])
                    if not ok_lw:
                        warn.append('{0}={1}'.format(PARAM_LINTEL_W, msg_lw))
                    if not ok_lh:
                        warn.append('{0}={1}'.format(PARAM_LINTEL_H, msg_lh))
                if warn:
                    log.append('META WARN void {0}: {1}'
                               .format(void_inst.Id, '; '.join(warn)))

                # Stamp the nearest level so the schedule can group by level
                try:
                    lp = void_inst.get_Parameter(
                        BuiltInParameter.INSTANCE_SCHEDULE_ONLY_LEVEL_PARAM)
                    if (lp is not None and not lp.IsReadOnly
                            and cr.level_id is not None
                            and cr.level_id != ElementId.InvalidElementId):
                        lp.Set(cr.level_id)
                except Exception:
                    pass  # level stamp is best-effort

                # Cut the host structural element
                try:
                    if InstanceVoidCutUtils.CanBeCutWithVoid(cr.host_elem):
                        InstanceVoidCutUtils.AddInstanceVoidCut(
                            doc, cr.host_elem, void_inst)
                    else:
                        log.append('WARN: struct {0} ({1}) cannot be cut with void'
                                   .format(cr.HostId, cr.HostCategory))
                        skip_report.append((cr.MepId, cr.HostId, cr.HostCategory,
                                            'host cannot be cut with a void '
                                            '(void placed, cut manually)'))
                except Exception as cut_err:
                    log.append('CUT FAIL: MEP {0} -> Struct {1}: {2}'
                               .format(cr.MepId, cr.HostId, cut_err))
                    skip_report.append((cr.MepId, cr.HostId, cr.HostCategory,
                                        'cut error: {0}'.format(cut_err)))

                created += 1
                n += 1
                log.append('OK [{0}]: {1} {2} -> {3} {4}'.format(
                    mark, cr.MepKind, cr.MepId, cr.HostCategory, cr.HostId))

            except Exception as place_err:
                failed += 1
                log.append('PLACE FAIL: {0}'.format(place_err))
                skip_report.append((cr.MepId, cr.HostId, cr.HostCategory,
                                    'placement error: {0}'.format(place_err)))

        not_placed = len(selected) - processed
        if not_placed > 0:
            cancel_msg = ('[CANCELLED] {0} selected opening(s) were not placed.'
                          .format(not_placed))
            output.print_md('**{0}**'.format(cancel_msg))
            log.append(cancel_msg)

        # ---- Report schedule (idempotent, filtered + sorted) ----
        try:
            field_names = [
                PARAM_MARK, PARAM_HOST_CAT, PARAM_HOST_NAME,
                PARAM_MEP_CAT, PARAM_MEP_SIZE,
                params['w'], params['h'], params['d'],
                PARAM_HAS_LINTEL, PARAM_LINTEL_W, PARAM_LINTEL_H,
                PARAM_STATUS, PARAM_LINKED,
            ]
            schedule = get_or_create_schedule(
                doc, SCHEDULE_NAME, BuiltInCategory.OST_GenericModel,
                field_names,
                filters=[(PARAM_STATUS, 'not_empty')],
                sort_fields=[PARAM_HOST_NAME, PARAM_MARK])
        except Exception as sch_err:
            log.append('SCHEDULE FAIL: {0}'.format(sch_err))
            schedule = None

        commit(t)
        return (created, failed, log, schedule, skip_report, not_placed)

    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] Transaction rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        log.append('FATAL: {0}'.format(ex))
        if isinstance(ex, CommitFailed):
            raise
        return (created, failed + 1, log, None, skip_report,
                len(selected) - processed)


# =============================================================================
# STEP 5 -- MAIN
# =============================================================================

def main():
    output.print_md('## Builder Work Manager')

    # ---- Auto-load bundled opening family (so no pre-load is needed) --------
    output.print_md('**[1.5] Ensuring opening family...**')
    try:
        preferred_id = _ensure_bundled_family()
    except Exception:
        output.print_md('**[WARN] Family auto-load failed; falling back to '
                        'loaded families:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        preferred_id = None

    if preferred_id is not None:
        try:
            _fam = doc.GetElement(make_id(preferred_id)).Family
            output.print_md('&nbsp;&nbsp;&nbsp;Void family placement type: **{0}** '
                            '(voids are placed axis-aligned; the family is never '
                            'rotated or tilted)'.format(_fam.FamilyPlacementType))
        except Exception:
            pass

    # ---- Collect inputs ----------------------------------------------------
    output.print_md('**[2] Collecting input data...**')
    try:
        link_choices   = _list_mep_link_instances()
        family_choices = _list_void_family_symbols()
    except Exception:
        output.print_md('**[ERROR] Input collection failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Builder Work Manager', 'Failed to collect inputs. See output panel.')
        return

    if not link_choices:
        msg = ('No MEP link instances with ducts, pipes, cable trays, conduits '
               'or flex runs found in this document.\n\n'
               'Load the MEP model as a link first, then try again.')
        output.print_md('**[SKIP] {0}**'.format(msg.replace('\n', ' ')))
        TaskDialog.Show('Builder Work Manager', msg)
        return

    if not family_choices:
        msg = ('No void family available.\n\n'
               'The bundled "Bainona_Opening_Void" family could not be found '
               'or loaded. Author it into the families/ folder beside this '
               'script (see families/FAMILY_SPEC.md), or load any non-hosted '
               'Generic Model family with "Cut with Voids When Loaded" '
               'enabled, then run this tool again.')
        output.print_md('**[SKIP] {0}**'.format(msg.replace('\n', ' ')))
        TaskDialog.Show('Builder Work Manager', msg)
        return

    output.print_md(
        '&nbsp;&nbsp;&nbsp;[OK] {0} MEP link(s), {1} void family type(s)'
        .format(len(link_choices), len(family_choices))
    )

    # ---- Screen 1: inputs --------------------------------------------------
    output.print_md('**[3] Launching input UI...**')
    fallback = {
        'default_mm':           DEFAULT_CLEARANCE_MM,
        'bands_mm':             [b[1] for b in DEFAULT_ROUND_BANDS_MM],
        'param_w':              DEFAULT_PARAM_WIDTH,
        'param_h':              DEFAULT_PARAM_HEIGHT,
        'param_d':              DEFAULT_PARAM_DEPTH,
        'mark_prefix':          DEFAULT_MARK_PREFIX,
        'number_start':         DEFAULT_NUMBER_START,
        'enable_lintel':        DEFAULT_ENABLE_LINTEL,
        'lintel_threshold_mm':  DEFAULT_LINTEL_THRESHOLD_MM,
        'lintel_height_mm':     DEFAULT_LINTEL_HEIGHT_MM,
        'enable_merge':         DEFAULT_ENABLE_MERGE,
        'merge_gap_mm':         DEFAULT_MERGE_GAP_MM,
        'merge_max_mm':         DEFAULT_MERGE_MAX_MM,
    }
    try:
        input_win = OA_ClashOpeningsWindow(
            link_choices, family_choices, fallback, preferred_id=preferred_id)
        input_win.ShowDialog()
    except Exception as ex:
        output.print_md('**[ERROR] Input UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Builder Work Manager', 'UI failed:\n' + str(ex))
        return

    if input_win.result_action != 'detect':
        output.print_md('**[SKIP] User cancelled.**')
        return

    # ---- Resolve inputs ----------------------------------------------------
    link_inst = doc.GetElement(make_id(input_win.result_link_id))
    symbol    = doc.GetElement(make_id(input_win.result_symbol_id))

    if link_inst is None or symbol is None:
        output.print_md('**[ERROR] Selected link or family no longer exists.**')
        TaskDialog.Show('Builder Work Manager', 'Selection no longer valid. Re-open the tool.')
        return

    # OD band boundaries are fixed; the per-side clearances come from the UI.
    band_bounds = [b[0] for b in DEFAULT_ROUND_BANDS_MM]
    round_bands = [(band_bounds[i], input_win.result_bands_mm[i] * MM_TO_FT)
                   for i in range(len(band_bounds))]
    clearances = {
        'default':     float(input_win.result_default_mm) * MM_TO_FT,
        'duct':        (float(input_win.result_duct_mm) * MM_TO_FT
                        if input_win.result_duct_mm is not None else None),
        'other':       (float(input_win.result_other_mm) * MM_TO_FT
                        if input_win.result_other_mm is not None else None),
        'round_bands': round_bands,
    }
    params = {
        'w': input_win.result_param_w,
        'h': input_win.result_param_h,
        'd': input_win.result_param_d,
    }
    meta = {
        'mark_prefix':         input_win.result_mark_prefix,
        'start_number':        input_win.result_number_start,
        'enable_lintel':       input_win.result_enable_lintel,
        'lintel_threshold_ft': float(input_win.result_lintel_threshold_mm) * MM_TO_FT,
        'lintel_height_ft':    float(input_win.result_lintel_height_mm) * MM_TO_FT,
    }

    try:
        link_name = link_inst.Name
    except Exception:
        link_name = 'id {0}'.format(input_win.result_link_id)
    _ovr = []
    if input_win.result_duct_mm is not None:
        _ovr.append('duct {0:g}'.format(input_win.result_duct_mm))
    if input_win.result_other_mm is not None:
        _ovr.append('tray {0:g}'.format(input_win.result_other_mm))
    output.print_md(
        '**Inputs:** link `{0}` | void `{1}` | default clearance `{2:g} mm` | '
        'rect overrides `{3}` | round bands `{4} mm` | mark `{5}` from {6} | '
        'lintel {7}'.format(
            link_name,
            _symbol_type_name(symbol),
            input_win.result_default_mm,
            ', '.join(_ovr) if _ovr else 'none',
            '/'.join('{0:g}'.format(b) for b in input_win.result_bands_mm),
            input_win.result_mark_prefix,
            input_win.result_number_start,
            'on >= {0:g} mm'.format(input_win.result_lintel_threshold_mm)
            if input_win.result_enable_lintel else 'off',
        )
    )

    # ---- Pre-pass: existing tagged voids + mark continuation + levels ------
    try:
        existing_locations, existing_max_mark = _collect_existing_void_data(
            input_win.result_mark_prefix)
    except Exception:
        output.print_md('**[WARN] Could not enumerate existing OA voids:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        existing_locations, existing_max_mark = [], 0

    # Continue numbering past any existing marks with this prefix.
    if existing_max_mark + 1 > meta['start_number']:
        meta['start_number'] = existing_max_mark + 1

    levels = get_all_levels(doc)
    output.print_md('**[Pre-pass] {0} existing OA void(s) -- will be skipped; '
                    'marks continue from {1}**'
                    .format(len(existing_locations), meta['start_number']))

    # ---- Detection ---------------------------------------------------------
    output.print_md('**[4] Detecting clashes...**')
    clashes, within_skipped, det_errors = detect_clashes(
        link_inst, clearances, levels)
    for e in det_errors:
        output.print_md('- DETECT ERR: {0}'.format(e))
    output.print_md('**[4] Detected {0} raw clash(es) ({1} duplicate spot(s) '
                    'collapsed)**'.format(len(clashes), within_skipped))

    # ---- Merge nearby openings (same host + same MEP kind) -----------------
    if input_win.result_enable_merge:
        gap_ft = float(input_win.result_merge_gap_mm) * MM_TO_FT
        max_ft = float(input_win.result_merge_max_mm) * MM_TO_FT
        before = len(clashes)
        clashes = merge_clashes(clashes, gap_ft, max_ft, levels)
        merged_groups = sum(1 for c in clashes if getattr(c, 'is_merged', False))
        output.print_md('**[4b] Merge: {0} clash(es) -> {1} opening(s) '
                        '({2} merged group(s), gap {3:g} mm, cap {4:g} mm)**'
                        .format(before, len(clashes), merged_groups,
                                input_win.result_merge_gap_mm,
                                input_win.result_merge_max_mm))
    else:
        output.print_md('**[4b] Merge disabled.**')

    # ---- Skip openings that coincide with an already-placed void -----------
    # Done AFTER merge so a merged opening's centre is matched against the
    # centre of the merged void placed on a previous run (re-run safety).
    exist_skipped = 0
    if existing_locations:
        kept = []
        for cr in clashes:
            dup = False
            for ep in existing_locations:
                if cr.midpoint.DistanceTo(ep) < SKIP_TOLERANCE_FT:
                    dup = True
                    break
            if dup:
                exist_skipped += 1
            else:
                kept.append(cr)
        clashes = kept
        output.print_md('**[4c] {0} opening(s) skipped -- already placed on a '
                        'previous run**'.format(exist_skipped))

    if not clashes:
        TaskDialog.Show(
            'Builder Work Manager',
            'No new clashes found.\n\n'
            '{0} opening(s) skipped as already-placed.'.format(exist_skipped))
        return

    # ---- Screen 2: preview -------------------------------------------------
    output.print_md('**[5] Launching preview UI...**')
    try:
        results_win = OA_ClashResultsWindow(clashes)
        results_win.ShowDialog()
    except Exception as ex:
        output.print_md('**[ERROR] Preview UI failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Builder Work Manager', 'Preview UI failed:\n' + str(ex))
        return

    if results_win.result_action != 'place':
        output.print_md('**[SKIP] User cancelled at preview.**')
        return

    items = (results_win.result_items
             if results_win.result_items is not None else clashes)
    selected = [c for c in items if c.IsSelected]
    if not selected:
        output.print_md('**[SKIP] No clashes selected.**')
        TaskDialog.Show('Builder Work Manager', 'No openings were selected to place.')
        return

    # ---- Placement ---------------------------------------------------------
    output.print_md('**[6] Placing {0} void(s) -- axis-aligned, no rotation...**'
                    .format(len(selected)))
    created, failed, log, schedule, skip_report, not_placed = place_selected(
        selected, symbol, params, meta)

    deselected = len(items) - len(selected)

    # ---- Summary -----------------------------------------------------------
    output.print_md('---')
    output.print_md(
        '## Summary -- Builder Work Manager\n'
        '| Result | Count |\n'
        '|---|---|\n'
        '| [OK]    Created | {0} |\n'
        '| [SKIP]  Skipped (already exists) | {1} |\n'
        '| [SKIP]  Deselected by user | {2} |\n'
        '| [ERROR] Failed  | {3} |'.format(
            created, exist_skipped, deselected, failed)
    )
    if not_placed > 0:
        output.print_md('**[CANCELLED] {0} selected opening(s) were not placed.**'
                        .format(not_placed))

    # ---- Skip report: two buckets ------------------------------------------
    output.print_md('### Skip report')
    output.print_md('**Bucket 1 -- unchecked by you:** {0} opening(s) were '
                    'detected but left unticked in the preview.'.format(deselected))
    if skip_report:
        output.print_md('**Bucket 2 -- tool could not place/cut ({0}):** check '
                        'these manually --'.format(len(skip_report)))
        for mep_id, host_id, host_cat, reason in skip_report:
            output.print_md('- MEP `{0}` vs {1} `{2}` -- {3}'
                            .format(mep_id, host_cat, host_id, reason))
    else:
        output.print_md('**Bucket 2 -- tool could not place/cut:** none.')

    if schedule is not None:
        try:
            output.print_md('**Report schedule:** {0}'
                            .format(output.linkify(schedule.Id, SCHEDULE_NAME)))
        except Exception:
            output.print_md('**Report schedule:** {0}'.format(SCHEDULE_NAME))

    if log:
        output.print_md('**Per-clash log:**')
        for line in log:
            output.print_md('- {0}'.format(line))

    output.print_md('**[7] Done.**')

    TaskDialog.Show(
        'Builder Work Manager -- Done',
        'Builder Work Manager complete.\n\n'
        '[OK]    Created  : {0}\n'
        '[SKIP]  Skipped  : {1}\n'
        '[FAIL]  Failed   : {2}\n\n'
        'See the "{3}" schedule for the full opening list.'
        .format(created, exist_skipped, failed, SCHEDULE_NAME)
    )


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
