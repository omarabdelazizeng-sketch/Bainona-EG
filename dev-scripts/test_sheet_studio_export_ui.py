#!/usr/bin/env python3
"""ExportMixin behavior with detached rows and tiny controls; no Revit or CLR."""
import ast
import copy
import json
import os
import re
import sys
import tempfile
import time
import unittest
from unittest import mock
from types import ModuleType
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona.export_queue import (build_export_rows, select_export_sources, group_pdf_rows, queue_to_jobs,
                                  reconcile_file_selection, export_scope, DEFAULT_TEMPLATE, VIEW_TEMPLATE,
                                  group_schedules_rows, is_format_supported)
from bainona.export_profiles import (default_profile, profile_caption, list_profiles, OFFICE_DEFAULT,
                                    profile_is_dirty, normalize_profile, DEFAULT_FOLDER_BY_FORMAT)
from bainona.issue_register import issue_folder_name, pending_state
from bainona.folder_tree import FolderTreeProfile, get_folders_to_create, creation_paths
from bainona.name_tokens import TOKEN_PATTERN, build_token_values
from bainona.sheet_studio_logic import natural_sort_key, search_matches, filter_matches, counted, range_ticks

SOURCE = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel', 'col1.stack',
                      'Sheet Studio.pushbutton', 'ss_export.py')


class Collection(list):
    @classmethod
    def __class_getitem__(cls, item):
        return cls

    def Add(self, value):
        self.append(value)

    def Clear(self):
        self.clear()

    @property
    def Count(self):
        return len(self)


class Animation:
    def __init__(self, *args):
        self.args = args


class Dispatcher:
    def __init__(self):
        self.queued = []

    def BeginInvoke(self, callback, priority):
        self.queued.append(callback)


class Items(list):
    """grid.Items: the visible, sorted and filtered view; counts Refresh()."""
    refreshes = 0

    def Refresh(self):
        self.refreshes += 1


class Grid:
    def __init__(self):
        self.ItemsSource = []
        self.Items = Items()
        self.commits = []
        self.commit_result = True

    def CommitEdit(self, *args):
        self.commits.append(args)
        return self.commit_result


class ImmediateTimer(object):
    """Stands in for WPF DispatcherTimer: Start() fires Tick at once."""

    def __init__(self):
        self.Interval = None
        self._handlers = []
        self.Tick = self

    def __iadd__(self, handler):
        self._handlers.append(handler)
        return self

    def Start(self):
        for handler in list(self._handlers):
            handler(self, None)

    def Stop(self):
        pass


with open(SOURCE, encoding='utf-8') as stream:
    parsed = ast.parse(stream.read(), SOURCE)
classes = ast.Module(body=[node for node in parsed.body if isinstance(node, ast.ClassDef)], type_ignores=[])
namespace = {'copy': copy, 'json': json, 'os': os, 're': re, 'time': time, 'unicode': str,
             'Action': lambda callback: callback, 'Object': object,
             'ObservableCollection': Collection, 'Visibility': NS(Visible='Visible', Collapsed='Collapsed'),
             'DispatcherPriority': NS(Background='Background'),
             'DoubleAnimation': Animation, 'TimeSpan': NS(FromMilliseconds=lambda value: value),
             'DataGridEditAction': NS(Commit='Commit', Cancel='Cancel'),
             'DataGridEditingUnit': NS(Cell='Cell', Row='Row'),
             'Keyboard': NS(Modifiers=0), 'ModifierKeys': NS(Shift=4), 'range_ticks': range_ticks,
             'build_export_rows': build_export_rows, 'select_export_sources': select_export_sources,
             'group_pdf_rows': group_pdf_rows, 'queue_to_jobs': queue_to_jobs,
             'reconcile_file_selection': reconcile_file_selection, 'export_scope': export_scope,
             'DEFAULT_TEMPLATE': DEFAULT_TEMPLATE, 'VIEW_TEMPLATE': VIEW_TEMPLATE, 'ComboBox': Grid,
             'search_matches': search_matches, 'filter_matches': filter_matches,
             'natural_sort_key': natural_sort_key, 'set_last_profile': lambda name: None,
             'counted': counted, 'DispatcherTimer': ImmediateTimer, 'NAMING_VERSION': 3,
             'FolderTreeProfile': FolderTreeProfile, 'get_folders_to_create': get_folders_to_create,
             'creation_paths': creation_paths, 'profile_caption': profile_caption,
             'list_profiles': lambda: [OFFICE_DEFAULT], 'OFFICE_DEFAULT': OFFICE_DEFAULT,
             'TOKEN_PATTERN': TOKEN_PATTERN, 'build_token_values': build_token_values,
             'profile_is_dirty': profile_is_dirty,
             'group_schedules_rows': group_schedules_rows, 'is_format_supported': is_format_supported,
              'DEFAULT_FOLDER_BY_FORMAT': DEFAULT_FOLDER_BY_FORMAT,
              'issue_folder_name': issue_folder_name, 'pending_state': pending_state,
              'ALL_FORMATS': ('pdf', 'dwg', 'dgn', 'dwf', 'image', 'nwc', 'ifc', 'schedules'),
              'TextBlock': NS}
