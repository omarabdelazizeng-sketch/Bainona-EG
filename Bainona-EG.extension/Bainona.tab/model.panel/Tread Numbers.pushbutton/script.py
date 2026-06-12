# -*- coding: utf-8 -*-
# Tread Numbers -- number stair treads with styled, optionally-circled annotations.
# Author: Omar Abdelaziz

from __future__ import division

__title__  = 'Tread Numbers'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0
Date    = 12.06.2026
_____________________________________________________________________
Description:

Numbers stair treads with a fully-styled, optionally-circled annotation
-- the graphic control Revit's native Tread Number tool refuses to give
(no font, colour or line control, and no circle).

Reads the geometry of the stairs you pick, computes each tread position
from the run's stairs-path, and places one instance of a bundled Generic
Annotation family (a "Number" label + a toggleable circle) per tread.
Numbering runs CONTINUOUSLY up through every run of a stair
(run 1 = 1-9, run 2 = 10-18, ...).

Host AND linked stairs (auto): if the open model owns stairs you pick
those directly; otherwise you pick stairs INSIDE links and the numbers
are placed in the host view, mapped by the link transform. Common case:
annotating structural-link stairs on an architectural plan.

_____________________________________________________________________
How-To:

1. Open a plan view (floor / ceiling / structural / area).
2. Click the button, pick the stair(s) -- host or linked -- then Finish.
3. Choose the family, start number, circle on/off and path offset.
4. Click Place. Review the report.

_____________________________________________________________________
Graphic control:

Font / size / colour come from the family's label text type; the circle
weight / colour / pattern come from the family's "Circle" subcategory in
Object Styles. Edit those once and every placed number follows. See
families/FAMILY_SPEC.md to author the bundled "Bainona_TreadNumber".

_____________________________________________________________________
Notes:

- Treads per run come straight from StairsRun.ActualTreadsNumber (the
  stairs-path divides into exactly that many tread-depth segments).
- Annotations are placed once; re-run after editing the stair to refresh.
- Sketch-based (pre-2013) stairs expose no runs and are skipped/reported.
_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import os
import traceback

import clr

from Autodesk.Revit.DB import (
    BuiltInCategory,
    Element,
    ElementId,
    FamilySource,
    FamilySymbol,
    FilteredElementCollector,
    IFamilyLoadOptions,
    RevitLinkInstance,
    Transaction,
    Transform,
    ViewType,
    XYZ,
)
from Autodesk.Revit.DB.Architecture import Stairs, StairsRun
from Autodesk.Revit.UI import TaskDialog
from Autodesk.Revit.UI.Selection import ISelectionFilter, ObjectType
from pyrevit import script as pyscript

from oa_utils import iter_with_progress
from bainona.params import set_param
from tn_window import FamilyChoice, OA_TreadNumberWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document


# =============================================================================
# CONFIG
# =============================================================================

FAMILIES_DIR        = os.path.join(os.path.dirname(__file__), 'families')
BUNDLED_FAMILY_NAME = 'Bainona_TreadNumber'
BUNDLED_FAMILY_FILE = 'Bainona_TreadNumber.rfa'

PARAM_NUMBER      = 'Number'        # instance Text  -- the visible number
PARAM_SHOW_CIRCLE = 'Show Circle'   # instance Yes/No -- circle visibility

MM_TO_FT = 1.0 / 304.8

# Plan-style views where stairs read in plan and a tread number belongs.
PLAN_VIEW_TYPES = (
    ViewType.FloorPlan,
    ViewType.CeilingPlan,
    ViewType.EngineeringPlan,
    ViewType.AreaPlan,
)


# =============================================================================
# SELECTION FILTER
# =============================================================================

OST_STAIRS_INT = -2000120   # BuiltInCategory.OST_Stairs


def _type_name(element):
    if element is None:
        return 'None'
    try:
        return element.GetType().Name
    except Exception:
        return '<?>'


