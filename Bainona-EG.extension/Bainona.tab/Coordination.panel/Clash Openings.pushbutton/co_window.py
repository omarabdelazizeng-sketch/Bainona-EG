# -*- coding: utf-8 -*-
# Clash Openings -- WPF window classes (input form only, no Revit writes).
# Author: Omar Abdelaziz
#
# Two windows, two phases (see CLAUDE.md "no Revit writes inside ShowDialog"):
#   OA_ClashOpeningsWindow  -- input screen (link / void families / clearances)
#   OA_ClashResultsWindow   -- clash preview grid (pick which voids to place)
# script.py runs detection between the two ShowDialog() calls and placement
# after the second one returns.

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import (
    Visibility,
)
from bainona.wpf import OABaseWindow

PATH_XAML         = os.path.join(os.path.dirname(__file__), 'ClashOpeningsUI.xaml')
PATH_RESULTS_XAML = os.path.join(os.path.dirname(__file__), 'ClashResultsUI.xaml')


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
        self.Id   = symbol_id          # int IntegerValue of FamilySymbol, or None

    def ToString(self):
        return self.Name


# =============================================================================
# CLASH RESULT  (one detected MEP-vs-structural intersection)
# =============================================================================
# Plain Python object (no INotifyPropertyChanged -- unreliable in IronPython).
# IsSelected is TwoWay-bound in the results DataGrid. Display strings are
# precomputed once in set_display() so the grid binds to plain attributes.

class ClashResult(object):
    def __init__(self):
        self.IsSelected   = True
        self.MepKind      = ''          # 'Duct' / 'Pipe' / 'Cable Tray' / ...
        self.MepId        = 0
        self.HostCategory = ''
        self.HostId       = 0
        self.Shape        = 'rect'      # 'rect' | 'round'
        self.Width_mm     = 0.0
        self.Height_mm    = 0.0
        self.Depth_mm     = 0.0
        self.Diameter_mm  = 0.0
        self.Level        = u'—'

        # ---- display strings (grid binds to these) ----
        self.KindText  = ''
        self.HostText  = ''
        self.SizeText  = ''
        self.DepthText = ''

        # ---- internal placement payload (not shown in the grid) ----
        self.level_id    = None         # ElementId of nearest level
        self.midpoint    = None         # XYZ (host coords)
        self.mep_dir     = None         # XYZ unit vector
        self.host_elem   = None         # host-doc structural Element
        self.opening_w_ft = 0.0
        self.opening_h_ft = 0.0
        self.diam_ft      = 0.0
        self.depth_ft     = 0.0

    def set_display(self):
        self.KindText = self.MepKind
        self.HostText = '{0} ({1})'.format(self.HostCategory, self.HostId)
        if self.Shape == 'round':
            self.SizeText = u'Ø {0:.0f} mm'.format(self.Diameter_mm)
        else:
            self.SizeText = '{0:.0f} x {1:.0f} mm'.format(
                self.Width_mm, self.Height_mm)
        self.DepthText = '{0:.0f} mm'.format(self.Depth_mm)


# =============================================================================
# INPUT WINDOW
# =============================================================================

