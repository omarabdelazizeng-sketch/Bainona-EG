# -*- coding: utf-8 -*-
# Sheet Manager -- manage existing sheets (title blocks + revisions).
# Author: Omar Abdelaziz

__title__  = 'Sheet Manager'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.2.0.0
Date    = 14.10.2026
_____________________________________________________________________
Description:

Manage EXISTING sheets in one editable grid (Sheets tab), plus a
Placeholders tab:

  * Placeholders -- list / create / edit / delete placeholder sheets (staged,
    committed on Apply) and Convert Ticked... into real sheets: pick a title
    block and optionally populate content from a template sheet. Conversion
    creates the real sheet, carries over number / name / parameter values and
    deletes the placeholder (Revit has no direct conversion API).

Sheets tab:

  * Sheet Number / Sheet Name -- edit directly in the grid. Changed
    cells are tinted and committed on Apply.
  * Parameter columns -- Columns... adds any writable sheet parameter as an
    editable column (Drawn By, Checked By, dates, project params...). The
    chosen column set is remembered between sessions.
  * Build Number / Build Name -- stage numbers/names on the ticked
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
  * Duplicate... -- tick sheets and duplicate them N times with options:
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
- The Sheets tab excludes placeholder sheets; they live on their own
  Placeholders tab. Apply order: placeholder deletes -> cell edits ->
  placeholder creates -> title blocks -> revisions.

_____________________________________________________________________
TODO:
[FEATURE] - Edit title block instance params (Drawn By / Date / Status)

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

- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe).
- [14.11.2026] pending test -- Roll back failed renumbering, preserve placeholders after
  failed conversion, and reserve placeholder numbers when
  duplicating.
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- FIX. Validate cleaned sheet numbers and
                               placeholders, report repeated CSV rows and
                               cloud revisions, reject unparsed unit
                               values, and report copy failures. CSV
                               supports semicolons and ANSI text.
- [16.07.2026] pending test -- FEATURE (was v4.4). Parameter columns are remembered between
                               sessions.
- [16.07.2026] pending test -- FEATURE (was v4.3). Placeholders tab: create / edit / delete, and
                               Convert Ticked... into real sheets.
- [16.07.2026] pending test -- FEATURE (was v4.2). Build Number / Build Name token patterns.
- [16.07.2026] pending test -- FEATURE (was v4.1). Duplicate sheets with views, legends, schedules
                               and revisions.
- [16.07.2026] pending test -- FEATURE (was v4.0). Editable Sheet Number / Sheet Name, parameter
                               columns, and CSV round-trip.
- [09.06.2026] 1.2.0.0 -- FEATURE (was v2.1 and v3.0). Revisions tab. On 12.06.2026 sheet creation
                          moved out to the new Sheet Creator button (old v3.0), so this button
                          manages EXISTING sheets only; nothing else changed.
- [09.06.2026] 1.1.0.0 -- FEATURE (was v2.0). Renamed from Title Block Manager; added From Views and
                          From CSV sheet creation.
- [05.06.2026] 1.0.0.0 -- Initial release (was v1.0). Title Block Manager.

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

from bainona.transactions import commit, safe_rollback, CommitFailed
import traceback
from datetime import datetime

from System.Collections.Generic import List

from Autodesk.Revit.DB import (
    ElementId,
    Revision,
    Transaction,
    XYZ,
)
from Autodesk.Revit.UI import TaskDialog

from bainona.ids import id_int, make_id
from pyrevit import script as pyscript

from oa_utils import (
    get_title_block_types,
    get_all_sheets,
    get_title_blocks_by_sheet,
    iter_with_progress,
)
from bainona.legend import activate_symbol
import bec_sheet_csv
from bec_sheet_engine import (
    duplicate_sheet,
    get_placeholder_sheets,
    create_placeholder,
    convert_placeholder,
)
from sm_window import (
    OA_SheetManagerWindow,
    NONE_LABEL,
    MULTI_LABEL,
)

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document



# =============================================================================
# STEP 2 -- COLLECT
# =============================================================================

def _sheet_tag(sheet):
    try:
        return '{0} - {1}'.format(sheet.SheetNumber, sheet.Name)
    except Exception:
        return 'id {0}'.format(id_int(sheet.Id))