def _cat_name(element):
    try:
        cat = element.Category
        return cat.Name if cat is not None else 'no category'
    except Exception:
        return 'no category'


def _elem_name(element):
    try:
        return Element.Name.GetValue(element)
    except Exception:
        return '<?>'


def _is_stairs(element):
    """True if element is a Stairs assembly. Type check first (most reliable
    across host/linked docs); category id as a fallback. Avoids depending on
    int(BuiltInCategory.OST_Stairs), which is unreliable in IronPython 2.7."""
    if element is None:
        return False
    try:
        if isinstance(element, Stairs):
            return True
    except Exception:
        pass
    try:
        cat = element.Category
        return cat is not None and cat.Id.IntegerValue == OST_STAIRS_INT
    except Exception:
        return False


def _resolve_stairs(element):
    """Return the Stairs assembly for a picked element: the element itself if it
    is a Stairs, or its parent Stairs if a StairsRun/landing was picked. None if
    neither."""
    if _is_stairs(element):
        return element
    try:
        if isinstance(element, StairsRun):
            return element.GetStairs()   # returns the parent Stairs directly
    except Exception:
        pass
    return None


class _StairFilter(ISelectionFilter):
    """Allow Stairs only.

    Host mode (link_mode=False): AllowElement receives host elements -> only
    Stairs pass. Link mode (link_mode=True): the user picks elements *inside*
    links; depending on the Revit version AllowElement is handed either the
    RevitLinkInstance or the linked element, so we accept both kinds here and
    re-validate that the resolved linked element is a Stairs after picking."""
    def __init__(self, link_mode):
        self._link_mode = link_mode

    def AllowElement(self, element):
        try:
            if self._link_mode:
                return isinstance(element, RevitLinkInstance) or _is_stairs(element)
            return _is_stairs(element)
        except Exception:
            return False

    def AllowReference(self, ref, point):
        # Validation of the linked element happens after PickObjects returns.
        return self._link_mode


def _host_has_stairs():
    """True if the host document itself contains any Stairs (so we pick host
    stairs); otherwise we fall back to picking stairs inside links."""
    try:
        return (FilteredElementCollector(doc)
                .OfCategory(BuiltInCategory.OST_Stairs)
                .WhereElementIsNotElementType()
                .GetElementCount()) > 0
    except Exception:
        return False


# =============================================================================
# FAMILY LOADING  (mirrors the Clash Openings auto-load pattern)
# =============================================================================

class _OverwriteLoadOptions(IFamilyLoadOptions):
    """Always overwrite the in-project copy so a re-authored .rfa takes effect
    on the next run with no manual Load Family step."""
    def OnFamilyFound(self, familyInUse, overwriteParameterValues):
        overwriteParameterValues.Value = True
        return True

    def OnSharedFamilyFound(self, sharedFamily, familyInUse, source,
                            overwriteParameterValues):
        source.Value = FamilySource.Family
        overwriteParameterValues.Value = True
        return True


def _symbol_type_name(sym):
    """FamilySymbol type name. clr.Convert avoids IronPython's 'Ambiguous match'
    on FamilySymbol.Name (the canonical pyRevit workaround)."""
    try:
        return clr.Convert(sym, Element).Name
    except Exception:
        try:
            return Element.Name.GetValue(sym)
        except Exception:
            return '<unnamed>'


def _find_bundled_symbol_id():
    """First FamilySymbol id of the bundled family, or None."""
    syms = (FilteredElementCollector(doc)
            .OfClass(FamilySymbol)
            .OfCategory(BuiltInCategory.OST_GenericAnnotation)
            .ToElements())
    for s in syms:
        try:
            if s.Family and s.Family.Name == BUNDLED_FAMILY_NAME:
                return s.Id.IntegerValue
        except Exception:
            continue
    return None