class OA_ClashOpeningsWindow(OABaseWindow):
    """
    Input-collection window. No Revit writes happen here -- the Detect button
    only validates inputs, stashes the user's choices into self.result_*, and
    closes the window. script.py runs detection after ShowDialog() returns.
    """

    def __init__(self, link_choices, family_choices,
                 default_duct_mm=100.0, default_pipe_mm=50.8,
                 default_other_mm=50.0,
                 preferred_rect_id=None, preferred_round_id=None):
        """
        link_choices       : list of LinkChoice (MEP link instances in the doc)
        family_choices     : list of FamilyChoice (eligible void family symbols)
        preferred_rect_id  : symbol id to pre-select in the rect picker, or None
        preferred_round_id : symbol id to pre-select in the round picker, or None
        """
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_ClashOpeningsWindow, self).__init__()   # injects OAStyles

        self._preferred_rect_id  = preferred_rect_id
        self._preferred_round_id = preferred_round_id

        # result_action : 'detect' or None (cancelled)
        self.result_action           = None
        self.result_link_id          = None
        self.result_symbol_id        = None   # rectangular void symbol id
        self.result_round_symbol_id  = None   # round void symbol id, or None
        self.result_duct_mm          = None
        self.result_pipe_mm          = None
        self.result_other_mm         = None
        self.result_param_w    = 'dx'
        self.result_param_h    = 'dz'
        self.result_param_d    = 'dy'
        self.result_param_diam = 'd'

        self._link_choices   = list(link_choices)
        self._family_choices = list(family_choices)

        self._populate_combos()
        self._set_defaults(default_duct_mm, default_pipe_mm, default_other_mm)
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
        if self.UI_family_combo.Items.Count > 0:
            self.UI_family_combo.SelectedIndex = 0
        self._select_by_id(self.UI_family_combo, self._preferred_rect_id)

        # Round void picker: a "(none)" sentinel first, then the same symbols.
        self.UI_round_combo.Items.Add(
            FamilyChoice(u'(none — square void for round MEP)', None))
        for ch in self._family_choices:
            self.UI_round_combo.Items.Add(ch)
        self.UI_round_combo.SelectedIndex = 0
        self._select_by_id(self.UI_round_combo, self._preferred_round_id)

    def _select_by_id(self, combo, symbol_id):
        """Pre-select the combo item whose .Id matches symbol_id (no-op if None
        or not found)."""
        if symbol_id is None:
            return
        for item in combo.Items:
            try:
                if item.Id == symbol_id:
                    combo.SelectedItem = item
                    return
            except Exception:
                continue

    def _set_defaults(self, duct_mm, pipe_mm, other_mm):
        self.UI_txt_duct_mm.Text  = '{0}'.format(duct_mm)
        self.UI_txt_pipe_mm.Text  = '{0}'.format(pipe_mm)
        self.UI_txt_other_mm.Text = '{0}'.format(other_mm)
        self.UI_txt_param_w.Text    = 'dx'
        self.UI_txt_param_h.Text    = 'dz'
        self.UI_txt_param_d.Text    = 'dy'
        self.UI_txt_param_diam.Text = 'd'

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
    def UIe_btn_detect(self, sender, e):
        self._clear_error()

        link_choice = self.UI_link_combo.SelectedItem
        if link_choice is None:
            self._show_error('Pick an MEP link instance first.')
            return

        family_choice = self.UI_family_combo.SelectedItem
        if family_choice is None:
            self._show_error('Pick a rectangular void family type first.')
            return

        duct_mm = self._parse_positive_float(self.UI_txt_duct_mm.Text, 'Duct clearance')
        if duct_mm is None:
            return
        pipe_mm = self._parse_positive_float(self.UI_txt_pipe_mm.Text, 'Pipe clearance')
        if pipe_mm is None:
            return
        other_mm = self._parse_positive_float(self.UI_txt_other_mm.Text, 'Other clearance')
        if other_mm is None:
            return

        round_choice = self.UI_round_combo.SelectedItem

        self.result_action          = 'detect'
        self.result_link_id         = link_choice.Id
        self.result_symbol_id       = family_choice.Id
        self.result_round_symbol_id = round_choice.Id if round_choice else None
        self.result_duct_mm         = duct_mm
        self.result_pipe_mm         = pipe_mm
        self.result_other_mm        = other_mm
        self.result_param_w    = (self.UI_txt_param_w.Text or '').strip() or 'dx'
        self.result_param_h    = (self.UI_txt_param_h.Text or '').strip() or 'dz'
        self.result_param_d    = (self.UI_txt_param_d.Text or '').strip() or 'dy'
        self.result_param_diam = (self.UI_txt_param_diam.Text or '').strip() or 'd'
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.Close()

    def UIe_header_btn_close(self, sender, e):
        """Override: reset result_action before closing."""
        self.result_action = None
        self.Close()


# =============================================================================
# RESULTS WINDOW  (clash preview grid)
# =============================================================================

class OA_ClashResultsWindow(OABaseWindow):
    """
    Preview grid of detected clashes. User ticks which voids to place, then
    clicks Place. No Revit writes -- selection is read back from each
    ClashResult.IsSelected by script.py after ShowDialog() returns.
    """

    def __init__(self, clashes):
        wpf.LoadComponent(self, PATH_RESULTS_XAML)
        super(OA_ClashResultsWindow, self).__init__()

        # result_action : 'place' or None (cancelled)
        self.result_action = None

        self._all_items  = list(clashes)
        self._collection = ObservableCollection[ClashResult]()
        self._rebuild_collection()
        self.UI_results_grid.ItemsSource = self._collection
        self._refresh_count()

    # =========================================================================
    # COLLECTION
    # =========================================================================
    def _rebuild_collection(self):
        """Re-sync the ObservableCollection after Python-side IsSelected edits
        (Select All / None / Invert). NOT needed for user checkbox clicks --
        TwoWay binding handles those."""
        self._collection.Clear()
        for item in self._all_items:
            self._collection.Add(item)

    def _refresh_count(self):
        total = len(self._all_items)
        sel   = sum(1 for c in self._all_items if c.IsSelected)
        self.UI_count_label.Text = '{0} of {1} selected'.format(sel, total)

    # =========================================================================
    # TOOLBAR HANDLERS
    # =========================================================================
    def UIe_btn_select_all(self, sender, e):
        for c in self._all_items:
            c.IsSelected = True
        self._rebuild_collection()
        self._refresh_count()

    def UIe_btn_select_none(self, sender, e):
        for c in self._all_items:
            c.IsSelected = False
        self._rebuild_collection()
        self._refresh_count()

    def UIe_btn_invert(self, sender, e):
        for c in self._all_items:
            c.IsSelected = not c.IsSelected
        self._rebuild_collection()
        self._refresh_count()

    def UIe_row_check_clicked(self, sender, e):
        """User clicked a row checkbox -- binding already updated IsSelected;
        just refresh the count."""
        self._refresh_count()

    # =========================================================================
    # ACTION HANDLERS
    # =========================================================================
    def UIe_btn_place(self, sender, e):
        self.result_action = 'place'
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.Close()

    def UIe_header_btn_close(self, sender, e):
        self.result_action = None
        self.Close()
