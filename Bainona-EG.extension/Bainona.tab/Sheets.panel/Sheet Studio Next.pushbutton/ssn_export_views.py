# -*- coding: utf-8 -*-
"""The list of views and schedules on the Export page. Plain rows only, no Revit API.

Ticks belong to this list alone and survive a new read of the model: a view that
still exists stays ticked. The filters choose what is shown, never what is exported.
"""
import os
import re

from pyrevit import script  # noqa: F401 -- must precede wpf
import wpf
import clr
clr.AddReference('PresentationFramework')
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import HorizontalAlignment, Visibility
from System.Windows.Controls import CheckBox, UserControl

from bainona.grid_ticks import enable_range_tick
from ssn_window import _ui_guard

HERE = os.path.dirname(__file__)
ANY_TYPE, ANY_SET = u'All types', u'All sets'
PLACED = (u'On a sheet or not', u'On a sheet', u'Not on a sheet')
TYPE_NAMES = {'ThreeD': u'3D View', 'EngineeringPlan': u'Structural Plan', 'DraftingView': u'Drafting View'}


def type_name(view_type):
    """'FloorPlan' -> 'Floor Plan'. File names keep Revit's own word."""
    return TYPE_NAMES.get(view_type) or re.sub(r'([a-z])([A-Z])', r'\1 \2', view_type)


class ViewRow(object):
    def __init__(self, data, ticked):
        self.data = data
        self.Id = data['id']
        self.IsSelected = ticked
        self.Name = data['name']
        self.Type = type_name(data['view_type'])
        self.Sheets = data.get('number') or u'—'
        self.Sets = u', '.join(data.get('sets') or ()) or u'—'
        self.search = u' '.join((self.Name, self.Type, data.get('number') or u'')).lower()


class ViewPicker(UserControl):
    def __init__(self, page):
        self._filling = True
        self.page = page
        self.handler = page.handler  # For _ui_guard.
        self._rows, self._visible = [], []
        wpf.LoadComponent(self, os.path.join(HERE, 'ExportViewsUI.xaml'))
        self._collection = ObservableCollection[ViewRow]()
        self.UI_views_grid.ItemsSource = self._collection
        self._header_tick = CheckBox()
        self._header_tick.ToolTip = 'Tick / untick everything shown'
        self._header_tick.HorizontalAlignment = HorizontalAlignment.Center
        self._header_tick.Click += self.UIe_tick_all
        self.UI_views_grid.Columns[0].Header = self._header_tick
        enable_range_tick(self.UI_views_grid, is_ticked=lambda row: row.IsSelected, set_ticked=self._set_ticks,
                          tick_column=self.UI_views_grid.Columns[0])
        self.UI_view_placed.ItemsSource = list(PLACED)
        self.UI_view_placed.SelectedIndex = 0
        self._filling = False
        self.show_loading()

    def _set_message(self, text):
        self.page._set_message(text)

    # ================================================================ used by the page
    def show_loading(self):
        self.UI_views_empty.Text = u'Reading views and schedules…'
        self.UI_views_empty.Visibility = Visibility.Visible

    def show(self, views):
        ticked = self.ticked_ids()
        self._rows = [ViewRow(data, data['id'] in ticked) for data in views]
        self._filling = True
        try:
            for combo, first, values in (
                    (self.UI_view_type, ANY_TYPE, sorted(set(row.Type for row in self._rows))),
                    (self.UI_view_set, ANY_SET, sorted(set(name for row in self._rows for name in row.data.get('sets') or ()),
                                                       key=lambda name: name.lower()))):
                chosen = combo.SelectedItem
                choices = [first] + values
                combo.ItemsSource = choices
                combo.SelectedIndex = choices.index(chosen) if chosen in choices else 0
        finally:
            self._filling = False
        self._refresh()

    def views(self):
        return [row.data for row in self._rows]

    def ticked_ids(self):
        return set(row.Id for row in self._rows if row.IsSelected)

    def set_ticked_ids(self, ids):
        for row in self._rows:
            row.IsSelected = row.Id in ids
        self.UI_views_grid.Items.Refresh()
        self._show_counts()

    def dispose(self):
        self._header_tick.Click -= self.UIe_tick_all
        self.UI_views_grid.ItemsSource = None

    # ================================================================ list
    def _refresh(self):
        words = self.UI_view_search.Text.lower().split()
        kind = self.UI_view_type.SelectedItem if self.UI_view_type.SelectedIndex > 0 else None
        chosen_set = self.UI_view_set.SelectedItem if self.UI_view_set.SelectedIndex > 0 else None
        placed = self.UI_view_placed.SelectedIndex
        self._visible = [
            row for row in self._rows
            if (kind is None or row.Type == kind)
            and (chosen_set is None or chosen_set in (row.data.get('sets') or ()))
            and (placed < 1 or bool(row.data.get('sheet_ids')) == (placed == 1))
            and all(word in row.search for word in words)]
        self._collection.Clear()
        for row in self._visible:
            self._collection.Add(row)
        self.UI_views_empty.Text = (u'This model has no views or schedules to export.' if not self._rows
                                    else u'Nothing matches. Check the search and the lists above.')
        self.UI_views_empty.Visibility = Visibility.Collapsed if self._visible else Visibility.Visible
        self._show_counts()

    def _show_counts(self):
        ticked = sum(1 for row in self._visible if row.IsSelected)
        everything = sum(1 for row in self._rows if row.IsSelected)
        text = u'{0} of {1} shown · {2} ticked'.format(len(self._visible), len(self._rows), everything)
        self.UI_view_count.Text = text
        self._header_tick.IsChecked = False if not ticked else True if ticked == len(self._visible) else None

    def _set_ticks(self, rows, value):
        for row in rows:
            row.IsSelected = bool(value)
        self.UI_views_grid.Items.Refresh()
        self._show_counts()
        self.page.on_views_ticked()

    @_ui_guard('Tick all views')
    def UIe_tick_all(self, sender, args):
        if self._visible:
            self._set_ticks(list(self._visible), not all(row.IsSelected for row in self._visible))
        else:
            self._header_tick.IsChecked = False

    @_ui_guard('View filter')
    def UIe_filter(self, sender, args):
        self.UI_view_search_hint.Visibility = (Visibility.Collapsed if self.UI_view_search.Text else Visibility.Visible)
        if not self._filling:
            self._refresh()
