# -*- coding: utf-8 -*-
# Clash Openings -- detect MEP-vs-structural clashes and place cutting voids
# Author: Omar Abdelaziz

from __future__ import division

__title__  = 'Clash\nOpenings'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0
Date    = 15.05.2026
_____________________________________________________________________
Description:

Detects clashes between MEP elements (ducts + pipes) in a LINKED
model and structural elements in the HOST (current) document, then
places a void family at each clash, aligned to the MEP run, sized
to the MEP cross-section + clearance, and cuts the structural
element via InstanceVoidCutUtils.

_____________________________________________________________________
Run from the STRUCTURAL model:

Revit will not let you modify linked elements. The openings have to
be created in the file that owns the structural elements -- so load
the MEP model as a link, open the STRUCTURAL model, and run this
button from there.

_____________________________________________________________________
Required void family:

A non-hosted Generic Model with three Length instance parameters:
   "Width"   -> opening width   (family local X)
   "Height"  -> opening height  (family local Z)
   "Depth"   -> opening depth   (family local Y, along the MEP run)

Family origin at the CENTER of the void. Tick "Cut with Voids When
Loaded" in family category settings.

_____________________________________________________________________
How-To:

1. Click the button.
2. Pick the MEP link instance from the dropdown.
3. Pick the void family type.
4. Confirm clearances (default 100 mm ducts / 50.8 mm pipes).
5. Click Run. Review the per-clash report in the pyRevit output.

_____________________________________________________________________
Re-run safety:

Every placed void is tagged Comments = "OA_CLASH_OPENING". On a
re-run the script collects all existing tagged voids and skips any
clash whose midpoint is within ~15 mm of an existing tag. Safe to
run multiple times against the same model.

_____________________________________________________________________
Notes:

- Pipe openings are rectangular, not round (by design).
- Round ducts are treated as rectangular W = H = diameter.
- Sloped MEP elements get full 3D rotation applied to the void.
- Insulation thickness is NOT added to the opening.
- No merging of nearby openings in v1.
- Foundations and in-place families may refuse InstanceVoidCutUtils;
  those are logged and must be cut manually.

_____________________________________________________________________
TODO:
[FEATURE] - Clash preview list (v2 Full UI)
[FEATURE] - Cable trays, conduits, flex duct
[FEATURE] - Round pipe openings (round void family)
[FEATURE] - Insulation thickness add-on

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import math
import traceback

import clr

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    Element,
    ElementId,
    FailureProcessingResult,
    FailureSeverity,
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
from Autodesk.Revit.DB import IFailuresPreprocessor
from Autodesk.Revit.DB.Mechanical import Duct
from Autodesk.Revit.DB.Plumbing import Pipe
from Autodesk.Revit.DB.Structure import StructuralType
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from co_window import LinkChoice, FamilyChoice, OA_ClashOpeningsWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document

output.print_md('**[STEP 1] Imports -- OK**')


# =============================================================================
# CONFIG
# =============================================================================

# Void family instance parameters -- defaults; overridden by UI text fields.
# dx = opening width, dz = opening height, dy = depth along the MEP run.
DEFAULT_PARAM_WIDTH  = 'dx'
DEFAULT_PARAM_HEIGHT = 'dz'
DEFAULT_PARAM_DEPTH  = 'dy'

# 1 inch added each side along Depth so the void always pokes through both faces
DEPTH_EXTRA_FT = 1.0 / 12.0

MM_TO_FT = 1.0 / 304.8

# Tag written to each placed void's Comments parameter
COMMENTS_TAG = 'OA_CLASH_OPENING'

# Re-run skip tolerance: two voids whose midpoints are within this distance
# are considered the same clash. 0.05 ft = ~15 mm.
SKIP_TOLERANCE_FT = 0.05


# =============================================================================
# FAILURES PREPROCESSOR
# =============================================================================

