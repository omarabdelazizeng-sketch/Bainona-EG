# -*- coding: utf-8 -*-
# Builder Work Manager -- WPF window classes (input form only, no Revit writes).
# Author: Omar Abdelaziz
#
# Two windows, two phases (see CLAUDE.md "no Revit writes inside ShowDialog"):
#   OA_ClashOpeningsWindow  -- input screen (link / void family / clearances /
#                              opening + lintel settings)
#   OA_ClashResultsWindow   -- clash preview grid (pick which voids to place)
# script.py runs detection between the two ShowDialog() calls and placement
# after the second one returns. Settings are persisted via the pyRevit config
# store (same pattern as RampBuilder/floor_window.py).

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

from pyrevit import script as pyscript
import wpf
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import (
    Visibility,
)
from System.Windows.Data import ListCollectionView, PropertyGroupDescription
from System.Windows.Controls import CheckBox
from System.Windows.Media import VisualTreeHelper
from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick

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
        self.Id   = link_instance_id   # int id of RevitLinkInstance

    def ToString(self):
        return self.Name


class FamilyChoice(object):
    def __init__(self, name, symbol_id):
        self.Name = name
        self.Id   = symbol_id          # int id of FamilySymbol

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
        self.HostName     = ''          # type/name of the cut element
        self.LinkedFile   = ''          # MEP link instance name
        self.MepSizeText  = ''          # bare cross-section, e.g. '200 x 100 mm'
        self.Shape        = 'rect'      # 'rect' | 'round'
        self.Width_mm     = 0.0
        self.Height_mm    = 0.0
        self.Depth_mm     = 0.0
        self.Diameter_mm  = 0.0
        self.Level        = u'—'

        # ---- merge state ----
        self.is_merged     = False      # True == bounding box of >1 source clash
        self.merged_count  = 1          # number of source clashes represented
        self.merge_members = []         # original ClashResult list (for un-merge)

        # ---- display strings (grid binds to these) ----
        self.KindText      = ''
        self.HostText      = ''
        self.SizeText      = ''
        self.DepthText     = ''
        self.CategoryPair  = ''         # 'Walls <-> Pipe' (grouping key)

        # ---- internal placement payload (not shown in the grid) ----
        self.level_id    = None         # ElementId of nearest level
        self.midpoint    = None         # XYZ (host coords)
        self.mep_dir     = None         # XYZ unit vector
        self.host_elem   = None         # host-doc structural Element
        self.opening_w_ft = 0.0
        self.opening_h_ft = 0.0
        self.depth_ft     = 0.0

    def set_display(self):
        self.KindText = self.MepKind
        self.HostText = '{0} ({1})'.format(self.HostCategory, self.HostId)
        self.CategoryPair = u'{0} ↔ {1}'.format(self.HostCategory, self.MepKind)
        if self.Shape == 'round':
            self.SizeText = u'Ø {0:.0f} mm'.format(self.Diameter_mm)
        else:
            self.SizeText = u'{0:.0f} x {1:.0f} mm'.format(
                self.Width_mm, self.Height_mm)
        if self.is_merged:
            self.SizeText = u'{0}  (merged {1})'.format(self.SizeText,
                                                        self.merged_count)
        self.DepthText = u'{0:.0f} mm'.format(self.Depth_mm)


# =============================================================================
# INPUT WINDOW
# =============================================================================

