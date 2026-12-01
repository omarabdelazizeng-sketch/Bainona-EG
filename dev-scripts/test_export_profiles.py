#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Profile persistence boundaries, recovery and atomic replacement."""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona import export_profiles as P


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix='bainona-profiles-')

    def tearDown(self):
        shutil.rmtree(self.directory)

    def test_builtin_is_detached_and_cannot_be_deleted_or_overwritten(self):
        settings = P.default_profile()
        settings['pdf_options']['color_depth'] = 'Grayscale'
        self.assertEqual(P.default_profile()['pdf_options']['color_depth'], 'Color')
        self.assertEqual(P.list_profiles(self.directory), ['Office default'])
        with self.assertRaises(ValueError):
            P.delete_profile('Office default', self.directory)
        with self.assertRaises(ValueError):
            P.save_profile('Office default', settings, self.directory)

    def test_save_load_last_used_and_delete_with_arabic_name(self):
        settings = P.default_profile()
        settings.update({'formats': ['pdf', 'dwg'], 'root': u'C:/تسليم/{yyyy}-{MM}-{dd}'})
        P.save_profile(u'مكتب القاهرة', settings, self.directory)
        loaded, message = P.load_profile(u'مكتب القاهرة', self.directory)
        self.assertEqual(loaded, settings)
        self.assertEqual(message, '')
        name, loaded, message = P.load_last_profile(self.directory)
        self.assertEqual(name, u'مكتب القاهرة')
        self.assertEqual(loaded, settings)
        self.assertEqual(P.list_profiles(self.directory), ['Office default', u'مكتب القاهرة'])
        P.delete_profile(name, self.directory)
        self.assertEqual(P.load_last_profile(self.directory)[0], 'Office default')

    def test_corrupt_json_returns_defaults_and_a_visible_message(self):
        with io.open(os.path.join(self.directory, 'Broken.json'), 'w', encoding='utf-8') as stream:
            stream.write('{broken')
        settings, message = P.load_profile('Broken', self.directory)
        self.assertEqual(settings, P.default_profile())
        self.assertIn('defaults restored', message)
        with io.open(os.path.join(self.directory, '.last-used.json'), 'w', encoding='utf-8') as stream:
            stream.write('null')
        name, settings, message = P.load_last_profile(self.directory)
        self.assertEqual(name, 'Office default')
        self.assertIn('defaults restored', message)

    def test_bad_field_types_and_versions_do_not_reach_controls(self):
        for settings in ({'formats': ['exe']}, {'root': []}, {'pdf_options': None},
                         {'pdf_options': {'hide_crop_boundaries': 'false'}},
                         {'existing_policy': 'DELETE'}, {'pdf_options': {'mode': 'all'}},
                         {'pdf_options': {'processing': 'Hybrid'}}, {'pdf_options': {'processing': None}},
                         {'dwg_options': {'clean_viewport_frames': 'yes'}},
                         {'dwg_options': {'clean_outside_titleblock': 'true'}}):
            with io.open(os.path.join(self.directory, 'Bad.json'), 'w', encoding='utf-8') as stream:
                stream.write(json.dumps({'version': 1, 'settings': settings}))
            loaded, message = P.load_profile('Bad', self.directory)
            self.assertEqual(loaded, P.default_profile())
            self.assertTrue(message)

    def test_atomic_failure_preserves_the_previous_profile_and_cleans_temp(self):
        settings = P.default_profile()
        P.save_profile('Tender', settings, self.directory)
        settings['root'] = 'C:/Replacement'
        with mock.patch.object(P.os, 'replace', side_effect=OSError('locked')):
            with self.assertRaises(OSError):
                P.save_profile('Tender', settings, self.directory)
        loaded, message = P.load_profile('Tender', self.directory)
        self.assertEqual(loaded['root'], '')
        self.assertFalse(any(name.endswith('.tmp') for name in os.listdir(self.directory)))
        self.assertEqual(message, '')

    def test_invalid_profile_names_cannot_escape_directory(self):
        for name in ('../outside', 'C:/outside', 'CON', 'a:b', '.', ' trailing. ', '.hidden'):
            with self.assertRaises(ValueError):
                P.save_profile(name, P.default_profile(), self.directory)

    def test_colour_aliases_normalize_for_ui_and_runner(self):
        for label in ('Blackline', 'BlackLine', 'blackline', 'Black and white', 'Black & White'):
            settings = P.default_profile()
            settings['pdf_options']['color_depth'] = label
            normalized, message = P.normalize_profile(settings)
            self.assertEqual(normalized['pdf_options']['color_depth'], 'Blackline')
            self.assertEqual(message, '')
            P.save_profile('BW', settings, self.directory)
            self.assertEqual(P.load_profile('BW', self.directory)[0]['pdf_options']['color_depth'], 'Blackline')

    def test_pdf_processing_defaults_to_vector_for_old_profiles_and_round_trips(self):
        self.assertEqual(P.default_profile()['pdf_options']['processing'], 'Vector')
        # A profile saved before the option existed: no key, no message, not dirty.
        old = P.default_profile()
        del old['pdf_options']['processing']
        with io.open(os.path.join(self.directory, 'Old.json'), 'w', encoding='utf-8') as stream:
            stream.write(json.dumps({'version': 1, 'settings': old}))
        loaded, message = P.load_profile('Old', self.directory)
        self.assertEqual(message, '')
        self.assertEqual(loaded['pdf_options']['processing'], 'Vector')
        self.assertFalse(P.profile_is_dirty(loaded, old))
        settings = P.default_profile()
        for value, expected in (('Raster', 'Raster'), ('raster', 'Raster'), (' VECTOR ', 'Vector')):
            settings['pdf_options']['processing'] = value
            P.save_profile('Processing', settings, self.directory)
            self.assertEqual(P.load_profile('Processing', self.directory)[0]['pdf_options']['processing'], expected)

    def test_all_formats_are_valid_and_old_trees_gain_new_format_folders(self):
        settings = P.default_profile()
        settings['formats'] = ['dgn', 'dwf', 'image', 'schedules']
        # A tree saved before the new formats existed (P3b: PDF and DWG only).
        settings['folder_tree']['format_defaults'] = {'pdf': '02 PDF', 'dwg': '01 CAD'}
        settings['folder_tree']['folder_templates'] = ['01 CAD', '02 PDF']
        normalized, message = P.normalize_profile(settings)
        self.assertEqual(message, '')
        self.assertEqual(normalized['formats'], ['dgn', 'dwf', 'image', 'schedules'])
        tree = normalized['folder_tree']
        self.assertEqual(tree['format_defaults']['dwf'], '03 DWF')
        self.assertEqual(tree['format_defaults']['pdf'], '02 PDF')
        self.assertIn('04 Images', tree['folder_templates'])
        self.assertFalse(P.profile_is_dirty(normalized, normalized))
        bad = P.default_profile()
        bad['formats'] = ['pdf', 'exe']
        self.assertNotEqual(P.normalize_profile(bad)[1], '')

    def test_session_normalizer_reports_corrupt_nested_settings(self):
        for raw in (None, [], {'pdf_options': []}, {'formats': {'pdf': True}},
                    {'dwg_options': {'export_xrefs': object()}}):
            normalized, message = P.normalize_profile(raw)
            self.assertEqual(normalized, P.default_profile())
            self.assertIn('defaults restored', message)

    def test_templates_round_trip_independently_and_legacy_pattern_is_sheet_only(self):
        settings = P.default_profile()
        settings['name_templates'] = {'sheets': '{Sheet Number}_Issue', 'views': '{View Type}_{View Name}'}
        P.save_profile('Separate patterns', settings, self.directory)
        self.assertEqual(P.load_profile('Separate patterns', self.directory)[0]['name_templates'], settings['name_templates'])
        legacy, message = P.normalize_profile({'name_template': '{Sheet Number}_Legacy'})
        self.assertEqual(message, '')
        self.assertEqual(legacy['name_templates']['sheets'], '{Sheet Number}_Legacy')
        self.assertEqual(legacy['name_templates']['views'], '{View Type} - {View Name}')


if __name__ == '__main__':
    unittest.main()
