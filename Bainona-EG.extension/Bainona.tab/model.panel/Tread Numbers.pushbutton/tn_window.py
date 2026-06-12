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
    def __init__(self, label, symbol_id):
        self.Name     = label       # 'Family : Type'
        self.SymbolId = symbol_id   # FamilySymbol ElementId.IntegerValue

    def __str__(self):
        return self.Name


# =============================================================================
# WINDOW
# =============================================================================

class OA_TreadNumberWindow(OABaseWindow):
    """Options-only window for the Tread Numbers tool.

    result_action : 'place' or None
    result_params : dict(symbol_id:int, start_number:int,
                         show_circle:bool, offset_mm:float)
    """

    def __init__(self, family_choices, preselect_id=None):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_TreadNumberWindow, self).__init__()   # injects OAStyles + chrome

        self.result_action = None
        self.result_params = None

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

        try:
            start = int(str(self.UI_start.Text).strip())
        except Exception:
            MessageBox.Show('Start number must be a whole number.',
                            self.Title, MessageBoxButton.OK)
            return

        try:
            offset = float(str(self.UI_offset.Text).strip() or '0')
        except Exception:
            MessageBox.Show('Offset must be a number (mm).',
                            self.Title, MessageBoxButton.OK)
            return

        self.result_params = {
            'symbol_id':    sym_id,
            'start_number': start,
            'show_circle':  bool(self.UI_show_circle.IsChecked),
            'offset_mm':    offset,
        }
        self.result_action = 'place'
        self.Close()
