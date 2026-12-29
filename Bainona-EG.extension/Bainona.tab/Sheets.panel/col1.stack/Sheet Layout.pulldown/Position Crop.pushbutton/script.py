# -*- coding: utf-8 -*-
# Position Crop -- move the viewport on sheets (centre in title block / copy).
# Author: Omar Abdelaziz

__title__  = 'Position\nCrop'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Date    = 14.10.2026
_____________________________________________________________________
Description:

Move the main viewport on sheets -- either centre it in the title block
(with an optional X/Y mm offset for the title strip), or copy the crop
position from a reference sheet onto other sheets.

Note: this moves the VIEWPORT on the sheet, not the view's crop region.

_____________________________________________________________________
How-To:

1. Pick a Scope (Selected / All / Reference-match).
2. Pick an Operation:
   - Copy from reference: choose a reference sheet; its viewport position
     (relative to its title block) is copied to eligible targets.
   - Center in title block: each sheet's single viewport is centred in its
     title block, plus the X/Y mm offset.
3. Click Apply, then read the per-sheet report.

_____________________________________________________________________
Notes:

- Single-main-viewport only: sheets with more than one viewport of the
  matching type are skipped + reported (never stacks viewports).
- Sheets with no / multiple title blocks are skipped + reported.
- Reference-match scope targets only sheets that host at least one viewport
  of the reference viewport's view type.
- All changes run in one transaction (single Ctrl+Z).
_____________________________________________________________________
Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them. "pending test" marks a release
not yet confirmed in Revit.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe).
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- FIX. Select only filtered sheets and collect
                               title blocks in one pass.
- [16.07.2026] pending test -- FIX (was v1.0.1, PR #86). Reference-match scope now targets only
                               sheets that host at least one viewport of the reference viewport's
                               view type, instead of every sheet in scope.
- [05.06.2026] 1.0.0.0 -- Initial release (was v1.0).

_____________________________________________________________________
"""

import traceback

from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from bainona.ids import id_int, make_id
from oa_utils import get_all_sheets, get_title_blocks_by_sheet
from bec_sheet_engine import center_in_titleblock, copy_crop_from_reference
from bec_sheet_ui import SheetItem, OA_SheetToolWindow, TOOL_POSITION_CROP

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument  # noqa: F821
doc    = uidoc.Document


# =============================================================================
# COLLECTION
# =============================================================================

def _collect_sheets():
    items = []
    title_blocks = get_title_blocks_by_sheet(doc)
    for s in get_all_sheets(doc):
        vpc = s.GetAllViewports().Count
        n = len(title_blocks.get(id_int(s.Id), []))
        tb_status = 'None' if n == 0 else ('Multiple' if n > 1 else '1')
        items.append(SheetItem(id_int(s.Id), s.SheetNumber, s.Name, vpc, tb_status))
    items.sort(key=lambda it: (it.SheetNumber or ''))
    return items


def _reference_view_type(ref_sheet):
    """View-type string of the reference sheet's single viewport, or None
    when the reference has zero / multiple viewports (the engine reports
    that case itself)."""
    vps = [doc.GetElement(vid) for vid in ref_sheet.GetAllViewports()]
    vps = [vp for vp in vps if vp is not None]
    if len(vps) != 1:
        return None
    view = doc.GetElement(vps[0].ViewId)
    try:
        return str(view.ViewType)
    except Exception:
        return None


def _sheet_has_view_type(sheet, type_str):
    for vid in sheet.GetAllViewports():
        vp = doc.GetElement(vid)
        if vp is None:
            continue
        view = doc.GetElement(vp.ViewId)
        try:
            if str(view.ViewType) == type_str:
                return True
        except Exception:
            pass
    return False


def _resolve_targets(window, all_ids):
    if window.result_scope == 'selected':
        ids = list(window.result_selected_ids)
    else:
        ids = list(all_ids)
    if window.result_reference_id is not None:
        ids = [i for i in ids if i != window.result_reference_id]
    targets = []
    for i in ids:
        el = doc.GetElement(make_id(i))
        if el is not None:
            targets.append(el)
    if window.result_scope == 'refmatch' and window.result_reference_id is not None:
        ref = doc.GetElement(make_id(window.result_reference_id))
        ref_type = _reference_view_type(ref) if ref is not None else None
        if ref_type is not None:
            targets = [s for s in targets if _sheet_has_view_type(s, ref_type)]
    return targets


# =============================================================================
# REPORTS
# =============================================================================

def _print_skips(skips):
    if skips:
        output.print_md('**Sheets skipped:**')
        for label, reason in skips:
            output.print_md('- {0} -- {1}'.format(label, reason))


def _print_center_report(report):
    output.print_md('---')
    output.print_md(
        '## Summary (center in title block)\n'
        '| Result | Count |\n|---|---|\n'
        '| Viewports moved | {0} |\n| Sheets skipped | {1} |'.format(
            report['moved'], len(report['skipped'])))
    _print_skips(report['skipped'])


def _print_copy_report(report):
    output.print_md('---')
    output.print_md(
        '## Summary (copy from "{0}")\n'
        '| Result | Count |\n|---|---|\n'
        '| Viewports moved | {1} |\n| Sheets skipped | {2} |'.format(
            report['reference_sheet'], report['moved'], len(report['skipped'])))
    _print_skips(report['skipped'])


# =============================================================================
# MAIN
# =============================================================================

def main():
    output.print_md('## Position Crop')

    try:
        items = _collect_sheets()
    except Exception as ex:
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Position Crop', 'Failed to collect sheets:\n' + str(ex))
        return

    if not items:
        TaskDialog.Show('Position Crop', 'No sheets found in this document.')
        return

    try:
        window = OA_SheetToolWindow(TOOL_POSITION_CROP, items)
        window.ShowDialog()
    except Exception as ex:
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Position Crop', 'UI failed:\n' + str(ex))
        return

    if window.result_action is None:
        output.print_md('**[SKIP] User cancelled.**')
        return

    all_ids = [it.Id for it in items]
    targets = _resolve_targets(window, all_ids)

    try:
        if window.result_op == 'center':
            if not targets:
                output.print_md('**[SKIP] No target sheets.**')
                return
            output.print_md('**Centering viewports on {0} sheet(s)...**'.format(len(targets)))
            report = center_in_titleblock(
                doc, targets, window.result_dx_mm, window.result_dy_mm)
            _print_center_report(report)
            TaskDialog.Show('Position Crop -- Done',
                            'Viewports moved : {0}\nSheets skipped  : {1}'.format(
                                report['moved'], len(report['skipped'])))
        else:  # copy
            ref = doc.GetElement(make_id(window.result_reference_id)) \
                if window.result_reference_id is not None else None
            if ref is None:
                output.print_md('**[SKIP] Reference sheet unavailable.**')
                TaskDialog.Show('Position Crop', 'The reference sheet is no longer available.')
                return
            if not targets:
                output.print_md('**[SKIP] No target sheets.**')
                return
            output.print_md('**Copying crop position to {0} sheet(s)...**'.format(len(targets)))
            report = copy_crop_from_reference(doc, ref, targets)
            _print_copy_report(report)
            TaskDialog.Show('Position Crop -- Done',
                            'Viewports moved : {0}\nSheets skipped  : {1}'.format(
                                report['moved'], len(report['skipped'])))
    except Exception as ex:
        output.print_md('**[ERROR] Transaction rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Position Crop', 'Failed:\n' + str(ex))
        return


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
