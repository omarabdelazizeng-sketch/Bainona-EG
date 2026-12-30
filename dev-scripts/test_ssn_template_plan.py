#!/usr/bin/env python3
"""Sheet Studio, export into a template: sources, suggestions, saved templates, rows. Made-up data only; no Revit."""
import os
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel', 'Sheet Studio Next.pushbutton')
sys.path[:0] = [os.path.join(ROOT, 'Bainona-EG.extension', 'lib'), TOOL]
import ssn_template_plan as P

ZONE, VOLUME, DISC = 'guid:zone', 'guid:volume', 'parameter:41'
TARGETS = [[ZONE, 'Zone'], [VOLUME, 'BEC_TTLB Volume'], [DISC, 'Discipline'], ['builtin:-7', 'Drawn By']]
PROJECT = {'project:Project Number': 'P-001', 'project:Author': 'Studio A', 'project:Client Name': 'Client X'}


def column(header, letter, sample='', formula=False):
    return {'header': header, 'letter': letter, 'sample': sample, 'formula': formula}


TIDP = {'tabs': ['TIDP', 'Lists'], 'tab': 'TIDP', 'table': 'TIDP', 'header_row': 9, 'rows': 3, 'columns': [
    column('Document Number', 'C', 'PRJ-XX-ZZ-001', formula=True), column('Project Code', 'D', 'PRJ'),
    column('Originator', 'E', 'ABC'), column('Volume', 'F', 'ZZ'), column('Level', 'G', 'L01'),
    column('Type', 'H', 'DWG'), column('Discipline', 'I', 'A'), column('Sequential Number', 'J', '1001'),
    column('Document Description', 'K', 'Sample plan'), column('Reference Sheet Model', 'L', 'Model A'),
    column('Status', 'M', 'S2')]}
LIST = {'tabs': ['Cover', 'Sheets'], 'tab': 'Sheets', 'table': '', 'header_row': 3, 'rows': 1, 'columns': [
    column('Drawing No', 'A', 'A-100'), column('Drawing Title', 'B', 'Ground floor'), column('Zone', 'C', 'Z1'),
    column('Remarks', 'D', 'Sample only'), column('Project Number', 'E', 'P-001'), column('Total', 'F', '3', True)]}


class Options(unittest.TestCase):
    def test_every_source_is_offered(self):
        keys = [key for key, unused in P.options(TARGETS, PROJECT)]
        self.assertEqual(keys[:2], ['', 'keep'])
        for key in ('number', 'name', 'title_block', 'current_revision', 'revision_date', 'revisions', 'views',
                    'model', 'row', ZONE, 'project:Author'):
            self.assertIn(key, keys)
        self.assertEqual(len(keys), len(set(keys)))

    def test_keep_says_formula_on_a_formula_column(self):
        self.assertEqual(dict(P.options([], {}, formula=True))['keep'], P.FORMULA_LABEL)
        self.assertEqual(dict(P.options([], {}))['keep'], P.KEEP_LABEL)
        self.assertEqual(dict(P.options([], PROJECT))['project:Client Name'], 'Project Information: Client Name')


class Suggest(unittest.TestCase):
    def test_tidp(self):
        found = P.suggest(TIDP['columns'], TARGETS, PROJECT)
        self.assertEqual(found['Document Number'], 'keep')
        self.assertEqual(found['Document Description'], 'name')
        self.assertEqual(found['Sequential Number'], 'number')
        self.assertEqual(found['Reference Sheet Model'], 'model')
        self.assertEqual(found['Type'], 'keep')
        self.assertEqual(found['Volume'], VOLUME)          # Office prefix.
        self.assertEqual(found['Discipline'], DISC)        # Exact name.
        self.assertEqual(found['Originator'], 'project:Author')  # Project Information, through the alias.
        self.assertEqual(found['Project Code'], '')
        self.assertEqual(found['Level'], '')
        self.assertEqual(found['Status'], '')               # A sample value is never kept silently.

    def test_type_other_than_dwg_is_not_kept(self):
        columns = [column('Type', 'A', 'M3'), column('Sheet Number', 'B', '1')]
        self.assertEqual(P.suggest(columns, TARGETS, {})['Type'], '')

    def test_list(self):
        found = P.suggest(LIST['columns'], TARGETS, PROJECT)
        self.assertEqual(found, {'Drawing No': 'number', 'Drawing Title': 'name', 'Zone': ZONE, 'Remarks': '',
                                 'Project Number': 'project:Project Number', 'Total': 'keep'})

    def test_number_once_and_taken(self):
        columns = [column('Sheet Number', 'A'), column('Number', 'B'), column('Name', 'C')]
        found = P.suggest(columns, [], {})
        self.assertEqual((found['Sheet Number'], found['Number'], found['Name']), ('number', '', 'name'))
        found = P.suggest(columns, [], {}, taken=['number'])
        self.assertEqual((found['Sheet Number'], found['Number'], found['Name']), ('', '', 'name'))

    def test_every_header_gets_an_answer(self):
        self.assertEqual(set(P.suggest(LIST['columns'], [], {})), set(c['header'] for c in LIST['columns']))
        self.assertEqual(P.suggest([], TARGETS, PROJECT), {})


