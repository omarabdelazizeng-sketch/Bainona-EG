#!/usr/bin/env python3
"""Sheet Studio pure display/state contracts. No Revit, WPF or packages."""
import json
import importlib.util
import os
import sys
import tempfile
import unittest
import ast
import io
import time
import traceback
import copy
from functools import wraps
from unittest import mock
from types import ModuleType, SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona import sheet_studio_logic as L


def row(eid, number='A-101', name='Floor plan', group='Architecture', revision='C01'):
    return {'id': eid, 'number': number, 'name': name, 'title_block': 'A1',
            'current_revision': revision, 'params': {'group': group, 'author': 'Omar'}}


class DisplayTests(unittest.TestCase):
    def test_count_labels_for_zero_one_many_and_irregular_plural(self):
        self.assertEqual(L.counted(0, 'sheet'), '0 sheets')
        self.assertEqual(L.counted(1, 'sheet'), '1 sheet')
        self.assertEqual(L.counted(2, 'edit'), '2 edits')
        self.assertEqual(L.counted(1, 'staged edit') + ' applied', '1 staged edit applied')
        self.assertEqual(L.counted(3, 'entry', 'entries'), '3 entries')

    def test_delete_candidates_are_unique_and_exclude_other_sheet_placements(self):
        shared = {'id': 20, 'kind': 'Schedule', 'sheet_ids': [1, 3]}
        legend = {'id': 21, 'kind': 'View', 'sheet_ids': [1, 2]}
        rows = [{'id': 1, 'placed_contents': [shared, legend]},
                {'id': 2, 'placed_contents': [legend, {'id': 22, 'sheet_ids': [2]}]}]
        self.assertEqual([r['id'] for r in L.unplaced_delete_candidates(rows)], [21, 22])

    def test_delete_candidates_fail_closed_on_missing_or_disagreeing_placement_evidence(self):
        rows = [{'id': 1, 'placed_contents': ['unknown', {'id': 20}, {'id': 21, 'sheet_ids': [1]}]},
                {'id': 2, 'placed_contents': [{'id': 21, 'sheet_ids': [1, 9]}, {'id': 22, 'sheet_ids': []}]}]
        self.assertEqual(L.unplaced_delete_candidates(rows), [])

    def test_natural_numbers_and_case(self):
        values = ['A-1001', 'A-101', 'A-11', 'a-2']
        self.assertEqual(sorted(values, key=L.natural_sort_key), ['a-2', 'A-11', 'A-101', 'A-1001'])
        self.assertEqual(L.natural_sort_key(None), L.natural_sort_key(''))

    def test_iso_all_sizes_both_orientations(self):
        for name, w, h in [('A0', 841, 1189), ('A1', 594, 841), ('A2', 420, 594), ('A3', 297, 420), ('A4', 210, 297)]:
            self.assertEqual(L.paper_size_label(w, h), name+' Portrait')
            self.assertEqual(L.paper_size_label(h, w), name+' Landscape')

    def test_custom_and_invalid_sizes(self):
        self.assertEqual(L.paper_size_label(843, 1190), 'A0 Portrait')
        self.assertEqual(L.paper_size_label(900, 1200), '900 x 1200 mm')
        for w, h in [(0, 10), (-1, 10), (float('nan'), 10), (10, float('inf'))]:
            self.assertEqual(L.paper_size_label(w, h), '\u2014')

    def test_search_only_shown_parameters_and_all_terms(self):
        r = row(1)
        self.assertTrue(L.search_matches(r, 'a-101 FLOOR'))
        self.assertFalse(L.search_matches(r, 'Omar'))
        self.assertTrue(L.search_matches(r, 'OMAR floor', ['author']))
        self.assertFalse(L.search_matches(r, 'Omar ceiling', ['author']))
        self.assertTrue(L.search_matches(r, '  '))

    def test_unicode_search(self):
        self.assertTrue(L.search_matches(row(1, name='\u0645\u062e\u0637\u0637'), '\u0645\u062e\u0637\u0637'))

    def test_or_within_and_across_groups(self):
        filters = {'sets': ['Issue', 'Tender'], 'group': ['Architecture', 'Structure'], 'revision': ['C01']}
        sets = {'Issue': {1}, 'Tender': {2}}
        self.assertTrue(L.filter_matches(row(1), filters, sets, 'group'))
        self.assertTrue(L.filter_matches(row(2, group='Structure'), filters, sets, 'group'))
        self.assertFalse(L.filter_matches(row(3), filters, sets, 'group'))
        self.assertFalse(L.filter_matches(row(1, group='MEP'), filters, sets, 'group'))
        self.assertFalse(L.filter_matches(row(1, revision='C02'), filters, sets, 'group'))

    def test_collection_duplicate_numbers_keep_separate_identity(self):
        a, b = row(100), row(200)
        self.assertEqual(a['number'], b['number'])
        self.assertTrue(L.filter_matches(a, {'sets': ['Set']}, {'Set': {100}}, 'group'))
        self.assertFalse(L.filter_matches(b, {'sets': ['Set']}, {'Set': {100}}, 'group'))
        a['collection'] = 'Tower A'
        self.assertTrue(L.filter_matches(a, {'group': ['Tower A']}, {}, 'collection'))

    def test_empty_values_and_unfiltered_rows(self):
        self.assertTrue(L.filter_matches(row(1), {}, {}, 'group'))
        self.assertTrue(L.filter_matches(row(1), {'revision': []}, {}, 'group'))
        self.assertTrue(L.filter_matches(row(1, revision=''), {'revision': ['(None)']}, {}, 'group'))
        self.assertFalse(L.filter_matches(row(1), {'sets': ['Deleted']}, {}, 'group'))


