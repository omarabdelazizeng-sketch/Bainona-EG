#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pure token-builder policy tests; no Revit or WPF runtime required."""
import copy
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona.name_tokens import (render_tokens, modify_names, build_token_values,
                                 revit_name_error, sanitize_filename)


def row(sid=1):
    return {'id': sid, 'number': 'A-001', 'name': 'Floor Plan',
            'params': {'guid:one': 'Architecture', 'parameter:20': 'OA',
                       'parameter:21': 'Consultant', 'parameter:22': 0},
            'token_values': {'Discipline': 'Architecture', 'Project Number': '0010',
                             'yyyy': '2026', 'MM': '11', 'dd': '15'}}


class TokenTests(unittest.TestCase):
    def test_core_tokens_and_literal_text(self):
        self.assertEqual(render_tokens('{Sheet Number} - {Sheet Name}', row()),
                         'A-001 - Floor Plan')
        self.assertEqual(render_tokens('Literal only', row()), 'Literal only')

    def test_legacy_number_and_name_tokens_still_render(self):
        self.assertEqual(render_tokens('{Number} {Name}', row()), 'A-001 Floor Plan')

    def test_counter_start_step_padding_and_repeated_tokens(self):
        self.assertEqual(render_tokens('A-{#}-{#}', row(), 2, '10', '5', '4'), 'A-0020-0020')
        self.assertEqual(render_tokens('{#}', row(), 3, 5, -2, 3), '-01')
        self.assertEqual(render_tokens('{#}', row(), 100, 1, 0, 0), '1')

    def test_counter_does_not_truncate_longer_numbers(self):
        self.assertEqual(render_tokens('{#}', row(), 0, 1200, 1, 2), '1200')

    def test_only_used_counter_fields_require_valid_integers(self):
        self.assertEqual(render_tokens('{Sheet Name}', row(), start=None, step=None, pad=None), 'Floor Plan')

    def test_bad_counter_values_are_explicit_errors(self):
        for options in ({'start': None}, {'start': True}, {'step': '1.5'}, {'pad': -1},
                        {'pad': 1000000}, {'index': -1}, {'step': float('nan')}, {'pad': []}):
            with self.subTest(options=options):
                with self.assertRaises(ValueError):
                    render_tokens('{#}', row(), **options)

    def test_unambiguous_parameter_and_identity_tokens(self):
        self.assertEqual(render_tokens('{Discipline}-{guid:one}', row()), 'Architecture-Architecture')
        self.assertEqual(render_tokens('{parameter:22}', row()), '0')

    def test_unknown_and_malformed_tokens_are_never_silently_blank(self):
        for template in ('{Unknown}', '{Sheet Number', 'Sheet Number}', '{}', '{{#}}', '{Name}{'):
            with self.subTest(template=template):
                with self.assertRaises(ValueError):
                    render_tokens(template, row())

    def test_parameter_labels_are_disambiguated_by_descriptor_identity(self):
        item = row()
        specs = [{'key': 'parameter:20', 'name': 'Owner', 'label': 'Owner [parameter:20]'},
                 {'key': 'parameter:21', 'name': 'Owner', 'label': 'Owner [parameter:21]'},
                 {'key': 'guid:one', 'name': 'Discipline', 'label': 'Discipline'}]
        item['token_values'] = build_token_values(item, specs)
        with self.assertRaisesRegex(ValueError, 'Ambiguous'):
            render_tokens('{Owner}', item)
        self.assertEqual(render_tokens('{Owner [parameter:20]}', item), 'OA')
        self.assertEqual(render_tokens('{Owner [parameter:21]}', item), 'Consultant')
        self.assertEqual(render_tokens('{Discipline}', item), 'Architecture')

    def test_same_value_does_not_make_duplicate_names_unambiguous(self):
        item = row()
        item['params']['parameter:21'] = 'OA'
        item['token_values'] = build_token_values(item, [
            {'key': 'parameter:20', 'name': 'Owner', 'label': 'Owner [20]'},
            {'key': 'parameter:21', 'name': 'Owner', 'label': 'Owner [21]'}])
        with self.assertRaises(ValueError):
            render_tokens('{Owner}', item)

    def test_display_label_cannot_override_an_identity_token(self):
        item = row()
        item['token_values'] = build_token_values(item, [
            {'key': 'parameter:20', 'name': 'guid:one', 'label': 'guid:one'}])
        self.assertEqual(render_tokens('{guid:one}', item), 'Architecture')

    def test_explicit_project_and_date_values_are_deterministic(self):
        self.assertEqual(render_tokens('{Project Number}_{yyyy}-{MM}-{dd}', row()), '0010_2026-11-15')

    def test_none_is_blank_but_zero_false_and_arabic_are_retained(self):
        item = row()
        item['token_values'].update({'Blank': None, 'Zero': 0, 'Bool': False, 'Arabic': 'مخطط'})
        self.assertEqual(render_tokens('{Blank}{Zero}-{Bool}-{Arabic}', item), '0-False-مخطط')

    def test_template_does_not_eval_code_or_format_expressions(self):
        for template in ('{__import__(os)}', '{number.__class__}', '{Sheet Name!r}', '{#:04}'):
            with self.assertRaises(ValueError):
                render_tokens(template, row())


