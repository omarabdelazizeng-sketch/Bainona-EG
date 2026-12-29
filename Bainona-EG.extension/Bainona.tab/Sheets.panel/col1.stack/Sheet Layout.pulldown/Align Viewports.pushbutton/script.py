# -*- coding: utf-8 -*-
# Align Viewports -- align plan/RCP/area/structural viewports by model coordinates.
# Author: Omar Abdelaziz

from __future__ import division
import math
import traceback

from Autodesk.Revit.DB import (
    BoundingBoxXYZ,
    BuiltInParameter,
    ElementId,
    Transaction,
    TransactionStatus,
    View,
    ViewSheet,
    XYZ,
)
from pyrevit import script as pyscript

from bainona.ids import id_int, make_id, is_invalid
from bainona.transactions import commit, safe_rollback, CommitFailed
from oa_utils import get_all_sheets
from bec_sheet_engine import internal_to_mm, match_viewport_title
from bainona.align_viewports_logic import (
    compute_target_sheet_center,
    compute_view_angle,
    is_view_type_eligible,
)
from av_window import OA_AlignViewportsWindow

__title__   = 'Align\nViewports'
__author__  = 'Omar Abdelaziz'
__version__ = '1.0.0.0'
__doc__ = """Version = 1.0.0.0
Date    = 22.11.2026
_____________________________________________________________________
Description:

Align plan, ceiling, area, and structural plan viewports across sheets
so the SAME MODEL POINT sits at the SAME SHEET POSITION as on a reference sheet
(align by model coordinates).

Viewport moves only; one undo.

_____________________________________________________________________
How-To:

1. Select a reference sheet and its viewport to align to.
2. Choose optional crop action:
   - None: leave target crops unchanged.
   - Scope box: assign the reference view's scope box to target views.
   - Crop region shape: copy rectangular crop box to target views.
3. Optionally check "Also match title position".
4. Review target sheets in the preview table (tick boxes, select viewports).
5. Click Align to execute the alignment in a single undo transaction.

_____________________________________________________________________
Notes:

- Supported view types: FloorPlan, CeilingPlan, AreaPlan, EngineeringPlan.
- Views must share the same view scale and RightDirection orientation.
- Scope box and Crop Box copy options preserve view range.
- Views controlled by a template that locks the scope box/crop:
  skip the crop copy and report it, still align.
- Post-alignment viewport position is verified: deviations > 0.1 mm are reported.
- All changes run in one transaction (single Ctrl+Z).

_____________________________________________________________________
Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
Versions are x.c.v.b -- x main, c feature, v fix, b failed attempt.
Only a Revit-confirmed outcome moves the number. "pending test" marks a
release not yet confirmed in Revit.

- [22.11.2026] 1.0.0.0 pending test -- Initial release: align viewports across sheets by model coordinates.

_____________________________________________________________________
"""

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument  # noqa: F821
doc    = uidoc.Document


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def _get_view_model_center(view):
    """Return model-space (x, y) centre of the view's crop box in feet."""
    try:
        crop = view.CropBox
        if crop is not None:
            local_x = 0.5 * (crop.Min.X + crop.Max.X)
            local_y = 0.5 * (crop.Min.Y + crop.Max.Y)
            local_z = 0.5 * (crop.Min.Z + crop.Max.Z)
            pt_xyz = crop.Transform.OfPoint(XYZ(local_x, local_y, local_z))
            return (pt_xyz.X, pt_xyz.Y)
    except Exception:
        pass
    return (0.0, 0.0)


def _has_sheet_transforms(view, vp):
    """Revit 2022+ exposes the exact model -> projection -> sheet chain."""
    return hasattr(vp, 'GetProjectionToSheetTransform') and hasattr(view, 'GetModelToProjectionTransforms')


def _model_to_projection(view):
    """Plan views have one model-to-projection transform (no split regions)."""
    return view.GetModelToProjectionTransforms()[0].GetModelToProjectionTransform()


