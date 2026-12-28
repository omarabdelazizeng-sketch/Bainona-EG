# -*- coding: utf-8 -*-
"""Unit tests for family_purge_logic (Family Purge).

Pure logic only: the worth-it border, row status and what can be done, ticks,
filters, summary, confirmation lines, run result, size text, names, size memory.
"""

from __future__ import print_function

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from bainona import family_purge_logic as P
from bainona.family_purge_logic import (
    Source, FamilyRow, refresh_row, is_worth_it, sort_rows, summary, categories,
    sources_of, filter_rows, rows_for, footer, confirm_lines, needs_ack, run_summary,
    mark_size_only, kinds_text, name_is_safe, format_size, elapsed_text, cache_key, load_cache,
    save_cache, default_cache_path, make_cache_entry,
    KIND_OPEN, KIND_RVT, KIND_RFA, SAVE_NONE, SAVE_BACKUP, SAVE_SYNC,
    ACT_CLEAN, ACT_DELETE, ALREADY_CLEAN, KEPT, CHIP_ALL, CHIP_CLEAN, CHIP_UNUSED, MIN_SAVING_BYTES,
)

DASH = u'\u2013'
ARROW = u'\u2192'
KB = 1024
MB = 1024 * 1024
GB = 1024 * MB


def src(key='A', kind=KIND_RVT, can_purge=True, save_how=SAVE_NONE, name=None):
    return Source(key, name or (key + '.rvt'), kind, path=u'C:\\models\\' + key + u'.rvt',
                  can_purge=can_purge, save_how=save_how)


def row(source, name=u'Fam', size=1000000, clean=500000, unused=5, is_unused=False,
        category=u'Doors', **raw):
    """A cleanable row by default: saves 500000 bytes."""
    r = FamilyRow(source, u'uid-' + name, name, category, 2, 3)
    r.SizeBytes = size
    r.SizeClean = clean
    r.UnusedCount = unused
    r.IsUnused = is_unused
    for k, v in raw.items():
        setattr(r, k, v)
    refresh_row(r)
    return r


def with_saving(source, saving, **kw):
    return row(source, size=500000, clean=500000 - saving, **kw)


class WorthItBorder(unittest.TestCase):

    def test_constant_is_100_kb(self):
        self.assertEqual(MIN_SAVING_BYTES, 102400)

    def test_one_byte_below_is_not_worth_it(self):
        r = with_saving(src(), MIN_SAVING_BYTES - 1)
        self.assertEqual(r.SavesBytes, 102399)
        self.assertFalse(is_worth_it(r))
        self.assertFalse(r.CanClean)
        self.assertEqual(r.SavesText, DASH)
        self.assertEqual(r.Status, u'Already clean')

    def test_exactly_at_the_border_is_worth_it(self):
        r = with_saving(src(), MIN_SAVING_BYTES)
        self.assertEqual(r.SavesBytes, 102400)
        self.assertTrue(is_worth_it(r))
        self.assertTrue(r.CanClean)
        self.assertEqual(r.SavesText, u'100.0 KB')
        self.assertEqual(r.Status, u'Can be cleaned')

    def test_saving_is_never_negative(self):
        r = row(src(), size=1000, clean=5000)
        self.assertEqual(r.SavesBytes, 0)
        self.assertFalse(is_worth_it(r))

    def test_unknown_sizes_give_no_saving(self):
        self.assertIsNone(row(src(), clean=None).SavesBytes)
        self.assertIsNone(row(src(), size=None).SavesBytes)
        self.assertFalse(is_worth_it(row(src(), clean=None)))


