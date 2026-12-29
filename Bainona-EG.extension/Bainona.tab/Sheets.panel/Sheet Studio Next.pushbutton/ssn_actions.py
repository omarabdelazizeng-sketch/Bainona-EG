# -*- coding: utf-8 -*-
"""Detached dialogs for the Sheet Studio toolbar. No Revit access and no writes.

Each *_request function returns plain values for the ExternalEvent queue, or
None. Every preview comes from bainona.sheet_actions_logic, which the writers
call again with rows read from the model.
"""
import os

from pyrevit import script  # noqa: F401 -- must precede wpf
import wpf
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import RoutedEventHandler, Visibility, WindowStartupLocation
from System.Windows.Controls.Primitives import ToggleButton

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.name_tokens import build_token_values
from bainona.sheet_actions_logic import RENAME_MODES, delete_effects, plan_duplicates, plan_new, plan_rename
from bainona.sheet_studio_logic import counted, natural_sort_key, unplaced_delete_candidates, visible_text

HERE = os.path.dirname(__file__)
VIEW_MODES = ('empty', 'views', 'detailing', 'dependent')

try:
    text_type = unicode
except NameError:
    text_type = str


def _load(window, filename, owner):
    wpf.LoadComponent(window, os.path.join(HERE, filename))
    OABaseWindow.__init__(window)
    window.Owner = owner
    window.WindowStartupLocation = WindowStartupLocation.CenterOwner


def _whole(text, low, high):
    """The whole number typed in a box, or None when it is not one from low to high."""
    try:
        value = int((text or u'').strip())
    except ValueError:
        return None
    return value if low <= value <= high else None


class PlannedRow(object):
    """One planned sheet: Reason is empty when it can be made."""

    def __init__(self, item, source_number=u''):
        self.Source = visible_text(source_number)
        self.Name = visible_text(item['name'])
        self.Number = visible_text(item['number'])
        self.Reason = item['reason']
        self.IsBlocked = bool(item['reason'])


class RenameRow(object):
    LABELS = {'ok': u'Ready', 'unchanged': u'No change', 'skipped': u'Not used'}

    def __init__(self, sheet_id):
        self.Id = sheet_id
        self.IsTicked = True
        self.Old = self.New = self.Status = self.Message = u''

    def show(self, entry):
        self.Old, self.New = visible_text(entry['old']), visible_text(entry['new'])
        self.Status = entry['status']
        self.Message = entry['reason'] or self.LABELS.get(entry['status'], u'')


class DeleteRow(object):
    def __init__(self, effect):
        self.Number, self.Name = visible_text(effect['number']), visible_text(effect['name'])
        parts = []
        if effect['unplaced']:
            parts.append(u'Left without a sheet: ' + u', '.join(effect['unplaced']))
        if effect['elsewhere']:
            parts.append(u'Also on another sheet: ' + u', '.join(effect['elsewhere']))
        self.Contents = u'\n'.join(parts) or u'No views or schedules on it'


class _ActionDialog(OABaseWindow):
    def UIe_header_drag(self, sender, args):
        from System.Windows.Input import MouseButtonState
        if args.LeftButton == MouseButtonState.Pressed:
            self.DragMove()

    def UIe_cancel(self, sender, args):
        self.Close()

    def _show_error(self, text):
        self.UI_error.Text = text
        self.UI_error.Visibility = Visibility.Visible if text else Visibility.Collapsed


class NewSheetsDialog(_ActionDialog):
    def __init__(self, title_block_types, all_rows, has_collections, owner):
        self.result = None
        self._ready = False
        self._all_rows, self._has_collections = list(all_rows), has_collections
        self._types = list(title_block_types or [])
        _load(self, 'NewSheetsNextUI.xaml', owner)
        self.UI_title_block.Items.Add(u'(None)')
        for item in self._types:
            self.UI_title_block.Items.Add(text_type(item.get('label', 'Title block')))
        self.UI_title_block.SelectedIndex = 0
        self.UI_count.Text = u'1'
        self.UI_start.Text = u'A-101'
        self.UI_name.Text = u''
        self._ready = True
        self._refresh()
        self.Loaded += self.UIe_loaded

    def UIe_loaded(self, sender, args):
        self.UI_start.Focus()

    def _refresh(self):
        count = _whole(self.UI_count.Text, 1, 200)
        planned = [] if count is None else plan_new(self.UI_start.Text, count, self.UI_name.Text,
                                                    self._all_rows, self._has_collections)
        self.UI_preview.ItemsSource = [PlannedRow(item) for item in planned]
        reasons = [item['reason'] for item in planned if item['reason']]
        self._show_error(u'Enter how many sheets, from 1 to 200.' if count is None else
                         reasons[0] if reasons else u'')
        self.UI_btn_create.IsEnabled = bool(planned) and not reasons
        self.UI_btn_create.Content = u'Create {0}'.format(counted(count or 0, 'sheet'))

    def UIe_input_changed(self, sender, args):
        if self._ready:
            self._refresh()

    def UIe_create(self, sender, args):
        self._refresh()
        if not self.UI_btn_create.IsEnabled:
            return
        index = self.UI_title_block.SelectedIndex
        type_id = int(self._types[index - 1]['id']) if index > 0 else None
        self.result = ('new_sheets', int(self.UI_count.Text), self.UI_start.Text.strip(),
                       self.UI_name.Text.strip(), type_id)
        self.Close()


