#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests for sheet_export.py (CPython 3 / IronPython 2.7)."""
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.export_model import (
    ExportJob,
    load_manifest,
    STATE_PLANNED,
    STATE_EXPORTED,
    STATE_FAILED,
    STATE_SKIPPED,
)
from bainona.path_planner import (
    POLICY_OVERWRITE,
    POLICY_SKIP,
    POLICY_SUFFIX,
)
from bainona import sheet_export  # noqa: E402
from bainona.sheet_export import (
    run_export,
    longest_companion_path,
    ExportFatalError,
    RevitExportAdapter,
    list_dwg_setups,
)


class FakeAdapter(object):
    """Simulated adapter for offline testing of run_export."""

    def __init__(self, behavior_map=None, expected_companions_map=None):
        self.behavior_map = dict(behavior_map or {})
        self.expected_companions_map = dict(expected_companions_map or {})
        self.call_history = []
        self.staging_dirs = []

    def expected_companions(self, job):
        if job.primary_stem in self.expected_companions_map:
            return self.expected_companions_map[job.primary_stem]
        return 0

    def export(self, job, staging_dir):
        self.staging_dirs.append(staging_dir)
        self.call_history.append((job.job_id, job.primary_stem, job.format))

        if job.primary_stem in self.behavior_map:
            action = self.behavior_map[job.primary_stem]
            if isinstance(action, type) and issubclass(action, Exception):
                raise action("Simulated exception for {0}".format(job.primary_stem))
            if isinstance(action, Exception):
                raise action
            if callable(action):
                return action(job, staging_dir)

        if not os.path.exists(staging_dir):
            os.makedirs(staging_dir)

        if job.format == 'pdf':
            out_path = os.path.join(staging_dir, job.primary_stem + '.pdf')
            with open(out_path, 'wb') as fp:
                fp.write(b"%PDF-1.4 fake pdf data")
            return [out_path]

        elif job.format == 'dwg':
            # Writes 1 primary DWG and 2 xref companion DWGs
            p_primary = os.path.join(staging_dir, job.primary_stem + '.dwg')
            with open(p_primary, 'wb') as fp:
                fp.write(b"DWG PRIMARY HEADER")
            p_comp1 = os.path.join(staging_dir, job.primary_stem + '-Detail 1.dwg')
            with open(p_comp1, 'wb') as fp:
                fp.write(b"DWG COMPANION 1")
            p_comp2 = os.path.join(staging_dir, job.primary_stem + '-Detail 2.dwg')
            with open(p_comp2, 'wb') as fp:
                fp.write(b"DWG COMPANION 2")
            return [p_primary, p_comp1, p_comp2]

        else:
            out_path = os.path.join(staging_dir, job.primary_stem + '.' + job.format)
            with open(out_path, 'wb') as fp:
                fp.write(b"GENERIC EXPORT")
            return [out_path]


