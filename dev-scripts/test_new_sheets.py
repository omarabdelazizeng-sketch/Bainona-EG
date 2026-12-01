#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for lib/bainona/new_sheets.py (P5 New Sheets & Placeholders engine)."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.new_sheets import plan_new_sheets, create_sheets, convert_placeholders
from bainona.transactions import TransactionStatus
from bainona.xlsx_core import write_workbook, WorksheetSpec


# =============================================================================
# Revit Mock Fixtures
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


class FakeViewSheet(FakeElement):
    def __init__(self, sid, number='A-100', name='Test Sheet', placeholder=False):
        FakeElement.__init__(self, sid, name)
        self._number = number
        self.IsPlaceholder = placeholder
        self.placed_views = []
        self.SheetCollectionId = FakeElementId(-1)

    @property
    def SheetNumber(self):
        return self._number

    @SheetNumber.setter
    def SheetNumber(self, val):
        if val == 'THROW_NUMBER':
            raise ValueError('Invalid sheet number')
        self._number = val

    def ConvertToRealSheet(self, tb_id):
        if tb_id == FakeElementId(9999):
            raise ValueError('Bad title block type')
        self.IsPlaceholder = False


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


class FakeDoc(object):
    def __init__(self):
        self.IsReadOnly = False
        self.IsWorkshared = False
        self.elements = {}
        self.next_id = 1000

    def GetElement(self, eid):
        val = eid.Value if hasattr(eid, 'Value') else int(eid)
        return self.elements.get(val)

    def Regenerate(self):
        pass


# =============================================================================
# Test Suite
# =============================================================================

