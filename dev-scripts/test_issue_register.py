#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests for issue_register.py (CPython 3 / IronPython 2.7)."""
import copy
import datetime
import hashlib
import json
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
    OutputFileRecord,
    create_manifest,
    STATE_ISSUED,
    STATE_RECORDED,
    STATE_FAILED,
    STATE_SKIPPED,
)
from bainona.issue_register import (
    issue_folder_name,
    new_issue,
    record_issue,
    regenerate_register,
    pending_state,
    hash_file,
    HEADER_NOTE,
    FILES_HEADERS,
    MEMBERS_HEADERS,
    REGISTER_DIR_NAME,
    ISSUES_DIR_NAME,
    LOCK_FILE_NAME,
    PENDING_MARKER_NAME,
    REGISTER_FILE_NAME,
)
from bainona.xlsx_core import read_workbook

try:
    text_type = unicode
except NameError:
    text_type = str


class IssueNamingAndCollisionTests(unittest.TestCase):
    def test_issue_folder_name_formatting(self):
        folder = issue_folder_name('2026-11-16', 'Tender', '20261116-051836-a1b2')
        self.assertEqual(folder, '2026-11-16 Tender (20261116-051836-a1b2)')

    def test_issue_folder_name_sanitizes_forbidden_characters(self):
        raw_purpose = 'Review / Comments <Tender: P01> *Final*?'
        folder = issue_folder_name('2026-11-16', raw_purpose, 'id-1')
        self.assertNotIn('/', folder)
        self.assertNotIn('\\', folder)
        self.assertNotIn('<', folder)
        self.assertNotIn('>', folder)
        self.assertNotIn(':', folder)
        self.assertNotIn('*', folder)
        self.assertNotIn('?', folder)
        self.assertTrue(folder.startswith('2026-11-16 '))
        self.assertTrue(folder.endswith('(id-1)'))

    def test_issue_folder_name_date_formats(self):
        dt = datetime.datetime(2026, 11, 16, 14, 30, 0)
        self.assertEqual(
            issue_folder_name(dt, 'Issue', 'xyz'),
            '2026-11-16 Issue (xyz)'
        )
        d = datetime.date(2026, 11, 16)
        self.assertEqual(
            issue_folder_name(d, 'Issue', 'xyz'),
            '2026-11-16 Issue (xyz)'
        )
        self.assertEqual(
            issue_folder_name('2026-11-16T14:30:00Z', 'Issue', 'xyz'),
            '2026-11-16 Issue (xyz)'
        )

    def test_new_issue_two_issues_same_day_never_collide(self):
        temp_root = tempfile.mkdtemp(prefix='bainona_issue_root_')
        try:
            fixed_now = datetime.datetime(2026, 11, 16, 10, 0, 0)
            issue1 = new_issue(
                temp_root, 'For Review', 'Client A', 'omar', 'Tower Model', 'guid-1', now=fixed_now)
            issue2 = new_issue(
                temp_root, 'For Review', 'Client B', 'omar', 'Tower Model', 'guid-1', now=fixed_now)

            self.assertNotEqual(issue1['issue_id'], issue2['issue_id'])
            self.assertNotEqual(issue1['folder'], issue2['folder'])
            self.assertTrue(os.path.isabs(issue1['folder']))
            self.assertTrue(os.path.isabs(issue2['folder']))
            self.assertEqual(issue1['date'], '2026-11-16')
            self.assertEqual(issue2['date'], '2026-11-16')
            self.assertEqual(issue1['purpose'], 'For Review')
            self.assertEqual(issue2['purpose'], 'For Review')
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)


