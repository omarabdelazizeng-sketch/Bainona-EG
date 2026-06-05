# -*- coding: utf-8 -*-
# Align Grids -- align grid 2D extents to the annotation crop of view(s).
# Author: Omar Abdelaziz

__title__  = 'Align\nGrids'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0
Date    = 05.06.2026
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
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import traceback

from Autodesk.Revit.DB import (
    ElementId,
    FilteredElementCollector,
    View,
    ViewType,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from bec_sheet_engine import align_grids_to_crop
from ag_window import ViewItem, OA_AlignGridsWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document

output.print_md('**[STEP 1] Imports -- OK**')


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


def _collect_views():
    """Every non-template graphical view whose type can carry alignable grids."""
    items = []
    for v in FilteredElementCollector(doc).OfClass(View):
        try:
            if v.IsTemplate:
                continue
            if v.ViewType not in _TYPE_LABELS:
                continue
            items.append(ViewItem(v.Id.IntegerValue, v.Name, _vt_label(v.ViewType)))
        except Exception:
            continue
    items.sort(key=lambda it: (it.ViewType, it.ViewName))
    return items


# =============================================================================
# STEP 3 -- REPORT
# =============================================================================

def _print_report(report):
    output.print_md('---')
    output.print_md(
        '## Summary\n'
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

    # [3] Resolve the view list
    if window.result_mode == 'active':
        active = uidoc.ActiveView
        if active is None:
            output.print_md('**[SKIP] No active view.**')
            TaskDialog.Show('Align Grids', 'There is no active view.')
            return
        views = [active]
    else:
        views = []
        for vid in window.result_view_ids:
            v = doc.GetElement(ElementId(vid))
            if v is not None:
                views.append(v)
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
    _print_report(report)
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
