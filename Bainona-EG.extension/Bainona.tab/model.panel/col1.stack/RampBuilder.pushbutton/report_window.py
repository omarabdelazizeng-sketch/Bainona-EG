# -*- coding: utf-8 -*-
# report_window.py -- WPF compliance report window for Ramp Builder.

import os

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

from pyrevit import script as pyscript  # must come before 'import wpf' to init PyRevit paths

import wpf
from System.Windows import Visibility
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'report_ui.xaml')


class CheckItem(object):
    """View-model for one check row bound to the DataTemplate in report_ui.xaml."""
    def __init__(self, name, passed, detail):
        self.Name             = name
        self.Detail           = detail
        self.PassedVisibility = Visibility.Visible   if passed else Visibility.Collapsed
        self.FailedVisibility = Visibility.Collapsed if passed else Visibility.Visible


class RampReportWindow(OABaseWindow):

    def __init__(self, standard_name, overall_passed, check_results):
        wpf.LoadComponent(self, PATH_XAML)
        super(RampReportWindow, self).__init__()   # injects OAStyles

        self.UI_status_border.Background = self.TryFindResource(
            'BrandSuccessSoft' if overall_passed else 'BrandDangerSoft')
        self.UI_lbl_status.Foreground = self.TryFindResource(
            'BrandSuccess' if overall_passed else 'BrandDanger')
        self.UI_lbl_status.Text = (
            u'✓  ALL CHECKS PASSED' if overall_passed else u'✗  COMPLIANCE FAILED'
        )
        self.UI_lbl_standard.Text = standard_name
        self.UI_checks_list.ItemsSource = [
            CheckItem(r.name, r.passed, r.detail) for r in check_results
        ]

    # =========================================================================
    # CHROME
    # =========================================================================
    # UIe_header_drag is inherited from OABaseWindow.

    def UIe_btn_close(self, sender, e):
        self.Close()
