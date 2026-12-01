#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export audit regressions using real run/rebuild logic and generated AutoLISP."""
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona import sheet_export
from bainona.autocad_post import build_cleanup_script
from bainona.export_model import ExportJob
from bainona.export_queue import (build_export_rows, group_schedules_rows,
                                  reconcile_file_selection, queue_to_jobs)
from bainona.folder_tree import FolderTreeProfile
from test_sheet_studio_export_ui import Harness, NS, sheet


class ExportFileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = self.temp.name

    def write(self, filename, content):
        path = os.path.join(self.root, filename)
        with open(path, 'wb') as stream:
            stream.write(content)
        return path

    def test_a02_failed_move_restores_old_deliverable_even_after_partial_copy(self):
        for partial in (False, True):
            with self.subTest(partial=partial):
                src = self.write('new.pdf', b'NEW')
                dst = self.write('issued.pdf', b'OLD DELIVERABLE')

                def fail_move(source, target):
                    if partial:
                        self.write('issued.pdf', b'PARTIAL')
                    raise OSError('simulated failed move')

                with mock.patch.object(sheet_export.shutil, 'move', side_effect=fail_move):
                    with self.assertRaises(OSError):
                        sheet_export._safe_move(src, dst)
                with open(dst, 'rb') as stream:
                    self.assertEqual(stream.read(), b'OLD DELIVERABLE')
                self.assertEqual(sorted(os.listdir(self.root)), ['issued.pdf', 'new.pdf'])

    def test_a02_success_removes_backup_and_failed_backup_does_not_touch_old_file(self):
        src, dst = self.write('new.pdf', b'NEW'), self.write('issued.pdf', b'OLD')
        with mock.patch.object(sheet_export.os, 'rename', side_effect=OSError('locked')):
            with self.assertRaises(OSError):
                sheet_export._safe_move(src, dst)
        with open(dst, 'rb') as stream:
            self.assertEqual(stream.read(), b'OLD')
        sheet_export._safe_move(src, dst)
        with open(dst, 'rb') as stream:
            self.assertEqual(stream.read(), b'NEW')
        self.assertEqual(os.listdir(self.root), ['issued.pdf'])

    def collision_run(self, policy, primary_owner, identical=False):
        class Adapter(object):
            def export(adapter, job, staging):
                outputs = [(job.primary_stem + '.dwg', b'PRIMARY')]
                if job.primary_stem == 'A' and not primary_owner:
                    outputs.append(('shared.dwg', b'FIRST'))
                if job.primary_stem == 'B':
                    outputs.append(('A.dwg' if primary_owner else 'shared.dwg',
                                    (b'PRIMARY' if primary_owner else b'FIRST')
                                    if identical else b'OTHER'))
                paths = []
                for name, data in outputs:
                    path = os.path.join(staging, name)
                    with open(path, 'wb') as stream:
                        stream.write(data)
                    paths.append(path)
                return paths

        return sheet_export.run_export(
            [ExportJob('dwg', [1], 'A'), ExportJob('dwg', [2], 'B')],
            self.root, Adapter(), existing_policy=policy)

    def test_a01_companion_never_replaces_another_primary_even_if_identical(self):
        for policy in ('skip', 'overwrite', 'suffix'):
            for identical in (False, True):
                with self.subTest(policy=policy, identical=identical):
                    # Each iteration must represent a fresh run with no disk files.
                    with tempfile.TemporaryDirectory(dir=self.root) as root:
                        original_root, self.root = self.root, root
                        try:
                            manifest = self.collision_run(policy, True, identical)
                            rec = manifest['files'][-1]
                            self.assertEqual(rec['state'], 'failed')
                            self.assertIn('name collides with A.dwg from this run', rec['reason'])
                            with open(os.path.join(root, 'A.dwg'), 'rb') as stream:
                                self.assertEqual(stream.read(), b'PRIMARY')
                            self.assertEqual(manifest['files'][0]['state'], 'exported')
                        finally:
                            self.root = original_root

    def test_a01_different_companions_fail_but_identical_companions_share(self):
        for policy in ('skip', 'overwrite', 'suffix'):
            for identical in (False, True):
                with self.subTest(policy=policy, identical=identical):
                    with tempfile.TemporaryDirectory(dir=self.root) as root:
                        original_root, self.root = self.root, root
                        try:
                            manifest = self.collision_run(policy, False, identical)
                            rec = manifest['files'][-1]
                            self.assertEqual(rec['state'], 'exported' if identical else 'failed')
                            self.assertIn('shared with A' if identical else
                                          'name collides with shared.dwg from this run', rec['reason'])
                            with open(os.path.join(root, 'shared.dwg'), 'rb') as stream:
                                self.assertEqual(stream.read(), b'FIRST')
                        finally:
                            self.root = original_root


