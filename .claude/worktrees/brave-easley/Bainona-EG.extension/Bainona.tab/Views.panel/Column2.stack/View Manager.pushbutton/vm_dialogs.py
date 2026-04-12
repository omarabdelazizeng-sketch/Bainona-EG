# -*- coding: ascii -*-
# View Manager -- small modal dialogs (Rename)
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

    Single view:   Name field is pre-filled and editable. Live preview updates.
    Multiple views: Name field is disabled; preview shows Prefix<original>Suffix.

    ShowDialog() returns True if user clicked Rename, False if cancelled.
    get_prefix()   -- text to prepend
    get_suffix()   -- text to append
    get_new_name() -- new base name when single view, None when multi-select
    """

    def __init__(self, view_names):
        wpf.LoadComponent(self, PATH_XAML_RENAME)
        self._confirmed  = False
        self._view_names = view_names

        count = len(view_names)
        title = 'Rename View' if count == 1 else 'Rename Views ({0} selected)'.format(count)
        self.UI_rename_title.Text = title

        if count == 1:
            self.UI_rename_name.Text      = view_names[0]
            self.UI_rename_name.IsEnabled = True
        else:
            self.UI_rename_name.Text      = u'\u2014'
            self.UI_rename_name.IsEnabled = False

        self._update_preview()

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
        """Returns the edited name string when single-view, None when multi-select."""
        try:
            if self.UI_rename_name.IsEnabled:
                return self.UI_rename_name.Text
        except Exception:
            pass
        return None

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

    def ShowDialog(self):
        super(OA_RenameDialog, self).ShowDialog()
        return self._confirmed

    def UIe_update_preview(self, sender, e):
        self._update_preview()

    def UIe_btn_ok_click(self, sender, e):
        self._confirmed = True
        self.Close()

    def UIe_btn_cancel_click(self, sender, e):
        self._confirmed = False
        self.Close()

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()