class RecordIssueTests(unittest.TestCase):
    def setUp(self):
        self.test_root = tempfile.mkdtemp(prefix='bainona_reg_test_')

    def tearDown(self):
        shutil.rmtree(self.test_root, ignore_errors=True)

    def test_the_ids_failures_stay_out_of_the_issue_record(self):
        manifest = create_manifest(user='omar', jobs=[], files=[])
        manifest['files'] = [{'job_id': 'j', 'filename': 'a.ifc', 'is_primary': True, 'hash_sha256': 'h', 'state': 'exported',
                              'ids_check': {'ok': True, 'specifications': [{'name': 'S', 'failures': [{'global_id': 'g'}] * 9}]}}]
        issue = new_issue(self.test_root, 'Tender', '', 'omar', 'M', 'k')
        with open(record_issue(issue, manifest, []), 'rb') as stream:
            text = stream.read().decode('utf-8')
        self.assertNotIn('global_id', text)
        self.assertEqual(len(manifest['files'][0]['ids_check']['specifications'][0]['failures']), 9)  # Still in memory.

    def test_record_issue_immutable_second_write_refused(self):
        issue = new_issue(
            self.test_root, 'Tender', 'Contractor', 'omar', 'Model A', 'key-a')
        job = ExportJob('pdf', [101], 'A-101')
        file_rec = OutputFileRecord(job_id=job.job_id, is_primary=True, stem='A-101',
                                    filename='A-101.pdf', relative_path='PDF/A-101.pdf',
                                    fmt='pdf', state=STATE_ISSUED, size_bytes=1000,
                                    hash_sha256='dummyhash')
        manifest = create_manifest(user='omar', jobs=[job], files=[file_rec])
        members = [{
            'sheet_id': 101,
            'unique_id': 'uid-101',
            'number': 'A-101',
            'name': 'Ground Floor Plan',
            'collection': 'Architecture',
            'revision': 'P01',
            'revision_on_sheet': 'P01',
        }]

        # First write succeeds
        saved_path = record_issue(issue, manifest, members)
        self.assertTrue(os.path.isfile(saved_path))
        self.assertTrue(saved_path.endswith('{0}.json'.format(issue['issue_id'])))

        with open(saved_path, 'rb') as fp:
            saved_data = json.loads(fp.read().decode('utf-8'))
        self.assertEqual(saved_data['issue_id'], issue['issue_id'])
        self.assertEqual(len(saved_data['members']), 1)
        self.assertEqual(saved_data['members'][0]['number'], 'A-101')

        # Second write is strictly refused
        with self.assertRaises(ValueError) as ctx:
            record_issue(issue, manifest, members)
        self.assertIn('immutable', str(ctx.exception).lower())

    def test_hash_files_when_manifest_lacks_it(self):
        issue = new_issue(
            self.test_root, 'Review', 'Client', 'omar', 'Model A', 'key-a')
        os.makedirs(issue['folder'])

        # Create actual primary export file on disk
        target_file_rel = 'PDF/A-101.pdf'
        target_file_abs = os.path.join(issue['folder'], target_file_rel)
        os.makedirs(os.path.dirname(target_file_abs))
        file_content = b'%PDF-1.4 Mock Sheet Content for hashing test\n'
        with open(target_file_abs, 'wb') as fp:
            fp.write(file_content)

        expected_hash = hashlib.sha256(file_content).hexdigest()
        expected_size = len(file_content)

        job = ExportJob('pdf', [101], 'A-101')
        file_rec = OutputFileRecord(job_id=job.job_id, is_primary=True, stem='A-101',
                                    filename='A-101.pdf', relative_path=target_file_rel,
                                    fmt='pdf', state=STATE_ISSUED,
                                    size_bytes=None, hash_sha256=None)
        manifest = create_manifest(user='omar', jobs=[job], files=[file_rec])
        members = [{
            'sheet_id': 101,
            'unique_id': 'uid-101',
            'number': 'A-101',
            'name': 'Ground Floor Plan',
            'collection': 'Architecture',
            'revision': '01',
            'revision_on_sheet': '01',
        }]

        saved_path = record_issue(issue, manifest, members)
        with open(saved_path, 'rb') as fp:
            data = json.loads(fp.read().decode('utf-8'))

        recorded_file = data['manifest']['files'][0]
        self.assertEqual(recorded_file['hash_sha256'], expected_hash)
        self.assertEqual(recorded_file['size_bytes'], expected_size)


