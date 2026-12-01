# -*- coding: utf-8 -*-
# Tread Numbers -- number stair treads with native, fully-styled text + circles.
# Author: Omar Abdelaziz

from __future__ import division

__title__  = 'Tread Numbers'
__author__ = ['Omar Abdelaziz', 'Saber Hassan']
__doc__ = """Version = 1.3.3.0
Date    = 14.10.2026
_____________________________________________________________________
Description:

Numbers stair treads with fully-styled, optionally-circled annotations
-- the graphic control Revit's native Tread Number tool refuses to give
(no font, size, colour or circle).

No bundled family: each number is a native Text Note and the circle is a
pair of detail-line arcs, so you control EVERYTHING from the dialog --
text font / size / colour, and circle on/off / radius / line style. When
no matching text style exists the tool creates one (and reuses it next
time), so re-running with the same settings never litters the project.

Works in PLAN and SECTION/ELEVATION views. In plans the numbers flatten
onto the level; in sections they climb the run in the view plane and (when
'Aligned to run' is set) follow the apparent slope.

Reads the geometry of the stairs you pick, computes each riser position
from the run's stairs-path, and places one number per riser (matching
Revit's native stair annotation, which counts risers). Numbering
runs CONTINUOUSLY up through every run of a stair (run 1 = 1-9, run 2 =
10-18, ...). Each stair's numbers are grouped into their own detail group.

Host AND linked stairs (auto): if the open model owns stairs you pick
those directly; otherwise you pick stairs INSIDE links and the numbers
are placed in the host view, mapped by the link transform. Common case:
annotating structural-link stairs on an architectural plan.

_____________________________________________________________________
How-To:

1. Open a plan or section / elevation view.
2. Click the button, pick the stair(s) -- host or linked -- then Finish.
3. Set the text (font / size / colour), circle (on/off / radius / line
   style), numbering (start / digits) and the Placement controls:
   Orientation (Horizontal / Aligned to run), Display rule (All / Both
   ends / Every Nth), and a single Offset to nudge the numbers off the
   run line.
4. Click Place. Review the report.
5. Before re-running, delete the previous detail group; a re-run ADDS new numbers.

_____________________________________________________________________
Notes:

- Numbers count RISERS (StairsRun.ActualRisersNumber), matching Revit's
  native stair annotation. Each number is centred on the tread it leads
  onto -- between the riser lines, not on them. The top riser's number
  therefore sits on the landing / upper floor the run arrives at.
- Text size is a paper size (constant on the sheet); the circle radius is
  scaled by the view scale so it stays constant relative to the text.
- A re-run ADDS new numbers. Delete the previous detail group first.
- Sketch-based (pre-2013) stairs expose no runs and are skipped/reported.
_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe)
- [14.11.2026] pending test -- Sections: include run BaseElevation in riser elevation; count risers per run independently of success; roll back all changes on progress cancellation; make each annotation atomic in a SubTransaction.
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- Clarify that re-runs add numbers and enable N only for Every Nth.
- [20.07.2026] 1.3.3.0 -- FIX (was v2.1, PR #100). Numbers are centred on the tread they lead onto
                          instead of sitting on the riser lines, and the stairs path is extrapolated
                          past the run end so the top riser's number lands on the landing.
- [20.07.2026] 1.3.2.0 -- FIX (was v2.1, PR #99). Counts risers instead of treads, to match Revit
                          native (every stair came out one number short). Confirmed in Revit.
- [16.07.2026] 1.3.1.0 -- FIX (was v2.1, PR #84). In section / elevation views the numbers are
                          lifted above the tread, with a default lift derived from the circle radius
                          so the circle rests on the nosing line.
- [16.07.2026] 1.3.0.0 -- FEATURE (was v2.1, PR #83). Section / elevation support, plus simplified
                          placement: Orientation, Display rule (All / Both ends / Every Nth) and a
                          single Offset.
- [16.07.2026] 1.2.0.0 -- FEATURE (was v2.0, PR #81). The bundled family is replaced by native Text
                          Notes plus detail-line arc circles, with a found-or-created TextNoteType
                          and one detail group per stair. Font, size and colour are set in the
                          dialog.
- [16.06.2026] 1.1.0.0 -- FEATURE (was v1.2, PR #59). Native-style Placement controls.
- [12.06.2026] 1.0.0.0 -- Initial release (was v1.0). Bundled Generic Annotation family; the path is
                          divided into ActualTreadsNumber segments; numbering is continuous; host
                          and linked stairs.

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

from bainona.ids import id_int, cat_id_equals
from bainona.transactions import commit, safe_rollback
import math
import traceback

from Autodesk.Revit.DB import (
    Arc,
    BuiltInCategory,
    BuiltInParameter,
    Element,
    ElementId,
    ElementTransformUtils,
    ElementTypeGroup,
    FilteredElementCollector,
    GraphicsStyleType,
    Line,
    RevitLinkInstance,
    SubTransaction,
    TextNote,
    TextNoteType,
    Transaction,
    Transform,
    ViewType,
    XYZ,
)
from Autodesk.Revit.DB.Architecture import Stairs, StairsRun
from Autodesk.Revit.Exceptions import RegenerationFailedException
from Autodesk.Revit.UI import TaskDialog
from Autodesk.Revit.UI.Selection import ISelectionFilter, ObjectType
from pyrevit import script as pyscript

from System.Collections.Generic import List

from oa_utils import iter_with_progress, progress_bar
from bainona.legend import mm_to_internal
from tn_window import OA_TreadNumberWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document


# =============================================================================
# CONFIG
# =============================================================================

# Plan-style views: the stairs path reads flat, numbers flatten onto the level.
PLAN_VIEW_TYPES = (
    ViewType.FloorPlan,
    ViewType.CeilingPlan,
    ViewType.EngineeringPlan,
    ViewType.AreaPlan,
)

# Section-style views: the run rises up the sheet, numbers sit in the view plane
# aligned to the apparent slope.
SECTION_VIEW_TYPES = (
    ViewType.Section,
    ViewType.Elevation,
    ViewType.Detail,
)

ALLOWED_VIEW_TYPES = PLAN_VIEW_TYPES + SECTION_VIEW_TYPES

OST_STAIRS_INT = -2000120   # BuiltInCategory.OST_Stairs

# Paper mm. Must track the UI_circle_radius default in TreadNumberUI.xaml -- the
# section lift is derived from it so the circle rests on the nosing line.
DEFAULT_CIRCLE_RADIUS_MM = 3.5


# =============================================================================
# SELECTION FILTER
# =============================================================================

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
        return cat is not None and cat_id_equals(cat, OST_STAIRS_INT)
    except Exception:
        return False


def _resolve_stairs(element):
    """Return the Stairs assembly for a picked element: the element itself if it
    is a Stairs, or its parent Stairs if a StairsRun was picked. None if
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
# LINE STYLES  (source for the circle's line-style picker)
# =============================================================================

