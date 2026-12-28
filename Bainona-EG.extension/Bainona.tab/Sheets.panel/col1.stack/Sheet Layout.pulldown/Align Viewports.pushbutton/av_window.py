# -*- coding: utf-8 -*-
# av_window.py -- WPF modal window for Align Viewports.
# Author: Omar Abdelaziz
#
# Part of the Bainona-EG pyRevit extension.
# Modal WPF window deriving from OABaseWindow (Field Atlas Blue theme).
# NO Revit writes here -- handlers only stash result_* and close.
# script.py reads result_* after ShowDialog() returns and executes Revit transactions.
# Inline messages only -- no modal popups.

from __future__ import division
import os
import clr

clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

from pyrevit import script as pyscript  # noqa: F401  (house rule: before import wpf)
import wpf

from System.Collections.ObjectModel import ObservableCollection
from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.align_viewports_logic import (
    compute_target_sheet_center,
    calculate_move_distance_mm,
    check_eligibility,
    is_view_type_eligible,
)

PATH_XAML = os.path.join(os.path.dirname(__file__), 'AlignViewportsUI.xaml')


# =============================================================================
# DATA ROW (Plain Python object for DataGrid row binding)
# =============================================================================

class TargetSheetRow(object):
    """Represents a target sheet row in the alignment preview grid."""

    def __init__(self, sheet_info, available_viewports):
        self.SheetId = sheet_info['sheet_id']
        self.SheetNumber = sheet_info.get('sheet_number', '') or ''
        self.SheetName = sheet_info.get('sheet_name', '') or ''
        self.SheetDisplay = self.SheetNumber
        self.AllViewports = list(available_viewports)

        self.AvailableViewportLabels = []
        self._vp_by_label = {}
        for vp in self.AllViewports:
            lbl = u'{0} ({1}, 1:{2})'.format(vp['view_name'], vp['view_type'], vp['scale'])
            self.AvailableViewportLabels.append(lbl)
            self._vp_by_label[lbl] = vp

        if not self.AvailableViewportLabels:
            none_lbl = u'(no viewports)'
            self.AvailableViewportLabels.append(none_lbl)
            self._vp_by_label[none_lbl] = None

        self.SelectedViewportLabel = self.AvailableViewportLabels[0]
        self.SelectedViewport = self._vp_by_label.get(self.SelectedViewportLabel)

        self.ViewType = self.SelectedViewport['view_type'] if self.SelectedViewport else '—'
        self.ScaleDisplay = '1:{0}'.format(self.SelectedViewport['scale']) if self.SelectedViewport else '—'
        self.MoveDisplay = '—'
        self.StatusDisplay = 'Pending'
        self.IsEligible = False
        self.MoveDistanceMm = 0.0
        self.IsSelected = False

    def select_viewport_by_label(self, label):
        if label in self._vp_by_label:
            self.SelectedViewportLabel = label
            self.SelectedViewport = self._vp_by_label[label]
            self.ViewType = self.SelectedViewport['view_type'] if self.SelectedViewport else '—'
            self.ScaleDisplay = '1:{0}'.format(self.SelectedViewport['scale']) if self.SelectedViewport else '—'


# =============================================================================
# WINDOW
# =============================================================================

