# -*- coding: utf-8 -*-
"""
pb_window.py -- WPF window for Panel Phase Balancer.

Subclasses OABaseWindow (lib/bainona/wpf.py) under the Field Atlas Blue theme.
NO Revit API writes inside this module (see CLAUDE.md WPF rules). All Revit
reads are pre-computed and passed in as plain data; all Revit writes happen in
script.py after ShowDialog() returns.
"""

import os
import traceback

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

import wpf

from System.Collections.ObjectModel import ObservableCollection
from bainona.wpf import OABaseWindow

import pb_balance


PATH_XAML = os.path.join(os.path.dirname(__file__), 'PhaseBalancerUI.xaml')


def format_va(internal_or_va):
    """Format load as VA display string."""
    try:
        val = float(internal_or_va)
        return u'{0:,.1f} VA'.format(val)
    except Exception:
        return u'0.0 VA'


class CircuitMoveRow(object):
    """Row model for proposed moves grid."""

    def __init__(self, move_op):
        self.move_op = move_op
        self.CircuitNumber = move_op.circuit_number
        self.CircuitName = move_op.circuit_name
        self.LoadVA = move_op.load
        self.LoadDisplay = format_va(move_op.load)
        self.FromPhase = move_op.from_phase
        self.FromSlot = str(move_op.from_slot)
        self.ToPhase = move_op.to_phase
        self.ToSlotDisplay = str(move_op.to_slot) if move_op.to_slot is not None else u'--'
        self.Action = move_op.action if not move_op.skipped else u'Skipped'
        self.IsSkipped = move_op.skipped
        if move_op.skipped:
            self.Notes = move_op.skip_reason or pb_balance.NO_FREE_SLOT_MSG
        elif move_op.action == 'Swap':
            self.Notes = u'Swap via buffer slot'
        else:
            self.Notes = u'Direct move to slot {0}'.format(self.ToSlotDisplay)


class PanelChoice(object):
    """Panel model for ComboBox selection."""

    def __init__(self, elem_id, name, level_name, dist_system,
                 is_three_phase, is_switchboard, phase_loads, unbalance,
                 circuits, empty_slots, max_slots=None, schedule_view_id=None):
        self.Id = elem_id
        self.Name = name or u'Unnamed Panel'
        self.LevelName = level_name or u''
        self.DistSystem = dist_system or u''
        self.IsThreePhase = bool(is_three_phase)
        self.IsSwitchboard = bool(is_switchboard)
        self.PhaseLoads = dict(phase_loads or {'A': 0.0, 'B': 0.0, 'C': 0.0})
        self.Unbalance = float(unbalance) if unbalance is not None else 0.0
        self.Circuits = list(circuits or [])
        self.EmptySlots = list(empty_slots or [])
        self.MaxSlots = max_slots
        self.ScheduleViewId = schedule_view_id

        # Determine eligibility
        self.IsSelectable = True
        self.DisabledReason = u''

        if not self.IsThreePhase:
            self.IsSelectable = False
            self.DisabledReason = u'Single-phase panel'
        elif self.IsSwitchboard:
            self.IsSelectable = False
            self.DisabledReason = u'Switchboard (not supported)'
        elif len(self.Circuits) == 0:
            self.IsSelectable = False
            self.DisabledReason = u'No circuits on panel'

        # Badge text
        if not self.IsSelectable:
            self.BadgeText = u'[' + self.DisabledReason + u']'
        elif self.Unbalance <= 10.0:
            self.BadgeText = u'{0:.1f}% [Balanced]'.format(self.Unbalance)
        else:
            self.BadgeText = u'{0:.1f}% Unbalance'.format(self.Unbalance)

    def ToString(self):
        if not self.IsSelectable:
            return u'{0}  ({1})  -- [{2}]'.format(self.Name, self.LevelName, self.DisabledReason)
        return u'{0}  ({1})  -- {2}'.format(self.Name, self.LevelName, self.BadgeText)


