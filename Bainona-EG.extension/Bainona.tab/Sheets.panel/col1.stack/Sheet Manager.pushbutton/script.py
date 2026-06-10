# -*- coding: utf-8 -*-
# Sheet Manager -- manage and create sheets from one window (three tabs).
# Author: Omar Abdelaziz

__title__  = 'Sheet Manager'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 2.0
Date    = 09.06.2026
_____________________________________________________________________
Description:

One window, three tabs:

  Title Blocks -- bulk-swap / place the title block on many sheets at once
                  (the original Title Block Manager).
  From Views   -- drag unplaced project views onto sheet cards (many views
                  per sheet), or tick views and create one sheet each.
  From CSV     -- create one blank sheet per row of a SheetNumber/SheetName CSV.

_____________________________________________________________________
How-To:

  Title Blocks:
    1. Tick sheets, pick a Target title block, click Apply Title Block Changes.

  From Views:
    1. Drag views from the list onto a card (or "+ Add Card" for a new one).
    2. Or tick views and click "One sheet per ticked view".
    3. Pick a title block, click Generate Sheets.

  From CSV:
    1. Browse to a CSV (SheetNumber, SheetName columns, header row).
    2. Pick a title block, click Create Sheets from CSV.

_____________________________________________________________________
Notes:

- All sheet / viewport creation runs after the window closes, inside a single
  transaction with per-item error capture.
- Sheet numbers that already exist are made unique automatically (suffix *).
- Placeholder sheets are excluded from the Title Blocks tab.

_____________________________________________________________________
TODO:
[FEATURE] - Per-card view layout / scale control (currently a simple stack)
[FEATURE] - CSV column for views per sheet
[FEATURE] - Edit title block instance params (Drawn By / Date / Status)

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import traceback

from System.Collections.Generic import List

from Autodesk.Revit.DB import (
    ElementId,
    Revision,
    Transaction,
    Viewport,
    ViewSheet,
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
from bainona.views import get_placeable_views
from bainona.legend import activate_symbol
from sm_window import (
    SheetData,
    OA_SheetManagerWindow,
    NONE_LABEL,
    MULTI_LABEL,
)

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document

output.print_md('**[STEP 1] Imports -- OK**')

# Characters Revit forbids in sheet number / name.
_FORBIDDEN = u'\\:{}[]|;<>?`~'


# =============================================================================
# STEP 2 -- SHARED HELPERS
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


def _current_tb_label(instances, id_to_name):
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
    """Collects every real sheet wrapped in SheetData + the title block map."""
    tb_types      = get_title_block_types(doc)                  # {label: ElementId}
    name_to_intid = dict((k, v.IntegerValue) for k, v in tb_types.items())
    id_to_name    = dict((v.IntegerValue, k) for k, v in tb_types.items())

    real_labels = sorted(name_to_intid.keys())
    available   = [NONE_LABEL, MULTI_LABEL] + real_labels

    tb_by_sheet = get_title_blocks_by_sheet(doc)

    items = []
    for s in get_all_sheets(doc):
        instances = tb_by_sheet.get(s.Id.IntegerValue, [])
        current   = _current_tb_label(instances, id_to_name)
        items.append(SheetData(
            s.Id.IntegerValue, s.SheetNumber, s.Name, current, available))
    return items, name_to_intid


def _existing_sheet_numbers():
    nums = set()
    for s in get_all_sheets(doc):
        try:
            nums.add(s.SheetNumber)
        except Exception:
            pass
    return nums


def _unique_number(taken, desired):
    """Return desired if free, else append '*' until unique (mirrors EF)."""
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


def _revision_label(rev):
    """Short, sortable label for a Revision element, e.g.
    'Seq 2 | 2026-06-09 | Tender issue [Issued]'."""
    try:
        seq = rev.SequenceNumber
    except Exception:
        seq = '?'
    parts = ['Seq {0}'.format(seq)]
    try:
        if rev.RevisionDate:
            parts.append(rev.RevisionDate)
    except Exception:
        pass
    try:
        if rev.Description:
            parts.append(rev.Description)
    except Exception:
        pass
    label = ' | '.join(parts)
    try:
        if rev.Issued:
            label += ' [Issued]'
    except Exception:
        pass
    return label


def _collect_revisions():
    """Returns ([ {id, label} ] ordered by sequence, {sheet_id_int: [rev_id_int]})."""
    revisions = []
    try:
        for rid in Revision.GetAllRevisionIds(doc):
            rev = doc.GetElement(rid)
            if rev is None:
                continue
            revisions.append({'id': rid.IntegerValue, 'label': _revision_label(rev)})
    except Exception:
        output.print_md('&nbsp;&nbsp;&nbsp;[WARN] Could not read revisions:')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))

    sheet_rev_map = {}
    for s in get_all_sheets(doc):
        try:
            sheet_rev_map[s.Id.IntegerValue] = [
                eid.IntegerValue for eid in s.GetAdditionalRevisionIds()]
        except Exception:
            sheet_rev_map[s.Id.IntegerValue] = []
    return revisions, sheet_rev_map