class RoundTwoLogicTests(unittest.TestCase):
    def test_number_rejects_none_bool_and_object_before_float(self):
        for value in (None, True, False, object()):
            self.assertEqual(L._number(value, 17, 0, 100), 17)

    def test_hidden_characters_are_visible_without_changing_identity(self):
        raw = 'A-001\u001f'
        self.assertEqual(L.visible_text(raw), 'A-001\u241f')
        self.assertEqual(L.visible_text('A_001'), 'A_001')
        for value in ('\u200b', '\u202e', '\u2066', '\ufeff', '\u034f'):
            self.assertTrue(L.hidden_characters(value))
            self.assertIn('U+', L.visible_text(value))
        self.assertIn('U+001F', L.hidden_character_tip(raw))
        item = row(1)
        item['number'] = raw
        self.assertTrue(L.filter_matches(item, {'checks': ['hidden']}, {}, 'group'))
        self.assertFalse(L.filter_matches(row(2), {'checks': ['hidden']}, {}, 'group'))
        self.assertEqual(item['number'], raw)

    def test_geometry_fits_small_work_area_and_clamps_restored_titlebar(self):
        default = L.normalise_state(None)['geometry']
        for area in ((0, 0, 1536, 816), (1920, 0, 3200, 720)):
            g = L.fit_geometry(default, area)
            self.assertGreaterEqual(g['top'], 0)
            self.assertLessEqual(g['left']+g['width'], area[2])
            self.assertLessEqual(g['top']+g['height'], area[3])
            restored = dict(default, left=-5000, top=-32)
            g = L.fit_geometry(restored, area, True)
            self.assertGreaterEqual(g['left'], area[0])
            self.assertGreaterEqual(g['top'], 0)
            self.assertLessEqual(g['top']+g['height'], area[3])

    def test_range_uses_visible_order_and_handles_a_filtered_anchor(self):
        self.assertEqual(L.tick_range([9, 2, 7, 5], 7, 9), [9, 2, 7])
        self.assertEqual(L.tick_range([9, 2, 7, 5], 10, 5), [5])

    def test_range_ticks_filtered_sorted_order(self):
        # Sorted + filtered view: 3 and 8 are hidden, order is not numeric.
        visible = [9, 2, 7, 5, 1]
        self.assertEqual(L.range_ticks(visible, 9, 7, True), [9, 2, 7])      # anchor above
        self.assertEqual(L.range_ticks(visible, 1, 2, True), [2, 7, 5, 1])   # anchor below
        self.assertEqual(L.range_ticks(visible, 3, 5, True), [5])            # anchor filtered out
        self.assertEqual(L.range_ticks(visible, None, 5, True), [5])
        self.assertEqual(L.range_ticks(visible, 9, 5, False), [5])           # no shift
        self.assertEqual(L.range_ticks(visible, 9, 1, True, blocked=[2, 5]), [9, 7, 1])
        self.assertEqual(L.range_ticks(visible, 9, 2, True, blocked=[2]), [9, 2])  # clicked kept
        self.assertEqual(L.range_ticks(visible, 9, 7, True, blocked=[9]), [2, 7])  # anchor may be blocked
        self.assertEqual(L.range_ticks([4, 4, 6], 4, 6, True), [4, 4, 6])    # duplicates fine
        self.assertEqual(L.range_ticks([], 1, 2, True), [2])
        self.assertEqual(visible, [9, 2, 7, 5, 1])                           # input untouched