class TestNewSheetsPlanner(unittest.TestCase):

    def test_plan_views_default_one_per_view(self):
        spec = {
            'source': 'views',
            'views': [
                {'id': 101, 'name': 'Level 1 - Architectural'},
                {'id': 102, 'name': 'Level 2 - Architectural'},
            ],
            'number_pattern': 'A-{#}',
            'start': 101,
            'step': 1,
            'pad': 3,
            'title_block_type_id': 5001,
        }
        planned = plan_new_sheets(spec)
        self.assertEqual(len(planned), 2)
        self.assertEqual(planned[0]['number'], 'A-101')
        self.assertEqual(planned[0]['name'], 'Level 1 - Architectural')
        self.assertEqual(planned[0]['views'], [101])
        self.assertEqual(planned[0]['title_block_type_id'], 5001)
        self.assertEqual(planned[0]['problems'], [])

        self.assertEqual(planned[1]['number'], 'A-102')
        self.assertEqual(planned[1]['name'], 'Level 2 - Architectural')
        self.assertEqual(planned[1]['views'], [102])
        self.assertEqual(planned[1]['problems'], [])

    def test_existing_rows_from_studio_snapshot_carry_view_count(self):
        # Sheet Studio rows: 'views' is a count, placed views are in placed_contents.
        existing = [{'id': 1, 'number': 'A-101', 'views': 2,
                     'placed_contents': [{'id': 101, 'kind': 'View'}]}]
        spec = {'source': 'views', 'views': [{'id': 101, 'name': 'L1'}, {'id': 102, 'name': 'L2'}],
                'number_pattern': 'A-{#}', 'start': 101, 'step': 1, 'pad': 3,
                'title_block_type_id': 5001}
        planned = plan_new_sheets(spec, existing_rows=existing)
        self.assertTrue(planned[0]['problems'])   # A-101 taken and view 101 already placed
        self.assertEqual(planned[1]['problems'], [])

    def test_existing_number_without_collection_collides_when_collections_exist(self):
        # Revit 2025: existing sheet outside any collection has collection_id -1,
        # the spec has no collection (None) -- they must share one scope.
        existing = [{'id': 1, 'number': 'A-101', 'collection_id': -1, 'views': 0}]
        spec = {'source': 'placeholders', 'count': 2, 'number_pattern': 'A-{#}',
                'start': 101, 'step': 1, 'pad': 3}
        planned = plan_new_sheets(spec, existing_rows=existing, has_collections=True)
        self.assertTrue(any('Duplicate sheet number' in p for p in planned[0]['problems']))
        self.assertEqual(planned[1]['problems'], [])

    def test_excel_view_names_resolve_and_unknown_names_are_problems(self):
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), 'new.xlsx')
        write_workbook(path, [WorksheetSpec('Sheets', headers=['Number', 'Name', 'Title Block', 'Views'],
                                            rows=[['X-1', 'One', '', 'Level 1, Plan|Nope']])])
        planned = plan_new_sheets({'source': 'excel', 'path': path,
                                   'view_names_to_ids': {'Level 1, Plan': 101}})
        # A comma is part of a view name; only "|" separates views.
        self.assertEqual(planned[0]['views'], [101])
        self.assertTrue(any('"Nope" was not found' in p for p in planned[0]['problems']))

    def test_plan_views_groups(self):
        spec = {
            'source': 'views',
            'groups': [
                {'views': [101, 102], 'number': 'A-100', 'name': 'Composite Floor Plan'},
            ],
            'title_block_type_id': 5001,
        }
        planned = plan_new_sheets(spec)
        self.assertEqual(len(planned), 1)
        self.assertEqual(planned[0]['number'], 'A-100')
        self.assertEqual(planned[0]['name'], 'Composite Floor Plan')
        self.assertEqual(planned[0]['views'], [101, 102])
        self.assertEqual(planned[0]['problems'], [])

    def test_plan_template_per_level(self):
        spec = {
            'source': 'template',
            'template_sheet_id': 9001,
            'levels': [
                {'id': 201, 'name': 'Basement', 'elevation': '-3.00'},
                {'id': 202, 'name': 'Ground Floor', 'elevation': '0.00'},
                {'id': 203, 'name': 'First Floor', 'elevation': '3.50'},
            ],
            'number_pattern': 'A-{#}',
            'name_pattern': '{Level Name} Plan',
            'start': 100,
            'step': 10,
            'pad': 3,
            'title_block_type_id': 5001,
        }
        planned = plan_new_sheets(spec)
        self.assertEqual(len(planned), 3)
        self.assertEqual(planned[0]['number'], 'A-100')
        self.assertEqual(planned[0]['name'], 'Basement Plan')
        self.assertEqual(planned[0]['level_id'], 201)
        self.assertEqual(planned[0]['template_sheet_id'], 9001)

        self.assertEqual(planned[1]['number'], 'A-110')
        self.assertEqual(planned[1]['name'], 'Ground Floor Plan')
        self.assertEqual(planned[1]['level_id'], 202)

        self.assertEqual(planned[2]['number'], 'A-120')
        self.assertEqual(planned[2]['name'], 'First Floor Plan')
        self.assertEqual(planned[2]['level_id'], 203)

    def test_plan_excel_rows_and_file(self):
        # 1. Direct rows
        spec = {
            'source': 'excel',
            'rows': [
                {'number': 'E-101', 'name': 'Lighting Layout', 'title_block_type_id': 5001, 'views': [301]},
                {'number': 'E-102', 'name': 'Power Layout', 'title_block_type_id': 5001, 'views': [302, 303]},
            ]
        }
        planned = plan_new_sheets(spec)
        self.assertEqual(len(planned), 2)
        self.assertEqual(planned[0]['number'], 'E-101')
        self.assertEqual(planned[0]['name'], 'Lighting Layout')
        self.assertEqual(planned[0]['views'], [301])
        self.assertEqual(planned[1]['number'], 'E-102')
        self.assertEqual(planned[1]['views'], [302, 303])

        # 2. Excel file parsing
        temp_dir = os.path.join(ROOT, 'dev-scripts', '_temp_xlsx')
        if not os.path.exists(temp_dir):
            os.makedirs(temp_dir)
        temp_path = os.path.join(temp_dir, 'test_new_sheets.xlsx')
        try:
            headers = [u'Sheet Number', u'Sheet Name', u'Title Block', u'Views']
            row1 = [u'M-101', u'HVAC Ductwork', u'5001', u'401|402']
            row2 = [u'M-102', u'Piping Plan', u'5001', u'403']
            spec_sheet = WorksheetSpec('Sheets', headers=headers, rows=[row1, row2])
            write_workbook(temp_path, [spec_sheet])

            file_spec = {'source': 'excel', 'path': temp_path}
            file_planned = plan_new_sheets(file_spec)
            self.assertEqual(len(file_planned), 2)
            self.assertEqual(file_planned[0]['number'], 'M-101')
            self.assertEqual(file_planned[0]['name'], 'HVAC Ductwork')
            self.assertEqual(file_planned[0]['views'], [401, 402])
            self.assertEqual(file_planned[1]['number'], 'M-102')
            self.assertEqual(file_planned[1]['views'], [403])
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            if os.path.exists(temp_dir):
                os.rmdir(temp_dir)

    def test_plan_placeholders(self):
        spec = {
            'source': 'placeholders',
            'count': 2,
            'number_pattern': 'PH-{#}',
            'start': 1,
            'step': 1,
            'pad': 2,
        }
        planned = plan_new_sheets(spec)
        self.assertEqual(len(planned), 2)
        self.assertTrue(planned[0]['placeholder'])
        self.assertEqual(planned[0]['number'], 'PH-01')
        self.assertTrue(planned[1]['placeholder'])
        self.assertEqual(planned[1]['number'], 'PH-02')

    def test_numbering_collisions_collection_aware(self):
        existing = [
            {'id': 1, 'number': 'A-101', 'collection_id': 10},
            {'id': 2, 'number': 'A-101', 'collection_id': 20},
            {'id': 3, 'number': 'A-999', 'placeholder': True, 'collection_id': 10},
        ]

        # In collection 10: A-101 collides with existing sheet in collection 10
        spec1 = {
            'source': 'views',
            'views': [100],
            'number_pattern': 'A-101',
            'collection_id': 10,
        }
        planned1 = plan_new_sheets(spec1, existing, has_collections=True)
        self.assertTrue(any('Duplicate sheet number' in p for p in planned1[0]['problems']))

        # In collection 30: A-101 does NOT collide when has_collections=True
        spec2 = {
            'source': 'views',
            'views': [100],
            'number_pattern': 'A-101',
            'collection_id': 30,
        }
        planned2 = plan_new_sheets(spec2, existing, has_collections=True)
        self.assertEqual(planned2[0]['problems'], [])

        # When has_collections=False: A-101 collides globally across doc
        planned3 = plan_new_sheets(spec2, existing, has_collections=False)
        self.assertTrue(any('Duplicate sheet number' in p for p in planned3[0]['problems']))

        # Collision with existing placeholder
        spec_ph = {
            'source': 'views',
            'views': [100],
            'number_pattern': 'A-999',
            'collection_id': 10,
        }
        planned_ph = plan_new_sheets(spec_ph, existing, has_collections=True)
        self.assertTrue(any('Duplicate sheet number' in p for p in planned_ph[0]['problems']))

    def test_name_validation_and_hidden_characters(self):
        # Blank number
        spec_blank = {
            'source': 'views',
            'views': [1],
            'number_pattern': '   ',
        }
        p_blank = plan_new_sheets(spec_blank)
        self.assertTrue(any('cannot be empty' in p for p in p_blank[0]['problems']))

        # Invalid characters in number
        spec_inv = {
            'source': 'views',
            'views': [1],
            'number_pattern': 'A-100[1]',
        }
        p_inv = plan_new_sheets(spec_inv)
        self.assertTrue(any('prohibited characters' in p for p in p_inv[0]['problems']))

        # Hidden characters
        spec_hidden = {
            'source': 'views',
            'views': [1],
            'number_pattern': u'A-100\u200b',
            'name_pattern': u'Plan\u00ad',
        }
        p_hidden = plan_new_sheets(spec_hidden)
        self.assertTrue(any('hidden characters' in p for p in p_hidden[0]['problems']))

    def test_view_already_placed_validation(self):
        existing = [
            {'id': 1, 'number': 'A-100', 'placed_views': [101]},
        ]
        # View 101 is regular model view, already placed -> flagged
        # View 202 is schedule -> repeatable, not flagged
        spec = {
            'source': 'views',
            'views': [101, 102, 202],
            'view_types': {202: 'Schedule'},
        }
        planned = plan_new_sheets(spec, existing)
        # Sheet 1 has view 101 -> problem
        self.assertTrue(any('already placed' in p for p in planned[0]['problems']))
        # Sheet 2 has view 102 -> ok
        self.assertEqual(planned[1]['problems'], [])
        # Sheet 3 has view 202 (Schedule) -> ok
        self.assertEqual(planned[2]['problems'], [])

        # Batch duplicate view placement check
        spec_batch_dupe = {
            'source': 'views',
            'views': [102, 102],
        }
        p_batch = plan_new_sheets(spec_batch_dupe)
        self.assertEqual(p_batch[0]['problems'], [])
        self.assertTrue(any('multiple sheets in this batch' in p for p in p_batch[1]['problems']))


