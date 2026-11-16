#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests for xlsx_core.py (CPython 3 / IronPython 2.7)."""
import io
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.xlsx_core import (
    WorksheetSpec,
    write_workbook,
    read_workbook,
    validate_xlsx_structure,
    sanitize_sheet_name,
    make_unique_sheet_names,
    col_to_letter,
    letter_to_col,
    split_cell_ref,
    PyZipBackend,
)


class SheetNameAndCoordinateTests(unittest.TestCase):
    def test_coordinate_conversion(self):
        self.assertEqual(col_to_letter(0), 'A')
        self.assertEqual(col_to_letter(25), 'Z')
        self.assertEqual(col_to_letter(26), 'AA')
        self.assertEqual(col_to_letter(27), 'AB')

        self.assertEqual(letter_to_col('A'), 0)
        self.assertEqual(letter_to_col('Z'), 25)
        self.assertEqual(letter_to_col('AA'), 26)
        self.assertEqual(letter_to_col('AB'), 27)

        self.assertEqual(split_cell_ref('A1'), (0, 0))
        self.assertEqual(split_cell_ref('C5'), (2, 4))
        self.assertEqual(split_cell_ref('AB12'), (27, 11))

    def test_sheet_name_sanitising_and_deduplication(self):
        # 31 chars max, forbidden chars []:*?/\ stripped
        self.assertEqual(sanitize_sheet_name('Floor:Plan[1]*'), 'Floor_Plan_1__')
        long_name = 'This is an exceptionally long sheet name that exceeds limit'
        san = sanitize_sheet_name(long_name)
        self.assertTrue(len(san) <= 31)

        # Uniqueness (case-insensitive in Excel)
        names = ['Plan', 'plan', 'PLAN', 'Plan']
        unique = make_unique_sheet_names(names)
        self.assertEqual(len(unique), 4)
        # All names lowercased must be unique
        self.assertEqual(len(set(u.lower() for u in unique)), 4)


class WriterAndRoundtripTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix='bainona_xlsx_test_')

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_writer_package_structure_and_roundtrip(self):
        # Data containing Arabic text, leading zeros, dates, numbers
        headers = ['Sheet Number', 'Sheet Name', 'Discipline', 'Scale', 'Issued Date']
        rows = [
            ['001', u'مخطط الموقع العام', 'Architecture', 100, '2026-11-15'],
            ['002', u'مسقط الطابق الأرضي', 'Architecture', 50, '2026-11-15'],
            ['A-010', 'Foundation Plan', 'Structural', 100, '2026-11-15'],
        ]

        sheet1 = WorksheetSpec(
            name='Drawings',
            headers=headers,
            rows=rows,
            column_widths={0: 15, 1: 30, 2: 20},
            read_only_cols=[0, 1],  # Sheet Number & Name are read-only
            validations={2: ['Architecture', 'Structural', 'Electrical', 'Mechanical']},
            freeze_header=True,
        )

        out_path = os.path.join(self.test_dir, 'export.xlsx')
        meta = {
            'schema_version': 1,
            'model_id': 'BIM-MODEL-GUID-1234',
            'export_time': '2026-11-15T12:00:00Z',
            'User': 'Lead Architect',
        }

        write_workbook(out_path, [sheet1], meta=meta)

        # 1. Verify OOXML structure passes strict validation
        is_valid, missing = validate_xlsx_structure(out_path)
        self.assertTrue(is_valid, "Missing OOXML parts: {0}".format(missing))

        # 2. Re-read using reader and verify contents
        data = read_workbook(out_path)
        self.assertIn('Drawings', data)
        self.assertIn('_meta', data)
        self.assertIn('_lookups', data)

        sheet_rows = data['Drawings']
        self.assertEqual(len(sheet_rows), 4)  # 1 header + 3 rows
        self.assertEqual(sheet_rows[0], headers)

        # Verify leading zeros are preserved (NOT converted to numbers 1 or 2)
        self.assertEqual(sheet_rows[1][0], '001')
        self.assertEqual(sheet_rows[2][0], '002')
        self.assertEqual(sheet_rows[3][0], 'A-010')

        # Verify Arabic text round-trips perfectly
        self.assertEqual(sheet_rows[1][1], u'مخطط الموقع العام')
        self.assertEqual(sheet_rows[2][1], u'مسقط الطابق الأرضي')

        # Verify date stays text
        self.assertEqual(sheet_rows[1][4], '2026-11-15')

        # Verify numeric value
        self.assertEqual(sheet_rows[1][3], '100')

        # Verify _meta contents
        meta_rows = data['_meta']
        meta_dict = {r[0]: r[1] for r in meta_rows if len(r) >= 2}
        self.assertEqual(meta_dict.get('schema_version'), '1')
        self.assertEqual(meta_dict.get('model_id'), 'BIM-MODEL-GUID-1234')
        self.assertEqual(meta_dict.get('User'), 'Lead Architect')

        # Verify _lookups contents (column 0 has the 4 options)
        lookup_rows = data['_lookups']
        lookup_choices = [r[0] for r in lookup_rows if r and r[0]]
        self.assertEqual(lookup_choices, ['Architecture', 'Structural', 'Electrical', 'Mechanical'])

    def test_merged_cells_and_styles(self):
        rows = [
            ['Schedule Title', ''],
            ['Category', 'Count'],
            ['Doors', 12],
            ['Windows', 8],
        ]
        sheet = WorksheetSpec(
            name='Schedule',
            headers=None,
            rows=rows,
            merges=[(0, 0, 1, 2)],  # Merge A1:B1
            bold_rows={0, 1},
            freeze_rows=2,
            bold_style='plain',
        )
        out_path = os.path.join(self.test_dir, 'merged.xlsx')
        write_workbook(out_path, [sheet])

        is_valid, missing = validate_xlsx_structure(out_path)
        self.assertTrue(is_valid, "Invalid OOXML structure: {0}".format(missing))

        # Check raw zip for mergeCells XML
        with zipfile.ZipFile(out_path, 'r') as zf:
            sheet_xml = zf.read('xl/worksheets/sheet1.xml').decode('utf-8')
            self.assertIn('<mergeCells count="1">', sheet_xml)
            self.assertIn('<mergeCell ref="A1:B1"/>', sheet_xml)
            self.assertIn('ySplit="2"', sheet_xml)

        # Re-read with reader
        data = read_workbook(out_path)
        self.assertIn('Schedule', data)
        self.assertEqual(data['Schedule'][0][0], 'Schedule Title')
        self.assertEqual(data['Schedule'][2][1], '12')


