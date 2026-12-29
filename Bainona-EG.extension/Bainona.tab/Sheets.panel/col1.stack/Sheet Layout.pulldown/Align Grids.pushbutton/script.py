# -*- coding: utf-8 -*-
# Align Grids -- align grid 2D extents to the annotation crop of view(s).
# Author: Omar Abdelaziz

__title__  = 'Align\nGrids'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Date    = 14.10.2026
_____________________________________________________________________
Description:

Snap every straight grid's per-view 2D extents to the view's annotation
crop boundary, so grid heads sit neatly on the crop edge.

_____________________________________________________________________
How-To:

1. Click the button.
2. Click "Run on Active View", or tick views and click
   "Run on Selected Views" (filter the list by view type if needed).
3. Read the per-view / per-grid report in the output panel.

_____________________________________________________________________
Notes:

- Edits the per-view (2D) extents only. The 3D (Model) extents are not
  touched. A single Ctrl+Z undoes the whole run.
- Views with the annotation crop OFF are skipped and reported.
- Arc / curved grids are skipped and reported (straight grids only in v1).
_____________________________________________________________________
Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe)
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- FIX. Reject unsupported active views and copy
                               references without annotation crop; remove
                               startup noise.
- [05.06.2026] 1.0.0.0 -- Initial release (was v1.0 and v1.1). Reach-the-crop mode, plus a
                          copy-from-reference mode with a crop-mismatch fallback (same-day
                          build-up).

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

from bainona.ids import id_int, make_id
import traceback

