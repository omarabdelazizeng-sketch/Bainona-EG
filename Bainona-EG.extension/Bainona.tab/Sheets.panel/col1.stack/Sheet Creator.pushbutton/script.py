# -*- coding: utf-8 -*-
# Sheet Creator -- create new sheets from views or from a CSV.
# Author: Omar Abdelaziz

__title__  = 'Sheet Creator'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Date    = 14.10.2026
_____________________________________________________________________
Description:

Create new sheets, two ways (one window, two tabs):

  From Views -- drag unplaced project views onto sheet cards (many views
                per sheet), or tick views and create one sheet each.
  From CSV   -- round-trip: export existing sheets to CSV, edit in Excel,
                import back. Rows with a known SheetNumber UPDATE that sheet
                (name / parameters / added views); unknown numbers CREATE
                new sheets. Extra columns map to sheet parameters by exact
                Revit parameter name; a Views column (name1|name2) places
                views.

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
       Auto-number: prefix + start + step fills every card's
       SheetNumber in card order (leading zeros on Start set the padding).
    4. Pick a title block, click Generate Sheets.

  From CSV:
    1. (Optional) Export Sheets to CSV... -- pick the parameter columns you
       want, edit the file in Excel, add rows for new sheets.
    2. Browse to the CSV (header row required).
    3. Pick a title block (used for NEW rows), click Create / Update from CSV.

_____________________________________________________________________
Notes:

- All sheet / viewport creation runs after the window closes, inside a single
  transaction with per-item error capture.
- Sheet numbers that already exist are made unique automatically (suffix *).
- Template layout: a "template" is just an existing sheet with views
  placed. Card views land on the template's viewport centres in reading order
  (top row first, left to right); extra views continue in the classic
  two-column stack. Legends / schedules are re-placed at the template's
  positions when their checkboxes are ticked.
- Placeholders: "Create new rows as placeholder sheets" makes every
  NEW CSV row a placeholder (no title block; Views column skipped + reported;
  parameters still applied). Existing rows update normally. Manage / convert
  placeholders in Sheet Manager's Placeholders tab.
- CSV round-trip: reserved headers SheetNumber / SheetName / Views;
  every other header must match a Revit sheet parameter name exactly
  (e.g. "Drawn By"). Empty cells never blank an existing value. Read-only /
  unknown parameters and unknown / ambiguous view names are reported per
  sheet, not fatal. Shared logic lives in lib/bec_sheet_csv.py.

_____________________________________________________________________
TODO:
[FEATURE] - Per-view scale control on placement

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them. "pending test" marks a release
not yet confirmed in Revit.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe)
- [14.11.2026] pending test -- Update existing placeholders on CSV import and resolve view
  names across all non-template views, reporting ambiguous
  names.
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- FIX. Check CSV headers and failed reads, preserve
                               card order and numbering, export writable
                               columns, and report cancellation and naming
                               issues. CSV supports semicolons and ANSI
                               text.
- [16.07.2026] pending test -- FEATURE (was v2.4). New CSV rows can be created as placeholder
                               sheets.
- [16.07.2026] pending test -- FEATURE (was v2.3). Auto-number fills card numbers from prefix /
                               start / step.
- [16.07.2026] pending test -- FEATURE (was v2.2). CSV is a true round-trip: export with chosen
                               parameter columns, import upserts by Sheet Number.
- [16.07.2026] pending test -- FEATURE (was v2.1). Copy a template sheet's viewport layout.
- [12.06.2026] 1.0.0.0 -- Initial release (was v1.0). Split out of Sheet Manager (From Views + From
                          CSV).

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

from bainona.ids import id_int, make_id
from bainona.transactions import commit, safe_rollback, CommitFailed
import traceback