# =============================================================================
# STEP 3a -- TITLE BLOCK APPLY  (single tx, per-sheet error capture)
# =============================================================================

def _do_apply(changes):
    """changes: { sheet_id_int: target_symbol_id_int }"""
    ok, fail, swapped, placed = 0, 0, 0, 0
    errors = []

    t = Transaction(doc, 'Sheet Manager -- Apply Title Blocks')
    try:
        t.Start()

        sym_cache = {}
        for sym_id in set(changes.values()):
            sym = doc.GetElement(ElementId(sym_id))
            sym_cache[sym_id] = sym
            if sym is not None:
                activate_symbol(sym)
        doc.Regenerate()

        tb_by_sheet = get_title_blocks_by_sheet(doc)

        for sheet_id, sym_id in iter_with_progress(
                list(changes.items()), 'Applying title blocks'):
            sheet = doc.GetElement(ElementId(sheet_id))
            sym   = sym_cache.get(sym_id)
            if sheet is None or sym is None:
                fail += 1
                errors.append('sheet id {0}: sheet or title block not found'.format(sheet_id))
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
# STEP 3b -- CREATE SHEETS FROM VIEW CARDS
# =============================================================================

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


def _create_from_views(cards, tb_id):
    """cards: [ {number, name, view_ids:[int]} ]"""
    created, placed, failed = 0, 0, 0
    errors = []

    t = Transaction(doc, 'Sheet Manager -- Create from Views')
    try:
        t.Start()
        _activate_and_regen(tb_id)
        taken = _existing_sheet_numbers()

        for card in iter_with_progress(list(cards), 'Creating sheets from views'):
            try:
                sheet = _new_sheet(tb_id, card.get('number', ''), card.get('name', ''), taken)
                created += 1
                tag = _sheet_tag(sheet)

                # Simple stacked layout: two columns, stepping down the sheet.
                col, row = 0, 0
                for vid in card.get('view_ids', []):
                    view_id = ElementId(vid)
                    try:
                        if Viewport.CanAddViewToSheet(doc, sheet.Id, view_id):
                            x = 0.5 + col * 1.4
                            y = 1.6 - row * 0.9
                            Viewport.Create(doc, sheet.Id, view_id, XYZ(x, y, 0))
                            placed += 1
                            col += 1
                            if col >= 2:
                                col = 0
                                row += 1
                        else:
                            errors.append('{0}: view id {1} cannot be placed (already on a sheet or unsupported)'.format(tag, vid))
                    except Exception as vex:
                        errors.append('{0}: view id {1} -- {2}'.format(tag, vid, str(vex)))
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
# STEP 3c -- CREATE SHEETS FROM CSV
# =============================================================================

def _create_from_csv(rows, tb_id):
    """rows: [ {number, name} ]"""
    created, failed = 0, 0
    errors = []

    t = Transaction(doc, 'Sheet Manager -- Create from CSV')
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
# STEP 3d -- ASSIGN REVISIONS TO SHEETS
# =============================================================================

