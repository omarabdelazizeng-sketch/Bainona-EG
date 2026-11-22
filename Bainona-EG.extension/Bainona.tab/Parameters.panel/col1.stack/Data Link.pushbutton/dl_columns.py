# -*- coding: utf-8 -*-
"""Detached column picker. No Revit API calls, including during ShowDialog."""
import os
from pyrevit import script  # Must precede import wpf under pyRevit.
import wpf
import clr
clr.AddReference('System.Data')
from System import Boolean, String, TimeSpan
from System.Data import DataTable
from System.Windows import Visibility
from System.Windows.Threading import DispatcherTimer

from bainona.wpf import OABaseWindow
from bainona import data_link_logic as logic


class ColumnsWindow(OABaseWindow):
    def __init__(self, specs, chosen_ids):
        self._ready = False
        specs = [s for s in specs if logic.column_id(s) != logic.TYPE_COLUMN]
        self.result = None
        wpf.LoadComponent(self, os.path.join(os.path.dirname(__file__), 'ColumnsUI.xaml'))
        OABaseWindow.__init__(self)
        self._table = DataTable()
        for name in ('Id', 'Name', 'OwnerScope'):
            self._table.Columns.Add(name, String)
        self._table.Columns.Add('IsSelected', Boolean)
        ordered = logic.order_specs(specs, chosen_ids)
        chosen = set(chosen_ids)
        ordered += [spec for spec in specs if logic.column_id(spec) not in chosen]
        for spec in ordered:
            self._table.Rows.Add(logic.column_id(spec), spec['name'], spec['owner'].title(),
                                 logic.column_id(spec) in chosen)
        self._items = list(self._table.DefaultView)
        self._timer = DispatcherTimer()
        self._timer.Interval = TimeSpan.FromMilliseconds(250)
        self._timer.Tick += self.UIe_refresh
        self.Closed += self.UIe_closed
        self._ready = True
        self._refresh()

    def _refresh(self):
        query = self.UI_parameter_search.Text.strip().lower()
        visible = [item for item in self._items
                   if query in item['Name'].lower() and
                   (not self.UI_hide_unchecked.IsChecked or item['IsSelected'])]
        self.UI_parameters_list.ItemsSource = visible
        selected = sum(1 for item in visible if item['IsSelected'])
        self.UI_select_all.IsChecked = (None if 0 < selected < len(visible) else bool(visible) and selected == len(visible))
        self.UI_checked_count.Text = '{0} checked'.format(sum(1 for item in self._items if item['IsSelected']))
        self.UI_search_hint.Visibility = Visibility.Collapsed if query else Visibility.Visible

    def UIe_search(self, sender, args):
        if self._ready:
            self._timer.Stop()
            self._timer.Start()

    def UIe_refresh(self, sender, args):
        self._timer.Stop()
        self._refresh()

    def UIe_checked(self, sender, args):
        # Explicitly copy state before rebuilding the list (binding order differs
        # between IronPython/WPF versions). Clicking also selects the move target.
        item = sender.DataContext
        item['IsSelected'] = bool(sender.IsChecked)
        self._refresh()
        self.UI_parameters_list.SelectedItem = item

    def UIe_select_all(self, sender, args):
        for item in list(self.UI_parameters_list.ItemsSource):
            item['IsSelected'] = bool(sender.IsChecked)
        self._refresh()

    def _move(self, delta):
        item = self.UI_parameters_list.SelectedItem
        if item is None:
            return
        index = self._items.index(item)
        target = index + delta
        if 0 <= target < len(self._items):
            self._items[index], self._items[target] = self._items[target], self._items[index]
            self._refresh()
            self.UI_parameters_list.SelectedItem = item
            self.UI_parameters_list.ScrollIntoView(item)

    def UIe_move_up(self, sender, args):
        self._move(-1)

    def UIe_move_down(self, sender, args):
        self._move(1)

    def UIe_ok(self, sender, args):
        self.result = [item['Id'] for item in self._items if item['IsSelected']]
        self.DialogResult = True

    def UIe_cancel(self, sender, args):
        self.Close()

    def UIe_closed(self, sender, args):
        self._timer.Stop()
        self._timer.Tick -= self.UIe_refresh
        self.Closed -= self.UIe_closed
