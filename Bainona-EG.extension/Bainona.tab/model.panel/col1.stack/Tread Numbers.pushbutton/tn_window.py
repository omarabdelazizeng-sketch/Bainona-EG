# -*- coding: utf-8 -*-
# Tread Numbers -- WPF options window (NO Revit writes).
# Author: Omar Abdelaziz
#
# Dumb window: handlers only validate input and stash the user's choices into
# self.result_action / self.result_params, then close. script.py does all Revit
# work after ShowDialog() returns (the critical WPF rule).

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Windows import MessageBox, MessageBoxButton
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'TreadNumberUI.xaml')


# =============================================================================
# DATA CLASS
# =============================================================================

class FamilyChoice(object):
    """One Generic Annotation symbol offered in the family picker."""
    def __init__(self, label, symbol_id, family_name=''):
        self.Name       = label         # 'Family : Type'
        self.SymbolId   = symbol_id     # FamilySymbol ElementId.IntegerValue
        self.FamilyName = family_name   # used by script.py for scale auto-pick

    def __str__(self):
        return self.Name


# =============================================================================
# WINDOW
# =============================================================================

class OA_TreadNumberWindow(OABaseWindow):
    """Options-only window for the Tread Numbers tool.

    result_action : 'place' or None
    result_params : dict(symbol_id, start_number, digits, show_circle,
                         tag_type, display_rule, nth, offset_ref_mm,
                         justify, justify_offset_mm, orientation)
    """

    def __init__(self, family_choices, preselect_id=None, scale_label=''):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_TreadNumberWindow, self).__init__()   # injects OAStyles + chrome

        self.result_action = None
        self.result_params = None

        if scale_label:
            self.UI_scale_label.Text = scale_label

        self._choices = list(family_choices)
        self._populate_families(preselect_id)

    # -------------------------------------------------------------------------
    def _populate_families(self, preselect_id):
        idx = 0
        for i, ch in enumerate(self._choices):
            self.UI_family_combo.Items.Add(ch.Name)
            if preselect_id is not None and ch.SymbolId == preselect_id:
                idx = i
        if self.UI_family_combo.Items.Count > 0:
            self.UI_family_combo.SelectedIndex = idx

    def _selected_symbol_id(self):
        i = self.UI_family_combo.SelectedIndex
        if i < 0 or i >= len(self._choices):
            return None
        return self._choices[i].SymbolId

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
    # ACTIONS
    # =========================================================================
    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.Close()

    def UIe_btn_place(self, sender, e):
        sym_id = self._selected_symbol_id()
        if sym_id is None:
            MessageBox.Show('Pick a tread-number family first.',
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
        # Default to the width the user typed in the start field ("01" -> 2).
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
            'symbol_id':         sym_id,
            'start_number':      start,
            'digits':            digits,
            'show_circle':       bool(self.UI_show_circle.IsChecked),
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
