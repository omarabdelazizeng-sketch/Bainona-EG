# -*- coding: utf-8 -*-
"""Unit tests for pure Python logic of Bainona Excel Table (lib/bainona/excel_table_logic.py).

Covers:
- Range parsing (A1:F20, 1x1 cell, whole sheet, named ranges rejected)
- Trailing blank trimming (empty cells, trailing blanks, 1x1 empty cell preserved)
- Column widths and row heights (including Arabic text and multi-line cells)
- Table layout (text placements, header bold, alignments, internal grid lines, outer border)
- Merged cells
- Link record schema v1 (create, validate, status, JSON persistence)
"""

from __future__ import division

import io
import os
import shutil
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona import excel_table_logic as et


try:
    text_type = unicode
except NameError:
    text_type = str


class TestRangeParsing(unittest.TestCase):
    def test_col_letter_conversions(self):
        self.assertEqual(et.col_to_letter(0), 'A')
        self.assertEqual(et.col_to_letter(25), 'Z')
        self.assertEqual(et.col_to_letter(26), 'AA')
        self.assertEqual(et.col_to_letter(27), 'AB')
        self.assertEqual(et.col_to_letter(51), 'AZ')
        self.assertEqual(et.col_to_letter(52), 'BA')

        self.assertEqual(et.letter_to_col('A'), 0)
        self.assertEqual(et.letter_to_col('z'), 25)
        self.assertEqual(et.letter_to_col('AA'), 26)
        self.assertEqual(et.letter_to_col('ab'), 27)

        with self.assertRaises(ValueError):
            et.col_to_letter(-1)
        with self.assertRaises(ValueError):
            et.letter_to_col('123')

    def test_parse_cell_ref(self):
        self.assertEqual(et.parse_cell_ref('A1'), (0, 0))
        self.assertEqual(et.parse_cell_ref('$B$10'), (9, 1))
        self.assertEqual(et.parse_cell_ref('f5'), (4, 5))

        with self.assertRaises(ValueError):
            et.parse_cell_ref('INVALID')

    def test_parse_range_standard(self):
        # A1:F20 -> rows 0..19, cols 0..5
        r1, c1, r2, c2 = et.parse_range('A1:F20')
        self.assertEqual((r1, c1, r2, c2), (0, 0, 19, 5))

        # Reversed bounds: F20:A1
        r1, c1, r2, c2 = et.parse_range('F20:A1')
        self.assertEqual((r1, c1, r2, c2), (0, 0, 19, 5))

        # With dollar signs: $A$1:$C$5
        r1, c1, r2, c2 = et.parse_range('$A$1:$C$5')
        self.assertEqual((r1, c1, r2, c2), (0, 0, 4, 2))

    def test_parse_range_1x1(self):
        # Single cell range: A1
        r1, c1, r2, c2 = et.parse_range('A1')
        self.assertEqual((r1, c1, r2, c2), (0, 0, 0, 0))

        # Single cell range: C10
        r1, c1, r2, c2 = et.parse_range('C10')
        self.assertEqual((r1, c1, r2, c2), (9, 2, 9, 2))

    def test_parse_range_whole_sheet(self):
        # None or empty string or whole
        self.assertEqual(et.parse_range(None, total_rows=50, total_cols=10), (0, 0, 49, 9))
        self.assertEqual(et.parse_range('', total_rows=20, total_cols=5), (0, 0, 19, 4))
        self.assertEqual(et.parse_range('whole', total_rows=30, total_cols=8), (0, 0, 29, 7))

    def test_parse_range_named_range_out_of_scope(self):
        # Named ranges should explicitly raise ValueError stating out of scope for v1
        with self.assertRaises(ValueError) as ctx:
            et.parse_range('MyCustomTable')
        self.assertIn('Named ranges are out of scope for v1', str(ctx.exception))

        with self.assertRaises(ValueError) as ctx:
            et.parse_range('Summary_Table_2026')
        self.assertIn('Named ranges are out of scope for v1', str(ctx.exception))


