#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests for folder_tree.py (CPython 3 / IronPython 2.7)."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.folder_tree import (
    FolderTreeProfile,
    resolve_folder_template,
    resolve_folder_for_source,
    get_folders_to_create,
    make_folders,
    remove_empty_folders,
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
    def test_only_planned_folders_and_their_parents(self):
        folders = get_folders_to_create(['Stage2/PDF/Special', 'Stage2/DWG'])
        self.assertEqual(folders, ['Stage2', 'Stage2/DWG', 'Stage2/PDF', 'Stage2/PDF/Special'])

    def test_duplicates_backslashes_and_root_are_normalised(self):
        folders = get_folders_to_create(['A\\B', 'A/B', '', 'A'])
        self.assertEqual(folders, ['A', 'A/B'])
        self.assertEqual(get_folders_to_create([]), [])
        self.assertEqual(get_folders_to_create(None), [])

    def test_invalid_folder_raises(self):
        for bad in ('../x', 'a/../b', '/abs', 'C:/x'):
            with self.assertRaises(ValueError):
                get_folders_to_create(['ok', bad])


class MakeFoldersTests(unittest.TestCase):
    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix='bainona_make_folders_'))

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def test_returns_only_what_it_created_outermost_first(self):
        os.mkdir(os.path.join(self.base, 'A'))
        target = os.path.join(self.base, 'A', 'B', 'C')
        made = make_folders(target)
        self.assertEqual(made, [os.path.join(self.base, 'A', 'B'), target])
        self.assertTrue(os.path.isdir(target))
        self.assertEqual(make_folders(target), [])

    def test_level_created_by_someone_else_is_not_listed(self):
        real_mkdir = os.mkdir
        target = os.path.join(self.base, 'X', 'Y')

        def racing(path, *args):
            if path == os.path.join(self.base, 'X'):
                real_mkdir(path)  # someone else wins the race
                raise OSError(17, 'exists')
            return real_mkdir(path, *args)
        with mock.patch.object(os, 'mkdir', side_effect=racing):
            made = make_folders(target)
        self.assertEqual(made, [target])

    def test_failure_half_way_keeps_what_was_created(self):
        real_mkdir = os.mkdir
        target = os.path.join(self.base, 'P', 'Q', 'R')

        def failing(path, *args):
            if path == target:
                raise OSError(13, 'denied')
            return real_mkdir(path, *args)
        created = []
        with mock.patch.object(os, 'mkdir', side_effect=failing):
            with self.assertRaises(OSError):
                make_folders(target, created)
        self.assertEqual(created, [os.path.join(self.base, 'P'), os.path.join(self.base, 'P', 'Q')])

    def test_drive_root_and_unc_share_terminate_without_mkdir(self):
        with mock.patch.object(os, 'mkdir') as mk:
            if os.name == 'nt':
                drive = os.path.splitdrive(self.base)[0] + '\\'
                self.assertEqual(make_folders(drive), [])
            self.assertEqual(make_folders(os.path.abspath(os.sep)), [])
            mk.assert_not_called()
        if os.name == 'nt':
            with mock.patch.object(os.path, 'isdir', return_value=False), \
                    mock.patch.object(os, 'mkdir') as mk:
                made = make_folders('\\\\server\\share\\a\\b')
                self.assertEqual([c[0][0] for c in mk.call_args_list],
                                 ['\\\\server\\share\\a', '\\\\server\\share\\a\\b'])
                self.assertEqual(len(made), 2)


class RemoveEmptyFoldersTests(unittest.TestCase):
    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix='bainona_remove_empty_'))

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def test_removes_empty_nested_folders_deepest_first(self):
        a = os.path.join(self.base, 'A')
        b = os.path.join(a, 'B')
        os.makedirs(b)
        removed = remove_empty_folders([a, b])  # shallow listed first on purpose
        self.assertEqual(removed, [b, a])
        self.assertFalse(os.path.exists(a))
        self.assertTrue(os.path.isdir(self.base))

    def test_folder_with_a_file_and_its_parents_are_kept(self):
        a = os.path.join(self.base, 'A')
        b = os.path.join(a, 'B')
        c = os.path.join(a, 'C')
        os.makedirs(b)
        os.makedirs(c)
        with open(os.path.join(b, 'f.pdf'), 'w') as stream:
            stream.write('x')
        removed = remove_empty_folders([a, b, c])
        self.assertEqual(removed, [c])
        self.assertTrue(os.path.isfile(os.path.join(b, 'f.pdf')))

    def test_unlisted_empty_folder_is_never_touched_and_missing_is_ignored(self):
        a = os.path.join(self.base, 'A')
        pre = os.path.join(self.base, 'Pre')
        os.makedirs(os.path.join(a, 'B'))
        os.mkdir(pre)
        removed = remove_empty_folders([os.path.join(a, 'B'), os.path.join(self.base, 'Missing')])
        self.assertEqual(removed, [os.path.join(a, 'B')])
        self.assertTrue(os.path.isdir(pre))
        self.assertTrue(os.path.isdir(a))
        self.assertEqual(remove_empty_folders([]), [])
        self.assertEqual(remove_empty_folders(None), [])

    def test_oserror_is_ignored(self):
        a = os.path.join(self.base, 'A')
        os.mkdir(a)
        with mock.patch.object(os, 'rmdir', side_effect=OSError(32, 'locked')):
            self.assertEqual(remove_empty_folders([a]), [])
        self.assertTrue(os.path.isdir(a))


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