class DerivedText(unittest.TestCase):

    def test_texts_of_a_measured_row(self):
        s = src()
        r = row(s, name=u'Door', size=1000000, clean=500000, unused=3,
                UnusedKinds={u'materials': 2, u'text types': 1})
        r.Placed = None
        refresh_row(r)
        self.assertEqual(r.SizeText, u'976.6 KB')
        self.assertEqual(r.SavesText, u'488.3 KB')
        self.assertEqual(r.TypesText, u'2')
        self.assertEqual(r.PlacedText, DASH)
        self.assertEqual(r.UnusedText, u'3')
        self.assertEqual(r.DetailText, u'2 materials, 1 text type')
        self.assertEqual(r.FileName, u'A.rvt')
        self.assertEqual(r.SourceKey, 'A')

    def test_unmeasured_row_shows_dashes(self):
        r = row(src(), size=None, clean=None, unused=None)
        self.assertEqual(r.SizeText, DASH)
        self.assertEqual(r.SavesText, DASH)
        self.assertEqual(r.UnusedText, DASH)

    def test_size_text_after_cleaning(self):
        r = row(src(), size=5033164, clean=2000000, SizeAfter=1992294)
        self.assertEqual(r.SizeText, u'4.8 MB ' + ARROW + u' 1.9 MB')

    def test_source_texts(self):
        s = Source('k', u'Model', KIND_OPEN, path=u'C:\\a\\b\\Model.rvt')
        self.assertEqual(s.KindText, u'Open model')
        self.assertEqual(s.Folder, u'C:\\a\\b')
        self.assertEqual(Source('k', u'x', KIND_RVT).KindText, u'Model')
        self.assertEqual(Source('k', u'x', KIND_RFA).KindText, u'Family file')
        self.assertEqual(Source('k', u'x', KIND_RFA).Folder, u'')

    def test_source_selected_follows_can_scan(self):
        self.assertTrue(Source('k', u'x', KIND_RVT).IsSelected)
        self.assertFalse(Source('k', u'x', KIND_RVT, can_scan=False).IsSelected)


class StatusOrder(unittest.TestCase):

    def test_each_status_in_order(self):
        r = row(src(), is_unused=True, Outcome=u'Cleaned', OutcomeOk=True,
                Block=u'Locked by someone', Editable=False)
        self.assertEqual((r.Status, r.StatusKind), (u'Cleaned', 'ok'))

        r.Outcome = u'Could not save'
        r.OutcomeOk = False
        refresh_row(r)
        self.assertEqual((r.Status, r.StatusKind), (u'Could not save', 'error'))

        r.Outcome = u''
        refresh_row(r)
        self.assertEqual((r.Status, r.StatusKind), (u'Locked by someone', 'muted'))

        r.Block = u''
        refresh_row(r)
        self.assertEqual((r.Status, r.StatusKind), (u'Unused in model', 'warn'))

        r.IsUnused = False
        refresh_row(r)
        self.assertEqual((r.Status, r.StatusKind), (u'Can be cleaned', 'accent'))

        r.SizeClean = r.SizeBytes
        refresh_row(r)
        self.assertEqual((r.Status, r.StatusKind), (u'Cannot be opened', 'muted'))

        r.Editable = True
        r.SizeBytes = None
        refresh_row(r)
        self.assertEqual((r.Status, r.StatusKind), (u'Not measured', 'muted'))

        r.SizeBytes = 1000000
        refresh_row(r)
        self.assertEqual((r.Status, r.StatusKind), (u'Already clean', 'ok'))

    def test_size_without_a_clean_size_is_not_called_clean(self):
        r = row(src(), clean=None, unused=None)
        self.assertEqual((r.Status, r.CanClean), (u'Not measured', False))

    def test_unused_wins_over_can_be_cleaned(self):
        r = row(src(), is_unused=True)
        self.assertEqual(r.Status, u'Unused in model')

    def test_cleanable_but_not_editable_reads_can_be_cleaned_first(self):
        # worth-it comes before 'Cannot be opened' in the order, but CanClean is False.
        r = row(src(), Editable=False)
        self.assertEqual(r.Status, u'Can be cleaned')
        self.assertFalse(r.CanClean)


