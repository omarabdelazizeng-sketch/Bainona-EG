#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for Sheet Studio W1-W4 wiring:
- Excel import-staging mapping (fake window staging edits from read_sheet_workbook)
- Format suitability rules (3D-only for NWC/IFC, status 'Not supported for this format')
- Default folders by format
- Profile round trip of all new options
- Issue flow ordering (new_issue -> run_export -> record -> regenerate, and update_pending)
- Schedules job creation (grouping into single workbook)
"""
import copy
import datetime
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.export_profiles import (
    DEFAULT_FOLDER_BY_FORMAT,
    default_profile,
    normalize_profile,
    save_profile,
    load_profile,
)
from bainona.export_queue import (
    build_export_rows,
    group_schedules_rows,
    is_format_supported,
    queue_to_jobs,
)
from bainona.issue_register import (
    new_issue,
    record_issue,
    regenerate_register,
    pending_state,
    issue_folder_name,
)
from bainona.sheet_xlsx import build_sheet_workbook, read_sheet_workbook
from bainona.schedule_xlsx import read_schedule, write_schedules_workbook


class FakeWindow(object):
    """Minimal fake window tracking staged edits from Excel import."""

    def __init__(self, snapshot):
        self._snapshot = snapshot
        self._edits = {}
        self._row_by_id = dict((r['id'], r) for r in snapshot.get('rows', []))
        self._staged_count = 0

    def _stage_cell(self, row, key, value, refresh=False):
        sid = row['id']
        orig = row.get('params', {}).get(key, '')
        if value == orig:
            self._edits.pop((sid, key), None)
        else:
            self._edits[(sid, key)] = {
                'id': sid,
                'key': key,
                'value': value,
                'original': orig,
                'unique_id': row.get('unique_id', ''),
            }


class FakeExportAdapter(object):
    def __init__(self):
        self.exported = []

    def export(self, job, staging_dir):
        created = []
        for mid in job.member_ids:
            fname = "{0}_{1}.{2}".format(job.primary_stem, mid, job.format)
            fpath = os.path.join(staging_dir, fname)
            with open(fpath, 'wb') as fp:
                fp.write(b'exported content')
            created.append(fpath)
            self.exported.append((job.format, mid, fpath))
        return created


class TestPhaseWires(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -------------------------------------------------------------------------
    # 1. Import-staging mapping
    # -------------------------------------------------------------------------
    def test_import_staging_mapping(self):
        snapshot = {
            'title': 'Test Project',
            'document_key': 'Test_Project.rvt',
            'edit_keys': {'number': 'builtin:number', 'name': 'builtin:name'},
            'parameters': [
                {'key': 'builtin:number', 'name': 'Sheet Number', 'type': 'String', 'storage_type': 'String', 'is_readonly': False},
                {'key': 'builtin:name', 'name': 'Sheet Name', 'type': 'String', 'storage_type': 'String', 'is_readonly': False},
            ],
            'rows': [
                {
                    'id': 101,
                    'unique_id': 'uid-101',
                    'number': 'A-101',
                    'name': 'Ground Floor',
                    'params': {'builtin:number': 'A-101', 'builtin:name': 'Ground Floor'},
                    'readonly_parameters': [],
                },
                {
                    'id': 102,
                    'unique_id': 'uid-102',
                    'number': 'A-102',
                    'name': 'First Floor',
                    'params': {'builtin:number': 'A-102', 'builtin:name': 'First Floor'},
                    'readonly_parameters': [],
                },
            ],
        }

        xlsx_path = os.path.join(self.tmp, 'test_sheets.xlsx')
        build_sheet_workbook(snapshot, ['builtin:number', 'builtin:name'], xlsx_path)
        self.assertTrue(os.path.exists(xlsx_path))

        # Perform read without edits
        read_res = read_sheet_workbook(xlsx_path, snapshot)
        self.assertEqual(len(read_res['edits']), 0)
        self.assertEqual(len(read_res['problems']), 0)

        # Build modified snapshot as if modified in Excel
        modified_snapshot = copy.deepcopy(snapshot)
        modified_snapshot['rows'][0]['name'] = 'Ground Floor Plan (Edited)'
        modified_snapshot['rows'][0]['params']['builtin:name'] = 'Ground Floor Plan (Edited)'
        build_sheet_workbook(modified_snapshot, ['builtin:number', 'builtin:name'], xlsx_path)

        read_res = read_sheet_workbook(xlsx_path, snapshot)
        edits = read_res['edits']
        self.assertEqual(len(edits), 1)
        self.assertEqual(edits[0]['id'], 101)
        self.assertEqual(edits[0]['key'], 'builtin:name')
        self.assertEqual(edits[0]['value'], 'Ground Floor Plan (Edited)')
        self.assertEqual(edits[0]['original'], 'Ground Floor')

        # Stage into FakeWindow
        window = FakeWindow(snapshot)
        for edit in edits:
            row = window._row_by_id.get(edit['id'])
            if row:
                window._stage_cell(row, edit['key'], edit['value'])

        self.assertIn((101, 'builtin:name'), window._edits)
        staged = window._edits[(101, 'builtin:name')]
        self.assertEqual(staged['value'], 'Ground Floor Plan (Edited)')
        self.assertEqual(staged['original'], 'Ground Floor')
        self.assertEqual(staged['unique_id'], 'uid-101')

    def test_import_blocked_for_different_model(self):
        snapshot = {
            'title': 'Original Model',
            'document_key': 'Original.rvt',
            'parameters': [],
            'rows': [],
        }
        xlsx_path = os.path.join(self.tmp, 'other_model.xlsx')
        build_sheet_workbook(snapshot, [], xlsx_path)

        # Attempt to read with a different model key
        different_snapshot = {
            'title': 'Different Model',
            'document_key': 'Different.rvt',
            'parameters': [],
            'rows': [],
        }
        res = read_sheet_workbook(xlsx_path, different_snapshot)
        self.assertTrue(any('Cannot import into current document' in p for p in res['problems']))

    # -------------------------------------------------------------------------
    # 2. Format suitability rules (3D-only for NWC/IFC)
    # -------------------------------------------------------------------------
    def test_format_suitability_rules(self):
        view_3d = {'source': 'view', 'id': 1, 'view_type': 'ThreeD', 'name': '{3D}'}
        view_2d = {'source': 'view', 'id': 2, 'view_type': 'FloorPlan', 'name': 'Level 1'}
        sheet = {'source': 'sheet', 'id': 3, 'number': 'A-101', 'name': 'Plan'}
        sched = {'source': 'view', 'id': 4, 'view_type': 'Schedule', 'is_schedule': True, 'name': 'Door Schedule'}

        # 3D view accepts NWC and IFC
        self.assertTrue(is_format_supported(view_3d, 'nwc'))
        self.assertTrue(is_format_supported(view_3d, 'ifc'))
        self.assertTrue(is_format_supported(view_3d, 'image'))
        self.assertTrue(is_format_supported(view_3d, 'dwf'))
        self.assertTrue(is_format_supported(view_3d, 'dgn'))
        self.assertFalse(is_format_supported(view_3d, 'schedules'))

        # 2D view rejects NWC and IFC
        self.assertFalse(is_format_supported(view_2d, 'nwc'))
        self.assertFalse(is_format_supported(view_2d, 'ifc'))
        self.assertTrue(is_format_supported(view_2d, 'image'))
        self.assertTrue(is_format_supported(view_2d, 'dwf'))
        self.assertTrue(is_format_supported(view_2d, 'dgn'))

        # Sheet rejects NWC and IFC
        self.assertFalse(is_format_supported(sheet, 'nwc'))
        self.assertFalse(is_format_supported(sheet, 'ifc'))
        self.assertTrue(is_format_supported(sheet, 'image'))
        self.assertTrue(is_format_supported(sheet, 'dwf'))
        self.assertTrue(is_format_supported(sheet, 'dgn'))

        # Schedule only accepts schedules
        self.assertTrue(is_format_supported(sched, 'schedules'))
        self.assertFalse(is_format_supported(sched, 'pdf'))
        self.assertFalse(is_format_supported(sched, 'dwg'))
        self.assertFalse(is_format_supported(sched, 'nwc'))

    def test_build_export_rows_marks_unsuitable(self):
        sources = [
            {'source': 'sheet', 'id': 1, 'unique_id': 'u1', 'number': 'A-101', 'name': 'Plan', 'ticked': True},
            {'source': 'view', 'id': 2, 'unique_id': 'u2', 'number': '', 'name': '{3D}', 'view_type': 'ThreeD', 'ticked': True},
            {'source': 'view', 'id': 3, 'unique_id': 'u3', 'number': '', 'name': 'Plan View', 'view_type': 'FloorPlan', 'ticked': True},
        ]
        formats = ['nwc', 'ifc', 'image']
        rows = build_export_rows(sources, formats, '{Sheet Number}', {}, self.tmp, {})

        sheet_nwc = next((r for r in rows if r['source_id'] == 1 and r['format'] == 'nwc'), None)
        self.assertIsNotNone(sheet_nwc)
        self.assertTrue(sheet_nwc['unsuitable'])
        self.assertFalse(sheet_nwc['is_selected'])
        self.assertEqual(sheet_nwc['status'], 'Not supported for this format')

        view_3d_nwc = next((r for r in rows if r['source_id'] == 2 and r['format'] == 'nwc'), None)
        self.assertIsNotNone(view_3d_nwc)
        self.assertFalse(view_3d_nwc.get('unsuitable', False))
        self.assertNotEqual(view_3d_nwc['status'], 'Not supported for this format')

        view_2d_ifc = next((r for r in rows if r['source_id'] == 3 and r['format'] == 'ifc'), None)
        self.assertIsNotNone(view_2d_ifc)
        self.assertTrue(view_2d_ifc['unsuitable'])
        self.assertFalse(view_2d_ifc['is_selected'])
        self.assertEqual(view_2d_ifc['status'], 'Not supported for this format')

    # -------------------------------------------------------------------------
    # 3. Default folders
    # -------------------------------------------------------------------------
    def test_default_folders_by_format(self):
        expected = {
            'pdf': '02 PDF',
            'dwg': '01 CAD',
            'dgn': '01 CAD',
            'dwf': '03 DWF',
            'image': '04 Images',
            'nwc': '05 Models',
            'ifc': '05 Models',
            'schedules': '06 Schedules',
        }
        for fmt, folder in expected.items():
            self.assertEqual(DEFAULT_FOLDER_BY_FORMAT.get(fmt), folder)

    # -------------------------------------------------------------------------
    # 4. Profile round trip of new options
    # -------------------------------------------------------------------------
    def test_profile_round_trip_of_new_options(self):
        prof = default_profile()
        self.assertIn('dgn_options', prof)
        self.assertIn('dwf_options', prof)
        self.assertIn('image_options', prof)
        self.assertIn('nwc_options', prof)
        self.assertIn('ifc_options', prof)
        self.assertIn('schedules_options', prof)
        self.assertIn('issue_options', prof)

        # Modify values
        prof['dgn_options']['dgn_setup_name'] = 'CustomDGN'
        prof['dwf_options']['dwf_image_quality'] = 'Medium'
        prof['image_options']['image_type'] = 'JPEG'
        prof['image_options']['image_resolution'] = 'DPI_600'
        prof['nwc_options']['coordinates'] = 'Internal'
        prof['ifc_options']['ifc_version'] = 'IFC2x3 CV2'
        prof['ifc_options']['export_base_quantities'] = True
        prof['schedules_options']['placed_schedules'] = False
        prof['issue_options']['record'] = True
        prof['issue_options']['purpose'] = 'For approval'
        prof['issue_options']['issued_to'] = 'Consultant'

        normalized, msg = normalize_profile(prof)
        self.assertEqual(normalized['dgn_options']['dgn_setup_name'], 'CustomDGN')
        self.assertEqual(normalized['dwf_options']['dwf_image_quality'], 'Medium')
        self.assertEqual(normalized['image_options']['image_type'], 'JPEG')
        self.assertEqual(normalized['nwc_options']['coordinates'], 'Internal')
        self.assertEqual(normalized['ifc_options']['ifc_version'], 'IFC2x3 CV2')
        self.assertTrue(normalized['ifc_options']['export_base_quantities'])
        self.assertFalse(normalized['schedules_options']['placed_schedules'])
        self.assertTrue(normalized['issue_options']['record'])
        self.assertEqual(normalized['issue_options']['purpose'], 'For approval')
        self.assertEqual(normalized['issue_options']['issued_to'], 'Consultant')

        # Test save and load
        save_profile('TestProfile', normalized, base_dir=self.tmp)
        loaded, load_msg = load_profile('TestProfile', base_dir=self.tmp)
        self.assertEqual(loaded['dgn_options'], normalized['dgn_options'])
        self.assertEqual(loaded['ifc_options'], normalized['ifc_options'])
        self.assertEqual(loaded['issue_options'], normalized['issue_options'])

    # -------------------------------------------------------------------------
    # 5. Issue flow ordering & update_pending path
    # -------------------------------------------------------------------------
    def test_issue_flow_ordering(self):
        issue_root = os.path.join(self.tmp, 'IssueRoot')
        os.makedirs(issue_root)

        # 1. new_issue
        now = datetime.datetime(2026, 11, 16, 10, 0, 0)
        issue = new_issue(
            issue_root=issue_root,
            purpose='Tender',
            issued_to='Contractor',
            user='TestUser',
            model_title='Bainona Tower',
            model_key='Tower.rvt',
            now=now,
        )
        self.assertIn('2026-11-16 Tender', os.path.basename(issue['folder']))

        # 2. Simulate export creating a file in issue['folder']
        os.makedirs(issue['folder'], exist_ok=True)
        exported_file = os.path.join(issue['folder'], 'A-101.pdf')
        with open(exported_file, 'wb') as fp:
            fp.write(b'%PDF-1.4 simulated pdf data')

        manifest = {
            'issue_id': issue['issue_id'],
            'files': [
                {
                    'job_id': 'job-1',
                    'is_primary': True,
                    'relative_path': 'A-101.pdf',
                    'filename': 'A-101.pdf',
                    'state': 'exported',
                    'size_bytes': len(b'%PDF-1.4 simulated pdf data'),
                    'duration_s': 0.5,
                    'stem': 'A-101',
                    'format': 'pdf',
                }
            ],
            'errors': [],
        }

        members = [
            {
                'sheet_id': 101,
                'unique_id': 'uid-101',
                'number': 'A-101',
                'name': 'Ground Floor',
                'collection': 'Architecture',
                'revision': 'P01',
                'revision_on_sheet': 'P01',
            }
        ]

        # 3. record_issue
        manifest_path = record_issue(issue, manifest, members)
        self.assertTrue(os.path.isfile(manifest_path))

        # 4. regenerate_register
        reg_res = regenerate_register(issue_root)
        self.assertEqual(reg_res['status'], 'updated')
        register_xlsx = os.path.join(issue_root, 'Issue Register.xlsx')
        self.assertTrue(os.path.isfile(register_xlsx))

        # pending_state should be False
        is_pending, reason = pending_state(issue_root)
        self.assertFalse(is_pending)

    def test_issue_flow_update_pending(self):
        issue_root = os.path.join(self.tmp, 'IssueRootPending')
        os.makedirs(issue_root)

        issue = new_issue(
            issue_root=issue_root,
            purpose='Information',
            issued_to='Client',
            user='TestUser',
            model_title='Model',
            model_key='Model.rvt',
        )

        manifest = {'issue_id': issue['issue_id'], 'files': [], 'errors': []}
        record_issue(issue, manifest, [])

        # Lock the destination register file so rewrite cannot replace it
        register_xlsx = os.path.join(issue_root, 'Issue Register.xlsx')
        # Create file and keep open exclusive
        with open(register_xlsx, 'wb') as lock_fp:
            # Under Windows, keeping open in write mode locks it
            reg_res = regenerate_register(issue_root)

        # It should report update_pending
        self.assertEqual(reg_res['status'], 'update_pending')
        is_pending, reason = pending_state(issue_root)
        self.assertTrue(is_pending)
        self.assertIn('Excel', reason)

    # -------------------------------------------------------------------------
    # 6. Schedules job creation
    # -------------------------------------------------------------------------
    def test_schedules_job_creation(self):
        sched_rows = [
            {
                'key': 'sched:1',
                'row_keys': ['sched:1'],
                'source_id': 1,
                'unique_id': 'sched:1',
                'member_ids': [1],
                'format': 'schedules',
                'name': 'Door Schedule',
                'stem': 'Door Schedule',
                'folder': '06 Schedules',
                'is_selected': True,
                'source_ticked': True,
                'unsuitable': False,
            },
            {
                'key': 'sched:2',
                'row_keys': ['sched:2'],
                'source_id': 2,
                'unique_id': 'sched:2',
                'member_ids': [2],
                'format': 'schedules',
                'name': 'Window Schedule',
                'stem': 'Window Schedule',
                'folder': '06 Schedules',
                'is_selected': True,
                'source_ticked': True,
                'unsuitable': False,
            },
        ]

        now = datetime.datetime(2026, 11, 16)
        grouped = group_schedules_rows(sched_rows, root=self.tmp, model_title='Tower', now=now)
        self.assertEqual(len(grouped), 1)
        row = grouped[0]
        self.assertEqual(row['key'], 'schedules:combined')
        self.assertEqual(row['member_ids'], [1, 2])
        self.assertEqual(row['format'], 'schedules')
        self.assertEqual(row['stem'], 'Tower Schedules 2026-11-16')
        self.assertEqual(row['folder'], '06 Schedules')
        self.assertEqual(row['filename'], 'Tower Schedules 2026-11-16.xlsx')

        jobs = queue_to_jobs(grouped, options={'schedules': {'placed_schedules': True}})
        self.assertEqual(len(jobs), 1)
        job = jobs[0]
        self.assertEqual(job['format'], 'xlsx')
        self.assertEqual(job['member_ids'], [1, 2])
        self.assertEqual(job['primary_stem'], 'Tower Schedules 2026-11-16')
        self.assertEqual(job['target_folder'], '06 Schedules')


if __name__ == '__main__':
    unittest.main(verbosity=2)