class RegenerateRegisterTests(unittest.TestCase):
    def setUp(self):
        self.test_root = tempfile.mkdtemp(prefix='bainona_regen_test_')

    def tearDown(self):
        shutil.rmtree(self.test_root, ignore_errors=True)

    def test_regenerate_builds_both_sheets_and_rereads(self):
        issue = new_issue(
            self.test_root, 'Tender', 'Contractor', 'omar', 'Hospital Project', 'proj-1')
        job1 = ExportJob('pdf', [101], 'A-101')
        job2 = ExportJob('dwg', [102], 'A-102')

        f1 = OutputFileRecord(job_id=job1.job_id, is_primary=True, stem='A-101',
                              filename='A-101.pdf', relative_path='PDF/A-101.pdf',
                              fmt='pdf', state=STATE_ISSUED, size_bytes=54321,
                              hash_sha256='sha256_mock_1')
        f2 = OutputFileRecord(job_id=job2.job_id, is_primary=True, stem='A-102',
                              filename='A-102.dwg', relative_path='DWG/A-102.dwg',
                              fmt='dwg', state=STATE_FAILED, size_bytes=None,
                              hash_sha256=None, reason='Export timed out')

        manifest = create_manifest(user='omar', jobs=[job1, job2], files=[f1, f2])
        members = [
            {
                'sheet_id': 101,
                'unique_id': 'uid-101',
                'number': 'A-101',
                'name': 'Site Plan',
                'collection': 'Civil',
                'revision': 'R0',
                'revision_on_sheet': 'R0',
            },
            {
                'sheet_id': 102,
                'unique_id': 'uid-102',
                'number': 'A-102',
                'name': 'First Floor Plan',
                'collection': 'Architecture',
                'revision': 'R1',
                'revision_on_sheet': 'R1',
            },
        ]
        record_issue(issue, manifest, members)

        res = regenerate_register(self.test_root)
        self.assertEqual(res['status'], 'updated')
        self.assertIsNone(res['reason'])
        xlsx_path = res['path']
        self.assertTrue(os.path.isfile(xlsx_path))
        self.assertEqual(os.path.basename(xlsx_path), REGISTER_FILE_NAME)

        # Re-read via xlsx_core.read_workbook
        wb = read_workbook(xlsx_path)
        self.assertIn('Files', wb)
        self.assertIn('Members', wb)

        # Check Files sheet
        files_sheet = wb['Files']
        self.assertEqual(files_sheet[0], FILES_HEADERS)
        self.assertIn('not preserved', files_sheet[1][0].lower())
        # Data rows start at index 2
        self.assertEqual(len(files_sheet), 4)  # headers + note + 2 files

        row1 = files_sheet[2]
        self.assertEqual(row1[0], 'Hospital Project')  # Project
        self.assertEqual(row1[2], issue['issue_id'])   # Issue ID
        self.assertEqual(row1[7], 'Tender')            # Purpose
        self.assertEqual(row1[8], 'Contractor')        # Issued To
        self.assertEqual(row1[9], 'A-101')             # Sheet Number
        self.assertEqual(row1[10], 'Site Plan')        # Sheet Name
        self.assertEqual(row1[14], 'pdf')              # Format
        self.assertEqual(row1[15], 'PDF/A-101.pdf')    # Relative File
        self.assertEqual(row1[17], 'sha256_mock_1')    # Hash
        self.assertEqual(row1[18], STATE_ISSUED)       # Status

        row2 = files_sheet[3]
        self.assertEqual(row2[9], 'A-102')
        self.assertEqual(row2[14], 'dwg')
        self.assertEqual(row2[18], STATE_FAILED)

        # Check Members sheet
        members_sheet = wb['Members']
        self.assertEqual(members_sheet[0], MEMBERS_HEADERS)
        self.assertIn('not preserved', members_sheet[1][0].lower())
        self.assertEqual(len(members_sheet), 4)  # headers + note + 2 members

        m_row1 = members_sheet[2]
        self.assertEqual(m_row1[7], 'A-101')
        self.assertEqual(m_row1[8], 'Site Plan')
        self.assertEqual(m_row1[9], 'Civil')
        self.assertEqual(m_row1[12], '101')
        self.assertEqual(m_row1[13], 'uid-101')

    def test_an_unreadable_issue_record_is_reported(self):
        issue = new_issue(self.test_root, 'Review', 'Client', 'omar', 'Tower', 'k1')
        record_issue(issue, create_manifest(user='omar', jobs=[], files=[]), [])
        broken = os.path.join(self.test_root, REGISTER_DIR_NAME, 'issues', 'broken.json')
        with open(broken, 'w') as stream:
            stream.write('{half')
        result = regenerate_register(self.test_root)
        self.assertEqual(result['status'], 'updated')
        self.assertEqual(len(result['warnings']), 1)
        self.assertIn('broken.json', result['warnings'][0])

    def test_excel_lock_simulation_and_recovery(self):
        issue = new_issue(self.test_root, 'Review', 'Client', 'omar', 'Tower', 'k1')
        job = ExportJob('pdf', [1], 'A-1')
        f = OutputFileRecord(job_id=job.job_id, is_primary=True, stem='A-1',
                             filename='A-1.pdf', relative_path='A-1.pdf',
                             fmt='pdf', state=STATE_ISSUED, size_bytes=100,
                             hash_sha256='h1')
        manifest = create_manifest(user='omar', jobs=[job], files=[f])
        members = [{'sheet_id': 1, 'unique_id': 'u1', 'number': 'A-1', 'name': 'View',
                    'collection': '', 'revision': '1', 'revision_on_sheet': '1'}]
        record_issue(issue, manifest, members)

        # Initial successful generation
        res1 = regenerate_register(self.test_root)
        self.assertEqual(res1['status'], 'updated')
        is_pending, _ = pending_state(self.test_root)
        self.assertFalse(is_pending)

        # Simulate Excel lock on replace by monkeypatching os.replace
        original_replace = os.replace

        def locked_replace(src, dst):
            if dst.endswith('.xlsx'):
                raise PermissionError("[WinError 32] The process cannot access the file because it is being used by another process: '{0}'".format(dst))
            return original_replace(src, dst)

        os.replace = locked_replace
        try:
            res_locked = regenerate_register(self.test_root)
            self.assertEqual(res_locked['status'], 'update_pending')
            self.assertIn('locked by another application', res_locked['reason'])
            marker_file = os.path.join(self.test_root, REGISTER_DIR_NAME, PENDING_MARKER_NAME)
            self.assertTrue(os.path.isfile(marker_file))

            is_pending, reason = pending_state(self.test_root)
            self.assertTrue(is_pending)
            self.assertIn('locked', reason.lower())
        finally:
            os.replace = original_replace

        # Next run succeeds and clears the update_pending marker
        res_recovered = regenerate_register(self.test_root)
        self.assertEqual(res_recovered['status'], 'updated')
        self.assertIsNone(res_recovered['reason'])

        marker_file = os.path.join(self.test_root, REGISTER_DIR_NAME, PENDING_MARKER_NAME)
        self.assertFalse(os.path.exists(marker_file))
        is_pending, _ = pending_state(self.test_root)
        self.assertFalse(is_pending)

    def test_stale_lock_handling(self):
        register_dir = os.path.join(self.test_root, REGISTER_DIR_NAME)
        os.makedirs(register_dir)
        lock_path = os.path.join(register_dir, LOCK_FILE_NAME)

        # Create lock file with mtime 15 minutes in the past
        with open(lock_path, 'wb') as fp:
            fp.write(b"old_pid_12345")
        stale_time = time.time() - 900
        os.utime(lock_path, (stale_time, stale_time))

        res = regenerate_register(self.test_root)
        self.assertEqual(res['status'], 'updated')
        # Lock should be cleaned up after successful completion
        self.assertFalse(os.path.exists(lock_path))

    def test_active_lock_handling(self):
        register_dir = os.path.join(self.test_root, REGISTER_DIR_NAME)
        os.makedirs(register_dir)
        lock_path = os.path.join(register_dir, LOCK_FILE_NAME)

        # Create active lock file (now)
        with open(lock_path, 'wb') as fp:
            fp.write(b"active_pid_99999")

        res = regenerate_register(self.test_root)
        self.assertEqual(res['status'], 'update_pending')
        self.assertIn('locked', res['reason'].lower())
        is_pending, reason = pending_state(self.test_root)
        self.assertTrue(is_pending)

    def test_arabic_sheet_names_roundtrip(self):
        issue = new_issue(self.test_root, 'مراجعة', 'المالك', 'omar', 'مشروع البرج', 'ar-1')
        job = ExportJob('pdf', [201], 'AR-201')
        f = OutputFileRecord(job_id=job.job_id, is_primary=True, stem='AR-201',
                             filename='AR-201.pdf', relative_path='PDF/AR-201.pdf',
                             fmt='pdf', state=STATE_ISSUED, size_bytes=12000,
                             hash_sha256='hash_ar')
        manifest = create_manifest(user='omar', jobs=[job], files=[f])
        arabic_name = u"مسقط الطابق الأرضي - العام"
        arabic_collection = u"المعمارية"
        members = [{
            'sheet_id': 201,
            'unique_id': 'uid-ar-1',
            'number': 'AR-201',
            'name': arabic_name,
            'collection': arabic_collection,
            'revision': 'P01',
            'revision_on_sheet': 'P01',
        }]

        record_issue(issue, manifest, members)
        res = regenerate_register(self.test_root)
        self.assertEqual(res['status'], 'updated')

        wb = read_workbook(res['path'])
        files_data = wb['Files']
        members_data = wb['Members']

        # Verify Arabic text in Files sheet
        self.assertEqual(files_data[2][10], arabic_name)
        self.assertEqual(files_data[2][11], arabic_collection)

        # Verify Arabic text in Members sheet
        self.assertEqual(members_data[2][8], arabic_name)
        self.assertEqual(members_data[2][9], arabic_collection)

    def test_two_issues_same_day_manifests_and_register(self):
        fixed_dt = datetime.datetime(2026, 11, 16, 9, 30, 0)
        issue1 = new_issue(self.test_root, 'Internal Review', 'QA', 'omar', 'Mall', 'mall-1', now=fixed_dt)
        issue2 = new_issue(self.test_root, 'Client Submission', 'Client', 'omar', 'Mall', 'mall-1', now=fixed_dt)

        job1 = ExportJob('pdf', [1], 'A-01')
        f1 = OutputFileRecord(job_id=job1.job_id, is_primary=True, stem='A-01',
                              filename='A-01.pdf', relative_path='PDF/A-01.pdf',
                              fmt='pdf', state=STATE_ISSUED, size_bytes=500, hash_sha256='h1')
        manifest1 = create_manifest(user='omar', jobs=[job1], files=[f1])
        members1 = [{'sheet_id': 1, 'unique_id': 'u1', 'number': 'A-01', 'name': 'Ground',
                     'collection': 'Arch', 'revision': '01', 'revision_on_sheet': '01'}]

        job2 = ExportJob('pdf', [2], 'A-02')
        f2 = OutputFileRecord(job_id=job2.job_id, is_primary=True, stem='A-02',
                              filename='A-02.pdf', relative_path='PDF/A-02.pdf',
                              fmt='pdf', state=STATE_ISSUED, size_bytes=600, hash_sha256='h2')
        manifest2 = create_manifest(user='omar', jobs=[job2], files=[f2])
        members2 = [{'sheet_id': 2, 'unique_id': 'u2', 'number': 'A-02', 'name': 'First',
                     'collection': 'Arch', 'revision': '01', 'revision_on_sheet': '01'}]

        p1 = record_issue(issue1, manifest1, members1)
        p2 = record_issue(issue2, manifest2, members2)

        self.assertNotEqual(p1, p2)
        self.assertTrue(os.path.isfile(p1))
        self.assertTrue(os.path.isfile(p2))

        res = regenerate_register(self.test_root)
        self.assertEqual(res['status'], 'updated')

        wb = read_workbook(res['path'])
        # 1 header + 1 note + 2 file records = 4 rows
        self.assertEqual(len(wb['Files']), 4)
        # 1 header + 1 note + 2 member records = 4 rows
        self.assertEqual(len(wb['Members']), 4)

        sheet_numbers = [wb['Files'][2][9], wb['Files'][3][9]]
        self.assertIn('A-01', sheet_numbers)
        self.assertIn('A-02', sheet_numbers)


if __name__ == '__main__':
    unittest.main()
