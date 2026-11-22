#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Smart Filter pure logic and persistence tests without Revit."""
from __future__ import print_function

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona import smart_filter_logic as L


def make_spec(key, name, owner='instance', storage='String', data_type=''):
    return {
        'key': key,
        'name': name,
        'owner': owner,
        'storage': storage,
        'data_type': data_type,
        'is_shared': False,
        'group': 'General',
        'count': 10
    }


def make_row(element_id='1001', category='Doors', family='Single-Flush',
             type_name='0915 x 2134mm', cells=None):
    return {
        'unique_id': 'uid-' + str(element_id),
        'element_id': str(element_id),
        'category': category,
        'family': family,
        'type': type_name,
        'is_type': False,
        'has_geometry': True,
        'cells': cells or {}
    }


class TestTextOperators(unittest.TestCase):
    def setUp(self):
        self.col = 'param:1|instance'
        self.spec = make_spec('param:1', 'Comments', storage='String')

    def test_text_equals_and_not_equals(self):
        row = make_row(cells={
            self.col: {'display': u'Office 101', 'raw': u'Office 101', 'has_value': True, 'storage': 'String'}
        })
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'equals', 'value': 'Office 101'}))
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'equals', 'value': 'office 101'}))  # case-insensitive
        self.assertFalse(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'equals', 'value': 'Corridor'}))

        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'not equals', 'value': 'Corridor'}))
        self.assertFalse(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'not equals', 'value': 'office 101'}))

    def test_text_contains_and_does_not_contain(self):
        row = make_row(cells={
            self.col: {'display': u'Security Zone B', 'raw': u'Security Zone B', 'has_value': True, 'storage': 'String'}
        })
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'contains', 'value': 'Zone'}))
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'contains', 'value': 'zone b'}))
        self.assertFalse(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'contains', 'value': 'Zone A'}))

        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'does not contain', 'value': 'Zone A'}))
        self.assertFalse(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'does not contain', 'value': 'zone'}))

    def test_text_begins_and_ends_with(self):
        row = make_row(cells={
            self.col: {'display': u'Door-101-Exit', 'raw': u'Door-101-Exit', 'has_value': True, 'storage': 'String'}
        })
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'begins with', 'value': 'door'}))
        self.assertFalse(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'begins with', 'value': '101'}))
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'ends with', 'value': 'exit'}))
        self.assertFalse(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'ends with', 'value': 'door'}))

    def test_text_arabic_safety(self):
        # Testing Arabic text normalization and comparison
        row = make_row(cells={
            self.col: {'display': u'باب رئيسي', 'raw': u'باب رئيسي', 'has_value': True, 'storage': 'String'}
        })
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'equals', 'value': u'باب رئيسي'}))
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'contains', 'value': u'رئيسي'}))
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col, 'operator': 'begins with', 'value': u'باب'}))

    def test_text_empty_and_not_empty(self):
        row_full = make_row(cells={
            self.col: {'display': u'Present', 'raw': u'Present', 'has_value': True, 'storage': 'String'}
        })
        row_empty = make_row(cells={
            self.col: {'display': u'', 'raw': u'', 'has_value': False, 'storage': 'String'}
        })
        self.assertFalse(L.evaluate_rule(row_full, {'column_id': self.col, 'operator': 'is empty'}))
        self.assertTrue(L.evaluate_rule(row_full, {'column_id': self.col, 'operator': 'is not empty'}))

        self.assertTrue(L.evaluate_rule(row_empty, {'column_id': self.col, 'operator': 'is empty'}))
        self.assertFalse(L.evaluate_rule(row_empty, {'column_id': self.col, 'operator': 'is not empty'}))