exec(compile(classes, SOURCE, 'exec'), namespace)
ExportMixin, ExportRow = namespace['ExportMixin'], namespace['ExportRow']


def sheet(sid, number, name, revision='C01'):
    return {'id': sid, 'unique_id': 'uid-' + str(sid), 'number': number, 'name': name,
            'current_revision': revision, 'revision_date': '2026-11-16', 'params': {},
            'title_block': 'A1', 'size': 'A1', 'orientation': 'Landscape'}


class Harness(ExportMixin):
    def __init__(self, root):
        self._ready = True
        self._export_rebuilding = False
        self._export_editing = False
        self._export_committing = False
        self._export_setting = default_profile()
        self.settings = default_profile()
        self.settings.update({'root': root, 'formats': ['pdf', 'dwg']})
        self._export_profile_name = 'Office default'
        self._export_saved_profile = default_profile()
        self._export_source_kind = 'sheets'
        self._export_previous_rows = {}
        self._export_file_selection = False
        self._export_file_ticks = {}
        self._export_view_filters = {'sets': [], 'view_type': [], 'placement': []}
        self._export_view_search = ''
        self._name_templates = dict(self.settings['name_templates'])
        self._snapshot = {'sets': {'Tender': [2]}, 'project_number': '2401', 'project_name': 'Project'}
        self._specs = []
        self._by_key = {}
        self._filters = {'sets': [], 'group': [], 'revision': [], 'title_block': [], 'checks': []}
        self._group_key = 'title_block'
        self._export_overrides, self._export_results = {}, {}
        self._export_unchecked, self._view_ticks, self._ticked_ids = set(), set(), set()
        self._export_last_tick, self._export_view_last_tick = None, None
        self._export_rows, self._export_views = [], []
        self._collections = {'UI_sheets_grid': []}
        self._visible = []
        self._sheets = []
        self.session_state = {}
        self._edits = {}
        self.dispatched = []
        self.UI_source_views = NS(IsChecked=False)
        self.UI_export_view_choices = NS(Children=[])
        self.UI_export_view_picker = NS(Visibility='Collapsed')
        self.UI_source_views_label = NS(Text='Views (load)')
        self.UI_name_template = NS(Text=DEFAULT_TEMPLATE)
        self.UI_export_sidebar_search = NS(Text='')
        self.UI_export_group_by = NS(ItemsSource=[], SelectedIndex=0)
        self.UI_group_by = NS(SelectedIndex=0)
        self._group_options = [('title_block', 'Title Block')]
        for name in ('UI_export_sheet_filters', 'UI_export_view_placement', 'UI_export_search_hint',
                     'UI_export_filters_active', 'UI_export_filters_active_text', 'UI_export_filter_count'):
            setattr(self, name, NS(Text='', Visibility='Collapsed'))
        self.UI_tabs = NS(SelectedIndex=3)
        self.UI_output_folder = NS(Text=root)
        self.UI_sheets_search = NS(Text='')
        self.UI_export_scope, self.UI_name_preview = NS(Text=''), NS(Text='')
        self.UI_export_search, self.UI_export_show = NS(Text=''), NS(SelectedIndex=0)
        self.UI_export_grid = Grid()
        self.UI_export_profile = NS(Items=Collection(), SelectedItem=None)
        self.UI_profile_save = NS(IsEnabled=False)
        self.UI_profile_delete = NS(IsEnabled=False)
        self.UI_export_empty = NS(Visibility='Collapsed')
        self.UI_export_footer = NS(Text='')
        self.UI_export_button = NS(IsEnabled=True, ToolTip='')
        self.UI_export_button_label = NS(Text='')
        self.animations = []
        self.UI_export_pending = NS(Visibility='Collapsed', OpacityProperty='Opacity',
                                    BeginAnimation=lambda *args: self.animations.append(args))
        self.Dispatcher = Dispatcher()

    def _get_export_settings(self):
        return copy.deepcopy(self.settings)

    def _build_filters(self):
        self.built_sheet_filters = copy.deepcopy(self._filters)

    def _build_export_view_filters(self):
        self.built_view_filters = copy.deepcopy(self._export_view_filters)

    def _render_token_chips(self):
        self.settings['name_template'] = self.UI_name_template.Text

    def _capture_export_state(self):
        self.captured = True

    def _commit_active(self):
        return True

    def _dispatch(self, action, payload):
        self.dispatched.append((action, payload))

    def _find_editor(self, editor):
        return editor

    def set_sheets(self, *rows):
        wrapped = [NS(Id=row['id'], data=copy.deepcopy(row)) for row in rows]
        self._collections['UI_sheets_grid'] = wrapped
        self._visible = wrapped
        self._sheets = wrapped


class ExportUiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ui = Harness(self.temp.name)
        self.ui.set_sheets(sheet(1, 'A-101', 'مخطط الأول'), sheet(2, 'A-102', 'Second floor'))

    def test_hidden_ticks_do_not_replace_visible_source_fallback(self):
        self.ui._ticked_ids = {99}
        self.ui._rebuild_export()
        self.assertEqual([row['id'] for row in self.ui._export_sources], [1, 2])
        self.assertEqual(len(self.ui._export_rows), 4)
        self.assertIn('2 visible (filtered) sheets', self.ui.UI_export_scope.Text)

    def test_ticks_in_current_filter_win_and_order_stays_visible_order(self):
        self.ui._ticked_ids = {2, 99}
        self.ui._rebuild_export()
        self.assertEqual([row['id'] for row in self.ui._export_sources], [2])
        self.assertEqual([row.Format for row in self.ui._export_rows], ['PDF', 'DWG'])
        self.assertIn('1 ticked sheet', self.ui.UI_export_scope.Text)

    def test_group_override_reaches_grouped_pdf_and_keeps_member_order(self):
        self.ui.settings['formats'] = ['pdf']
        self.ui.settings['pdf_options'].update({'mode': 'grouped', 'group_parameter': 'current_revision'})
        self.ui._export_overrides['group:C01|pdf'] = 'حزمة التصدير'
        self.ui._rebuild_export()
        self.assertEqual(len(self.ui._export_rows), 1)
        row = self.ui._export_rows[0]
        self.assertEqual(row.FileName, 'حزمة التصدير.pdf')
        self.assertEqual(row.data['member_ids'], [1, 2])

    def test_combining_views_keeps_only_chosen_sources(self):
        self.ui.UI_source_views.IsChecked = True
        self.ui.settings['formats'] = ['pdf']
        self.ui._export_views = [dict(sheet(i, '', 'Plan ' + str(i)), sheet_ids=[], view_type='FloorPlan') for i in range(1, 4)]
        self.ui._rebuild_export()
        self.ui.UIe_export_tick(NS(DataContext=self.ui._export_rows[0], IsChecked=True), None)
        self.ui.settings['pdf_options']['mode'] = 'combined'
        self.ui._rebuild_export()
        self.assertEqual(len(self.ui._export_rows), 1)
        self.assertTrue(self.ui._export_rows[0].IsSelected)
        self.assertEqual(self.ui._export_rows[0].data['member_ids'], [1])

    def test_manifest_results_restore_failure_reason_and_dwg_companions(self):
        self.ui._rebuild_export()
        pdf, dwg = self.ui._export_rows[:2]
        self.ui._export_results[pdf.Key] = {'state': 'failed', 'reason': 'File in use',
                                            'full_path': pdf.data['full_path']}
        self.ui._export_results[dwg.Key] = {'state': 'exported', 'reason': '', 'companion_count': 7,
                                            'xref_count': 2, 'other_companion_count': 5,
                                            'full_path': dwg.data['full_path']}
        self.ui._rebuild_export()
        pdf, dwg = self.ui._export_rows[:2]
        self.assertEqual(pdf.Status, 'Failed')
        self.assertIn('File in use', pdf.Problem)
        self.assertEqual((dwg.Status, dwg.Companions), ('Exported', '+2 xrefs, +5 files'))

    def test_suffix_export_result_keeps_actual_filename_until_explicit_repeat(self):
        self.ui.settings['formats'] = ['pdf']
        self.ui.settings['existing_policy'] = 'suffix'
        self.ui._ticked_ids = {1}
        self.ui._rebuild_export()
        row = self.ui._export_rows[0]
        actual_path, actual_name = row.data['full_path'], row.FileName
        os.makedirs(os.path.dirname(actual_path), exist_ok=True)
        with open(actual_path, 'wb') as stream:
            stream.write(b'finished')
        self.ui._export_results[row.Key] = {'state': 'exported', 'reason': '',
                                            'full_path': actual_path,
                                            'preview_signature': row.data['preview_signature']}
        self.ui._rebuild_export()
        row = self.ui._export_rows[0]
        self.assertEqual(row.Status, 'Exported')
        self.assertEqual(row.FileName, actual_name)
        self.assertTrue(row.data['filename'].endswith(' (2).pdf'))
        self.ui.UIe_export(None, None)
        job = self.ui.dispatched[0][1]['jobs'][0]
        self.assertTrue(job['primary_stem'].endswith(' (2)'))
        self.assertTrue(job['preview_signature'])

    def test_name_clashes_disable_export_and_explain_footer(self):
        self.ui.settings['formats'] = ['pdf']
        self.ui.settings['name_template'] = 'Same filename'
        self.ui._rebuild_export()
        self.assertFalse(self.ui.UI_export_button.IsEnabled)
        self.assertIn('Resolve duplicate names', self.ui.UI_export_footer.Text)
        self.ui.UIe_export(None, None)
        self.assertEqual(self.ui.dispatched, [])

    def test_views_accept_direct_set_membership_without_a_placed_sheet(self):
        self.ui.UI_source_views.IsChecked = True
        self.ui._export_view_filters['sets'] = ['Tender']
        self.ui._export_views = [dict(sheet(11, '', 'Standalone view'), sheet_ids=[], sets=['Tender'])]
        visible = self.ui._export_visible_sources()
        self.assertEqual([row['id'] for row in visible], [11])

    def test_views_ignore_sheet_filters_and_use_own_search_type_and_placement(self):
        self.ui.UI_source_views.IsChecked = True
        self.ui._filters['revision'] = ['C01']
        self.ui.UI_sheets_search.Text = 'Unrelated sheet search'
        self.ui._export_view_search = 'Plan'
        self.ui._export_view_filters['view_type'] = ['FloorPlan']
        self.ui._export_view_filters['placement'] = ['Not placed']
        self.ui._visible = [NS(Id=1)]
        self.ui._export_views = [dict(sheet(11, '', 'Plan A'), sheet_ids=[], sets=[], view_type='FloorPlan'),
                                 dict(sheet(12, '', 'Plan B'), sheet_ids=[2], sets=[], view_type='FloorPlan'),
                                 dict(sheet(13, '', 'Section'), sheet_ids=[1], sets=[])]
        self.assertEqual([row['id'] for row in self.ui._export_visible_sources()], [11])

    def test_second_format_inherits_two_chosen_sources_out_of_six(self):
        self.ui.set_sheets(*(sheet(i, 'A-' + str(i), 'Sheet ' + str(i)) for i in range(1, 7)))
        self.ui.settings['formats'] = ['pdf']
        self.ui._rebuild_export()
        self.ui.UIe_export_select(NS(Tag='none'), None)
        for row in self.ui._export_rows[:2]:
            self.ui.UIe_export_tick(NS(DataContext=row, IsChecked=True), None)
        self.ui.settings['formats'] = ['pdf', 'dwg']
        self.ui._rebuild_export()
        self.assertEqual(sum(row.IsSelected for row in self.ui._export_rows), 4)
        self.assertEqual([r.data['source_id'] for r in self.ui._export_rows if r.Format == 'DWG' and r.IsSelected], [1, 2])
        self.assertEqual(self.ui.UI_export_scope.Text, '4 files from 2 ticked sheets')
        self.assertTrue(self.ui.UI_export_footer.Text.startswith('4 files ready'))
        self.ui.UIe_export(None, None)
        self.assertEqual(len(self.ui.dispatched[0][1]['jobs']), 4)

    def test_views_start_unticked_and_one_file_tick_enables_only_one_file(self):
        self.ui.UI_source_views.IsChecked = True
        self.ui._export_views = [dict(sheet(i, '', 'View ' + str(i)), sheet_ids=[], view_type='FloorPlan') for i in range(112)]
        self.ui._rebuild_export()
        self.assertEqual(len(self.ui._export_rows), 224)
        self.assertFalse(any(r.IsSelected for r in self.ui._export_rows))
        self.assertFalse(self.ui.UI_export_button.IsEnabled)
        self.assertEqual(self.ui.UI_export_scope.Text, 'Tick views to export')
        self.assertEqual(self.ui.UI_export_filter_count.Text, '112 of 112 views')
        self.ui.UIe_export_tick(NS(DataContext=self.ui._export_rows[0], IsChecked=True), None)
        self.assertEqual(self.ui.UI_export_scope.Text, '1 file from 1 ticked view')
        self.assertTrue(self.ui.UI_export_button.IsEnabled)
        self.ui.UIe_export(None, None)
        self.assertEqual(len(self.ui.dispatched[0][1]['jobs']), 1)

    def test_reopened_views_keep_a_single_format_tick(self):
        self.ui.UI_source_views.IsChecked = True
        self.ui._export_views = [dict(sheet(11, '', 'Plan'), sheet_ids=[], view_type='FloorPlan')]
        self.ui._rebuild_export()
        self.ui.UIe_export_tick(NS(DataContext=self.ui._export_rows[0], IsChecked=True), None)
        ExportMixin._capture_export_state(self.ui)
        state = self.ui.session_state['export']
        self.ui._export_previous_rows = {}
        self.ui._export_file_ticks = state['file_ticks']
        self.ui._view_ticks = set(state['view_ticks'])
        self.ui._rebuild_export()
        self.assertEqual([r.IsSelected for r in self.ui._export_rows], [True, False])

    def test_hidden_file_ticks_do_not_select_new_visible_sources(self):
        self.ui.settings['formats'] = ['pdf']
        self.ui._rebuild_export()
        self.ui.UIe_export_select(NS(Tag='none'), None)
        self.ui.UIe_export_tick(NS(DataContext=self.ui._export_rows[0], IsChecked=True), None)
        self.ui.set_sheets(sheet(3, 'A-103', 'Third floor'))
        self.ui._rebuild_export()
        self.assertTrue(self.ui._export_rows[0].IsSelected)

    def test_source_switch_restores_templates_and_sheet_filter_state(self):
        self.ui.UI_name_template.Text = '{Sheet Number}_Issue'
        self.ui._filters['revision'] = ['C01']
        original = copy.deepcopy(self.ui._filters)
        self.ui.UI_source_views.IsChecked = True
        self.ui.UIe_export_source(None, None)
        self.assertEqual(self.ui.UI_name_template.Text, VIEW_TEMPLATE)
        self.assertEqual(self.ui.UI_export_sheet_filters.Visibility, 'Collapsed')
        self.assertEqual(self.ui.UI_export_view_placement.Visibility, 'Visible')
        self.ui.UI_name_template.Text = '{View Type}_{View Name}'
        self.ui.UI_source_views.IsChecked = False
        self.ui.UIe_export_source(None, None)
        self.assertEqual(self.ui.UI_name_template.Text, '{Sheet Number}_Issue')
        self.assertEqual(self.ui._name_templates['views'], '{View Type}_{View Name}')
        self.assertEqual(self.ui._filters, original)
        self.assertEqual(self.ui.UI_export_sheet_filters.Visibility, 'Visible')

    def test_settings_wheel_moves_48_pixels_and_leaves_open_combo_alone(self):
        offsets = []
        scroll = NS(VerticalOffset=200, ScrollToVerticalOffset=offsets.append)
        combo = Grid()
        combo.IsDropDownOpen = False
        self.ui._ancestors = lambda source: [source]
        event = NS(OriginalSource=combo, Delta=120, Handled=False)
        self.ui.UIe_export_settings_wheel(scroll, event)
        self.assertEqual(offsets, [152])
        self.assertTrue(event.Handled)
        combo.IsDropDownOpen = True
        event.Handled = False
        self.ui.UIe_export_settings_wheel(scroll, event)
        self.assertEqual(offsets, [152])
        self.assertFalse(event.Handled)

    def test_pending_sheet_edits_flash_bar_and_prevent_dispatch(self):
        self.ui._edits = {(1, 'name'): 'Staged'}
        self.ui.UIe_export(None, None)
        self.assertEqual(self.ui.dispatched, [])
        self.assertEqual(self.ui.UI_export_pending.Visibility, 'Visible')
        self.assertEqual(len(self.ui.animations), 1)
        self.assertTrue(all(call[-1] is True for call in self.ui.UI_export_grid.commits))

    def test_export_does_not_dispatch_when_grid_commit_is_rejected(self):
        self.ui.UI_export_grid.commit_result = False
        self.ui.UIe_export(None, None)
        self.assertEqual(self.ui.dispatched, [])

    def test_rename_commits_override_and_cancels_do_not_change_it(self):
        self.ui._rebuild_export()
        row = self.ui._export_rows[0]
        self.ui._export_results[row.Key] = {'state': 'exported'}
        event = NS(EditAction='Commit', EditingElement=NS(Text='  اسم جديد.PDF  '), Row=NS(Item=row))
        self.ui.UIe_export_edit_ending(None, event)
        self.assertEqual(self.ui._export_overrides[row.Key], 'اسم جديد')
        self.assertNotIn(row.Key, self.ui._export_results)
        self.assertFalse(self.ui._export_editing)
        queued = len(self.ui.Dispatcher.queued)
        event.EditAction, event.EditingElement.Text = 'Cancel', 'Rejected'
        self.ui.UIe_export_edit_ending(None, event)
        self.assertEqual(self.ui._export_overrides[row.Key], 'اسم جديد')
        self.assertEqual(len(self.ui.Dispatcher.queued), queued)

    def test_schedules_placed_on_ticked_sheets_become_one_workbook_row(self):
        a = sheet(1, 'A-110', 'Ground')
        a['placed_contents'] = [{'id': 501, 'label': 'ROOM SCHEDULE-01', 'kind': 'Schedule'},
                                {'id': 601, 'label': 'Plan', 'kind': 'View'}]
        b = sheet(2, 'A-111', 'First')
        b['placed_contents'] = [{'id': 502, 'label': 'ROOM SCHEDULE-02', 'kind': 'Schedule'}]
        self.ui.set_sheets(a, b)
        self.ui._ticked_ids = {1, 2}
        self.ui.settings['pdf_options'].update({'mode': 'grouped', 'group_parameter': 'current_revision'})
        # Live order: other formats were already planned (and ticked) before
        # Schedules -> Excel was ticked.
        self.ui.settings['formats'] = ['dgn']
        self.ui._rebuild_export()
        self.ui.settings['formats'] = ['dgn', 'schedules']
        self.ui._rebuild_export()
        formats = [row.data['format'] for row in self.ui._export_rows]
        self.assertEqual(formats.count('schedules'), 1, formats)
        sched = [row for row in self.ui._export_rows if row.data['format'] == 'schedules'][0]
        self.assertEqual(sorted(sched.data['member_ids']), [501, 502])
        self.assertTrue(sched.IsSelected)
        # Nothing ticked = every visible sheet exports, and so do its schedules.
        self.ui._ticked_ids = set()
        self.ui.settings['formats'] = ['schedules']
        self.ui._rebuild_export()
        rows = [row for row in self.ui._export_rows if row.data['format'] == 'schedules']
        self.assertEqual(len(rows), 1)
        self.assertEqual(sorted(rows[0].data['member_ids']), [501, 502])
        self.assertEqual(rows[0].Paper, '')
        # The issue register lists the sheets that host the exported schedules.
        self.ui.UIe_export(None, None)
        payload = self.ui.dispatched[-1][1]
        self.assertEqual(sorted(m['sheet_id'] for m in payload['members']), [1, 2])

    def test_export_dispatches_detached_jobs_after_explicit_grid_commit(self):
        self.ui._rebuild_export()
        self.ui.UIe_export(None, None)
        self.assertEqual(len(self.ui.dispatched), 1)
        action, payload = self.ui.dispatched[0]
        self.assertEqual(action, 'export')
        self.assertEqual(len(payload['jobs']), 4)
        self.assertEqual(payload['root'], self.temp.name)
        self.assertTrue(self.ui.UI_export_grid.commits)
        self.assertTrue(all(call[-1] is True for call in self.ui.UI_export_grid.commits))

    def test_profile_caption_and_builtin_buttons_follow_dirty_settings(self):
        self.ui._refresh_profile_names()
        self.assertEqual(self.ui.UI_export_profile.SelectedItem.Text, 'Office default *')
        self.assertFalse(self.ui.UI_profile_save.IsEnabled)
        self.assertFalse(self.ui.UI_profile_delete.IsEnabled)
        self.ui.settings = default_profile()
        self.ui._refresh_profile_names()
        self.assertEqual(self.ui.UI_export_profile.SelectedItem.Text, 'Office default')

    def test_profile_switch_cancel_discard_save_and_cancelled_save(self):
        for choice, save_ok, expected in ((None, False, 'Office default'),
                                           ('save', False, 'Office default'),
                                           ('save', True, 'Tender'),
                                           ('discard', False, 'Tender')):
            ui = Harness(self.temp.name)
            ui.set_sheets(sheet(1, 'A-101', 'Plan'))
            target = default_profile()
            target['root'] = self.temp.name
            target['folder_tree']['format_defaults']['pdf'] = 'Tender/PDF'
            dialogs = ModuleType('ss_folders')
            dialogs.confirm = lambda *a, **k: choice
            saves = []
            ui._save_export_profile = lambda: saves.append(True) or save_ok
            def apply(settings):
                ui.settings = copy.deepcopy(settings)
                ui._export_setting = copy.deepcopy(settings)
                ui.UI_name_template.Text = settings['name_templates']['sheets']
            ui._set_export_settings = apply
            ui.UI_export_message = NS(Text='')
            with mock.patch.dict(sys.modules, {'ss_folders': dialogs}), mock.patch.dict(namespace, {
                    'load_profile': lambda name: (copy.deepcopy(target), '')}):
                ui.UIe_export_profile(NS(SelectedItem=NS(Tag='Tender')), None)
            self.assertEqual(ui._export_profile_name, expected, (choice, save_ok))
            self.assertEqual(bool(saves), choice == 'save')
            if expected == 'Tender':
                self.assertEqual(ui.settings, target)
                self.assertEqual(ui._export_saved_profile, target)
                self.assertEqual(ui._export_rows[0].Folder, 'Tender/PDF')

    def test_profile_controls_round_trip_all_settings_including_both_name_patterns(self):
        settings = default_profile()
        settings.update({'formats': ['pdf', 'dwg'], 'root': self.temp.name, 'separator': '_',
                         'subfolder_per_format': False, 'existing_policy': 'skip',
                         'report_csv': False, 'open_folder': True})
        settings['name_templates'] = {'sheets': '{Sheet Number}_Sheet', 'views': '{View Name}_View'}
        settings['pdf_options'].update({'mode': 'grouped', 'group_parameter': 'guid:missing',
                                        'color_depth': 'Grayscale', 'processing': 'Raster',
                                        'raster_quality': 'Low',
                                        'hide_crop_boundaries': False, 'hide_scope_boxes': False,
                                        'hide_reference_plane': False, 'hide_unreferenced_view_tags': False})
        settings['dwg_options'] = {'dwg_setup_name': 'Office setup', 'export_xrefs': False,
                                   'clean_viewport_frames': True, 'clean_outside_titleblock': True}
        settings['folder_tree']['source_overrides']['uid-1|pdf'] = 'Custom'
        names = ['UI_format_pdf', 'UI_format_dwg', 'UI_pdf_per_sheet', 'UI_pdf_combined', 'UI_pdf_grouped',
                 'UI_dwg_xrefs', 'UI_dwg_clean_viewport_frames', 'UI_dwg_clean_outside_titleblock',
                 'UI_subfolder', 'UI_report_csv', 'UI_open_folder', 'UI_output_folder',
                 'UI_hide_crop_boundaries', 'UI_hide_scope_boxes', 'UI_hide_reference_plane',
                 'UI_hide_unreferenced_view_tags', 'UI_pdf_group', 'UI_pdf_colour', 'UI_pdf_processing', 'UI_pdf_quality',
                 'UI_dwg_setup', 'UI_name_separator', 'UI_existing_policy',
                 'UI_format_dgn', 'UI_format_dwf', 'UI_format_image', 'UI_format_nwc',
                 'UI_format_ifc', 'UI_format_schedules', 'UI_dgn_setup', 'UI_dgn_xrefs',
                 'UI_dwf_quality', 'UI_image_format', 'UI_image_resolution', 'UI_nwc_links',
                 'UI_nwc_coordinates', 'UI_ifc_version', 'UI_ifc_base_quantities',
                 'UI_export_placed_schedules', 'UI_issue_record', 'UI_issue_purpose',
                 'UI_issue_issued_to', 'UI_issue_folder_preview', 'UI_issue_pending_box']
        for name in names:
            setattr(self.ui, name, NS())
        self.ui._autocad_installations = [{'version': '2027', 'path': r'C:\AutoCAD\accoreconsole.exe', 'product': 'AutoCAD 2027'}]
        ExportMixin._set_export_settings(self.ui, settings)
        # WPF supplies this SelectedIndex -> SelectedItem behaviour automatically.
        for name in names:
            control = getattr(self.ui, name)
            if hasattr(control, 'ItemsSource') and hasattr(control, 'SelectedIndex'):
                control.SelectedItem = control.ItemsSource[control.SelectedIndex]
        actual = ExportMixin._get_export_settings(self.ui)
        self.assertEqual(normalize_profile(actual)[0], normalize_profile(settings)[0])

    def test_autocad_absent_greys_checkboxes_with_reason(self):
        names = ['UI_format_pdf', 'UI_format_dwg', 'UI_pdf_per_sheet', 'UI_pdf_combined', 'UI_pdf_grouped',
                 'UI_dwg_xrefs', 'UI_dwg_clean_viewport_frames', 'UI_dwg_clean_outside_titleblock',
                 'UI_subfolder', 'UI_report_csv', 'UI_open_folder', 'UI_output_folder',
                 'UI_hide_crop_boundaries', 'UI_hide_scope_boxes', 'UI_hide_reference_plane',
                 'UI_hide_unreferenced_view_tags', 'UI_pdf_group', 'UI_pdf_colour', 'UI_pdf_processing', 'UI_pdf_quality',
                 'UI_dwg_setup', 'UI_name_separator', 'UI_existing_policy',
                 'UI_format_dgn', 'UI_format_dwf', 'UI_format_image', 'UI_format_nwc',
                 'UI_format_ifc', 'UI_format_schedules', 'UI_dgn_setup', 'UI_dgn_xrefs',
                 'UI_dwf_quality', 'UI_image_format', 'UI_image_resolution', 'UI_nwc_links',
                 'UI_nwc_coordinates', 'UI_ifc_version', 'UI_ifc_base_quantities',
                 'UI_export_placed_schedules', 'UI_issue_record', 'UI_issue_purpose',
                 'UI_issue_issued_to', 'UI_issue_folder_preview', 'UI_issue_pending_box']
        for name in names:
            setattr(self.ui, name, NS())
        self.ui._snapshot = {'dwg_setups': ['<Revit default>']}
        self.ui._autocad_installations = []
        settings = default_profile()
        settings['dwg_options']['clean_viewport_frames'] = True
        ExportMixin._set_export_settings(self.ui, settings)
        self.assertFalse(self.ui.UI_dwg_clean_viewport_frames.IsEnabled)
        self.assertFalse(self.ui.UI_dwg_clean_viewport_frames.IsChecked)
        self.assertIn('accoreconsole.exe', self.ui.UI_dwg_clean_viewport_frames.ToolTip)
        self.assertFalse(self.ui.UI_dwg_clean_outside_titleblock.IsEnabled)
        self.assertFalse(self.ui.UI_dwg_clean_outside_titleblock.IsChecked)