class SheetExportRunnerTests(unittest.TestCase):
    def setUp(self):
        self.test_root = tempfile.mkdtemp(prefix='bainona_export_test_')

    def tearDown(self):
        if os.path.exists(self.test_root):
            shutil.rmtree(self.test_root, ignore_errors=True)

    def test_happy_path_moves_files_to_right_folders(self):
        adapter = FakeAdapter()
        jobs = [
            ExportJob('pdf', [101], 'A-101', target_folder='01 PDF/Arch'),
            ExportJob('pdf', [102], 'A-102', target_folder='01 PDF/Arch'),
            ExportJob('pdf', [103], 'S-101', target_folder='01 PDF/Struct'),
        ]

        manifest = run_export(jobs, self.test_root, adapter)

        self.assertEqual(len(adapter.call_history), 3)
        self.assertEqual(manifest['states'][STATE_EXPORTED], 3)
        self.assertEqual(manifest['states'][STATE_FAILED], 0)
        self.assertEqual(manifest['states'][STATE_SKIPPED], 0)

        # Verify files were moved to final destinations
        p1 = os.path.join(self.test_root, '01 PDF', 'Arch', 'A-101.pdf')
        p2 = os.path.join(self.test_root, '01 PDF', 'Arch', 'A-102.pdf')
        p3 = os.path.join(self.test_root, '01 PDF', 'Struct', 'S-101.pdf')
        self.assertTrue(os.path.exists(p1))
        self.assertTrue(os.path.exists(p2))
        self.assertTrue(os.path.exists(p3))

        # Staging directory must be cleaned up
        staging_root = os.path.join(self.test_root, '.bainona_staging')
        self.assertFalse(os.path.exists(staging_root))
        stg_dirs = [d for d in os.listdir(self.test_root) if d.startswith('~stg-')]
        self.assertEqual(stg_dirs, [])

    def test_unsafe_stem_is_exported_under_sanitised_name(self):
        adapter = FakeAdapter()
        jobs = [ExportJob('pdf', [101], 'A-101: PLAN / LEVEL 1', target_folder='02 PDF')]
        manifest = run_export(jobs, self.test_root, adapter)
        self.assertEqual(manifest['states'][STATE_EXPORTED], 1)
        exported_stem = adapter.call_history[0][1]
        self.assertNotIn(':', exported_stem)
        self.assertNotIn('/', exported_stem)
        self.assertTrue(os.path.exists(os.path.join(self.test_root, '02 PDF', exported_stem + '.pdf')))

    def test_dwg_companions_recorded_and_moved(self):
        adapter = FakeAdapter()
        jobs = [
            ExportJob('dwg', [201], 'A-201', target_folder='DWG'),
        ]

        manifest = run_export(jobs, self.test_root, adapter)

        self.assertEqual(len(manifest['files']), 3)
        primaries = [f for f in manifest['files'] if f['is_primary']]
        companions = [f for f in manifest['files'] if not f['is_primary']]

        self.assertEqual(len(primaries), 1)
        self.assertEqual(len(companions), 2)
        self.assertEqual(primaries[0]['stem'], 'A-201')
        self.assertEqual(primaries[0]['filename'], 'A-201.dwg')
        self.assertEqual(primaries[0]['state'], STATE_EXPORTED)
        self.assertGreater(primaries[0]['size_bytes'], 0)
        self.assertIn('duration_s', primaries[0])

        for c in companions:
            self.assertEqual(c['job_id'], jobs[0].job_id)
            self.assertEqual(c['state'], STATE_EXPORTED)
            self.assertGreater(c['size_bytes'], 0)
            self.assertIn('duration_s', c)

        # Check all 3 files landed in the DWG folder
        self.assertTrue(os.path.exists(os.path.join(self.test_root, 'DWG', 'A-201.dwg')))
        self.assertTrue(os.path.exists(os.path.join(self.test_root, 'DWG', 'A-201-Detail 1.dwg')))
        self.assertTrue(os.path.exists(os.path.join(self.test_root, 'DWG', 'A-201-Detail 2.dwg')))

    def test_existing_file_policy_overwrite(self):
        dest_dir = os.path.join(self.test_root, 'PDF')
        os.makedirs(dest_dir)
        target_path = os.path.join(dest_dir, 'A-101.pdf')
        with open(target_path, 'wb') as fp:
            fp.write(b"OLD CONTENT BEFORE EXPORT")

        adapter = FakeAdapter()
        jobs = [ExportJob('pdf', [101], 'A-101', target_folder='PDF')]

        manifest = run_export(jobs, self.test_root, adapter, existing_policy=POLICY_OVERWRITE)

        self.assertEqual(manifest['states'][STATE_EXPORTED], 1)
        with open(target_path, 'rb') as fp:
            content = fp.read()
        self.assertIn(b"%PDF-1.4", content)
        self.assertNotIn(b"OLD CONTENT", content)

    def test_existing_file_policy_skip(self):
        dest_dir = os.path.join(self.test_root, 'PDF')
        os.makedirs(dest_dir)
        target_path = os.path.join(dest_dir, 'A-101.pdf')
        with open(target_path, 'wb') as fp:
            fp.write(b"ORIGINAL PRECIOUS CONTENT")

        adapter = FakeAdapter()
        jobs = [ExportJob('pdf', [101], 'A-101', target_folder='PDF')]

        manifest = run_export(jobs, self.test_root, adapter, existing_policy=POLICY_SKIP)

        self.assertEqual(manifest['states'][STATE_SKIPPED], 1)
        with open(target_path, 'rb') as fp:
            content = fp.read()
        self.assertEqual(content, b"ORIGINAL PRECIOUS CONTENT")
        self.assertIn('skipped by policy', manifest['files'][0]['reason'])

    def test_existing_file_policy_suffix(self):
        dest_dir = os.path.join(self.test_root, 'PDF')
        os.makedirs(dest_dir)
        # Pre-create A-101.pdf and A-101 (2).pdf
        with open(os.path.join(dest_dir, 'A-101.pdf'), 'wb') as fp:
            fp.write(b"FILE 1")
        with open(os.path.join(dest_dir, 'A-101 (2).pdf'), 'wb') as fp:
            fp.write(b"FILE 2")

        adapter = FakeAdapter()
        jobs = [ExportJob('pdf', [101], 'A-101', target_folder='PDF')]

        manifest = run_export(jobs, self.test_root, adapter, existing_policy=POLICY_SUFFIX)

        self.assertEqual(manifest['states'][STATE_EXPORTED], 1)
        f_rec = manifest['files'][0]
        self.assertEqual(f_rec['stem'], 'A-101 (3)')
        self.assertEqual(f_rec['filename'], 'A-101 (3).pdf')
        self.assertTrue(os.path.exists(os.path.join(dest_dir, 'A-101 (3).pdf')))

    def test_primary_suffix_reserves_original_companion_name(self):
        adapter = FakeAdapter()
        dest_dir = os.path.join(self.test_root, 'DWG')
        os.makedirs(dest_dir)

        # Define custom adapter behavior that writes duplicate filenames in companion
        def custom_export(job, staging_dir):
            p1 = os.path.join(staging_dir, 'A-101.dwg')
            p2 = os.path.join(staging_dir, 'A-101 (2).dwg')
            with open(p1, 'wb') as fp:
                fp.write(b"PRIMARY")
            with open(p2, 'wb') as fp:
                fp.write(b"COMPANION")
            return [p1, p2]

        adapter.behavior_map['A-101'] = custom_export
        jobs = [ExportJob('dwg', [101], 'A-101', target_folder='DWG')]

        # Pre-populate A-101.dwg so p1 suffixes to A-101 (2).dwg
        with open(os.path.join(dest_dir, 'A-101.dwg'), 'wb') as fp:
            fp.write(b"PRE EXISTING")

        manifest = run_export(jobs, self.test_root, adapter, existing_policy=POLICY_SUFFIX)

        # The primary skips (2), reserved by the companion embedded in its DWG.
        files = manifest['files']
        self.assertEqual(len(files), 2)
        filenames = [f['filename'] for f in files]
        self.assertEqual(set(filenames), {'A-101 (3).dwg', 'A-101 (2).dwg'})
        companion = next(f for f in files if not f['is_primary'])
        self.assertEqual(companion['filename'], 'A-101 (2).dwg')

    def _shared_companion_run(self, contents, policy=POLICY_OVERWRITE):
        adapter = FakeAdapter()
        def export(job, staging_dir):
            paths = [os.path.join(staging_dir, job.primary_stem + '.dwg'),
                     os.path.join(staging_dir, 'shared-image.png')]
            for path, content in zip(paths, [b'PRIMARY', contents[job.primary_stem]]):
                with open(path, 'wb') as stream:
                    stream.write(content)
            return paths
        adapter.behavior_map = dict((stem, export) for stem in contents)
        jobs = [ExportJob('dwg', [i + 1], stem, 'DWG') for i, stem in enumerate(sorted(contents))]
        return run_export(jobs, self.test_root, adapter, existing_policy=policy)

    def test_identical_companions_share_original_path_for_every_policy(self):
        for policy in (POLICY_OVERWRITE, POLICY_SKIP, POLICY_SUFFIX):
            with self.subTest(policy=policy):
                destination = os.path.join(self.test_root, 'DWG')
                if os.path.isdir(destination):
                    shutil.rmtree(destination)
                manifest = self._shared_companion_run({'A-1': b'RASTER', 'A-2': b'RASTER'}, policy)
                companions = [r for r in manifest['files'] if not r['is_primary']]
                self.assertEqual([r['filename'] for r in companions], ['shared-image.png'] * 2)
                self.assertTrue(all(r['state'] == STATE_EXPORTED for r in companions))
                self.assertEqual(companions[1]['reason'], 'shared with A-1')
                self.assertEqual(companions[1]['size_bytes'], 6)
                self.assertEqual(sorted(os.listdir(destination)), ['A-1.dwg', 'A-2.dwg', 'shared-image.png'])

    def test_different_companions_with_same_name_keep_the_first_and_fail_the_second(self):
        # Replacing would leave job A-1's DWG pointing at A-2's image (audit A-01).
        for content in (b'OTHER!', b'LONGER RASTER'):
            with self.subTest(content=content):
                manifest = self._shared_companion_run({'A-1': b'RASTER', 'A-2': content})
                companions = [r for r in manifest['files'] if not r['is_primary']]
                self.assertEqual(companions[1]['filename'], 'shared-image.png')
                self.assertEqual(companions[1]['state'], STATE_FAILED)
                self.assertIn('name collides with shared-image.png', companions[1]['reason'])
                with open(os.path.join(self.test_root, 'DWG', 'shared-image.png'), 'rb') as stream:
                    self.assertEqual(stream.read(), b'RASTER')

    def test_old_companion_is_skipped_without_suffix_under_suffix_policy(self):
        folder = os.path.join(self.test_root, 'DWG')
        os.makedirs(folder)
        with open(os.path.join(folder, 'shared-image.png'), 'wb') as stream:
            stream.write(b'OLDER RUN')
        manifest = self._shared_companion_run({'A-1': b'NEW RASTER'}, POLICY_SUFFIX)
        companion = next(r for r in manifest['files'] if not r['is_primary'])
        self.assertEqual((companion['filename'], companion['state']), ('shared-image.png', STATE_SKIPPED))
        with open(os.path.join(folder, 'shared-image.png'), 'rb') as stream:
            self.assertEqual(stream.read(), b'OLDER RUN')

    def test_braces_in_a_view_name_are_not_read_as_tokens(self):
        # Revit's default 3D view is "{3D}"; the run-time pre-flight re-rendered the finished
        # stem as a template and failed with "Unknown token {3D}" (seen live on an IFC export).
        manifest = run_export([ExportJob('pdf', [7], 'ThreeD - {3D}')], self.test_root, FakeAdapter({}))
        self.assertEqual(manifest['states'][STATE_EXPORTED], 1)
        self.assertEqual(manifest['states'][STATE_FAILED], 0)
        self.assertTrue(os.path.exists(os.path.join(self.test_root, 'ThreeD - {3D}.pdf')))

    def _with_locked_file(self, locked_name, run):
        """Refuse to replace one file, as Windows does while it is open elsewhere."""
        import bainona.sheet_export as module
        original = module._safe_move

        def move(src, dst):
            if os.path.basename(dst) == locked_name:
                raise OSError(13, 'in use')
            return original(src, dst)
        module._safe_move = move
        try:
            return run()
        finally:
            module._safe_move = original

    def test_one_file_open_elsewhere_costs_only_that_file(self):
        old = os.path.join(self.test_root, 'A-101.pdf')
        with open(old, 'wb') as stream:
            stream.write(b'OPEN IN A VIEWER')
        jobs = [ExportJob('pdf', [101], 'A-101'), ExportJob('pdf', [102], 'A-102')]
        manifest = self._with_locked_file(
            'A-101.pdf', lambda: run_export(jobs, self.test_root, FakeAdapter()))
        self.assertEqual([f['state'] for f in manifest['files']], [STATE_FAILED, STATE_EXPORTED])
        self.assertIn('open in another program', manifest['files'][0]['reason'])
        with open(old, 'rb') as stream:
            self.assertEqual(stream.read(), b'OPEN IN A VIEWER')
        self.assertFalse([name for name in os.listdir(self.test_root) if name.startswith('~stg-')])

    def test_locked_dwg_does_not_mix_new_xrefs_with_the_old_sheet(self):
        manifest = self._with_locked_file(
            'A-101.dwg', lambda: run_export([ExportJob('dwg', [101], 'A-101')], self.test_root, FakeAdapter()))
        self.assertEqual([f['state'] for f in manifest['files']], [STATE_FAILED, STATE_SKIPPED, STATE_SKIPPED])
        self.assertFalse([name for name in os.listdir(self.test_root) if name.lower().endswith('.dwg')])

    def test_skip_existing_dwg_adds_no_new_xrefs(self):
        with open(os.path.join(self.test_root, 'A-101.dwg'), 'wb') as stream:
            stream.write(b'OLD')
        manifest = run_export([ExportJob('dwg', [101], 'A-101')], self.test_root, FakeAdapter(),
                              existing_policy=POLICY_SKIP)
        self.assertEqual(manifest['states'][STATE_SKIPPED], 3)
        self.assertEqual([n for n in os.listdir(self.test_root) if n.lower().endswith('.dwg')], ['A-101.dwg'])

    def test_failure_in_job_2_of_3_does_not_stop_job_3(self):
        adapter = FakeAdapter({
            'A-102': RuntimeError("Network timeout exporting A-102"),
        })
        jobs = [
            ExportJob('pdf', [101], 'A-101'),
            ExportJob('pdf', [102], 'A-102'),
            ExportJob('pdf', [103], 'A-103'),
        ]

        manifest = run_export(jobs, self.test_root, adapter)

        self.assertEqual(manifest['states'][STATE_EXPORTED], 2)
        self.assertEqual(manifest['states'][STATE_FAILED], 1)
        self.assertEqual(manifest['states'][STATE_SKIPPED], 0)

        # Verify job 1 and 3 files exist
        self.assertTrue(os.path.exists(os.path.join(self.test_root, 'A-101.pdf')))
        self.assertFalse(os.path.exists(os.path.join(self.test_root, 'A-102.pdf')))
        self.assertTrue(os.path.exists(os.path.join(self.test_root, 'A-103.pdf')))

        # File 2 marked failed with reason
        f2 = [f for f in manifest['files'] if f['stem'] == 'A-102'][0]
        self.assertEqual(f2['state'], STATE_FAILED)
        self.assertIn("Network timeout", f2['reason'])

    def test_export_fatal_error_stops_batch(self):
        adapter = FakeAdapter({
            'A-102': ExportFatalError("Document has an open transaction (doc.IsModifiable is True)"),
        })
        jobs = [
            ExportJob('pdf', [101], 'A-101'),
            ExportJob('pdf', [102], 'A-102'),
            ExportJob('pdf', [103], 'A-103'),
        ]

        manifest = run_export(jobs, self.test_root, adapter)

        self.assertEqual(manifest['states'][STATE_EXPORTED], 1)
        self.assertEqual(manifest['states'][STATE_FAILED], 1)
        self.assertEqual(manifest['states'][STATE_SKIPPED], 1)

        # Adapter was called for job 1 and 2, but NOT for job 3
        stems_called = [c[1] for c in adapter.call_history]
        self.assertEqual(stems_called, ['A-101', 'A-102'])

        f3 = [f for f in manifest['files'] if f['stem'] == 'A-103'][0]
        self.assertEqual(f3['state'], STATE_SKIPPED)
        self.assertIn("open transaction", f3['reason'])

    def test_cancel_after_job_1(self):
        calls = []

        def cancel_check():
            # Cancel after job 1 has completed
            return len(calls) >= 1

        adapter = FakeAdapter()
        jobs = [
            ExportJob('pdf', [101], 'A-101'),
            ExportJob('pdf', [102], 'A-102'),
            ExportJob('pdf', [103], 'A-103'),
        ]

        def on_prog(ev):
            if ev['state'] == STATE_EXPORTED:
                calls.append(ev['stem'])

        manifest = run_export(jobs, self.test_root, adapter,
                              should_cancel=cancel_check, on_progress=on_prog)

        self.assertEqual(manifest['states'][STATE_EXPORTED], 1)
        self.assertEqual(manifest['states'][STATE_SKIPPED], 2)
        self.assertEqual(len(adapter.call_history), 1)

        for f in manifest['files']:
            if f['stem'] in ('A-102', 'A-103'):
                self.assertEqual(f['state'], STATE_SKIPPED)
                self.assertEqual(f['reason'], 'Cancelled by user')

    def test_refusal_when_plan_has_collision(self):
        adapter = FakeAdapter()
        # Two jobs targeting the same path in the same folder with same format
        jobs = [
            ExportJob('pdf', [101], 'A-101', target_folder='PDF'),
            ExportJob('pdf', [102], 'A-101', target_folder='PDF'),
        ]

        manifest = run_export(jobs, self.test_root, adapter)

        self.assertEqual(len(adapter.call_history), 0, "Adapter must not be called on collision")
        self.assertGreater(len(manifest['errors']), 0)
        self.assertTrue(any('collision' in err.lower() for err in manifest['errors']))
        # Nothing exported
        self.assertFalse(os.path.exists(os.path.join(self.test_root, 'PDF', 'A-101.pdf')))

    def test_manifest_saved_after_each_job_and_reloadable(self):
        custom_manifest_path = os.path.join(self.test_root, 'manifests', 'run_output.json')
        adapter = FakeAdapter()
        jobs = [
            ExportJob('pdf', [101], 'A-101'),
            ExportJob('pdf', [102], 'A-102'),
        ]

        manifest = run_export(jobs, self.test_root, adapter, manifest_path=custom_manifest_path)

        self.assertTrue(os.path.exists(custom_manifest_path))
        reloaded = load_manifest(custom_manifest_path)

        self.assertEqual(reloaded['run_id'], manifest['run_id'])
        self.assertEqual(reloaded['states'][STATE_EXPORTED], 2)
        self.assertEqual(len(reloaded['files']), 2)

    def test_staging_folder_removed(self):
        adapter = FakeAdapter()
        jobs = [ExportJob('pdf', [101], 'A-101')]

        run_export(jobs, self.test_root, adapter)

        self.assertFalse(os.path.exists(os.path.join(self.test_root, '.bainona_staging')))
        stg_dirs = [d for d in os.listdir(self.test_root) if d.startswith('~stg-')]
        self.assertEqual(stg_dirs, [])

    def test_arabic_file_names(self):
        adapter = FakeAdapter()
        arabic_stem = u'مخطط-الموقع_العام-01'
        jobs = [
            ExportJob('pdf', [301], arabic_stem, target_folder=u'مخططات'),
        ]

        manifest = run_export(jobs, self.test_root, adapter)

        self.assertEqual(manifest['states'][STATE_EXPORTED], 1)
        target_path = os.path.join(self.test_root, u'مخططات', arabic_stem + u'.pdf')
        self.assertTrue(os.path.exists(target_path))

        f_rec = manifest['files'][0]
        self.assertEqual(f_rec['stem'], arabic_stem)
        self.assertTrue(f_rec['relative_path'].startswith(u'مخططات/'))

    def test_progress_events_count_and_eta_present(self):
        events = []

        def on_prog(ev):
            events.append(dict(ev))

        adapter = FakeAdapter()
        jobs = [
            ExportJob('pdf', [101], 'A-101'),
            ExportJob('pdf', [102], 'A-102'),
            ExportJob('pdf', [103], 'A-103'),
        ]

        run_export(jobs, self.test_root, adapter, on_progress=on_prog)

        # 3 jobs x 2 events (before and after) = 6 events
        self.assertEqual(len(events), 6)

        required_keys = {'index', 'total', 'job_id', 'stem', 'format', 'state', 'elapsed_s', 'eta_s', 'message'}
        for ev in events:
            self.assertTrue(required_keys.issubset(set(ev.keys())), "Missing keys in event: {0}".format(ev))
            self.assertIsInstance(ev['elapsed_s'], float)
            self.assertEqual(ev['total'], 3)

        # First event (before job 1): eta_s is None (no duration measured yet)
        self.assertIsNone(events[0]['eta_s'])
        # After job 1: eta_s must be a valid float
        self.assertIsInstance(events[1]['eta_s'], float)
        self.assertGreaterEqual(events[1]['eta_s'], 0.0)
        self.assertEqual(events[1]['size_bytes'], len(b'%PDF-1.4 fake pdf data'))
        self.assertGreaterEqual(events[1]['duration_s'], 0)

    def test_primary_vs_pcp_companion(self):
        # Primary is only the file where stem == primary_stem and ext == format_extension(job.format).
        # .pcp file (same stem, different ext) and xref dwgs must have is_primary=False.
        def custom_dwg_export(job, staging_dir):
            p_dwg = os.path.join(staging_dir, job.primary_stem + '.dwg')
            with open(p_dwg, 'wb') as fp:
                fp.write(b"DWG PRIMARY")
            p_pcp = os.path.join(staging_dir, job.primary_stem + '.pcp')
            with open(p_pcp, 'wb') as fp:
                fp.write(b"PCP COMPANION")
            p_xref = os.path.join(staging_dir, job.primary_stem + '-Detail.dwg')
            with open(p_xref, 'wb') as fp:
                fp.write(b"XREF COMPANION")
            return [p_dwg, p_pcp, p_xref]

        adapter = FakeAdapter({'A-301': custom_dwg_export})
        jobs = [ExportJob('dwg', [301], 'A-301', target_folder='DWG')]

        manifest = run_export(jobs, self.test_root, adapter)

        self.assertEqual(len(manifest['files']), 3)
        primaries = [f for f in manifest['files'] if f['is_primary']]
        companions = [f for f in manifest['files'] if not f['is_primary']]

        self.assertEqual(len(primaries), 1)
        self.assertEqual(primaries[0]['filename'], 'A-301.dwg')
        self.assertEqual(primaries[0]['state'], STATE_EXPORTED)
        self.assertTrue(primaries[0]['is_primary'])

        self.assertEqual(len(companions), 2)
        comp_filenames = sorted([f['filename'] for f in companions])
        self.assertEqual(comp_filenames, ['A-301-Detail.dwg', 'A-301.pcp'])

        pcp_file = [f for f in companions if f['filename'] == 'A-301.pcp'][0]
        self.assertFalse(pcp_file['is_primary'])

    def test_missing_xref_fails_primary_and_keeps_files(self):
        # Fake adapter expects 2 xref companions, but writes only 1
        def custom_export(job, staging_dir):
            p_dwg = os.path.join(staging_dir, job.primary_stem + '.dwg')
            with open(p_dwg, 'wb') as fp:
                fp.write(b"DWG PRIMARY")
            p_comp1 = os.path.join(staging_dir, job.primary_stem + '-Detail 1.dwg')
            with open(p_comp1, 'wb') as fp:
                fp.write(b"XREF 1")
            return [p_dwg, p_comp1]

        adapter = FakeAdapter(
            behavior_map={'A-401': custom_export},
            expected_companions_map={'A-401': 2}
        )
        jobs = [ExportJob('dwg', [401], 'A-401', target_folder='DWG')]

        manifest = run_export(jobs, self.test_root, adapter)

        primaries = [f for f in manifest['files'] if f['is_primary']]
        self.assertEqual(len(primaries), 1)
        # Primary record is marked FAILED
        self.assertEqual(primaries[0]['state'], STATE_FAILED)
        self.assertEqual(primaries[0]['reason'], "1 of 2 xref files were not written (path too long or file in use)")

        # Files on disk are KEPT in the target folder
        target_primary = os.path.join(self.test_root, 'DWG', 'A-401.dwg')
        target_xref = os.path.join(self.test_root, 'DWG', 'A-401-Detail 1.dwg')
        self.assertTrue(os.path.exists(target_primary))
        self.assertTrue(os.path.exists(target_xref))

        # Overall manifest counts reflect the failure
        self.assertEqual(manifest['states'][STATE_FAILED], 1)
        self.assertEqual(manifest['states'][STATE_EXPORTED], 1)

    def test_staging_folder_name_is_short(self):
        adapter = FakeAdapter()
        jobs = [ExportJob('pdf', [101], 'A-101')]

        run_export(jobs, self.test_root, adapter)

        self.assertEqual(len(adapter.staging_dirs), 1)
        stg_dir = adapter.staging_dirs[0]
        stg_name = os.path.basename(stg_dir)
        # Short folder ~stg-<first 6 hex of attempt id> (e.g. ~stg-1a2b3c)
        self.assertTrue(stg_name.startswith('~stg-'))
        self.assertEqual(len(stg_name), 11)

        # Must not create .bainona_staging
        self.assertFalse(os.path.exists(os.path.join(self.test_root, '.bainona_staging')))
        # And staging folder must be cleaned up
        self.assertFalse(os.path.exists(stg_dir))

    def test_notes_only_on_primary(self):
        adapter = FakeAdapter()
        job = ExportJob('dwg', [201], 'A-201', target_folder='DWG')
        job.options['file_note'] = "No DWG setup specified; fell back to default DWGExportOptions."

        manifest = run_export([job], self.test_root, adapter)

        primaries = [f for f in manifest['files'] if f['is_primary']]
        companions = [f for f in manifest['files'] if not f['is_primary']]

        self.assertEqual(len(primaries), 1)
        self.assertEqual(primaries[0]['reason'], "No DWG setup specified; fell back to default DWGExportOptions.")

        self.assertGreater(len(companions), 0)
        for c in companions:
            self.assertIsNone(c['reason'], "Companion file must not carry adapter note")

    def test_longest_companion_path_helper(self):
        # Empty labels returns 0
        self.assertEqual(longest_companion_path("C:/Staging", "Stem", []), 0)

        # Calculates len(dir) + 1 + len(stem) + 1 + max(len(label)) + 4
        staging = "C:/Issues/~stg-123456"
        stem = "A-101"
        labels = [
            "Floor Plan - Level 1",  # 20 chars
            "Area Plan (Gross Building) - 01 - Ground Floor Level Plan",  # 56 chars
        ]
        expected_len = len("C:/Issues/~stg-123456") + 1 + len("A-101") + 1 + max(len(l) for l in labels) + 4
        self.assertEqual(longest_companion_path(staging, stem, labels), expected_len)

        # Handles trailing slashes gracefully
        self.assertEqual(longest_companion_path(staging + "/", stem, labels), expected_len)
        self.assertEqual(longest_companion_path(staging + "\\", stem, labels), expected_len)

        # Pre-check error message format when exceeding 259 chars
        long_staging = "C:/" + "x" * 200
        longest = longest_companion_path(long_staging, stem, labels)
        self.assertGreater(longest, 259)
        expected_msg = (
            "Xref file names would exceed the Windows 260-character path limit "
            "(longest {0} chars). Use a shorter output folder or turn off "
            "'Export views on sheets as xrefs'.".format(longest)
        )
        self.assertIn("Windows 260-character path limit", expected_msg)
        self.assertIn("longest {0} chars".format(longest), expected_msg)


