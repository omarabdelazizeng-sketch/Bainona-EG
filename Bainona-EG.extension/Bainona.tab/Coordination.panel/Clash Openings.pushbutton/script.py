# -*- coding: utf-8 -*-
# Clash Openings -- detect MEP-vs-structural clashes and place cutting voids
# Author: Omar Abdelaziz

from __future__ import division

__title__  = 'Clash\nOpenings'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 2.0
Date    = 31.05.2026
_____________________________________________________________________
Description:

Detects clashes between MEP elements in a LINKED model (ducts, pipes,
cable trays, conduits, flex duct/pipe) and structural elements in the
HOST (current) document, shows them in a preview grid for review, then
places a void family at each selected clash -- aligned to the MEP run,
sized to the MEP cross-section + clearance -- and cuts the structural
element via InstanceVoidCutUtils. Finally builds an "OA Clash Openings"
schedule listing every placed void.

_____________________________________________________________________
Run from the STRUCTURAL model:

Revit will not let you modify linked elements. The openings have to be
created in the file that owns the structural elements -- so load the
MEP model as a link, open the STRUCTURAL model, and run this button
from there.

_____________________________________________________________________
Void families (auto-loaded -- no pre-load needed):

On launch the tool loads two bundled Generic Model families if they
are not already in the project and pre-selects them in the dialog:
   "BEC Opening Rect"   -- dx (width) / dz (height) / dy (depth)
   "BEC Opening Round"  -- d (diameter) / dy (depth)
Drop the authored .rfa files into the families/ folder beside this
script (see families/FAMILY_SPEC.md for the exact spec).

You can still pick your OWN Generic Model family from the dialog and
override the parameter names. Any void family must be non-hosted, have
its origin at the CENTER of the void, and tick "Cut with Voids When
Loaded". For the size columns to populate the schedule, the size
parameters must be SHARED parameters.

_____________________________________________________________________
How-To:

1. Click the button.
2. Pick the MEP link, the rectangular void family, and (optionally) a
   round void family for round MEP.
3. Confirm clearances (duct / pipe / other) and parameter names.
4. Click Detect. Review the clash list, tick the ones to place.
5. Click Place Selected. Review the per-clash report + schedule.

_____________________________________________________________________
Re-run safety:

Every placed void is tagged Comments = "OA_CLASH_OPENING". On a re-run
the script collects all existing tagged voids and skips any clash whose
midpoint is within ~15 mm of an existing tag. Safe to run repeatedly.

_____________________________________________________________________
Notes:

- Round MEP without a round void family falls back to a square void
  (W = H = diameter), preserving v1 behavior.
- Cable trays use their rectangular Width x Height; conduits are round.
- Flex duct/pipe direction is approximated from the run's endpoints.
- Sloped MEP elements get full 3D rotation applied to the void.
- Insulation thickness is NOT added to the opening.
- Foundations and in-place families may refuse InstanceVoidCutUtils;
  those are logged and must be cut manually.

_____________________________________________________________________
TODO:
[FEATURE] - Merge nearby openings into one
[FEATURE] - Insulation thickness add-on
[FEATURE] - IFC-linked MEP support
[FEATURE] - CAD / PDF link clash sources

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import math
import os
import traceback

import clr

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    Element,
    ElementId,
    ElementTransformUtils,
    FilteredElementCollector,
    FamilySymbol,
    GeometryInstance,
    InstanceVoidCutUtils,
    Line,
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
from Autodesk.Revit.DB.Mechanical import Duct, FlexDuct
from Autodesk.Revit.DB.Plumbing import Pipe, FlexPipe
from Autodesk.Revit.DB.Structure import StructuralType
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from oa_utils import get_all_levels, nearest_level, get_or_create_schedule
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