class ModifyTests(unittest.TestCase):
    def test_find_replace_defaults_to_case_insensitive_and_literal_replacement(self):
        result = modify_names([row()], 'name', 'find_replace', {'find': 'floor', 'replace': r'Level\1'})
        self.assertEqual(result[0]['new'], r'Level\1 Plan')

    def test_case_sensitive_option(self):
        result = modify_names([row()], 'name', 'find_replace',
                              {'find': 'floor', 'replace': 'Level', 'case_sensitive': True})
        self.assertEqual(result[0]['new'], 'Floor Plan')

    def test_find_is_not_a_regex_and_empty_find_is_noop(self):
        self.assertEqual(modify_names([row()], 'name', 'find_replace',
                                      {'find': '.*', 'replace': 'X'})[0]['new'], 'Floor Plan')
        self.assertEqual(modify_names([row()], 'name', 'find_replace',
                                      {'find': '', 'replace': 'X'})[0]['new'], 'Floor Plan')

    def test_prefix_and_suffix_preserve_literals(self):
        result = modify_names([row()], 'number', 'prefix_suffix', {'prefix': 'T-', 'suffix': '-A'})
        self.assertEqual(result, [{'id': 1, 'old': 'A-001', 'new': 'T-A-001-A', 'error': ''}])

    def test_token_builder_uses_input_order_for_counter(self):
        result = modify_names([row(20), row(10)], 'number', 'tokens',
                              {'template': 'A-{#}', 'start': 5, 'step': 2, 'pad': 3})
        self.assertEqual([(r['id'], r['new']) for r in result], [(20, 'A-005'), (10, 'A-007')])

    def test_invalid_template_sets_preview_error_and_preserves_old_value(self):
        result = modify_names([row()], 'number', 'tokens', {'template': '{Typo}'})
        self.assertIn('Unknown token', result[0]['error'])
        self.assertEqual(result[0]['new'], result[0]['old'])

    def test_empty_number_and_forbidden_characters_are_flagged_in_preview(self):
        for target, template in (('number', ''), ('number', 'A?'), ('name', 'Plan|X')):
            with self.subTest(target=target, template=template):
                self.assertTrue(modify_names([row()], target, 'tokens', {'template': template})[0]['error'])

    def test_blank_name_can_be_staged_explicitly(self):
        result = modify_names([row()], 'name', 'tokens', {'template': ''})
        self.assertEqual((result[0]['new'], result[0]['error']), ('', ''))

    def test_rows_and_options_are_never_mutated(self):
        rows, options = [row()], {'prefix': 'T-', 'suffix': '-A'}
        before = copy.deepcopy((rows, options))
        modify_names(rows, 'name', 'prefix_suffix', options)
        self.assertEqual((rows, options), before)

    def test_unknown_mode_or_target_fails_explicitly(self):
        with self.assertRaises(ValueError):
            modify_names([row()], 'invalid', 'tokens', {})
        with self.assertRaises(ValueError):
            modify_names([row()], 'name', 'invalid', {})


class PolicyTests(unittest.TestCase):
    def test_revit_and_filename_policies_differ_for_asterisk(self):
        self.assertEqual(revit_name_error('A*/01'), '')
        self.assertEqual(sanitize_filename('A*/01'), 'A__01')

    def test_reserved_empty_and_trailing_file_names_are_sanitised(self):
        for value, expected in (('CON', '_CON'), ('lpt9.pdf', '_lpt9.pdf'),
                                ('Plan. ', 'Plan'), ('...', '_'), ('', '_'),
                                ('A\u001fB', 'A_B')):
            self.assertEqual(sanitize_filename(value), expected)

    def test_invalid_filename_replacement_is_rejected(self):
        for replacement in ('', '*', '\n', ' ', '.', '_ ', '\u0085'):
            with self.assertRaises(ValueError):
                sanitize_filename('A', replacement)


if __name__ == '__main__':
    unittest.main()