def _current_tb_label(instances, id_to_name):
    if not instances:
        return NONE_LABEL
    type_ids = set()
    for inst in instances:
        try:
            type_ids.add(id_int(inst.GetTypeId()))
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
    name_to_intid = dict((k, id_int(v)) for k, v in tb_types.items())
    id_to_name    = dict((id_int(v), k) for k, v in tb_types.items())

    real_labels = sorted(name_to_intid.keys())
    available   = [NONE_LABEL, MULTI_LABEL] + real_labels

    tb_by_sheet = get_title_blocks_by_sheet(doc)

    infos = []
    for s in get_all_sheets(doc):
        instances = tb_by_sheet.get(id_int(s.Id), [])
        current   = _current_tb_label(instances, id_to_name)
        infos.append((id_int(s.Id), s.SheetNumber, s.Name, current, available))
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
            revisions.append({'id': id_int(rid), 'label': _revision_label(rev)})
    except Exception:
        output.print_md('&nbsp;&nbsp;&nbsp;[WARN] Could not read revisions:')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))

    sheet_rev_map = {}
    for s in get_all_sheets(doc):
        try:
            sheet_rev_map[id_int(s.Id)] = [
                id_int(eid) for eid in s.GetAdditionalRevisionIds()]
        except Exception:
            sheet_rev_map[id_int(s.Id)] = []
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
            raise Exception("could not parse '{0}' for {1}".format(value, name))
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
    success_messages = []
    try:
        t.Start()

        sheets = {}
        for sheet_id in changes:
            sheets[sheet_id] = doc.GetElement(make_id(sheet_id))

        tags = dict((sid, _sheet_tag(sheet)) for sid, sheet in sheets.items()
                    if sheet is not None)
        taken = _all_sheet_numbers()
        taken.update(_clean(c['number']) for c in changes.values() if 'number' in c)
        stamp = datetime.now().strftime('%H%M%S')

        # Pass 1 -- park every changed number on a legal, unused temp value.
        renumber = [(sid, c['number']) for sid, c in changes.items() if 'number' in c]
        for i, (sid, _final) in enumerate(renumber):
            sheet = sheets.get(sid)
            if sheet is None:
                errors.append('sheet id {0}: not found for renumber'.format(sid))
                continue
            temp = u'BECTMP-{0}-{1}'.format(stamp, i)
            while temp in taken:
                temp += '-'
            taken.add(temp)
            try:
                sheet.SheetNumber = temp
            except Exception as ex:
                errors.append('{0}: temp renumber -- {1}'.format(tags[sid], str(ex)))
        if errors:
            raise Exception('Temporary sheet renumbering failed.')

        # Pass 2 cannot be cancelled while any sheet holds a temporary number.
        renumber_failed = False
        for sheet_id, cells in iter_with_progress(
                list(changes.items()), 'Applying cell edits', cancellable=False):
            sheet = sheets.get(sheet_id)
            if sheet is None:
                failed += 1
                errors.append('sheet id {0}: not found'.format(sheet_id))
                if 'number' in cells:
                    renumber_failed = True
                continue
            tag = tags[sheet_id]
            row_failed = False
            if 'number' in cells:
                try:
                    sheet.SheetNumber = _clean(cells['number'])
                    renumbered += 1
                except Exception as ex:
                    row_failed = True
                    renumber_failed = True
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
                success_messages.append('&nbsp;&nbsp;&nbsp;[OK] Edited: {0}'.format(tag))

        if renumber_failed:
            raise Exception('Final sheet renumbering failed.')
        commit(t)
        for message in success_messages:
            output.print_md(message)
        return renumbered, renamed, params_set, failed, errors

    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] Cell edits rolled back. No sheet numbers were changed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        if isinstance(ex, CommitFailed):
            raise
        return 0, 0, 0, len(changes), errors + [str(ex)]


# =============================================================================
# STEP 3a -- APPLY TITLE BLOCKS  (single tx, per-sheet error capture)
# =============================================================================

