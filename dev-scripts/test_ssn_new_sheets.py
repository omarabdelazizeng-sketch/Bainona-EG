# -*- coding: utf-8 -*-
"""Sheet Studio, New sheets and placeholders: planning, layout and window structure. No Revit or WPF."""
import ast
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
import ssn_new_plan as P

TYPES = [{'id': 10, 'label': u'A1 : Landscape'}, {'id': 11, 'label': u'A0 : Landscape'}, {'id': 12, 'label': u'Cover : A3'}]


def row(sid, number, collection=-1, **extra):
    return dict({'id': sid, 'number': number, 'name': u'Plan', 'collection_id': collection}, **extra)


def view(vid, name, kind=u'Floor Plan', sheets=(), again=False):
    return {'id': vid, 'name': name, 'type': kind, 'sheets': list(sheets), 'again': again}


def plan(items, rows=(), collections=False, views=(), typed=None, **options):
    return P.plan_rows(items, dict({'start': u'A-101', 'step': 1, 'name': u'', 'title_block': 10}, **options),
                       list(rows), collections, views, typed)


def read(name):
    with open(os.path.join(TOOL, name), encoding='utf-8-sig') as stream:
        return stream.read()


class NumberTests(unittest.TestCase):
    def test_used_empty_and_hidden_numbers_say_why(self):
        rows = plan(P.count_items(3), [row(1, u'A-102')])
        self.assertEqual([r['number'] for r in rows], [u'A-101', u'A-102', u'A-103'])
        self.assertEqual([bool(r['reason']) for r in rows], [False, True, False])
        self.assertTrue(plan(P.count_items(1), start=u'  ')[0]['reason'])
        self.assertTrue(plan(P.count_items(1), start=u'A[1]')[0]['reason'])
        self.assertIn('U+200B', plan(P.count_items(1), start=u'A\u200b-1')[0]['reason'])
        self.assertTrue(plan(P.count_items(1), name=u'Plan\u200b')[0]['reason'])

    def test_only_sheets_outside_collections_clash(self):
        rows = [row(1, u'A-101', 77), row(2, u'A-102')]
        self.assertEqual([bool(r['reason']) for r in plan(P.count_items(2), rows, True)], [False, True])
        self.assertTrue(plan(P.count_items(1), rows, False)[0]['reason'])
        self.assertEqual(P.free_number(u'A-101', rows), u'A-101')
        self.assertEqual(P.free_number(u'A-102', rows), u'A-103')

    def test_step_and_typed_values(self):
        items = P.count_items(3)
        self.assertEqual([r['number'] for r in plan(items, step=10)], [u'A-101', u'A-111', u'A-121'])
        rows = plan(items, name=u'Plan {#}', typed={(items[1]['key'], 'number'): u'X-1', (items[2]['key'], 'name'): u'Roof'})
        self.assertEqual([r['number'] for r in rows], [u'A-101', u'X-1', u'A-103'])
        self.assertEqual([r['name'] for r in rows], [u'Plan 1', u'Plan 2', u'Roof'])
        self.assertTrue(plan(items, typed={(items[1]['key'], 'number'): u'A-101'})[1]['reason'])


class LevelAndViewTests(unittest.TestCase):
    def test_level_names_and_elevations(self):
        """A20: {Level Elevation} came out empty. A21: one sheet per ticked level, whatever the count says."""
        levels = [{'id': 1, 'name': u'L1', 'elevation': 0.0, 'elevation_text': u'+0.00'},
                  {'id': 2, 'name': u'L2', 'elevation': 13.1, 'elevation_text': u'+4.00'}]
        rows = plan(P.level_items(levels), name=u'{Level Name} at {Level Elevation}')
        self.assertEqual([r['name'] for r in rows], [u'L1 at +0.00', u'L2 at +4.00'])
        self.assertEqual([r['number'] for r in rows], [u'A-101', u'A-102'])

    def test_one_sheet_each_or_all_on_one(self):
        """A17: the choice did nothing."""
        views = [view(1, u'Plan A'), view(2, u'Plan B')]
        each = plan(P.view_items(views), views=views, name=u'{View Name} ({View Type})')
        self.assertEqual([(r['name'], r['view_ids']) for r in each],
                         [(u'Plan A (Floor Plan)', [1]), (u'Plan B (Floor Plan)', [2])])
        together = plan(P.view_items(views, False), views=views, name=u'{View Name}')
        self.assertEqual([(r['name'], r['view_ids']) for r in together], [(u'Plan A', [1, 2])])
        self.assertEqual(P.view_items([], False), [])

    def test_unknown_value_is_a_problem(self):
        self.assertIn(u'{Wrong}', plan(P.count_items(1), name=u'{Wrong}')[0]['reason'])
        self.assertTrue(plan(P.view_items([view(1, u'{3D}')]), name=u'{View Name}')[0]['reason'])


