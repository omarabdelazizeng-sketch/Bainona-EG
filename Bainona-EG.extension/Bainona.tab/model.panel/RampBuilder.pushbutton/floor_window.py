# -*- coding: ascii -*-
# floor_window.py -- WPF settings window for Floor From Line. NO Revit writes here.

import os
import re
import traceback

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

from pyrevit import script as pyscript  # must come before 'import wpf' to init PyRevit paths

import wpf
from System import Uri, UriKind
from System.Windows import Window, WindowState, ResourceDictionary, MessageBox, MessageBoxButton, MessageBoxImage
from System.Windows.Input import MouseButtonState
from Microsoft.Win32 import OpenFileDialog
from Autodesk.Revit.DB import FilteredElementCollector, Level, FloorType
import ramp_standards

PATH_XAML = os.path.join(os.path.dirname(__file__), 'floor_ui.xaml')

# feet per unit
_TO_FEET = {
    'mm': 1.0 / 304.8,
    'cm': 1.0 / 30.48,
    'm':  1.0 / 0.3048,
    'ft': 1.0,
    'in': 1.0 / 12.0,
}


def _parse_to_internal(text):
    """Parse a length string to internal Revit feet.
    Supports: 2000mm  200cm  2m  6ft  48in  — no unit defaults to mm.
    Negative values allowed (for offsets).
    Returns None if the text cannot be parsed."""
    text = text.strip().lower().replace(',', '.')
    m = re.match(r'^(-?[0-9]*\.?[0-9]+)\s*(mm|cm|m|ft|in)?$', text)
    if not m:
        return None
    value = float(m.group(1))
    unit  = m.group(2) or 'mm'
    return value * _TO_FEET[unit]


def _get_unit_label(doc):
    """Return the document's length display unit as a short string."""
    try:
        from Autodesk.Revit.DB import SpecTypeId
        units = doc.GetUnits()
        fmt   = units.GetFormatOptions(SpecTypeId.Length)
        s     = fmt.GetUnitTypeId().TypeId.lower()
        if 'millimeter' in s: return 'mm'
        if 'centimeter' in s: return 'cm'
        if 'meter'      in s: return 'm'
        if 'foot' in s or 'feet' in s: return 'ft'
        if 'inch'       in s: return 'in'
        return ''
    except Exception:
        try:
            from Autodesk.Revit.DB import UnitType
            units = doc.GetUnits()
            fmt   = units.GetFormatOptions(UnitType.UT_Length)
            s     = fmt.DisplayUnits.ToString().upper()
            if 'MILLIMETER' in s: return 'mm'
            if 'CENTIMETER' in s: return 'cm'
            if 'METER'      in s: return 'm'
            if 'FEET' in s or 'FOOT' in s: return 'ft'
            if 'INCH'       in s: return 'in'
            return ''
        except Exception:
            return ''