class OA_AlignViewportsWindow(OABaseWindow):
    """Modal selection and alignment preview window for Align Viewports."""

    def __init__(self, sheets_data, initial_ref_sheet_id=None):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_AlignViewportsWindow, self).__init__()

        self._ui_ready = False
        self._all_sheets = list(sheets_data)
        self._initial_ref_sheet_id = initial_ref_sheet_id

        # Results stashed for script.py
        self.result_action = None
        self.result_ref_sheet_id = None
        self.result_ref_vp_id = None
        self.result_ref_view_id = None
        self.result_ref_vp_data = None
        self.result_crop_option = 'none'  # 'none' | 'scope_box' | 'crop_box'
        self.result_match_title = False
        self.result_targets = []

        # Internal state
        self._sheet_by_id = dict((s['sheet_id'], s) for s in self._all_sheets)
        self._ref_combo_items = []
        self._all_rows = []
        self._collection = ObservableCollection[TargetSheetRow]()
        self.UI_grid.ItemsSource = self._collection
        enable_range_tick(self.UI_grid, lambda row: row.IsSelected,
                          self._set_view_ticks, can_tick=lambda row: row.IsEligible, tick_column=0)

        # Initialize UI controls
        self._init_reference_combos()
        self._ui_ready = True

        self._on_ref_selection_changed()

    # =========================================================================
    # SETUP & REFERENCE HANDLING
    # =========================================================================

    def _init_reference_combos(self):
        """Populate reference sheets ComboBox."""
        self.UI_ref_sheet_combo.Items.Clear()
        self._ref_combo_items = []

        default_idx = 0
        for idx, s in enumerate(self._all_sheets):
            eligible_vps = [v for v in s['viewports'] if is_view_type_eligible(v['view_type'])]
            label = u'{0} - {1}'.format(s['sheet_number'], s['sheet_name'])
            if eligible_vps:
                label += u'  ({0} plan{1})'.format(len(eligible_vps), 's' if len(eligible_vps) > 1 else '')
            self._ref_combo_items.append((label, s['sheet_id']))
            self.UI_ref_sheet_combo.Items.Add(label)

            if self._initial_ref_sheet_id is not None and s['sheet_id'] == self._initial_ref_sheet_id:
                default_idx = idx

        if self.UI_ref_sheet_combo.Items.Count > 0:
            self.UI_ref_sheet_combo.SelectedIndex = default_idx

    def _get_current_ref_sheet(self):
        idx = self.UI_ref_sheet_combo.SelectedIndex
        if 0 <= idx < len(self._ref_combo_items):
            sheet_id = self._ref_combo_items[idx][1]
            return self._sheet_by_id.get(sheet_id)
        return None

    def _get_current_ref_vp(self):
        ref_sheet = self._get_current_ref_sheet()
        if not ref_sheet:
            return None
        vps = ref_sheet['viewports']
        idx = self.UI_ref_vp_combo.SelectedIndex
        if 0 <= idx < len(vps):
            return vps[idx]
        return None

    def _update_ref_viewport_combo(self):
        """Repopulate the reference viewport ComboBox when the reference sheet changes."""
        ref_sheet = self._get_current_ref_sheet()
        self.UI_ref_vp_combo.Items.Clear()

        if not ref_sheet or not ref_sheet['viewports']:
            self.UI_ref_vp_combo.Items.Add(u'(no viewports on sheet)')
            self.UI_ref_vp_combo.SelectedIndex = 0
            self.UI_ref_info.Text = u'No viewports on reference sheet'
            return

        eligible_indices = []
        for idx, vp in enumerate(ref_sheet['viewports']):
            lbl = u'{0} ({1})'.format(vp['view_name'], vp['view_type'])
            if not is_view_type_eligible(vp['view_type']):
                lbl += u' [ineligible type]'
            else:
                eligible_indices.append(idx)
            self.UI_ref_vp_combo.Items.Add(lbl)

        # Select first eligible viewport, or first viewport
        if eligible_indices:
            self.UI_ref_vp_combo.SelectedIndex = eligible_indices[0]
        else:
            self.UI_ref_vp_combo.SelectedIndex = 0

    def _update_ref_info(self):
        """Update info text and scope box option based on selected reference viewport."""
        ref_vp = self._get_current_ref_vp()
        if not ref_vp:
            self.UI_ref_info.Text = u'No viewport selected'
            self.UI_cbi_scope_box.IsEnabled = False
            return

        is_eligible = is_view_type_eligible(ref_vp['view_type'])
        sb_name = ref_vp.get('scope_box_name') or ''
        has_sb = bool(ref_vp.get('has_scope_box') and sb_name)

        info_parts = [
            u'Scale: 1:{0}'.format(ref_vp['scale']),
            ref_vp['view_type'],
        ]
        if has_sb:
            info_parts.append(u'Scope box: {0}'.format(sb_name))
        elif not ref_vp.get('crop_active', False):
            info_parts.append(u'Crop inactive')

        if not is_eligible:
            info_parts.append(u'[UNSUPPORTED TYPE]')

        self.UI_ref_info.Text = u' · '.join(info_parts)

        # Scope box crop copy option enabled only if reference view has a scope box
        self.UI_cbi_scope_box.IsEnabled = has_sb
        if not has_sb and self.UI_combo_crop_option.SelectedIndex == 1:
            self.UI_combo_crop_option.SelectedIndex = 0

    # =========================================================================
    # RECALCULATE TARGETS & PREVIEWS
    # =========================================================================

    def _on_ref_selection_changed(self):
        if not self._ui_ready:
            return
        self._show_msg('')
        self._update_ref_info()
        self._rebuild_rows_for_new_reference()

    def _rebuild_rows_for_new_reference(self):
        """Rebuild target sheet rows when reference changes."""
        ref_sheet = self._get_current_ref_sheet()
        ref_vp = self._get_current_ref_vp()

        ref_sheet_id = ref_sheet['sheet_id'] if ref_sheet else None
        self._all_rows = []

        if not ref_sheet or not ref_vp:
            self._collection.Clear()
            self._update_status_bar()
            return

        ref_is_eligible = is_view_type_eligible(ref_vp['view_type'])

        for s in self._all_sheets:
            if s['sheet_id'] == ref_sheet_id:
                continue  # Skip reference sheet itself

            row = TargetSheetRow(s, s['viewports'])

            # Default viewport selection: choose matching view type and scale if possible
            if row.AllViewports and ref_is_eligible:
                best_label = None
                # Priority 1: exact view type and scale match
                for lbl, vp in row._vp_by_label.items():
                    if vp and vp['view_type'] == ref_vp['view_type'] and vp['scale'] == ref_vp['scale']:
                        best_label = lbl
                        break
                # Priority 2: any eligible view type and scale match
                if not best_label:
                    for lbl, vp in row._vp_by_label.items():
                        if vp and is_view_type_eligible(vp['view_type']) and vp['scale'] == ref_vp['scale']:
                            best_label = lbl
                            break
                # Priority 3: any eligible view type
                if not best_label:
                    for lbl, vp in row._vp_by_label.items():
                        if vp and is_view_type_eligible(vp['view_type']):
                            best_label = lbl
                            break
                if best_label:
                    row.select_viewport_by_label(best_label)

            self._evaluate_row(row, ref_vp)
            self._all_rows.append(row)

        self._rebuild_collection()
        self._update_status_bar()

    def _evaluate_row(self, row, ref_vp):
        """Compute eligibility, move distance, and status text for a single row."""
        if not ref_vp or not is_view_type_eligible(ref_vp['view_type']):
            row.IsEligible = False
            row.MoveDisplay = u'—'
            row.StatusDisplay = u'Reference view ineligible'
            row.IsSelected = False
            return

        target_vp = row.SelectedViewport
        if not target_vp:
            row.IsEligible = False
            row.MoveDisplay = u'—'
            row.StatusDisplay = u'No viewports on sheet'
            row.IsSelected = False
            return

        ok, reason = check_eligibility(ref_vp, target_vp)
        if not ok:
            row.IsEligible = False
            row.MoveDisplay = u'—'
            row.StatusDisplay = reason
            row.IsSelected = False
            return

        # Eligible -- compute target sheet position
        try:
            ref_sheet_anchor = ref_vp['sheet_center']
            ref_model_center = ref_vp['model_center']
            target_model_center = target_vp['model_center']
            scale = target_vp['scale']
            view_angle = target_vp['view_angle']

            new_sheet_center = compute_target_sheet_center(
                ref_sheet_anchor, ref_model_center, target_model_center,
                scale, view_angle
            )
            move_mm = calculate_move_distance_mm(target_vp['sheet_center'], new_sheet_center)

            row.IsEligible = True
            row.MoveDistanceMm = move_mm
            row.MoveDisplay = u'{0:.1f} mm'.format(move_mm)

            if move_mm <= 0.05:
                row.StatusDisplay = u'Ready (already aligned)'
            else:
                row.StatusDisplay = u'Ready'
            row.IsSelected = True  # Default tick all eligible
        except Exception as ex:
            row.IsEligible = False
            row.MoveDisplay = u'—'
            row.StatusDisplay = u'Error: {0}'.format(str(ex))
            row.IsSelected = False

    def _set_view_ticks(self, items, value):
        for row in items:
            row.IsSelected = value
        self._rebuild_collection()
        self._update_status_bar()

    def _rebuild_collection(self):
        """Filter _all_rows into the ObservableCollection."""
        search = (self.UI_txt_search.Text or '').strip().lower()
        only_eligible = bool(self.UI_chk_only_eligible.IsChecked)

        self._collection.Clear()
        for row in self._all_rows:
            if only_eligible and not row.IsEligible:
                continue
            if search:
                haystack = u'{0} {1} {2}'.format(
                    row.SheetNumber, row.SheetName, row.SelectedViewportLabel
                ).lower()
                if search not in haystack:
                    continue
            self._collection.Add(row)

    def _update_status_bar(self):
        """Update summary label in the footer."""
        total = len(self._all_rows)
        selected = len([r for r in self._all_rows if r.IsSelected])
        eligible_sel = len([r for r in self._all_rows if r.IsSelected and r.IsEligible])

        ref_vp = self._get_current_ref_vp()
        ref_ok = bool(ref_vp and is_view_type_eligible(ref_vp['view_type']))

        if not ref_ok:
            self.UI_lbl_status.Text = u'Select an eligible reference view first.'
            self.UI_btn_align.IsEnabled = False
            return

        self.UI_lbl_status.Text = (
            u'{0} sheets selected ({1} ready to align) · {2} target sheets'.format(
                selected, eligible_sel, total
            )
        )
        self.UI_btn_align.IsEnabled = eligible_sel > 0

    def _show_msg(self, msg):
        self.UI_inline_msg.Text = msg or ''

    # =========================================================================
    # EVENT HANDLERS
    # =========================================================================

    def UIe_ref_sheet_changed(self, sender, e):
        if not self._ui_ready:
            return
        self._update_ref_viewport_combo()
        self._on_ref_selection_changed()

    def UIe_ref_vp_changed(self, sender, e):
        if not self._ui_ready:
            return
        self._on_ref_selection_changed()

    def UIe_crop_option_changed(self, sender, e):
        pass

    def UIe_options_changed(self, sender, e):
        pass

    def UIe_btn_select_all(self, sender, e):
        self._show_msg('')
        self._set_view_ticks([row for row in self._collection if row.IsEligible], True)

    def UIe_btn_select_none(self, sender, e):
        self._show_msg('')
        self._set_view_ticks(self._all_rows, False)

    def UIe_filter_changed(self, sender, e):
        if not self._ui_ready:
            return
        self._rebuild_collection()
        self._update_status_bar()

    def UIe_search_changed(self, sender, e):
        if not self._ui_ready:
            return
        self._rebuild_collection()
        self._update_status_bar()

    def UIe_grid_viewport_changed(self, sender, e):
        """When user changes the target viewport ComboBox in a row."""
        if not self._ui_ready:
            return
        # Find which row was changed
        ref_vp = self._get_current_ref_vp()
        for row in self._all_rows:
            row.select_viewport_by_label(row.SelectedViewportLabel)
            self._evaluate_row(row, ref_vp)
        self._rebuild_collection()
        self._update_status_bar()

    # =========================================================================
    # ACTION BUTTONS
    # =========================================================================

    def UIe_btn_align(self, sender, e):
        """Stash choices and close."""
        self._show_msg('')
        ref_sheet = self._get_current_ref_sheet()
        ref_vp = self._get_current_ref_vp()

        if not ref_sheet or not ref_vp:
            self._show_msg('Please select a valid reference sheet and viewport.')
            return

        if not is_view_type_eligible(ref_vp['view_type']):
            self._show_msg('Reference viewport must be a Plan, Ceiling, Area, or Structural Plan.')
            return

        targets_to_align = [r for r in self._all_rows if r.IsSelected and r.IsEligible]
        if not targets_to_align:
            self._show_msg('No eligible target sheets selected to align.')
            return

        crop_idx = self.UI_combo_crop_option.SelectedIndex
        if crop_idx == 1:
            crop_mode = 'scope_box'
        elif crop_idx == 2:
            crop_mode = 'crop_box'
        else:
            crop_mode = 'none'

        match_title = bool(self.UI_chk_match_title.IsChecked)

        # Build payload for script.py
        self.result_action = 'align'
        self.result_ref_sheet_id = ref_sheet['sheet_id']
        self.result_ref_vp_id = ref_vp['vp_id']
        self.result_ref_view_id = ref_vp['view_id']
        self.result_ref_vp_data = ref_vp
        self.result_crop_option = crop_mode
        self.result_match_title = match_title
        self.result_targets = []

        for r in targets_to_align:
            vp = r.SelectedViewport
            self.result_targets.append({
                'sheet_id': r.SheetId,
                'sheet_number': r.SheetNumber,
                'sheet_name': r.SheetName,
                'vp_id': vp['vp_id'],
                'view_id': vp['view_id'],
                'view_name': vp['view_name'],
                'view_type': vp['view_type'],
                'scale': vp['scale'],
                'expected_move_mm': r.MoveDistanceMm,
                'model_center': vp['model_center'],
                'sheet_center': vp['sheet_center'],
                'view_angle': vp['view_angle'],
            })

        self.Close()

    def UIe_btn_close(self, sender, e):
        self.result_action = None
        self.Close()