def _collect_line_styles():
    """Return [(name, line-subcategory)] for every subcategory of OST_Lines,
    sorted by name. Same source Annotation Legend uses; the chosen subcategory
    yields a GraphicsStyle to stamp on the circle's detail curves."""
    out = []
    try:
        cat = doc.Settings.Categories.get_Item(BuiltInCategory.OST_Lines)
        for sub in cat.SubCategories:
            try:
                out.append((sub.Name, sub))
            except Exception:
                pass
    except Exception:
        pass
    out.sort(key=lambda x: x[0].lower())
    return out


# =============================================================================
# TEXT STYLE  (get-or-create a TextNoteType for the chosen font/size/colour)
# =============================================================================

def _pack_color(rgb):
    """Pack an (r, g, b) tuple into Revit's integer colour form."""
    r, g, b = rgb
    return int(r) + int(g) * 256 + int(b) * 65536


def _bip_string(elem, bip):
    try:
        p = elem.get_Parameter(bip)
        return p.AsString() if p is not None else None
    except Exception:
        return None


def _bip_double(elem, bip):
    try:
        p = elem.get_Parameter(bip)
        return p.AsDouble() if p is not None else None
    except Exception:
        return None


def _bip_int(elem, bip):
    try:
        p = elem.get_Parameter(bip)
        return p.AsInteger() if p is not None else None
    except Exception:
        return None


def _set_bip(elem, bip, value):
    try:
        p = elem.get_Parameter(bip)
        if p is None or p.IsReadOnly:
            return
        p.Set(value)
    except Exception:
        pass


