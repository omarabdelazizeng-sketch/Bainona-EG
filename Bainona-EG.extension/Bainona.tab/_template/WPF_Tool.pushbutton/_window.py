# -*- coding: utf-8 -*-
# _window.py -- WPF window for <TOOL_NAME>. NO Revit writes here.
# Author: Omar Abdelaziz

import os

import wpf
from System.Windows import Thickness
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'UI.xaml')


class <TOOL_NAME>Window(OABaseWindow):
    """
    <TOOL_NAME> UI.

    Collects user input only. On confirm, stores results in self.result_params
    and closes. self.result_params is None if the user cancelled.
    """

    def __init__(self, doc):
        wpf.LoadComponent(self, PATH_XAML)
        super(<TOOL_NAME>Window, self).__init__()   # injects OAStyles

        self.doc           = doc
        self.result_params = None   # set on confirm, None if cancelled

        self._load_data()

    # =========================================================================
    # SETUP
    # =========================================================================

    def _load_data(self):
        """Populate controls from the Revit document."""
        pass   # TODO

    # =========================================================================
    # EVENTS
    # =========================================================================

    def UIe_btn_ok(self, sender, e):
        # Validate
        # e.g. if not something: self._alert('Please select ...'); return

        # Stash results
        self.result_params = {
            # 'key': value,
        }
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.Close()

    # UIe_header_drag, UIe_header_btn_close, UIe_header_btn_minimize,
    # UIe_header_btn_maximize are inherited from OABaseWindow.