class OA_PhaseBalancerWindow(OABaseWindow):
    """WPF window for Panel Phase Balancer."""

    def __init__(self, panel_choices):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_PhaseBalancerWindow, self).__init__()

        self.panel_choices = list(panel_choices or [])
        self._moves_collection = ObservableCollection[CircuitMoveRow]()
        self.UI_moves_grid.ItemsSource = self._moves_collection

        # Return values stashed for script.py
        self.result_action = None
        self.result_panel_choice = None
        self.result_plan = None

        self._populate_panels()

    def _populate_panels(self):
        """Populate the panel selector ComboBox."""
        self.UI_panel_combo.ItemsSource = self.panel_choices

        # Default selection: first selectable panel with unbalance > 10%, or first selectable
        first_unbalanced = None
        first_selectable = None
        for p in self.panel_choices:
            if p.IsSelectable:
                if first_selectable is None:
                    first_selectable = p
                if p.Unbalance > 10.0 and first_unbalanced is None:
                    first_unbalanced = p
                    break

        target = first_unbalanced or first_selectable
        if target is not None:
            self.UI_panel_combo.SelectedItem = target
        elif self.panel_choices:
            self.UI_panel_combo.SelectedIndex = 0

    def _get_target_unbalance(self):
        """Parse target unbalance percentage from textbox."""
        try:
            txt = self.UI_target_unbalance.Text.strip()
            val = float(txt)
            if val < 0.1:
                return 0.1
            if val > 50.0:
                return 50.0
            return val
        except Exception:
            return pb_balance.DEFAULT_TARGET_UNBALANCE

    def _update_calculation(self):
        """Re-run the pure-Python phase balancing plan and update preview."""
        chosen = self.UI_panel_combo.SelectedItem
        if chosen is None or not chosen.IsSelectable:
            self._clear_views()
            if chosen is not None:
                self.UI_status.Text = chosen.DisabledReason
            return

        target_u = self._get_target_unbalance()

        try:
            res = pb_balance.balance_panel(
                circuits=chosen.Circuits,
                empty_slots=chosen.EmptySlots,
                target_unbalance=target_u
            )
        except Exception as ex:
            self.UI_status.Text = u'Error calculating balance: {0}'.format(ex)
            self.UI_btn_apply.IsEnabled = False
            return

        self.result_plan = res

        # Update Before Card
        self.UI_cur_load_a.Text = format_va(res.initial_loads.get('A', 0.0))
        self.UI_cur_load_b.Text = format_va(res.initial_loads.get('B', 0.0))
        self.UI_cur_load_c.Text = format_va(res.initial_loads.get('C', 0.0))
        self.UI_cur_unbalance.Text = u'{0:.1f}%'.format(res.initial_unbalance)

        # Update After Card
        self.UI_proj_load_a.Text = format_va(res.projected_loads.get('A', 0.0))
        self.UI_proj_load_b.Text = format_va(res.projected_loads.get('B', 0.0))
        self.UI_proj_load_c.Text = format_va(res.projected_loads.get('C', 0.0))
        self.UI_proj_unbalance.Text = u'{0:.1f}%'.format(res.projected_unbalance)

        # Populate moves grid
        self._moves_collection.Clear()
        for m in res.moves:
            self._moves_collection.Add(CircuitMoveRow(m))

        exec_count = len(res.executable_moves)
        skip_count = len(res.skipped_moves)
        self.UI_moves_summary.Text = u'{0} move(s) proposed, {1} skipped'.format(exec_count, skip_count)

        # Update status and button
        if res.initial_unbalance <= target_u:
            self.UI_status.Text = u'Panel is already balanced ({0:.1f}% <= {1:.1f}% target). No moves needed.'.format(
                res.initial_unbalance, target_u)
            self.UI_substatus.Text = u''
            self.UI_btn_apply.IsEnabled = False
        elif exec_count == 0:
            if skip_count > 0:
                self.UI_status.Text = u'Cannot balance: ' + pb_balance.NO_FREE_SLOT_MSG
                self.UI_substatus.Text = u'All {0} needed moves skipped because panel lacks a free slot.'.format(skip_count)
            else:
                self.UI_status.Text = u'No moves found that improve phase balance below {0:.1f}%.'.format(target_u)
                self.UI_substatus.Text = u''
            self.UI_btn_apply.IsEnabled = False
        else:
            self.UI_status.Text = u'{0} move(s) will reduce unbalance from {1:.1f}% to {2:.1f}%.'.format(
                exec_count, res.initial_unbalance, res.projected_unbalance)
            if skip_count > 0:
                self.UI_substatus.Text = u'({0} move(s) skipped -- {1})'.format(skip_count, pb_balance.NO_FREE_SLOT_MSG)
            else:
                self.UI_substatus.Text = u'All proposed moves are verified and ready to apply.'
            self.UI_btn_apply.IsEnabled = True

    def _clear_views(self):
        """Clear KPI cards and preview grid."""
        self.UI_cur_load_a.Text = u'-- VA'
        self.UI_cur_load_b.Text = u'-- VA'
        self.UI_cur_load_c.Text = u'-- VA'
        self.UI_cur_unbalance.Text = u'--%'

        self.UI_proj_load_a.Text = u'-- VA'
        self.UI_proj_load_b.Text = u'-- VA'
        self.UI_proj_load_c.Text = u'-- VA'
        self.UI_proj_unbalance.Text = u'--%'

        self._moves_collection.Clear()
        self.UI_moves_summary.Text = u'0 moves proposed'
        self.UI_status.Text = u''
        self.UI_substatus.Text = u''
        self.UI_btn_apply.IsEnabled = False

    # --- Event Handlers ---

    def UIe_panel_selected(self, sender, e):
        """Fires when user selects a panel from ComboBox."""
        self._update_calculation()

    def UIe_target_changed(self, sender, e):
        """Fires when user edits target unbalance textbox."""
        # Will recalculate when user clicks Re-Calculate or on panel change
        pass

    def UIe_btn_recalc(self, sender, e):
        """Recalculate plan with current target unbalance."""
        self._update_calculation()

    def UIe_btn_cancel(self, sender, e):
        """Cancel and close window without applying changes."""
        self.result_action = None
        self.result_panel_choice = None
        self.result_plan = None
        self.Close()

    def UIe_btn_apply(self, sender, e):
        """Confirm selections and stash results for script.py."""
        chosen = self.UI_panel_combo.SelectedItem
        if chosen is None or not chosen.IsSelectable:
            return

        if self.result_plan is None or not self.result_plan.executable_moves:
            return

        self.result_action = 'apply'
        self.result_panel_choice = chosen
        self.Close()