def _unique_type_name(base):
    """A TextNoteType name not already in use (appends ' (2)', ' (3)' ...)."""
    existing = set()
    for tnt in FilteredElementCollector(doc).OfClass(TextNoteType):
        try:
            existing.add(Element.Name.GetValue(tnt))
        except Exception:
            pass
    if base not in existing:
        return base
    i = 2
    while True:
        cand = '{0} ({1})'.format(base, i)
        if cand not in existing:
            return cand
        i += 1


def _get_or_create_text_type(font, size_ft, color_int, name_hint):
    """Return the ElementId of a TextNoteType whose Text Font / Text Size /
    Colour match the request -- reusing an existing type when one matches, else
    duplicating the default text type and setting the three parameters. Runs
    inside the caller's open transaction (it may create an element)."""
    types = list(FilteredElementCollector(doc).OfClass(TextNoteType))
    for tnt in types:
        f = _bip_string(tnt, BuiltInParameter.TEXT_FONT)
        s = _bip_double(tnt, BuiltInParameter.TEXT_SIZE)
        c = _bip_int(tnt, BuiltInParameter.LINE_COLOR)
        if (f is not None and f.lower() == font.lower()
                and s is not None and abs(s - size_ft) < 1e-6
                and c is not None and c == color_int):
            return tnt.Id

    base = doc.GetElement(doc.GetDefaultElementTypeId(ElementTypeGroup.TextNoteType))
    if base is None and types:
        base = types[0]
    if base is None:
        return None

    new_type = base.Duplicate(_unique_type_name(name_hint))
    _set_bip(new_type, BuiltInParameter.TEXT_FONT, font)
    _set_bip(new_type, BuiltInParameter.TEXT_SIZE, size_ft)
    _set_bip(new_type, BuiltInParameter.LINE_COLOR, color_int)
    return new_type.Id


# =============================================================================
# STAIR GEOMETRY -> TREAD POINTS
# =============================================================================

def _stair_label(stair):
    try:
        return Element.Name.GetValue(stair)
    except Exception:
        try:
            return 'Stair {0}'.format(id_int(stair.Id))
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


def _eval_along(curves, total, dist):
    """(point, unit_tangent) at arc-length `dist`, extrapolating past the end of
    the path when `dist` > `total`. The top riser's number sits half a tread
    BEYOND the run (on the landing / upper floor it leads onto), and
    _eval_at_distance clamps to the run end, which would pile it on the last
    riser line instead."""
    if dist <= total:
        return _eval_at_distance(curves, dist)
    pt, tan = _eval_at_distance(curves, total)
    if pt is None or tan is None:
        return pt, tan
    return pt.Add(tan.Multiply(dist - total)), tan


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


def _view_elevation(view):
    """The plan view's level elevation (the plane placed annotations flatten
    onto). 0 when the view has no generating level."""
    try:
        lvl = view.GenLevel
        if lvl is not None:
            return lvl.Elevation
    except Exception:
        pass
    return 0.0