class ExcelTests(unittest.TestCase):
    VIEWS = [view(1, u'Ground, north'), view(2, u'Level 1'), view(3, u'Level 1', u'Ceiling Plan'),
             view(4, u'Roof', sheets=[u'A-900']), view(5, u'Keynotes', u'Legend', [u'A-900'], True)]

    def _rows(self, *rows):
        book = {u'Notes': [[u'x']], u'Sheets': [[u'Project'], [u'Sheet No.', u'Sheet Name', u'Title Block', u'Views']] + list(rows)}
        tab, found = P.table_rows(book, [u'Notes', u'Sheets'])
        self.assertEqual(tab, u'Sheets')
        return plan(P.excel_items(found, TYPES, self.VIEWS), views=self.VIEWS, title_block=12)

    def test_reads_a_table_below_a_heading(self):
        rows = self._rows([u'A-1', u'Plan', u'a1 : landscape', u'Ground, north | Keynotes'], [], [u'A-2', u'Detail'])
        self.assertEqual([(r['number'], r['name'], r['title_block'], r['view_ids'], r['reason']) for r in rows],
                         [(u'A-1', u'Plan', 10, [1, 5], u''), (u'A-2', u'Detail', 12, [], u'')])

    def test_unknown_title_block_is_never_ready(self):
        """A7: it was shown as Ready and made without a title block."""
        self.assertIn(u'"A9" is not loaded', self._rows([u'A-1', u'Plan', u'A9'])[0]['reason'])
        self.assertIn(u'2 title blocks', self._rows([u'A-1', u'Plan', u'Landscape'])[0]['reason'])
        self.assertEqual(self._rows([u'A-1', u'Plan', u'Cover'])[0]['title_block'], 12)

    def test_view_names(self):
        problem = lambda text: self._rows([u'A-1', u'Plan', u'', text])[0]['reason']
        self.assertIn(u'not in this model', problem(u'Nothing'))
        self.assertIn(u'already on sheet A-900', problem(u'Roof'))
        self.assertIn(u'Several views', problem(u'Level 1'))
        self.assertEqual(self._rows([u'A-1', u'Plan', u'', u'Ceiling Plan: Level 1'])[0]['view_ids'], [3])
        rows = self._rows([u'A-1', u'', u'', u'Ground, north'], [u'A-2', u'', u'', u'Ground, north'])
        self.assertEqual([bool(r['reason']) for r in rows], [False, True])

    def test_missing_number_and_missing_columns(self):
        self.assertTrue(self._rows([u'', u'Plan'])[0]['reason'])
        with self.assertRaises(ValueError):
            P.table_rows({u'A': [[u'Sheet Name']]})

    def test_old_reader_also_stops_unknown_title_blocks(self):
        from bainona.new_sheets import plan_new_sheets
        from bainona.xlsx_core import WorksheetSpec, write_workbook
        folder = tempfile.mkdtemp()
        try:
            path = os.path.join(folder, 'list.xlsx')
            write_workbook(path, [WorksheetSpec('Sheets', headers=P.TEMPLATE_HEADERS, rows=[[u'A-1', u'Plan', u'A9', u'']])])
            found = plan_new_sheets({'source': 'excel', 'path': path})
        finally:
            shutil.rmtree(folder)
        self.assertTrue(any(u'A9' in text for text in found[0]['problems']), found)


