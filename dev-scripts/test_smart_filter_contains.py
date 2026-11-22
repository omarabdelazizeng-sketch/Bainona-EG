#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests for Bainona Smart Filter Contains pure geometry and logic."""

from __future__ import print_function

import math
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB_DIR = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from bainona import smart_filter_contains as sf_cont


class TestSmartFilterContains(unittest.TestCase):
    def test_point_in_polygon_simple(self):
        # Square: (0,0) to (10,10)
        sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
        self.assertTrue(sf_cont.point_in_polygon_2d((5, 5), sq))
        self.assertFalse(sf_cont.point_in_polygon_2d((15, 5), sq))
        self.assertFalse(sf_cont.point_in_polygon_2d((-1, 5), sq))
        self.assertFalse(sf_cont.point_in_polygon_2d((5, -1), sq))
        self.assertFalse(sf_cont.point_in_polygon_2d((5, 11), sq))

    def test_point_in_polygon_triangle(self):
        tri = [(0, 0), (10, 0), (5, 10)]
        self.assertTrue(sf_cont.point_in_polygon_2d((5, 2), tri))
        self.assertFalse(sf_cont.point_in_polygon_2d((1, 5), tri))

    def test_point_in_area_with_holes(self):
        # Outer square: (0,0) to (20,20)
        outer = [[(0, 0), (20, 0), (20, 20), (0, 20)]]
        # Hole square: (5,5) to (15,15)
        hole = [[(5, 5), (15, 5), (15, 15), (5, 15)]]

        # Point inside outer but outside hole
        self.assertTrue(sf_cont.point_in_area_loops((2, 2), outer, hole))
        # Point inside hole -> False
        self.assertFalse(sf_cont.point_in_area_loops((10, 10), outer, hole))
        # Point outside outer -> False
        self.assertFalse(sf_cont.point_in_area_loops((25, 25), outer, hole))

    def test_point_in_box_axis_aligned(self):
        bmin = (0, 0, 0)
        bmax = (10, 10, 10)
        self.assertTrue(sf_cont.point_in_box((5, 5, 5), bmin, bmax))
        self.assertTrue(sf_cont.point_in_box((0, 0, 0), bmin, bmax))
        self.assertTrue(sf_cont.point_in_box((10, 10, 10), bmin, bmax))
        self.assertFalse(sf_cont.point_in_box((11, 5, 5), bmin, bmax))

    def test_point_in_box_transformed(self):
        # Box translated by (10, 10, 0) and rotated 90 degrees around Z
        # Local bounds: min=(-5, -5, -5), max=(5, 5, 5)
        # Origin = (10, 10, 0)
        # BasisX = (0, 1, 0), BasisY = (-1, 0, 0), BasisZ = (0, 0, 1)
        trans = {
            'origin': (10.0, 10.0, 0.0),
            'basis_x': (0.0, 1.0, 0.0),
            'basis_y': (-1.0, 0.0, 0.0),
            'basis_z': (0.0, 0.0, 1.0)
        }
        bmin = (-5.0, -5.0, -5.0)
        bmax = (5.0, 5.0, 5.0)

        # Center point in world coords: (10, 10, 0) -> local (0, 0, 0) -> inside
        self.assertTrue(sf_cont.point_in_box((10, 10, 0), bmin, bmax, trans))
        # Point at (10, 14, 0) -> local dx=(0, 4, 0) -> local x = dot((0,4,0), (0,1,0)) = 4 <= 5 -> inside
        self.assertTrue(sf_cont.point_in_box((10, 14, 0), bmin, bmax, trans))
        # Point at (10, 18, 0) -> local x = 8 > 5 -> outside
        self.assertFalse(sf_cont.point_in_box((10, 18, 0), bmin, bmax, trans))

    def test_compute_element_test_point(self):
        # 1. LocationPoint wins
        pt = sf_cont.compute_element_test_point(
            loc_point=(1, 2, 3),
            loc_curve_endpoints=((0, 0, 0), (10, 10, 10)),
            bbox_min_max=((0, 0, 0), (20, 20, 20)))
        self.assertEqual(pt, (1.0, 2.0, 3.0))

        # 2. LocationCurve midpoint when no LocationPoint
        pt = sf_cont.compute_element_test_point(
            loc_point=None,
            loc_curve_endpoints=((0, 0, 0), (10, 20, 30)),
            bbox_min_max=((0, 0, 0), (20, 20, 20)))
        self.assertEqual(pt, (5.0, 10.0, 15.0))

        # 3. Bounding box centre when no curve or point
        pt = sf_cont.compute_element_test_point(
            loc_point=None,
            loc_curve_endpoints=None,
            bbox_min_max=((2, 4, 6), (8, 10, 12)))
        self.assertEqual(pt, (5.0, 7.0, 9.0))

        # 4. None when no geometry
        pt = sf_cont.compute_element_test_point(None, None, None)
        self.assertIsNone(pt)

    def test_format_container_value_tokens(self):
        # Standard {Number} {Name}
        val = sf_cont.format_container_value('{Number} {Name}', '101', 'Office')
        self.assertEqual(val, '101 Office')

        # Just name
        val = sf_cont.format_container_value('{Name}', '101', 'Office')
        self.assertEqual(val, 'Office')

        # Prefix / suffix
        val = sf_cont.format_container_value('Room: {Number} - {Name}', 'G02', 'Lobby')
        self.assertEqual(val, 'Room: G02 - Lobby')

        # Arabic name
        val = sf_cont.format_container_value(u'{Number} - {Name}', '102', u'مكتب الإدارة')
        self.assertEqual(val, u'102 - مكتب الإدارة')

    def test_match_point_to_area(self):
        areas = [
            {
                'id': '10', 'number': 'A-01', 'name': 'Ground Area',
                'outer_loops': [[(0, 0), (10, 0), (10, 10), (0, 10)]],
                'elevation': 0.0
            },
            {
                'id': '20', 'number': 'A-02', 'name': 'First Floor Area',
                'outer_loops': [[(0, 0), (10, 0), (10, 10), (0, 10)]],
                'elevation': 12.0
            }
        ]
        # Point on ground level inside boundary
        match = sf_cont.match_point_to_area((5, 5, 1.0), areas)
        self.assertIsNotNone(match)
        self.assertEqual(match['number'], 'A-01')

        # Point on first floor level inside boundary
        match = sf_cont.match_point_to_area((5, 5, 11.5), areas)
        self.assertIsNotNone(match)
        self.assertEqual(match['number'], 'A-02')

        # Point outside both
        match = sf_cont.match_point_to_area((20, 20, 0), areas)
        self.assertIsNone(match)

    def test_match_point_to_scope_box(self):
        sboxes = [
            {
                'id': '1', 'name': 'Sector A',
                'box_min': (0, 0, 0), 'box_max': (50, 50, 20)
            },
            {
                'id': '2', 'name': 'Sector B',
                'box_min': (50, 0, 0), 'box_max': (100, 50, 20)
            }
        ]
        match = sf_cont.match_point_to_scope_box((25, 25, 10), sboxes)
        self.assertEqual(match['name'], 'Sector A')

        match = sf_cont.match_point_to_scope_box((75, 25, 10), sboxes)
        self.assertEqual(match['name'], 'Sector B')

        match = sf_cont.match_point_to_scope_box((200, 25, 10), sboxes)
        self.assertIsNone(match)


if __name__ == '__main__':
    unittest.main()
