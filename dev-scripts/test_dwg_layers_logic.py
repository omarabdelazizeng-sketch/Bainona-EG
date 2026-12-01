# -*- coding: utf-8 -*-
"""Offline unit tests for DWG Layers logic (pure IronPython + CPython)."""

from __future__ import print_function

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT_LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if EXT_LIB not in sys.path:
    sys.path.insert(0, EXT_LIB)

from bainona.dwg_layers_logic import (
    DwgLayerRow,
    apply_profile,
    compute_diff,
    create_profile,
    filter_layers,
    format_colour_hex,
    format_colour_rgb,
    list_profiles,
    load_profile,
    natural_sort_key,
    parse_colour,
    parse_weight,
    save_profile,
    sort_layers,
)


class TestColourAndWeightParsing(unittest.TestCase):
    """Test parse_colour, format_colour_*, and parse_weight."""

    def test_parse_colour_none_and_bylayer(self):
        for val in (None, '', '   ', 'none', 'By Layer', 'bylayer', 'by_layer', 'default'):
            self.assertIsNone(parse_colour(val))

    def test_parse_colour_hex(self):
        self.assertEqual(parse_colour('#FF0000'), (255, 0, 0))
        self.assertEqual(parse_colour('#00ff00'), (0, 255, 0))
        self.assertEqual(parse_colour('#0000FF'), (0, 0, 255))
        self.assertEqual(parse_colour('#fff'), (255, 255, 255))
        self.assertEqual(parse_colour('#123'), (17, 34, 51))
        self.assertEqual(parse_colour('  #ABCDEF  '), (171, 205, 239))

    def test_parse_colour_hex_invalid(self):
        for bad in ('#1', '#12', '#1234', '#12345', '#1234567', '#GGGGGG', '#xyz'):
            with self.assertRaises(ValueError):
                parse_colour(bad)

    def test_parse_colour_rgb_string(self):
        self.assertEqual(parse_colour('255, 0, 128'), (255, 0, 128))
        self.assertEqual(parse_colour('  0,  255,  0  '), (0, 255, 0))
        self.assertEqual(parse_colour('10,20,30'), (10, 20, 30))

    def test_parse_colour_rgb_string_invalid(self):
        for bad in ('256, 0, 0', '0, -1, 0', '0, 0, 300', '1, 2', '1, 2, 3, 4', 'abc, 0, 0'):
            with self.assertRaises(ValueError):
                parse_colour(bad)

    def test_parse_colour_tuple_or_list(self):
        self.assertEqual(parse_colour((255, 100, 50)), (255, 100, 50))
        self.assertEqual(parse_colour([0, 0, 0]), (0, 0, 0))

    def test_parse_colour_tuple_or_list_invalid(self):
        for bad in ([256, 0, 0], [0, -1, 0], [1, 2], [1, 2, 3, 4], ['a', 1, 2]):
            with self.assertRaises(ValueError):
                parse_colour(bad)

    def test_format_colour(self):
        self.assertEqual(format_colour_hex(None), '')
        self.assertEqual(format_colour_hex((255, 0, 128)), '#FF0080')
        self.assertEqual(format_colour_rgb(None), '')
        self.assertEqual(format_colour_rgb((255, 0, 128)), '255, 0, 128')

    def test_parse_weight_valid(self):
        for w in range(1, 17):
            self.assertEqual(parse_weight(w), w)
            self.assertEqual(parse_weight(str(w)), w)
        self.assertIsNone(parse_weight(None))
        self.assertIsNone(parse_weight(''))
        self.assertIsNone(parse_weight('By layer'))
        self.assertIsNone(parse_weight('none'))
        self.assertIsNone(parse_weight(0))
        self.assertIsNone(parse_weight(-1))

    def test_parse_weight_invalid(self):
        for bad in (17, -2, '17', 'invalid', [1]):
            with self.assertRaises(ValueError):
                parse_weight(bad)


