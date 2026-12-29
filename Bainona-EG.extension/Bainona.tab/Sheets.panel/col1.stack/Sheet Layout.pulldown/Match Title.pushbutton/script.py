# -*- coding: utf-8 -*-
# Match Title -- match viewport title offsets across sheets.
# Author: Omar Abdelaziz

__title__  = 'Match\nTitle'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Date    = 14.10.2026
_____________________________________________________________________
Description:

Copy a reference viewport's title position (LabelOffset / LabelLineLength)
onto every matching-type viewport across the chosen sheets, so viewport
titles line up consistently.

_____________________________________________________________________
How-To:

1. Pick a Scope (Selected / All / Reference-match).
2. Choose a reference sheet (its single viewport's title is the template).
3. Click Apply, then read the per-sheet report.

_____________________________________________________________________
Notes:

- Operates on ALL viewports of the reference's view type on each target
  sheet (the title offset is per-viewport, so there is no collision).
- Horizontal length compensation: each title's real width is measured via
  GetLabelOutline() and the X offset is adjusted so the title centreline sits
  at the reference's relative position, regardless of view-name length.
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

- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe)
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- FIX. Select only filtered sheets, collect title
                               blocks once, and report invalid references
                               and title length failures. Requires Revit
                               2022.
- [16.07.2026] pending test -- FIX (was v1.0.1, PR #86). Reference-match scope now targets only
                               sheets that host at least one viewport of the reference viewport's
                               view type, instead of every sheet in scope.
- [05.06.2026] 1.0.0.0 -- Initial release (was v1.0).

_____________________________________________________________________
"""

import traceback

from bainona.ids import id_int, make_id
from Autodesk.Revit.DB import ElementId
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from oa_utils import get_all_sheets, get_title_blocks_by_sheet
from bec_sheet_engine import match_titles_from_reference
from bec_sheet_ui import SheetItem, OA_SheetToolWindow, TOOL_MATCH_TITLE

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument  # noqa: F821
doc    = uidoc.Document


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


def _print_report(report):
    output.print_md('---')
    output.print_md(
        '## Summary (match titles from "{0}")\n'
        '| Result | Count |\n|---|---|\n'
        '| Titles matched | {1} |\n| Sheets skipped | {2} |'.format(
            report['reference_sheet'],
            report['titles_matched'],
            len(report['sheets_skipped'])))
    if report['sheets_skipped']:
        output.print_md('**Sheets skipped:**')
        for label, reason in report['sheets_skipped']:
            output.print_md('- {0} -- {1}'.format(label, reason))


def main():
    output.print_md('## Match Title')

    try:
        items = _collect_sheets()
    except Exception as ex:
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Match Title', 'Failed to collect sheets:\n' + str(ex))
        return

    if not items:
        TaskDialog.Show('Match Title', 'No sheets found in this document.')
        return

    try:
        window = OA_SheetToolWindow(TOOL_MATCH_TITLE, items)
        window.ShowDialog()
    except Exception as ex:
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Match Title', 'UI failed:\n' + str(ex))
        return

    if window.result_action is None:
        output.print_md('**[SKIP] User cancelled.**')
        return

    ref = doc.GetElement(make_id(window.result_reference_id)) \
        if window.result_reference_id is not None else None
    if ref is None:
        output.print_md('**[SKIP] Reference sheet unavailable.**')
        TaskDialog.Show('Match Title', 'The reference sheet is no longer available.')
        return

    all_ids = [it.Id for it in items]
    targets = _resolve_targets(window, all_ids)
    if not targets:
        output.print_md('**[SKIP] No target sheets.**')
        return

    output.print_md('**Matching titles on {0} sheet(s)...**'.format(len(targets)))
    try:
        report = match_titles_from_reference(doc, ref, targets)
    except Exception as ex:
        output.print_md('**[ERROR] Transaction rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Match Title', 'Failed:\n' + str(ex))
        return

    _print_report(report)
    TaskDialog.Show('Match Title -- Done',
                    'Titles matched : {0}\nSheets skipped : {1}'.format(
                        report['titles_matched'], len(report['sheets_skipped'])))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