def _do_apply(changes):
    """changes: { sheet_id_int: target_symbol_id_int }"""
    ok, fail, swapped, placed = 0, 0, 0, 0
    errors = []

    t = Transaction(doc, 'Sheet Manager -- Apply Title Blocks')
    success_messages = []
    try:
        t.Start()

        sym_cache = {}
        for sym_id in set(changes.values()):
            sym = doc.GetElement(make_id(sym_id))
            sym_cache[sym_id] = sym
            if sym is not None:
                activate_symbol(sym)
        doc.Regenerate()

        tb_by_sheet = get_title_blocks_by_sheet(doc)

        for sheet_id, sym_id in iter_with_progress(
                list(changes.items()), 'Applying title blocks'):
            sheet = doc.GetElement(make_id(sheet_id))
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
                        inst.ChangeTypeId(make_id(sym_id))
                    swapped += 1
                    ok += 1
                    success_messages.append('&nbsp;&nbsp;&nbsp;[OK] Swapped: {0}'.format(tag))
                else:
                    doc.Create.NewFamilyInstance(XYZ(0, 0, 0), sym, sheet)
                    placed += 1
                    ok += 1
                    success_messages.append('&nbsp;&nbsp;&nbsp;[OK] Placed: {0}'.format(tag))
            except Exception as ex:
                fail += 1
                errors.append('{0}: {1}'.format(tag, str(ex)))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0} -- {1}'.format(tag, str(ex)))

        commit(t)
        for message in success_messages:
            output.print_md(message)
        return swapped, placed, fail, errors

    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] Apply title blocks rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        if isinstance(ex, CommitFailed):
            raise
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
    success_messages = []
    try:
        t.Start()
        taken = _all_sheet_numbers()

        for sheet_id in iter_with_progress(list(sheet_ids), 'Duplicating sheets'):
            sheet = doc.GetElement(make_id(sheet_id))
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
                    success_messages.append('&nbsp;&nbsp;&nbsp;[OK] Duplicated {0} -> {1}'.format(
                        tag, _sheet_tag(new_sheet)))
                except Exception as ex:
                    failed += 1
                    errors.append('{0}: {1}'.format(tag, str(ex)))
                    output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0} -- {1}'.format(tag, str(ex)))

        commit(t)
        for message in success_messages:
            output.print_md(message)
        return created, failed, errors

    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] Duplicate sheets rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        if isinstance(ex, CommitFailed):
            raise
        return 0, len(sheet_ids), [str(ex)]


# =============================================================================
# STEP 3a3 -- PLACEHOLDERS  (v4.3: staged deletes / creates + convert)
# =============================================================================

def _all_sheet_numbers():
    nums = set()
    from Autodesk.Revit.DB import FilteredElementCollector, ViewSheet
    for s in FilteredElementCollector(doc).OfClass(ViewSheet).ToElements():
        try:
            nums.add(s.SheetNumber)
        except Exception:
            pass
    return nums


def _do_ph_deletes(ph_ids):
    """Delete staged placeholder rows. Returns (deleted, failed, errors)."""
    deleted, failed = 0, 0
    errors = []
    t = Transaction(doc, 'Sheet Manager -- Delete Placeholders')
    try:
        t.Start()
        for pid in ph_ids:
            try:
                el = doc.GetElement(make_id(pid))
                if el is None:
                    failed += 1
                    errors.append('placeholder id {0}: not found'.format(pid))
                    continue
                doc.Delete(el.Id)
                deleted += 1
            except Exception as ex:
                failed += 1
                errors.append('placeholder id {0}: {1}'.format(pid, str(ex)))
        commit(t)
        return deleted, failed, errors
    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] Placeholder deletes rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        if isinstance(ex, CommitFailed):
            raise
        return 0, len(ph_ids), [str(ex)]


def _do_ph_creates(rows):
    """rows: [{'number','name'}]. Returns (created, failed, errors)."""
    created, failed = 0, 0
    errors = []
    t = Transaction(doc, 'Sheet Manager -- Create Placeholders')
    success_messages = []
    try:
        t.Start()
        taken = _all_sheet_numbers()
        for r in rows:
            try:
                ph, errs = create_placeholder(
                    doc, _clean(r.get('number', '')), _clean(r.get('name', '')), taken)
                created += 1
                errors.extend(errs)
                success_messages.append('&nbsp;&nbsp;&nbsp;[OK] Placeholder created: {0}'.format(
                    _sheet_tag(ph)))
            except Exception as ex:
                failed += 1
                errors.append('placeholder "{0} / {1}": {2}'.format(
                    r.get('number', ''), r.get('name', ''), str(ex)))
        commit(t)
        for message in success_messages:
            output.print_md(message)
        return created, failed, errors
    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] Placeholder creates rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        if isinstance(ex, CommitFailed):
            raise
        return 0, len(rows), [str(ex)]


