# -*- coding: utf-8 -*-
# Scope Box Copy -- push scope boxes from one open model into other open models.
# Author: Omar Abdelaziz

__title__  = 'Scope Box Copy'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0
Date    = 25.08.2026

Copies scope boxes from one open model into any other open models
(local or ACC), with a Skip / Replace collision policy and a choice of
internal-origin or shared-coordinate placement.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import traceback

from System.Collections.Generic import List

from Autodesk.Revit.DB import (
    BuiltInParameter,
    CopyPasteOptions,
    ElementId,
    ElementTransformUtils,
    FilteredElementCollector,
    Transaction,
    Transform,
    View,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from bainona.errors import report_error
from bainona.geometry import shared_coords_transform
from bainona.views import get_element_name, get_scope_box_elements
from bainona.worksets import do_save, do_sync, get_save_method

from sbc_window import OA_ScopeBoxCopyWindow

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument            # noqa: F821
doc    = uidoc.Document
app    = doc.Application

SYNC_COMMENT = 'Scope Box Copy -- Bainona-EG'


# =============================================================================
# HELPERS
# =============================================================================

def _title(target_doc):
    try:
        return target_doc.Title or 'Untitled'
    except Exception:
        return 'Untitled'


def _new_stats():
    return {
        'copied':   0,
        'skipped':  0,
        'replaced': 0,
        'views':    0,
        'renamed':  [],
        'errors':   [],
        'saved':    '',
    }


def _existing_boxes(target_doc):
    """{ lowercased name: Element } for every scope box already in target_doc."""
    existing = {}
    for sb in get_scope_box_elements(target_doc):
        name = get_element_name(sb)
        if name:
            existing[name.lower()] = sb
    return existing


def _scan_view_assignments(target_doc, box_ids):
    """
    Before deleting anything, record which views point at which scope box.

    Returns { box_id_int: [view, ...] }. OfClass(View) deliberately includes
    view templates -- a template can carry a scope box, and losing that
    assignment is exactly as damaging as losing it on a view.
    """
    wanted = set()
    for bid in box_ids:
        wanted.add(bid.IntegerValue)

    found = {}
    if not wanted:
        return found

    try:
        views = FilteredElementCollector(target_doc).OfClass(
            View).WhereElementIsNotElementType()
    except Exception as ex:
        output.print_md('&nbsp;&nbsp;[WARN] Could not scan views: {0}'.format(str(ex)))
        return found

    for v in views:
        try:
            param = v.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
            if param is None:
                continue
            sb_id = param.AsElementId()
            if sb_id is None or sb_id == ElementId.InvalidElementId:
                continue
            key = sb_id.IntegerValue
            if key in wanted:
                found.setdefault(key, []).append(v)
        except Exception:
            continue
    return found


def _assign_scope_box(view, new_id):
    """Point one view at a scope box. Returns True when the write landed."""
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
        if param is None or param.IsReadOnly:
            return False
        param.Set(new_id)
        return True
    except Exception:
        return False


def _resolve_transform(basis, source_doc, target_doc):
    """Returns (Transform, warning_or_None) for the chosen placement basis."""
    if basis == 'shared':
        return shared_coords_transform(source_doc, target_doc)
    return Transform.Identity, None


def _copy_into_target(source_doc, box_elems, target_doc, collision, basis):
    """
    Copy box_elems into target_doc inside a single transaction.

    Returns a stats dict. Never raises -- a failure on one model must not
    abort the rest of the batch.
    """
    stats = _new_stats()

    try:
        if target_doc.IsReadOnly:
            stats['errors'].append('Model is read-only.')
            return stats
    except Exception:
        pass

    transform, warning = _resolve_transform(basis, source_doc, target_doc)
    if warning:
        output.print_md('&nbsp;&nbsp;[note] {0}'.format(warning))

    existing = _existing_boxes(target_doc)

    # One work list: (source_element, desired_name, existing_element_or_None,
    # existing_id_int_or_None). The id is captured up front because reading
    # .Id off an Element after its element has been deleted throws.
    work = []
    for sb in box_elems:
        name = get_element_name(sb)
        old  = existing.get((name or '').lower())
        if old is None:
            work.append((sb, name, None, None))
            continue
        if collision == 'skip':
            stats['skipped'] += 1
            output.print_md('&nbsp;&nbsp;[skip] `{0}` already exists.'.format(name))
            continue
        work.append((sb, name, old, old.Id.IntegerValue))

    if not work:
        return stats

    # Read the view assignments BEFORE the transaction -- cheap, and it keeps
    # the transaction short.
    old_ids  = [old.Id for _, _, old, _ in work if old is not None]
    view_map = _scan_view_assignments(target_doc, old_ids) if old_ids else {}
    opts     = CopyPasteOptions()

    t = Transaction(target_doc, 'Scope Box Copy')
    try:
        t.Start()

        # --- 1. delete the boxes being replaced --------------------------
        for _, name, old, _ in work:
            if old is None:
                continue
            try:
                # Document.Delete refuses pinned elements.
                if old.Pinned:
                    old.Pinned = False
            except Exception:
                pass
            try:
                target_doc.Delete(old.Id)
            except Exception as ex:
                stats['errors'].append(
                    'Could not delete existing "{0}": {1}'.format(name, str(ex)))

        # --- 2. copy, one box at a time ----------------------------------
        # CopyElements does not document the order of the ids it returns, so
        # copying one element per call is the only way to map a result back to
        # the box it came from -- which the rename and the view repair both need.
        for sb, name, old, old_id_int in work:
            try:
                ids = List[ElementId]()
                ids.Add(sb.Id)
                new_ids = ElementTransformUtils.CopyElements(
                    source_doc, ids, target_doc, transform, opts)
            except Exception as ex:
                stats['errors'].append('Copy of "{0}" failed: {1}'.format(name, str(ex)))
                continue

            new_id = None
            for nid in new_ids:
                new_id = nid
                break
            if new_id is None:
                stats['errors'].append('Copy of "{0}" returned nothing.'.format(name))
                continue

            # --- 3. force the name -------------------------------------
            # Revit silently appends a suffix on a name clash rather than
            # throwing, so an unchecked copy leaves "SB-Zone A 1" behind.
            new_elem = target_doc.GetElement(new_id)
            if new_elem is not None and get_element_name(new_elem) != name:
                try:
                    new_elem.Name = name
                except Exception:
                    pass
                # Re-read rather than trusting the assignment: report the
                # suffix whether the write threw or quietly did nothing.
                actual = get_element_name(new_elem)
                if actual != name:
                    stats['renamed'].append((name, actual))

            # Carry the pinned state over -- a pinned source box was pinned
            # deliberately.
            try:
                if sb.Pinned and new_elem is not None:
                    new_elem.Pinned = True
            except Exception:
                pass

            if old is None:
                stats['copied'] += 1
            else:
                stats['replaced'] += 1

            # --- 4. repair the view assignments ------------------------
            # Every view and template that pointed at the box we just deleted
            # now points at its replacement. Without this, Replace silently
            # unlinks them.
            if old_id_int is not None:
                for v in view_map.get(old_id_int, []):
                    if _assign_scope_box(v, new_id):
                        stats['views'] += 1

        t.Commit()

    except Exception as ex:
        if t.HasStarted():
            try:
                t.RollBack()
            except Exception:
                pass
        # The rollback undid everything the counters were tracking -- reporting
        # those numbers would claim work that never landed. 'skipped' survives:
        # those boxes were never touched in the first place.
        stats['copied']   = 0
        stats['replaced'] = 0
        stats['views']    = 0
        stats['renamed']  = []
        stats['errors'].append('Rolled back: {0}'.format(str(ex)))
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))

    return stats


