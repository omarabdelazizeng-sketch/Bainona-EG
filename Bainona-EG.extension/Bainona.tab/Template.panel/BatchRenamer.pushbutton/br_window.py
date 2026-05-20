# -*- coding: utf-8 -*-
# Batch Renamer -- WPF window class. NO Revit writes happen here.
# Author: Omar Abdelaziz

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Windows import Window, Visibility
from Microsoft.Win32 import OpenFileDialog, SaveFileDialog

PATH_XAML = os.path.join(os.path.dirname(__file__), 'UI.xaml')


# =============================================================================
# WINDOW CLASS
# =============================================================================

class OA_BatchRenamerWindow(Window):
    """
    Data-collection window for the Batch Renamer.

    The window swaps between three sibling Grids (Setup / Review / Results)
    by toggling Visibility. Per the CLAUDE.md WPF rule, no Revit API writes
    happen inside ShowDialog -- button handlers only stash the user's choice
    into self.result_* and Close() the window. script.py reads result_*
    after ShowDialog returns and does all Revit work outside the modal loop.
    """

    # screen ids used by _show_screen
    SCREEN_SETUP   = 'setup'
    SCREEN_REVIEW  = 'review'
    SCREEN_RESULTS = 'results'

    def __init__(self, start_screen=SCREEN_SETUP):
        wpf.LoadComponent(self, PATH_XAML)

        # result_action :
        #   'scan'    -- user clicked SCAN MODEL on Screen 1
        #   'run'     -- user clicked RUN RENAME on Screen 2
        #   'back'    -- user clicked BACK on Screen 2 (re-show Screen 1)
        #   None      -- window was closed without a primary action
        self.result_action   = None
        self.result_settings = None    # dict from Screen 1 (filled in Step 2)
        self.result_rows     = None    # list of selected rows (filled in Step 4)

        self._wire_events()
        self._sync_sp_card()   # set initial visibility based on checkbox default
        self._show_screen(start_screen)

    # =========================================================================
    # SETUP
    # =========================================================================
    def _wire_events(self):
        # Mode radio group -- toggle which input card is visible
        self.UI_rb_find_replace.Checked += self.UIe_mode_changed
        self.UI_rb_prefix.Checked        += self.UIe_mode_changed
        self.UI_rb_suffix.Checked        += self.UIe_mode_changed

        # Shared Parameters checkbox -- show/hide the SP file card
        self.UI_cb_cat_shared.Checked   += self.UIe_sp_cat_changed
        self.UI_cb_cat_shared.Unchecked += self.UIe_sp_cat_changed

        # SP file browse / save-as buttons
        self.UI_btn_browse_sp.Click  += self.UIe_btn_browse_sp
        self.UI_btn_save_as_sp.Click += self.UIe_btn_save_as_sp

        # SCAN MODEL button (Screen 1)
        self.UI_btn_scan.Click += self.UIe_btn_scan

        # Screen-3 close button (CLOSE)
        self.UI_btn_close.Click += self.UIe_btn_close

        # Screen-2 BACK / RUN RENAME -- wired in Step 4.

    # =========================================================================
    # SCREEN SWITCHING
    # =========================================================================
    def _show_screen(self, screen_id):
        self.UI_screen_setup.Visibility   = (
            Visibility.Visible if screen_id == self.SCREEN_SETUP else Visibility.Collapsed)
        self.UI_screen_review.Visibility  = (
            Visibility.Visible if screen_id == self.SCREEN_REVIEW else Visibility.Collapsed)
        self.UI_screen_results.Visibility = (
            Visibility.Visible if screen_id == self.SCREEN_RESULTS else Visibility.Collapsed)

    # =========================================================================
    # MODE TOGGLE
    # =========================================================================
    def UIe_mode_changed(self, sender, e):
        # Only react once the controls are loaded (Checked fires during init
        # for the default-selected radio before _wire_events finishes).
        if not hasattr(self, 'UI_panel_fr'):
            return

        self.UI_panel_fr.Visibility     = (
            Visibility.Visible if self.UI_rb_find_replace.IsChecked else Visibility.Collapsed)
        self.UI_panel_prefix.Visibility = (
            Visibility.Visible if self.UI_rb_prefix.IsChecked       else Visibility.Collapsed)
        self.UI_panel_suffix.Visibility = (
            Visibility.Visible if self.UI_rb_suffix.IsChecked       else Visibility.Collapsed)

    # =========================================================================
    # SP CARD VISIBILITY
    # =========================================================================
    def _sync_sp_card(self):
        visible = bool(self.UI_cb_cat_shared.IsChecked)
        self.UI_panel_sp_file.Visibility = (
            Visibility.Visible if visible else Visibility.Collapsed)

    def UIe_sp_cat_changed(self, sender, e):
        self._sync_sp_card()

    # =========================================================================
    # SP FILE DIALOGS
    # =========================================================================
    def UIe_btn_browse_sp(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title  = 'Select Shared Parameter File'
        dlg.Filter = 'Shared Parameter Files (*.txt)|*.txt|All Files (*.*)|*.*'
        if dlg.ShowDialog():
            self.UI_tb_sp_path.Text = dlg.FileName

    def UIe_btn_save_as_sp(self, sender, e):
        dlg = SaveFileDialog()
        dlg.Title      = 'Save Reconstructed Shared Parameter File'
        dlg.Filter     = 'Shared Parameter Files (*.txt)|*.txt'
        dlg.DefaultExt = 'txt'
        if dlg.ShowDialog():
            self.UI_tb_sp_save_path.Text = dlg.FileName

    # =========================================================================
    # VALIDATION
    # =========================================================================
    def _show_error(self, msg):
        self.UI_lbl_error.Text       = msg
        self.UI_lbl_error.Visibility = Visibility.Visible

    def _clear_error(self):
        self.UI_lbl_error.Visibility = Visibility.Collapsed

    def _validate_setup(self):
        """Returns (True, None) or (False, error_message)."""
        if self.UI_rb_find_replace.IsChecked:
            if not (self.UI_tb_find.Text or '').strip():
                return False, 'Please enter the text to find.'
        elif self.UI_rb_prefix.IsChecked:
            if not (self.UI_tb_prefix.Text or '').strip():
                return False, 'Please enter a prefix to add.'
        elif self.UI_rb_suffix.IsChecked:
            if not (self.UI_tb_suffix.Text or '').strip():
                return False, 'Please enter a suffix to add.'

        cats = [self.UI_cb_cat_shared, self.UI_cb_cat_line, self.UI_cb_cat_fill,
                self.UI_cb_cat_families, self.UI_cb_cat_vt, self.UI_cb_cat_project]
        if not any(bool(c.IsChecked) for c in cats):
            return False, 'Please select at least one category to include.'

        if self.UI_cb_cat_shared.IsChecked:
            if self.UI_rb_sp_have.IsChecked:
                if not (self.UI_tb_sp_path.Text or '').strip():
                    return False, 'Please browse to the Shared Parameter .txt file.'
            else:
                if not (self.UI_tb_sp_save_path.Text or '').strip():
                    return False, 'Please choose where to save the reconstructed .txt file.'

        return True, None

    # =========================================================================
    # SCAN MODEL
    # =========================================================================
    def UIe_btn_scan(self, sender, e):
        self._clear_error()
        ok, msg = self._validate_setup()
        if not ok:
            self._show_error(msg)
            return

        if self.UI_rb_find_replace.IsChecked:
            mode = 'find_replace'
        elif self.UI_rb_prefix.IsChecked:
            mode = 'add_prefix'
        else:
            mode = 'add_suffix'

        sp_mode = 'have' if self.UI_rb_sp_have.IsChecked else 'reconstruct'

        self.result_action   = 'scan'
        self.result_settings = {
            'mode':           mode,
            'find':           (self.UI_tb_find.Text    or '').strip(),
            'replace':        (self.UI_tb_replace.Text or '').strip(),
            'case_sensitive': bool(self.UI_cb_case.IsChecked),
            'prefix':         (self.UI_tb_prefix.Text  or '').strip(),
            'suffix':         (self.UI_tb_suffix.Text  or '').strip(),
            'cat_shared':     bool(self.UI_cb_cat_shared.IsChecked),
            'cat_line':       bool(self.UI_cb_cat_line.IsChecked),
            'cat_fill':       bool(self.UI_cb_cat_fill.IsChecked),
            'cat_families':   bool(self.UI_cb_cat_families.IsChecked),
            'cat_vt':         bool(self.UI_cb_cat_vt.IsChecked),
            'cat_project':    bool(self.UI_cb_cat_project.IsChecked),
            'sp_mode':        sp_mode,
            'sp_txt_path':    (self.UI_tb_sp_path.Text      or '').strip(),
            'sp_save_path':   (self.UI_tb_sp_save_path.Text or '').strip(),
        }
        self.Close()

    # =========================================================================
    # CLOSE
    # =========================================================================
    def UIe_btn_close(self, sender, e):
        self.Close()
