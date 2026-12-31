# -*- coding: utf-8 -*-
"""Offline tests for the Sheet Studio finishing gaps: window place, export list Show / search / sort,
paper columns, the column menu search and their wiring."""
import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
TOOL = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel', 'Sheet Studio Next.pushbutton')
sys.path[:0] = [os.path.join(ROOT, 'Bainona-EG.extension', 'lib'), TOOL]

import ssn_finish_logic as logic  # noqa: E402

MAIN = (0, 0, 1920, 1040)       # Work area of the main screen (taskbar below).
RIGHT = (1920, 0, 3840, 1040)   # A second screen to the right.
ABOVE = (0, -1080, 1920, -40)   # A screen above the main one.
SMALL = (0, 0, 1024, 728)       # A small laptop work area.


def _read(name):
    with open(os.path.join(TOOL, name), 'r', encoding='utf-8-sig') as stream:
        return stream.read()


class GeometryTests(unittest.TestCase):
    def record(self, **values):
        data = dict({'left': 100, 'top': 50, 'width': 1300, 'height': 800, 'maximized': False}, **values)
        return logic.read_geometry(data)

    def test_broken_records_mean_the_default(self):
        for data in (None, [], 'x', {}, {'left': 1, 'top': 1, 'width': 'wide', 'height': 800},
                     {'left': 1, 'top': 1, 'width': float('nan'), 'height': 800},
                     {'left': 1, 'top': 1, 'width': True, 'height': 800},
                     {'left': 1, 'top': 1, 'width': 50, 'height': 800}):
            self.assertIsNone(logic.read_geometry(data), data)

    def test_default_is_centred_on_revits_screen(self):
        placed = logic.place_window(None, [MAIN, RIGHT], RIGHT, (1400, 820), (1140, 620))
        self.assertEqual((placed['width'], placed['height']), (1400, 820))
        self.assertEqual((placed['left'], placed['top']), (1920 + 260, 110))
        self.assertFalse(placed['maximized'])

    def test_small_screen_shrinks_window_and_minimum(self):
        placed = logic.place_window(None, [SMALL], SMALL, (1400, 820), (1140, 620))
        self.assertEqual((placed['width'], placed['height']), (1000, 704))
        values = logic.window_values(placed, 1.0)
        self.assertEqual((values['MinWidth'], values['MinHeight']), (1000, 620))
        self.assertEqual((placed['left'], placed['top']), (12, 12))

    def test_old_records_are_not_read(self):
        self.assertIsNone(self.record(version=1))
        self.assertIsNotNone(self.record(version=2))

    def test_each_screen_uses_its_own_scale(self):
        # Device pixels: a 100 % screen on the left, a 150 % laptop (2880 x 1800) on the right.
        left, laptop = (0, 0, 1920, 1040, 1.0), (1920, 0, 4800, 1740, 1.5)
        placed = logic.place_window(None, [left, laptop], laptop, (1400, 820), (1140, 620))
        self.assertEqual((placed['width'], placed['height'], placed['scale']), (2100, 1230, 1.5))
        self.assertEqual((placed['left'], placed['top']), (1920 + 390, 255))
        # Saved on the laptop in device pixels: it comes back there, not centred on another screen.
        record = self.record(left=2900, top=200, width=1800, height=1200)
        placed = logic.place_window(record, [left, laptop], left, (1400, 820), (1140, 620))
        self.assertEqual((placed['left'], placed['top'], placed['width'], placed['height']), (2900, 200, 1800, 1200))
        # The margin is 12 DIPs at that screen's scale (18 px).
        placed = logic.place_window(self.record(left=4000, top=600, width=1800, height=1200), [left, laptop], left,
                                    (1400, 820), (1140, 620))
        self.assertEqual((placed['left'], placed['top']), (4800 - 18 - 1800, 1740 - 18 - 1200))

    def test_window_values_use_the_window_scale(self):
        placed = {'left': 3000, 'top': 300, 'width': 1800, 'height': 1200, 'min_size': (1140, 620)}
        values = logic.window_values(placed, 1.5)
        self.assertEqual((values['Left'], values['Top'], values['Width'], values['Height']), (2000, 200, 1200, 800))
        self.assertEqual((values['MinWidth'], values['MinHeight']), (1140, 620))
        self.assertEqual(logic.window_values(dict(placed, width=900), 1.5)['MinWidth'], 600)

    def test_saved_place_comes_back(self):
        placed = logic.place_window(self.record(left=2000, top=100), [MAIN, RIGHT], MAIN, (1400, 820), (1140, 620))
        self.assertEqual((placed['left'], placed['top'], placed['width'], placed['height']), (2000, 100, 1300, 800))

    def test_screen_that_is_gone_falls_back_to_centre(self):
        placed = logic.place_window(self.record(left=4000, top=100), [MAIN], MAIN, (1400, 820), (1140, 620))
        self.assertEqual((placed['left'], placed['top']), (310, 120))
        self.assertEqual(placed['width'], 1300)  # The saved size is kept.

    def test_half_off_screen_is_pulled_back(self):
        placed = logic.place_window(self.record(left=1500, top=600), [MAIN], MAIN, (1400, 820), (1140, 620))
        self.assertEqual((placed['left'], placed['top']), (1920 - 12 - 1300, 1040 - 12 - 800))

    def test_screen_above_the_main_one(self):
        placed = logic.place_window(self.record(left=100, top=-1000), [MAIN, ABOVE], MAIN, (1400, 820), (1140, 620))
        self.assertEqual(placed['top'], -1000)

    def test_maximised_state_is_kept(self):
        placed = logic.place_window(self.record(maximized=True), [MAIN], MAIN, (1400, 820), (1140, 620))
        self.assertTrue(placed['maximized'])

    def test_record_saves_normal_size(self):
        record = logic.geometry_record(10, 20, 1200.5, 700, True)
        self.assertEqual(record, {'left': 10, 'top': 20, 'width': 1200.5, 'height': 700, 'maximized': True,
                                  'version': 2})
        self.assertIsNone(logic.geometry_record(None, None, None, None, False))
        self.assertIsNone(logic.geometry_record(0, 0, float('-inf'), 700, False))