class _ClashFailuresPreprocessor(IFailuresPreprocessor):
    """Auto-resolve rotation and void-cut errors at commit time.

    When Revit detects 'Can't rotate element into this position' or
    'Can't cut instance(s) out of its host', we resolve the failure
    (which deletes the offending instance) rather than surfacing
    hundreds of error dialogs.
    """

    def __init__(self):
        self.deleted_ids = []   # track what we had to remove

    def PreprocessFailures(self, failures_accessor):
        needs_retry = False
        for msg in list(failures_accessor.GetFailureMessages()):
            sev = msg.GetSeverity()
            if sev == FailureSeverity.Warning:
                failures_accessor.DeleteWarning(msg)
                continue
            if sev == FailureSeverity.Error:
                # Track failing element ids
                for eid in list(msg.GetFailingElementIds()):
                    try:
                        self.deleted_ids.append(eid.IntegerValue)
                    except Exception:
                        pass
                # Resolve the failure (applies default resolution,
                # typically 'Delete Instance(s)')
                try:
                    failures_accessor.ResolveFailure(msg)
                    needs_retry = True
                except Exception:
                    pass
        if needs_retry:
            return FailureProcessingResult.ProceedWithCommit
        return FailureProcessingResult.Continue

# Defaults shown in the dialog
DEFAULT_DUCT_CLEARANCE_MM = 100.0
DEFAULT_PIPE_CLEARANCE_MM = 50.8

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


def find_curve_solid_intersection(curve, struct_element):
    """
    Returns (midpoint, depth_along_curve, entry_pt, exit_pt) of the curve
    passing through any solid of struct_element, or None if no intersection.
    Handles structural elements whose geometry consists of multiple solids.
    """
    solids = get_element_solids(struct_element)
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

    If a rotation fails (geometric constraint in the family), the instance
    is left at its default orientation rather than crashing.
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

    from Autodesk.Revit.DB import ElementTransformUtils
    inst = doc.Create.NewFamilyInstance(
        midpoint, void_symbol, StructuralType.NonStructural
    )

    try:
        if abs(z_angle) > 1e-9:
            axis_z = Line.CreateBound(midpoint, midpoint + XYZ.BasisZ)
            ElementTransformUtils.RotateElement(doc, inst.Id, axis_z, z_angle)

        if abs(slope) > 1e-9:
            axis_s = Line.CreateBound(midpoint, midpoint + slope_axis)
            ElementTransformUtils.RotateElement(doc, inst.Id, axis_s, slope)
    except Exception:
        # Rotation failed -- leave instance at default orientation.
        # Better to have an unrotated void than a rejected one.
        pass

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


def get_mep_section(mep_elem, is_duct):
    """Return (width_ft, height_ft) cross-section. None if not derivable."""
    try:
        if is_duct:
            # Rectangular duct: Width x Height properties
            try:
                return (float(mep_elem.Width), float(mep_elem.Height))
            except Exception:
                pass
            # Round duct: Diameter property
            try:
                d = float(mep_elem.Diameter)
                if d > 1e-9:
                    return (d, d)
            except Exception:
                pass
            # Fallback: BuiltInParameter for duct diameter
            d = _try_double_param(mep_elem, BuiltInParameter.RBS_CURVE_DIAMETER_PARAM)
            if d:
                return (d, d)
            # Connector fallback
            d = _connector_diameter(mep_elem)
            if d:
                return (d, d)
        else:
            # ---- PIPE fallbacks (ordered most-to-least reliable) ----

            # 1. Direct .Diameter property
            try:
                d = float(mep_elem.Diameter)
                if d > 1e-9:
                    return (d, d)
            except Exception:
                pass

            # 2. BuiltInParameter: pipe diameter
            d = _try_double_param(mep_elem, BuiltInParameter.RBS_PIPE_DIAMETER_PARAM)
            if d:
                return (d, d)

            # 3. BuiltInParameter: outer diameter
            d = _try_double_param(mep_elem, BuiltInParameter.RBS_PIPE_OUTER_DIAMETER)
            if d:
                return (d, d)

            # 4. BuiltInParameter: inner diameter
            d = _try_double_param(mep_elem, BuiltInParameter.RBS_PIPE_INNER_DIAM_PARAM)
            if d:
                return (d, d)

            # 5. BuiltInParameter: generic curve diameter
            d = _try_double_param(mep_elem, BuiltInParameter.RBS_CURVE_DIAMETER_PARAM)
            if d:
                return (d, d)

            # 6. ConnectorManager radius * 2
            d = _connector_diameter(mep_elem)
            if d:
                return (d, d)

            # 7. Name-based search: any parameter containing "diameter" or "radius"
            try:
                for p in mep_elem.Parameters:
                    try:
                        pname = p.Definition.Name.lower()
                        v = p.AsDouble()
                        if v <= 1e-9:
                            continue
                        if 'diameter' in pname:
                            return (v, v)
                        if 'radius' in pname:
                            return (2.0 * v, 2.0 * v)
                    except Exception:
                        continue
            except Exception:
                pass

            # 8. Log the failure so user can diagnose
            try:
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;**[WARN]** Could not read section '
                    'for Pipe id {0} -- skipping'.format(mep_elem.Id))
            except Exception:
                pass

        return None
    except Exception:
        return None


