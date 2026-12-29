# -*- coding: utf-8 -*-
"""pf_window.py -- Panel Filling preview window.

Reads only (building the preview is a Revit READ). NO Revit writes here:
Write stashes the ticked plans in self.result_plans and closes; script.py
writes after ShowDialog() returns.
"""

import os

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

import wpf

from System.Collections.ObjectModel import ObservableCollection
from System.Windows import Visibility
from System.Windows.Input import Cursors, Mouse

from bainona.errors import report_error
from bainona.grid_ticks import enable_range_tick
from bainona.panel_filling_logic import MAX_TYPES
from bainona.panel_filling_revit import (
    build_plans,
    missing_params,
    panel_circuits,
)
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'PanelFillingUI.xaml')
TOOL = 'Panel Filling'


class CircuitRow(object):
    """One grid row (plain object; IronPython INPC is unreliable)."""

    def __init__(self, plan):
        self.plan = plan
        self.IsSelected = True
        self.CanSelect = True
        self.Cct = plan.number or ''
        self.LoadName = plan.load_name_text()
        self.Location = plan.location
        groups = [plan.group_text(i) for i in range(MAX_TYPES)]
        self.Group1, self.Group2, self.Group3, self.Group4 = groups
        self.Notes = u'; '.join(plan.notes())


class PanelFillingWindow(OABaseWindow):

    def __init__(self, doc, panels, start_key, locator):
        wpf.LoadComponent(self, PATH_XAML)
        super(PanelFillingWindow, self).__init__()

        self.doc = doc
        self._panels = panels          # OrderedDict key -> panel element
        self._locator = locator
        self._all_items = []
        self._collection = ObservableCollection[object]()
        self._missing = []
        self._warnings = []
        self._panel_key = None
        self._loading = True

        self.result_plans = None
        self.result_panel_name = None

        self.UI_circuit_grid.ItemsSource = self._collection
        enable_range_tick(self.UI_circuit_grid,
                          is_ticked=lambda row: row.IsSelected,
                          set_ticked=self._set_ticks,
                          can_tick=lambda row: row.CanSelect, tick_column=0,
                          after=self._update_status)

        keys = list(panels.keys())
        self.UI_panel_combo.ItemsSource = keys
        self._loading = False
        if start_key in panels:
            self.UI_panel_combo.SelectedItem = start_key   # fires UIe_panel_changed
        else:
            self._update_status()

    # ------------------------------------------------------------ data
    def _load_panel(self, key):
        self._panel_key = key
        self._all_items = []
        self._missing = []
        self._warnings = []
        panel = self._panels.get(key)
        if panel is not None:
            Mouse.OverrideCursor = Cursors.Wait
            try:
                circuits = panel_circuits(panel)
                self._missing = missing_params(self.doc, circuits)
                plans = build_plans(self.doc, panel, self._locator, circuits)
                self._all_items = [CircuitRow(p) for p in plans]
            except Exception as ex:
                report_error('Read circuits of {0}'.format(key), ex, None, TOOL)
            finally:
                Mouse.OverrideCursor = None
        for row in self._all_items:
            self._warnings.extend(row.plan.notes())
        summary = self._locator.summary()
        if summary:
            self._warnings.insert(0, summary)
        self._rebuild_collection()
        self._refresh_banner()
        self._refresh_warnings()
        self._update_status()

    def _rebuild_collection(self):
        self._collection.Clear()
        for row in self._all_items:
            self._collection.Add(row)

    def _set_ticks(self, rows, value):
        for row in rows:
            if row.CanSelect:
                row.IsSelected = value
        self._rebuild_collection()

    def _ticked(self):
        return [r for r in self._all_items if r.IsSelected and r.CanSelect]

    # ------------------------------------------------------------ view
    def _refresh_banner(self):
        if self._missing:
            self.UI_banner.Text = (
                u'This panel\'s circuits lack the BEC panel schedule parameters: '
                u'{0}. Add them as circuit project parameters before writing.'
                .format(u', '.join(self._missing)))
            self.UI_banner_row.Visibility = Visibility.Visible
        else:
            self.UI_banner.Text = u''
            self.UI_banner_row.Visibility = Visibility.Collapsed

    def _refresh_warnings(self):
        self.UI_warnings_list.ItemsSource = list(self._warnings)
        self.UI_warnings.Header = u'Warnings ({0})'.format(len(self._warnings))
        self.UI_warnings.Visibility = (Visibility.Visible if self._warnings
                                       else Visibility.Collapsed)

    def _update_status(self):
        n = len(self._all_items)
        m = len(self._ticked())
        if self._panel_key is None:
            text = u'Pick a panel.'
        elif n == 0:
            text = u'No circuits on {0} (spare and space circuits are skipped).'.format(
                self._panel_key)
        else:
            text = u'{0} circuits · {1} ticked · {2} warnings'.format(
                n, m, len(self._warnings))
            if self._missing:
                text += u' · BEC parameters missing, Write disabled'
        self.UI_status.Text = text
        self.UI_btn_write.Content = u'Write {0} circuit{1}'.format(
            m, u'' if m == 1 else u's')
        self.UI_btn_write.IsEnabled = m > 0 and not self._missing

    # ------------------------------------------------------------ events
    def UIe_panel_changed(self, sender, e):
        if self._loading:
            return
        key = self.UI_panel_combo.SelectedItem
        if key is None:
            return
        self._load_panel(key)

    def UIe_row_tick(self, sender, e):
        self._update_status()

    def UIe_btn_select_all(self, sender, e):
        self._set_ticks(self._all_items, True)
        self._update_status()

    def UIe_btn_select_none(self, sender, e):
        self._set_ticks(self._all_items, False)
        self._update_status()

    def UIe_btn_write(self, sender, e):
        ticked = self._ticked()
        if not ticked or self._missing:
            return
        if not self._confirm(u'Write values to {0} circuits on {1}?'.format(
                len(ticked), self._panel_key)):
            return
        self.result_plans = [r.plan for r in ticked]
        self.result_panel_name = self._panel_key
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_plans = None
        self.Close()
