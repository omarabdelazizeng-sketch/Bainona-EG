# -*- coding: utf-8 -*-
"""Offline unit tests for Bainona Renumber logic (bainona.renumber_logic).

Runs in standard CPython 3 or IronPython 2.7 (no Revit needed):
    python dev-scripts/test_renumber_logic.py
"""
from __future__ import print_function

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from bainona.renumber_logic import (
    validate_format_options,
    format_number,
    generate_sample,
    render,
    order_along_line,
    order_along_polyline,
    order_automatic,
    keep_pick_order,
    check_conflicts,
    compute_row_status,
)


class MockXYZ(object):
    """Fake Revit DB.XYZ for offline geometry testing."""
    def __init__(self, x, y, z=0.0):
        self.X = float(x)
        self.Y = float(y)
        self.Z = float(z)


class TestRenumberFormat(unittest.TestCase):
    def test_validate_options_defaults_and_types(self):
        opts = validate_format_options({})
        self.assertEqual(opts['start'], 1)
        self.assertEqual(opts['step'], 1)
        self.assertEqual(opts['pad'], 0)
        self.assertEqual(opts['prefix'], u'')
        self.assertEqual(opts['suffix'], u'')
        self.assertEqual(opts['separator'], u'')

    def test_validate_options_errors(self):
        with self.assertRaises(ValueError):
            validate_format_options({'start': -1})
        with self.assertRaises(ValueError):
            validate_format_options({'step': 0})
        with self.assertRaises(ValueError):
            validate_format_options({'pad': -1})
        with self.assertRaises(ValueError):
            validate_format_options({'pad': 33})
        with self.assertRaises(ValueError):
            validate_format_options('not a dict')

    def test_format_number_simple_and_pad(self):
        row = {'unique_id': 'u1', 'element_id': '101'}
        opts = {'prefix': 'D-', 'suffix': '', 'start': 1, 'step': 1, 'pad': 3, 'separator': ''}
        self.assertEqual(format_number(row, 1, opts), 'D-001')
        self.assertEqual(format_number(row, 42, opts), 'D-042')

    def test_format_number_tokens_and_separator(self):
        row = {
            'unique_id': 'u1',
            'token_values': {'Level': 'L06', 'Type Mark': 'D01'},
        }
        opts = {
            'prefix': 'D',
            'token_pattern': '{Level}',
            'start': 1,
            'step': 1,
            'pad': 3,
            'suffix': '',
            'separator': '-',
        }
        self.assertEqual(format_number(row, 1, opts), 'D-L06-001')
        self.assertEqual(format_number(row, 2, opts), 'D-L06-002')

    def test_format_number_suffix_and_arabic(self):
        row = {'unique_id': 'u1', 'token_values': {u'الدور': u'الأول'}}
        opts = {
            'prefix': u'باب-',
            'token_pattern': u'{الدور}',
            'suffix': u'-أ',
            'pad': 2,
            'separator': u'-',
        }
        res = format_number(row, 5, opts)
        self.assertEqual(res, u'باب--الأول-05--أ')

    def test_format_number_negative_step_and_error(self):
        row = {'unique_id': 'u1'}
        opts = {'prefix': 'NUM-', 'start': 10, 'step': -2, 'pad': 2}
        self.assertEqual(format_number(row, 10, opts), 'NUM-10')
        self.assertEqual(format_number(row, 0, opts), 'NUM-00')
        with self.assertRaises(ValueError):
            format_number(row, -1, opts)

    def test_format_number_integer_target(self):
        row = {'unique_id': 'u1'}
        opts = {'target_type': 'Integer', 'start': 100, 'step': 5}
        self.assertEqual(format_number(row, 105, opts), 105)
        self.assertIsInstance(format_number(row, 105, opts), int)

    def test_generate_sample(self):
        sample = generate_sample({
            'prefix': 'D',
            'token_pattern': '{Level}',
            'start': 1,
            'step': 1,
            'pad': 3,
            'separator': '-',
        })
        self.assertIn('D-L06-001', sample)
        self.assertIn('D-L06-002', sample)
        self.assertIn('D-L06-003', sample)


class TestRenumberRenderAndGroupRestart(unittest.TestCase):
    def test_render_linear(self):
        rows = [
            {'unique_id': 'u1', 'element_id': '101'},
            {'unique_id': 'u2', 'element_id': '102'},
            {'unique_id': 'u3', 'element_id': '103'},
        ]
        opts = {'prefix': 'W-', 'start': 1, 'step': 1, 'pad': 2}
        res = render(rows, opts)
        self.assertEqual(res, [
            ('u1', 'W-01'),
            ('u2', 'W-02'),
            ('u3', 'W-03'),
        ])

    def test_render_group_restart(self):
        rows = [
            {'unique_id': 'u1', 'token_values': {'Level': 'L01'}},
            {'unique_id': 'u2', 'token_values': {'Level': 'L01'}},
            {'unique_id': 'u3', 'token_values': {'Level': 'L02'}},
            {'unique_id': 'u4', 'token_values': {'Level': 'L02'}},
            {'unique_id': 'u5', 'token_values': {'Level': 'L02'}},
        ]
        opts = {
            'prefix': 'D-',
            'start': 1,
            'step': 1,
            'pad': 2,
            'group_by': 'Level',
        }
        res = render(rows, opts)
        self.assertEqual(res, [
            ('u1', 'D-01'),
            ('u2', 'D-02'),
            ('u3', 'D-01'),  # restarted on L02
            ('u4', 'D-02'),
            ('u5', 'D-03'),
        ])


