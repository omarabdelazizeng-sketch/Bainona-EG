# -*- coding: utf-8 -*-
"""Offline tests for lib/bainona/parameter_link_logic.py."""
import copy
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

import bainona.parameter_link_logic as PL


def sample_row(unique_id='uid-101', element_id='101', cells=None, **kwargs):
    row = {
        'unique_id': unique_id,
        'element_id': element_id,
        'category': u'Doors',
        'category_id': u'-2000023',
        'family': u'Single-Flush',
        'type': u'36" x 84"',
        'type_id': u'201',
        'cells': cells or {},
    }
    row.update(kwargs)
    return row


class RuleSchemaTests(unittest.TestCase):
    def test_normalise_rule_defaults_and_recovery(self):
        rule, warnings = PL.normalise_rule({})
        self.assertEqual(rule['name'], u'New Rule')
        self.assertEqual(rule['rows_mode'], 'instances')
        self.assertEqual(rule['category_ids'], [])
        self.assertEqual(rule['parts'], [])
        self.assertEqual(rule['separator'], u'')
        self.assertFalse(rule['skip_if_empty'])
        self.assertEqual(rule['target'], u'')
        self.assertTrue(rule['enabled'])

    def test_rows_mode_variations(self):
        for mode, expected in (('instances', 'instances'), ('instance', 'instances'),
                               ('types', 'types'), ('type', 'types')):
            r, _ = PL.normalise_rule({'rows_mode': mode})
            self.assertEqual(r['rows_mode'], expected)

        r, warns = PL.normalise_rule({'rows_mode': 'invalid'})
        self.assertEqual(r['rows_mode'], 'instances')
        self.assertTrue(warns)

    def test_category_ids_cleaning(self):
        r, warns = PL.normalise_rule({'category_ids': ['-2000023', 123, None, '-2000023', '-2000011']})
        self.assertEqual(r['category_ids'], ['-2000023', '-2000011'])
        self.assertTrue(warns)

    def test_parts_cleaning(self):
        raw_parts = [
            {'kind': 'param', 'column_id': 'builtin:-1001156|instance'},
            {'kind': 'text', 'value': ' - '},
            {'kind': 'invalid'},
            'not a dict',
        ]
        r, warns = PL.normalise_rule({'parts': raw_parts})
        self.assertEqual(len(r['parts']), 2)
        self.assertEqual(r['parts'][0], {'kind': 'param', 'column_id': 'builtin:-1001156|instance'})
        self.assertEqual(r['parts'][1], {'kind': 'text', 'value': ' - '})
        self.assertTrue(warns)

    def test_rule_set_normalise_and_version_guard(self):
        rs, warns = PL.normalise_rule_set({})
        self.assertEqual(rs['version'], 1)
        self.assertEqual(rs['name'], u'Default Rules')
        self.assertEqual(rs['rules'], [])

        with self.assertRaises(ValueError):
            PL.normalise_rule_set({'version': 2})