class CanCleanCanDelete(unittest.TestCase):

    def test_plain_cleanable_row(self):
        r = row(src())
        self.assertTrue(r.CanClean)
        self.assertFalse(r.CanDelete)
        self.assertTrue(r.CanTick)

    def test_clean_is_blocked_by_each_reason(self):
        cases = [
            ('source cannot purge', row(src(can_purge=False))),
            ('not editable', row(src(), Editable=False)),
            ('block', row(src(), Block=u'Locked by omar')),
            ('deleted', row(src(), Deleted=True)),
            ('nothing unused', row(src(), unused=0)),
            ('unused count unknown', row(src(), unused=None)),
            ('not worth it', row(src(), clean=950000)),
            ('saving unknown', row(src(), clean=None)),
            ('unsafe name', row(src(), name=u'Door: 1')),
            ('empty name', row(src(), name=u'')),
        ]
        for label, r in cases:
            self.assertFalse(r.CanClean, label)
            self.assertFalse(r.CanTick, label)

    def test_delete_needs_is_unused_true(self):
        self.assertTrue(row(src(), is_unused=True).CanDelete)
        self.assertFalse(row(src(), is_unused=False).CanDelete)
        self.assertFalse(row(src(), is_unused=None).CanDelete)

    def test_delete_is_blocked_by_each_reason(self):
        cases = [
            ('source cannot purge', row(src(can_purge=False), is_unused=True)),
            ('rfa file', row(src(kind=KIND_RFA), is_unused=True)),
            ('block', row(src(), is_unused=True, Block=u'Locked by omar')),
            ('deleted', row(src(), is_unused=True, Deleted=True)),
        ]
        for label, r in cases:
            self.assertFalse(r.CanDelete, label)

    def test_size_only_row_offers_and_counts_nothing(self):
        r = row(src(), is_unused=True)
        r.IsSelected = True
        self.assertTrue(r.CanClean and r.CanDelete)
        size = r.SizeText
        mark_size_only(r, u'Rebar shape: size only')
        self.assertEqual((r.Status, r.StatusKind), (u'Rebar shape: size only', 'muted'))
        self.assertFalse(r.CanTick or r.CanClean or r.CanDelete or r.IsSelected)
        self.assertEqual((r.SizeText, r.SavesText, r.DetailText), (size, DASH, u''))
        s = summary([r])
        self.assertEqual((s['families'], s['cleanable'], s['saves_bytes'], s['unused']), (1, 0, 0, 0))
        self.assertGreater(s['total_bytes'], 0)
        self.assertEqual(filter_rows([r], chip=CHIP_CLEAN) + filter_rows([r], chip=CHIP_UNUSED), [])

    def test_delete_does_not_need_editable_or_safe_name_or_size(self):
        r = row(src(), is_unused=True, Editable=False, name=u'a/b', size=None,
                clean=None, unused=None)
        self.assertTrue(r.CanDelete)
        self.assertFalse(r.CanClean)

    def test_open_model_row_can_be_both(self):
        r = row(src(kind=KIND_OPEN), is_unused=True)
        self.assertTrue(r.CanClean)
        self.assertTrue(r.CanDelete)

    def test_rfa_row_can_be_cleaned_never_deleted(self):
        r = row(src(kind=KIND_RFA), is_unused=None)
        self.assertTrue(r.CanClean)
        self.assertFalse(r.CanDelete)
        r2 = row(src(kind=KIND_RFA), is_unused=True)
        self.assertFalse(r2.CanDelete)
        self.assertTrue(r2.CanClean)

    def test_rfa_row_placed_is_none(self):
        r = FamilyRow(src(kind=KIND_RFA), u'C:\\f\\Door.rfa', u'Door', u'Doors', 4, None)
        self.assertEqual(r.PlacedText, DASH)
        self.assertEqual(r.FamilyId, 0)


class AfterACleanRun(unittest.TestCase):

    def test_a_cleaned_family_is_not_offered_again(self):
        r = row(src(), size=5000000, clean=2000000, IsSelected=True)
        self.assertTrue(r.CanClean)
        r.SizeAfter, r.Outcome, r.OutcomeOk = 2000000, u'Cleaned', True
        refresh_row(r)
        self.assertFalse(r.CanClean)
        self.assertFalse(r.IsSelected)
        self.assertEqual(r.SavesText, DASH)
        self.assertEqual(r.Status, u'Cleaned')


class TotalAfterACleanRun(unittest.TestCase):

    def test_total_uses_the_new_size_of_a_cleaned_family(self):
        s = src()
        rows = [row(s, name=u'a', size=5000000, SizeAfter=2000000), row(s, name=u'b', size=1000000)]
        self.assertEqual(summary(rows)['total_bytes'], 3000000)


class LosingTheTick(unittest.TestCase):

    def test_blocked_row_loses_its_tick_and_does_not_get_it_back(self):
        r = row(src())
        r.IsSelected = True
        refresh_row(r)
        self.assertTrue(r.IsSelected)
        r.Block = u'Locked by omar'
        refresh_row(r)
        self.assertFalse(r.IsSelected)
        r.Block = u''
        refresh_row(r)
        self.assertFalse(r.IsSelected)
        self.assertTrue(r.CanTick)

    def test_tick_survives_while_it_still_qualifies(self):
        r = row(src())
        r.IsSelected = True
        refresh_row(r)
        r.Types = 9
        refresh_row(r)
        self.assertTrue(r.IsSelected)

    def test_row_that_can_only_be_deleted_loses_tick_when_no_longer_unused(self):
        r = row(src(), is_unused=True, unused=0)
        r.IsSelected = True
        refresh_row(r)
        self.assertTrue(r.IsSelected)
        r.IsUnused = False
        refresh_row(r)
        self.assertFalse(r.IsSelected)

    def test_new_row_is_not_ticked(self):
        self.assertFalse(row(src()).IsSelected)


