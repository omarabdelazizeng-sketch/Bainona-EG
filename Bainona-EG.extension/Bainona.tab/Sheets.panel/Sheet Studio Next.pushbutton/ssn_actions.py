# -*- coding: utf-8 -*-
"""Detached dialogs and plain-value requests for Sheet Studio actions."""
import os
import re

from pyrevit import script  # noqa: F401 -- must precede wpf
import wpf
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import Visibility
from System.Windows import WindowStartupLocation

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.sheet_studio_logic import counted, natural_sort_key
from bainona.sheet_studio_sync import rename_preview

HERE = os.path.dirname(__file__)

try:
    text_type = unicode
except NameError:
    text_type = str


def increment_sheet_number(value, offset=1):
    """Increment trailing digits while preserving their width; otherwise append digits."""
    value = text_type(value or u'')
    match = re.match(u'^(.*?)([0-9]+)$', value)
    if match:
        return u'{0}{1:0{2}d}'.format(match.group(1), int(match.group(2)) + offset, len(match.group(2)))
    return u'{0}{1}'.format(value, offset)


def _load(window, filename, owner):
    wpf.LoadComponent(window, os.path.join(HERE, filename))
    OABaseWindow.__init__(window)
    window.Owner = owner
    window.WindowStartupLocation = WindowStartupLocation.CenterOwner


def _number_preview(start, count):
    return [increment_sheet_number(start, i) for i in range(count)]


class NewSheetNumber(object):
    def __init__(self, number, taken):
        self.Number = number
        self.IsTaken = number in taken


class DuplicatePreviewRow(object):
    def __init__(self, number, name, new_number, is_taken=False):
        self.Number = number
        self.Name = name
        self.NewNumber = new_number
        self.IsTaken = is_taken


class RenamePreviewRow(object):
    def __init__(self, entry):
        self.Id = int(entry['id'])
        self.Old = entry['old']
        self.New = entry['new']
        self.Status = entry['status']
        self.IsTicked = self.Status == 'ok'


class _ActionDialog(OABaseWindow):
    def UIe_header_drag(self, sender, args):
        from System.Windows.Input import MouseButtonState
        if args.LeftButton == MouseButtonState.Pressed:
            self.DragMove()


class NewSheetsDialog(_ActionDialog):
    def __init__(self, title_block_types, existing_numbers, owner):
        self.result = None
        self._taken = set(text_type(n) for n in existing_numbers)
        self._types = list(title_block_types or [])
        _load(self, 'NewSheetsNextUI.xaml', owner)
        self.UI_title_block.Items.Add(u'(None)')
        for item in self._types:
            self.UI_title_block.Items.Add(text_type(item.get('label', 'Title block')))
        self.UI_title_block.SelectedIndex = 0
        self.UI_count.Text = u'1'
        self.UI_start.Text = u'A-101'
        self.UI_name.Text = u''
        self._refresh()
        self.Loaded += self.UIe_loaded

    def UIe_loaded(self, sender, args):
        self.UI_start.Focus()

    def _refresh(self):
        try:
            count = int(self.UI_count.Text)
            if count < 1 or count > 200:
                raise ValueError()
            numbers = _number_preview(self.UI_start.Text.strip(), count)
            valid = bool(self.UI_start.Text.strip()) and not any(n in self._taken for n in numbers)
        except Exception:
            numbers, valid = [], False
        self.UI_preview.ItemsSource = [NewSheetNumber(n, self._taken) for n in numbers]
        if not numbers:
            self.UI_error.Text = u'Enter a count from 1 to 200 and a start number.'
        elif not self.UI_start.Text.strip():
            self.UI_error.Text = u'Enter a start number.'
        elif not valid:
            self.UI_error.Text = u'Some numbers already exist; change the start number.'
        else:
            self.UI_error.Text = u''
        self.UI_error.Visibility = Visibility.Visible if self.UI_error.Text else Visibility.Collapsed
        self.UI_btn_create.IsEnabled = valid

    def UIe_input_changed(self, sender, args):
        self._refresh()

    def UIe_create(self, sender, args):
        if not self.UI_btn_create.IsEnabled:
            return
        index = self.UI_title_block.SelectedIndex
        type_id = int(self._types[index - 1].get('id')) if index > 0 else None
        self.result = ('new_sheets', int(self.UI_count.Text), self.UI_start.Text.strip(),
                       self.UI_name.Text.strip(), type_id)
        self.Close()

    def UIe_cancel(self, sender, args):
        self.Close()