def _placement_points(run, p, transform, view):
    """Return (items, riser_count) for one run, where items is a list of
    (host XYZ point, rotation_radians, rotation_axis_vector, riser_index) for the
    numbers to place. riser_count is the run's full riser count so the continuous
    counter advances correctly even when a Display Rule hides some.

    Honors params `p`: display_rule, nth, offset_ft (nudge off the run line),
    orientation ('horizontal'/'aligned'). Points are mapped to host space by
    `transform` (identity for host stairs, the link transform for linked).

    Plan views: numbers flatten onto the level and rotate about vertical (Z).
    Section/elevation views: each riser rises by (i+1) riser heights, the point is
    projected onto the section plane, and 'aligned' follows the apparent slope
    (rotation about the view normal)."""
    loop = run.GetStairsPath()
    curves = [c for c in loop]
    total = sum(c.Length for c in curves) if curves else 0.0
    if total <= 1e-9:
        return [], 0

    # Number RISERS, not treads, to match Revit's native stair annotation. A run
    # has one more riser than tread (the top "tread" is the floor slab), so
    # counting treads numbered every stair one short.
    n = max(1, int(run.ActualRisersNumber))
    n_treads = max(1, int(run.ActualTreadsNumber))
    # Number i labels the step you arrive at after climbing riser i, so it is
    # drawn CENTRED on that tread -- between the riser lines, not on them. The
    # top riser leads onto the landing / upper floor, so its number sits half a
    # tread past the run end (hence _eval_along, which extrapolates).
    params = [(i + 0.5) / n_treads for i in range(n)]
    keep = _display_indices(p['display_rule'], p.get('nth', 2), n)
    offset  = p['offset_ft']
    aligned = (p['orientation'] == 'aligned')

    # ---- Plan views: existing flat behaviour --------------------------------
    if view.ViewType in PLAN_VIEW_TYPES:
        view_z = _view_elevation(view)
        items = []
        for i in keep:
            raw_pt, raw_tan = _eval_along(curves, total, params[i] * total)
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
                if offset:                                  # nudge across the run
                    pt = pt.Add(XYZ(-tan.Y, tan.X, 0.0).Multiply(offset))
                if aligned:
                    angle = math.atan2(tan.Y, tan.X)
            items.append((XYZ(pt.X, pt.Y, view_z), angle, XYZ.BasisZ, i))
        return items, n

    # ---- Section / elevation views: rise up the view plane ------------------
    try:
        riser_h = (run.TopElevation - run.BaseElevation) / n
    except Exception:
        riser_h = 0.0
    # Going is measured per TREAD, so divide by the tread count -- dividing by the
    # riser count here would skew the apparent slope used by 'Aligned to run'.
    step_run = total / n_treads
    right  = view.RightDirection
    up     = view.UpDirection
    normal = view.ViewDirection
    origin = view.Origin

    items = []
    for i in keep:
        raw_pt, raw_tan = _eval_along(curves, total, params[i] * total)
        if raw_pt is None:
            continue
        # Riser i spans i..(i+1) riser heights above the run base; number it at
        # its top edge. The path curves sit at base elevation, so add the run's
        # BaseElevation (relative to stairs) and lift the raw point before mapping
        # to host space.
        run_base = getattr(run, 'BaseElevation', 0.0) or 0.0
        raw3d = XYZ(raw_pt.X, raw_pt.Y, raw_pt.Z + run_base + (i + 1) * riser_h)
        q = transform.OfPoint(raw3d)
        # Project onto the section plane (drop the depth component).
        q = q.Subtract(normal.Multiply(q.Subtract(origin).DotProduct(normal)))
        angle = 0.0
        if aligned and raw_tan is not None:
            try:
                slope = transform.OfVector(
                    XYZ(raw_tan.X * step_run, raw_tan.Y * step_run, riser_h)).Normalize()
                angle = math.atan2(slope.DotProduct(up), slope.DotProduct(right))
            except Exception:
                angle = 0.0
        # Offset lifts the number vertically in the view -- positive sits ABOVE
        # the tread line, negative below.
        if offset:
            q = q.Add(up.Multiply(offset))
        items.append((q, angle, normal, i))
    return items, n


# =============================================================================
# MAIN
# =============================================================================

