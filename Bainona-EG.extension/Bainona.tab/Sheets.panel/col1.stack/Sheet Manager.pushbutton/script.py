# -*- coding: utf-8 -*-
# Sheet Manager -- manage existing sheets (title blocks + revisions).
# Author: Omar Abdelaziz

__title__  = 'Sheet Manager'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 3.0
Date    = 12.06.2026
_____________________________________________________________________
Description:

Manage EXISTING sheets in one editable grid:

  * Target Title Block -- pick a different title block per row; highlight a
    range of rows (Shift / Ctrl-click) to change them all at once. Sheets with
    no title block get the chosen one placed at the origin.
  * Revisions -- tick sheets, pick a project revision, and Add / Remove it to
    the ticked rows. The "Assigned Revisions" column shows each sheet's current
    additional revisions.

Click Apply Changes to commit both title-block and revision changes.

To CREATE new sheets (from views or a CSV) use the separate Sheet Creator button.

_____________________________________________________________________
Notes:

- All writes run after the window closes: title blocks and revisions each in
  their own transaction, with per-sheet error capture.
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
        window = OA_SheetManagerWindow(sheet_infos, name_to_intid, revisions, sheet_rev_map)
        window.ShowDialog()
    except Exception as ex:
        output.print_md('**[ERROR] [2] UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Sheet Manager', 'UI failed:\n' + str(ex))
        return

    if window.result_action != 'apply':
        output.print_md('**[SKIP] User cancelled.**')
        return

    # [3] Apply title blocks + revisions
    tb_changes  = dict(window.result_tb_changes)
    rev_changes = dict(window.result_rev_changes)

    swapped = placed = tb_fail = 0
    rev_updated = rev_fail = 0
    errors = []

    if tb_changes:
        output.print_md('**[3] Applying title blocks to {0} sheet(s)...**'.format(len(tb_changes)))
        swapped, placed, tb_fail, tb_errs = _do_apply(tb_changes)
        errors += tb_errs

    if rev_changes:
        output.print_md('**[3] Assigning revisions on {0} sheet(s)...**'.format(len(rev_changes)))
        rev_updated, rev_fail, rev_errs = _assign_revisions(rev_changes)
        errors += rev_errs

    # [4] Summary
    output.print_md('---')
    output.print_md(
        '## Summary\n| Result | Count |\n|---|---|\n'
        '| [OK] Title block swapped | {0} |\n'
        '| [OK] Title block placed  | {1} |\n'
        '| [OK] Revisions updated   | {2} |\n'
        '| [ERROR] Failed           | {3} |'.format(
            swapped, placed, rev_updated, tb_fail + rev_fail))
    _dump_errors(errors)

    TaskDialog.Show(
        'Sheet Manager -- Done',
        'Done.\n\n'
        'Title block swapped : {0}\n'
        'Title block placed  : {1}\n'
        'Revisions updated   : {2}\n'
        'Failed              : {3}'.format(
            swapped, placed, rev_updated, tb_fail + rev_fail))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
