# -*- coding: utf-8 -*-
"""Offline checks for the Sheet Studio Revisions page (made-up data only).

- ssn_revisions_plan: cells, one click on many rows, current revision, the revisions list,
  what Remove clouds would delete;
- the page, its dialogs and writes keep the window's rules (no Revit API in page code,
  shared styles, range ticks, every named control exists in its XAML).
"""
import io
import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel', 'Sheet Studio Next.pushbutton')
sys.path[:0] = [os.path.join(ROOT, 'Bainona-EG.extension', 'lib'), TOOL]
import ssn_revisions_plan as P  # noqa: E402
from bainona.revision_clouds_logic import make_cloud_row, ISSUED  # noqa: E402

X_NAME = '{http://schemas.microsoft.com/winfx/2006/xaml}Name'
REVISIONS = [
    {'id': 11, 'sequence': 1, 'number': u'A', 'date': u'2026-01-05', 'description': u'Tender', 'issued': True,
     'issued_to': u'Client', 'issued_by': u'BIM'},
    {'id': 12, 'sequence': 2, 'number': u'B', 'date': u'2026-02-05', 'description': u'Review', 'issued': False},
    {'id': 13, 'sequence': 3, 'number': u'Seq 3', 'date': u'', 'description': u'', 'issued': False},
]
BY_ID = dict((rev['id'], rev) for rev in REVISIONS)


def read(name):
    with io.open(os.path.join(TOOL, name), encoding='utf-8') as stream:
        return stream.read()


def named(name):
    return set(element.get(X_NAME) for element in ET.parse(os.path.join(TOOL, name)).getroot().iter()
               if element.get(X_NAME))


class CellTests(unittest.TestCase):
    def test_cloud_wins_and_is_read_only(self):
        text, state, tip = P.cell(True, True, False, False)
        self.assertEqual((text, state), (u'●', 'readonly'))
        self.assertEqual(tip, u'Shown by a revision cloud. Remove the cloud to take it off.')

    def test_additional_and_empty(self):
        self.assertEqual(P.cell(True, False, False, False)[:2], (u'✓', u''))
        self.assertEqual(P.cell(False, False, False, False)[:2], (u'', u''))

    def test_issued_is_read_only(self):
        text, state, tip = P.cell(True, False, True, False)
        self.assertEqual((text, state, tip), (u'✓', 'readonly', u'Issued: Revit does not add or remove an issued revision'))

    def test_staged_says_what_revit_has(self):
        self.assertEqual(P.cell(True, False, False, True), (u'✓', 'staged', u'Staged. Now in Revit: not on the sheet'))
        self.assertEqual(P.cell(False, False, False, True), (u'', 'staged', u'Staged. Now in Revit: on the sheet'))

    def test_failed_apply_is_blocked(self):
        self.assertEqual(P.cell(True, False, False, True, u'the sheet is borrowed')[1:], ('blocked', u'the sheet is borrowed'))


class ToggleTests(unittest.TestCase):
    def test_every_row_gets_the_opposite_of_the_clicked_cell(self):
        plan = P.toggle_plan(False, [('a', False, u''), ('b', True, u''), ('c', False, u'')])
        self.assertTrue(plan['value'])
        self.assertEqual(plan['change'], ['a', 'c'])  # b is already on: unchanged, not turned off.
        plan = P.toggle_plan(True, [('a', False, u''), ('b', True, u'')])
        self.assertFalse(plan['value'])
        self.assertEqual(plan['change'], ['b'])

    def test_locked_rows_change_nothing(self):
        plan = P.toggle_plan(False, [('a', False, P.CLOUD_TIP), ('b', False, u'')])
        self.assertEqual(plan['change'], ['b'])
        self.assertEqual(plan['locked'], [('a', P.CLOUD_TIP)])
        self.assertEqual(P.locked_reason(False, True), P.ISSUED_TIP)
        self.assertEqual(P.locked_reason(False, False), u'')