def _ensure_bundled_family():
    """Load -- and force-reload -- the bundled family if the .rfa is present, so
    the latest authored version is always used. Returns the bundled symbol id to
    pre-select, or None. A missing .rfa falls back to whatever is already loaded
    (or lets the user pick another annotation family). LoadFamily is a Revit
    write, so it runs in its own transaction here (never inside ShowDialog)."""
    path = os.path.join(FAMILIES_DIR, BUNDLED_FAMILY_FILE)
    if not os.path.exists(path):
        return _find_bundled_symbol_id()

    t = Transaction(doc, 'Tread Numbers -- Load family')
    try:
        t.Start()
        try:
            doc.LoadFamily(path, _OverwriteLoadOptions())
            output.print_md('&nbsp;&nbsp;&nbsp;[OK] Loaded/updated bundled family '
                            '`{0}` from families/'.format(BUNDLED_FAMILY_NAME))
        except Exception as ex:
            output.print_md('&nbsp;&nbsp;&nbsp;**[WARN]** Could not load '
                            '`{0}`: {1}'.format(BUNDLED_FAMILY_NAME, ex))
        t.Commit()
    except Exception:
        if t.HasStarted():
            try:
                t.RollBack()
            except Exception:
                pass

    return _find_bundled_symbol_id()


def _list_annotation_symbols():
    """FamilyChoice list for every Generic Annotation FamilySymbol in the doc,
    sorted by label. The user can use the bundled family or any other numbered
    annotation family they already have loaded."""
    out = []
    symbols = (FilteredElementCollector(doc)
               .OfClass(FamilySymbol)
               .OfCategory(BuiltInCategory.OST_GenericAnnotation)
               .ToElements())
    for sym in symbols:
        try:
            fam_name = sym.Family.Name
        except Exception:
            fam_name = '<unknown family>'
        label = '{0} : {1}'.format(fam_name, _symbol_type_name(sym))
        out.append(FamilyChoice(label, sym.Id.IntegerValue))
    out.sort(key=lambda c: c.Name.lower())
    return out


# =============================================================================
# STAIR GEOMETRY -> TREAD POINTS
# =============================================================================

def _stair_label(stair):
    try:
        return Element.Name.GetValue(stair)
    except Exception:
        try:
            return 'Stair {0}'.format(stair.Id.IntegerValue)
        except Exception:
            return 'Stair'


def _runs_bottom_to_top(stair):
    """Live StairsRun elements for the stair, sorted by base elevation so the
    continuous counter flows from the bottom run upward. Run ids resolve through
    the stair's OWN document -- which is the link document for a linked stair."""
    sdoc = stair.Document
    runs = [sdoc.GetElement(rid) for rid in stair.GetStairsRuns()]
    runs = [r for r in runs if r is not None]
    runs.sort(key=lambda r: r.BaseElevation)
    return runs


def _tread_count(run):
    """Number of treads to label in this run. StairsRun.ActualTreadsNumber gives
    it directly -- verified against real stairs: the stairs-path length divides
    into exactly ActualTreadsNumber tread-depth segments, so midpoints land on
    tread centres. This already accounts for whether the run begins/ends with a
    riser, so no +/-1 fudge is needed."""
    return max(1, int(run.ActualTreadsNumber))


def _eval_at_distance(curves, dist):
    """(point, unit_tangent) at arc-length `dist` along an ordered curve list.
    Works for single-line straight runs and multi-curve (L / winder) paths."""
    acc = 0.0
    last = len(curves) - 1
    for idx, c in enumerate(curves):
        length = c.Length
        if dist <= acc + length or idx == last:
            t = (dist - acc) / length if length > 1e-9 else 0.0
            t = min(1.0, max(0.0, t))
            d = c.ComputeDerivatives(t, True)   # normalized param in [0,1]
            try:
                tan = d.BasisX.Normalize()
            except Exception:
                tan = None
            return d.Origin, tan
        acc += length
    return None, None


