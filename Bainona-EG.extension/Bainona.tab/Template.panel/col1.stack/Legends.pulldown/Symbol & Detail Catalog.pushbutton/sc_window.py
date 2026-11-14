# -*- coding: utf-8 -*-
# sc_window.py -- WPF window for Symbol & Detail Catalog. NO Revit writes here.
# Author: Omar Abdelaziz

import os
import math

import wpf
from System.Windows import Thickness
from System.Windows.Controls import CheckBox
from Autodesk.Revit.DB import BuiltInCategory
from pyrevit import script as pyscript
from bainona.wpf import OABaseWindow
from bainona.legend import get_text_note_types

PATH_XAML = os.path.join(os.path.dirname(__file__), 'SymbolCatalogUI.xaml')


# (display label, BuiltInCategory, default-checked)
CATEGORY_DEFS = [
    ('Detail Items',          BuiltInCategory.OST_DetailComponents,        True),
    ('Door Tags',             BuiltInCategory.OST_DoorTags,                True),
    ('Window Tags',           BuiltInCategory.OST_WindowTags,              True),
    ('Room Tags',             BuiltInCategory.OST_RoomTags,                True),
    ('Area Tags',             BuiltInCategory.OST_AreaTags,                False),
    ('Wall Tags',             BuiltInCategory.OST_WallTags,                True),
    ('Curtain Panel Tags',    BuiltInCategory.OST_CurtainWallPanelTags,    False),
    ('Section Heads',         BuiltInCategory.OST_SectionHeads,            True),
    ('Callout Heads',         BuiltInCategory.OST_CalloutHeads,            True),
    ('Ceiling Tags',          BuiltInCategory.OST_CeilingTags,             False),
    ('Furniture Tags',        BuiltInCategory.OST_FurnitureTags,           False),
    ('Plumbing Fixture Tags', BuiltInCategory.OST_PlumbingFixtureTags,     False),
    ('Reference Viewers',     BuiltInCategory.OST_ReferenceViewerSymbol,   False),
    ('Grid Heads',            BuiltInCategory.OST_GridHeads,               True),
    ('Level Heads',           BuiltInCategory.OST_LevelHeads,              True),
    ('Spot Elevation Symbols', BuiltInCategory.OST_SpotElevSymbols,        False),
    ('Elevation Marks',       BuiltInCategory.OST_ElevationMarks,          True),
    ('Stairs Tags',           BuiltInCategory.OST_StairsTags,              False),
    ('Structural Framing Tags', BuiltInCategory.OST_StructuralFramingTags, False),
    ('Viewport Labels',       BuiltInCategory.OST_ViewportLabel,           False),
]