class LabelTests(unittest.TestCase):
    def test_current_label_is_the_highest_sequence(self):
        self.assertEqual(P.current_label([11, 12], BY_ID), u'B')
        self.assertEqual(P.current_label([13, 11], BY_ID), u'Seq 3')
        self.assertEqual(P.current_label([], BY_ID), u'')
        self.assertEqual(P.current_label([99], BY_ID), u'')

    def test_cloud_revision_stays_current_after_staging(self):
        # Rev 13 is additional AND on a cloud (exact clouds only); taking it off the additional list keeps it on.
        before, after = P.staged_sets([11, 13], [13], [], [13])
        self.assertEqual((before, after), (set([11, 13]), set([11, 13])))
        self.assertEqual(P.current_label(after, BY_ID), u'Seq 3')
        # The snapshot's cloud_revisions alone, and a staged add on top of it.
        before, after = P.staged_sets([11], [], [12], [11])
        self.assertEqual(after, set([11, 12]))
        # An additional revision without a cloud does leave.
        self.assertEqual(P.staged_sets([11, 12], [12], [], [11])[1], set([11]))

    def test_menu_is_not_issued_newest_first(self):
        self.assertEqual([rev['id'] for rev in P.menu_revisions(REVISIONS)], [13, 12])
        self.assertEqual(P.revision_label(REVISIONS[1]), u'B  ·  2026-02-05  ·  Review')
        self.assertIn(u'issued', P.column_tip(REVISIONS[0]))
        self.assertIn(u'not issued', P.column_tip(REVISIONS[1]))


class RowsAndCloudsTests(unittest.TestCase):
    def rows(self):
        return [{'id': 1, 'additional_revisions': [12], 'cloud_revisions': [11]},
                {'id': 2, 'additional_revisions': [12, 13], 'cloud_revisions': []},
                {'id': 3, 'additional_revisions': [], 'cloud_revisions': []}]

    def clouds(self):
        return [make_cloud_row(501, 11, u'Seq 1', owner_view_id=1, owner_view_type='DrawingSheet', sheet_id=1,
                               sheet_ids=[1], shown_ids=[1], tag_ids=[901]),
                # Additional AND on a cloud on sheet 2: the snapshot alone cannot see this cloud.
                make_cloud_row(502, 12, u'Seq 2', owner_view_id=40, owner_view_name=u'Plan', sheet_ids=[2, 3],
                               shown_ids=[2, 3], tag_ids=[902, 903]),
                make_cloud_row(503, 12, u'Seq 2', owner_view_id=41, sheet_ids=[3, 4], shown_ids=[3, 4], tag_ids=[903]),
                make_cloud_row(504, 11, u'Seq 1', owner_view_id=1, sheet_ids=[1], shown_ids=[1], blocked=ISSUED),
                make_cloud_row(505, 13, u'Seq 3', owner_view_id=50, sheet_ids=[1, 2], shown_ids=[])]  # a legend

    def test_revision_rows_count_unique_sheets_and_clouds(self):
        rows = P.revision_rows(REVISIONS, self.rows())
        self.assertEqual([(r['sheets'], r['clouds']) for r in rows], [(1, None), (2, None), (1, None)])
        self.assertEqual(rows[0]['issued_to'], u'Client')
        rows = P.revision_rows(REVISIONS, self.rows(), self.clouds())
        # Rev 12: sheets 1, 2 (additional) + 3 (shown by a cloud); sheet 4 is not a listed sheet.
        self.assertEqual([(r['sheets'], r['clouds']) for r in rows], [(1, 2), (3, 2), (1, 1)])

    def test_exact_clouds(self):
        self.assertEqual(P.exact_clouds(self.clouds()), {1: set([11]), 2: set([12]), 3: set([12]), 4: set([12])})
        self.assertEqual(P.exact_clouds(None), {})

    def test_cloud_choice(self):
        choice = P.cloud_choice(self.clouds(), [11, 12], 'all', [1, 2])
        self.assertEqual(choice['cloud_ids'], [501, 502])
        self.assertEqual([c['cloud_id'] for c in choice['blocked']], [504])
        self.assertEqual((choice['clouds'], choice['tags'], choice['elsewhere']), (2, 3, 1))
        self.assertEqual(P.choice_text(choice), u'2 clouds and 3 tags will be deleted · 1 skipped · '
                                                u'1 of them also show on sheets that are not ticked')
        everything = P.cloud_choice(self.clouds(), [12], 'all', None)
        self.assertEqual((everything['clouds'], everything['tags'], everything['elsewhere']), (2, 2, 0))
        self.assertEqual(P.cloud_choice(self.clouds(), [], 'all', None)['clouds'], 0)
        self.assertEqual(P.choice_text(P.cloud_choice(self.clouds(), [], 'all', None)), u'No cloud will be deleted')
        self.assertEqual(P.cloud_choice(self.clouds(), [11], 'sheets', None)['cloud_ids'], [501])
        self.assertEqual(P.cloud_choice(self.clouds(), [12, 13], 'views', [3])['cloud_ids'], [502, 503])

    def test_cloud_lines_and_left_list(self):
        choice = P.cloud_choice(self.clouds(), [11, 12], 'all', None)
        lines = P.cloud_lines(choice, {1: u'A-101', 2: u'A-102', 3: u'A-103'})
        self.assertEqual([line['status'] for line in lines], [u'Will be deleted'] * 3 + [ISSUED])
        self.assertEqual(lines[1]['sheets'], u'A-102, A-103')
        self.assertEqual(lines[2]['sheets'], u'A-103, ?')
        self.assertEqual(lines[1]['drawn_in'], u'Plan')
        left = P.revisions_with_clouds(REVISIONS, self.clouds())
        self.assertEqual([(r['id'], r['clouds'], r['reason']) for r in left], [(11, 2, ISSUED), (12, 2, u''), (13, 1, u'')])


