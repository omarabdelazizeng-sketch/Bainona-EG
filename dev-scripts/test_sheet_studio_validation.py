#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Model-safety tests for detached validation and Excel column parsing."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona.sheet_studio_logic import validate_sheet_edits, clipboard_column_values


NUMBER, NAME = 'builtin:-1007401', 'builtin:-1007400'


def row(sid, number, collection=1, placeholder=False):
    return {'id': sid, 'unique_id': 'uid-' + str(sid), 'number': number,
            'name': 'Plan', 'collection_id': collection, 'collection': 'Repeated label',
            'is_placeholder': placeholder, 'params': {'guid:one': 'OA'}}


def edit(sid, value, key=NUMBER):
    return {'id': sid, 'unique_id': 'uid-' + str(sid), 'key': key,
            'value': value, 'original': 'unused by pure validation'}


def validate(rows, edits, collections=False):
    return validate_sheet_edits(rows, edits, collections, NUMBER, NAME)


class ValidationTests(unittest.TestCase):
    def test_number_swap_is_valid_as_one_coupled_change(self):
        self.assertEqual(validate([row(1, 'A-101'), row(2, 'A-102')],
                                  [edit(1, 'A-102'), edit(2, 'A-101')]), {})

    def test_three_sheet_cycle_does_not_conflict(self):
        self.assertEqual(validate([row(1, 'A'), row(2, 'B'), row(3, 'C')],
                                  [edit(1, 'B'), edit(2, 'C'), edit(3, 'A')]), {})

    def test_collision_with_unticked_existing_sheet_marks_both_cells(self):
        errors = validate([row(1, 'A'), row(2, 'B')], [edit(1, 'B')])
        self.assertEqual(set(errors), {(1, NUMBER), (2, NUMBER)})
        self.assertIn('sheet ids 1, 2', errors[(1, NUMBER)])

    def test_duplicate_tooltip_identifies_other_sheet_using_its_final_name(self):
        rows = [row(1, 'A'), row(2, 'A-104')]
        rows[1]['name'] = 'THIRD FLOOR'
        errors = validate(rows, [edit(1, 'A-104')])
        self.assertTrue(errors[(1, NUMBER)].startswith('Same number as A-104 — THIRD FLOOR.'))
        errors = validate(rows, [edit(1, 'A-104'), edit(2, 'New name', NAME)])
        self.assertIn('A-104 — New name', errors[(1, NUMBER)])

    def test_collision_with_placeholder_is_blocked(self):
        errors = validate([row(1, 'A'), row(2, 'B', placeholder=True)], [edit(1, 'B')])
        self.assertEqual(set(errors), {(1, NUMBER), (2, NUMBER)})

    def test_duplicate_staged_values_are_blocked(self):
        errors = validate([row(1, 'A'), row(2, 'B')], [edit(1, 'C'), edit(2, 'C')])
        self.assertEqual(len(errors), 2)

    def test_sheet_collection_identity_allows_repeated_numbers(self):
        self.assertEqual(validate([row(1, 'A', 100), row(2, 'B', 200)],
                                  [edit(1, 'B')], True), {})

    def test_identical_collection_labels_do_not_merge_identities(self):
        self.assertEqual(validate([row(1, 'A', 100), row(2, 'A', 200), row(3, 'B', 300)],
                                  [edit(3, 'A')], True), {})

    def test_same_collection_collision_includes_its_placeholder(self):
        errors = validate([row(1, 'A', 100), row(2, 'B', 100, True), row(3, 'B', 200)],
                          [edit(1, 'B')], True)
        self.assertEqual(set(errors), {(1, NUMBER), (2, NUMBER)})
        self.assertIn('Sheet Collection', errors[(1, NUMBER)])

    def test_older_document_uses_one_namespace(self):
        errors = validate([row(1, 'A', 100), row(2, 'B', 200)], [edit(1, 'B')], False)
        self.assertEqual(len(errors), 2)
        self.assertIn('document', errors[(1, NUMBER)])

    def test_no_collection_is_also_a_distinct_scope(self):
        self.assertEqual(validate([row(1, 'A', -1), row(2, 'B', 200)], [edit(1, 'B')], True), {})

    def test_blank_or_whitespace_only_number_is_blocked(self):
        for value in ('', ' ', '\t', '\r\n', None):
            with self.subTest(value=value):
                self.assertIn((1, NUMBER), validate([row(1, 'A')], [edit(1, value)]))

    def test_forbidden_punctuation_is_never_silently_cleaned(self):
        for char in '{}[];:<>?`~\\|':
            with self.subTest(char=char):
                error = validate([row(1, 'A')], [edit(1, 'A' + char)])[(1, NUMBER)]
                self.assertIn(char, error)

    def test_all_control_characters_are_rejected_when_authoring(self):
        for code in list(range(32)) + list(range(127, 160)):
            with self.subTest(code=code):
                error = validate([row(1, 'A')], [edit(1, 'A'+chr(code))])[(1, NUMBER)]
                self.assertIn('U+{0:04X}'.format(code), error)

    def test_asterisk_slash_and_arabic_are_valid_revit_input(self):
        self.assertEqual(validate([row(1, 'A')], [edit(1, 'A*/01 مخطط')]), {})

    def test_control_suffix_in_legacy_number_does_not_become_false_duplicate(self):
        rows = [row(1, 'A\u001f'), row(2, 'B')]
        self.assertEqual(validate(rows, [edit(2, 'A')]), {})
        self.assertEqual(rows[0]['number'], 'A\u001f')

    def test_legacy_control_number_does_not_block_other_cells(self):
        self.assertEqual(validate([row(1, 'A\u001f')], [edit(1, 'Changed', NAME)]), {})

    def test_reauthoring_control_number_requires_user_to_remove_control(self):
        errors = validate([row(1, 'A\u001f')], [edit(1, 'A\u001f')])
        self.assertIn('U+001F', errors[(1, NUMBER)])

    def test_staged_trimming_is_included_in_collision_check(self):
        errors = validate([row(1, 'A'), row(2, 'B')], [edit(1, ' B ')])
        self.assertEqual(len(errors), 2)

    def test_unrelated_existing_duplicate_does_not_block_param_write(self):
        rows = [row(1, 'A'), row(2, 'A')]
        self.assertEqual(validate(rows, [edit(1, '', 'guid:one')]), {})

    def test_unchanged_names_need_not_be_unique_and_clearing_stays_explicit(self):
        rows = [row(1, 'A'), row(2, 'B')]
        edits = [edit(1, '', NAME), edit(2, 'Plan', NAME)]
        self.assertEqual(validate(rows, edits), {})
        self.assertEqual(edits[0]['value'], '')

    def test_invalid_name_gets_its_own_cell_error(self):
        self.assertIn((1, NAME), validate([row(1, 'A')], [edit(1, 'Plan?', NAME)]))

    def test_deleted_or_identity_changed_sheet_is_rejected(self):
        self.assertIn((5, NUMBER), validate([row(1, 'A')], [edit(5, 'B')]))
        changed = edit(1, 'B')
        changed['unique_id'] = 'another-sheet'
        self.assertIn('identity', validate([row(1, 'A')], [changed])[(1, NUMBER)])

    def test_repeated_edit_cannot_hide_another_cell_value(self):
        errors = validate([row(1, 'A')], [edit(1, 'B'), edit(1, 'C')])
        self.assertIn('more than once', errors[(1, NUMBER)])

    def test_id_is_never_sheet_number_and_large_ids_are_preserved(self):
        sid = 1234567890123
        self.assertEqual(validate([row(sid, 'A'), row(2, 'B')], [edit(sid, 'C')]), {})

    def test_validation_does_not_mutate_rows_or_edit_values(self):
        import copy
        rows, edits = [row(1, 'A'), row(2, 'B')], [edit(1, 'B')]
        original = copy.deepcopy((rows, edits))
        validate(rows, edits)
        self.assertEqual((rows, edits), original)

    def test_generator_rows_include_all_final_number_collisions(self):
        rows = (r for r in [row(1, 'A'), row(2, 'B')])
        self.assertEqual(len(validate(rows, [edit(1, 'B')])), 2)


