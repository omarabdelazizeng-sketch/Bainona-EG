# -*- coding: utf-8 -*-
# Panel Filling -- fill the BEC panel schedule data of every circuit on a panel
# Author: BIM Team (BEC), ported by Omar Abdelaziz

__title__  = 'Panel Filling'
__author__ = 'BIM Team (BEC), ported by Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = 15.12.2026

Fills the BEC panel schedule data of the circuits on one panel:
  Load Name (Circuit Name) = Load Classification of the circuit's families
                             (several -> "A / B"); kept if none found.
  Location = host MEP space / room, or a linked room that has a room tag
             (any room if that link has no room tags), on the element's own
             storey; several -> "A / B"; unknown -> "-". A Location typed by
             hand is kept when the result contains "-".
  Number / Type / Power-T 1..4 = count, Type Mark (else short code / type
             name) and kW of ONE element per type. Linear lights (instance
             Length + POWER) -> "<mark>/m", Number = metres, Power = kW/m.
Spare and Space circuits are skipped. Values are written in the parameter's
own unit (kVA, kW, m or number); anything else is reported, not written.
A number Revit cannot clear (not a shared parameter hidden when empty) keeps
its old value: that slot is then left whole, and the preview says so.

How-To:
  1. Open the panel schedule, or select the panel, then click the button
     (or pick the panel in the window).
  2. Check the preview grid: Load Name, Location and Groups 1-4 per circuit,
     warnings in Notes and in the Warnings list.
  3. Untick circuits you do not want written, then Write. One undo step.
  The circuits need the BEC parameters Location, Number 1-4, Type 1-4 and
  Power-T1-4; the window says which are missing.

