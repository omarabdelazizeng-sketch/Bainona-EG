# -*- coding: utf-8 -*-
# bec_sheet_ui.py -- Shared sheet-scoped window for Position Crop & Match Title.
# Author: Omar Abdelaziz
#
# One dumb window reused by both tools (precedent: bec_rename_ui in lib/).
# NO Revit writes here -- handlers only stash result_* and close. The launching
# script.py reads result_* after ShowDialog() and calls bec_sheet_engine.

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Windows import MessageBox, MessageBoxButton, Visibility
from System.Collections.ObjectModel import ObservableCollection
from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick

PATH_XAML = os.path.join(os.path.dirname(__file__), 'bec_sheet_ui.xaml')

TOOL_POSITION_CROP = 'position_crop'
TOOL_MATCH_TITLE   = 'match_title'

_TITLES = {
    TOOL_POSITION_CROP: 'Position Crop',
    TOOL_MATCH_TITLE:   'Match Title',
}


# =============================================================================
# DATA CLASS  (plain object; DataGrid reads IsSelected TwoWay, rest read-only)
# =============================================================================

class SheetItem(object):
    def __init__(self, sheet_id, number, name, viewport_count, titleblock_status):
        self.Id               = sheet_id   # ViewSheet id int
        self.SheetNumber      = number
        self.SheetName        = name
        self.Viewports        = viewport_count
        self.TitleBlock       = titleblock_status
        self.IsSelected       = False


# =============================================================================
# WINDOW
# =============================================================================

class OA_SheetToolWindow(OABaseWindow):
    """Shared window for Position Crop and Match Title.

    result_action    : 'apply' / None (cancelled)
    result_op        : 'copy' / 'center' (position crop) / 'match' (match title)
    result_scope     : 'selected' / 'all' / 'refmatch'
    result_reference_id : int / None
    result_selected_ids : list[int]
    result_dx_mm, result_dy_mm : float (center op only)
    """

    def __init__(self, tool, sheet_items):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_SheetToolWindow, self).__init__()   # injects OAStyles + chrome

        self.tool = tool
        self._ui_ready = False

        self.result_action       = None
        self.result_op           = None
        self.result_scope        = 'selected'
        self.result_reference_id = None
        self.result_selected_ids = []
        self.result_dx_mm        = 0.0
        self.result_dy_mm        = 0.0

        self._all_sheets = list(sheet_items)
        self._ref_label_to_id = {}

        self._collection = ObservableCollection[SheetItem]()
        self._rebuild_collection()
        self.UI_sheets_grid.ItemsSource = self._collection
        enable_range_tick(self.UI_sheets_grid, lambda row: row.IsSelected,
                          self._set_sheet_ticks, tick_column=0)

        self._setup_reference_combo()
        self._setup_tool()
        self._refresh_status_label()

        self._ui_ready = True
        self._refresh_enabled()

    # =========================================================================
    # SETUP
    # =========================================================================
    def _setup_tool(self):
        title = _TITLES.get(self.tool, 'Sheet Tool')
        self.UI_title.Text = title
        self.Title = title
        if self.tool == TOOL_MATCH_TITLE:
            # Match Title has a single operation (match) -- hide op + offsets.
            self.UI_op_panel.Visibility     = Visibility.Collapsed
            self.UI_offset_panel.Visibility = Visibility.Collapsed

    def _setup_reference_combo(self):
        for s in self._all_sheets:
            label = u'{0} - {1}'.format(s.SheetNumber, s.SheetName)
            if label in self._ref_label_to_id:
                label = u'{0}  (id {1})'.format(label, s.Id)
            self._ref_label_to_id[label] = s.Id
            self.UI_ref_combo.Items.Add(label)
        if self.UI_ref_combo.Items.Count > 0:
            self.UI_ref_combo.SelectedIndex = 0

    # =========================================================================
    # HELPERS
    # =========================================================================
    def _is_center_op(self):
        return (self.tool == TOOL_POSITION_CROP and
                bool(self.UI_rb_op_center.IsChecked))

    def _refresh_enabled(self):
        if not getattr(self, '_ui_ready', False):
            return
        is_center = self._is_center_op()
        self.UI_offset_panel.IsEnabled = is_center
        self.UI_ref_combo.IsEnabled    = not is_center
        # Reference-match scope only makes sense for reference-based operations.
        self.UI_rb_scope_refmatch.IsEnabled = not is_center
        if is_center and self.UI_rb_scope_refmatch.IsChecked:
            self.UI_rb_scope_all.IsChecked = True

    def _set_sheet_ticks(self, items, value):
        for row in items:
            row.IsSelected = value
        self._rebuild_collection()
        self._refresh_status_label()

    def _rebuild_collection(self):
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

    def _refresh_status_label(self):
        total    = len(self._all_sheets)
        selected = sum(1 for s in self._all_sheets if s.IsSelected)
        self.UI_status_label.Text = '{0} sheet(s) - {1} selected'.format(total, selected)

    def _scope(self):
        if self.UI_rb_scope_all.IsChecked:
            return 'all'
        if self.UI_rb_scope_refmatch.IsChecked:
            return 'refmatch'
        return 'selected'

    # =========================================================================
    # TOOLBAR HANDLERS
    # =========================================================================
    def UIe_op_changed(self, sender, e):
        self._refresh_enabled()

    def UIe_scope_changed(self, sender, e):
        pass

    def UIe_search_changed(self, sender, e):
        self._rebuild_collection()

    def UIe_btn_select_all(self, sender, e):
        self._set_sheet_ticks(list(self._collection), True)

    def UIe_btn_select_none(self, sender, e):
        self._set_sheet_ticks(list(self._collection), False)

    def UIe_row_check_clicked(self, sender, e):
        self._refresh_status_label()

    # =========================================================================
    # ACTION BUTTONS
    # =========================================================================
    def _parse_offset(self, textbox):
        raw = (textbox.Text or '').strip()
        if raw == '':
            return 0.0
        return float(raw)   # ValueError caught by caller

    def UIe_btn_apply(self, sender, e):
        if self.tool == TOOL_MATCH_TITLE:
            op = 'match'
        else:
            op = 'center' if self.UI_rb_op_center.IsChecked else 'copy'

        scope = self._scope()

        # Reference required for reference-based operations.
        reference_id = None
        if op in ('copy', 'match'):
            ref_label = self.UI_ref_combo.SelectedItem
            if ref_label is None:
                MessageBox.Show('Pick a reference sheet first.',
                                self.Title, MessageBoxButton.OK)
                return
            reference_id = self._ref_label_to_id.get(str(ref_label))

        selected_ids = [s.Id for s in self._all_sheets if s.IsSelected]
        if scope == 'selected' and not selected_ids:
            MessageBox.Show('Tick at least one sheet, or choose "All sheets".',
                            self.Title, MessageBoxButton.OK)
            return

        dx_mm = dy_mm = 0.0
        if op == 'center':
            try:
                dx_mm = self._parse_offset(self.UI_txt_dx)
                dy_mm = self._parse_offset(self.UI_txt_dy)
            except ValueError:
                MessageBox.Show('X / Y offset must be numbers (mm).',
                                self.Title, MessageBoxButton.OK)
                return

        self.result_action       = 'apply'
        self.result_op           = op
        self.result_scope        = scope
        self.result_reference_id = reference_id
        self.result_selected_ids = selected_ids
        self.result_dx_mm        = dx_mm
        self.result_dy_mm        = dy_mm
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.Close()