# Void family instance parameters -- defaults; overridden by UI text fields.
# dx = opening width, dz = opening height, dy = depth along the MEP run,
# d  = diameter (round void family).
DEFAULT_PARAM_WIDTH  = 'dx'
DEFAULT_PARAM_HEIGHT = 'dz'
DEFAULT_PARAM_DEPTH  = 'dy'
DEFAULT_PARAM_DIAM   = 'd'

# 1 inch added each side along Depth so the void always pokes through both faces
DEPTH_EXTRA_FT = 1.0 / 12.0

MM_TO_FT = 1.0 / 304.8

# Tag written to each placed void's Comments parameter
COMMENTS_TAG = 'OA_CLASH_OPENING'

# Re-run skip tolerance: two voids whose midpoints are within this distance
# are considered the same clash. 0.05 ft = ~15 mm.
SKIP_TOLERANCE_FT = 0.05

# Defaults shown in the dialog
DEFAULT_DUCT_CLEARANCE_MM  = 100.0
DEFAULT_PIPE_CLEARANCE_MM  = 50.8
DEFAULT_OTHER_CLEARANCE_MM = 50.0

# Report schedule
SCHEDULE_NAME = 'OA Clash Openings'

# Bundled opening families auto-loaded if missing. Drop the authored .rfa files
# (see families/FAMILY_SPEC.md) into the families/ folder beside this script.
# role -> (family name as authored, .rfa filename)
FAMILIES_DIR = os.path.join(os.path.dirname(__file__), 'families')
BUNDLED_FAMILIES = [
    ('rect',  'BEC Opening Rect',  'BEC Opening Rect.rfa'),
    ('round', 'BEC Opening Round', 'BEC Opening Round.rfa'),
]

