#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests for sheet_xlsx.py (Sheet Studio P4 core).

CPython 3 and IronPython 2.7 compatible.
Tests:
- round trip no-change = zero edits
- Arabic + leading zeros survive
- blank clears (contract)
- read-only change rejected
- wrong model rejected
- unknown UniqueId reported
- duplicate numbers reported
- title block by label
- hand-built Excel re-saved workbook with shared strings + rich text runs + missing hidden row
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.sheet_xlsx import build_sheet_workbook, read_sheet_workbook
from bainona.xlsx_core import (
    NS_PACKAGE_RELS,
    NS_RELATIONSHIPS,
    NS_SPREADSHEET,
    WorksheetSpec,
    read_workbook,
    write_workbook,
)

try:
    text_type = unicode
except NameError:
    text_type = str


def make_test_snapshot(doc_key='Doc-123', title='Sample BIM Model', rows=None, params=None, tb_types=None):
    if rows is None:
        rows = [
            {
                'id': 1,
                'unique_id': 'uid-sheet-1',
                'number': '001',
                'name': u'مخطط الدور الأرضي',
                'title_block': 'A0 : Metric',
                'title_blocks': [{'id': 1001, 'type_id': 501, 'label': 'A0 : Metric', 'size': 'A0'}],
                'params': {
                    'guid:sp_discipline': 'Architecture',
                    'guid:sp_approved': 'Yes',
                    'builtin:designed_by': 'Omar',
                },
                'readonly_parameters': ['builtin:designed_by'],
                'collection_id': -1,
                'is_placeholder': False,
            },
            {
                'id': 2,
                'unique_id': 'uid-sheet-2',
                'number': '002',
                'name': u'مخطط الدور الأول',
                'title_block': 'A1 : Metric',
                'title_blocks': [{'id': 1002, 'type_id': 502, 'label': 'A1 : Metric', 'size': 'A1'}],
                'params': {
                    'guid:sp_discipline': 'Structural',
                    'guid:sp_approved': 'No',
                    'builtin:designed_by': 'Admin',
                },
                'readonly_parameters': ['builtin:designed_by'],
                'collection_id': -1,
                'is_placeholder': False,
            },
        ]

    if params is None:
        params = [
            {'key': 'builtin:-1006500', 'name': 'Sheet Number', 'readonly': False, 'writable': True, 'is_yesno': False},
            {'key': 'builtin:-1006501', 'name': 'Sheet Name', 'readonly': False, 'writable': True, 'is_yesno': False},
            {'key': 'guid:sp_discipline', 'name': 'Discipline', 'readonly': False, 'writable': True, 'is_yesno': False},
            {'key': 'guid:sp_approved', 'name': 'Approved', 'readonly': False, 'writable': True, 'is_yesno': True},
            {'key': 'builtin:designed_by', 'name': 'Designed By', 'readonly': True, 'writable': False, 'is_yesno': False},
        ]

    if tb_types is None:
        tb_types = [
            {'id': 501, 'label': 'A0 : Metric'},
            {'id': 502, 'label': 'A1 : Metric'},
            {'id': 503, 'label': 'A2 : Metric'},
        ]

    return {
        'document_key': doc_key,
        'title': title,
        'rows': rows,
        'parameters': params,
        'title_block_types': tb_types,
        'edit_keys': {
            'number': 'builtin:-1006500',
            'name': 'builtin:-1006501',
            'title_block': 'title_block_type',
        },
        'has_collections': False,
    }


class SheetXlsxTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix='sheet_xlsx_test_')

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_round_trip_no_change_zero_edits(self):
        snap = make_test_snapshot()
        path = os.path.join(self.test_dir, 'no_change.xlsx')
        col_keys = ['guid:sp_discipline', 'guid:sp_approved', 'builtin:designed_by']

        build_sheet_workbook(snap, col_keys, path)
        res = read_sheet_workbook(path, snap)

        self.assertEqual(res['edits'], [])
        self.assertEqual(res['problems'], [])
        self.assertEqual(res['summary']['edits_count'], 0)
        self.assertEqual(res['summary']['matched_rows'], 2)
        self.assertEqual(res['summary']['unmatched_rows'], 0)

    def test_arabic_and_leading_zeros_survive(self):
        snap = make_test_snapshot()
        path = os.path.join(self.test_dir, 'arabic_leading_zeros.xlsx')
        col_keys = ['guid:sp_discipline']

        build_sheet_workbook(snap, col_keys, path)

        # 1. Verify workbook content directly
        data = read_workbook(path)
        sheets_rows = data['Sheets']
        # Row 0: headers, Row 1: _keys row, Row 2: sheet 1, Row 3: sheet 2
        self.assertEqual(sheets_rows[2][1], '001')
        self.assertEqual(sheets_rows[2][2], u'مخطط الدور الأرضي')

        # 2. Re-read without change -> zero edits
        res = read_sheet_workbook(path, snap)
        self.assertEqual(res['edits'], [])

        # 3. Simulate Excel edit: change number with leading zero and Arabic text
        sheets_rows[2][1] = '007'
        sheets_rows[2][2] = u'مخطط الأدوار المتكررة'

        # Write modified data back to file
        meta_dict = {r[0]: r[1] for r in data['_meta'] if len(r) >= 2}
        write_workbook(
            path,
            [WorksheetSpec(name='Sheets', headers=sheets_rows[0], rows=sheets_rows[1:])],
            meta=meta_dict,
        )

        res2 = read_sheet_workbook(path, snap)
        self.assertEqual(res2['problems'], [])
        edits_by_key = {e['key']: e for e in res2['edits']}
        self.assertIn('builtin:-1006500', edits_by_key)
        self.assertEqual(edits_by_key['builtin:-1006500']['value'], '007')
        self.assertIn('builtin:-1006501', edits_by_key)
        self.assertEqual(edits_by_key['builtin:-1006501']['value'], u'مخطط الأدوار المتكررة')

    def test_blank_clears(self):
        snap = make_test_snapshot()
        path = os.path.join(self.test_dir, 'blank_clears.xlsx')
        col_keys = ['guid:sp_discipline']

        build_sheet_workbook(snap, col_keys, path)

        # Clear discipline column (index 4) for sheet 1
        data = read_workbook(path)
        rows = data['Sheets']
        # Sheet 1 row is row 2
        rows[2][4] = ''

        meta_dict = {r[0]: r[1] for r in data['_meta'] if len(r) >= 2}
        write_workbook(
            path,
            [WorksheetSpec(name='Sheets', headers=rows[0], rows=rows[1:])],
            meta=meta_dict,
        )

        res = read_sheet_workbook(path, snap)
        self.assertEqual(res['problems'], [])
        self.assertEqual(len(res['edits']), 1)
        edit = res['edits'][0]
        self.assertEqual(edit['id'], 1)
        self.assertEqual(edit['key'], 'guid:sp_discipline')
        self.assertEqual(edit['value'], '')
        self.assertEqual(edit['original'], 'Architecture')

    def test_read_only_change_rejected(self):
        snap = make_test_snapshot()
        path = os.path.join(self.test_dir, 'read_only.xlsx')
        col_keys = ['builtin:designed_by']

        build_sheet_workbook(snap, col_keys, path)

        # Modify read-only column 'Designed By' (index 4)
        data = read_workbook(path)
        rows = data['Sheets']
        rows[2][4] = 'New Person'

        meta_dict = {r[0]: r[1] for r in data['_meta'] if len(r) >= 2}
        write_workbook(
            path,
            [WorksheetSpec(name='Sheets', headers=rows[0], rows=rows[1:])],
            meta=meta_dict,
        )

        res = read_sheet_workbook(path, snap)
        self.assertEqual(res['edits'], [])
        self.assertTrue(len(res['problems']) >= 1)
        self.assertTrue(any('read-only' in p.lower() for p in res['problems']))

    def test_wrong_model_rejected(self):
        snap_a = make_test_snapshot(doc_key='Doc-Model-A', title='Model A')
        snap_b = make_test_snapshot(doc_key='Doc-Model-B', title='Model B')
        path = os.path.join(self.test_dir, 'wrong_model.xlsx')

        build_sheet_workbook(snap_a, [], path)
        res = read_sheet_workbook(path, snap_b)

        self.assertEqual(res['edits'], [])
        self.assertEqual(len(res['problems']), 1)
        self.assertIn('This workbook was exported from "Model A"', res['problems'][0])

    def test_unknown_unique_id_reported(self):
        snap = make_test_snapshot()
        path = os.path.join(self.test_dir, 'unknown_uid.xlsx')
        build_sheet_workbook(snap, [], path)

        data = read_workbook(path)
        rows = data['Sheets']
        # Add an extra row with an unknown UniqueId
        rows.append(['unknown-guid-999', '003', 'Third Sheet', 'A0 : Metric'])

        meta_dict = {r[0]: r[1] for r in data['_meta'] if len(r) >= 2}
        write_workbook(
            path,
            [WorksheetSpec(name='Sheets', headers=rows[0], rows=rows[1:])],
            meta=meta_dict,
        )

        res = read_sheet_workbook(path, snap)
        self.assertEqual(res['edits'], [])
        self.assertEqual(res['summary']['unmatched_rows'], 1)
        self.assertTrue(any('not in this model' in p for p in res['problems']))

    def test_duplicate_numbers_reported(self):
        snap = make_test_snapshot()
        path = os.path.join(self.test_dir, 'duplicate_number.xlsx')
        build_sheet_workbook(snap, [], path)

        data = read_workbook(path)
        rows = data['Sheets']
        # Set Sheet 2's number (index 1) to '001', colliding with Sheet 1
        rows[3][1] = '001'

        meta_dict = {r[0]: r[1] for r in data['_meta'] if len(r) >= 2}
        write_workbook(
            path,
            [WorksheetSpec(name='Sheets', headers=rows[0], rows=rows[1:])],
            meta=meta_dict,
        )

        res = read_sheet_workbook(path, snap)
        self.assertTrue(len(res['problems']) >= 1)
        self.assertTrue(any('duplicate' in p.lower() or 'same number' in p.lower() for p in res['problems']))

    def test_title_block_by_label(self):
        snap = make_test_snapshot()
        path = os.path.join(self.test_dir, 'tb_by_label.xlsx')
        build_sheet_workbook(snap, [], path)

        data = read_workbook(path)
        rows = data['Sheets']
        # Change Sheet 1 title block from 'A0 : Metric' (501) to 'A2 : Metric' (503)
        rows[2][3] = 'A2 : Metric'

        meta_dict = {r[0]: r[1] for r in data['_meta'] if len(r) >= 2}
        write_workbook(
            path,
            [WorksheetSpec(name='Sheets', headers=rows[0], rows=rows[1:])],
            meta=meta_dict,
        )

        res = read_sheet_workbook(path, snap)
        self.assertEqual(res['problems'], [])
        self.assertEqual(len(res['edits']), 1)
        edit = res['edits'][0]
        self.assertEqual(edit['id'], 1)
        self.assertEqual(edit['key'], 'title_block_type')
        self.assertEqual(edit['value'], 503)

        # Invalid title block label test
        rows[2][3] = 'Completely Invalid Title Block'
        write_workbook(
            path,
            [WorksheetSpec(name='Sheets', headers=rows[0], rows=rows[1:])],
            meta=meta_dict,
        )
        res_invalid = read_sheet_workbook(path, snap)
        self.assertEqual(res_invalid['edits'], [])
        self.assertTrue(any('does not match any title block type' in p for p in res_invalid['problems']))

    def test_hand_built_excel_resaved_workbook(self):
        """Simulate Excel re-saving: shared strings, rich-text runs, missing hidden row."""
        snap = make_test_snapshot(doc_key='Doc-HandBuilt', title='HandBuilt Model')
        xlsx_path = os.path.join(self.test_dir, 'hand_built_resaved.xlsx')

        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
            '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
            '  <Default Extension="xml" ContentType="application/xml"/>\n'
            '  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>\n'
            '  <Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>\n'
            '  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>\n'
            '  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>\n'
            '  <Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>\n'
            '</Types>'
        )

        package_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
            '  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>\n'
            '</Relationships>'
        )

        workbook_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">\n'
            '  <sheets>\n'
            '    <sheet name="Sheets" sheetId="1" r:id="rId1"/>\n'
            '    <sheet name="_meta" sheetId="2" r:id="rId2"/>\n'
            '  </sheets>\n'
            '</workbook>'
        )

        workbook_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
            '  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>\n'
            '  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>\n'
            '  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>\n'
            '  <Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>\n'
            '</Relationships>'
        )

        styles_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"/>'
        )

        # Shared strings table with plain strings and rich-text runs
        shared_strings_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="8" uniqueCount="8">\n'
            '  <si><t>uid-sheet-1</t></si>\n'  # 0
            '  <si><t>009</t></si>\n'  # 1 (changed sheet number)
            '  <si><r><t>General </t></r><r><rPr><b/></rPr><t>Site Plan</t></r></si>\n'  # 2 (rich-text name)
            '  <si><t>A2 : Metric</t></si>\n'  # 3 (changed title block)
            '  <si><t>MEP Engineering</t></si>\n'  # 4 (changed discipline)
            '  <si><t>UniqueId</t></si>\n'  # 5
            '  <si><t>Sheet Number</t></si>\n'  # 6
            '  <si><t>Sheet Name</t></si>\n'  # 7
            '</sst>'
        )

        # Sheet 1 (Sheets):
        # Row 1: Headers
        # Row 2: DATA ROW directly (notice: NO hidden _keys row!)
        sheet1_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">\n'
            '  <sheetData>\n'
            '    <row r="1">\n'
            '      <c r="A1" t="s"><v>5</v></c>\n'
            '      <c r="B1" t="s"><v>6</v></c>\n'
            '      <c r="C1" t="s"><v>7</v></c>\n'
            '      <c r="D1" t="inlineStr"><is><t>Title Block</t></is></c>\n'
            '      <c r="E1" t="inlineStr"><is><t>Discipline</t></is></c>\n'
            '    </row>\n'
            '    <row r="2">\n'
            '      <c r="A2" t="s"><v>0</v></c>\n'  # uid-sheet-1
            '      <c r="B2" t="s"><v>1</v></c>\n'  # 009
            '      <c r="C2" t="s"><v>2</v></c>\n'  # General Site Plan (rich text)
            '      <c r="D2" t="s"><v>3</v></c>\n'  # A2 : Metric
            '      <c r="E2" t="s"><v>4</v></c>\n'  # MEP Engineering
            '    </row>\n'
            '  </sheetData>\n'
            '</worksheet>'
        )

        # Sheet 2 (_meta):
        # Column keys stored here as source of truth
        col_keys_json = json.dumps([
            'unique_id',
            'builtin:-1006500',
            'builtin:-1006501',
            'title_block_type',
            'guid:sp_discipline',
        ])
        sheet2_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">\n'
            '  <sheetData>\n'
            '    <row r="1">\n'
            '      <c r="A1" t="inlineStr"><is><t>Key</t></is></c>\n'
            '      <c r="B1" t="inlineStr"><is><t>Value</t></is></c>\n'
            '    </row>\n'
            '    <row r="2">\n'
            '      <c r="A2" t="inlineStr"><is><t>schema_version</t></is></c>\n'
            '      <c r="B2" t="inlineStr"><is><t>1</t></is></c>\n'
            '    </row>\n'
            '    <row r="3">\n'
            '      <c r="A3" t="inlineStr"><is><t>document_key</t></is></c>\n'
            '      <c r="B3" t="inlineStr"><is><t>Doc-HandBuilt</t></is></c>\n'
            '    </row>\n'
            '    <row r="4">\n'
            '      <c r="A4" t="inlineStr"><is><t>model_title</t></is></c>\n'
            '      <c r="B4" t="inlineStr"><is><t>HandBuilt Model</t></is></c>\n'
            '    </row>\n'
            '    <row r="5">\n'
            '      <c r="A5" t="inlineStr"><is><t>column_keys</t></is></c>\n'
            '      <c r="B5" t="inlineStr"><is><t>{0}</t></is></c>\n'
            '    </row>\n'
            '  </sheetData>\n'
            '</worksheet>'
        ).format(col_keys_json.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;'))

        # Pack into zip
        with zipfile.ZipFile(xlsx_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('[Content_Types].xml', content_types.encode('utf-8'))
            zf.writestr('_rels/.rels', package_rels.encode('utf-8'))
            zf.writestr('xl/workbook.xml', workbook_xml.encode('utf-8'))
            zf.writestr('xl/_rels/workbook.xml.rels', workbook_rels.encode('utf-8'))
            zf.writestr('xl/styles.xml', styles_xml.encode('utf-8'))
            zf.writestr('xl/sharedStrings.xml', shared_strings_xml.encode('utf-8'))
            zf.writestr('xl/worksheets/sheet1.xml', sheet1_xml.encode('utf-8'))
            zf.writestr('xl/worksheets/sheet2.xml', sheet2_xml.encode('utf-8'))

        res = read_sheet_workbook(xlsx_path, snap)
        self.assertEqual(res['problems'], [])
        self.assertEqual(len(res['edits']), 4)

        edits_by_key = {e['key']: e for e in res['edits']}
        # 1. Number edit from shared string '009'
        self.assertEqual(edits_by_key['builtin:-1006500']['value'], '009')
        # 2. Name edit from rich-text run 'General Site Plan'
        self.assertEqual(edits_by_key['builtin:-1006501']['value'], 'General Site Plan')
        # 3. Title block edit from shared string 'A2 : Metric' -> 503
        self.assertEqual(edits_by_key['title_block_type']['value'], 503)
        # 4. Parameter edit from shared string 'MEP Engineering'
        self.assertEqual(edits_by_key['guid:sp_discipline']['value'], 'MEP Engineering')

    def test_extra_columns_ignored_with_one_note(self):
        snap = make_test_snapshot()
        path = os.path.join(self.test_dir, 'extra_cols.xlsx')
        build_sheet_workbook(snap, [], path)

        data = read_workbook(path)
        rows = data['Sheets']
        # Add extra columns to row 0 and data rows
        rows[0].append('Extra Col 1')
        rows[0].append('Extra Col 2')
        for r in rows[1:]:
            r.extend(['foo', 'bar'])

        meta_dict = {r[0]: r[1] for r in data['_meta'] if len(r) >= 2}
        write_workbook(
            path,
            [WorksheetSpec(name='Sheets', headers=rows[0], rows=rows[1:])],
            meta=meta_dict,
        )

        res = read_sheet_workbook(path, snap)
        # Expect exactly one note about extra columns
        notes = [p for p in res['problems'] if 'Extra columns' in p]
        self.assertEqual(len(notes), 1)

    def test_deleted_rows_ignored_never_delete_sheets(self):
        snap = make_test_snapshot()
        path = os.path.join(self.test_dir, 'deleted_rows.xlsx')
        build_sheet_workbook(snap, [], path)

        data = read_workbook(path)
        rows = data['Sheets']
        # Delete row 3 (Sheet 2) from Excel
        del rows[3]

        meta_dict = {r[0]: r[1] for r in data['_meta'] if len(r) >= 2}
        write_workbook(
            path,
            [WorksheetSpec(name='Sheets', headers=rows[0], rows=rows[1:])],
            meta=meta_dict,
        )

        res = read_sheet_workbook(path, snap)
        self.assertEqual(res['edits'], [])
        self.assertEqual(res['problems'], [])
        self.assertEqual(res['summary']['matched_rows'], 1)


if __name__ == '__main__':
    unittest.main()