class DuplicateDialog(_ActionDialog):
    def __init__(self, rows, existing_numbers, owner):
        self.result = None
        self._rows = sorted(list(rows or []), key=lambda r: natural_sort_key(r.get('number', '')))
        self._taken = set(text_type(n) for n in existing_numbers)
        _load(self, 'DuplicateNextUI.xaml', owner)
        self.UI_copies.Text = u'1'
        self.UI_mode_empty.IsChecked = True
        self.UI_suffix.Text = u'-copy'
        self.UI_sources.ItemsSource = self._build_preview()
        self.UI_mode_empty.Checked += self.UIe_mode_changed
        self.UI_mode_views.Checked += self.UIe_mode_changed
        self.UI_mode_detailing.Checked += self.UIe_mode_changed
        self._refresh()

    def _build_preview(self):
        suffix = self.UI_suffix.Text or u''
        try:
            copies = max(1, int(self.UI_copies.Text))
        except Exception:
            copies = 1
        used = set(self._taken)
        preview = []
        for row in self._rows:
            for index in range(copies):
                copy_suffix = suffix if index == 0 else u'{0}-{1}'.format(suffix, index + 1)
                number = text_type(row.get('number', '')) + copy_suffix
                taken = number in used
                preview.append(DuplicatePreviewRow(row.get('number', ''), row.get('name', ''), number, taken))
                used.add(number)
        return preview

    def _refresh(self):
        try:
            copies = int(self.UI_copies.Text)
            valid = (1 <= copies <= 10 and bool(self._rows) and bool(self.UI_suffix.Text)
                     and not any(row.IsTaken for row in self._build_preview()))
        except Exception:
            valid, copies = False, 1
        self.UI_sources.ItemsSource = self._build_preview()
        self.UI_error.Text = (u'Enter 1 to 10 copies and a number suffix.' if not self._rows or not self.UI_suffix.Text or copies < 1 or copies > 10
                              else u'A preview number already exists; change the suffix.' if not valid else u'')
        self.UI_error.Visibility = Visibility.Visible if self.UI_error.Text else Visibility.Collapsed
        self.UI_btn_duplicate.IsEnabled = valid
        self.UI_btn_duplicate.Content = u'Duplicate {0}'.format(counted(len(self._rows) * copies, 'sheet'))

    def UIe_mode_changed(self, sender, args):
        pass

    def UIe_input_changed(self, sender, args):
        self._refresh()

    def UIe_duplicate(self, sender, args):
        if not self.UI_btn_duplicate.IsEnabled:
            return
        mode = ('empty' if self.UI_mode_empty.IsChecked else
                'views' if self.UI_mode_views.IsChecked else 'detailing')
        self.result = ('duplicate', tuple(int(r['id']) for r in self._rows),
                       int(self.UI_copies.Text), mode, self.UI_suffix.Text)
        self.Close()

    def UIe_cancel(self, sender, args):
        self.Close()


