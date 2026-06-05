# -*- coding: utf-8 -*-
# Title Block Manager -- WPF window class (data collection only, no Revit writes).
# Author: Omar Abdelaziz

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Windows import MessageBox, MessageBoxButton
from System.Collections.ObjectModel import ObservableCollection
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'TitleBlockManagerUI.xaml')

# Placeholder labels shown in the grid. These are never valid swap targets --
# selecting either as a row's Target means "leave this sheet alone".
NONE_LABEL  = u'— none —'   # sheet currently has no title block
MULTI_LABEL = u'Multiple'            # sheet carries more than one title block


# =============================================================================
# DATA CLASS
# =============================================================================
# Plain object with public attributes (no INotifyPropertyChanged -- IronPython's
# INPC is unreliable). The DataGrid reads IsSelected and TargetTitleBlock TwoWay.
# Bulk toolbar actions change these from Python, then _rebuild_collection() forces
# the grid to re-render.

class SheetData(object):
    def __init__(self, sheet_id, number, name, current_tb, available_tbs):
        self.Id                   = sheet_id      # ViewSheet ElementId.IntegerValue
        self.SheetNumber          = number
        self.SheetName            = name
        self.CurrentTitleBlock    = current_tb    # "Family : Type" / NONE / MULTI
        self.TargetTitleBlock     = current_tb    # editable; defaults to current
        self.AvailableTitleBlocks = available_tbs # list[str] for the row combo
        self.IsSelected           = False


# =============================================================================
# WINDOW CLASS
# =============================================================================

class OA_TitleBlockManagerWindow(OABaseWindow):
    """
    Data-collection window. No Revit writes happen here -- the button handlers
    only stash the user's choice into self.result_* and close the window.
    script.py does all actual Revit API calls after ShowDialog() returns.
    """

    def __init__(self, sheet_data_list, tb_name_to_id):
        """
        sheet_data_list : list of SheetData
        tb_name_to_id   : { "Family : Type": ElementId.IntegerValue } for every
                          loaded title block type. Used to resolve a row's
                          Target label back to a symbol id when packing results.
        """
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_TitleBlockManagerWindow, self).__init__()   # injects OAStyles

        # result_action  : 'apply' / None (cancelled)
        # result_changes : { sheet_id_int: target_symbol_id_int }
        self.result_action  = None
        self.result_changes = {}

        self._all_sheets   = list(sheet_data_list)
        self._tb_name_to_id = tb_name_to_id
        self._real_labels  = sorted(tb_name_to_id.keys())

        # ObservableCollection is what the DataGrid binds to
        self._collection = ObservableCollection[SheetData]()
        self._rebuild_collection()
        self.UI_sheets_grid.ItemsSource = self._collection

        self._setup_target_combo()
        self._refresh_status_label()

    # =========================================================================
    # SETUP
    # =========================================================================
    def _setup_target_combo(self):
        """Fill the toolbar 'bulk target' combo with the real title block types."""
        for label in self._real_labels:
            self.UI_target_combo.Items.Add(label)
        if self.UI_target_combo.Items.Count > 0:
            self.UI_target_combo.SelectedIndex = 0

    # =========================================================================
    # HELPERS
    # =========================================================================
    def _refresh_status_label(self):
        total    = len(self._all_sheets)
        selected = sum(1 for item in self._all_sheets if item.IsSelected)
        self.UI_status_label.Text = '{0} sheet(s) - {1} selected'.format(total, selected)

    def _rebuild_collection(self):
        """
        Refills the ObservableCollection from self._all_sheets, honoring the
        current search filter. Call after any change to IsSelected or
        TargetTitleBlock made from code (toolbar buttons) so the grid re-renders.
        """
        try:
            needle = (self.UI_txt_search.Text or '').strip().lower()
        except Exception:
            needle = ''

        self._collection.Clear()
        for item in self._all_sheets:
            if needle:
                hay_num  = (item.SheetNumber or '').lower()
                hay_name = (item.SheetName or '').lower()
                if needle not in hay_num and needle not in hay_name:
                    continue
            self._collection.Add(item)

    def _selected_data(self):
        """Rows targeted by a bulk action: every ticked checkbox, plus any rows
        the user has Ctrl/Shift-highlighted in the grid. Either mechanism works,
        and they combine -- so 'select many sheets and change them all' is one
        click of 'Set target for ticked' regardless of how you selected them."""
        chosen = set()
        result = []
        for item in self._all_sheets:
            if item.IsSelected:
                chosen.add(id(item))
                result.append(item)
        try:
            for item in self.UI_sheets_grid.SelectedItems:
                if id(item) not in chosen:
                    chosen.add(id(item))
                    result.append(item)
        except Exception:
            pass
        return result

    # =========================================================================
    # TOOLBAR HANDLERS
    # =========================================================================
    def UIe_btn_select_all(self, sender, e):
        for item in self._all_sheets:
            item.IsSelected = True
        self._rebuild_collection()
        self._refresh_status_label()

    def UIe_btn_select_none(self, sender, e):
        for item in self._all_sheets:
            item.IsSelected = False
        self._rebuild_collection()
        self._refresh_status_label()

    def UIe_search_changed(self, sender, e):
        self._rebuild_collection()

    def UIe_row_check_clicked(self, sender, e):
        """Keeps the 'X selected' count in sync when a user ticks a row checkbox."""
        self._refresh_status_label()

    def UIe_btn_set_target(self, sender, e):
        """Apply the toolbar's chosen title block to every ticked row's Target."""
        ticked = self._selected_data()
        if not ticked:
            MessageBox.Show(
                'Select at least one sheet first -- tick its checkbox, or '
                'highlight rows with Ctrl/Shift-click.',
                self.Title, MessageBoxButton.OK)
            return
        label = self.UI_target_combo.SelectedItem
        if label is None:
            MessageBox.Show(
                'Pick a title block from the dropdown first.',
                self.Title, MessageBoxButton.OK)
            return
        label = str(label)
        for item in ticked:
            item.TargetTitleBlock = label
        self._rebuild_collection()

    # =========================================================================
    # ACTION BUTTONS
    # =========================================================================
    def UIe_btn_apply(self, sender, e):
        """Pack every row whose Target differs from its Current into result_changes."""
        changes = {}
        for item in self._all_sheets:
            target = item.TargetTitleBlock
            if target == item.CurrentTitleBlock:
                continue
            if target in (NONE_LABEL, MULTI_LABEL):
                continue
            sym_id = self._tb_name_to_id.get(target)
            if sym_id is None:
                continue
            changes[item.Id] = sym_id

        if not changes:
            MessageBox.Show(
                'No changes detected. Set a different Target on at least one '
                'sheet first (use "Set target for ticked" or a row dropdown).',
                self.Title, MessageBoxButton.OK)
            return

        self.result_action  = 'apply'
        self.result_changes = changes
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_action  = None
        self.result_changes = {}
        self.Close()

    # =========================================================================
    # WINDOW CHROME
    # =========================================================================
    # UIe_header_drag, UIe_header_btn_close, UIe_header_btn_minimize,
    # and UIe_header_btn_maximize are inherited from OABaseWindow.
