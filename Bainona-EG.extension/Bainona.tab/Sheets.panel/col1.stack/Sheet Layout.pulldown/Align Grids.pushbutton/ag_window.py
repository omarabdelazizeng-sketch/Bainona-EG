# -*- coding: utf-8 -*-
# Align Grids -- WPF window (view selection only, NO Revit writes).
# Author: Omar Abdelaziz
#
# Dumb window: handlers only stash the user's choice into self.result_* and
# close. script.py does all Revit work after ShowDialog() returns.

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Windows import MessageBox, MessageBoxButton, Visibility
from System.Collections.ObjectModel import ObservableCollection
from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick

PATH_XAML = os.path.join(os.path.dirname(__file__), 'AlignGridsUI.xaml')

ALL_TYPES = u'— all view types —'


# =============================================================================
# DATA CLASS  (plain object -- IronPython INPC is unreliable; DataGrid reads
# IsSelected TwoWay, the rest read-only)
# =============================================================================

class ViewItem(object):
    def __init__(self, view_id, name, view_type):
        self.Id         = view_id      # View id int
        self.ViewName   = name
        self.ViewType   = view_type    # friendly label, e.g. 'Plan' / 'Section'
        self.IsSelected = False


# =============================================================================
# WINDOW
# =============================================================================

class OA_AlignGridsWindow(OABaseWindow):
    """View-scoped selection window for Align Grids.

    result_mode         : 'copy' / 'reach_active' / 'reach_selected' / None
    result_view_ids     : list[int]  -- target/selected views
    result_reference_id : int / None -- reference view (copy mode only)
    result_fallback     : bool       -- crop-mismatch reach-the-crop fallback
    """

    def __init__(self, view_items):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_AlignGridsWindow, self).__init__()   # injects OAStyles + chrome

        self.result_mode         = None
        self.result_view_ids     = []
        self.result_reference_id = None
        self.result_fallback     = True

        self._all_views = list(view_items)
        self._ref_label_to_id = {}
        self._ui_ready = False

        self._collection = ObservableCollection[ViewItem]()
        self._rebuild_collection()
        self.UI_views_grid.ItemsSource = self._collection
        enable_range_tick(self.UI_views_grid, lambda row: row.IsSelected,
                          self._set_view_ticks, tick_column=0)

        self._setup_filter_combo()
        self._setup_reference_combo()
        self._refresh_status_label()

        # Copy mode is the primary/default mode (radio IsChecked set in XAML).
        self._ui_ready = True
        self._apply_mode_visibility()

    # =========================================================================
    # SETUP
    # =========================================================================
    def _setup_filter_combo(self):
        types = sorted(set(v.ViewType for v in self._all_views))
        self.UI_filter_combo.Items.Add(ALL_TYPES)
        for t in types:
            self.UI_filter_combo.Items.Add(t)
        self.UI_filter_combo.SelectedIndex = 0

    def _setup_reference_combo(self):
        for v in self._all_views:
            label = u'{0}  [{1}]'.format(v.ViewName, v.ViewType)
            if label in self._ref_label_to_id:
                label = u'{0}  (id {1})'.format(label, v.Id)
            self._ref_label_to_id[label] = v.Id
            self.UI_ref_combo.Items.Add(label)
        if self.UI_ref_combo.Items.Count > 0:
            self.UI_ref_combo.SelectedIndex = 0

    # =========================================================================
    # HELPERS
    # =========================================================================
    def _current_filter(self):
        sel = self.UI_filter_combo.SelectedItem
        if sel is None or str(sel) == ALL_TYPES:
            return None
        return str(sel)

    def _visible_items(self):
        ftype = self._current_filter()
        if ftype is None:
            return list(self._all_views)
        return [v for v in self._all_views if v.ViewType == ftype]

    def _set_view_ticks(self, items, value):
        for row in items:
            row.IsSelected = value
        self._rebuild_collection()
        self._refresh_status_label()

    def _rebuild_collection(self):
        """Refill the grid honoring the type filter. Call after any code-side
        IsSelected change (toolbar buttons) so the grid re-renders."""
        ftype = self._current_filter()
        self._collection.Clear()
        for item in self._all_views:
            if ftype is not None and item.ViewType != ftype:
                continue
            self._collection.Add(item)

    def _refresh_status_label(self):
        total    = len(self._all_views)
        selected = sum(1 for v in self._all_views if v.IsSelected)
        self.UI_status_label.Text = '{0} view(s) - {1} selected'.format(total, selected)

    def _is_copy_mode(self):
        return bool(self.UI_rb_copy.IsChecked)

    def _apply_mode_visibility(self):
        """Show the reference picker + copy button in copy mode; the active /
        selected reach-the-crop buttons in reach mode."""
        if not getattr(self, '_ui_ready', False):
            return    # Checked fires during LoadComponent, before init finishes
        copy = self._is_copy_mode()
        vis_copy  = Visibility.Visible if copy else Visibility.Collapsed
        vis_reach = Visibility.Collapsed if copy else Visibility.Visible
        self.UI_copy_panel.Visibility   = vis_copy
        self.UI_btn_copy.Visibility     = vis_copy
        self.UI_btn_active.Visibility   = vis_reach
        self.UI_btn_selected.Visibility = vis_reach

    # =========================================================================
    # TOOLBAR HANDLERS
    # =========================================================================
    def UIe_mode_changed(self, sender, e):
        self._apply_mode_visibility()

    def UIe_filter_changed(self, sender, e):
        self._rebuild_collection()

    def UIe_btn_select_all(self, sender, e):
        self._set_view_ticks(self._visible_items(), True)

    def UIe_btn_select_none(self, sender, e):
        self._set_view_ticks(self._visible_items(), False)

    def UIe_row_check_clicked(self, sender, e):
        self._refresh_status_label()

    # =========================================================================
    # ACTION BUTTONS
    # =========================================================================
    def UIe_btn_active(self, sender, e):
        # Reach-the-crop on the active view.
        self.result_mode     = 'reach_active'
        self.result_view_ids = []
        self.Close()

    def UIe_btn_selected(self, sender, e):
        # Reach-the-crop on the ticked views.
        ids = [v.Id for v in self._all_views if v.IsSelected]
        if not ids:
            MessageBox.Show(
                'Tick at least one view first, or use "Run on Active View".',
                self.Title, MessageBoxButton.OK)
            return
        self.result_mode     = 'reach_selected'
        self.result_view_ids = ids
        self.Close()

    def UIe_btn_copy(self, sender, e):
        # Copy grid extents from the chosen reference view to the ticked targets.
        ref_label = self.UI_ref_combo.SelectedItem
        if ref_label is None:
            MessageBox.Show(
                'Pick a reference view first.', self.Title, MessageBoxButton.OK)
            return
        ref_id = self._ref_label_to_id.get(str(ref_label))
        target_ids = [v.Id for v in self._all_views
                      if v.IsSelected and v.Id != ref_id]
        if not target_ids:
            MessageBox.Show(
                'Tick at least one target view (other than the reference).',
                self.Title, MessageBoxButton.OK)
            return
        self.result_mode         = 'copy'
        self.result_reference_id = ref_id
        self.result_view_ids     = target_ids
        self.result_fallback     = bool(self.UI_chk_fallback.IsChecked)
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_mode     = None
        self.result_view_ids = []
        self.Close()