class StagingCleanupTests(unittest.TestCase):
    """The ~stg-xxxxxx folder must never survive run_export (T2)."""

    def setUp(self):
        self.test_root = tempfile.mkdtemp(prefix='bainona_staging_test_')

    def tearDown(self):
        shutil.rmtree(self.test_root, ignore_errors=True)

    def _stg(self):
        return [d for d in os.listdir(self.test_root) if d.startswith('~stg-')]

    def _jobs(self):
        return [ExportJob('pdf', [101], 'A-101', target_folder='PDF'),
                ExportJob('pdf', [102], 'A-102', target_folder='PDF')]

    def test_gone_after_success(self):
        run_export(self._jobs(), self.test_root, FakeAdapter())
        self.assertEqual(self._stg(), [])

    def test_gone_after_failing_adapter(self):
        adapter = FakeAdapter({'A-101': RuntimeError})
        manifest = run_export(self._jobs(), self.test_root, adapter)
        self.assertEqual(manifest['states'][STATE_FAILED], 1)
        self.assertEqual(self._stg(), [])

    def test_gone_after_fatal_error(self):
        adapter = FakeAdapter({'A-101': ExportFatalError('document is modifiable')})
        run_export(self._jobs(), self.test_root, adapter)
        self.assertEqual(self._stg(), [])

    def test_gone_after_cancel(self):
        run_export(self._jobs(), self.test_root, FakeAdapter(), should_cancel=lambda: True)
        self.assertEqual(self._stg(), [])

    def test_gone_when_adapter_leaves_a_read_only_file(self):
        import stat

        def leave_read_only(job, staging_dir):
            leftover = os.path.join(staging_dir, 'leftover.tmp')
            with open(leftover, 'w') as stream:
                stream.write('x')
            os.chmod(leftover, stat.S_IREAD)
            return []
        manifest = run_export(self._jobs(), self.test_root, FakeAdapter({'A-101': leave_read_only}))
        self.assertEqual(self._stg(), [])
        self.assertFalse([e for e in manifest['errors'] if 'staging' in e.lower()])

    def test_gone_when_on_progress_raises(self):
        def boom(info):
            raise RuntimeError('progress window died')
        with self.assertRaises(RuntimeError):
            run_export(self._jobs(), self.test_root, FakeAdapter(), on_progress=boom)
        self.assertEqual(self._stg(), [])

    def test_manifest_names_the_folder_when_removal_is_impossible(self):
        import bainona.sheet_export as module
        with mock.patch.object(module.shutil, 'rmtree'), mock.patch.object(module.time, 'sleep'):
            manifest = run_export(self._jobs(), self.test_root, FakeAdapter())
        left = self._stg()
        self.assertEqual(len(left), 1)
        matching = [e for e in manifest['errors'] if left[0] in e]
        self.assertEqual(len(matching), 1)
        self.assertIn('staging', matching[0].lower())
        self.assertEqual(manifest['states'][STATE_EXPORTED], 2)

    def test_remove_staging_helper_never_raises(self):
        import bainona.sheet_export as module
        self.assertTrue(module._remove_staging(os.path.join(self.test_root, 'missing')))
        with mock.patch.object(module.os.path, 'exists', side_effect=OSError('x')):
            self.assertFalse(module._remove_staging(os.path.join(self.test_root, 'x')))