def _do_convert(ph_ids, opts):
    """Convert placeholders to real sheets. Returns (converted, failed, errors)."""
    converted, failed = 0, 0
    errors = []
    tb_id       = opts.get('titleblock_id')
    template_id = opts.get('template_id')

    t = Transaction(doc, 'Sheet Manager -- Convert Placeholders')
    success_messages = []
    try:
        t.Start()
        if tb_id:
            sym = doc.GetElement(make_id(tb_id))
            if sym is not None:
                activate_symbol(sym)
            doc.Regenerate()
        taken = _all_sheet_numbers()
        for pid in iter_with_progress(list(ph_ids), 'Converting placeholders'):
            ph = doc.GetElement(make_id(pid))
            if ph is None:
                failed += 1
                errors.append('placeholder id {0}: not found'.format(pid))
                continue
            tag = _sheet_tag(ph)
            try:
                # The engine owns one SubTransaction per conversion, restoring
                # the placeholder and taken numbers if creation fails.
                sheet, errs = convert_placeholder(
                    doc, ph, tb_id, template_id, opts, taken)
                converted += 1
                errors.extend([u'{0}: {1}'.format(tag, m) for m in errs])
                success_messages.append('&nbsp;&nbsp;&nbsp;[OK] Converted: {0}'.format(
                    _sheet_tag(sheet)))
            except Exception as ex:
                failed += 1
                errors.append('{0}: {1}'.format(tag, str(ex)))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0} -- {1}'.format(tag, str(ex)))
        commit(t)
        for message in success_messages:
            output.print_md(message)
        return converted, failed, errors
    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] Convert placeholders rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        if isinstance(ex, CommitFailed):
            raise
        return 0, len(ph_ids), [str(ex)]


# =============================================================================
# STEP 3b -- ASSIGN REVISIONS
# =============================================================================

