# -*- coding: utf-8 -*-
"""Detached Sheet Studio action dialogs. No Autodesk imports or model writes."""
import os
import copy
from pyrevit import script as _pyrevit_paths  # noqa: F401 -- before wpf, see ss_window.py
import wpf
from System.Collections.ObjectModel import ObservableCollection
from bainona.wpf import OABaseWindow
from bainona.sheet_studio_logic import (validate_sheet_edits, visible_text, counted,
                                       unplaced_delete_candidates)
from ss_window import guard_ui_handlers, content_text, initialise_dialog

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
    from bainona.name_tokens import build_token_values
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
        initialise_dialog(self, owner)
        self.UI_scope.Text = counted(len(rows), 'sheet') + u'. OK stages changes; Apply writes them later.'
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
        from bainona.name_tokens import modify_names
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
        self.UI_error.Text = (counted(bad, 'row') + (' has errors.' if bad == 1 else ' have errors.') +
                              ' Correct them before staging.' if bad else
                              counted(len(edits), 'change') + ' ready to stage.')
        self.UI_error.SetResourceReference(self.UI_error.ForegroundProperty,
                                           'BrandWarning' if bad else 'BrandSuccess' if edits else 'TextSecondary')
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
        initialise_dialog(self, owner)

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
        self.result_view_ids = []
        wpf.LoadComponent(self, os.path.join(HERE, 'DeleteSheetsUI.xaml'))
        super(OA_DeleteWindow, self).__init__()
        initialise_dialog(self, owner)
        self.UI_scope.Text = u'Delete {0}?'.format(counted(len(rows), 'ticked sheet'))
        deleting = set(r['id'] for r in rows)
        self.UI_preview.ItemsSource = [DeletePreviewRow(r, deleting) for r in rows]
        self._candidates = unplaced_delete_candidates(rows)
        self.UI_delete_views_label.Text = (
            u'Also delete the {0} that will be left unplaced and {1} not placed on any other sheet'.format(
                counted(len(self._candidates), 'view'), 'is' if len(self._candidates) == 1 else 'are'))
        self.UI_delete_views.IsEnabled = bool(self._candidates)
        self.UI_view_list.Text = u'\n'.join(u'{0}: {1} [id {2}]'.format(
            item.get('kind', 'View'), visible_text(item.get('label', '')), item['id'])
            for item in self._candidates) or 'No views are eligible for deletion.'

    def UIe_ok(self, sender, e):
        self.result_confirmed = True
        self.result_view_ids = [item['id'] for item in self._candidates] if self.UI_delete_views.IsChecked else []
        self.Close()

    def UIe_cancel(self, sender, e):
        self.Close()


@guard_ui_handlers
class OA_DiscardWindow(OABaseWindow):
    def __init__(self, count, owner):
        self.result_confirmed = False
        wpf.LoadComponent(self, os.path.join(HERE, 'DiscardEditsUI.xaml'))
        super(OA_DiscardWindow, self).__init__()
        initialise_dialog(self, owner)
        self.UI_scope.Text = u'Discard {0} and close?'.format(counted(count, 'staged edit'))

    def UIe_ok(self, sender, e):
        self.result_confirmed = True
        self.Close()

    def UIe_cancel(self, sender, e):
        self.Close()


@guard_ui_handlers
class OA_ExcelSummaryWindow(OABaseWindow):
    def __init__(self, title, summary, problems=None, file_path=None, owner=None):
        self.result_open = False
        self.file_path = file_path
        wpf.LoadComponent(self, os.path.join(HERE, 'ImportSummaryUI.xaml'))
        super(OA_ExcelSummaryWindow, self).__init__()
        if owner is not None:
            initialise_dialog(self, owner)
        self.UI_title.Text = title or 'Excel'
        self.UI_summary.Text = summary or ''
        if problems:
            from System.Windows import Visibility
            self.UI_details_label.Visibility = Visibility.Visible
            self.UI_problems.Visibility = Visibility.Visible
            self.UI_problems.Text = u'\n'.join(unicode(p) for p in problems)
            self.Height = 360
        if file_path:
            from System.Windows import Visibility
            self.UI_open_file.Visibility = Visibility.Visible

    def UIe_open_file(self, sender, e):
        self.result_open = True
        self.Close()

    def UIe_close(self, sender, e):
        self.Close()

