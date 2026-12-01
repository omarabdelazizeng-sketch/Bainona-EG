# -*- coding: utf-8 -*-
"""Unit tests for family_library_logic (FL-1).

Tests safe file names, Arabic names, invalid characters, reserved names,
suffix resolution on collision, Revit backup file ignoring, library scanning,
filtering, and atomic settings persistence.
"""

from __future__ import print_function

import io
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from bainona.family_library_logic import (
    sanitize_filename,
    build_export_target_path,
    resolve_existing_file_policy,
    is_revit_backup_file,
    format_file_size,
    scan_library_folder,
    filter_library_items,
    is_family_loaded,
    load_settings,
    save_settings,
    POLICY_SKIP,
    POLICY_OVERWRITE,
    POLICY_SUFFIX,
    DEFAULT_SETTINGS,
)


class TestFamilyLibraryLogic(unittest.TestCase):

    def test_sanitize_filename_standard(self):
        self.assertEqual(sanitize_filename(u'Single-Flush'), u'Single-Flush')
        self.assertEqual(sanitize_filename(u'M_Rectangular Column'), u'M_Rectangular Column')

    def test_sanitize_filename_invalid_chars(self):
        # < > : " / \ | ? * and ASCII controls
        raw = u'Door<Type>:A/B\\C|D?E*F"G\x01\x1f'
        cleaned = sanitize_filename(raw, replacement=u'_')
        self.assertEqual(cleaned, u'Door_Type__A_B_C_D_E_F_G__')
        for bad in u'<>:"/\\|?*':
            self.assertNotIn(bad, cleaned)

    def test_sanitize_filename_trailing_dots_and_spaces(self):
        self.assertEqual(sanitize_filename(u'Window . . . '), u'Window')
        self.assertEqual(sanitize_filename(u' ... '), u'_')

    def test_sanitize_filename_reserved_device_names(self):
        self.assertEqual(sanitize_filename(u'con'), u'_con')
        self.assertEqual(sanitize_filename(u'PRN.rfa'), u'_PRN.rfa')
        self.assertEqual(sanitize_filename(u'aux'), u'_aux')
        self.assertEqual(sanitize_filename(u'NUL'), u'_NUL')
        self.assertEqual(sanitize_filename(u'com1'), u'_com1')
        self.assertEqual(sanitize_filename(u'lpt9'), u'_lpt9')
        # Non-reserved stems containing reserved letters
        self.assertEqual(sanitize_filename(u'Concrete Column'), u'Concrete Column')

    def test_sanitize_filename_arabic(self):
        arabic = u'باب داخلي خشب 90x210'
        self.assertEqual(sanitize_filename(arabic), arabic)
        arabic_bad = u'باب:رئيسي*خارجي?'
        self.assertEqual(sanitize_filename(arabic_bad), u'باب_رئيسي_خارجي_')

    def test_sanitize_filename_max_length(self):
        long_name = u'A' * 250
        cleaned = sanitize_filename(long_name, max_len=200)
        self.assertEqual(len(cleaned), 200)

    def test_build_export_target_path(self):
        base = r'C:\RevitLibrary'
        # With category subfolder
        path1 = build_export_target_path(base, u'Doors', u'Single-Flush', use_subfolders=True)
        self.assertEqual(path1, os.path.join(base, u'Doors', u'Single-Flush.rfa'))

        # Without category subfolder
        path2 = build_export_target_path(base, u'Doors', u'Single-Flush', use_subfolders=False)
        self.assertEqual(path2, os.path.join(base, u'Single-Flush.rfa'))

        # Empty/None category falls back to (root)
        path3 = build_export_target_path(base, None, u'Single-Flush', use_subfolders=True)
        self.assertEqual(path3, os.path.join(base, u'(root)', u'Single-Flush.rfa'))

    def test_resolve_existing_file_policy_not_existing(self):
        dummy_path = r'C:\Lib\Doors\NewFam.rfa'
        exists_fn = lambda p: False

        path, act = resolve_existing_file_policy(dummy_path, POLICY_SKIP, file_exists_fn=exists_fn)
        self.assertEqual(act, 'save')
        self.assertEqual(path, os.path.abspath(dummy_path))

    def test_resolve_existing_file_policy_skip(self):
        dummy_path = r'C:\Lib\Doors\ExistFam.rfa'
        exists_fn = lambda p: True

        path, act = resolve_existing_file_policy(dummy_path, POLICY_SKIP, file_exists_fn=exists_fn)
        self.assertEqual(act, 'skip')
        self.assertEqual(path, os.path.abspath(dummy_path))

    def test_resolve_existing_file_policy_overwrite(self):
        dummy_path = r'C:\Lib\Doors\ExistFam.rfa'
        exists_fn = lambda p: True

        path, act = resolve_existing_file_policy(dummy_path, POLICY_OVERWRITE, file_exists_fn=exists_fn)
        self.assertEqual(act, 'overwrite')
        self.assertEqual(path, os.path.abspath(dummy_path))

    def test_resolve_existing_file_policy_suffix_first(self):
        base_folder = os.path.abspath(r'C:\Lib\Doors')
        target = os.path.join(base_folder, u'Fam.rfa')
        today = u'2026-11-22'

        # Only the target exists; first suffix candidate does not
        existing = {target}
        exists_fn = lambda p: p in existing

        res_path, act = resolve_existing_file_policy(target, POLICY_SUFFIX, today_str=today, file_exists_fn=exists_fn)
        self.assertEqual(act, 'save')
        expected = os.path.join(base_folder, u'Fam (2026-11-22).rfa')
        self.assertEqual(res_path, expected)

    def test_resolve_existing_file_policy_suffix_collision(self):
        base_folder = os.path.abspath(r'C:\Lib\Doors')
        target = os.path.join(base_folder, u'Fam.rfa')
        today = u'2026-11-22'

        # target and first candidate and second candidate exist
        c1 = os.path.join(base_folder, u'Fam (2026-11-22).rfa')
        c2 = os.path.join(base_folder, u'Fam (2026-11-22) (2).rfa')
        existing = {target, c1, c2}
        exists_fn = lambda p: p in existing

        res_path, act = resolve_existing_file_policy(target, POLICY_SUFFIX, today_str=today, file_exists_fn=exists_fn)
        self.assertEqual(act, 'save')
        expected = os.path.join(base_folder, u'Fam (2026-11-22) (3).rfa')
        self.assertEqual(res_path, expected)

    def test_is_revit_backup_file(self):
        self.assertTrue(is_revit_backup_file(u'Door.0001.rfa'))
        self.assertTrue(is_revit_backup_file(u'Table.0042.RFA'))
        self.assertTrue(is_revit_backup_file(u'Wall Type.0009.rfa'))
        self.assertFalse(is_revit_backup_file(u'Door.rfa'))
        self.assertFalse(is_revit_backup_file(u'Table.001.rfa'))  # only 3 digits
        self.assertFalse(is_revit_backup_file(u'Table.0001.txt'))

    def test_format_file_size(self):
        self.assertEqual(format_file_size(500), u'500 B')
        self.assertEqual(format_file_size(2048), u'2.0 KB')
        self.assertEqual(format_file_size(1024 * 1024 * 3.5), u'3.5 MB')

    def test_scan_library_folder_and_ignore_backups(self):
        tmp_dir = tempfile.mkdtemp(prefix='bainona_fl_test_')
        try:
            # Root family and root backup
            with open(os.path.join(tmp_dir, 'RootFamily.rfa'), 'wb') as f:
                f.write(b'content')
            with open(os.path.join(tmp_dir, 'RootFamily.0001.rfa'), 'wb') as f:
                f.write(b'backup')

            # Sub-folder Doors
            doors_dir = os.path.join(tmp_dir, 'Doors')
            os.makedirs(doors_dir)
            with open(os.path.join(doors_dir, 'SingleDoor.rfa'), 'wb') as f:
                f.write(b'door_data')
            with open(os.path.join(doors_dir, 'SingleDoor.0001.rfa'), 'wb') as f:
                f.write(b'door_backup')

            # Nested sub-folder inside Doors -> Category is still Doors
            nested_dir = os.path.join(doors_dir, 'Internal')
            os.makedirs(nested_dir)
            with open(os.path.join(nested_dir, 'InteriorDoor.rfa'), 'wb') as f:
                f.write(b'nested_door')

            # Arabic family in Windows category
            windows_dir = os.path.join(tmp_dir, 'Windows')
            os.makedirs(windows_dir)
            with io.open(os.path.join(windows_dir, u'نافذة_مزدوجة.rfa'), 'wb') as f:
                f.write(b'arabic_window')

            # Non-rfa file
            with open(os.path.join(tmp_dir, 'notes.txt'), 'wb') as f:
                f.write(b'text')

            loaded_in_project = ['RootFamily', 'SingleDoor']
            items = scan_library_folder(tmp_dir, loaded_family_names=loaded_in_project)

            # Exactly 4 valid families (backups and notes.txt ignored)
            self.assertEqual(len(items), 4)

            item_map = {it['family_name']: it for it in items}
            self.assertIn('RootFamily', item_map)
            self.assertEqual(item_map['RootFamily']['category'], u'(root)')
            self.assertTrue(item_map['RootFamily']['is_loaded'])

            self.assertIn('SingleDoor', item_map)
            self.assertEqual(item_map['SingleDoor']['category'], u'Doors')
            self.assertTrue(item_map['SingleDoor']['is_loaded'])

            self.assertIn('InteriorDoor', item_map)
            self.assertEqual(item_map['InteriorDoor']['category'], u'Doors')
            self.assertFalse(item_map['InteriorDoor']['is_loaded'])

            self.assertIn(u'نافذة_مزدوجة', item_map)
            self.assertEqual(item_map[u'نافذة_مزدوجة']['category'], u'Windows')
            self.assertFalse(item_map[u'نافذة_مزدوجة']['is_loaded'])

            # Test filtering
            door_items = filter_library_items(items, category='Doors')
            self.assertEqual(len(door_items), 2)

            search_arabic = filter_library_items(items, query=u'نافذة')
            self.assertEqual(len(search_arabic), 1)
            self.assertEqual(search_arabic[0]['family_name'], u'نافذة_مزدوجة')

            search_door = filter_library_items(items, query='door')
            # matches 'SingleDoor' and 'InteriorDoor', plus any category with 'door'
            self.assertEqual(len(search_door), 2)

        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_settings_load_save(self):
        tmp_dir = tempfile.mkdtemp(prefix='bainona_fl_settings_')
        try:
            settings_file = os.path.join(tmp_dir, 'family_library.json')

            # 1. Non-existent returns defaults
            defaults = load_settings(settings_file)
            self.assertEqual(defaults['version'], 1)
            self.assertEqual(defaults['existing_file_policy'], POLICY_SKIP)

            # 2. Save settings
            saved_data = {
                'version': 1,
                'last_export_folder': r'D:\Lib\Export',
                'last_library_folder': r'D:\Lib\Store',
                'category_subfolders': False,
                'existing_file_policy': POLICY_OVERWRITE,
            }
            ok = save_settings(saved_data, settings_file)
            self.assertTrue(ok)
            self.assertTrue(os.path.exists(settings_file))

            # 3. Reload
            loaded = load_settings(settings_file)
            self.assertEqual(loaded['last_export_folder'], r'D:\Lib\Export')
            self.assertEqual(loaded['last_library_folder'], r'D:\Lib\Store')
            self.assertFalse(loaded['category_subfolders'])
            self.assertEqual(loaded['existing_file_policy'], POLICY_OVERWRITE)

            # 4. Bad JSON recovers to defaults
            with open(settings_file, 'w') as f:
                f.write('{ INVALID JSON !!!')
            recovered = load_settings(settings_file)
            self.assertEqual(recovered['existing_file_policy'], POLICY_SKIP)

        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
