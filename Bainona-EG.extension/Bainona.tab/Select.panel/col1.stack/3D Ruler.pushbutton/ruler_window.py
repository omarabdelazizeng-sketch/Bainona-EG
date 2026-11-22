# -*- coding: utf-8 -*-
"""
ruler_window.py -- Modal WPF window for 3D Ruler.

Inherits OABaseWindow for Field Atlas Blue theme support and window chrome.
All Revit model modifications and user picking occur in script.py after ShowDialog().
"""

import os
import sys

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

from System.Windows import Clipboard
from bainona.wpf import OABaseWindow
from bainona import ruler_logic as RL


class HistoryRow(object):
    """Data object for History DataGrid display."""

    def __init__(self, index, total, horizontal, dz, slope, item=None):
        self.Index = str(index)
        self.Total = total
        self.Horizontal = horizontal
        self.dZ = dz
        self.Slope = slope
        self.Item = item


class RulerWindow(OABaseWindow):
    """3D Ruler main dialog."""

    def __init__(self, state, current_measurement=None, history=None, pbp=None, shared_fn=None, status_msg=None):
        xaml_path = os.path.join(os.path.dirname(__file__), 'RulerUI.xaml')
        import wpf
        wpf.LoadComponent(self, xaml_path)
        OABaseWindow.__init__(self)

        self._state = dict(state)
        self._measurement = current_measurement
        self._history = history if history is not None else RL.SessionHistory()
        self._pbp = pbp or (0.0, 0.0, 0.0)
        self._shared_fn = shared_fn

        self.result_action = None  # 'measure', 'draw_line', 'close', or None
        self._init_done = False

        self._apply_initial_state()
        self._init_done = True
        self._update_display()

        if status_msg:
            self.UI_lbl_status.Text = str(status_msg)

    def _apply_initial_state(self):
        """Preselect combo boxes and radio buttons based on saved state."""
        # Unit
        unit = self._state.get('unit', 'mm').lower()
        unit_map = {'mm': 0, 'cm': 1, 'm': 2, 'ft': 3, 'ft-in': 4}
        self.UI_combo_unit.SelectedIndex = unit_map.get(unit, 0)

        # Decimals
        dec = int(self._state.get('decimals', 2))
        dec = max(0, min(4, dec))
        self.UI_combo_decimals.SelectedIndex = dec

        # Scope
        pick_mode = self._state.get('pick_mode', 'host')
        if pick_mode == 'linked':
            self.UI_radio_linked.IsChecked = True
        else:
            self.UI_radio_host.IsChecked = True

        # Coords
        coords = self._state.get('coords', 'internal').lower()
        coords_map = {'internal': 0, 'project': 1, 'shared': 2}
        self.UI_combo_coords.SelectedIndex = coords_map.get(coords, 0)

    def get_unit(self):
        idx = self.UI_combo_unit.SelectedIndex
        units = ['mm', 'cm', 'm', 'ft', 'ft-in']
        if 0 <= idx < len(units):
            return units[idx]
        return 'mm'

    def get_decimals(self):
        idx = self.UI_combo_decimals.SelectedIndex
        if idx >= 0:
            return idx
        return 2

    def get_coords_system(self):
        idx = self.UI_combo_coords.SelectedIndex
        systems = ['internal', 'project', 'shared']
        if 0 <= idx < len(systems):
            return systems[idx]
        return 'internal'

    def get_pick_mode(self):
        if self.UI_radio_linked.IsChecked:
            return 'linked'
        return 'host'

    def get_settings(self):
        return {
            'unit': self.get_unit(),
            'decimals': self.get_decimals(),
            'coords': self.get_coords_system(),
            'pick_mode': self.get_pick_mode(),
        }

    def _update_display(self):
        """Update measurement labels, coordinates, and history grid with current formatting."""
        unit = self.get_unit()
        decimals = self.get_decimals()
        coords_sys = self.get_coords_system()

        m = self._measurement
        if m:
            self.UI_lbl_total.Text = RL.format_length(m['total'], unit=unit, decimals=decimals)
            self.UI_lbl_dx.Text = RL.format_length(m['dx'], unit=unit, decimals=decimals)
            self.UI_lbl_dy.Text = RL.format_length(m['dy'], unit=unit, decimals=decimals)
            self.UI_lbl_dz.Text = RL.format_length(m['dz'], unit=unit, decimals=decimals)
            self.UI_lbl_horizontal.Text = RL.format_length(m['horizontal'], unit=unit, decimals=decimals)
            self.UI_lbl_slope.Text = RL.format_slope(m['slope'], decimals=decimals)
            self.UI_lbl_angle.Text = RL.format_angle(m['angle'], decimals=decimals)

            # Coordinates
            self.UI_lbl_pt1.Text = RL.format_point(
                m['p1'], system=coords_sys, base_point=self._pbp,
                transform_fn=self._shared_fn, unit=unit, decimals=decimals)
            self.UI_lbl_pt2.Text = RL.format_point(
                m['p2'], system=coords_sys, base_point=self._pbp,
                transform_fn=self._shared_fn, unit=unit, decimals=decimals)

            self.UI_btn_copy.IsEnabled = True
            self.UI_btn_draw_line.IsEnabled = True
        else:
            self.UI_lbl_total.Text = u"—"
            self.UI_lbl_dx.Text = u"—"
            self.UI_lbl_dy.Text = u"—"
            self.UI_lbl_dz.Text = u"—"
            self.UI_lbl_horizontal.Text = u"—"
            self.UI_lbl_slope.Text = u"—"
            self.UI_lbl_angle.Text = u"—"
            self.UI_lbl_pt1.Text = u"X: —  Y: —  Z: —"
            self.UI_lbl_pt2.Text = u"X: —  Y: —  Z: —"

            self.UI_btn_copy.IsEnabled = False
            self.UI_btn_draw_line.IsEnabled = False

        # History
        self._update_history_display(unit, decimals)

    def _update_history_display(self, unit, decimals):
        rows = []
        for item in self._history.items:
            f = item.format_row(unit=unit, decimals=decimals)
            rows.append(HistoryRow(
                index=f['Index'],
                total=f['Total'],
                horizontal=f['Horizontal'],
                dz=f['dZ'],
                slope=f['Slope'],
                item=item
            ))

        self.UI_grid_history.ItemsSource = rows
        self.UI_lbl_history_title.Text = u"SESSION HISTORY ({0})".format(self._history.count)
        self.UI_lbl_sum.Text = RL.format_length(self._history.total_distance, unit=unit, decimals=decimals)

    # -------------------------------------------------------------------------
    # Event Handlers
    # -------------------------------------------------------------------------

    def UIe_setting_changed(self, sender, e):
        if not getattr(self, '_init_done', False):  # XAML IsSelected fires during LoadComponent
            return
        self._update_display()

    def UIe_btn_measure(self, sender, e):
        self.result_action = 'measure'
        self.Close()

    def UIe_btn_copy(self, sender, e):
        if not self._measurement:
            return
        unit = self.get_unit()
        decimals = self.get_decimals()
        coords_sys = self.get_coords_system()

        text = RL.generate_copy_text(
            self._measurement, unit=unit, decimals=decimals,
            system=coords_sys, base_point=self._pbp, transform_fn=self._shared_fn
        )
        try:
            Clipboard.SetText(text)
            self.UI_lbl_status.Text = "Measurement copied to clipboard."
        except Exception as ex:
            self.UI_lbl_status.Text = "Could not copy: {0}".format(ex)

    def UIe_btn_draw_line(self, sender, e):
        if not self._measurement:
            return
        self.result_action = 'draw_line'
        self.Close()

    def UIe_btn_clear_history(self, sender, e):
        self._history.clear()
        self._update_display()
        self.UI_lbl_status.Text = "Session history cleared."

    def UIe_btn_close(self, sender, e):
        self.result_action = 'close'
        self.Close()