class SortSummaryAndLists(unittest.TestCase):

    def test_sort_largest_first_unmeasured_last_then_name(self):
        s = src()
        small = row(s, name=u'Small', size=300, clean=None)
        big_b = row(s, name=u'bravo', size=900, clean=None)
        big_a = row(s, name=u'Alpha', size=900, clean=None)
        none_z = row(s, name=u'Zed', size=None, clean=None)
        none_a = row(s, name=u'Ant', size=None, clean=None)
        zero = row(s, name=u'Zero', size=0, clean=None)
        ordered = sort_rows([none_z, small, big_b, none_a, zero, big_a])
        self.assertEqual([r.Name for r in ordered],
                         [u'Alpha', u'bravo', u'Small', u'Zero', u'Ant', u'Zed'])

    def test_sort_does_not_change_the_input(self):
        s = src()
        a, b = row(s, name=u'a', size=1, clean=None), row(s, name=u'b', size=2, clean=None)
        rows = [a, b]
        sort_rows(rows)
        self.assertEqual(rows, [a, b])

    def test_summary_leaves_out_deleted_rows(self):
        s = src()
        a = row(s, name=u'a', size=1000000, clean=500000)          # cleanable, saves 500000
        b = row(s, name=u'b', size=200000, clean=190000, is_unused=True)  # unused, not worth it
        c = row(s, name=u'c', size=3000000, clean=1000000, Deleted=True)
        d = row(s, name=u'd', size=None, clean=None, unused=None)
        got = summary([a, b, c, d])
        self.assertEqual(got['families'], 3)
        self.assertEqual(got['total_bytes'], 1200000)
        self.assertEqual(got['total_text'], u'1.1 MB')
        self.assertEqual(got['cleanable'], 1)
        self.assertEqual(got['saves_bytes'], 500000)
        self.assertEqual(got['saves_text'], u'488.3 KB')
        self.assertEqual(got['unused'], 1)

    def test_summary_saves_only_counts_rows_that_can_be_cleaned(self):
        s = src(can_purge=False)
        r = row(s)
        self.assertEqual(r.SavesBytes, 500000)
        got = summary([r])
        self.assertEqual(got['cleanable'], 0)
        self.assertEqual(got['saves_bytes'], 0)
        self.assertEqual(got['saves_text'], u'0 B')

    def test_summary_of_nothing(self):
        got = summary([])
        self.assertEqual((got['families'], got['total_bytes'], got['total_text']),
                         (0, 0, u'0 B'))

    def test_categories_and_sources_sorted_unique(self):
        a, b = src('B'), src('A')
        rows = [row(a, category=u'Windows'), row(b, category=u'Doors'),
                row(a, name=u'x', category=u'Doors'), row(b, name=u'y', category=u'')]
        self.assertEqual(categories(rows), [u'Doors', u'Windows'])
        self.assertEqual(sources_of(rows), ['A', 'B'])


