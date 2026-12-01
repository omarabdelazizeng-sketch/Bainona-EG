#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests for path_planner.py (CPython 3 / IronPython 2.7)."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.path_planner import (
    plan_export_files,
    validate_relative_folder,
    sanitize_stem,
    POLICY_OVERWRITE,
    POLICY_SKIP,
    POLICY_SUFFIX,
)


def sample_row(sid=1, number='A-101', name='Floor Plan', extra=None):
    r = {
        'id': sid,
        'number': number,
        'name': name,
        'params': {},
        'token_values': {
            'Sheet Number': number,
            'Sheet Name': name,
            'yyyy': '2026',
            'MM': '11',
            'dd': '15',
        },
    }
    if extra:
        r['token_values'].update(extra)
    return r


class RelativeFolderValidationTests(unittest.TestCase):
    def test_valid_relative_folders(self):
        for folder in ('', 'PDF', 'PDF/Arch', 'Exports/2026-11-15/Drawings', 'Sub/Folder_1'):
            ok, clean, err = validate_relative_folder(folder)
            self.assertTrue(ok, "Expected valid: {0}".format(folder))
            self.assertEqual(err, '')

    def test_reject_absolute_paths_and_drive_letters(self):
        for bad in ('/PDF', '\\PDF', 'C:/Exports', 'D:\\Drawings', 'c:/test'):
            ok, _, err = validate_relative_folder(bad)
            self.assertFalse(ok)
            self.assertTrue(len(err) > 0)

    def test_reject_directory_traversal(self):
        for bad in ('../PDF', 'PDF/../Arch', 'Exports/..'):
            ok, _, err = validate_relative_folder(bad)
            self.assertFalse(ok)
            self.assertIn("parent directory traversal", err)

    def test_reject_reserved_and_invalid_segment_names(self):
        for bad, reason in (('CON/Drawings', 'reserved'), ('PDF/LPT1', 'reserved'),
                            ('PDF/Bad:Folder', 'prohibited'), ('PDF/Trailing. ', 'end with a dot')):
            ok, _, err = validate_relative_folder(bad)
            self.assertFalse(ok)
            self.assertIn(reason, err.lower())


class FilenameSanitisationTests(unittest.TestCase):
    def test_forbidden_characters_and_trailing_dots_stripped(self):
        self.assertEqual(sanitize_stem('A*B?C:D"E/F\\G|H<I>J'), 'A_B_C_D_E_F_G_H_I_J')
        self.assertEqual(sanitize_stem('Plan. '), 'Plan')
        self.assertEqual(sanitize_stem('...'), 'unnamed')
        self.assertEqual(sanitize_stem(''), 'unnamed')

    def test_reserved_device_names_prefixed(self):
        for reserved in ('CON', 'PRN', 'AUX', 'NUL', 'COM1', 'COM9', 'LPT1', 'LPT8'):
            san = sanitize_stem(reserved)
            self.assertTrue(san.startswith('_'), "Expected prefix on {0}, got {1}".format(reserved, san))
            # Even with extension-like dots in the stem
            san_dot = sanitize_stem(reserved + '.part')
            self.assertTrue(san_dot.startswith('_'))

    def test_arabic_and_unicode_preserved(self):
        arabic = u'مخطط-المشروع_الطابق-الأول'
        self.assertEqual(sanitize_stem(arabic), arabic)


class CollisionDetectionTests(unittest.TestCase):
    def test_duplicate_names_after_sanitising_in_same_folder_collides(self):
        # Two sheets with numbers that become identical after replacing forbidden chars
        # e.g. 'A*01' -> 'A_01' and 'A:01' -> 'A_01'
        items = [
            {'row': sample_row(1, 'A*01'), 'format': 'pdf', 'folder': 'PDF'},
            {'row': sample_row(2, 'A:01'), 'format': 'pdf', 'folder': 'PDF'},
        ]
        plan = plan_export_files(items)
        self.assertFalse(plan.is_valid)
        self.assertEqual(len(plan.collisions), 1)

        # Both planned files must carry the collision flag and problem sentence
        for pf in plan.planned_files:
            self.assertTrue(pf.has_collision)
            self.assertTrue(any('Full path collision' in p for p in pf.problems))

    def test_case_insensitive_collision_detection(self):
        # 'a-101.pdf' vs 'A-101.PDF' in the same folder must collide
        items = [
            {'row': sample_row(1, 'A-101'), 'format': 'pdf', 'folder': 'PDF'},
            {'row': sample_row(2, 'a-101'), 'format': 'pdf', 'folder': 'pdf'},
        ]
        plan = plan_export_files(items)
        self.assertFalse(plan.is_valid)
        self.assertEqual(len(plan.collisions), 1)

    def test_same_name_in_different_folders_is_fine(self):
        # Same filename 'A-101.pdf' in 'PDF/Arch' and 'PDF/Struct' is valid
        items = [
            {'row': sample_row(1, 'A-101'), 'format': 'pdf', 'folder': 'PDF/Arch'},
            {'row': sample_row(2, 'A-101'), 'format': 'pdf', 'folder': 'PDF/Struct'},
        ]
        plan = plan_export_files(items)
        self.assertTrue(plan.is_valid)
        self.assertEqual(len(plan.collisions), 0)


