# -*- coding: utf-8 -*-
# Excel Table -- Bring an Excel range into Revit as a native table in a drafting view with re-sync.
# Author: Omar Abdelaziz

from __future__ import division

__title__ = 'Excel Table'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Date    = 21.11.2026
_____________________________________________________________________
Description:

Brings an Excel range (.xlsx) into Revit as a native table in a drafting
view using native Text Notes and detail curves, and re-syncs it when the
Excel spreadsheet changes.

No raster images or third-party plugins: every cell is a native Text Note,
and grid/border lines are native detail curves, ensuring sharp vector prints
and standard Revit text formatting.

_____________________________________________________________________
How-To:

1. Click Excel Table on the Sheets panel.
2. Browse for an .xlsx workbook, select the sheet, and enter a range
   (e.g. A1:F20) or tick 'Whole sheet'.
3. Set options: Text Note type, Line Style for grid and border,
   paper scale (mm/char), header row bold, and target drafting view.
4. Click Create table to generate the drafting view and native table.
5. Use the Linked Tables list to re-sync (Update selected), open views,
   or unlink records.

_____________________________________________________________________
Notes:

- Units: view scale is set to 1 so paper mm = model mm / 1.
  Conversion formula: mm -> feet = mm / 304.8 (Revit internal units).
- Writes: View description is written via built-in VIEW_DESCRIPTION
  parameter (view.LookupParameter is never used for writes).
- Re-sync: Update deletes only TextNotes and CurveElements owned by
  that drafting view, then redraws fresh from the updated Excel file.
_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number.

- [21.11.2026] 1.0.0.0 pending test -- Initial release: Excel range to native drafting-view table with re-sync.

