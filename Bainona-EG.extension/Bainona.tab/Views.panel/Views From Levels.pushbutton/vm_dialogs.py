# -*- coding: ascii -*-
# View Manager -- Rename dialog
# Author: Omar Abdelaziz

import os

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Windows import Window
from System.Windows.Input import MouseButtonState

_DIR             = os.path.dirname(__file__)
PATH_XAML_RENAME = os.path.join(_DIR, 'RenameUI.xaml')


class OA_RenameDialog(Window):
    """
    Small modal dialog for the Rename Views operation.

    Fields:
      - Prefix : text prepended to the base name
      - Name   : editable view name (single-view only; disabled for multi-select)
      - Suffix : text appended to the base name

    Live preview updates as the user types.

    ShowDialog() returns True if user clicked Rename, False if cancelled.
    get_prefix()   returns the prefix string.
    get_suffix()   returns the suffix string.
    get_new_name() returns the edited Name string, or None when multi-select
                   (meaning each view's original name is kept as the base).
    """

    def __init__(self, view_names):
        wpf.LoadComponent(self, PATH_XAML_RENAME)
        self._confirmed  = False
        self._view_names = view_names

        # Window title
        count = len(view_names)
        title = 'Rename View' if count == 1 else 'Rename Views ({0} selected)'.format(count)
        self.UI_rename_title.Text = title

        # Name field -- single view: pre-fill and allow editing; multi: disable
        if count == 1:
            self.UI_rename_name.Text      = view_names[0]
            self.UI_rename_name.IsEnabled = True
        else:
            self.UI_rename_name.Text      = u'\u2014'
            self.UI_rename_name.IsEnabled = False

        self._update_preview()

    # ----------------------------------------------------------------

    def get_prefix(self):
        try:
            return self.UI_rename_prefix.Text
        except Exception:
            return ''

    def get_suffix(self):
        try:
            return self.UI_rename_suffix.Text
        except Exception:
            return ''

    def get_new_name(self):
        """Returns the edited name, or None when multi-select (keep each view's original)."""
        try:
            if self.UI_rename_name.IsEnabled:
                return self.UI_rename_name.Text
        except Exception:
            pass
        return None

    # ----------------------------------------------------------------

    def UIe_update_preview(self, sender, e):
        self._update_preview()

    def _update_preview(self):
        try:
            p = self.UI_rename_prefix.Text
            s = self.UI_rename_suffix.Text
            if self.UI_rename_name.IsEnabled:
                n = self.UI_rename_name.Text
                self.UI_rename_preview.Text = u'{0}{1}{2}'.format(p, n, s)
            else:
                self.UI_rename_preview.Text = u'{0}\u2039original\u203a{1}'.format(p, s)
        except Exception:
            pass

    # ----------------------------------------------------------------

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
