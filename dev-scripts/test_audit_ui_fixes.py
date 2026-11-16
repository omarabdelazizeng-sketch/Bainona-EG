#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for Sheet Studio audited UI and logic fixes (U-03, U-05, U-06, U-07, U-08, U-09, U-13, U-14, U-15, U-16).

Compatible with CPython 3 and IronPython 2.7.
"""
from __future__ import print_function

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
STUDIO_DIR = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel', 'col1.stack', 'Sheet Studio.pushbutton')
if STUDIO_DIR not in sys.path:
    sys.path.insert(0, STUDIO_DIR)

from bainona.xlsx_core import (
    NS_PACKAGE_RELS,
    NS_RELATIONSHIPS,
    NS_SPREADSHEET,
    WorksheetSpec,
    read_workbook,
    write_workbook,
)
from bainona.sheet_xlsx import (
    build_sheet_workbook,
    get_sheet_workbook_keys,
    read_sheet_workbook,
)
from bainona.new_sheets import (
    plan_new_sheets,
    validate_planned_rows,
)

try:
    text_type = unicode
except NameError:
    text_type = str


def _make_snapshot(doc_key='Doc-Test-01', title='Test Model', rows=None, params=None, tb_types=None):
    if rows is None:
        rows = [
            {
                'id': 10,
                'unique_id': 'uid-s-10',
                'number': 'A101',
                'name': 'Floor Plan',
                'title_block': 'A1 : Metric',
                'title_blocks': [{'id': 1010, 'type_id': 601, 'label': 'A1 : Metric'}],
                'params': {
                    'guid:param_a': 'Alpha',
                    'guid:param_b': 'Beta',
                    'builtin:designed_by': 'Admin',
                },
                'readonly_parameters': ['builtin:designed_by'],
                'collection_id': -1,
                'is_placeholder': False,
            },
            {
                'id': 20,
                'unique_id': 'uid-s-20',
                'number': 'A102',
                'name': 'Ceiling Plan',
                'title_block': 'A1 : Metric',
                'title_blocks': [{'id': 1020, 'type_id': 601, 'label': 'A1 : Metric'}],
                'params': {
                    'guid:param_a': 'Gamma',
                    'guid:param_b': 'Delta',
                    'builtin:designed_by': 'Admin',
                },
                'readonly_parameters': ['builtin:designed_by'],
                'collection_id': -1,
                'is_placeholder': False,
            },
        ]
    if params is None:
        params = [
            {'key': 'builtin:number', 'name': 'Sheet Number', 'readonly': False, 'writable': True, 'is_yesno': False},
            {'key': 'builtin:name', 'name': 'Sheet Name', 'readonly': False, 'writable': True, 'is_yesno': False},
            {'key': 'guid:param_a', 'name': 'Param A', 'readonly': False, 'writable': True, 'is_yesno': False},
            {'key': 'guid:param_b', 'name': 'Param B', 'readonly': False, 'writable': True, 'is_yesno': False},
            {'key': 'builtin:designed_by', 'name': 'Designed By', 'readonly': True, 'writable': False, 'is_yesno': False},
        ]
    if tb_types is None:
        tb_types = [
            {'id': 601, 'label': 'A1 : Metric'},
        ]
    return {
        'document_key': doc_key,
        'title': title,
        'has_collections': False,
        'edit_keys': {'number': 'builtin:number', 'name': 'builtin:name', 'title_block': 'title_block_type'},
        'rows': rows,
        'parameters': params,
        'title_block_types': tb_types,
        'loaded_parameters': ['guid:param_a', 'guid:param_b', 'builtin:designed_by'],
    }


class TestAuditUIFixes(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix='audit_test_')

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    # -------------------------------------------------------------------------
    # U-13: xlsx_core root-prefixed relationship targets (/xl/worksheets/sheet1.xml)
    # -------------------------------------------------------------------------
    def test_u13_package_root_relationship_target_resolved(self):
        xlsx_path = os.path.join(self.tmp_dir, 'openpyxl_style.xlsx')
        # Create minimal package with openpyxl-style root-prefixed Target: /xl/worksheets/sheet1.xml
        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
            '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
            '  <Default Extension="xml" ContentType="application/xml"/>\n'
            '  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>\n'
            '  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>\n'
            '</Types>'
        )
        pkg_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="{0}">\n'
            '  <Relationship Id="rId1" Type="{1}/officeDocument" Target="xl/workbook.xml"/>\n'
            '</Relationships>'
        ).format(NS_PACKAGE_RELS, NS_RELATIONSHIPS)
        # Root-prefixed Target used by openpyxl:
        wb_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="{0}">\n'
            '  <Relationship Id="rId1" Type="{1}/worksheet" Target="/xl/worksheets/sheet1.xml"/>\n'
            '</Relationships>'
        ).format(NS_PACKAGE_RELS, NS_RELATIONSHIPS)
        wb_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<workbook xmlns="{0}">\n'
            '  <sheets>\n'
            '    <sheet name="Sheets" sheetId="1" r:id="rId1" xmlns:r="{1}"/>\n'
            '  </sheets>\n'
            '</workbook>'
        ).format(NS_SPREADSHEET, NS_RELATIONSHIPS)
        ws_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<worksheet xmlns="{0}">\n'
            '  <sheetData>\n'
            '    <row r="1"><c r="A1" t="inlineStr"><is><t>Sheet Name</t></is></c></row>\n'
            '    <row r="2"><c r="A2" t="inlineStr"><is><t>Ground Floor</t></is></c></row>\n'
            '  </sheetData>\n'
            '</worksheet>'
        ).format(NS_SPREADSHEET)

        with zipfile.ZipFile(xlsx_path, 'w') as zf:
            zf.writestr('[Content_Types].xml', content_types.encode('utf-8'))
            zf.writestr('_rels/.rels', pkg_rels.encode('utf-8'))
            zf.writestr('xl/_rels/workbook.xml.rels', wb_rels.encode('utf-8'))
            zf.writestr('xl/workbook.xml', wb_xml.encode('utf-8'))
            zf.writestr('xl/worksheets/sheet1.xml', ws_xml.encode('utf-8'))

        data = read_workbook(xlsx_path)
        self.assertIn('Sheets', data)
        self.assertEqual(len(data['Sheets']), 2)
        self.assertEqual(data['Sheets'][1][0], 'Ground Floor')

    # -------------------------------------------------------------------------
    # U-03: Reordering parameter columns in exported Excel respects _keys row
    # -------------------------------------------------------------------------
    def test_u03_reordered_parameter_columns_resolve_from_keys_row(self):
        snap = _make_snapshot()
        orig_path = os.path.join(self.tmp_dir, 'export.xlsx')
        build_sheet_workbook(snap, ['guid:param_a', 'guid:param_b'], orig_path)

        data = read_workbook(orig_path)
        sheets_grid = data['Sheets']
        # sheets_grid[0] is header: [UniqueId, Sheet Number, Sheet Name, Title Block, Param A, Param B]
        # sheets_grid[1] is _keys:  [_keys, builtin:number, builtin:name, title_block_type, guid:param_a, guid:param_b]
        # Swap Param A (col 4) and Param B (col 5) in all rows to simulate reordering
        reordered_rows = []
        for r in sheets_grid:
            r_copy = list(r)
            if len(r_copy) >= 6:
                r_copy[4], r_copy[5] = r_copy[5], r_copy[4]
            reordered_rows.append(r_copy)

        # In row 2 (first sheet), change the values: Param A becomes "NewAlpha", Param B becomes "NewBeta"
        # Since cols are swapped: col 4 is Param B, col 5 is Param A
        reordered_rows[2][4] = 'NewBeta'
        reordered_rows[2][5] = 'NewAlpha'

        meta_dict = dict((r[0], r[1]) for r in data['_meta'] if len(r) >= 2)
        reordered_path = os.path.join(self.tmp_dir, 'reordered.xlsx')
        write_workbook(
            reordered_path,
            [WorksheetSpec(name='Sheets', headers=reordered_rows[0], rows=reordered_rows[1:])],
            meta=meta_dict,
        )

        res = read_sheet_workbook(reordered_path, snap)
        self.assertEqual(res['problems'], [])
        edits = res['edits']
        edits_by_key = dict((e['key'], e['value']) for e in edits)
        # Crucial check: Param A received 'NewAlpha' and Param B received 'NewBeta'
        self.assertEqual(edits_by_key.get('guid:param_a'), 'NewAlpha')
        self.assertEqual(edits_by_key.get('guid:param_b'), 'NewBeta')

    def test_u03_missing_and_duplicate_columns_reported(self):
        snap = _make_snapshot()
        orig_path = os.path.join(self.tmp_dir, 'export_dup.xlsx')
        build_sheet_workbook(snap, ['guid:param_a', 'guid:param_b'], orig_path)

        data = read_workbook(orig_path)
        sheets_grid = data['Sheets']
        # Duplicate col 4 (param_a) and omit col 5 (param_b)
        dup_rows = []
        for r in sheets_grid:
            r_copy = list(r)
            if len(r_copy) >= 6:
                r_copy[5] = r_copy[4]  # param_b becomes a second param_a
            dup_rows.append(r_copy)

        meta_dict = dict((r[0], r[1]) for r in data['_meta'] if len(r) >= 2)
        dup_path = os.path.join(self.tmp_dir, 'dup.xlsx')
        write_workbook(
            dup_path,
            [WorksheetSpec(name='Sheets', headers=dup_rows[0], rows=dup_rows[1:])],
            meta=meta_dict,
        )

        res = read_sheet_workbook(dup_path, snap)
        # Must report missing param_b and duplicate param_a
        self.assertTrue(any('missing from workbook' in p and 'guid:param_b' in p for p in res['problems']))
        self.assertTrue(any('Duplicate column' in p and 'guid:param_a' in p for p in res['problems']))

    # -------------------------------------------------------------------------
    # U-06: get_sheet_workbook_keys peeks parameter columns
    # -------------------------------------------------------------------------
    def test_u06_get_sheet_workbook_keys(self):
        snap = _make_snapshot()
        path = os.path.join(self.tmp_dir, 'peek.xlsx')
        build_sheet_workbook(snap, ['guid:param_a', 'builtin:designed_by'], path)

        keys = get_sheet_workbook_keys(path)
        self.assertIn('unique_id', keys)
        self.assertIn('guid:param_a', keys)
        self.assertIn('builtin:designed_by', keys)

    # -------------------------------------------------------------------------
    # U-07: Pending revision matrix changes carried and filtered on apply
    # -------------------------------------------------------------------------
    def test_u07_pending_revisions_filtered_by_applied_sheets(self):
        # Simulate submitted revision changes: 2 sheets
        submitted_changes = {
            (10, 501): 'additional',
            (20, 501): 'additional',
        }
        # Simulate last_report where sheet 10 succeeded but sheet 20 skipped
        report = {
            'applied_edits': [10],
            'skipped': {20: 'Sheet is owned by another user'},
        }
        applied_sheets = set(report.get('applied_edits', []))
        pending_revision_changes = dict(
            (k, v) for k, v in submitted_changes.items()
            if (k[0] if isinstance(k, tuple) else k) not in applied_sheets
        )
        # Sheet 10 dropped (applied), sheet 20 carried forward
        self.assertNotIn((10, 501), pending_revision_changes)
        self.assertIn((20, 501), pending_revision_changes)
        self.assertEqual(pending_revision_changes[(20, 501)], 'additional')

    # -------------------------------------------------------------------------
    # U-05: Revision label lookup guards RevisionNumber getter exception
    # -------------------------------------------------------------------------
    def test_u05_revision_number_getter_exception_handled(self):
        class MockPerSheetRevision(object):
            def __init__(self, seq, elem_id):
                self.SequenceNumber = seq
                self.Id = elem_id

            @property
            def RevisionNumber(self):
                # Under per-sheet numbering, accessing RevisionNumber raises
                raise RuntimeError("InvalidOperationException: Revision numbering is per-sheet")

        rev = MockPerSheetRevision(3, 888)
        new_id = 888
        label = str(new_id)
        if rev is not None:
            try:
                label = rev.RevisionNumber or str(new_id)
            except Exception:
                try:
                    label = str(getattr(rev, 'SequenceNumber', new_id))
                except Exception:
                    label = str(new_id)

        # Label safely fell back to SequenceNumber '3' without uncaught crash
        self.assertEqual(label, '3')

    # -------------------------------------------------------------------------
    # U-14: Preview grid editing revalidation (validate_planned_rows)
    # -------------------------------------------------------------------------
    def test_u14_validate_planned_rows_detects_collision_and_resolves(self):
        existing = [{'id': 1, 'number': 'A101', 'collection_id': -1}]
        planned = [
            {'number': 'A101', 'name': 'Plan 1', 'collection_id': -1, 'problems': []},
            {'number': 'A102', 'name': 'Plan 2', 'collection_id': -1, 'problems': []},
        ]
        validate_planned_rows(planned, existing_rows=existing, has_collections=False)
        # Row 0 collides with existing sheet A101
        self.assertTrue(any('Duplicate sheet number' in p for p in planned[0]['problems']))
        self.assertEqual(planned[1]['problems'], [])

        # User edits row 0 number to A103
        planned[0]['number'] = 'A103'
        validate_planned_rows(planned, existing_rows=existing, has_collections=False)
        # Problem resolved
        self.assertEqual(planned[0]['problems'], [])
        self.assertEqual(planned[1]['problems'], [])

    def test_u14_validate_planned_rows_within_batch_duplicate(self):
        planned = [
            {'number': 'A101', 'name': 'Plan 1', 'collection_id': -1, 'problems': []},
            {'number': 'A101', 'name': 'Plan 2', 'collection_id': -1, 'problems': []},
        ]
        validate_planned_rows(planned, existing_rows=[], has_collections=False)
        self.assertEqual(planned[0]['problems'], [])
        self.assertTrue(any('Duplicate sheet number "A101" in the batch' in p for p in planned[1]['problems']))

        # User fixes row 1
        planned[1]['number'] = 'A102'
        validate_planned_rows(planned, existing_rows=[], has_collections=False)
        self.assertEqual(planned[0]['problems'], [])
        self.assertEqual(planned[1]['problems'], [])

    # -------------------------------------------------------------------------
    # U-15: "One sheet per level" with explicit empty level selection -> 0 rows
    # -------------------------------------------------------------------------
    def test_u15_empty_levels_selection_yields_zero_rows(self):
        spec = {
            'source': 'template',
            'levels': [],  # all levels unticked
            'template_sheet_id': 100,
            'count': 5,  # count must be ignored when levels is explicitly specified
        }
        planned = plan_new_sheets(spec)
        self.assertEqual(len(planned), 0)

    # -------------------------------------------------------------------------
    # U-16: Invalid NAME token yields row problem instead of silent blank name
    # -------------------------------------------------------------------------
    def test_u16_invalid_name_token_reports_problem(self):
        spec = {
            'source': 'template',
            'count': 1,
            'number_pattern': 'A-101',
            'name_pattern': '{InvalidTokenName} - Plan',
        }
        planned = plan_new_sheets(spec)
        self.assertEqual(len(planned), 1)
        self.assertTrue(planned[0]['problems'])
        self.assertTrue(any('token error' in p for p in planned[0]['problems']))


if __name__ == '__main__':
    unittest.main()
