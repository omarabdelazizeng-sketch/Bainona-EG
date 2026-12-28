# -*- coding: utf-8 -*-
"""Sheet Studio toolbar planning: numbers, collections, rename, revisions. No Revit or WPF."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona import sheet_actions_logic as A
from bainona.sheet_studio_logic import (clipboard_column_text, clipboard_column_values, filter_matches,
                                        validate_sheet_edits)


def row(sid, number, name=u'Plan', collection=-1, **extra):
    return dict({'id': sid, 'number': number, 'name': name, 'collection_id': collection, 'params': {}}, **extra)


class NumberTests(unittest.TestCase):
    def test_increment_keeps_width(self):
        self.assertEqual(A.increment_number(u'A-099', 1), u'A-100')
        self.assertEqual(A.increment_number(u'A-101', 0), u'A-101')
        self.assertEqual(A.increment_number(u'COVER', 2), u'COVER2')

    def test_new_sheets_refuse_used_empty_and_hidden(self):
        plan = A.plan_new(u'A-101', 3, u'', [row(1, u'A-102')], False)
        self.assertEqual([bool(p['reason']) for p in plan], [False, True, False])
        self.assertTrue(A.plan_new(u'  ', 1, u'', [], False)[0]['reason'])
        self.assertTrue(A.plan_new(u'A[1]', 1, u'', [], False)[0]['reason'])
        self.assertIn('U+200B', A.plan_new(u'A\u200b-1', 1, u'', [], False)[0]['reason'])
        self.assertTrue(A.plan_new(u'A-1', 1, u'Plan\u200b', [], False)[0]['reason'])

    def test_new_sheet_only_clashes_outside_collections(self):
        rows = [row(1, u'A-101', collection=77), row(2, u'A-102')]
        self.assertEqual([bool(p['reason']) for p in A.plan_new(u'A-101', 2, u'', rows, True)], [False, True])
        self.assertTrue(A.plan_new(u'A-101', 1, u'', rows, False)[0]['reason'])


class DuplicateTests(unittest.TestCase):
    def test_numbers_and_star_suffix(self):
        source = row(1, u'A-101')
        plan = A.plan_duplicates([source], 3, u'*', [source], False)
        self.assertEqual([p['number'] for p in plan], [u'A-101*', u'A-101*-2', u'A-101*-3'])
        self.assertEqual([p['reason'] for p in plan], [u'', u'', u''])

    def test_empty_suffix_is_refused(self):
        source = row(1, u'A-101')
        self.assertTrue(A.plan_duplicates([source], 1, u'', [source], False)[0]['reason'])

    def test_odd_source_name_does_not_stop_the_copy(self):
        source = row(1, u'A-101', u'Plan\u200b')
        plan = A.plan_duplicates([source], 1, u'-c', [source], False)[0]
        self.assertEqual((plan['reason'], plan['name']), (u'', u'Plan\u200b'))
        self.assertIn('number', A.plan_duplicates([source], 1, u'\u200b', [source], False)[0]['reason'])

    def test_checked_inside_the_source_collection(self):
        rows = [row(1, u'101', collection=5), row(2, u'101-copy', collection=6)]
        self.assertEqual(A.plan_duplicates(rows[:1], 1, u'-copy', rows, True)[0]['reason'], u'')
        self.assertEqual(A.plan_duplicates(rows[:1], 1, u'-copy', rows, True)[0]['collection_id'], 5)
        self.assertTrue(A.plan_duplicates(rows[:1], 1, u'-copy', rows, False)[0]['reason'])


class RenameTests(unittest.TestCase):
    ROWS = [row(1, u'A-101', u'Plan'), row(2, u'A-102', u'Section')]

    def run_plan(self, field, mode, text=u'', rows=None, others=(), collections=False, unticked=(), **options):
        rows = rows or self.ROWS
        entries = A.plan_rename(rows, list(rows) + list(others), collections, field, mode,
                                dict(options, text=text), unticked)
        return [(e['new'], e['status']) for e in entries]

    def test_prefix_and_suffix(self):
        self.assertEqual(self.run_plan('number', 'prefix', u'X'), [(u'XA-101', 'ok'), (u'XA-102', 'ok')])
        self.assertEqual(self.run_plan('name', 'suffix', u' - L1'), [(u'Plan - L1', 'ok'), (u'Section - L1', 'ok')])

    def test_number_shift_is_allowed(self):
        self.assertEqual(self.run_plan('number', 'set', u'A-{#}', start=102, step=1, pad=3),
                         [(u'A-102', 'ok'), (u'A-103', 'ok')])

    def test_clash_with_another_sheet_and_inside_the_batch(self):
        self.assertEqual(self.run_plan('number', 'replace', find=u'101', replace=u'900', others=[row(9, u'A-900')]),
                         [(u'A-900', 'blocked'), (u'A-102', 'unchanged')])
        self.assertEqual([s for n, s in self.run_plan('number', 'set', u'Z-1')], ['blocked', 'blocked'])
        self.assertEqual([s for n, s in self.run_plan('name', 'set', u'Same')], ['ok', 'ok'])

    def test_unticked_row_keeps_its_number_in_use(self):
        self.assertEqual(self.run_plan('number', 'set', u'A-{#}', start=102, step=1, pad=3, unticked=[2]),
                         [(u'A-102', 'blocked'), (u'A-102', 'skipped')])

    def test_unticked_row_takes_no_counter_number(self):
        self.assertEqual(self.run_plan('number', 'set', u'B-{#}', start=1, step=1, pad=2, unticked=[1]),
                         [(u'A-101', 'skipped'), (u'B-01', 'ok')])

    def test_same_number_in_another_collection_is_allowed(self):
        rows, others = [row(1, u'101', collection=5)], [row(2, u'201', collection=6)]
        self.assertEqual(self.run_plan('number', 'set', u'201', rows=rows, others=others, collections=True),
                         [(u'201', 'ok')])
        self.assertEqual(self.run_plan('number', 'set', u'201', rows=rows, others=others), [(u'201', 'blocked')])

    def test_match_case(self):
        rows = [row(1, u'A.a')]
        self.assertEqual(self.run_plan('number', 'replace', rows=rows, find=u'a', replace=u'B', match_case=True),
                         [(u'A.B', 'ok')])
        self.assertEqual(self.run_plan('number', 'replace', rows=rows, find=u'a', replace=u'B'), [(u'B.B', 'ok')])

    def test_tokens(self):
        rows = [row(1, u'A-101', u'Plan', token_values={u'Zone': u'T1'})]
        self.assertEqual(self.run_plan('name', 'set', u'{Sheet Number} {Sheet Name} {Zone}', rows=rows),
                         [(u'A-101 Plan T1', 'ok')])
        self.assertEqual(self.run_plan('name', 'set', u'{Nope}', rows=rows), [(u'Plan', 'blocked')])

    def test_bad_results_are_blocked(self):
        for text in (u'  ', u'[X]', u'X\u200b'):
            self.assertEqual([s for n, s in self.run_plan('number', 'set', text)], ['blocked', 'blocked'], repr(text))
        self.assertEqual([s for n, s in self.run_plan('name', 'set', u'')], ['blocked', 'blocked'])

    def test_untouched_legacy_value_is_not_an_error(self):
        rows = [row(1, u'A\x1f1', u'Plan ')]
        self.assertEqual(self.run_plan('number', 'replace', rows=rows, find=u'zz')[0][1], 'unchanged')
        self.assertEqual(self.run_plan('name', 'prefix', u'', rows=rows), [(u'Plan ', 'unchanged')])

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            self.run_plan('number', 'regex')
        with self.assertRaises(ValueError):
            self.run_plan('title', 'set')


class RevisionTests(unittest.TestCase):
    def test_only_the_given_revisions_change(self):
        self.assertEqual(A.change_revisions([1, 2], [], add=[3]), (1, 2, 3))
        self.assertEqual(A.change_revisions([5], [], add=[3]), (3, 5))
        self.assertEqual(A.change_revisions([1, 2], [], remove=[2, 9]), (1,))

    def test_cloud_revision_is_not_added_again(self):
        self.assertEqual(A.change_revisions([1], [3], add=[3]), (1,))


class DeleteEffectTests(unittest.TestCase):
    def test_unplaced_needs_every_sheet_of_the_view(self):
        legend = {'id': 50, 'label': u'Legend', 'kind': 'View', 'sheet_ids': [1, 2, 3]}
        plan = {'id': 51, 'label': u'L1', 'kind': 'View', 'sheet_ids': [1]}
        rows = [row(1, u'A', placed_contents=[legend, plan]), row(2, u'B', placed_contents=[legend])]
        effects = A.delete_effects(rows)
        self.assertEqual((effects[0]['unplaced'], effects[0]['elsewhere']), ([u'L1'], [u'Legend']))
        rows.append(row(3, u'C', placed_contents=[legend]))
        self.assertEqual(A.delete_effects(rows)[1]['unplaced'], [u'Legend'])


class SharedLogicTests(unittest.TestCase):
    def test_hidden_character_blocks_number_and_name(self):
        rows = [row(1, u'A-101'), row(2, u'A-102')]
        edits = [{'id': 1, 'key': 'number', 'value': u'A-102\u200b'}, {'id': 2, 'key': 'name', 'value': u'x\u202e'}]
        # The frozen old tool and the Excel import keep their behaviour (warning only).
        self.assertEqual(validate_sheet_edits(rows, edits), {})
        errors = validate_sheet_edits(rows, edits, block_hidden=True)
        self.assertEqual(set(errors), {(1, 'number'), (2, 'name')})
        self.assertIn('U+200B', errors[(1, 'number')])

    def test_filter_by_any_parameter(self):
        a, b = row(1, u'A', params={'guid:g': u'Plans'}), row(2, u'B')
        filters = {'parameter': {u'Plans'}}
        self.assertTrue(filter_matches(a, filters, {}, 'collection', 'guid:g'))
        self.assertFalse(filter_matches(b, filters, {}, 'collection', 'guid:g'))
        self.assertTrue(filter_matches(b, {'parameter': {u'(None)'}}, {}, 'collection', 'guid:g'))

    def test_clipboard_round_trip(self):
        values = [u'001', u'', u'a\tb', u'say "hi"', u'line\r\nbreak', u'']
        self.assertEqual(clipboard_column_values(clipboard_column_text(values)), values)


if __name__ == '__main__':
    unittest.main()