class DuplicateDialog(_ActionDialog):
    def __init__(self, rows, all_rows, has_collections, owner):
        self.result = None
        self._ready = False
        self._rows = sorted(rows, key=lambda r: natural_sort_key(r.get('number', '')))
        self._numbers = dict((row['id'], row.get('number', u'')) for row in self._rows)
        self._all_rows, self._has_collections = list(all_rows), has_collections
        _load(self, 'DuplicateNextUI.xaml', owner)
        self.UI_copies.Text = u'1'
        self.UI_suffix.Text = u'-copy'
        self.UI_mode_empty.IsChecked = True
        for box in (self.UI_legends, self.UI_schedules, self.UI_revisions, self.UI_values):
            box.IsChecked = True
        self._ready = True
        self._refresh()

    def _refresh(self):
        copies = _whole(self.UI_copies.Text, 1, 10)
        planned = [] if copies is None else plan_duplicates(self._rows, copies, self.UI_suffix.Text,
                                                            self._all_rows, self._has_collections)
        self.UI_sources.ItemsSource = [PlannedRow(item, self._numbers[item['source_id']]) for item in planned]
        reasons = [item['reason'] for item in planned if item['reason']]
        self._show_error(u'Enter how many copies, from 1 to 10.' if copies is None else
                         u'{0} cannot be made. {1}'.format(counted(len(reasons), 'copy', 'copies'), reasons[0])
                         if reasons else u'')
        self.UI_btn_duplicate.IsEnabled = bool(planned) and not reasons
        self.UI_btn_duplicate.Content = u'Create {0}'.format(counted(len(planned), 'copy', 'copies'))

    def UIe_input_changed(self, sender, args):
        if self._ready:
            self._refresh()

    def UIe_duplicate(self, sender, args):
        self._refresh()
        if not self.UI_btn_duplicate.IsEnabled:
            return
        buttons = (self.UI_mode_empty, self.UI_mode_views, self.UI_mode_detailing, self.UI_mode_dependent)
        mode = next(name for name, button in zip(VIEW_MODES, buttons) if button.IsChecked)
        self.result = ('duplicate', tuple(int(row['id']) for row in self._rows), int(self.UI_copies.Text), mode,
                       self.UI_suffix.Text, bool(self.UI_legends.IsChecked), bool(self.UI_schedules.IsChecked),
                       bool(self.UI_revisions.IsChecked), bool(self.UI_values.IsChecked))
        self.Close()


