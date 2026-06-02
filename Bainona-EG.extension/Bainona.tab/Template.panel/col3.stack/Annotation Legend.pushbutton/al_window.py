# -*- coding: utf-8 -*-
# al_window.py -- WPF window for Annotation Legend. NO Revit writes here.
# Author: Omar Abdelaziz

import os

import wpf
from pyrevit import script as pyscript

from Autodesk.Revit.DB import (
    BuiltInParameter,
    FilteredElementCollector,
    ModelTextType,
)

from bainona.wpf import OABaseWindow
from bainona.legend import get_text_note_types

PATH_XAML = os.path.join(os.path.dirname(__file__), 'AnnotationLegendUI.xaml')


class OA_AnnotationLegendWindow(OABaseWindow):
    """
    Settings dialog for the Annotation Legend tool.

    Collects user input only. On Generate, validates the numeric fields,
    stashes choices into self.result_params (a dict) and closes.
    self.result_params is None if the user cancelled.
    """

    def __init__(self, doc):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_AnnotationLegendWindow, self).__init__()   # injects OAStyles

        self.doc           = doc
        self.result_params = None
        self.config        = pyscript.get_config()

        # name -> TextNoteType, used to resolve the 2D combo selection to an Id
        self._text_types        = get_text_note_types(doc)
        # name -> ModelTextType, used to resolve the 3D combo selection to an Id
        self._model_text_types  = {}

        self._populate_text_styles()
        self._populate_3d_types()
        self._load_settings()

    # =========================================================================
    # SETUP
    # =========================================================================

    def _populate_text_styles(self):
        names = sorted(self._text_types.keys())
        self.UI_cmb_textstyle.ItemsSource = names
        if names:
            self.UI_cmb_textstyle.SelectedIndex = 0

    def _populate_3d_types(self):
        """Collect all ModelTextType elements and fill the 3D-type combo."""
        types = {}
        for mtt in FilteredElementCollector(self.doc).OfClass(ModelTextType):
            try:
                name = mtt.get_Parameter(
                    BuiltInParameter.SYMBOL_NAME_PARAM).AsString()
            except Exception:
                name = None
            if name:
                types[name] = mtt
        self._model_text_types = types
        names = sorted(types.keys())
        self.UI_cmb_3d_type.ItemsSource = names
        if names:
            self.UI_cmb_3d_type.SelectedIndex = 0

    def _cfg_get(self, key, default):
        try:
            val = getattr(self.config, key)
            return default if val is None else val
        except Exception:
            return default

    def _load_settings(self):
        # mode checkboxes
        self.UI_chk_2d.IsChecked = bool(self._cfg_get('al_2d', True))
        self.UI_chk_3d.IsChecked = bool(self._cfg_get('al_3d', False))

        # include checkboxes
        self.UI_chk_text.IsChecked = bool(self._cfg_get('al_inc_text', True))
        self.UI_chk_line.IsChecked = bool(self._cfg_get('al_inc_line', True))
        self.UI_chk_fill.IsChecked = bool(self._cfg_get('al_inc_fill', True))
        self.UI_chk_dim.IsChecked  = bool(self._cfg_get('al_inc_dim', True))
        self.UI_chk_bold.IsChecked = bool(self._cfg_get('al_bold', True))

        # spacing fields
        self.UI_txt_swatch_w.Text   = str(self._cfg_get('al_swatch_w', '2000'))
        self.UI_txt_box_h.Text      = str(self._cfg_get('al_box_h', '800'))
        self.UI_txt_row_offset.Text = str(self._cfg_get('al_row_offset', '1500'))
        self.UI_txt_gap.Text        = str(self._cfg_get('al_gap', '500'))
        self.UI_txt_columns.Text    = str(self._cfg_get('al_columns', '1'))
        self.UI_txt_col_gap.Text    = str(self._cfg_get('al_col_gap', '6000'))

        self.UI_chk_header.IsChecked    = bool(self._cfg_get('al_header', True))
        self.UI_chk_used_only.IsChecked = bool(self._cfg_get('al_used_only', False))

        # restore 2D text style selection
        prev_style = self._cfg_get('al_text_style', None)
        if prev_style and prev_style in self._text_types:
            self.UI_cmb_textstyle.SelectedItem = prev_style

        # restore 3D type selection
        prev_3d_type = self._cfg_get('al_3d_type', None)
        if prev_3d_type and prev_3d_type in self._model_text_types:
            self.UI_cmb_3d_type.SelectedItem = prev_3d_type

    def _save_settings(self):
        try:
            self.config.al_2d = bool(self.UI_chk_2d.IsChecked)
            self.config.al_3d = bool(self.UI_chk_3d.IsChecked)

            self.config.al_inc_text = bool(self.UI_chk_text.IsChecked)
            self.config.al_inc_line = bool(self.UI_chk_line.IsChecked)
            self.config.al_inc_fill = bool(self.UI_chk_fill.IsChecked)
            self.config.al_inc_dim  = bool(self.UI_chk_dim.IsChecked)
            self.config.al_bold     = bool(self.UI_chk_bold.IsChecked)
            self.config.al_swatch_w   = self.UI_txt_swatch_w.Text
            self.config.al_box_h      = self.UI_txt_box_h.Text
            self.config.al_row_offset = self.UI_txt_row_offset.Text
            self.config.al_gap        = self.UI_txt_gap.Text
            self.config.al_columns    = self.UI_txt_columns.Text
            self.config.al_col_gap    = self.UI_txt_col_gap.Text
            self.config.al_header     = bool(self.UI_chk_header.IsChecked)
            self.config.al_used_only  = bool(self.UI_chk_used_only.IsChecked)
            self.config.al_text_style = self.UI_cmb_textstyle.SelectedItem
            self.config.al_3d_type    = self.UI_cmb_3d_type.SelectedItem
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

    def _read_int(self, textbox, label, minimum=1):
        val = self._read_float(textbox, label, minimum)
        if val is None:
            return None
        return int(val)

    # =========================================================================
    # EVENTS
    # =========================================================================

    def UIe_btn_ok(self, sender, e):
        inc_text = bool(self.UI_chk_text.IsChecked)
        inc_line = bool(self.UI_chk_line.IsChecked)
        inc_fill = bool(self.UI_chk_fill.IsChecked)
        inc_dim  = bool(self.UI_chk_dim.IsChecked)

        if not (inc_text or inc_line or inc_fill or inc_dim):
            self._alert('Pick at least one item type to include.')
            return

        mode_2d = bool(self.UI_chk_2d.IsChecked)
        mode_3d = bool(self.UI_chk_3d.IsChecked)

        # When text styles are included, at least one output mode must be chosen.
        if inc_text and not mode_2d and not mode_3d:
            self._alert(
                'Text Styles is included but no output mode is selected.\n'
                'Tick "2D text notes", "3D model text", or both.')
            return

        # The 2D text style drives both the 2D sample font and the label font
        # for all other items (lines, fills, dims). Always required.
        style_name = self.UI_cmb_textstyle.SelectedItem
        if not style_name or style_name not in self._text_types:
            self._alert('Pick a label text style.')
            return

        # 3D type is required only when 3D mode is active for text styles.
        model_text_type_id = None
        if mode_3d and inc_text:
            type_3d_name = self.UI_cmb_3d_type.SelectedItem
            if not type_3d_name or type_3d_name not in self._model_text_types:
                self._alert(
                    'Pick a 3D text type.\n\n'
                    'If the list is empty, add a ModelText element to the '
                    'project first (Architecture > Model Text) — Revit will '
                    'create the default ModelTextType automatically.')
                return
            model_text_type_id = self._model_text_types[type_3d_name].Id

        swatch_w   = self._read_float(self.UI_txt_swatch_w, 'Swatch width')
        box_h      = self._read_float(self.UI_txt_box_h, 'Swatch height')
        row_offset = self._read_float(self.UI_txt_row_offset, 'Row offset')
        gap        = self._read_float(self.UI_txt_gap, 'Label gap')
        columns    = self._read_int(self.UI_txt_columns, 'Columns', 1)
        col_gap    = self._read_float(self.UI_txt_col_gap, 'Column gap')
        if None in (swatch_w, box_h, row_offset, gap, columns, col_gap):
            return

        self.result_params = {
            'include_text': inc_text,
            'include_line': inc_line,
            'include_fill': inc_fill,
            'include_dim':  inc_dim,
            'mode_2d':      mode_2d,
            'mode_3d':      mode_3d,
            'text_type_id':        self._text_types[style_name].Id,
            'model_text_type_id':  model_text_type_id,
            'bold':         bool(self.UI_chk_bold.IsChecked),
            'swatch_w_mm':  swatch_w,
            'box_h_mm':     box_h,
            'row_offset_mm': row_offset,
            'gap_mm':       gap,
            'columns':      columns,
            'col_gap_mm':   col_gap,
            'header':       bool(self.UI_chk_header.IsChecked),
            'used_only':    bool(self.UI_chk_used_only.IsChecked),
        }
        self._save_settings()
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.Close()

    # UIe_header_* handlers inherited from OABaseWindow.
