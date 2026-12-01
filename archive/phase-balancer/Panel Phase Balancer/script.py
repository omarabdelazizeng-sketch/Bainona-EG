# -*- coding: utf-8 -*-
# Panel Phase Balancer
# Reassign 1-pole circuits across phases A/B/C to balance panel loads without altering circuit contents.
# Author: Omar Abdelaziz

__title__  = 'Phase Balancer'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = 14.11.2026

Rebalance 1-pole circuits across phases A/B/C to achieve Egyptian Code (ECP 203) / IEC unbalance threshold (<10%) without altering circuit contents.

Last Updates:
  - [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe)
  - [14.11.2026] pending test -- Initial release. Reassign 1-pole circuits across phases A/B/C to balance panel loads without altering circuit contents.
"""

import traceback

import clr
clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')
clr.AddReference('System')

from System.Collections.Generic import List

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    ElementId,
    FilteredElementCollector,
    SectionType,
    Transaction,
)
from Autodesk.Revit.DB.Electrical import (
    ElectricalSystem,
    PanelScheduleType,
    PanelScheduleView,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from bainona.ids import id_int
from bainona.transactions import commit, safe_rollback, CommitFailed
from bainona.electrical import (
    collect_electrical_equipment,
    get_panel_name,
    distribution_system_info,
    phase_loads,
    get_branch_circuits,
    to_va,
    get_max_slots,
)
import pb_balance
from pb_window import OA_PhaseBalancerWindow, PanelChoice

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument   # noqa: F821
doc    = uidoc.Document


def get_existing_schedule_view(document, panel_id):
    """Find an existing PanelScheduleView for panel_id, or None."""
    try:
        col = FilteredElementCollector(document).OfClass(PanelScheduleView)
        for view in col:
            try:
                p_id = view.GetPanel()
                if p_id is not None and p_id == panel_id:
                    return view
            except Exception:
                continue
    except Exception:
        pass
    return None


def get_slot_cell(psv, slot_number):
    """Return (row, col) in psv for slot_number, or (None, None)."""
    try:
        rows = List[int]()
        cols = List[int]()
        psv.GetCellsBySlotNumber(slot_number, rows, cols)
        if rows.Count > 0 and cols.Count > 0:
            return (rows[0], cols[0])
    except Exception:
        pass
    return (None, None)


def inspect_panel_schedule(psv):
    """Inspect existing PanelScheduleView to identify empty, locked, and space slots."""
    empty_slots = []
    locked_slots = set()
    spare_slots = set()
    space_slots = set()

    if psv is None:
        return empty_slots, locked_slots, spare_slots, space_slots

    try:
        table_data = psv.GetTableData()
        body = table_data.GetSectionData(SectionType.Body)
        first_row = body.FirstRowNumber
        last_row = body.LastRowNumber
        first_col = body.FirstColumnNumber
        last_col = body.LastColumnNumber

        for r in range(first_row, last_row + 1):
            for c in range(first_col, last_col + 1):
                try:
                    slot = psv.GetSlotNumberByCell(r, c)
                except Exception:
                    continue
                if slot <= 0:
                    continue

                is_lock = False
                is_spare = False
                is_space = False
                try:
                    is_lock = psv.IsSlotLocked(r, c)
                except Exception:
                    pass
                try:
                    is_spare = psv.IsSpare(r, c)
                except Exception:
                    pass
                try:
                    is_space = psv.IsSpace(r, c)
                except Exception:
                    pass

                if is_lock:
                    locked_slots.add(slot)
                if is_spare:
                    spare_slots.add(slot)
                if is_space:
                    space_slots.add(slot)
                    empty_slots.append(slot)
                else:
                    try:
                        circuit = psv.GetCircuitByCell(r, c)
                    except Exception:
                        circuit = None
                    if circuit is None and not is_spare and not is_lock:
                        empty_slots.append(slot)
    except Exception:
        pass

    return sorted(list(set(empty_slots))), locked_slots, spare_slots, space_slots


def collect_panel_candidates(document):
    """Collect all electrical equipment panels and prepare PanelChoice objects."""
    choices = []
    all_equip = collect_electrical_equipment(document)

    # Filter to host panels only
    host_equip = [e for e in all_equip if not getattr(e.Document, 'IsLinked', False)]

    for equip in host_equip:
        try:
            elem_id = equip.Id
            name = get_panel_name(equip) or equip.Name or u'Panel'

            # Level
            level_name = u''
            try:
                lvl = document.GetElement(equip.LevelId)
                if lvl is not None:
                    level_name = lvl.Name
            except Exception:
                level_name = u''

            dist_name, dist_located = distribution_system_info(equip)
            branch_circuits = get_branch_circuits(equip)

            # Check if switchboard
            is_switchboard = False
            psv = get_existing_schedule_view(document, elem_id)
            if psv is not None:
                try:
                    if psv.PanelScheduleType == PanelScheduleType.Switchboard:
                        is_switchboard = True
                except Exception:
                    pass
            if not is_switchboard:
                fam_name = equip.Symbol.Family.Name.lower() if equip.Symbol else ''
                if 'switchboard' in fam_name or 'switch board' in fam_name:
                    is_switchboard = True

            # Phase loads
            ploads_internal = phase_loads(equip)
            is_three_phase = (ploads_internal is not None)

            if is_three_phase:
                ploads_va = {
                    'A': to_va(ploads_internal.get('A', 0.0)),
                    'B': to_va(ploads_internal.get('B', 0.0)),
                    'C': to_va(ploads_internal.get('C', 0.0)),
                }
                unbalance = pb_balance.compute_unbalance(ploads_va)
            else:
                ploads_va = {'A': 0.0, 'B': 0.0, 'C': 0.0}
                unbalance = 0.0

            # Slot data
            empty_slots, locked_slots, spare_slots, space_slots = inspect_panel_schedule(psv)
            max_slots = get_max_slots(equip) or 42

            # Build circuit items
            circuit_items = []
            occupied_slots = set()

            for c in branch_circuits:
                try:
                    c_id = id_int(c.Id)
                    c_num = c.CircuitNumber
                    c_name = c.LoadName
                    c_load = to_va(c.ApparentLoad)
                    c_slot = c.StartSlot
                    occupied_slots.add(c_slot)

                    c_poles = 1
                    try:
                        c_poles = int(c.PolesNumber)
                    except Exception:
                        c_poles = 1

                    c_phase = 'A'
                    try:
                        c_phase = str(c.PhaseLabel).upper()
                    except Exception:
                        c_phase = pb_balance.default_slot_phase(c_slot)

                    is_locked = (c_slot in locked_slots)
                    is_spare = (c_slot in spare_slots)

                    circuit_items.append(pb_balance.CircuitItem(
                        circuit_id=c_id,
                        number=c_num,
                        name=c_name,
                        load=c_load,
                        phase=c_phase,
                        slot=c_slot,
                        poles=c_poles,
                        is_locked=is_locked,
                        is_spare=is_spare,
                        is_space=False
                    ))
                except Exception:
                    continue

            # If psv was not found yet, infer empty slots from max_slots and occupied
            if psv is None and max_slots > 0:
                for s in range(1, max_slots + 1):
                    if s not in occupied_slots:
                        empty_slots.append(s)

            choices.append(PanelChoice(
                elem_id=elem_id,
                name=name,
                level_name=level_name,
                dist_system=dist_name,
                is_three_phase=is_three_phase,
                is_switchboard=is_switchboard,
                phase_loads=ploads_va,
                unbalance=unbalance,
                circuits=circuit_items,
                empty_slots=empty_slots,
                max_slots=max_slots,
                schedule_view_id=psv.Id if psv else None
            ))
        except Exception:
            continue

    return choices


def apply_panel_balance(document, chosen, plan):
    """Execute physical slot moves in a single atomic transaction.

    Rolls back if read-back verification fails.
    Returns (success, message, report_data).
    """
    panel_id = chosen.Id
    panel = document.GetElement(panel_id)
    if panel is None:
        return (False, u'Panel element not found in active document.', None)

    tx = Transaction(document, 'Balance panel phases -- Bainona-EG')
    moves_done = 0
    moves_skipped = len(plan.skipped_moves)

    try:
        tx.Start()

        # Ensure PanelScheduleView exists
        psv = get_existing_schedule_view(document, panel_id)
        if psv is None:
            psv = PanelScheduleView.CreateInstanceView(document, panel_id)
            if psv is None:
                raise Exception('Failed to create PanelScheduleView for panel {0}'.format(chosen.Name))

        # Execute physical steps
        for move in plan.executable_moves:
            for from_slot, to_slot in move.steps:
                r_from, c_from = get_slot_cell(psv, from_slot)
                r_to, c_to = get_slot_cell(psv, to_slot)

                if r_from is None or c_from is None:
                    raise Exception('Could not locate cell for source slot {0}'.format(from_slot))
                if r_to is None or c_to is None:
                    raise Exception('Could not locate cell for target slot {0}'.format(to_slot))

                # Clear space placeholder if present
                try:
                    if psv.IsSpace(r_to, c_to):
                        psv.RemoveSpace(r_to, c_to)
                except Exception:
                    pass

                # Guard with CanMoveSlotTo
                if not psv.CanMoveSlotTo(r_from, c_from, r_to, c_to):
                    raise Exception('CanMoveSlotTo({0}, {1} -> {2}, {3}) rejected move from slot {4} to {5}'.format(
                        r_from, c_from, r_to, c_to, from_slot, to_slot))

                psv.MoveSlotTo(r_from, c_from, r_to, c_to)

            moves_done += 1

        # Read-back verification before committing
        document.Regenerate()

        verified_loads_internal = phase_loads(panel)
        if verified_loads_internal is None:
            raise Exception('Panel no longer reports 3-phase loads after moves.')

        verified_loads_va = {
            'A': to_va(verified_loads_internal.get('A', 0.0)),
            'B': to_va(verified_loads_internal.get('B', 0.0)),
            'C': to_va(verified_loads_internal.get('C', 0.0)),
        }
        verified_unbalance = pb_balance.compute_unbalance(verified_loads_va)

        # Check if result is worse than initial
        if verified_unbalance > (chosen.Unbalance + 1e-4):
            safe_rollback(tx)
            return (False,
                    u'Rolled back: verified unbalance ({0:.1f}%) is worse than initial ({1:.1f}%).'.format(
                        verified_unbalance, chosen.Unbalance),
                    None)

        # Check if verified unbalance differs substantially from preview (> 1.5% discrepancy)
        if abs(verified_unbalance - plan.projected_unbalance) > 1.5:
            safe_rollback(tx)
            return (False,
                    u'Rolled back: verified unbalance ({0:.1f}%) differs from preview ({1:.1f}%).'.format(
                        verified_unbalance, plan.projected_unbalance),
                    None)

        commit(tx)

        report_data = {
            'panel_name': chosen.Name,
            'level_name': chosen.LevelName,
            'initial_loads': chosen.PhaseLoads,
            'initial_unbalance': chosen.Unbalance,
            'verified_loads': verified_loads_va,
            'verified_unbalance': verified_unbalance,
            'moves_done': moves_done,
            'moves_skipped': moves_skipped
        }
        return (True, u'Successfully balanced panel phases.', report_data)

    except Exception as ex:
        safe_rollback(tx)
        return (False, u'Transaction failed and was safely rolled back: {0}'.format(ex), None)


def print_report(report):
    """Print before/after markdown report in pyRevit output window."""
    output.print_md(u'# Panel Phase Balancer — Results')
    output.print_md(u'**Panel:** {0}  |  **Level:** {1}'.format(
        report['panel_name'], report['level_name']))
    output.print_md(u'')

    output.print_md(u'| Metric | Before | After | Delta |')
    output.print_md(u'|---|---|---|---|')

    for p in ('A', 'B', 'C'):
        bef = report['initial_loads'].get(p, 0.0)
        aft = report['verified_loads'].get(p, 0.0)
        delta = aft - bef
        sign = '+' if delta > 0 else ''
        output.print_md(u'| Phase {0} Load | {1:,.1f} VA | {2:,.1f} VA | {3}{4:,.1f} VA |'.format(
            p, bef, aft, sign, delta))

    u_bef = report['initial_unbalance']
    u_aft = report['verified_unbalance']
    u_delta = u_aft - u_bef
    u_sign = '+' if u_delta > 0 else ''
    output.print_md(u'| **Unbalance %** | **{0:.1f}%** | **{1:.1f}%** | **{2}{3:.1f}%** |'.format(
        u_bef, u_aft, u_sign, u_delta))
    output.print_md(u'| Moves Executed | - | {0} | - |'.format(report['moves_done']))
    output.print_md(u'| Moves Skipped | - | {0} | - |'.format(report['moves_skipped']))

    if report['moves_skipped'] > 0:
        output.print_md(u'')
        output.print_md(u'> [!NOTE] {0} move(s) were skipped ({1}).'.format(
            report['moves_skipped'], pb_balance.NO_FREE_SLOT_MSG))


def main():
    """Main entry point."""
    if doc.IsFamilyDocument:
        TaskDialog.Show(__title__, 'Open a project document first.')
        return

    # [1] Collect candidate panels
    choices = collect_panel_candidates(doc)
    if not choices:
        TaskDialog.Show(__title__, 'No electrical equipment panels found in the project.')
        return

    # [2] Launch WPF window (ShowDialog)
    try:
        window = OA_PhaseBalancerWindow(choices)
    except Exception as ex:
        output.print_md('**[ERROR]** Failed to open Phase Balancer window: {0}'.format(ex))
        output.print_md(traceback.format_exc())
        TaskDialog.Show(__title__, str(ex))
        return

    window.ShowDialog()

    # [3] Dispatch results after ShowDialog returns
    if window.result_action != 'apply' or window.result_panel_choice is None:
        return

    chosen = window.result_panel_choice
    plan = window.result_plan
    if plan is None or not plan.executable_moves:
        return

    # [4] Execute physical moves
    success, msg, report_data = apply_panel_balance(doc, chosen, plan)

    if success and report_data:
        print_report(report_data)
        TaskDialog.Show(__title__, 'Phase balancing complete for panel "{0}".'.format(chosen.Name))
    else:
        output.print_md(u'**[ERROR]** {0}'.format(msg))
        TaskDialog.Show(__title__, msg)


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
