# -*- coding: utf-8 -*-
"""Sheet Studio P7: View/Sheet Sets UI dialogs and pure helpers.

Provides OA_SaveNewSetWindow and OA_PickSetWindow for creating, adding to,
removing from, and deleting View/Sheet Sets.
"""
import os
import sys

try:
    from pyrevit import script as _pyrevit_paths  # noqa: F401
except ImportError:
    pass
try:
    import wpf
    from System.Windows import Visibility
    from bainona.wpf import OABaseWindow
except (ImportError, Exception):
    wpf = None
    class OABaseWindow(object):
        pass

from bainona.sheet_sets import validate_set_name, add_members, remove_members
from bainona.sheet_studio_logic import counted

HERE = os.path.dirname(__file__)

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)


# =============================================================================
# 1. PURE LOGIC HELPERS
# =============================================================================

def validate_new_set_name(name, existing_names=None, allow_overwrite=False):
    """Validate set name, returning (is_valid, is_duplicate, error_message)."""
    name_str = text_type(name or '').strip()
    if not name_str:
        return False, False, 'View/Sheet Set name cannot be empty.'

    err = validate_set_name(name_str, existing_names=None, allow_empty=False)
    if err:
        return False, False, err

    if existing_names:
        existing_lower = set(text_type(n).strip().lower() for n in existing_names)
        if name_str.lower() in existing_lower:
            if not allow_overwrite:
                return False, True, u'A View/Sheet Set named "{0}" already exists.'.format(name_str)
            else:
                return True, True, u'Set "{0}" will be replaced.'.format(name_str)

    return True, False, ''


# =============================================================================
# 2. DIALOGS
# =============================================================================

def _guard(method):
    def wrapped(*args, **kwargs):
        try:
            return method(*args, **kwargs)
        except Exception as ex:
            import traceback
            sys.stderr.write(u'SheetSets error: {0}\n{1}\n'.format(ex, traceback.format_exc()))
    return wrapped


class OA_SaveNewSetWindow(OABaseWindow):
    def __init__(self, ticked_count, existing_names=None, owner=None):
        self._existing_names = list(existing_names or [])
        self.result_name = None
        self.result_overwrite = False

        wpf.LoadComponent(self, os.path.join(HERE, 'SaveSetUI.xaml'))
        super(OA_SaveNewSetWindow, self).__init__()

        from ss_window import initialise_dialog
        if owner is not None:
            initialise_dialog(self, owner)

        self.UI_scope.Text = u'Save {0} as a new set'.format(counted(ticked_count, 'ticked sheet'))
        self._validate()
        # Type straight away: the name box had no focus when the dialog opened (seen live).
        self.Loaded += lambda sender, e: self.UI_set_name.Focus()

    def _validate(self):
        name = self.UI_set_name.Text.strip()
        replace = bool(self.UI_replace_existing.IsChecked)
        is_valid, is_dup, msg = validate_new_set_name(name, self._existing_names, allow_overwrite=replace)

        if is_dup:
            self.UI_replace_existing.Visibility = Visibility.Visible
            if not replace:
                self.UI_validation_error.Text = msg + ' Tick below to replace it.'
                self.UI_validation_error.Visibility = Visibility.Visible
                self.UI_btn_save.IsEnabled = False
            else:
                self.UI_validation_error.Text = msg
                self.UI_validation_error.Visibility = Visibility.Visible
                self.UI_btn_save.IsEnabled = True
        elif not is_valid:
            self.UI_replace_existing.Visibility = Visibility.Collapsed
            self.UI_validation_error.Text = msg
            self.UI_validation_error.Visibility = Visibility.Visible if name else Visibility.Collapsed
            self.UI_btn_save.IsEnabled = False
        else:
            self.UI_replace_existing.Visibility = Visibility.Collapsed
            self.UI_validation_error.Visibility = Visibility.Collapsed
            self.UI_btn_save.IsEnabled = True

    @_guard
    def UIe_header_drag(self, sender, e):
        self.DragMove()

    @_guard
    def UIe_header_btn_close(self, sender, e):
        self.Close()

    @_guard
    def UIe_set_name_changed(self, sender, e):
        self._validate()

    @_guard
    def UIe_replace_checked(self, sender, e):
        self._validate()

    @_guard
    def UIe_btn_save(self, sender, e):
        name = self.UI_set_name.Text.strip()
        self.result_name = name
        self.result_overwrite = bool(self.UI_replace_existing.IsChecked)
        self.Close()

    @_guard
    def UIe_btn_cancel(self, sender, e):
        self.Close()


class OA_PickSetWindow(OABaseWindow):
    def __init__(self, sets_list, mode='add', ticked_count=0, owner=None):
        self._sets = list(sets_list or [])
        self._mode = mode  # 'add', 'remove', 'delete'
        self.result_set = None

        wpf.LoadComponent(self, os.path.join(HERE, 'PickSetUI.xaml'))
        super(OA_PickSetWindow, self).__init__()

        from ss_window import initialise_dialog
        if owner is not None:
            initialise_dialog(self, owner)

        if self._mode == 'add':
            self.UI_title.Text = 'Add to View/Sheet Set'
            self.UI_scope.Text = u'Add {0} to an existing set'.format(counted(ticked_count, 'ticked sheet'))
            self.UI_btn_action.Content = 'Add to Set'
            self.UI_confirm_message.Text = 'Selected sheets will be combined with the existing members.'
        elif self._mode == 'remove':
            self.UI_title.Text = 'Remove from View/Sheet Set'
            self.UI_scope.Text = u'Remove {0} from an existing set'.format(counted(ticked_count, 'ticked sheet'))
            self.UI_btn_action.Content = 'Remove from Set'
            self.UI_confirm_message.Text = 'Selected sheets will be removed from the set if they are currently members.'
        elif self._mode == 'delete':
            self.UI_title.Text = 'Delete View/Sheet Set'
            self.UI_scope.Text = 'Choose a View/Sheet Set to delete'
            self.UI_btn_action.Content = 'Delete'
            self.UI_btn_action.SetResourceReference(self.UI_btn_action.StyleProperty, 'BrandDangerButton')
            self.UI_confirm_message.Text = 'This permanently deletes the set. Sheets and views in the model will not be deleted.'

        self.UI_set_choice.Items.Clear()
        for s in self._sets:
            member_count = len(s.get('member_ids') or s.get('views') or [])
            self.UI_set_choice.Items.Add(u'{0} ({1} sheets/views)'.format(s['name'], member_count))
        if self._sets:
            self.UI_set_choice.SelectedIndex = 0
            self.UI_btn_action.IsEnabled = True
        else:
            self.UI_confirm_message.Text = 'No View/Sheet Sets exist in this document.'
            self.UI_btn_action.IsEnabled = False

    @_guard
    def UIe_header_drag(self, sender, e):
        self.DragMove()

    @_guard
    def UIe_header_btn_close(self, sender, e):
        self.Close()

    @_guard
    def UIe_set_selected(self, sender, e):
        pass

    @_guard
    def UIe_btn_action(self, sender, e):
        idx = self.UI_set_choice.SelectedIndex
        if idx >= 0 and idx < len(self._sets):
            self.result_set = self._sets[idx]
            self.Close()

    @_guard
    def UIe_btn_cancel(self, sender, e):
        self.Close()
