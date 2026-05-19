# -*- coding: utf-8 -*-
# Clash Openings -- WPF window class (input form only, no Revit writes).
# Author: Omar Abdelaziz

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System import Uri, UriKind
from System.Windows import (
    Window, WindowState, MessageBox, MessageBoxButton,
    ResourceDictionary, Visibility,
)
from System.Windows.Input import MouseButtonState

PATH_XAML = os.path.join(os.path.dirname(__file__), 'ClashOpeningsUI.xaml')


# =============================================================================
# CHOICE WRAPPERS
# =============================================================================
# Plain POD objects displayed in the ComboBoxes. ToString() is what WPF shows.
# The window stashes the .Id for script.py to look up.

class LinkChoice(object):
    def __init__(self, name, link_instance_id):
        self.Name = name
        self.Id   = link_instance_id   # int IntegerValue of RevitLinkInstance

    def ToString(self):
        return self.Name


class FamilyChoice(object):
    def __init__(self, name, symbol_id):
        self.Name = name
        self.Id   = symbol_id          # int IntegerValue of FamilySymbol

    def ToString(self):
        return self.Name


# =============================================================================
# WINDOW CLASS
# =============================================================================

class OA_ClashOpeningsWindow(Window):
    """
    Input-collection window. No Revit writes happen here -- the Run button
    only validates inputs, stashes the user's choices into self.result_*,
    and closes the window. script.py does the geometry + transaction work
    after ShowDialog() returns.
    """

    def __init__(self, link_choices, family_choices,
                 default_duct_mm=100.0, default_pipe_mm=50.8):
        """
        link_choices   : list of LinkChoice (MEP link instances in the doc)
        family_choices : list of FamilyChoice (eligible void family symbols)
        """
        wpf.LoadComponent(self, PATH_XAML)

        # Inject shared styles. Path-depth: this file sits at
        #   Bainona-EG.extension/Bainona.tab/Coordination.panel/
        #   Clash Openings.pushbutton/co_window.py
        # so three '..' walk up to the extension root.
        style_path = os.path.abspath(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'lib', 'OAStyles.xaml'))
        if os.path.exists(style_path):
            res_dict = ResourceDictionary()
            res_dict.Source = Uri(style_path, UriKind.Absolute)
            self.Resources.MergedDictionaries.Add(res_dict)

        # result_action  : 'run' or None (cancelled)
        # result_link_id : int IntegerValue of RevitLinkInstance
        # result_symbol_id : int IntegerValue of FamilySymbol (duct / rect)
        # result_pipe_symbol_id : int IntegerValue of FamilySymbol (pipe / circ)
        # result_duct_mm / result_pipe_mm : floats (mm)
        self.result_action          = None
        self.result_link_id         = None
        self.result_symbol_id       = None   # duct (rectangular) void
        self.result_pipe_symbol_id  = None   # pipe (circular) void
        self.result_duct_mm         = None
        self.result_pipe_mm         = None
        # Rectangular void param names (duct)
        self.result_param_w   = 'dx'
        self.result_param_h   = 'dz'
        self.result_param_d   = 'dy'
        # Circular void param names (pipe)
        self.result_pipe_param_dia = 'R'
        self.result_pipe_param_d   = 'dz'

        self._link_choices   = list(link_choices)
        self._family_choices = list(family_choices)

        self._populate_combos()
        self._set_defaults(default_duct_mm, default_pipe_mm)
        self._refresh_status_label()

    # =========================================================================
    # SETUP
    # =========================================================================
    def _populate_combos(self):
        for ch in self._link_choices:
            self.UI_link_combo.Items.Add(ch)
        if self.UI_link_combo.Items.Count > 0:
            self.UI_link_combo.SelectedIndex = 0

        for ch in self._family_choices:
            self.UI_family_combo.Items.Add(ch)
            self.UI_pipe_family_combo.Items.Add(ch)
        if self.UI_family_combo.Items.Count > 0:
            self.UI_family_combo.SelectedIndex = 0
        if self.UI_pipe_family_combo.Items.Count > 0:
            self.UI_pipe_family_combo.SelectedIndex = 0

    def _set_defaults(self, duct_mm, pipe_mm):
        self.UI_txt_duct_mm.Text = '{0}'.format(duct_mm)
        self.UI_txt_pipe_mm.Text = '{0}'.format(pipe_mm)
        # Duct (rectangular) void param defaults
        self.UI_txt_param_w.Text = 'dx'
        self.UI_txt_param_h.Text = 'dz'
        self.UI_txt_param_d.Text = 'dy'
        # Pipe (circular) void param defaults
        self.UI_txt_pipe_param_dia.Text = 'R'
        self.UI_txt_pipe_param_d.Text   = 'dz'

    def _refresh_status_label(self):
        n_links    = len(self._link_choices)
        n_families = len(self._family_choices)
        self.UI_status_label.Text = (
            '{0} MEP link(s)  -  {1} void family type(s)'
            .format(n_links, n_families)
        )

    # =========================================================================
    # INPUT VALIDATION
    # =========================================================================
    def _show_error(self, message):
        self.UI_error_label.Text = message
        self.UI_error_label.Visibility = Visibility.Visible

    def _clear_error(self):
        self.UI_error_label.Text = ''
        self.UI_error_label.Visibility = Visibility.Collapsed

    def _parse_positive_float(self, raw, field_name):
        """Returns float or None on failure. Sets error label on failure."""
        try:
            val = float((raw or '').strip())
        except Exception:
            self._show_error('{0} must be a number.'.format(field_name))
            return None
        if val < 0.0:
            self._show_error('{0} must be zero or positive.'.format(field_name))
            return None
        return val

    # =========================================================================
    # ACTION HANDLERS
    # =========================================================================
    def UIe_btn_run(self, sender, e):
        self._clear_error()

        link_choice = self.UI_link_combo.SelectedItem
        if link_choice is None:
            self._show_error('Pick an MEP link instance first.')
            return

        family_choice = self.UI_family_combo.SelectedItem
        if family_choice is None:
            self._show_error('Pick a duct void family type first.')
            return

        pipe_family_choice = self.UI_pipe_family_combo.SelectedItem
        if pipe_family_choice is None:
            self._show_error('Pick a pipe void family type first.')
            return

        duct_mm = self._parse_positive_float(self.UI_txt_duct_mm.Text, 'Duct clearance')
        if duct_mm is None:
            return
        pipe_mm = self._parse_positive_float(self.UI_txt_pipe_mm.Text, 'Pipe clearance')
        if pipe_mm is None:
            return

        self.result_action          = 'run'
        self.result_link_id         = link_choice.Id
        self.result_symbol_id       = family_choice.Id
        self.result_pipe_symbol_id  = pipe_family_choice.Id
        self.result_duct_mm         = duct_mm
        self.result_pipe_mm         = pipe_mm
        # Duct void params
        self.result_param_w   = (self.UI_txt_param_w.Text or '').strip() or 'Width'
        self.result_param_h   = (self.UI_txt_param_h.Text or '').strip() or 'Height'
        self.result_param_d   = (self.UI_txt_param_d.Text or '').strip() or 'Depth'
        # Pipe void params
        self.result_pipe_param_dia = (self.UI_txt_pipe_param_dia.Text or '').strip() or 'Diameter'
        self.result_pipe_param_d   = (self.UI_txt_pipe_param_d.Text or '').strip() or 'Depth'
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.Close()

    # =========================================================================
    # WINDOW CHROME
    # =========================================================================
    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()

    def UIe_header_btn_minimize(self, sender, e):
        self.WindowState = WindowState.Minimized

    def UIe_header_btn_close(self, sender, e):
        self.result_action = None
        self.Close()
