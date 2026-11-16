#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for Sheet Studio phases P5 (New Sheets & Placeholders), P6 (Revisions),
and P7 (View/Sheet Sets) pure logic and view models.
"""
import copy
import os
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'dev-scripts'))
import revit_stubs
revit_stubs.install()

sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
BUNDLE_DIR = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel', 'col1.stack', 'Sheet Studio.pushbutton')
sys.path.insert(0, BUNDLE_DIR)

from ss_new_sheets import (
    format_number_preview,
    create_blank_excel_template,
    PlannedSheetRow,
)
from ss_revisions import (
    MatrixCellViewModel,
    compute_matrix_cell,
    apply_batch_revision_toggle,
)
from ss_sets import validate_new_set_name
from bainona.revisions_engine import (
    build_matrix,
    stage_toggle,
    preview_current_revisions,
)
from bainona.sheet_sets import add_members, remove_members


class TestNewSheetsPureLogic(unittest.TestCase):
    """Tests for P5 pure number formatting, Excel template creation, and row view-model."""

    def test_format_number_preview_sequence(self):
        # 5 items with prefix, padding and step
        res = format_number_preview('A-', 101, 1, 3, 5)
        self.assertEqual(res, u'A-101, A-102 \u2026 A-105')

    def test_format_number_preview_short_sequence(self):
        # 2 or 3 items: full list
        res = format_number_preview('S-', 1, 1, 2, 2)
        self.assertEqual(res, u'S-01, S-02')

        res3 = format_number_preview('M-', 10, 5, 2, 3)
        self.assertEqual(res3, u'M-10, M-15, M-20')

    def test_format_number_preview_single(self):
        res = format_number_preview('E-', 500, 1, 3, 1)
        self.assertEqual(res, u'E-500')

    def test_format_number_preview_padding(self):
        # start=1, pad=4 -> 0001
        res = format_number_preview('SHEET-', 1, 1, 4, 1)
        self.assertEqual(res, u'SHEET-0001')

    def test_format_number_preview_robust_to_bad_inputs(self):
        res = format_number_preview(None, 'bad_start', 'bad_step', 'bad_pad', 2)
        self.assertEqual(res, u'1, 2')

    def test_create_blank_excel_template(self):
        tmp_dir = tempfile.mkdtemp()
        try:
            file_path = os.path.join(tmp_dir, 'template.xlsx')
            ok = create_blank_excel_template(file_path)
            self.assertTrue(ok)
            self.assertTrue(os.path.isfile(file_path))
            self.assertGreater(os.path.getsize(file_path), 500)

            # Inspect zip contents
            with zipfile.ZipFile(file_path, 'r') as zf:
                namelist = zf.namelist()
                self.assertIn('[Content_Types].xml', namelist)
                self.assertIn('xl/workbook.xml', namelist)
                self.assertIn('xl/worksheets/sheet1.xml', namelist)
        finally:
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_planned_sheet_row_valid(self):
        raw = {
            'number': 'A-101',
            'name': 'Ground Floor Plan',
            'title_block_type_id': 1234,
            'title_block_label': 'A1 Metric',
            'views': ['Level 00', 'Level 01'],
            'is_placeholder': False,
            'problems': [],
        }
        row = PlannedSheetRow(raw)
        self.assertEqual(row.Number, 'A-101')
        self.assertEqual(row.Name, 'Ground Floor Plan')
        self.assertEqual(row.TitleBlock, 'A1 Metric')
        self.assertEqual(row.Views, ['Level 00', 'Level 01'])
        self.assertEqual(row.ViewsText, '2')
        self.assertFalse(row.HasProblems)
        self.assertEqual(row.Problems, [])

        d = row.to_dict()
        self.assertEqual(d['number'], 'A-101')
        self.assertEqual(d['name'], 'Ground Floor Plan')
        self.assertEqual(d['title_block_type_id'], 1234)

    def test_planned_sheet_row_with_problems(self):
        raw = {
            'number': 'A-101',
            'name': 'Ground Floor Plan',
            'title_block_type_id': None,
            'title_block_label': u'—',
            'view_ids': [],
            'views_summary': '',
            'is_placeholder': False,
            'problems': ['Sheet number already exists', 'Title block is required'],
        }
        row = PlannedSheetRow(raw)
        self.assertTrue(row.HasProblems)
        self.assertIn('Sheet number already exists', row.Problems)
        self.assertIn('Sheet number already exists', row.Tooltip)


class TestRevisionsMatrixPureLogic(unittest.TestCase):
    """Tests for P6 Matrix cell view models, batch revision staging, and toggle rules."""

    def setUp(self):
        self.revisions = [
            {'id': 1, 'sequence': 1, 'number': 'P01', 'date': '2026-01-01', 'description': 'Prelim', 'issued': True},
            {'id': 2, 'sequence': 2, 'number': 'C01', 'date': '2026-02-01', 'description': 'Tender', 'issued': False},
            {'id': 3, 'sequence': 3, 'number': 'C02', 'date': '2026-03-01', 'description': 'Construction', 'issued': False},
        ]
        self.revisions_by_id = dict((r['id'], r) for r in self.revisions)

    def test_matrix_cell_view_model_states(self):
        cell_cloud = MatrixCellViewModel('cloud')
        self.assertTrue(cell_cloud.is_cloud)
        self.assertEqual(cell_cloud.text, u'●')
        self.assertIn('cloud', cell_cloud.tooltip.lower())

        cell_add = MatrixCellViewModel('additional', is_staged=True)
        self.assertTrue(cell_add.is_additional)
        self.assertEqual(cell_add.text, u'✓')
        self.assertTrue(cell_add.is_staged)

        cell_none = MatrixCellViewModel('none')
        self.assertTrue(cell_none.is_none)
        self.assertEqual(cell_none.text, u'')

    def test_compute_matrix_cell(self):
        base_matrix = {(10, 1): 'cloud', (10, 2): 'additional', (10, 3): 'none'}
        staged_edits = {(10, 3): 'additional'}

        # Cloud cell
        vm1 = compute_matrix_cell(10, 1, base_matrix, staged_edits, self.revisions_by_id)
        self.assertEqual(vm1.state, 'cloud')
        self.assertEqual(vm1.text, u'●')
        self.assertFalse(vm1.is_staged)

        # Unstaged additional cell
        vm2 = compute_matrix_cell(10, 2, base_matrix, staged_edits, self.revisions_by_id)
        self.assertEqual(vm2.state, 'additional')
        self.assertEqual(vm2.text, u'✓')
        self.assertFalse(vm2.is_staged)

        # Staged additional cell
        vm3 = compute_matrix_cell(10, 3, base_matrix, staged_edits, self.revisions_by_id)
        self.assertEqual(vm3.state, 'additional')
        self.assertEqual(vm3.text, u'✓')
        self.assertTrue(vm3.is_staged)

    def test_apply_batch_revision_toggle_add(self):
        # Sheet 1 has cloud rev 2
        # Sheet 2 has none
        # Sheet 3 has additional rev 2 already
        rows = [{'id': 1}, {'id': 2}, {'id': 3}]
        base_matrix = {(1, 2): 'cloud', (2, 2): 'none', (3, 2): 'additional'}
        staged = {}

        new_staged, applied, skipped = apply_batch_revision_toggle(
            rows, 2, 'add', base_matrix, staged, self.revisions_by_id
        )

        self.assertEqual(applied, 1)  # only sheet 2 was toggled to 'additional'
        self.assertEqual(skipped, 1)  # sheet 1 is locked by cloud
        self.assertEqual(new_staged, {(2, 2): 'additional'})

    def test_apply_batch_revision_toggle_remove(self):
        rows = [{'id': 1}, {'id': 2}, {'id': 3}]
        base_matrix = {(1, 2): 'cloud', (2, 2): 'none', (3, 2): 'additional'}
        staged = {}

        new_staged, applied, skipped = apply_batch_revision_toggle(
            rows, 2, 'remove', base_matrix, staged, self.revisions_by_id
        )

        self.assertEqual(applied, 1)  # only sheet 3 was removed
        self.assertEqual(skipped, 1)  # sheet 1 is locked by cloud
        self.assertEqual(new_staged, {(3, 2): 'none'})

    def test_apply_batch_revision_toggle_issued_locked(self):
        # Rev 1 is issued: true
        rows = [{'id': 1}, {'id': 2}]
        base_matrix = {(1, 1): 'none', (2, 1): 'none'}
        staged = {}

        new_staged, applied, skipped = apply_batch_revision_toggle(
            rows, 1, 'add', base_matrix, staged, self.revisions_by_id
        )

        self.assertEqual(applied, 0)
        self.assertEqual(skipped, 2)
        self.assertEqual(new_staged, {})

    def test_preview_current_revisions_live(self):
        rows = [{'id': 100, 'cloud_revision_ids': [], 'additional_revision_ids': [2]}]
        matrix_res = build_matrix(rows, self.revisions)
        base = matrix_res['matrix']

        # Currently rev 2 (C01)
        prev = preview_current_revisions(base, self.revisions)
        self.assertEqual(prev[100]['number'], 'C01')

        # Stage addition of rev 3 (C02, higher seq)
        prev_staged = preview_current_revisions(base, self.revisions, {(100, 3): 'additional'})
        self.assertEqual(prev_staged[100]['number'], 'C02')


class TestSheetSetsPureLogic(unittest.TestCase):
    """Tests for P7 View/Sheet Sets name validation and member manipulation."""

    def test_validate_new_set_name_empty(self):
        valid, dup, msg = validate_new_set_name('', existing_names=['Set A'])
        self.assertFalse(valid)
        self.assertFalse(dup)
        self.assertIn('empty', msg.lower())

    def test_validate_new_set_name_valid(self):
        valid, dup, msg = validate_new_set_name('Tender Package 1', existing_names=['Set A', 'Set B'])
        self.assertTrue(valid)
        self.assertFalse(dup)
        self.assertEqual(msg, '')

    def test_validate_new_set_name_duplicate_no_overwrite(self):
        valid, dup, msg = validate_new_set_name('Set A', existing_names=['Set A', 'Set B'], allow_overwrite=False)
        self.assertFalse(valid)
        self.assertTrue(dup)
        self.assertIn('already exists', msg)

    def test_validate_new_set_name_duplicate_with_overwrite(self):
        valid, dup, msg = validate_new_set_name('set a', existing_names=['Set A', 'Set B'], allow_overwrite=True)
        self.assertTrue(valid)
        self.assertTrue(dup)
        self.assertIn('replaced', msg)

    def test_set_member_union_and_difference(self):
        existing = [101, 102, 103]
        ticked = [103, 104, 105]

        # Union
        merged = add_members(existing, ticked)
        self.assertEqual(sorted(merged), [101, 102, 103, 104, 105])

        # Difference
        rem = remove_members(merged, [101, 105])
        self.assertEqual(sorted(rem), [102, 103, 104])


if __name__ == '__main__':
    unittest.main()
