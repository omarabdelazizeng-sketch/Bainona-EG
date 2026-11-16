#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests for sheet_export.py (CPython 3 / IronPython 2.7)."""
import os
import shutil
import sys
import tempfile
import time
import unittest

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
from bainona.sheet_export import (
    run_export,
    ExportFatalError,
    RevitExportAdapter,
    list_dwg_setups,
)


class FakeAdapter(object):
    """Simulated adapter for offline testing of run_export."""

    def __init__(self, behavior_map=None):
        self.behavior_map = dict(behavior_map or {})
        self.call_history = []

    def export(self, job, staging_dir):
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

    def test_never_overwrite_file_produced_in_same_run(self):
        # Two DWG companions or files in the same folder with collision
        adapter = FakeAdapter()
        # Even if existing_policy is overwrite, a file produced in this run is never overwritten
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

        # p1 took A-101 (2), so p2 should take A-101 (2) (2) or A-101 (3)
        files = manifest['files']
        self.assertEqual(len(files), 2)
        filenames = [f['filename'] for f in files]
        self.assertEqual(len(set(filenames)), 2, "No files in the same run should overwrite each other")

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

        staging_dir = os.path.join(self.test_root, '.bainona_staging')
        self.assertFalse(os.path.exists(staging_dir))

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


class RevitExportAdapterOfflineTests(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()
