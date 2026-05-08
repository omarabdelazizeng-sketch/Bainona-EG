# -*- coding: ascii -*-
# ramp_window.py -- WPF window for Ramp Builder. NO Revit writes here.
# All button handlers stash the user's choices into self.result_* and call
# self.Close(). script.py reads result_* after ShowDialog() and does all
# Revit API work there.

import os
import traceback
import time

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System import Uri, UriKind
from System.Windows import Window, ResourceDictionary, MessageBox, MessageBoxButton, MessageBoxImage
from Autodesk.Revit.DB import FilteredElementCollector, Level
from pyrevit import forms, script as pyscript

import ramp_standards
import ramp_logic

PATH_XAML = os.path.join(os.path.dirname(__file__), 'ramp_ui.xaml')
LOG_PATH = os.path.join(os.path.dirname(__file__), 'ramp_log.txt')

def _log(msg):
    with open(LOG_PATH, 'a') as f:
        f.write(msg + '\n')


def _safe_float(text, default):
    try:
        return float(text)
    except (ValueError, TypeError):
        return default


class RampBuilderWindow(forms.WPFWindow):
    """
    Data-collection window. No Revit writes happen here.
    After ShowDialog() the caller reads:
        result_action         : 'create' or None (cancelled)
        result_lines          : list of CurveElement
        result_width          : float (display units)
        result_base_level_id  : ElementId
        result_base_offset    : float (display units, signed)
        result_top_level_id   : ElementId
        result_top_offset     : float (display units, signed)
        result_align          : int  (-1 left / 0 center / 1 right)
        result_floor_type_id  : ElementId
        result_standard       : RampStandard or None
    """

    def __init__(self, doc, uidoc):
        _log("--- INIT STARTED ---")
        forms.WPFWindow.__init__(self, PATH_XAML)

        # Inject shared styles (relative URIs fail in PyRevit)
        style_path = os.path.abspath(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'lib', 'OAStyles.xaml'))
        _log("Style path: " + style_path)
        if os.path.exists(style_path):
            res_dict = ResourceDictionary()
            res_dict.Source = Uri(style_path, UriKind.Absolute)
            self.Resources.MergedDictionaries.Add(res_dict)
            _log("Styles loaded.")

        self.doc    = doc
        self.uidoc  = uidoc
        self.config = pyscript.get_config()
        self._init_time = time.time()

        self.Loaded += self._on_loaded
        self.Closed += self._on_closed


        # Result fields read by script.py after ShowDialog
        self.result_action        = None
        self.result_lines         = []
        self.result_width         = 0.0
        self.result_base_level_id = None
        self.result_base_offset   = 0.0
        self.result_top_level_id  = None
        self.result_top_offset    = 0.0
        self.result_align         = 0
        self.result_floor_type_id = None
        self.result_standard      = None

        self._selected_lines = []

        self._load_standards()
        self._load_floor_types()
        self._load_levels()
        self._restore_config()
        _log("--- INIT FINISHED ---")

    def _on_loaded(self, sender, e):
        _log("WINDOW LOADED EVENT FIRED")

    def _on_closed(self, sender, e):
        _log("WINDOW CLOSED EVENT FIRED. result_action=" + str(self.result_action))

    # =========================================================================
    # SETUP
    # =========================================================================

    def _load_standards(self):
        try:
            standards = ramp_standards.get_all_standards()
            self.UI_combo_standards.ItemsSource = standards
            if standards:
                last = self.config.get_option('ramp_last_standard', '')
                idx  = next((i for i, s in enumerate(standards) if s.Name == last), 0)
                self.UI_combo_standards.SelectedIndex = idx
        except Exception:
            pass

    def _load_floor_types(self):
        try:
            self._floor_types = ramp_logic.get_floor_types(self.doc)
            self.UI_combo_types.ItemsSource = self._floor_types
            if self._floor_types:
                last_id = self.config.get_option('ramp_last_type_id', -1)
                idx = next(
                    (i for i, t in enumerate(self._floor_types)
                     if t.Id.IntegerValue == last_id),
                    0
                )
                self.UI_combo_types.SelectedIndex = idx
        except Exception:
            self._floor_types = []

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

            # Default base: active view's associated level, else lowest
            base_idx = 0
            try:
                gen_lv = getattr(self.doc.ActiveView, 'GenLevel', None)
                if gen_lv:
                    base_idx = next(
                        (i for i, lv in enumerate(self._levels)
                         if lv.Id == gen_lv.Id),
                        0
                    )
            except Exception:
                pass

            # Default top: one level above base, or same if only one level
            top_idx = min(base_idx + 1, len(self._levels) - 1)

            # Restore from config if available
            saved_base = self.config.get_option('ramp_base_level', '')
            saved_top  = self.config.get_option('ramp_top_level', '')
            if saved_base:
                found = next((i for i, lv in enumerate(self._levels) if lv.Name == saved_base), -1)
                if found >= 0:
                    base_idx = found
            if saved_top:
                found = next((i for i, lv in enumerate(self._levels) if lv.Name == saved_top), -1)
                if found >= 0:
                    top_idx = found

            self.UI_combo_base_level.SelectedIndex = base_idx
            self.UI_combo_top_level.SelectedIndex  = top_idx

        except Exception:
            self._levels = []

    def _restore_config(self):
        try:
            self.UI_txt_width.Text       = self.config.get_option('ramp_width', '1.5')
            self.UI_txt_base_offset.Text = self.config.get_option('ramp_base_offset', '0.0')
            self.UI_txt_top_offset.Text  = self.config.get_option('ramp_top_offset', '0.0')
        except Exception:
            pass

    def _save_config(self, width, base_offset, top_offset):
        try:
            self.config.ramp_width       = str(width)
            self.config.ramp_base_offset = str(base_offset)
            self.config.ramp_top_offset  = str(top_offset)
            if self.UI_combo_types.SelectedItem:
                self.config.ramp_last_type_id = \
                    self.UI_combo_types.SelectedItem.Id.IntegerValue
            if self.UI_combo_standards.SelectedItem:
                self.config.ramp_last_standard = \
                    self.UI_combo_standards.SelectedItem.Name
            if self.UI_combo_base_level.SelectedItem:
                self.config.ramp_base_level = \
                    self.UI_combo_base_level.SelectedItem.Name
            if self.UI_combo_top_level.SelectedItem:
                self.config.ramp_top_level = \
                    self.UI_combo_top_level.SelectedItem.Name
            pyscript.save_config()
        except Exception:
            pass

    # =========================================================================
    # HEADER
    # =========================================================================

    def UIe_header_drag(self, sender, e):
        self.DragMove()

    def UIe_header_btn_close(self, sender, e):
        self.Close()

    # =========================================================================
    # STANDARDS
    # =========================================================================

    def UIe_btn_upload_standard(self, sender, e):
        try:
            file_path = forms.pick_file(file_ext='json')
            if file_path:
                ramp_standards.upload_standard(file_path)
                self._load_standards()
                self.UI_status_label.Text = 'Standard uploaded.'
        except Exception:
            self.UI_status_label.Text = 'Upload failed: ' + traceback.format_exc().splitlines()[-1]

    # =========================================================================
    # PICK LINES
    # =========================================================================

    def UIe_btn_pick_lines(self, sender, e):
        self.hide()
        try:
            lines = ramp_logic.pick_lines(self.uidoc)
        except Exception:
            lines = []
        self.show()

        if lines:
            self._selected_lines = lines
            self.UI_lbl_lines.Text = '{0} line(s) selected.'.format(len(lines))
        else:
            self._selected_lines = []
            self.UI_lbl_lines.Text = 'No lines selected.'

    # =========================================================================
    # SWAP LEVELS
    # =========================================================================

    def UIe_btn_swap_elev(self, sender, e):
        base_item   = self.UI_combo_base_level.SelectedItem
        top_item    = self.UI_combo_top_level.SelectedItem
        base_offset = self.UI_txt_base_offset.Text
        top_offset  = self.UI_txt_top_offset.Text

        self.UI_combo_base_level.SelectedItem = top_item
        self.UI_combo_top_level.SelectedItem  = base_item
        self.UI_txt_base_offset.Text = top_offset
        self.UI_txt_top_offset.Text  = base_offset

    # =========================================================================
    # CREATE -- stash results only, NO Revit API calls
    # =========================================================================

    def UIe_btn_create(self, sender, e):
        # Ignore clicks that happen instantly (ghost clicks or enter key propagation)
        if time.time() - self._init_time < 0.5:
            _log("Ignored ghost click on Create button.")
            return

        import traceback
        _log("UIe_btn_create CALLED. Stack trace:\n" + "".join(traceback.format_stack()))
        # Keep this handler as thin as possible - just stash and close.
        # All validation happens in script.py after ShowDialog returns,
        # where TaskDialog and output work reliably.
        try:
            align = 0
            if self.UI_rad_left.IsChecked:
                align = -1
            elif self.UI_rad_right.IsChecked:
                align = 1

            self.result_action        = 'create'
            self.result_lines         = list(self._selected_lines)
            self.result_floor_type_id = (self.UI_combo_types.SelectedItem.Id
                                         if self.UI_combo_types.SelectedItem else None)
            self.result_base_level_id = (self.UI_combo_base_level.SelectedItem.Id
                                         if self.UI_combo_base_level.SelectedItem else None)
            self.result_base_offset   = _safe_float(self.UI_txt_base_offset.Text, 0.0)
            self.result_top_level_id  = (self.UI_combo_top_level.SelectedItem.Id
                                         if self.UI_combo_top_level.SelectedItem else None)
            self.result_top_offset    = _safe_float(self.UI_txt_top_offset.Text, 0.0)
            self.result_width         = _safe_float(self.UI_txt_width.Text, 1.5)
            self.result_align         = align
            self.result_standard      = self.UI_combo_standards.SelectedItem

            self._save_config(self.result_width, self.result_base_offset, self.result_top_offset)
            self.Close()
        except Exception:
            MessageBox.Show(
                traceback.format_exc(),
                'Ramp Builder',
                MessageBoxButton.OK,
                MessageBoxImage.Error
            )