class TestNumberOperators(unittest.TestCase):
    def setUp(self):
        self.col_double = 'param:2|instance'
        self.spec_double = make_spec('param:2', 'Width', storage='Double', data_type='autodesk.spec.unit:length-1.0.0')

    def test_number_comparisons(self):
        row = make_row(cells={
            self.col_double: {'display': '1000 mm', 'raw': 3.28084, 'has_value': True, 'storage': 'Double'}
        })
        # = and ≠
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col_double, 'operator': '=', 'value': 3.28084}, self.spec_double))
        self.assertFalse(L.evaluate_rule(row, {'column_id': self.col_double, 'operator': '=', 'value': 4.0}, self.spec_double))
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col_double, 'operator': '≠', 'value': 4.0}, self.spec_double))
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col_double, 'operator': '!=', 'value': 4.0}, self.spec_double))

        # > and ≥
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col_double, 'operator': '>', 'value': 3.0}, self.spec_double))
        self.assertFalse(L.evaluate_rule(row, {'column_id': self.col_double, 'operator': '>', 'value': 3.28084}, self.spec_double))
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col_double, 'operator': '≥', 'value': 3.28084}, self.spec_double))
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col_double, 'operator': '>=', 'value': 3.28084}, self.spec_double))

        # < and ≤
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col_double, 'operator': '<', 'value': 3.5}, self.spec_double))
        self.assertFalse(L.evaluate_rule(row, {'column_id': self.col_double, 'operator': '<', 'value': 3.28084}, self.spec_double))
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col_double, 'operator': '≤', 'value': 3.28084}, self.spec_double))
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col_double, 'operator': '<=', 'value': 3.28084}, self.spec_double))

    def test_number_empty_and_has_value(self):
        row_full = make_row(cells={
            self.col_double: {'display': '10.0', 'raw': 10.0, 'has_value': True, 'storage': 'Double'}
        })
        row_empty = make_row(cells={
            self.col_double: {'display': '', 'raw': None, 'has_value': False, 'storage': 'Double'}
        })
        self.assertFalse(L.evaluate_rule(row_full, {'column_id': self.col_double, 'operator': 'is empty'}, self.spec_double))
        self.assertTrue(L.evaluate_rule(row_full, {'column_id': self.col_double, 'operator': 'has value'}, self.spec_double))

        self.assertTrue(L.evaluate_rule(row_empty, {'column_id': self.col_double, 'operator': 'is empty'}, self.spec_double))
        self.assertFalse(L.evaluate_rule(row_empty, {'column_id': self.col_double, 'operator': 'has value'}, self.spec_double))


class TestYesNoAndElementIdOperators(unittest.TestCase):
    def setUp(self):
        self.col_yn = 'param:3|instance'
        self.spec_yn = make_spec('param:3', 'IsFireRated', storage='Integer', data_type='autodesk.spec:boolean.yesno-1.0.0')

        self.col_eid = 'param:4|instance'
        self.spec_eid = make_spec('param:4', 'Material', storage='ElementId')

    def test_yes_no_operators(self):
        row_yes = make_row(cells={
            self.col_yn: {'display': 'Yes', 'raw': 1, 'has_value': True, 'storage': 'Integer'}
        })
        row_no = make_row(cells={
            self.col_yn: {'display': 'No', 'raw': 0, 'has_value': True, 'storage': 'Integer'}
        })
        self.assertTrue(L.evaluate_rule(row_yes, {'column_id': self.col_yn, 'operator': 'is Yes'}, self.spec_yn))
        self.assertFalse(L.evaluate_rule(row_yes, {'column_id': self.col_yn, 'operator': 'is No'}, self.spec_yn))

        self.assertTrue(L.evaluate_rule(row_no, {'column_id': self.col_yn, 'operator': 'is No'}, self.spec_yn))
        self.assertFalse(L.evaluate_rule(row_no, {'column_id': self.col_yn, 'operator': 'is Yes'}, self.spec_yn))

    def test_element_id_operators(self):
        row = make_row(cells={
            self.col_eid: {'display': 'Concrete - Cast In Place', 'raw': '123456', 'has_value': True, 'storage': 'ElementId'}
        })
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col_eid, 'operator': 'equals', 'value': 'concrete - cast in place'}, self.spec_eid))
        self.assertFalse(L.evaluate_rule(row, {'column_id': self.col_eid, 'operator': 'equals', 'value': 'Steel'}, self.spec_eid))
        self.assertTrue(L.evaluate_rule(row, {'column_id': self.col_eid, 'operator': 'not equals', 'value': 'Steel'}, self.spec_eid))