class FiltersAndTicks(unittest.TestCase):

    def setUp(self):
        self.a, self.b = src('A', name=u'Alpha.rvt'), src('B', name=u'Beta.rvt')
        self.r1 = row(self.a, name=u'Door Single', category=u'Doors')                   # clean
        self.r2 = row(self.a, name=u'Window Fixed', category=u'Windows', is_unused=True)  # unused + clean
        self.r3 = row(self.b, name=u'Door Double', category=u'Doors', clean=990000)     # already clean
        self.r4 = row(self.b, name=u'Chair', category=u'Furniture', is_unused=True, unused=0)
        self.rows = [self.r1, self.r2, self.r3, self.r4]

    def test_no_filter_returns_all(self):
        self.assertEqual(filter_rows(self.rows), self.rows)

    def test_query_is_case_insensitive_on_name_category_and_file(self):
        self.assertEqual(filter_rows(self.rows, u'DOOR'), [self.r1, self.r3])
        self.assertEqual(filter_rows(self.rows, u'furniture'), [self.r4])
        self.assertEqual(filter_rows(self.rows, u'beta'), [self.r3, self.r4])
        self.assertEqual(filter_rows(self.rows, u'  chair '), [self.r4])
        self.assertEqual(filter_rows(self.rows, u'nothing like this'), [])

    def test_category_and_source(self):
        self.assertEqual(filter_rows(self.rows, category=u'Doors'), [self.r1, self.r3])
        self.assertEqual(filter_rows(self.rows, source_key='B'), [self.r3, self.r4])
        self.assertEqual(filter_rows(self.rows, category=u'Doors', source_key='B'), [self.r3])

    def test_chips(self):
        self.assertEqual(filter_rows(self.rows, chip=CHIP_ALL), self.rows)
        self.assertEqual(filter_rows(self.rows, chip=CHIP_CLEAN), [self.r1, self.r2])
        self.assertEqual(filter_rows(self.rows, chip=CHIP_UNUSED), [self.r2, self.r4])

    def test_all_filters_together(self):
        self.assertEqual(filter_rows(self.rows, u'window', u'Windows', 'A', CHIP_UNUSED),
                         [self.r2])
        self.assertEqual(filter_rows(self.rows, u'door', u'Doors', 'A', CHIP_UNUSED), [])

    def test_ticks_survive_filtering(self):
        self.r1.IsSelected = True
        self.r2.IsSelected = True
        shown = filter_rows(self.rows, u'window')
        self.assertEqual(shown, [self.r2])
        self.assertTrue(self.r1.IsSelected)
        self.assertTrue(self.r2.IsSelected)
        # The action still sees the row the filter is hiding.
        self.assertEqual(rows_for(self.rows, ACT_CLEAN), [self.r1, self.r2])

    def test_rows_for_needs_tick_and_qualification(self):
        for r in self.rows:
            r.IsSelected = True            # r3 / r4 cannot be cleaned; r4 can be deleted
        self.assertEqual(rows_for(self.rows, ACT_CLEAN), [self.r1, self.r2])
        self.assertEqual(rows_for(self.rows, ACT_DELETE), [self.r2, self.r4])
        self.r1.IsSelected = False
        self.assertEqual(rows_for(self.rows, ACT_CLEAN), [self.r2])

    def test_footer(self):
        self.r1.IsSelected = True
        self.r2.IsSelected = True
        self.r4.IsSelected = True
        got = footer(self.rows)
        self.assertEqual(got['ticked'], 3)
        self.assertEqual(got['ticked_text'], u'3 families ticked')
        self.assertEqual(got['clean'], 2)
        self.assertEqual(got['clean_saves_text'], u'976.6 KB')
        self.assertEqual(got['delete'], 2)

    def test_footer_singular_and_empty(self):
        self.assertEqual(footer(self.rows)['ticked_text'], u'0 families ticked')
        self.r1.IsSelected = True
        got = footer(self.rows)
        self.assertEqual(got['ticked_text'], u'1 family ticked')
        self.assertEqual((got['clean'], got['delete']), (1, 0))
        self.assertEqual(got['clean_saves_text'], u'488.3 KB')


