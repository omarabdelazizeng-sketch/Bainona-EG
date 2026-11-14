# -*- coding: utf-8 -*-
# Model Type Legend -- legend of every Wall / Floor / Ceiling / Roof type,
# with optional layer build-up text. Legend view (all) or Floor Plan (walls).
# Author: Omar Abdelaziz

__title__  = 'Model Type\nLegend'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = 14.10.2026

Builds a legend of model system types -- Walls, Floors, Ceilings and Roofs --
each with a graphic sample and a labelled name, optionally listing the full
layer build-up (thickness / function / material).

On a Legend view all chosen categories are drawn as legend components.
On a Floor Plan, Walls are placed as real sample walls (other categories
need a Legend). Generalises pyChilizer's List Walls beyond walls.

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe).
- [14.11.2026] pending test -- Format lengths with SpecTypeId.Length; use GenLevel for floor plans and stop if unresolved; isolate each row in a SubTransaction with regeneration abort; reject missing bounding boxes.
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- Rename Bold headers to Bold labels to match what the option controls.
- [02.06.2026] 1.0.0.0 -- Initial release (was v1.0). Generalises pyChilizer List Walls to Floors /
                          Ceilings / Roofs.

_____________________________________________________________________
"""

# =============================================================================
# IMPORTS
# =============================================================================

from bainona.transactions import commit, safe_rollback
import math

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    Element,
    ElementTransformUtils,
    FilteredElementCollector,
    Line,
    SubTransaction,
    Transaction,
    ViewType,
    Wall,
    XYZ,
)
from Autodesk.Revit.Exceptions import RegenerationFailedException
from pyrevit import script as pyscript

from mt_window import OA_ModelTypeLegendWindow
from bainona.ids import id_int
from bainona.legend import (
    length_to_display_string,
    mm_to_internal,
    pick_point,
    place_label,
    LayoutCursor,
)
from bainona.errors import report_error

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument   # noqa: F821
doc    = uidoc.Document

BIC = BuiltInCategory

# fixed legend-component length (feet), matching pyChilizer's List Walls
LINE_LENGTH = 7.5

CATEGORY_MAP = [
    ('include_walls',    'Walls',    BIC.OST_Walls),
    ('include_floors',   'Floors',   BIC.OST_Floors),
    ('include_ceilings', 'Ceilings', BIC.OST_Ceilings),
    ('include_roofs',    'Roofs',    BIC.OST_Roofs),
]


# =============================================================================
# COLLECTION
# =============================================================================

def collect_types(bic, walls_only_basic=False):
    """Element types for a category. For walls, keep only Basic walls
    (discard Curtain / Stacked)."""
    coll = (FilteredElementCollector(doc)
            .OfCategory(bic)
            .WhereElementIsElementType())
    out = []
    for et in coll:
        if walls_only_basic:
            try:
                if et.Kind.ToString() != 'Basic':
                    continue
            except Exception:
                continue
        out.append(et)
    return out


def used_type_ids(bic):
    ids = set()
    try:
        coll = (FilteredElementCollector(doc)
                .OfCategory(bic)
                .WhereElementIsNotElementType())
        for inst in coll:
            try:
                ids.add(id_int(inst.GetTypeId()))
            except Exception:
                pass
    except Exception:
        pass
    return ids


def type_name(et):
    try:
        nm = et.get_Parameter(BuiltInParameter.ALL_MODEL_TYPE_NAME).AsString()
        if nm:
            return nm
    except Exception:
        pass
    try:
        return Element.Name.GetValue(et)
    except Exception:
        return '(unnamed)'


def total_thickness(et):
    try:
        cs = et.GetCompoundStructure()
        if cs:
            return cs.GetWidth()
    except Exception:
        pass
    try:
        return et.Width
    except Exception:
        return 0.0


def format_buildup(et):
    """Multi-line build-up description, or '' if the type has no structure."""
    try:
        cs = et.GetCompoundStructure()
    except Exception:
        cs = None
    if not cs:
        return ''
    desc = '\n\nTotal Thickness {0}:'.format(
        length_to_display_string(doc, cs.GetWidth()))
    try:
        for layer in cs.GetLayers():
            width = length_to_display_string(doc, layer.Width)
            mat = doc.GetElement(layer.MaterialId)
            mat_name = mat.Name if mat else 'ByCategory'
            desc += '\n\t- {0} - {1} - {2}'.format(
                width, layer.Function, mat_name)
    except Exception:
        pass
    return desc


def layer_count(et):
    try:
        cs = et.GetCompoundStructure()
        if cs:
            return max(1, len(list(cs.GetLayers())))
    except Exception:
        pass
    return 1


def get_level_from_view(view):
    try:
        return view.GenLevel
    except Exception:
        return None


# =============================================================================
# MAIN
# =============================================================================

def main():
    view = doc.ActiveView
    is_legend = view.ViewType == ViewType.Legend
    is_plan   = view.ViewType == ViewType.FloorPlan
    if not (is_legend or is_plan):
        output.print_md('**[SKIP] Run this on a Legend view (all categories) '
                        'or a Floor Plan (walls only).**')
        return

    # [1] Settings dialog
    window = OA_ModelTypeLegendWindow(doc)
    window.ShowDialog()
    if window.result_params is None:
        output.print_md('**[SKIP] Model Type Legend cancelled.**')
        return
    p = window.result_params

    # [2] Resolve seed legend component / level
    seed = None
    if is_legend:
        seed = (FilteredElementCollector(doc, view.Id)
                .OfCategory(BIC.OST_LegendComponents)
                .FirstElement())
        if seed is None:
            output.print_md('**[SKIP] This Legend has no Legend Component to '
                            'copy.** Place any one Legend Component on the view '
                            '(it can be deleted afterwards) and re-run.')
            return
    level = get_level_from_view(view) if is_plan else None
    if is_plan and level is None:
        output.print_md('**[SKIP] The active Floor Plan has no associated level. '
                        'No sample walls were created.**')
        return

    # [3] Collect chosen types
    sections = []   # (label, bic, [types])
    for key, label, bic in CATEGORY_MAP:
        if not p[key]:
            continue
        types = collect_types(bic, walls_only_basic=(bic == BIC.OST_Walls))
        if p['used_only']:
            used = used_type_ids(bic)
            types = [et for et in types if id_int(et.Id) in used]
        if is_plan and bic != BIC.OST_Walls and types:
            output.print_md('  - {0}: skipped {1} type(s) -- run on a Legend '
                            'to draw non-wall categories.'.format(
                                label, len(types)))
            continue
        if types:
            sections.append((label, bic, sorted(types, key=type_name)))

    total = sum(len(s[2]) for s in sections)
    if total == 0:
        output.print_md('**[SKIP] Nothing to draw.**')
        return

    # [4] Pick point
    origin = pick_point(uidoc, 'Pick the legend top-left point')
    if origin is None:
        output.print_md('**[SKIP] No point picked.**')
        return

    # [5] Layout maths (legend offsets are in feet, no view-scale factor)
    gap        = mm_to_internal(p['gap_mm'])
    col_gap    = mm_to_internal(p['col_gap_mm'])
    columns    = max(1, p['columns'])
    label_id   = p['text_type_id']
    bold       = p['bold']
    buildup    = p['include_buildup']
    v_base     = 2.5 if p['spacing'] == 'Compact' else 5.0   # feet
    z          = origin.Z

    # crude column budget: average drop per row * rows-per-column
    rows_per_col = max(1, int(math.ceil(float(total) / columns)))
    cur = LayoutCursor(origin, col_width=col_gap,
                       max_drop=rows_per_col * v_base)

    placed = {'count': 0, 'errors': 0}

    # [6] Transaction
    t = Transaction(doc, 'Model Type Legend')
    try:
        t.Start()

        for label, bic, types in sections:
            for et in types:
                point = cur.point
                name = type_name(et)
                if buildup:
                    name = name + format_buildup(et)
                    drop = v_base * (1.5 if layer_count(et) == 1
                                     else layer_count(et))
                else:
                    drop = v_base

                row_tx = SubTransaction(doc)
                try:
                    row_tx.Start()
                    if is_legend:
                        # Copy the seed component in place, re-point it at this
                        # type, then move it by the delta from its actual centre
                        # to the target (MoveElement takes a delta, not a point).
                        copy_id = ElementTransformUtils.CopyElement(
                            doc, seed.Id, XYZ(0, 0, 0))[0]
                        comp = doc.GetElement(copy_id)
                        comp.get_Parameter(
                            BuiltInParameter.LEGEND_COMPONENT).Set(et.Id)
                        comp.get_Parameter(
                            BuiltInParameter.LEGEND_COMPONENT_VIEW).Set(-8)
                        comp.get_Parameter(
                            BuiltInParameter.LEGEND_COMPONENT_LENGTH).Set(
                                LINE_LENGTH)
                        doc.Regenerate()
                        thick = total_thickness(et)
                        target = point - XYZ(0, thick / 2.0, 0)
                        bb = comp.get_BoundingBox(view)
                        if bb is not None:
                            centre = (bb.Min + bb.Max) / 2.0
                            delta = target - centre
                        else:
                            raise ValueError('Copied legend component has no bounding box.')
                        if delta.GetLength() > 1e-6:
                            ElementTransformUtils.MoveElement(
                                doc, comp.Id, delta)
                    else:
                        # Floor Plan -- place a sample wall
                        p1 = point + XYZ(0, -1, 0)
                        p2 = point + XYZ(LINE_LENGTH, -1, 0)
                        new_wall = Wall.Create(
                            doc, Line.CreateBound(p1, p2), level.Id, True)
                        new_wall.WallType = et

                    place_label(doc, view.Id, point, name, label_id,
                                gap=gap, bold=bold)
                    commit(row_tx)
                    placed['count'] += 1
                except RegenerationFailedException:
                    # Revit requires aborting the owning transaction immediately.
                    raise
                except Exception as ex:
                    safe_rollback(row_tx)
                    placed['errors'] += 1
                    output.print_md('  - skipped {0} "{1}": {2}'.format(
                        label, type_name(et), str(ex)))

                cur.advance(drop)

        commit(t)
    except Exception as ex:
        safe_rollback(t)
        report_error('Building model type legend', ex, output, __title__)
        return

    output.print_md('**Model Type Legend done.** Placed {0} type(s), '
                    'skipped {1}.'.format(placed['count'], placed['errors']))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
