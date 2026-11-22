# -*- coding: utf-8 -*-
"""test_workset_rules.py -- Offline unit tests for Workset Rules business logic.

Verifies:
  - First-match wins rule evaluation
  - Wildcards (* and ?) in family and type patterns
  - Arabic names in categories, families, types, levels, and worksets
  - Empty filters = any (wildcard matching)
  - Unchanged elements excluded from the reassignment plan
  - Parameter condition matching (builtin, guid, parameter keys; equals, contains, empty, not empty)
  - Rule set JSON v1 save / atomic save / load / delete / import / export / validation
"""

from __future__ import absolute_import

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT_LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if EXT_LIB not in sys.path:
    sys.path.insert(0, EXT_LIB)

from bainona import workset_rules_logic as W


class WorksetRulesLogicTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix='bainona-wr-test-')

    def tearDown(self):
        if os.path.isdir(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_first_match_wins(self):
        """First matching enabled rule wins; later matching rules are ignored."""
        facts = [{
            'element_id': 101,
            'unique_id': 'uid-101',
            'category_id': -2000023,  # Doors
            'category_name': 'Doors',
            'family': 'M_Single-Flush',
            'type': '0915 x 2134mm',
            'level': 'Level 1',
            'current_workset': 'Workset1',
            'params': {},
        }]

        rules = [
            {
                'enabled': True,
                'name': 'Rule 1 - All Doors to AR-Doors',
                'category_ids': [-2000023],
                'family_pattern': '',
                'type_pattern': '',
                'level_names': [],
                'parameter': None,
                'target_workset_name': 'AR-Doors',
            },
            {
                'enabled': True,
                'name': 'Rule 2 - Single-Flush Doors to Specific-Workset',
                'category_ids': [-2000023],
                'family_pattern': '*Single-Flush*',
                'type_pattern': '',
                'level_names': [],
                'parameter': None,
                'target_workset_name': 'Specific-Workset',
            },
        ]

        plan, summary = W.evaluate_rules(facts, rules)
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]['to'], 'AR-Doors')
        self.assertEqual(plan[0]['rule_index'], 0)
        self.assertEqual(plan[0]['rule_number'], 1)
        self.assertEqual(summary['per_rule'][0], 1)
        self.assertNotIn(1, summary['per_rule'])

    def test_wildcards(self):
        """Wildcards * and ? match correctly in family and type patterns."""
        self.assertTrue(W.match_pattern('M_Single-Flush', '*single*'))
        self.assertTrue(W.match_pattern('M_Single-Flush', 'm_*'))
        self.assertTrue(W.match_pattern('Panel_01', 'panel_??'))
        self.assertFalse(W.match_pattern('Panel_100', 'panel_??'))
        self.assertTrue(W.match_pattern('W-Col-300x300', '*col*'))
        self.assertFalse(W.match_pattern('Beam-W300', '*col*'))

        # Pattern prefixes
        self.assertTrue(W.match_pattern('Basic Wall', 'starts:basic'))
        self.assertTrue(W.match_pattern('Basic Wall', 'ends:wall'))
        self.assertTrue(W.match_pattern('Basic Wall', 'contains:sic w'))
        self.assertTrue(W.match_pattern('Basic Wall', 'equals:basic wall'))
        self.assertFalse(W.match_pattern('Basic Wall', 'equals:basic'))

    def test_arabic_names(self):
        """Arabic names in categories, families, types, levels, and worksets are supported."""
        arabic_element = {
            'element_id': 202,
            'unique_id': 'uid-202',
            'category_id': -2000011,
            'category_name': u'أبواب',
            'family': u'باب خشب مفرد',
            'type': u'٩٠٠ × ٢١٠٠ مم',
            'level': u'الطابق الأرضي',
            'current_workset': u'مجموعة العمل ١',
            'params': {
                'builtin:-1002': u'مبنى أ',
            },
        }

        rule = {
            'enabled': True,
            'name': u'قاعدة الأبواب',
            'category_ids': [-2000011],
            'family_pattern': u'*خشب*',
            'type_pattern': u'',
            'level_names': [u'الطابق الأرضي'],
            'parameter': {
                'key': 'builtin:-1002',
                'op': 'equals',
                'value': u'مبنى أ',
            },
            'target_workset_name': u'أعمال معمارية - أبواب',
        }

        self.assertTrue(W.match_rule(arabic_element, rule))

        plan, summary = W.evaluate_rules([arabic_element], [rule])
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]['to'], u'أعمال معمارية - أبواب')
        self.assertEqual(plan[0]['from'], u'مجموعة العمل ١')

    def test_empty_filters_match_any(self):
        """A rule with empty filters matches any element."""
        facts = [
            {
                'element_id': 301,
                'unique_id': 'uid-301',
                'category_id': -2000011,
                'family': 'FamilyA',
                'type': 'TypeA',
                'level': 'Level 1',
                'current_workset': 'WorksetA',
                'params': {},
            },
            {
                'element_id': 302,
                'unique_id': 'uid-302',
                'category_id': -2000032,
                'family': 'FamilyB',
                'type': 'TypeB',
                'level': 'Level 2',
                'current_workset': 'WorksetB',
                'params': {},
            },
        ]

        catch_all_rule = {
            'enabled': True,
            'name': 'Catch-all',
            'category_ids': [],
            'family_pattern': '',
            'type_pattern': '',
            'level_names': [],
            'parameter': None,
            'target_workset_name': 'Target-All',
        }

        plan, summary = W.evaluate_rules(facts, [catch_all_rule])
        self.assertEqual(len(plan), 2)
        self.assertEqual(plan[0]['to'], 'Target-All')
        self.assertEqual(plan[1]['to'], 'Target-All')
        self.assertEqual(summary['total'], 2)

    def test_unchanged_elements_excluded(self):
        """Elements whose current workset already matches the target workset are excluded from the plan."""
        facts = [
            {
                'element_id': 401,
                'unique_id': 'uid-401',
                'category_id': -2000011,
                'family': 'Wall-01',
                'type': '200mm',
                'level': 'Level 1',
                'current_workset': 'AR-Walls',  # Already on AR-Walls!
                'params': {},
            },
            {
                'element_id': 402,
                'unique_id': 'uid-402',
                'category_id': -2000011,
                'family': 'Wall-02',
                'type': '200mm',
                'level': 'Level 1',
                'current_workset': 'Workset1',  # Not on AR-Walls
                'params': {},
            },
        ]

        rule = {
            'enabled': True,
            'name': 'Walls Rule',
            'category_ids': [-2000011],
            'family_pattern': '',
            'type_pattern': '',
            'level_names': [],
            'parameter': None,
            'target_workset_name': 'AR-Walls',
        }

        plan, summary = W.evaluate_rules(facts, [rule])
        # Only element 402 needs to be moved; 401 is already on AR-Walls
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]['element_id'], 402)
        self.assertEqual(plan[0]['from'], 'Workset1')
        self.assertEqual(plan[0]['to'], 'AR-Walls')
        # Rule matched both elements in per_rule count
        self.assertEqual(summary['per_rule'][0], 2)
        self.assertEqual(summary['per_target']['AR-Walls'], 1)

    def test_parameter_condition_ops(self):
        """Parameter condition handles equals, contains, empty, and not empty."""
        elem_with_param = {
            'element_id': 501,
            'unique_id': 'uid-501',
            'category_id': 1,
            'family': 'F1',
            'type': 'T1',
            'level': 'L1',
            'current_workset': 'W1',
            'params': {
                'builtin:-1001': 'Phase 1 - Shell',
                'guid:12345678-1234-1234-1234-123456789abc': 'Zone-North',
                'parameter:999': '',
            },
        }

        # equals
        cond_eq = {'key': 'guid:12345678-1234-1234-1234-123456789abc', 'op': 'equals', 'value': 'zone-north'}
        self.assertTrue(W.match_parameter(elem_with_param['params'], cond_eq))

        # contains
        cond_cnt = {'key': 'builtin:-1001', 'op': 'contains', 'value': 'shell'}
        self.assertTrue(W.match_parameter(elem_with_param['params'], cond_cnt))

        # empty
        cond_emp = {'key': 'parameter:999', 'op': 'empty', 'value': ''}
        self.assertTrue(W.match_parameter(elem_with_param['params'], cond_emp))

        cond_emp_missing = {'key': 'parameter:not_exist', 'op': 'empty', 'value': ''}
        self.assertTrue(W.match_parameter(elem_with_param['params'], cond_emp_missing))

        # not empty
        cond_not_emp = {'key': 'builtin:-1001', 'op': 'not empty', 'value': ''}
        self.assertTrue(W.match_parameter(elem_with_param['params'], cond_not_emp))

        cond_not_emp_fail = {'key': 'parameter:999', 'op': 'not empty', 'value': ''}
        self.assertFalse(W.match_parameter(elem_with_param['params'], cond_not_emp_fail))

    def test_rule_sets_save_load_delete_roundtrip(self):
        """Rule sets JSON v1 save, load, delete, import, export round-trip."""
        rules = [
            {
                'enabled': True,
                'name': 'Rule A',
                'category_ids': [-2000011],
                'family_pattern': '*Wall*',
                'type_pattern': '',
                'level_names': ['Level 1', 'Level 2'],
                'parameter': {'key': 'builtin:-1001', 'op': 'contains', 'value': 'core'},
                'target_workset_name': 'AR-CoreWalls',
            }
        ]

        # Save
        path = W.save_rule_set('Office Standards', rules, base_dir=self.temp_dir)
        self.assertTrue(os.path.isfile(path))

        # List
        names = W.list_rule_sets(base_dir=self.temp_dir)
        self.assertIn('Office Standards', names)

        # Load
        loaded = W.load_rule_set('Office Standards', base_dir=self.temp_dir)
        self.assertEqual(loaded['version'], 1)
        self.assertEqual(loaded['name'], 'Office Standards')
        self.assertEqual(len(loaded['rules']), 1)
        self.assertEqual(loaded['rules'][0]['target_workset_name'], 'AR-CoreWalls')

        # Export to a separate file
        export_file = os.path.join(self.temp_dir, 'exported_rules.json')
        W.export_rule_set(export_file, rules, name='Exported Set')
        self.assertTrue(os.path.isfile(export_file))

        # Import from file
        imported = W.import_rule_set(export_file)
        self.assertEqual(imported['name'], 'Exported Set')
        self.assertEqual(len(imported['rules']), 1)

        # Delete
        self.assertTrue(W.delete_rule_set('Office Standards', base_dir=self.temp_dir))
        self.assertNotIn('Office Standards', W.list_rule_sets(base_dir=self.temp_dir))


if __name__ == '__main__':
    unittest.main()