class TestAbsentCellRule(unittest.TestCase):
    def test_absent_cell_only_matches_is_empty(self):
        # Crucial requirement: "absent cell: only 'is empty' matches"
        col = 'param:999|instance'
        row_without_col = make_row(cells={})

        self.assertTrue(L.evaluate_rule(row_without_col, {'column_id': col, 'operator': 'is empty'}))
        self.assertFalse(L.evaluate_rule(row_without_col, {'column_id': col, 'operator': 'is not empty'}))
        self.assertFalse(L.evaluate_rule(row_without_col, {'column_id': col, 'operator': 'equals', 'value': 'something'}))
        self.assertFalse(L.evaluate_rule(row_without_col, {'column_id': col, 'operator': 'not equals', 'value': 'something'}))
        self.assertFalse(L.evaluate_rule(row_without_col, {'column_id': col, 'operator': 'contains', 'value': 'a'}))
        self.assertFalse(L.evaluate_rule(row_without_col, {'column_id': col, 'operator': '=', 'value': 0}))
        self.assertFalse(L.evaluate_rule(row_without_col, {'column_id': col, 'operator': '≠', 'value': 0}))
        self.assertFalse(L.evaluate_rule(row_without_col, {'column_id': col, 'operator': 'has value'}))
        self.assertFalse(L.evaluate_rule(row_without_col, {'column_id': col, 'operator': 'is Yes'}))
        self.assertFalse(L.evaluate_rule(row_without_col, {'column_id': col, 'operator': 'is No'}))


class TestFixedFields(unittest.TestCase):
    def test_filter_on_fixed_fields(self):
        row = make_row(element_id='1001', category='Doors', family='Single-Flush', type_name='0915 x 2134mm')
        self.assertTrue(L.evaluate_rule(row, {'column_id': 'category', 'operator': 'equals', 'value': 'doors'}))
        self.assertTrue(L.evaluate_rule(row, {'column_id': 'family', 'operator': 'contains', 'value': 'flush'}))
        self.assertTrue(L.evaluate_rule(row, {'column_id': 'type', 'operator': 'begins with', 'value': '0915'}))
        self.assertTrue(L.evaluate_rule(row, {'column_id': 'element_id', 'operator': 'equals', 'value': '1001'}))


class TestRuleSets(unittest.TestCase):
    def test_evaluate_and_and_or_sets(self):
        row = make_row(cells={
            'p:1|instance': {'display': 'Exterior', 'raw': 'Exterior', 'has_value': True, 'storage': 'String'},
            'p:2|instance': {'display': '120 min', 'raw': 120.0, 'has_value': True, 'storage': 'Double'}
        })

        # AND: both must match
        set_and = {
            'join': 'and',
            'items': [
                {'column_id': 'p:1|instance', 'operator': 'equals', 'value': 'Exterior'},
                {'column_id': 'p:2|instance', 'operator': '≥', 'value': 60.0}
            ]
        }
        self.assertTrue(L.evaluate(row, set_and))

        set_and_fail = {
            'join': 'and',
            'items': [
                {'column_id': 'p:1|instance', 'operator': 'equals', 'value': 'Interior'},
                {'column_id': 'p:2|instance', 'operator': '≥', 'value': 60.0}
            ]
        }
        self.assertFalse(L.evaluate(row, set_and_fail))

        # OR: either can match
        set_or = {
            'join': 'or',
            'items': [
                {'column_id': 'p:1|instance', 'operator': 'equals', 'value': 'Interior'},
                {'column_id': 'p:2|instance', 'operator': '≥', 'value': 60.0}
            ]
        }
        self.assertTrue(L.evaluate(row, set_or))

    def test_nested_sets_max_2_levels(self):
        row = make_row(category='Doors', cells={
            'p:1|instance': {'display': 'Type A', 'raw': 'Type A', 'has_value': True, 'storage': 'String'},
            'p:2|instance': {'display': 'Level 1', 'raw': 'Level 1', 'has_value': True, 'storage': 'String'}
        })

        # Level 1 AND, containing a Level 2 OR
        nested_set = {
            'join': 'and',
            'items': [
                {'column_id': 'category', 'operator': 'equals', 'value': 'Doors'},
                {
                    'join': 'or',
                    'items': [
                        {'column_id': 'p:1|instance', 'operator': 'equals', 'value': 'Type A'},
                        {'column_id': 'p:1|instance', 'operator': 'equals', 'value': 'Type B'}
                    ]
                }
            ]
        }
        self.assertTrue(L.evaluate(row, nested_set))

    def test_empty_set_matches_all(self):
        row = make_row()
        self.assertTrue(L.evaluate(row, {'join': 'and', 'items': []}))
        self.assertTrue(L.evaluate(row, {}))