def _tread_points(run, offset_ft, transform, view_z):
    """List of host-space placement points (one per tread) along the run's
    stairs-path. Each raw path point/tangent is mapped to host coordinates by
    `transform` (identity for host stairs, the link transform for linked
    stairs), optionally pushed sideways by offset_ft along the host-space path
    normal, and flattened to the view plane (Z = view_z) so the annotation sits
    on the active plan regardless of the stair's real elevation."""
    loop = run.GetStairsPath()
    curves = [c for c in loop]
    if not curves:
        return []

    total = sum(c.Length for c in curves)
    n = _tread_count(run)
    if n <= 0 or total <= 1e-9:
        return []

    seg = total / n
    pts = []
    for i in range(n):
        raw_pt, raw_tan = _eval_at_distance(curves, (i + 0.5) * seg)
        if raw_pt is None:
            continue
        pt = transform.OfPoint(raw_pt)
        if offset_ft and raw_tan is not None:
            try:
                tan = transform.OfVector(raw_tan).Normalize()
                normal = XYZ(-tan.Y, tan.X, 0.0)
                pt = pt.Add(normal.Multiply(offset_ft))
            except Exception:
                pass
        pts.append(XYZ(pt.X, pt.Y, view_z))
    return pts


# =============================================================================
# MAIN
# =============================================================================