_____________________________________________________________________
Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [15.12.2026] pending test - ported from the BEC extension (Panel Filling), Bainona theme, unit-safe writes, Revit 2026 ids; a value Revit cannot clear is kept and named in the preview
"""

# =============================================================================
# IMPORTS
# =============================================================================

import traceback

from Autodesk.Revit.DB import (
    BuiltInParameter,
    StorageType,
    Transaction,
    UnitTypeId,
    UnitUtils,
)
from Autodesk.Revit.DB.Electrical import PanelScheduleView
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from bainona.data_link_collect import can_clear
from bainona.ids import id_int, make_id
from bainona.panel_filling_logic import plan_values, value_for_param
from bainona.panel_filling_revit import RoomLocator, list_panels
from bainona.transactions import commit, safe_rollback
from pf_window import PanelFillingWindow

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument   # noqa: F821
doc    = uidoc.Document

_UNITS = {
    'kVA': UnitTypeId.KilovoltAmperes,
    'kW': UnitTypeId.Kilowatts,
    'm': UnitTypeId.Meters,
}


# =============================================================================
# HELPERS
# =============================================================================

def _start_key(panels):
    """Panel key from the active panel schedule, else one selected panel."""
    by_id = dict((id_int(p.Id), k) for k, p in panels.items())
    view = doc.ActiveView
    if isinstance(view, PanelScheduleView):
        key = by_id.get(id_int(view.GetPanel()))
        if key:
            return key
    sel = list(uidoc.Selection.GetElementIds())
    if len(sel) == 1:
        return by_id.get(id_int(sel[0]))
    return None


def _put(c, name, value, failed, notes):
    """Set one parameter like the source put(); None blanks the slot."""
    p = c.LookupParameter(name)
    if p is None or p.IsReadOnly:
        failed.append([c.CircuitNumber, name, 'parameter missing/read-only'])
        return
    try:
        if value is None:                       # unused slot -> blank it
            if p.StorageType == StorageType.String:
                if p.AsString() and not p.Set(''):
                    failed.append([c.CircuitNumber, name,
                                   'Revit did not clear the value'])
            elif p.HasValue:
                if not can_clear(doc, p):       # warned in the preview
                    failed.append([c.CircuitNumber, name,
                                   'cannot be cleared; old value kept'])
                elif not p.ClearValue():
                    failed.append([c.CircuitNumber, name,
                                   'Revit did not clear the value'])
            return
        try:
            spec = p.Definition.GetDataType().TypeId
        except Exception:
            spec = ''
        val, note = value_for_param(spec, p.StorageType, value)
        if isinstance(val, tuple):
            val = UnitUtils.ConvertToInternalUnits(val[2], _UNITS[val[1]])
        if not p.Set(val):
            failed.append([c.CircuitNumber, name, 'Revit refused the value'])
            return
        if note:
            notes.append(u'{0} {1}: {2}'.format(c.CircuitNumber, name, note))
    except Exception as ex:
        failed.append([c.CircuitNumber, name, str(ex)])


def _write(plans, panel_name):
    """One transaction; returns (written, failed, notes). Rolls back and
    re-raises on anything but a per-parameter failure."""
    failed, notes = [], []
    written = 0
    t = Transaction(doc, 'Panel Filling - {0}'.format(panel_name))
    try:
        t.Start()
        for plan in plans:
            c = doc.GetElement(make_id(plan.circuit_id))
            if c is None:
                failed.append([plan.number, '-', 'circuit no longer exists'])
                continue
            new = plan.new_load_name
            if new and new != (c.LoadName or ''):
                try:
                    if not c.get_Parameter(
                            BuiltInParameter.RBS_ELEC_CIRCUIT_NAME).Set(new):
                        failed.append([c.CircuitNumber, 'Load Name',
                                       'Revit refused the value'])
                except Exception as ex:
                    failed.append([c.CircuitNumber, 'Load Name', str(ex)])
            for name, value in plan_values(plan):
                _put(c, name, value, failed, notes)
            written += 1
        commit(t)
    except Exception:
        safe_rollback(t)
        raise
    return written, failed, notes


# =============================================================================
# MAIN
# =============================================================================

def main():

    # [1] Validate
    if doc.IsFamilyDocument:
        TaskDialog.Show(__title__, 'Open a project document first.')
        return
    panels = list_panels(doc)
    if not panels:
        TaskDialog.Show(__title__, 'No electrical equipment in this model.')
        return

    # [2] Preview window -- reads only, NO Revit writes inside ShowDialog()
    locator = RoomLocator(doc)
    window = PanelFillingWindow(doc, panels, _start_key(panels), locator)
    window.ShowDialog()
    if window.result_plans is None:
        return
    plans = window.result_plans
    panel_name = window.result_panel_name

    # [3] Write
    try:
        written, failed, notes = _write(plans, panel_name)
    except Exception as ex:
        output.print_md('**[ERROR]** {0}'.format(ex))
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show(__title__, 'Nothing was written:\n{0}'.format(ex))
        return

    # [4] Report
    output.print_md('## Panel Filling: **{0}**'.format(panel_name))
    failed_ccts = set(f[0] for f in failed)
    held_ccts = set(p.number for p in plans if p.held_slots)
    partial = len(failed_ccts | held_ccts)
    output.print_md('**Done.** Circuits: {0} ({1} not fully written) | '
                    'Failures: {2}'.format(written, partial, len(failed)))
    if failed:
        output.print_table(failed, columns=['CCT', 'Parameter', 'Reason'])
    for n in notes:
        output.print_md('- ROUNDED: ' + n)
    for plan in plans:
        for w in plan.warnings:
            output.print_md('- WARNING: ' + w)
        if plan.kept:
            output.print_md('- KEPT: ' + plan.kept)
    msg = '{0} circuits written on {1}.'.format(written, panel_name)
    if failed:
        msg += '\n{0} values on {1} circuits failed; see the output window.'.format(
            len(failed), len(failed_ccts))
    if held_ccts:
        msg += '\n{0} circuits have a slot left as it is (cannot be cleared).'.format(
            len(held_ccts))
    TaskDialog.Show(__title__, msg)


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