class ComposeTests(unittest.TestCase):
    def setUp(self):
        self.cells = {
            'param:mark|instance': {'display': u'101', 'storage': 'String', 'editable': True},
            'param:level|instance': {'display': u'L01', 'storage': 'String', 'editable': True},
            'param:empty|instance': {'display': u'', 'storage': 'String', 'editable': True},
            'param:arabic|instance': {'display': u'مكتب رئيسي', 'storage': 'String', 'editable': True},
            'param:arabic_num|instance': {'display': u'٤٢', 'storage': 'String', 'editable': True},
            'param:num_str|instance': {'display': u'125', 'storage': 'String', 'editable': True},
            'param:float_str|instance': {'display': u'12.5', 'storage': 'String', 'editable': True},
            'target:str|instance': {'display': u'Old', 'storage': 'String', 'editable': True},
            'target:int|instance': {'display': u'0', 'storage': 'Integer', 'editable': True},
            'target:dbl|instance': {'display': u'0.0', 'storage': 'Double', 'editable': True},
            'target:ro|instance': {'display': u'Locked', 'storage': 'String', 'editable': False, 'reason': u'Read-only'},
        }
        self.row = sample_row(cells=self.cells)

    def test_compose_string_target_with_separator(self):
        rule = {
            'name': 'R1',
            'target': 'target:str|instance',
            'separator': u' / ',
            'skip_if_empty': True,
            'parts': [
                {'kind': 'param', 'column_id': 'param:level|instance'},
                {'kind': 'param', 'column_id': 'param:mark|instance'},
            ]
        }
        val, prob = PL.compose(self.row, rule)
        self.assertIsNone(prob)
        self.assertEqual(val, u'L01 / 101')

    def test_compose_text_parts(self):
        rule = {
            'name': 'R2',
            'target': 'target:str|instance',
            'separator': u'',
            'skip_if_empty': True,
            'parts': [
                {'kind': 'text', 'value': u'Prefix_'},
                {'kind': 'param', 'column_id': 'param:mark|instance'},
                {'kind': 'text', 'value': u'_Suffix'},
            ]
        }
        val, prob = PL.compose(self.row, rule)
        self.assertIsNone(prob)
        self.assertEqual(val, u'Prefix_101_Suffix')

    def test_compose_skip_if_empty_true_vs_false(self):
        parts = [
            {'kind': 'param', 'column_id': 'param:level|instance'},
            {'kind': 'param', 'column_id': 'param:empty|instance'},
            {'kind': 'param', 'column_id': 'param:mark|instance'},
        ]
        # skip_if_empty = True -> empty dropped
        rule_skip = {
            'target': 'target:str|instance',
            'separator': u'-',
            'skip_if_empty': True,
            'parts': parts,
        }
        val, prob = PL.compose(self.row, rule_skip)
        self.assertIsNone(prob)
        self.assertEqual(val, u'L01-101')

        # skip_if_empty = False -> empty kept
        rule_keep = {
            'target': 'target:str|instance',
            'separator': u'-',
            'skip_if_empty': False,
            'parts': parts,
        }
        val, prob = PL.compose(self.row, rule_keep)
        self.assertIsNone(prob)
        self.assertEqual(val, u'L01--101')

    def test_compose_arabic_unicode(self):
        rule = {
            'target': 'target:str|instance',
            'separator': u' - ',
            'parts': [
                {'kind': 'param', 'column_id': 'param:arabic|instance'},
                {'kind': 'param', 'column_id': 'param:mark|instance'},
            ]
        }
        val, prob = PL.compose(self.row, rule)
        self.assertIsNone(prob)
        self.assertEqual(val, u'مكتب رئيسي - 101')

    def test_compose_integer_target(self):
        # Valid integer string -> integer value
        rule_int_ok = {
            'target': 'target:int|instance',
            'parts': [{'kind': 'param', 'column_id': 'param:num_str|instance'}],
        }
        val, prob = PL.compose(self.row, rule_int_ok)
        self.assertIsNone(prob)
        self.assertEqual(val, 125)

        # Arabic-Indic digits
        rule_ar_int = {
            'target': 'target:int|instance',
            'parts': [{'kind': 'param', 'column_id': 'param:arabic_num|instance'}],
        }
        val, prob = PL.compose(self.row, rule_ar_int)
        self.assertIsNone(prob)
        self.assertEqual(val, 42)

        # Non-integer string -> problem
        rule_int_fail = {
            'target': 'target:int|instance',
            'parts': [{'kind': 'param', 'column_id': 'param:float_str|instance'}],
        }
        val, prob = PL.compose(self.row, rule_int_fail)
        self.assertIsNotNone(prob)
        self.assertIsNone(val)

        # Non-numeric text -> problem
        rule_text_fail = {
            'target': 'target:int|instance',
            'parts': [{'kind': 'param', 'column_id': 'param:level|instance'}],
        }
        val, prob = PL.compose(self.row, rule_text_fail)
        self.assertIsNotNone(prob)
        self.assertIsNone(val)

    def test_compose_double_target_refusal(self):
        rule_dbl = {
            'target': 'target:dbl|instance',
            'parts': [{'kind': 'param', 'column_id': 'param:mark|instance'}],
        }
        val, prob = PL.compose(self.row, rule_dbl)
        self.assertIsNone(val)
        self.assertEqual(prob, u'use a text target')

    def test_compose_readonly_target(self):
        rule_ro = {
            'target': 'target:ro|instance',
            'parts': [{'kind': 'param', 'column_id': 'param:mark|instance'}],
        }
        val, prob = PL.compose(self.row, rule_ro)
        self.assertIsNone(val)
        self.assertEqual(prob, u'Read-only')