def _sheet_point_of_model(view, vp, model_pt):
    """Where model_pt lands on the sheet through this viewport (sheet feet)."""
    proj = _model_to_projection(view).OfPoint(model_pt)
    return vp.GetProjectionToSheetTransform().OfPoint(proj)


def _model_point_of_sheet(view, vp, sheet_pt):
    """Model point shown at sheet_pt through this viewport (plan: Z of the view plane)."""
    proj = vp.GetProjectionToSheetTransform().Inverse.OfPoint(sheet_pt)
    return _model_to_projection(view).Inverse.OfPoint(proj)


def _collect_sheets_data(doc):
    """Collect sheet and viewport metadata for the modal window."""
    sheets_data = []

    for s in get_all_sheets(doc):
        vps_data = []
        for vid in s.GetAllViewports():
            vp = doc.GetElement(vid)
            if vp is None:
                continue
            view = doc.GetElement(vp.ViewId)
            if view is None or view.IsTemplate:
                continue

            vt_str = str(view.ViewType)
            if '.' in vt_str:
                vt_str = vt_str.split('.')[-1]

            scale = int(view.Scale)
            r_dir = view.RightDirection
            right_direction = (r_dir.X, r_dir.Y, r_dir.Z)
            view_angle = compute_view_angle(right_direction)

            model_center = _get_view_model_center(view)
            box_center = vp.GetBoxCenter()
            sheet_center = (box_center.X, box_center.Y)

            # Scope box
            sb_param = view.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
            has_sb = False
            sb_id = None
            sb_name = ''
            sb_locked = False
            if sb_param is not None:
                sb_locked = sb_param.IsReadOnly
                raw_sb = sb_param.AsElementId()
                if raw_sb is not None and not is_invalid(raw_sb):
                    has_sb = True
                    sb_id = id_int(raw_sb)
                    sb_elem = doc.GetElement(raw_sb)
                    if sb_elem is not None:
                        try:
                            sb_name = sb_elem.Name
                        except Exception:
                            sb_name = 'Scope Box {0}'.format(sb_id)

            # Crop active & lock
            crop_active = False
            try:
                crop_active = view.CropBoxActive
            except Exception:
                pass

            crop_param = view.get_Parameter(BuiltInParameter.VIEWER_CROP_REGION)
            crop_locked = crop_param.IsReadOnly if crop_param is not None else False

            vps_data.append({
                'vp_id': id_int(vp.Id),
                'view_id': id_int(view.Id),
                'view_name': view.Name,
                'view_type': vt_str,
                'scale': scale,
                'right_direction': right_direction,
                'view_angle': view_angle,
                'model_center': model_center,
                'sheet_center': sheet_center,
                'has_scope_box': has_sb,
                'scope_box_id': sb_id,
                'scope_box_name': sb_name,
                'crop_active': crop_active,
                'crop_locked': crop_locked,
                'scope_box_locked': sb_locked,
            })

        sheets_data.append({
            'sheet_id': id_int(s.Id),
            'sheet_number': s.SheetNumber,
            'sheet_name': s.Name,
            'viewports': vps_data,
        })

    sheets_data.sort(key=lambda s: (s['sheet_number'] or ''))
    return sheets_data


# =============================================================================
# MAIN ENTRY POINT
# =============================================================================

