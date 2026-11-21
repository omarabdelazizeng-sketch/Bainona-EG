#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Parameter Extractor pure business logic tests. No Revit, WPF or extra packages."""
import copy
import io
import json
import math
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona import param_extractor_logic as PE


class CatalogueTests(unittest.TestCase):
    def test_catalogue_completeness_and_uniqueness(self):
        self.assertEqual(len(PE.CATALOGUE), 27)
        ids = [p['id'] for p in PE.CATALOGUE]
        self.assertEqual(len(ids), len(set(ids)))

        expected_ids = {
            'location_point_x', 'location_point_y', 'location_point_z',
            'curve_start_x', 'curve_start_y', 'curve_start_z',
            'curve_end_x', 'curve_end_y', 'curve_end_z', 'curve_length',
            'bounding_box_min_x', 'bounding_box_min_y', 'bounding_box_min_z',
            'bounding_box_max_x', 'bounding_box_max_y', 'bounding_box_max_z',
            'bounding_box_width', 'bounding_box_depth', 'bounding_box_height',
            'element_id', 'unique_id',
            'facing_flipped', 'hand_flipped', 'mirrored', 'rotation_angle',
            'level_name', 'host_id',
        }
        self.assertEqual(set(ids), expected_ids)

        for p in PE.CATALOGUE:
            self.assertIn(p['group'], PE.GROUPS)
            self.assertIn(p['value_type'], ('length', 'angle', 'id', 'flag', 'text'))
            self.assertIn(p['unit_kind'], ('length', 'angle', None))
            self.assertIsInstance(p['coord_system'], bool)

    def test_coordinate_system_applicable_properties(self):
        spatial = [p['id'] for p in PE.CATALOGUE if p['coord_system']]
        expected_spatial = {
            'location_point_x', 'location_point_y', 'location_point_z',
            'curve_start_x', 'curve_start_y', 'curve_start_z',
            'curve_end_x', 'curve_end_y', 'curve_end_z',
            'bounding_box_min_x', 'bounding_box_min_y', 'bounding_box_min_z',
            'bounding_box_max_x', 'bounding_box_max_y', 'bounding_box_max_z',
        }
        self.assertEqual(set(spatial), expected_spatial)

    def test_lookup_and_search(self):
        p = PE.get_property('location_point_x')
        self.assertIsNotNone(p)
        self.assertEqual(p['label'], u'Location point X')
        self.assertIsNone(PE.get_property('nonexistent_id'))

        # Search by label, id, and group
        res = PE.search_properties('Curve')
        self.assertEqual(len(res), 7)
        res_loc = PE.search_properties('point z')
        self.assertEqual(len(res_loc), 1)
        self.assertEqual(res_loc[0]['id'], 'location_point_z')
        self.assertEqual(len(PE.search_properties('')), 27)


class TargetCompatibilityTests(unittest.TestCase):
    def test_compatibility_rules(self):
        prop_len = PE.get_property('location_point_x')
        prop_ang = PE.get_property('rotation_angle')
        prop_id = PE.get_property('element_id')
        prop_flag = PE.get_property('mirrored')
        prop_txt = PE.get_property('level_name')

        param_inst_dbl = {'storage': 'Double', 'owner': 'instance', 'readonly': False}
        param_inst_int = {'storage': 'Integer', 'owner': 'instance', 'readonly': False}
        param_inst_str = {'storage': 'String', 'owner': 'instance', 'readonly': False}

        # Double only for length/angle
        self.assertTrue(PE.is_target_compatible(prop_len, param_inst_dbl))
        self.assertTrue(PE.is_target_compatible(prop_ang, param_inst_dbl))
        self.assertFalse(PE.is_target_compatible(prop_id, param_inst_dbl))
        self.assertFalse(PE.is_target_compatible(prop_flag, param_inst_dbl))
        self.assertFalse(PE.is_target_compatible(prop_txt, param_inst_dbl))

        # Integer only for id/flag
        self.assertFalse(PE.is_target_compatible(prop_len, param_inst_int))
        self.assertFalse(PE.is_target_compatible(prop_ang, param_inst_int))
        self.assertTrue(PE.is_target_compatible(prop_id, param_inst_int))
        self.assertTrue(PE.is_target_compatible(prop_flag, param_inst_int))
        self.assertFalse(PE.is_target_compatible(prop_txt, param_inst_int))

        # String for all
        self.assertTrue(PE.is_target_compatible(prop_len, param_inst_str))
        self.assertTrue(PE.is_target_compatible(prop_ang, param_inst_str))
        self.assertTrue(PE.is_target_compatible(prop_id, param_inst_str))
        self.assertTrue(PE.is_target_compatible(prop_flag, param_inst_str))
        self.assertTrue(PE.is_target_compatible(prop_txt, param_inst_str))

        # Type parameters are never allowed
        param_type = {'storage': 'String', 'owner': 'type', 'readonly': False}
        self.assertFalse(PE.is_target_compatible(prop_txt, param_type))

        # Readonly parameters are never allowed
        param_ro = {'storage': 'String', 'owner': 'instance', 'readonly': True}
        self.assertFalse(PE.is_target_compatible(prop_txt, param_ro))


