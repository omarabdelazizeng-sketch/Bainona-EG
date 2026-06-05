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
from System.Windows import MessageBox, MessageBoxButton
from System.Collections.ObjectModel import ObservableCollection
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'AlignGridsUI.xaml')

ALL_TYPES = u'— all view types —'


# =============================================================================
# DATA CLASS  (plain object -- IronPython INPC is unreliable; DataGrid reads
# IsSelected TwoWay, the rest read-only)
# =============================================================================

class ViewItem(object):
    def __init__(self, view_id, name, view_type):
        self.Id         = view_id      # View ElementId.IntegerValue
        self.ViewName   = name
        self.ViewType   = view_type    # friendly label, e.g. 'Plan' / 'Section'
        self.IsSelected = False


# =============================================================================
# WINDOW
# =============================================================================

class OA_AlignGridsWindow(OABaseWindow):
    """View-scoped selection window for Align Grids.

    result_mode     : 'active' / 'selected' / None (cancelled)
    result_view_ids : list[int]  (only meaningful for 'selected')
    """

    def __init__(self, view_items):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_AlignGridsWindow, self).__init__()   # injects OAStyles + chrome

        self.result_mode     = None
        self.result_view_ids = []

        self._all_views = list(view_items)

        self._collection = ObservableCollection[ViewItem]()
        self._rebuild_collection()
        self.UI_views_grid.ItemsSource = self._collection

        self._setup_filter_combo()
        self._refresh_status_label()

    # =========================================================================
    # SETUP
    # =========================================================================
    def _setup_filter_combo(self):
        types = sorted(set(v.ViewType for v in self._all_views))
        self.UI_filter_combo.Items.Add(ALL_TYPES)
        for t in types:
            self.UI_filter_combo.Items.Add(t)
        self.UI_filter_combo.SelectedIndex = 0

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

    # =========================================================================
    # TOOLBAR HANDLERS
    # =========================================================================
    def UIe_filter_changed(self, sender, e):
        self._rebuild_collection()

    def UIe_btn_select_all(self, sender, e):
        for item in self._visible_items():
            item.IsSelected = True
        self._rebuild_collection()
        self._refresh_status_label()

    def UIe_btn_select_none(self, sender, e):
        for item in self._visible_items():
            item.IsSelected = False
        self._rebuild_collection()
        self._refresh_status_label()

    def UIe_row_check_clicked(self, sender, e):
        self._refresh_status_label()

    # =========================================================================
    # ACTION BUTTONS
    # =========================================================================
    def UIe_btn_active(self, sender, e):
        self.result_mode     = 'active'
        self.result_view_ids = []
        self.Close()

    def UIe_btn_selected(self, sender, e):
        ids = [v.Id for v in self._all_views if v.IsSelected]
        if not ids:
            MessageBox.Show(
                'Tick at least one view first, or use "Run on Active View".',
                self.Title, MessageBoxButton.OK)
            return
        self.result_mode     = 'selected'
        self.result_view_ids = ids
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_mode     = None
        self.result_view_ids = []
        self.Close()