class WindowBehaviorTests(unittest.TestCase):
    """Execute production Python handlers against detached UI doubles.

    These catch handler errors and state regressions. They do not prove WPF
    event routing, CLR overload resolution, actual DPI or interactive rendering.
    """
    @classmethod
    def setUpClass(cls):
        path = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel', 'col1.stack',
                            'Sheet Studio.pushbutton', 'ss_window.py')
        with open(path, encoding='utf-8') as stream:
            tree = ast.parse(stream.read())
        nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))
                 or isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and
                    t.id in ('GRID_NAMES', 'DISPLAY_FIELDS') for t in n.targets)]

        class ClrDict(dict):
            def ContainsKey(self, key):
                return key in self

        class GenericDict:
            def __class_getitem__(cls, key):
                return ClrDict

        class Text:
            ForegroundProperty = 'Foreground'

            def __init__(self):
                self.Text, self.ToolTip = '', ''

            def SetResourceReference(self, prop, value):
                setattr(self, prop, value)

        class Columns(list):
            Add = list.append
            Insert = list.insert
            Remove = list.remove

            @property
            def Count(self):
                return len(self)

        class Column:
            def __init__(self):
                self.SortMemberPath, self.DisplayIndex, self.Header = '', 0, ''

        class Bind:
            def __init__(self, path):
                self.Path = NS(Path=path)

        cls.Text, cls.Columns, cls.Column, cls.Bind = Text, Columns, Column, Bind
        cls.ns = dict(vars(L), OABaseWindow=object, ExportMixin=type('ExportMixin', (), {}),
                      Dictionary=GenericDict, String=str,
                      Object=object, unicode=str, TextBlock=Text, io=io, time=time,
                      traceback=traceback, copy=copy, wraps=wraps, DataGridTextColumn=Column,
                      DataGridLength=lambda value: value, Binding=Bind,
                      BindingMode=NS(OneWay='OneWay'), CheckBox=type('Check', (), {}),
                      Keyboard=NS(Modifiers=0), ModifierKeys=NS(Shift=1, Control=2),
                      Visibility=NS(Visible='Visible', Collapsed='Collapsed'),
                      TextTrimming=NS(CharacterEllipsis='CharacterEllipsis'),
                      Key=NS(Space='Space'))
        exec(compile(ast.Module(body=nodes, type_ignores=[]), path, 'exec'), cls.ns)

    def make_window(self):
        win = self.ns['OA_SheetStudioWindow'].__new__(self.ns['OA_SheetStudioWindow'])
        win._edits, win._errors, win._column_fields = {}, {}, {}
        win._edit_originals, win._stale_errors = {}, {}
        win._selected_columns = []
        win._editing = None
        win._edit_keys = {'number': 'builtin:-100', 'name': 'builtin:-101',
                          'title_block': 'title_block_type'}
        win.UI_tabs = NS(SelectedIndex=0)
        for field in ('UI_edit_actions', 'UI_apply', 'UI_delete_label',
                      'UI_duplicate_label', 'UI_delete', 'UI_duplicate', 'UI_export_pending',
                      'UI_export_pending_text', 'UI_export_button', 'UI_export_footer'):
            setattr(win, field, self.Text())
        win._rebuild_export = lambda: None
        return win

    def staging_window(self, count=2):
        win = self.make_window()
        win._ready = False
        win._snapshot = {'has_collections': True, 'title_block_types': []}
        win._specs = [{'key': 'guid:one', 'name': 'Owner', 'label': 'Owner [one]'},
                      {'key': 'parameter:2', 'name': 'Owner', 'label': 'Owner [two]'}]
        win._by_key = {spec['key']: spec for spec in win._specs}
        win._baseline, win._row_by_id = {}, {}
        win._rows = []
        for index in range(1, count+1):
            data = dict(row(index, number='A-{0:03}'.format(index)),
                        unique_id='uid-'+str(index), is_placeholder=False,
                        revision_date='', drawn_by='', checked_by='', views=0,
                        in_sheet_list=True, all_revisions=[], cloud_revisions=[],
                        collection_id=1, title_blocks=[],
                        params={'guid:one': 'OA' if index == 1 else 'Other',
                                'parameter:2': 'Consultant'})
            win._baseline[index] = copy.deepcopy(data)
            item = self.ns['SheetRow'](data, [])
            win._rows.append(item)
            win._row_by_id[index] = item
            win._project_row(item)
        win._update_status = lambda: None
        return win

    def test_lazy_membership_uses_detached_row_and_retains_raw_identity(self):
        data = dict(row(1), unique_id='uid-1', is_placeholder=False, title_block='PROJ_TITLE',
                    revision_date='', drawn_by='', checked_by='', views=1,
                    in_sheet_list=True, all_revisions=[3, 4], cloud_revisions=[4])
        data['number'] += '\u001f'
        item = self.ns['SheetRow'](data, [])
        self.assertFalse(hasattr(item, 'Membership'))
        item.build_membership([{'id': 3}, {'id': 4}])
        self.assertEqual(item.Membership, {'3': True, '4': True})
        self.assertTrue(item.Locks['4'])
        self.assertTrue(item.Number.endswith('\u241f'))
        self.assertTrue(item.data['number'].endswith('\u001f'))

    def test_staging_uses_identity_and_blank_is_a_real_edit(self):
        win = self.staging_window()
        item = win._row_by_id[1]
        win._stage_cell(item, 'guid:one', '')
        payload = win._payload_edits()
        self.assertEqual(payload, [{'id': 1, 'unique_id': 'uid-1', 'key': 'guid:one',
                                    'value': '', 'original': 'OA'}])
        self.assertEqual(item.Params['parameter:2'], 'Consultant')
        self.assertEqual(win._baseline[1]['params']['guid:one'], 'OA')
        win._stage_cell(item, 'guid:one', 'OA')
        self.assertEqual(win._payload_edits(), [])

    def test_number_edit_errors_and_swaps_are_reflected_without_model_writes(self):
        win = self.staging_window()
        key = win._edit_keys['number']
        win._stage_cell(win._row_by_id[1], key, 'A-002')
        win._validate_edits(refresh=False)
        self.assertEqual(set(win._errors), {(1, key), (2, key)})
        self.assertEqual(win._row_by_id[2].CellState[key], 'error')
        win._stage_cell(win._row_by_id[2], key, 'A-001')
        win._validate_edits(refresh=False)
        self.assertFalse(win._errors)
        self.assertEqual(win._row_by_id[1].CellState[key], 'staged')
        self.assertEqual(win._baseline[1]['number'], 'A-001')

    def test_result_with_details_only_is_visible_and_dismissable(self):
        win = self.make_window()
        for name in ('UI_result_strip', 'UI_result_summary', 'UI_result_details', 'UI_result_expander'):
            setattr(win, name, self.Text())
        win._show_report({'details': ['A view was kept.']})
        self.assertEqual(win.UI_result_strip.Visibility, 'Visible')
        self.assertEqual(win.UI_result_expander.Visibility, 'Visible')
        self.assertEqual(win.UI_result_details.Text, 'A view was kept.')
        win.UIe_dismiss_result(None, None)
        self.assertEqual(win.UI_result_strip.Visibility, 'Collapsed')

    def test_fill_down_stages_only_destinations_in_the_selected_column(self):
        win = self.staging_window(3)
        key = 'guid:one'
        win._commit_active = lambda: True
        cells = [NS(Item=item) for item in win._rows]
        win._selected_column_cells = lambda editable=False: (cells, key)
        win._validate_edits = lambda refresh=True: None
        win._fill_down()
        payload = win._payload_edits()
        self.assertEqual([(item['id'], item['key'], item['value']) for item in payload],
                         [(2, key, 'OA'), (3, key, 'OA')])
        self.assertTrue(all(row.Params['parameter:2'] == 'Consultant' for row in win._rows))

    def test_pending_retry_keeps_original_value_and_blocks_stale_overwrite(self):
        previous = self.staging_window()
        key = 'guid:one'
        previous._stage_cell(previous._row_by_id[1], key, 'Staged owner')
        pending = previous._payload_edits()
        reopened = self.staging_window()
        reopened._baseline[1]['params'][key] = 'Other user changed it'
        reopened._restore_pending_edits(pending)
        reopened._validate_edits(refresh=False)
        self.assertEqual(reopened._payload_edits()[0]['original'], 'OA')
        self.assertEqual(reopened._row_by_id[1].Values[key], 'Staged owner')
        self.assertIn((1, key), reopened._errors)
        self.assertEqual(reopened._row_by_id[1].CellState[key], 'error')
        reopened._ticked_ids, reopened._visible = set(), reopened._rows
        reopened._sheets, reopened._placeholders = reopened._rows, []
        reopened._pref_error, reopened._ui_error = '', ''
        for field in ('UI_ticked', 'UI_placeholder_status', 'UI_status', 'UI_tick_all'):
            setattr(reopened, field, self.Text())
        self.ns['OA_SheetStudioWindow']._update_status(reopened)
        self.assertFalse(reopened.UI_apply.IsEnabled)
        # Re-entering the cell deliberately acknowledges its fresh baseline.
        reopened._stage_cell(reopened._row_by_id[1], key, 'Reviewed owner')
        self.assertEqual(reopened._payload_edits()[0]['original'], 'Other user changed it')
        self.assertNotIn((1, key), reopened._stale_errors)

    def test_pending_retry_with_unchanged_baseline_preserves_edit_without_error(self):
        win = self.staging_window()
        key = 'guid:one'
        win._restore_pending_edits([{'id': 1, 'unique_id': 'uid-1', 'key': key,
                                    'value': 'Retry', 'original': 'OA'}])
        win._validate_edits(refresh=False)
        self.assertFalse(win._errors)
        self.assertEqual(win._payload_edits()[0]['original'], 'OA')

    def test_copy_roundtrips_trailing_blank_cells_and_quoted_values(self):
        win = self.staging_window(3)
        key = 'guid:one'
        source = ['001', 'Arabic مخطط\nLine "two"', '']
        for item, value in zip(win._rows, source):
            win._stage_cell(item, key, value)
        win._commit_active = lambda: True
        win._selected_column_cells = lambda editable=False: ([NS(Item=item) for item in win._rows], key)
        copied = []
        with mock.patch.dict(self.ns, {'Clipboard': NS(SetText=copied.append)}):
            win._copy_cells()
        self.assertEqual(L.clipboard_column_values(copied[0]), source)

    def test_export_footer_hides_edit_buttons_but_keeps_pending_notice(self):
        win = self.staging_window()
        win._stage_cell(win._row_by_id[1], 'guid:one', 'Owner')
        win._ticked_ids, win._visible = set(), win._rows
        win._sheets, win._placeholders = win._rows, []
        win._pref_error, win._ui_error = '', ''
        win.UI_tabs.SelectedIndex = 3
        for field in ('UI_ticked', 'UI_placeholder_status', 'UI_status', 'UI_tick_all'):
            setattr(win, field, self.Text())
        self.ns['OA_SheetStudioWindow']._update_status(win)
        self.assertEqual(win.UI_edit_actions.Visibility, 'Collapsed')
        self.assertEqual(win.UI_export_pending.Visibility, 'Visible')

    def test_new_columns_insert_after_name_and_preserve_keys(self):
        win = self.make_window()
        win._built_grids = {'UI_sheets_grid'}
        win._selected_columns = ['guid:one', 'builtin:-50']
        win._by_key = {k: {'label': 'PROJ_TITLE'} for k in win._selected_columns}
        win._extra_columns = {}
        win.Resources = {'CellText': 'style'}
        # Test placement/identity independently of the WPF template factory.
        # The actual factory and markup still require Windows/Revit rendering.
        def editor(label, key, path, width, yesno=False):
            column = self.Column()
            column.SortMemberPath = path
            column.Binding = self.Bind('Values[{0}]'.format(key))
            win._column_fields[column] = key
            return column
        win._editor_column = editor
        columns = self.Columns()
        for path in ('Warning', 'Number', 'Name', 'TitleBlock'):
            c = self.Column()
            c.Binding = self.Bind(path)
            columns.Add(c)
        win.UI_sheets_grid = NS(Columns=columns)
        win._apply_columns()
        self.assertEqual([c.SortMemberPath or c.Binding.Path.Path for c in columns],
                         ['Warning', 'Number', 'Name', 'guid:one',
                          'builtin:-50', 'TitleBlock'])
        self.assertEqual([win._column_fields[c] for c in win._extra_columns['UI_sheets_grid']],
                         ['guid:one', 'builtin:-50'])

    def test_global_tick_count_and_filtered_footer(self):
        win = self.make_window()
        win._ticked_ids = {1, 2, 3}
        win._visible = [NS(IsSelected=True)] * 3
        win._sheets = [NS(Id=i) for i in range(46)]
        win._placeholders = [None] * 2
        win._pref_error, win._ui_error = '', ''
        for field in ('UI_ticked', 'UI_placeholder_status', 'UI_status', 'UI_tick_all'):
            setattr(win, field, self.Text())
        win._update_status()
        self.assertEqual(win.UI_status.Text, 'Showing 3 of 46 sheets \u00b7 3 ticked')
        # Placeholders count only ticked placeholder rows (none here).
        self.assertTrue(win.UI_placeholder_status.Text.endswith('0 ticked'))
        self.assertEqual(win.UI_ticked.Text, '3 ticked')

    def test_unvisited_tab_layout_survives_lazy_construction(self):
        win = self.make_window()
        saved = {'Name': {'width': 333, 'order': 3}}
        win.session_state = {'columns': {'UI_placeholders_grid': saved}}
        win._built_grids = {'UI_sheets_grid'}
        c = self.Column()
        c.SortMemberPath, c.DisplayIndex, c.ActualWidth = 'Name', 4, 271
        win.UI_sheets_grid = NS(Columns=[c])
        layout = win._capture_layout()
        self.assertEqual(layout['UI_placeholders_grid'], saved)
        self.assertEqual(layout['UI_sheets_grid']['Name'], {'width': 271, 'order': 4})

    def test_select_links_and_range_tick_callback_share_the_id_set(self):
        win = self.make_window()
        win._visible = [NS(Id=1, IsSelected=False), NS(Id=2, IsSelected=True)]
        win._ticked_ids = {2, 99}
        refreshes = []
        win._refresh_ticks = lambda: refreshes.append(True)
        win.UI_sheets_grid = NS(SelectedItems=win._visible)
        win.UIe_select_visible.__wrapped__(win, NS(Tag='invert'), None)
        self.assertEqual(win._ticked_ids, {1, 99})
        event = NS(Key='Space', Handled=False)
        win.UIe_grid_key_down.__wrapped__(win, win.UI_sheets_grid, event)
        # The existing handler leaves Sheets Space for the shared helper.
        self.assertFalse(event.Handled)
        self.assertEqual(win._ticked_ids, {1, 99})
        refreshes[:] = []
        win._set_sheet_ticks(win._visible, True)
        self.assertEqual(win._ticked_ids, {1, 2, 99})
        self.assertTrue(all(row.IsSelected for row in win._visible))
        self.assertEqual(refreshes, [True])
        win._set_sheet_ticks(win._visible, False)
        self.assertEqual(win._ticked_ids, {99})
        self.assertTrue(all(not row.IsSelected for row in win._visible))
        self.assertEqual(refreshes, [True, True])

    def test_all_inherited_handlers_log_traceback_and_surface_failure(self):
        class Base:
            def UIe_inherited(self, sender, event):
                raise ValueError('handler exploded')

        @self.ns['guard_ui_handlers']
        class Window(Base):
            pass

        win = Window()
        win.UI_status = self.Text()
        with tempfile.TemporaryDirectory() as root, mock.patch.dict(os.environ, APPDATA=root):
            win.UIe_inherited(None, None)
            with open(os.path.join(root, 'Bainona', 'sheet_studio', 'errors.log'), encoding='utf-8') as stream:
                log = stream.read()
            self.assertIn('UIe_inherited', log)
            self.assertIn('Traceback', log)
            self.assertIn('handler exploded', log)
            self.assertEqual(win.UI_status.Foreground, 'BrandWarning')
            self.assertIn('details saved to errors.log', win.UI_status.Text)


