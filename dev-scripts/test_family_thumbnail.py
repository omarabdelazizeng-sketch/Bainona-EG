# -*- coding: utf-8 -*-
"""Unit tests for family_thumbnail_logic (FT-1).

Tests job planning, backup path calculation, relative folder mapping,
skipping Revit backups, skipping read-only files in overwrite mode,
view choice priority rule, atomic settings persistence, backup copy verification,
and cleanup of temporary SaveAs backup files.
"""

from __future__ import print_function

import io
import os
import shutil
import sys
import tempfile
import time
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from bainona.family_thumbnail_logic import (
    MODE_COPY,
    MODE_OVERWRITE,
    DEFAULT_PREFERRED_VIEW,
    DEFAULT_FALLBACK_VIEW,
    DEFAULT_SETTINGS,
    is_revit_backup_file,
    format_file_size,
    make_backup_folder_name,
    compute_relative_path,
    plan_thumbnail_jobs,
    choose_thumbnail_view,
    backup_original_file,
    cleanup_revit_backups,
    scan_thumbnail_folder,
    filter_thumbnail_items,
    load_settings,
    save_settings,
)


class MockView(object):
    def __init__(self, name, is_template=False, is_3d=True, view_type='ThreeD'):
        self.Name = name
        self.IsTemplate = is_template
        self.Is3D = is_3d
        self.ViewType = view_type