class TestDwgLayerRow(unittest.TestCase):
    """Test DwgLayerRow model, cloning, serialization, and unicode."""

    def test_row_init_and_attributes(self):
        row = DwgLayerRow(
            dwg_type_id=101,
            dwg_name=u'Plan-Ground.dwg',
            layer_name=u'A-WALL-EXTR',
            subcategory_id=12345,
            visible=True,
            colour='#FF0000',
            weight=3,
            is_selected=True,
        )
        self.assertEqual(row.dwg_type_id, 101)
        self.assertEqual(row.dwg_name, u'Plan-Ground.dwg')
        self.assertEqual(row.layer_name, u'A-WALL-EXTR')
        self.assertEqual(row.subcategory_id, u'12345')
        self.assertTrue(row.visible)
        self.assertEqual(row.colour, (255, 0, 0))
        self.assertEqual(row.weight, 3)
        self.assertTrue(row.is_selected)

    def test_row_to_from_dict_and_clone(self):
        row = DwgLayerRow(
            dwg_type_id=202,
            dwg_name=u'Site.dwg',
            layer_name=u'طبقة الجدران',  # Arabic text
            subcategory_id=67890,
            visible=False,
            colour=(0, 255, 128),
            weight=None,
        )
        d = row.to_dict()
        row2 = DwgLayerRow.from_dict(d)
        self.assertEqual(row2.layer_name, u'طبقة الجدران')
        self.assertFalse(row2.visible)
        self.assertEqual(row2.colour, (0, 255, 128))
        self.assertIsNone(row2.weight)

        clone = row.clone()
        clone.visible = True
        self.assertFalse(row.visible)
        self.assertTrue(clone.visible)


class TestNaturalSorting(unittest.TestCase):
    """Test natural_sort_key and sort_layers."""

    def test_natural_sort_numeric_chunks(self):
        items = ['Layer-10', 'Layer-1', 'Layer-2', 'layer-20', 'Layer-3']
        sorted_items = sorted(items, key=natural_sort_key)
        self.assertEqual(sorted_items, ['Layer-1', 'Layer-2', 'Layer-3', 'Layer-10', 'layer-20'])

    def test_sort_layers(self):
        rows = [
            DwgLayerRow(1, 'B.dwg', 'Layer-10', 1),
            DwgLayerRow(1, 'B.dwg', 'Layer-2', 2),
            DwgLayerRow(2, 'A.dwg', 'WALL-2', 3),
            DwgLayerRow(2, 'A.dwg', 'WALL-1', 4),
        ]
        sorted_rows = sort_layers(rows)
        self.assertEqual(
            [(r.dwg_name, r.layer_name) for r in sorted_rows],
            [
                ('A.dwg', 'WALL-1'),
                ('A.dwg', 'WALL-2'),
                ('B.dwg', 'Layer-2'),
                ('B.dwg', 'Layer-10'),
            ]
        )


class TestSearchAndFiltering(unittest.TestCase):
    """Test filter_layers with literal search, DWG filter, and visibility filter."""

    def setUp(self):
        self.rows = [
            DwgLayerRow(1, 'Arch.dwg', 'A-WALL-EXTR', 101, visible=True),
            DwgLayerRow(1, 'Arch.dwg', 'A-WALL-INTR', 102, visible=False),
            DwgLayerRow(1, 'Arch.dwg', 'A-DOOR', 103, visible=True),
            DwgLayerRow(2, 'Structure.dwg', 'S-COLS', 201, visible=True),
            DwgLayerRow(2, 'Structure.dwg', 'S-BEAM', 202, visible=False),
        ]

    def test_search_literal_case_insensitive(self):
        res = filter_layers(self.rows, search_text='wall')
        self.assertEqual([r.layer_name for r in res], ['A-WALL-EXTR', 'A-WALL-INTR'])

        res2 = filter_layers(self.rows, search_text='ARCH')
        self.assertEqual(len(res2), 3)

        res3 = filter_layers(self.rows, search_text='nonexistent')
        self.assertEqual(len(res3), 0)

    def test_dwg_filter(self):
        res = filter_layers(self.rows, dwg_filter='Structure.dwg')
        self.assertEqual([r.layer_name for r in res], ['S-COLS', 'S-BEAM'])

        res_all = filter_layers(self.rows, dwg_filter='All')
        self.assertEqual(len(res_all), 5)

    def test_visibility_filter(self):
        res_vis = filter_layers(self.rows, visibility_filter='visible')
        self.assertEqual([r.layer_name for r in res_vis], ['A-WALL-EXTR', 'A-DOOR', 'S-COLS'])

        res_hid = filter_layers(self.rows, visibility_filter='hidden')
        self.assertEqual([r.layer_name for r in res_hid], ['A-WALL-INTR', 'S-BEAM'])

    def test_combined_filters(self):
        res = filter_layers(
            self.rows,
            search_text='wall',
            dwg_filter='Arch.dwg',
            visibility_filter='visible'
        )
        self.assertEqual([r.layer_name for r in res], ['A-WALL-EXTR'])