# MEP categories swept in the link. (class, display kind, is_round_section)
MEP_CLASSES = [
    (Duct,      'Duct',       False),   # rect or round -- resolved per element
    (Pipe,      'Pipe',       True),
    (CableTray, 'Cable Tray', False),
    (Conduit,   'Conduit',    True),
    (FlexDuct,  'Flex Duct',  True),
    (FlexPipe,  'Flex Pipe',  True),
]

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
    Returns (midpoint, depth_along_curve, entry_pt, exit_pt) of the curve
    passing through any of the pre-extracted `solids`, or None if no
    intersection. Solids are passed in (cached once per structural element)
    rather than re-extracted here -- a wall hit by N runs extracts once, not N.
    """
    if not solids:
        return None

    opts = SolidCurveIntersectionOptions()
    p0 = curve.GetEndPoint(0)
    p1 = curve.GetEndPoint(1)
    total_len = p0.DistanceTo(p1)
    if total_len < 1e-9:
        return None
    curve_dir = (p1 - p0).Normalize()

    t_values = []
    for solid in solids:
        try:
            result = solid.IntersectWithCurve(curve, opts)
            if result is None:
                continue
            for i in range(result.SegmentCount):
                seg = result.GetCurveSegment(i)
                a = seg.GetEndPoint(0)
                b = seg.GetEndPoint(1)
                t_values.append((a - p0).DotProduct(curve_dir))
                t_values.append((b - p0).DotProduct(curve_dir))
        except Exception:
            continue

    if not t_values:
        return None

    t_min = max(0.0, min(t_values))
    t_max = min(total_len, max(t_values))
    if t_max - t_min < 1e-6:
        return None

    entry = p0 + curve_dir * t_min
    exit_ = p0 + curve_dir * t_max
    mid   = (entry + exit_) * 0.5
    return (mid, t_max - t_min, entry, exit_)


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


def set_param(elem, name, value_ft):
    """
    Try to set a Length-typed parameter on elem.

    Returns (ok, message). On failure, message identifies the cause:
      - 'not found'              -- LookupParameter returned None
      - 'read-only'              -- parameter exists but is locked
      - 'Set raised <ex>'        -- p.Set() threw
      - 'value did not stick'    -- p.Set() ran but readback diverges,
                                    which is the classic symptom of a
                                    *type* parameter (every later Set
                                    overwrites all instances)
    """
    p = elem.LookupParameter(name)
    if p is None:
        return (False, "not found")
    if p.IsReadOnly:
        return (False, "read-only")
    try:
        p.Set(float(value_ft))
    except Exception as ex:
        return (False, "Set raised {0}".format(ex))
    try:
        actual = p.AsDouble()
        if abs(actual - float(value_ft)) > 1e-4:
            return (False,
                    "value did not stick (wanted {0:.4f} ft, got {1:.4f} ft "
                    "-- likely a TYPE parameter)"
                    .format(float(value_ft), actual))
    except Exception:
        pass
    return (True, '')


def place_and_orient_void(midpoint, mep_dir, void_symbol):
    """
    Place void family at midpoint and rotate so:
        local Y (depth axis) aligns with mep_dir.
    Default family orientation: local Y = global +Y.
    """
    mep_dir = mep_dir.Normalize()
    horiz   = XYZ(mep_dir.X, mep_dir.Y, 0)

    if horiz.GetLength() < 1e-9:
        # Vertical MEP (riser): aim Y straight up
        z_angle    = 0.0
        slope      = math.pi / 2.0 if mep_dir.Z > 0 else -math.pi / 2.0
        slope_axis = XYZ.BasisX
    else:
        horiz      = horiz.Normalize()
        z_angle    = math.atan2(-horiz.X, horiz.Y)
        slope      = math.asin(max(-1.0, min(1.0, mep_dir.Z)))
        slope_axis = XYZ(-horiz.Y, horiz.X, 0).Normalize()

    inst = doc.Create.NewFamilyInstance(
        midpoint, void_symbol, StructuralType.NonStructural
    )

    if abs(z_angle) > 1e-9:
        axis_z = Line.CreateBound(midpoint, midpoint + XYZ.BasisZ)
        ElementTransformUtils.RotateElement(doc, inst.Id, axis_z, z_angle)

    if abs(slope) > 1e-9:
        axis_s = Line.CreateBound(midpoint, midpoint + slope_axis)
        ElementTransformUtils.RotateElement(doc, inst.Id, axis_s, slope)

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
    Return (width_ft, height_ft, is_round) cross-section, or None if it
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


def _clearance_for(kind, clearances):
    """Map an MEP kind to its clearance (ft). 'duct'/'pipe'/'other' buckets."""
    if kind == 'Duct' or kind == 'Flex Duct':
        return clearances['duct']
    if kind == 'Pipe' or kind == 'Flex Pipe':
        return clearances['pipe']
    return clearances['other']   # Cable Tray, Conduit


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
        for cls, _kind, _round in MEP_CLASSES:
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
            name = 'Link id {0}'.format(inst.Id.IntegerValue)
        out.append(LinkChoice(name, inst.Id.IntegerValue))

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
                return s.Id.IntegerValue
        except Exception:
            continue
    return None


def _ensure_bundled_families():
    """
    Load the bundled BEC opening families if they are not already in the doc,
    so the user never has to pre-load a void family. Returns
    {'rect': symbol_id_or_None, 'round': symbol_id_or_None} for pre-selection.

    A missing .rfa is skipped silently -- the tool then falls back to whatever
    Generic Model families the user has loaded. LoadFamily is a Revit write, so
    this runs in its own transaction in script.py (never inside ShowDialog).
    """
    result   = {'rect': None, 'round': None}
    to_load  = []
    for role, fam_name, fname in BUNDLED_FAMILIES:
        sid = _find_symbol_id_by_family(fam_name)
        if sid is not None:
            result[role] = sid
        else:
            path = os.path.join(FAMILIES_DIR, fname)
            if os.path.exists(path):
                to_load.append((role, fam_name, path))

    if not to_load:
        return result

    t = Transaction(doc, 'Clash Openings -- Load opening families')
    try:
        t.Start()
        for _role, fam_name, path in to_load:
            try:
                doc.LoadFamily(path)
                output.print_md('&nbsp;&nbsp;&nbsp;[OK] Loaded bundled family '
                                '`{0}`'.format(fam_name))
            except Exception as ex:
                output.print_md('&nbsp;&nbsp;&nbsp;**[WARN]** Could not load '
                                '`{0}`: {1}'.format(fam_name, ex))
        t.Commit()
    except Exception:
        if t.HasStarted():
            try:
                t.RollBack()
            except Exception:
                pass

    for role, fam_name, _path in to_load:
        sid = _find_symbol_id_by_family(fam_name)
        if sid is not None:
            result[role] = sid
    return result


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
        out.append(FamilyChoice(label, sym.Id.IntegerValue))

    out.sort(key=lambda c: c.Name.lower())
    return out


def _collect_existing_void_locations():
    """
    Returns a list of XYZ midpoints for every Generic Model instance in the
    host doc whose Comments parameter equals COMMENTS_TAG. Used for re-run
    safety: clashes within tolerance of an existing tagged void are skipped.
    """
    locations = []
    instances = (FilteredElementCollector(doc)
                 .OfCategory(BuiltInCategory.OST_GenericModel)
                 .WhereElementIsNotElementType()
                 .ToElements())
    for v in instances:
        try:
            p = v.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
        except Exception:
            p = None
        if p is None:
            continue
        try:
            val = p.AsString() or ''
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
    return locations


# =============================================================================
# STEP 4-A -- DETECTION (read-only; runs between the two ShowDialog calls)
# =============================================================================

def detect_clashes(link_inst, clearances, existing_locations, levels):
    """
    Read-only sweep: iterate every MEP run in the link, test against every
    structural element in the host, and build a ClashResult per intersection.
    No transaction is opened here -- nothing is written.

    Performance: each structural element's bounding box and solids are
    extracted ONCE into struct_cache, not re-extracted per MEP run.

    Returns (clashes, skipped_existing, errors).
    """
    clashes = []
    skipped = 0
    errors  = []

    link_doc = link_inst.GetLinkDocument()
    if link_doc is None:
        errors.append('MEP link is not loaded.')
        return (clashes, skipped, errors)

    try:
        link_transform = link_inst.GetTotalTransform()
    except Exception as ex:
        errors.append('GetTotalTransform failed: {0}'.format(ex))
        return (clashes, skipped, errors)

    # ---- MEP items across all swept categories ----
    mep_items = []
    counts = []
    for cls, kind, _round in MEP_CLASSES:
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

    # Midpoints to dedup against (existing tagged voids + ones found this pass)
    seen = list(existing_locations)

    for mep_elem, kind in mep_items:
        try:
            loc = mep_elem.Location
            if not isinstance(loc, LocationCurve):
                continue

            section = get_mep_section(mep_elem, kind)
            if section is None:
                continue
            w_mep, h_mep, is_round = section

            clearance = _clearance_for(kind, clearances)
            opening_w = w_mep + 2.0 * clearance
            opening_h = h_mep + 2.0 * clearance

            curve = loc.Curve.CreateTransformed(link_transform)
            cp0 = curve.GetEndPoint(0)
            cp1 = curve.GetEndPoint(1)
            if cp0.DistanceTo(cp1) < 1e-9:
                continue
            mep_dir = (cp1 - cp0).Normalize()
            buffer_ft = clearance + 1.0

            for entry in struct_cache:
                se, bb = entry[0], entry[1]
                try:
                    if bbox_quick_reject(cp0, cp1, bb, buffer_ft):
                        continue
                    if entry[2] is None:                 # lazy solid extraction
                        entry[2] = get_element_solids(se)
                    hit = find_curve_solid_intersection(curve, entry[2])
                    if hit is None:
                        continue
                    midpt, depth, _entry, _exit = hit

                    dup = False
                    for ep in seen:
                        if midpt.DistanceTo(ep) < SKIP_TOLERANCE_FT:
                            dup = True
                            break
                    if dup:
                        skipped += 1
                        continue
                    seen.append(midpt)

                    depth_ft = depth + 2.0 * DEPTH_EXTRA_FT
                    lv = nearest_level(doc, midpt.Z, levels)

                    cr = ClashResult()
                    cr.MepKind      = kind
                    cr.MepId        = mep_elem.Id.IntegerValue
                    cr.HostCategory = se.Category.Name if se.Category else '?'
                    cr.HostId       = se.Id.IntegerValue
                    cr.Shape        = 'round' if is_round else 'rect'
                    cr.Width_mm     = opening_w / MM_TO_FT
                    cr.Height_mm    = opening_h / MM_TO_FT
                    cr.Diameter_mm  = opening_w / MM_TO_FT   # round: w == h
                    cr.Depth_mm     = depth_ft / MM_TO_FT
                    cr.Level        = lv.Name if lv else u'—'
                    cr.level_id     = lv.Id if lv else ElementId.InvalidElementId
                    cr.midpoint     = midpt
                    cr.mep_dir      = mep_dir
                    cr.host_elem    = se
                    cr.opening_w_ft = opening_w
                    cr.opening_h_ft = opening_h
                    cr.diam_ft      = opening_w
                    cr.depth_ft     = depth_ft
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

def place_selected(selected, rect_symbol, round_symbol, params):
    """
    Single-transaction: place + tag + size + cut a void for each selected
    ClashResult, then build the report schedule.

    Returns (created, failed, log, schedule).
    """
    created = 0
    failed  = 0
    log     = []
    schedule = None

    t = Transaction(doc, 'Clash Openings -- Create voids')
    try:
        t.Start()

        if not rect_symbol.IsActive:
            rect_symbol.Activate()
            doc.Regenerate()
        if round_symbol is not None and not round_symbol.IsActive:
            round_symbol.Activate()
            doc.Regenerate()

        for cr in selected:
            try:
                use_round = (cr.Shape == 'round' and round_symbol is not None)
                symbol = round_symbol if use_round else rect_symbol

                void_inst = place_and_orient_void(cr.midpoint, cr.mep_dir, symbol)
                doc.Regenerate()

                # Tag with Comments so re-runs detect us
                try:
                    cp = void_inst.get_Parameter(
                        BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
                    if cp is not None and not cp.IsReadOnly:
                        cp.Set(COMMENTS_TAG)
                except Exception:
                    pass  # tag is opportunistic; missing tag != failure

                # Size the void
                fails = []
                if use_round:
                    ok, msg = set_param(void_inst, params['diam'], cr.diam_ft)
                    if not ok:
                        fails.append('{0}={1}'.format(params['diam'], msg))
                else:
                    ok_w, msg_w = set_param(void_inst, params['w'], cr.opening_w_ft)
                    ok_h, msg_h = set_param(void_inst, params['h'], cr.opening_h_ft)
                    if not ok_w:
                        fails.append('{0}={1}'.format(params['w'], msg_w))
                    if not ok_h:
                        fails.append('{0}={1}'.format(params['h'], msg_h))
                ok_d, msg_d = set_param(void_inst, params['d'], cr.depth_ft)
                if not ok_d:
                    fails.append('{0}={1}'.format(params['d'], msg_d))
                if fails:
                    log.append('PARAM FAIL void {0}: {1}'
                               .format(void_inst.Id, '; '.join(fails)))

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
                except Exception as cut_err:
                    log.append('CUT FAIL: MEP {0} -> Struct {1}: {2}'
                               .format(cr.MepId, cr.HostId, cut_err))

                created += 1
                log.append('OK: {0} {1} -> {2} {3}'.format(
                    cr.MepKind, cr.MepId, cr.HostCategory, cr.HostId))

            except Exception as place_err:
                failed += 1
                log.append('PLACE FAIL: {0}'.format(place_err))

        # ---- Report schedule (idempotent) ----
        try:
            field_names = [
                'Family and Type', 'Comments', 'Schedule Level',
                params['w'], params['h'], params['d'], params['diam'],
                'Count',
            ]
            schedule = get_or_create_schedule(
                doc, SCHEDULE_NAME, BuiltInCategory.OST_GenericModel, field_names)
        except Exception as sch_err:
            log.append('SCHEDULE FAIL: {0}'.format(sch_err))
            schedule = None

        t.Commit()
        return (created, failed, log, schedule)

    except Exception as ex:
        if t.HasStarted():
            try:
                t.RollBack()
            except Exception:
                pass
        output.print_md('**[ERROR] Transaction rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        log.append('FATAL: {0}'.format(ex))
        return (created, failed + 1, log, None)


# =============================================================================
# STEP 5 -- MAIN
# =============================================================================

def main():
    output.print_md('## Clash Openings')

    # ---- Auto-load bundled opening families (so no pre-load is needed) ------
    output.print_md('**[1.5] Ensuring opening families...**')
    try:
        preferred = _ensure_bundled_families()
    except Exception:
        output.print_md('**[WARN] Family auto-load failed; falling back to '
                        'loaded families:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        preferred = {'rect': None, 'round': None}

    # ---- Collect inputs ----------------------------------------------------
    output.print_md('**[2] Collecting input data...**')
    try:
        link_choices   = _list_mep_link_instances()
        family_choices = _list_void_family_symbols()
    except Exception:
        output.print_md('**[ERROR] Input collection failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Clash Openings', 'Failed to collect inputs. See output panel.')
        return

    if not link_choices:
        msg = ('No MEP link instances with ducts, pipes, cable trays, conduits '
               'or flex runs found in this document.\n\n'
               'Load the MEP model as a link first, then try again.')
        output.print_md('**[SKIP] {0}**'.format(msg.replace('\n', ' ')))
        TaskDialog.Show('Clash Openings', msg)
        return

    if not family_choices:
        msg = ('No void family available.\n\n'
               'The bundled "BEC Opening" families could not be found or '
               'loaded. Author them into the families/ folder beside this '
               'script (see families/FAMILY_SPEC.md), or load any non-hosted '
               'Generic Model family with "Cut with Voids When Loaded" '
               'enabled, then run this tool again.')
        output.print_md('**[SKIP] {0}**'.format(msg.replace('\n', ' ')))
        TaskDialog.Show('Clash Openings', msg)
        return

    output.print_md(
        '&nbsp;&nbsp;&nbsp;[OK] {0} MEP link(s), {1} void family type(s)'
        .format(len(link_choices), len(family_choices))
    )

    # ---- Screen 1: inputs --------------------------------------------------
    output.print_md('**[3] Launching input UI...**')
    try:
        input_win = OA_ClashOpeningsWindow(
            link_choices, family_choices,
            default_duct_mm=DEFAULT_DUCT_CLEARANCE_MM,
            default_pipe_mm=DEFAULT_PIPE_CLEARANCE_MM,
            default_other_mm=DEFAULT_OTHER_CLEARANCE_MM,
            preferred_rect_id=preferred.get('rect'),
            preferred_round_id=preferred.get('round'),
        )
        input_win.ShowDialog()
    except Exception as ex:
        output.print_md('**[ERROR] Input UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Clash Openings', 'UI failed:\n' + str(ex))
        return

    if input_win.result_action != 'detect':
        output.print_md('**[SKIP] User cancelled.**')
        return

    # ---- Resolve inputs ----------------------------------------------------
    link_inst   = doc.GetElement(ElementId(input_win.result_link_id))
    rect_symbol = doc.GetElement(ElementId(input_win.result_symbol_id))
    round_symbol = None
    if input_win.result_round_symbol_id is not None:
        round_symbol = doc.GetElement(ElementId(input_win.result_round_symbol_id))

    if link_inst is None or rect_symbol is None:
        output.print_md('**[ERROR] Selected link or family no longer exists.**')
        TaskDialog.Show('Clash Openings', 'Selection no longer valid. Re-open the tool.')
        return

    clearances = {
        'duct':  float(input_win.result_duct_mm)  * MM_TO_FT,
        'pipe':  float(input_win.result_pipe_mm)  * MM_TO_FT,
        'other': float(input_win.result_other_mm) * MM_TO_FT,
    }
    params = {
        'w':    input_win.result_param_w,
        'h':    input_win.result_param_h,
        'd':    input_win.result_param_d,
        'diam': input_win.result_param_diam,
    }

    try:
        link_name = link_inst.Name
    except Exception:
        link_name = 'id {0}'.format(input_win.result_link_id)
    output.print_md(
        '**Inputs:** link `{0}` | rect void `{1}` | round void `{2}` | '
        'clearances duct/pipe/other `{3}/{4}/{5} mm`'.format(
            link_name,
            _symbol_type_name(rect_symbol),
            _symbol_type_name(round_symbol) if round_symbol else '(none)',
            input_win.result_duct_mm,
            input_win.result_pipe_mm,
            input_win.result_other_mm,
        )
    )

    # ---- Pre-pass: existing tagged voids + levels --------------------------
    try:
        existing_locations = _collect_existing_void_locations()
    except Exception:
        output.print_md('**[WARN] Could not enumerate existing OA voids:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        existing_locations = []
    levels = get_all_levels(doc)
    output.print_md('**[Pre-pass] {0} existing OA void(s) -- will be skipped**'
                    .format(len(existing_locations)))

    # ---- Detection ---------------------------------------------------------
    output.print_md('**[4] Detecting clashes...**')
    clashes, skipped, det_errors = detect_clashes(
        link_inst, clearances, existing_locations, levels)
    for e in det_errors:
        output.print_md('- DETECT ERR: {0}'.format(e))
    output.print_md('**[4] Detected {0} new clash(es); {1} skipped (already exist)**'
                    .format(len(clashes), skipped))

    if not clashes:
        TaskDialog.Show(
            'Clash Openings',
            'No new clashes found.\n\n'
            '{0} clash(es) skipped as already-placed openings.'.format(skipped))
        return

    # ---- Screen 2: preview -------------------------------------------------
    output.print_md('**[5] Launching preview UI...**')
    try:
        results_win = OA_ClashResultsWindow(clashes)
        results_win.ShowDialog()
    except Exception as ex:
        output.print_md('**[ERROR] Preview UI failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Clash Openings', 'Preview UI failed:\n' + str(ex))
        return

    if results_win.result_action != 'place':
        output.print_md('**[SKIP] User cancelled at preview.**')
        return

    selected = [c for c in clashes if c.IsSelected]
    if not selected:
        output.print_md('**[SKIP] No clashes selected.**')
        TaskDialog.Show('Clash Openings', 'No openings were selected to place.')
        return

    # ---- Placement ---------------------------------------------------------
    output.print_md('**[6] Placing {0} void(s)...**'.format(len(selected)))
    created, failed, log, schedule = place_selected(
        selected, rect_symbol, round_symbol, params)

    # ---- Summary -----------------------------------------------------------
    output.print_md('---')
    output.print_md(
        '## Summary -- Clash Openings\n'
        '| Result | Count |\n'
        '|---|---|\n'
        '| [OK]    Created | {0} |\n'
        '| [SKIP]  Skipped (already exists) | {1} |\n'
        '| [SKIP]  Deselected | {2} |\n'
        '| [ERROR] Failed  | {3} |'.format(
            created, skipped, len(clashes) - len(selected), failed)
    )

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
        'Clash Openings -- Done',
        'Clash Openings complete.\n\n'
        '[OK]    Created  : {0}\n'
        '[SKIP]  Skipped  : {1}\n'
        '[FAIL]  Failed   : {2}\n\n'
        'See the "{3}" schedule for the full opening list.'
        .format(created, skipped, failed, SCHEDULE_NAME)
    )


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
