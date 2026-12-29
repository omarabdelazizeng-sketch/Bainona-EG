#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests for export_model.py (CPython 3 / IronPython 2.7)."""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.export_model import (
    ExportJob,
    OutputFileRecord,
    can_transition,
    create_manifest,
    create_retry_manifest,
    save_manifest,
    load_manifest,
    compute_manifest_states,
    VALID_FORMATS,
    STATE_PLANNED,
    STATE_EXPORTED,
    STATE_POST_PROCESSED,
    STATE_CHECKED,
    STATE_ISSUED,
    STATE_RECORDED,
    STATE_FAILED,
    STATE_SKIPPED,
)


class ExportJobTests(unittest.TestCase):
    def test_valid_job_creation_and_dict_roundtrip(self):
        job = ExportJob(
            fmt='pdf',
            member_ids=[101, 102],
            primary_stem='A-101',
            target_folder='PDF/Arch',
            options={'combine': True},
        )
        data = job.to_dict()
        self.assertEqual(data['format'], 'pdf')
        self.assertEqual(data['member_ids'], [101, 102])
        self.assertEqual(data['primary_stem'], 'A-101')
        self.assertEqual(data['target_folder'], 'PDF/Arch')

        rebuilt = ExportJob.from_dict(data)
        self.assertEqual(rebuilt.job_id, job.job_id)
        self.assertEqual(rebuilt.member_ids, [101, 102])

    def test_member_ids_are_strictly_python_ints(self):
        # Even if strings or longs are passed, they must be converted to plain ints
        job = ExportJob('dwg', ['105', 200], 'Stem')
        for mid in job.member_ids:
            self.assertIsInstance(mid, int)
            self.assertNotIsInstance(mid, bool)

        # Invalid ids must raise ValueError
        with self.assertRaises(ValueError):
            ExportJob('dwg', [None], 'Stem')
        with self.assertRaises(ValueError):
            ExportJob('dwg', [True], 'Stem')
        with self.assertRaises(ValueError):
            ExportJob('dwg', ['abc'], 'Stem')

    def test_unsupported_format_raises_error(self):
        with self.assertRaises(ValueError):
            ExportJob('invalid_fmt', [1], 'Stem')

    def test_absolute_target_folder_is_rejected(self):
        with self.assertRaises(ValueError):
            ExportJob('pdf', [1], 'Stem', target_folder='/absolute/path')
        with self.assertRaises(ValueError):
            ExportJob('pdf', [1], 'Stem', target_folder='C:/Users/Exports')


class PublicationStateTests(unittest.TestCase):
    def test_happy_path_transitions(self):
        # planned -> exported -> post_processed -> checked -> issued -> recorded
        self.assertTrue(can_transition(STATE_PLANNED, STATE_EXPORTED))
        self.assertTrue(can_transition(STATE_EXPORTED, STATE_POST_PROCESSED))
        self.assertTrue(can_transition(STATE_POST_PROCESSED, STATE_CHECKED))
        self.assertTrue(can_transition(STATE_CHECKED, STATE_ISSUED))
        self.assertTrue(can_transition(STATE_ISSUED, STATE_RECORDED))

    def test_forward_skipping_optional_stages(self):
        # A file with no post-processing can advance from exported to issued
        self.assertTrue(can_transition(STATE_EXPORTED, STATE_ISSUED))
        self.assertTrue(can_transition(STATE_PLANNED, STATE_RECORDED))

    def test_terminal_states_cannot_transition(self):
        for term in (STATE_RECORDED, STATE_FAILED, STATE_SKIPPED):
            self.assertFalse(can_transition(term, STATE_PLANNED))
            self.assertFalse(can_transition(term, STATE_EXPORTED))
            self.assertFalse(can_transition(term, STATE_ISSUED))

    def test_failure_and_skip_allowed_from_non_terminal(self):
        for st in (STATE_PLANNED, STATE_EXPORTED, STATE_POST_PROCESSED, STATE_CHECKED, STATE_ISSUED):
            self.assertTrue(can_transition(st, STATE_FAILED))
            self.assertTrue(can_transition(st, STATE_SKIPPED))

    def test_file_record_state_mutation(self):
        rec = OutputFileRecord(stem='A-101', fmt='pdf', state=STATE_PLANNED)
        rec.set_state(STATE_EXPORTED)
        self.assertEqual(rec.state, STATE_EXPORTED)

        rec.set_state(STATE_FAILED, reason='Process crashed')
        self.assertEqual(rec.state, STATE_FAILED)
        self.assertEqual(rec.reason, 'Process crashed')

        # Cannot transition out of failed
        with self.assertRaises(ValueError):
            rec.set_state(STATE_EXPORTED)


class ManifestAndRetryTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix='bainona_manifest_test_')

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_replace_file_without_os_replace(self):
        """IronPython 2.7: the old file must come back when the new one cannot take its place."""
        from bainona import export_model
        source, target = os.path.join(self.test_dir, 'new'), os.path.join(self.test_dir, 'old')

        def write(path, text):
            with open(path, 'w') as stream:
                stream.write(text)

        def read(path):
            with open(path) as stream:
                return stream.read()

        class OldOs(object):  # Python 2.7 on Windows: no replace, and rename never overwrites.
            path, remove = os.path, staticmethod(os.remove)
            fail = False

            def rename(self, a, b):
                if os.path.exists(b) or (self.fail and a == source):
                    raise OSError('in use')
                os.rename(a, b)

        write(source, 'new'), write(target, 'old')
        real, fake = export_model.os, OldOs()
        export_model.os = fake
        try:
            fake.fail = True
            with self.assertRaises(OSError):
                export_model.replace_file(source, target)
            self.assertEqual(read(target), 'old')
            fake.fail = False
            export_model.replace_file(source, target)
        finally:
            export_model.os = real
        self.assertEqual((read(target), os.listdir(self.test_dir)), ('new', ['old']))

    def test_manifest_creation_and_atomic_save_load(self):
        job = ExportJob('pdf', [1], 'A-101', 'PDF')
        file1 = OutputFileRecord(job_id=job.job_id, stem='A-101', filename='A-101.pdf',
                                 relative_path='PDF/A-101.pdf', fmt='pdf', state=STATE_RECORDED)
        file2 = OutputFileRecord(job_id=job.job_id, stem='A-102', filename='A-102.pdf',
                                 relative_path='PDF/A-102.pdf', fmt='pdf', state=STATE_FAILED,
                                 reason='PDF timeout')

        manifest = create_manifest(
            user='Architect',
            document={'title': 'Project.rvt', 'path': 'C:/Project.rvt'},
            profile_name='Tender',
            jobs=[job],
            files=[file1, file2],
            errors=['PDF timeout on sheet A-102'],
        )

        self.assertEqual(manifest['states'][STATE_RECORDED], 1)
        self.assertEqual(manifest['states'][STATE_FAILED], 1)
        self.assertEqual(manifest['states'][STATE_PLANNED], 0)

        target_path = os.path.join(self.test_dir, 'manifest.json')
        save_manifest(manifest, target_path)

        loaded = load_manifest(target_path)
        self.assertEqual(loaded['run_id'], manifest['run_id'])
        self.assertEqual(loaded['user'], 'Architect')
        self.assertEqual(len(loaded['files']), 2)
        self.assertEqual(loaded['states'][STATE_RECORDED], 1)

    def test_idempotent_retry_rules(self):
        # A good earlier output must NEVER be overwritten; retry gets a new attempt id
        job = ExportJob('pdf', [1], 'A-101', 'PDF')
        file_good = OutputFileRecord(job_id=job.job_id, stem='A-101', filename='A-101.pdf',
                                     relative_path='PDF/A-101.pdf', fmt='pdf', state=STATE_RECORDED,
                                     attempt_id='att-1')
        file_bad = OutputFileRecord(job_id=job.job_id, stem='A-102', filename='A-102.pdf',
                                    relative_path='PDF/A-102.pdf', fmt='pdf', state=STATE_FAILED,
                                    attempt_id='att-1', reason='Disk full')

        orig_manifest = create_manifest(
            run_id='run-001',
            attempt_id='att-1',
            jobs=[job],
            files=[file_good, file_bad],
        )

        retry = create_retry_manifest(orig_manifest, only_unsuccessful=True)

        self.assertEqual(retry['run_id'], 'run-001')
        self.assertNotEqual(retry['attempt_id'], 'att-1')
        self.assertEqual(retry['previous_attempt_id'], 'att-1')

        # File count remains 2: 1 good preserved, 1 re-planned
        self.assertEqual(len(retry['files']), 2)

        good_in_retry = [f for f in retry['files'] if f['stem'] == 'A-101'][0]
        bad_in_retry = [f for f in retry['files'] if f['stem'] == 'A-102'][0]

        # The good output was NOT touched
        self.assertEqual(good_in_retry['state'], STATE_RECORDED)
        self.assertEqual(good_in_retry['attempt_id'], 'att-1')

        # The failed output was re-planned with the new attempt id
        self.assertEqual(bad_in_retry['state'], STATE_PLANNED)
        self.assertEqual(bad_in_retry['attempt_id'], retry['attempt_id'])
        self.assertIn('Retry of attempt att-1', bad_in_retry['reason'])


if __name__ == '__main__':
    unittest.main()