class ClipboardTests(unittest.TestCase):
    def test_excel_crlf_preserves_leading_zeros_arabic_and_blank_rows(self):
        self.assertEqual(clipboard_column_values('001\r\nمخطط\r\n\r\n004\r\n'),
                         ['001', 'مخطط', '', '004'])

    def test_terminal_line_endings_are_not_additional_destinations(self):
        for ending in ('\n', '\r', '\r\n'):
            self.assertEqual(clipboard_column_values('A'+ending), ['A'])
            self.assertEqual(clipboard_column_values('A'+ending+ending), ['A', ''])

    def test_empty_clipboard_explicitly_clears_one_value(self):
        self.assertEqual(clipboard_column_values(''), [''])
        self.assertEqual(clipboard_column_values(None), [''])

    def test_quoted_excel_values_and_double_quote_escapes(self):
        self.assertEqual(clipboard_column_values('"A ""quoted"" value"\r\n""\r\n'),
                         ['A "quoted" value', ''])

    def test_newlines_or_tabs_inside_one_quoted_cell_are_preserved(self):
        self.assertEqual(clipboard_column_values('"first\r\nsecond\tpart"\r\nnext'),
                         ['first\r\nsecond\tpart', 'next'])

    def test_multiple_columns_fail_before_any_rows_are_staged(self):
        for text in ('A\tB', '\t', 'A\nB\tC', '"A"\t"B"'):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    clipboard_column_values(text)

    def test_malformed_quotes_are_rejected(self):
        for text in ('"not closed', '"closed"tail', '"A" "B"'):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    clipboard_column_values(text)


if __name__ == '__main__':
    unittest.main()