class FloorFromLineWindow(Window):

    def __init__(self, doc):
        wpf.LoadComponent(self, PATH_XAML)

        style_path = os.path.abspath(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'lib', 'OAStyles.xaml'))
        if os.path.exists(style_path):
            res_dict = ResourceDictionary()
            res_dict.Source = Uri(style_path, UriKind.Absolute)
            self.Resources.MergedDictionaries.Add(res_dict)

        self.doc    = doc
        self.config = pyscript.get_config()

        # Result fields — width and offsets are stored as internal feet
        self.result_action        = None
        self.result_width         = 0.0
        self.result_align         = 0
        self.result_floor_type_id = None
        self.result_base_level_id = None
        self.result_base_offset   = 0.0
        self.result_top_level_id  = None
        self.result_top_offset    = 0.0
        self.result_standard      = None

        # Show current doc unit in the width label
        unit = _get_unit_label(doc)
        if unit:
            self.UI_lbl_width.Text = 'Width ({0})'.format(unit)

        self._load_floor_types()
        self._load_levels()
        self._restore_config()
        self._load_standards()

    # =========================================================================
    # SETUP
    # =========================================================================

    def _load_standards(self):
        try:
            standards = ramp_standards.get_all_standards()
            self.UI_combo_standards.ItemsSource = standards
            if standards:
                last = self.config.get_option('ffl_last_standard', '')
                idx  = next((i for i, s in enumerate(standards) if s.Name == last), 0)
                self.UI_combo_standards.SelectedIndex = idx
        except Exception:
            pass

    def _load_floor_types(self):
        try:
            types = [t for t in FilteredElementCollector(self.doc)
                     .OfClass(FloorType).ToElements() if t.IsValidObject]
            self.UI_combo_types.ItemsSource = types
            if types:
                last_id = self.config.get_option('ffl_last_type_id', -1)
                idx = next((i for i, t in enumerate(types)
                            if t.Id.IntegerValue == last_id), 0)
                self.UI_combo_types.SelectedIndex = idx
        except Exception:
            pass

    def _load_levels(self):
        try:
            levels = sorted(
                FilteredElementCollector(self.doc).OfClass(Level).ToElements(),
                key=lambda lv: lv.Elevation
            )
            self._levels = list(levels)
            self.UI_combo_base_level.ItemsSource = self._levels
            self.UI_combo_top_level.ItemsSource  = self._levels
            if not self._levels:
                return

            base_idx = 0
            top_idx  = min(1, len(self._levels) - 1)
            try:
                gen_lv = getattr(self.doc.ActiveView, 'GenLevel', None)
                if gen_lv:
                    base_idx = next(
                        (i for i, lv in enumerate(self._levels) if lv.Id == gen_lv.Id), 0)
                    top_idx = min(base_idx + 1, len(self._levels) - 1)
            except Exception:
                pass

            saved_base = self.config.get_option('ffl_base_level', '')
            saved_top  = self.config.get_option('ffl_top_level', '')
            if saved_base:
                found = next((i for i, lv in enumerate(self._levels)
                              if lv.Name == saved_base), -1)
                if found >= 0:
                    base_idx = found
            if saved_top:
                found = next((i for i, lv in enumerate(self._levels)
                              if lv.Name == saved_top), -1)
                if found >= 0:
                    top_idx = found

            self.UI_combo_base_level.SelectedIndex = base_idx
            self.UI_combo_top_level.SelectedIndex  = top_idx
        except Exception:
            self._levels = []

    def _restore_config(self):
        try:
            self.UI_txt_width.Text       = self.config.get_option('ffl_width_raw',       '1500')
            self.UI_txt_base_offset.Text = self.config.get_option('ffl_base_offset_raw', '0')
            self.UI_txt_top_offset.Text  = self.config.get_option('ffl_top_offset_raw',  '0')
            check_enabled = bool(self.config.get_option('ffl_check_enabled', False))
            self.UI_chk_standards.IsChecked      = check_enabled
            self.UI_standards_row.IsEnabled      = check_enabled
            self.UI_standards_row.Opacity        = 1.0 if check_enabled else 0.35
        except Exception:
            pass

    def _save_config(self):
        try:
            self.config.ffl_width_raw       = self.UI_txt_width.Text
            self.config.ffl_base_offset_raw = self.UI_txt_base_offset.Text
            self.config.ffl_top_offset_raw  = self.UI_txt_top_offset.Text
            if self.UI_combo_types.SelectedItem:
                self.config.ffl_last_type_id = \
                    self.UI_combo_types.SelectedItem.Id.IntegerValue
            if self.UI_combo_base_level.SelectedItem:
                self.config.ffl_base_level = self.UI_combo_base_level.SelectedItem.Name
            if self.UI_combo_top_level.SelectedItem:
                self.config.ffl_top_level = self.UI_combo_top_level.SelectedItem.Name
            if self.UI_combo_standards.SelectedItem:
                self.config.ffl_last_standard = self.UI_combo_standards.SelectedItem.Name
            self.config.ffl_check_enabled = bool(self.UI_chk_standards.IsChecked)
            pyscript.save_config()
        except Exception:
            pass

    # =========================================================================
    # HEADER CHROME
    # =========================================================================

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()

    def UIe_header_btn_minimize(self, sender, e):
        self.WindowState = WindowState.Minimized

    def UIe_header_btn_maximize(self, sender, e):
        if self.WindowState == WindowState.Maximized:
            self.WindowState = WindowState.Normal
            self.UI_btn_maximize.Content = u'□'
        else:
            self.WindowState = WindowState.Maximized
            self.UI_btn_maximize.Content = u'❐'

    def UIe_header_btn_close(self, sender, e):
        self.Close()

    # =========================================================================
    # SWAP LEVELS
    # =========================================================================

    def UIe_btn_swap_levels(self, sender, e):
        base_item   = self.UI_combo_base_level.SelectedItem
        top_item    = self.UI_combo_top_level.SelectedItem
        base_offset = self.UI_txt_base_offset.Text
        top_offset  = self.UI_txt_top_offset.Text
        self.UI_combo_base_level.SelectedItem = top_item
        self.UI_combo_top_level.SelectedItem  = base_item
        self.UI_txt_base_offset.Text = top_offset
        self.UI_txt_top_offset.Text  = base_offset

    # =========================================================================
    # CREATE
    # =========================================================================

    def UIe_chk_standards_changed(self, sender, e):
        enabled = bool(self.UI_chk_standards.IsChecked)
        self.UI_standards_row.IsEnabled = enabled
        self.UI_standards_row.Opacity   = 1.0 if enabled else 0.35

    def UIe_btn_upload_standard(self, sender, e):
        try:
            dlg = OpenFileDialog()
            dlg.Title  = 'Select Standard JSON File'
            dlg.Filter = 'JSON Files (*.json)|*.json'
            if dlg.ShowDialog() == True:
                ramp_standards.upload_standard(dlg.FileName)
                self._load_standards()
        except Exception:
            pass

    def UIe_btn_create(self, sender, e):
        try:
            width_ft = _parse_to_internal(self.UI_txt_width.Text)
            if width_ft is None or width_ft <= 0:
                MessageBox.Show(
                    'Invalid width.\n\nExamples: 2000mm   200cm   2m   6ft\nNo unit = mm.',
                    'Ramp Builder', MessageBoxButton.OK, MessageBoxImage.Warning)
                return

            base_off_ft = _parse_to_internal(self.UI_txt_base_offset.Text)
            if base_off_ft is None:
                base_off_ft = 0.0

            top_off_ft = _parse_to_internal(self.UI_txt_top_offset.Text)
            if top_off_ft is None:
                top_off_ft = 0.0

            align = 0
            if self.UI_rad_left.IsChecked:
                align = -1
            elif self.UI_rad_right.IsChecked:
                align = 1

            self.result_action        = 'create'
            self.result_width         = width_ft
            self.result_align         = align
            self.result_floor_type_id = (self.UI_combo_types.SelectedItem.Id
                                         if self.UI_combo_types.SelectedItem else None)
            self.result_base_level_id = (self.UI_combo_base_level.SelectedItem.Id
                                         if self.UI_combo_base_level.SelectedItem else None)
            self.result_base_offset   = base_off_ft
            self.result_top_level_id  = (self.UI_combo_top_level.SelectedItem.Id
                                         if self.UI_combo_top_level.SelectedItem else None)
            self.result_top_offset    = top_off_ft

            self.result_standard      = (self.UI_combo_standards.SelectedItem
                                         if self.UI_chk_standards.IsChecked else None)

            self._save_config()
            self.Close()
        except Exception:
            tb = traceback.format_exc()
            MessageBox.Show(tb, 'Ramp Builder', MessageBoxButton.OK, MessageBoxImage.Error)

    # =========================================================================
    # CANCEL
    # =========================================================================

    def UIe_btn_cancel(self, sender, e):
        self.Close()
