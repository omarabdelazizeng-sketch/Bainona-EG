# -*- coding: utf-8 -*-
# Title Block Manager -- bulk-swap / place title blocks across many sheets.
# Author: Omar Abdelaziz

__title__  = 'Title Block\nManager'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0
Date    = 05.06.2026
_____________________________________________________________________
Description:

Bulk-change the title block on many sheets at once. Lists every real
sheet with its current title block (Family : Type). Pick a target per
row, or tick several sheets and apply one title block to all of them.
Sheets that have no title block get the chosen one placed at the origin.

_____________________________________________________________________
How-To:

1. Click the button.
2. Tick the sheets to change (or use Select All).
3. Pick a target in the toolbar and click "Set target for ticked",
   or set each row's Target column individually.
4. Click Apply Changes.
5. Check the output panel for a per-sheet report.

_____________________________________________________________________
Notes:

- Swapping to a different sheet size does NOT reflow viewports or
  annotations -- they keep their position (standard Revit behaviour).
- Swapping families can reset title-block instance parameters to the
  new type's defaults. Sheet number / name are sheet parameters and
  are unaffected.
- Placeholder sheets are excluded -- they cannot host a title block.
- All changes run in a single transaction with per-sheet error capture,
  so one bad sheet does not abort the rest.

_____________________________________________________________________
TODO:
[FEATURE] - Edit title block instance params (Drawn By / Date / Status)
[FEATURE] - Remove title block from selected sheets

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import traceback

