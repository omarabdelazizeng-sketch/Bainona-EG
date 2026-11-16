#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for lib/bainona/sheet_sets.py (P7 View/Sheet Sets engine)."""

import os
import sys
import unittest
from types import ModuleType

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.sheet_sets import (
    validate_set_name,
    add_members,
    remove_members,
    filter_rows_by_set,
    list_sets,
    save_set,
    delete_set,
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


class FakeView(FakeElement):
    def __init__(self, vid, name='View'):
        FakeElement.__init__(self, vid, name)


class FakeViewSet(object):
    def __init__(self):
        self._views = []

    def Insert(self, v):
        if v not in self._views:
            self._views.append(v)

    def __iter__(self):
        return iter(self._views)

    def __len__(self):
        return len(self._views)

    @property
    def IsEmpty(self):
        return not self._views


class FakeViewSheetSet(FakeElement):
    def __init__(self, sid, name='Set', views=None):
        FakeElement.__init__(self, sid, name)
        self.Views = FakeViewSet()
        for v in (views or []):
            self.Views.Insert(v)


class FakeCurrentViewSheetSet(object):
    def __init__(self, name='In-Session'):
        self.Name = name
        self.Views = FakeViewSet()


class FakeViewSheetSetting(object):
    def __init__(self, doc):
        self.doc = doc
        self.CurrentViewSheetSet = FakeCurrentViewSheetSet('In-Session')
        self.InSession = self.CurrentViewSheetSet

    def Save(self):
        if not isinstance(self.CurrentViewSheetSet, FakeViewSheetSet):
            raise RuntimeError('Save needs a named set')

    def SaveAs(self, name):
        if name == 'THROW':
            raise RuntimeError('Simulated SaveAs failure')
        self.doc.next_id += 1
        new_set = FakeViewSheetSet(self.doc.next_id, name, self.CurrentViewSheetSet.Views)
        self.doc.elements[self.doc.next_id] = new_set
        self.CurrentViewSheetSet = new_set
        return new_set


class FakePrintManager(object):
    def __init__(self, doc):
        self.doc = doc
        self.PrintRange = 'Current'  # e.g. Current, Visible, Select
        self._setting = FakeViewSheetSetting(doc)

    @property
    def ViewSheetSetting(self):
        if self.PrintRange != 'Select':
            raise RuntimeError('PrintRange must be Select to access ViewSheetSetting')
        return self._setting


class FakeTransaction(object):
    def __init__(self, doc, name=''):
        self.doc = doc
        self.name = name
        self.state = TransactionStatus.Uninitialized

    def Start(self):
        self.state = TransactionStatus.Started
        # Revit rolls document data (incl. print settings) back on RollBack.
        pm = getattr(self.doc, 'PrintManager', None)
        self._range = pm.PrintRange if pm is not None else None
        return TransactionStatus.Started

    def Commit(self):
        self.state = TransactionStatus.Committed
        return TransactionStatus.Committed

    def RollBack(self):
        self.state = TransactionStatus.RolledBack
        pm = getattr(self.doc, 'PrintManager', None)
        if pm is not None:
            pm.PrintRange = self._range
        return TransactionStatus.RolledBack

    def GetStatus(self):
        return self.state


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
        self.elements = {}
        self.next_id = 3000
        self.PrintManager = FakePrintManager(self)

    def GetElement(self, eid):
        val = eid.Value if hasattr(eid, 'Value') else int(eid)
        return self.elements.get(val)

    def Delete(self, eid):
        val = eid.Value if hasattr(eid, 'Value') else int(eid)
        if val in self.elements:
            del self.elements[val]


# =============================================================================
# Test Suite
# =============================================================================

class TestSheetSetsPure(unittest.TestCase):

    def test_validate_set_name_empty(self):
        err = validate_set_name('', allow_empty=False)
        self.assertIn('cannot be empty', err)

        err_blank = validate_set_name('   ', allow_empty=False)
        self.assertIn('cannot be empty', err_blank)

        ok_empty = validate_set_name('', allow_empty=True)
        self.assertEqual(ok_empty, '')

    def test_validate_set_name_invalid_chars(self):
        err = validate_set_name('Tender:Set[A]')
        self.assertIn('prohibited characters', err)

    def test_validate_set_name_duplicate(self):
        existing = ['Permit Set', 'Tender Set']
        err = validate_set_name('permit set', existing_names=existing)
        self.assertIn('already exists', err)

        ok = validate_set_name('Construction Set', existing_names=existing)
        self.assertEqual(ok, '')

    def test_add_and_remove_members(self):
        base = [101, 102]
        added = add_members(base, [102, 103, 104])
        self.assertEqual(added, [101, 102, 103, 104])

        removed = remove_members(added, [102, 104, 999])
        self.assertEqual(removed, [101, 103])

    def test_filter_rows_by_set(self):
        rows = [
            {'id': 101, 'number': 'A-101'},
            {'id': 102, 'number': 'A-102'},
            {'id': 103, 'number': 'A-103'},
        ]
        filtered = filter_rows_by_set(rows, [101, 103])
        self.assertEqual(len(filtered), 2)
        self.assertEqual(filtered[0]['id'], 101)
        self.assertEqual(filtered[1]['id'], 103)


class TestSheetSetsRevitActions(unittest.TestCase):

    def setUp(self):
        self.db = ModuleType('Autodesk.Revit.DB')
        self.db.TransactionStatus = TransactionStatus
        self.db.ElementId = FakeElementId
        self.db.ElementId.InvalidElementId = FakeElementId(-1)
        self.db.Transaction = FakeTransaction
        self.db.PrintRange = type('PR', (), {'Select': 'Select', 'Current': 'Current'})
        self.db.ViewSet = FakeViewSet
        self.db.ViewSheetSet = FakeViewSheetSet
        self.db.FilteredElementCollector = lambda doc: FakeFilteredCollector(doc, doc.elements.values())

        autodesk = ModuleType('Autodesk')
        revit = ModuleType('Autodesk.Revit')
        revit.DB = self.db
        autodesk.Revit = revit
        sys.modules['Autodesk'] = autodesk
        sys.modules['Autodesk.Revit'] = revit
        sys.modules['Autodesk.Revit.DB'] = self.db

        self.doc = FakeDoc()

    def test_list_sets(self):
        v1 = FakeView(101, 'View 1')
        v2 = FakeView(102, 'View 2')
        self.doc.elements[101] = v1
        self.doc.elements[102] = v2

        s1 = FakeViewSheetSet(501, 'Tender Set', [v1, v2])
        s2 = FakeViewSheetSet(502, 'Permit Set', [v1])
        self.doc.elements[501] = s1
        self.doc.elements[502] = s2

        sets = list_sets(self.doc)
        self.assertEqual(len(sets), 2)
        # Alphabetical sort by name: Permit Set first, then Tender Set
        self.assertEqual(sets[0]['name'], 'Permit Set')
        self.assertEqual(sets[0]['member_ids'], [101])
        self.assertEqual(sets[1]['name'], 'Tender Set')
        self.assertEqual(sets[1]['member_ids'], [101, 102])

    def test_save_set_with_print_setting_restore(self):
        # Initial doc state: PrintRange is 'Current'
        self.doc.PrintManager.PrintRange = 'Current'
        v1 = FakeView(101, 'View 1')
        self.doc.elements[101] = v1

        # Save new set
        saved_id = save_set(self.doc, 'New Tender Set', [101])
        self.assertIsNotNone(saved_id)

        saved = self.doc.GetElement(saved_id)
        self.assertEqual(saved.Name, 'New Tender Set')
        self.assertEqual([v.Id.Value for v in saved.Views], [101])

        # Verify PrintRange was restored to 'Current'
        self.assertEqual(self.doc.PrintManager.PrintRange, 'Current')

    def test_save_set_duplicate_refusal_unless_overwrite(self):
        v1 = FakeView(101)
        self.doc.elements[101] = v1
        s1 = FakeViewSheetSet(501, 'Existing Set', [v1])
        self.doc.elements[501] = s1

        # Duplicate name without overwrite raises ValueError
        with self.assertRaises(ValueError) as ctx:
            save_set(self.doc, 'Existing Set', [101], overwrite=False)
        self.assertIn('already exists', str(ctx.exception))

        # With overwrite=True: the existing set is updated in place (same id)
        v2 = FakeView(102)
        self.doc.elements[102] = v2
        new_id = save_set(self.doc, 'Existing Set', [101, 102], overwrite=True)
        self.assertEqual(new_id, 501)
        self.assertEqual([v.Id.Value for v in s1.Views], [101, 102])
        self.assertEqual(self.doc.PrintManager.PrintRange, 'Current')

    def test_save_set_restore_on_exception(self):
        self.doc.PrintManager.PrintRange = 'Current'
        v1 = FakeView(101)
        self.doc.elements[101] = v1

        # 'THROW' triggers Simulated SaveAs failure
        with self.assertRaises(RuntimeError):
            save_set(self.doc, 'THROW', [101])

        # Even though SaveAs failed, PrintRange MUST be restored to 'Current'
        self.assertEqual(self.doc.PrintManager.PrintRange, 'Current')

    def test_delete_set(self):
        v1 = FakeView(101)
        s1 = FakeViewSheetSet(501, 'To Delete', [v1])
        self.doc.elements[501] = s1

        ok = delete_set(self.doc, 501)
        self.assertTrue(ok)
        self.assertNotIn(501, self.doc.elements)

        # Deleting non-existent set raises ValueError
        with self.assertRaises(ValueError):
            delete_set(self.doc, 9999)


if __name__ == '__main__':
    unittest.main()
