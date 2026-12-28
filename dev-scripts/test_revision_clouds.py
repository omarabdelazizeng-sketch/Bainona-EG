#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for revision clouds logic and operations (RR-1)."""

import os
import sys
import unittest
from types import ModuleType

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.revision_clouds_logic import (
    make_revision_label,
    make_cloud_row,
    filter_clouds,
    count_clouds_per_revision,
    count_tags_per_revision,
    summarize_clouds,
    collect_revision_clouds,
    remove_revision_clouds,
)
from bainona.ids import id_int


# =============================================================================
# 1. PURE LOGIC TESTS
# =============================================================================

class TestRevisionCloudsLogic(unittest.TestCase):

    def test_make_revision_label(self):
        self.assertEqual(
            make_revision_label(1, 'A', 'Initial Issue'),
            'Seq 1 · Rev A · Initial Issue'
        )
        self.assertEqual(
            make_revision_label(2, '', 'Tender'),
            'Seq 2 · Tender'
        )
        self.assertEqual(
            make_revision_label(3, '01', ''),
            'Seq 3 · Rev 01'
        )
        self.assertEqual(
            make_revision_label(sequence=4),
            'Seq 4'
        )
        self.assertEqual(
            make_revision_label(),
            'Revision'
        )

    def test_make_cloud_row_sheet(self):
        row = make_cloud_row(
            cloud_id=101,
            revision_id=1,
            revision_label='Seq 1 · Rev A',
            owner_view_id=500,
            owner_view_name='A-101 — Floor Plan',
            owner_view_type='DrawingSheet',
            sheet_id=500,
            sheet_number='A-101',
            sheet_name='Floor Plan',
            tag_ids=[201, 202]
        )
        self.assertEqual(row['cloud_id'], 101)
        self.assertEqual(row['revision_id'], 1)
        self.assertEqual(row['revision_label'], 'Seq 1 · Rev A')
        self.assertEqual(row['owner_view_id'], 500)
        self.assertEqual(row['owner_view_type'], 'DrawingSheet')
        self.assertTrue(row['owner_is_sheet'])
        self.assertTrue(row['is_on_sheet'])
        self.assertEqual(row['sheet_number'], 'A-101')
        self.assertEqual(row['tag_ids'], [201, 202])

    def test_make_cloud_row_placed_view(self):
        row = make_cloud_row(
            cloud_id=102,
            revision_id=1,
            revision_label='Seq 1 · Rev A',
            owner_view_id=600,
            owner_view_name='Level 1 Plan',
            owner_view_type='FloorPlan',
            sheet_id=500,
            sheet_number='A-101',
            sheet_name='Floor Plan',
            tag_ids=[203],
            owner_is_sheet=False,
            is_on_sheet=True
        )
        self.assertEqual(row['cloud_id'], 102)
        self.assertFalse(row['owner_is_sheet'])
        self.assertTrue(row['is_on_sheet'])
        self.assertEqual(row['sheet_number'], 'A-101')
        self.assertEqual(row['tag_ids'], [203])

    def test_make_cloud_row_unplaced_view(self):
        row = make_cloud_row(
            cloud_id=103,
            revision_id=2,
            revision_label='Seq 2 · Rev B',
            owner_view_id=700,
            owner_view_name='Section 1',
            owner_view_type='Section',
            sheet_id=None,
            sheet_number='',
            sheet_name='',
            tag_ids=[]
        )
        self.assertEqual(row['cloud_id'], 103)
        self.assertFalse(row['owner_is_sheet'])
        self.assertFalse(row['is_on_sheet'])
        self.assertEqual(row['sheet_number'], '')
        self.assertEqual(row['tag_ids'], [])

    def _sample_clouds(self):
        return [
            # Rev 1 on sheet A-101
            make_cloud_row(1, 1, 'Rev A', owner_view_id=100, owner_view_type='DrawingSheet',
                           sheet_id=100, sheet_number='A-101', tag_ids=[10]),
            # Rev 1 in view on sheet A-101
            make_cloud_row(2, 1, 'Rev A', owner_view_id=200, owner_view_type='FloorPlan',
                           sheet_id=100, sheet_number='A-101', tag_ids=[20, 21]),
            # Rev 1 in unplaced view
            make_cloud_row(3, 1, 'Rev A', owner_view_id=300, owner_view_type='FloorPlan',
                           sheet_id=None, sheet_number='', tag_ids=[]),
            # Rev 2 on sheet A-102
            make_cloud_row(4, 2, 'Rev B', owner_view_id=400, owner_view_type='DrawingSheet',
                           sheet_id=400, sheet_number='A-102', tag_ids=[40]),
            # Rev 2 in view on sheet A-102
            make_cloud_row(5, 2, 'Rev B', owner_view_id=500, owner_view_type='Section',
                           sheet_id=400, sheet_number='A-102', tag_ids=[50]),
        ]

    def test_filter_clouds_by_revision(self):
        clouds = self._sample_clouds()
        # Single revision
        filtered_1 = filter_clouds(clouds, revision_ids=[1])
        self.assertEqual([c['cloud_id'] for c in filtered_1], [1, 2, 3])

        filtered_2 = filter_clouds(clouds, revision_ids=[2])
        self.assertEqual([c['cloud_id'] for c in filtered_2], [4, 5])

        # Multiple revisions
        filtered_both = filter_clouds(clouds, revision_ids=[1, 2])
        self.assertEqual(len(filtered_both), 5)

        # Non-matching revision
        # No revision ticked must never mean every cloud (R1, deleted 3 of 3 in Revit).
        self.assertEqual(filter_clouds(clouds, revision_ids=[]), [])
        self.assertEqual(len(filter_clouds(clouds, revision_ids=None)), len(clouds))
        filtered_none = filter_clouds(clouds, revision_ids=[999])
        self.assertEqual(len(filtered_none), 0)

    def test_filter_clouds_by_where(self):
        clouds = self._sample_clouds()

        # All
        all_clouds = filter_clouds(clouds, where='all')
        self.assertEqual(len(all_clouds), 5)

        # Sheets only (owner is sheet)
        sheets_only = filter_clouds(clouds, where='sheets')
        self.assertEqual([c['cloud_id'] for c in sheets_only], [1, 4])

        # Views only (owner is not sheet)
        views_only = filter_clouds(clouds, where='views')
        self.assertEqual([c['cloud_id'] for c in views_only], [2, 3, 5])

    def test_filter_clouds_by_sheet_numbers(self):
        clouds = self._sample_clouds()

        # Sheet A-101
        on_101 = filter_clouds(clouds, sheet_numbers=['A-101'])
        self.assertEqual([c['cloud_id'] for c in on_101], [1, 2])

        # Sheet A-102
        on_102 = filter_clouds(clouds, sheet_numbers=['A-102'])
        self.assertEqual([c['cloud_id'] for c in on_102], [4, 5])

        # Both sheets
        on_both = filter_clouds(clouds, sheet_numbers=['A-101', 'A-102'])
        self.assertEqual([c['cloud_id'] for c in on_both], [1, 2, 4, 5])

        # Unplaced (empty sheet number)
        unplaced = filter_clouds(clouds, sheet_numbers=[''])
        self.assertEqual([c['cloud_id'] for c in unplaced], [3])

    def test_filter_clouds_combined(self):
        clouds = self._sample_clouds()

        # Rev 1 + in views + on sheet A-101
        res = filter_clouds(clouds, revision_ids=[1], where='views', sheet_numbers=['A-101'])
        self.assertEqual([c['cloud_id'] for c in res], [2])

        # Rev 1 + on sheets + on sheet A-101
        res_sheet = filter_clouds(clouds, revision_ids=[1], where='sheets', sheet_numbers=['A-101'])
        self.assertEqual([c['cloud_id'] for c in res_sheet], [1])

        # Rev 2 + in views
        res_rev2_views = filter_clouds(clouds, revision_ids=[2], where='views')
        self.assertEqual([c['cloud_id'] for c in res_rev2_views], [5])

    def test_summary_helpers(self):
        clouds = self._sample_clouds()

        cloud_counts = count_clouds_per_revision(clouds)
        self.assertEqual(cloud_counts, {1: 3, 2: 2})

        tag_counts = count_tags_per_revision(clouds)
        # Rev 1 has cloud 1 (1 tag) + cloud 2 (2 tags) + cloud 3 (0 tags) = 3 tags
        # Rev 2 has cloud 4 (1 tag) + cloud 5 (1 tag) = 2 tags
        self.assertEqual(tag_counts, {1: 3, 2: 2})

        summary = summarize_clouds(clouds)
        self.assertEqual(summary['total_clouds'], 5)
        self.assertEqual(summary['total_tags'], 5)
        self.assertEqual(summary['by_revision'][1]['cloud_count'], 3)
        self.assertEqual(summary['by_revision'][1]['tag_count'], 3)
        self.assertEqual(summary['by_revision'][1]['cloud_ids'], [1, 2, 3])
        self.assertEqual(summary['by_revision'][2]['cloud_count'], 2)
        self.assertEqual(summary['by_revision'][2]['tag_count'], 2)


