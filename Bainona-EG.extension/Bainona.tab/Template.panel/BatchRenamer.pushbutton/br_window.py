# -*- coding: utf-8 -*-
# Batch Renamer -- WPF window class. NO Revit writes happen here.
# Author: Omar Abdelaziz

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Windows import Window, Visibility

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
        self._show_screen(start_screen)

    # =========================================================================
    # SETUP
    # =========================================================================
    def _wire_events(self):
        # Mode radio group -- toggle which input card is visible
        self.UI_rb_find_replace.Checked += self.UIe_mode_changed
        self.UI_rb_prefix.Checked        += self.UIe_mode_changed
        self.UI_rb_suffix.Checked        += self.UIe_mode_changed

        # Screen-3 close button (CLOSE)
        self.UI_btn_close.Click += self.UIe_btn_close

        # Screen-1 SCAN, Screen-2 BACK/RUN, SP browse buttons -- wired in
        # later steps. Leaving them unwired here keeps Step 1 strictly UI-only.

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
    # CLOSE
    # =========================================================================
    def UIe_btn_close(self, sender, e):
        self.Close()
