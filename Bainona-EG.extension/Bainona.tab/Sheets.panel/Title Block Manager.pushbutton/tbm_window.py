# -*- coding: utf-8 -*-
# Title Block Manager -- WPF window class (data collection only, no Revit writes).
# Author: Omar Abdelaziz

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System import Action
from System.Windows import MessageBox, MessageBoxButton
from System.Windows.Threading import DispatcherPriority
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
# Bulk edits change these from Python, then the grid is refreshed in place.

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

    Multi-edit model (Excel-style):
      * Highlight a range of rows (click, then Shift/Ctrl-click).
      * Tick ONE checkbox in that range -> every highlighted row is ticked.
      * Change ONE row's Target dropdown -> every highlighted row retargets.
    The trick: the highlighted selection collapses to a single row the instant
    you click a checkbox/combo, so we snapshot the selection on mouse-DOWN
    (PreviewMouseLeftButtonDown, which tunnels before the grid changes
    selection) and cascade the edit across that snapshot.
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

        self._all_sheets    = list(sheet_data_list)
        self._tb_name_to_id = tb_name_to_id

        # Selection snapshot captured on mouse-down (list of SheetData), and a
        # guard that ignores combo SelectionChanged raised by programmatic
        # refreshes rather than by the user.
        self._snapshot = []
        self._suppress = False

        # ObservableCollection is what the DataGrid binds to
        self._collection = ObservableCollection[SheetData]()
        self._apply_filter()
        self.UI_sheets_grid.ItemsSource = self._collection
        self._refresh_status_label()

        # Suppress the burst of SelectionChanged events fired while the row
        # combos are first generated.
        self._suppress_then_clear()

    # =========================================================================
    # COMBO-EVENT GUARD
    # =========================================================================
    def _suppress_then_clear(self):
        """Ignore combo SelectionChanged until the current render pass settles.
        Generated-container events fire at a higher priority than Background, so
        clearing the flag at Background priority lets them all pass first."""
        self._suppress = True
        try:
            self.Dispatcher.BeginInvoke(Action(self._clear_suppress),
                                        DispatcherPriority.Background)
        except Exception:
            self._suppress = False

    def _clear_suppress(self):
        self._suppress = False

    # =========================================================================
    # GRID REFRESH
    # =========================================================================
    def _apply_filter(self):
        """(Re)fill the ObservableCollection from self._all_sheets honoring the
        search box. Used on search and on first load (changes which rows show)."""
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

    def _rebuild_collection(self):
        """Re-filter the visible rows (search / select-all-none)."""
        self._suppress = True
        self._apply_filter()
        self._suppress_then_clear()

    def _refresh_in_place(self):
        """Re-read every row's bindings (checkboxes + Target combos) from the
        plain SheetData objects WITHOUT clearing the collection, so the scroll
        position is preserved. Used after a cascade edit."""
        self._suppress = True
        try:
            self.UI_sheets_grid.CommitEdit()
        except Exception:
            pass
        try:
            self.UI_sheets_grid.Items.Refresh()
        except Exception:
            self._apply_filter()
        self._suppress_then_clear()

    # =========================================================================
    # SELECTION SNAPSHOT  (captured on mouse-down, before it collapses)
    # =========================================================================
    def _grid_selection(self):
        out = []
        try:
            for it in self.UI_sheets_grid.SelectedItems:
                out.append(it)
        except Exception:
            pass
        return out

    def UIe_snapshot_selection(self, sender, e):
        """Wired to PreviewMouseLeftButtonDown on both the checkbox and the
        Target combo. Records the rows highlighted at the moment of the click,
        BEFORE the click collapses the selection to a single row.

        For a combo, only the click that OPENS it counts -- clicking an item
        inside the already-open dropdown would otherwise overwrite the good
        snapshot with the collapsed single-row selection."""
        try:
            if getattr(sender, 'IsDropDownOpen', False):
                return
        except Exception:
            pass
        self._snapshot = self._grid_selection()

    def _cascade_rows(self, clicked):
        """The rows a single edit should apply to: the highlighted snapshot,
        plus the clicked row itself. Falls back to just the clicked row when
        nothing was highlighted."""
        rows = list(self._snapshot)
        seen = set(id(r) for r in rows)
        if clicked is not None and id(clicked) not in seen:
            rows.append(clicked)
        if not rows and clicked is not None:
            rows = [clicked]
        self._snapshot = []
        return rows

    # =========================================================================
    # ROW EDIT HANDLERS  (the multi-edit cascade)
    # =========================================================================
    def UIe_row_check_clicked(self, sender, e):
        """One checkbox click ticks/unticks every highlighted row to match."""
        clicked = sender.DataContext
        try:
            new_state = bool(sender.IsChecked)
        except Exception:
            new_state = True
        rows = self._cascade_rows(clicked)
        for it in rows:
            it.IsSelected = new_state
        if len(rows) > 1:
            self._refresh_in_place()
        self._refresh_status_label()

    def UIe_target_changed(self, sender, e):
        """One Target dropdown change retargets every highlighted row to match."""
        if self._suppress:
            return
        clicked = sender.DataContext
        value   = sender.SelectedItem
        if clicked is None or value is None:
            return
        value = str(value)
        rows = self._cascade_rows(clicked)
        for it in rows:
            it.TargetTitleBlock = value
        # The clicked row already shows the new value via its own TwoWay bind;
        # only re-read the others when the edit actually cascaded.
        if len(rows) > 1:
            self._refresh_in_place()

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

    # =========================================================================
    # HELPERS
    # =========================================================================
    def _refresh_status_label(self):
        total    = len(self._all_sheets)
        selected = sum(1 for item in self._all_sheets if item.IsSelected)
        self.UI_status_label.Text = '{0} sheet(s) - {1} selected'.format(total, selected)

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
                'No changes detected. Highlight one or more sheets, then pick a '
                'different title block in the Target column to change them all.',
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
