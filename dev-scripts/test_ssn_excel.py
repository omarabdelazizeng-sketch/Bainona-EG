#!/usr/bin/env python3
"""Sheet Studio: export the sheet list to Excel and import it back. Made-up data only; no Revit or WPF."""
import ast
import os
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel', 'Sheet Studio Next.pushbutton')
sys.path[:0] = [os.path.join(ROOT, 'Bainona-EG.extension', 'lib'), TOOL]
from bainona import sheet_xlsx
from bainona import xlsx_core as X
import ssn_excel_plan as P
import ssn_link_reader as R

ZONE, FLAG = 'guid:zone', 'builtin:-9'
MAIN = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
COLUMNS = [{'key': 'number', 'label': 'Sheet number', 'readonly': False, 'options': []},
           {'key': 'name', 'label': 'Sheet name', 'readonly': False, 'options': []},
           {'key': 'title_block', 'label': 'Title block', 'readonly': False, 'options': ['A1 : Sheet', 'A3 : Sheet']},
           {'key': 'views', 'label': 'Views', 'readonly': True, 'options': []},
           {'key': ZONE, 'label': 'Zone', 'readonly': False, 'options': []},
           {'key': FLAG, 'label': 'In list', 'readonly': False, 'options': ['Yes', 'No']}]
KEYS = [column['key'] for column in COLUMNS]


def sheet(sid, number, name='Plan', zone='Z1', block='A1 : Sheet', flag='Yes', readonly=()):
    return {'id': sid, 'unique_id': 'u%d' % sid, 'number': number, 'readonly': set(readonly) | set(['views']),
            'values': {'number': number, 'name': name, 'title_block': block, 'views': '2', ZONE: zone, FLAG: flag}}


def convert(target, key, value):
    if key == 'title_block' and value not in ('A1 : Sheet', 'A3 : Sheet'):
        raise ValueError('no title block type is called "%s"' % value)
    if key == FLAG:
        value = 'Yes' if value.lower() in ('yes', 'true', '1') else 'No'
        return None if value == target['values'][FLAG] else value
    return value


