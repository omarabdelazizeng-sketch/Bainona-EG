#!/usr/bin/env python3
"""Offline tests for pure panel role and tower recognition."""

import os
import sys
import unittest


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from bainona.panel_roles import role_from_names, tower_code


class PanelRolesTests(unittest.TestCase):
    def test_role_examples(self):
        cases = (
            ('DP', '', 'DP'),
            ('', 'DP-01', 'DP'),
            ('', 'BEC_DP', 'DP'),
            ('', 'SMDP1', 'SMDP'),
            ('', 'Panel SMDP (400A)', 'SMDP'),
            ('', 'smdp', 'SMDP'),
            ('SMDB', '', 'SMDP'),
            ('Main MDB Panel', '', 'MDP'),
            ('ADP', '', None),
            ('', 'DPX', None),
            ('', 'SMDPANEL', None),
            ('BEC_EL_EQ_DISTRIBUTION BOARD SURFACE', 'DB', 'DP'),
            ('IBA_DB', 'DB-EP', 'DP'),
            ('IBA_SMDB', 'SMDB-EP', 'SMDP'),
            ('IBA_MDB', 'LV Panel', 'MDP'),
            ('IBA_MSMDB_3200x1000', 'LV Panel', 'MDP'),
            ('IBA_EMDB_2000x800', 'EMDB_2000x800', 'MDP'),
            ('', 'DBX', None),
            ('', 'ADB', None),
        )
        for case in cases:
            if len(case) == 2:
                family, type_name = case
                expected = 'DP'
            else:
                family, type_name, expected = case
            self.assertEqual(role_from_names(family, type_name), expected, case)

    def test_type_name_precedes_family_name(self):
        self.assertEqual(role_from_names('SMDP Family', 'DP-01'), 'DP')
        self.assertEqual(role_from_names('DP Family', 'MDB Type'), 'MDP')

    def test_empty_none_and_arabic_names(self):
        self.assertIsNone(role_from_names(None, None))
        self.assertIsNone(role_from_names('', ''))
        self.assertEqual(role_from_names(u'لوحة SMDP رئيسية', None), 'SMDP')
        self.assertIsNone(role_from_names(u'لوحة ADP رئيسية', None))

    def test_tower_tokens(self):
        cases = (
            ('SMDP-T08-L05', 'T08'),
            ('t1 podium', 'T1'),
            ('T123', 'T123'),
            ('x T01 / SMDP-T08', 'T01'),
            ('AT01', None),
            ('T01A', None),
            ('T1234', None),
            ('T١', None),
            (None, None),
            ('', None),
            (u'برج T08 - الدور الخامس', 'T08'),
        )
        for value, expected in cases:
            self.assertEqual(tower_code(value), expected, value)


if __name__ == '__main__':
    unittest.main()