class ConfirmAndRunSummary(unittest.TestCase):

    def test_confirm_lines_for_the_three_save_kinds(self):
        a = src('A', KIND_OPEN, save_how=SAVE_NONE, name=u'Open.rvt')
        b = src('B', KIND_RVT, save_how=SAVE_BACKUP, name=u'Closed.rvt')
        c = src('C', KIND_RVT, save_how=SAVE_SYNC, name=u'Central.rvt')
        rows = [row(b, name=u'b1'), row(a, name=u'a1'), row(b, name=u'b2'),
                row(c, name=u'c1'), row(a, name=u'a2'), row(a, name=u'a3')]
        lines = confirm_lines(rows, ACT_CLEAN)
        self.assertEqual([l.FileName for l in lines], [u'Closed.rvt', u'Open.rvt', u'Central.rvt'])
        self.assertEqual([l.CountText for l in lines],
                         [u'2 families to clean', u'3 families to clean', u'1 family to clean'])
        self.assertEqual([l.SaveText for l in lines],
                         [u'Backup copy first, then saved in place',
                          u'Stays open, not saved',
                          u'Synced to central'])
        self.assertEqual([l.NeedsAck for l in lines], [True, False, True])
        self.assertTrue(needs_ack(lines))

    def test_confirm_lines_for_delete(self):
        a = src('A', KIND_OPEN, save_how=SAVE_NONE, name=u'Open.rvt')
        lines = confirm_lines([row(a, is_unused=True)], ACT_DELETE)
        self.assertEqual(lines[0].CountText, u'1 family to delete')

    def test_no_ack_when_nothing_is_saved(self):
        a = src('A', KIND_OPEN, save_how=SAVE_NONE)
        lines = confirm_lines([row(a)], ACT_CLEAN)
        self.assertFalse(needs_ack(lines))
        self.assertFalse(needs_ack([]))
        self.assertEqual(confirm_lines([], ACT_CLEAN), [])

    def test_run_summary_clean(self):
        s = src()
        ok1 = row(s, name=u'a', Outcome=u'Cleaned', OutcomeOk=True, SizeAfter=400000)
        ok2 = row(s, name=u'b', Outcome=u'Cleaned', OutcomeOk=True)       # size after unknown
        bad = row(s, name=u'c', Outcome=u'Could not open', OutcomeOk=False)
        left = row(s, name=u'd')
        got = run_summary([ok1, ok2, bad, left], ACT_CLEAN)
        self.assertEqual((got['done'], got['failed'], got['skipped']), (2, 1, 1))
        self.assertEqual(got['saved_bytes'], 600000)
        self.assertEqual(got['text'], u'2 families cleaned, 1 failed, 1 skipped, saved 585.9 KB')

    def test_run_summary_delete_counts_whole_size(self):
        s = src()
        a = row(s, name=u'a', size=1000000, Outcome=u'Deleted', OutcomeOk=True)
        b = row(s, name=u'b', size=48576, Outcome=u'Deleted', OutcomeOk=True)
        got = run_summary([a, b], ACT_DELETE)
        self.assertEqual(got['saved_bytes'], 1048576)
        self.assertEqual(got['text'], u'2 families deleted, saved 1.0 MB')

    def test_run_summary_singular_and_nothing_saved(self):
        s = src()
        a = row(s, name=u'a', size=1000000, Outcome=u'Deleted', OutcomeOk=True)
        got = run_summary([a], ACT_DELETE)
        self.assertEqual(got['text'], u'1 family deleted, saved 976.6 KB')
        failed = row(s, name=u'b', Outcome=u'x', OutcomeOk=False)
        got = run_summary([failed], ACT_CLEAN)
        self.assertEqual((got['done'], got['saved_bytes']), (0, 0))
        self.assertEqual(got['text'], u'0 families cleaned, 1 failed')

    def test_run_summary_separates_unchanged_and_kept_from_failed(self):
        s = src()
        rows = [row(s, name=u'a', Outcome=u'Cleaned', OutcomeOk=True, SizeAfter=400000),
                row(s, name=u'b', Outcome=ALREADY_CLEAN, OutcomeOk=True, unused=0),
                row(s, name=u'c', Outcome=KEPT.format(u'in use'), OutcomeOk=False),
                row(s, name=u'd', Outcome=u'Failed: x', OutcomeOk=False)]
        got = run_summary(rows, ACT_CLEAN)
        self.assertEqual((got['done'], got['unchanged'], got['kept'], got['failed']), (1, 1, 1, 1))
        self.assertEqual(got['text'],
                         u'1 family cleaned, 1 already clean, 1 kept, 1 failed, saved 585.9 KB')
        self.assertEqual([r.StatusKind for r in rows], ['ok', 'ok', 'muted', 'error'])

    def test_already_clean_offers_nothing_more(self):
        r = row(src(), IsSelected=True)
        self.assertTrue(r.CanClean)
        r.Outcome, r.OutcomeOk, r.UnusedCount = ALREADY_CLEAN, True, 0
        refresh_row(r)
        self.assertFalse(r.CanTick or r.IsSelected)
        self.assertEqual(r.SavesText, DASH)

    def test_kinds_text(self):
        self.assertEqual(kinds_text({u'materials': 22, u'nested families': 6}),
                         u'22 materials, 6 nested families')
        self.assertEqual(kinds_text({u'text types': 6, u'nested families': 6, u'materials': 22}),
                         u'22 materials, 6 nested families, 6 text types')
        self.assertEqual(kinds_text({u'materials': 1, u'nested families': 1}),
                         u'1 material, 1 nested family')
        self.assertEqual(kinds_text({u'materials': 0}), u'')
        self.assertEqual(kinds_text({}), u'')
        self.assertEqual(kinds_text(None), u'')


