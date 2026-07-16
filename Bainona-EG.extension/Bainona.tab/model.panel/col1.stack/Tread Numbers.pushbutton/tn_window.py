# -*- coding: utf-8 -*-
# Tread Numbers -- WPF options window (NO Revit writes).
# Author: Omar Abdelaziz
#
# Dumb window: handlers only validate input and stash the user's choices into
# self.result_action / self.result_params, then close. script.py does all Revit
# work after ShowDialog() returns (the critical WPF rule). The colour picker and
# font list are pure UI (no document writes), so they are fine inside the window.

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Windows.Forms')
clr.AddReference('System.Drawing')

import wpf
from System.Windows import MessageBox, MessageBoxButton
from System.Windows.Media import Fonts, SolidColorBrush
from System.Windows.Media import Color as MColor
from System.Windows.Forms import ColorDialog, DialogResult
from System.Drawing import Color as DColor
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'TreadNumberUI.xaml')


# =============================================================================
# WINDOW
# =============================================================================

class OA_TreadNumberWindow(OABaseWindow):
    """Options-only window for the Tread Numbers tool.

    result_action : 'place' or None
    result_params : dict(text_font, text_size_mm, text_rgb, show_circle,
                         circle_radius_mm, circle_style_name, group_per_stair,
                         start_number, digits, tag_type, display_rule, nth,
                         offset_ref_mm, justify, justify_offset_mm, orientation)
    """

    def __init__(self, line_style_names, default_font='Arial', scale_label=''):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_TreadNumberWindow, self).__init__()   # injects OAStyles + chrome

        self.result_action = None
        self.result_params = None
        self._rgb = (0, 0, 0)   # text colour, default black

        if scale_label:
            self.UI_scale_label.Text = scale_label

        self._populate_fonts(default_font)
        self._populate_line_styles(list(line_style_names))
        self._update_swatch()

    # -------------------------------------------------------------------------
    def _populate_fonts(self, default_font):
        names = set()
        try:
            for ff in Fonts.SystemFontFamilies:
                try:
                    names.add(ff.Source)
                except Exception:
                    pass
        except Exception:
            pass
        for n in sorted(names, key=lambda s: s.lower()):
            self.UI_font_combo.Items.Add(n)
        # Editable combo -- seed the text with the project's default font.
        self.UI_font_combo.Text = default_font or 'Arial'

    def _populate_line_styles(self, names):
        idx = 0
        for i, n in enumerate(names):
            self.UI_circle_style.Items.Add(n)
            if n.lower() in ('thin lines', 'medium lines'):
                idx = i
        if self.UI_circle_style.Items.Count > 0:
            self.UI_circle_style.SelectedIndex = idx

    def _update_swatch(self):
        r, g, b = self._rgb
        try:
            self.UI_text_color_swatch.Background = SolidColorBrush(
                MColor.FromRgb(r, g, b))
        except Exception:
            pass

    def _combo_text(self, combo):
        """Selected ComboBoxItem's text, or '' if nothing selected."""
        it = combo.SelectedItem
        if it is None:
            return ''
        try:
            return str(it.Content)
        except Exception:
            return str(it)

    # =========================================================================
    # CHROME -- header close acts as Cancel (resets result_action)
    # =========================================================================
    def UIe_header_btn_close(self, sender, e):
        self.result_action = None
        self.Close()

    # =========================================================================
    # COLOUR PICKER  (pure UI -- no Revit writes)
    # =========================================================================
    def UIe_pick_color(self, sender, e):
        dlg = ColorDialog()
        dlg.FullOpen = True
        try:
            r, g, b = self._rgb
            dlg.Color = DColor.FromArgb(255, r, g, b)
        except Exception:
            pass
        if dlg.ShowDialog() == DialogResult.OK:
            c = dlg.Color
            self._rgb = (c.R, c.G, c.B)
            self._update_swatch()

    # =========================================================================
    # ACTIONS
    # =========================================================================
    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.Close()

    def UIe_btn_place(self, sender, e):
        # Font (editable combo text)
        font = str(self.UI_font_combo.Text).strip()
        if not font:
            MessageBox.Show('Pick or type a font.', self.Title, MessageBoxButton.OK)
            return

        # Text size (mm, > 0)
        try:
            text_size = float(str(self.UI_text_size.Text).strip())
        except Exception:
            MessageBox.Show('Text size must be a number (mm).',
                            self.Title, MessageBoxButton.OK)
            return
        if text_size <= 0:
            MessageBox.Show('Text size must be greater than zero.',
                            self.Title, MessageBoxButton.OK)
            return

        # Circle radius (mm, > 0 when the circle is on)
        show_circle = bool(self.UI_show_circle.IsChecked)
        try:
            circle_radius = float(str(self.UI_circle_radius.Text).strip() or '0')
        except Exception:
            MessageBox.Show('Circle radius must be a number (mm).',
                            self.Title, MessageBoxButton.OK)
            return
        if show_circle and circle_radius <= 0:
            MessageBox.Show('Circle radius must be greater than zero.',
                            self.Title, MessageBoxButton.OK)
            return

        # Start number: accept "01" etc.; the typed width seeds the digit count.
        start_text = str(self.UI_start.Text).strip()
        try:
            start = int(start_text)
        except Exception:
            MessageBox.Show('Start number must be a whole number.',
                            self.Title, MessageBoxButton.OK)
            return

        # Digits = how many characters to pad with leading zeros (e.g. 2 -> 01).
        try:
            digits = int(str(self.UI_digits.Text).strip())
        except Exception:
            MessageBox.Show('Digits must be a whole number (e.g. 2 for 01, 02).',
                            self.Title, MessageBoxButton.OK)
            return
        if digits < 1:
            digits = 1
        digits = max(digits, len(start_text))   # never truncate the typed start

        # Placement: along-run offset + justify (across width) offset, both mm.
        try:
            offset_ref     = float(str(self.UI_offset_ref.Text).strip() or '0')
            justify_offset = float(str(self.UI_justify_offset.Text).strip() or '0')
        except Exception:
            MessageBox.Show('Offset fields must be numbers (mm).',
                            self.Title, MessageBoxButton.OK)
            return
        try:
            nth = int(str(self.UI_nth.Text).strip() or '2')
        except Exception:
            MessageBox.Show('"N (every Nth)" must be a whole number.',
                            self.Title, MessageBoxButton.OK)
            return

        dr_map = {'All': 'all', 'Bottom': 'bottom', 'Top': 'top',
                  'Both ends': 'ends', 'Every Nth': 'nth'}
        ju_map = {'Center': 'center', 'Back': 'back', 'Front': 'front'}

        self.result_params = {
            'text_font':         font,
            'text_size_mm':      text_size,
            'text_rgb':          self._rgb,
            'show_circle':       show_circle,
            'circle_radius_mm':  circle_radius,
            'circle_style_name': self._combo_text(self.UI_circle_style),
            'group_per_stair':   bool(self.UI_group_per_stair.IsChecked),
            'start_number':      start,
            'digits':            digits,
            'tag_type':          'riser' if self._combo_text(self.UI_tag_type) == 'Riser' else 'tread',
            'display_rule':      dr_map.get(self._combo_text(self.UI_display_rule), 'all'),
            'nth':               max(1, nth),
            'offset_ref_mm':     offset_ref,
            'justify':           ju_map.get(self._combo_text(self.UI_justify), 'center'),
            'justify_offset_mm': justify_offset,
            'orientation':       'aligned' if self._combo_text(self.UI_orientation) == 'Aligned to run' else 'horizontal',
        }
        self.result_action = 'place'
        self.Close()
