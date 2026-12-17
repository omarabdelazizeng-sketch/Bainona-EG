#!/usr/bin/env python3
"""Sheet Studio Excel-link diff and rename preview. No Revit, WPF or packages."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona import sheet_studio_sync as S

MAP = {'number': 'Sheet Number', 'name': 'Sheet Name', 'drawn_by': 'Drawn By'}


def xl(row, number, name=None, drawn=None):
    out = {'_row': row, 'Sheet Number': number}
    if name is not None:
        out['Sheet Name'] = name
    if drawn is not None:
        out['Drawn By'] = drawn
    return out


def sheet(sid, number, name, drawn=u''):
    return {'id': sid, 'number': number, 'name': name, 'drawn_by': drawn}


class NormaliseTests(unittest.TestCase):
    def test_values(self):
        self.assertEqual(S.normalise_number(101.0), u'101')
        self.assertEqual(S.normalise_number(101.5), u'101.5')
        self.assertEqual(S.normalise_number(101), u'101')
        self.assertEqual(S.normalise_number(u'  A-001 \t'), u'A-001')
        self.assertEqual(S.normalise_number(u'007'), u'007')
        self.assertEqual(S.normalise_number(None), u'')
        self.assertEqual(S.normalise_number(''), u'')


class DiffTests(unittest.TestCase):
    def test_float_number_matches_text_sheet_number(self):
        d = S.diff_excel_rows([xl(2, 101.0, u'Plan')], [sheet(1, u'101', u'Plan')], MAP)
        self.assertEqual((d['new'], d['changed'], d['missing'], d['problems']), ([], [], [], []))
        self.assertEqual(d['unchanged_count'], 1)

    def test_changed_only_differing_fields_and_blank_cell_ignored(self):
        rows = [xl(2, u'A-101', u'New name', u''), xl(3, u'A-102', u'', u'OA')]
        sheets = [sheet(1, u'A-101', u'Old name', u'XY'), sheet(2, u'A-102', u'Keep', u'XY')]
        d = S.diff_excel_rows(rows, sheets, MAP)
        self.assertEqual(d['changed'], [
            {'row': 2, 'id': 1, 'number': u'A-101', 'changes': [('name', u'Old name', u'New name')]},
            {'row': 3, 'id': 2, 'number': u'A-102', 'changes': [('drawn_by', u'XY', u'OA')]}])
        self.assertEqual(d['unchanged_count'], 0)

    def test_blank_cell_only_counts_as_unchanged(self):
        d = S.diff_excel_rows([xl(2, u'A-1', u'  ')], [sheet(1, u'A-1', u'Name')], MAP)
        self.assertEqual(d['changed'], [])
        self.assertEqual(d['unchanged_count'], 1)

    def test_new_and_missing_sorted_naturally(self):
        rows = [xl(2, u'A-10', u'Ten', u''), xl(3, u'A-2', u'Two')]
        sheets = [sheet(7, u'B-10', u'x'), sheet(8, u'B-9', u'y')]
        d = S.diff_excel_rows(rows, sheets, MAP)
        self.assertEqual(d['new'], [{'row': 3, 'number': u'A-2', 'values': {'name': u'Two'}},
                                    {'row': 2, 'number': u'A-10', 'values': {'name': u'Ten'}}])
        self.assertEqual(d['missing'], [{'id': 8, 'number': u'B-9', 'name': u'y'},
                                        {'id': 7, 'number': u'B-10', 'name': u'x'}])

    def test_duplicate_numbers_in_excel_listed_and_not_applied(self):
        rows = [xl(2, 101.0, u'One'), xl(5, u' 101 ', u'Other')]
        d = S.diff_excel_rows(rows, [sheet(1, u'101', u'Old')], MAP)
        self.assertEqual([(p['row'], p['number']) for p in d['problems']], [(2, u'101'), (5, u'101')])
        self.assertIn('appears 2 times', d['problems'][0]['message'])
        self.assertEqual((d['new'], d['changed'], d['missing'], d['unchanged_count']), ([], [], [], 0))

    def test_blank_number_on_non_blank_row_is_a_problem(self):
        d = S.diff_excel_rows([xl(4, u'', u'Orphan name')], [], MAP)
        self.assertEqual(len(d['problems']), 1)
        self.assertEqual(d['problems'][0]['row'], 4)
        self.assertEqual(d['new'], [])

    def test_fully_blank_rows_skipped_silently(self):
        rows = [xl(2, u'', u'', u''), {'_row': 3, 'Sheet Number': None}, xl(4, u'A-1', u'N')]
        d = S.diff_excel_rows(rows, [], MAP)
        self.assertEqual(d['problems'], [])
        self.assertEqual([n['row'] for n in d['new']], [4])

    def test_number_header_not_found(self):
        d = S.diff_excel_rows([{'_row': 2, 'Number': u'A-1'}], [sheet(1, u'A-1', u'x')], MAP)
        self.assertEqual(len(d['problems']), 1)
        self.assertIn('Sheet Number', d['problems'][0]['message'])
        self.assertEqual((d['new'], d['changed'], d['missing']), ([], [], []))

    def test_header_match_tolerates_case_and_spaces(self):
        d = S.diff_excel_rows([{'_row': 2, ' sheet number ': u'A-1', 'SHEET NAME': u'New'}],
                              [sheet(1, u'A-1', u'Old')], MAP)
        self.assertEqual(d['changed'][0]['changes'], [('name', u'Old', u'New')])


IDMAP = {'number': 'Sheet Number', 'name': 'Sheet Name', 'unique_id': 'Sheet ID'}


def xid(row, uid, number, name=None):
    out = xl(row, number, name)
    out['Sheet ID'] = uid
    return out


def sid(eid, uid, number, name):
    out = sheet(eid, number, name)
    out['unique_id'] = uid
    return out


class IdMatchTests(unittest.TestCase):
    SHEETS = [sid(1, u'u1', u'A-101', u'Plan'), sid(2, u'u2', u'A-102', u'Section')]

    def test_id_match_wins_and_renumber_is_a_change(self):
        d = S.diff_excel_rows([xid(2, u'u1', u'A-201', u'Plan')], self.SHEETS, IDMAP)
        self.assertEqual(d['changed'], [{'row': 2, 'id': 1, 'number': u'A-201',
                                         'changes': [('number', u'A-101', u'A-201')]}])
        self.assertEqual(d['new'], [])
        self.assertEqual([m['id'] for m in d['missing']], [2])

    def test_unknown_id_is_a_problem_never_new(self):
        d = S.diff_excel_rows([xid(3, u'zzz', u'A-999', u'X')], self.SHEETS, IDMAP)
        self.assertEqual(d['new'], [])
        self.assertEqual(len(d['problems']), 1)
        self.assertIn('Sheet ID not found', d['problems'][0]['message'])

    def test_blank_id_falls_back_to_number(self):
        d = S.diff_excel_rows([xid(2, u'', u'A-102', u'Renamed'), xid(3, u' ', u'A-300', u'New')],
                              self.SHEETS, IDMAP)
        self.assertEqual(d['changed'][0]['id'], 2)
        self.assertEqual(d['new'][0]['number'], u'A-300')

    def test_id_matched_sheet_never_matched_by_number_nor_missing(self):
        # u1 moves away from A-101 while a blank-ID row still says A-101.
        rows = [xid(2, u'u1', u'A-150'), xid(3, u'', u'A-101', u'Other')]
        d = S.diff_excel_rows(rows, self.SHEETS, IDMAP)
        self.assertEqual([c['id'] for c in d['changed']], [1])
        self.assertEqual(d['new'], [])
        self.assertEqual([(p['row'], 'already used' in p['message']) for p in d['problems']], [(3, True)])
        self.assertNotIn(1, [m['id'] for m in d['missing']])

    def test_blank_number_with_id_keeps_number(self):
        d = S.diff_excel_rows([xid(2, u'u1', u'', u'New name')], self.SHEETS, IDMAP)
        self.assertEqual(d['changed'][0]['changes'], [('name', u'Plan', u'New name')])
        self.assertEqual(d['problems'], [])

    def test_duplicate_ids_all_copies_problems(self):
        d = S.diff_excel_rows([xid(2, u'u1', u'A-101'), xid(4, u'u1', u'A-109')], self.SHEETS, IDMAP)
        self.assertEqual(sorted(p['row'] for p in d['problems']), [2, 4])
        self.assertIn('appears 2 times', d['problems'][0]['message'])
        self.assertEqual((d['changed'], d['new']), ([], []))

    def test_id_rows_do_not_count_as_duplicate_numbers(self):
        rows = [xid(2, u'u1', u'A-101'), xid(3, u'', u'A-101')]
        d = S.diff_excel_rows(rows, self.SHEETS, IDMAP)
        self.assertNotIn('appears', u' '.join(p['message'] for p in d['problems']))

    def test_renumber_onto_another_existing_sheet_is_a_problem(self):
        d = S.diff_excel_rows([xid(2, u'u1', u'A-102')], self.SHEETS, IDMAP)
        self.assertEqual(d['changed'], [])
        self.assertIn('already used by another sheet', d['problems'][0]['message'])

    def test_renumber_onto_same_new_number_as_a_new_row(self):
        d = S.diff_excel_rows([xid(2, u'u1', u'A-500'), xid(3, u'', u'A-500', u'N')], self.SHEETS, IDMAP)
        self.assertEqual(sorted(p['row'] for p in d['problems']), [2, 3])
        self.assertEqual((d['changed'], d['new']), ([], []))

    def test_missing_id_column_falls_back_to_numbers(self):
        d = S.diff_excel_rows([xl(2, u'A-101', u'Plan')], self.SHEETS, IDMAP)
        self.assertEqual(d['unchanged_count'], 1)


CMAP = {'number': 'Sheet Number', 'name': 'Sheet Name', 'collection': 'Collection'}


class CollectionTests(unittest.TestCase):
    SHEETS = [dict(sheet(1, u'101', u'Arch'), collection=u'AR'),
              dict(sheet(2, u'101', u'Mech'), collection=u'ME')]

    def row(self, r, coll, number, name):
        out = xl(r, number, name)
        out['Collection'] = coll
        return out

    def test_same_number_in_two_collections_matches_each(self):
        d = S.diff_excel_rows([self.row(2, u'AR', 101.0, u'Arch'), self.row(3, u'ME', u'101', u'Mech 2')],
                              self.SHEETS, CMAP)
        self.assertEqual(d['unchanged_count'], 1)
        self.assertEqual(d['changed'], [{'row': 3, 'id': 2, 'number': u'101', 'collection': u'ME',
                                         'changes': [('name', u'Mech', u'Mech 2')]}])
        self.assertEqual(d['problems'], [])

    def test_new_in_other_collection_and_messages_show_collection(self):
        d = S.diff_excel_rows([self.row(2, u'ST', u'101', u'S'), self.row(3, u'AR', u'101', u'x'),
                               self.row(4, u'AR', u'101', u'y')], self.SHEETS, CMAP)
        self.assertEqual(d['new'][0]['collection'], u'ST')
        self.assertIn(u'AR / 101', d['problems'][0]['message'])
        self.assertEqual([m['id'] for m in d['missing']], [2])


class RenameTests(unittest.TestCase):
    ITEMS = [{'id': 1, 'number': u'A-101', 'name': u'Plan'},
             {'id': 2, 'number': u'A-102', 'name': u'Section'}]

    def run_preview(self, *args, **kwargs):
        return [(r['new'], r['status']) for r in S.rename_preview(self.ITEMS, *args, **kwargs)]

    def test_prefix_and_suffix(self):
        self.assertEqual(self.run_preview('number', 'prefix', u'X'), [(u'XA-101', 'ok'), (u'XA-102', 'ok')])
        self.assertEqual(self.run_preview('name', 'suffix', u' - L1'),
                         [(u'Plan - L1', 'ok'), (u'Section - L1', 'ok')])

    def test_replace_is_literal_case_sensitive_all_occurrences(self):
        items = [{'id': 1, 'number': u'A.1.a.1', 'name': u'x'}]
        out = S.rename_preview(items, 'number', 'replace', u'', find=u'.1', replace=u'-9')
        self.assertEqual(out[0]['new'], u'A-9.a-9')
        out = S.rename_preview(items, 'number', 'replace', u'', find=u'a', replace=u'B')
        self.assertEqual(out[0]['new'], u'A.1.B.1')

    def test_unchanged(self):
        self.assertEqual(self.run_preview('name', 'replace', u'', find=u'zzz', replace=u'y'),
                         [(u'Plan', 'unchanged'), (u'Section', 'unchanged')])

    def test_set_to_same_number_is_duplicate_names_are_not(self):
        self.assertEqual(self.run_preview('number', 'set', u'Z-1'), [(u'Z-1', 'duplicate'), (u'Z-1', 'duplicate')])
        self.assertEqual(self.run_preview('name', 'set', u'Same'), [(u'Same', 'ok'), (u'Same', 'ok')])

    def test_duplicate_with_other_numbers(self):
        out = self.run_preview('number', 'replace', u'', find=u'101', replace=u'900', other_numbers=[u'A-900'])
        self.assertEqual(out, [(u'A-900', 'duplicate'), (u'A-102', 'unchanged')])

    def test_empty(self):
        self.assertEqual(self.run_preview('name', 'set', u'  ')[0][1], 'empty')

    def test_hidden(self):
        self.assertEqual(self.run_preview('number', 'suffix', u'​')[0][1], 'hidden')

    def test_invalid_revit_characters(self):
        self.assertEqual(self.run_preview('number', 'prefix', u'[X]')[0][1], 'invalid')
        self.assertEqual(self.run_preview('number', 'prefix', u'X/')[0][1], 'ok')

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            S.rename_preview(self.ITEMS, 'number', 'regex', u'x')
        with self.assertRaises(ValueError):
            S.rename_preview(self.ITEMS, 'title', 'set', u'x')


class ReviewRegressionTests(unittest.TestCase):
    """CodeRabbit review of PR #211."""

    def test_all_blank_rows_still_find_the_number_column(self):
        d = S.diff_excel_rows([{'_row': 2, 'Sheet Number': None}], [sheet(1, u'A-101', u'Plan')], MAP)
        self.assertEqual(d['problems'], [])
        self.assertEqual([m['id'] for m in d['missing']], [1])

    def test_mapped_collection_column_missing_is_reported(self):
        d = S.diff_excel_rows([xl(2, u'101', u'Arch')],
                              [dict(sheet(1, u'101', u'Arch'), collection=u'AR')], CMAP)
        self.assertEqual(d['new'], [])
        self.assertEqual(len(d['problems']), 1)
        self.assertIn(u'Collection', d['problems'][0]['message'])

    def test_duplicate_valid_id_rows_are_rejected_but_sheet_not_missing(self):
        sheets = [sid(1, u'u1', u'A-101', u'Plan')]
        d = S.diff_excel_rows([xid(2, u'u1', u'A-101', u'Plan'), xid(3, u'u1', u'A-101', u'Plan')], sheets, IDMAP)
        self.assertEqual(len(d['problems']), 2)
        self.assertEqual(d['missing'], [])


if __name__ == '__main__':
    unittest.main()
