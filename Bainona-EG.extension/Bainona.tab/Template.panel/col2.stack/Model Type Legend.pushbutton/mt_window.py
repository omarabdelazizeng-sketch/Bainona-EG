# -*- coding: utf-8 -*-
# mt_window.py -- WPF window for Model Type Legend. NO Revit writes here.
# Author: Omar Abdelaziz

import os

import wpf
from pyrevit import script as pyscript
from bainona.wpf import OABaseWindow
from bainona.legend import get_text_note_types

PATH_XAML = os.path.join(os.path.dirname(__file__), 'ModelTypeLegendUI.xaml')

SPACING_OPTIONS = ['Compact', 'Spaced']


class OA_ModelTypeLegendWindow(OABaseWindow):
    """
    Settings dialog for the Model Type Legend tool.

    Collects user input only. On Generate, validates and stashes choices into
    self.result_params (a dict) and closes; None if cancelled.
    """

    def __init__(self, doc):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_ModelTypeLegendWindow, self).__init__()   # injects OAStyles

        self.doc           = doc
        self.result_params = None
        self.config        = pyscript.get_config()

        self._text_types = get_text_note_types(doc)

        self._populate_combos()
        self._load_settings()

    # =========================================================================
    # SETUP
    # =========================================================================

    def _populate_combos(self):
        self.UI_cmb_spacing.ItemsSource = SPACING_OPTIONS
        self.UI_cmb_spacing.SelectedIndex = 0

        names = sorted(self._text_types.keys())
        self.UI_cmb_textstyle.ItemsSource = names
        if names:
            self.UI_cmb_textstyle.SelectedIndex = 0

    def _cfg_get(self, key, default):
        try:
            val = getattr(self.config, key)
            return default if val is None else val
        except Exception:
            return default

    def _load_settings(self):
        self.UI_chk_walls.IsChecked    = bool(self._cfg_get('mt_walls', True))
        self.UI_chk_floors.IsChecked   = bool(self._cfg_get('mt_floors', False))
        self.UI_chk_ceilings.IsChecked = bool(self._cfg_get('mt_ceilings', False))
        self.UI_chk_roofs.IsChecked    = bool(self._cfg_get('mt_roofs', False))
        self.UI_chk_bold.IsChecked     = bool(self._cfg_get('mt_bold', True))
        self.UI_chk_buildup.IsChecked  = bool(self._cfg_get('mt_buildup', False))
        self.UI_chk_used_only.IsChecked = bool(self._cfg_get('mt_used_only', False))

        self.UI_txt_gap.Text     = str(self._cfg_get('mt_gap', '2600'))
        self.UI_txt_columns.Text = str(self._cfg_get('mt_columns', '1'))
        self.UI_txt_col_gap.Text = str(self._cfg_get('mt_col_gap', '9000'))

        prev_spacing = self._cfg_get('mt_spacing', None)
        if prev_spacing in SPACING_OPTIONS:
            self.UI_cmb_spacing.SelectedItem = prev_spacing

        prev_style = self._cfg_get('mt_text_style', None)
        if prev_style and prev_style in self._text_types:
            self.UI_cmb_textstyle.SelectedItem = prev_style

    def _save_settings(self):
        try:
            self.config.mt_walls    = bool(self.UI_chk_walls.IsChecked)
            self.config.mt_floors   = bool(self.UI_chk_floors.IsChecked)
            self.config.mt_ceilings = bool(self.UI_chk_ceilings.IsChecked)
            self.config.mt_roofs    = bool(self.UI_chk_roofs.IsChecked)
            self.config.mt_bold     = bool(self.UI_chk_bold.IsChecked)
            self.config.mt_buildup  = bool(self.UI_chk_buildup.IsChecked)
            self.config.mt_used_only = bool(self.UI_chk_used_only.IsChecked)
            self.config.mt_gap      = self.UI_txt_gap.Text
            self.config.mt_columns  = self.UI_txt_columns.Text
            self.config.mt_col_gap  = self.UI_txt_col_gap.Text
            self.config.mt_spacing  = self.UI_cmb_spacing.SelectedItem
            self.config.mt_text_style = self.UI_cmb_textstyle.SelectedItem
            pyscript.save_config()
        except Exception:
            pass

    # =========================================================================
    # HELPERS
    # =========================================================================

    def _read_float(self, textbox, label, minimum=0.0):
        try:
            val = float(textbox.Text)
        except (ValueError, TypeError):
            self._alert('"{0}" must be a number.'.format(label))
            return None
        if val < minimum:
            self._alert('"{0}" must be at least {1}.'.format(label, minimum))
            return None
        return val

    # =========================================================================
    # EVENTS
    # =========================================================================

    def UIe_btn_ok(self, sender, e):
        inc_w = bool(self.UI_chk_walls.IsChecked)
        inc_f = bool(self.UI_chk_floors.IsChecked)
        inc_c = bool(self.UI_chk_ceilings.IsChecked)
        inc_r = bool(self.UI_chk_roofs.IsChecked)
        if not (inc_w or inc_f or inc_c or inc_r):
            self._alert('Pick at least one category.')
            return

        style_name = self.UI_cmb_textstyle.SelectedItem
        if not style_name or style_name not in self._text_types:
            self._alert('Pick a label text style.')
            return

        gap     = self._read_float(self.UI_txt_gap, 'Label gap')
        columns = self._read_float(self.UI_txt_columns, 'Columns', 1)
        col_gap = self._read_float(self.UI_txt_col_gap, 'Column gap')
        if None in (gap, columns, col_gap):
            return

        self.result_params = {
            'include_walls':    inc_w,
            'include_floors':   inc_f,
            'include_ceilings': inc_c,
            'include_roofs':    inc_r,
            'spacing':          self.UI_cmb_spacing.SelectedItem or 'Compact',
            'text_type_id':     self._text_types[style_name].Id,
            'bold':             bool(self.UI_chk_bold.IsChecked),
            'include_buildup':  bool(self.UI_chk_buildup.IsChecked),
            'used_only':        bool(self.UI_chk_used_only.IsChecked),
            'gap_mm':           gap,
            'columns':          int(columns),
            'col_gap_mm':       col_gap,
        }
        self._save_settings()
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.Close()

    # UIe_header_* handlers inherited from OABaseWindow.
