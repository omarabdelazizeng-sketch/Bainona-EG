# -*- coding: utf-8 -*-
"""Offline tests for 3D Ruler calculation and formatting logic.

Runs in standard CPython 3 or IronPython 2.7 (no Revit needed):
    python dev-scripts/test_ruler_logic.py
"""

from __future__ import print_function

import math
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, '..', 'Bainona-EG.extension', 'lib')
sys.path.insert(0, os.path.abspath(LIB))

from bainona import ruler_logic as RL  # noqa: E402


class RulerLogicTests(unittest.TestCase):

    def test_basic_3d_measurement(self):
        # 3-4-12 triangle -> total 13
        p1 = (0.0, 0.0, 0.0)
        p2 = (3.0, 4.0, 12.0)
        res = RL.measure(p1, p2)
        self.assertAlmostEqual(res['dx'], 3.0)
        self.assertAlmostEqual(res['dy'], 4.0)
        self.assertAlmostEqual(res['dz'], 12.0)
        self.assertAlmostEqual(res['horizontal'], 5.0)
        self.assertAlmostEqual(res['total'], 13.0)
        # slope = 12 / 5 * 100 = 240%
        self.assertAlmostEqual(res['slope'], 240.0)
        self.assertAlmostEqual(res['slope_signed'], 240.0)
        # angle = atan(12/5) in deg = 67.3801...
        expected_angle = math.degrees(math.atan2(12.0, 5.0))
        self.assertAlmostEqual(res['angle'], expected_angle)
        self.assertFalse(res['is_vertical'])
        self.assertFalse(res['is_zero'])

    def test_vertical_line(self):
        # Vertical upward line: slope = None, angle = 90
        p1 = (10.0, 20.0, 5.0)
        p2 = (10.0, 20.0, 15.0)
        res_up = RL.measure(p1, p2)
        self.assertAlmostEqual(res_up['dx'], 0.0)
        self.assertAlmostEqual(res_up['dy'], 0.0)
        self.assertAlmostEqual(res_up['dz'], 10.0)
        self.assertAlmostEqual(res_up['horizontal'], 0.0)
        self.assertAlmostEqual(res_up['total'], 10.0)
        self.assertIsNone(res_up['slope'])
        self.assertIsNone(res_up['slope_signed'])
        self.assertAlmostEqual(res_up['angle'], 90.0)
        self.assertTrue(res_up['is_vertical'])
        self.assertFalse(res_up['is_zero'])

        # Vertical downward line: slope = None, angle = 90
        p3 = (10.0, 20.0, 0.0)
        res_down = RL.measure(p1, p3)
        self.assertAlmostEqual(res_down['dx'], 0.0)
        self.assertAlmostEqual(res_down['dy'], 0.0)
        self.assertAlmostEqual(res_down['dz'], -5.0)
        self.assertAlmostEqual(res_down['horizontal'], 0.0)
        self.assertAlmostEqual(res_down['total'], 5.0)
        self.assertIsNone(res_down['slope'])
        self.assertIsNone(res_down['slope_signed'])
        self.assertAlmostEqual(res_down['angle'], 90.0)
        self.assertTrue(res_down['is_vertical'])

    def test_zero_length_pick(self):
        # Pick the exact same point twice
        p1 = (12.5, -8.2, 4.0)
        p2 = (12.5, -8.2, 4.0)
        res = RL.measure(p1, p2)
        self.assertAlmostEqual(res['dx'], 0.0)
        self.assertAlmostEqual(res['dy'], 0.0)
        self.assertAlmostEqual(res['dz'], 0.0)
        self.assertAlmostEqual(res['horizontal'], 0.0)
        self.assertAlmostEqual(res['total'], 0.0)
        self.assertIsNone(res['slope'])
        self.assertAlmostEqual(res['angle'], 0.0)
        self.assertTrue(res['is_zero'])
        self.assertFalse(res['is_vertical'])

    def test_negative_deltas(self):
        # Point 2 has smaller coordinates than Point 1 in all axes
        p1 = (10.0, 20.0, 30.0)
        p2 = (2.0, 5.0, 10.0)
        res = RL.measure(p1, p2)
        self.assertAlmostEqual(res['dx'], -8.0)
        self.assertAlmostEqual(res['dy'], -15.0)
        self.assertAlmostEqual(res['dz'], -20.0)
        # Horizontal = sqrt((-8)^2 + (-15)^2) = 17
        self.assertAlmostEqual(res['horizontal'], 17.0)
        # Total = sqrt(17^2 + (-20)^2) = sqrt(289 + 400) = sqrt(689)
        self.assertAlmostEqual(res['total'], math.sqrt(689.0))
        # Slope percent = abs(-20) / 17 * 100
        self.assertAlmostEqual(res['slope'], (20.0 / 17.0) * 100.0)
        self.assertAlmostEqual(res['slope_signed'], (-20.0 / 17.0) * 100.0)
        # Angle should be positive acute angle to horizontal plane
        expected_angle = math.degrees(math.atan2(20.0, 17.0))
        self.assertAlmostEqual(res['angle'], expected_angle)

    def test_horizontal_line(self):
        # dz = 0, horizontal > 0 -> slope = 0%, angle = 0 deg
        p1 = (0.0, 0.0, 5.0)
        p2 = (10.0, 0.0, 5.0)
        res = RL.measure(p1, p2)
        self.assertAlmostEqual(res['dz'], 0.0)
        self.assertAlmostEqual(res['horizontal'], 10.0)
        self.assertAlmostEqual(res['slope'], 0.0)
        self.assertAlmostEqual(res['angle'], 0.0)

    def test_feet_inches_formatting_and_rounding(self):
        # Exact values
        self.assertEqual(RL.format_feet_inches(0.0), u"0'-0\"")
        self.assertEqual(RL.format_feet_inches(1.0), u"1'-0\"")
        self.assertEqual(RL.format_feet_inches(1.5), u"1'-6\"")
        # Fractions of an inch
        self.assertEqual(RL.format_feet_inches(1.0 / 12.0), u"0'-1\"")
        self.assertEqual(RL.format_feet_inches(0.5 / 12.0), u"0'-0 1/2\"")
        self.assertEqual(RL.format_feet_inches(0.25 / 12.0), u"0'-0 1/4\"")
        self.assertEqual(RL.format_feet_inches(0.125 / 12.0), u"0'-0 1/8\"")
        self.assertEqual(RL.format_feet_inches((1.0 / 16.0) / 12.0), u"0'-0 1/16\"")

        # Negative feet and inches
        self.assertEqual(RL.format_feet_inches(-1.5), u"-1'-6\"")
        self.assertEqual(RL.format_feet_inches(-(1.0 + 2.25 / 12.0)), u"-1'-2 1/4\"")

        # Rounding edge case: 11 15/16" -> 1'-0"
        # 11 15/16" is 11.9375 inches.
        # Anything rounding above 11.96875 inches rounds up to 12.0 inches -> 1'-0"
        val_near_foot = (11.97) / 12.0
        self.assertEqual(RL.format_feet_inches(val_near_foot), u"1'-0\"")
        val_neg_near_foot = (-11.97) / 12.0
        self.assertEqual(RL.format_feet_inches(val_neg_near_foot), u"-1'-0\"")

        # Exactly 11 15/16"
        val_11_15_16 = (11.0 + 15.0 / 16.0) / 12.0
        self.assertEqual(RL.format_feet_inches(val_11_15_16), u"0'-11 15/16\"")

    def test_length_formatting_all_units(self):
        # 1 foot = 304.8 mm = 30.48 cm = 0.3048 m = 1 ft
        val = 1.0
        self.assertEqual(RL.format_length(val, 'mm', 1), u"304.8 mm")
        self.assertEqual(RL.format_length(val, 'cm', 2), u"30.48 cm")
        self.assertEqual(RL.format_length(val, 'm', 3), u"0.305 m")
        self.assertEqual(RL.format_length(val, 'ft', 2), u"1.00 ft")
        self.assertEqual(RL.format_length(val, 'ft-in', 0), u"1'-0\"")

    def test_coordinate_readout(self):
        pt = (10.0, 20.0, 5.0)

        # Internal coordinates
        int_pt = RL.transform_point(pt, system='internal')
        self.assertEqual(int_pt, (10.0, 20.0, 5.0))

        # Project coordinates (translation relative to project base point)
        pbp = (2.0, 5.0, 1.0)
        proj_pt = RL.transform_point(pt, system='project', base_point=pbp)
        self.assertEqual(proj_pt, (8.0, 15.0, 4.0))

        # Shared coordinates via transform function
        mock_shared_fn = lambda p: (p[0] + 100.0, p[1] + 200.0, p[2] + 50.0)
        shared_pt = RL.transform_point(pt, system='shared', transform_fn=mock_shared_fn)
        self.assertEqual(shared_pt, (110.0, 220.0, 55.0))

        # Formatted point string
        fmt = RL.format_point(pt, system='project', base_point=pbp, unit='ft', decimals=1)
        self.assertEqual(fmt, u"X: 8.0 ft  Y: 15.0 ft  Z: 4.0 ft")

    def test_session_history(self):
        history = RL.SessionHistory()
        self.assertEqual(history.count, 0)
        self.assertEqual(history.total_distance, 0.0)

        m1 = RL.measure((0, 0, 0), (3, 4, 0))  # total 5
        m2 = RL.measure((0, 0, 0), (0, 0, 10))  # total 10

        item1 = history.add(m1)
        self.assertEqual(item1.index, 1)
        self.assertEqual(history.count, 1)
        self.assertAlmostEqual(history.total_distance, 5.0)

        item2 = history.add(m2)
        self.assertEqual(item2.index, 2)
        self.assertEqual(history.count, 2)
        self.assertAlmostEqual(history.total_distance, 15.0)

        # Row formatting
        row = item1.format_row(unit='ft', decimals=1)
        self.assertEqual(row['Total'], u"5.0 ft")
        self.assertEqual(row['Horizontal'], u"5.0 ft")
        self.assertEqual(row['Slope'], u"0.0 %")

        # Clear
        history.clear()
        self.assertEqual(history.count, 0)
        self.assertEqual(history.total_distance, 0.0)

    def test_copy_text_block(self):
        m = RL.measure((0, 0, 0), (3, 4, 12))  # total 13
        copy_text = RL.generate_copy_text(m, unit='m', decimals=2, system='internal')
        lines = copy_text.split('\n')
        self.assertIn(u"Property\tValue", lines[0])
        self.assertIn(u"Total Distance\t3.96 m", copy_text)
        self.assertIn(u"dX\t0.91 m", copy_text)
        self.assertIn(u"dY\t1.22 m", copy_text)
        self.assertIn(u"dZ\t3.66 m", copy_text)
        self.assertIn(u"Coordinate System\tInternal", copy_text)
        self.assertIn(u"Point 1\t", copy_text)
        self.assertIn(u"Point 2\t", copy_text)

    def test_settings_persistence(self):
        temp_dir = tempfile.mkdtemp(prefix='bainona-ruler-')
        try:
            settings_file = os.path.join(temp_dir, 'ruler.json')
            # Mock get_settings_path
            orig_fn = RL.get_settings_path
            RL.get_settings_path = lambda: settings_file

            # Default when file does not exist
            loaded = RL.load_settings()
            self.assertEqual(loaded['unit'], 'mm')
            self.assertEqual(loaded['decimals'], 2)
            self.assertEqual(loaded['coords'], 'internal')

            # Save modified settings
            new_settings = {'unit': 'ft-in', 'decimals': 0, 'coords': 'shared', 'pick_mode': 'linked'}
            RL.save_settings(new_settings)

            # Reload and verify
            reloaded = RL.load_settings()
            self.assertEqual(reloaded['unit'], 'ft-in')
            self.assertEqual(reloaded['decimals'], 0)
            self.assertEqual(reloaded['coords'], 'shared')
            self.assertEqual(reloaded['pick_mode'], 'linked')

            # Corrupt file test - falls back to defaults
            with open(settings_file, 'w') as f:
                f.write('{ invalid json')
            fallback = RL.load_settings()
            self.assertEqual(fallback['unit'], 'mm')

            RL.get_settings_path = orig_fn
        finally:
            shutil.rmtree(temp_dir)


if __name__ == '__main__':
    unittest.main()
