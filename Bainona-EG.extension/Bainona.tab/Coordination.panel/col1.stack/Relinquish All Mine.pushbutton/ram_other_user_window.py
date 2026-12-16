# -*- coding: utf-8 -*-
# ram_other_user_window.py -- "For another user" dialog of Relinquish All Mine.
# Author: Omar Abdelaziz
#
# Modal, opened from the main window. NO Revit writes and no Revit.ini writes
# here: the dialog only checks the password and the username and stashes the
# cleaned name in result_name. script.py does the work after the main window
# has closed.

import os

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

from pyrevit import script  # noqa: F401  Must precede wpf.
import wpf
from System.Windows import Visibility

from bainona.wpf import OABaseWindow
from ram_other_user import (
    validate_username,
    verify_password,
    record_failed_attempt,
    attempts_left,
)

PATH_XAML = os.path.join(os.path.dirname(__file__), 'OtherUserUI.xaml')


class OtherUserDialog(OABaseWindow):

    def __init__(self, app, gate, model_count):
        wpf.LoadComponent(self, PATH_XAML)
        super(OtherUserDialog, self).__init__()   # injects OAStyles

        self.app = app
        self._gate = gate
        # Read by the main window after ShowDialog(). None = cancelled.
        self.result_name = None

        # Wired here, not in XAML: render_xaml.ps1 strips only the event
        # names it knows, and PasswordChanged is not one of them.
        self.UI_password.PasswordChanged += self.UIe_inputs_changed

        self.UI_scope.Text = '{0} ticked model(s){1}you are "{2}"'.format(
            model_count, u'  ·  ', app.Username)
        self._update_understand_text()
        self._update_ok()

    def _show_error(self, text):
        self.UI_error.Text = text or ''
        self.UI_error.Visibility = Visibility.Visible if text else Visibility.Collapsed

    def _update_understand_text(self):
        name = (self.UI_username.Text or '').strip() or 'this user'
        self.UI_understand_text.Text = (
            u'I understand: if {0} still has unsynced changes in their own local '
            u'copy, they may lose those changes.').format(name)

    def _update_ok(self):
        filled = bool(self.UI_password.Password) and bool((self.UI_username.Text or '').strip())
        self.UI_btn_ok.IsEnabled = filled and bool(self.UI_chk_understand.IsChecked) \
            and attempts_left() > 0

    def UIe_inputs_changed(self, sender, e):
        self._update_ok()

    def UIe_username_changed(self, sender, e):
        # The confirmation was given for a specific name: untick on any change.
        self.UI_chk_understand.IsChecked = False
        self._update_understand_text()
        self._show_error(None)
        self._update_ok()

    def UIe_btn_ok(self, sender, e):
        if attempts_left() <= 0:
            self._show_error('Too many wrong passwords in this Revit session. Restart Revit '
                             'to try again.')
            self._update_ok()
            return
        ok, cleaned = validate_username(self.UI_username.Text, self.app.Username)
        if not ok:
            self._show_error(cleaned)
            return
        if not verify_password(self.UI_password.Password, self._gate):
            record_failed_attempt()
            self.UI_password.Clear()
            left = attempts_left()
            if left <= 0:
                self._show_error('Wrong password. No attempts left in this Revit session.')
            else:
                self._show_error('Wrong password. {0} attempt(s) left in this Revit '
                                 'session.'.format(left))
            self._update_ok()
            return
        self.result_name = cleaned
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_name = None
        self.Close()