class RenameDialog(_ActionDialog):
    """Result: ((sheet id, 'number' | 'name', new value), ...) for the normal Apply path."""

    def __init__(self, rows, all_rows, has_collections, specs, owner):
        self.result = None
        self._ready = False
        self._all_rows, self._has_collections = list(all_rows), has_collections
        self._data = []
        for row in rows:
            row = dict(row)
            row['token_values'] = build_token_values(row, specs)
            self._data.append(row)
        _load(self, 'RenameNextUI.xaml', owner)
        for label in ['Sheet Number', 'Sheet Name', '#'] + [spec.get('label', spec['name']) for spec in specs]:
            self.UI_token.Items.Add(u'{' + label + u'}')
        self.UI_token.SelectedIndex = 0
        self.UI_start.Text, self.UI_step.Text, self.UI_pad.Text = u'1', u'1', u'3'
        self.UI_match_case.IsChecked = True
        self._collection = ObservableCollection[RenameRow]()
        for row in self._data:
            self._collection.Add(RenameRow(row['id']))
        self.UI_preview.ItemsSource = self._collection
        self.UI_field.SelectedIndex = 0
        self.UI_mode.SelectedIndex = 0
        enable_range_tick(self.UI_preview, is_ticked=lambda row: row.IsTicked, set_ticked=self._set_ticks,
                          after=self._refresh)
        self.UI_preview.AddHandler(ToggleButton.ClickEvent, RoutedEventHandler(self.UIe_tick_clicked))
        self._ready = True
        self._show_mode()
        self._refresh()

    def _mode(self):
        return RENAME_MODES[max(0, self.UI_mode.SelectedIndex)]

    def _show_mode(self):
        mode = self._mode()
        for panel, shown in ((self.UI_panel_text, mode != 'replace'), (self.UI_panel_replace, mode == 'replace'),
                             (self.UI_panel_tokens, mode == 'set')):
            panel.Visibility = Visibility.Visible if shown else Visibility.Collapsed
        self.UI_text_label.Text = {'prefix': u'Text before', 'suffix': u'Text after'}.get(mode, u'New value')

    def _refresh(self):
        field = 'number' if self.UI_field.SelectedIndex == 0 else 'name'
        options = {'text': self.UI_text.Text, 'find': self.UI_find.Text, 'replace': self.UI_replace.Text,
                   'match_case': bool(self.UI_match_case.IsChecked), 'start': self.UI_start.Text,
                   'step': self.UI_step.Text, 'pad': self.UI_pad.Text}
        entries = plan_rename(self._data, self._all_rows, self._has_collections, field, self._mode(), options,
                              [row.Id for row in self._collection if not row.IsTicked])
        for row, entry in zip(self._collection, entries):
            row.show(entry)
        self.UI_preview.Items.Refresh()
        self._edits = tuple((entry['id'], field, entry['new']) for entry in entries if entry['status'] == 'ok')
        blocked = sum(1 for entry in entries if entry['status'] == 'blocked')
        self._show_error(u'{0} blocked: change the text, or untick {1}.'.format(
            counted(blocked, 'row'), u'it' if blocked == 1 else u'them') if blocked else u'')
        self.UI_btn_apply.Content = u'Rename {0}'.format(counted(len(self._edits), 'sheet'))
        self.UI_btn_apply.IsEnabled = bool(self._edits) and not blocked

    def _set_ticks(self, rows, value):
        for row in rows:
            row.IsTicked = bool(value)

    def UIe_tick_clicked(self, sender, args):
        self._refresh()  # The TwoWay binding already wrote IsTicked.

    def UIe_input_changed(self, sender, args):
        if self._ready:
            self._refresh()

    def UIe_field_changed(self, sender, args):
        if self._ready:
            self._show_mode()
            self._refresh()

    def UIe_insert_token(self, sender, args):
        self.UI_text.SelectedText = self.UI_token.SelectedItem
        self.UI_text.CaretIndex = self.UI_text.SelectionStart + self.UI_text.SelectionLength
        self.UI_text.Focus()

    def UIe_apply(self, sender, args):
        self._refresh()
        if self.UI_btn_apply.IsEnabled:
            self.result = self._edits
            self.Close()


class DeleteDialog(_ActionDialog):
    def __init__(self, rows, owner):
        self.result = None
        self._ids = tuple(int(row['id']) for row in rows)
        self._candidates = unplaced_delete_candidates(rows)
        _load(self, 'DeleteNextUI.xaml', owner)
        self.UI_sheets.ItemsSource = [DeleteRow(effect) for effect in delete_effects(rows)]
        count = len(self._candidates)
        self.UI_delete_views_text.Text = (
            u'Also delete the {0} left without a sheet:'.format(counted(count, 'view or schedule', 'views and schedules'))
            if count else u'No view or schedule is left without a sheet.')
        self.UI_delete_views.IsEnabled = bool(count)
        self.UI_view_list.Text = u'\n'.join(u'{0}: {1}'.format(item['kind'], visible_text(item['label']))
                                            for item in self._candidates)
        self.UI_view_list.Visibility = Visibility.Visible if count else Visibility.Collapsed
        self._show_count()

    def _show_count(self):
        text = u'Delete {0}'.format(counted(len(self._ids), 'sheet'))
        if self.UI_delete_views.IsChecked:
            text += u' and {0}'.format(counted(len(self._candidates), 'view'))
        self.UI_btn_delete.Content = text

    def UIe_views_clicked(self, sender, args):
        self._show_count()

    def UIe_delete(self, sender, args):
        views = tuple(int(item['id']) for item in self._candidates) if self.UI_delete_views.IsChecked else ()
        self.result = ('delete', self._ids, views)
        self.Close()


def _ask(dialog):
    dialog.ShowDialog()
    return dialog.result


def new_sheets_request(owner, title_block_types, all_rows, has_collections):
    return _ask(NewSheetsDialog(title_block_types, all_rows, has_collections, owner))


def duplicate_request(owner, rows, all_rows, has_collections):
    return _ask(DuplicateDialog(rows, all_rows, has_collections, owner))


def rename_edits(owner, rows, all_rows, has_collections, specs):
    return _ask(RenameDialog(rows, all_rows, has_collections, specs, owner))


def delete_request(owner, rows):
    return _ask(DeleteDialog(rows, owner))