class TestOrderingHelpers(unittest.TestCase):
    def test_order_along_line_horizontal(self):
        points = [
            ('elem_mid', (5.0, 0.2)),
            ('elem_end', (10.0, -0.1)),
            ('elem_start', (1.0, 0.0)),
        ]
        a = (0.0, 0.0)
        b = (10.0, 0.0)
        res = order_along_line(points, a, b, tolerance=1.0)
        self.assertEqual(res, ['elem_start', 'elem_mid', 'elem_end'])

    def test_order_along_line_tolerance_filtering(self):
        points = [
            ('in_band', (5.0, 0.2)),
            ('out_band', (5.0, 2.5)),  # perp dist 2.5 > tolerance 1.0
        ]
        res = order_along_line(points, (0.0, 0.0), (10.0, 0.0), tolerance=1.0)
        self.assertEqual(res, ['in_band'])

    def test_order_along_line_xyz_objects(self):
        points = [
            ('p3', MockXYZ(0, 30)),
            ('p1', MockXYZ(0, 10)),
            ('p2', MockXYZ(0, 20)),
        ]
        res = order_along_line(points, MockXYZ(0, 0), MockXYZ(0, 100))
        self.assertEqual(res, ['p1', 'p2', 'p3'])

    def test_order_along_polyline(self):
        # L-shaped polyline: (0,0) -> (10,0) -> (10,10)
        vertices = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)]
        points = [
            ('pt_turn', (10.0, 0.1)),
            ('pt_end', (10.1, 9.0)),
            ('pt_start', (2.0, 0.0)),
            ('pt_far_away', (50.0, 50.0)),  # far outside tolerance
        ]
        res = order_along_polyline(points, vertices, tolerance=2.0)
        self.assertEqual(res, ['pt_start', 'pt_turn', 'pt_end'])

    def test_order_automatic_natural_sort(self):
        rows = [
            {'id': '1', 'name': 'Room 10'},
            {'id': '2', 'name': 'Room 2'},
            {'id': '3', 'name': 'Room 100'},
            {'id': '4', 'name': 'Room 1'},
            {'id': '5', 'name': ''},
        ]
        res = order_automatic(rows, ['name'])
        self.assertEqual([r['id'] for r in res], ['4', '2', '1', '3', '5'])

    def test_order_automatic_multi_column(self):
        rows = [
            {'id': '1', 'level': 'L02', 'num': '01'},
            {'id': '2', 'level': 'L01', 'num': '02'},
            {'id': '3', 'level': 'L01', 'num': '01'},
            {'id': '4', 'level': 'L02', 'num': '02'},
        ]
        res = order_automatic(rows, ['level', 'num'])
        self.assertEqual([r['id'] for r in res], ['3', '2', '1', '4'])

    def test_keep_pick_order(self):
        raw_picks = ['id1', 'id2', 'id1', 'id3', 'id2', 'id4']
        self.assertEqual(keep_pick_order(raw_picks), ['id1', 'id2', 'id3', 'id4'])


class TestConflicts(unittest.TestCase):
    def test_internal_duplicates(self):
        renumber = [
            {'unique_id': 'u1', 'category_id': 'cat1', 'new_value': 'D-01'},
            {'unique_id': 'u2', 'category_id': 'cat1', 'new_value': 'D-02'},
            {'unique_id': 'u3', 'category_id': 'cat1', 'new_value': 'D-01'},  # internal dup with u1
        ]
        conflicts = check_conflicts(renumber)
        self.assertTrue(conflicts['has_conflicts'])
        self.assertIn(('cat1', 'D-01'), conflicts['internal'])
        self.assertEqual(conflicts['internal'][('cat1', 'D-01')], ['u1', 'u3'])

    def test_external_duplicates(self):
        renumber = [
            {'unique_id': 'u1', 'category_id': 'cat1', 'new_value': 'D-05'},
        ]
        existing = [
            {'unique_id': 'u99', 'category_id': 'cat1', 'current_value': 'D-05'},
            {'unique_id': 'u98', 'category_id': 'cat2', 'current_value': 'D-05'},  # different category
        ]
        conflicts = check_conflicts(renumber, existing)
        self.assertTrue(conflicts['has_conflicts'])
        self.assertIn(('cat1', 'D-05'), conflicts['external'])
        self.assertEqual(conflicts['external'][('cat1', 'D-05')]['renumbered'], ['u1'])
        self.assertEqual(conflicts['external'][('cat1', 'D-05')]['existing'], ['u99'])

    def test_compute_row_status(self):
        conflicts = {
            'internal': {('cat1', 'DUP'): ['u1', 'u2']},
            'external': {},
        }
        self.assertEqual(compute_row_status('u1', 'cat1', 'DUP', conflicts=conflicts), 'Duplicate')
        self.assertEqual(compute_row_status('u1', 'cat1', 'OK_VAL', is_readonly=True), 'Read-only')
        self.assertEqual(compute_row_status('u1', 'cat1', 'OK_VAL', checkout_status='OwnedByOtherUser'),
                         'Owned by other user')
        self.assertEqual(compute_row_status('u3', 'cat1', 'CLEAN', conflicts=conflicts), 'OK')


if __name__ == '__main__':
    unittest.main(verbosity=2)