class RoundTrip(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, 'list.xlsx')

    def tearDown(self):
        shutil.rmtree(self.folder)

    def export(self, *rows):
        P.write(self.path, COLUMNS, list(rows), 'Model', '30/12/2026 10:00')

    def edit(self, *changes):
        """Rewrite the visible tab with {(excel row, column key): text}, the hidden copy untouched."""
        book = X.read_workbook(self.path)
        rows = book[P.TAB]
        place = dict((key, index) for index, key in enumerate(rows[1]))
        for (row, key), value in changes:
            while len(rows) < row:
                rows.append([''] * len(rows[1]))
            rows[row - 1][place[key]] = value
        self.save(rows, book[P.BASE], book['_meta'])

    def save(self, rows, base, meta):
        specs = [X.WorksheetSpec(P.TAB, rows=rows)] + ([X.WorksheetSpec(P.BASE, rows=base, hidden=True)] if base else [])
        X.write_workbook(self.path, specs, meta=dict((row[0], row[1]) for row in meta[1:]))

    def compare(self, *model):
        data = P.read(self.path)
        return P.compare(data, dict((row['unique_id'], row) for row in model), convert, KEYS)

    def brief(self, *model):
        return [(i['kind'], i['tick'], i['id'], i['field'], i['value']) for i in self.compare(*model)]

    def test_untouched_file_changes_nothing(self):
        """Bug A6: control characters and line endings were reported as edits."""
        rows = [sheet(1, 'A\x1f101', 'Plan\r\nupper', 'x\x0by'), sheet(2, '001', '  lead & <trail> ', '1-2'),
                sheet(3, 'R\xe9sum\xe9', '\u0645\u062e\u0637\u0637', '\u200bzero')]
        self.export(*rows)
        self.assertEqual(P.edited_keys(P.read(self.path)), [])
        self.assertEqual(self.compare(*rows), [])

    def test_untouched_file_never_puts_old_values_back(self):
        self.export(sheet(1, 'A1', 'Old name'))
        self.assertEqual(self.compare(sheet(1, 'A1', 'New name in Revit')), [])

    def test_edits_come_back_as_text(self):
        """Bug A18: what is typed as 001 or 1-2 arrives as typed."""
        self.export(sheet(1, 'A1'), sheet(2, 'A2'))
        self.edit(((3, 'number'), ' 001 '), ((4, ZONE), '1-2'), ((4, 'title_block'), 'A3 : Sheet'), ((3, FLAG), 'No'))
        self.assertEqual(self.brief(sheet(1, 'A1'), sheet(2, 'A2')), [
            ('ready', True, 1, 'number', '001'), ('ready', True, 1, FLAG, 'No'),
            ('ready', True, 2, 'title_block', 'A3 : Sheet'), ('ready', True, 2, ZONE, '1-2')])

    def test_cells_have_the_text_format(self):
        self.export(sheet(1, 'A1', readonly=['name']))
        with zipfile.ZipFile(self.path) as archive:
            styles = ET.fromstring(archive.read('xl/styles.xml')).find(MAIN + 'cellXfs')
            tab = ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
        self.assertEqual(int(styles.get('count')), len(styles))
        cells = dict((cell.get('r'), styles[int(cell.get('s'))]) for cell in tab.iter(MAIN + 'c'))
        self.assertEqual([cells[ref].get('numFmtId') for ref in ('B3', 'C3', 'E3', 'F3')], ['49'] * 4)
        self.assertEqual([cells[ref].get('fillId') for ref in ('A3', 'B3', 'C3', 'E3', 'F3')], ['3', '0', '3', '3', '0'])
        order = [child.tag.replace(MAIN, '') for child in tab]
        self.assertEqual(order[-3:], ['dataValidations', 'pageMargins', 'ignoredErrors'])
        self.assertEqual(X.validate_xlsx_structure(self.path), (True, []))

    def test_other_exports_keep_their_styles(self):
        X.write_workbook(self.path, [X.WorksheetSpec('T', headers=['a'], rows=[['x']])])
        with zipfile.ZipFile(self.path) as archive:
            xml = archive.read('xl/worksheets/sheet1.xml').decode('utf-8')
        self.assertIn('r="A2" s="0"', xml)
        self.assertNotIn('ignoredErrors', xml)

    def test_streaming_writer_has_the_same_text_style(self):
        for writer in (X.write_workbook, X.write_workbook_streaming):
            writer(self.path, [{'name': 'T', 'headers': ['a'], 'rows': [['x']], 'text_cells': True}])
            with zipfile.ZipFile(self.path) as archive:
                self.assertIn('r="A2" s="8"', archive.read('xl/worksheets/sheet1.xml').decode('utf-8'))

    def test_changed_in_both_places_is_not_ticked(self):
        self.export(sheet(1, 'A1', 'Old'))
        self.edit(((3, 'name'), 'From Excel'))
        item, = self.compare(sheet(1, 'A1', 'From Revit'))
        self.assertEqual((item['kind'], item['tick'], item['now'], item['new']), ('ask', False, 'From Revit', 'From Excel'))
        self.assertIn('"Old"', item['note'])

    def test_same_change_in_both_places_is_nothing(self):
        self.export(sheet(1, 'A1', 'Old'))
        self.edit(((3, 'name'), 'Same'), ((3, FLAG), 'TRUE'))
        self.assertEqual(self.compare(sheet(1, 'A1', 'Same')), [])

    def test_a_cleared_cell_is_an_edit(self):
        self.export(sheet(1, 'A1'))
        self.edit(((3, ZONE), ''))
        self.assertEqual(self.brief(sheet(1, 'A1')), [('ready', True, 1, ZONE, '')])

    def test_problems_say_why(self):
        self.export(sheet(1, 'A1'), sheet(2, 'A2'), sheet(3, 'A3'))
        self.edit(((3, 'views'), '9'), ((3, 'title_block'), 'A9'), ((4, P.KEYS), 'u1'), ((6, 'number'), 'A9'))
        items = self.compare(sheet(1, 'A1'), sheet(2, 'A2'))
        self.assertEqual([i['kind'] for i in items], ['problem'] * 5)
        notes = ' | '.join(i['note'] for i in items)
        for words in ('no title block type', 'Read-only', 'already on another row', 'not in this model any more', 'A new row'):
            self.assertIn(words, notes)

    def test_column_of_another_model(self):
        self.export(sheet(1, 'A1'))
        self.edit(((3, ZONE), 'Z9'))
        data = P.read(self.path)
        items = P.compare(data, {'u1': sheet(1, 'A1')}, convert, [key for key in KEYS if key != ZONE])
        self.assertEqual([(i['label'], i['kind']) for i in items], [('Zone', 'problem')])

    def test_columns_and_rows_may_be_moved_or_deleted(self):
        self.export(sheet(1, 'A1'), sheet(2, 'A2'))
        book = X.read_workbook(self.path)
        rows = [[row[5], row[0], row[1]] for row in book[P.TAB]]
        rows = rows[:2] + [['Z7'] + rows[3][1:], rows[2]]
        self.save(rows, book[P.BASE], book['_meta'])
        self.assertEqual(self.brief(sheet(1, 'A1'), sheet(2, 'A2')), [('ready', True, 2, ZONE, 'Z7')])

    def test_not_our_file(self):
        X.write_workbook(self.path, [X.WorksheetSpec('Other', rows=[['a']])])
        self.assertRaises(R.ReadError, P.read, self.path)
        X.write_workbook(self.path, [X.WorksheetSpec(P.TAB, headers=['Number'], rows=[['a']])])
        self.assertRaises(R.ReadError, P.read, self.path)
        self.export(sheet(1, 'A1'))
        with self.assertRaises(R.ReadError) as caught:
            self.compare(sheet(7, 'A1'))
        self.assertIn('"Model"', str(caught.exception))

    def test_a_column_twice(self):
        self.export(sheet(1, 'A1'))
        book = X.read_workbook(self.path)
        self.save([row + [row[1]] for row in book[P.TAB]], book[P.BASE], book['_meta'])
        self.assertRaises(R.ReadError, P.read, self.path)

    def test_file_of_the_earlier_tool(self):
        snapshot = {'rows': [{'id': 1, 'unique_id': 'u1', 'number': 'A1', 'name': 'Plan', 'title_block': 'A1 : Sheet',
                              'params': {ZONE: 'Z1'}}], 'parameters': [{'key': ZONE, 'label': 'Zone'}],
                    'edit_keys': {'number': 'b:1', 'name': 'b:2'}, 'title': 'Model'}
        sheet_xlsx.build_sheet_workbook(snapshot, [ZONE], self.path)
        data = P.with_aliases(P.read(self.path), {'b:1': 'number', 'b:2': 'name', 'title_block_type': 'title_block'})
        self.assertFalse(data['has_base'])
        items = P.compare(data, {'u1': sheet(1, 'A1', 'Renamed')}, convert, KEYS)
        self.assertEqual([(i['kind'], i['field'], i['value'], i['note']) for i in items],
                         [('ask', 'name', 'Plan', 'Different from Revit')])

    def test_failed_export_keeps_the_old_file(self):
        self.export(sheet(1, 'A1'))
        with open(self.path, 'rb') as stream:
            before = stream.read()
        original, P.write_workbook = P.write_workbook, lambda *a, **k: 1 / 0
        try:
            self.assertRaises(R.ReadError, self.export, sheet(1, 'A2'))
        finally:
            P.write_workbook = original
        with open(self.path, 'rb') as stream:
            self.assertEqual(stream.read(), before)
        self.assertEqual(os.listdir(self.folder), ['list.xlsx'])

    def test_export_over_an_open_file(self):
        self.export(sheet(1, 'A1'))
        original = os.remove

        def locked(path):
            if path == self.path:
                raise OSError('in use')
            original(path)
        os.remove = locked
        try:
            with self.assertRaises(R.ReadError) as caught:
                self.export(sheet(1, 'A2'))
        finally:
            os.remove = original
        self.assertIn('Close it in Excel', str(caught.exception))
        self.assertEqual(os.listdir(self.folder), ['list.xlsx'])


