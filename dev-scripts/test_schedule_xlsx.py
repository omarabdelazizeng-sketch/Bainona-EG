#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests for schedule_xlsx.py (Sheet Studio P9 schedules to Excel engine)."""

import os
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.schedule_xlsx import (
    feet_to_excel_column_width,
    grid_to_sheet,
    parse_numeric_value,
    read_schedule,
    write_schedules_workbook,
)
from bainona.xlsx_core import (
    read_workbook,
    validate_xlsx_structure,
)


class FakeTableMergedCell(object):
    """Offline mock for Revit API TableMergedCell."""

    def __init__(self, top, left, bottom, right):
        self.Top = top
        self.Left = left
        self.Bottom = bottom
        self.Right = right


class FakeTableSectionData(object):
    """Offline mock for Revit API TableSectionData."""

    def __init__(self, rows, merges=None, column_widths=None, first_row=0, first_col=0):
        self._rows = [list(r) for r in rows]
        self.NumberOfRows = len(self._rows)
        self.NumberOfColumns = len(self._rows[0]) if self._rows else 0
        self.FirstRowNumber = first_row
        self.FirstColumnNumber = first_col
        self._merges = merges or {}  # {(r, c): FakeTableMergedCell}
        self._col_widths = column_widths or [0.15] * self.NumberOfColumns

    def GetCellText(self, row, col):
        r_idx = row - self.FirstRowNumber
        c_idx = col - self.FirstColumnNumber
        if 0 <= r_idx < len(self._rows) and 0 <= c_idx < len(self._rows[r_idx]):
            return self._rows[r_idx][c_idx]
        return u''

    def GetMergedCell(self, row, col):
        return self._merges.get((row, col), None)

    def GetColumnWidth(self, col):
        c_idx = col - self.FirstColumnNumber
        if 0 <= c_idx < len(self._col_widths):
            return self._col_widths[c_idx]
        return 0.15


class FakeTableData(object):
    """Offline mock for Revit API TableData."""

    def __init__(self, sections=None):
        self._sections = dict(sections or {})

    def GetSectionData(self, section_type):
        return self._sections.get(section_type, None)


class FakeScheduleDefinition(object):
    """Offline mock for Revit API ScheduleDefinition."""

    def __init__(self, is_itemized=True):
        self.IsItemized = is_itemized


class FakeViewSchedule(object):
    """Offline mock for Revit API ViewSchedule."""

    def __init__(self, name='Door Schedule', table_data=None, is_itemized=True,
                 is_revision=False):
        self.Name = name
        self._table_data = table_data
        self.Definition = FakeScheduleDefinition(is_itemized=is_itemized)
        self.IsTitleblockRevisionSchedule = is_revision

    def GetTableData(self):
        return self._table_data

    def GetCellText(self, section_type, row, col):
        if self._table_data:
            sec = self._table_data.GetSectionData(section_type)
            if sec:
                return sec.GetCellText(row, col)
        return u''


class FakePanelScheduleView(object):
    """Offline mock for Revit API PanelScheduleView."""

    def __init__(self, name='Panel Schedule LP-1'):
        self.Name = name


class ScheduleXlsxTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix='bainona_sched_test_')

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_numeric_parsing(self):
        # Pure integers and decimals
        self.assertEqual(parse_numeric_value('12.50'), 12.5)
        self.assertEqual(parse_numeric_value('-3.14'), -3.14)
        self.assertEqual(parse_numeric_value('1,234'), 1234)
        self.assertEqual(parse_numeric_value('1,234,567'), 1234567)
        self.assertEqual(parse_numeric_value('1,234.50'), 1234.5)
        self.assertEqual(parse_numeric_value('0'), 0)
        self.assertEqual(parse_numeric_value('0.0'), 0.0)

        # Leading zeros must stay text!
        self.assertEqual(parse_numeric_value('001'), '001')
        self.assertEqual(parse_numeric_value('00'), '00')
        self.assertEqual(parse_numeric_value('0123'), '0123')
        self.assertEqual(parse_numeric_value('-007'), '-007')

        # Values with units must stay text!
        self.assertEqual(parse_numeric_value('45 m²'), '45 m²')
        self.assertEqual(parse_numeric_value('100 mm'), '100 mm')
        self.assertEqual(parse_numeric_value('12.5 kg'), '12.5 kg')
        self.assertEqual(parse_numeric_value('3500 VA'), '3500 VA')
        self.assertEqual(parse_numeric_value('24 V'), '24 V')

        # Text strings, codes, and Arabic
        self.assertEqual(parse_numeric_value('A-101'), 'A-101')
        self.assertEqual(parse_numeric_value('Level 1'), 'Level 1')
        self.assertEqual(parse_numeric_value(u'غرفة نوم'), u'غرفة نوم')

        # Comma decimal symbol mode
        self.assertEqual(parse_numeric_value('12,50', decimal_symbol=','), 12.5)
        self.assertEqual(parse_numeric_value('1.234', decimal_symbol=','), 1234)
        self.assertEqual(parse_numeric_value('1.234,50', decimal_symbol=','), 1234.5)

    def test_feet_to_excel_column_width(self):
        self.assertEqual(feet_to_excel_column_width(0.20), 20.0)
        self.assertEqual(feet_to_excel_column_width(0.15), 15.0)
        self.assertEqual(feet_to_excel_column_width(0.05), 8.0)  # Clamped to minimum 8.0
        self.assertEqual(feet_to_excel_column_width(None), 12.0)
        self.assertEqual(feet_to_excel_column_width(0.0), 8.0)

    def test_grid_to_sheet_and_workbook_export(self):
        # Build fake grid with header, body, summary, merges, Arabic, leading zeros
        grid = {
            'name': 'Room Schedule',
            'sections': [
                {
                    'kind': 'header',
                    'rows': [
                        [u'جدول الغرف - المبنى الرئيسي', '', ''],
                        ['Number', 'Name', 'Area'],
                    ],
                },
                {
                    'kind': 'body',
                    'rows': [
                        ['001', u'مكتب الإدارة', '12.50'],
                        ['002', u'قاعة اجتماعات', '45.00'],
                        ['103', 'Mechanical Room', '1,234.00'],
                        ['104', 'Storage', '15 m²'],  # Has units -> stays text
                    ],
                },
                {
                    'kind': 'summary',
                    'rows': [
                        ['Total', '', '1,291.50'],
                    ],
                },
            ],
            'merges': [
                (0, 0, 1, 3),  # Title spans 3 columns
                (6, 0, 1, 2),  # Summary 'Total' spans 2 columns
            ],
            'column_widths_ft': [0.12, 0.25, 0.15],
            'is_itemized': True,
        }

        # Convert to WorksheetSpec
        spec = grid_to_sheet(grid, parse_numbers=True)
        self.assertEqual(spec.name, 'Room Schedule')
        self.assertEqual(len(spec.rows), 7)  # 2 header + 4 body + 1 summary
        self.assertEqual(spec.bold_rows, {0, 1})
        self.assertEqual(len(spec.merges), 2)
        self.assertEqual(spec.merges[0], (0, 0, 1, 3))
        self.assertEqual(spec.column_widths[0], 12.0)
        self.assertEqual(spec.column_widths[1], 25.0)

        # Body numbers parsed:
        self.assertEqual(spec.rows[2][0], '001')  # Leading zero preserved!
        self.assertEqual(spec.rows[2][2], 12.5)   # Parsed to float!
        self.assertEqual(spec.rows[3][2], 45.0)
        self.assertEqual(spec.rows[4][2], 1234.0) # Thousands comma parsed!
        self.assertEqual(spec.rows[5][2], '15 m²')  # Units preserved as text!

        # Write workbook
        out_path = os.path.join(self.test_dir, 'schedules.xlsx')
        write_schedules_workbook([grid], out_path)

        # 1. Structural XML and relationship validation
        is_valid, missing = validate_xlsx_structure(out_path)
        self.assertTrue(is_valid, "Structure validation failed: {0}".format(missing))

        # 2. Inspect raw OpenXML to verify mergeCells tag order & attributes
        with zipfile.ZipFile(out_path, 'r') as zf:
            sheet_xml = zf.read('xl/worksheets/sheet1.xml').decode('utf-8')
            self.assertIn('<mergeCells count="2">', sheet_xml)
            self.assertIn('<mergeCell ref="A1:C1"/>', sheet_xml)
            self.assertIn('<mergeCell ref="A7:B7"/>', sheet_xml)
            # Verify freeze pane exists (ySplit="2" for 2 header rows)
            self.assertIn('ySplit="2"', sheet_xml)

        # 3. Re-read using reader
        data = read_workbook(out_path)
        self.assertIn('Room Schedule', data)
        read_rows = data['Room Schedule']
        self.assertEqual(len(read_rows), 7)

        # Verify contents:
        self.assertEqual(read_rows[0][0], u'جدول الغرف - المبنى الرئيسي')
        self.assertEqual(read_rows[1][0], 'Number')
        self.assertEqual(read_rows[2][0], '001')
        self.assertEqual(read_rows[2][1], u'مكتب الإدارة')
        self.assertEqual(read_rows[2][2], '12.5')
        self.assertEqual(read_rows[5][2], '15 m²')
        self.assertEqual(read_rows[6][0], 'Total')

    def test_unique_and_sanitized_sheet_names(self):
        grids = [
            {'name': 'Doors: Fire [Rated] / 60min*', 'sections': []},
            {'name': 'Doors: Fire [Rated] / 60min*', 'sections': []},
            {'name': 'Doors: Fire [Rated] / 60min*', 'sections': []},
            {'name': 'A Very Long Schedule Name That Definitely Exceeds The Thirty One Character Limit', 'sections': []},
        ]
        out_path = os.path.join(self.test_dir, 'multi_schedules.xlsx')
        write_schedules_workbook(grids, out_path)

        is_valid, missing = validate_xlsx_structure(out_path)
        self.assertTrue(is_valid, "Validation failed: {0}".format(missing))

        data = read_workbook(out_path)
        sheet_names = list(data.keys())
        self.assertEqual(len(sheet_names), 4)

        # Every sheet name must be <= 31 characters
        for name in sheet_names:
            self.assertTrue(len(name) <= 31, "Sheet name too long: {0}".format(name))
            for forbidden in '[]:*?/\\':
                self.assertNotIn(forbidden, name)

        # Sheet names must be case-insensitively unique
        lower_names = [n.lower() for n in sheet_names]
        self.assertEqual(len(set(lower_names)), len(sheet_names))

    def test_fake_table_data_read_schedule(self):
        # Create a mock Revit ViewSchedule tree
        header_rows = [
            ['LIGHTING FIXTURE SCHEDULE', ''],
            ['Type Mark', 'Apparent Load'],
        ]
        body_rows = [
            ['LT-01', '100 VA'],
            ['LT-02', '250 VA'],
        ]
        summary_rows = [
            ['Total', '350 VA'],
        ]

        title_merge = FakeTableMergedCell(0, 0, 0, 1)
        merges = {
            (0, 0): title_merge,
            (0, 1): title_merge,  # Duplicate lookup returns same merge
        }

        header_sec = FakeTableSectionData(header_rows, merges=merges, column_widths=[0.20, 0.15])
        body_sec = FakeTableSectionData(body_rows, column_widths=[0.20, 0.15])
        summary_sec = FakeTableSectionData(summary_rows, column_widths=[0.20, 0.15])

        table_data = FakeTableData({
            'Header': header_sec,
            'Body': body_sec,
            'Summary': summary_sec,
        })

        view_sched = FakeViewSchedule(
            name='Lighting Schedule',
            table_data=table_data,
            is_itemized=True,
        )

        grid = read_schedule(None, view_sched)

        self.assertEqual(grid['name'], 'Lighting Schedule')
        self.assertTrue(grid['is_itemized'])
        self.assertEqual(len(grid['sections']), 3)

        header_section = grid['sections'][0]
        self.assertEqual(header_section['kind'], 'header')
        self.assertEqual(header_section['rows'][0], ['LIGHTING FIXTURE SCHEDULE', ''])
        self.assertEqual(header_section['rows'][1], ['Type Mark', 'Apparent Load'])

        body_section = grid['sections'][1]
        self.assertEqual(body_section['kind'], 'body')
        self.assertEqual(body_section['rows'][0], ['LT-01', '100 VA'])

        summary_section = grid['sections'][2]
        self.assertEqual(summary_section['kind'], 'summary')
        self.assertEqual(summary_section['rows'][0], ['Total', '350 VA'])

        # Merges: exactly 1 merge (deduplicated), row 0, col 0, row_span 1, col_span 2
        self.assertEqual(len(grid['merges']), 1)
        self.assertEqual(grid['merges'][0], (0, 0, 1, 2))

        # Column widths: 0.20, 0.15
        self.assertEqual(grid['column_widths_ft'], [0.20, 0.15])

    def test_column_widths_come_from_the_body(self):
        """The title section has one column; its width must not decide the whole sheet."""
        table = FakeTableData({'Header': FakeTableSectionData([['Doors']], column_widths=[0.9]),
                               'Body': FakeTableSectionData([['A', 'B'], ['1', '2']], column_widths=[0.1, 0.2])})
        grid = read_schedule(None, FakeViewSchedule(table_data=table))
        self.assertEqual(grid['column_widths_ft'], [0.1, 0.2])

    def test_excluded_schedule_types(self):
        # Revision schedule excluded
        rev_sched = FakeViewSchedule(name='Revision Schedule', is_revision=True)
        with self.assertRaises(ValueError) as ctx:
            read_schedule(None, rev_sched)
        self.assertIn('Revision schedule', str(ctx.exception))

        # Panel schedule excluded
        panel_sched = FakePanelScheduleView(name='LP-1')
        with self.assertRaises(ValueError) as ctx:
            read_schedule(None, panel_sched)
        self.assertIn('Panel schedule', str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