class Symbol(str):
    pass


def lisp_read(source):
    """Read just the generated bounds expression, preserving symbols and nil."""
    tokens = iter(re.findall(r'"[^"\\]*(?:\\.[^"\\]*)*"|[()\']|[^\s()\']+',
                             re.sub(r';[^\n]*', '', source)))

    def read(token):
        if token == '(':
            items = []
            for token in tokens:
                if token == ')':
                    return items
                items.append(read(token))
            raise AssertionError('Unclosed generated LISP')
        if token == "'":
            return [Symbol('quote'), read(next(tokens))]
        if token.startswith('"'):
            return token[1:-1]
        try:
            return float(token)
        except ValueError:
            return Symbol(token)

    result = read(next(tokens))
    assert list(tokens) == [], 'Unexpected trailing generated LISP'
    return result


def lisp_eval(expr, env):
    """Tiny test-only evaluator for the actual MTEXT branch, not a bounds port.

    Only forms used by that branch are supported; unknown functions fail loudly.
    AutoLISP 0 is true, and nil is represented by None.
    """
    if isinstance(expr, Symbol):
        return env.get(expr)
    if not isinstance(expr, list):
        return expr
    op, args = expr[0], expr[1:]
    evaluate = lambda value: lisp_eval(value, env)
    truth = lambda value: value is not None and value is not False
    if op == 'quote':
        return args[0]
    if op in ('progn', 'setq'):
        result = None
        for i in range(0, len(args), 2 if op == 'setq' else 1):
            result = evaluate(args[i + 1] if op == 'setq' else args[i])
            if op == 'setq':
                env[args[i]] = result
        return result
    if op == 'if':
        return evaluate(args[1]) if truth(evaluate(args[0])) else (
            evaluate(args[2]) if len(args) > 2 else None)
    if op == 'cond':
        for clause in args:
            if truth(evaluate(clause[0])):
                return lisp_eval([Symbol('progn')] + clause[1:], env)
        return None
    if op in ('and', 'or'):
        return (all(truth(evaluate(a)) for a in args) if op == 'and' else
                any(truth(evaluate(a)) for a in args)) or None
    def equal(first, second, tolerance=0.0):
        if isinstance(first, (list, tuple)) and isinstance(second, (list, tuple)):
            return len(first) == len(second) and all(equal(a, b, tolerance) for a, b in zip(first, second))
        if isinstance(first, (int, float)) and isinstance(second, (int, float)):
            return abs(first - second) <= tolerance
        return first == second
    builtins = {
        'assoc': lambda key, data: next((p for p in data if p[0] == key), None),
        'cdr': lambda pair: None if pair is None else pair[1],
        'car': lambda value: None if value is None else value[0],
        'cadr': lambda value: None if value is None else value[1],
        'caddr': lambda value: None if value is None else value[2],
        'list': lambda *values: list(values), 'null': lambda value: value is None,
        'not': lambda value: not truth(value), 'zerop': lambda value: value == 0,
        'numberp': lambda value: isinstance(value, (int, float)),
        'member': lambda value, values: value in values,
        'equal': equal, '=': lambda a, b: a == b, '<': lambda a, b: a < b,
        '>': lambda a, b: a > b, 'abs': abs,
        '+': lambda a, b: a + b, '-': lambda a, b: a - b, '/': lambda a, b: a / b,
    }
    return builtins[op](*[evaluate(a) for a in args])


