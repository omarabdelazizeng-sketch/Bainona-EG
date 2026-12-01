# -*- coding: utf-8 -*-
# _window.py -- WPF window for Level Elevation. NO Revit writes here.
# Author: Omar Abdelaziz

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'LevelElevationUI.xaml')


class OA_LevelElevationWindow(OABaseWindow):
    """
    Level Elevation UI.

    Collects user input only. On Apply, stores choices in self.result_params
    and closes. self.result_params is None if the user cancelled.

    result_params = {
        'action':    'add' | 'remove',
        'separator': str,
        'unit':      'mm' | 'cm' | 'm',
        'decimals':  int,
    }
    """

    def __init__(self):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_LevelElevationWindow, self).__init__()   # injects OAStyles

        self.result_params = None   # set on Apply, None if cancelled

    # =========================================================================
    # EVENTS
    # =========================================================================

    def UIe_btn_ok(self, sender, e):
        separator = self.UI_txt_sep.Text
        if not separator:
            self._alert('Please enter a separator '
                        '(used to join and to detect the elevation suffix).')
            return

        # Parse decimals
        try:
            decimals = int(self.UI_txt_decimals.Text.strip())
            if decimals < 0 or decimals > 6:
                raise ValueError()
        except (ValueError, TypeError):
            self._alert('Decimals must be a whole number from 0 to 6.')
            return

        # Unit from the selected ComboBoxItem content
        try:
            unit = str(self.UI_cmb_unit.SelectedItem.Content)
        except Exception:
            unit = 'mm'

        action = 'add' if bool(self.UI_rb_add.IsChecked) else 'remove'

        self.result_params = {
            'action':    action,
            'separator': separator,
            'unit':      unit,
            'decimals':  decimals,
        }
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.Close()

    # UIe_header_drag, UIe_header_btn_close, UIe_header_btn_minimize
    # are inherited from OABaseWindow.
