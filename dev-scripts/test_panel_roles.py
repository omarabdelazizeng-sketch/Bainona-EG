#!/usr/bin/env python3
"""Offline tests for pure panel role and tower recognition."""

import os
import sys
import unittest


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

import shutil
import tempfile

from bainona.panel_roles import (
    final_kind,
    kind_key,
    load_kind_overrides,
    role_from_choice,
    role_from_names,
    role_with_override,
    save_kind_overrides,
    tower_code,
)


class BoardKindTests(unittest.TestCase):
    def test_owner_names(self):
        cases = (
            # D.S: Electrical Fixture family BEC-ELE-ISO
            ('BEC-ELE-ISO', 'D.S-3PH-FOR MOTOR-WP', 'DS'),
            ('BEC-ELE-ISO', 'D.S-1PH-FOR AC-WP', 'DS'),
            ('BEC-ELE-ISO', '', 'DS'),
            ('', 'DS-01', 'DS'),
            ('', 'Isolator 63A', 'DS'),
            # Busbar tap-off unit (equipment) and the duct itself (fixture)
            ('BEC_E.TRNK_BUSDUCT MOUNTED TAPOFF UNIT (3 PHASE)', '', 'BUSBAR'),
            ('BEC_E.TRNK_VERTICAL BUSDUCT TRUNKING', 'BUSDUCT 1000A', 'BUSBAR'),
            ('', 'BB-01', 'BUSBAR'),
            ('', 'Bus Bar 800A', 'BUSBAR'),
            ('', 'Busway', 'BUSBAR'),
            ('', 'TAP-OFF 250A', 'BUSBAR'),
            ('', 'Tap Off Unit', 'BUSBAR'),
            # Existing kinds are unchanged
            ('IBA_SMDB', 'SMDB-EP', 'SMDP'),
            ('BEC_EL_EQ_DISTRIBUTION BOARD SURFACE', 'DB', 'DP'),
            ('', 'MDB-01', 'MDP'),
            ('MDB', 'MDB-01', 'MDP'),
            ('IBA_MDB', 'LV Panel', 'MDP'),
            # Bounded: letters next to the token do not match
            ('', 'ISOLATION TRANSFORMER', None),
            ('', 'DSX', None),
            ('', 'BBQ', None),
        )
        for family, type_name, expected in cases:
            self.assertEqual(role_from_names(family, type_name), expected,
                             (family, type_name))

    def test_precedence(self):
        # SMDP, MDP, BUSBAR, DS, DP -- within one name
        self.assertEqual(role_from_names('', 'SMDB BUSDUCT'), 'SMDP')
        self.assertEqual(role_from_names('', 'MDB BUSDUCT'), 'MDP')
        self.assertEqual(role_from_names('', 'BUSDUCT D.S'), 'BUSBAR')
        self.assertEqual(role_from_names('', 'D.S DB'), 'DS')
        # type name still checked before family name
        self.assertEqual(role_from_names('BEC-ELE-ISO', 'DB-01'), 'DP')
        self.assertEqual(role_from_names('IBA_DB', 'D.S-1PH'), 'DS')

    def test_category_rule(self):
        self.assertEqual(final_kind('BUSBAR', True, False), 'BUSBAR')
        self.assertIsNone(final_kind('BUSBAR', False, True))  # the duct itself
        self.assertEqual(final_kind('DS', False, True), 'DS')
        self.assertEqual(final_kind('DS', True, False), 'DS')
        self.assertIsNone(final_kind('DP', False, True))
        self.assertIsNone(final_kind('SMDP', False, True))
        self.assertIsNone(final_kind(None, True, False))
        self.assertEqual(final_kind('IGNORE', False, True), 'IGNORE')

    def test_choice_and_override(self):
        self.assertEqual(role_from_choice('D.S'), 'DS')
        self.assertEqual(role_from_choice('Busbar'), 'BUSBAR')
        self.assertEqual(role_from_choice('Ignore'), 'IGNORE')
        self.assertIsNone(role_from_choice('MDP'))
        key = kind_key(' IBA_DB ', 'DB-EP ')
        self.assertEqual(key, 'IBA_DB : DB-EP')
        overrides = {key: 'SMDP'}
        self.assertEqual(role_with_override('IBA_DB', 'DB-EP', overrides), 'SMDP')
        self.assertEqual(role_with_override('IBA_DB', 'DB-XX', overrides), 'DP')
        self.assertEqual(role_with_override('IBA_DB', 'DB-EP', {}), 'DP')

    def test_overrides_file(self):
        folder = tempfile.mkdtemp()
        try:
            path = os.path.join(folder, 'Bainona', 'kinds.json')
            logged = []
            self.assertEqual(load_kind_overrides(path, logged.append), {})
            self.assertTrue(save_kind_overrides({'A : B': 'D.S'}, path))
            self.assertTrue(save_kind_overrides({'C : D': 'Ignore',
                                                 'E : F': 'nonsense'}, path))
            self.assertEqual(load_kind_overrides(path),
                             {'A : B': 'D.S', 'C : D': 'Ignore'})
            with open(path, 'w') as handle:
                handle.write('{not json')
            self.assertEqual(load_kind_overrides(path, logged.append), {})
            self.assertEqual(len(logged), 1)
        finally:
            shutil.rmtree(folder)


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