class LayoutTests(unittest.TestCase):
    def test_one_box_is_centred(self):
        self.assertEqual(P.pack_boxes([(1.0, 1.0)], (0, 0, 4, 3)), [(2.0, 1.5)])

    def test_boxes_never_overlap(self):
        sizes = [(1.2, 0.5), (0.7, 0.9), (2.5, 0.4), (5.0, 1.0), (0.3, 0.3)]
        centres = P.pack_boxes(sizes, (0, 0, 3, 2))
        boxes = [(x - w / 2, y - h / 2, x + w / 2, y + h / 2) for (w, h), (x, y) in zip(sizes, centres)]
        for i, a in enumerate(boxes):
            for b in boxes[i + 1:]:
                self.assertTrue(a[2] <= b[0] + 1e-9 or b[2] <= a[0] + 1e-9 or a[3] <= b[1] + 1e-9 or b[3] <= a[1] + 1e-9)

    def test_too_big_is_reported(self):
        area = (0, 0, 3, 2)
        over = lambda sizes: P.runs_over(sizes, P.pack_boxes(sizes, area), area)
        self.assertEqual([over([(1, 1), (1, 1)]), over([(3, 2)]), over([(2, 1.5), (2, 1.5)]), over([(4, 1)])],
                         [False, False, True, True])

    def test_slot_of_the_same_kind_first(self):
        slots = [{'type': 'Section'}, {'type': 'FloorPlan'}]
        self.assertEqual([P.pick_slot(slots, 'FloorPlan'), P.pick_slot(slots, 'Detail'), P.pick_slot([], 'Detail')],
                         [1, 0, None])

    def test_usual_title_block(self):
        rows = [row(1, u'1', title_blocks=[{'type_id': 11}]), row(2, u'2', title_blocks=[{'type_id': 11}, {'type_id': 9}])]
        self.assertEqual(P.most_used_title_block(rows, TYPES), 11)
        self.assertEqual(P.most_used_title_block([], TYPES), 10)
        self.assertIsNone(P.most_used_title_block(rows, []))


class WindowTests(unittest.TestCase):
    def test_controls_and_handlers_exist(self):
        xaml, code = read('NewSheetsNextUI.xaml'), read('ssn_new_sheets.py')
        names = set(element.get('{http://schemas.microsoft.com/winfx/2006/xaml}Name') for element in ET.fromstring(xaml).iter())
        self.assertEqual(sorted(set(re.findall(r'self\.(UI_\w+)', code)) - names), [])
        defined = set(node.name for source in (code, read('ssn_actions.py')) for node in ast.walk(ast.parse(source))
                      if isinstance(node, ast.FunctionDef))
        self.assertEqual(sorted(set(re.findall(r'="(UIe_\w+)"', xaml)) - defined), [])
        self.assertNotRegex(xaml, r'="(#[0-9A-Fa-f]{3,8}|White|Black)"')

    def test_no_revit_in_the_window_and_safe_writes(self):
        for name in ('ssn_new_sheets.py', 'ssn_new_plan.py'):
            self.assertNotIn('Autodesk.Revit', read(name))
        writes = read('ssn_new_writes.py')
        self.assertNotRegex(writes, r'\.(Commit|Assimilate|Start)\(\)')
        self.assertIn('with_reasons(rows, _fresh_rows(', writes)  # Numbers are checked again in the model.
        self.assertIn('_blocked_reason(doc,', writes)

    def test_placeholders_stay_out_of_export_and_sets(self):
        export, window = read('ssn_export.py'), read('ssn_window.py')
        self.assertNotIn('window._ticked()', export)
        self.assertNotIn('window._rows', export)
        sets = window[window.index('def UIe_sets_menu'):window.index('def UIe_lifetime_tick')]
        self.assertNotIn('_ticked()', sets)

    def test_traps_found_in_revit(self):
        code = read('ssn_new_sheets.py')
        self.assertEqual(code.count('json.dumps('), code.count('ensure_ascii=False'))  # A view called 'é' stopped Create.
        self.assertNotIn('Mode=OneWay}" Width="110"', read('NewSheetsNextUI.xaml'))  # OneWay makes the column read-only.


if __name__ == '__main__':
    unittest.main()
