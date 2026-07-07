# -*- coding: utf-8 -*-
# Tread Numbers -- number stair treads with styled, optionally-circled annotations.
# Author: Omar Abdelaziz

from __future__ import division

__title__  = 'Tread Numbers'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.2
Date    = 16.06.2026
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
3. The family is pre-picked to match the view scale (1-20 / 1-50 / 1-100 ...).
   Set start number, digits (leading zeros, e.g. 2 -> 01, 02), circle on/off,
   and the Placement controls (mirroring Revit's native Tread Number Graphics):
   Tag type (Tread/Riser), Display rule (All / Bottom / Top / Both ends /
   Every Nth), Offset from reference (along run), Justify (Back/Center/Front)
   + offset (across width), Orientation (Horizontal / Aligned to run).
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

import math
import os
import re
import traceback

import clr

from Autodesk.Revit.DB import (
    BuiltInCategory,
    Element,
    ElementId,
    ElementTransformUtils,
    FamilySource,
    FamilySymbol,
    FilteredElementCollector,
    IFamilyLoadOptions,
    Line,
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
# Base (fallback) family name; scale variants are named "<base>_1-<scale>",
# e.g. Bainona_TreadNumber_1-50. All .rfa in families/ are auto-loaded.
BUNDLED_FAMILY_NAME = 'Bainona_TreadNumber'

# Trailing "_1-<scale>" tag on a family name -> the view scale it is sized for.
_SCALE_RE = re.compile(r'_1-(\d+)$')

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
# FAMILY LOADING  (mirrors the Builder Work Manager auto-load pattern)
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


def _parse_scale(family_name):
    """Return the view scale a family is sized for from its '_1-<scale>' tag,
    e.g. 'Bainona_TreadNumber_1-50' -> 50. None if the name carries no tag."""
    if not family_name:
        return None
    m = _SCALE_RE.search(family_name)
    return int(m.group(1)) if m else None


def _ensure_bundled_families():
    """Load -- and force-reload -- EVERY .rfa in families/ so the latest authored
    versions (the per-scale variants) are in the project. LoadFamily is a Revit
    write, so it runs in its own transaction here (never inside ShowDialog)."""
    if not os.path.isdir(FAMILIES_DIR):
        return
    rfas = [f for f in os.listdir(FAMILIES_DIR) if f.lower().endswith('.rfa')]
    if not rfas:
        return

    t = Transaction(doc, 'Tread Numbers -- Load families')
    try:
        t.Start()
        loaded = 0
        for fname in rfas:
            try:
                doc.LoadFamily(os.path.join(FAMILIES_DIR, fname),
                               _OverwriteLoadOptions())
                loaded += 1
            except Exception as ex:
                output.print_md('&nbsp;&nbsp;&nbsp;**[WARN]** Could not load '
                                '`{0}`: {1}'.format(fname, ex))
        t.Commit()
        output.print_md('&nbsp;&nbsp;&nbsp;[OK] Loaded/updated {0} '
                        'family file(s) from families/'.format(loaded))
    except Exception:
        if t.HasStarted():
            try:
                t.RollBack()
            except Exception:
                pass


def _list_annotation_symbols():
    """FamilyChoice list for every Generic Annotation FamilySymbol in the doc,
    sorted by label. Each choice carries its family name so the dialog can be
    pre-pointed at the variant matching the active view scale."""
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
        out.append(FamilyChoice(label, sym.Id.IntegerValue, fam_name))
    out.sort(key=lambda c: c.Name.lower())
    return out


def _preselect_for_scale(choices, view_scale):
    """Pick the symbol id to pre-select in the dialog for the active view scale:
    the family tagged '_1-<view_scale>' if present, else the nearest-scale
    variant, else the untagged base family, else None. The user can override."""
    scale_map = {}     # scale int -> symbol id
    base_id   = None
    for ch in choices:
        s = _parse_scale(ch.FamilyName)
        if s is not None:
            scale_map.setdefault(s, ch.SymbolId)
        elif ch.FamilyName == BUNDLED_FAMILY_NAME and base_id is None:
            base_id = ch.SymbolId

    if view_scale in scale_map:
        return scale_map[view_scale]
    if scale_map:
        nearest = min(scale_map.keys(), key=lambda s: abs(s - view_scale))
        return scale_map[nearest]
    return base_id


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


def _display_indices(rule, nth, count):
    """Which 0-based item indices (out of `count`) get a number, per Display Rule.
    The number shown is still the item's own index+base, so a filtered set keeps
    its true sequence (e.g. 'every 2nd' -> 1, 3, 5 ...)."""
    if count <= 0:
        return []
    idx = list(range(count))
    if rule == 'bottom':
        return idx[:1]
    if rule == 'top':
        return idx[-1:]
    if rule == 'ends':
        return sorted(set([idx[0], idx[-1]]))
    if rule == 'nth':
        n = max(1, int(nth))
        return idx[::n]
    return idx   # 'all'


def _placement_points(run, p, transform, view_z):
    """Return (items, full_count) for one run, where items is a list of
    (host XYZ point, rotation_radians, item_index) for the numbers to place and
    full_count is the run's total tread/riser count (so the continuous counter
    advances correctly even when a Display Rule hides some).

    Honors the placement params dict `p`: tag_type ('tread'/'riser'), display_rule,
    nth, offset_ref_ft (along the run), justify ('back'/'center'/'front') +
    justify_offset_ft (across the run width), orientation ('horizontal'/'aligned').
    Points are mapped to host space by `transform` (identity for host stairs, the
    link transform for linked) and flattened to the view plane (Z = view_z)."""
    loop = run.GetStairsPath()
    curves = [c for c in loop]
    total = sum(c.Length for c in curves) if curves else 0.0
    if total <= 1e-9:
        return [], 0

    # Base parameter (0..1 along the path) per item.
    if p['tag_type'] == 'riser':
        n = max(1, int(run.ActualRisersNumber))
        n_treads = max(1, int(run.ActualTreadsNumber))
        params = [i / float(n_treads) for i in range(n)]   # riser lines, bottom->top
    else:
        n = max(1, int(run.ActualTreadsNumber))
        params = [(i + 0.5) / n for i in range(n)]          # tread centres

    keep = _display_indices(p['display_rule'], p.get('nth', 2), n)

    width_ft = 0.0
    try:
        width_ft = float(run.ActualRunWidth)
    except Exception:
        pass
    sign     = {'back': 1.0, 'front': -1.0, 'center': 0.0}.get(p['justify'], 0.0)
    across   = sign * (width_ft / 2.0) + p['justify_offset_ft']
    along    = p['offset_ref_ft']
    aligned  = (p['orientation'] == 'aligned')

    items = []
    for i in keep:
        raw_pt, raw_tan = _eval_at_distance(curves, params[i] * total)
        if raw_pt is None:
            continue
        pt = transform.OfPoint(raw_pt)
        angle = 0.0
        tan = None
        if raw_tan is not None:
            try:
                tan = transform.OfVector(raw_tan).Normalize()
            except Exception:
                tan = None
        if tan is not None:
            if along:
                pt = pt.Add(tan.Multiply(along))
            if across:
                pt = pt.Add(XYZ(-tan.Y, tan.X, 0.0).Multiply(across))
            if aligned:
                angle = math.atan2(tan.Y, tan.X)
        items.append((XYZ(pt.X, pt.Y, view_z), angle, i))
    return items, n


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

    # [3] Load every bundled family + collect annotation choices, then point the
    # dialog at the variant sized for the active view scale.
    _ensure_bundled_families()
    choices = _list_annotation_symbols()
    if not choices:
        output.print_md('**[SKIP] No Generic Annotation family available.**')
        TaskDialog.Show(__title__,
                        'No Generic Annotation family is available.\n\n'
                        'Author the families in families/ (see '
                        'families/FAMILY_SPEC.md) or load a numbered annotation '
                        'family, then run again.')
        return

    view_scale = view.Scale
    preselect  = _preselect_for_scale(choices, view_scale)
    scale_label = 'Active view scale: 1:{0}'.format(view_scale)

    # [4] Options dialog (no Revit writes inside)
    output.print_md('**[2] Launching options...**')
    try:
        window = OA_TreadNumberWindow(choices, preselect, scale_label)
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
    show_circle = p['show_circle']
    start       = p['start_number']
    digits      = p['digits']
    geo = {
        'tag_type':          p['tag_type'],
        'display_rule':      p['display_rule'],
        'nth':               p.get('nth', 2),
        'offset_ref_ft':     p['offset_ref_mm'] * MM_TO_FT,
        'justify':           p['justify'],
        'justify_offset_ft': p['justify_offset_mm'] * MM_TO_FT,
        'orientation':       p['orientation'],
    }

    # View plane elevation -- placed annotations are flattened onto it.
    view_z = 0.0
    try:
        lvl = view.GenLevel
        if lvl is not None:
            view_z = lvl.Elevation
    except Exception:
        pass

    # [5] Build placement tasks (pure reads, before the transaction). The counter
    # advances by each run's FULL count so numbers stay correct even when a
    # Display Rule hides some items.
    tasks   = []   # (XYZ point, float angle, int number)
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
                items, full_count = _placement_points(run, geo, transform, view_z)
            except Exception as ex:
                skipped.append((_stair_label(stair), 'run failed ({0})'.format(ex)))
                continue
            for pt, angle, idx in items:
                tasks.append((pt, angle, counter + idx))
            counter += full_count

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
        for pt, angle, num in iter_with_progress(tasks, 'Placing tread numbers'):
            try:
                inst = doc.Create.NewFamilyInstance(pt, symbol, view)
            except Exception:
                continue
            if angle:
                try:
                    axis = Line.CreateBound(pt, XYZ(pt.X, pt.Y, pt.Z + 1.0))
                    ElementTransformUtils.RotateElement(doc, inst.Id, axis, angle)
                except Exception:
                    pass
            set_param(inst, PARAM_NUMBER, str(num).zfill(digits))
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