class StateTests(unittest.TestCase):
    def test_export_grouped_results_overrides_and_settings_roundtrip(self):
        from bainona.export_profiles import default_profile
        settings = default_profile()
        settings['pdf_options'].update({'mode': 'grouped', 'group_parameter': 'guid:discipline',
                                         'color_depth': 'Blackline'})
        settings['root'] = 'C:/Issue/{yyyy}-{MM}-{dd}'
        result = {'state': 'exported', 'reason': '', 'relative_path': '02 PDF/Architecture.pdf',
                  'full_path': 'C:/Issue/02 PDF/Architecture.pdf', 'stem': 'Architecture',
                  'companion_count': 7, 'xref_count': 2, 'other_companion_count': 5,
                  'size_bytes': 15000, 'duration_s': 3.5,
                  'preview_signature': 'suffix-preview-before-export'}
        state = {'tab': 3, 'export': {'settings': settings, 'profile': 'Tender',
                 'overrides': {'uid-1|pdf': '\u0645\u062e\u0637\u0637',
                               'group:Architecture|pdf': 'Architecture'},
                 'unchecked': ['uid-2|dwg'], 'view_ticks': ['uid-view'], 'source': 'views',
                 'file_selection': True, 'file_ticks': {'uid-view|pdf': True, 'uid-view|dwg': False},
                 'view_search': 'Plan', 'view_filters': {'sets': ['Tender'], 'view_type': ['FloorPlan'], 'placement': ['Not placed']}},
                 'export_results': {'uid-1|pdf': result, 'group:Architecture|pdf': result}}
        normalized = L.normalise_state(state)
        self.assertEqual(L.decode_state(json.dumps(normalized)), normalized)
        self.assertEqual(normalized['export'], state['export'])
        self.assertEqual(normalized['export_results'], state['export_results'])
        self.assertEqual(normalized['export_results']['group:Architecture|pdf']['preview_signature'],
                         'suffix-preview-before-export')
        normalized['export']['settings']['formats'].append('dwg')
        normalized['export']['overrides']['uid-1|pdf'] = 'Changed'
        normalized['export_results']['uid-1|pdf']['reason'] = 'Changed'
        self.assertEqual(settings['formats'], ['pdf'])
        self.assertEqual(state['export']['overrides']['uid-1|pdf'], '\u0645\u062e\u0637\u0637')
        self.assertEqual(result['reason'], '')

    def test_corrupt_export_nested_fields_are_safe_json_and_visible_defaults(self):
        state = L.normalise_state({'export': {'settings': {'pdf_options': object()},
            'overrides': {'okay|pdf': 'Manual', 'bad|pdf': object(), 4: 'Wrong key'},
            'unchecked': ['okay|pdf', object(), {}], 'view_ticks': {},
            'source': object(), 'unknown': object()},
            'export_results': {'good|dwg': {'state': 'failed', 'reason': object(),
                 'companion_count': float('inf'), 'duration_s': float('nan'), 'size_bytes': object(),
                 'full_path': [], 'unknown': object()},
                 'bad': object(), 'bad-state': {'state': object()}}})
        self.assertEqual(state['export']['overrides'], {'okay|pdf': 'Manual'})
        self.assertEqual(state['export']['unchecked'], ['okay|pdf'])
        self.assertNotIn('view_ticks', state['export'])
        self.assertNotIn('unknown', state['export'])
        self.assertIn('defaults restored', state['export']['message'])
        self.assertEqual(state['export']['source'], 'sheets')
        self.assertEqual(set(state['export_results']), {'good|dwg'})
        record = state['export_results']['good|dwg']
        self.assertEqual(record['reason'], '')
        self.assertEqual(record['companion_count'], 0)
        self.assertIsNone(record['duration_s'])
        self.assertIsNone(record['size_bytes'])
        json.dumps(state, allow_nan=False)

    def test_full_detached_round_trip(self):
        state = {'tab': 2, 'search': '\u0645\u062e\u0637\u0637', 'group_by': 'guid:abc', 'document_key': 'model-a',
                 'ticks': {'12345678901': 'unique-id'}, 'filters': {'sets': ['Issued'], 'group': ['Architecture']},
                 'sort': {'UI_sheets_grid:key': 'Number', 'UI_sheets_grid:direction': 'desc'},
                 'columns': {'UI_sheets_grid': {'Number': {'width': 90, 'order': 1}}},
                 'anchors': {'UI_sheets_grid': 12345678901}, 'scroll': {'UI_sheets_grid': 54},
                 'positioned': True, 'geometry': {'width': 1500, 'height': 880, 'left': -1000, 'top': 20}}
        expected = L.normalise_state(state)
        self.assertEqual(L.decode_state(json.dumps(state)), expected)
        expected['filters']['sets'].append('Other')
        self.assertEqual(state['filters']['sets'], ['Issued'])

    def test_bad_missing_json_and_wrong_shapes(self):
        default = L.normalise_state(None)
        for value in (None, '', '{broken', 'null', '[]', '42'):
            self.assertEqual(L.decode_state(value), default)
        for value in ({'filters': []}, {'ticks': []}, {'columns': 'bad'}, {'scroll': None}, {'tab': float('nan')}):
            self.assertEqual(L.normalise_state(value), default)

    def test_bad_nested_values(self):
        state = L.normalise_state({'tab': 999, 'search': [], 'ticks': {'bad': []},
                                   'filters': {'sets': [1, 'Okay'], 'group': 'bad'},
                                   'columns': {'grid': {'bad': None, 'okay': {'width': -3, 'order': 50000}}},
                                   'geometry': {'width': float('inf'), 'top': 'bad'}})
        self.assertEqual(state['tab'], 0)
        self.assertEqual(state['ticks'], {})
        self.assertEqual(state['filters']['sets'], ['Okay'])
        self.assertEqual(state['columns']['grid']['okay'], {'width': 120, 'order': 0})
        self.assertEqual(state['geometry']['width'], 1500)

    def test_missing_corrupt_preferences_and_file_roundtrip(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, 'sub', 'state.json')
            self.assertIsNone(L.load_json(path))
            state = L.normalise_state({'search': '\u0645\u062e\u0637\u0637'})
            self.assertEqual(L.save_json(path, state), '')
            self.assertEqual(L.load_json(path), state)
            with open(path, 'w') as stream:
                stream.write('{invalid')
            self.assertEqual(L.load_json(path, {}), {})

    def test_latin1_text_is_written_as_utf8_not_ascii_escapes(self):
        # IronPython's ensure_ascii=True encoder fails on "·" (seen live when closing
        # Sheet Studio after an export with AutoCAD clean-up notes). Keep UTF-8 output.
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, 'state.json')
            value = {'reason': 'Exported · AutoCAD clean-up', 'unit': 'Area m²'}
            self.assertEqual(L.save_json(path, value), '')
            with io.open(path, encoding='utf-8') as stream:
                raw = stream.read()
            self.assertIn('·', raw)
            self.assertNotIn('\\u00b7', raw)
            self.assertEqual(L.load_json(path), value)

    def test_save_failure_is_visible_and_preserves_previous_on_serialize_error(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, 'state.json')
            L.save_json(path, {'okay': True})
            self.assertTrue(L.save_json(path, {'bad': object()}))
            self.assertEqual(L.load_json(path), {'okay': True})
            self.assertTrue(L.save_json(root, {}))

    def test_failed_atomic_replace_keeps_previous_file(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, 'state.json')
            L.save_json(path, {'old': True})
            with mock.patch.object(L.os, 'replace', side_effect=OSError('locked')):
                self.assertTrue(L.save_json(path, {'new': True}))
            self.assertEqual(L.load_json(path), {'old': True})
            self.assertEqual(os.listdir(root), ['state.json'])


