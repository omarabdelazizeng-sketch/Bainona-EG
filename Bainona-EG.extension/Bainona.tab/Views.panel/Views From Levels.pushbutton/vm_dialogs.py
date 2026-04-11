# -*- coding: ascii -*-
# View Manager -- small modal dialogs (Duplicate, Rename)
# Author: Omar Abdelaziz

import os

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Windows import Window
from System.Windows.Input import MouseButtonState

from Autodesk.Revit.DB import ViewDuplicateOption
from vm_constants import DUPLICATE_OPTIONS

_DIR             = os.path.dirname(__file__)
PATH_XAML_DUP    = os.path.join(_DIR, 'DuplicateUI.xaml')
PATH_XAML_RENAME = os.path.join(_DIR, 'RenameUI.xaml')


class OA_DuplicateDialog(Window):
    """
    Small modal dialog for the Duplicate Views operation.

    Fields:
      - Suffixes : comma-separated list of suffixes (e.g. "-LC, -HC, -FIRE")
                   Leave blank for a single plain copy.
      - Mode     : Duplicate / With Detailing / As Dependent

    ShowDialog() returns True if user clicked Duplicate, False if cancelled.
    get_suffixes() returns a list of stripped suffix strings.
    get_dup_option() returns the selected ViewDuplicateOption enum value.
    """

    def __init__(self):
        wpf.LoadComponent(self, PATH_XAML_DUP)
        self._confirmed = False

    def get_suffixes(self):
        """Returns list of suffix strings from the comma-separated input."""
        try:
            raw = self.UI_dup_suffixes.Text.strip()
            if not raw:
                return ['']
            parts = [s.strip() for s in raw.split(',') if s.strip() or s == '']
            return parts if parts else ['']
        except Exception:
            return ['']

    def get_dup_option(self):
        """Returns the selected ViewDuplicateOption."""
        try:
            tag = str(self.UI_dup_mode.SelectedItem.Tag)
            for label, option in DUPLICATE_OPTIONS:
                if label == tag:
                    return option
        except Exception:
            pass
        return ViewDuplicateOption.Duplicate

    def ShowDialog(self):
        """Blocks until the user clicks Duplicate or Cancel."""
        super(OA_DuplicateDialog, self).ShowDialog()
        return self._confirmed

    def UIe_btn_ok_click(self, sender, e):
        self._confirmed = True
        self.Close()

    def UIe_btn_cancel_click(self, sender, e):
        self._confirmed = False
        self.Close()

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()


class OA_RenameDialog(Window):
    """
    Small modal dialog for the Rename Views operation.

    Fields:
      - Prefix : text prepended to every selected view name
      - Suffix : text appended to every selected view name

    Both can be used together. At least one must be non-empty.
    ShowDialog() returns True if user clicked OK, False if cancelled.
    """

    def __init__(self):
        wpf.LoadComponent(self, PATH_XAML_RENAME)
        self._confirmed = False

    def get_prefix(self):
        try:
            return self.UI_rename_prefix.Text.strip()
        except Exception:
            return ''

    def get_suffix(self):
        try:
            return self.UI_rename_suffix.Text.strip()
        except Exception:
            return ''

    def ShowDialog(self):
        super(OA_RenameDialog, self).ShowDialog()
        return self._confirmed

    def UIe_btn_ok_click(self, sender, e):
        self._confirmed = True
        self.Close()

    def UIe_btn_cancel_click(self, sender, e):
        self._confirmed = False
        self.Close()

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()