# =============================================================================
# STEP 3 -- DATA COLLECTION (read-only, runs before ShowDialog)
# =============================================================================

def _list_mep_link_instances():
    """
    Returns a list of LinkChoice for every loaded RevitLinkInstance that
    contains at least one Duct or Pipe in its link document.
    """
    out = []
    all_links = (FilteredElementCollector(doc)
                 .OfClass(RevitLinkInstance)
                 .ToElements())
    for inst in all_links:
        link_doc = None
        try:
            link_doc = inst.GetLinkDocument()
        except Exception:
            link_doc = None
        if link_doc is None:
            continue  # link not loaded

        # Quick presence check -- single element is enough to qualify
        try:
            has_duct = (FilteredElementCollector(link_doc)
                        .OfClass(Duct)
                        .WhereElementIsNotElementType()
                        .FirstElement() is not None)
        except Exception:
            has_duct = False
        try:
            has_pipe = (FilteredElementCollector(link_doc)
                        .OfClass(Pipe)
                        .WhereElementIsNotElementType()
                        .FirstElement() is not None)
        except Exception:
            has_pipe = False
        if not (has_duct or has_pipe):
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
        # Fall back to the SYMBOL_NAME_PARAM read if the cast ever fails
        try:
            p = sym.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
            if p is not None:
                return p.AsString() or '<unnamed>'
        except Exception:
            pass
        return '<unnamed>'


def _list_void_family_symbols():
    """
    Returns a list of FamilyChoice for every Generic Model FamilySymbol in
    the doc. The script does not pre-filter by parameter contract because
    Width/Height/Depth are *instance* parameters per the README and don't
    appear on the FamilySymbol -- a runtime probe would require placing
    a throwaway instance. Instead, set_param() silently skips missing
    parameters at placement time, so a wrong pick just produces an
    un-sized void (which the user notices immediately) rather than a crash.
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


def _collect_existing_void_locations(symbol_id):
    """
    Returns a list of XYZ midpoints for every Generic Model instance in
    the host doc whose Comments parameter equals COMMENTS_TAG.

    symbol_id is unused for filtering (we accept any tagged void regardless
    of family symbol -- the tag is the authoritative marker) but is kept
    in the signature for future per-family filtering.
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
# STEP 4 -- ACTION (single transaction)
# =============================================================================