class ClearSelectionStateTests(unittest.TestCase):
    SCRIPT = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel',
                          'col1.stack', 'Sheet Studio.pushbutton', 'script.py')

    def full_state(self):
        from bainona.export_profiles import default_profile
        result = {'state': 'exported', 'reason': '', 'relative_path': '02 PDF/A.pdf',
                  'full_path': 'C:/Issue/02 PDF/A.pdf', 'stem': 'A'}
        return L.normalise_state({
            'tab': 3, 'search': 'A-1', 'group_by': 'title_block', 'document_key': 'doc',
            'filters': {'sets': ['Tender'], 'group': [], 'revision': ['C01'],
                        'title_block': [], 'checks': []},
            'ticks': {'1': 'uid-1', '2': 'uid-2'}, 'sort': {'column': 'Number'},
            'anchors': {'sheets': 'uid-1'}, 'scroll': {'sheets': 12},
            'columns': {'sheets': {'Number': {'width': 90, 'order': 1}}},
            'geometry': {'width': 1600, 'height': 900, 'left': 10, 'top': 20}, 'positioned': True,
            'export': {'settings': default_profile(), 'profile': 'Tender', 'message': 'hi',
                       'source': 'views', 'view_search': 'Plan',
                       'view_filters': {'sets': ['Tender'], 'view_type': ['FloorPlan'], 'placement': []},
                       'file_selection': True, 'file_ticks': {'u|pdf': True},
                       'unchecked': ['u|dwg'], 'view_ticks': ['u'], 'overrides': {'u|pdf': 'X'}},
            'export_results': {'u|pdf': result}})

    def test_clears_exactly_the_selection_keys(self):
        state = self.full_state()
        state['last_ids_result'] = {'failed': 1}
        out = L.clear_selection_state(state)
        self.assertEqual(out['ticks'], {})
        self.assertEqual(out['export_results'], {})
        self.assertNotIn('last_ids_result', out)
        for key in ('file_ticks', 'unchecked', 'file_selection', 'view_ticks', 'overrides'):
            self.assertNotIn(key, out['export'])

    def test_keeps_everything_else(self):
        state = self.full_state()
        out = L.clear_selection_state(state)
        expected = copy.deepcopy(state)
        expected['ticks'], expected['export_results'] = {}, {}
        for key in ('file_ticks', 'unchecked', 'file_selection', 'view_ticks', 'overrides'):
            expected['export'].pop(key)
        self.assertEqual(out, expected)
        for key in ('settings', 'profile', 'message', 'source', 'view_search', 'view_filters'):
            self.assertIn(key, out['export'])

    def test_input_is_not_mutated_and_result_is_detached(self):
        state = self.full_state()
        before = copy.deepcopy(state)
        out = L.clear_selection_state(state)
        self.assertEqual(state, before)
        out['export']['settings']['formats'].append('dwg')
        out['filters']['sets'].append('Other')
        self.assertEqual(state, before)

    def test_result_survives_normalise_state_and_is_json_safe(self):
        out = L.clear_selection_state(self.full_state())
        self.assertEqual(L.normalise_state(out), out)
        self.assertEqual(L.decode_state(json.dumps(out)), out)

    def test_junk_input(self):
        default = L.normalise_state(None)
        for junk in (None, [], 'x', 5, object()):
            self.assertEqual(L.clear_selection_state(junk), default)
        for export in (None, [], 'x', 7):
            out = L.clear_selection_state({'ticks': {'1': 'u'}, 'export': export, 'export_results': 3})
            self.assertEqual(out['ticks'], {})
            self.assertEqual(out['export_results'], {})
            self.assertEqual(out['export'], export)
        self.assertEqual(L.clear_selection_state({})['ticks'], {})

    def test_main_clears_once_and_outside_the_loop(self):
        with open(self.SCRIPT, encoding='utf-8') as stream:
            tree = ast.parse(stream.read(), self.SCRIPT)
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
        calls, in_loop = [], []

        def visit(node, inside):
            if isinstance(node, ast.Call) and getattr(node.func, 'id', '') == 'clear_selection_state':
                calls.append(node)
                if inside:
                    in_loop.append(node)
            for child in ast.iter_child_nodes(node):
                visit(child, inside or isinstance(child, ast.While))
        visit(main, False)
        self.assertEqual(len(calls), 1)
        self.assertEqual(in_loop, [])
        loop = next(n for n in main.body if isinstance(n, ast.While))
        self.assertLess(calls[0].lineno, loop.lineno)