class PageRulesTests(unittest.TestCase):
    PAGE_FILES = ('ssn_revisions.py', 'ssn_revisions_dialogs.py', 'ssn_revisions_plan.py')

    def test_page_code_never_touches_the_api(self):
        for name in self.PAGE_FILES:
            source = read(name)
            self.assertNotRegex(source, r'(?m)^\s*(from|import)\s+Autodesk', name)
            self.assertNotIn('Transaction', source, name)

    def test_python_rules(self):
        for name in self.PAGE_FILES + ('ssn_revisions_writes.py',):
            source = read(name)
            self.assertTrue(source.startswith('# -*- coding: utf-8 -*-'), name)
            self.assertNotRegex(source, r'(?m)^\s*print\(', name)
            self.assertNotRegex(source, r'(?m)except\s*:', name)
            self.assertNotRegex(source, r'\bf[\'"]', name)

    def test_xaml_parses_and_uses_theme_tokens(self):
        for name in ('RevisionsPageUI.xaml', 'NewRevisionUI.xaml', 'RemoveCloudsUI.xaml'):
            source = read(name)
            ET.fromstring(source.encode('utf-8'))
            self.assertNotRegex(source, r'="#[0-9A-Fa-f]{3,8}"', name)
            self.assertNotRegex(source, r'="(White|Black)"', name)
            self.assertNotIn('<ControlTemplate TargetType="Button"', source, name)

    def test_page_styles_from_the_window_are_dynamic(self):
        source = read('RevisionsPageUI.xaml')
        self.assertNotIn('StaticResource SSN_', source)

    def test_controls_used_exist(self):
        for code, xamls in (('ssn_revisions.py', ('RevisionsPageUI.xaml',)),
                            ('ssn_revisions_dialogs.py', ('NewRevisionUI.xaml', 'RemoveCloudsUI.xaml'))):
            known = set()
            for xaml in xamls:
                known |= named(xaml)
            used = set(re.findall(r'self\.(UI_\w+)', read(code)))
            self.assertEqual(sorted(used - known), [], code)

    def test_tick_grids_get_range_ticks(self):
        self.assertIn('enable_range_tick(self.UI_table', read('ssn_revisions.py'))
        self.assertIn('enable_range_tick(self.UI_revisions', read('ssn_revisions_dialogs.py'))

    def test_dialogs_follow_the_brief(self):
        new = read('NewRevisionUI.xaml')
        self.assertIn('x:Name="UI_put_on"', new)
        remove = read('RemoveCloudsUI.xaml')
        self.assertRegex(remove, r'x:Name="UI_btn_cancel"[^>]*IsDefault="True"')
        self.assertRegex(remove, r'x:Name="UI_btn_delete"[^>]*BrandDangerButton')
        self.assertRegex(remove, r'x:Name="UI_keep"[^>]*IsChecked="True"')
        dialogs = read('ssn_revisions_dialogs.py')
        self.assertIn("'cloud_ids'", dialogs)
        self.assertIn("'keep_on_sheets'", dialogs)
        self.assertIn("strftime('%Y-%m-%d')", dialogs)

    def test_writes_report_no_new_sheets_and_raise_on_rollback(self):
        source = read('ssn_revisions_writes.py')
        self.assertIn("'new_ids': []", source)
        self.assertIn('create_revision(', source)
        self.assertIn('remove_revision_clouds(', source)
        self.assertIn("report.get('rolled_back')", source)
        self.assertIn("report.get('unresolved')", source)
        self.assertIn('TransactionStatus.Pending', source)

    def test_dialog_never_opens_inside_receive(self):
        source = read('ssn_revisions.py')
        self.assertIn('BeginInvoke', source)
        self.assertNotIn('ShowDialog', source)  # The dialogs open from ssn_revisions_dialogs.


if __name__ == '__main__':
    unittest.main(verbosity=2)