class TestFamilyThumbnailLogic(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix='bainona_thumb_test_')

    def tearDown(self):
        try:
            shutil.rmtree(self.temp_dir)
        except Exception:
            pass

    def test_revit_backup_file_detection(self):
        self.assertTrue(is_revit_backup_file('Door.0001.rfa'))
        self.assertTrue(is_revit_backup_file('Window_M.9999.RFA'))
        self.assertTrue(is_revit_backup_file(r'C:\Lib\Doors\Single.0042.rfa'))
        # Regular family files
        self.assertFalse(is_revit_backup_file('Door.rfa'))
        self.assertFalse(is_revit_backup_file('Door.001.rfa'))  # only 3 digits
        self.assertFalse(is_revit_backup_file('Door.00001.rfa'))  # 5 digits
        self.assertFalse(is_revit_backup_file('0001.rfa'))  # stem is 0001
        self.assertFalse(is_revit_backup_file('Door.0001.txt'))

    def test_format_file_size(self):
        self.assertEqual(format_file_size(500), '500 B')
        self.assertEqual(format_file_size(2048), '2.0 KB')
        self.assertEqual(format_file_size(5 * 1024 * 1024), '5.0 MB')
        self.assertEqual(format_file_size(None), '0 B')

    def test_compute_relative_path(self):
        base = os.path.join(self.temp_dir, 'source')
        os.makedirs(os.path.join(base, 'Doors', 'Internal'))

        f1 = os.path.join(base, 'Doors', 'Internal', 'Door1.rfa')
        rel1 = compute_relative_path(f1, base)
        self.assertEqual(rel1, os.path.join('Doors', 'Internal', 'Door1.rfa'))

        # File outside base folder
        outside = os.path.join(self.temp_dir, 'outside.rfa')
        rel2 = compute_relative_path(outside, base)
        self.assertEqual(rel2, 'outside.rfa')

    def test_plan_jobs_copy_mode(self):
        base = os.path.join(self.temp_dir, 'src')
        out = os.path.join(self.temp_dir, 'dest')
        os.makedirs(os.path.join(base, 'Furniture'))

        f_normal = os.path.join(base, 'Furniture', 'Desk.rfa')
        f_backup = os.path.join(base, 'Furniture', 'Desk.0001.rfa')

        jobs = plan_thumbnail_jobs(
            [f_normal, f_backup],
            output_folder=out,
            mode=MODE_COPY,
            source_folder=base,
            is_writable_fn=lambda p: True
        )

        self.assertEqual(len(jobs), 2)

        # Normal file: ready, output path in dest with same relative path, no backup path
        j0 = jobs[0]
        self.assertEqual(j0['status'], 'ready')
        self.assertEqual(j0['target_path'], os.path.join(out, 'Furniture', 'Desk.rfa'))
        self.assertIsNone(j0['backup_path'])
        self.assertEqual(j0['skip_reason'], '')

        # Backup file: skipped
        j1 = jobs[1]
        self.assertEqual(j1['status'], 'skip')
        self.assertIn('backup', j1['skip_reason'].lower())
        self.assertIsNone(j1['target_path'])

    def test_plan_jobs_overwrite_mode_with_backup_and_readonly(self):
        base = os.path.join(self.temp_dir, 'src')
        os.makedirs(os.path.join(base, 'Windows'))

        f_writable = os.path.join(base, 'Windows', 'WinA.rfa')
        f_readonly = os.path.join(base, 'Windows', 'WinReadOnly.rfa')
        f_backup = os.path.join(base, 'Windows', 'WinA.0002.rfa')

        def mock_is_writable(path):
            return 'WinReadOnly' not in path

        timestamp = '20261122-040000'
        jobs = plan_thumbnail_jobs(
            [f_writable, f_readonly, f_backup],
            output_folder=None,
            mode=MODE_OVERWRITE,
            source_folder=base,
            run_timestamp=timestamp,
            is_writable_fn=mock_is_writable
        )

        self.assertEqual(len(jobs), 3)

        # Writable file: ready, target is self, backup path inside _thumbnail_backup_<timestamp>
        j_ok = jobs[0]
        self.assertEqual(j_ok['status'], 'ready')
        self.assertEqual(j_ok['target_path'], os.path.abspath(f_writable))
        expected_backup = os.path.join(
            os.path.abspath(base),
            '_thumbnail_backup_' + timestamp,
            'Windows',
            'WinA.rfa'
        )
        self.assertEqual(j_ok['backup_path'], expected_backup)

        # Read-only file in overwrite mode: skipped with reason
        j_ro = jobs[1]
        self.assertEqual(j_ro['status'], 'skip')
        self.assertIn('read-only', j_ro['skip_reason'].lower())

        # Backup file: skipped
        j_bk = jobs[2]
        self.assertEqual(j_bk['status'], 'skip')
        self.assertIn('backup', j_bk['skip_reason'].lower())

    def test_view_choice_rule(self):
        v_custom_thumb = MockView('Thumbnail', is_3d=True)
        v_default_3d = MockView('{3D}', is_3d=True)
        v_level1 = MockView('Level 1', is_3d=False, view_type='FloorPlan')
        v_template = MockView('Thumbnail', is_template=True, is_3d=True)

        # 1. Preferred named view present -> choose it
        views1 = [v_level1, v_default_3d, v_custom_thumb]
        kind, v = choose_thumbnail_view(views1, preferred_name='Thumbnail')
        self.assertEqual(kind, 'named')
        self.assertEqual(v, v_custom_thumb)

        # Case-insensitive match
        views_ci = [MockView('thumbnail', is_3d=True), v_default_3d]
        kind, v = choose_thumbnail_view(views_ci, preferred_name='Thumbnail')
        self.assertEqual(kind, 'named')

        # Template is skipped
        views_tmpl = [v_template, v_default_3d]
        kind, v = choose_thumbnail_view(views_tmpl, preferred_name='Thumbnail')
        self.assertEqual(kind, 'default_3d')
        self.assertEqual(v, v_default_3d)

        # 2. No named view, default {3D} present -> choose default_3d
        views2 = [v_level1, v_default_3d]
        kind, v = choose_thumbnail_view(views2, preferred_name='Thumbnail')
        self.assertEqual(kind, 'default_3d')
        self.assertEqual(v, v_default_3d)

        # 3. Neither present -> create_temp
        views3 = [v_level1, MockView('3D Camera 1', is_3d=True)]
        kind, v = choose_thumbnail_view(views3, preferred_name='Thumbnail')
        self.assertEqual(kind, 'create_temp')
        self.assertIsNone(v)

        # Empty views list
        kind, v = choose_thumbnail_view([], preferred_name='Thumbnail')
        self.assertEqual(kind, 'create_temp')
        self.assertIsNone(v)

    def test_settings_persistence(self):
        settings_file = os.path.join(self.temp_dir, 'settings', 'family_thumbnail.json')

        # Non-existent file loads defaults
        s1 = load_settings(settings_file)
        self.assertEqual(s1['mode'], MODE_COPY)
        self.assertEqual(s1['preferred_view_name'], DEFAULT_PREFERRED_VIEW)
        self.assertEqual(s1['detail_level'], 'Fine')

        # Modify and save
        s1['mode'] = MODE_OVERWRITE
        s1['source_folder'] = r'C:\MyFamilies'
        s1['output_folder'] = r'C:\Output'
        s1['visual_style'] = 'Realistic'
        ok = save_settings(s1, settings_file)
        self.assertTrue(ok)
        self.assertTrue(os.path.isfile(settings_file))

        # Re-read
        s2 = load_settings(settings_file)
        self.assertEqual(s2['mode'], MODE_OVERWRITE)
        self.assertEqual(s2['source_folder'], r'C:\MyFamilies')
        self.assertEqual(s2['visual_style'], 'Realistic')

        # Corrupt JSON falls back to defaults safely
        with io.open(settings_file, 'w', encoding='utf-8') as f:
            f.write(u'{"invalid_json: [')
        s3 = load_settings(settings_file)
        self.assertEqual(s3['mode'], MODE_COPY)
        self.assertEqual(s3['preferred_view_name'], DEFAULT_PREFERRED_VIEW)

    def test_backup_original_file(self):
        src = os.path.join(self.temp_dir, 'Original.rfa')
        content = b'Revit Family Mock Binary Content 12345'
        with open(src, 'wb') as f:
            f.write(content)

        bak = os.path.join(self.temp_dir, 'backup', 'sub', 'Original.rfa')
        ok, err = backup_original_file(src, bak)
        self.assertTrue(ok)
        self.assertIsNone(err)
        self.assertTrue(os.path.isfile(bak))
        self.assertEqual(os.path.getsize(bak), len(content))

    def test_cleanup_revit_backups(self):
        out_dir = os.path.join(self.temp_dir, 'out')
        os.makedirs(out_dir)

        target = os.path.join(out_dir, 'Chair.rfa')
        with open(target, 'w') as f:
            f.write('target')

        # SaveAs might create Chair.0001.rfa
        t_start = time.time()
        bk1 = os.path.join(out_dir, 'Chair.0001.rfa')
        with open(bk1, 'w') as f:
            f.write('backup1')

        # Another family backup that should NOT be deleted
        bk_other = os.path.join(out_dir, 'Table.0001.rfa')
        with open(bk_other, 'w') as f:
            f.write('table backup')

        removed = cleanup_revit_backups(target, min_mtime=t_start)
        self.assertIn(os.path.abspath(bk1), [os.path.abspath(p) for p in removed])
        self.assertFalse(os.path.exists(bk1))
        # Table.0001.rfa must still exist
        self.assertTrue(os.path.exists(bk_other))
        # Target must still exist
        self.assertTrue(os.path.exists(target))

    def test_scan_and_filter_thumbnail_folder(self):
        src = os.path.join(self.temp_dir, 'lib')
        sub = os.path.join(src, 'Mechanical')
        os.makedirs(sub)

        # Create normal rfa, backup rfa, and non-rfa
        f1 = os.path.join(src, 'Pump.rfa')
        with open(f1, 'w') as f:
            f.write('data')

        f2 = os.path.join(sub, 'Valve.rfa')
        with open(f2, 'w') as f:
            f.write('data')

        f_bk = os.path.join(sub, 'Valve.0001.rfa')
        with open(f_bk, 'w') as f:
            f.write('backup')

        f_txt = os.path.join(src, 'notes.txt')
        with open(f_txt, 'w') as f:
            f.write('txt')

        # Scan with subfolders
        items = scan_thumbnail_folder(src, include_subfolders=True)
        names = [it['family_name'] for it in items]
        self.assertIn('Pump', names)
        self.assertIn('Valve', names)
        self.assertNotIn('Valve.0001', names)
        self.assertEqual(len(items), 2)

        # Filter by search
        filtered = filter_thumbnail_items(items, 'val')
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0]['family_name'], 'Valve')

        # Scan without subfolders
        items_top = scan_thumbnail_folder(src, include_subfolders=False)
        top_names = [it['family_name'] for it in items_top]
        self.assertIn('Pump', top_names)
        self.assertNotIn('Valve', top_names)


class TestBackupSnapshotCleanup(unittest.TestCase):
    def test_removes_only_new_backups_even_with_old_mtime(self):
        import tempfile, shutil as _sh
        from bainona.family_thumbnail_logic import list_revit_backups
        d = tempfile.mkdtemp()
        try:
            target = os.path.join(d, 'Door.rfa')
            for n in ('Door.rfa', 'Door.0001.rfa', 'Other.0001.rfa'):
                open(os.path.join(d, n), 'w').close()
            before = list_revit_backups(target)
            new = os.path.join(d, 'Door.0002.rfa')
            open(new, 'w').close()
            os.utime(new, (1000000000, 1000000000))  # renamed old file keeps an old mtime
            removed = cleanup_revit_backups(target, before=before)
            self.assertEqual([os.path.basename(p) for p in removed], ['Door.0002.rfa'])
            self.assertTrue(os.path.exists(os.path.join(d, 'Door.0001.rfa')))
            self.assertTrue(os.path.exists(os.path.join(d, 'Other.0001.rfa')))
        finally:
            _sh.rmtree(d)


if __name__ == '__main__':
    unittest.main()