def _run_clash_detection(link_inst, void_symbol, duct_clearance_ft,
                         pipe_clearance_ft, existing_locations,
                         param_w='Width', param_h='Height', param_d='Depth',
                         pipe_void_symbol=None,
                         pipe_param_dia='Diameter', pipe_param_d='Depth'):
    """
    Single-transaction sweep: iterate every MEP duct/pipe in the link,
    test against every structural element in the host doc, place a void
    at each clash, and cut the struct element.

    void_symbol      -- rectangular void family for ducts (W x H x D)
    pipe_void_symbol -- circular void family for pipes (Diameter x Depth).
                        If None, falls back to void_symbol for pipes too.

    Returns (created_count, skipped_count, failed_count, log_lines).
    """
    created  = 0
    skipped  = 0
    failed   = 0
    log      = []

    # ---- [1] Inputs validated ----------------------------------------------
    link_doc = link_inst.GetLinkDocument()
    if link_doc is None:
        log.append('ERROR: MEP link is not loaded.')
        return (0, 0, 1, log)
    output.print_md('**[1] Inputs validated -- OK**')

    # ---- [2-A] Link transform ----------------------------------------------
    try:
        link_transform = link_inst.GetTotalTransform()
    except Exception as ex:
        log.append('ERROR [2-A]: GetTotalTransform failed: {0}'.format(ex))
        return (0, 0, 1, log)
    output.print_md('**[2-A] Link transform retrieved -- OK**')

    # ---- [2-B] MEP elements from link --------------------------------------
    ducts = list(FilteredElementCollector(link_doc).OfClass(Duct)
                 .WhereElementIsNotElementType().ToElements())
    pipes = list(FilteredElementCollector(link_doc).OfClass(Pipe)
                 .WhereElementIsNotElementType().ToElements())
    mep_items = [(e, True) for e in ducts] + [(e, False) for e in pipes]
    output.print_md(
        '**[2-B] MEP collected -- {0} duct(s), {1} pipe(s) -- OK**'
        .format(len(ducts), len(pipes))
    )

    # ---- [3] Structural elements from host ---------------------------------
    structural_elements = []
    per_cat_counts = []
    for cat in STRUCT_CATEGORIES:
        elems = (FilteredElementCollector(doc)
                 .OfCategory(cat)
                 .WhereElementIsNotElementType()
                 .ToElements())
        structural_elements.extend(elems)
        per_cat_counts.append('{0}: {1}'.format(str(cat).split('.')[-1], len(elems)))
    output.print_md(
        '**[3] Structural collected -- {0} total ({1}) -- OK**'
        .format(len(structural_elements), ', '.join(per_cat_counts))
    )

    if not mep_items or not structural_elements:
        log.append('Nothing to do: empty MEP or structural set.')
        return (0, 0, 0, log)

    # ---- Transaction begins ------------------------------------------------
    t = Transaction(doc, 'Clash Openings -- Create voids')
    try:
        t.Start()

        # [4] Activate void symbols if needed
        for _sym, _label in [(void_symbol, 'duct'), (pipe_void_symbol, 'pipe')]:
            if _sym is None:
                continue
            if not _sym.IsActive:
                _sym.Activate()
                doc.Regenerate()
                output.print_md('**[4] {0} void family symbol activated -- OK**'.format(_label))
            else:
                output.print_md('**[4] {0} void family symbol already active -- OK**'.format(_label))

        # If no separate pipe void, fall back to the duct void
        if pipe_void_symbol is None:
            pipe_void_symbol = void_symbol
            pipe_param_dia = param_w   # use width as diameter
            pipe_param_d   = param_d

        # [4-B] Detect if dimension params are TYPE or INSTANCE params
        #       for DUCT void (rectangular)
        duct_use_type = False
        try:
            _test = doc.Create.NewFamilyInstance(
                XYZ.Zero, void_symbol, StructuralType.NonStructural)
            doc.Regenerate()
            _tp = _test.LookupParameter(param_w)
            if _tp is not None:
                _orig = _tp.AsDouble()
                _probe = _orig + 1.0
                _tp.Set(_probe)
                _readback = _tp.AsDouble()
                if abs(_readback - _probe) > 1e-4:
                    duct_use_type = True
                else:
                    _tp.Set(_orig)
            doc.Delete(_test.Id)
            doc.Regenerate()
        except Exception:
            pass

        # [4-C] Detect for PIPE void (circular)
        pipe_use_type = False
        try:
            _test = doc.Create.NewFamilyInstance(
                XYZ.Zero, pipe_void_symbol, StructuralType.NonStructural)
            doc.Regenerate()
            _tp = _test.LookupParameter(pipe_param_dia)
            if _tp is not None:
                _orig = _tp.AsDouble()
                _probe = _orig + 1.0
                _tp.Set(_probe)
                _readback = _tp.AsDouble()
                if abs(_readback - _probe) > 1e-4:
                    pipe_use_type = True
                else:
                    _tp.Set(_orig)
            doc.Delete(_test.Id)
            doc.Regenerate()
        except Exception:
            pass

        output.print_md(
            '**[4-B] Duct void: {0} params | Pipe void: {1} params**'
            .format('TYPE' if duct_use_type else 'INSTANCE',
                    'TYPE' if pipe_use_type else 'INSTANCE'))

        _duct_type_cache = {}
        _pipe_type_cache = {}

        def _safe_name(elem):
            """Get the name string from an Element, IronPython-safe."""
            try:
                n = elem.Name
                # In IronPython elem.Name may return a .NET descriptor
                # instead of the string value. Calling str() coerces it.
                return str(n) if n is not None else ''
            except Exception:
                return ''

        def _find_existing_type(family, name):
            """Search a family for an existing type by name."""
            for tid in family.GetFamilySymbolIds():
                existing = doc.GetElement(tid)
                if existing is not None and _safe_name(existing) == name:
                    if not existing.IsActive:
                        existing.Activate()
                    return existing
            return None

        def _get_duct_sized_symbol(w_ft, h_ft, d_ft):
            """Get/create rect FamilySymbol for duct voids."""
            w_mm = round(w_ft / MM_TO_FT, 1)
            h_mm = round(h_ft / MM_TO_FT, 1)
            d_mm = round(d_ft / MM_TO_FT, 1)
            key = (w_mm, h_mm, d_mm)
            if key in _duct_type_cache:
                return _duct_type_cache[key]
            type_name = 'OA_{0:.0f}x{1:.0f}x{2:.0f}'.format(w_mm, h_mm, d_mm)
            found = _find_existing_type(void_symbol.Family, type_name)
            if found is not None:
                _duct_type_cache[key] = found
                return found
            try:
                new_sym = void_symbol.Duplicate(type_name)
            except Exception:
                # Type name collision from a previous run -- re-search
                found = _find_existing_type(void_symbol.Family, type_name)
                if found is not None:
                    _duct_type_cache[key] = found
                    return found
                raise
            pw = new_sym.LookupParameter(param_w)
            ph = new_sym.LookupParameter(param_h)
            pd = new_sym.LookupParameter(param_d)
            if pw: pw.Set(float(w_ft))
            if ph: ph.Set(float(h_ft))
            if pd: pd.Set(float(d_ft))
            if not new_sym.IsActive:
                new_sym.Activate()
            _duct_type_cache[key] = new_sym
            return new_sym

        def _get_pipe_sized_symbol(r_ft, d_ft):
            """Get/create circular FamilySymbol for pipe voids.
            r_ft is the RADIUS in feet (not diameter).
            Also sets dx, dy to 2*R and dz to depth so the full
            void geometry is properly sized (family formulas may
            not re-evaluate during Duplicate).
            """
            r_mm = round(r_ft / MM_TO_FT, 1)
            d_mm = round(d_ft / MM_TO_FT, 1)
            key = (r_mm, d_mm)
            if key in _pipe_type_cache:
                return _pipe_type_cache[key]
            type_name = 'OA_R{0:.0f}x{1:.0f}'.format(r_mm, d_mm)
            found = _find_existing_type(pipe_void_symbol.Family, type_name)
            if found is not None:
                _pipe_type_cache[key] = found
                return found
            try:
                new_sym = pipe_void_symbol.Duplicate(type_name)
            except Exception:
                # Type name collision from a previous run -- re-search
                found = _find_existing_type(pipe_void_symbol.Family, type_name)
                if found is not None:
                    _pipe_type_cache[key] = found
                    return found
                raise
            # Set all dimension params to ensure formulas don't leave
            # huge defaults (dx=700, dy=650) that exceed the host.
            dia_ft = 2.0 * r_ft
            for pname, pval in [
                (pipe_param_dia, r_ft),     # R
                (pipe_param_d,   d_ft),     # dz (depth/height)
                ('dx',           dia_ft),   # bounding width
                ('dy',           d_ft),     # bounding depth
            ]:
                pp = new_sym.LookupParameter(pname)
                if pp is not None and not pp.IsReadOnly:
                    try:
                        pp.Set(float(pval))
                    except Exception:
                        pass
            if not new_sym.IsActive:
                new_sym.Activate()
            _pipe_type_cache[key] = new_sym
            return new_sym

        # [5-A] Clash detection loop ----------------------------------------
        output.print_md(
            '**[5-A] Clash detection: {0} MEP x {1} struct -- start**'
            .format(len(mep_items), len(structural_elements))
        )

        for mep_elem, is_duct in mep_items:
            try:
                loc = mep_elem.Location
                if not isinstance(loc, LocationCurve):
                    continue

                section = get_mep_section(mep_elem, is_duct)
                if section is None:
                    continue
                w_mep, h_mep = section

                clearance = duct_clearance_ft if is_duct else pipe_clearance_ft
                opening_w = w_mep + 2.0 * clearance
                opening_h = h_mep + 2.0 * clearance

                # Curve in HOST coordinates
                curve = loc.Curve.CreateTransformed(link_transform)
                cp0 = curve.GetEndPoint(0)
                cp1 = curve.GetEndPoint(1)
                if cp0.DistanceTo(cp1) < 1e-9:
                    continue
                mep_dir = (cp1 - cp0).Normalize()

                buffer_ft = clearance + 1.0  # broad-phase buffer

                for se in structural_elements:
                    try:
                        se_bb = se.get_BoundingBox(None)
                        if bbox_quick_reject(cp0, cp1, se_bb, buffer_ft):
                            continue

                        hit = find_curve_solid_intersection(curve, se)
                        if hit is None:
                            continue
                        midpt, depth, _entry, _exit = hit

                        # Re-run safety: skip if a tagged void is already here
                        already_done = False
                        for ep in existing_locations:
                            if midpt.DistanceTo(ep) < SKIP_TOLERANCE_FT:
                                already_done = True
                                break
                        if already_done:
                            skipped += 1
                            log.append(
                                'SKIP: existing OA void within tolerance -- '
                                '{0} {1} -> {2} {3}'.format(
                                    'Duct' if is_duct else 'Pipe',
                                    mep_elem.Id,
                                    se.Category.Name if se.Category else '?',
                                    se.Id,
                                ))
                            continue

                        # ---- Depth clamping --------------------------------
                        # Compute depth_ft BEFORE placement so sized types
                        # get the correct dimensions.
                        raw_depth = depth + 2.0 * DEPTH_EXTRA_FT
                        se_bb = se.get_BoundingBox(None)
                        if se_bb is not None:
                            bb_size = se_bb.Max - se_bb.Min
                            se_thickness = abs(
                                bb_size.X * mep_dir.X +
                                bb_size.Y * mep_dir.Y +
                                bb_size.Z * mep_dir.Z
                            )
                            if se_thickness > 1e-6:
                                depth_ft = min(raw_depth, se_thickness)
                            else:
                                depth_ft = raw_depth
                        else:
                            depth_ft = raw_depth

                        # ---- Place + tag + size + cut ----------------------
                        if is_duct:
                            # DUCT -- rectangular void
                            if duct_use_type:
                                sized_sym = _get_duct_sized_symbol(
                                    opening_w, opening_h, depth_ft)
                                void_inst = place_and_orient_void(
                                    midpt, mep_dir, sized_sym)
                            else:
                                void_inst = place_and_orient_void(
                                    midpt, mep_dir, void_symbol)
                        else:
                            # PIPE -- circular void (R = radius)
                            opening_r = max(opening_w, opening_h) / 2.0
                            if pipe_use_type:
                                sized_sym = _get_pipe_sized_symbol(
                                    opening_r, depth_ft)
                                void_inst = place_and_orient_void(
                                    midpt, mep_dir, sized_sym)
                            else:
                                void_inst = place_and_orient_void(
                                    midpt, mep_dir, pipe_void_symbol)
                        doc.Regenerate()

                        # Tag with Comments so re-runs can detect us
                        try:
                            cp = void_inst.get_Parameter(
                                BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
                            if cp is not None and not cp.IsReadOnly:
                                cp.Set(COMMENTS_TAG)
                        except Exception:
                            pass  # tag is opportunistic; missing tag != failure

                        # Set instance params (only when NOT using type params)
                        if is_duct and not duct_use_type:
                            ok_w, msg_w = set_param(void_inst, param_w,  opening_w)
                            ok_h, msg_h = set_param(void_inst, param_h, opening_h)
                            ok_d, msg_d = set_param(void_inst, param_d,  depth_ft)
                            if not (ok_w and ok_h and ok_d):
                                log.append(
                                    'PARAM FAIL on void {0}: W={1} H={2} D={3}'
                                    .format(
                                        void_inst.Id,
                                        'OK' if ok_w else 'FAIL ({0})'.format(msg_w),
                                        'OK' if ok_h else 'FAIL ({0})'.format(msg_h),
                                        'OK' if ok_d else 'FAIL ({0})'.format(msg_d),
                                    ))
                        elif not is_duct and not pipe_use_type:
                            opening_r = max(opening_w, opening_h) / 2.0
                            ok_r, msg_r = set_param(void_inst, pipe_param_dia, opening_r)
                            ok_d, msg_d = set_param(void_inst, pipe_param_d,   depth_ft)
                            if not (ok_r and ok_d):
                                log.append(
                                    'PARAM FAIL on void {0}: R={1} D={2}'
                                    .format(
                                        void_inst.Id,
                                        'OK' if ok_r else 'FAIL ({0})'.format(msg_r),
                                        'OK' if ok_d else 'FAIL ({0})'.format(msg_d),
                                    ))

                        # Track the new midpoint so two clashes in the same
                        # run cannot create duplicate voids at the same spot
                        existing_locations.append(midpt)

                        try:
                            if InstanceVoidCutUtils.CanBeCutWithVoid(se):
                                InstanceVoidCutUtils.AddInstanceVoidCut(doc, se, void_inst)
                            else:
                                log.append(
                                    'WARN: struct {0} ({1}) cannot be cut with void'
                                    .format(se.Id,
                                            se.Category.Name if se.Category else '?'))
                        except Exception as cut_err:
                            log.append('CUT FAIL: MEP {0} -> Struct {1}: {2}'
                                       .format(mep_elem.Id, se.Id, cut_err))

                        created += 1
                        log.append('OK: {0} {1} -> {2} {3}'.format(
                            'Duct' if is_duct else 'Pipe',
                            mep_elem.Id,
                            se.Category.Name if se.Category else '?',
                            se.Id,
                        ))

                    except Exception as se_err:
                        failed += 1
                        log.append('ERR struct {0}: {1} ({2})'.format(
                            se.Id, type(se_err).__name__, se_err))

            except Exception as mep_err:
                failed += 1
                try:
                    mep_id = mep_elem.Id
                except Exception:
                    mep_id = '?'
                log.append('ERR mep {0}: {1}'.format(mep_id, mep_err))

        # [6] Void cut results already logged inline above
        output.print_md('**[6] Void cut application -- {0} created, {1} skipped, {2} failed**'
                        .format(created, skipped, failed))

        # Attach failures preprocessor to handle rotation/cut errors at commit
        fp = _ClashFailuresPreprocessor()
        opts = t.GetFailureHandlingOptions()
        opts.SetFailuresPreprocessor(fp)
        t.SetFailureHandlingOptions(opts)

        t.Commit()

        # Report any auto-deleted voids
        if fp.deleted_ids:
            n_del = len(fp.deleted_ids)
            failed += n_del
            created = max(0, created - n_del)
            log.append(
                'AUTO-CLEANED: {0} void(s) auto-deleted by Revit '
                '(rotation / cut-out-of-host errors)'.format(n_del))
            output.print_md(
                '**[WARN] {0} void(s) auto-deleted -- '
                'rotation or cut-out-of-host error**'.format(n_del))

        return (created, skipped, failed, log)

    except Exception as ex:
        if t.HasStarted():
            try:
                t.RollBack()
            except Exception:
                pass
        output.print_md('**[ERROR] Transaction rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        log.append('FATAL: {0}'.format(ex))
        return (created, skipped, failed + 1, log)


# =============================================================================
# STEP 5 -- MAIN
# =============================================================================

def main():
    output.print_md('## Clash Openings')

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

    # Bail early with clear messages
    if not link_choices:
        msg = ('No MEP link instances with ducts or pipes found in this document.\n\n'
               'Load the MEP model as a link first, then try again.')
        output.print_md('**[SKIP] {0}**'.format(msg.replace('\n', ' ')))
        TaskDialog.Show('Clash Openings', msg)
        return

    if not family_choices:
        msg = ('No void family loaded in this project.\n\n'
               'Load a non-hosted Generic Model family with instance '
               'parameters Width / Height / Depth (and "Cut with Voids '
               'When Loaded" enabled) before running this tool.')
        output.print_md('**[SKIP] {0}**'.format(msg.replace('\n', ' ')))
        TaskDialog.Show('Clash Openings', msg)
        return

    output.print_md(
        '&nbsp;&nbsp;&nbsp;[OK] {0} MEP link(s), {1} void family type(s)'
        .format(len(link_choices), len(family_choices))
    )

    # ---- Show UI -----------------------------------------------------------
    output.print_md('**[3] Launching UI...**')
    try:
        window = OA_ClashOpeningsWindow(
            link_choices, family_choices,
            default_duct_mm=DEFAULT_DUCT_CLEARANCE_MM,
            default_pipe_mm=DEFAULT_PIPE_CLEARANCE_MM,
        )
        window.ShowDialog()
    except Exception as ex:
        output.print_md('**[ERROR] UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Clash Openings', 'UI failed:\n' + str(ex))
        return

    if window.result_action != 'run':
        output.print_md('**[SKIP] User cancelled.**')
        return

    # ---- Resolve the user's picks back to live Revit elements -------------
    link_inst   = doc.GetElement(ElementId(window.result_link_id))
    void_symbol = doc.GetElement(ElementId(window.result_symbol_id))
    pipe_void_symbol = doc.GetElement(ElementId(window.result_pipe_symbol_id))
    duct_clearance_ft = float(window.result_duct_mm) * MM_TO_FT
    pipe_clearance_ft = float(window.result_pipe_mm) * MM_TO_FT
    param_w = getattr(window, 'result_param_w', DEFAULT_PARAM_WIDTH)
    param_h = getattr(window, 'result_param_h', DEFAULT_PARAM_HEIGHT)
    param_d = getattr(window, 'result_param_d', DEFAULT_PARAM_DEPTH)
    pipe_param_dia = getattr(window, 'result_pipe_param_dia', 'Diameter')
    pipe_param_d   = getattr(window, 'result_pipe_param_d', 'Depth')

    if link_inst is None or void_symbol is None:
        output.print_md('**[ERROR] Selected link or family no longer exists in the document.**')
        TaskDialog.Show('Clash Openings', 'Selection no longer valid. Re-open the tool and try again.')
        return

    try:
        link_name = link_inst.Name
    except Exception:
        link_name = 'id {0}'.format(window.result_link_id)
    try:
        fam_name = void_symbol.Family.Name if void_symbol.Family else '?'
    except Exception:
        fam_name = '?'
    type_name = _symbol_type_name(void_symbol)
    try:
        pipe_fam_name = pipe_void_symbol.Family.Name if pipe_void_symbol and pipe_void_symbol.Family else '?'
    except Exception:
        pipe_fam_name = '?'
    pipe_type_name = _symbol_type_name(pipe_void_symbol) if pipe_void_symbol else '?'

    output.print_md(
        '**Inputs:** link `{0}` | duct void `{1} : {2}` | pipe void `{3} : {4}` '
        '| duct clearance `{5} mm` | pipe clearance `{6} mm`'
        .format(
            link_name,
            fam_name, type_name,
            pipe_fam_name, pipe_type_name,
            window.result_duct_mm,
            window.result_pipe_mm,
        )
    )

    # ---- Pre-pass: existing tagged voids -----------------------------------
    try:
        existing_locations = _collect_existing_void_locations(window.result_symbol_id)
    except Exception:
        output.print_md('**[WARN] Could not enumerate existing OA voids:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        existing_locations = []
    output.print_md('**[Pre-pass] {0} existing OA void(s) detected -- will be skipped**'
                    .format(len(existing_locations)))

    # ---- Run ---------------------------------------------------------------
    created, skipped, failed, log = _run_clash_detection(
        link_inst, void_symbol,
        duct_clearance_ft, pipe_clearance_ft,
        existing_locations,
        param_w=param_w, param_h=param_h, param_d=param_d,
        pipe_void_symbol=pipe_void_symbol,
        pipe_param_dia=pipe_param_dia, pipe_param_d=pipe_param_d,
    )

    # ---- Summary -----------------------------------------------------------
    output.print_md('---')
    output.print_md(
        '## Summary -- Clash Openings\n'
        '| Result | Count |\n'
        '|---|---|\n'
        '| [OK]    Created | {0} |\n'
        '| [SKIP]  Skipped (already exists) | {1} |\n'
        '| [ERROR] Failed  | {2} |'.format(created, skipped, failed)
    )
    output.print_md('**[7] Done.**')

    if log:
        output.print_md('**Per-clash log:**')
        for line in log:
            output.print_md('- {0}'.format(line))

    TaskDialog.Show(
        'Clash Openings -- Done',
        'Clash Openings complete.\n\n'
        '[OK]    Created  : {0}\n'
        '[SKIP]  Skipped  : {1}\n'
        '[FAIL]  Failed   : {2}'.format(created, skipped, failed)
    )


if __name__ == '__main__':
    main()
