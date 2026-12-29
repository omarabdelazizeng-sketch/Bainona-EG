# -*- coding: utf-8 -*-
"""Unit and live integration tests for AutoCAD core console post-processing (P11).

Tests pure script generation, marker parsing, registry inspection (with fakes),
group scratch copy/atomic replace/rollback, and real execution against sample copy.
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

from bainona.autocad_post import (build_relative_paths_script, 
    find_autocad,
    parse_marker_file,
    build_cleanup_script,
    build_verify_script,
    run_core_console,
    process_group,
)


class TestScriptGeneration(unittest.TestCase):
    """Test AutoLISP script generation for core console."""

    def test_build_cleanup_script_viewports_only(self):
        script = build_cleanup_script('C:/temp/marker.txt', {'viewport_frames': True})
        self.assertIn('(setq f (open "C:/temp/marker.txt" "w"))', script)
        self.assertIn('G-ANNO-NPLT', script)
        self.assertIn('move-viewport-frames', script)
        self.assertIn('._CHPROP', script)
        self.assertIn('._QSAVE', script)
        self.assertIn('STATUS=DONE', script)
        self.assertIn('VIEWPORTS_MOVED=', script)
        self.assertNotIn('delete-outside', script)

    def test_build_cleanup_script_outside_tb_only(self):
        tb_rect = [0.0, 0.0, 1189.0, 841.0]
        script = build_cleanup_script('C:/temp/marker.txt', {
            'outside_titleblock': True,
            'title_block_rect': tb_rect
        })
        self.assertIn('delete-outside', script)
        self.assertIn('get-ent-bounds', script)
        self.assertIn('rx1 0.0 ry1 0.0 rx2 1189.0 ry2 841.0', script)
        self.assertIn('ENTITIES_DELETED=', script)
        self.assertIn('ENTITIES_KEPT=', script)
        self.assertIn('ENTITIES_UNDETERMINED=', script)
        self.assertNotIn('move-viewport-frames', script)

    def test_outside_tb_guards_units_cap_and_relative_paths(self):
        rect = [-348.0, -27.0, 841.0, 814.0]
        with_units = build_cleanup_script('C:/temp/m.txt', {
            'outside_titleblock': True, 'title_block_rect': rect, 'expected_insunits': 4})
        self.assertIn('(if (and 4 (/= (getvar "INSUNITS") 4))', with_units)
        self.assertIn('(> (* 10 (length cands)) len)', with_units)   # 10% safety cap
        self.assertIn('OUTSIDE_SKIPPED=', with_units)
        # Unknown units must not become LISP 0 (which is TRUE and would always skip).
        no_units = build_cleanup_script('C:/temp/m.txt', {
            'outside_titleblock': True, 'title_block_rect': rect})
        self.assertIn('(if (and nil ', no_units)
        # Staging-folder paths are always rewritten relative when AutoCAD runs.
        self.assertIn('._-XREF" "_PATH"', with_units)
        self.assertIn('ACAD_IMAGE_DICT', with_units)
        self.assertIn('PATHS_RELATIVE=', build_relative_paths_script('C:/temp/c.txt'))

    def test_build_cleanup_script_both(self):
        script = build_cleanup_script('C:/temp/marker.txt', {
            'viewport_frames': True,
            'outside_titleblock': True,
            'title_block_rect': [0.0, 0.0, 841.0, 594.0]
        })
        self.assertIn('move-viewport-frames', script)
        self.assertIn('delete-outside', script)
        self.assertIn('rx1 0.0 ry1 0.0 rx2 841.0 ry2 594.0', script)
        self.assertIn('QUIT', script)

    def test_build_verify_script(self):
        script = build_verify_script('C:/temp/ver_marker.txt')
        self.assertIn('ver_marker.txt', script)
        self.assertIn('REOPEN=OK', script)
        self.assertIn('QUIT', script)


class TestMarkerParsing(unittest.TestCase):
    """Test structured DONE marker file parsing."""

    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix='test_marker_')

    def tearDown(self):
        if os.path.isdir(self.test_dir):
            shutil.rmtree(self.test_dir)

    def test_parse_valid_marker(self):
        path = os.path.join(self.test_dir, 'marker.txt')
        with io.open(path, 'w', encoding='utf-8') as f:
            f.write(u"STATUS=DONE\n"
                    u"VIEWPORTS_MOVED=2\n"
                    u"ENTITIES_DELETED=9\n"
                    u"ENTITIES_KEPT=473\n"
                    u"ENTITIES_UNDETERMINED=81\n")
        data = parse_marker_file(path)
        self.assertEqual(data.get('status'), 'DONE')
        self.assertEqual(data.get('viewports_moved'), 2)
        self.assertEqual(data.get('entities_deleted'), 9)
        self.assertEqual(data.get('entities_kept'), 473)
        self.assertEqual(data.get('entities_undetermined'), 81)

    def test_parse_missing_marker(self):
        path = os.path.join(self.test_dir, 'non_existent.txt')
        data = parse_marker_file(path)
        self.assertEqual(data, {})

    def test_parse_malformed_marker(self):
        path = os.path.join(self.test_dir, 'malformed.txt')
        with io.open(path, 'w', encoding='utf-8') as f:
            f.write(u"\nInvalidLineWithoutEquals\nKEY=VALUE\n")
        data = parse_marker_file(path)
        self.assertEqual(data.get('key'), 'VALUE')


class TestFindAutocad(unittest.TestCase):
    """Test find_autocad registry scanning and manual override."""

    def test_manual_path_override_file(self):
        tmp_dir = tempfile.mkdtemp(prefix='fake_acad_')
        try:
            fake_acc = os.path.join(tmp_dir, 'accoreconsole.exe')
            with open(fake_acc, 'w') as f:
                f.write('fake')
            results = find_autocad(manual_path=fake_acc)
            self.assertTrue(len(results) >= 1)
            self.assertEqual(os.path.normcase(results[0]['path']), os.path.normcase(fake_acc))
        finally:
            shutil.rmtree(tmp_dir)

    def test_manual_path_override_dir(self):
        tmp_dir = tempfile.mkdtemp(prefix='fake_acad_dir_')
        try:
            fake_acc = os.path.join(tmp_dir, 'accoreconsole.exe')
            with open(fake_acc, 'w') as f:
                f.write('fake')
            results = find_autocad(manual_path=tmp_dir)
            self.assertTrue(len(results) >= 1)
            self.assertEqual(os.path.normcase(results[0]['path']), os.path.normcase(fake_acc))
        finally:
            shutil.rmtree(tmp_dir)

    def test_manual_path_invalid_ignored(self):
        results = find_autocad(manual_path=r'C:\NonExistentDirectory\FakePath')
        # Does not add invalid path
        for r in results:
            self.assertNotEqual(r['path'], r'C:\NonExistentDirectory\FakePath')


class TestProcessGroupHarness(unittest.TestCase):
    """Test group copy, scratch execution, atomic replacement, and rollback protection."""

    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix='ss_group_test_')
        self.primary_dwg = os.path.join(self.test_dir, 'Sheet_A101.dwg')
        self.xref_dwg = os.path.join(self.test_dir, 'Sheet_A101-Floor Plan.dwg')
        self.pcp_file = os.path.join(self.test_dir, 'Sheet_A101.pcp')

        with open(self.primary_dwg, 'wb') as f:
            f.write(b"ORIGINAL_PRIMARY_CONTENT")
        with open(self.xref_dwg, 'wb') as f:
            f.write(b"ORIGINAL_XREF_CONTENT")
        with open(self.pcp_file, 'wb') as f:
            f.write(b"ORIGINAL_PCP_CONTENT")

        self.fake_acc = os.path.join(self.test_dir, 'accoreconsole.exe')
        with open(self.fake_acc, 'w') as f:
            f.write('fake_acc')

    def tearDown(self):
        if os.path.isdir(self.test_dir):
            shutil.rmtree(self.test_dir)

    def test_process_group_noop_when_no_operations(self):
        res = process_group(
            primary_dwg=self.primary_dwg,
            companions=[self.xref_dwg, self.pcp_file],
            operations={'viewport_frames': False, 'outside_titleblock': False},
            acc_path=self.fake_acc
        )
        self.assertTrue(res['ok'])
        self.assertEqual(res['operations'], {})
        # File unchanged
        with open(self.primary_dwg, 'rb') as f:
            self.assertEqual(f.read(), b"ORIGINAL_PRIMARY_CONTENT")

    def test_process_group_failure_leaves_originals_untouched(self):
        import bainona.autocad_post as post_mod
        orig_run = post_mod.run_core_console

        def mock_failing_run(*args, **kwargs):
            return {
                'ok': False,
                'exit_code': 1,
                'output': 'AutoCAD crash simulated',
                'seconds': 0.5,
                'marker_found': False,
                'marker_data': None,
                'reason': 'Simulated core console failure'
            }

        post_mod.run_core_console = mock_failing_run
        try:
            res = process_group(
                primary_dwg=self.primary_dwg,
                companions=[self.xref_dwg, self.pcp_file],
                operations={'viewport_frames': True},
                acc_path=self.fake_acc
            )
            self.assertFalse(res['ok'])
            self.assertIn('Simulated core console failure', res['reason'])
            # Verify original files remain 100% untouched
            with open(self.primary_dwg, 'rb') as f:
                self.assertEqual(f.read(), b"ORIGINAL_PRIMARY_CONTENT")
            with open(self.xref_dwg, 'rb') as f:
                self.assertEqual(f.read(), b"ORIGINAL_XREF_CONTENT")
            # No leftover .bak files
            for fn in os.listdir(self.test_dir):
                self.assertFalse(fn.endswith('.bak') or fn.endswith('.ss_bak'))
        finally:
            post_mod.run_core_console = orig_run

    def test_process_group_success_replaces_atomically(self):
        import bainona.autocad_post as post_mod
        orig_run = post_mod.run_core_console

        companion_runs = []

        def mock_successful_run(acc_path, dwg_path, script_text, timeout_s=120, should_cancel=None, marker_path=None):
            if 'companion paths only' in script_text:
                # View-xref pass: nothing absolute to fix in this fake file.
                companion_runs.append(os.path.basename(dwg_path))
                return {'ok': True, 'exit_code': 0, 'output': '', 'seconds': 0.5,
                        'marker_found': True, 'marker_data': {'status': 'DONE', 'paths_relative': 0},
                        'reason': None}
            # Modify the scratch copy as AutoCAD would
            with open(dwg_path, 'wb') as f:
                f.write(b"MODIFIED_BY_AUTOCAD")
            if marker_path:
                with open(marker_path, 'w') as mf:
                    mf.write("STATUS=DONE\nVIEWPORTS_MOVED=2\nENTITIES_DELETED=5\n")
            return {
                'ok': True,
                'exit_code': 0,
                'output': 'Success',
                'seconds': 1.2,
                'marker_found': True,
                'marker_data': {'status': 'DONE', 'viewports_moved': 2, 'entities_deleted': 5},
                'reason': None
            }

        post_mod.run_core_console = mock_successful_run
        try:
            res = process_group(
                primary_dwg=self.primary_dwg,
                companions=[self.xref_dwg, self.pcp_file],
                operations={'viewport_frames': True, 'outside_titleblock': True},
                acc_path=self.fake_acc
            )
            self.assertTrue(res['ok'])
            # Each companion DWG (not the .pcp) gets the relative-path pass.
            self.assertEqual(companion_runs, [os.path.basename(self.xref_dwg)])
            self.assertEqual(res['operations'].get('viewports_moved'), 2)
            self.assertEqual(res['operations'].get('entities_deleted'), 5)
            # Replaced with modified content
            with open(self.primary_dwg, 'rb') as f:
                self.assertEqual(f.read(), b"MODIFIED_BY_AUTOCAD")
            # Companions that were not changed remain original
            with open(self.xref_dwg, 'rb') as f:
                self.assertEqual(f.read(), b"ORIGINAL_XREF_CONTENT")
            # Cleaned up .bak files
            for fn in os.listdir(self.test_dir):
                self.assertFalse(fn.endswith('.ss_bak'))
        finally:
            post_mod.run_core_console = orig_run

    def test_process_group_missing_companion_does_not_shift_the_others(self):
        import bainona.autocad_post as post_mod
        orig_run = post_mod.run_core_console

        def mock_run(acc_path, dwg_path, script_text, timeout_s=120, should_cancel=None, marker_path=None):
            with open(dwg_path, 'ab') as f:
                f.write(b" CLEANED")
            return {'ok': True, 'exit_code': 0, 'output': '', 'seconds': 0.1, 'marker_found': True,
                    'marker_data': {'status': 'DONE', 'paths_relative': 1}, 'reason': None}

        post_mod.run_core_console = mock_run
        try:
            gone = os.path.join(self.test_dir, 'gone.dwg')
            res = process_group(primary_dwg=self.primary_dwg, companions=[gone, self.xref_dwg, self.pcp_file],
                                operations={'viewport_frames': True}, acc_path=self.fake_acc)
            self.assertTrue(res['ok'])
            self.assertFalse(os.path.exists(gone))
            with open(self.xref_dwg, 'rb') as f:
                self.assertEqual(f.read(), b"ORIGINAL_XREF_CONTENT CLEANED")
        finally:
            post_mod.run_core_console = orig_run


class TestRealAutoCADExecution(unittest.TestCase):
    """Real live execution against a copy of D:\\Dev\\SheetStudioTest\\dwg_sample."""

    REAL_ACC = r"C:\Program Files\Autodesk\AutoCAD 2027\accoreconsole.exe"
    SAMPLE_DIR = r"D:\Dev\SheetStudioTest\dwg_sample"

    def setUp(self):
        if not os.path.isfile(self.REAL_ACC):
            self.skipTest("AutoCAD core console not installed at {0}".format(self.REAL_ACC))
        if not os.path.isdir(self.SAMPLE_DIR):
            self.skipTest("Sample DWG folder not found at {0}".format(self.SAMPLE_DIR))

        # ALWAYS work on a temporary copy, NEVER modify sample in place
        self.temp_run_dir = tempfile.mkdtemp(prefix='ss_real_dwg_test_')
        for item in os.listdir(self.SAMPLE_DIR):
            s = os.path.join(self.SAMPLE_DIR, item)
            d = os.path.join(self.temp_run_dir, item)
            if os.path.isfile(s):
                shutil.copy2(s, d)

        self.primary_dwg = os.path.join(self.temp_run_dir, 'A-110 - GROUND FLOOR - ROOMS AREA (R).dwg')
        self.companions = [
            os.path.join(self.temp_run_dir, f) for f in os.listdir(self.temp_run_dir)
            if f != 'A-110 - GROUND FLOOR - ROOMS AREA (R).dwg'
        ]

    def tearDown(self):
        if hasattr(self, 'temp_run_dir') and os.path.isdir(self.temp_run_dir):
            shutil.rmtree(self.temp_run_dir, ignore_errors=True)

    def test_real_run_clean_viewports_and_outside_entities(self):
        """Run real AutoCAD core console on copied sample and verify results."""
        # 1. Modify a viewport to layer "0" in the copy first so we can assert the layer change
        prep_scr = os.path.join(self.temp_run_dir, 'prep_change_layer.scr')
        prep_lisp = (
            '(setq ss (ssget "X" \'((0 . "VIEWPORT") (67 . 1))))\n'
            '(setq i 0)\n'
            '(while (< i (sslength ss))\n'
            '  (setq ent (ssname ss i))\n'
            '  (setq ed (entget ent))\n'
            '  (if (/= (cdr (assoc 69 ed)) 1)\n'
            '    (command "._CHPROP" ent "" "_LA" "0" "")\n'
            '  )\n'
            '  (setq i (1+ i))\n'
            ')\n'
            '(command "._QSAVE")\n'
            'QUIT\n'
        )
        with open(prep_scr, 'w') as f:
            f.write(prep_lisp)

        import subprocess
        proc = subprocess.Popen([self.REAL_ACC, '/i', self.primary_dwg, '/s', prep_scr, '/l', 'en-US'],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0)

        # 2. Run process_group
        operations = {
            'viewport_frames': True,
            'outside_titleblock': True,
            # The REAL title-block rectangle Revit reports for this sheet (A-110):
            # the family extends left of the A0 sheet, so a guessed [0,0,1189,841]
            # deleted 9 entities that belong to the title block.
            'title_block_rect': [-348.0, -27.0, 841.0, 814.0],
            'expected_insunits': 4,
        }

        start_time = time.time()
        res = process_group(
            primary_dwg=self.primary_dwg,
            companions=self.companions,
            operations=operations,
            acc_path=self.REAL_ACC,
            timeout_s=60
        )
        elapsed = time.time() - start_time

        print("\nReal AutoCAD test elapsed time: {0:.2f}s".format(elapsed))
        print("Real AutoCAD result: {0}".format(res))

        self.assertTrue(res['ok'], "process_group failed: {0}".format(res.get('reason')))
        ops = res.get('operations', {})
        self.assertEqual(ops.get('status'), 'DONE')
        self.assertTrue(ops.get('viewports_moved', 0) >= 1)
        # Everything on this sheet lies inside its title block: nothing may go.
        self.assertEqual(ops.get('entities_deleted', 0), 0)
        # 2 xrefs + 4 images pointed into the deleted staging folder.
        self.assertTrue(ops.get('paths_relative', 0) >= 6)

        # 3. Assert viewport layer change and layer non-plot state by re-reading with a second script
        verify_scr = os.path.join(self.temp_run_dir, 'verify_layers.scr')
        verify_out = os.path.join(self.temp_run_dir, 'verify_layers.txt').replace('\\', '/')
        verify_lisp = (
            '(setq f (open "{out}" "w"))\n'
            '; Check layer G-ANNO-NPLT\n'
            '(setq en (tblobjname "LAYER" "G-ANNO-NPLT"))\n'
            '(if en\n'
            '  (progn\n'
            '    (setq ed (entget en))\n'
            '    (write-line (strcat "COLOR=" (itoa (cdr (assoc 62 ed)))) f)\n'
            '    (write-line (strcat "PLOT=" (itoa (cdr (assoc 290 ed)))) f)\n'
            '  )\n'
            ')\n'
            '; Check all non-1 viewports\n'
            '(setq ss (ssget "X" \'((0 . "VIEWPORT") (67 . 1))))\n'
            '(setq i 0)\n'
            '(while (< i (sslength ss))\n'
            '  (setq ent (ssname ss i))\n'
            '  (setq ed (entget ent))\n'
            '  (setq vpid (cdr (assoc 69 ed)))\n'
            '  (if (/= vpid 1)\n'
            '    (write-line (strcat "VP_" (itoa vpid) "_LAYER=" (cdr (assoc 8 ed))) f)\n'
            '  )\n'
            '  (setq i (1+ i))\n'
            ')\n'
            '(close f)\n'
            'QUIT\n'
        ).format(out=verify_out)

        with open(verify_scr, 'w') as f:
            f.write(verify_lisp)

        proc = subprocess.Popen([self.REAL_ACC, '/i', self.primary_dwg, '/s', verify_scr, '/l', 'en-US'],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0)

        with open(verify_out, 'r') as f:
            lines = [l.strip() for l in f if l.strip()]

        v_dict = dict(l.split('=', 1) for l in lines if '=' in l)
        print("Verification script output: {0}".format(v_dict))

        # Assert G-ANNO-NPLT is Plot=0 and Color < 0 (turned Off)
        self.assertEqual(v_dict.get('PLOT'), '0')
        self.assertTrue(int(v_dict.get('COLOR', 0)) < 0)

        # Assert every non-1 viewport is on G-ANNO-NPLT
        for k, v in v_dict.items():
            if k.startswith('VP_') and k.endswith('_LAYER'):
                self.assertEqual(v, 'G-ANNO-NPLT')


if __name__ == '__main__':
    unittest.main()