def main():
    output.print_md('## Tread Numbers')

    # [1] Validate context
    view = uidoc.ActiveView
    if view is None or view.ViewType not in PLAN_VIEW_TYPES:
        output.print_md('**[SKIP] Active view is not a plan view.**')
        TaskDialog.Show(__title__,
                        'Open a plan view (floor / ceiling / structural / area) '
                        'and run again.')
        return

    # [2] Pick stairs interactively. Auto-detect mode: number host stairs if the
    # open model owns any, else pick stairs inside links.
    link_mode = not _host_has_stairs()
    obj_type  = ObjectType.LinkedElement if link_mode else ObjectType.Element
    prompt = ('Select LINKED stairs to number, then click Finish'
              if link_mode else 'Select stairs to number, then click Finish')
    output.print_md('**[1] Pick the stair(s) to number...** ({0} stairs)'.format(
        'linked' if link_mode else 'host'))
    try:
        refs = uidoc.Selection.PickObjects(obj_type, _StairFilter(link_mode), prompt)
    except Exception:
        output.print_md('**[SKIP] Selection cancelled.**')
        return

    # Resolve picks into (stair_element, host_transform) pairs. For linked picks
    # the stair lives in the link document and is mapped by the link transform.
    picks = []    # (Stairs, Transform)
    drops = []    # human-readable reasons a reference was dropped (diagnostics)
    for r in refs:
        if link_mode:
            link_inst = doc.GetElement(r.ElementId)
            if not isinstance(link_inst, RevitLinkInstance):
                drops.append('host elem {0} is {1}, not a link'.format(
                    r.ElementId, _type_name(link_inst)))
                continue
            ldoc = link_inst.GetLinkDocument()
            if ldoc is None:
                drops.append('link "{0}" not loaded'.format(_elem_name(link_inst)))
                continue
            linked = ldoc.GetElement(r.LinkedElementId)
            stair = _resolve_stairs(linked)
            if stair is None:
                drops.append('linked elem is {0} ({1}), not a stair'.format(
                    _type_name(linked), _cat_name(linked)))
                continue
            picks.append((stair, link_inst.GetTotalTransform()))
        else:
            stair = _resolve_stairs(doc.GetElement(r.ElementId))
            if stair is None:
                drops.append('host elem {0} is not a stair'.format(r.ElementId))
                continue
            picks.append((stair, Transform.Identity))

    if not picks:
        detail = '\n'.join('- ' + d for d in drops[:8]) if drops else '- (no references returned)'
        msg = ('Picked {0} reference(s) in {1} mode, but none resolved to a '
               'stair:\n\n{2}'.format(len(refs), 'LINKED' if link_mode else 'HOST', detail))
        output.print_md('**[SKIP] No stairs resolved.**\n\n{0}'.format(detail))
        TaskDialog.Show(__title__, msg)
        return
    output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0} stair(s)'.format(len(picks)))

    # [3] Ensure bundled family + collect annotation choices
    preselect = _ensure_bundled_family()
    choices = _list_annotation_symbols()
    if not choices:
        output.print_md('**[SKIP] No Generic Annotation family available.**')
        TaskDialog.Show(__title__,
                        'No Generic Annotation family is available.\n\n'
                        'Author families/Bainona_TreadNumber.rfa (see '
                        'families/FAMILY_SPEC.md) or load a numbered annotation '
                        'family, then run again.')
        return

    # [4] Options dialog (no Revit writes inside)
    output.print_md('**[2] Launching options...**')
    try:
        window = OA_TreadNumberWindow(choices, preselect)
        window.ShowDialog()
    except Exception:
        output.print_md('**[ERROR] UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show(__title__, 'UI failed to load (see output panel).')
        return

    if window.result_action != 'place':
        output.print_md('**[SKIP] User cancelled.**')
        return

    p           = window.result_params
    symbol      = doc.GetElement(ElementId(p['symbol_id']))
    if symbol is None:
        output.print_md('**[SKIP] Chosen family no longer available.**')
        return
    offset_ft   = p['offset_mm'] * MM_TO_FT
    show_circle = p['show_circle']
    start       = p['start_number']

    # View plane elevation -- placed annotations are flattened onto it.
    view_z = 0.0
    try:
        lvl = view.GenLevel
        if lvl is not None:
            view_z = lvl.Elevation
    except Exception:
        pass

    # [5] Build placement tasks (pure reads, before the transaction)
    tasks   = []   # (XYZ point, int number)
    skipped = []   # (stair label, reason)
    for stair, transform in picks:
        try:
            runs = _runs_bottom_to_top(stair)
        except Exception as ex:
            skipped.append((_stair_label(stair), 'no runs ({0})'.format(ex)))
            continue
        if not runs:
            skipped.append((_stair_label(stair), 'no runs (sketch-based stair?)'))
            continue
        counter = start
        for run in runs:
            try:
                pts = _tread_points(run, offset_ft, transform, view_z)
            except Exception as ex:
                skipped.append((_stair_label(stair), 'run failed ({0})'.format(ex)))
                continue
            for pt in pts:
                tasks.append((pt, counter))
                counter += 1

    if not tasks:
        output.print_md('**[SKIP] No treads computed on the selected stair(s).**')
        TaskDialog.Show(__title__, 'No treads found on the selected stair(s).')
        return

    # [6] Place (single transaction)
    output.print_md('**[3] Placing {0} tread number(s)...**'.format(len(tasks)))
    placed = 0
    t = Transaction(doc, 'Number stair treads')
    try:
        t.Start()
        if not symbol.IsActive:
            symbol.Activate()
            doc.Regenerate()
        for pt, num in iter_with_progress(tasks, 'Placing tread numbers'):
            try:
                inst = doc.Create.NewFamilyInstance(pt, symbol, view)
            except Exception:
                continue
            set_param(inst, PARAM_NUMBER, str(num))
            set_param(inst, PARAM_SHOW_CIRCLE, 1 if show_circle else 0)
            placed += 1
        t.Commit()
    except Exception as ex:
        if t.HasStarted():
            try:
                t.RollBack()
            except Exception:
                pass
        output.print_md('**[ERROR] Placement rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show(__title__, 'Failed:\n' + str(ex))
        return

    # [7] Report
    output.print_md('---')
    output.print_md('**[OK]** Placed **{0}** tread number(s) on **{1}** stair(s).'.format(
        placed, len(picks)))
    if skipped:
        output.print_md('**Skipped:**')
        for label, reason in skipped:
            output.print_md('- {0} -- {1}'.format(label, reason))
    TaskDialog.Show(
        __title__,
        'Done.\n\n'
        'Tread numbers placed : {0}\n'
        'Stairs               : {1}\n'
        'Skipped              : {2}'.format(placed, len(picks), len(skipped)))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