# =============================================================================
# 2. REVIT MOCK DATA STRUCTURES & TESTS
# =============================================================================

class MockElementId(object):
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


class MockElement(object):
    def __init__(self, eid, name=''):
        self.Id = MockElementId(eid)
        self.Name = name
        self.IsValidObject = True


class MockRevision(MockElement):
    def __init__(self, rid, seq, num, desc=''):
        MockElement.__init__(self, rid, 'Rev {0}'.format(num))
        self.SequenceNumber = seq
        self.RevisionNumber = num
        self.Description = desc


class MockView(MockElement):
    def __init__(self, vid, name, view_type='FloorPlan'):
        MockElement.__init__(self, vid, name)
        self.ViewType = view_type


class MockViewSheet(MockView):
    def __init__(self, sid, number, name):
        MockView.__init__(self, sid, name, view_type='DrawingSheet')
        self.SheetNumber = number
        self._additional_ids = []

    def GetAdditionalRevisionIds(self):
        return list(self._additional_ids)

    def SetAdditionalRevisionIds(self, ids):
        self._additional_ids = list(ids)

    def GetAllRevisionIds(self):
        return list(self._additional_ids)


class MockViewport(MockElement):
    def __init__(self, vpid, sheet_id, view_id):
        MockElement.__init__(self, vpid, 'Viewport')
        self.SheetId = MockElementId(sheet_id)
        self.ViewId = MockElementId(view_id)