class RenameDialog(_ActionDialog):
    def __init__(self, rows, other_numbers, owner):
        self.result = None
        self._rows = list(rows or [])
        self._other_numbers = list(other_numbers or [])
        self._preview_items = []
        _load(self, 'RenameNextUI.xaml', owner)
        self._collection = ObservableCollection[RenamePreviewRow]()
        self.UI_preview.ItemsSource = self._collection
        self._ready = False
        self.UI_field.SelectedIndex = 0
        self.UI_mode.SelectedIndex = 0
        enable_range_tick(self.UI_preview, lambda row: row.IsTicked, self._set_ticks,
                          tick_column=0)
        self._ready = True
        self._refresh()

    def _values(self):
        field = 'number' if self.UI_field.SelectedIndex == 0 else 'name'
        mode = ('prefix', 'suffix', 'replace', 'set')[max(0, self.UI_mode.SelectedIndex)]
        return field, mode, self.UI_text.Text, self.UI_find.Text, self.UI_replace.Text

    def _refresh(self):
        field, mode, text, find, replace = self._values()
        self._preview_items = rename_preview(self._rows, field, mode, text, find, replace,
                                            self._other_numbers if field == 'number' else ())
        self._collection.Clear()
        for entry in self._preview_items:
            self._collection.Add(RenamePreviewRow(entry))
        ok_count = sum(1 for row in self._collection if row.Status == 'ok' and row.IsTicked)
        self.UI_btn_apply.Content = u'Rename {0} sheets'.format(ok_count)
        self.UI_btn_apply.IsEnabled = ok_count > 0

    def _set_ticks(self, rows, value):
        for row in rows:
            row.IsTicked = bool(value)
        self.UI_preview.Items.Refresh()
        self._refresh_apply()

    def _refresh_apply(self):
        count = sum(1 for row in self._collection if row.Status == 'ok' and row.IsTicked)
        self.UI_btn_apply.Content = u'Rename {0} sheets'.format(count)
        self.UI_btn_apply.IsEnabled = count > 0

    def UIe_input_changed(self, sender, args):
        if self._ready:
            self._refresh()

    def UIe_field_changed(self, sender, args):
        if not self._ready:
            return
        replace = self.UI_mode.SelectedIndex == 2
        self.UI_find.IsEnabled = replace
        self.UI_replace.IsEnabled = replace
        self._refresh()

    def UIe_tick_changed(self, sender, args):
        item = getattr(sender, 'DataContext', None)
        if item is not None:
            item.IsTicked = bool(sender.IsChecked)
        self._refresh_apply()

    def UIe_apply(self, sender, args):
        field = self._values()[0]
        edits = tuple((row.Id, row.New.strip()) for row in self._collection
                      if row.Status == 'ok' and row.IsTicked)
        if edits:
            self.result = ('rename', field, edits)
            self.Close()

    def UIe_cancel(self, sender, args):
        self.Close()


class DeleteDialog(_ActionDialog):
    def __init__(self, rows, owner):
        self.result = None
        self._rows = list(rows or [])
        _load(self, 'DeleteNextUI.xaml', owner)
        self.UI_sheets.ItemsSource = [DuplicatePreviewRow(r.get('number', ''), r.get('name', ''), '')
                                      for r in self._rows]
        self.UI_btn_delete.Content = u'Delete {0} sheets'.format(len(self._rows))
        self.UI_btn_delete.IsEnabled = bool(self._rows)

    def UIe_delete(self, sender, args):
        if self._rows:
            self.result = ('delete', tuple(int(r['id']) for r in self._rows))
            self.Close()

    def UIe_cancel(self, sender, args):
        self.Close()


def new_sheets_request(owner, title_block_types, existing_numbers):
    dialog = NewSheetsDialog(title_block_types, existing_numbers, owner)
    dialog.ShowDialog()
    return dialog.result


def duplicate_request(owner, rows, existing_numbers):
    dialog = DuplicateDialog(rows, existing_numbers, owner)
    dialog.ShowDialog()
    return dialog.result


def rename_request(owner, rows, other_numbers):
    dialog = RenameDialog(rows, other_numbers, owner)
    dialog.ShowDialog()
    return dialog.result


def delete_request(owner, rows):
    dialog = DeleteDialog(rows, owner)
    dialog.ShowDialog()
    return dialog.result
