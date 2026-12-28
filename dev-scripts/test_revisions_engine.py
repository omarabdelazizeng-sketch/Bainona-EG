#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for lib/bainona/revisions_engine.py (P6 Revisions engine)."""

import os
import sys
import unittest
from types import ModuleType

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.revisions_engine import (
    build_matrix,
    calculate_current_revision,
    stage_toggle,
    preview_current_revisions,
    collect_revisions,
    get_sheet_cloud_revision_ids,
    apply_revision_changes,
    create_revision,
)
from bainona.transactions import TransactionStatus


# =============================================================================
# Fake Revit Objects
# =============================================================================

class FakeElementId(object):
    def __init__(self, val):
        self.Value = int(val)
        self.IntegerValue = int(val)

    def __eq__(self, other):
        if hasattr(other, 'Value'):
            return self.Value == other.Value
        return self.Value == other

    def __hash__(self):
        return hash(self.Value)

    def __repr__(self):
        return 'ElementId({0})'.format(self.Value)


class FakeElement(object):
    def __init__(self, eid, name=''):
        self.Id = FakeElementId(eid)
        self.UniqueId = 'uid-{0}'.format(eid)
        self.Name = name
        self.IsValidObject = True
        self.GroupId = FakeElementId(-1)


class FakeRevision(FakeElement):
    def __init__(self, rid, seq, num, desc='', date='', issued=False, issued_to='', issued_by=''):
        FakeElement.__init__(self, rid, 'Rev {0}'.format(num))
        self.SequenceNumber = seq
        self.RevisionNumber = num
        self.Description = desc
        self.RevisionDate = date
        self.Issued = issued
        self.IssuedTo = issued_to
        self.IssuedBy = issued_by


class FakeRevisionCloud(FakeElement):
    def __init__(self, cid, rev_id, sheet_ids=None):
        FakeElement.__init__(self, cid, 'Cloud {0}'.format(cid))
        self.RevisionId = FakeElementId(rev_id)
        self._sheet_ids = [FakeElementId(s) for s in (sheet_ids or [])]

    def GetSheetIds(self):
        return self._sheet_ids


class FakeViewSheet(FakeElement):
    def __init__(self, sid, number='A-100', name='Test Sheet'):
        FakeElement.__init__(self, sid, name)
        self.SheetNumber = number
        self._additional_ids = []
        self._cloud_ids = []

    def GetAdditionalRevisionIds(self):
        return list(self._additional_ids)

    def SetAdditionalRevisionIds(self, ids):
        if any(i == FakeElementId(9999) for i in ids):
            raise ValueError('Invalid revision id 9999')
        self._additional_ids = [FakeElementId(i.Value if hasattr(i, 'Value') else i) for i in ids]

    def GetAllRevisionCloudIds(self):
        return list(self._cloud_ids)


class FakeLegacyViewSheet(FakeElement):
    def __init__(self, sid, number='A-100', name='Test Sheet'):
        FakeElement.__init__(self, sid, name)
        self.SheetNumber = number
        self._additional_ids = []

    def GetAdditionalRevisionIds(self):
        return list(self._additional_ids)

    def SetAdditionalRevisionIds(self, ids):
        self._additional_ids = [FakeElementId(i.Value if hasattr(i, 'Value') else i) for i in ids]


class FakeSubTransaction(object):
    def __init__(self, doc):
        self.doc = doc
        self.state = TransactionStatus.Uninitialized

    def Start(self):
        self.state = TransactionStatus.Started
        return TransactionStatus.Started

    def Commit(self):
        self.state = TransactionStatus.Committed
        return TransactionStatus.Committed

    def RollBack(self):
        self.state = TransactionStatus.RolledBack
        return TransactionStatus.RolledBack

    def GetStatus(self):
        return self.state


class FakeTransaction(FakeSubTransaction):
    def __init__(self, doc, name=''):
        FakeSubTransaction.__init__(self, doc)
        self.name = name

    def GetFailureHandlingOptions(self):
        return self

    def SetFailuresPreprocessor(self, p):
        pass

    def SetClearAfterRollback(self, val):
        pass

    def SetForcedModalHandling(self, val):
        pass

    def SetFailureHandlingOptions(self, opt):
        pass