class MockRevisionCloud(MockElement):
    def __init__(self, cid, revision_id, owner_view_id):
        MockElement.__init__(self, cid, 'Revision Cloud')
        self.RevisionId = MockElementId(revision_id)
        self.OwnerViewId = MockElementId(owner_view_id)


class MockTag(MockElement):
    def __init__(self, tid, tagged_cloud_ids):
        MockElement.__init__(self, tid, 'Revision Tag')
        self._tagged_ids = [MockElementId(c) for c in tagged_cloud_ids]

    def GetTaggedLocalElementIds(self):
        return list(self._tagged_ids)


class MockTransactionStatus:
    Uninitialized = 0
    Started = 1
    Committed = 2
    RolledBack = 3
    Pending = 4


class MockTransaction(object):
    def __init__(self, doc, name):
        self.doc = doc
        self.name = name
        self._status = MockTransactionStatus.Uninitialized

    def Start(self):
        self._status = MockTransactionStatus.Started
        return MockTransactionStatus.Started

    def Commit(self):
        if getattr(self.doc, '_fail_commit_pending', False):
            # Revit RETURNS Pending; bainona.transactions.commit turns it into CommitFailed.
            self._status = MockTransactionStatus.Pending
            return MockTransactionStatus.Pending
        if getattr(self.doc, '_fail_commit', False):
            self._status = MockTransactionStatus.RolledBack
            raise RuntimeError('Commit failed')
        self._status = MockTransactionStatus.Committed
        return MockTransactionStatus.Committed

    def RollBack(self):
        self._status = MockTransactionStatus.RolledBack
        return MockTransactionStatus.RolledBack

    def GetStatus(self):
        return self._status