def _assign_revisions(changes):
    """changes: { sheet_id_int: [revision_id_int, ...] } -- full desired set of
    additional revisions for each changed sheet."""
    updated, failed = 0, 0
    errors = []

    t = Transaction(doc, 'Sheet Manager -- Assign Revisions')
    success_messages = []
    try:
        t.Start()
        for sheet_id, rev_ids in iter_with_progress(
                list(changes.items()), 'Assigning revisions'):
            sheet = doc.GetElement(make_id(sheet_id))
            if sheet is None:
                failed += 1
                errors.append('sheet id {0}: not found'.format(sheet_id))
                continue
            tag = _sheet_tag(sheet)
            try:
                id_list = List[ElementId]()
                for r in rev_ids:
                    id_list.Add(make_id(r))
                removed = set(id_int(r) for r in sheet.GetAdditionalRevisionIds()) - set(rev_ids)
                sheet.SetAdditionalRevisionIds(id_list)
                updated += 1
                remaining = removed.intersection(
                    id_int(r) for r in sheet.GetAllRevisionIds())
                if remaining:
                    output.print_md('&nbsp;&nbsp;&nbsp;[WARN] {0} -- removed revision(s) '
                                    '{1} remain through revision clouds'.format(
                                        tag, ', '.join(str(r) for r in sorted(remaining))))
                else:
                    success_messages.append('&nbsp;&nbsp;&nbsp;[OK] {0} -- {1} revision(s)'.format(
                        tag, len(rev_ids)))
            except Exception as ex:
                failed += 1
                errors.append('{0}: {1}'.format(tag, str(ex)))
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0} -- {1}'.format(tag, str(ex)))

        commit(t)
        for message in success_messages:
            output.print_md(message)
        return updated, failed, errors

    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[ERROR] Assign revisions rolled back:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        if isinstance(ex, CommitFailed):
            raise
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
        ph_infos = [(id_int(p.Id), p.SheetNumber, p.Name)
                    for p in get_placeholder_sheets(doc)]
        template_map = {}
        for s in get_all_sheets(doc):
            try:
                if s.GetAllViewports().Count > 0:
                    template_map['{0} - {1}'.format(s.SheetNumber, s.Name)] = \
                        id_int(s.Id)
            except Exception:
                pass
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
                                       sheet_rev_map, param_data,
                                       ph_infos, template_map)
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

    if window.result_action == 'convert_placeholders':
        conv_ids  = list(window.result_conv_ids)
        conv_opts = dict(window.result_conv_opts)
        output.print_md('**[3] Converting {0} placeholder(s)...**'.format(len(conv_ids)))
        converted, conv_fail, conv_errs = _do_convert(conv_ids, conv_opts)
        output.print_md('---')
        output.print_md(
            '## Summary\n| Result | Count |\n|---|---|\n'
            '| [OK] Converted to sheets | {0} |\n| [ERROR] Failed | {1} |'.format(
                converted, conv_fail))
        _dump_errors(conv_errs)
        TaskDialog.Show(
            'Sheet Manager -- Done',
            'Conversion done.\n\nConverted: {0}\nFailed: {1}'.format(
                converted, conv_fail))
        return

    if window.result_action != 'apply':
        output.print_md('**[SKIP] User cancelled.**')
        return

    # [3] Apply: placeholder deletes -> cell edits -> placeholder creates ->
    #     title blocks -> revisions. Deletes go first so freed numbers are
    #     available to renumbers; creates go after edits so staged numbers
    #     have already moved off any value a new placeholder claims.
    cell_changes = dict(window.result_cell_changes)
    tb_changes   = dict(window.result_tb_changes)
    rev_changes  = dict(window.result_rev_changes)
    ph_new       = list(window.result_ph_new)
    ph_delete    = list(window.result_ph_delete)

    renumbered = renamed = params_set = cell_fail = 0
    swapped = placed = tb_fail = 0
    rev_updated = rev_fail = 0
    ph_created = ph_deleted = ph_fail = 0
    errors = []

    if ph_delete:
        output.print_md('**[3] Deleting {0} placeholder(s)...**'.format(len(ph_delete)))
        ph_deleted, f, errs = _do_ph_deletes(ph_delete)
        ph_fail += f
        errors += errs

    if cell_changes:
        output.print_md('**[3] Applying cell edits on {0} sheet(s)...**'.format(len(cell_changes)))
        renumbered, renamed, params_set, cell_fail, cell_errs = \
            _apply_cell_changes(cell_changes)
        errors += cell_errs

    if ph_new:
        output.print_md('**[3] Creating {0} placeholder(s)...**'.format(len(ph_new)))
        ph_created, f, errs = _do_ph_creates(ph_new)
        ph_fail += f
        errors += errs

    if tb_changes:
        output.print_md('**[3] Applying title blocks to {0} sheet(s)...**'.format(len(tb_changes)))
        swapped, placed, tb_fail, tb_errs = _do_apply(tb_changes)
        errors += tb_errs

    if rev_changes:
        output.print_md('**[3] Assigning revisions on {0} sheet(s)...**'.format(len(rev_changes)))
        rev_updated, rev_fail, rev_errs = _assign_revisions(rev_changes)
        errors += rev_errs

    # [4] Summary
    total_fail = cell_fail + tb_fail + rev_fail + ph_fail
    output.print_md('---')
    output.print_md(
        '## Summary\n| Result | Count |\n|---|---|\n'
        '| [OK] Sheets renumbered    | {0} |\n'
        '| [OK] Sheets renamed       | {1} |\n'
        '| [OK] Parameters set       | {2} |\n'
        '| [OK] Placeholders created | {3} |\n'
        '| [OK] Placeholders deleted | {4} |\n'
        '| [OK] Title block swapped  | {5} |\n'
        '| [OK] Title block placed   | {6} |\n'
        '| [OK] Revisions updated    | {7} |\n'
        '| [ERROR] Failed            | {8} |'.format(
            renumbered, renamed, params_set, ph_created, ph_deleted,
            swapped, placed, rev_updated, total_fail))
    _dump_errors(errors)

    TaskDialog.Show(
        'Sheet Manager -- Done',
        'Done.\n\n'
        'Renumbered / renamed: {0} / {1}\n'
        'Parameters set      : {2}\n'
        'Placeholders +/-    : {3} / {4}\n'
        'Title block swapped : {5}\n'
        'Title block placed  : {6}\n'
        'Revisions updated   : {7}\n'
        'Failed              : {8}'.format(
            renumbered, renamed, params_set, ph_created, ph_deleted,
            swapped, placed, rev_updated, total_fail))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
