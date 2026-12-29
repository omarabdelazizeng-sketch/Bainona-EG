# -*- coding: utf-8 -*-
"""Detached Sheet Studio action dialogs. No Autodesk imports or model writes."""
import os
import copy
from pyrevit import script as _pyrevit_paths  # noqa: F401 -- before wpf, see ss_window.py
import wpf
from System.Collections.ObjectModel import ObservableCollection
from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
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


class RevisionCheckItem(object):
    def __init__(self, rid, seq, num, desc, cloud_count, is_selected=True):
        self.rid = rid
        self.seq = seq
        self.number = num
        self.description = desc
        self.cloud_count = cloud_count
        self.IsSelected = is_selected
        from bainona.revision_clouds_logic import make_revision_label
        base_label = make_revision_label(seq, num, desc)
        self.Label = u'{0} ({1})'.format(base_label, counted(cloud_count, 'cloud'))


class SheetCheckItem(object):
    def __init__(self, sid, number, name, is_selected=True):
        self.sid = sid
        self.number = number
        self.name = name
        self.DisplayName = u'{0} — {1}'.format(number, name) if name else unicode(number)
        self.IsSelected = is_selected


@guard_ui_handlers
class OA_RemoveCloudsWindow(OABaseWindow):
    def __init__(self, revisions, clouds, sheets, owner=None):
        self._ready = False
        self._in_confirm_state = False
        self.result_payload = None
        self._clouds = list(clouds)
        self._revisions = list(revisions)
        self._sheets = list(sheets)

        wpf.LoadComponent(self, os.path.join(HERE, 'RemoveCloudsUI.xaml'))
        super(OA_RemoveCloudsWindow, self).__init__()
        if owner is not None:
            initialise_dialog(self, owner)

        from bainona.revision_clouds_logic import count_clouds_per_revision
        cloud_counts = count_clouds_per_revision(self._clouds)

        self._rev_items = []
        for r in self._revisions:
            rid = r['id']
            cnt = cloud_counts.get(rid, 0)
            self._rev_items.append(RevisionCheckItem(
                rid=rid,
                seq=r.get('sequence'),
                num=r.get('number', ''),
                desc=r.get('description', ''),
                cloud_count=cnt,
                is_selected=True
            ))

        self._rev_collection = ObservableCollection[RevisionCheckItem]()
        for item in self._rev_items:
            self._rev_collection.Add(item)
        self.UI_revisions_list.ItemsSource = self._rev_collection

        from bainona.sheet_studio_logic import natural_sort_key
        sorted_sheets = sorted(self._sheets, key=lambda s: natural_sort_key(s.get('number', '')))
        self._sheet_items = []
        for s in sorted_sheets:
            self._sheet_items.append(SheetCheckItem(
                sid=s.get('id'),
                number=s.get('number', ''),
                name=s.get('name', ''),
                is_selected=True
            ))

        self._sheet_collection = ObservableCollection[SheetCheckItem]()
        for item in self._sheet_items:
            self._sheet_collection.Add(item)
        self.UI_sheets_list.ItemsSource = self._sheet_collection

        self._ready = True
        self._update_live_counts()

    def _get_matched_clouds(self):
        from bainona.revision_clouds_logic import filter_clouds
        selected_rev_ids = [item.rid for item in self._rev_items if item.IsSelected]

        if self.UI_where_sheets.IsChecked:
            where = 'sheets'
        elif self.UI_where_views.IsChecked:
            where = 'views'
        else:
            where = 'all'

        filter_sheets = bool(self.UI_filter_sheets_check.IsChecked)
        selected_sheets = None
        if filter_sheets:
            selected_sheets = [s.number for s in self._sheet_items if s.IsSelected]

        return filter_clouds(
            self._clouds,
            revision_ids=selected_rev_ids,
            where=where,
            sheet_numbers=selected_sheets if filter_sheets else None
        )

    def _update_live_counts(self):
        if not self._ready:
            return
        matched = self._get_matched_clouds()
        cloud_count = len(matched)
        delete_tags = bool(self.UI_delete_tags.IsChecked)
        tag_count = sum(len(c.get('tag_ids', [])) for c in matched) if delete_tags else 0

        self.UI_live_count.Text = u'{0} ({1}) will be deleted'.format(
            counted(cloud_count, 'cloud'),
            counted(tag_count, 'tag')
        )
        self._reset_confirm(cloud_count)

    def _reset_confirm(self, cloud_count):
        self._in_confirm_state = False
        if cloud_count == 0:
            self.UI_btn_delete.IsEnabled = False
            self.UI_btn_delete_label.Text = 'Delete Clouds'
            self.UI_btn_delete.SetResourceReference(self.UI_btn_delete.StyleProperty, 'BrandSecondaryButton')
        else:
            self.UI_btn_delete.IsEnabled = True
            self.UI_btn_delete_label.Text = 'Delete Clouds'
            self.UI_btn_delete.SetResourceReference(self.UI_btn_delete.StyleProperty, 'BrandSecondaryButton')

    def _refresh_rev_collection(self):
        self._rev_collection.Clear()
        for item in self._rev_items:
            self._rev_collection.Add(item)

    def _refresh_sheet_collection(self):
        query = (self.UI_sheet_search.Text or '').strip().lower()
        self._sheet_collection.Clear()
        for item in self._sheet_items:
            if not query or query in item.number.lower() or query in item.name.lower():
                self._sheet_collection.Add(item)

    def UIe_header_drag(self, sender, e):
        self.DragMove()

    def UIe_header_btn_close(self, sender, e):
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.Close()

    def UIe_revs_all(self, sender, e):
        for item in self._rev_items:
            item.IsSelected = True
        self._refresh_rev_collection()
        self._update_live_counts()

    def UIe_revs_none(self, sender, e):
        for item in self._rev_items:
            item.IsSelected = False
        self._refresh_rev_collection()
        self._update_live_counts()

    def UIe_sheets_all(self, sender, e):
        for item in self._sheet_items:
            item.IsSelected = True
        self._refresh_sheet_collection()
        self._update_live_counts()

    def UIe_sheets_none(self, sender, e):
        for item in self._sheet_items:
            item.IsSelected = False
        self._refresh_sheet_collection()
        self._update_live_counts()

    def UIe_sheet_filter_toggled(self, sender, e):
        from System.Windows import Visibility
        is_active = bool(self.UI_filter_sheets_check.IsChecked)
        vis = Visibility.Visible if is_active else Visibility.Collapsed
        self.UI_sheet_filter_panel.Visibility = vis
        self.UI_sheet_link_panel.Visibility = vis
        self._update_live_counts()

    def UIe_sheet_search_changed(self, sender, e):
        self._refresh_sheet_collection()

    def UIe_option_changed(self, sender, e):
        if self._ready:
            self._update_live_counts()

    def UIe_btn_delete(self, sender, e):
        matched = self._get_matched_clouds()
        cloud_count = len(matched)
        if cloud_count == 0:
            return

        if not self._in_confirm_state:
            self._in_confirm_state = True
            self.UI_btn_delete_label.Text = u'Delete {0}'.format(counted(cloud_count, 'cloud'))
            self.UI_btn_delete.SetResourceReference(self.UI_btn_delete.StyleProperty, 'BrandDangerButton')
            return

        selected_rev_ids = [item.rid for item in self._rev_items if item.IsSelected]
        if self.UI_where_sheets.IsChecked:
            where = 'sheets'
        elif self.UI_where_views.IsChecked:
            where = 'views'
        else:
            where = 'all'

        filter_sheets = bool(self.UI_filter_sheets_check.IsChecked)
        selected_sheets = [s.number for s in self._sheet_items if s.IsSelected] if filter_sheets else None
        delete_tags = bool(self.UI_delete_tags.IsChecked)

        self.result_payload = {
            'revision_ids': selected_rev_ids,
            'where': where,
            'sheet_numbers': selected_sheets,
            'delete_tags': delete_tags,
            'keep_on_sheets': bool(self.UI_keep_on_sheets.IsChecked),
            'cloud_ids': [c['cloud_id'] for c in matched],
            'tag_ids': [tid for c in matched for tid in c.get('tag_ids', [])] if delete_tags else [],
        }
        self.Close()