class TestValidation(unittest.TestCase):
    def setUp(self):
        self.specs = [
            make_spec('p:1', 'Mark', storage='String'),
            make_spec('p:2', 'Height', storage='Double', data_type='autodesk.spec.unit:length-1.0.0'),
            make_spec('p:3', 'FireRated', storage='Integer', data_type='autodesk.spec:boolean.yesno-1.0.0')
        ]

    def test_valid_set_passes(self):
        valid_set = {
            'join': 'and',
            'items': [
                {'column_id': 'p:1|instance', 'operator': 'contains', 'value': 'D'},
                {'column_id': 'p:2|instance', 'operator': '>', 'value': 2100.0},
                {'column_id': 'p:3|instance', 'operator': 'is Yes'}
            ]
        }
        problems = L.validate_set(valid_set, self.specs)
        self.assertEqual(problems, [])

    def test_missing_column(self):
        bad_set = {
            'join': 'and',
            'items': [
                {'column_id': 'p:unknown|instance', 'operator': 'equals', 'value': 'X'}
            ]
        }
        problems = L.validate_set(bad_set, self.specs)
        self.assertEqual(len(problems), 1)
        self.assertIn('not found in model', problems[0])

    def test_missing_value_for_operator(self):
        bad_set = {
            'join': 'and',
            'items': [
                {'column_id': 'p:1|instance', 'operator': 'equals', 'value': '  '}
            ]
        }
        problems = L.validate_set(bad_set, self.specs)
        self.assertEqual(len(problems), 1)
        self.assertIn('Value missing', problems[0])

    def test_unparseable_number(self):
        bad_set = {
            'join': 'and',
            'items': [
                {'column_id': 'p:2|instance', 'operator': '>', 'value': 'abc'}
            ]
        }
        problems = L.validate_set(bad_set, self.specs)
        self.assertEqual(len(problems), 1)
        self.assertIn('not a valid number', problems[0])

    def test_nesting_depth_limit(self):
        deep_set = {
            'join': 'and',
            'items': [
                {
                    'join': 'or',
                    'items': [
                        {
                            'join': 'and',
                            'items': [
                                {'column_id': 'p:1|instance', 'operator': 'equals', 'value': 'X'}
                            ]
                        }
                    ]
                }
            ]
        }
        problems = L.validate_set(deep_set, self.specs)
        self.assertTrue(any('maximum of 2 levels' in p for p in problems))


class TestPersistence(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix='sf-test-rules-')

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_save_load_roundtrip_atomic(self):
        rule_data = {
            'version': 1,
            'name': u'قواعد الأبواب 01',
            'scope': 'model',
            'category_ids': ['-2000023'],
            'rule_set': {
                'join': 'and',
                'items': [
                    {'column_id': 'p:1|instance', 'operator': 'equals', 'value': u'باب رئيسي'},
                    {
                        'join': 'or',
                        'items': [
                            {'column_id': 'p:2|instance', 'operator': '>', 'value': 100.0}
                        ]
                    }
                ]
            }
        }
        filename = L.safe_ruleset_filename(rule_data['name']) + '.json'
        filepath = os.path.join(self.temp_dir, filename)

        L.save_rule_set(rule_data, filepath)
        self.assertTrue(os.path.isfile(filepath))

        loaded, warnings = L.load_rule_set(filepath)
        self.assertEqual(warnings, [])
        self.assertEqual(loaded['name'], rule_data['name'])
        self.assertEqual(loaded['rule_set']['join'], 'and')
        self.assertEqual(len(loaded['rule_set']['items']), 2)

        # list_rule_sets check
        sets = L.list_rule_sets(self.temp_dir)
        self.assertEqual(len(sets), 1)
        self.assertEqual(sets[0][0], rule_data['name'])

        # apply_rule_set checks missing columns
        specs = [make_spec('p:1', 'Name')]
        _, missing = L.apply_rule_set(loaded, specs)
        self.assertIn('p:2|instance', missing)

        # Delete
        L.delete_rule_set(filepath)
        self.assertFalse(os.path.isfile(filepath))

    def test_future_version_refused(self):
        filepath = os.path.join(self.temp_dir, 'future.json')
        with io.open(filepath, 'w', encoding='utf-8') as f:
            f.write(u'{"version": 2, "name": "Test"}')

        with self.assertRaises(ValueError):
            L.load_rule_set(filepath)


