# -*- coding: utf-8 -*-
"""Sheet Studio -- Preview changes dialog. Detached: no Revit access.

Lists every staged change (before -> after) with one tick each. Blocked changes
are unticked and cannot be ticked; a title block change on a sheet with several
title blocks starts unticked: ticking it is the explicit "change all" confirm.
The window turns the ticked keys into one ('apply', ...) request.
"""
import os

from pyrevit import script  # noqa: F401 -- must precede wpf
import wpf
import clr
clr.AddReference('PresentationFramework')
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import RoutedEventHandler, Visibility
from System.Windows.Controls.Primitives import ToggleButton

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.sheet_studio_logic import counted

HERE = os.path.dirname(__file__)


class PreviewRow(object):
    def __init__(self, item):
        self.key = item['key']
        self.Number = item['number']
        self.Name = item['name']
        self.Field = item['field']
        self.Current = item['current']
        self.New = item['new']
        self.Status = item['status']
        self.Kind = item['kind']  # change | confirm | blocked
        self.CanSelect = item['kind'] != 'blocked'
        self.IsSelected = item['kind'] == 'change'


class PreviewChangesDialog(OABaseWindow):
    def __init__(self, items, owner):
        self.result_keys = None
        self._rows = [PreviewRow(item) for item in items]
        wpf.LoadComponent(self, os.path.join(HERE, 'PreviewChangesUI.xaml'))
        OABaseWindow.__init__(self)
        self.Owner = owner
        grid = self.UI_preview_grid
        self._collection = ObservableCollection[PreviewRow]()
        for row in self._rows:
            self._collection.Add(row)
        grid.ItemsSource = self._collection
        self._tick_delegate = RoutedEventHandler(self.UIe_row_tick)
        grid.AddHandler(ToggleButton.ClickEvent, self._tick_delegate)
        enable_range_tick(grid, is_ticked=lambda row: row.IsSelected, set_ticked=self._set_ticks,
                          can_tick=lambda row: row.CanSelect, after=self._update, tick_column=0)
        kinds = [row.Kind for row in self._rows]
        self.UI_pill_changes.Text = counted(kinds.count('change'), 'change')
        self.UI_pill_confirm.Text = u'{0} to confirm'.format(kinds.count('confirm'))
        self.UI_pill_blocked.Text = u'{0} blocked'.format(kinds.count('blocked'))
        self.UI_pill_confirm_box.Visibility = Visibility.Visible if 'confirm' in kinds else Visibility.Collapsed
        self.UI_pill_blocked_box.Visibility = Visibility.Visible if 'blocked' in kinds else Visibility.Collapsed
        self.Closed += self.UIe_closed
        self._update()

    def _set_ticks(self, rows, value):
        for row in rows:
            if row.CanSelect:
                row.IsSelected = bool(value)
        self.UI_preview_grid.Items.Refresh()

    def UIe_row_tick(self, sender, args):
        # The TwoWay binding already wrote IsSelected; only the count changes.
        self._update()

    def _ticked(self):
        return [row for row in self._rows if row.IsSelected and row.CanSelect]

    def _update(self):
        count = len(self._ticked())
        self.UI_btn_apply.Content = u'Apply {0}'.format(counted(count, 'change'))
        self.UI_btn_apply.IsEnabled = count > 0

    def UIe_btn_apply(self, sender, args):
        keys = [row.key for row in self._ticked()]
        if keys:
            self.result_keys = keys
            self.Close()

    def UIe_btn_cancel(self, sender, args):
        self.Close()

    def UIe_closed(self, sender, args):
        self.Closed -= self.UIe_closed
        self.UI_preview_grid.RemoveHandler(ToggleButton.ClickEvent, self._tick_delegate)