class OA_ClashOpeningsWindow(OABaseWindow):
    """
    Input-collection window. No Revit writes happen here -- the Detect button
    only validates inputs, stashes the user's choices into self.result_*,
    persists them to the pyRevit config store, and closes. script.py runs
    detection after ShowDialog() returns.
    """

    def __init__(self, link_choices, family_choices, fallback, preferred_id=None):
        """
        link_choices   : list of LinkChoice (MEP link instances in the doc)
        family_choices : list of FamilyChoice (eligible void family symbols)
        fallback       : dict of factory defaults (used when nothing persisted)
        preferred_id   : symbol id to pre-select in the family picker, or None
        """
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_ClashOpeningsWindow, self).__init__()   # injects OAStyles

        self.config        = pyscript.get_config()
        self._fallback     = dict(fallback)
        self._preferred_id = preferred_id

        # result_action : 'detect' or None (cancelled)
        self.result_action            = None
        self.result_link_id           = None
        self.result_symbol_id         = None
        self.result_default_mm        = None   # flat catch-all clearance
        self.result_duct_mm           = None   # rect duct override or None
        self.result_other_mm          = None   # cable tray override or None
        self.result_bands_mm          = None   # list of 5 floats
        self.result_param_w           = fallback['param_w']
        self.result_param_h           = fallback['param_h']
        self.result_param_d           = fallback['param_d']
        self.result_mark_prefix       = fallback['mark_prefix']
        self.result_number_start      = fallback['number_start']
        self.result_enable_lintel     = fallback['enable_lintel']
        self.result_lintel_threshold_mm = fallback['lintel_threshold_mm']
        self.result_lintel_height_mm  = fallback['lintel_height_mm']
        self.result_enable_merge      = fallback['enable_merge']
        self.result_merge_gap_mm      = fallback['merge_gap_mm']
        self.result_merge_max_mm      = fallback['merge_max_mm']

        self._link_choices   = list(link_choices)
        self._family_choices = list(family_choices)

        self._band_boxes = [self.UI_txt_band1, self.UI_txt_band2,
                            self.UI_txt_band3, self.UI_txt_band4,
                            self.UI_txt_band5]

        self._populate_combos()
        self._load_settings()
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
        self._select_by_id(self.UI_family_combo, self._preferred_id)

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

    def _cfg_get(self, key, default):
        """Read a persisted config value, falling back to `default`."""
        try:
            val = getattr(self.config, key)
            if val is None:
                return default
            return val
        except Exception:
            return default

    def _fmt(self, num):
        return '{0:g}'.format(num)

    def _load_settings(self):
        """Populate every field from persisted config, falling back to the
        factory defaults passed in by script.py."""
        fb = self._fallback
        self.UI_txt_default_mm.Text = str(self._cfg_get(
            'co_default_mm', self._fmt(fb['default_mm'])))
        # Rectangular overrides default to blank == "use the Default clearance".
        self.UI_txt_duct_mm.Text  = str(self._cfg_get('co_duct_mm', ''))
        self.UI_txt_other_mm.Text = str(self._cfg_get('co_other_mm', ''))

        for i, box in enumerate(self._band_boxes):
            box.Text = str(self._cfg_get(
                'co_band{0}'.format(i + 1), self._fmt(fb['bands_mm'][i])))

        self.UI_txt_param_w.Text = str(self._cfg_get('co_param_w', fb['param_w']))
        self.UI_txt_param_h.Text = str(self._cfg_get('co_param_h', fb['param_h']))
        self.UI_txt_param_d.Text = str(self._cfg_get('co_param_d', fb['param_d']))

        self.UI_txt_mark_prefix.Text  = str(self._cfg_get(
            'co_mark_prefix', fb['mark_prefix']))
        self.UI_txt_number_start.Text = str(self._cfg_get(
            'co_number_start', str(fb['number_start'])))

        self.UI_chk_lintel.IsChecked = bool(self._cfg_get(
            'co_enable_lintel', fb['enable_lintel']))
        self.UI_txt_lintel_threshold.Text = str(self._cfg_get(
            'co_lintel_threshold', self._fmt(fb['lintel_threshold_mm'])))
        self.UI_txt_lintel_height.Text = str(self._cfg_get(
            'co_lintel_height', self._fmt(fb['lintel_height_mm'])))

        self.UI_chk_merge.IsChecked = bool(self._cfg_get(
            'co_enable_merge', fb['enable_merge']))
        self.UI_txt_merge_gap.Text = str(self._cfg_get(
            'co_merge_gap', self._fmt(fb['merge_gap_mm'])))
        self.UI_txt_merge_max.Text = str(self._cfg_get(
            'co_merge_max', self._fmt(fb['merge_max_mm'])))

    def _save_settings(self):
        try:
            self.config.co_default_mm = self.UI_txt_default_mm.Text
            self.config.co_duct_mm  = self.UI_txt_duct_mm.Text
            self.config.co_other_mm = self.UI_txt_other_mm.Text
            for i, box in enumerate(self._band_boxes):
                setattr(self.config, 'co_band{0}'.format(i + 1), box.Text)
            self.config.co_param_w = self.UI_txt_param_w.Text
            self.config.co_param_h = self.UI_txt_param_h.Text
            self.config.co_param_d = self.UI_txt_param_d.Text
            self.config.co_mark_prefix   = self.UI_txt_mark_prefix.Text
            self.config.co_number_start  = self.UI_txt_number_start.Text
            self.config.co_enable_lintel = bool(self.UI_chk_lintel.IsChecked)
            self.config.co_lintel_threshold = self.UI_txt_lintel_threshold.Text
            self.config.co_lintel_height    = self.UI_txt_lintel_height.Text
            self.config.co_enable_merge = bool(self.UI_chk_merge.IsChecked)
            self.config.co_merge_gap = self.UI_txt_merge_gap.Text
            self.config.co_merge_max = self.UI_txt_merge_max.Text
            pyscript.save_config()
        except Exception:
            pass  # persistence is best-effort; never block the run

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

    def _parse_nonneg_int(self, raw, field_name):
        """Returns int >= 0 or None on failure. Sets error label on failure."""
        try:
            val = int(float((raw or '').strip()))
        except Exception:
            self._show_error('{0} must be a whole number.'.format(field_name))
            return None
        if val < 0:
            self._show_error('{0} must be zero or positive.'.format(field_name))
            return None
        return val

    def _parse_optional_float(self, raw, field_name):
        """For optional override fields. Returns (True, float) when parsed,
        (True, None) when blank (== use the default), or (False, None) when the
        text is present but invalid (error label set)."""
        txt = (raw or '').strip()
        if not txt:
            return (True, None)
        try:
            val = float(txt)
        except Exception:
            self._show_error('{0} must be a number, or blank to use the default.'
                             .format(field_name))
            return (False, None)
        if val < 0.0:
            self._show_error('{0} must be zero or positive.'.format(field_name))
            return (False, None)
        return (True, val)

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
            self._show_error('Pick a void family type first.')
            return

        default_mm = self._parse_positive_float(
            self.UI_txt_default_mm.Text, 'Default clearance')
        if default_mm is None:
            return
        ok_duct, duct_mm = self._parse_optional_float(
            self.UI_txt_duct_mm.Text, 'Rect duct clearance')
        if not ok_duct:
            return
        ok_other, other_mm = self._parse_optional_float(
            self.UI_txt_other_mm.Text, 'Cable tray clearance')
        if not ok_other:
            return

        bands_mm = []
        for i, box in enumerate(self._band_boxes):
            val = self._parse_positive_float(
                box.Text, 'Round clearance band {0}'.format(i + 1))
            if val is None:
                return
            bands_mm.append(val)

        number_start = self._parse_nonneg_int(
            self.UI_txt_number_start.Text, 'Number start')
        if number_start is None:
            return

        enable_lintel = bool(self.UI_chk_lintel.IsChecked)
        lintel_threshold = self._parse_positive_float(
            self.UI_txt_lintel_threshold.Text, 'Lintel threshold')
        if lintel_threshold is None:
            return
        lintel_height = self._parse_positive_float(
            self.UI_txt_lintel_height.Text, 'Lintel height')
        if lintel_height is None:
            return

        enable_merge = bool(self.UI_chk_merge.IsChecked)
        merge_gap = self._parse_positive_float(
            self.UI_txt_merge_gap.Text, 'Merge gap')
        if merge_gap is None:
            return
        merge_max = self._parse_positive_float(
            self.UI_txt_merge_max.Text, 'Merge max size')
        if merge_max is None:
            return

        self.result_action   = 'detect'
        self.result_link_id   = link_choice.Id
        self.result_symbol_id = family_choice.Id
        self.result_default_mm = default_mm
        self.result_duct_mm   = duct_mm    # None == use default
        self.result_other_mm  = other_mm   # None == use default
        self.result_bands_mm  = bands_mm
        self.result_param_w   = (self.UI_txt_param_w.Text or '').strip() or self._fallback['param_w']
        self.result_param_h   = (self.UI_txt_param_h.Text or '').strip() or self._fallback['param_h']
        self.result_param_d   = (self.UI_txt_param_d.Text or '').strip() or self._fallback['param_d']
        self.result_mark_prefix  = (self.UI_txt_mark_prefix.Text or '').strip()
        self.result_number_start = number_start
        self.result_enable_lintel = enable_lintel
        self.result_lintel_threshold_mm = lintel_threshold
        self.result_lintel_height_mm    = lintel_height
        self.result_enable_merge  = enable_merge
        self.result_merge_gap_mm  = merge_gap
        self.result_merge_max_mm  = merge_max

        self._save_settings()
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
        # result_items : the rows as the user left them (Un-merge replaces
        # merged rows here only); script.py places from this, not the input.
        self.result_items = None

        self._all_items  = list(clashes)
        self._collection = ObservableCollection[ClashResult]()
        self._view       = None
        self._rebuild_collection()
        # Group the grid by the Host <-> MEP category pair.
        self._view = ListCollectionView(self._collection)
        self._view.GroupDescriptions.Add(
            PropertyGroupDescription('CategoryPair'))
        self.UI_results_grid.ItemsSource = self._view
        enable_range_tick(self.UI_results_grid, lambda item: item.IsSelected,
                          self._set_clash_ticks, tick_column=0)
        self._refresh_count()

    # =========================================================================
    # COLLECTION
    # =========================================================================
    def _rebuild_collection(self):
        """Re-sync the ObservableCollection after Python-side IsSelected edits
        (Select All / None / Invert / group toggle / un-merge). NOT needed for
        user checkbox clicks -- TwoWay binding handles those."""
        self._collection.Clear()
        for item in self._all_items:
            self._collection.Add(item)
        if self._view is not None:
            self._view.Refresh()

    def _refresh_count(self):
        total = len(self._all_items)
        sel   = sum(1 for c in self._all_items if c.IsSelected)
        self.UI_count_label.Text = '{0} of {1} selected'.format(sel, total)

    # =========================================================================
    # TOOLBAR HANDLERS
    # =========================================================================
    def _set_clash_ticks(self, items, value):
        for item in items:
            item.IsSelected = value
        # A refill would open every group the user has collapsed: repaint the boxes only.
        pending = [self.UI_results_grid]
        while pending:
            node = pending.pop()
            if isinstance(node, CheckBox):
                bound = node.GetBindingExpression(CheckBox.IsCheckedProperty)
                if bound is not None:       # a group's master box has no binding
                    bound.UpdateTarget()
            for i in range(VisualTreeHelper.GetChildrenCount(node)):
                pending.append(VisualTreeHelper.GetChild(node, i))
        self._refresh_count()

    def UIe_btn_select_all(self, sender, e):
        self._set_clash_ticks(self._all_items, True)

    def UIe_btn_select_none(self, sender, e):
        self._set_clash_ticks(self._all_items, False)

    def UIe_btn_invert(self, sender, e):
        for c in self._all_items:
            c.IsSelected = not c.IsSelected
        self._rebuild_collection()
        self._refresh_count()

    def UIe_row_check_clicked(self, sender, e):
        """User clicked a row checkbox -- binding already updated IsSelected;
        just refresh the count."""
        self._refresh_count()

    def UIe_group_check_clicked(self, sender, e):
        """Master checkbox in a group header -- apply its state to every clash
        in that category-pair group."""
        grp = sender.DataContext          # CollectionViewGroup
        if grp is None:
            return
        state = bool(sender.IsChecked)
        try:
            for item in grp.Items:
                item.IsSelected = state
        except Exception:
            pass
        if self._view is not None:
            self._view.Refresh()          # repaint row checkboxes (no INPC)
        self._refresh_count()

    def UIe_btn_unmerge(self, sender, e):
        """Split each selected merged row back into its source openings."""
        targets = [it for it in list(self.UI_results_grid.SelectedItems)
                   if getattr(it, 'is_merged', False)]
        if not targets:
            return
        for m in targets:
            try:
                idx = self._all_items.index(m)
            except ValueError:
                continue
            members = list(m.merge_members or [])
            if not members:
                continue
            for mem in members:
                mem.IsSelected = m.IsSelected
            self._all_items[idx:idx + 1] = members   # replace merged w/ members
        self._rebuild_collection()
        self._refresh_count()

    # =========================================================================
    # ACTION HANDLERS
    # =========================================================================
    def UIe_btn_place(self, sender, e):
        self.result_action = 'place'
        self.result_items = list(self._all_items)
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.Close()

    def UIe_header_btn_close(self, sender, e):
        self.result_action = None
        self.Close()