class ValueFormattingTests(unittest.TestCase):
    def test_length_formatting(self):
        prop = PE.get_property('curve_length')

        # Double target -> raw feet float
        self.assertAlmostEqual(PE.format_extracted_value(10.0, prop, 'Double'), 10.0)

        # String target -> unit conversion and decimals
        # 10 ft = 3048 mm
        self.assertEqual(PE.format_extracted_value(10.0, prop, 'String', unit='mm', decimals=0), u'3048')
        self.assertEqual(PE.format_extracted_value(10.0, prop, 'String', unit='mm', decimals=2), u'3048.00')

        # 10 ft = 3.048 m
        self.assertEqual(PE.format_extracted_value(10.0, prop, 'String', unit='m', decimals=3), u'3.048')
        self.assertEqual(PE.format_extracted_value(10.0, prop, 'String', unit='m', decimals=2), u'3.05')

        # 10 ft = 10.0 ft
        self.assertEqual(PE.format_extracted_value(10.0, prop, 'String', unit='ft', decimals=1), u'10.0')

    def test_angle_formatting(self):
        prop = PE.get_property('rotation_angle')

        # Raw angle input is 90.0 degrees
        # Double target -> radians float (pi / 2)
        rad = PE.format_extracted_value(90.0, prop, 'Double')
        self.assertAlmostEqual(rad, math.pi / 2.0)

        # String target -> degrees formatted
        self.assertEqual(PE.format_extracted_value(90.0, prop, 'String', decimals=1), u'90.0')
        self.assertEqual(PE.format_extracted_value(45.1234, prop, 'String', decimals=2), u'45.12')

    def test_flags_and_ids_formatting(self):
        prop_flag = PE.get_property('mirrored')
        self.assertEqual(PE.format_extracted_value(True, prop_flag, 'Integer'), 1)
        self.assertEqual(PE.format_extracted_value(False, prop_flag, 'Integer'), 0)
        self.assertEqual(PE.format_extracted_value(True, prop_flag, 'String'), u'Yes')
        self.assertEqual(PE.format_extracted_value(False, prop_flag, 'String'), u'No')

        prop_id = PE.get_property('element_id')
        self.assertEqual(PE.format_extracted_value('491913', prop_id, 'Integer'), 491913)
        self.assertEqual(PE.format_extracted_value(491913, prop_id, 'String'), u'491913')

        prop_uid = PE.get_property('unique_id')
        self.assertEqual(PE.format_extracted_value('c6d863f8-4171-4246', prop_uid, 'String'), u'c6d863f8-4171-4246')

        # None value returns None
        self.assertIsNone(PE.format_extracted_value(None, prop_id, 'String'))


class MappingModelTests(unittest.TestCase):
    def test_normalise_mapping_valid(self):
        mapping = {
            'property_id': 'location_point_x',
            'coordinate_system': 'shared',
            'target': 'builtin:-1001156|instance',
            'decimals': 3,
            'unit': 'm',
        }
        clean, warns = PE.normalise_mapping(mapping)
        self.assertEqual(warns, [])
        self.assertEqual(clean, mapping)

    def test_normalise_mapping_recovery(self):
        # Non-spatial property resets coordinate_system to internal
        mapping = {
            'property_id': 'rotation_angle',
            'coordinate_system': 'shared',
            'target': 'guid:1234|instance',
            'decimals': -5,
            'unit': 'invalid',
        }
        clean, warns = PE.normalise_mapping(mapping)
        self.assertEqual(clean['coordinate_system'], 'internal')
        self.assertEqual(clean['decimals'], 0)
        self.assertEqual(clean['unit'], 'deg')

        # Unknown property
        bad_prop, warns = PE.normalise_mapping({'property_id': 'bogus'})
        self.assertIsNone(bad_prop)
        self.assertTrue(warns)


class ProfilePersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix='bainona-pe-test-')

    def tearDown(self):
        shutil.rmtree(self.temp_dir)

    def test_profile_roundtrip_save_load(self):
        source = {
            'version': 1,
            'name': u'Test Profile · اختبار',
            'scope': 'view',
            'category_ids': ['-2000023', '-2000011'],
            'mappings': [
                {
                    'property_id': 'location_point_x',
                    'coordinate_system': 'shared',
                    'target': 'builtin:-1001156|instance',
                    'decimals': 2,
                    'unit': 'mm',
                },
                {
                    'property_id': 'level_name',
                    'coordinate_system': 'internal',
                    'target': 'guid:abcd-1234|instance',
                    'decimals': 0,
                    'unit': '',
                },
            ],
        }
        path = os.path.join(self.temp_dir, 'test_profile.json')
        PE.save_profile(source, path)

        loaded, warns = PE.load_profile(path)
        self.assertEqual(warns, [])
        self.assertEqual(loaded['name'], source['name'])
        self.assertEqual(loaded['scope'], 'view')
        self.assertEqual(loaded['category_ids'], ['-2000023', '-2000011'])
        self.assertEqual(len(loaded['mappings']), 2)

    def test_profile_future_version_rejected(self):
        source = {'version': 2, 'name': 'Future'}
        path = os.path.join(self.temp_dir, 'future.json')
        with io.open(path, 'w', encoding='utf-8') as f:
            f.write(json.dumps(source))

        with self.assertRaises(ValueError):
            PE.load_profile(path)

    def test_import_replace_and_append_modes(self):
        source = {
            'version': 1,
            'name': 'Standards',
            'scope': 'model',
            'category_ids': ['-2000023'],
            'mappings': [],
        }
        src_path = os.path.join(self.temp_dir, 'source.json')
        PE.save_profile(source, src_path)

        target_dir = os.path.join(self.temp_dir, 'profiles')

        # First import with replace
        dest1, p1 = PE.import_profile(src_path, target_folder=target_dir, mode='replace')
        self.assertTrue(os.path.isfile(dest1))
        self.assertEqual(p1['name'], 'Standards')

        # Second import with append -> creates unique name and file
        dest2, p2 = PE.import_profile(src_path, target_folder=target_dir, mode='append')
        self.assertTrue(os.path.isfile(dest2))
        self.assertNotEqual(dest1, dest2)
        self.assertEqual(p2['name'], 'Standards (1)')

        # Third import with append -> Standards (2)
        dest3, p3 = PE.import_profile(src_path, target_folder=target_dir, mode='append')
        self.assertEqual(p3['name'], 'Standards (2)')

        # List profiles
        profiles = PE.list_profiles(target_dir)
        self.assertEqual(len(profiles), 3)

        # Delete profile
        PE.delete_profile(dest2)
        self.assertEqual(len(PE.list_profiles(target_dir)), 2)

    def test_apply_profile_to_available(self):
        profile = {
            'version': 1,
            'name': 'Match Test',
            'scope': 'model',
            'category_ids': ['-2000023', '-2000011', '-9999999'],
            'mappings': [
                {'property_id': 'location_point_x', 'target': 'builtin:-1001156|instance'},
                {'property_id': 'rotation_angle', 'target': 'missing_param|instance'},
            ],
        }
        available_cats = [{'id': '-2000023', 'name': 'Doors'}, {'id': '-2000011', 'name': 'Walls'}]
        available_params = [{'key': 'builtin:-1001156', 'owner': 'instance'}]

        cats, maps, missing = PE.apply_profile_to_available(profile, available_cats, available_params)
        self.assertEqual(cats, ['-2000023', '-2000011'])
        self.assertEqual(missing['category_ids'], ['-9999999'])
        self.assertEqual(len(maps), 1)
        self.assertEqual(maps[0]['property_id'], 'location_point_x')
        self.assertEqual(len(missing['mappings']), 1)
        self.assertEqual(missing['mappings'][0]['property_id'], 'rotation_angle')


if __name__ == '__main__':
    unittest.main(verbosity=2)