from Autodesk.Revit.DB import (
    ElementId,
    Transaction,
    XYZ,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from oa_utils import (
    get_title_block_types,
    get_all_sheets,
    get_title_blocks_by_sheet,
    iter_with_progress,
)
from bainona.legend import activate_symbol
from tbm_window import (
    SheetData,
    OA_TitleBlockManagerWindow,
    NONE_LABEL,
    MULTI_LABEL,
)

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document

output.print_md('**[STEP 1] Imports -- OK**')


# =============================================================================
# STEP 2 -- HELPERS
# =============================================================================

def _sheet_tag(sheet):
    """Returns 'number - name' for logging."""
    try:
        return '{0} - {1}'.format(sheet.SheetNumber, sheet.Name)
    except Exception:
        return 'id {0}'.format(sheet.Id.IntegerValue)


def _current_tb_label(instances, id_to_name):
    """
    Returns the label describing a sheet's current title block, given the list
    of title block instances already collected for that sheet:
      NONE_LABEL   -- no title block on the sheet
      MULTI_LABEL  -- more than one title block, or an unrecognised type
      "Family : Type" -- the single title block type carried by the sheet
    """
    if not instances:
        return NONE_LABEL

    type_ids = set()
    for inst in instances:
        try:
            type_ids.add(inst.GetTypeId().IntegerValue)
        except Exception:
            pass

    if len(type_ids) == 1:
        tid = next(iter(type_ids))
        return id_to_name.get(tid, MULTI_LABEL)
    return MULTI_LABEL


def _build_sheet_data_list():
    """
    Collects every real sheet wrapped in a SheetData, plus the
    { "Family : Type": symbol_id_int } map for the window.
    Returns (sheet_data_list, name_to_intid).
    """
    tb_types = get_title_block_types(doc)                       # {label: ElementId}
    name_to_intid = dict((k, v.IntegerValue) for k, v in tb_types.items())
    id_to_name    = dict((v.IntegerValue, k) for k, v in tb_types.items())

    real_labels = sorted(name_to_intid.keys())
    available   = [NONE_LABEL, MULTI_LABEL] + real_labels

    # One document-wide pass instead of a per-sheet view-scoped collector
    # (the latter regenerates every sheet and is catastrophically slow).
    tb_by_sheet = get_title_blocks_by_sheet(doc)

    items = []
    for s in get_all_sheets(doc):
        instances = tb_by_sheet.get(s.Id.IntegerValue, [])
        current   = _current_tb_label(instances, id_to_name)
        items.append(SheetData(
            s.Id.IntegerValue, s.SheetNumber, s.Name, current, available))
    return items, name_to_intid


# =============================================================================
# STEP 3 -- ACTION (single transaction, per-sheet error capture)
# =============================================================================

def _do_apply(changes):
    """
    changes: { sheet_id_int: target_symbol_id_int }
    Swaps the title block on sheets that already have one, places a new one on
    sheets that don't. Returns (ok, fail, swapped, placed, error_lines).
    """
    ok, fail, swapped, placed = 0, 0, 0, 0
    errors = []

    t = Transaction(doc, 'Title Block Manager -- Apply')
    try:
        t.Start()

        # Activate every distinct target symbol once, then regenerate so the
        # newly-activated types are usable for placement in this same tx.
        sym_cache = {}
        for sym_id in set(changes.values()):
            sym = doc.GetElement(ElementId(sym_id))
            sym_cache[sym_id] = sym
            if sym is not None:
                activate_symbol(sym)
        doc.Regenerate()

        # Group existing title blocks by sheet in one pass (no per-sheet
        # view-scoped collectors -- see get_title_blocks_by_sheet docstring).
        tb_by_sheet = get_title_blocks_by_sheet(doc)

        for sheet_id, sym_id in iter_with_progress(
                list(changes.items()), 'Updating title blocks'):
            sheet = doc.GetElement(ElementId(sheet_id))
            sym   = sym_cache.get(sym_id)

            if sheet is None or sym is None:
                fail += 1
                errors.append('sheet id {0}: sheet or title block not found'.format(sheet_id))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] sheet id {0}: missing element'.format(sheet_id))
                continue

            tag = _sheet_tag(sheet)
            try:
                instances = tb_by_sheet.get(sheet_id, [])
                if instances:
                    for inst in instances:
                        inst.ChangeTypeId(ElementId(sym_id))
                    swapped += 1
                    ok += 1
                    output.print_md('&nbsp;&nbsp;&nbsp;[OK] Swapped: {0}'.format(tag))
                else:
                    doc.Create.NewFamilyInstance(XYZ(0, 0, 0), sym, sheet)
                    placed += 1
                    ok += 1
                    output.print_md('&nbsp;&nbsp;&nbsp;[OK] Placed: {0}'.format(tag))
            except Exception as ex:
                fail += 1
                errors.append('{0}: {1}'.format(tag, str(ex)))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0} -- {1}'.format(tag, str(ex)))

        t.Commit()
        return ok, fail, swapped, placed, errors

    except Exception as ex:
        if t.HasStarted():
            try: t.RollBack()
            except Exception: pass
        output.print_md('**[ERROR] Apply transaction rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return 0, len(changes), 0, 0, [str(ex)]


# =============================================================================
# STEP 4 -- MAIN
# =============================================================================

def main():
    output.print_md('## Title Block Manager')

    # [1] Collect
    output.print_md('**[1] Collecting sheets and title block types...**')
    try:
        sheet_data, name_to_intid = _build_sheet_data_list()
    except Exception as ex:
        output.print_md('**[ERROR] [1] Collection failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Title Block Manager', 'Failed to collect sheets:\n' + str(ex))
        return

    if not name_to_intid:
        output.print_md('**[SKIP] No title block types loaded.**')
        TaskDialog.Show(
            'Title Block Manager',
            'No title block families are loaded in this project.\n'
            'Load a title block family first, then run again.')
        return

    if not sheet_data:
        output.print_md('**[SKIP] No sheets found.**')
        TaskDialog.Show('Title Block Manager', 'No sheets found in this document.')
        return

    output.print_md(
        '&nbsp;&nbsp;&nbsp;[OK] {0} sheet(s), {1} title block type(s)'.format(
            len(sheet_data), len(name_to_intid)))

    # [2] Show UI
    output.print_md('**[2] Launching UI...**')
    try:
        window = OA_TitleBlockManagerWindow(sheet_data, name_to_intid)
        window.ShowDialog()
    except Exception as ex:
        output.print_md('**[ERROR] [2] UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Title Block Manager', 'UI failed:\n' + str(ex))
        return

    # [3] Did the user apply anything?
    if window.result_action is None:
        output.print_md('**[SKIP] User cancelled.**')
        return

    changes = dict(window.result_changes)
    output.print_md('**[3] Applying changes to {0} sheet(s)...**'.format(len(changes)))
    ok, fail, swapped, placed, errors = _do_apply(changes)

    # [4] Summary
    output.print_md('---')
    output.print_md(
        '## Summary\n'
        '| Result | Count |\n'
        '|---|---|\n'
        '| [OK] Swapped | {0} |\n'
        '| [OK] Placed  | {1} |\n'
        '| [ERROR] Failed | {2} |'.format(swapped, placed, fail))
    if errors:
        output.print_md('**Errors:**')
        for line in errors:
            output.print_md('- {0}'.format(line))

    TaskDialog.Show(
        'Title Block Manager -- Done',
        'Done.\n\n'
        '[OK]   Swapped : {0}\n'
        '[OK]   Placed  : {1}\n'
        '[FAIL] Failed  : {2}'.format(swapped, placed, fail))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
