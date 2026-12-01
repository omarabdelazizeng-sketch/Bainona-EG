#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""F-01..F-12 review evidence using real OOXML and stateful Revit fakes.

Already-correct findings get passing regression proofs, not artificial failures.
Only reproduced defects authorize production changes. F-07 was fixed earlier.
"""
import os
import sys
import tempfile
import unittest
import zipfile
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_data_link_write as w
import test_data_link_xlsx as x
import test_data_link_types as t
import test_data_link_rooms as r
from Autodesk.Revit import DB
from bainona import data_link_collect as collect
from bainona import data_link_logic as logic
from bainona import data_link_values as values
from bainona import data_link_write as writer
from bainona import data_link_xlsx as excel

f, COL = w.f, x.COL
NUMBER = 'autodesk.spec.aec:number-2.0.0'
SLOPE = 'autodesk.spec.aec:slope-2.0.0'


def percentage_style(data, code=None):
    root = ET.fromstring(data)
    number = 9
    if code is not None:
        formats = root.find(x.NS + 'numFmts')
        if formats is None:
            formats = ET.SubElement(root, x.NS + 'numFmts', count='1')
        number = 164
        ET.SubElement(formats, x.NS + 'numFmt', numFmtId=str(number), formatCode=code)
    xfs = root.find(x.NS + 'cellXfs')
    ET.SubElement(xfs, x.NS + 'xf', numFmtId=str(number), fontId='0', fillId='0', borderId='0')
    xfs.set('count', str(len(xfs)))
    return ET.tostring(root, encoding='utf-8')


class ReviewTests(unittest.TestCase):
    setUp = w.WriterTests.setUp
    discover_and_read = w.WriterTests.discover_and_read
    build = w.WriterTests.build
    handler = r.ApiTests.handler

    def file(self, doc, specs, rows):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, 'review.xlsx')
        excel.export_workbook(path, rows, specs, x.IDENTITY)
        return path

    def test_f01_excel_percentage_numeric_and_cached_formula_keep_scale(self):
        for formula in (None, '20/100'):
            doc, specs, rows, unused = self.build(1, 'Double', 0.1, '10%', data_type=SLOPE)
            path = self.file(doc, specs, rows)
            with zipfile.ZipFile(path) as archive:
                root = ET.fromstring(archive.read('xl/styles.xml'))
                style = len(root.find(x.NS + 'cellXfs'))
            x.rewrite(path, {'xl/styles.xml': percentage_style,
                            'xl/worksheets/sheet1.xml': x.set_cell('F2', '0.2', 'n', formula, style)})
            def parse(units, spec, text):
                return True, float(text.rstrip('%')) / 100
            with patch.object(DB.UnitFormatUtils, 'TryParse', parse):
                handler, uidoc = self.handler(doc)
                imported = handler._import(doc, path)
                staging = values.StagedEdits(imported['rows'], imported['specs'])
                excel.stage_preview(imported['previews'][0], staging)
                report = writer.apply(doc, staging.payload(), specs, None)
            self.assertEqual(report['counts']['committed'], 1, report)
            self.assertEqual(doc.elements[1]._params[0].value, 0.2)

    def test_f01_custom_percent_literal_percent_and_unformatted_numbers(self):
        doc, specs, rows, unused = self.build(1, 'Double', 0.1, '10%', data_type=SLOPE)
        for code, expected in (('0.00%;[Red]-0.00%;0%', '20.0%'),
                               ('0.0"%"', '0.2'), (r'0.0\%', '0.2'), ('', '0.2')):
            path = self.file(doc, specs, rows)
            with zipfile.ZipFile(path) as archive:
                style = len(ET.fromstring(archive.read('xl/styles.xml')).find(x.NS + 'cellXfs'))
            x.rewrite(path, {'xl/styles.xml': lambda data: percentage_style(data, code),
                            'xl/worksheets/sheet1.xml': x.set_cell('F2', '0.2', 'n', style=style)})
            book = excel.read_import(path, x.IDENTITY)
            self.assertEqual(book['rows'][0]['cells'][0]['text'], expected)

    def test_f01_percentage_resave_unchanged_and_comma_negative_values(self):
        doc, specs, rows, unused = self.build(1, 'Double', 0.2, '20%', data_type=SLOPE)
        path = self.file(doc, specs, rows)
        with zipfile.ZipFile(path) as archive:
            style = len(ET.fromstring(archive.read('xl/styles.xml')).find(x.NS + 'cellXfs'))
        x.rewrite(path, {'xl/styles.xml': percentage_style,
                        'xl/worksheets/sheet1.xml': x.set_cell('F2', '2E-1', 'n', style=style)})
        book = excel.read_import(path, x.IDENTITY)
        parsed = lambda row, spec, text: (float(text.rstrip('%')) / 100, False, '')
        self.assertEqual(excel.preview(book, rows, validate=parsed)['cells'], [])
        x.rewrite(path, {'xl/worksheets/sheet1.xml': x.set_cell('F2', '-0.205', 'n', style=style)})
        book = excel.read_import(path, x.IDENTITY, ',')
        self.assertEqual(book['rows'][0]['cells'][0]['text'], '-20,500%')
        x.rewrite(path, {'xl/worksheets/sheet1.xml': x.set_cell('F2', '0', 'n', style=style)})
        book = excel.read_import(path, x.IDENTITY, ',')
        self.assertEqual(book['rows'][0]['cells'][0]['text'], '0%')

    def test_f01_ambiguous_percentage_formats_are_problems_instead_of_guessed(self):
        doc, specs, rows, unused = self.build(1, 'Double', 0.1, '10%', data_type=SLOPE)
        for code in ('[>=1]0%;0.0', '0%%'):
            path = self.file(doc, specs, rows)
            with zipfile.ZipFile(path) as archive:
                style = len(ET.fromstring(archive.read('xl/styles.xml')).find(x.NS + 'cellXfs'))
            x.rewrite(path, {'xl/styles.xml': lambda data: percentage_style(data, code),
                            'xl/worksheets/sheet1.xml': x.set_cell('F2', '0.2', 'n', style=style)})
            review = excel.preview(excel.read_import(path, x.IDENTITY), rows)
            self.assertEqual(review['counts']['problem'], 1)
            self.assertIn('explicit quantity text', review['cells'][0]['problem'])

    def test_f02_type_edit_intentionally_targets_new_type_per_p3_contract(self):
        helper = t.TypeWriteTests()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        doc, specs, rows, staging = helper.build(type_parameter=True)
        self.assertIn('affects', staging.tooltip('uid-1', 'builtin:-100|type'))
        report = writer.apply(doc, staging.payload(), specs, None)
        self.assertEqual(report['counts']['committed'], 2, report)
        self.assertEqual(doc.elements[101]._params[0].value, 'old')
        self.assertEqual(doc.elements[102]._params[0].value, 'edited')
        self.assertEqual([op[0] for op in doc.operations], ['type', 'parameter'])

    def test_f03_orig_preserves_unedited_concurrent_value_and_apply_rechecks(self):
        element = f.Element(1, self.walls, params=[w.Parameter(-100, 'P', value='Initial'),
                                                 w.Parameter(-101, 'Q', value='OldQ')])
        doc = w.Document([element])
        specs, rows = self.discover_and_read(doc, [element])
        path = self.file(doc, specs, rows)
        element._params[0].value = 'RevitUpdated'
        x.rewrite(path, {'xl/worksheets/sheet1.xml': x.set_cell('G2', 'NewQ')})
        book = excel.read_import(path, x.IDENTITY)
        current = collect.read_rows(doc, [element.Id], specs, 'instances')
        review = excel.preview(book, current)
        self.assertEqual([c['column_id'] for c in review['cells']], ['builtin:-101|instance'])
        staging = values.StagedEdits(current, specs)
        excel.stage_preview(review, staging)
        report = writer.apply(doc, staging.payload(), specs, None)
        self.assertEqual(report['counts']['committed'], 1)
        self.assertEqual([p.value for p in element._params], ['RevitUpdated', 'NewQ'])
        element._params[1].value = 'LaterQ'
        report = writer.apply(doc, staging.payload(), specs, None)
        self.assertEqual(report['counts']['skipped'], 1)
        self.assertEqual(element._params[1].value, 'LaterQ')

    def test_f04_numeric_ooxml_localized_before_preview_and_apply(self):
        doc, specs, rows, unused = self.build(1, 'Double', 1.0, '1,0 mm', data_type='length')
        path = self.file(doc, specs, rows)
        x.rewrite(path, {'xl/worksheets/sheet1.xml': x.set_cell('F2', '1.5', 'n')})
        doc.GetUnits = lambda: NS(DecimalSymbol='Comma')
        seen = []
        def parse(units, spec, text):
            seen.append(text)
            return ('.' not in text), float(text.replace(',', '.'))
        with patch.object(DB, 'DecimalSymbol', NS(Comma='Comma', Dot='Dot'), create=True), \
                patch.object(DB.UnitFormatUtils, 'TryParse', parse):
            handler, uidoc = self.handler(doc)
            imported = handler._import(doc, path)
            self.assertEqual(imported['previews'][0]['counts']['change'], 1, imported['previews'])
            staging = values.StagedEdits(imported['rows'], imported['specs'])
            excel.stage_preview(imported['previews'][0], staging)
            report = writer.apply(doc, staging.payload(), specs, None)
        self.assertEqual(set(seen), {'1,5'})
        self.assertEqual(report['counts']['committed'], 1, report)
        self.assertEqual(doc.elements[1]._params[0].value, 1.5)

    def test_f04_literal_unit_text_is_not_rewritten_or_guessed(self):
        doc, specs, rows, unused = self.build(1, 'Double', 1.0, '1,0 mm', data_type='length')
        path = self.file(doc, specs, rows)
        x.rewrite(path, {'xl/worksheets/sheet1.xml': x.set_cell('F2', '1.5 mm')})
        doc.GetUnits = lambda: NS(DecimalSymbol='Comma')
        with patch.object(DB, 'DecimalSymbol', NS(Comma='Comma'), create=True):
            handler, uidoc = self.handler(doc)
            imported = handler._import(doc, path)
        self.assertEqual(imported['workbook']['rows'][0]['cells'][0]['text'], '1.5 mm')

    def test_f04_numeric_string_parameter_keeps_invariant_text_and_leading_zeros(self):
        doc, specs, rows, unused = self.build(1)
        path = self.file(doc, specs, rows)
        for text, kind in (('1.5', 'n'), ('0012', 'inlineStr'), ('باب ١٢', 'inlineStr')):
            x.rewrite(path, {'xl/worksheets/sheet1.xml': x.set_cell('F2', text, kind)})
            imported = excel.read_import(path, x.IDENTITY, ',')
            self.assertEqual(imported['rows'][0]['cells'][0]['text'], text)

    def test_f05_unitless_number_display_fallback_and_unchanged_roundtrip(self):
        for symbol, expected in (('Dot', '1.5'), ('Comma', '1,5')):
            doc, specs, rows, unused = self.build(1, 'Double', 1.5, None, data_type=NUMBER)
            doc.GetUnits = lambda: NS(DecimalSymbol=symbol)
            formatter = Mock(return_value=expected)
            with patch.object(DB.SpecTypeId, 'Number', f.ForgeTypeId(NUMBER), create=True), \
                    patch.object(DB.UnitFormatUtils, 'Format', formatter, create=True):
                rows = collect.read_rows(doc, [doc.elements[1].Id], specs, 'instances')
            self.assertEqual(rows[0]['cells'][COL]['display'], expected)
            formatter.assert_called_once()
            path = self.file(doc, specs, rows)
            parser = Mock(side_effect=AssertionError('Unchanged display must not be parsed'))
            self.assertFalse(excel.preview(excel.read_import(path, x.IDENTITY), rows, validate=parser)['cells'])
            parser.assert_not_called()
        param = doc.elements[1]._params[0]
        param.HasValue = False
        with patch.object(DB.SpecTypeId, 'Number', f.ForgeTypeId(NUMBER), create=True), \
                patch.object(DB.UnitFormatUtils, 'Format', side_effect=AssertionError('Unset must remain blank'), create=True):
            self.assertEqual(collect._cell(doc, param)['display'], '')

    def test_f06_zero_write_accepts_only_small_readback_residue(self):
        for residue, committed in ((1e-15, 1), (-1e-15, 1), (1e-12, 0)):
            doc, specs, rows, staging = self.build(1, 'Double', 1.0, '1', data_type=NUMBER)
            staging.stage('uid-1', COL, '0')
            param = doc.elements[1]._params[0]
            setter = param.Set
            def set_residue(value):
                result = setter(value)
                param.value = residue
                return result
            param.Set = set_residue
            with patch.object(DB.UnitFormatUtils, 'TryParse', return_value=(True, 0.0)):
                report = writer.apply(doc, staging.payload(), specs, None)
            self.assertEqual(report['counts']['committed'], committed, report)
        self.assertFalse(writer._equal(1e-15, 0.0, 'Double'))  # concurrency remains strict
        self.assertFalse(writer._equal(float('nan'), 0.0, 'Double'))

    def test_f09_group_guard_rechecks_vary_without_changing_group_settings(self):
        for vary, committed in ((False, 0), (True, 1)):
            doc, specs, rows, staging = self.build(1)
            doc.elements[1].GroupId = f.ElementId(77)
            definition = doc.elements[1]._params[0].Definition
            definition.VariesAcrossGroups = vary
            report = writer.apply(doc, staging.payload(), specs, None)
            self.assertEqual(report['counts']['committed'], committed, report)
            self.assertEqual(definition.VariesAcrossGroups, vary)
            if not vary:
                self.assertIn('cannot vary', report['cells'][0]['reason'])
                self.assertFalse(doc.sets)

    def test_f10_false_set_is_rejected_without_success_report(self):
        doc, specs, rows, staging = self.build(1)
        param = doc.elements[1]._params[0]
        param.Set = Mock(return_value=False)
        report = writer.apply(doc, staging.payload(), specs, None)
        self.assertEqual(report['counts']['committed'], 0, report)
        self.assertEqual(report['counts']['rolled_back'], 1, report)
        self.assertIn('rejected', report['cells'][0]['reason'])
        self.assertEqual(param.value, 'old')

    def test_f11_creation_guid_mismatch_blocks_before_preview(self):
        doc, specs, rows, unused = self.build(1)
        path = self.file(doc, specs, rows)
        other = dict(x.IDENTITY, creation_guid='aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa')
        with self.assertRaisesRegex(ValueError, 'another model'):
            excel.read_import(path, other)

    def test_f12_global_parameter_guard_rechecked_after_staging(self):
        doc, specs, rows, staging = self.build(1)
        param = doc.elements[1]._params[0]
        param.global_id = f.ElementId(999)
        param.Set = Mock(side_effect=AssertionError('Global-driven parameter must never be set'))
        self.assertFalse(collect._cell(doc, param)['editable'])
        report = writer.apply(doc, staging.payload(), specs, None)
        self.assertEqual(report['counts']['skipped'], 1, report)
        self.assertIn('global parameter', report['cells'][0]['reason'])
        param.Set.assert_not_called()


class RoomReviewTests(unittest.TestCase):
    setUp = w.WriterTests.setUp
    build = r.ApiTests.build
    payload = r.ApiTests.payload

    def test_f08_reimport_ten_old_two_new_creates_only_two_unplaced_rooms(self):
        doc = self.build()
        records = [r.record('new:' + str(i), number=str(101 + i)) for i in range(12)]
        first = writer.apply(doc, self.payload(records[:10]), self.specs, None)
        self.assertEqual(len(first['created']), 10)
        second = writer.apply(doc, self.payload(records), self.specs, None)
        self.assertEqual(second['counts']['skipped'], 10, second)
        self.assertEqual(len(second['created']), 2)
        self.assertEqual(len([e for e in doc.elements.values() if hasattr(e, 'Area')]), 12)


if __name__ == '__main__':
    unittest.main()