from Autodesk.Revit.DB import (
    ElementId,
    FilteredElementCollector,
    Transaction,
    ViewSheet,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from oa_utils import (
    get_title_block_types,
    get_all_sheets,
    get_all_views,
    iter_with_progress,
)
from bainona.views import get_placeable_views
from bainona.legend import activate_symbol
from bec_sheet_engine import (
    get_sheet_layout,
    place_views_on_sheet,
    place_template_extras,
)
import bec_sheet_csv
from sc_window import OA_SheetCreatorWindow

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document


# Characters Revit forbids in sheet number / name.
_FORBIDDEN = u'\\:{}[]|;<>?`~'


# =============================================================================
# STEP 2 -- HELPERS
# =============================================================================

def _sheet_tag(sheet):
    try:
        return '{0} - {1}'.format(sheet.SheetNumber, sheet.Name)
    except Exception:
        return 'id {0}'.format(id_int(sheet.Id))


def _clean(text):
    """Strip characters Revit rejects in sheet number / name fields."""
    if not text:
        return text
    return ''.join(c for c in text if c not in _FORBIDDEN)


def _existing_sheet_numbers():
    """Every taken sheet number -- INCLUDING placeholder sheets, which share
    the same number namespace (get_all_sheets excludes them)."""
    nums = set()
    for s in FilteredElementCollector(doc).OfClass(ViewSheet).ToElements():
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
    sym = doc.GetElement(make_id(sym_id))
    if sym is not None:
        activate_symbol(sym)
    doc.Regenerate()
    return sym


def _new_sheet(tb_id, number, name, taken, placeholder=False):
    """Create a ViewSheet (or placeholder), set its (cleaned, de-duplicated)
    number/name. Returns (sheet, notes); writes are unchanged."""
    notes = []
    if placeholder:
        sheet = ViewSheet.CreatePlaceholder(doc)
    else:
        sheet = ViewSheet.Create(doc, make_id(tb_id))
    name = _clean(name)
    if name:
        try:
            sheet.Name = name
        except Exception as ex:
            notes.append('name rejected: {0} -- {1}'.format(name, str(ex)))
    number = _clean(number)
    if number:
        unique = _unique_number(taken, number)
        if unique != number:
            notes.append('{0} taken -> {1}'.format(number, unique))
        try:
            sheet.SheetNumber = unique
            taken.add(unique)
        except Exception as ex:
            notes.append('number rejected: {0} -- {1}'.format(unique, str(ex)))
            taken.add(sheet.SheetNumber)
    else:
        taken.add(sheet.SheetNumber)
    return sheet, notes


# =============================================================================
# STEP 3a -- CREATE SHEETS FROM VIEW CARDS
# =============================================================================

def _create_from_views(cards, tb_id, layout_mode='stack', template_id=None,
                       keep_legends=True, keep_schedules=True):
    """cards: [ {number, name, view_ids:[int]} ]"""
    created, placed, failed = 0, 0, 0
    processed, total = 0, len(cards)
    errors = []

    t = Transaction(doc, 'Sheet Creator -- Create from Views')
    success_messages = []
    try:
        t.Start()
        _activate_and_regen(tb_id)
        taken = _existing_sheet_numbers()

        # Template layout (v2.1): read the template sheet's viewport slots
        # once; every card reuses them. Falls back to the stack on trouble.
        layout = None
        if layout_mode == 'template' and template_id is not None:
            template_sheet = doc.GetElement(make_id(template_id))
            if template_sheet is not None:
                layout = get_sheet_layout(doc, template_sheet)
                success_messages.append(
                    '&nbsp;&nbsp;&nbsp;[OK] Template layout: {0} slot(s), '
                    '{1} legend(s), {2} schedule(s)'.format(
                        len(layout['slots']), len(layout['legends']),
                        len(layout['schedules'])))
            else:
                errors.append('template sheet unavailable -- '
                              'fell back to the simple stack layout')
        slots = layout['slots'] if layout else None

        for card in iter_with_progress(list(cards), 'Creating sheets from views'):
            processed += 1
            try:
                sheet, notes = _new_sheet(
                    tb_id, card.get('number', ''), card.get('name', ''), taken)
                created += 1
                tag = _sheet_tag(sheet)
                errors.extend(['{0}: {1}'.format(tag, note) for note in notes])

                n, errs = place_views_on_sheet(
                    doc, sheet, card.get('view_ids', []), slots)
                placed += n
                errors.extend(['{0}: {1}'.format(tag, m) for m in errs])

                if layout is not None:
                    n2, errs2 = place_template_extras(
                        doc, sheet, layout, keep_legends, keep_schedules)
                    placed += n2
                    errors.extend(['{0}: {1}'.format(tag, m) for m in errs2])

                success_messages.append('&nbsp;&nbsp;&nbsp;[OK] Created: {0}'.format(tag))
            except Exception as ex:
                failed += 1
                errors.append('card "{0} / {1}": {2}'.format(
                    card.get('number', ''), card.get('name', ''), str(ex)))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0}'.format(str(ex)))

        commit(t)
        for message in success_messages:
            output.print_md(message)
        cancel_note = ('Cancelled after {0} of {1}; {2} committed'.format(
            processed, total, created) if processed < total else '')
        return created, placed, failed, errors, cancel_note

    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] Create-from-Views rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        if isinstance(ex, CommitFailed):
            raise
        return 0, 0, len(cards), [str(ex)], ''