class TestStagedChangesAndDiff(unittest.TestCase):
    """Test compute_diff for detecting only modified rows."""

    def test_no_changes(self):
        rows = [
            DwgLayerRow(1, 'A.dwg', 'L1', 10, visible=True, colour=(255, 0, 0), weight=2),
            DwgLayerRow(1, 'A.dwg', 'L2', 11, visible=False, colour=None, weight=None),
        ]
        curr = [r.clone() for r in rows]
        diff = compute_diff(rows, curr)
        self.assertEqual(diff, [])

    def test_visibility_change_only(self):
        rows = [
            DwgLayerRow(1, 'A.dwg', 'L1', 10, visible=True),
            DwgLayerRow(1, 'A.dwg', 'L2', 11, visible=False),
        ]
        curr = [r.clone() for r in rows]
        curr[0].visible = False  # changed

        diff = compute_diff(rows, curr)
        self.assertEqual(len(diff), 1)
        self.assertEqual(diff[0]['subcategory_id'], '10')
        self.assertTrue(diff[0]['visible_changed'])
        self.assertFalse(diff[0]['visible'])
        self.assertFalse(diff[0]['colour_changed'])
        self.assertFalse(diff[0]['weight_changed'])

    def test_colour_and_weight_change(self):
        rows = [
            DwgLayerRow(1, 'A.dwg', 'L1', 10, colour=None, weight=None),
        ]
        curr = [r.clone() for r in rows]
        curr[0].colour = (0, 255, 0)
        curr[0].weight = 5

        diff = compute_diff(rows, curr)
        self.assertEqual(len(diff), 1)
        self.assertTrue(diff[0]['colour_changed'])
        self.assertEqual(diff[0]['colour'], (0, 255, 0))
        self.assertTrue(diff[0]['weight_changed'])
        self.assertEqual(diff[0]['weight'], 5)

    def test_reset_overrides_detected(self):
        rows = [
            DwgLayerRow(1, 'A.dwg', 'L1', 10, colour=(255, 0, 0), weight=3),
        ]
        curr = [r.clone() for r in rows]
        curr[0].colour = None
        curr[0].weight = None

        diff = compute_diff(rows, curr)
        self.assertEqual(len(diff), 1)
        self.assertTrue(diff[0]['is_reset'])