class IdsFailureItem(object):
    def __init__(self, data):
        self.data = data
        self.Specification = data.get('specification') or u''
        self.Facet = data.get('facet') or u''
        self.Expected = data.get('expected') or u''
        self.Actual = data.get('actual') or u''
        self.GlobalId = data.get('global_id') or u''
        self.StepId = data.get('step_id') or u''
        self.EntityType = data.get('entity_type') or u''
        self.ElementId = data.get('element_id')
        self.IsFound = bool(data.get('is_found', False))
        self.ElementDisplay = data.get('element_display') or (
            u"Yes (Id: {0})".format(self.ElementId) if self.IsFound else u"No (not found)"
        )
        self.IsSelected = bool(data.get('is_selected', self.IsFound))


@guard_ui_handlers
class OA_IdsFailuresWindow(OABaseWindow):
    def __init__(self, failures, owner=None):
        self._ready = False
        self.result_action = 'close'
        self.result_payload = {}
        self._all_items = [IdsFailureItem(f) for f in failures]

        wpf.LoadComponent(self, os.path.join(HERE, 'IdsFailuresUI.xaml'))
        super(OA_IdsFailuresWindow, self).__init__()
        if owner is not None:
            initialise_dialog(self, owner)

        specs = sorted(set(item.Specification for item in self._all_items if item.Specification))
        spec_choices = [u"All specifications ({0})".format(len(self._all_items))] + specs
        self.UI_spec_filter.ItemsSource = spec_choices
        self.UI_spec_filter.SelectedIndex = 0

        self._collection = ObservableCollection[IdsFailureItem]()
        self.UI_failures_grid.ItemsSource = self._collection
        enable_range_tick(self.UI_failures_grid, lambda row: row.IsSelected,
                          self._set_failure_ticks, can_tick=lambda row: row.IsFound, tick_column=0)

        self._refresh_grid()
        self._ready = True
        self._update_counts()

    def _get_active_spec(self):
        idx = self.UI_spec_filter.SelectedIndex
        if idx <= 0:
            return None
        return self.UI_spec_filter.SelectedItem

    def _refresh_grid(self):
        active_spec = self._get_active_spec()
        self._collection.Clear()
        for item in self._all_items:
            if active_spec is None or item.Specification == active_spec:
                self._collection.Add(item)

    def _update_counts(self):
        found_total = sum(1 for it in self._all_items if it.IsFound)
        not_found_total = len(self._all_items) - found_total
        selected_found = sum(1 for it in self._all_items if it.IsSelected and it.IsFound)

        self.UI_summary_text.Text = u"{0} failure{1} ({2} found in Revit, {3} not found)".format(
            len(self._all_items), '' if len(self._all_items) == 1 else 's',
            found_total, not_found_total
        )
        self.UI_selection_count.Text = u"{0} element{1} selected".format(
            selected_found, '' if selected_found == 1 else 's'
        )

        self.UI_btn_select.IsEnabled = (selected_found > 0)
        self.UI_btn_isolate.IsEnabled = (selected_found > 0)

    def UIe_spec_filter_changed(self, sender, e):
        if self._ready:
            self._refresh_grid()
            self._update_counts()

    def UIe_select_all(self, sender, e):
        active_spec = self._get_active_spec()
        self._set_failure_ticks([item for item in self._all_items
                                 if active_spec is None or item.Specification == active_spec], True)

    def UIe_select_none(self, sender, e):
        active_spec = self._get_active_spec()
        self._set_failure_ticks([item for item in self._all_items
                                 if active_spec is None or item.Specification == active_spec], False)

    def _set_failure_ticks(self, items, value):
        for row in items:
            if row.IsFound:
                row.IsSelected = value
        self.UI_failures_grid.Items.Refresh()
        self._update_counts()

    def UIe_row_tick(self, sender, e):
        if hasattr(sender, 'DataContext') and hasattr(sender, 'IsChecked'):
            sender.DataContext.IsSelected = bool(sender.IsChecked)
        self._update_counts()

    def UIe_header_drag(self, sender, e):
        from System.Windows.Input import MouseButtonState
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()

    def UIe_header_btn_close(self, sender, e):
        self.result_action = 'close'
        self.result_payload = {}
        self.Close()

    def UIe_btn_close(self, sender, e):
        self.result_action = 'close'
        self.result_payload = {}
        self.Close()

    def UIe_btn_select(self, sender, e):
        selected_eids = [it.ElementId for it in self._all_items if it.IsSelected and it.IsFound and it.ElementId is not None]
        if not selected_eids:
            return
        not_found = [{'global_id': it.GlobalId, 'entity_type': it.EntityType} for it in self._all_items if not it.IsFound]
        self.result_action = 'ids_select'
        self.result_payload = {
            'element_ids': selected_eids,
            'not_found': not_found,
        }
        self.Close()

    def UIe_btn_isolate(self, sender, e):
        selected_eids = [it.ElementId for it in self._all_items if it.IsSelected and it.IsFound and it.ElementId is not None]
        if not selected_eids:
            return
        not_found = [{'global_id': it.GlobalId, 'entity_type': it.EntityType} for it in self._all_items if not it.IsFound]
        self.result_action = 'ids_isolate'
        self.result_payload = {
            'element_ids': selected_eids,
            'not_found': not_found,
        }
        self.Close()



