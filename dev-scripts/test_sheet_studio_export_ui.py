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
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona.export_queue import (build_export_rows, select_export_sources, group_pdf_rows, queue_to_jobs,
                                  reconcile_file_selection, export_scope, DEFAULT_TEMPLATE, VIEW_TEMPLATE)
from bainona.export_profiles import default_profile
from bainona.sheet_studio_logic import natural_sort_key, search_matches, filter_matches, counted

SOURCE = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel',
                      'Sheet Studio.pushbutton', 'ss_export.py')


class Collection(list):
    @classmethod
    def __class_getitem__(cls, item):
        return cls

    def Add(self, value):
        self.append(value)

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


class Grid:
    def __init__(self):
        self.ItemsSource = []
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
             'build_export_rows': build_export_rows, 'select_export_sources': select_export_sources,
             'group_pdf_rows': group_pdf_rows, 'queue_to_jobs': queue_to_jobs,
             'reconcile_file_selection': reconcile_file_selection, 'export_scope': export_scope,
             'DEFAULT_TEMPLATE': DEFAULT_TEMPLATE, 'VIEW_TEMPLATE': VIEW_TEMPLATE, 'ComboBox': Grid,
             'search_matches': search_matches, 'filter_matches': filter_matches,
             'natural_sort_key': natural_sort_key, 'set_last_profile': lambda name: None,
             'counted': counted, 'DispatcherTimer': ImmediateTimer, 'NAMING_VERSION': 2}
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


if __name__ == '__main__':
    unittest.main(verbosity=2)