class FakeTransactionGroup(FakeTransaction):
    def Assimilate(self):
        self.state = TransactionStatus.Committed
        return TransactionStatus.Committed


class FakeFilteredCollector(object):
    def __init__(self, doc, elements):
        self.doc = doc
        self.elements = list(elements)

    def OfClass(self, cls):
        filtered = [e for e in self.elements if isinstance(e, cls)]
        return FakeFilteredCollector(self.doc, filtered)

    def ToElements(self):
        return list(self.elements)

    def __iter__(self):
        return iter(self.elements)


class FakeDoc(object):
    def __init__(self):
        self.IsReadOnly = False
        self.IsWorkshared = False
        self.elements = {}
        self.next_id = 2000

    def GetElement(self, eid):
        val = eid.Value if hasattr(eid, 'Value') else int(eid)
        return self.elements.get(val)

    def Regenerate(self):
        pass


# =============================================================================
# Test Suite
# =============================================================================

class TestRevisionsPure(unittest.TestCase):

    def setUp(self):
        self.revisions = [
            {'id': 1, 'sequence': 1, 'number': '01', 'description': 'Concept', 'issued': True},
            {'id': 2, 'sequence': 2, 'number': '02', 'description': 'Tender', 'issued': True},
            {'id': 3, 'sequence': 3, 'number': '03', 'description': 'Construction', 'issued': False},
            {'id': 4, 'sequence': 4, 'number': '04', 'description': 'Site Instruction', 'issued': False},
        ]
        self.rows = [
            {
                'id': 101,
                'number': 'A-101',
                'name': 'Ground Floor Plan',
                'cloud_revision_ids': [1, 2],       # Rev 01, Rev 02 in clouds
                'additional_revision_ids': [3],     # Rev 03 additional
            },
            {
                'id': 102,
                'number': 'A-102',
                'name': 'First Floor Plan',
                'cloud_revision_ids': [],
                'additional_revision_ids': [2],     # Rev 02 additional
            },
            {
                'id': 103,
                'number': 'A-103',
                'name': 'Roof Plan',
                'cloud_revision_ids': [],
                'additional_revision_ids': [],
            }
        ]

    def test_build_matrix(self):
        result = build_matrix(self.rows, self.revisions)
        matrix = result['matrix']
        current = result['current_revisions']

        # Sheet 101: Rev 1 is cloud, Rev 2 is cloud, Rev 3 is additional, Rev 4 is none
        self.assertEqual(matrix[(101, 1)], 'cloud')
        self.assertEqual(matrix[(101, 2)], 'cloud')
        self.assertEqual(matrix[(101, 3)], 'additional')
        self.assertEqual(matrix[(101, 4)], 'none')
        # Current revision for 101: highest sequence is Rev 3 (seq 3)
        self.assertIsNotNone(current[101])
        self.assertEqual(current[101]['number'], '03')

        # Sheet 102: Rev 1 none, Rev 2 additional, Rev 3 none, Rev 4 none
        self.assertEqual(matrix[(102, 1)], 'none')
        self.assertEqual(matrix[(102, 2)], 'additional')
        self.assertEqual(matrix[(102, 3)], 'none')
        self.assertEqual(current[102]['number'], '02')

        # Sheet 103: all none, current revision is None
        self.assertEqual(matrix[(103, 1)], 'none')
        self.assertIsNone(current[103])

    def test_stage_toggle_cloud_locked(self):
        rev = self.revisions[2]  # Rev 03 (unissued)
        res = stage_toggle('cloud', rev)
        self.assertFalse(res['allowed'])
        self.assertEqual(res['state'], 'cloud')
        self.assertIn('cannot be removed', res['reason'])

    def test_stage_toggle_issued_locked(self):
        issued_rev = self.revisions[0]  # Rev 01 (issued)
        # Without allow_issued
        res1 = stage_toggle('none', issued_rev)
        self.assertFalse(res1['allowed'])
        self.assertIn('issued and cannot be modified', res1['reason'])

        # With allow_issued
        res2 = stage_toggle('none', issued_rev, options={'allow_issued': True})
        self.assertTrue(res2['allowed'])
        self.assertEqual(res2['state'], 'additional')

    def test_stage_toggle_normal_flow(self):
        unissued_rev = self.revisions[2]  # Rev 03
        # none -> additional
        res1 = stage_toggle('none', unissued_rev)
        self.assertTrue(res1['allowed'])
        self.assertEqual(res1['state'], 'additional')

        # additional -> none
        res2 = stage_toggle('additional', unissued_rev)
        self.assertTrue(res2['allowed'])
        self.assertEqual(res2['state'], 'none')

    def test_preview_current_revisions_after_changes(self):
        base = build_matrix(self.rows, self.revisions)
        matrix = base['matrix']

        # Sheet 101 currently has Rev 03 as current.
        # Stage addition of Rev 04 (seq 4):
        staged = {(101, 4): 'additional'}
        preview = preview_current_revisions(matrix, self.revisions, staged)
        self.assertEqual(preview[101]['number'], '04')

        # Stage removal of Rev 03: current drops back to Rev 02 (from clouds)
        staged_remove = {(101, 3): 'none'}
        preview_rem = preview_current_revisions(matrix, self.revisions, staged_remove)
        self.assertEqual(preview_rem[101]['number'], '02')