class MockWorksharingUtils(object):
    @staticmethod
    def GetCheckoutStatus(doc, elem_id):
        eid = id_int(elem_id)
        if eid in getattr(doc, '_owned_by_others', set()):
            class Status:
                OwnedByOtherUser = 1
                OwnedByCurrentUser = 2
                NotOwned = 3
            return Status.OwnedByOtherUser
        class Status:
            OwnedByOtherUser = 1
            OwnedByCurrentUser = 2
            NotOwned = 3
        return Status.NotOwned

    @staticmethod
    def GetWorksharingTooltipInfo(doc, elem_id):
        class Info:
            Owner = 'OtherUser'
        return Info()


class MockDocument(object):
    def __init__(self):
        self.Title = 'Test Project'
        self.IsWorkshared = False
        self._elements = {}
        self._revisions = []
        self._views = []
        self._sheets = []
        self._viewports = []
        self._clouds = []
        self._tags = []
        self._owned_by_others = set()
        self._deleted_ids = []

    def GetElement(self, eid):
        val = id_int(eid)
        return self._elements.get(val)

    def Regenerate(self):
        pass

    def Delete(self, elem_ids):
        for eid in elem_ids:
            val = id_int(eid)
            self._deleted_ids.append(val)
            if val in self._elements:
                self._elements[val].IsValidObject = False