# =============================================================================
# STEP 3b -- CREATE SHEETS FROM CSV
# =============================================================================

def _row_key(row, key):
    """Fetch a reserved column (SheetNumber / SheetName) from a parsed row,
    whatever its capitalisation in the file."""
    for h in row.keys():
        if bec_sheet_csv._norm_header(h) == key:
            return (row.get(h) or u'').strip()
    return u''


def _view_name_map():
    """All non-template, non-sheet views by name; duplicates map to None.
    Placement eligibility is checked later by CanAddViewToSheet.
    """
    result = {}
    for v in get_all_views(doc):
        if isinstance(v, ViewSheet):
            continue
        try:
            name = v.Name
        except Exception:
            continue
        if name in result:
            result[name] = None       # duplicate name -> ambiguous
        else:
            result[name] = id_int(v.Id)
    return result


def _create_from_csv(rows, headers, tb_id, as_placeholders=False):
    """rows: [ {header: value} ] -- upsert by SheetNumber (v2.2).

    Existing number -> update name / parameters / add views.
    Unknown number  -> create a new sheet with the picked title block, or a
                       placeholder sheet when as_placeholders is set (v2.4:
                       no title block, Views column skipped + reported).
    """
    created, updated, failed = 0, 0, 0
    processed, total = 0, len(rows)
    params_set, views_placed = 0, 0
    errors = []

    t = Transaction(doc, 'Sheet Creator -- Create/Update from CSV')
    success_messages = []
    try:
        t.Start()
        if tb_id is not None:
            _activate_and_regen(tb_id)
        taken = _existing_sheet_numbers()
        existing = {}
        for s in FilteredElementCollector(doc).OfClass(ViewSheet).ToElements():
            try:
                existing[s.SheetNumber] = s
            except Exception:
                pass
        view_names = _view_name_map()

        for r in iter_with_progress(list(rows), 'Creating sheets from CSV'):
            processed += 1
            number = _row_key(r, 'sheetnumber')
            name   = _row_key(r, 'sheetname')
            try:
                sheet = existing.get(number) if number else None
                is_update = sheet is not None
                if is_update:
                    updated += 1
                    if name and name != sheet.Name:
                        try:
                            sheet.Name = _clean(name)
                        except Exception as nex:
                            errors.append('{0}: rename -- {1}'.format(number, str(nex)))
                else:
                    sheet, notes = _new_sheet(tb_id, number, name, taken,
                                              placeholder=as_placeholders)
                    errors.extend(['{0}: {1}'.format(_sheet_tag(sheet), note) for note in notes])
                    created += 1
                    existing[sheet.SheetNumber] = sheet
                tag = _sheet_tag(sheet)

                n, perrs = bec_sheet_csv.apply_row(doc, sheet, r, headers)
                params_set += n
                errors.extend([u'{0}: {1}'.format(tag, m) for m in perrs])

                wanted = bec_sheet_csv.views_from_row(r)
                if wanted and sheet.IsPlaceholder:
                    errors.append(u'{0}: Views column skipped (placeholder sheets '
                                  u'cannot host views)'.format(tag))
                    wanted = []
                if wanted:
                    vids = []
                    for vn in wanted:
                        vid = view_names.get(vn, 'missing')
                        if vid == 'missing':
                            errors.append(u'{0}: view "{1}" not found'.format(tag, vn))
                        elif vid is None:
                            errors.append(u'{0}: view name "{1}" is ambiguous (several views share it)'.format(tag, vn))
                        else:
                            vids.append(vid)
                    n2, verrs = place_views_on_sheet(doc, sheet, vids)
                    views_placed += n2
                    errors.extend([u'{0}: {1}'.format(tag, m) for m in verrs])

                success_messages.append('&nbsp;&nbsp;&nbsp;[OK] {0}: {1}'.format(
                    'Updated' if is_update else 'Created', tag))
            except Exception as ex:
                failed += 1
                errors.append('row "{0} / {1}": {2}'.format(number, name, str(ex)))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0}'.format(str(ex)))

        commit(t)
        for message in success_messages:
            output.print_md(message)
        cancel_note = ('Cancelled after {0} of {1}; {2} committed'.format(
            processed, total, created + updated) if processed < total else '')
        return created, updated, params_set, views_placed, failed, errors, cancel_note

    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] Create-from-CSV rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        if isinstance(ex, CommitFailed):
            raise
        return 0, 0, 0, 0, len(rows), [str(ex)], ''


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
        name_to_intid = dict((k, id_int(v)) for k, v in tb_types.items())
        placeable     = get_placeable_views(doc)
        template_map  = {}                                       # {label: sheet id int}
        all_sheets    = get_all_sheets(doc)
        for s in all_sheets:
            try:
                if s.GetAllViewports().Count > 0:
                    template_map['{0} - {1}'.format(s.SheetNumber, s.Name)] = \
                        id_int(s.Id)
            except Exception:
                pass
        # Read-only snapshot powering "Export Sheets to CSV..." so the window
        # never has to touch the doc from a handler.
        export_params = bec_sheet_csv.collect_writable_param_data(doc, all_sheets)[0]
        csv_export_data = {
            'param_names': export_params,
            'rows': bec_sheet_csv.collect_sheet_rows(doc, all_sheets, export_params),
        }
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
        window = OA_SheetCreatorWindow(name_to_intid, placeable, template_map,
                                       csv_export_data)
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
        created, placed, failed, errors, cancel_note = _create_from_views(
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
        if cancel_note:
            output.print_md('**{0}**'.format(cancel_note))
        _dump_errors(errors)
        TaskDialog.Show('Sheet Creator -- Done',
                        'Sheets created from views.\n\nSheets: {0}\nViewports: {1}\nFailed: {2}'.format(
                            created, placed, failed) + ('\n\n' + cancel_note if cancel_note else ''))

    elif action == 'create_from_csv':
        rows    = list(window.result_csv_rows)
        headers = list(window.result_csv_headers)
        tb_id   = window.result_csv_tb_id
        output.print_md('**[3] Processing {0} CSV row(s)...**'.format(len(rows)))
        created, updated, params_set, views_placed, failed, errors, cancel_note = \
            _create_from_csv(rows, headers, tb_id,
                             as_placeholders=window.result_csv_placeholders)
        output.print_md('---')
        output.print_md(
            '## Summary\n| Result | Count |\n|---|---|\n'
            '| [OK] Sheets created | {0} |\n| [OK] Sheets updated | {1} |\n'
            '| [OK] Parameters set | {2} |\n| [OK] Viewports placed | {3} |\n'
            '| [ERROR] Failed | {4} |'.format(
                created, updated, params_set, views_placed, failed))
        if cancel_note:
            output.print_md('**{0}**'.format(cancel_note))
        _dump_errors(errors)
        TaskDialog.Show('Sheet Creator -- Done',
                        'CSV processed.\n\nCreated: {0}\nUpdated: {1}\n'
                        'Parameters set: {2}\nViewports placed: {3}\nFailed: {4}'.format(
                            created, updated, params_set, views_placed, failed)
                        + ('\n\n' + cancel_note if cancel_note else ''))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