def item(number, ticked=True, status='Ready', result=None, name='PLAN', filename=None):
    return {'number': number, 'name': name, 'filename': filename or number + '.pdf', 'ticked': ticked,
            'status': status, 'result': result}


ITEMS = [item('A-101'), item('A-102', ticked=False), item('A-103', status='Duplicate name'),
         item('A-104', status='Too long', result='failed'), item('A-105', status='Failed', ticked=False),
         item('A-106', result='exported', name='SECTION')]


class ShowTests(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(logic.show_counts(ITEMS),
                         {'all': 6, 'ticked': 4, 'unticked': 2, 'problems': 3, 'failed': 1})
        self.assertEqual(logic.show_labels(logic.show_counts([]))[0], u'All (0)')
        self.assertEqual(logic.show_labels(logic.show_counts(ITEMS)),
                         [u'All (6)', u'Ticked (4)', u'Not ticked (2)', u'Problems (3)', u'Failed (1)'])

    def test_choices(self):
        def numbers(choice, query=u''):
            return [ITEMS[index]['number'] for index in logic.shown_positions(ITEMS, choice, query)]
        self.assertEqual(numbers('all'), [i['number'] for i in ITEMS])
        self.assertEqual(numbers('ticked'), ['A-101', 'A-103', 'A-104', 'A-106'])
        self.assertEqual(numbers('unticked'), ['A-102', 'A-105'])
        self.assertEqual(numbers('problems'), ['A-103', 'A-104', 'A-105'])
        self.assertEqual(numbers('failed'), ['A-104'])
        self.assertEqual(numbers('all', u'section'), ['A-106'])
        self.assertEqual(numbers('all', u'a-10 PDF 5'), ['A-105'])  # All words, any case, file name too.
        self.assertEqual(numbers('failed', u'A-101'), [])

    def test_notes(self):
        self.assertEqual(logic.hidden_note(0), u'')
        self.assertEqual(logic.hidden_note(1), u'1 ticked file is not shown.')
        self.assertEqual(logic.hidden_note(3), u'3 ticked files are not shown.')
        self.assertEqual(logic.empty_note('failed', u''), u'No failed files.')
        self.assertEqual(logic.empty_note('all', u'x'), u'No file matches the search.')
        self.assertEqual(logic.empty_note('ticked', u'x'), u'No ticked files match the search.')


class SortTests(unittest.TestCase):
    def test_natural_order_and_reverse(self):
        values = [u'A-10', u'A-2', u'a-1', u'A-2', u'B-1']
        self.assertEqual(logic.sorted_positions(values), [2, 1, 3, 0, 4])
        # Reversed by value only: the two A-2 keep their order.
        self.assertEqual(logic.sorted_positions(values, True), [4, 0, 1, 3, 2])
        self.assertEqual(logic.sorted_positions([]), [])

    def test_second_click_reverses_third_goes_back(self):
        self.assertEqual(logic.next_sort(None, False, 'Number'), ('Number', False))
        self.assertEqual(logic.next_sort('Number', False, 'Number'), ('Number', True))
        self.assertEqual(logic.next_sort('Number', True, 'Number'), (None, False))
        self.assertEqual(logic.next_sort('Number', True, 'Name'), ('Name', False))


class RefillTests(unittest.TestCase):
    def test_removed_positions(self):
        self.assertEqual(logic.removed_positions([1, 2, 3, 4], [1, 2, 3, 4]), [])
        self.assertEqual(logic.removed_positions([1, 2, 3, 4], [1, 3]), [1, 3])
        self.assertEqual(logic.removed_positions([1, 2, 3], []), [0, 1, 2])
        self.assertIsNone(logic.removed_positions([1, 2, 3], [3, 1]))     # Another order.
        self.assertIsNone(logic.removed_positions([1, 2], [1, 2, 5]))     # A row comes in.
        self.assertIsNone(logic.removed_positions([], [1]))

    def test_kept_view(self):
        old, new = [1, 2, 3, 4, 5, 6], [6, 5, 4, 2]
        self.assertEqual(logic.kept_view(old, new, [3, 2, 6], 2), ([6, 2], 2))  # Row 3 is gone: row 4 is the top.
        self.assertEqual(logic.kept_view(old, new, [], 0), ([], 3))
        self.assertEqual(logic.kept_view(old, [1], [], 4), ([], None))


class MenuTypingTests(unittest.TestCase):
    def test_typed_text(self):
        self.assertEqual(logic.typed_text(u'd', False, u'issue '), u'issue d')
        self.assertEqual(logic.typed_text(u'd', False, u''), u'd')
        self.assertIsNone(logic.typed_text(u'd', True, u'issue'))          # The box has it already.
        self.assertIsNone(logic.typed_text(u' ', False, u'issue'))         # Space goes by its key.
        for control in (u'\x1b', u'\r', u'\b', u'\t', u'', None):
            self.assertIsNone(logic.typed_text(control, False, u'x'), repr(control))

    def test_typed_key(self):
        self.assertEqual(logic.typed_key('Back', False, u'date'), u'dat')
        self.assertEqual(logic.typed_key('Space', False, u'date'), u'date ')
        self.assertIsNone(logic.typed_key('Space', False, u''))            # Ticks the highlighted entry.
        self.assertIsNone(logic.typed_key('Back', False, u''))
        self.assertIsNone(logic.typed_key('Space', True, u'date'))         # The box types it itself.
        self.assertIsNone(logic.typed_key('Enter', False, u'date'))

    def test_space_ticks_the_highlighted_entry_only_with_an_empty_box(self):
        self.assertTrue(logic.space_ticks(False, u''))
        self.assertFalse(logic.space_ticks(False, u'date'))   # Typed into the box instead.
        self.assertFalse(logic.space_ticks(True, u''))        # The box has the keyboard.
        menus = _read('ssn_menus.py')
        self.assertIn('entry.RaiseEvent(RoutedEventArgs(MenuItem.ClickEvent, entry))', menus)


class PaperTests(unittest.TestCase):
    def test_paper_columns(self):
        self.assertEqual(logic.paper_columns([u'A1 Landscape']), (u'A1', u'Landscape'))
        self.assertEqual(logic.paper_columns([u'A1 Landscape', u'A1 Landscape']), (u'A1', u'Landscape'))
        self.assertEqual(logic.paper_columns([u'A1 Landscape', u'A3 Landscape']), (u'Mixed', u'Landscape'))
        self.assertEqual(logic.paper_columns([u'A1 Landscape', u'A1 Portrait']), (u'A1', u'Mixed'))
        self.assertEqual(logic.paper_columns([u'900 x 600 mm']), (u'900 x 600 mm', u'Landscape'))
        self.assertEqual(logic.paper_columns([u'600 x 900 mm']), (u'600 x 900 mm', u'Portrait'))
        self.assertEqual(logic.paper_columns([u'A1 Landscape; A3 Portrait']), (u'Mixed', u'Mixed'))
        for empty in ([], [u'—'], [u''], [None]):
            self.assertEqual(logic.paper_columns(empty), (u'—', u'—'))


class MenuSearchTests(unittest.TestCase):
    def test_words_match(self):
        self.assertTrue(logic.words_match(u'Sheet Issue Date', u''))
        self.assertTrue(logic.words_match(u'Sheet Issue Date', u'date ISSUE'))
        self.assertFalse(logic.words_match(u'Sheet Issue Date', u'issue drawn'))
        self.assertTrue(logic.words_match(u'Drawn By  (read-only)', u'read'))


class WiringTests(unittest.TestCase):
    def test_export_list_wiring(self):
        xaml, code = _read('ExportPageUI.xaml'), _read('ssn_export.py')
        root = ET.fromstring(xaml.encode('utf-8'))
        grid = next(e for e in root.iter() if e.get('{http://schemas.microsoft.com/winfx/2006/xaml}Name') == 'UI_files_grid')
        self.assertEqual((grid.get('CanUserSortColumns'), grid.get('Sorting')), ('True', 'UIe_files_sorting'))
        for member in ('Number', 'Name', 'Format', 'FileName', 'Folder', 'Status'):
            self.assertIn('SortMemberPath="{0}"'.format(member), xaml)
        for header in ('Paper', 'Orientation'):
            self.assertIn('Header="{0}"'.format(header), xaml)
        widths = dict((m.group(1), int(m.group(2))) for m in re.finditer(r'Header="(\w+)"[^>]*?Width="(\d+)"', xaml))
        self.assertGreaterEqual(widths['Format'], 80)        # Header text and sort arrow not cut off.
        self.assertGreaterEqual(widths['Orientation'], 104)
        self.assertIn('self._collection.RemoveAt(index)', code)  # A row that leaves is removed alone.
        self.assertIn('if self._sort[0]:', code)                 # Third click: no arrow.
        for handler in ('UIe_show_changed', 'UIe_files_search', 'UIe_show_all', 'UIe_files_sorting'):
            self.assertIn('def {0}(self, sender, args)'.format(handler), code)
        # The export takes every planned row, not only the shown ones.
        self.assertIn('rows = [row.data for row in self._rows]', code)
        self.assertIn('rows = list(self._shown)', code)  # Header tick: shown rows only.

    def test_window_hooks_are_small(self):
        source = _read('ssn_window.py')
        for line in ('self._fit = WindowFit(self)', 'add_tick_items(self, menu)', 'ColumnSearch(self, menu)'):
            self.assertEqual(source.count(line), 1, line)

    def test_column_menu_search_stays_above_the_entries(self):
        xaml, menus = _read('SheetStudioNextUI.xaml'), _read('ssn_menus.py')
        style = re.search(r'<Style x:Key="SSN_ColumnMenu".*?</Style>', xaml, re.S).group(0)
        self.assertLess(style.index('Content="{TemplateBinding Tag}"'), style.index('<ScrollViewer'))
        for line in ("menu.Style = window.Resources['SSN_ColumnMenu']", 'menu.Tag = box',
                     'menu.PreviewTextInput += self.UIe_menu_text', 'menu.PreviewKeyDown += self.UIe_menu_key',
                     'menu.PreviewTextInput -= self.UIe_menu_text', 'menu.PreviewKeyDown -= self.UIe_menu_key'):
            self.assertIn(line, menus)
        self.assertNotIn('menu.Items.Insert(0', menus)  # The box is no longer an entry that scrolls away.

    def test_menus_and_fit_use_no_revit(self):
        for name in ('ssn_menus.py', 'ssn_window_fit.py', 'ssn_finish_logic.py'):
            self.assertNotIn('Autodesk', _read(name))
        fit = _read('ssn_window_fit.py')
        self.assertIn('logic.place_window(', fit)
        self.assertNotRegex(fit, r'(?m)^\s*except\s*:')
        # Each screen's own scale, and today's way when it cannot be read.
        self.assertIn('GetDpiForMonitor', fit)
        self.assertIn('scales = [now] * len(Screen.AllScreens)', fit)


if __name__ == '__main__':
    unittest.main(verbosity=2)