class SizesAndTimes(unittest.TestCase):

    def test_size_borders(self):
        cases = [
            (0, u'0 B'),
            (1, u'1 B'),
            (1023, u'1023 B'),
            (KB, u'1.0 KB'),
            (1536, u'1.5 KB'),
            (MB - 1, u'1.0 MB'),         # would read 1024.0 KB
            (MB, u'1.0 MB'),
            (5033164, u'4.8 MB'),
            (GB - 1, u'1.0 GB'),         # would read 1024.0 MB
            (GB - MB, u'1023.0 MB'),
            (GB, u'1.0 GB'),
            (5 * GB + GB // 2, u'5.5 GB'),
        ]
        for n, want in cases:
            self.assertEqual(format_size(n), want, n)

    def test_unusable_input(self):
        self.assertEqual(format_size(None), u'0 B')
        self.assertEqual(format_size(-5), u'0 B')

    def test_elapsed_text(self):
        cases = [
            (0, u'0 s'), (45, u'45 s'), (59.4, u'59 s'), (59.6, u'1 min'),
            (60, u'1 min'), (125, u'2 min 5 s'), (3599, u'59 min 59 s'),
            (3600, u'1 h'), (3780, u'1 h 3 min'), (7325, u'2 h 2 min'),
            (-3, u'0 s'), (None, u'0 s'),
        ]
        for secs, want in cases:
            self.assertEqual(elapsed_text(secs), want, secs)


class UnsafeNames(unittest.TestCase):

    def test_safe_names(self):
        for name in (u'Door Single', u'M_Door-01', u'Tür 90°', u'A.B', u'Console', u'COM10',
                     u'CON1', u'a' * 100, u'باب'):
            self.assertTrue(name_is_safe(name), name)

    def test_empty_and_wrong_type(self):
        for name in (u'', None, 5):
            self.assertFalse(name_is_safe(name), repr(name))

    def test_forbidden_characters(self):
        for ch in u'<>:"/\\|?*':
            self.assertFalse(name_is_safe(u'Door' + ch + u'1'), ch)

    def test_control_characters(self):
        for ch in (u'\x00', u'\t', u'\n', u'\x1f', u'\x7f'):
            self.assertFalse(name_is_safe(u'Door' + ch), repr(ch))

    def test_trailing_dot_or_space(self):
        self.assertFalse(name_is_safe(u'Door.'))
        self.assertFalse(name_is_safe(u'Door '))
        self.assertFalse(name_is_safe(u' '))
        self.assertTrue(name_is_safe(u' Door'))

    def test_reserved_names_in_any_case_and_with_extension(self):
        reserved = [u'CON', u'PRN', u'AUX', u'NUL'] + \
                   [u'COM{0}'.format(i) for i in range(1, 10)] + \
                   [u'LPT{0}'.format(i) for i in range(1, 10)]
        self.assertEqual(len(reserved), 22)
        for name in reserved:
            self.assertFalse(name_is_safe(name), name)
            self.assertFalse(name_is_safe(name.lower()), name)
            self.assertFalse(name_is_safe(name + u'.rfa'), name)
        self.assertTrue(name_is_safe(u'COM0'))


class FakeInt64(object):
    """Stands in for System.Int64: str() is plain, json cannot write it."""

    def __init__(self, n):
        self.n = n

    def __str__(self):
        return str(self.n)


class SizeMemory(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='fp_cache_')
        self.path = os.path.join(self.tmp, 'sizes.json')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _entry(self, at, size=1000):
        return {'size': size, 'clean': 400, 'unused': 3, 'kinds': {u'materials': 3}, 'at': at}

    def test_cache_key(self):
        self.assertEqual(cache_key(u'uid-1', u'guid-9', 2024), u'uid-1|guid-9|2024')
        self.assertEqual(cache_key('uid-1', 'guid-9', '2025'), u'uid-1|guid-9|2025')
        self.assertIsNone(cache_key(None, u'guid', 2024))
        self.assertIsNone(cache_key(u'', u'guid', 2024))
        self.assertIsNone(cache_key(u'uid', None, 2024))
        self.assertIsNone(cache_key(u'uid', u'', 2024))
        self.assertNotEqual(cache_key(u'u', u'g', 2024), cache_key(u'u', u'g', 2025))

    def test_round_trip(self):
        entries = {
            u'k1': self._entry(100),
            u'k2': {'size': 5, 'clean': None, 'unused': 0, 'kinds': {}, 'at': 200},
        }
        self.assertTrue(save_cache(self.path, entries))
        self.assertEqual(load_cache(self.path), entries)

    def test_round_trip_keeps_unicode_keys_and_kind_names(self):
        key = cache_key(u'uid-\u0628', u'guid', 2024)
        entries = {key: {'size': 9, 'clean': 3, 'unused': 1, 'kinds': {u'\u0645': 1}, 'at': 7}}
        self.assertTrue(save_cache(self.path, entries))
        self.assertEqual(load_cache(self.path), entries)

    def test_int64_like_numbers_are_written_as_plain_ints(self):
        raw = {u'k': {'size': FakeInt64(7981), 'clean': FakeInt64(120), 'unused': FakeInt64(4),
                      'kinds': {u'materials': FakeInt64(4)}, 'at': FakeInt64(1700000000)}}
        self.assertTrue(save_cache(self.path, raw))
        got = load_cache(self.path)
        self.assertEqual(got, {u'k': {'size': 7981, 'clean': 120, 'unused': 4,
                                      'kinds': {u'materials': 4}, 'at': 1700000000}})
        self.assertIs(type(got[u'k']['size']), int)

    def test_make_cache_entry_converts_and_stamps(self):
        e = make_cache_entry(FakeInt64(7981), None, FakeInt64(2), {u'text types': FakeInt64(2)},
                             at=FakeInt64(55))
        self.assertEqual(e, {'size': 7981, 'clean': None, 'unused': 2,
                             'kinds': {u'text types': 2}, 'at': 55})
        self.assertIs(type(e['size']), int)
        with patch.object(P.time, 'time', return_value=1234.9):
            self.assertEqual(make_cache_entry(1, 1, 0, {})['at'], 1234)

    def test_limit_keeps_the_newest(self):
        entries = dict((u'k{0}'.format(i), self._entry(i)) for i in range(1, 8))
        self.assertTrue(save_cache(self.path, entries, limit=3))
        self.assertEqual(sorted(load_cache(self.path)), [u'k5', u'k6', u'k7'])

    def test_default_limit_is_5000(self):
        entries = dict((u'k{0}'.format(i), self._entry(i)) for i in range(5003))
        self.assertTrue(save_cache(self.path, entries))
        got = load_cache(self.path)
        self.assertEqual(len(got), 5000)
        self.assertNotIn(u'k0', got)
        self.assertNotIn(u'k2', got)
        self.assertIn(u'k3', got)
        self.assertIn(u'k5002', got)

    def test_missing_file(self):
        self.assertEqual(load_cache(os.path.join(self.tmp, 'nope.json')), {})

    def test_damaged_files(self):
        for text in (u'', u'not json {', u'[1, 2, 3]', u'"text"', u'null',
                     u'{"version": 1}', u'{"version": 1, "entries": [1]}'):
            with open(self.path, 'w') as f:
                f.write(text)
            self.assertEqual(load_cache(self.path), {}, text)

    def test_binary_garbage(self):
        with open(self.path, 'wb') as f:
            f.write(b'\xff\xfe\x00\x81garbage')
        self.assertEqual(load_cache(self.path), {})

    def test_other_version_number(self):
        body = {'version': 2, 'entries': {u'k': self._entry(1)}}
        with open(self.path, 'w') as f:
            json.dump(body, f)
        self.assertEqual(load_cache(self.path), {})
        body['version'] = 1
        with open(self.path, 'w') as f:
            json.dump(body, f)
        self.assertEqual(load_cache(self.path), {u'k': self._entry(1)})

    def test_bad_entries_are_dropped_good_ones_kept(self):
        body = {'version': 1, 'entries': {u'good': self._entry(1), u'str': u'x',
                                          u'nosize': {'at': 1}, u'badsize': {'size': u'1', 'at': 1}}}
        with open(self.path, 'w') as f:
            json.dump(body, f)
        self.assertEqual(load_cache(self.path), {u'good': self._entry(1)})

    def test_save_replaces_and_leaves_no_temp_file(self):
        save_cache(self.path, {u'old': self._entry(1)})
        save_cache(self.path, {u'new': self._entry(2)})
        self.assertEqual(list(load_cache(self.path)), [u'new'])
        self.assertEqual(os.listdir(self.tmp), ['sizes.json'])

    def test_save_creates_the_folder(self):
        path = os.path.join(self.tmp, 'deeper', 'sizes.json')
        self.assertTrue(save_cache(path, {u'k': self._entry(1)}))
        self.assertEqual(list(load_cache(path)), [u'k'])

    def test_failed_save_keeps_the_old_file_and_reports_false(self):
        save_cache(self.path, {u'old': self._entry(1)})
        with patch.object(P.os, 'replace', side_effect=OSError('locked')):
            self.assertFalse(save_cache(self.path, {u'new': self._entry(2)}))
        self.assertEqual(list(load_cache(self.path)), [u'old'])
        self.assertEqual(os.listdir(self.tmp), ['sizes.json'])

    def test_default_cache_path(self):
        with patch.dict(os.environ, {'APPDATA': self.tmp}):
            self.assertEqual(default_cache_path(),
                             os.path.join(self.tmp, 'Bainona', 'family_purge_sizes.json'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
