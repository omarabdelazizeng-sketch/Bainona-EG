# -*- coding: utf-8 -*-
"""Bainona Worksets: the link between these tools and Bainona's shared window
system (bainona.wpf.OABaseWindow + lib/OAStyles.xaml). Nothing here defines a
colour or a style; both come from the extension this panel is copied into.
"""
import os

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

from pyrevit.framework import wpf      # pyRevit knows which IronPython.Wpf belongs to its engine
from System import Uri, UriKind
from System.Windows import ResourceDictionary, SystemParameters, Thickness
from System.Windows.Controls import ComboBox, Control, ToolTipService
from System.Windows.Input import Key
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Media import Brushes, FontFamily

from bainona.wpf import OABaseWindow, resolve_theme


def oa_lib_dir():
    """The extension's lib folder: the first one above here with OAStyles.xaml."""
    folder = os.path.dirname(os.path.abspath(__file__))
    while True:
        lib = os.path.join(folder, 'lib')
        if os.path.exists(os.path.join(lib, 'OAStyles.xaml')):
            return lib
        parent = os.path.dirname(folder)
        if parent == folder:
            raise IOError('lib/OAStyles.xaml was not found. This panel must sit inside the '
                          'Bainona-EG extension.')
        folder = parent


def _dictionary(*parts):
    d = ResourceDictionary()
    d.Source = Uri(os.path.join(*parts), UriKind.Absolute)
    return d


def brand(window):
    """Bainona styles and the user's light/dark choice for a window that is
    not an OABaseWindow (the notices)."""
    lib = oa_lib_dir()
    merged = window.Resources.MergedDictionaries
    merged.Add(_dictionary(lib, 'OAStyles.xaml'))
    if resolve_theme() == 'dark':
        merged.Add(_dictionary(lib, 'themes', 'OAColors.Dark.xaml'))


def brush(window, key):
    """A theme colour by its key, for rows and shapes coloured from Python."""
    return Brushes.Transparent if key == 'Transparent' else window.FindResource(key)


def plain_button(window, button):
    button.Style = window.FindResource('BrandSecondaryButton')
    button.Height = 28
    ToolTipService.SetShowOnDisabled(button, True)


def small_button(window, button):
    """Show and Transfer on the lines of an expanded notice."""
    button.Style = window.FindResource('BrandSecondaryButton')
    button.MinHeight = button.Height = 24
    button.Padding = Thickness(10, 0, 10, 0)
    button.FontSize = 11
    ToolTipService.SetShowOnDisabled(button, True)


def icon_button(window, button):
    """A small square button with one Segoe MDL2 symbol."""
    button.Style = window.FindResource('BrandSecondaryButton')
    button.FontFamily = FontFamily('Segoe MDL2 Assets')
    button.FontSize = 13
    button.Width = 28
    button.Height = 28
    button.Padding = Thickness(0)
    ToolTipService.SetShowOnDisabled(button, True)


def combo():
    box = ComboBox()
    box.Height = 28
    return box


class ToolWindow(OABaseWindow):
    """OABaseWindow that takes its XAML path, stays in front of Revit and
    closes on Esc (handle_esc=False when the window handles Esc itself)."""

    def __init__(self, xaml_file, handle_esc=True):
        wpf.LoadComponent(self, xaml_file)          # XAML first, then the styles
        OABaseWindow.__init__(self)
        if not getattr(self, '_oa_lib_dir', None):
            # OABaseWindow looks next to the module that defines the window; a
            # window defined in a script.py may have no such module
            lib = oa_lib_dir()
            self.Resources.MergedDictionaries.Add(_dictionary(lib, 'OAStyles.xaml'))
            self._oa_lib_dir = lib
            self.apply_theme()
            self.SetResourceReference(Control.ForegroundProperty, 'TextPrimary')
            self.SetResourceReference(Control.FontFamilyProperty, 'FontBody')
        try:
            clr.AddReference('AdWindows')
            from Autodesk.Windows import ComponentManager
            WindowInteropHelper(self).Owner = ComponentManager.ApplicationWindow
        except Exception:
            pass                                    # still usable, just not owned by Revit
        if self.Height > SystemParameters.WorkArea.Height:      # NaN (auto height) is never larger
            self.Height = SystemParameters.WorkArea.Height
        if handle_esc:
            self.PreviewKeyDown += self._close_on_esc

    def _close_on_esc(self, sender, args):
        if args.Key == Key.Escape:
            args.Handled = True
            self.Close()