class ExcelResavedSharedStringsReaderTests(unittest.TestCase):
    """Test reading a hand-built workbook that mimics an Excel re-save.

    Covers:
    - Shared strings table (<si><t>)
    - Rich text runs (<si><r><t>)
    - Sparse cells (e.g. A1, C1 leaving B1 gap)
    - Booleans (t="b" with <v>1</v> and <v>0</v>)
    - Numbers (t="n" with <v>42</v>)
    - Formulas with cached values (<f>SUM(A1:A5)</f><v>150</v>)
    """
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix='bainona_resaved_test_')

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_hand_crafted_shared_strings_and_sparse_cells(self):
        xlsx_path = os.path.join(self.test_dir, 'resaved.xlsx')

        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
            '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
            '  <Default Extension="xml" ContentType="application/xml"/>\n'
            '  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>\n'
            '  <Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>\n'
            '  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>\n'
            '</Types>'
        )

        package_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
            '  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>\n'
            '</Relationships>'
        )

        wb_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
            '  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>\n'
            '  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>\n'
            '</Relationships>'
        )

        workbook_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">\n'
            '  <sheets>\n'
            '    <sheet name="ResavedSheet" sheetId="1" r:id="rId1"/>\n'
            '  </sheets>\n'
            '</workbook>'
        )

        # Shared strings with:
        # 0: simple string
        # 1: rich-text runs (<r><t>Part1 </t></r><r><rPr><b/></rPr><t>Part2</t></r>)
        # 2: Arabic text
        shared_strings_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="3" uniqueCount="3">\n'
            '  <si><t>Simple String</t></si>\n'
            '  <si>\n'
            '    <r><t>Rich </t></r>\n'
            '    <r><rPr><b/><color rgb="FF0000"/></rPr><t>Text Formatted</t></r>\n'
            '  </si>\n'
            '  <si><t>مخطط التصميم</t></si>\n'
            '</sst>'
        )

        # Worksheet with:
        # Row 1: Sparse cells A1 (shared string 0) and C1 (shared string 1) -> B1 is empty gap
        # Row 2: A2 boolean TRUE (t="b", <v>1</v>), B2 boolean FALSE (t="b", <v>0</v>)
        # Row 3: A3 formula with cached value <f>SUM(D1:D10)</f><v>150</v>, B3 number <v>42.5</v>
        # Row 4: A4 Arabic shared string 2
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">\n'
            '  <sheetData>\n'
            '    <row r="1">\n'
            '      <c r="A1" t="s"><v>0</v></c>\n'
            '      <c r="C1" t="s"><v>1</v></c>\n'
            '    </row>\n'
            '    <row r="2">\n'
            '      <c r="A2" t="b"><v>1</v></c>\n'
            '      <c r="B2" t="b"><v>0</v></c>\n'
            '    </row>\n'
            '    <row r="3">\n'
            '      <c r="A3"><f>SUM(D1:D10)</f><v>150</v></c>\n'
            '      <c r="B3"><v>42.5</v></c>\n'
            '    </row>\n'
            '    <row r="4">\n'
            '      <c r="A4" t="s"><v>2</v></c>\n'
            '    </row>\n'
            '  </sheetData>\n'
            '</worksheet>'
        )

        with zipfile.ZipFile(xlsx_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('[Content_Types].xml', content_types.encode('utf-8'))
            zf.writestr('_rels/.rels', package_rels.encode('utf-8'))
            zf.writestr('xl/_rels/workbook.xml.rels', wb_rels.encode('utf-8'))
            zf.writestr('xl/workbook.xml', workbook_xml.encode('utf-8'))
            zf.writestr('xl/sharedStrings.xml', shared_strings_xml.encode('utf-8'))
            zf.writestr('xl/worksheets/sheet1.xml', sheet_xml.encode('utf-8'))

        # Read using reader
        data = read_workbook(xlsx_path)
        self.assertIn('ResavedSheet', data)
        rows = data['ResavedSheet']

        # Verify Row 1: A1='Simple String', B1='', C1='Rich Text Formatted'
        self.assertEqual(len(rows[0]), 3)
        self.assertEqual(rows[0][0], 'Simple String')
        self.assertEqual(rows[0][1], '')  # Sparse gap correctly preserved!
        self.assertEqual(rows[0][2], 'Rich Text Formatted')  # Rich text concatenated!

        # Verify Row 2: Booleans
        self.assertEqual(rows[1][0], 'TRUE')
        self.assertEqual(rows[1][1], 'FALSE')

        # Verify Row 3: Formula cached value & number
        self.assertEqual(rows[2][0], '150')
        self.assertEqual(rows[2][1], '42.5')

        # Verify Row 4: Arabic text from shared strings
        self.assertEqual(rows[3][0], u'مخطط التصميم')


if __name__ == '__main__':
    unittest.main()