from Autodesk.Revit.DB import (
    ElementId,
    FilteredElementCollector,
    View,
    ViewType,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from bec_sheet_engine import (
    align_grids_to_crop, copy_grid_extents, _annotation_crop_edges,
)
from ag_window import ViewItem, OA_AlignGridsWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document



# =============================================================================
# STEP 2 -- VIEW COLLECTION
# =============================================================================

# View types where grids appear and a crop can be aligned.
_TYPE_LABELS = {
    ViewType.FloorPlan:      'Plan',
    ViewType.CeilingPlan:    'Ceiling Plan',
    ViewType.EngineeringPlan: 'Structural Plan',
    ViewType.AreaPlan:       'Area Plan',
    ViewType.Section:        'Section',
    ViewType.Elevation:      'Elevation',
    ViewType.Detail:         'Detail',
}


def _vt_label(vt):
    return _TYPE_LABELS.get(vt, str(vt))


def _resolve_views(view_ids):
    """Map a list of int view-ids back to live View elements (drop missing)."""
    views = []
    for vid in view_ids:
        v = doc.GetElement(make_id(vid))
        if v is not None:
            views.append(v)
    return views


def _collect_views():
    """Every non-template graphical view whose type can carry alignable grids."""
    items = []
    for v in FilteredElementCollector(doc).OfClass(View):
        try:
            if v.IsTemplate:
                continue
            if v.ViewType not in _TYPE_LABELS:
                continue
            items.append(ViewItem(id_int(v.Id), v.Name, _vt_label(v.ViewType)))
        except Exception:
            continue
    items.sort(key=lambda it: (it.ViewType, it.ViewName))
    return items


# =============================================================================
# STEP 3 -- REPORT
# =============================================================================

def _print_reach_report(report):
    output.print_md('---')
    output.print_md(
        '## Summary (reach-the-crop)\n'
        '| Result | Count |\n'
        '|---|---|\n'
        '| Views processed | {0} |\n'
        '| Grids aligned   | {1} |\n'
        '| Views skipped   | {2} |\n'
        '| Grids skipped   | {3} |'.format(
            report['views_processed'],
            report['grids_aligned'],
            len(report['views_skipped']),
            len(report['grids_skipped'])))

    if report['views_skipped']:
        output.print_md('**Views skipped:**')
        for vname, reason in report['views_skipped']:
            output.print_md('- {0} -- {1}'.format(vname, reason))

    if report['grids_skipped']:
        output.print_md('**Grids skipped:**')
        for vname, gname, reason in report['grids_skipped']:
            output.print_md('- [{0}] grid {1} -- {2}'.format(vname, gname, reason))


def _print_copy_report(report):
    output.print_md('---')
    output.print_md(
        '## Summary (copy from "{0}")\n'
        '| Result | Count |\n'
        '|---|---|\n'
        '| Targets matched     | {1} |\n'
        '| Grids copied        | {2} |\n'
        '| Grids via fallback  | {3} |\n'
        '| Targets skipped     | {4} |\n'
        '| Grids skipped       | {5} |'.format(
            report['reference_view'],
            report['targets_matched'],
            report['grids_copied'],
            report['grids_fallback'],
            len(report['targets_skipped']),
            len(report['grids_skipped'])))

    if report['crop_mismatch_views']:
        output.print_md(
            '**Crop mismatch (extents would not reach the target crop):**')
        for vname in report['crop_mismatch_views']:
            output.print_md('- {0}'.format(vname))

    if report['targets_skipped']:
        output.print_md('**Targets skipped (ineligible):**')
        for vname, reason in report['targets_skipped']:
            output.print_md('- {0} -- {1}'.format(vname, reason))

    if report['grids_skipped']:
        output.print_md('**Grids skipped:**')
        for vname, gname, reason in report['grids_skipped']:
            output.print_md('- [{0}] grid {1} -- {2}'.format(vname, gname, reason))


# =============================================================================
# STEP 4 -- MAIN
# =============================================================================

def main():
    output.print_md('## Align Grids')

    # [1] Collect views
    output.print_md('**[1] Collecting views...**')
    try:
        view_items = _collect_views()
    except Exception as ex:
        output.print_md('**[ERROR] [1] Collection failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Align Grids', 'Failed to collect views:\n' + str(ex))
        return

    if not view_items:
        output.print_md('**[SKIP] No alignable views found.**')
        TaskDialog.Show('Align Grids', 'No plan / section / elevation views found.')
        return

    output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0} view(s)'.format(len(view_items)))

    # [2] Show UI
    output.print_md('**[2] Launching UI...**')
    try:
        window = OA_AlignGridsWindow(view_items)
        window.ShowDialog()
    except Exception as ex:
        output.print_md('**[ERROR] [2] UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Align Grids', 'UI failed:\n' + str(ex))
        return

    if window.result_mode is None:
        output.print_md('**[SKIP] User cancelled.**')
        return

    # [3] Dispatch by mode
    mode = window.result_mode

    if mode == 'copy':
        ref = doc.GetElement(make_id(window.result_reference_id))
        if ref is None:
            output.print_md('**[SKIP] Reference view no longer available.**')
            TaskDialog.Show('Align Grids', 'The reference view is no longer available.')
            return
        if not _annotation_crop_edges(ref):
            output.print_md('**[SKIP] Reference has no annotation crop -- copy cancelled.**')
            TaskDialog.Show('Align Grids',
                            'Reference has no annotation crop. Enable it before copying.')
            return
        targets = _resolve_views(window.result_view_ids)
        if not targets:
            output.print_md('**[SKIP] Target views no longer available.**')
            return
        output.print_md('**[3] Copying grid extents to {0} target view(s)...**'.format(len(targets)))
        try:
            report = copy_grid_extents(doc, ref, targets, window.result_fallback)
        except Exception as ex:
            output.print_md('**[ERROR] Copy transaction rolled back:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('Align Grids', 'Failed:\n' + str(ex))
            return
        _print_copy_report(report)
        TaskDialog.Show(
            'Align Grids -- Done',
            'Copy done.\n\n'
            'Targets matched    : {0}\n'
            'Grids copied       : {1}\n'
            'Grids via fallback : {2}\n'
            'Targets skipped    : {3}\n'
            'Grids skipped      : {4}'.format(
                report['targets_matched'],
                report['grids_copied'],
                report['grids_fallback'],
                len(report['targets_skipped']),
                len(report['grids_skipped'])))
        return

    # reach-the-crop modes
    if mode == 'reach_active':
        active = uidoc.ActiveView
        if active is None:
            output.print_md('**[SKIP] No active view.**')
            TaskDialog.Show('Align Grids', 'There is no active view.')
            return
        if active.ViewType not in _TYPE_LABELS:
            output.print_md('**[SKIP] Active view type not supported.**')
            TaskDialog.Show('Align Grids', 'Active view type not supported.')
            return
        views = [active]
    else:  # 'reach_selected'
        views = _resolve_views(window.result_view_ids)
        if not views:
            output.print_md('**[SKIP] Selected views no longer available.**')
            return

    # [4] Do Revit work (engine owns the transaction)
    output.print_md('**[3] Aligning grids in {0} view(s)...**'.format(len(views)))
    try:
        report = align_grids_to_crop(doc, views)
    except Exception as ex:
        output.print_md('**[ERROR] Align transaction rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Align Grids', 'Failed:\n' + str(ex))
        return

    # [5] Report
    _print_reach_report(report)
    TaskDialog.Show(
        'Align Grids -- Done',
        'Done.\n\n'
        'Views processed : {0}\n'
        'Grids aligned   : {1}\n'
        'Views skipped   : {2}\n'
        'Grids skipped   : {3}'.format(
            report['views_processed'],
            report['grids_aligned'],
            len(report['views_skipped']),
            len(report['grids_skipped'])))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