class TestNewSheetsRevitActions(unittest.TestCase):

    def setUp(self):
        from types import ModuleType
        self.db = ModuleType('Autodesk.Revit.DB')
        self.db.TransactionStatus = TransactionStatus
        self.db.ElementId = FakeElementId
        self.db.ElementId.InvalidElementId = FakeElementId(-1)
        self.db.Transaction = FakeTransaction
        self.db.SubTransaction = FakeSubTransaction
        self.db.TransactionGroup = FakeTransactionGroup
        self.db.IFailuresPreprocessor = object
        self.db.ViewSheet = FakeViewSheet
        self.db.ViewSheet.Create = lambda doc, tb_id: self._create_sheet(doc, tb_id, False)
        self.db.ViewSheet.CreatePlaceholder = lambda doc: self._create_sheet(doc, None, True)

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

        # Fake bec_sheet_engine
        self.engine = ModuleType('bec_sheet_engine')
        self.engine.place_views_on_sheet = lambda doc, sheet, views, slots=None: (len(views), [])
        self.engine.get_sheet_layout = lambda doc, tmpl: {'slots': [(0, 0, 0)], 'legends': [], 'schedules': []}
        self.engine.place_template_extras = lambda doc, sheet, layout, leg, sch: (0, [])
        self.engine.copy_sheet_contents = lambda doc, src, dst, opts: []
        sys.modules['bec_sheet_engine'] = self.engine

        self.doc = FakeDoc()

    def _create_sheet(self, doc, tb_id, placeholder):
        if tb_id == FakeElementId(9999):
            raise ValueError('Title block type 9999 is invalid')
        doc.next_id += 1
        s = FakeViewSheet(doc.next_id, placeholder=placeholder)
        doc.elements[doc.next_id] = s
        return s

    def test_create_sheets_success(self):
        planned = [
            {'number': 'A-101', 'name': 'Ground Floor', 'title_block_type_id': 5001, 'views': [101], 'placeholder': False},
            {'number': 'P-01', 'name': 'Placeholder 1', 'title_block_type_id': None, 'views': [], 'placeholder': True},
        ]
        report = create_sheets(self.doc, planned)
        self.assertFalse(report['unresolved'])
        self.assertEqual(len(report['new_ids']), 2)
        self.assertEqual(len(report['skipped']), 0)
        self.assertIn('2 sheets created', report['summary'])

        sheet1 = self.doc.GetElement(report['new_ids'][0])
        self.assertEqual(sheet1.SheetNumber, 'A-101')
        self.assertEqual(sheet1.Name, 'Ground Floor')
        self.assertFalse(sheet1.IsPlaceholder)

        sheet2 = self.doc.GetElement(report['new_ids'][1])
        self.assertEqual(sheet2.SheetNumber, 'P-01')
        self.assertTrue(sheet2.IsPlaceholder)

    def test_create_sheets_per_row_failure_isolation(self):
        planned = [
            {'number': 'A-101', 'name': 'Good Sheet', 'title_block_type_id': 5001, 'views': []},
            {'number': 'A-102', 'name': 'Bad Sheet', 'title_block_type_id': 9999, 'views': []}, # will raise
            {'number': 'A-103', 'name': 'Another Good Sheet', 'title_block_type_id': 5001, 'views': []},
        ]
        report = create_sheets(self.doc, planned)
        self.assertFalse(report['unresolved'])
        self.assertEqual(len(report['new_ids']), 2)
        self.assertEqual(len(report['skipped']), 1)
        self.assertIn('A-102', report['skipped'])
        self.assertIn('2 sheets created · 1 row skipped', report['summary'])

    def test_convert_placeholders(self):
        # Create 2 placeholders in doc
        ph1 = self._create_sheet(self.doc, None, True)
        ph1.SheetNumber = 'PH-01'
        ph2 = self._create_sheet(self.doc, None, True)
        ph2.SheetNumber = 'PH-02'
        real = self._create_sheet(self.doc, FakeElementId(5001), False)
        real.SheetNumber = 'A-100'

        orig_uid = ph1.UniqueId

        # Convert ph1, skip real (already real), fail ph2 (bad tb 9999)
        report = convert_placeholders(self.doc, [ph1.Id.Value, real.Id.Value, ph2.Id.Value], 5001)
        self.assertIn(ph1.Id.Value, report['converted_ids'])
        self.assertIn(real.Id.Value, report['skipped'])
        self.assertFalse(ph1.IsPlaceholder)
        self.assertEqual(ph1.UniqueId, orig_uid)


    def test_create_sheets_doc_read_only(self):
        self.doc.IsReadOnly = True
        planned = [{'number': 'A-101', 'name': 'Sheet 1', 'views': []}]
        report = create_sheets(self.doc, planned)
        self.assertIn('Document is read-only', report['summary'])
        self.assertEqual(len(report['new_ids']), 0)
        self.assertEqual(len(report['skipped']), 1)

    def test_convert_placeholders_not_placeholder(self):
        real = self._create_sheet(self.doc, FakeElementId(5001), False)
        report = convert_placeholders(self.doc, [real.Id.Value], 5001)
        self.assertIn('No eligible placeholder sheets', report['summary'])


if __name__ == '__main__':
    unittest.main()