class CollectorTests(unittest.TestCase):
    """Exercise the real adapter against a minimal read-only Revit boundary.

    This verifies identity, bulk collection and revision fallbacks; it does not
    claim to prove CLR overloads or API availability in an installed Revit.
    """
    def test_snapshot_bulk_maps_definitions_and_revision_membership(self):
        class Id:
            def __init__(self, value):
                self.Value = value

        class InvalidOperation(Exception):
            pass

        class Param:
            def __init__(self, pid, value, name='Discipline', shared=False):
                self.Id, self.value = Id(pid), value
                self.Definition = NS(Name=name)
                self.IsShared, self.IsReadOnly = shared, shared
                self.GUID = 'shared-guid'
                self.StorageType = 'String'

            def AsDouble(self):
                return self.value / 304.8

            def AsInteger(self):
                return int(self.value)

        class Sheet:
            def __init__(self, sid, collection, additional):
                self.Id, self.UniqueId = Id(sid), 'uid-'+str(sid)
                self.SheetNumber, self.Name = 'A-101', 'Plan'
                self.SheetCollectionId = Id(collection)
                self.IsPlaceholder = False
                self.Parameters = [Param(10, 'Architecture'), Param(99, 'Team A', name='Team', shared=True),
                                   Param(-50, '2026-11-15', name='Sheet Issue Date'),
                                   Param(-100, 'A-101', name='Sheet Number')]
                self.additional = additional

            def get_Parameter(self, bip):
                if isinstance(bip, str) and bip == 'shared-guid':
                    return self.Parameters[1]
                if hasattr(bip, 'Name'):
                    return next(p for p in self.Parameters if p.Definition.Name == bip.Name)
                if bip == -50:
                    return self.Parameters[2]
                if bip == -100:
                    return self.Parameters[3]
                if bip == -101:
                    return Param(-101, self.Name, name='Sheet Name')
                return Param(-20, 1 if bip == -3 else 'OA')

            def GetCurrentRevision(self):
                return Id(5)

            def GetRevisionNumberOnSheet(self, rid):
                return '01'

            def GetAdditionalRevisionIds(self):
                return [Id(v) for v in self.additional]

            def GetAllRevisionIds(self):
                return [Id(5)]

            def GetAllPlacedViews(self):
                return NS(Count=2)

        class Revision:
            SequenceNumber, RevisionDate, Description, Issued = 1, '2026-11-15', 'Issue', True
            IssuedTo, IssuedBy = 'Client', None  # None: Revit gives no text, the row says ''

            def __init__(self):
                self.Id = Id(5)

            @property
            def RevisionNumber(self):
                raise InvalidOperation('per sheet')

        class TitleBlock:
            def __init__(self):
                self.OwnerViewId, self.Id = Id(101), Id(701)

            def GetTypeId(self):
                return Id(70)

            def get_Parameter(self, bip):
                return Param(-30, 841 if bip == -1 else 594)

        class Schedule:
            def __init__(self, owner, revision=False):
                self.OwnerViewId, self.IsTitleblockRevisionSchedule = Id(owner), revision
                self.ScheduleId = Id(401 if revision else 400)

        class Viewport:
            def __init__(self, sheet_id, view_id):
                self.SheetId, self.ViewId = Id(sheet_id), Id(view_id)

        class Symbol:
            def __init__(self):
                self.Id, self.FamilyName, self.Name = Id(70), 'Office', 'A1'

        class Collection:
            def __init__(self, cid, name):
                self.Id, self.Name = Id(cid), name

        class SavedSet:
            Name = 'Issue'
            Views = [Sheet(101, 10, [])]

        data = {Sheet: [Sheet(101, 10, []), Sheet(202, 20, [5])], Revision: [Revision()],
                TitleBlock: [TitleBlock()], Schedule: [Schedule(101), Schedule(101, True)],
                Viewport: [Viewport(101, 900), Viewport(202, 900),
                           Viewport(101, 901), Viewport(202, 902)], Symbol: [Symbol()],
                Collection: [Collection(10, 'Tower A'), Collection(20, 'Tower B')], SavedSet: [SavedSet()]}
        calls = []

        class Collector:
            def __init__(self, doc):
                pass

            def OfClass(self, cls):
                calls.append(cls)
                self.rows = data[cls]
                return self

            def OfCategory(self, category):
                return self

            def WhereElementIsNotElementType(self):
                self.OfClass(TitleBlock)
                return self

            def WhereElementIsElementType(self):
                self.OfClass(Symbol)
                return self

            def __iter__(self):
                return iter(self.rows)

        db = ModuleType('Autodesk.Revit.DB')
        db.ViewSheet, db.Revision, db.ScheduleSheetInstance = Sheet, Revision, Schedule
        db.Viewport = Viewport
        db.SheetCollection, db.ViewSheetSet, db.FilteredElementCollector = Collection, SavedSet, Collector
        db.BuiltInCategory = NS(OST_TitleBlocks='titleblocks')
        bips = ('SHEET_WIDTH', 'SHEET_HEIGHT', 'SHEET_SCHEDULED', 'SHEET_DRAWN_BY', 'SHEET_CHECKED_BY', 'SHEET_APPROVED_BY', 'SHEET_DESIGNED_BY', 'SHEET_ISSUE_DATE')
        db.BuiltInParameter = NS(**dict((key, -index-1) for index, key in enumerate(bips)))
        db.BuiltInParameter.SHEET_ISSUE_DATE = -50
        db.BuiltInParameter.SHEET_NUMBER, db.BuiltInParameter.SHEET_NAME = -100, -101
        # Capability checking is on the class, as for CLR properties.
        Sheet.SheetCollectionId = None
        revit = ModuleType('Autodesk.Revit')
        revit.DB = db
        exceptions = ModuleType('Autodesk.Revit.Exceptions')
        exceptions.InvalidOperationException = InvalidOperation
        csv = ModuleType('bec_sheet_csv')
        formatted = []
        def format_value(p):
            if p:
                formatted.append(p.Id.Value)
            return str(p.value) if p else ''
        csv.param_value_string = format_value
        system = ModuleType('System')
        system.Guid = lambda value: value
        system.Enum = NS(ToObject=lambda kind, value: value)
        modules = {'Autodesk': ModuleType('Autodesk'), 'Autodesk.Revit': revit,
                   'Autodesk.Revit.DB': db, 'Autodesk.Revit.Exceptions': exceptions, 'bec_sheet_csv': csv,
                   'System': system}
        path = os.path.join(ROOT, 'Bainona-EG.extension', 'lib', 'bainona', 'sheet_data.py')
        spec = importlib.util.spec_from_file_location('sheet_data_offline_fixture', path)
        adapter = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, modules):
            spec.loader.exec_module(adapter)
            elements = {sheet.Id.Value: sheet for sheet in data[Sheet]}
            elements.update({70: data[Symbol][0],
                             10: NS(GetDefinition=lambda: NS(Name='Discipline')),
                             400: NS(Name='Schedule'), 900: NS(Name='Shared legend'),
                             901: NS(Name='Plan 1'), 902: NS(Name='Plan 2')})
            doc = NS(Title='Test', PathName='model.rvt',
                     GetElement=lambda eid: elements.get(eid.Value))
            with mock.patch('bainona.ids.make_id', side_effect=Id):
                result = adapter.collect_snapshot(doc)
                self.assertEqual(formatted.count(10), 2)
                self.assertNotIn(99, formatted)
                self.assertNotIn(-50, formatted)
                self.assertNotIn(-100, formatted)
                chosen = adapter.collect_snapshot(doc, ['guid:shared-guid', 'builtin:-50'])
                self.assertEqual(chosen['rows'][0]['params']['guid:shared-guid'], 'Team A')
                self.assertEqual(chosen['rows'][0]['params']['builtin:-50'], '2026-11-15')
                self.assertNotIn('builtin:-100', [p['key'] for p in chosen['parameters']])
                self.assertTrue(all(p['group'] in ('Project parameters', 'Revit parameters') for p in chosen['parameters']))
                values = adapter.load_parameter_values(doc, [101, 202], ['guid:shared-guid', 'builtin:-50'])
                self.assertEqual(values, {101: {'guid:shared-guid': 'Team A', 'builtin:-50': '2026-11-15'},
                                          202: {'guid:shared-guid': 'Team A', 'builtin:-50': '2026-11-15'}})
        self.assertEqual(len(result['rows']), 2)
        self.assertEqual([r['number'] for r in result['rows']], ['A-101', 'A-101'])
        a, b = result['rows']
        self.assertEqual((a['id'], b['id']), (101, 202))
        self.assertEqual((a['collection'], b['collection']), ('Tower A', 'Tower B'))
        self.assertEqual((a['collection_id'], b['collection_id']), (10, 20))
        self.assertEqual(result['edit_keys'], {'number': 'builtin:-100', 'name': 'builtin:-101',
                                               'title_block': 'title_block_type'})
        self.assertEqual(result['title_block_types'], [{'id': 70, 'label': 'Office : A1'}])
        self.assertEqual(a['title_blocks'][0]['id'], 701)
        self.assertEqual(a['title_blocks'][0]['type_id'], 70)
        legend = next(item for item in a['placed_contents'] if item['id'] == 900)
        self.assertEqual(legend['sheet_ids'], [101, 202])
        schedule = next(item for item in a['placed_contents'] if item['id'] == 400)
        self.assertEqual(schedule['kind'], 'Schedule')
        self.assertEqual(schedule['sheet_ids'], [101])
        self.assertEqual(a['size'], 'A1 Landscape')
        self.assertEqual(a['schedules'], 1)
        self.assertEqual(a['views'], 2)
        self.assertEqual(a['cloud_revisions'], [5])
        self.assertEqual(b['cloud_revisions'], [])
        self.assertEqual(a['current_revision'], '01')
        self.assertEqual(result['revisions'][0]['number'], 'Seq 1')
        self.assertEqual(result['revisions'][0]['issued_to'], 'Client')
        self.assertEqual(result['revisions'][0]['issued_by'], '')
        self.assertEqual(result['sets'], {'Issue': {101}})
        self.assertEqual(a['params']['parameter:10'], 'Architecture')
        self.assertNotIn('guid:shared-guid', a['params'])
        self.assertEqual(len(set(p['label'] for p in result['parameters'])), 3)
        self.assertTrue(any(p['readonly'] for p in result['parameters']))
        self.assertEqual(calls.count(TitleBlock), 2)
        self.assertEqual(calls.count(Symbol), 2)
        self.assertEqual(calls.count(Viewport), 2)
        self.assertEqual(calls.count(Schedule), 2)
        self.assertEqual(calls.count(Sheet), 2)
        self.assertGreaterEqual(result['timings']['total_ms'], 0)
        # Older APIs expose neither the class nor the property.
        del db.SheetCollection
        del Sheet.SheetCollectionId
        with mock.patch.dict(sys.modules, modules):
            with mock.patch('bainona.ids.make_id', side_effect=Id):
                older = adapter.collect_snapshot(doc)
        self.assertFalse(older['has_collections'])
        self.assertEqual([r['collection'] for r in older['rows']], ['', ''])


if __name__ == '__main__':
    unittest.main()
