# -*- coding: utf-8 -*-
# Workset Rules -- assign model elements to user worksets by ordered rules
# Author: Omar Abdelaziz

__title__  = 'Workset Rules'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Date    = 22.11.2026
_____________________________________________________________________
Description:

Assign model elements to user worksets by ordered rules (category,
family and type name patterns, level, and parameter conditions).
Previews every reassignment before anything is written.
It only changes workset assignment (undoable); it never creates,
renames or deletes worksets except "create missing target workset"
when ticked.

_____________________________________________________________________
How-To:

1. Click the button to open Workset Rules.
2. Configure ordered rules: categories, family/type pattern, level,
   parameter conditions, and target user workset.
3. Choose scope: Whole Model, Active View, or Selection.
4. Click Preview to view all elements to be moved and target counts.
5. Click Apply to commit workset assignments to the model.

_____________________________________________________________________
Notes:

* First matching enabled rule wins.
* Only elements whose workset needs to change are modified.
* Elements owned by other users or locked in groups are skipped.
* Elements whose workset is controlled by their host (read-only) are skipped.

_____________________________________________________________________
Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. "pending test" marks a
release not yet confirmed in Revit. Failed attempts are counted
until the next confirmed version resets them.

- [22.11.2026] 1.0.0.0 -- Initial release, pending test. Assign model elements
  to user worksets by ordered rules with preview.

