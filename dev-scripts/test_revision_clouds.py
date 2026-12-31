#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for revision clouds logic and operations (RR-1). Made-up data only.

The mocks follow what was measured in Revit 2024: Delete of a cloud on an issued revision
throws; a cloud's tags always go with it; GetSheetIds includes dependent views and is
empty for a legend; a grouped cloud goes only when its group type has one instance.
"""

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
    ISSUED,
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
        # New keys default from the old ones.
        self.assertEqual(row['sheet_ids'], [500])
        self.assertEqual(row['shown_ids'], [500])
        self.assertEqual(row['sheet_numbers'], ['A-101'])
        self.assertEqual(row['blocked'], u'')

    def test_make_cloud_row_unique_tags(self):
        row = make_cloud_row(1, 1, tag_ids=[7, 7, 8, 7])
        self.assertEqual(row['tag_ids'], [7, 8])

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
        self.assertEqual(row['sheet_ids'], [])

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

    def test_filter_clouds_by_sheet_ids(self):
        clouds = self._sample_clouds()
        self.assertEqual([c['cloud_id'] for c in filter_clouds(clouds, sheet_ids=[100])], [1, 2])
        self.assertEqual([c['cloud_id'] for c in filter_clouds(clouds, sheet_ids=[400, 100])], [1, 2, 4, 5])
        self.assertEqual(filter_clouds(clouds, sheet_ids=[]), [])
        self.assertEqual(len(filter_clouds(clouds, sheet_ids=None)), 5)
        # A cloud on several sheets matches any of them.
        many = make_cloud_row(9, 1, sheet_ids=[100, 400], sheet_numbers=['A-101', 'A-102'])
        self.assertEqual(len(filter_clouds([many], sheet_ids=[400])), 1)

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
        self.GroupId = MockElementId(-1)


class MockRevision(MockElement):
    def __init__(self, rid, seq, num, desc='', issued=False):
        MockElement.__init__(self, rid, 'Rev {0}'.format(num))
        self.SequenceNumber = seq
        self.RevisionNumber = num
        self.Description = desc
        self.RevisionDate = ''
        self.Issued = issued
        self.IssuedTo = ''
        self.IssuedBy = ''


class MockView(MockElement):
    def __init__(self, vid, name, view_type='FloorPlan', primary=-1):
        MockElement.__init__(self, vid, name)
        self.ViewType = view_type
        self._primary = primary

    def GetPrimaryViewId(self):
        return MockElementId(self._primary)


class MockViewSheet(MockView):
    def __init__(self, sid, number, name, doc=None):
        MockView.__init__(self, sid, name, view_type='DrawingSheet')
        self.SheetNumber = number
        self._additional_ids = []
        self._doc = doc

    def GetAdditionalRevisionIds(self):
        return list(self._additional_ids)

    def SetAdditionalRevisionIds(self, ids):
        doc = self._doc
        if doc is not None:
            if id_int(self.Id) in doc._refuse_keep:
                raise RuntimeError('this sheet refuses the change')
            doc._log(('additional', self, list(self._additional_ids)))
        self._additional_ids = list(ids)

    def GetAllRevisionIds(self):
        """Like Revit: additional revisions plus those of every live cloud shown on this sheet."""
        ids = set(id_int(i) for i in self._additional_ids)
        if self._doc is not None:
            for cloud in self._doc._clouds:
                if cloud.IsValidObject and id_int(self.Id) in [id_int(s) for s in cloud.GetSheetIds()]:
                    ids.add(id_int(cloud.RevisionId))
        return [MockElementId(i) for i in sorted(ids)]


class MockViewport(MockElement):
    def __init__(self, vpid, sheet_id, view_id):
        MockElement.__init__(self, vpid, 'Viewport')
        self.SheetId = MockElementId(sheet_id)
        self.ViewId = MockElementId(view_id)


class MockRevisionCloud(MockElement):
    def __init__(self, cid, revision_id, owner_view_id, doc=None, legend=False):
        MockElement.__init__(self, cid, 'Revision Cloud')
        self.RevisionId = MockElementId(revision_id)
        self.OwnerViewId = MockElementId(owner_view_id)
        self._doc = doc
        self._legend = legend
        self._broken = False

    def IsRevisionIssued(self):
        return bool(self._doc._elements[id_int(self.RevisionId)].Issued)

    def GetSheetIds(self):
        if self._broken:
            raise RuntimeError('cannot read this cloud')
        if self._legend or self._doc is None:
            return []  # A legend cloud puts no revision on a sheet.
        doc, owner = self._doc, id_int(self.OwnerViewId)
        if owner in [id_int(s.Id) for s in doc._sheets]:
            return [MockElementId(owner)]
        views = set([owner]) | set(id_int(v.Id) for v in doc._views if v._primary == owner)
        found = []
        for vp in doc._viewports:
            sid = id_int(vp.SheetId)
            if id_int(vp.ViewId) in views and sid not in found:
                found.append(sid)
        return [MockElementId(s) for s in found]


class MockTag(MockElement):
    def __init__(self, tid, tagged_cloud_ids):
        MockElement.__init__(self, tid, 'Revision Tag')
        self._tagged_ids = [MockElementId(c) for c in tagged_cloud_ids]

    def GetTaggedLocalElementIds(self):
        return list(self._tagged_ids)


class MockGroupType(object):
    def __init__(self, count):
        self.Groups = type('GroupSet', (), {'Size': count})()


class MockGroup(MockElement):
    def __init__(self, gid, count):
        MockElement.__init__(self, gid, 'Group')
        self.GroupType = MockGroupType(count)


class MockTransactionStatus:
    Uninitialized = 0
    Started = 1
    Committed = 2
    RolledBack = 3
    Pending = 4


class MockTransaction(object):
    """Records every change in a frame so a rollback really undoes it."""
    outer = True

    def __init__(self, doc, name=''):
        self.doc = doc
        self.name = name
        self._status = MockTransactionStatus.Uninitialized

    def Start(self):
        self.doc._frames.append([])
        self._status = MockTransactionStatus.Started
        return MockTransactionStatus.Started

    def Commit(self):
        if self.outer and getattr(self.doc, '_fail_commit_pending', False):
            # Revit RETURNS Pending; bainona.transactions.commit turns it into CommitFailed.
            self.doc._frames.pop()
            self._status = MockTransactionStatus.Pending
            return MockTransactionStatus.Pending
        if self.outer and getattr(self.doc, '_fail_commit', False):
            self._undo()
            self._status = MockTransactionStatus.RolledBack
            raise RuntimeError('Commit failed')
        frame = self.doc._frames.pop()
        if self.doc._frames:
            self.doc._frames[-1].extend(frame)
        self._status = MockTransactionStatus.Committed
        return MockTransactionStatus.Committed

    def _undo(self):
        for record in reversed(self.doc._frames.pop()):
            if record[0] == 'alive':
                record[1].IsValidObject = True
            else:
                record[1]._additional_ids = record[2]

    def RollBack(self):
        self._undo()
        self._status = MockTransactionStatus.RolledBack
        return MockTransactionStatus.RolledBack

    def GetStatus(self):
        return self._status


class MockSubTransaction(MockTransaction):
    outer = False

    def __init__(self, doc):
        MockTransaction.__init__(self, doc, 'sub')


class MockWorksharingUtils(object):
    @staticmethod
    def GetCheckoutStatus(doc, elem_id):
        return 1 if id_int(elem_id) in getattr(doc, '_owned_by_others', set()) else 3

    @staticmethod
    def GetWorksharingTooltipInfo(doc, elem_id):
        class Info:
            Owner = 'OtherUser'
        return Info()


class MockDocumentValidation(object):
    @staticmethod
    def CanDeleteElement(doc, elem_id):
        element = doc.GetElement(elem_id)
        if isinstance(element, MockRevisionCloud) and element.IsRevisionIssued():
            return False
        return id_int(elem_id) not in doc._undeletable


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
        self._undeletable = set()
        self._refuse_delete = set()
        self._refuse_keep = set()
        self._deleted_ids = []
        self._asked = []  # every id ever passed to Delete, also when it threw
        self._frames = []

    def add(self, element):
        self._elements[id_int(element.Id)] = element
        return element

    def _log(self, record):
        if self._frames:
            self._frames[-1].append(record)

    def GetElement(self, eid):
        val = id_int(eid)
        return self._elements.get(val)

    def Regenerate(self):
        pass

    def _refuses(self, element):
        if isinstance(element, MockRevisionCloud):
            if element.IsRevisionIssued():
                return True  # Measured: Delete of a cloud on an issued revision throws.
            group = self._elements.get(id_int(element.GroupId))
            if group is not None and group.GroupType.Groups.Size != 1:
                return True
        return id_int(element.Id) in self._refuse_delete

    def _kill(self, element):
        if element.IsValidObject:
            element.IsValidObject = False
            self._log(('alive', element))

    def Delete(self, elem_ids):
        ids = [id_int(e) for e in elem_ids]
        self._asked.extend(ids)
        for val in ids:
            element = self._elements.get(val)
            if element is None or not element.IsValidObject:
                raise RuntimeError('element {0} is not in the model'.format(val))
            if self._refuses(element):
                raise RuntimeError('element {0} cannot be deleted'.format(val))
        for val in ids:
            self._kill(self._elements[val])
            self._deleted_ids.append(val)
        for tag in self._tags:  # A cloud's tags always go with it.
            if any(id_int(t) in ids for t in tag._tagged_ids):
                self._kill(tag)


class TestRevitCloudOperations(unittest.TestCase):

    def setUp(self):
        # Set up a mock Autodesk.Revit.DB module
        db = ModuleType('Autodesk.Revit.DB')
        db.ElementId = MockElementId
        db.Transaction = MockTransaction
        db.SubTransaction = MockSubTransaction
        db.TransactionStatus = MockTransactionStatus
        db.WorksharingUtils = MockWorksharingUtils
        db.DocumentValidation = MockDocumentValidation
        db.CheckoutStatus = type('CS', (), {'OwnedByOtherUser': 1, 'OwnedByCurrentUser': 2, 'NotOwned': 3})
        db.View = MockView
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
                elif cls == MockView:
                    self._items = list(self.doc._views) + list(self.doc._sheets)
                elif cls == MockViewport:
                    self._items = list(self.doc._viewports)
                elif cls == MockRevisionCloud:
                    self._items = [c for c in self.doc._clouds if c.IsValidObject]
                return self

            def OfCategory(self, cat):
                if cat == 1234:
                    self._items = [t for t in self.doc._tags if t.IsValidObject]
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
        doc._revisions = [doc.add(MockRevision(10, 1, 'A', 'Initial Issue')),
                          doc.add(MockRevision(20, 2, 'B', 'Tender'))]

        # Sheets
        doc._sheets = [doc.add(MockViewSheet(100, 'A-101', 'Ground Floor', doc)),
                       doc.add(MockViewSheet(200, 'A-102', 'First Floor', doc))]

        # Views
        doc._views = [doc.add(MockView(150, 'Plan Ground', 'FloorPlan')),
                      doc.add(MockView(250, 'Plan First', 'FloorPlan'))]

        # Viewports
        doc._viewports = [doc.add(MockViewport(1000, 100, 150)), doc.add(MockViewport(1001, 200, 250))]

        # Revision Clouds:
        # c1 on sheet s1 (Rev 10), c2 in view v1 placed on sheet s1 (Rev 10), c3 on sheet s2 (Rev 20)
        doc._clouds = [doc.add(MockRevisionCloud(501, 10, 100, doc)),
                       doc.add(MockRevisionCloud(502, 10, 150, doc)),
                       doc.add(MockRevisionCloud(503, 20, 200, doc))]

        # Revision Cloud Tags:
        doc._tags = [doc.add(MockTag(901, [501])), doc.add(MockTag(902, [502]))]
        return doc

    def _row(self, rows, cid):
        return next(r for r in rows if r['cloud_id'] == cid)

    # ---------------------------------------------------------------- collect
    def test_collect_revision_clouds(self):
        doc = self._build_mock_model()
        rows = collect_revision_clouds(doc)
        self.assertEqual(len(rows), 3)

        c1 = self._row(rows, 501)
        self.assertEqual(c1['revision_id'], 10)
        self.assertEqual(c1['revision_label'], 'Seq 1 · Rev A · Initial Issue')
        self.assertTrue(c1['owner_is_sheet'])
        self.assertTrue(c1['is_on_sheet'])
        self.assertEqual(c1['sheet_number'], 'A-101')
        self.assertEqual(c1['tag_ids'], [901])
        self.assertEqual((c1['sheet_ids'], c1['shown_ids'], c1['sheet_numbers']), ([100], [100], ['A-101']))
        self.assertEqual(c1['blocked'], u'')

        c2 = self._row(rows, 502)
        self.assertEqual(c2['revision_id'], 10)
        self.assertFalse(c2['owner_is_sheet'])
        self.assertTrue(c2['is_on_sheet'])
        self.assertEqual(c2['sheet_number'], 'A-101')
        self.assertEqual(c2['tag_ids'], [902])
        self.assertEqual(c2['sheet_ids'], [100])

        c3 = self._row(rows, 503)
        self.assertEqual(c3['revision_id'], 20)
        self.assertEqual(c3['sheet_number'], 'A-102')
        self.assertEqual(c3['tag_ids'], [])

    def test_collect_view_on_two_sheets(self):
        doc = self._build_mock_model()
        doc._viewports.append(doc.add(MockViewport(1002, 200, 150)))
        c2 = self._row(collect_revision_clouds(doc), 502)
        self.assertEqual(c2['sheet_ids'], [100, 200])
        self.assertEqual(c2['shown_ids'], [100, 200])
        self.assertEqual(c2['sheet_numbers'], ['A-101', 'A-102'])

    def test_collect_dependent_view(self):
        doc = self._build_mock_model()
        # A dependent of view 150 is placed on A-102; a cloud drawn in it belongs to the primary.
        doc._views.append(doc.add(MockView(160, 'Plan Ground - Part 2', 'FloorPlan', primary=150)))
        doc._viewports.append(doc.add(MockViewport(1003, 200, 160)))
        c2 = self._row(collect_revision_clouds(doc), 502)
        self.assertEqual(c2['sheet_ids'], [100, 200])
        self.assertEqual(c2['shown_ids'], [100, 200])

    def test_collect_legend_cloud(self):
        doc = self._build_mock_model()
        doc._views.append(doc.add(MockView(170, 'Legend', 'Legend')))
        doc._viewports += [doc.add(MockViewport(1004, 100, 170)), doc.add(MockViewport(1005, 200, 170))]
        doc._clouds.append(doc.add(MockRevisionCloud(504, 20, 170, doc, legend=True)))
        legend = self._row(collect_revision_clouds(doc), 504)
        self.assertEqual(legend['sheet_ids'], [100, 200])  # It is seen on both sheets ...
        self.assertEqual(legend['shown_ids'], [])  # ... but puts its revision on neither.

    def test_collect_two_sheets_with_one_number_stay_apart(self):
        doc = self._build_mock_model()
        doc._sheets.append(doc.add(MockViewSheet(300, 'A-101', 'Ground Floor (other collection)', doc)))
        doc._clouds.append(doc.add(MockRevisionCloud(505, 10, 300, doc)))
        rows = collect_revision_clouds(doc)
        self.assertEqual([r['cloud_id'] for r in filter_clouds(rows, sheet_ids=[300])], [505])
        self.assertEqual([r['cloud_id'] for r in filter_clouds(rows, sheet_ids=[100])], [501, 502])
        report = remove_revision_clouds(doc, {'sheet_ids': [300], 'keep_on_sheets': False})
        self.assertEqual(report['deleted_cloud_ids'], [505])

    def test_collect_tag_counted_once(self):
        doc = self._build_mock_model()
        doc._tags.append(doc.add(MockTag(903, [501, 501])))
        c1 = self._row(collect_revision_clouds(doc), 501)
        self.assertEqual(c1['tag_ids'], [901, 903])

    def test_collect_blocked_reasons(self):
        doc = self._build_mock_model()
        doc._elements[20].Issued = True
        doc._elements[502].GroupId = MockElementId(7000)
        doc.add(MockGroup(7000, 2))
        rows = collect_revision_clouds(doc)
        self.assertEqual(self._row(rows, 503)['blocked'], ISSUED)
        self.assertIn(u'in a group placed 2 times', self._row(rows, 502)['blocked'])
        self.assertEqual(self._row(rows, 501)['blocked'], u'')
        doc.IsWorkshared = True
        doc._owned_by_others.update([501, 150])
        rows = collect_revision_clouds(doc)
        self.assertEqual(self._row(rows, 501)['blocked'], u'owned by OtherUser')
        doc._elements[502].GroupId = MockElementId(-1)
        self.assertIn(u'its view "Plan Ground" is owned by OtherUser', self._row(collect_revision_clouds(doc), 502)['blocked'])

    def test_collect_one_unreadable_cloud_keeps_the_others(self):
        doc = self._build_mock_model()
        doc._elements[502]._broken = True
        rows = collect_revision_clouds(doc)
        self.assertEqual(len(rows), 3)
        self.assertIn(u'could not be read', self._row(rows, 502)['blocked'])
        self.assertEqual(self._row(rows, 501)['blocked'], u'')
        report = remove_revision_clouds(doc, {'revision_ids': [10], 'keep_on_sheets': False})
        self.assertEqual(report['deleted_cloud_ids'], [501])
        self.assertNotIn(502, doc._asked)

    # ---------------------------------------------------------------- remove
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

    def test_remove_keeps_revision_on_sheet_schedule(self):
        doc = self._build_mock_model()
        s1 = doc._elements[100]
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
        self.assertIn(u'Nothing deleted', report['summary'])

    def test_remove_with_empty_cloud_ids_deletes_nothing(self):
        doc = self._build_mock_model()
        report = remove_revision_clouds(doc, {'cloud_ids': [], 'revision_ids': None, 'where': 'all'})
        self.assertEqual((report['deleted_clouds'], report['deleted_tags']), (0, 0))
        self.assertEqual(doc._asked, [])
        self.assertIn(u'Nothing deleted', report['summary'])

    def test_remove_explicit_cloud_ids_are_the_whole_truth(self):
        doc = self._build_mock_model()
        report = remove_revision_clouds(doc, {'cloud_ids': [502], 'revision_ids': [20], 'keep_on_sheets': False})
        self.assertEqual(report['deleted_cloud_ids'], [502])
        self.assertEqual(report['deleted_tag_ids'], [902])

    def test_remove_without_keep_drops_revision_from_sheet(self):
        doc = self._build_mock_model()
        s1 = doc._elements[100]
        remove_revision_clouds(doc, {'revision_ids': [10], 'where': 'all', 'keep_on_sheets': False})
        self.assertEqual(s1.GetAdditionalRevisionIds(), [])
        self.assertEqual(s1.GetAllRevisionIds(), [])

    def test_remove_revision_clouds_keep_tags_still_counts_them(self):
        # Measured: deleting a cloud ALWAYS deletes its tags; delete_tags False only leaves them out of the call.
        doc = self._build_mock_model()
        report = remove_revision_clouds(doc, {'revision_ids': [10], 'where': 'all', 'delete_tags': False})
        self.assertEqual(report['deleted_clouds'], 2)
        self.assertEqual(report['deleted_tags'], 2)
        self.assertNotIn(901, doc._asked)
        self.assertFalse(doc._elements[901].IsValidObject)

    def test_remove_tag_on_two_clouds_counted_once(self):
        doc = self._build_mock_model()
        doc._tags.append(doc.add(MockTag(903, [501, 502])))
        report = remove_revision_clouds(doc, {'revision_ids': [10], 'keep_on_sheets': False})
        self.assertEqual(report['deleted_tag_ids'], [901, 902, 903])
        self.assertEqual(report['deleted_tags'], 3)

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

    def test_remove_skips_issued_while_others_go(self):
        doc = self._build_mock_model()
        doc._elements[20].Issued = True
        report = remove_revision_clouds(doc, {'revision_ids': [10, 20], 'keep_on_sheets': False})
        self.assertEqual(report['deleted_cloud_ids'], [501, 502])
        self.assertEqual(report['skipped'], {503: ISSUED})
        self.assertNotIn(503, doc._asked)  # Never sent to Delete (it would throw).
        self.assertIn(u'1 cloud skipped', report['summary'])

    def test_remove_grouped_cloud(self):
        doc = self._build_mock_model()
        doc.add(MockGroup(7000, 2))
        doc.add(MockGroup(7001, 1))
        doc._elements[501].GroupId = MockElementId(7000)
        doc._elements[502].GroupId = MockElementId(7001)
        report = remove_revision_clouds(doc, {'revision_ids': [10], 'keep_on_sheets': False})
        self.assertEqual(report['deleted_cloud_ids'], [502])  # One instance: it can go.
        self.assertIn(u'in a group', report['skipped'][501])
        self.assertNotIn(501, doc._asked)

    def test_remove_borrowed_sheet_with_keep(self):
        doc = self._build_mock_model()
        doc.IsWorkshared = True
        doc._owned_by_others.add(100)
        report = remove_revision_clouds(doc, {'revision_ids': [10, 20]})
        self.assertEqual(report['deleted_cloud_ids'], [503])
        # 501 is drawn on that sheet (its owner view); 502 is in a view placed on it.
        self.assertIn(u'its view "Ground Floor" is owned by OtherUser', report['skipped'][501])
        self.assertIn(u'sheet A-101 is owned by OtherUser: its revision could not be kept there', report['skipped'][502])
        # Without keep nothing has to be written on that sheet.
        report = remove_revision_clouds(doc, {'revision_ids': [10], 'keep_on_sheets': False})
        self.assertEqual(report['deleted_cloud_ids'], [502])

    def test_remove_one_by_one_when_the_batch_is_refused(self):
        doc = self._build_mock_model()
        doc._refuse_delete.add(502)
        report = remove_revision_clouds(doc, {'revision_ids': [10, 20], 'keep_on_sheets': False})
        self.assertEqual(report['deleted_cloud_ids'], [501, 503])
        self.assertIn(u'Revit refused', report['skipped'][502])
        self.assertTrue(doc._elements[502].IsValidObject)
        self.assertTrue(any(u'one by one' in d for d in report['details']))
        self.assertEqual(report['per_revision'][10], {'deleted_clouds': 1, 'deleted_tags': 1, 'skipped': 1})

    def test_remove_keep_failing_on_a_sheet_spares_its_clouds_only(self):
        doc = self._build_mock_model()
        doc._refuse_keep.add(100)
        report = remove_revision_clouds(doc, {'revision_ids': [10, 20]})
        self.assertEqual(report['deleted_cloud_ids'], [503])
        for cid in (501, 502):
            self.assertTrue(doc._elements[cid].IsValidObject)
            self.assertIn(u'could not be kept on sheet A-101', report['skipped'][cid])
        self.assertEqual([id_int(i) for i in doc._elements[200].GetAdditionalRevisionIds()], [20])

    def test_remove_keep_failing_everywhere_reports_nothing_deleted(self):
        doc = self._build_mock_model()
        doc._refuse_keep.update([100, 200])
        report = remove_revision_clouds(doc, {'revision_ids': [10, 20]})
        self.assertEqual(report['deleted_clouds'], 0)
        self.assertIn(u'Nothing deleted', report['summary'])
        self.assertTrue(all(doc._elements[c].IsValidObject for c in (501, 502, 503)))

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

    def test_remove_rolled_back_deletes_nothing(self):
        doc = self._build_mock_model()
        doc._fail_commit = True
        report = remove_revision_clouds(doc, {'revision_ids': [10]})
        self.assertTrue(report['rolled_back'])
        self.assertEqual(report['deleted_clouds'], 0)
        self.assertTrue(doc._elements[501].IsValidObject)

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
        from bainona import revision_clouds_logic
        self.assertTrue(revision_clouds_logic._unresolved_handles)


if __name__ == '__main__':
    unittest.main()
