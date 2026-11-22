#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Detached UI decisions, plus real WPF editor/template checks when available."""
import ast
import os
import subprocess
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_data_link_values import row, spec, values
from bainona import data_link_logic as logic
import run_checks

TOOL = os.path.join(run_checks.ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Parameters.panel', 'col1.stack', 'Data Link.pushbutton')


def detached_window_class():
    with open(os.path.join(TOOL, 'dl_window.py'), encoding='utf-8') as stream:
        tree = ast.parse(stream.read())
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef))
    cls.bases = [ast.Name(id='object', ctx=ast.Load())]
    module = ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[]))
    namespace = dict(values=values, logic=logic, Visibility=NS(Visible='visible', Collapsed='collapsed'),
                     DataGridEditAction=NS(Commit='commit'),
                     DataGridEditingUnit=NS(Cell='cell', Row='row'),
                     Key=NS(Escape='escape'))
    exec(compile(module, 'detached_dl_window', 'exec'), namespace)
    return namespace['DataLinkWindow']


class EditingTests(unittest.TestCase):
    def setUp(self):
        cls = detached_window_class()
        self.window = w = cls.__new__(cls)
        self.col = 'builtin:-100|instance'
        self.rows, self.specs = [row()], [spec()]
        w._staged = values.StagedEdits(self.rows, self.specs)
        w._editor, w._committing = None, False
        w._rows, w._specs, w._fields = self.rows, self.specs, list(logic.FIXED_FIELDS) + [self.col]
        w._ready, w._syncing = True, False
        w._busy = w._pending = w._unresolved = False
        w._scope, w._mode, w._checked, w._columns = 'model', 'instances', {'-1'}, [self.col]
        w._update_controls, w._paint_edits = Mock(), Mock()
        w.handler = NS(submit=Mock())
        w.UI_elements_grid = NS(CommitEdit=Mock(return_value=True), CancelEdit=Mock())
        w.UI_profile_prompt = NS(Visibility='collapsed')
        w.UI_profiles = NS(SelectedIndex=0)
        w.UI_profile_name = NS(Visibility='visible')
        w.UI_prompt_label, w.UI_prompt_confirm = NS(), NS()

    def stage(self):
        self.window._staged.stage('u1', self.col, 'new')

    def test_commit_captures_text_cancel_keeps_previous_staging(self):
        w = self.window
        w._editor = ('u1', self.col, NS(Text='باب 001'))
        w.UIe_end_edit(None, NS(EditAction='commit'))
        self.assertEqual(w._staged.edits[('u1', self.col)]['value'], 'باب 001')
        w._editor = ('u1', self.col, NS(Text='cancel this'))
        w.UIe_end_edit(None, NS(EditAction='cancel'))
        self.assertEqual(w._staged.edits[('u1', self.col)]['value'], 'باب 001')
        args = NS(Key='escape', Handled=False)
        w.UIe_key(None, args)
        w.UI_elements_grid.CancelEdit.assert_called_once_with('cell')
        self.assertTrue(args.Handled)

    def test_every_reload_request_commits_active_cell_then_blocks_staging(self):
        w = self.window
        self.stage()
        w._editor = ('u1', self.col, NS(Text='new'))
        for action in ('load', 'discover'):
            w._request(action)
        self.assertFalse(w.handler.submit.called)
        self.assertEqual(w.UI_elements_grid.CommitEdit.call_count, 4)
        self.assertIn('Apply or clear', w._message)

    def test_scope_category_profile_columns_are_blocked(self):
        w = self.window
        self.stage()
        for value in ('model', 'view', 'selection', 'rows_instances', 'rows_types'):
            setattr(w, 'UI_' + (value if value.startswith('rows') else 'scope_' + value), NS(IsChecked=False))
        w.UIe_scope(None, None)
        self.assertEqual((w._scope, w._mode), ('model', 'instances'))
        box = NS(IsChecked=False, Tag='-1')
        w.UIe_category_tick(box, None)
        self.assertTrue(box.IsChecked)
        w.UIe_profile_load(w.UI_profiles, None)
        self.assertEqual(w.UI_profiles.SelectedIndex, -1)
        w.UIe_columns(None, None)
        self.assertFalse(w.handler.submit.called)

    def test_apply_only_sends_valid_immutable_payload_and_no_api(self):
        w = self.window
        w.UIe_apply(None, None)
        self.assertFalse(w.handler.submit.called)
        self.stage()
        w.UIe_apply(None, None)
        request = w.handler.submit.call_args.args[0]
        self.assertEqual(request[0], 'apply')
        self.assertIsInstance(request[1], tuple)
        w.handler.submit.reset_mock()
        w._staged.problems[('u1', self.col)] = 'problem'
        w.UIe_apply(None, None)
        self.assertFalse(w.handler.submit.called)

    def test_clear_and_close_require_inline_discard_confirmation(self):
        w = self.window
        self.stage()
        w.UIe_clear(None, None)
        self.assertTrue(w._staged.edits)
        self.assertEqual(w._prompt_action, 'clear')
        self.assertEqual(w.UI_profile_prompt.Visibility, 'visible')
        w.UIe_prompt_cancel(None, None)
        self.assertTrue(w._staged.edits)
        args = NS(Cancel=False)
        w._allow_close = False
        w.UIe_closing(None, args)
        self.assertTrue(args.Cancel)
        self.assertEqual(w._prompt_action, 'close')
        w.Close = Mock()
        w.UIe_prompt_confirm(None, None)
        self.assertFalse(w._staged.edits)
        w.Close.assert_called_once()

    def test_begin_edit_rejects_absent_readonly_and_fixed_cells(self):
        w = self.window
        w._row_by_id = {'u1': self.rows[0]}
        w._grid_keys = {'col': self.col, 'fixed': 'element_id'}
        args = NS(Row=NS(Item={'Key': 'u1'}), Column='col', Cancel=False)
        w.UIe_begin_edit(None, args)
        self.assertFalse(args.Cancel)
        self.rows[0]['cells'][self.col]['editable'] = False
        w.UIe_begin_edit(None, args)
        self.assertTrue(args.Cancel)
        args.Column = 'fixed'
        w.UIe_begin_edit(None, args)
        self.assertTrue(args.Cancel)

    def test_apply_refresh_preserves_failed_edits_and_removes_committed(self):
        w = self.window
        self.stage()
        w._set_rows = Mock()
        report = dict(cells=[dict(unique_id='u1', column_id=self.col, status='rolled_back', reason='Read-back mismatch')], unresolved=False)
        w._receive_apply(dict(message='0 committed', report=report, rows=self.rows, choices={}, dropdowns=[]))
        self.assertIn(('u1', self.col), w._staged.problems)
        report['cells'][0]['status'] = 'committed'
        w._receive_apply(dict(message='1 committed', report=report, rows=[row(display='new', raw='new')], choices={}, dropdowns=[]))
        self.assertFalse(w._staged.edits)

    def test_pending_apply_does_not_read_or_refresh_detached_rows(self):
        w = self.window
        self.stage()
        w._set_rows = Mock()
        w._receive_apply(dict(message='unresolved', report=dict(unresolved=True)))
        self.assertTrue(w._unresolved)
        self.assertTrue(w._staged.edits)
        self.assertFalse(w._set_rows.called)

    def test_real_wpf_templates_and_text_dropdown_editors(self):
        powershell = run_checks.find_wpf_powershell()
        if not powershell:
            self.skipTest('No PowerShell/WPF')
        with open(os.path.join(run_checks.ROOT, 'dev-scripts', 'test_data_link_wpf.ps1'), encoding='utf-8') as stream:
            source = stream.read()
        source = source.replace("$repo = Split-Path -Parent $PSScriptRoot",
                                "$repo = '" + run_checks.ROOT.replace("'", "''") + "'")
        source = source.replace("$row.S4 = if ($i % 3 -eq 0) { 'absent' } elseif ($i % 3 -eq 1) { 'readonly' } else { 'value' }",
                                "$row.S4 = @('absent','readonly','value','staged','problem')[$i % 5]")
        source = source.replace("$window.FindName('UI_project').Text = 'Offline sample | Data Link P1a'",
                                "$window.FindName('UI_project').Text = 'Offline sample | Data Link P1b'")
        source = source.replace("$window.FindName('UI_status').Text = 'OFFLINE SAMPLE: 20,000 rows | 3 ticked | absent, read-only and text cells'",
                                "$window.FindName('UI_status').Text = 'OFFLINE SAMPLE: 20,000 rows | 2 cells staged | staged tint and problem border'")
        with open(os.path.join(TOOL, 'dl_window.py'), encoding='utf-8') as stream:
            tree = ast.parse(stream.read())
        template = next(node.value.func.value.value for node in ast.walk(tree)
                        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'editor_markup' for t in node.targets))
        text_xml = template.format('TextBox', 4, '').replace("'", "''")
        combo_xml = template.format('ComboBox', 4, ' IsEditable="True" IsTextSearchEnabled="False"').replace("'", "''")
        extra = r'''
        function Find-Editor($node) {
            if ($node -is [Windows.Controls.TextBox] -or $node -is [Windows.Controls.ComboBox]) { return ,$node }
            for ($n = 0; $n -lt [Windows.Media.VisualTreeHelper]::GetChildrenCount($node); $n++) {
                $found = Find-Editor ([Windows.Media.VisualTreeHelper]::GetChild($node, $n))
                if ($found) { return ,$found }
            }
        }
        $column.IsReadOnly = $false
        $column.CellEditingTemplate = [Windows.Markup.XamlReader]::Parse('__TEXT__')
        $grid.SelectedIndex = 2
        $grid.CurrentCell = New-Object Windows.Controls.DataGridCellInfo($grid.Items[2], $column)
        [void]$grid.Focus()
        if (-not $grid.BeginEdit()) { throw 'Text cell did not enter edit mode' }
        $window.UpdateLayout()
        $editor = Find-Editor ($column.GetCellContent($grid.Items[2]))
        if (-not ($editor -is [Windows.Controls.TextBox])) { throw 'Missing TextBox editor' }
        $before = $table.Rows[2].C4
        $editor.Text = 'Cancel cell only'
        [void]$grid.CancelEdit([Windows.Controls.DataGridEditingUnit]::Cell)
        [void]$grid.CancelEdit([Windows.Controls.DataGridEditingUnit]::Row)
        if ($table.Rows[2].C4 -ne $before) { throw 'Cancel changed original display' }
        $column.CellEditingTemplate = [Windows.Markup.XamlReader]::Parse('__COMBO__')
        if (-not $grid.BeginEdit()) { throw 'Choice cell did not enter edit mode' }
        $window.UpdateLayout()
        $editor = Find-Editor ($column.GetCellContent($grid.Items[2]))
        if (-not ($editor -is [Windows.Controls.ComboBox])) { throw 'Missing ComboBox editor' }
        $editor.ItemsSource = @('Level 01', 'Auto')
        $editor.Text = 'Auto'
        if ($editor.Text -ne 'Auto') { throw 'Choice name was lost' }
        [void]$grid.CancelEdit([Windows.Controls.DataGridEditingUnit]::Cell)
        [void]$grid.CancelEdit([Windows.Controls.DataGridEditingUnit]::Row)
'''.replace('__TEXT__', text_xml).replace('__COMBO__', combo_xml)
        source = source.replace('        $grid.ScrollIntoView($grid.Items[19999])', extra + '\n        $grid.ScrollIntoView($grid.Items[19999])')
        # No tracked helper script changes: adapt the existing production harness
        # in memory and retain its template/virtualization checks in both themes.
        directory = os.environ.get('DATA_LINK_P1B_PREVIEW_DIR')
        source = source.replace('param([string]$PreviewDir)',
                                "$PreviewDir = '" + (directory or '').replace("'", "''") + "'")
        result = subprocess.run([powershell, '-NoProfile', '-NonInteractive', '-STA', '-Command', source],
                                cwd=run_checks.ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