class Store(unittest.TestCase):
    def item(self, name, path='C:/x/a.xlsx', **more):
        value = {'name': name, 'path': path, 'tab': 'TIDP', 'header_row': 9,
                 'columns': [{'header': 'Sequential Number', 'source': 'number'}]}
        value.update(more)
        return value

    def test_bad_data_never_raises(self):
        empty = {'v': 1, 'last': '', 'items': []}
        for data in (None, [], 'x', 3, {'items': 'x'}, {'items': [None, 4, {}, {'name': 'A'}, {'path': 'p'}]},
                     {'items': [{'name': ' ', 'path': 'p'}]}, {'last': 5, 'items': None}):
            self.assertEqual(P.normalise(data), empty, data)

    def test_cleans_an_item(self):
        store = P.normalise({'last': 'a', 'items': [
            {'name': ' A ', 'path': ' p.xlsx ', 'tab': 7, 'header_row': True,
             'columns': [{'header': 'H', 'source': None}, {'header': 'H', 'source': 'name'}, 'x', {'source': 'x'}]},
            {'name': 'a', 'path': 'other.xlsx'}]})
        self.assertEqual(store['last'], 'A')
        self.assertEqual(store['items'], [{'name': 'A', 'path': 'p.xlsx', 'tab': '', 'header_row': 0,
                                           'columns': [{'header': 'H', 'source': ''}]}])

    def test_save_replaces_the_same_name_and_remembers_it(self):
        store = P.save(P.normalise(None), self.item('TIDP'))
        store = P.save(store, self.item('Other', 'C:/x/b.xlsx'))
        self.assertEqual(store['last'], 'Other')
        store = P.save(store, self.item('tidp', 'C:/x/new.xlsx'))
        self.assertEqual([item['name'] for item in store['items']], ['tidp', 'Other'])
        self.assertEqual(store['items'][0]['path'], 'C:/x/new.xlsx')
        self.assertEqual(P.normalise(store), store)

    def test_save_under_a_new_name_replaces_the_old_one(self):
        store = P.save(P.save(P.normalise(None), self.item('A')), self.item('B'))
        store = P.save(store, self.item('C'), old_name='a')
        self.assertEqual([item['name'] for item in store['items']], ['C', 'B'])
        self.assertRaises(ValueError, P.save, store, {'name': '', 'path': 'p'})

    def test_remove_and_find(self):
        store = P.save(P.save(P.normalise(None), self.item('A')), self.item('B'))
        self.assertEqual(P.find(store, 'b')['name'], 'B')
        self.assertIsNone(P.find(store, ''))
        store = P.remove(store, 'b')
        self.assertEqual((store['last'], [item['name'] for item in store['items']]), ('', ['A']))
        self.assertEqual(P.remove(store, 'missing')['items'], store['items'])

    def test_free_name(self):
        self.assertEqual(P.free_name(['TIDP', 'tidp (2)'], 'Tidp'), 'Tidp (3)')
        self.assertEqual(P.free_name([], 'List'), 'List')

    def test_preference_file_round_trip(self):
        folder = tempfile.mkdtemp()
        saved = os.environ.get('APPDATA')
        os.environ['APPDATA'] = folder
        try:
            self.assertEqual(P.load_store(), P.normalise(None))
            store = P.save(P.normalise(None), self.item(u'Liste é'))
            self.assertEqual(P.save_store(store), '')
            self.assertEqual(P.load_store(), store)
            self.assertTrue(os.path.isfile(os.path.join(folder, 'Bainona', 'sheet_studio', P.PREFERENCE + '.json')))
        finally:
            if saved is None:
                del os.environ['APPDATA']
            else:
                os.environ['APPDATA'] = saved
            shutil.rmtree(folder)