class TestRevisionsRevitActions(unittest.TestCase):

    def setUp(self):
        self.db = ModuleType('Autodesk.Revit.DB')
        self.db.TransactionStatus = TransactionStatus
        self.db.ElementId = FakeElementId
        self.db.ElementId.InvalidElementId = FakeElementId(-1)
        self.db.Transaction = FakeTransaction
        self.db.SubTransaction = FakeSubTransaction
        self.db.TransactionGroup = FakeTransactionGroup
        self.db.ViewSheet = FakeViewSheet
        self.db.Revision = FakeRevision
        self.db.Revision.Create = lambda doc: self._create_revision(doc)
        self.db.RevisionCloud = FakeRevisionCloud
        self.db.FilteredElementCollector = lambda doc: FakeFilteredCollector(doc, doc.elements.values())

        self.db.CheckoutStatus = type('CS', (), {'OwnedByOtherUser': 'OwnedByOtherUser'})
        self.db.WorksharingUtils = type('WU', (), {
            'GetCheckoutStatus': lambda doc, eid: 'Available',
            'GetWorksharingTooltipInfo': lambda doc, eid: None
        })

        autodesk = ModuleType('Autodesk')
        revit = ModuleType('Autodesk.Revit')
        revit.DB = self.db
        autodesk.Revit = revit
        sys.modules['Autodesk'] = autodesk
        sys.modules['Autodesk.Revit'] = revit
        sys.modules['Autodesk.Revit.DB'] = self.db

        self.doc = FakeDoc()

    def _create_revision(self, doc):
        doc.next_id += 1
        r = FakeRevision(doc.next_id, len([e for e in doc.elements.values() if isinstance(e, FakeRevision)]) + 1, 'Rev')
        doc.elements[doc.next_id] = r
        return r

    def test_collect_revisions_numbered_per_sheet(self):
        # Revit raises on RevisionNumber when numbering is per sheet (R3).
        class PerSheetRevision(FakeRevision):
            @property
            def RevisionNumber(self):
                raise RuntimeError('Revisions are numbered per sheet')

            @RevisionNumber.setter
            def RevisionNumber(self, value):
                pass
        self.doc.elements[1] = PerSheetRevision(1, 4, '', 'First', '2026-01-01', False)
        self.assertEqual([r['number'] for r in collect_revisions(self.doc)], ['Seq 4'])

    def test_collect_revisions(self):
        r1 = FakeRevision(1, 1, '01', 'First', '2026-01-01', True)
        r2 = FakeRevision(2, 2, '02', 'Second', '2026-02-01', False)
        self.doc.elements[1] = r1
        self.doc.elements[2] = r2

        revs = collect_revisions(self.doc)
        self.assertEqual(len(revs), 2)
        self.assertEqual(revs[0]['number'], '01')
        self.assertEqual(revs[1]['number'], '02')

    def test_get_sheet_cloud_revision_ids(self):
        # Sheet 101 has cloud 501 which belongs to Rev 1
        sheet = FakeViewSheet(101, 'A-101')
        cloud = FakeRevisionCloud(501, rev_id=1, sheet_ids=[101])
        sheet._cloud_ids = [501]

        self.doc.elements[101] = sheet
        self.doc.elements[501] = cloud

        # 1. Via sheet.GetAllRevisionCloudIds
        cloud_revs = get_sheet_cloud_revision_ids(self.doc, sheet)
        self.assertIn(1, cloud_revs)

        # 2. Fallback on older sheet class without GetAllRevisionCloudIds
        legacy_sheet = FakeLegacyViewSheet(102, 'A-102')
        cloud2 = FakeRevisionCloud(502, rev_id=2, sheet_ids=[102])
        self.doc.elements[102] = legacy_sheet
        self.doc.elements[502] = cloud2

        cloud_revs_fallback = get_sheet_cloud_revision_ids(self.doc, legacy_sheet)
        self.assertIn(2, cloud_revs_fallback)

    def test_apply_revision_changes_success(self):
        sheet = FakeViewSheet(101, 'A-101')
        sheet._additional_ids = [FakeElementId(1)]
        self.doc.elements[101] = sheet

        # Add rev 2, remove rev 1
        changes = {
            101: {'add': [2], 'remove': [1]}
        }
        report = apply_revision_changes(self.doc, changes)
        self.assertFalse(report['unresolved'])
        self.assertEqual(report['applied_edits'], [101])
        self.assertEqual(sheet.GetAdditionalRevisionIds(), [FakeElementId(2)])

    def test_apply_revision_changes_never_touch_cloud(self):
        sheet = FakeViewSheet(101, 'A-101')
        sheet._additional_ids = [FakeElementId(2)]
        cloud = FakeRevisionCloud(501, rev_id=1, sheet_ids=[101])
        sheet._cloud_ids = [501]

        self.doc.elements[101] = sheet
        self.doc.elements[501] = cloud

        # Attempt to remove rev 1 (which is cloud-derived) and add rev 3
        changes = {
            101: {'add': [3], 'remove': [1]}
        }
        report = apply_revision_changes(self.doc, changes)
        self.assertFalse(report['unresolved'])
        # Additional revisions now has [2, 3] (cloud rev 1 was not in additional, and was not touched)
        self.assertEqual(sorted([i.Value for i in sheet.GetAdditionalRevisionIds()]), [2, 3])

    def test_apply_revision_changes_failure_isolation(self):
        sheet1 = FakeViewSheet(101, 'A-101')
        sheet2 = FakeViewSheet(102, 'A-102')
        self.doc.elements[101] = sheet1
        self.doc.elements[102] = sheet2

        # Sheet 102 will fail with bad revision id 9999
        changes = {
            101: {'add': [1], 'remove': []},
            102: {'add': [9999], 'remove': []},
        }
        report = apply_revision_changes(self.doc, changes)
        self.assertFalse(report['unresolved'])
        self.assertEqual(report['applied_edits'], [101])
        self.assertIn(102, report['skipped'])
        self.assertIn('1 sheet updated · 1 row skipped', report['summary'])

    def test_create_revision(self):
        rid = create_revision(self.doc, description='Tender Issue', date='2026-11-16',
                              issued_to='Contractor', issued_by='Architect')
        rev = self.doc.GetElement(rid)
        self.assertEqual(rev.Description, 'Tender Issue')
        self.assertEqual(rev.RevisionDate, '2026-11-16')
        self.assertEqual(rev.IssuedTo, 'Contractor')
        self.assertEqual(rev.IssuedBy, 'Architect')


if __name__ == '__main__':
    unittest.main()