_____________________________________________________________________
"""

# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import os
import sys
import traceback
import clr

from System import Guid, Enum

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    Element,
    ElementId,
    FilteredElementCollector,
    Level,
    StorageType,
    Transaction,
    TransactionGroup,
    TransactionStatus,
    Workset,
    WorksetId,
    WorksetTable,
    WorksharingUtils,
    CheckoutStatus,
)

from pyrevit import revit, script

from bainona.ids import id_int, make_id, is_invalid
from bainona.transactions import commit, safe_rollback, assimilate, CommitFailed
from bainona.worksets import get_user_worksets
from bainona import workset_rules_logic as W
from wr_window import OA_WorksetRulesWindow

CHUNK_SIZE = 500


# =============================================================================
# STEP 2 -- HELPERS
# =============================================================================

def _elem_name(element):
    """Safely get name of element across IronPython versions."""
    if element is None:
        return ''
    try:
        return element.Name
    except AttributeError:
        return Element.Name.GetValue(element)


def _get_element_level_name(doc, elem):
    """Retrieve level name via LevelId with fallback to SCHEDULE_LEVEL_PARAM."""
    level_id = getattr(elem, 'LevelId', None)
    if level_id is not None and not is_invalid(level_id):
        lvl = doc.GetElement(level_id)
        if lvl is not None:
            return _elem_name(lvl)

    sched_p = elem.get_Parameter(BuiltInParameter.SCHEDULE_LEVEL_PARAM)
    if sched_p is not None and sched_p.HasValue:
        lvl_id = sched_p.AsElementId()
        if lvl_id is not None and not is_invalid(lvl_id):
            lvl = doc.GetElement(lvl_id)
            if lvl is not None:
                return _elem_name(lvl)
    return ''


def _get_family_and_type(doc, elem):
    """Retrieve family and type names for an element."""
    fam_name = ''
    type_name = ''
    if hasattr(elem, 'Symbol') and elem.Symbol is not None:
        sym = elem.Symbol
        type_name = _elem_name(sym)
        if hasattr(sym, 'Family') and sym.Family is not None:
            fam_name = _elem_name(sym.Family)

    if not type_name and hasattr(elem, 'GetTypeId'):
        type_id = elem.GetTypeId()
        if not is_invalid(type_id):
            elem_type = doc.GetElement(type_id)
            if elem_type is not None:
                type_name = _elem_name(elem_type)
                if hasattr(elem_type, 'FamilyName'):
                    fam_name = elem_type.FamilyName

    if not fam_name and elem.Category is not None:
        fam_name = elem.Category.Name

    return fam_name, type_name


def _param_to_string(param):
    """Convert a parameter value to a display string."""
    if param is None or not param.HasValue:
        return ''
    try:
        val_str = param.AsValueString()
        if val_str:
            return val_str
    except Exception:
        pass

    st = param.StorageType
    if st == StorageType.String:
        return param.AsString() or ''
    if st == StorageType.Integer:
        return str(param.AsInteger())
    if st == StorageType.Double:
        return str(param.AsDouble())
    if st == StorageType.ElementId:
        eid = param.AsElementId()
        return str(id_int(eid)) if not is_invalid(eid) else ''
    return ''


def _read_parameter_by_key(doc, elem, key):
    """Read a parameter using key (builtin:..., guid:..., parameter:...). Never LookupParameter."""
    if not key or ':' not in key:
        return ''

    kind, identity = key.split(':', 1)
    param = None
    try:
        if kind == 'guid':
            param = elem.get_Parameter(Guid(identity))
        elif kind == 'builtin':
            bip_int = int(identity)
            bip = Enum.ToObject(BuiltInParameter, bip_int)
            param = elem.get_Parameter(bip)
        elif kind == 'parameter':
            param_id = int(identity)
            def_elem = doc.GetElement(make_id(param_id))
            if def_elem is not None and hasattr(def_elem, 'GetDefinition'):
                param = elem.get_Parameter(def_elem.GetDefinition())
            if param is None:
                # Fallback: scan element parameters by Id
                for p in elem.Parameters:
                    if id_int(p.Id) == param_id:
                        param = p
                        break
    except Exception:
        param = None

    return _param_to_string(param)


def _collect_element_facts(doc, elements, active_param_keys=None):
    """Extract plain fact dicts from model elements."""
    facts = []
    ws_table = doc.GetWorksetTable()
    keys = list(active_param_keys or [])

    for elem in elements:
        part_p = elem.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
        if part_p is None or part_p.IsReadOnly:
            continue

        cur_ws = ''
        if part_p.HasValue:
            ws_id_int = part_p.AsInteger()
            try:
                ws = ws_table.GetWorkset(WorksetId(ws_id_int))
                if ws is not None:
                    cur_ws = ws.Name
            except Exception:
                cur_ws = ''

        fam, typ = _get_family_and_type(doc, elem)
        lvl = _get_element_level_name(doc, elem)

        params_map = {}
        for k in keys:
            params_map[k] = _read_parameter_by_key(doc, elem, k)

        cat_id = id_int(elem.Category.Id) if elem.Category is not None else None
        cat_name = elem.Category.Name if elem.Category is not None else ''

        facts.append({
            'element_id': id_int(elem.Id),
            'unique_id': elem.UniqueId,
            'category_id': cat_id,
            'category_name': cat_name,
            'family': fam,
            'type': typ,
            'level': lvl,
            'params': params_map,
            'current_workset': cur_ws,
            'is_pinned': getattr(elem, 'Pinned', False),
        })

    return facts


# =============================================================================
# STEP 3 -- MAIN LOGIC
# =============================================================================

def run():
    output = script.get_output()
    doc = revit.doc
    uidoc = revit.uidoc

    # Non-workshared model check
    if not doc.IsWorkshared:
        output.print_md('# Workset Rules')
        output.print_md('**[BLOCKED] Active document is not workshared.**')
        output.print_md(
            'Workset Rules requires a workshared Revit model with user worksets.\n'
            'To enable worksharing in this model, go to Collaborate > Worksets.'
        )
        return

    # Cache user worksets
    user_worksets = get_user_worksets(doc, output)  # {name: WorksetId}
    if not user_worksets:
        output.print_md('# Workset Rules')
        output.print_md('**[BLOCKED] No user worksets found in model.**')
        return

    # Discover document levels
    levels_collector = FilteredElementCollector(doc).OfClass(Level).WhereElementIsNotElementType()
    all_levels = [_elem_name(l) for l in levels_collector if l is not None]

    # Discover model categories
    all_categories_map = {}
    for cat in doc.Settings.Categories:
        try:
            if cat is not None and cat.CategoryType.ToString() == 'Model':
                cid = id_int(cat.Id)
                all_categories_map[cid] = cat.Name
        except Exception:
            pass
    all_categories = sorted(all_categories_map.items(), key=lambda c: c[1].lower())

    # Parameter descriptors for picker
    param_descriptors = [
        {'key': 'builtin:' + str(int(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)), 'name': 'Comments'},
        {'key': 'builtin:' + str(int(BuiltInParameter.ALL_MODEL_MARK)), 'name': 'Mark'},
        {'key': 'builtin:' + str(int(BuiltInParameter.ALL_MODEL_TYPE_NAME)), 'name': 'Type Name'},
        {'key': 'builtin:' + str(int(BuiltInParameter.PHASE_CREATED)), 'name': 'Phase Created'},
    ]

    # Facts loader closure (called by window on Preview)
    def facts_loader(scope):
        if scope == 'active_view':
            collector = FilteredElementCollector(doc, doc.ActiveView.Id).WhereElementIsNotElementType()
        elif scope == 'selection':
            sel_ids = uidoc.Selection.GetElementIds()
            if not sel_ids:
                return []
            collector = [doc.GetElement(eid) for eid in sel_ids if doc.GetElement(eid) is not None]
        else:  # 'whole_model'
            collector = FilteredElementCollector(doc).WhereElementIsNotElementType()

        # Extract active parameter keys from current rules
        active_keys = set()
        for p in param_descriptors:
            active_keys.add(p['key'])

        return _collect_element_facts(doc, collector, active_param_keys=active_keys)

    # Reopen loop with detached session state
    status_line = "Ready."

    while True:
        # Refresh user worksets for each window opening
        user_worksets = get_user_worksets(doc, output)
        window = OA_WorksetRulesWindow(
            facts_loader=facts_loader,
            all_categories=all_categories,
            all_levels=all_levels,
            user_worksets=list(user_worksets.keys()),
            parameter_descriptors=param_descriptors
        )
        window.UI_status_label.Text = status_line

        window.ShowDialog()

        if window.result_action != 'apply' or not window.result_plan:
            break

        plan = window.result_plan
        create_missing = window.result_create_missing

        # ---------------------------------------------------------------------
        # Optional: Create missing target worksets
        # ---------------------------------------------------------------------
        if create_missing:
            targets_in_plan = set(item['to'] for item in plan)
            missing = [t for t in targets_in_plan if t not in user_worksets]
            for target_name in missing:
                if WorksetTable.IsWorksetNameUnique(doc, target_name):
                    t_ws = Transaction(doc, 'Create Workset: {0}'.format(target_name))
                    try:
                        t_ws.Start()
                        new_ws = Workset.Create(doc, target_name)
                        commit(t_ws)
                        user_worksets[target_name] = new_ws.Id
                        output.print_md('&nbsp;&nbsp;&nbsp;[OK] Created workset: `{0}`'.format(target_name))
                    except Exception as ex:
                        safe_rollback(t_ws)
                        output.print_md('&nbsp;&nbsp;&nbsp;[WARN] Could not create workset "{0}": {1}'.format(target_name, ex))
                else:
                    output.print_md('&nbsp;&nbsp;&nbsp;[WARN] Workset name "{0}" is not unique; cannot create.'.format(target_name))

        # ---------------------------------------------------------------------
        # Apply reassignments in chunks of 500 inside a TransactionGroup
        # ---------------------------------------------------------------------
        tg = TransactionGroup(doc, 'Workset Rules')
        tg.Start()

        assigned_per_target = {}
        skipped_items = []
        stop_everything = False

        for chunk_idx in range(0, len(plan), CHUNK_SIZE):
            if stop_everything:
                break

            chunk = plan[chunk_idx:chunk_idx + CHUNK_SIZE]
            chunk_num = (chunk_idx // CHUNK_SIZE) + 1
            tx = Transaction(doc, 'Assign Worksets (chunk {0})'.format(chunk_num))
            verify_chunk = []

            try:
                tx.Start()
                for item in chunk:
                    target_name = item['to']
                    if target_name not in user_worksets:
                        skipped_items.append((item['element_id'], item['category_name'],
                                              'Target workset "{0}" does not exist'.format(target_name)))
                        continue

                    target_ws_id = user_worksets[target_name]
                    elem = doc.GetElement(item['unique_id'])
                    if elem is None:
                        skipped_items.append((item['element_id'], item['category_name'],
                                              'Element no longer exists'))
                        continue

                    # Ownership check
                    checkout = WorksharingUtils.GetCheckoutStatus(doc, elem.Id)
                    if checkout == CheckoutStatus.OwnedByOtherUser:
                        skipped_items.append((item['element_id'], item['category_name'],
                                              'Owned by another user'))
                        continue

                    # Group check
                    group_id = getattr(elem, 'GroupId', None)
                    if group_id is not None and not is_invalid(group_id):
                        skipped_items.append((item['element_id'], item['category_name'],
                                              'Element is in a Model Group (GroupId: {0})'.format(id_int(group_id))))
                        continue

                    # Partition parameter check
                    param = elem.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
                    if param is None or param.IsReadOnly:
                        skipped_items.append((item['element_id'], item['category_name'],
                                              'Workset parameter is read-only (e.g. host controlled)'))
                        continue

                    # Pinned elements are NOT unpinned: a workset change does not
                    # need it, and a failed re-pin would silently leave it unpinned.
                    ws_int = id_int(target_ws_id)
                    wrote = param.Set(ws_int)

                    if not wrote:
                        skipped_items.append((item['element_id'], item['category_name'],
                                              'Revit refused workset change'))
                        continue

                    verify_chunk.append((elem.UniqueId, item['element_id'], item['category_name'], target_name, ws_int))

                commit(tx)

                # Post-commit verification (count only after commit!)
                for uid, eid, cat_nm, tgt_nm, tgt_int in verify_chunk:
                    verified_elem = doc.GetElement(uid)
                    if verified_elem is not None:
                        p = verified_elem.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
                        if p is not None and p.AsInteger() == tgt_int:
                            assigned_per_target[tgt_nm] = assigned_per_target.get(tgt_nm, 0) + 1
                            continue
                    skipped_items.append((eid, cat_nm, 'Write did not stick after commit'))

            except Exception as ex:
                # Handle pending status
                is_pending = False
                if isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending:
                    is_pending = True  # no further API calls (not even GetStatus)

                if is_pending:
                    output.print_md('**[CRITICAL] Transaction commit status is Pending. Stopping all further operations immediately.**')
                    stop_everything = True
                    break

                safe_rollback(tx)
                output.print_md('**[ERROR] Chunk {0} transaction failed:** {1}'.format(chunk_num, str(ex)))

        if not stop_everything:
            try:
                assimilate(tg)
            except CommitFailed as ex:
                if ex.status == TransactionStatus.Pending:
                    output.print_md('**[CRITICAL] The Workset Rules group is Pending; resolve it in Revit.**')
                    stop_everything = True
                else:
                    safe_rollback(tg)
                    assigned_per_target = {}
                    output.print_md('**[ERROR] The Workset Rules group did not commit and was rolled back: {0}**'.format(ex))

        # ---------------------------------------------------------------------
        # STEP 4 -- REPORT TABLES IN PYREVIT OUTPUT
        # ---------------------------------------------------------------------
        total_assigned = sum(assigned_per_target.values())
        total_skipped = len(skipped_items)

        output.print_md('# Workset Rules — Execution Report')
        output.print_md('**Total elements assigned:** {0} | **Total skipped:** {1}'.format(total_assigned, total_skipped))

        if assigned_per_target:
            output.print_md('### Reassignments by Target Workset')
            output.print_md('| Target Workset | Elements Assigned |')
            output.print_md('|---|---|')
            for ws_name, cnt in sorted(assigned_per_target.items()):
                output.print_md('| **{0}** | {1} |'.format(ws_name, cnt))

        if skipped_items:
            output.print_md('### Skipped Elements')
            output.print_md('| Element ID | Category | Reason |')
            output.print_md('|---|---|---|')
            for eid, cat_nm, reason in skipped_items[:100]:
                output.print_md('| {0} | {1} | {2} |'.format(eid, cat_nm, reason))
            if len(skipped_items) > 100:
                output.print_md('*... and {0} more skipped elements.*'.format(len(skipped_items) - 100))

        status_line = "Assigned {0} elements to worksets. Skipped {1}.".format(total_assigned, total_skipped)


if __name__ == '__main__':
    run()