class TestRevitCloudOperations(unittest.TestCase):

    def setUp(self):
        # Set up a mock Autodesk.Revit.DB module
        db = ModuleType('Autodesk.Revit.DB')
        db.ElementId = MockElementId
        db.Transaction = MockTransaction
        db.TransactionStatus = MockTransactionStatus
        db.WorksharingUtils = MockWorksharingUtils
        db.CheckoutStatus = type('CS', (), {'OwnedByOtherUser': 1, 'OwnedByCurrentUser': 2, 'NotOwned': 3})
        db.ViewSheet = MockViewSheet
        db.Viewport = MockViewport
        db.Revision = MockRevision
        db.RevisionCloud = MockRevisionCloud
        db.BuiltInCategory = type('BIC', (), {'OST_RevisionCloudTags': 1234})

        class MockFEC(object):
            def __init__(self, doc):
                self.doc = doc
                self._items = []

            def OfClass(self, cls):
                if cls == MockRevision:
                    self._items = list(self.doc._revisions)
                elif cls == MockViewSheet:
                    self._items = list(self.doc._sheets)
                elif cls == MockViewport:
                    self._items = list(self.doc._viewports)
                elif cls == MockRevisionCloud:
                    self._items = list(self.doc._clouds)
                return self

            def OfCategory(self, cat):
                if cat == 1234:
                    self._items = list(self.doc._tags)
                return self

            def WhereElementIsNotElementType(self):
                return self

            def ToElements(self):
                return list(self._items)

            def __iter__(self):
                return iter(self._items)

        db.FilteredElementCollector = MockFEC

        autodesk = ModuleType('Autodesk')
        revit = ModuleType('Autodesk.Revit')
        revit.DB = db
        autodesk.Revit = revit

        self._old_modules = sys.modules.copy()
        sys.modules['Autodesk'] = autodesk
        sys.modules['Autodesk.Revit'] = revit
        sys.modules['Autodesk.Revit.DB'] = db

    def tearDown(self):
        for k in list(sys.modules.keys()):
            if k not in self._old_modules:
                del sys.modules[k]

    def _build_mock_model(self):
        doc = MockDocument()

        # Revisions
        r1 = MockRevision(10, 1, 'A', 'Initial Issue')
        r2 = MockRevision(20, 2, 'B', 'Tender')
        doc._revisions = [r1, r2]
        doc._elements[10] = r1
        doc._elements[20] = r2

        # Sheets
        s1 = MockViewSheet(100, 'A-101', 'Ground Floor')
        s2 = MockViewSheet(200, 'A-102', 'First Floor')
        doc._sheets = [s1, s2]
        doc._elements[100] = s1
        doc._elements[200] = s2

        # Views
        v1 = MockView(150, 'Plan Ground', 'FloorPlan')
        v2 = MockView(250, 'Plan First', 'FloorPlan')
        doc._views = [v1, v2]
        doc._elements[150] = v1
        doc._elements[250] = v2

        # Viewports
        vp1 = MockViewport(1000, 100, 150)
        vp2 = MockViewport(1001, 200, 250)
        doc._viewports = [vp1, vp2]
        doc._elements[1000] = vp1
        doc._elements[1001] = vp2

        # Revision Clouds:
        # c1 on sheet s1 (Rev 10)
        c1 = MockRevisionCloud(501, 10, 100)
        # c2 in view v1 placed on sheet s1 (Rev 10)
        c2 = MockRevisionCloud(502, 10, 150)
        # c3 on sheet s2 (Rev 20)
        c3 = MockRevisionCloud(503, 20, 200)
        doc._clouds = [c1, c2, c3]
        doc._elements[501] = c1
        doc._elements[502] = c2
        doc._elements[503] = c3

        # Revision Cloud Tags:
        t1 = MockTag(901, [501])
        t2 = MockTag(902, [502])
        doc._tags = [t1, t2]
        doc._elements[901] = t1
        doc._elements[902] = t2

        return doc

    def test_collect_revision_clouds(self):
        doc = self._build_mock_model()
        rows = collect_revision_clouds(doc)
        self.assertEqual(len(rows), 3)

        c1 = next(r for r in rows if r['cloud_id'] == 501)
        self.assertEqual(c1['revision_id'], 10)
        self.assertEqual(c1['revision_label'], 'Seq 1 · Rev A · Initial Issue')
        self.assertTrue(c1['owner_is_sheet'])
        self.assertTrue(c1['is_on_sheet'])
        self.assertEqual(c1['sheet_number'], 'A-101')
        self.assertEqual(c1['tag_ids'], [901])

        c2 = next(r for r in rows if r['cloud_id'] == 502)
        self.assertEqual(c2['revision_id'], 10)
        self.assertFalse(c2['owner_is_sheet'])
        self.assertTrue(c2['is_on_sheet'])
        self.assertEqual(c2['sheet_number'], 'A-101')
        self.assertEqual(c2['tag_ids'], [902])

        c3 = next(r for r in rows if r['cloud_id'] == 503)
        self.assertEqual(c3['revision_id'], 20)
        self.assertEqual(c3['sheet_number'], 'A-102')
        self.assertEqual(c3['tag_ids'], [])

    def test_remove_revision_clouds_all_for_revision(self):
        doc = self._build_mock_model()

        payload = {
            'revision_ids': [10],
            'where': 'all',
            'delete_tags': True
        }
        report = remove_revision_clouds(doc, payload)

        self.assertFalse(report['unresolved'])
        self.assertEqual(report['deleted_clouds'], 2)
        self.assertEqual(report['deleted_tags'], 2)
        self.assertIn('2 clouds deleted (2 tags)', report['summary'])

        # Verify clouds 501 and 502, and tags 901 and 902 were deleted
        self.assertIn(501, doc._deleted_ids)
        self.assertIn(502, doc._deleted_ids)
        self.assertIn(901, doc._deleted_ids)
        self.assertIn(902, doc._deleted_ids)

        # Cloud 503 (Rev 20) untouched
        self.assertNotIn(503, doc._deleted_ids)

        # Revision elements NEVER deleted!
        self.assertNotIn(10, doc._deleted_ids)
        self.assertNotIn(20, doc._deleted_ids)

    def _sheet_revisions_from_clouds(self, doc, sheet, view_ids):
        """Make sheet.GetAllRevisionIds behave like Revit: additional + live clouds."""
        def all_ids():
            ids = set(id_int(i) for i in sheet.GetAdditionalRevisionIds())
            for c in doc._clouds:
                if getattr(c, 'IsValidObject', True) and id_int(c.OwnerViewId) in view_ids:
                    ids.add(id_int(c.RevisionId))
            return [MockElementId(i) for i in sorted(ids)]
        sheet.GetAllRevisionIds = all_ids

    def test_remove_keeps_revision_on_sheet_schedule(self):
        doc = self._build_mock_model()
        s1 = doc._elements[100]
        self._sheet_revisions_from_clouds(doc, s1, (100, 150))
        report = remove_revision_clouds(doc, {'revision_ids': [10], 'where': 'all', 'delete_tags': True})
        self.assertEqual(report['deleted_clouds'], 2)
        self.assertEqual([id_int(i) for i in s1.GetAdditionalRevisionIds()], [10])
        self.assertEqual([id_int(i) for i in s1.GetAllRevisionIds()], [10])
        self.assertTrue(any(u'kept' in d for d in report['details']))

    def test_remove_with_no_revision_ticked_deletes_nothing(self):
        doc = self._build_mock_model()
        report = remove_revision_clouds(doc, {'revision_ids': [], 'where': 'all', 'delete_tags': True})
        self.assertEqual(report['deleted_clouds'], 0)
        self.assertEqual(len(doc._deleted_ids), 0)

    def test_remove_without_keep_drops_revision_from_sheet(self):
        doc = self._build_mock_model()
        s1 = doc._elements[100]
        self._sheet_revisions_from_clouds(doc, s1, (100, 150))
        remove_revision_clouds(doc, {'revision_ids': [10], 'where': 'all', 'keep_on_sheets': False})
        self.assertEqual(s1.GetAdditionalRevisionIds(), [])
        self.assertEqual(s1.GetAllRevisionIds(), [])

    def test_remove_revision_clouds_keep_tags(self):
        doc = self._build_mock_model()

        payload = {
            'revision_ids': [10],
            'where': 'all',
            'delete_tags': False
        }
        report = remove_revision_clouds(doc, payload)

        self.assertEqual(report['deleted_clouds'], 2)
        self.assertEqual(report['deleted_tags'], 0)
        self.assertIn(501, doc._deleted_ids)
        self.assertIn(502, doc._deleted_ids)
        self.assertNotIn(901, doc._deleted_ids)
        self.assertNotIn(902, doc._deleted_ids)

    def test_remove_revision_clouds_only_on_sheets(self):
        doc = self._build_mock_model()

        payload = {
            'revision_ids': [10],
            'where': 'sheets',
            'delete_tags': True
        }
        report = remove_revision_clouds(doc, payload)

        # Only c1 (501) was on a sheet; c2 was in a view on a sheet
        self.assertEqual(report['deleted_clouds'], 1)
        self.assertIn(501, doc._deleted_ids)
        self.assertNotIn(502, doc._deleted_ids)

    def test_remove_revision_clouds_worksharing_guard(self):
        doc = self._build_mock_model()
        doc.IsWorkshared = True
        # Cloud 501 is owned by another user
        doc._owned_by_others.add(501)

        payload = {
            'revision_ids': [10],
            'where': 'all',
            'delete_tags': True
        }
        report = remove_revision_clouds(doc, payload)

        # Cloud 501 should be skipped; cloud 502 deleted
        self.assertEqual(report['deleted_clouds'], 1)
        self.assertIn('1 cloud skipped', report['summary'])
        self.assertIn(502, doc._deleted_ids)
        self.assertNotIn(501, doc._deleted_ids)

    def test_remove_revision_clouds_pending_transaction(self):
        doc = self._build_mock_model()
        doc._fail_commit_pending = True

        payload = {
            'revision_ids': [10],
            'where': 'all',
            'delete_tags': True
        }
        report = remove_revision_clouds(doc, payload)

        self.assertTrue(report['unresolved'])
        self.assertIn('Pending', report['summary'])


if __name__ == '__main__':
    unittest.main()
