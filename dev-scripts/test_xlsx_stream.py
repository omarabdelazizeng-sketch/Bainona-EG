#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Streaming XLSX parity, generator, ZIP fallback and resource regression tests."""
from __future__ import print_function

import io
import os
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

sys.dont_write_bytecode = True
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bainona.xlsx_core as core


def assert_reader_parity(case, path):
    legacy = core.read_workbook(path)
    case.assertEqual(set(core.read_sheet_names(path)), set(legacy))
    for name, rows in legacy.items():
        case.assertEqual(list(core.iter_sheet_rows(path, name)), rows, (path, name))
    expected_meta = dict(row[:2] for row in legacy.get('_meta', [])[1:] if len(row) >= 2)
    case.assertEqual(core.read_meta(path), expected_meta)


def xml_signature(elem):
    # Ignore formatting whitespace, but retain all cell/formula/name text.
    text = elem.text if elem.tag.rsplit('}', 1)[-1] in ('t', 'v', 'formula1', 'definedName') else None
    return (elem.tag, sorted(elem.attrib.items()), text,
            [xml_signature(child) for child in elem])


class FixtureParityMixin(object):
    def tearDown(self):
        try:
            for name in os.listdir(self.test_dir):
                if name.endswith('.xlsx'):
                    assert_reader_parity(self, os.path.join(self.test_dir, name))
        finally:
            super(FixtureParityMixin, self).tearDown()


class StreamingTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix='bainona-xlsx-stream-')

    def tearDown(self):
        shutil.rmtree(self.test_dir)

    def path(self, name):
        return os.path.join(self.test_dir, name)

    def test_existing_fixtures_unchanged(self):
        # Reuse every workbook created by the three unchanged suites before
        # their tearDown removes it, including hand-crafted Excel re-saves.
        import test_xlsx_core
        import test_sheet_xlsx
        import test_schedule_xlsx
        suite = unittest.TestSuite()
        for cls in (test_xlsx_core.WriterAndRoundtripTests,
                    test_xlsx_core.ExcelResavedSharedStringsReaderTests,
                    test_sheet_xlsx.SheetXlsxTests,
                    test_schedule_xlsx.ScheduleXlsxTests):
            parity_class = type('Parity' + cls.__name__, (FixtureParityMixin, cls), {})
            suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(parity_class))
        result = unittest.TestResult()
        suite.run(result)
        self.assertEqual(result.errors + result.failures, [])
        self.assertGreaterEqual(result.testsRun, 20)

    def test_all_writer_features_match_legacy_xml(self):
        rows = [[u'001', u'مخطط الغرف', None, True, 42, 12.5], [],
                [u' leading ', u'line\n\tbreak', u'<>&"\'\x00', False],
                [u'9007199254740993', u'2026-11-21', u'=literal', u'1E10']]
        specs = [dict(name='Doors:/', headers=['ID', 'Name', 'Empty', 'Bool', 'Int', 'Float'],
                      rows=rows, column_widths={0: 15, 1: 32}, read_only_cols=[0, 4],
                      validations={1: [u'مكتب', 'Lobby'], 2: ['Yes']},
                      hidden_rows=[1], bold_rows=[2], bold_style='plain',
                      cell_styles={(3, 0): 5}, merges=[(2, 1, 1, 2), 'A5:B5'], freeze_rows=2),
                 dict(name='doors:/', rows=[[], ['0002', 3]], hidden=True, freeze_header=False),
                 dict(rows=[], ignored_option='legacy ignores extra dict keys')]
        meta = dict(model_id='model-001', export_time='2026-11-21T00:00:00Z', User=u'عمر')
        old, new = self.path('old.xlsx'), self.path('new.xlsx')
        core.write_workbook(old, specs, meta)
        generated = [dict(spec, rows=(row for row in spec['rows'])) for spec in specs]
        core.write_workbook_streaming(new, generated, meta)
        with zipfile.ZipFile(old) as a, zipfile.ZipFile(new) as b:
            self.assertEqual(a.namelist(), b.namelist())
            for name in a.namelist():
                self.assertEqual(xml_signature(ET.fromstring(a.read(name))),
                                 xml_signature(ET.fromstring(b.read(name))), name)
        self.assertEqual(core.validate_xlsx_structure(new), (True, []))
        self.assertEqual(core.read_workbook(old), core.read_workbook(new))
        assert_reader_parity(self, new)
        self.assertEqual(core.read_sheet_names(new), ['Doors__', 'doors__ (2)', 'Sheet', '_lookups', '_meta'])

    def test_single_use_rows_and_column_cache(self):
        consumed = []

        def rows():
            for index in range(300):
                consumed.append(index)
                yield [u'001'] * 28

        spec = core.WorksheetSpec('Wide')
        spec.rows = rows()
        original = core.col_to_letter
        calls = []

        def counted(index):
            calls.append(index)
            return original(index)

        core.col_to_letter = counted
        try:
            core.write_workbook_streaming(self.path('wide.xlsx'), [spec])
        finally:
            core.col_to_letter = original
        self.assertEqual(len(calls), 28)
        self.assertEqual(consumed, list(range(300)))
        self.assertEqual(len(list(core.iter_sheet_rows(self.path('wide.xlsx'), 'Wide'))), 300)

    def test_string_cache_is_bounded_and_legacy_escaping_matches(self):
        cache = {}
        for index in range(5000):
            value = u' unique <&> {0} '.format(index)
            self.assertEqual(core._streaming_t_element(value, cache), core.format_t_element(value))
        self.assertEqual(len(cache), 4096)
        long_value = u'x' * 10000
        core._streaming_t_element(long_value, cache)
        self.assertNotIn(long_value, cache)

    def test_fallback_temp_files_and_cleanup_on_failure(self):
        real_zip, real_mkstemp = zipfile.ZipFile, tempfile.mkstemp
        paths, added = [], []

        class LegacyZip(object):
            def __init__(self, *args, **kwargs):
                self.archive = real_zip(*args, **kwargs)

            def open(self, *args, **kwargs):
                raise TypeError('Python 2 open has no force_zip64')

            def writestr(self, *args):
                self.archive.writestr(*args)

            def write(self, path, name):
                added.append((path, name))
                self.archive.write(path, name)

            def close(self):
                self.archive.close()

        def scratch(*args, **kwargs):
            kwargs['dir'] = self.test_dir
            descriptor, path = real_mkstemp(*args, **kwargs)
            paths.append(path)
            return descriptor, path

        def broken():
            yield ['first']
            raise ValueError('row producer failed')

        zipfile.ZipFile, tempfile.mkstemp = LegacyZip, scratch
        try:
            core.write_workbook_streaming(self.path('fallback.xlsx'),
                                          [dict(name='Data', rows=iter([['001', u'عربي']]))], {})
            with self.assertRaises(ValueError):
                core.write_workbook_streaming(self.path('failed.xlsx'), [dict(rows=broken())])
        finally:
            zipfile.ZipFile, tempfile.mkstemp = real_zip, real_mkstemp
        self.assertEqual(len(added), 2)  # Data and _meta, never the failed sheet.
        self.assertEqual(len(paths), 3)
        self.assertTrue(all(not os.path.exists(path) for path in paths))
        assert_reader_parity(self, self.path('fallback.xlsx'))
        os.remove(self.path('failed.xlsx'))  # The failing writer released its ZIP.

    def test_sparse_shared_rich_boolean_formula_error_and_empty_rows(self):
        path = self.path('resaved.xlsx')
        core.write_workbook(path, [core.WorksheetSpec('Data')])
        with zipfile.ZipFile(path) as archive:
            parts = dict((name, archive.read(name)) for name in archive.namelist())
        parts['xl/sharedStrings.xml'] = (u'<sst xmlns="{0}"><si><r><t>غرفة </t></r>'
            u'<r><t>001</t></r></si><si><t>0007</t></si></sst>').format(core.NS_SPREADSHEET).encode('utf-8')
        parts['xl/worksheets/sheet1.xml'] = (u'<worksheet xmlns="{0}"><sheetData>'
            u'<row r="2"><c r="C2" t="s"><v>0</v></c><c r="A2" t="s"><v>1</v></c></row>'
            u'<row r="3"/><row r="5"><c r="A5" t="b"><v>1</v></c>'
            u'<c r="B5" t="b"><v>0</v></c><c r="C5"><f>1+2</f><v>3</v></c>'
            u'<c r="D5"><f>1+2</f></c><c r="F5" t="e"><v>#DIV/0!</v></c></row>'
            u'<row><c t="s"><v>99</v></c><c t="s"><v>invalid</v></c>'
            u'<c t="inlineStr"><is><r><t>Rich </t></r><r><t>Text</t></r></is></c></row>'
            u'<row r="8"/></sheetData><mergeCells count="1"><mergeCell ref="A2:B2"/>'
            u'</mergeCells></worksheet>').format(core.NS_SPREADSHEET).encode('utf-8')
        # Root-prefixed relationship target is an existing reader regression case.
        parts['xl/_rels/workbook.xml.rels'] = parts['xl/_rels/workbook.xml.rels'].replace(
            b'Target="worksheets/', b'Target="/xl/worksheets/')
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, payload in parts.items():
                archive.writestr(name, payload)
        assert_reader_parity(self, path)
        rows = list(core.iter_sheet_rows(path, 'Data'))
        self.assertEqual(rows[0], [])
        self.assertEqual(rows[1], [u'0007', u'', u'غرفة 001'])
        self.assertEqual(rows[4], ['TRUE', 'FALSE', '3', '', '', '#DIV/0!'])
        self.assertEqual(rows[5][-1], 'Rich Text')
        self.assertEqual(rows[7], [])

    def test_reader_does_not_use_legacy_hotspots_or_read_other_sheets(self):
        path = self.path('selected.xlsx')
        core.write_workbook_streaming(path, [dict(name='Wanted', rows=iter([['001']])),
                                            dict(name='Other', rows=iter([['other']]))], {})
        originals = (core._local_tag, core.split_cell_ref, core.read_workbook,
                     zipfile.ZipFile.read, zipfile.ZipFile.open)

        def forbidden(*args, **kwargs):
            raise AssertionError('Legacy whole-part reader/hotspot used')

        def selected_only(archive, name, *args, **kwargs):
            self.assertNotEqual(name, 'xl/worksheets/sheet2.xml')
            return originals[4](archive, name, *args, **kwargs)

        core._local_tag = core.split_cell_ref = core.read_workbook = zipfile.ZipFile.read = forbidden
        zipfile.ZipFile.open = selected_only
        try:
            self.assertEqual(list(core.iter_sheet_rows(path, 'Wanted')), [['001']])
            self.assertEqual(core.read_meta(path)['schema_version'], '1')
        finally:
            (core._local_tag, core.split_cell_ref, core.read_workbook,
             zipfile.ZipFile.read, zipfile.ZipFile.open) = originals

    def test_reordered_and_duplicate_rows_match_legacy(self):
        path = self.path('reordered.xlsx')
        core.write_workbook_streaming(path, [dict(name='Data')])
        with zipfile.ZipFile(path) as archive:
            parts = dict((name, archive.read(name)) for name in archive.namelist())
        parts['xl/worksheets/sheet1.xml'] = (u'<worksheet xmlns="{0}"><sheetData>'
            u'<row r="3"><c r="A3"><v>1</v></c><c r="B3"><v>2</v></c></row>'
            u'<row r="1"><c r="C1"><v>3</v></c></row>'
            u'<row r="3"><c r="B3"><v>4</v></c></row><row/>'
            u'</sheetData></worksheet>').format(core.NS_SPREADSHEET).encode('utf-8')
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, value in parts.items():
                archive.writestr(name, value)
        assert_reader_parity(self, path)
        self.assertEqual(list(core.iter_sheet_rows(path, 'Data')),
                         [['', '', '3'], [], ['1', '4'], []])

    def test_finished_xml_rows_are_cleared_and_detached(self):
        path = self.path('cleared.xlsx')
        core.write_workbook_streaming(path, [dict(name='Data', rows=([i] for i in range(500)))])
        with zipfile.ZipFile(path) as archive:
            elements = core._streaming_row_elements(archive, 'xl/worksheets/sheet1.xml')
            previous, count = None, 0
            for ns, elem in elements:
                if previous is not None:
                    self.assertEqual(len(previous), 0)
                    self.assertEqual(previous.attrib, {})
                previous = elem
                count += 1
            self.assertEqual(count, 500)
            self.assertEqual(len(previous), 0)
            self.assertEqual(previous.attrib, {})

    def test_early_close_and_missing_meta_or_sheet(self):
        path = self.path('close.xlsx')
        core.write_workbook_streaming(path, [dict(name='Data', rows=([i] for i in range(100)))])
        rows = core.iter_sheet_rows(path, 'Data')
        self.assertEqual(next(rows), ['0'])
        rows.close()
        self.assertEqual(core.read_meta(path), {})
        with self.assertRaises(KeyError):
            list(core.iter_sheet_rows(path, 'Missing'))
        os.remove(path)  # Windows forbids this if an archive handle is retained.


if __name__ == '__main__':
    unittest.main()