def _assign_revisions(changes):
    """changes: { sheet_id_int: [revision_id_int, ...] } -- the full desired
    set of *additional* revisions for each changed sheet."""
    updated, failed = 0, 0
    errors = []

    t = Transaction(doc, 'Sheet Manager -- Assign Revisions')
    try:
        t.Start()
        for sheet_id, rev_ids in iter_with_progress(
                list(changes.items()), 'Assigning revisions'):
            sheet = doc.GetElement(ElementId(sheet_id))
            if sheet is None:
                failed += 1
                errors.append('sheet id {0}: not found'.format(sheet_id))
                continue
            tag = _sheet_tag(sheet)
            try:
                id_list = List[ElementId]()
                for r in rev_ids:
                    id_list.Add(ElementId(r))
                sheet.SetAdditionalRevisionIds(id_list)
                updated += 1
                output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0} -- {1} revision(s)'.format(
                    tag, len(rev_ids)))
            except Exception as ex:
                failed += 1
                errors.append('{0}: {1}'.format(tag, str(ex)))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0} -- {1}'.format(tag, str(ex)))

        t.Commit()
        return updated, failed, errors

    except Exception as ex:
        if t.HasStarted():
            try: t.RollBack()
            except Exception: pass
        output.print_md('**[ERROR] Assign-Revisions rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return 0, len(changes), [str(ex)]


# =============================================================================
# STEP 4 -- MAIN
# =============================================================================

def _dump_errors(errors):
    if errors:
        output.print_md('**Errors / skipped:**')
        for line in errors:
            output.print_md('- {0}'.format(line))


def main():
    output.print_md('## Sheet Manager')

    # [1] Collect
    output.print_md('**[1] Collecting sheets, title blocks and views...**')
    try:
        sheet_data, name_to_intid = _build_sheet_data_list()
        placeable = get_placeable_views(doc)
        revisions, sheet_rev_map = _collect_revisions()
    except Exception as ex:
        output.print_md('**[ERROR] [1] Collection failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Sheet Manager', 'Failed to collect data:\n' + str(ex))
        return

    if not name_to_intid:
        output.print_md('**[SKIP] No title block types loaded.**')
        TaskDialog.Show(
            'Sheet Manager',
            'No title block families are loaded in this project.\n'
            'Load a title block family first, then run again.')
        return

    output.print_md(
        '&nbsp;&nbsp;&nbsp;[OK] {0} sheet(s), {1} title block type(s), {2} placeable view(s), {3} revision(s)'.format(
            len(sheet_data), len(name_to_intid), len(placeable), len(revisions)))

    # [2] Show UI
    output.print_md('**[2] Launching UI...**')
    try:
        window = OA_SheetManagerWindow(
            sheet_data, name_to_intid, placeable, revisions, sheet_rev_map)
        window.ShowDialog()
    except Exception as ex:
        output.print_md('**[ERROR] [2] UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Sheet Manager', 'UI failed:\n' + str(ex))
        return

    action = window.result_action
    if action is None:
        output.print_md('**[SKIP] User cancelled.**')
        return

    # [3] Dispatch
    if action == 'apply_titleblocks':
        changes = dict(window.result_changes)
        output.print_md('**[3] Applying title blocks to {0} sheet(s)...**'.format(len(changes)))
        ok, fail, swapped, placed, errors = _do_apply(changes)
        output.print_md('---')
        output.print_md(
            '## Summary\n| Result | Count |\n|---|---|\n'
            '| [OK] Swapped | {0} |\n| [OK] Placed | {1} |\n| [ERROR] Failed | {2} |'.format(
                swapped, placed, fail))
        _dump_errors(errors)
        TaskDialog.Show('Sheet Manager -- Done',
                        'Title blocks updated.\n\nSwapped: {0}\nPlaced: {1}\nFailed: {2}'.format(
                            swapped, placed, fail))

    elif action == 'create_from_views':
        cards = list(window.result_cards)
        tb_id = window.result_views_tb_id
        output.print_md('**[3] Creating {0} sheet(s) from views...**'.format(len(cards)))
        created, placed, failed, errors = _create_from_views(cards, tb_id)
        output.print_md('---')
        output.print_md(
            '## Summary\n| Result | Count |\n|---|---|\n'
            '| [OK] Sheets created | {0} |\n| [OK] Viewports placed | {1} |\n| [ERROR] Failed | {2} |'.format(
                created, placed, failed))
        _dump_errors(errors)
        TaskDialog.Show('Sheet Manager -- Done',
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
        TaskDialog.Show('Sheet Manager -- Done',
                        'Sheets created from CSV.\n\nSheets: {0}\nFailed: {1}'.format(created, failed))

    elif action == 'assign_revisions':
        changes = dict(window.result_revisions)
        output.print_md('**[3] Assigning revisions on {0} sheet(s)...**'.format(len(changes)))
        updated, failed, errors = _assign_revisions(changes)
        output.print_md('---')
        output.print_md(
            '## Summary\n| Result | Count |\n|---|---|\n'
            '| [OK] Sheets updated | {0} |\n| [ERROR] Failed | {1} |'.format(updated, failed))
        _dump_errors(errors)
        TaskDialog.Show('Sheet Manager -- Done',
                        'Sheet revisions updated.\n\nSheets: {0}\nFailed: {1}'.format(updated, failed))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