class TestExtractAndTrim(unittest.TestCase):
    def test_extract_range(self):
        matrix = [
            [u'A1', u'B1', u'C1'],
            [u'A2', u'B2', u'C2'],
            [u'A3', u'B3', u'C3'],
        ]
        sliced = et.extract_range(matrix, 'B1:C2')
        self.assertEqual(sliced, [
            [u'B1', u'C1'],
            [u'B2', u'C2']
        ])

    def test_trim_trailing_empty(self):
        cells = [
            [u'Header1', u'Header2', u'', u'   '],
            [u'Val1', u'Val2', u'', u''],
            [u'', u'', u'', u''],
            [u'   ', u'', u'', u''],
        ]
        trimmed = et.trim_trailing_empty(cells)
        expected = [
            [u'Header1', u'Header2'],
            [u'Val1', u'Val2'],
        ]
        self.assertEqual(trimmed, expected)

    def test_trim_trailing_preserves_internal_blanks(self):
        cells = [
            [u'Col1', u'Col2', u'Col3', u''],
            [u'A', u'', u'C', u''],
            [u'D', u'E', u'F', u''],
            [u'', u'', u'', u''],
        ]
        trimmed = et.trim_trailing_empty(cells)
        expected = [
            [u'Col1', u'Col2', u'Col3'],
            [u'A', u'', u'C'],
            [u'D', u'E', u'F'],
        ]
        self.assertEqual(trimmed, expected)

    def test_trim_1x1_empty_cell(self):
        # A 1x1 table that has an empty cell must remain a 1x1 table
        cells = [[u'']]
        trimmed = et.trim_trailing_empty(cells, keep_min_1x1=True)
        self.assertEqual(trimmed, [[u'']])

        # All empty cells in a 3x3 table with keep_min_1x1
        all_empty = [[u'', u''], [u'', u'']]
        trimmed_empty = et.trim_trailing_empty(all_empty, keep_min_1x1=True)
        self.assertEqual(trimmed_empty, [[u'']])


class TestDimensionsAndArabic(unittest.TestCase):
    def test_column_widths_scale_and_clamps(self):
        cells = [
            [u'Short', u'This is a longer cell content'],
            [u'S', u'Val'],
        ]
        widths = et.compute_column_widths(cells, scale=2.0, min_width=20.0, max_width=100.0, padding_x=2.0)
        # Col 0: 'Short' (5 chars) -> 5 * 2 + 4 = 14 -> clamped to min_width 20.0
        self.assertEqual(widths[0], 20.0)
        # Col 1: 'This is a longer cell content' (29 chars) -> 29 * 2 + 4 = 62.0 -> within bounds
        self.assertEqual(widths[1], 62.0)

    def test_arabic_text_handling(self):
        # Arabic text: string lengths and character counting
        arabic_text = u'جدول الكميات والتكاليف الإنشائية'
        cells = [
            [u'الكود', arabic_text],
            [u'C-01', u'خرسانة مسلحة للقواعد'],
        ]
        widths = et.compute_column_widths(cells, scale=2.5, min_width=20.0, max_width=200.0, padding_x=3.0)
        self.assertGreater(widths[1], widths[0])
        self.assertGreaterEqual(widths[0], 20.0)

    def test_row_heights_multiline(self):
        cells = [
            [u'Single line', u'Two\nLines'],
            [u'Three\nLines\nHere', u'Single'],
        ]
        heights = et.compute_row_heights(cells, base_height=8.0, line_height=4.5)
        # Row 0: max lines 2 -> 8.0 + 1 * 4.5 = 12.5
        self.assertEqual(heights[0], 12.5)
        # Row 1: max lines 3 -> 8.0 + 2 * 4.5 = 17.0
        self.assertEqual(heights[1], 17.0)


