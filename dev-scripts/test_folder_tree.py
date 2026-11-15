#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests for folder_tree.py (CPython 3 / IronPython 2.7)."""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.folder_tree import (
    FolderTreeProfile,
    resolve_folder_template,
    resolve_folder_for_source,
    get_folders_to_create,
    validate_profile,
    restore_profile_json,
    save_profile,
    load_profile,
    EMPTY_RULE_OMIT,
    EMPTY_RULE_FALLBACK,
    EMPTY_RULE_ERROR,
    FOLDER_TREE_SCHEMA_VERSION,
)


class FolderTreeProfileTests(unittest.TestCase):
    def test_default_profile_structure_and_validation(self):
        prof = FolderTreeProfile(name='Default')
        problems = validate_profile(prof)
        self.assertEqual(problems, [])
        self.assertEqual(prof.schema_version, FOLDER_TREE_SCHEMA_VERSION)
        self.assertIn('pdf', prof.format_defaults)

    def test_validation_flags_absolute_paths_and_traversal(self):
        bad_prof = FolderTreeProfile(
            folder_templates=['/Absolute/Path', 'Valid/Path', 'Path/../Traversal']
        )
        problems = validate_profile(bad_prof)
        self.assertEqual(len(problems), 2)
        self.assertTrue(any('must be relative' in p for p in problems))
        self.assertTrue(any('parent directory traversal' in p for p in problems))


class EmptyValueRuleTests(unittest.TestCase):
    def test_omit_segment_rule(self):
        # Template: 'PDF/{Sheet Group}/Details'
        # When Sheet Group is empty, segment is omitted -> 'PDF/Details'
        template = 'PDF/{Sheet Group}/Details'
        context = {'Sheet Group': ''}
        resolved = resolve_folder_template(template, context_tokens=context, empty_value_rule=EMPTY_RULE_OMIT)
        self.assertEqual(resolved, 'PDF/Details')

        # When Sheet Group is present -> 'PDF/Architecture/Details'
        context_filled = {'Sheet Group': 'Architecture'}
        resolved_filled = resolve_folder_template(template, context_tokens=context_filled, empty_value_rule=EMPTY_RULE_OMIT)
        self.assertEqual(resolved_filled, 'PDF/Architecture/Details')

    def test_fallback_rule(self):
        # When Sheet Group is empty and rule is fallback -> 'PDF/Unassigned/Details'
        template = 'PDF/{Sheet Group}/Details'
        context = {'Sheet Group': None}
        resolved = resolve_folder_template(
            template,
            context_tokens=context,
            empty_value_rule=EMPTY_RULE_FALLBACK,
            empty_token_fallback='General',
        )
        self.assertEqual(resolved, 'PDF/General/Details')

    def test_error_rule(self):
        # When Sheet Group is empty and rule is error -> raises ValueError
        template = 'PDF/{Sheet Group}/Details'
        context = {'Sheet Group': ''}
        with self.assertRaises(ValueError):
            resolve_folder_template(template, context_tokens=context, empty_value_rule=EMPTY_RULE_ERROR)


class SourceResolutionTests(unittest.TestCase):
    def test_per_source_override_by_unique_id(self):
        prof = FolderTreeProfile(
            format_defaults={'pdf': 'PDF/General'},
            source_overrides={'unique-id-999': 'PDF/Confidential'},
        )
        row_normal = {'id': 1, 'unique_id': 'unique-id-001'}
        row_override = {'id': 2, 'unique_id': 'unique-id-999'}

        self.assertEqual(resolve_folder_for_source(prof, row_normal, 'pdf'), 'PDF/General')
        self.assertEqual(resolve_folder_for_source(prof, row_override, 'pdf'), 'PDF/Confidential')

    def test_date_and_purpose_tokens_resolution(self):
        prof = FolderTreeProfile(
            format_defaults={'pdf': '{yyyy}-{MM}-{dd} {Purpose}/PDF'}
        )
        context = {'yyyy': '2026', 'MM': '11', 'dd': '15', 'Purpose': 'Tender Issue'}
        row = {'id': 1, 'number': 'A-101'}
        resolved = resolve_folder_for_source(prof, row, 'pdf', context_tokens=context)
        self.assertEqual(resolved, '2026-11-15 Tender Issue/PDF')


class FoldersToCreateTests(unittest.TestCase):
    def test_get_folders_to_create_includes_empty_dirs_and_parents(self):
        prof = FolderTreeProfile(
            folder_templates=['{Purpose}/PDF', '{Purpose}/DWG'],
            empty_folders=['{Purpose}/Models/Revit', '{Purpose}/Checklists'],
        )
        context = {'Purpose': 'Stage2'}
        planned = ['Stage2/PDF/Special']

        folders = get_folders_to_create(prof, context_tokens=context, planned_folders=planned)

        self.assertIn('Stage2', folders)
        self.assertIn('Stage2/PDF', folders)
        self.assertIn('Stage2/DWG', folders)
        self.assertIn('Stage2/Models', folders)
        self.assertIn('Stage2/Models/Revit', folders)
        self.assertIn('Stage2/Checklists', folders)
        self.assertIn('Stage2/PDF/Special', folders)


class BadJsonAndUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix='bainona_folder_tree_test_')

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_tolerant_restore_of_corrupt_or_truncated_json(self):
        # Truncated or invalid JSON text
        for bad_json in ('', '{', '{"schema_version": 1, "name": ', 'NOT_JSON'):
            restored = restore_profile_json(bad_json)
            self.assertIsInstance(restored, FolderTreeProfile)
            self.assertEqual(restored.schema_version, FOLDER_TREE_SCHEMA_VERSION)
            self.assertEqual(restored.name, 'Default')
            self.assertTrue(len(restored.folder_templates) > 0)

    def test_schema_upgrade_from_version_0(self):
        old_data = {
            'schema_version': 0,
            'name': 'Legacy Profile',
            'templates': ['Drawings/PDF', 'Drawings/DWG'],
            'defaults': {'pdf': 'Drawings/PDF'},
        }
        restored = restore_profile_json(old_data)
        self.assertEqual(restored.schema_version, FOLDER_TREE_SCHEMA_VERSION)
        self.assertEqual(restored.name, 'Legacy Profile')
        self.assertEqual(restored.folder_templates, ['Drawings/PDF', 'Drawings/DWG'])
        self.assertEqual(restored.format_defaults['pdf'], 'Drawings/PDF')

    def test_file_save_and_load_roundtrip(self):
        prof = FolderTreeProfile(
            name='Office Standard',
            folder_templates=['Exports/PDF', 'Exports/DWG'],
            format_defaults={'pdf': 'Exports/PDF', 'dwg': 'Exports/DWG'},
        )
        path = os.path.join(self.test_dir, 'profile.json')
        save_profile(prof, path)

        loaded = load_profile(path)
        self.assertEqual(loaded.name, 'Office Standard')
        self.assertEqual(loaded.folder_templates, ['Exports/PDF', 'Exports/DWG'])
        self.assertEqual(loaded.format_defaults['dwg'], 'Exports/DWG')


if __name__ == '__main__':
    unittest.main()
