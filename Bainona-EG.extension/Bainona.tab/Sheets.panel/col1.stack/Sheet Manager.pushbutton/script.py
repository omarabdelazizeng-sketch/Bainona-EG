# -*- coding: utf-8 -*-
# Sheet Manager -- manage existing sheets (title blocks + revisions).
# Author: Omar Abdelaziz

__title__  = 'Sheet Manager'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 4.2
Date    = 16.07.2026
_____________________________________________________________________
Description:

Manage EXISTING sheets in one editable grid:

  * Sheet Number / Sheet Name -- edit directly in the grid (v4.0). Changed
    cells are tinted gold and committed on Apply.
  * Parameter columns -- Columns... adds any writable sheet parameter as an
    editable column (Drawn By, Checked By, dates, project params...).
  * Build Number / Build Name (v4.2) -- stage numbers/names on the ticked
    sheets from a token pattern: {#} counter (start/step/pad), {Number},
    {Name}, {any parameter name}. Live preview; duplicate numbers blocked.
  * CSV round-trip -- Export CSV writes the grid as displayed; Import CSV
    STAGES values back into the grid (matched by Sheet Number) for review.
    Nothing touches the model until Apply.
  * Target Title Block -- pick a different title block per row; highlight a
    range of rows (Shift / Ctrl-click) to change them all at once. Sheets with
    no title block get the chosen one placed at the origin.
  * Revisions -- tick sheets, pick a project revision, and Add / Remove it to
    the ticked rows. The "Assigned Revisions" column shows each sheet's current
    additional revisions.
  * Duplicate... (v4.1) -- tick sheets and duplicate them N times with options:
    duplicate views (with detailing), keep legends / schedules (re-placed at
    the same positions), copy revisions, copy title block parameter values.
    Copies get the source number with a * suffix.

Click Apply Changes to commit everything.

To CREATE new sheets (from views or a CSV) use the separate Sheet Creator button.

_____________________________________________________________________
Notes:

- All writes run after the window closes: cell edits (numbers / names /
  parameters), title blocks, and revisions each in their own transaction,
  with per-sheet error capture.
- Renumbering runs in two passes (temp numbers first) so swaps like
  A-101 <-> A-102 cannot collide; duplicate / blank staged numbers are
  blocked in the window before it even closes.
- Import CSV never creates sheets -- unknown numbers are reported and
  skipped (that is Sheet Creator's job).
- Placeholder sheets are excluded.

_____________________________________________________________________
TODO:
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
import bec_sheet_csv
from bec_sheet_engine import duplicate_sheet
from sm_window import (
    OA_SheetManagerWindow,
    NONE_LABEL,
    MULTI_LABEL,
)

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document

output.print_md('**[STEP 1] Imports -- OK**')


# =============================================================================
# STEP 2 -- COLLECT
# =============================================================================

def _sheet_tag(sheet):
    try:
        return '{0} - {1}'.format(sheet.SheetNumber, sheet.Name)
    except Exception:
        return 'id {0}'.format(sheet.Id.IntegerValue)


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


def _build_sheet_infos():
    """Returns (sheet_infos, name_to_intid).
    sheet_infos: [ (id_int, number, name, current_tb, available_tbs) ]."""
    tb_types      = get_title_block_types(doc)                  # {label: ElementId}
    name_to_intid = dict((k, v.IntegerValue) for k, v in tb_types.items())
    id_to_name    = dict((v.IntegerValue, k) for k, v in tb_types.items())

    real_labels = sorted(name_to_intid.keys())
    available   = [NONE_LABEL, MULTI_LABEL] + real_labels

    tb_by_sheet = get_title_blocks_by_sheet(doc)

    infos = []
    for s in get_all_sheets(doc):
        instances = tb_by_sheet.get(s.Id.IntegerValue, [])
        current   = _current_tb_label(instances, id_to_name)
        infos.append((s.Id.IntegerValue, s.SheetNumber, s.Name, current, available))
    return infos, name_to_intid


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
# STEP 3a0 -- APPLY CELL EDITS  (numbers / names / parameters, v4.0)
# =============================================================================

# Characters Revit forbids in sheet number / name (same set Sheet Creator uses).
_FORBIDDEN = u'\\:{}[]|;<>?`~'


def _clean(text):
    if not text:
        return text
    return ''.join(c for c in text if c not in _FORBIDDEN)


def _write_sheet_param(sheet, name, value):
    """Typed parameter write; empty string BLANKS a text parameter (that is
    what clearing a grid cell means in the Manager). Raises on trouble."""
    from Autodesk.Revit.DB import StorageType
    param = sheet.LookupParameter(name)
    if param is None:
        raise Exception('no parameter "{0}"'.format(name))
    if param.IsReadOnly:
        raise Exception('parameter "{0}" is read-only'.format(name))
    st = param.StorageType
    value = (value or u'').strip()
    if st == StorageType.String:
        param.Set(value)
    elif st == StorageType.Integer:
        low = value.lower()
        if low in ('yes', 'true', 'y'):
            param.Set(1)
        elif low in ('no', 'false', 'n'):
            param.Set(0)
        elif value:
            param.Set(int(value))
        else:
            raise Exception('parameter "{0}": cannot blank a number'.format(name))
    elif st == StorageType.Double:
        if not value:
            raise Exception('parameter "{0}": cannot blank a number'.format(name))
        if not param.SetValueString(value):
            param.Set(float(value))
    else:
        raise Exception('parameter "{0}": unsupported type'.format(name))


def _apply_cell_changes(changes):
    """changes: { sheet_id_int: {'number': str, 'name': str,
                                 'params': {name: value}} }

    Renumbering is two-pass (temp numbers first) so swaps cannot collide.
    Returns (renumbered, renamed, params_set, failed, errors).
    """
    renumbered = renamed = params_set = failed = 0
    errors = []

    t = Transaction(doc, 'Sheet Manager -- Edit Numbers / Names / Parameters')
    try:
        t.Start()

        sheets = {}
        for sheet_id in changes:
            sheets[sheet_id] = doc.GetElement(ElementId(sheet_id))

        # Pass 1 -- park every changed number on a temp value.
        renumber = [(sid, c['number']) for sid, c in changes.items() if 'number' in c]
        for i, (sid, _final) in enumerate(renumber):
            sheet = sheets.get(sid)
            if sheet is None:
                continue
            try:
                sheet.SheetNumber = u'~BEC{0}~'.format(i)
            except Exception as ex:
                errors.append('sheet id {0}: temp renumber -- {1}'.format(sid, str(ex)))

        # Pass 2 -- final numbers, then names and parameters.
        for sheet_id, cells in iter_with_progress(
                list(changes.items()), 'Applying cell edits'):
            sheet = sheets.get(sheet_id)
            if sheet is None:
                failed += 1
                errors.append('sheet id {0}: not found'.format(sheet_id))
                continue
            tag = _sheet_tag(sheet)
            row_failed = False
            if 'number' in cells:
                try:
                    sheet.SheetNumber = _clean(cells['number'])
                    renumbered += 1
                except Exception as ex:
                    row_failed = True
                    errors.append('{0}: renumber -- {1}'.format(tag, str(ex)))
            if 'name' in cells:
                try:
                    sheet.Name = _clean(cells['name'])
                    renamed += 1
                except Exception as ex:
                    row_failed = True
                    errors.append('{0}: rename -- {1}'.format(tag, str(ex)))
            for pname, value in cells.get('params', {}).items():
                try:
                    _write_sheet_param(sheet, pname, value)
                    params_set += 1
                except Exception as ex:
                    row_failed = True
                    errors.append('{0}: {1}'.format(tag, str(ex)))
            if row_failed:
                failed += 1
            else:
                output.print_md('&nbsp;&nbsp;&nbsp;[OK] Edited: {0}'.format(tag))

        t.Commit()
        return renumbered, renamed, params_set, failed, errors

    except Exception as ex:
        if t.HasStarted():
            try: t.RollBack()
            except Exception: pass
        output.print_md('**[ERROR] Cell edits rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return 0, 0, 0, len(changes), [str(ex)]


# =============================================================================
# STEP 3a -- APPLY TITLE BLOCKS  (single tx, per-sheet error capture)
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
        return swapped, placed, fail, errors

    except Exception as ex:
        if t.HasStarted():
            try: t.RollBack()
            except Exception: pass
        output.print_md('**[ERROR] Apply title blocks rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return 0, 0, len(changes), [str(ex)]


# =============================================================================
# STEP 3a2 -- DUPLICATE SHEETS  (v4.1, single tx, per-sheet error capture)
# =============================================================================

def _do_duplicate(sheet_ids, opts):
    """sheet_ids: [int]; opts from the Duplicate... dialog (incl. 'copies').
    Returns (created, failed, errors)."""
    created, failed = 0, 0
    errors = []
    copies = opts.get('copies', 1)

    t = Transaction(doc, 'Sheet Manager -- Duplicate Sheets')
    try:
        t.Start()
        taken = set()
        for s in get_all_sheets(doc):
            try:
                taken.add(s.SheetNumber)
            except Exception:
                pass

        for sheet_id in iter_with_progress(list(sheet_ids), 'Duplicating sheets'):
            sheet = doc.GetElement(ElementId(sheet_id))
            if sheet is None:
                failed += 1
                errors.append('sheet id {0}: not found'.format(sheet_id))
                continue
            tag = _sheet_tag(sheet)
            for _i in range(copies):
                try:
                    new_sheet, errs = duplicate_sheet(doc, sheet, opts, taken)
                    created += 1
                    errors.extend([u'{0}: {1}'.format(tag, m) for m in errs])
                    output.print_md('&nbsp;&nbsp;&nbsp;[OK] Duplicated {0} -> {1}'.format(
                        tag, _sheet_tag(new_sheet)))
                except Exception as ex:
                    failed += 1
                    errors.append('{0}: {1}'.format(tag, str(ex)))
                    output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0} -- {1}'.format(tag, str(ex)))

        t.Commit()
        return created, failed, errors

    except Exception as ex:
        if t.HasStarted():
            try: t.RollBack()
            except Exception: pass
        output.print_md('**[ERROR] Duplicate sheets rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return 0, len(sheet_ids), [str(ex)]


# =============================================================================
# STEP 3b -- ASSIGN REVISIONS
# =============================================================================

def _assign_revisions(changes):
    """changes: { sheet_id_int: [revision_id_int, ...] } -- full desired set of
    additional revisions for each changed sheet."""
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
        output.print_md('**[ERROR] Assign revisions rolled back:**')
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
    output.print_md('**[1] Collecting sheets, title blocks and revisions...**')
    try:
        sheet_infos, name_to_intid = _build_sheet_infos()
        revisions, sheet_rev_map   = _collect_revisions()
        pnames, pvalues = bec_sheet_csv.collect_writable_param_data(
            doc, get_all_sheets(doc))
        param_data = {'names': pnames, 'values': pvalues}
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

    if not sheet_infos:
        output.print_md('**[SKIP] No sheets found.**')
        TaskDialog.Show('Sheet Manager', 'No sheets found in this document.')
        return

    output.print_md(
        '&nbsp;&nbsp;&nbsp;[OK] {0} sheet(s), {1} title block type(s), {2} revision(s)'.format(
            len(sheet_infos), len(name_to_intid), len(revisions)))

    # [2] Show UI
    output.print_md('**[2] Launching UI...**')
    try:
        window = OA_SheetManagerWindow(sheet_infos, name_to_intid, revisions,
                                       sheet_rev_map, param_data)
        window.ShowDialog()
    except Exception as ex:
        output.print_md('**[ERROR] [2] UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Sheet Manager', 'UI failed:\n' + str(ex))
        return

    if window.result_action == 'duplicate':
        dup_ids  = list(window.result_dup_ids)
        dup_opts = dict(window.result_dup_opts)
        output.print_md('**[3] Duplicating {0} sheet(s) x {1} cop(ies)...**'.format(
            len(dup_ids), dup_opts.get('copies', 1)))
        created, dup_fail, dup_errs = _do_duplicate(dup_ids, dup_opts)
        output.print_md('---')
        output.print_md(
            '## Summary\n| Result | Count |\n|---|---|\n'
            '| [OK] Sheets created | {0} |\n| [ERROR] Failed | {1} |'.format(
                created, dup_fail))
        _dump_errors(dup_errs)
        TaskDialog.Show(
            'Sheet Manager -- Done',
            'Duplication done.\n\nSheets created: {0}\nFailed: {1}\n\n'
            'Copies carry a * suffix -- renumber them in the grid.'.format(
                created, dup_fail))
        return

    if window.result_action != 'apply':
        output.print_md('**[SKIP] User cancelled.**')
        return

    # [3] Apply cell edits + title blocks + revisions
    cell_changes = dict(window.result_cell_changes)
    tb_changes   = dict(window.result_tb_changes)
    rev_changes  = dict(window.result_rev_changes)

    renumbered = renamed = params_set = cell_fail = 0
    swapped = placed = tb_fail = 0
    rev_updated = rev_fail = 0
    errors = []

    if cell_changes:
        output.print_md('**[3] Applying cell edits on {0} sheet(s)...**'.format(len(cell_changes)))
        renumbered, renamed, params_set, cell_fail, cell_errs = \
            _apply_cell_changes(cell_changes)
        errors += cell_errs

    if tb_changes:
        output.print_md('**[3] Applying title blocks to {0} sheet(s)...**'.format(len(tb_changes)))
        swapped, placed, tb_fail, tb_errs = _do_apply(tb_changes)
        errors += tb_errs

    if rev_changes:
        output.print_md('**[3] Assigning revisions on {0} sheet(s)...**'.format(len(rev_changes)))
        rev_updated, rev_fail, rev_errs = _assign_revisions(rev_changes)
        errors += rev_errs

    # [4] Summary
    total_fail = cell_fail + tb_fail + rev_fail
    output.print_md('---')
    output.print_md(
        '## Summary\n| Result | Count |\n|---|---|\n'
        '| [OK] Sheets renumbered   | {0} |\n'
        '| [OK] Sheets renamed      | {1} |\n'
        '| [OK] Parameters set      | {2} |\n'
        '| [OK] Title block swapped | {3} |\n'
        '| [OK] Title block placed  | {4} |\n'
        '| [OK] Revisions updated   | {5} |\n'
        '| [ERROR] Failed           | {6} |'.format(
            renumbered, renamed, params_set,
            swapped, placed, rev_updated, total_fail))
    _dump_errors(errors)

    TaskDialog.Show(
        'Sheet Manager -- Done',
        'Done.\n\n'
        'Renumbered / renamed: {0} / {1}\n'
        'Parameters set      : {2}\n'
        'Title block swapped : {3}\n'
        'Title block placed  : {4}\n'
        'Revisions updated   : {5}\n'
        'Failed              : {6}'.format(
            renumbered, renamed, params_set,
            swapped, placed, rev_updated, total_fail))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