class TestTableLayout(unittest.TestCase):
    def test_layout_structure_and_unpacking(self):
        cells = [
            [u'Header A', u'Header B'],
            [u'Data 1', u'Data 2'],
            [u'Data 3', u'Data 4'],
        ]
        res = et.layout(cells, {'header_bold': True, 'scale': 3.0})

        # Test tuple unpacking: texts, lines, borders = layout(...)
        texts, lines, borders = res
        self.assertEqual(len(texts), 6)
        self.assertEqual(len(borders), 4)
        # 3 rows -> 2 internal horizontal lines, 2 cols -> 1 internal vertical line = 3 grid lines
        self.assertEqual(len(lines), 3)

        # Header bold verification
        header_placements = [p for p in texts if p.row == 0]
        body_placements = [p for p in texts if p.row > 0]
        self.assertTrue(all(p.bold for p in header_placements))
        self.assertTrue(all(not p.bold for p in body_placements))

        # Check border lines are the outer bounding box
        total_w = res.total_width
        total_h = res.total_height
        self.assertGreater(total_w, 0.0)
        self.assertGreater(total_h, 0.0)
        self.assertIn(((0.0, 0.0), (round(total_w, 4), 0.0)), borders)
        self.assertIn(((0.0, round(-total_h, 4)), (round(total_w, 4), round(-total_h, 4))), borders)

    def test_alignments(self):
        cells = [[u'Left'], [u'Centre'], [u'Right']]

        # Left alignment
        res_left = et.layout(cells, {'alignment': 'left', 'padding_x': 2.0})
        self.assertEqual(res_left.text_placements[0].alignment, 'left')
        self.assertEqual(res_left.text_placements[0].x, 2.0)

        # Centre alignment
        res_centre = et.layout(cells, {'alignment': 'centre', 'min_col_width': 40.0})
        self.assertEqual(res_centre.text_placements[0].alignment, 'centre')
        self.assertEqual(res_centre.text_placements[0].x, 20.0)

        # Right alignment
        res_right = et.layout(cells, {'alignment': 'right', 'min_col_width': 50.0, 'padding_x': 3.0})
        self.assertEqual(res_right.text_placements[0].alignment, 'right')
        self.assertEqual(res_right.text_placements[0].x, 47.0)

    def test_merged_cells(self):
        # 3x3 table with a merge on row 0 across cols 0 and 1 (A1:B1)
        cells = [
            [u'Merged Title', u'', u'Col 3'],
            [u'Val 1', u'Val 2', u'Val 3'],
        ]
        merges = ['A1:B1']
        res = et.layout(cells, {'merges': merges, 'alignment': 'centre'})

        # In row 0, cell (0, 1) is covered, so only (0, 0) and (0, 2) produce text placements
        row0_texts = [p for p in res.text_placements if p.row == 0]
        self.assertEqual(len(row0_texts), 2)
        self.assertEqual(row0_texts[0].text, u'Merged Title')
        # Merged cell center should span across col 0 and col 1
        expected_center = (res.col_widths[0] + res.col_widths[1]) / 2.0
        self.assertAlmostEqual(row0_texts[0].x, expected_center, places=3)


class TestLinkRecords(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix='bainona-test-links-')
        self.json_path = os.path.join(self.test_dir, 'links.json')
        self.excel_file = os.path.join(self.test_dir, 'sample.xlsx')
        with io.open(self.excel_file, 'wb') as f:
            f.write(b'dummy content')

    def tearDown(self):
        shutil.rmtree(self.test_dir)

    def test_create_and_validate_record(self):
        rec = et.create_link_record(
            source_path=self.excel_file,
            sheet='Sheet1',
            range_str='A1:D10',
            view_unique_id='view-uid-123',
            text_type='Bainona 2.5mm',
            line_style='Thin Lines',
            border_style='Wide Lines',
            scale=2.5,
            header_bold=True
        )
        is_valid, missing = et.validate_link_record(rec)
        self.assertTrue(is_valid)
        self.assertEqual(missing, [])
        self.assertEqual(rec['sheet'], 'Sheet1')
        self.assertEqual(rec['range'], 'A1:D10')
        self.assertEqual(rec['scale'], 2.5)
        self.assertTrue(rec['header_bold'])
        self.assertGreater(rec['source_mtime'], 0.0)

    def test_save_and_load_records(self):
        rec = et.create_link_record(
            source_path=self.excel_file,
            sheet='Sheet1',
            range_str='A1:F20',
            view_unique_id='uid-view-abc',
            text_type='TextType1',
            line_style='LineStyle1',
            border_style='BorderStyle1',
            scale=3.0,
            header_bold=False
        )
        records = {'uid-view-abc': rec}
        et.save_link_records(records, self.json_path)

        loaded = et.load_link_records(self.json_path)
        self.assertEqual(len(loaded), 1)
        self.assertIn('uid-view-abc', loaded)
        self.assertEqual(loaded['uid-view-abc']['scale'], 3.0)
        self.assertFalse(loaded['uid-view-abc']['header_bold'])

    def test_link_status_scenarios(self):
        rec = et.create_link_record(
            source_path=self.excel_file,
            sheet='Sheet1',
            range_str='A1:D5',
            view_unique_id='uid-1',
            text_type='T',
            line_style='L',
            border_style='B',
            scale=2.5,
            header_bold=True
        )

        # 1. Up to date
        self.assertEqual(et.get_link_status(rec), 'Up to date')

        # 2. Source changed
        time.sleep(1.05)
        with io.open(self.excel_file, 'wb') as f:
            f.write(b'modified content')
        self.assertEqual(et.get_link_status(rec), 'Source changed')

        # 3. Source missing
        rec_missing = dict(rec)
        rec_missing['source_path'] = os.path.join(self.test_dir, 'non_existent.xlsx')
        self.assertEqual(et.get_link_status(rec_missing), 'Source missing')

        # 4. View deleted (simulated with dummy doc)
        class FakeDoc(object):
            def GetElement(self, uid):
                return None
        self.assertEqual(et.get_link_status(rec, doc=FakeDoc()), 'View deleted')


if __name__ == '__main__':
    unittest.main()
