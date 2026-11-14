# -*- coding: utf-8 -*-
# Annotation Legend -- draw a sample + label for every Text Style, Line Style,
# Filled Region and Dimension Style in the project, cascading down the view.
# Author: Omar Abdelaziz

__title__  = 'Annotation\nLegend'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = 14.10.2026

Builds a legend of the project's annotation standards. For each chosen type it
draws a graphic sample and a text label, cascading top-to-bottom with optional
multi-column wrapping.

Covers in one run:
  * Text Styles      -- the style name rendered in its own style
  * Line Styles      -- a detail line drawn in each line subcategory
  * Filled Regions   -- a filled rectangle per region type
  * Dimension Styles -- a sample dimension per dimension type (tick lines kept)

Best run on a Drafting View or Legend. Spacing, label gap and the label font
(text style) are all controllable in the dialog.

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- Enable the 3D type picker only for 3D text and explain the project-view limitation.
- [02.06.2026] 1.0.0.0 -- Initial release (was v1.0). Ported from pyChilizer List Text Styles / Line
                          Styles / Filled Regions, plus Dimension Styles.

_____________________________________________________________________
"""

# =============================================================================
# IMPORTS
# =============================================================================

from bainona.transactions import commit, safe_rollback
import datetime

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    Curve,
    CurveLoop,
    Dimension,
    DimensionType,
    FilledRegion,
    FilledRegionType,
    FilteredElementCollector,
    GraphicsStyleType,
    HorizontalAlign,
    Line,
    ModelTextType,
    Plane,
    ReferenceArray,
    SketchPlane,
    TextNote,
    TextNoteType,
    Transaction,
    ViewType,
    XYZ,
)
from pyrevit import script as pyscript
from pyrevit.framework import List

from al_window import OA_AnnotationLegendWindow
from bainona.legend import (
    mm_to_internal,
    pick_point,
    place_label,
    view_scale_factor,
)
from bainona.errors import report_error

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument   # noqa: F821
doc    = uidoc.Document


# =============================================================================
# COLLECTION
# =============================================================================

def _name(elem):
    try:
        return elem.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM).AsString() or ''
    except Exception:
        return ''


def collect_text_types():
    items = []
    for t in FilteredElementCollector(doc).OfClass(TextNoteType):
        items.append((_name(t), t))
    return sorted(items, key=lambda x: x[0])


def collect_line_styles():
    cat = doc.Settings.Categories.get_Item(BuiltInCategory.OST_Lines)
    items = []
    for sub in cat.SubCategories:
        items.append((sub.Name, sub))
    return sorted(items, key=lambda x: x[0])


def collect_fill_types():
    items = []
    for fr in FilteredElementCollector(doc).OfClass(FilledRegionType):
        items.append((_name(fr), fr))
    return sorted(items, key=lambda x: x[0])


def collect_dim_types():
    items = []
    for dt in FilteredElementCollector(doc).OfClass(DimensionType):
        nm = _name(dt)
        # DimensionType also covers spot / interior styles with blank names --
        # skip the unnamed internal ones.
        if not nm:
            continue
        # Only linear dimension styles can host a 2-reference sample.
        try:
            if dt.StyleType.ToString() not in ('Linear', 'Aligned', 'LinearFixed'):
                continue
        except Exception:
            pass
        items.append((nm, dt))
    return sorted(items, key=lambda x: x[0])


def used_type_ids(cls):
    """IntegerValue set of type ids actually placed in the model for cls."""
    ids = set()
    try:
        coll = FilteredElementCollector(doc).OfClass(cls).WhereElementIsNotElementType()
        for inst in coll:
            try:
                ids.add(inst.GetTypeId().IntegerValue)
            except Exception:
                pass
    except Exception:
        pass
    return ids


def used_line_style_ids():
    """IntegerValue set of line subcategory ids used by curves in the model.

    collect_line_styles() yields line *subcategories* (Category objects), so we
    must compare against subcategory ids -- NOT the GraphicsStyle id that
    CurveElement.LineStyle returns directly (those live in a different id
    space, which made the 'used only' filter drop every line style).
    """
    from Autodesk.Revit.DB import CurveElement
    ids = set()
    try:
        for ce in FilteredElementCollector(doc).OfClass(CurveElement):
            try:
                gs = ce.LineStyle  # GraphicsStyle
                cat = gs.GraphicsStyleCategory  # the line subcategory
                ids.add(cat.Id.IntegerValue)
            except Exception:
                pass
    except Exception:
        pass
    return ids


# =============================================================================
# MAIN
# =============================================================================

def main():
    view = doc.ActiveView

    # [1] Settings dialog (no Revit writes inside)
    window = OA_AnnotationLegendWindow(doc)
    window.ShowDialog()
    if window.result_params is None:
        output.print_md('**[SKIP] Annotation Legend cancelled.**')
        return
    p = window.result_params

    # [1b] View-type guard for 3D model text
    # ModelText cannot be placed in Drafting Views or Legends (Revit API restriction).
    if p['mode_3d'] and p['include_text']:
        _allowed_3d = (
            ViewType.FloorPlan,
            ViewType.CeilingPlan,
            ViewType.StructuralPlan,
            ViewType.Section,
            ViewType.Elevation,
            ViewType.Detail,
        )
        if view.ViewType not in _allowed_3d:
            output.print_md(
                '**[ERROR] 3D model text** requires a plan, section or '
                'elevation view. Switch to one of those views and re-run.\n'
                'Drafting Views and Legends are not supported by the Revit '
                'API for ModelText placement.')
            return

    # [2] Collect
    text_items = collect_text_types() if p['include_text'] else []
    line_items = collect_line_styles() if p['include_line'] else []
    fill_items = collect_fill_types() if p['include_fill'] else []
    dim_items  = collect_dim_types()  if p['include_dim'] else []

    # Used-in-project filter
    if p['used_only']:
        if text_items:
            used = used_type_ids(TextNote)
            text_items = [it for it in text_items if it[1].Id.IntegerValue in used]
        if fill_items:
            used = used_type_ids(FilledRegion)
            fill_items = [it for it in fill_items if it[1].Id.IntegerValue in used]
        if dim_items:
            used = used_type_ids(Dimension)
            dim_items = [it for it in dim_items if it[1].Id.IntegerValue in used]
        if line_items:
            used = used_line_style_ids()
            line_items = [it for it in line_items if it[1].Id.IntegerValue in used]

    total = len(text_items) + len(line_items) + len(fill_items) + len(dim_items)
    if total == 0:
        output.print_md('**[SKIP] Nothing to draw** (check the include options '
                        'and the "used in project only" filter).')
        return

    # [3] Pick point
    origin = pick_point(uidoc, 'Pick the legend top-left point')
    if origin is None:
        output.print_md('**[SKIP] No point picked.**')
        return

    # [4] Scale-aware dimensions (mm -> internal, x view-scale factor)
    sf = view_scale_factor(view)

    def I(mm):
        return mm_to_internal(mm) * sf

    swatch_w = I(p['swatch_w_mm'])
    box_h    = I(p['box_h_mm'])
    row_off  = I(p['row_offset_mm'])
    gap      = I(p['gap_mm'])
    col_gap  = I(p['col_gap_mm'])
    columns  = max(1, p['columns'])
    label_id = p['text_type_id']
    bold     = p['bold']
    z        = origin.Z

    # Column wrapping by row count (uniform row spacing keeps columns aligned)
    import math
    rows_per_col = int(math.ceil(float(total) / columns))

    placed = {'text': 0, 'line': 0, 'fill': 0, 'dim': 0, 'errors': 0}

    # Fixed 3-D extrusion depth: 100 mm, NOT view-scaled (true model element).
    _depth_3d_ft = mm_to_internal(100)

    # --- per-type draw functions ------------------------------------------
    def draw_text(point, data):
        """Place a 2D TextNote and/or a 3D ModelText for one text style."""
        name, tnt = data
        if p['mode_2d']:
            # TextNote type IS the style being sampled (renders in its own font).
            place_label(doc, view.Id, point, name, tnt.Id)
        if p['mode_3d']:
            # Orient the model text to face the active view so it reads
            # correctly: it stands up in Section/Elevation views and lies
            # in-plane in Plan views. (A fixed horizontal plane made the text
            # lie flat everywhere -- looking 2D in plan, edge-on in elevation.)
            try:
                plane = Plane.CreateByOriginAndBasis(
                    point, view.RightDirection, view.UpDirection)
            except Exception:
                plane = Plane.CreateByNormalAndOrigin(XYZ.BasisZ, point)
            sp    = SketchPlane.Create(doc, plane)
            mtt   = doc.GetElement(p['model_text_type_id'])
            doc.Create.NewModelText(
                name, mtt, sp, point,
                HorizontalAlign.Left, _depth_3d_ft)

    def draw_line(point, data):
        name, subcat = data
        p2 = XYZ(point.X + swatch_w, point.Y, z)
        line = Line.CreateBound(XYZ(point.X, point.Y, z), p2)
        dc = doc.Create.NewDetailCurve(view, line)
        try:
            dc.LineStyle = subcat.GetGraphicsStyle(GraphicsStyleType.Projection)
        except Exception:
            pass
        place_label(doc, view.Id, p2, name, label_id, gap=gap)

    def draw_fill(point, data):
        name, frt = data
        p1 = XYZ(point.X, point.Y - box_h, z)
        p2 = XYZ(point.X + swatch_w, point.Y - box_h, z)
        p3 = XYZ(point.X + swatch_w, point.Y, z)
        p4 = XYZ(point.X, point.Y, z)
        loop = CurveLoop.Create(List[Curve]([
            Line.CreateBound(p1, p2),
            Line.CreateBound(p2, p3),
            Line.CreateBound(p3, p4),
            Line.CreateBound(p4, p1),
        ]))
        FilledRegion.Create(doc, frt.Id, view.Id, [loop])
        place_label(doc, view.Id, XYZ(point.X + swatch_w, point.Y - box_h / 2.0, z),
                    name, label_id, gap=gap)

    def draw_dim(point, data):
        name, dt = data
        tick_h = box_h if box_h > 0 else swatch_w * 0.2
        y0 = point.Y - tick_h / 2.0
        y1 = point.Y + tick_h / 2.0
        left  = Line.CreateBound(XYZ(point.X, y0, z), XYZ(point.X, y1, z))
        right = Line.CreateBound(XYZ(point.X + swatch_w, y0, z),
                                 XYZ(point.X + swatch_w, y1, z))
        dc_left  = doc.Create.NewDetailCurve(view, left)    # tick lines kept
        dc_right = doc.Create.NewDetailCurve(view, right)
        dim_line = Line.CreateBound(XYZ(point.X, point.Y, z),
                                    XYZ(point.X + swatch_w, point.Y, z))
        refs = ReferenceArray()
        refs.Append(dc_left.GeometryCurve.Reference)
        refs.Append(dc_right.GeometryCurve.Reference)
        doc.Create.NewDimension(view, dim_line, refs, dt)
        place_label(doc, view.Id, XYZ(point.X + swatch_w, point.Y, z),
                    name, label_id, gap=gap)

    # Flatten into a single ordered placement list
    entries = []
    for it in text_items:
        entries.append(('text', draw_text, it))
    for it in line_items:
        entries.append(('line', draw_line, it))
    for it in fill_items:
        entries.append(('fill', draw_fill, it))
    for it in dim_items:
        entries.append(('dim', draw_dim, it))

    # [5] Transaction -- all writes here
    t = Transaction(doc, 'Annotation Legend')
    try:
        t.Start()

        cascade_origin_y = origin.Y
        if p['header']:
            stamp = datetime.datetime.now().strftime('%Y-%m-%d')
            place_label(doc, view.Id, XYZ(origin.X, origin.Y, z),
                        'ANNOTATION LEGEND  ({0})'.format(stamp),
                        label_id, bold=True, all_caps=True)
            cascade_origin_y = origin.Y - row_off * 1.5

        for idx, (kind, drawer, data) in enumerate(entries):
            col = idx // rows_per_col
            row = idx % rows_per_col
            point = XYZ(origin.X + col * col_gap,
                        cascade_origin_y - row * row_off, z)
            try:
                drawer(point, data)
                placed[kind] += 1
            except Exception as ex:
                placed['errors'] += 1
                output.print_md('  - skipped {0} "{1}": {2}'.format(
                    kind, data[0], str(ex)))

        commit(t)
    except Exception as ex:
        safe_rollback(t)
        report_error('Drawing annotation legend', ex, output, __title__)
        return

    # [6] Report
    if p['include_text']:
        _modes = []
        if p['mode_2d']:
            _modes.append('2D')
        if p['mode_3d']:
            _modes.append('3D')
        _mode_tag = ' ({0})'.format('/'.join(_modes))
    else:
        _mode_tag = ''
    output.print_md(
        '**Annotation Legend done.** '
        'Text{0} {1} | Lines {2} | Regions {3} | '
        'Dimensions {4} | Skipped {5}'.format(
            _mode_tag, placed['text'], placed['line'],
            placed['fill'], placed['dim'], placed['errors']))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
