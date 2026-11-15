# -*- coding: utf-8 -*-
"""Detached Sheet Studio action dialogs. No Autodesk imports or model writes."""
import os
import copy
from pyrevit import script as _pyrevit_paths  # noqa: F401 -- before wpf, see ss_window.py
import wpf
from System.Collections.ObjectModel import ObservableCollection
from bainona.wpf import OABaseWindow
from bainona.name_tokens import modify_names, build_token_values
from bainona.sheet_studio_logic import validate_sheet_edits, visible_text
from ss_window import guard_ui_handlers, content_text

HERE = os.path.dirname(__file__)


class NamePreviewRow(object):
    def __init__(self, item, error=''):
        self.Id = item['id']
        self.Old = visible_text(item['old'])
        self.New = visible_text(item['new'])
        self.Error = error or item.get('error', '')
        self.HasError = bool(self.Error)


def _token_row(row, specs):
    """Labels are for tokens only; writes always keep the descriptor key."""
    result = copy.deepcopy(row)
    values = dict(result.get('token_values', {}))
    values.update(build_token_values(result, specs))
    result['token_values'] = values
    return result


@guard_ui_handlers
class OA_ModifyNamesWindow(OABaseWindow):
    def __init__(self, rows, all_rows, specs, edit_keys, has_collections, owner):
        self._ready = False
        self.result_edits = None
        self._rows = [_token_row(r, specs) for r in rows]
        self._all_rows = copy.deepcopy(all_rows)
        self._keys = edit_keys
        self._has_collections = has_collections
        self._preview = []
        wpf.LoadComponent(self, os.path.join(HERE, 'ModifyNamesUI.xaml'))
        super(OA_ModifyNamesWindow, self).__init__()
        self.Owner = owner
        self.Height = min(self.Height, max(600, owner.Height-24))
        self.Width = min(self.Width, max(660, owner.Width-24))
        self.UI_scope.Text = u'{0} sheets. OK stages changes; Apply writes them later.'.format(len(rows))
        self.UI_token_choice.Items.Add(content_text('{Sheet Number}'))
        self.UI_token_choice.Items.Add(content_text('{Sheet Name}'))
        self.UI_token_choice.Items.Add(content_text('{#}'))
        for spec in specs:
            self.UI_token_choice.Items.Add(content_text('{' + spec.get('label', spec['name']) + '}'))
        self.UI_token_choice.SelectedIndex = 0
        self._ready = True
        self._refresh_preview()

    def _options(self):
        return {'find': self.UI_find.Text, 'replace': self.UI_replace.Text,
                'case_sensitive': bool(self.UI_case.IsChecked),
                'prefix': self.UI_prefix.Text, 'suffix': self.UI_suffix.Text,
                'template': self.UI_template.Text,
                'start': self.UI_start.Text, 'step': self.UI_step.Text, 'pad': self.UI_pad.Text}

    def _refresh_preview(self):
        target = 'number' if self.UI_target.SelectedIndex == 0 else 'name'
        mode = ('find_replace', 'prefix_suffix', 'tokens')[max(0, self.UI_modes.SelectedIndex)]
        self._preview = modify_names(self._rows, target, mode, self._options())
        key = self._keys[target]
        edits = [{'id': p['id'], 'key': key, 'value': p['new']}
                 for p in self._preview if not p.get('error') and p['old'] != p['new']]
        errors = validate_sheet_edits(self._all_rows, edits, self._has_collections,
                                      self._keys['number'], self._keys['name'])
        collection = ObservableCollection[NamePreviewRow]()
        bad = 0
        for item in self._preview:
            error = item.get('error', '') or errors.get((item['id'], key), '')
            bad += bool(error)
            collection.Add(NamePreviewRow(item, error))
        self.UI_preview.ItemsSource = collection
        self.UI_error.Text = ('{0} rows have errors. Correct them before staging.'.format(bad)
                              if bad else '{0} changes ready to stage.'.format(len(edits)))
        self.UI_ok.IsEnabled = bool(edits) and not bad
        self._result = edits

    def UIe_changed(self, sender, e):
        if self._ready:
            self._refresh_preview()

    def UIe_modes_changed(self, sender, e):
        if self._ready and e.Source == self.UI_modes:
            self._refresh_preview()

    def UIe_insert_token(self, sender, e):
        selected = self.UI_token_choice.SelectedItem
        if selected is not None:
            self.UI_template.SelectedText = selected.Text
            self.UI_template.Focus()

    def UIe_ok(self, sender, e):
        self._refresh_preview()
        if self.UI_ok.IsEnabled:
            self.result_edits = self._result
            self.Close()

    def UIe_cancel(self, sender, e):
        self.Close()


@guard_ui_handlers
class OA_DuplicateWindow(OABaseWindow):
    def __init__(self, owner):
        self.result_options = None
        wpf.LoadComponent(self, os.path.join(HERE, 'DuplicateUI.xaml'))
        super(OA_DuplicateWindow, self).__init__()
        self.Owner = owner

    def UIe_ok(self, sender, e):
        try:
            copies = int(self.UI_copies.Text)
            if copies < 1 or copies > 10:
                raise ValueError('Copies must be from 1 to 10.')
        except (ValueError, TypeError):
            self.UI_error.Text = 'Enter a whole number of copies from 1 to 10.'
            return
        self.result_options = {
            'copies': copies,
            'duplicate_option': ('with_detailing', 'without_detailing', 'as_dependent')[
                max(0, self.UI_duplicate_option.SelectedIndex)],
            'keep_legends': bool(self.UI_legends.IsChecked),
            'keep_schedules': bool(self.UI_schedules.IsChecked),
            'copy_revisions': bool(self.UI_revisions.IsChecked),
            'copy_titleblock_params': bool(self.UI_tb_params.IsChecked)}
        self.Close()

    def UIe_cancel(self, sender, e):
        self.Close()


class DeletePreviewRow(object):
    def __init__(self, row, deleting):
        self.Sheet = u'{0} - {1}'.format(visible_text(row['number']), visible_text(row['name']))
        contents = row.get('placed_contents', [])
        unplaced, retained = [], []
        for item in contents:
            if isinstance(item, dict):
                label = u'{0}: {1}'.format(item.get('kind', 'View'), item.get('label', ''))
                target = unplaced if set(item.get('sheet_ids', [row['id']])).issubset(deleting) else retained
                target.append(label)
            else:
                unplaced.append(unicode(item))
        self.Contents = (u'Will become unplaced: ' + u'; '.join(unplaced) if unplaced
                         else u'No views or schedules become unplaced.')
        if retained:
            self.Contents += u'\nRemain placed elsewhere: ' + u'; '.join(retained)


@guard_ui_handlers
class OA_DeleteWindow(OABaseWindow):
    def __init__(self, rows, owner):
        self.result_confirmed = False
        wpf.LoadComponent(self, os.path.join(HERE, 'DeleteSheetsUI.xaml'))
        super(OA_DeleteWindow, self).__init__()
        self.Owner = owner
        self.Height = min(self.Height, max(400, owner.Height-24))
        self.UI_scope.Text = u'Delete {0} ticked sheets?'.format(len(rows))
        deleting = set(r['id'] for r in rows)
        self.UI_preview.ItemsSource = [DeletePreviewRow(r, deleting) for r in rows]

    def UIe_ok(self, sender, e):
        self.result_confirmed = True
        self.Close()

    def UIe_cancel(self, sender, e):
        self.Close()