class Rows(unittest.TestCase):
    TEMPLATE = {'name': 'T', 'path': 'p', 'tab': 'Sheets', 'header_row': 3, 'columns': [
        {'header': 'Drawing No', 'source': 'number'}, {'header': 'Drawing Title', 'source': 'name'},
        {'header': 'Old column', 'source': ZONE}, {'header': 'Total', 'source': 'keep'},
        {'header': 'Remarks', 'source': ''}]}

    def test_match(self):
        columns, gone, new = P.match(self.TEMPLATE, LIST)
        self.assertEqual([c['source'] for c in columns], ['number', 'name', '', '', '', 'keep'])
        self.assertEqual(columns[0]['letter'], 'A')
        self.assertEqual((gone, new), (['Old column'], ['Zone', 'Project Number']))

    def test_merge_drops_deleted_sheets_and_adds_the_shared_values(self):
        sheets = [{'id': 5, 'number': 'A-1'}, {'id': 6, 'number': 'A-2'}]
        rows = P.merge(sheets, {'5': {ZONE: 'Z2'}}, 'Model A', {'project:Author': 'Studio A'})
        self.assertEqual(rows, [{'id': 5, 'number': 'A-1', ZONE: 'Z2', 'model': 'Model A',
                                 'project:Author': 'Studio A'}])

    def test_build(self):
        sources = {'Drawing No': 'number', 'Drawing Title': 'name', 'Zone': ZONE, 'Remarks': 'row',
                   'Project Number': 'project:Project Number', 'Total': 'keep'}
        sheets = [{'number': 'A-1', 'name': 'Plan', ZONE: 'Z1', 'project:Project Number': 'P-001'},
                  {'number': 'A-2', 'name': 'Rev A\nRev B', 'project:Project Number': 'P-001'}]
        values, keep = P.build(LIST, sources, sheets)
        self.assertEqual(keep, set(['F']))
        self.assertEqual(values, [{'A': 'A-1', 'B': 'Plan', 'C': 'Z1', 'D': '1', 'E': 'P-001'},
                                  {'A': 'A-2', 'B': 'Rev A\nRev B', 'C': '', 'D': '2', 'E': 'P-001'}])
        self.assertEqual(P.build(LIST, {}, sheets), ([{}, {}], set()))

    def test_ready_and_revit_keys(self):
        self.assertFalse(P.ready({'A': ZONE, 'B': 'keep'}))
        self.assertTrue(P.ready({'A': 'name'}))
        self.assertEqual(P.revit_keys({'a': ZONE, 'b': 'number', 'c': 'project:X', 'd': 'keep', 'e': '', 'f': 'row',
                                       'g': 'model', 'h': DISC, 'i': ZONE}), [ZONE, DISC])

    def test_texts(self):
        self.assertEqual(P.status(65, {'tab': 'TIDP', 'rows': 3}), u"65 sheets go into tab 'TIDP' · 3 sample rows are replaced")
        self.assertEqual(P.status(1, {'tab': 'L', 'rows': 1}), u"1 sheet goes into tab 'L' · 1 sample row is replaced")
        self.assertEqual(P.status(2, {'tab': 'L', 'rows': 0}), u"2 sheets go into tab 'L'")
        self.assertEqual(P.template_name(u'\\\\server\\share\\My TIDP.xlsx'), u'My TIDP')
        self.assertEqual(P.file_name('Model A', 'TIDP', '2026-12-30'), u'Model A TIDP 2026-12-30.xlsx')
        self.assertEqual(P.file_name('M', 'a/b', 'd'), u'M a_b d.xlsx')
        self.assertTrue(P.same_file('C:/X/A.xlsx', 'c:\\x\\a.xlsx'))
        self.assertFalse(P.same_file('C:/X/A.xlsx', 'C:/X/B.xlsx'))


class Structure(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(TOOL, name), encoding='utf-8-sig') as stream:
            return stream.read()

    def test_dialog_controls_and_handlers_exist(self):
        source, xaml = self.read('ssn_template.py') + self.read('ssn_actions.py'), self.read('ExportTemplateUI.xaml')
        ET.fromstring(xaml)
        self.assertEqual(re.findall(r'="(?:White|Black|#[0-9A-Fa-f]{6,8})"', xaml), [])
        self.assertNotIn('ControlTemplate', xaml)
        for handler in re.findall(r'="(UIe_\w+)"', xaml):
            self.assertIn('def {0}('.format(handler), source, handler)
        controls = set(re.findall(r'x:Name="(UI_\w+)"', xaml))
        self.assertEqual(set(re.findall(r'self\.(UI_\w+)', self.read('ssn_template.py'))) - controls, set())
        for name in re.findall(r'\{Binding (\w+)', xaml):
            if name != 'Text':
                self.assertIn('self.{0} ='.format(name), self.read('ssn_template.py'), name)

    def test_reads_only_and_wired(self):
        data, handler, window = self.read('ssn_template_data.py'), self.read('ssn_handler.py'), self.read('ssn_window.py')
        self.assertNotIn('Transaction', data)
        self.assertNotRegex(data, r'\.Set\(')
        self.assertIn("'template_setup', 'template_values')", handler)
        self.assertIn("ssn_template_data.values(doc, wanted['ids'], wanted['keys'])", handler)
        self.assertIn("self._excel.on_template(kind, data)", window)
        self.assertNotIn('_submit_write', self.read('ssn_template.py'))

    def test_window_members_it_uses_exist(self):
        window = self.read('ssn_window.py')
        for name in set(re.findall(r'window\.(_\w+)', self.read('ssn_template.py'))):
            self.assertTrue(re.search(r'(def {0}\(|self\.{0}\b)'.format(name), window), name)


if __name__ == '__main__':
    unittest.main()