def main():
    output.print_md('## Tread Numbers')

    # [1] Validate context
    view = uidoc.ActiveView
    if view is None or view.ViewType not in ALLOWED_VIEW_TYPES:
        output.print_md('**[SKIP] Active view is not a plan or section view.**')
        TaskDialog.Show(__title__,
                        'Open a plan (floor / ceiling / structural / area) or a '
                        'section / elevation view and run again.')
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

    # [3] Options dialog (no Revit writes inside). Feed it the project's line
    # styles for the circle picker and the default font to preselect.
    line_styles = _collect_line_styles()
    default_font = _bip_string(
        doc.GetElement(doc.GetDefaultElementTypeId(ElementTypeGroup.TextNoteType)),
        BuiltInParameter.TEXT_FONT) or 'Arial'
    # In section/elevation views the numbers otherwise sit ON the sloped nosing
    # line. Lift by exactly one circle radius so the circle rests on the nosing
    # rather than floating clear of it; scaled to the view because the offset is
    # model mm while the radius is paper mm. Plans default to 0 (on the path).
    vs = view.Scale if view.Scale and view.Scale > 0 else 100
    default_offset = (DEFAULT_CIRCLE_RADIUS_MM * vs
                      if view.ViewType in SECTION_VIEW_TYPES else 0.0)

    output.print_md('**[2] Launching options...**')
    try:
        window = OA_TreadNumberWindow(
            [n for n, _ in line_styles], default_font,
            'Active view scale: 1:{0}'.format(view.Scale), default_offset)
        window.ShowDialog()
    except Exception:
        output.print_md('**[ERROR] UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show(__title__, 'UI failed to load (see output panel).')
        return

    if window.result_action != 'place':
        output.print_md('**[SKIP] User cancelled.**')
        return

    p = window.result_params

    # Text styling -> a TextNoteType (paper-size text; created inside the tx).
    font         = p['text_font']
    text_size_ft = mm_to_internal(p['text_size_mm'])       # paper size (constant on sheet)
    color_int    = _pack_color(p['text_rgb'])
    r, g, b      = p['text_rgb']
    type_name    = 'Bainona Tread {0} {1:g}mm #{2:02X}{3:02X}{4:02X}'.format(
        font, p['text_size_mm'], int(r), int(g), int(b))

    # Circle radius is drawn in MODEL space, so scale it by the view scale to
    # keep it constant vs. the (paper-size) text across scales.
    view_scale  = view.Scale if view.Scale and view.Scale > 0 else 100
    circle_r_ft = mm_to_internal(p['circle_radius_mm']) * view_scale
    show_circle = p['show_circle']
    group_stair = p['group_per_stair']
    digits      = p['digits']
    start       = p['start_number']

    style_map   = dict((n, sub) for n, sub in line_styles)
    style_subcat = style_map.get(p['circle_style_name'])

    geo = {
        'display_rule': p['display_rule'],
        'nth':          p.get('nth', 2),
        'offset_ft':    mm_to_internal(p['offset_mm']),
        'orientation':  p['orientation'],
    }

    # [4] Build placement tasks per stair (pure reads, before the transaction).
    # The counter advances by each run's FULL count so numbers stay correct even
    # when a Display Rule hides some items.
    stair_tasks = []   # [(label, [(pt, angle, number), ...]), ...]
    skipped     = []   # (stair label, reason)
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
        items_for_stair = []
        for run in runs:
            try:
                run_risers = max(1, int(run.ActualRisersNumber))
            except Exception:
                run_risers = 0
            try:
                items, full_count = _placement_points(run, geo, transform, view)
            except Exception as ex:
                skipped.append((_stair_label(stair), 'run failed ({0})'.format(ex)))
                counter += run_risers
                continue
            for place, angle, axis, idx in items:
                items_for_stair.append((place, angle, axis, counter + idx))
            counter += (full_count if full_count > 0 else run_risers)
        if items_for_stair:
            stair_tasks.append((_stair_label(stair), items_for_stair))

    total_tasks = sum(len(items) for _, items in stair_tasks)
    if not total_tasks:
        output.print_md('**[SKIP] No risers computed on the selected stair(s).**')
        TaskDialog.Show(__title__, 'No risers found on the selected stair(s).')
        return

    # Flatten for the progress bar; each task carries its stair's id bucket so a
    # per-stair group can be made from exactly its notes + circle curves.
    buckets = []   # [(label, [ElementId, ...]), ...]
    flat    = []   # [(place, angle, axis, number, bucket_list), ...]
    for label, items in stair_tasks:
        bucket = []
        buckets.append((label, bucket))
        for place, angle, axis, num in items:
            flat.append((place, angle, axis, num, bucket))

    # [5] Place (single transaction)
    output.print_md('**[3] Placing {0} tread number(s)...**'.format(total_tasks))
    placed_notes   = 0
    placed_circles = 0
    groups_made    = 0
    recentre       = []   # (note, target_point, angle) -- centred after Regenerate

    t = Transaction(doc, 'Number stair treads')
    try:
        t.Start()

        type_id = _get_or_create_text_type(font, text_size_ft, color_int, type_name)
        if type_id is None:
            safe_rollback(t)
            output.print_md('**[SKIP] Could not resolve a text type.**')
            TaskDialog.Show(__title__, 'No text type is available to place notes.')
            return

        gs = None
        if show_circle and style_subcat is not None and circle_r_ft > 1e-9:
            try:
                gs = style_subcat.GetGraphicsStyle(GraphicsStyleType.Projection)
            except Exception:
                gs = None

        # Circle arcs are drawn in the view plane (view Right/Up axes) so they
        # read round in plan AND in section, not edge-on.
        vright = view.RightDirection
        vup    = view.UpDirection
        failed_annotations = []
        user_cancelled = False
        with progress_bar('Placing tread numbers', cancellable=True) as pb:
            pb.update_progress(0, len(flat))
            for i, (place, angle, axis, num, bucket) in enumerate(flat):
                if pb.cancelled:
                    user_cancelled = True
                    break

                row_tx = SubTransaction(doc)
                try:
                    row_tx.Start()
                    note = TextNote.Create(doc, view.Id, place,
                                           str(num).zfill(digits), type_id)
                    note_id = note.Id
                    c_ids = []
                    if show_circle and gs is not None:
                        a1 = Arc.Create(place, circle_r_ft, 0.0, math.pi, vright, vup)
                        a2 = Arc.Create(place, circle_r_ft, math.pi, 2.0 * math.pi, vright, vup)
                        dc1 = doc.Create.NewDetailCurve(view, a1)
                        dc2 = doc.Create.NewDetailCurve(view, a2)
                        dc1.LineStyle = gs
                        dc2.LineStyle = gs
                        c_ids.append(dc1.Id)
                        c_ids.append(dc2.Id)

                    commit(row_tx)
                    bucket.append(note_id)
                    for cid in c_ids:
                        bucket.append(cid)
                    recentre.append((note, place, angle, axis))
                    placed_notes += 1
                    if c_ids:
                        placed_circles += 1
                except RegenerationFailedException:
                    safe_rollback(row_tx)
                    raise
                except Exception as ex:
                    safe_rollback(row_tx)
                    failed_annotations.append((num, str(ex)))

                pb.update_progress(i + 1, len(flat))

        if user_cancelled:
            safe_rollback(t)
            output.print_md('**[CANCELLED] Placement cancelled by user. All changes rolled back.**')
            TaskDialog.Show(__title__, 'Cancelled.\n\nAll annotations were rolled back.')
            return

        # Centre each note on its target (TextNote's insertion point is a corner,
        # not the centre) then rotate to the run if aligned. Regenerate once so
        # the bounding boxes are valid.
        doc.Regenerate()
        for note, target, angle, axis in recentre:
            try:
                bb = note.get_BoundingBox(view)
                if bb is not None:
                    cx = (bb.Min.X + bb.Max.X) / 2.0
                    cy = (bb.Min.Y + bb.Max.Y) / 2.0
                    cz = (bb.Min.Z + bb.Max.Z) / 2.0
                    delta = XYZ(target.X - cx, target.Y - cy, target.Z - cz)
                    if delta.GetLength() > 1e-9:
                        ElementTransformUtils.MoveElement(doc, note.Id, delta)
            except Exception:
                pass
            if angle:
                try:
                    axis_line = Line.CreateBound(target, target.Add(axis))
                    ElementTransformUtils.RotateElement(doc, note.Id, axis_line, angle)
                except Exception:
                    pass

        # One detail group per stair (notes + circle curves are all view-specific).
        if group_stair:
            for label, ids in buckets:
                if len(ids) >= 1:
                    try:
                        doc.Create.NewGroup(List[ElementId](ids))
                        groups_made += 1
                    except Exception:
                        pass

        commit(t)
    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] Placement rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show(__title__, 'Failed:\n' + str(ex))
        return

    # [6] Report
    output.print_md('---')
    output.print_md('**[OK]** Placed **{0}** tread number(s) on **{1}** stair(s).'.format(
        placed_notes, len(picks)))
    if show_circle:
        output.print_md('&nbsp;&nbsp;&nbsp;Circles: {0}'.format(placed_circles))
    if group_stair:
        output.print_md('&nbsp;&nbsp;&nbsp;Groups: {0}'.format(groups_made))
    if failed_annotations:
        output.print_md('**Failed annotations ({0}):**'.format(len(failed_annotations)))
        for f_num, f_err in failed_annotations:
            output.print_md('- Tread {0}: {1}'.format(f_num, f_err))
    if skipped:
        output.print_md('**Skipped:**')
        for label, reason in skipped:
            output.print_md('- {0} -- {1}'.format(label, reason))
    TaskDialog.Show(
        __title__,
        'Done.\n\n'
        'Tread numbers placed : {0}\n'
        'Circles              : {1}\n'
        'Groups               : {2}\n'
        'Stairs               : {3}\n'
        'Failed annotations   : {4}\n'
        'Skipped stairs/runs  : {5}'.format(
            placed_notes, placed_circles, groups_made, len(picks),
            len(failed_annotations), len(skipped)))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