class ShiftRangeTickTests(unittest.TestCase):
    SHIFT = 4

    def setUp(self):
        self.addCleanup(setattr, namespace['Keyboard'], 'Modifiers', 0)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ui = Harness(self.temp.name)
        self.ui._update_export_footer = lambda root=None: None
        self.rows = []
        for i in range(6):
            data = {'key': 'k{0}'.format(i), 'format': 'pdf', 'stem': 's{0}'.format(i),
                    'status': 'ready', 'row_keys': []}
            if i == 2:
                data.update(format='schedules', row_keys=['a|schedules', 'b|schedules'])
            if i == 3:
                data['unsuitable'] = True
            self.rows.append(ExportRow(data, selected=False))
        self.ui._export_rows = list(self.rows)
        # Sorted + filtered view: k1 and k5 hidden, order differs from rows.
        self.view([4, 3, 0, 2])

    def view(self, order):
        self.ui.UI_export_grid.Items[:] = [self.rows[i] for i in order]

    def click(self, index, checked=True, shift=False):
        namespace['Keyboard'].Modifiers = self.SHIFT if shift else 0
        self.ui.UIe_export_tick(NS(DataContext=self.rows[index], IsChecked=checked), None)

    def ticked(self):
        return sorted(row.Key for row in self.rows if row.IsSelected)

    def test_range_follows_visible_order_not_row_order(self):
        self.view([5, 3, 1, 4, 0])
        self.rows[3].data['unsuitable'] = False
        self.click(5)
        self.click(4, shift=True)  # view order 5,3,1,4 -> k0 stays out
        self.assertEqual(self.ticked(), ['k1', 'k3', 'k4', 'k5'])
        self.assertEqual(self.ui.UI_export_grid.Items.refreshes, 1)

    def test_range_unticks_and_anchor_moves(self):
        self.view([0, 1, 3, 4])
        self.rows[3].data['unsuitable'] = False
        self.ui._set_export_file_ticks(self.rows, True, refresh=False)
        self.click(0, checked=False)
        self.assertEqual(self.ui._export_last_tick, 'k0')
        self.click(4, checked=False, shift=True)
        self.assertEqual(self.ticked(), ['k2', 'k5'])  # hidden rows untouched
        self.assertEqual(self.ui._export_last_tick, 'k4')

    def test_schedule_row_in_range_updates_file_ticks_and_unchecked(self):
        self.ui._export_file_ticks = {'a|schedules': False}
        self.ui._export_unchecked = {'k2', 'a|schedules'}
        self.view([0, 2, 4])
        self.click(0)
        self.click(4, shift=True)
        self.assertEqual(self.ticked(), ['k0', 'k2', 'k4'])
        self.assertEqual(self.ui._export_file_ticks, {'a|schedules': True, 'b|schedules': True})
        self.assertNotIn('k2', self.ui._export_unchecked)
        self.assertNotIn('a|schedules', self.ui._export_unchecked)
        self.click(0, checked=False)
        self.click(4, checked=False, shift=True)
        self.assertEqual(self.ticked(), [])
        self.assertEqual(self.ui._export_file_ticks, {'a|schedules': False, 'b|schedules': False})
        self.assertIn('k2', self.ui._export_unchecked)

    def test_unsuitable_row_skipped_unless_clicked(self):
        self.click(0)
        self.click(4, shift=True)  # view 4,3,0,2: k3 is unsuitable
        self.assertEqual(self.ticked(), ['k0', 'k4'])
        self.click(3, shift=True)  # clicked row itself is never skipped
        self.assertIn('k3', self.ticked())

    def test_missing_anchor_ticks_only_clicked_row(self):
        self.ui._export_last_tick = 'k1'  # filtered out of the view
        self.click(4, shift=True)
        self.assertEqual(self.ticked(), ['k4'])
        self.assertEqual(self.ui.UI_export_grid.Items.refreshes, 0)

    def test_failed_commit_still_ticks_without_refresh(self):
        self.ui.UI_export_grid.commit_result = False
        self.click(4)
        self.click(0, shift=True)
        self.assertEqual(self.ticked(), ['k0', 'k4'])  # k3 unsuitable
        self.assertEqual(self.ui.UI_export_grid.Items.refreshes, 0)

    def test_commit_runs_cell_then_row_before_refresh(self):
        self.click(4)
        self.click(2, shift=True)
        self.assertEqual([c[0] for c in self.ui.UI_export_grid.commits], ['Cell', 'Row'])
        self.assertEqual(self.ui.UI_export_grid.Items.refreshes, 1)

    def test_single_click_keeps_no_refresh_and_no_commit(self):
        self.click(4)
        self.assertEqual(self.ui.UI_export_grid.commits, [])
        self.assertEqual(self.ui.UI_export_grid.Items.refreshes, 0)
        self.assertEqual(self.ui._export_last_tick, 'k4')

    def test_recycled_container_without_row_is_ignored(self):
        namespace['Keyboard'].Modifiers = self.SHIFT
        self.ui.UIe_export_tick(NS(DataContext=None, IsChecked=True), None)
        self.ui.UIe_export_tick(NS(DataContext=object(), IsChecked=True), None)
        self.assertEqual(self.ticked(), [])

    def test_view_list_range_ticks_visible_boxes_and_rebuilds_once(self):
        boxes = [NS(Tag='t{0}'.format(i), IsChecked=False, Visibility='Visible') for i in range(5)]
        boxes[2].Visibility = 'Collapsed'
        self.ui.UI_export_view_choices.Children = boxes
        rebuilds = []
        self.ui._rebuild_export = lambda: rebuilds.append(1)
        boxes[0].IsChecked = True
        self.ui.UIe_export_view_tick(boxes[0], None)
        self.assertEqual(len(rebuilds), 1)
        self.assertEqual(self.ui._view_ticks, {'t0'})
        namespace['Keyboard'].Modifiers = self.SHIFT
        boxes[4].IsChecked = True
        self.ui.UIe_export_view_tick(boxes[4], None)
        self.assertEqual(len(rebuilds), 2)  # exactly one rebuild for the range
        self.assertEqual([b.IsChecked for b in boxes], [True, True, False, True, True])
        self.assertEqual(self.ui._view_ticks, {'t0', 't1', 't3', 't4'})
        self.assertEqual(self.ui._export_view_last_tick, 't4')
        boxes[1].IsChecked = False
        self.ui.UIe_export_view_tick(boxes[1], None)  # untick range 4 -> 1
        self.assertEqual([b.IsChecked for b in boxes], [True, False, False, False, False])
        self.assertEqual(self.ui._view_ticks, {'t0'})
        self.assertEqual(len(rebuilds), 3)


if __name__ == '__main__':
    unittest.main(verbosity=2)
