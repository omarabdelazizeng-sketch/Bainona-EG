#!/usr/bin/env python3
"""Exercise CSV/result failure paths without importing the Revit entry point."""
import ast
import csv
import io
import os
import sys
import tempfile
import unittest
from types import ModuleType, SimpleNamespace as NS
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel',
                      'Sheet Studio.pushbutton', 'script.py')
with open(SCRIPT, encoding='utf-8') as stream:
    parsed = ast.parse(stream.read(), SCRIPT)
helpers = ast.Module(body=[node for node in parsed.body if isinstance(node, ast.FunctionDef)
                           and node.name in ('_write_export_csv', '_manifest_result', '_collect_printable_views')], type_ignores=[])
namespace = {'os': os, 'io': io}
exec(compile(helpers, SCRIPT, 'exec'), namespace)
write_csv = namespace['_write_export_csv']
result_state = namespace['_manifest_result']


class ExportDispatchTests(unittest.TestCase):
    def test_lazy_printable_views_excludes_all_schedule_kinds(self):
        class View:
            def __init__(self, vid, name, view_type='FloorPlan', template=False, printable=True):
                self.Id, self.UniqueId, self.Name = vid, 'uid-' + str(vid), name
                self.ViewType, self.IsTemplate, self.CanBePrinted = view_type, template, printable

        class Sheet(View):
            pass

        class Schedule(View):
            pass

        class SheetSet:
            pass

        views = [View(1, 'مخطط'), View(2, 'Not printable', printable=False),
                 View(3, 'Template', template=True), Sheet(4, 'A-101'),
                 Schedule(5, 'Room schedule'), View(6, 'Panel', 'PanelSchedule'),
                 View(7, 'Columns', 'ColumnSchedule')]
        sets = [NS(Name='Tender', Views=[views[0]])]

        class Collector:
            def __init__(self, doc):
                pass

            def OfClass(self, cls):
                return sets if cls is SheetSet else views

        db = NS(View=View, ViewSheet=Sheet, ViewSchedule=Schedule, ViewSheetSet=SheetSet,
                FilteredElementCollector=Collector)
        autodesk = ModuleType('Autodesk')
        revit = ModuleType('Autodesk.Revit')
        revit.DB = db
        ids = ModuleType('bainona.ids')
        ids.id_int = int
        logic = ModuleType('bainona.sheet_studio_logic')
        logic.natural_sort_key = lambda text: text
        snapshot = {'rows': [{'id': 100, 'number': 'A-101',
                              'placed_contents': [{'kind': 'View', 'id': 1}]}],
                    'project_tokens': {'Project Number': '2401'}}
        with mock.patch.dict(sys.modules, {'Autodesk': autodesk, 'Autodesk.Revit': revit,
                                           'bainona.ids': ids, 'bainona.sheet_studio_logic': logic}):
            rows = namespace['_collect_printable_views'](object(), snapshot)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['name'], 'مخطط')
        self.assertEqual(rows[0]['sheet_ids'], [100])
        self.assertEqual(rows[0]['sets'], ['Tender'])
        self.assertEqual(rows[0]['token_values']['Sheet Number'], 'A-101')
        self.assertEqual(rows[0]['token_values']['Project Number'], '2401')

    def test_unicode_csv_quotes_commas_and_newline(self):
        record = {'relative_path': '02 PDF/مخطط, "الأول".pdf', 'state': 'failed',
                  'size_bytes': None, 'duration_s': 3.25, 'reason': 'السطر الأول\nالسطر الثاني'}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, '_bainona', 'export.csv')
            write_csv(path, {'files': [record]})
            with open(path, 'rb') as stream:
                content = stream.read()
                self.assertTrue(content.startswith(b'\xef\xbb\xbf'))
                self.assertEqual(content.count(b'\xef\xbb\xbf'), 1)
            with open(path, encoding='utf-8-sig', newline='') as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(rows[0]['file'], record['relative_path'])
            self.assertEqual(rows[0]['reason'], record['reason'])
            self.assertEqual(rows[0]['seconds'], '3.25')

    def test_group_members_share_primary_status_and_companions(self):
        files = [{'job_id': 'pdf', 'is_primary': True, 'state': 'exported',
                  'relative_path': '02 PDF/Combined.pdf', 'duration_s': 6.2},
                 {'job_id': 'dwg', 'is_primary': True, 'state': 'exported',
                  'relative_path': '01 CAD/مخطط.dwg', 'duration_s': 4},
                 {'job_id': 'dwg', 'is_primary': False, 'state': 'exported',
                  'relative_path': '01 CAD/xref.dwg', 'duration_s': 4},
                 {'job_id': 'skip', 'is_primary': True, 'state': 'skipped',
                  'relative_path': '02 PDF/Later.pdf', 'reason': 'Cancelled by user'}]
        result, report = result_state({'files': files}, {'pdf': ['a|pdf', 'b|pdf'],
                                                         'dwg': ['a|dwg'], 'skip': ['c|pdf']}, 'C:/Exports')
        self.assertEqual(result['a|pdf'], result['b|pdf'])
        self.assertEqual(result['a|dwg']['companion_count'], 1)
        self.assertEqual(result['c|pdf']['reason'], 'Cancelled by user')
        self.assertEqual(report['summary'], '2 files exported (+1 companion files), 0 failed, 1 skipped')
        self.assertEqual(result['a|dwg']['xref_count'], 1)
        self.assertEqual(result['a|dwg']['other_companion_count'], 0)

    def test_preflight_planned_records_are_reported_failed(self):
        result, report = result_state({'files': [{'job_id': 'p', 'is_primary': True,
                                                 'state': 'planned'}],
                                       'errors': ['Full path collision.']}, {'p': ['a|pdf']}, 'C:/Out')
        self.assertEqual(result['a|pdf']['state'], 'failed')
        self.assertEqual(result['a|pdf']['reason'], 'Full path collision.')
        self.assertEqual(report['summary'], '0 files exported (+0 companion files), 1 failed, 0 skipped')

    def test_csv_has_exactly_one_bom_with_ironpython_repeated_sig_write_behavior(self):
        real_open = io.open
        def iron_open(path, mode, encoding, **kwargs):
            stream = real_open(path, mode, encoding='utf-8', **kwargs)
            if encoding != 'utf-8-sig':
                return stream
            class SigWriter:
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    stream.close()
                def write(self, value):
                    return stream.write('\ufeff' + value)
            return SigWriter()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'export.csv')
            with mock.patch.object(io, 'open', side_effect=iron_open):
                write_csv(path, {'files': [{'relative_path': 'one.pdf'}, {'relative_path': 'two.pdf'}]})
            with open(path, 'rb') as stream:
                data = stream.read()
            self.assertTrue(data.startswith(b'\xef\xbb\xbf'))
            self.assertEqual(data.count(b'\xef\xbb\xbf'), 1)

    def test_summary_counts_primaries_and_splits_xrefs_from_other_companions(self):
        files, jobs = [], {}
        for i in range(4):
            job = str(i)
            jobs[job] = [job + '|pdf']
            files.append({'job_id': job, 'is_primary': True, 'state': 'exported'})
        for i in range(14):
            files.append({'job_id': '0', 'is_primary': False, 'state': 'exported',
                          'relative_path': str(i) + ('.DWG' if i < 2 else '.png')})
        result, report = result_state({'files': files}, jobs, 'C:/Out')
        self.assertEqual(report['summary'], '4 files exported (+14 companion files), 0 failed, 0 skipped')
        self.assertEqual(result['0|pdf']['xref_count'], 2)
        self.assertEqual(result['0|pdf']['other_companion_count'], 12)

    def test_progress_size_and_duration_format(self):
        path = os.path.join(os.path.dirname(SCRIPT), 'ss_progress.py')
        with open(path, encoding='utf-8') as stream:
            tree = ast.parse(stream.read(), path)
        helper = ast.Module(body=[node for node in tree.body if isinstance(node, ast.FunctionDef)
                                 and node.name == '_size_time'], type_ignores=[])
        scope = {}
        exec(compile(helper, path, 'exec'), scope)
        self.assertEqual(scope['_size_time'](655 * 1024, 5), '655 KB · 5.0 s')
        self.assertEqual(scope['_size_time'](None, 0), '0.0 s')

    def test_failed_companion_does_not_show_success_for_primary(self):
        result, report = result_state({'files': [
            {'job_id': 'd', 'is_primary': True, 'state': 'exported'},
            {'job_id': 'd', 'is_primary': False, 'state': 'failed', 'reason': 'File in use'}]},
            {'d': ['a|dwg']}, 'C:/Out')
        self.assertEqual(result['a|dwg']['state'], 'failed')
        self.assertIn('File in use', result['a|dwg']['reason'])
        self.assertFalse(report['unresolved'])

    def test_preview_signature_is_attached_to_all_group_member_results(self):
        result, report = result_state({'files': [{'job_id': 'group:C01|pdf', 'is_primary': True,
                                                  'state': 'exported', 'relative_path': 'C01 (2).pdf'}]},
                                      {'group:C01|pdf': ['uid-1|pdf', 'uid-2|pdf', 'group:C01|pdf']},
                                      'C:/Out', {'group:C01|pdf': 'stable-before-suffix'})
        self.assertEqual(set(result), {'uid-1|pdf', 'uid-2|pdf', 'group:C01|pdf'})
        self.assertTrue(all(row['preview_signature'] == 'stable-before-suffix' for row in result.values()))


if __name__ == '__main__':
    unittest.main(verbosity=2)