class RevitExportAdapterOfflineTests(unittest.TestCase):
    def setUp(self):
        self.test_root = tempfile.mkdtemp(prefix='test_revit_adapter_')
        self._orig_modules = {}
        for mod_name in ('clr', 'Autodesk', 'Autodesk.Revit', 'Autodesk.Revit.DB', 'Autodesk.Revit.UI'):
            if mod_name in sys.modules:
                self._orig_modules[mod_name] = sys.modules[mod_name]

    def tearDown(self):
        if hasattr(self, 'test_root') and os.path.isdir(self.test_root):
            shutil.rmtree(self.test_root, ignore_errors=True)
        for mod_name in ('clr', 'Autodesk', 'Autodesk.Revit', 'Autodesk.Revit.DB', 'Autodesk.Revit.UI'):
            if mod_name in self._orig_modules:
                sys.modules[mod_name] = self._orig_modules[mod_name]
            else:
                sys.modules.pop(mod_name, None)

    def _install_revit_mocks(self):
        import types
        clr = types.ModuleType('clr')
        clr.AddReference = lambda name: None
        sys.modules['clr'] = clr

        class MockElementId(object):
            InvalidElementId = None

            def __init__(self, val):
                self.Value = val
                self.IntegerValue = val

            def __eq__(self, other):
                return getattr(other, 'Value', getattr(other, 'IntegerValue', other)) == self.Value

        MockElementId.InvalidElementId = MockElementId(-1)

        class MockDWGExportOptions(object):
            MergedViews = False

            @staticmethod
            def GetPredefinedOptions(doc, name):
                return None

        class MockPDFExportOptions(object):
            Combine = True
            FileName = ''
            PaperFormat = None

        class MockViewType(object):
            FloorPlan = 'FloorPlan'
            Schedule = 'Schedule'
            Legend = 'Legend'
            PanelSchedule = 'PanelSchedule'
            DrawingSheet = 'DrawingSheet'

        a = types.ModuleType('Autodesk')
        ar = types.ModuleType('Autodesk.Revit')
        db = types.ModuleType('Autodesk.Revit.DB')
        db.ElementId = MockElementId
        db.DWGExportOptions = MockDWGExportOptions
        db.PDFExportOptions = MockPDFExportOptions
        db.ViewType = MockViewType
        a.Revit = ar
        ar.DB = db
        sys.modules['Autodesk'] = a
        sys.modules['Autodesk.Revit'] = ar
        sys.modules['Autodesk.Revit.DB'] = db
        return db

    def test_pdf_processing_sets_always_use_raster_for_single_and_combined_jobs(self):
        db = self._install_revit_mocks()

        class AnyValue(object):
            def __getattr__(self, name):
                return name

        for name in ('ExportPaperFormat', 'ColorDepthType', 'RasterQualityType'):
            setattr(db, name, AnyValue())
        seen = []

        class MockDoc(object):
            IsModifiable = False
            IsReadOnly = False

            def GetElement(self, eid):
                return None

            def Export(self, folder, element_ids, opts):
                seen.append((len(element_ids), opts.AlwaysUseRaster, opts.RasterQuality))
                with open(os.path.join(folder, opts.FileName + '.pdf'), 'wb') as f:
                    f.write(b'%PDF')
                return True

        cases = [([1], {}, False), ([1], {'processing': 'Vector'}, False),
                 ([1], {'processing': 'Raster', 'raster_quality': 'Low'}, True),
                 ([1, 2], {'processing': 'Raster'}, True), ([1, 2], {}, False)]
        for members, options, expected in cases:
            staging_dir = tempfile.mkdtemp()
            try:
                RevitExportAdapter(MockDoc()).export(ExportJob('pdf', members, 'Stem', options=options), staging_dir)
            finally:
                shutil.rmtree(staging_dir, ignore_errors=True)
            self.assertEqual(seen[-1][:2], (len(members), expected), options)
        # Raster quality is still sent, whatever the processing is.
        self.assertEqual(seen[2][2], 'Low')
        self.assertEqual(seen[3][2], 'High')

        # The adapter-level options are the fallback, as for the other PDF options.
        staging_dir = tempfile.mkdtemp()
        try:
            RevitExportAdapter(MockDoc(), {'processing': 'Raster'}).export(
                ExportJob('pdf', [1], 'Stem'), staging_dir)
        finally:
            shutil.rmtree(staging_dir, ignore_errors=True)
        self.assertTrue(seen[-1][1])

    def test_adapter_checks_doc_modifiable_and_readonly(self):
        class MockDoc(object):
            def __init__(self, modifiable=False, readonly=False):
                self.IsModifiable = modifiable
                self.IsReadOnly = readonly

        # Modifiable document raises ExportFatalError
        doc_mod = MockDoc(modifiable=True)
        adapter_mod = RevitExportAdapter(doc_mod)
        job = ExportJob('pdf', [1], 'Stem')
        with self.assertRaises(ExportFatalError) as ctx:
            adapter_mod.export(job, '/tmp/staging')
        self.assertIn("open transaction", str(ctx.exception))

        # Read-only document raises ExportFatalError
        doc_ro = MockDoc(readonly=True)
        adapter_ro = RevitExportAdapter(doc_ro)
        with self.assertRaises(ExportFatalError) as ctx:
            adapter_ro.export(job, '/tmp/staging')
        self.assertIn("read-only", str(ctx.exception))

    def test_list_dwg_setups_returns_empty_when_no_revit(self):
        class MockDoc(object):
            pass

        # In offline CPython, BaseExportOptions is not available so it safely returns []
        setups = list_dwg_setups(MockDoc())
        self.assertEqual(setups, [])
        setups_cls = RevitExportAdapter.list_dwg_setups(MockDoc())
        self.assertEqual(setups_cls, [])

    def test_adapter_accepts_uiapp_parameter(self):
        class MockEvent(object):
            def __init__(self):
                self.handlers = []

            def __iadd__(self, h):
                self.handlers.append(h)
                return self

            def __isub__(self, h):
                if h in self.handlers:
                    self.handlers.remove(h)
                return self

        class MockUIApp(object):
            def __init__(self):
                self.DialogBoxShowing = MockEvent()

        uiapp = MockUIApp()
        doc = object()

        # As named kwarg
        a1 = RevitExportAdapter(doc, uiapp=uiapp)
        self.assertIs(a1.uiapp, uiapp)

        # As 2nd positional arg
        a2 = RevitExportAdapter(doc, uiapp)
        self.assertIs(a2.uiapp, uiapp)

        # With options and uiapp
        a3 = RevitExportAdapter(doc, {'setup_name': 'test'}, uiapp=uiapp)
        self.assertIs(a3.uiapp, uiapp)
        self.assertEqual(a3.options.get('setup_name'), 'test')

    def test_adapter_dialog_auto_answered_cancels_and_fails(self):
        self._install_revit_mocks()

        class MockEvent(object):
            def __init__(self):
                self.handlers = []

            def __iadd__(self, h):
                self.handlers.append(h)
                return self

            def __isub__(self, h):
                if h in self.handlers:
                    self.handlers.remove(h)
                return self

        class MockUIApp(object):
            def __init__(self):
                self.DialogBoxShowing = MockEvent()

        class MockDialogArgs(object):
            def __init__(self, msg):
                self.Message = msg
                self.override_result = None

            def OverrideResult(self, res):
                self.override_result = res

        uiapp = MockUIApp()

        class MockDoc(object):
            IsModifiable = False
            IsReadOnly = False

            def GetElement(self, eid):
                return None

            def Export(self, staging_dir, stem, element_ids, opts):
                # When Export runs, Revit triggers a modal message box
                args = MockDialogArgs("Can't create <path> or file is already in use. Please close file and press OK.")
                for h in list(uiapp.DialogBoxShowing.handlers):
                    h(self, args)
                if args.override_result != 2:
                    raise AssertionError("Expected OverrideResult(2), got {0}".format(args.override_result))
                return True

        adapter = RevitExportAdapter(MockDoc(), uiapp=uiapp)
        job = ExportJob('dwg', [101], 'A-101')
        staging_dir = tempfile.mkdtemp()
        try:
            with self.assertRaises(RuntimeError) as ctx:
                adapter.export(job, staging_dir)
            err_msg = str(ctx.exception)
            self.assertIn("Revit asked: Can't create <path> or file is already in use.", err_msg)
            # Event handler must be unsubscribed in finally
            self.assertEqual(len(uiapp.DialogBoxShowing.handlers), 0)
        finally:
            shutil.rmtree(staging_dir, ignore_errors=True)

    def test_dgn_question_is_answered_and_noted(self):
        self._install_revit_mocks()

        class Event(list):
            def __iadd__(self, handler):
                self.append(handler)
                return self

            def __isub__(self, handler):
                self.remove(handler)
                return self

        class App(object):
            DialogBoxShowing = Event()

        class Args(object):
            DialogId, Message, answer = 'TaskDialog_DGN_Export_Unsupported_Elements', 'What do you want to do?', None

            def OverrideResult(self, value):
                self.answer = value

        uiapp, args = App(), Args()

        def write_dgn(doc, job, folder, DB, final_dir=None):
            list(uiapp.DialogBoxShowing)[0](None, args)
            open(os.path.join(folder, 'A.dgn'), 'w').close()
            return True

        class Doc(object):
            IsModifiable = IsReadOnly = False

            def GetElement(self, eid):
                return None

        from bainona import export_adapters
        kept, export_adapters.export_dgn = export_adapters.export_dgn, write_dgn
        folder = tempfile.mkdtemp()
        job = ExportJob('dgn', [101], 'A')
        try:
            files = RevitExportAdapter(Doc(), uiapp=uiapp).export(job, folder)
        finally:
            export_adapters.export_dgn = kept
            shutil.rmtree(folder, ignore_errors=True)
        self.assertEqual((args.answer, len(files)), (1001, 1))
        self.assertIn('left out', job.options['file_note'])

    def test_adapter_dialog_message_truncated_to_200_chars(self):
        self._install_revit_mocks()

        class MockEvent(object):
            def __init__(self):
                self.handlers = []

            def __iadd__(self, h):
                self.handlers.append(h)
                return self

            def __isub__(self, h):
                if h in self.handlers:
                    self.handlers.remove(h)
                return self

        class MockUIApp(object):
            def __init__(self):
                self.DialogBoxShowing = MockEvent()

        class MockDialogArgs(object):
            def __init__(self, msg):
                self.Message = msg
                self.override_result = None

            def OverrideResult(self, res):
                self.override_result = res

        uiapp = MockUIApp()
        long_msg = "Z" * 300

        class MockDoc(object):
            IsModifiable = False
            IsReadOnly = False

            def GetElement(self, eid):
                return None

            def Export(self, staging_dir, stem, element_ids, opts):
                args = MockDialogArgs(long_msg)
                for h in list(uiapp.DialogBoxShowing.handlers):
                    h(self, args)
                return True

        adapter = RevitExportAdapter(MockDoc(), uiapp=uiapp)
        job = ExportJob('dwg', [101], 'A-101')
        staging_dir = tempfile.mkdtemp()
        try:
            with self.assertRaises(RuntimeError) as ctx:
                adapter.export(job, staging_dir)
            err_msg = str(ctx.exception)
            self.assertTrue(err_msg.startswith("Revit asked: " + "Z" * 200))
            self.assertEqual(len(err_msg), len("Revit asked: ") + 200)
            self.assertEqual(len(uiapp.DialogBoxShowing.handlers), 0)
        finally:
            shutil.rmtree(staging_dir, ignore_errors=True)

    def test_a_fatal_error_is_not_hidden_and_marks_pending(self):
        self._install_revit_mocks()

        class Doc(object):
            IsModifiable = IsReadOnly = False

            def GetElement(self, eid):
                return None

            def Export(self, *args):
                raise sheet_export.ExportPendingError('Revit is still undoing')

        adapter = RevitExportAdapter(Doc())
        folder = tempfile.mkdtemp()
        try:
            with self.assertRaises(sheet_export.ExportPendingError):
                adapter.export(ExportJob('dwg', [101], 'A-101'), folder)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        self.assertTrue(adapter.pending)

    def test_decimal_symbol_follows_the_project(self):
        class Units(object):
            DecimalSymbol = 'comma'

        class Doc(object):
            def GetUnits(self):
                return Units()

        class DB(object):
            class DecimalSymbol(object):
                Comma = 'comma'

        self.assertEqual(sheet_export.decimal_symbol(Doc(), DB), ',')
        Units.DecimalSymbol = 'dot'
        self.assertEqual(sheet_export.decimal_symbol(Doc(), DB), '.')
        self.assertEqual(sheet_export.decimal_symbol(object(), DB), '.')

    def test_a_locked_ids_report_says_so_and_keeps_the_check(self):
        from bainona import ids_check
        kept = ids_check.run_check, ids_check.write_ids_report

        def locked(result, path):
            raise IOError('in use')

        ids_check.run_check = lambda **unused: {'ok': True, 'specifications': [{'name': 'S', 'status': 'pass'}]}
        ids_check.write_ids_report = locked
        folder = tempfile.mkdtemp()
        try:
            primary = {'is_primary': True, 'filename': 'm.ifc', 'stem': 'm', 'state': 'exported'}
            job = ExportJob('ifc', [5], 'm', '', {'ids_check': True, 'ids_path': 'r.ids'})
            report = sheet_export._ids_post_process(job, [primary], folder, None, lambda name: None)
        finally:
            ids_check.run_check, ids_check.write_ids_report = kept
            shutil.rmtree(folder, ignore_errors=True)
        self.assertEqual(report['state'], 'failed')
        self.assertIn('open in another program', report['reason'])
        self.assertIn('IDS: 1 passed', primary['reason'])

    def test_adapter_dwg_xref_precheck_raises_when_path_exceeds_259(self):
        db = self._install_revit_mocks()

        class MockView(object):
            def __init__(self, name, type_id, view_type='FloorPlan'):
                self.Id = db.ElementId(999)
                self.Name = name
                self.ViewType = view_type
                self._type_id = type_id

            def GetTypeId(self):
                return self._type_id

        class MockType(object):
            def __init__(self, name):
                self.Name = name

        class MockSheet(object):
            def __init__(self, sheet_id, placed_ids):
                self.Id = db.ElementId(sheet_id)
                self._placed_ids = placed_ids

            def GetAllPlacedViews(self):
                return self._placed_ids

        type_elem = MockType("Area Plan (Gross Building)" * 5)
        view_elem = MockView("01 - Ground Floor Level Plan" * 5, db.ElementId(888))
        sheet_elem = MockSheet(101, [db.ElementId(999)])

        class MockDoc(object):
            IsModifiable = False
            IsReadOnly = False

            def GetElement(self, eid):
                val = getattr(eid, 'Value', eid)
                if val == 101:
                    return sheet_elem
                if val == 999:
                    return view_elem
                if val == 888:
                    return type_elem
                return None

            def Export(self, *args):
                raise AssertionError("doc.Export MUST NOT be called when precheck fails!")

        adapter = RevitExportAdapter(MockDoc())
        job = ExportJob('dwg', [101], 'A-110 - GROUND FLOOR - ROOMS AREA (R)')
        staging_dir = "C:/Issues/~stg-123456"

        with self.assertRaises(RuntimeError) as ctx:
            adapter.export(job, staging_dir)

        err_msg = str(ctx.exception)
        self.assertIn("Xref file names would exceed the Windows 260-character path limit", err_msg)
        self.assertIn("Use a shorter output folder or turn off 'Export views on sheets as xrefs'.", err_msg)

    def test_adapter_expected_companions_skips_schedules_and_legends(self):
        db = self._install_revit_mocks()

        class MockView(object):
            def __init__(self, vid, name, view_type):
                self.Id = db.ElementId(vid)
                self.Name = name
                self.ViewType = view_type

            def GetTypeId(self):
                return db.ElementId.InvalidElementId

        class MockSheet(object):
            def __init__(self, sheet_id, placed_ids):
                self.Id = db.ElementId(sheet_id)
                self._placed_ids = placed_ids

            def GetAllPlacedViews(self):
                return self._placed_ids

        v_plan = MockView(201, "Floor Plan", db.ViewType.FloorPlan)
        v_sched = MockView(202, "Door Schedule", db.ViewType.Schedule)
        v_legend = MockView(203, "Legend Key", db.ViewType.Legend)
        v_panel = MockView(204, "Panel Board", db.ViewType.PanelSchedule)
        v_sheet = MockView(101, "Sheet Self", db.ViewType.DrawingSheet)
        sheet_elem = MockSheet(101, [
            db.ElementId(201),
            db.ElementId(202),
            db.ElementId(203),
            db.ElementId(204),
            db.ElementId(101),
        ])

        class MockDoc(object):
            def GetElement(self, eid):
                val = getattr(eid, 'Value', eid)
                if val == 101:
                    return sheet_elem
                if val == 201:
                    return v_plan
                if val == 202:
                    return v_sched
                if val == 203:
                    return v_legend
                if val == 204:
                    return v_panel
                return None

        adapter = RevitExportAdapter(MockDoc())
        job_dwg = ExportJob('dwg', [101], 'A-101')
        # Only v_plan should be counted; schedules, legends, panel schedules, sheet self are skipped
        self.assertEqual(adapter.expected_companions(job_dwg), 1)

        # Non-DWG returns 0
        job_pdf = ExportJob('pdf', [101], 'A-101')
        self.assertEqual(adapter.expected_companions(job_pdf), 0)

        # export_xrefs=False returns 0
        job_no_xrefs = ExportJob('dwg', [101], 'A-101', options={'export_xrefs': False})
        self.assertEqual(adapter.expected_companions(job_no_xrefs), 0)

    def test_dwg_post_process_success_in_run_export(self):
        """Successful AutoCAD post-processing records operations and updates reason/manifest."""
        import bainona.autocad_post as post_mod
        orig_pg = post_mod.process_group

        def mock_pg(primary_dwg, companions, operations, acc_path, timeout_s=120, should_cancel=None):
            return {
                'ok': True,
                'operations': {'status': 'DONE', 'viewports_moved': 2, 'entities_deleted': 5},
                'seconds': 1.8,
                'reason': None
            }

        post_mod.process_group = mock_pg
        try:
            job = ExportJob('dwg', [101], 'A-101', options={
                'clean_viewport_frames': True,
                'clean_outside_titleblock': True,
                'title_block_rect': [0, 0, 1189, 841],
                'acc_path': r'C:\Fake\accoreconsole.exe'
            })
            adapter = FakeAdapter()
            manifest = run_export([job], self.test_root, adapter)

            primaries = [f for f in manifest['files'] if f['is_primary']]
            self.assertEqual(len(primaries), 1)
            f_rec = primaries[0]
            self.assertEqual(f_rec['state'], STATE_EXPORTED)
            self.assertIsNotNone(f_rec.get('post_process'))
            self.assertTrue(f_rec['post_process']['ok'])
            self.assertIn('AutoCAD clean-up: 2 viewports moved, 5 entities deleted', f_rec['reason'])
            self.assertEqual(manifest['states'][STATE_EXPORTED], 3)
        finally:
            post_mod.process_group = orig_pg

    def test_dwg_post_process_failure_never_fails_export(self):
        """Failed AutoCAD post-processing marks file exported (clean-up failed), never failed."""
        import bainona.autocad_post as post_mod
        orig_pg = post_mod.process_group

        def mock_pg(primary_dwg, companions, operations, acc_path, timeout_s=120, should_cancel=None):
            return {
                'ok': False,
                'operations': {},
                'seconds': 0.8,
                'reason': 'Process execution timed out'
            }

        post_mod.process_group = mock_pg
        try:
            job = ExportJob('dwg', [101], 'A-101', options={
                'clean_viewport_frames': True,
                'acc_path': r'C:\Fake\accoreconsole.exe'
            })
            adapter = FakeAdapter()
            manifest = run_export([job], self.test_root, adapter)

            primaries = [f for f in manifest['files'] if f['is_primary']]
            self.assertEqual(len(primaries), 1)
            f_rec = primaries[0]
            # State must remain EXPORTED, NEVER FAILED
            self.assertEqual(f_rec['state'], STATE_EXPORTED)
            self.assertIsNotNone(f_rec.get('post_process'))
            self.assertFalse(f_rec['post_process']['ok'])
            self.assertIn('clean-up failed: Process execution timed out', f_rec['reason'])
            self.assertEqual(manifest['states'][STATE_EXPORTED], 3)
            self.assertEqual(manifest['states'].get(STATE_FAILED, 0), 0)
        finally:
            post_mod.process_group = orig_pg

    def test_clean_up_without_a_title_block_never_reports_zero_deleted(self):
        import bainona.autocad_post as post_mod
        original = post_mod.process_group
        post_mod.process_group = lambda **unused: {
            'ok': True, 'operations': {'entities_deleted': 0}, 'seconds': 0.1, 'reason': None}
        try:
            job = ExportJob('dwg', [101], 'A-101', options={'clean_outside_titleblock': True, 'acc_path': 'x'})
            manifest = run_export([job], self.test_root, FakeAdapter())
        finally:
            post_mod.process_group = original
        reason = next(f for f in manifest['files'] if f['is_primary'])['reason']
        self.assertIn('no title block found', reason)
        self.assertNotIn('deleted', reason)

    def test_save_reminder_does_not_fail_the_file(self):
        from bainona.sheet_export import is_reminder_dialog
        self.assertTrue(is_reminder_dialog('TaskDialog_Project_Not_Saved_Recently'))
        self.assertTrue(is_reminder_dialog('TaskDialog_Local_Changes_Not_Synchronized_With_Central'))
        self.assertFalse(is_reminder_dialog('TaskDialog_Export_Failed'))
        self.assertFalse(is_reminder_dialog(None))

    def test_compute_sheet_title_block_rect(self):
        """Test sheet title block bounding box conversion to DWG units."""
        from bainona.sheet_export import compute_sheet_title_block_rect

        class Pt(object):
            def __init__(self, x, y):
                self.X = x
                self.Y = y

        class BBox(object):
            def __init__(self, min_pt, max_pt):
                self.Min = min_pt
                self.Max = max_pt

        class MockInst(object):
            def get_BoundingBox(self, view):
                # 3.9009 ft x 2.75918 ft (A0 sheet in feet)
                return BBox(Pt(0.0, 0.0), Pt(3.9009186, 2.759186))

        class MockCollector(object):
            def __init__(self, items):
                self.items = items
            def OfCategory(self, cat):
                return self
            def WhereElementIsNotElementType(self):
                return iter(self.items)

        class MockDB(object):
            class BuiltInCategory:
                OST_TitleBlocks = 'OST_TitleBlocks'
            class FilteredElementCollector(object):
                def __init__(self, doc, sid):
                    self.collector = MockCollector([MockInst()])
                def OfCategory(self, cat):
                    return self.collector

        class MockSheet(object):
            Id = 101

        rect = compute_sheet_title_block_rect(object(), MockSheet(), target_unit=None, DB=MockDB())
        self.assertIsNotNone(rect)
        self.assertEqual(len(rect), 4)
        # 3.9009186 * 304.8 = ~1189.0, 2.759186 * 304.8 = ~841.0
        self.assertAlmostEqual(rect[0], 0.0, places=1)
        self.assertAlmostEqual(rect[1], 0.0, places=1)
        self.assertAlmostEqual(rect[2], 1189.0, places=1)
        self.assertAlmostEqual(rect[3], 841.0, places=1)


if __name__ == '__main__':
    unittest.main()