class MtextBoundsTests(unittest.TestCase):
    def bounds(self, **values):
        script = build_cleanup_script(os.path.join(ROOT, 'marker.txt'),
                                      {'outside_titleblock': True, 'title_block_rect': [0, 0, 100, 100]})
        start, end = script.index('    ((= etype "MTEXT")'), script.index('    ((= etype "TEXT")')
        entity = {10: [20.0, 110.0, 0.0], 40: 2.5, 41: 30.0, 43: 20.0, 71: 1}
        entity.update((int(key), value) for key, value in values.items())
        ed = [(key, value) for key, value in entity.items() if value is not None]
        return lisp_eval(lisp_read('(cond ' + script[start:end] + ')'),
                         {'ed': ed, 'etype': 'MTEXT', 'T': True})

    def test_a04_multiline_note_crossing_border_is_kept(self):
        self.assertEqual(self.bounds(), [20.0, 90.0, 50.0, 110.0])

    def test_a04_unknown_height_or_width_is_undetermined(self):
        for values in ({'43': None}, {'43': 0}, {'43': -1}, {'41': None}, {'41': 0}):
            with self.subTest(values=values):
                self.assertIsNone(self.bounds(**values))

    def test_a04_rotated_or_unknown_attachment_is_undetermined(self):
        for values in ({'50': 0.3}, {'11': [0.0, 1.0, 0.0]}, {'71': None}):
            with self.subTest(values=values):
                self.assertIsNone(self.bounds(**values))


def schedule(eid, ticked=False):
    return dict(sheet(eid, '', u'جدول 00' + str(eid)), source='view', view_type='Schedule',
                is_schedule=True, sheet_ids=[], ticked=ticked)


class ScheduleQueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ui = Harness(self.temp.name)

    def views(self, ticks=()):
        self.ui.UI_source_views.IsChecked = True
        self.ui.settings['formats'] = ['schedules']
        self.ui._export_views = [schedule(i) for i in (1, 2, 3)]
        self.ui._view_ticks = set('uid-' + str(i) for i in ticks)

    def test_a10_views_combine_only_ticked_schedules_in_visible_order(self):
        self.views((1, 3))
        self.ui._rebuild_export()
        rows = self.ui._export_rows
        self.assertEqual([r.data['member_ids'] for r in rows], [[1, 3]])
        self.assertTrue(rows[0].IsSelected)
        self.assertEqual(queue_to_jobs([dict(r.data, is_selected=r.IsSelected) for r in rows])[0]['member_ids'], [1, 3])

    def test_a10_views_without_ticks_do_not_fabricate_selection(self):
        self.views()
        self.ui._rebuild_export()
        self.assertFalse(any(r.IsSelected for r in self.ui._export_rows))
        self.assertFalse(self.ui.UI_export_button.IsEnabled)

    def test_a10_schedule_file_ticks_are_resolved_before_combining(self):
        self.views()
        self.ui._export_file_ticks = {'uid-1|schedules': False, 'uid-2|schedules': True,
                                      'uid-3|schedules': False}
        self.ui._rebuild_export()
        self.assertEqual(self.ui._export_rows[0].data['member_ids'], [2])
        self.assertTrue(self.ui._export_rows[0].IsSelected)

    def test_a10_source_tick_changes_reconcile_existing_workbook_members(self):
        self.views((1, 3))
        self.ui._rebuild_export()
        self.ui.UIe_export_view_tick(NS(Tag='uid-2', IsChecked=True), None)
        self.assertEqual(self.ui._export_rows[0].data['member_ids'], [1, 2, 3])
        self.ui.UIe_export_view_tick(NS(Tag='uid-1', IsChecked=False), None)
        self.assertEqual(self.ui._export_rows[0].data['member_ids'], [2, 3])
        self.assertTrue(self.ui._export_rows[0].IsSelected)

    def test_a10_workbook_untick_survives_rebuild_and_source_tick_can_reenable_it(self):
        self.views((1, 3))
        self.ui._rebuild_export()
        self.ui.UIe_export_tick(NS(DataContext=self.ui._export_rows[0], IsChecked=False), None)
        self.ui._rebuild_export()
        self.assertFalse(self.ui._export_rows[0].IsSelected)
        self.ui.UIe_export_view_tick(NS(Tag='uid-2', IsChecked=True), None)
        self.assertEqual(self.ui._export_rows[0].data['member_ids'], [2])
        self.assertTrue(self.ui._export_rows[0].IsSelected)

    def placed_schedules(self):
        source = sheet(11, 'A-001', 'Sheet')
        source['placed_contents'] = [{'id': 101, 'label': 'Rooms', 'kind': 'Schedule'}]
        self.ui.set_sheets(source)

    def test_a11_placed_schedules_checkbox_disables_workbook_and_new_key_wins(self):
        self.placed_schedules()
        self.ui.settings['formats'] = ['schedules']
        self.ui.settings['schedules_options'] = {'placed_schedules': False, 'placed_on_sheets': True}
        self.ui._rebuild_export()
        self.assertEqual(self.ui._export_rows, [])

    def test_a11_legacy_key_is_only_a_fallback(self):
        self.placed_schedules()
        self.ui.settings['formats'] = ['schedules']
        for options, count in (({'placed_on_sheets': False}, 0), ({'placed_on_sheets': True}, 1),
                               ({'placed_schedules': True, 'placed_on_sheets': False}, 1)):
            self.ui.settings['schedules_options'] = options
            self.ui._rebuild_export()
            self.assertEqual(len(self.ui._export_rows), count)

    def test_a10_new_placed_workbook_starts_ticked_after_other_formats(self):
        self.placed_schedules()
        self.ui.settings['formats'] = ['pdf']
        self.ui._rebuild_export()
        self.ui.settings['formats'].append('schedules')
        self.ui._rebuild_export()
        self.assertTrue(next(r for r in self.ui._export_rows if r.data['format'] == 'schedules').IsSelected)

    def schedule_rows(self, tree):
        return build_export_rows([schedule(i, True) for i in (1, 2, 3)], ['schedules'],
                                 '{View Name}', {}, self.temp.name, select_sources=False,
                                 folder_tree=tree)

    def test_a12_grouping_preserves_tree_folders_and_uses_one_workbook_per_folder(self):
        tree = FolderTreeProfile(folder_templates=[], format_defaults={'schedules': 'Default'},
                                 source_overrides={'uid-1|schedules': u'01 جداول',
                                                   'uid-2|schedules': '02',
                                                   'uid-3|schedules': u'01 جداول'})
        rows = self.schedule_rows(tree)
        before = [dict(row) for row in rows]
        grouped = group_schedules_rows(rows, self.temp.name, folder_by_format={'schedules': 'Wrong'})
        self.assertEqual([r['folder'] for r in grouped], [u'01 جداول', '02'])
        self.assertEqual([r['member_ids'] for r in grouped], [[1, 3], [2]])
        self.assertEqual(len(set(r['key'] for r in grouped)), 2)
        self.assertEqual(rows, before)

    def test_a12_missing_folder_token_remains_a_blocker_after_grouping(self):
        rows = self.schedule_rows(FolderTreeProfile(folder_templates=[],
                                  format_defaults={'schedules': '{Unknown Folder Token}'},
                                  empty_value_rule='error'))
        self.assertTrue(rows[0]['problems'])
        grouped = group_schedules_rows(rows, self.temp.name)
        self.assertEqual(grouped[0]['_token_problems'], rows[0]['_token_problems'])
        self.assertTrue(grouped[0]['problems'])
        with self.assertRaises(ValueError):
            queue_to_jobs(grouped)

    def test_a12_root_assignment_is_retained(self):
        rows = self.schedule_rows(FolderTreeProfile(folder_templates=[], format_defaults={'schedules': ''}))
        self.assertEqual(group_schedules_rows(rows, self.temp.name)[0]['folder'], '')


if __name__ == '__main__':
    unittest.main(verbosity=2)