class OA_SymbolCatalogWindow(OABaseWindow):
    """
    Settings dialog for the Symbol & Detail Catalog tool.

    Builds a checkbox per supported category, then stashes the chosen
    categories + layout options into self.result_params on Generate.
    self.result_params is None if the user cancelled.
    """

    def __init__(self, doc):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_SymbolCatalogWindow, self).__init__()   # injects OAStyles

        self.doc           = doc
        self.result_params = None
        self.config        = pyscript.get_config()

        self._text_types = get_text_note_types(doc)
        self._cat_boxes  = []   # (CheckBox, BuiltInCategory)

        self._populate_text_styles()
        self._build_category_list()
        self._load_settings()

    # =========================================================================
    # SETUP
    # =========================================================================

    def _populate_text_styles(self):
        names = sorted(self._text_types.keys())
        self.UI_cmb_textstyle.ItemsSource = names
        if names:
            self.UI_cmb_textstyle.SelectedIndex = 0

    def _build_category_list(self):
        for label, bic, default in CATEGORY_DEFS:
            cb = CheckBox()
            cb.Content   = label
            cb.IsChecked = default
            cb.Margin    = Thickness(0, 2, 0, 2)
            self.UI_cat_panel.Children.Add(cb)
            self._cat_boxes.append((cb, bic))

    def _cfg_get(self, key, default):
        try:
            val = getattr(self.config, key)
            return default if val is None else val
        except Exception:
            return default

    def _load_settings(self):
        self.UI_chk_group.IsChecked    = bool(self._cfg_get('sc_group', True))
        self.UI_chk_autoview.IsChecked = bool(self._cfg_get('sc_autoview', False))
        self.UI_txt_columns.Text    = str(self._cfg_get('sc_columns', '1'))
        self.UI_txt_row_offset.Text = str(self._cfg_get('sc_row_offset', '1500'))
        self.UI_txt_gap.Text        = str(self._cfg_get('sc_gap', '500'))
        self.UI_txt_col_gap.Text    = str(self._cfg_get('sc_col_gap', '6000'))

        prev_style = self._cfg_get('sc_text_style', None)
        if prev_style and prev_style in self._text_types:
            self.UI_cmb_textstyle.SelectedItem = prev_style

        prev_cats = self._cfg_get('sc_categories', None)
        if prev_cats:
            try:
                wanted = set(str(prev_cats).split('|'))
                for cb, bic in self._cat_boxes:
                    cb.IsChecked = (str(bic) in wanted)
            except Exception:
                pass

    def _save_settings(self, chosen_bics):
        try:
            self.config.sc_group    = bool(self.UI_chk_group.IsChecked)
            self.config.sc_autoview = bool(self.UI_chk_autoview.IsChecked)
            self.config.sc_columns    = self.UI_txt_columns.Text
            self.config.sc_row_offset = self.UI_txt_row_offset.Text
            self.config.sc_gap        = self.UI_txt_gap.Text
            self.config.sc_col_gap    = self.UI_txt_col_gap.Text
            self.config.sc_text_style = self.UI_cmb_textstyle.SelectedItem
            self.config.sc_categories = '|'.join(str(b) for b in chosen_bics)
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
        if math.isnan(val) or math.isinf(val):
            self._alert('"{0}" must be a finite number.'.format(label))
            return None
        if val < minimum:
            self._alert('"{0}" must be at least {1}.'.format(label, minimum))
            return None
        return val

    # =========================================================================
    # EVENTS
    # =========================================================================

    def UIe_btn_all(self, sender, e):
        for cb, _ in self._cat_boxes:
            cb.IsChecked = True

    def UIe_btn_none(self, sender, e):
        for cb, _ in self._cat_boxes:
            cb.IsChecked = False

    def UIe_btn_ok(self, sender, e):
        chosen = [bic for cb, bic in self._cat_boxes if cb.IsChecked]
        if not chosen:
            self._alert('Pick at least one category.')
            return

        style_name = self.UI_cmb_textstyle.SelectedItem
        if not style_name or style_name not in self._text_types:
            self._alert('Pick a label text style.')
            return

        columns    = self._read_float(self.UI_txt_columns, 'Columns', 1)
        row_offset = self._read_float(self.UI_txt_row_offset, 'Row offset')
        gap        = self._read_float(self.UI_txt_gap, 'Label gap')
        col_gap    = self._read_float(self.UI_txt_col_gap, 'Column gap')
        if None in (columns, row_offset, gap, col_gap):
            return
        if columns != int(columns):
            self._alert('Columns must be a whole number (1 or greater).')
            return
        if row_offset <= 0:
            self._alert('Row offset must be greater than zero.')
            return

        self.result_params = {
            'categories':    chosen,
            'group_by_cat':  bool(self.UI_chk_group.IsChecked),
            'auto_view':     bool(self.UI_chk_autoview.IsChecked),
            'text_type_id':  self._text_types[style_name].Id,
            'columns':       int(columns),
            'row_offset_mm': row_offset,
            'gap_mm':        gap,
            'col_gap_mm':    col_gap,
        }
        self._save_settings(chosen)
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.Close()

    # UIe_header_* handlers inherited from OABaseWindow.
