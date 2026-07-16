# -*- coding: utf-8 -*-
# Sheet Creator -- create new sheets from views or from a CSV.
# Author: Omar Abdelaziz

__title__  = 'Sheet Creator'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 2.1
Date    = 16.07.2026
_____________________________________________________________________
Description:

Create new sheets, two ways (one window, two tabs):

  From Views -- drag unplaced project views onto sheet cards (many views
                per sheet), or tick views and create one sheet each.
  From CSV   -- create one blank sheet per row of a SheetNumber/SheetName CSV.

To manage EXISTING sheets (swap title blocks, assign revisions) use the
separate Sheet Manager button.

_____________________________________________________________________
How-To:

  From Views:
    1. Drag views from the list onto a card (or "+ Add Card" for a new one).
    2. Or tick views and click "One sheet per ticked view".
    3. Layout bar: keep "Simple stack", or pick "Copy from template sheet"
       to drop each card's views onto the template's viewport positions
       (optionally re-placing the template's legends and schedules too).
    4. Pick a title block, click Generate Sheets.

  From CSV:
    1. Browse to a CSV (SheetNumber, SheetName columns, header row).
    2. Pick a title block, click Create Sheets from CSV.

_____________________________________________________________________
Notes:

- All sheet / viewport creation runs after the window closes, inside a single
  transaction with per-item error capture.
- Sheet numbers that already exist are made unique automatically (suffix *).
- Template layout (v2.1): a "template" is just an existing sheet with views
  placed. Card views land on the template's viewport centres in reading order
  (top row first, left to right); extra views continue in the classic
  two-column stack. Legends / schedules are re-placed at the template's
  positions when their checkboxes are ticked.

_____________________________________________________________________
TODO:
[FEATURE] - Per-view scale control on placement
[FEATURE] - CSV column for views per sheet

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import traceback

from Autodesk.Revit.DB import (
    ElementId,
    Transaction,
    ViewSheet,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from oa_utils import (
    get_title_block_types,
    get_all_sheets,
    iter_with_progress,
)
from bainona.views import get_placeable_views
from bainona.legend import activate_symbol
from bec_sheet_engine import (
    get_sheet_layout,
    place_views_on_sheet,
    place_template_extras,
)
from sc_window import OA_SheetCreatorWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document

output.print_md('**[STEP 1] Imports -- OK**')

# Characters Revit forbids in sheet number / name.
_FORBIDDEN = u'\\:{}[]|;<>?`~'


# =============================================================================
# STEP 2 -- HELPERS
# =============================================================================

def _sheet_tag(sheet):
    try:
        return '{0} - {1}'.format(sheet.SheetNumber, sheet.Name)
    except Exception:
        return 'id {0}'.format(sheet.Id.IntegerValue)


def _clean(text):
    """Strip characters Revit rejects in sheet number / name fields."""
    if not text:
        return text
    return ''.join(c for c in text if c not in _FORBIDDEN)


def _existing_sheet_numbers():
    nums = set()
    for s in get_all_sheets(doc):
        try:
            nums.add(s.SheetNumber)
        except Exception:
            pass
    return nums


def _unique_number(taken, desired):
    """Return desired if free, else append '*' until unique."""
    num = desired
    guard = 0
    while num in taken and guard < 200:
        num += '*'
        guard += 1
    return num


def _activate_and_regen(sym_id):
    sym = doc.GetElement(ElementId(sym_id))
    if sym is not None:
        activate_symbol(sym)
    doc.Regenerate()
    return sym


def _new_sheet(tb_id, number, name, taken):
    """Create a ViewSheet, set its (cleaned, de-duplicated) number/name."""
    sheet = ViewSheet.Create(doc, ElementId(tb_id))
    name = _clean(name)
    if name:
        try:
            sheet.Name = name
        except Exception:
            pass
    number = _clean(number)
    if number:
        unique = _unique_number(taken, number)
        try:
            sheet.SheetNumber = unique
            taken.add(unique)
        except Exception:
            taken.add(sheet.SheetNumber)
    else:
        taken.add(sheet.SheetNumber)
    return sheet


# =============================================================================
# STEP 3a -- CREATE SHEETS FROM VIEW CARDS
# =============================================================================

def _create_from_views(cards, tb_id, layout_mode='stack', template_id=None,
                       keep_legends=True, keep_schedules=True):
    """cards: [ {number, name, view_ids:[int]} ]"""
    created, placed, failed = 0, 0, 0
    errors = []

    t = Transaction(doc, 'Sheet Creator -- Create from Views')
    try:
        t.Start()
        _activate_and_regen(tb_id)
        taken = _existing_sheet_numbers()

        # Template layout (v2.1): read the template sheet's viewport slots
        # once; every card reuses them. Falls back to the stack on trouble.
        layout = None
        if layout_mode == 'template' and template_id is not None:
            template_sheet = doc.GetElement(ElementId(template_id))
            if template_sheet is not None:
                layout = get_sheet_layout(doc, template_sheet)
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;[OK] Template layout: {0} slot(s), '
                    '{1} legend(s), {2} schedule(s)'.format(
                        len(layout['slots']), len(layout['legends']),
                        len(layout['schedules'])))
            else:
                errors.append('template sheet unavailable -- '
                              'fell back to the simple stack layout')
        slots = layout['slots'] if layout else None

        for card in iter_with_progress(list(cards), 'Creating sheets from views'):
            try:
                sheet = _new_sheet(tb_id, card.get('number', ''), card.get('name', ''), taken)
                created += 1
                tag = _sheet_tag(sheet)

                n, errs = place_views_on_sheet(
                    doc, sheet, card.get('view_ids', []), slots)
                placed += n
                errors.extend(['{0}: {1}'.format(tag, m) for m in errs])

                if layout is not None:
                    n2, errs2 = place_template_extras(
                        doc, sheet, layout, keep_legends, keep_schedules)
                    placed += n2
                    errors.extend(['{0}: {1}'.format(tag, m) for m in errs2])

                output.print_md('&nbsp;&nbsp;&nbsp;[OK] Created: {0}'.format(tag))
            except Exception as ex:
                failed += 1
                errors.append('card "{0} / {1}": {2}'.format(
                    card.get('number', ''), card.get('name', ''), str(ex)))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0}'.format(str(ex)))

        t.Commit()
        return created, placed, failed, errors

    except Exception as ex:
        if t.HasStarted():
            try: t.RollBack()
            except Exception: pass
        output.print_md('**[ERROR] Create-from-Views rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return 0, 0, len(cards), [str(ex)]


# =============================================================================
# STEP 3b -- CREATE SHEETS FROM CSV
# =============================================================================

def _create_from_csv(rows, tb_id):
    """rows: [ {number, name} ]"""
    created, failed = 0, 0
    errors = []

    t = Transaction(doc, 'Sheet Creator -- Create from CSV')
    try:
        t.Start()
        _activate_and_regen(tb_id)
        taken = _existing_sheet_numbers()

        for r in iter_with_progress(list(rows), 'Creating sheets from CSV'):
            try:
                sheet = _new_sheet(tb_id, r.get('number', ''), r.get('name', ''), taken)
                created += 1
                output.print_md('&nbsp;&nbsp;&nbsp;[OK] Created: {0}'.format(_sheet_tag(sheet)))
            except Exception as ex:
                failed += 1
                errors.append('row "{0} / {1}": {2}'.format(
                    r.get('number', ''), r.get('name', ''), str(ex)))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0}'.format(str(ex)))

        t.Commit()
        return created, failed, errors

    except Exception as ex:
        if t.HasStarted():
            try: t.RollBack()
            except Exception: pass
        output.print_md('**[ERROR] Create-from-CSV rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return 0, len(rows), [str(ex)]


# =============================================================================
# STEP 4 -- MAIN
# =============================================================================

def _dump_errors(errors):
    if errors:
        output.print_md('**Errors / skipped:**')
        for line in errors:
            output.print_md('- {0}'.format(line))


def main():
    output.print_md('## Sheet Creator')

    # [1] Collect title blocks + placeable views
    output.print_md('**[1] Collecting title blocks and views...**')
    try:
        tb_types      = get_title_block_types(doc)               # {label: ElementId}
        name_to_intid = dict((k, v.IntegerValue) for k, v in tb_types.items())
        placeable     = get_placeable_views(doc)
        template_map  = {}                                       # {label: sheet id int}
        for s in get_all_sheets(doc):
            try:
                if s.GetAllViewports().Count > 0:
                    template_map['{0} - {1}'.format(s.SheetNumber, s.Name)] = \
                        s.Id.IntegerValue
            except Exception:
                pass
    except Exception as ex:
        output.print_md('**[ERROR] [1] Collection failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Sheet Creator', 'Failed to collect data:\n' + str(ex))
        return

    if not name_to_intid:
        output.print_md('**[SKIP] No title block types loaded.**')
        TaskDialog.Show(
            'Sheet Creator',
            'No title block families are loaded in this project.\n'
            'Load a title block family first, then run again.')
        return

    output.print_md(
        '&nbsp;&nbsp;&nbsp;[OK] {0} title block type(s), {1} placeable view(s)'.format(
            len(name_to_intid), len(placeable)))

    # [2] Show UI
    output.print_md('**[2] Launching UI...**')
    try:
        window = OA_SheetCreatorWindow(name_to_intid, placeable, template_map)
        window.ShowDialog()
    except Exception as ex:
        output.print_md('**[ERROR] [2] UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Sheet Creator', 'UI failed:\n' + str(ex))
        return

    action = window.result_action
    if action is None:
        output.print_md('**[SKIP] User cancelled.**')
        return

    # [3] Dispatch
    if action == 'create_from_views':
        cards = list(window.result_cards)
        tb_id = window.result_views_tb_id
        output.print_md('**[3] Creating {0} sheet(s) from views...**'.format(len(cards)))
        created, placed, failed, errors = _create_from_views(
            cards, tb_id,
            layout_mode=window.result_layout_mode,
            template_id=window.result_template_id,
            keep_legends=window.result_keep_legends,
            keep_schedules=window.result_keep_schedules)
        output.print_md('---')
        output.print_md(
            '## Summary\n| Result | Count |\n|---|---|\n'
            '| [OK] Sheets created | {0} |\n| [OK] Viewports placed | {1} |\n| [ERROR] Failed | {2} |'.format(
                created, placed, failed))
        _dump_errors(errors)
        TaskDialog.Show('Sheet Creator -- Done',
                        'Sheets created from views.\n\nSheets: {0}\nViewports: {1}\nFailed: {2}'.format(
                            created, placed, failed))

    elif action == 'create_from_csv':
        rows  = list(window.result_csv_rows)
        tb_id = window.result_csv_tb_id
        output.print_md('**[3] Creating {0} sheet(s) from CSV...**'.format(len(rows)))
        created, failed, errors = _create_from_csv(rows, tb_id)
        output.print_md('---')
        output.print_md(
            '## Summary\n| Result | Count |\n|---|---|\n'
            '| [OK] Sheets created | {0} |\n| [ERROR] Failed | {1} |'.format(created, failed))
        _dump_errors(errors)
        TaskDialog.Show('Sheet Creator -- Done',
                        'Sheets created from CSV.\n\nSheets: {0}\nFailed: {1}'.format(created, failed))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