class ExistingFilePolicyTests(unittest.TestCase):
    def test_policy_overwrite(self):
        existing = {'pdf/a-101.pdf'}
        items = [{'row': sample_row(1, 'A-101'), 'format': 'pdf', 'folder': 'PDF'}]
        plan = plan_export_files(items, existing_policy=POLICY_OVERWRITE, existing_files=existing)
        self.assertTrue(plan.is_valid)
        self.assertEqual(plan.planned_files[0].action, 'export')

    def test_policy_skip(self):
        existing = {'pdf/a-101.pdf'}
        items = [{'row': sample_row(1, 'A-101'), 'format': 'pdf', 'folder': 'PDF'}]
        plan = plan_export_files(items, existing_policy=POLICY_SKIP, existing_files=existing)
        self.assertEqual(plan.planned_files[0].action, 'skip')
        self.assertIn('skipped by policy', plan.planned_files[0].notes[0])
        self.assertTrue(plan.is_valid)  # a skip is not a blocking problem

    def test_policy_suffix_deterministic(self):
        # When A-101.pdf exists on disk, suffix policy names it A-101 (2).pdf
        # If A-101 (2).pdf ALSO exists, it names it A-101 (3).pdf
        existing = {'pdf/a-101.pdf', 'pdf/a-101 (2).pdf'}
        items = [{'row': sample_row(1, 'A-101'), 'format': 'pdf', 'folder': 'PDF'}]
        plan = plan_export_files(items, existing_policy=POLICY_SUFFIX, existing_files=existing)
        self.assertTrue(plan.is_valid)
        self.assertEqual(plan.planned_files[0].stem, 'A-101 (3)')
        self.assertEqual(plan.planned_files[0].filename, 'A-101 (3).pdf')


class PathBudgetTests(unittest.TestCase):
    def test_path_length_budget_exceeded(self):
        long_stem = 'A' * 235
        items = [{'row': sample_row(1, long_stem), 'format': 'pdf', 'folder': 'PDF'}]
        # 'PDF/' + 235 chars + '.pdf' = 243 chars (> 240)
        plan = plan_export_files(items, max_path_length=240)
        self.assertFalse(plan.is_valid)
        self.assertTrue(any('exceeds budget' in p for p in plan.planned_files[0].problems))

    def test_dwg_headroom_reduces_effective_budget(self):
        # A 164-char path passes a 240 budget for PDF, but fails for DWG because of 90-char headroom (budget 150)
        stem = 'D' * 160
        items_pdf = [{'row': sample_row(1, stem), 'format': 'pdf', 'folder': ''}]
        items_dwg = [{'row': sample_row(2, stem), 'format': 'dwg', 'folder': ''}]

        plan_pdf = plan_export_files(items_pdf, max_path_length=240, dwg_headroom=90)
        plan_dwg = plan_export_files(items_dwg, max_path_length=240, dwg_headroom=90)
        self.assertTrue(plan_export_files(items_dwg, max_path_length=240).is_valid)  # default 0

        # PDF is 164 chars <= 240: passes
        self.assertTrue(plan_pdf.is_valid)
        # DWG is 164 chars > 150 (240 - 90): fails with headroom message
        self.assertFalse(plan_dwg.is_valid)
        self.assertIn('reserved for DWG companions', plan_dwg.planned_files[0].problems[0])
        self.assertIn('90 chars reserved', plan_dwg.planned_files[0].problems[0])


    def test_root_counts_toward_path_budget(self):
        items = [{'row': {'id': 1, 'Sheet Number': 'A-101'}, 'format': 'pdf',
                  'name_template': 'x' * 100, 'folder': '02 PDF'}]
        self.assertTrue(plan_export_files(items, max_path_length=240).is_valid)
        plan = plan_export_files(items, max_path_length=240, root='D:/Issues/' + 'y' * 140)
        self.assertFalse(plan.is_valid)
        self.assertIn('Path length', plan.planned_files[0].problems[0])

if __name__ == '__main__':
    unittest.main()