class StructureTests(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(TOOL, name), encoding='utf-8-sig') as stream:
            return stream.read()

    def test_every_control_and_handler_exists(self):
        source, xaml = self.read('ssn_excel.py') + self.read('ssn_actions.py'), self.read('ExcelImportUI.xaml')
        ET.fromstring(xaml)
        self.assertEqual(re.findall(r'="(?:White|Black|#[0-9A-Fa-f]{6,8})"', xaml), [])
        for handler in re.findall(r'="(UIe_\w+)"', xaml):
            self.assertIn('def {0}('.format(handler), source, handler)
        controls = set(re.findall(r'x:Name="(UI_\w+)"', xaml + self.read('SheetStudioNextUI.xaml')))
        self.assertEqual(set(re.findall(r'(?:self|window)\.(UI_\w+)', self.read('ssn_excel.py'))) - controls, set())
        shown = set(re.findall(r'\{Binding (\w+), Mode=OneWay\}', xaml))
        self.assertEqual(shown - set(re.findall(r'self\.(\w+)', self.read('ssn_excel.py'))), set())

    def test_window_members_it_uses_exist(self):
        window, link = self.read('ssn_window.py'), self.read('ssn_link.py')
        for name in set(re.findall(r'(?<!self\.)window\.(_\w+)', self.read('ssn_excel.py'))):
            self.assertTrue(re.search(r'(def {0}\(|self\.{0}\b)'.format(name), window), name)
        self.assertIn('window._excel.update_controls()', link)

    def test_no_revit_and_no_writes_here(self):
        for name in ('ssn_excel.py', 'ssn_excel_plan.py'):
            source = self.read(name)
            modules = [node.module or '' for node in ast.walk(ast.parse(source)) if isinstance(node, ast.ImportFrom)]
            self.assertFalse(any(module.startswith('Autodesk') for module in modules), name)
            self.assertNotIn('_submit_write', source)


if __name__ == '__main__':
    unittest.main()