class TestProfiles(unittest.TestCase):
    """Test profile creation, application, atomic saving, and loading."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix='dwg_layers_test_')

    def tearDown(self):
        shutil.rmtree(self.temp_dir)

    def test_create_and_apply_profile(self):
        rows = [
            DwgLayerRow(1, 'Arch.dwg', 'A-WALL', 101, visible=False, colour=(255, 0, 0), weight=4),
            DwgLayerRow(1, 'Arch.dwg', 'A-DOOR', 102, visible=True, colour=(0, 255, 0), weight=2),
            DwgLayerRow(1, 'Arch.dwg', 'A-FURN', 103, visible=False, colour=None, weight=None),
        ]
        profile = create_profile('Arch.dwg', rows)
        self.assertEqual(profile['version'], 1)
        self.assertEqual(profile['source_dwg'], 'Arch.dwg')
        self.assertEqual(len(profile['layers']), 3)

        # Target rows in another DWG with matching and unmatching layers
        target_rows = [
            DwgLayerRow(2, 'Arch-Ref.dwg', 'a-wall', 201, visible=True, colour=None, weight=1),  # case variation
            DwgLayerRow(2, 'Arch-Ref.dwg', 'A-DOOR', 202, visible=False, colour=None, weight=None),
            DwgLayerRow(2, 'Arch-Ref.dwg', 'A-EXTRA', 203, visible=True, colour=(0, 0, 255), weight=5),
        ]

        updated, matched, unmatched = apply_profile(profile, target_rows)

        # a-wall matched A-WALL
        self.assertFalse(updated[0].visible)
        self.assertEqual(updated[0].colour, (255, 0, 0))
        self.assertEqual(updated[0].weight, 4)

        # A-DOOR matched
        self.assertTrue(updated[1].visible)
        self.assertEqual(updated[1].colour, (0, 255, 0))
        self.assertEqual(updated[1].weight, 2)

        # A-EXTRA stayed unchanged
        self.assertTrue(updated[2].visible)
        self.assertEqual(updated[2].colour, (0, 0, 255))
        self.assertEqual(updated[2].weight, 5)

        self.assertIn('A-WALL', matched)
        self.assertIn('A-DOOR', matched)
        self.assertEqual(unmatched, ['A-FURN'])

    def test_save_and_load_profile_roundtrip(self):
        rows = [
            DwgLayerRow(1, u'Site Plan.dwg', u'محيط الموقع', 101, visible=True, colour=(10, 20, 30), weight=6),
        ]
        profile = create_profile(u'Site Plan.dwg', rows)
        path = save_profile(u'Standard CAD Profile', profile, base_dir=self.temp_dir)
        self.assertTrue(os.path.isfile(path))

        loaded = load_profile(u'Standard CAD Profile', base_dir=self.temp_dir)
        self.assertEqual(loaded['version'], 1)
        self.assertEqual(loaded['source_dwg'], u'Site Plan.dwg')
        self.assertIn(u'محيط الموقع', loaded['layers'])
        self.assertEqual(loaded['layers'][u'محيط الموقع']['colour'], [10, 20, 30])
        self.assertEqual(loaded['layers'][u'محيط الموقع']['weight'], 6)

        profiles = list_profiles(base_dir=self.temp_dir)
        self.assertEqual(profiles, ['Standard CAD Profile'])


class TargetViewScopeTests(unittest.TestCase):
    def setUp(self):
        from bainona.dwg_layers_logic import dwg_types_in_view
        self.dwg_types_in_view = dwg_types_in_view
        self.instances = [
            {'id': 1, 'type_id': 10, 'view_specific': False, 'owner_view_id': None},
            {'id': 2, 'type_id': 20, 'view_specific': True, 'owner_view_id': 500},
            {'id': 3, 'type_id': 30, 'view_specific': False, 'owner_view_id': None},
        ]

    def test_model_dwg_needs_view_collector_hit(self):
        self.assertEqual(self.dwg_types_in_view(self.instances, 600, [1]), set([10]))
        self.assertEqual(self.dwg_types_in_view(self.instances, 600, []), set())

    def test_view_specific_dwg_only_in_owner_view(self):
        # Even if a collector returned it, a view-specific import belongs to its owner only.
        self.assertEqual(self.dwg_types_in_view(self.instances, 600, [2]), set())
        self.assertEqual(self.dwg_types_in_view(self.instances, 500, [2, 3]), set([20, 30]))

    def test_scope_rows_and_changes(self):
        from bainona.dwg_layers_logic import scope_changes_to_dwgs, scope_rows_to_dwgs
        rows = [DwgLayerRow(10, 'A', 'L1', '101'), DwgLayerRow(20, 'B', 'L1', '201')]
        self.assertEqual([r.dwg_type_id for r in scope_rows_to_dwgs(rows, set([20]))], [20])
        self.assertEqual(len(scope_rows_to_dwgs(rows, None)), 2)
        self.assertEqual(scope_rows_to_dwgs(rows, set()), [])
        current = [r.clone() for r in rows]
        for r in current:
            r.visible = False
        changes = compute_diff(rows, current)
        self.assertEqual([c['dwg_type_id'] for c in scope_changes_to_dwgs(changes, set([10]))], [10])
        self.assertEqual(scope_changes_to_dwgs(changes, set()), [])
        self.assertEqual(len(scope_changes_to_dwgs(changes, None)), 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
