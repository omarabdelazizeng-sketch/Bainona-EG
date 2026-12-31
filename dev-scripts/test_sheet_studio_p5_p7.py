#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for the shared revisions and sheet-set rules in lib/bainona.

Until 1.77.0 this file also tested the view models of the old Sheet Studio button
(ss_new_sheets, ss_revisions, ss_sets). That button is archived; its rules are now
tested on the new button (test_ssn_revisions_plan.py, test_ssn_new_sheets.py,
test_sheet_sets.py). Only the tests of lib/ code stay here.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'dev-scripts'))
import revit_stubs
revit_stubs.install()

sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.revisions_engine import (
    build_matrix,
    preview_current_revisions,
)
from bainona.sheet_sets import add_members, remove_members


class TestRevisionsMatrixPureLogic(unittest.TestCase):
    """Current-revision preview of the shared revisions engine."""

    def setUp(self):
        self.revisions = [
            {'id': 1, 'sequence': 1, 'number': 'P01', 'date': '2026-01-01', 'description': 'Prelim', 'issued': True},
            {'id': 2, 'sequence': 2, 'number': 'C01', 'date': '2026-02-01', 'description': 'Tender', 'issued': False},
            {'id': 3, 'sequence': 3, 'number': 'C02', 'date': '2026-03-01', 'description': 'Construction', 'issued': False},
        ]

    def test_preview_current_revisions_live(self):
        rows = [{'id': 100, 'cloud_revision_ids': [], 'additional_revision_ids': [2]}]
        matrix_res = build_matrix(rows, self.revisions)
        base = matrix_res['matrix']

        # Currently rev 2 (C01)
        prev = preview_current_revisions(base, self.revisions)
        self.assertEqual(prev[100]['number'], 'C01')

        # Stage addition of rev 3 (C02, higher seq)
        prev_staged = preview_current_revisions(base, self.revisions, {(100, 3): 'additional'})
        self.assertEqual(prev_staged[100]['number'], 'C02')


class TestSheetSetsPureLogic(unittest.TestCase):
    """Member manipulation of the shared sheet-set engine."""

    def test_set_member_union_and_difference(self):
        existing = [101, 102, 103]
        ticked = [103, 104, 105]

        # Union
        merged = add_members(existing, ticked)
        self.assertEqual(sorted(merged), [101, 102, 103, 104, 105])

        # Difference
        rem = remove_members(merged, [101, 105])
        self.assertEqual(sorted(rem), [102, 103, 104])


if __name__ == '__main__':
    unittest.main()
