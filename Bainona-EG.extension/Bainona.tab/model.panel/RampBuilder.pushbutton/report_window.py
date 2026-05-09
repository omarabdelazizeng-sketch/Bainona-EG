# -*- coding: ascii -*-
# report_window.py -- WPF compliance report window for Ramp Builder.

import os

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

from pyrevit import script as pyscript  # must come before 'import wpf' to init PyRevit paths

import wpf
from System import Uri, UriKind
from System.Windows import Window, Visibility, ResourceDictionary
from System.Windows.Input import MouseButtonState
from System.Windows.Media import SolidColorBrush, Color

PATH_XAML = os.path.join(os.path.dirname(__file__), 'report_ui.xaml')

_GREEN = SolidColorBrush(Color.FromRgb(34, 197, 94))
_RED   = SolidColorBrush(Color.FromRgb(220, 38, 38))


class CheckItem(object):
    """View-model for one check row bound to the DataTemplate in report_ui.xaml."""
    def __init__(self, name, passed, detail):
        self.Name             = name
        self.Detail           = detail
        self.PassedVisibility = Visibility.Visible   if passed else Visibility.Collapsed
        self.FailedVisibility = Visibility.Collapsed if passed else Visibility.Visible


class RampReportWindow(Window):

    def __init__(self, standard_name, overall_passed, check_results):
        wpf.LoadComponent(self, PATH_XAML)

        style_path = os.path.abspath(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'lib', 'OAStyles.xaml'))
        if os.path.exists(style_path):
            rd = ResourceDictionary()
            rd.Source = Uri(style_path, UriKind.Absolute)
            self.Resources.MergedDictionaries.Add(rd)

        self.UI_status_border.Background = _GREEN if overall_passed else _RED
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

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()

    def UIe_btn_close(self, sender, e):
        self.Close()