def main():
    # Print tool version + script path as the first output line
    output.print_md(u'**Align Viewports** v{0} | `{1}`'.format(__version__, __file__))

    sheets_data = _collect_sheets_data(doc)
    if not sheets_data:
        output.print_md(u'No sheets found in document.')
        return

    # Determine initial reference sheet from active view if applicable
    initial_ref_sheet_id = None
    try:
        active_view = doc.ActiveView
        if active_view is not None and isinstance(active_view, ViewSheet):
            initial_ref_sheet_id = id_int(active_view.Id)
    except Exception:
        pass

    # Open modal dialog
    window = OA_AlignViewportsWindow(sheets_data, initial_ref_sheet_id)
    window.ShowDialog()

    if window.result_action != 'align':
        return

    targets = window.result_targets
    if not targets:
        output.print_md(u'No target sheets selected to align.')
        return

    ref_sheet = doc.GetElement(make_id(window.result_ref_sheet_id))
    ref_vp = doc.GetElement(make_id(window.result_ref_vp_id))
    ref_view = doc.GetElement(make_id(window.result_ref_view_id))

    if ref_sheet is None or ref_vp is None or ref_view is None:
        output.print_md(u'**Error:** Reference sheet, viewport, or view could not be resolved.')
        return

    ref_sheet_center = (ref_vp.GetBoxCenter().X, ref_vp.GetBoxCenter().Y)
    ref_model_center = _get_view_model_center(ref_view)
    # Exact path: the model point shown at the reference viewport's centre, and
    # the sheet point where it sits. Every target is moved so that the SAME model
    # point lands on the SAME sheet point. Independent of crop / annotation crop.
    exact = _has_sheet_transforms(ref_view, ref_vp)
    if exact:
        try:
            anchor_sheet = ref_vp.GetBoxCenter()
            anchor_model = _model_point_of_sheet(ref_view, ref_vp, anchor_sheet)
        except Exception:
            exact = False

    results = []

    # One Transaction for all changes (single undo)
    t = Transaction(doc, 'Align Viewports')
    try:
        t.Start()

        for tgt in targets:
            sheet_lbl = tgt['sheet_number']
            view_lbl = tgt['view_name']

            target_sheet = doc.GetElement(make_id(tgt['sheet_id']))
            target_vp = doc.GetElement(make_id(tgt['vp_id']))
            target_view = doc.GetElement(make_id(tgt['view_id']))

            if target_sheet is None or target_vp is None or target_view is None:
                results.append({
                    'sheet': sheet_lbl,
                    'view': view_lbl,
                    'moved_mm': 0.0,
                    'crop_action': 'None',
                    'result': 'Failed: element not found',
                })
                continue

            crop_action = 'None'

            # 1. Optional crop copy
            if window.result_crop_option == 'scope_box':
                sb_param = target_view.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
                if sb_param is not None and sb_param.IsReadOnly:
                    crop_action = 'Skipped (locked by template)'
                elif sb_param is not None:
                    ref_sb_param = ref_view.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
                    ref_sb_id = ref_sb_param.AsElementId() if ref_sb_param else None
                    if ref_sb_id is not None and not is_invalid(ref_sb_id):
                        try:
                            sb_param.Set(ref_sb_id)
                            crop_action = 'Scope box assigned'
                            doc.Regenerate()
                        except Exception as ex:
                            crop_action = 'Scope box failed: {0}'.format(str(ex))
            elif window.result_crop_option == 'crop_box':
                crop_param = target_view.get_Parameter(BuiltInParameter.VIEWER_CROP_REGION)
                if crop_param is not None and crop_param.IsReadOnly:
                    crop_action = 'Skipped (locked by template)'
                else:
                    try:
                        ref_crop = ref_view.CropBox
                        tgt_crop = target_view.CropBox
                        if ref_crop is not None and tgt_crop is not None:
                            new_box = BoundingBoxXYZ()
                            new_box.Transform = ref_crop.Transform
                            # Preserve target view's view range (Z)
                            new_box.Min = XYZ(ref_crop.Min.X, ref_crop.Min.Y, tgt_crop.Min.Z)
                            new_box.Max = XYZ(ref_crop.Max.X, ref_crop.Max.Y, tgt_crop.Max.Z)

                            target_view.CropBoxActive = True
                            target_view.CropBox = new_box
                            crop_action = 'Crop box copied'
                            doc.Regenerate()
                    except Exception as ex:
                        crop_action = 'Crop copy failed: {0}'.format(str(ex))

            # 2. Compute target point using AV-1
            # Re-read model center after any crop modifications and regeneration
            tgt_model_center = _get_view_model_center(target_view)
            scale = target_view.Scale
            view_angle = compute_view_angle((
                target_view.RightDirection.X,
                target_view.RightDirection.Y,
                target_view.RightDirection.Z,
            ))

            old_box_center = target_vp.GetBoxCenter()
            method_note = None
            if exact and _has_sheet_transforms(target_view, target_vp):
                # Where the anchor model point sits now on this sheet -> shift by the gap.
                now = _sheet_point_of_model(target_view, target_vp, anchor_model)
                new_box_center = XYZ(old_box_center.X + (anchor_sheet.X - now.X),
                                     old_box_center.Y + (anchor_sheet.Y - now.Y), 0.0)
            else:
                # Fallback (older API): assumes the viewport box centre is the crop
                # centre, which is only true with an active crop and a symmetric
                # annotation crop.
                target_sheet_xy = compute_target_sheet_center(
                    ref_sheet_center, ref_model_center, tgt_model_center,
                    scale, view_angle
                )
                new_box_center = XYZ(target_sheet_xy[0], target_sheet_xy[1], 0.0)
                method_note = 'approximate (crop-centre method)'

            # 3. Viewport move
            target_vp.SetBoxCenter(new_box_center)

            # 4. Read back and verify deviations > 0.1 mm
            actual_box_center = target_vp.GetBoxCenter()
            dev_ft = math.sqrt(
                (actual_box_center.X - new_box_center.X) ** 2 +
                (actual_box_center.Y - new_box_center.Y) ** 2
            )
            dev_mm = internal_to_mm(dev_ft)

            moved_ft = math.sqrt(
                (actual_box_center.X - old_box_center.X) ** 2 +
                (actual_box_center.Y - old_box_center.Y) ** 2
            )
            moved_mm = internal_to_mm(moved_ft)

            status_notes = []
            if dev_mm > 0.1:
                status_notes.append('Aligned (deviation {0:.2f} mm > 0.1 mm)'.format(dev_mm))
            else:
                status_notes.append('Aligned')
            if method_note:
                status_notes.append(method_note)

            # 5. Optional title position match
            if window.result_match_title:
                title_ok, title_msg = match_viewport_title(ref_vp, target_vp)
                if title_ok:
                    status_notes.append('Title matched')
                else:
                    status_notes.append('Title failed: {0}'.format(title_msg))

            results.append({
                'sheet': sheet_lbl,
                'view': view_lbl,
                'moved_mm': moved_mm,
                'crop_action': crop_action,
                'result': ' · '.join(status_notes),
            })

        commit(t)  # raises CommitFailed unless Committed
    except CommitFailed as cf:
        if cf.status == TransactionStatus.Pending:
            # Pending: Revit still owns the outcome; no rollback, no further API calls.
            output.print_md(u'**Stopped:** the transaction is Pending (unresolved failures). '
                            u'Resolve them in Revit; nothing more was done.')
            return
        safe_rollback(t)
        output.print_md(u'**Error:** Transaction did not commit: {0}'.format(cf))
        return
    except Exception as ex:
        safe_rollback(t)
        output.print_md(u'**Error:** Transaction rolled back due to exception:')
        output.print_md(traceback.format_exc())
        return

    # Print summary table
    output.print_md(u'---')
    output.print_md(u'## Align Viewports Summary (Reference: Sheet {0} · View "{1}")'.format(
        ref_sheet.SheetNumber, ref_view.Name
    ))
    output.print_md(
        u'| Sheet | View | Moved (mm) | Crop Action | Result |\n'
        u'|---|---|---|---|---|'
    )
    for r in results:
        output.print_md(u'| {0} | {1} | {2:.1f} | {3} | {4} |'.format(
            r['sheet'], r['view'], r['moved_mm'], r['crop_action'], r['result']
        ))


if __name__ == '__main__':
    main()