class PreviewTests(unittest.TestCase):
    def test_preview_statuses(self):
        row_ok = sample_row(
            unique_id='u1',
            cells={
                'source|instance': {'display': u'200', 'storage': 'String', 'editable': True},
                'target|instance': {'display': u'Old', 'storage': 'String', 'editable': True},
            }
        )
        row_unchanged = sample_row(
            unique_id='u2',
            cells={
                'source|instance': {'display': u'Same', 'storage': 'String', 'editable': True},
                'target|instance': {'display': u'Same', 'storage': 'String', 'editable': True},
            }
        )
        row_problem = sample_row(
            unique_id='u3',
            cells={
                'source|instance': {'display': u'Text', 'storage': 'String', 'editable': True},
                'target|instance': {'display': u'0', 'storage': 'Integer', 'editable': True},
            }
        )

        rule = {
            'target': 'target|instance',
            'parts': [{'kind': 'param', 'column_id': 'source|instance'}],
        }

        results = PL.preview([row_ok, row_unchanged, row_problem], rule)
        self.assertEqual(len(results), 3)

        self.assertEqual(results[0], ('u1', u'Old', u'200', 'OK'))
        self.assertEqual(results[1], ('u2', u'Same', u'Same', 'Unchanged'))
        self.assertEqual(results[2][0], 'u3')
        self.assertEqual(results[2][1], u'0')
        self.assertEqual(results[2][3], 'Problem')


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.temp, ignore_errors=True)

    def test_save_load_roundtrip_and_atomic(self):
        rs = {
            'version': 1,
            'name': u'Room Naming Rules',
            'rules': [
                {
                    'name': u'Rule 1',
                    'rows_mode': 'instances',
                    'category_ids': ['-2000023'],
                    'parts': [{'kind': 'param', 'column_id': 'col1'}],
                    'separator': u' - ',
                    'skip_if_empty': True,
                    'target': 'target1',
                    'enabled': True,
                }
            ]
        }
        path = os.path.join(self.temp, 'room_rules.json')
        PL.save_rule_set(rs, path)
        self.assertTrue(os.path.isfile(path))

        loaded, warns = PL.load_rule_set(path)
        self.assertEqual(loaded['name'], u'Room Naming Rules')
        self.assertEqual(len(loaded['rules']), 1)
        self.assertEqual(loaded['rules'][0]['name'], u'Rule 1')
        self.assertEqual(warns, [])

    def test_list_and_delete_rule_sets(self):
        PL.save_rule_set({'name': 'Beta'}, os.path.join(self.temp, 'b.json'))
        PL.save_rule_set({'name': 'Alpha'}, os.path.join(self.temp, 'a.json'))

        listed = PL.list_rule_sets(self.temp)
        self.assertEqual(len(listed), 2)
        self.assertEqual(listed[0][0], 'Alpha')
        self.assertEqual(listed[1][0], 'Beta')

        PL.delete_rule_set(listed[0][1])
        remaining = PL.list_rule_sets(self.temp)
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0][0], 'Beta')

    def test_import_modes_append_and_replace(self):
        base_rs = {
            'name': 'Existing Set',
            'rules': [{'name': 'R1', 'target': 't1'}]
        }
        imported_rs = {
            'name': 'External Set',
            'rules': [{'name': 'R1', 'target': 't2'}, {'name': 'R2', 'target': 't3'}]
        }
        import_path = os.path.join(self.temp, 'ext.json')
        PL.save_rule_set(imported_rs, import_path)

        # Test replace
        replaced = PL.import_rule_set(import_path, copy.deepcopy(base_rs), mode='replace')
        self.assertEqual(len(replaced['rules']), 2)
        self.assertEqual(replaced['name'], 'External Set')

        # Test append with deduplication of rule names
        appended = PL.import_rule_set(import_path, copy.deepcopy(base_rs), mode='append')
        self.assertEqual(len(appended['rules']), 3)
        names = [r['name'] for r in appended['rules']]
        self.assertEqual(names, ['R1', 'R1 (2)', 'R2'])

    def test_last_ruleset_file(self):
        path = os.path.join(self.temp, 'rules', 'my_set.json')
        PL.save_last_ruleset_path(path, folder=self.temp)
        retrieved = PL.get_last_ruleset_path(folder=self.temp)
        self.assertEqual(retrieved, path)


if __name__ == '__main__':
    unittest.main()
