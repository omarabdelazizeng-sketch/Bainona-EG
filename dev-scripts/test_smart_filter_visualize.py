#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests for Bainona Smart Filter Visualize pure logic."""

from __future__ import print_function

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB_DIR = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from bainona import smart_filter_visualize as sf_vis
from bainona import data_link_logic as dl_logic


class TestSmartFilterVisualize(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.json_path = os.path.join(self.tmpdir, 'visualize.json')

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_color_conversions(self):
        # Hex normalization
        self.assertEqual(sf_vis.normalize_hex('#1d63b8'), '#1D63B8')
        self.assertEqual(sf_vis.normalize_hex('fff'), '#FFFFFF')
        self.assertEqual(sf_vis.normalize_hex('invalid', '#000000'), '#000000')

        # Hex to RGB
        self.assertEqual(sf_vis.hex_to_rgb('#FF0000'), (255, 0, 0))
        self.assertEqual(sf_vis.hex_to_rgb('#00FF00'), (0, 255, 0))
        self.assertEqual(sf_vis.hex_to_rgb('#0000FF'), (0, 0, 255))
        self.assertEqual(sf_vis.hex_to_rgb('28588C'), (40, 88, 140))

        # RGB to Hex
        self.assertEqual(sf_vis.rgb_to_hex(255, 0, 0), '#FF0000')
        self.assertEqual(sf_vis.rgb_to_hex(40, 88, 140), '#28588C')

    def test_hsv_to_rgb(self):
        # Red: hue=0, sat=1, val=1
        r, g, b = sf_vis.hsv_to_rgb(0.0, 1.0, 1.0)
        self.assertEqual((r, g, b), (255, 0, 0))
        # White: sat=0, val=1
        r, g, b = sf_vis.hsv_to_rgb(0.5, 0.0, 1.0)
        self.assertEqual((r, g, b), (255, 255, 255))

    def test_color_interpolation(self):
        start = '#000000'
        end = '#FFFFFF'
        self.assertEqual(sf_vis.interpolate_color(start, end, 0.0), '#000000')
        self.assertEqual(sf_vis.interpolate_color(start, end, 1.0), '#FFFFFF')
        mid = sf_vis.interpolate_color(start, end, 0.5)
        self.assertEqual(mid, '#808080')

    def test_preset_colors(self):
        self.assertEqual(len(sf_vis.PRESET_COLORS), 24)
        for c in sf_vis.PRESET_COLORS:
            self.assertTrue(c.startswith('#'))
            self.assertEqual(len(c), 7)
            # Valid hex
            sf_vis.hex_to_rgb(c)

    def test_random_palette_stability(self):
        # With fixed seed, same count produces identical palette
        p1 = sf_vis.generate_random_palette(5, seed=42)
        p2 = sf_vis.generate_random_palette(5, seed=42)
        self.assertEqual(p1, p2)
        self.assertEqual(len(p1), 5)

        # Different count produces consistent prefix
        p3 = sf_vis.generate_random_palette(3, seed=42)
        self.assertEqual(p1[:3], p3)

    def test_gradient_palette(self):
        g = sf_vis.generate_gradient_palette(5, '#000000', '#FFFFFF')
        self.assertEqual(len(g), 5)
        self.assertEqual(g[0], '#000000')
        self.assertEqual(g[-1], '#FFFFFF')
        self.assertEqual(g[2], '#808080')

        # Single element gradient
        g1 = sf_vis.generate_gradient_palette(1, '#FF0000', '#0000FF')
        self.assertEqual(g1, ['#FF0000'])

    def test_build_distinct_values_list(self):
        rows = [
            {'category': 'Doors', 'cells': {'col1': {'display': '100', 'raw': 100}}},
            {'category': 'Doors', 'cells': {'col1': {'display': '20', 'raw': 20}}},
            {'category': 'Doors', 'cells': {'col1': {'display': '100', 'raw': 100}}},
            {'category': 'Doors', 'cells': {'col1': {'display': '', 'raw': None}}},
            {'category': 'Doors', 'cells': {'col1': {'display': '2', 'raw': 2}}},
        ]
        items = sf_vis.build_distinct_values_list(rows, 'col1')
        values = [it['value'] for it in items]
        # (blank) must be first, followed by natural sort: 2, 20, 100
        self.assertEqual(values, [dl_logic.BLANK, '2', '20', '100'])

        counts = dict((it['value'], it['count']) for it in items)
        self.assertEqual(counts[dl_logic.BLANK], 1)
        self.assertEqual(counts['100'], 2)
        self.assertEqual(counts['20'], 1)
        self.assertEqual(counts['2'], 1)

    def test_assign_colors_random(self):
        distinct = [
            {'value': dl_logic.BLANK, 'count': 1, 'is_blank': True},
            {'value': 'Type A', 'count': 3, 'is_blank': False},
            {'value': 'Type B', 'count': 2, 'is_blank': False},
        ]
        assigned = sf_vis.assign_colors(distinct, scheme='random', seed=123)
        self.assertEqual(len(assigned), 3)
        # Blank is grey
        self.assertEqual(assigned[0]['color'], sf_vis.BLANK_COLOR)
        self.assertTrue(assigned[1]['color'].startswith('#'))
        self.assertTrue(assigned[2]['color'].startswith('#'))
        self.assertNotEqual(assigned[1]['color'], assigned[2]['color'])

    def test_assign_colors_gradient_numeric(self):
        distinct = [
            {'value': dl_logic.BLANK, 'count': 1, 'raw': None, 'is_blank': True},
            {'value': '100', 'count': 1, 'raw': 100.0, 'is_blank': False},
            {'value': '2', 'count': 1, 'raw': 2.0, 'is_blank': False},
            {'value': '50', 'count': 1, 'raw': 50.0, 'is_blank': False},
        ]
        assigned = sf_vis.assign_colors(distinct, scheme='gradient',
                                        start_hex='#000000', end_hex='#FFFFFF')
        # Blanks first with BLANK_COLOR
        self.assertEqual(assigned[0]['value'], dl_logic.BLANK)
        self.assertEqual(assigned[0]['color'], sf_vis.BLANK_COLOR)
        # Sorted by raw value: 2, 50, 100
        self.assertEqual(assigned[1]['value'], '2')
        self.assertEqual(assigned[2]['value'], '50')
        self.assertEqual(assigned[3]['value'], '100')
        self.assertEqual(assigned[1]['color'], '#000000')
        self.assertEqual(assigned[3]['color'], '#FFFFFF')

    def test_assign_colors_custom(self):
        distinct = [
            {'value': 'Phase 1', 'count': 5, 'is_blank': False},
            {'value': 'Phase 2', 'count': 8, 'is_blank': False},
        ]
        custom = {'Phase 1': '#FF0000', 'Phase 2': '#00FF00'}
        assigned = sf_vis.assign_colors(distinct, scheme='custom', custom_map=custom)
        self.assertEqual(assigned[0]['color'], '#FF0000')
        self.assertEqual(assigned[1]['color'], '#00FF00')

    def test_persistence_tracking(self):
        # Empty load
        recs = sf_vis.load_visualize_records(self.json_path)
        self.assertEqual(recs, {'views': {}})

        # Record overrides in view 101
        sf_vis.record_view_overrides('101', [1001, 1002], self.json_path)
        recs = sf_vis.load_visualize_records(self.json_path)
        self.assertEqual(recs['views']['101'], [1001, 1002])

        # Add more to same view (union)
        sf_vis.record_view_overrides('101', [1002, 1003], self.json_path)
        recs = sf_vis.load_visualize_records(self.json_path)
        self.assertEqual(recs['views']['101'], [1001, 1002, 1003])

        # Record in view 102
        sf_vis.record_view_overrides('102', [2001], self.json_path)
        recs = sf_vis.load_visualize_records(self.json_path)
        self.assertEqual(len(recs['views']), 2)

        # Clear view 101
        cleared = sf_vis.clear_view_overrides(['101'], self.json_path)
        self.assertEqual(cleared, {'101': [1001, 1002, 1003]})
        recs = sf_vis.load_visualize_records(self.json_path)
        self.assertNotIn('101', recs['views'])
        self.assertIn('102', recs['views'])


if __name__ == '__main__':
    unittest.main()