def _save_target(target_doc, stats):
    """Save or sync one target, falling back to a local save if central fails."""
    try:
        if get_save_method(target_doc) == 'sync':
            try:
                do_sync(target_doc, output, comment=SYNC_COMMENT)
                stats['saved'] = 'synced'
            except Exception as ex_sync:
                # Central unreachable (detached model, dropped VPN, ACC hiccup):
                # fall back to a plain save so the work is not lost.
                output.print_md(
                    '&nbsp;&nbsp;[WARN] Sync failed ({0}); saving locally.'.format(
                        str(ex_sync)))
                do_save(target_doc)
                stats['saved'] = 'saved (sync failed)'
        else:
            do_save(target_doc)
            stats['saved'] = 'saved'
    except Exception as ex:
        stats['errors'].append('Save/sync failed: {0}'.format(str(ex)))
        stats['saved'] = 'NOT saved'


# =============================================================================
# MAIN
# =============================================================================

def main():

    # [1] Guards -- do not open a window that cannot do anything.
    candidates = []
    try:
        for d in app.Documents:
            if not d.IsLinked and not d.IsFamilyDocument:
                candidates.append(d)
    except Exception as ex:
        report_error('Reading open documents', ex, output, __title__)
        return

    if len(candidates) < 2:
        TaskDialog.Show(
            __title__,
            'Scope Box Copy works between models that are already open.\n\n'
            'Open your target models first (local or ACC), then run the tool '
            'again. Cloud models must be opened from the Revit start page -- '
            'there is no API to browse an ACC folder.')
        return

    if not get_scope_box_elements(doc):
        has_any = any(get_scope_box_elements(d) for d in candidates)
        if not has_any:
            TaskDialog.Show(
                __title__,
                'None of the open models contain any scope boxes.')
            return

    # [2] Collect user input -- NO Revit writes inside ShowDialog().
    try:
        window = OA_ScopeBoxCopyWindow(app, doc)
    except Exception as ex:
        output.print_md('**[ERROR] Could not create window:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show(__title__, str(ex))
        return

    window.ShowDialog()

    if window.result_action != 'copy':
        output.print_md('**[SKIP] Cancelled.**')
        return

    source_doc = window.result_source_doc
    box_ids    = window.result_box_ids
    targets    = window.result_target_docs
    collision  = window.result_collision
    basis      = window.result_basis
    do_the_save = window.result_save

    # [3] Resolve the source elements once.
    box_elems = []
    for bid in box_ids:
        elem = source_doc.GetElement(bid)
        if elem is not None:
            box_elems.append(elem)

    if not box_elems:
        TaskDialog.Show(__title__, 'The selected scope boxes could not be read.')
        return

    output.print_md('# Scope Box Copy')
    output.print_md('**Source:** {0}'.format(_title(source_doc)))
    output.print_md('**Scope boxes:** {0}'.format(len(box_elems)))
    output.print_md('**Targets:** {0}'.format(len(targets)))
    output.print_md('**On name clash:** {0}  |  **Placement:** {1}  |  '
                    '**Save when done:** {2}'.format(
                        collision, basis, 'yes' if do_the_save else 'no'))

    # [4] Batch -- one target at a time, one transaction each.
    results = []
    for target_doc in targets:
        label = _title(target_doc)
        output.print_md('### {0}'.format(label))

        try:
            stats = _copy_into_target(
                source_doc, box_elems, target_doc, collision, basis)
        except Exception as ex:
            stats = _new_stats()
            stats['errors'].append(str(ex))
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))

        touched = stats['copied'] + stats['replaced']
        if do_the_save and touched:
            _save_target(target_doc, stats)
        elif do_the_save:
            stats['saved'] = 'nothing to save'

        # Copies land on whichever workset is active in the target. Say so
        # rather than letting it be discovered later.
        try:
            if touched and target_doc.IsWorkshared:
                ws_table = target_doc.GetWorksetTable()
                ws       = ws_table.GetWorkset(ws_table.GetActiveWorksetId())
                output.print_md(
                    '&nbsp;&nbsp;[note] New boxes placed on active workset '
                    '`{0}`.'.format(ws.Name))
        except Exception:
            pass

        output.print_md(
            '&nbsp;&nbsp;copied **{0}** | replaced **{1}** | skipped **{2}** | '
            'views re-pointed **{3}**{4}'.format(
                stats['copied'], stats['replaced'], stats['skipped'],
                stats['views'],
                ' | {0}'.format(stats['saved']) if stats['saved'] else ''))

        for wanted, got in stats['renamed']:
            output.print_md(
                '&nbsp;&nbsp;[WARN] Wanted name `{0}` but Revit kept `{1}`.'.format(
                    wanted, got))
        for err in stats['errors']:
            output.print_md('&nbsp;&nbsp;[ERROR] {0}'.format(err))

        results.append((label, stats))

    # [5] Summary
    total_copied   = sum(s['copied']   for _, s in results)
    total_replaced = sum(s['replaced'] for _, s in results)
    total_skipped  = sum(s['skipped']  for _, s in results)
    total_views    = sum(s['views']    for _, s in results)
    total_errors   = sum(len(s['errors']) for _, s in results)

    output.print_md('---')
    output.print_md(
        '## Done -- {0} copied, {1} replaced, {2} skipped, '
        '{3} view(s) re-pointed, {4} error(s) across {5} model(s).'.format(
            total_copied, total_replaced, total_skipped, total_views,
            total_errors, len(results)))

    if not do_the_save and (total_copied or total_replaced):
        output.print_md(
            '**Target models were NOT saved.** Review the results, then save '
            'or sync each model yourself.')


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
