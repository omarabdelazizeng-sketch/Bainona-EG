#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Exact output and bounded-work checks; wall-clock benchmark is opt-in."""
import random
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from benchmark_data_link_types import (f, collect, logic, fixture, synthetic_records,
                                       legacy_type_choices, legacy_type_cell)


class CatalogueTests(unittest.TestCase):
    def test_5000_type_catalogue_matches_legacy_including_arabic_duplicates_suffixes(self):
        records = synthetic_records()
        records += [records[0]]  # duplicate id, last record wins as before
        self.assertEqual(logic.type_choices(records), legacy_type_choices(records))
        random.Random(42).shuffle(records)
        self.assertEqual(logic.type_choices(records), legacy_type_choices(records))

    def test_natural_keys_precomputed_once_and_returned_for_all_labels(self):
        records, keys = synthetic_records(), {}
        with patch.object(logic, '_natural_key', wraps=logic._natural_key) as natural:
            catalogue, names = logic.type_choices(records, keys)
        self.assertEqual(natural.call_count, 5000)
        self.assertEqual(set(keys), set(label for label, tid in catalogue))
        for label, tid in catalogue:
            self.assertEqual(keys[label], (logic._natural_key(label), label))


class RowCacheTests(unittest.TestCase):
    setUp = f.CollectorTests.setUp

    def test_cells_match_legacy_and_share_choices_only_for_category_and_valid_ids(self):
        doc, elements = fixture(synthetic_records(), 4)
        elements[1].GetValidTypes = lambda: list(reversed(elements[0].GetValidTypes()))
        elements[2].GetValidTypes = lambda: [f.ElementId(10000), f.ElementId(10001), f.ElementId(999999)]
        elements[3].Category = f.Category(-2000011, 'Walls')
        keys = {}
        catalogue, names = collect.type_catalogue(doc, keys)
        by_id, cache = dict((tid, label) for label, tid in catalogue), {}
        expected = [legacy_type_cell(doc, e, catalogue, names, by_id) for e in elements]
        with patch.object(logic, '_natural_key', side_effect=AssertionError('Row recomputed a natural key')):
            actual = [collect.type_cell(doc, e, catalogue, names, by_id, keys, cache) for e in elements]
        self.assertEqual(actual, expected)
        self.assertIs(actual[0]['choices'], actual[1]['choices'])
        self.assertIsNot(actual[0]['choices'], actual[3]['choices'])
        self.assertEqual(len(cache), 3)

    def test_read_rows_keys_once_choices_cached_only_within_each_read(self):
        doc, elements = fixture(synthetic_records(), 3)
        ids = [e.Id for e in elements]
        with patch.object(logic, '_natural_key', wraps=logic._natural_key) as natural:
            rows = collect.read_rows(doc, ids, [logic.TYPE_SPEC], 'instances')
        self.assertFalse(any(r.get('error') for r in rows), rows)
        self.assertEqual(natural.call_count, 5000)
        self.assertIs(rows[0]['cells'][logic.TYPE_COLUMN]['choices'], rows[1]['cells'][logic.TYPE_COLUMN]['choices'])
        again = collect.read_rows(doc, ids[:1], [logic.TYPE_SPEC], 'instances')
        self.assertIsNot(rows[0]['cells'][logic.TYPE_COLUMN]['choices'], again[0]['cells'][logic.TYPE_COLUMN]['choices'])
        self.assertEqual(rows[0]['cells'][logic.TYPE_COLUMN], again[0]['cells'][logic.TYPE_COLUMN])


if __name__ == '__main__':
    unittest.main()