class TestEvaluationFailures(unittest.TestCase):
    def test_element_raises_during_evaluation(self):
        # A normal matching element
        row_good_match = make_row(element_id='101', cells={
            'p:1|instance': {'display': 'MatchMe', 'raw': 'MatchMe', 'has_value': True, 'storage': 'String'}
        })
        # A normal non-matching element
        row_good_no_match = make_row(element_id='102', cells={
            'p:1|instance': {'display': 'Other', 'raw': 'Other', 'has_value': True, 'storage': 'String'}
        })

        # An element that raises during evaluation (e.g. corrupted internal parameter access)
        class FaultyRow(dict):
            def __getitem__(self, key):
                if key == 'cells':
                    raise RuntimeError('Corrupted internal parameter storage')
                return dict.__getitem__(self, key)

            def get(self, key, default=None):
                if key == 'cells':
                    raise RuntimeError('Corrupted internal parameter storage')
                return dict.get(self, key, default)

        row_faulty = FaultyRow(make_row(element_id='999'))

        rule_set = {
            'join': 'and',
            'items': [
                {'column_id': 'p:1|instance', 'operator': 'equals', 'value': 'MatchMe'}
            ]
        }

        # Run evaluation over all 3 rows
        result = L.evaluate_rows([row_good_match, row_faulty, row_good_no_match], rule_set)

        # The run completes
        self.assertEqual(result.failure_count, 1)
        self.assertEqual(result['failure_count'], 1)
        self.assertEqual(len(result.matches), 1)
        self.assertEqual(result.matches[0]['element_id'], '101')
        self.assertEqual(len(result.non_matches), 1)
        self.assertEqual(result.non_matches[0]['element_id'], '102')

        # The faulty element is in neither the match nor the non-match set
        self.assertNotIn(row_faulty, result.matches)
        self.assertNotIn(row_faulty, result.non_matches)

        # Check recorded failure details
        self.assertIn('evaluating a rule', result.failures)
        fail_info = result.failures['evaluating a rule']
        self.assertEqual(fail_info['count'], 1)
        self.assertEqual(fail_info['example_ids'], ['999'])
        self.assertIn('Corrupted internal parameter storage', fail_info['first_error'])

    def test_element_with_parameter_read_error(self):
        # When data_link_collect.read_rows encounters an error reading parameters,
        # it records row['error']. Smart filter evaluation must count this as a failure
        # rather than matching 'is empty' or silently dropping it.
        row_read_error = make_row(element_id='888')
        row_read_error['error'] = 'Cannot resolve parameter definition'

        rule_set = {
            'join': 'and',
            'items': [
                {'column_id': 'p:1|instance', 'operator': 'is empty'}
            ]
        }

        result = L.evaluate_rows([row_read_error], rule_set)
        self.assertEqual(result.failure_count, 1)
        self.assertEqual(len(result.matches), 0)
        self.assertEqual(len(result.non_matches), 0)
        self.assertNotIn(row_read_error, result.matches)
        self.assertNotIn(row_read_error, result.non_matches)

        self.assertIn('reading a parameter value', result.failures)
        self.assertEqual(result.failures['reading a parameter value']['count'], 1)
        self.assertEqual(result.failures['reading a parameter value']['example_ids'], ['888'])
        self.assertIn('Cannot resolve parameter definition', result.failures['reading a parameter value']['first_error'])


if __name__ == '__main__':
    unittest.main()