_____________________________________________________________________
"""

import os
import sys
import traceback

import clr
clr.AddReference('System')
clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')

from System.Collections.Generic import List
from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    CurveElement,
    ElementId,
    FilteredElementCollector,
    GraphicsStyleType,
    HorizontalTextAlignment,
    Line,
    TextNote,
    TextNoteOptions,
    TextNoteType,
    Transaction,
    ViewDrafting,
    ViewFamily,
    ViewFamilyType,
    XYZ,
)

from pyrevit import script

from bainona.transactions import commit, safe_rollback
from bainona.ids import id_int, make_id
from bainona import excel_table_logic as et
from bainona.xlsx_core import read_workbook
from et_window import OA_ExcelTableWindow

# State unit conversion clearly in code:
# Revit internal length units are decimal feet (1 foot = 304.8 mm).
# For a Drafting View with Scale = 1, 1 paper mm = 1 model mm.
# Conversion formula: mm -> feet = mm / 304.8
MM_TO_FEET = 1.0 / 304.8


def _get_graphics_styles(doc, line_style_name, border_style_name):
    """Resolve GraphicsStyle objects for grid lines and outer border."""
    grid_gs = None
    border_gs = None
    try:
        lines_cat = doc.Settings.Categories.get_Item(BuiltInCategory.OST_Lines)
        if lines_cat:
            for sub in lines_cat.SubCategories:
                if sub.Name == line_style_name:
                    grid_gs = sub.GetGraphicsStyle(GraphicsStyleType.Projection)
                if sub.Name == border_style_name:
                    border_gs = sub.GetGraphicsStyle(GraphicsStyleType.Projection)
    except Exception:
        pass
    return grid_gs, border_gs


def draw_table_in_view(doc, view, cells, options):
    """Compute layout and draw native TextNotes and detail lines in drafting view.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    view : Autodesk.Revit.DB.ViewDrafting
    cells : list of list of text
    options : dict

    Returns
    -------
    dict with placement statistics
    """
    layout_res = et.layout(cells, options)

    text_type_id = make_id(options['text_type_id'])
    grid_gs, border_gs = _get_graphics_styles(
        doc, options.get('line_style_name'), options.get('border_style_name')
    )

    # 1. Place Text Notes
    notes_placed = 0
    for p in layout_res.text_placements:
        # Coordinate conversion: paper mm -> feet
        origin = XYZ(p.x * MM_TO_FEET, p.y * MM_TO_FEET, 0.0)

        opts = TextNoteOptions(text_type_id)
        if p.alignment == 'centre':
            opts.HorizontalAlignment = HorizontalTextAlignment.Center
        elif p.alignment == 'right':
            opts.HorizontalAlignment = HorizontalTextAlignment.Right
        else:
            opts.HorizontalAlignment = HorizontalTextAlignment.Left

        note = TextNote.Create(doc, view.Id, origin, p.text if p.text else ' ', opts)
        notes_placed += 1

        if p.bold:
            try:
                ft = note.GetFormattedText()
                ft.SetBoldStatus(True)
                note.SetFormattedText(ft)
            except Exception:
                pass

    # 2. Draw inner grid lines
    lines_placed = 0
    for (x1, y1), (x2, y2) in layout_res.grid_lines:
        pt1 = XYZ(x1 * MM_TO_FEET, y1 * MM_TO_FEET, 0.0)
        pt2 = XYZ(x2 * MM_TO_FEET, y2 * MM_TO_FEET, 0.0)
        if pt1.DistanceTo(pt2) > 0.0001:
            geom_line = Line.CreateBound(pt1, pt2)
            dc = doc.Create.NewDetailCurve(view, geom_line)
            if grid_gs is not None:
                dc.LineStyle = grid_gs
            lines_placed += 1

    # 3. Draw outer border lines
    for (x1, y1), (x2, y2) in layout_res.border_lines:
        pt1 = XYZ(x1 * MM_TO_FEET, y1 * MM_TO_FEET, 0.0)
        pt2 = XYZ(x2 * MM_TO_FEET, y2 * MM_TO_FEET, 0.0)
        if pt1.DistanceTo(pt2) > 0.0001:
            geom_line = Line.CreateBound(pt1, pt2)
            dc = doc.Create.NewDetailCurve(view, geom_line)
            if border_gs is not None:
                dc.LineStyle = border_gs
            lines_placed += 1

    return {
        'notes_placed': notes_placed,
        'lines_placed': lines_placed,
        'total_width_mm': layout_res.total_width,
        'total_height_mm': layout_res.total_height,
        'rows': len(cells),
        'cols': len(cells[0]) if cells else 0
    }


def tag_view_description(view, source_path, sheet, range_str):
    """Tag view via built-in VIEW_DESCRIPTION parameter.

    Rule: view.LookupParameter is NOT allowed for writes.
    Uses view.get_Parameter(BuiltInParameter.VIEW_DESCRIPTION).
    """
    desc_val = 'Excel Table: {0} | {1}!{2}'.format(
        os.path.basename(source_path),
        sheet,
        range_str if range_str else 'All'
    )
    param = view.get_Parameter(BuiltInParameter.VIEW_DESCRIPTION)
    if param is not None and not param.IsReadOnly:
        param.Set(desc_val)


def main():
    doc = __revit__.ActiveUIDocument.Document  # noqa: F821
    uidoc = __revit__.ActiveUIDocument        # noqa: F821
    output = script.get_output()

    status_message = None
    initial_tab = 0

    while True:
        window = OA_ExcelTableWindow(doc, initial_status=status_message, initial_tab=initial_tab)
        window.ShowDialog()

        action = window.result_action
        payload = window.result_payload

        if not action or action == 'close':
            break

        # -----------------------------------------------------------------
        # ACTION: CREATE
        # -----------------------------------------------------------------
        if action == 'create':
            source_path = payload['source_path']
            sheet = payload['sheet']
            range_str = payload['range']
            cells = payload['cells']
            target_mode = payload['target_mode']
            view_name = payload['view_name']
            replace_uid = payload.get('replace_unique_id')

            layout_options = {
                'scale': payload['scale'],
                'header_bold': payload['header_bold'],
                'text_type_id': payload['text_type_id'],
                'line_style_name': payload['line_style_name'],
                'border_style_name': payload['border_style_name'],
            }

            target_view = None
            t = Transaction(doc, 'Excel Table: create')
            try:
                t.Start()

                if target_mode == 'replace' and replace_uid:
                    target_view = doc.GetElement(replace_uid)
                    if target_view is None:
                        raise ValueError("Target view to replace '{0}' no longer exists in Revit.".format(replace_uid))
                    # Clear existing elements
                    coll_notes = FilteredElementCollector(doc, target_view.Id).OfClass(TextNote)
                    coll_curves = FilteredElementCollector(doc, target_view.Id).OfClass(CurveElement)
                    del_ids = List[ElementId]()
                    for e in coll_notes:
                        del_ids.Add(e.Id)
                    for e in coll_curves:
                        del_ids.Add(e.Id)
                    if del_ids.Count > 0:
                        doc.Delete(del_ids)
                else:
                    # Find drafting view family type
                    vft = None
                    for v in FilteredElementCollector(doc).OfClass(ViewFamilyType):
                        if v.ViewFamily == ViewFamily.Drafting:
                            vft = v
                            break
                    if vft is None:
                        raise ValueError('No Drafting ViewFamilyType found in project.')

                    target_view = ViewDrafting.Create(doc, vft.Id)
                    target_view.Scale = 1  # 1:1 paper mm = model mm
                    target_view.Name = view_name

                # Draw table elements
                stats = draw_table_in_view(doc, target_view, cells, layout_options)

                # Tag view via built-in VIEW_DESCRIPTION parameter
                tag_view_description(target_view, source_path, sheet, range_str)

                commit(t)

                # Store link record
                rec = et.create_link_record(
                    source_path=source_path,
                    sheet=sheet,
                    range_str=range_str,
                    view_unique_id=target_view.UniqueId,
                    text_type=payload['text_type_name'],
                    line_style=payload['line_style_name'],
                    border_style=payload['border_style_name'],
                    scale=payload['scale'],
                    header_bold=payload['header_bold'],
                    source_mtime=os.path.getmtime(source_path) if os.path.isfile(source_path) else 0.0
                )
                records = et.load_link_records()
                records[target_view.UniqueId] = rec
                et.save_link_records(records)

                # Report to pyRevit output
                output.print_md('### Excel Table: Created')
                output.print_md('- **View:** `{0}` (Drafting View)'.format(target_view.Name))
                output.print_md('- **Source:** `{0}` | `{1}!{2}`'.format(
                    os.path.basename(source_path), sheet, range_str if range_str else 'All'
                ))
                output.print_md('- **Size:** {0} rows \u00d7 {1} columns ({2:.1f} mm \u00d7 {3:.1f} mm)'.format(
                    stats['rows'], stats['cols'], stats['total_width_mm'], stats['total_height_mm']
                ))
                output.print_md('- **Placed:** {0} TextNotes, {1} detail curves'.format(
                    stats['notes_placed'], stats['lines_placed']
                ))

                status_message = u"Created table in drafting view '{0}' ({1} cells, {2} lines).".format(
                    target_view.Name, stats['notes_placed'], stats['lines_placed']
                )
                initial_tab = 0

            except Exception as ex:
                safe_rollback(t)
                err_msg = 'Excel Table creation failed: {0}'.format(ex)
                output.print_md('**[ERROR]** {0}'.format(err_msg))
                output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
                status_message = u'Error: {0}'.format(ex)

        # -----------------------------------------------------------------
        # ACTION: UPDATE (RE-SYNC)
        # -----------------------------------------------------------------
        elif action == 'update':
            rec = payload['link_record']
            view_uid = rec.get('view_unique_id')
            view = doc.GetElement(view_uid)

            if view is None:
                output.print_md("**[ERROR] Drafting view with UniqueId `{0}` was deleted.**".format(view_uid))
                status_message = u"Drafting view was deleted in Revit. Click Unlink to remove."
                initial_tab = 1
                continue

            source_path = rec.get('source_path', '')
            if not os.path.isfile(source_path):
                output.print_md("**[ERROR] Source workbook missing: `{0}`**".format(source_path))
                status_message = u"Source workbook missing: '{0}'".format(os.path.basename(source_path))
                initial_tab = 1
                continue

            try:
                # Re-read workbook
                wb_data = read_workbook(source_path)
                sheet = rec.get('sheet')
                if sheet not in wb_data:
                    raise ValueError("Worksheet '{0}' not found in updated workbook.".format(sheet))

                range_str = rec.get('range', '')
                cells = et.extract_range(wb_data[sheet], range_str if range_str else None)
                cells = et.trim_trailing_empty(cells, keep_min_1x1=True)

                # Resolve text note type id
                text_type_name = rec.get('text_type')
                text_type_id = None
                for tnt in FilteredElementCollector(doc).OfClass(TextNoteType):
                    try:
                        tnm = tnt.Name
                    except Exception:
                        from Autodesk.Revit.DB import Element
                        tnm = Element.Name.GetValue(tnt)
                    if tnm == text_type_name:
                        text_type_id = id_int(tnt.Id)
                        break

                if text_type_id is None:
                    # Fallback to first available
                    for tnt in FilteredElementCollector(doc).OfClass(TextNoteType):
                        text_type_id = id_int(tnt.Id)
                        break

                layout_options = {
                    'scale': rec.get('scale', 2.5),
                    'header_bold': rec.get('header_bold', True),
                    'text_type_id': text_type_id,
                    'line_style_name': rec.get('line_style'),
                    'border_style_name': rec.get('border_style'),
                }

                t = Transaction(doc, 'Excel Table: update')
                try:
                    t.Start()

                    # Delete all TextNotes and detail curves owned by that view
                    coll_notes = FilteredElementCollector(doc, view.Id).OfClass(TextNote)
                    coll_curves = FilteredElementCollector(doc, view.Id).OfClass(CurveElement)
                    del_ids = List[ElementId]()
                    for e in coll_notes:
                        del_ids.Add(e.Id)
                    for e in coll_curves:
                        del_ids.Add(e.Id)
                    if del_ids.Count > 0:
                        doc.Delete(del_ids)

                    # Redraw
                    stats = draw_table_in_view(doc, view, cells, layout_options)

                    # Retag VIEW_DESCRIPTION
                    tag_view_description(view, source_path, sheet, range_str)

                    commit(t)

                    # Update record mtime & last_sync
                    rec['source_mtime'] = os.path.getmtime(source_path)
                    rec['last_sync'] = et._iso_now()
                    records = et.load_link_records()
                    records[view_uid] = rec
                    et.save_link_records(records)

                    output.print_md('### Excel Table: Re-synced')
                    output.print_md('- **View:** `{0}`'.format(view.Name))
                    output.print_md('- **Source:** `{0}` | `{1}!{2}`'.format(
                        os.path.basename(source_path), sheet, range_str if range_str else 'All'
                    ))
                    output.print_md('- **Updated:** {0} TextNotes, {1} detail curves'.format(
                        stats['notes_placed'], stats['lines_placed']
                    ))

                    status_message = u"Updated table in drafting view '{0}'.".format(view.Name)
                    initial_tab = 1

                except Exception as ex:
                    safe_rollback(t)
                    raise

            except Exception as ex:
                output.print_md('**[ERROR] Update failed:** {0}'.format(ex))
                output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
                status_message = u'Update failed: {0}'.format(ex)
                initial_tab = 1

        # -----------------------------------------------------------------
        # ACTION: OPEN VIEW
        # -----------------------------------------------------------------
        elif action == 'open_view':
            view_uid = payload.get('view_unique_id')
            view = doc.GetElement(view_uid)
            if view is not None:
                uidoc.ActiveView = view
                output.print_md("Opened drafting view `{0}`.".format(view.Name))
                status_message = u"Opened drafting view '{0}'.".format(view.Name)
                initial_tab = 1
            else:
                status_message = u"Drafting view was deleted in Revit."
                initial_tab = 1

        # -----------------------------------------------------------------
        # ACTION: UNLINK
        # -----------------------------------------------------------------
        elif action == 'unlink':
            view_uid = payload.get('view_unique_id')
            view_name = payload.get('view_name', view_uid)
            records = et.load_link_records()
            if view_uid in records:
                del records[view_uid]
                et.save_link_records(records)
                output.print_md("Unlinked view `{0}` (view preserved in Revit).".format(view_name))
                status_message = u"Unlinked view '{0}' (drafting view kept in model).".format(view_name)
            else:
                status_message = u"Record already removed."
            initial_tab = 1


if __name__ == '__main__':
    main()
