#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Sheet Studio: a cell changed in Revit since the list was read is not written.

Runs ssn_apply (and ssn_writes.run_group for the start guard) against fake Revit
objects, with the real lib/bainona/transactions.py and sheet_studio_logic.py.
Every edit may carry a 4th item, the value the grid had (the snapshot's form);
ssn_apply compares it with the model as it is now, before the first write.
This proves the Python flow, not Revit or CLR behaviour.
"""
import copy
import importlib.util
import os
import sys
import unittest
from types import ModuleType, SimpleNamespace as NS
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
TOOL = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel', 'Sheet Studio Next.pushbutton')
sys.path[:0] = [LIB, TOOL]

import bainona.sheet_studio_logic  # noqa: E402,F401 -- the real validator, imported outside the fakes

TITLE_BLOCKS = -2000280


# --------------------------------------------------------------- fake model
class Param:
    IsReadOnly = False
    HasValue = True

    def __init__(self, sheet, key, storage='String'):
        self.sheet, self.key, self.StorageType = sheet, key, storage
        self.yesno = storage == 'Integer'

    @property
    def value(self):
        return self.sheet.doc.state[self.sheet.Id]['params'][self.key]

    def Set(self, value):
        self.sheet.doc.writes.append((self.sheet.Id, self.key))
        self.sheet.doc.state[self.sheet.Id]['params'][self.key] = value
        return True

    def AsString(self):
        return self.value

    def AsInteger(self):
        return int(self.value)


class Sheet:
    def __init__(self, doc, sid):
        self.doc, self.Id = doc, sid

    def _s(self):
        return self.doc.state[self.Id]

    @property
    def SheetNumber(self):
        return self._s()['number']

    @SheetNumber.setter
    def SheetNumber(self, value):
        self.doc.writes.append((self.Id, 'number'))
        self._s()['number'] = value

    @property
    def Name(self):
        return self._s()['name']

    @Name.setter
    def Name(self, value):
        self.doc.writes.append((self.Id, 'name'))
        self._s()['name'] = value

    def get_Parameter(self, key):
        if key in self._s()['params']:
            return Param(self, key, self._s()['storage'].get(key, 'String'))
        return None

    def GetAdditionalRevisionIds(self):
        return list(self._s()['revs'])

    def SetAdditionalRevisionIds(self, ids):
        self.doc.writes.append((self.Id, 'revisions'))
        self._s()['revs'] = list(ids)


class Block:
    def __init__(self, doc, sid, index):
        self.doc, self.sid, self.index = doc, sid, index
        self.Id = sid * 100 + index

    def GetTypeId(self):
        return self.doc.state[self.sid]['blocks'][self.index]

    def ChangeTypeId(self, type_id):
        self.doc.writes.append((self.sid, 'title_block'))
        self.doc.state[self.sid]['blocks'][self.index] = type_id
        # A title block type change can change a sheet parameter too (as in Revit).
        hook = self.doc.on_type_change.get(type_id)
        if hook:
            self.doc.state[self.sid]['params'].update(hook)


class FamilySymbol:
    def __init__(self, tid, name):
        self.Id, self.FamilyName, self.Name = tid, 'TB', name
        self.Category = NS(Id=TITLE_BLOCKS)


class Revision:
    Issued = False

    def __init__(self, rid, number):
        self.Id, self.RevisionNumber, self.SequenceNumber = rid, number, rid


class Doc:
    IsReadOnly = False
    IsWorkshared = False

    def __init__(self):
        self.state = {}
        self.sheets = {}
        self.elements = {10: FamilySymbol(10, 'A1'), 11: FamilySymbol(11, 'A0'),
                         5: Revision(5, 'P01'), 6: Revision(6, 'P02')}
        self.on_type_change = {}
        self.writes, self.commits = [], []
        for sid, number in ((1, 'A-101'), (2, 'A-102'), (3, 'A-103')):
            self.state[sid] = {'number': number, 'name': 'Plan ' + number,
                               'params': {'guid:p': 'old', 'guid:yn': '0'},
                               'storage': {'guid:yn': 'Integer'}, 'revs': [5], 'blocks': [10]}
            self.sheets[sid] = Sheet(self, sid)

    def GetElement(self, eid):
        return self.sheets.get(eid) or self.elements.get(eid)

    def Regenerate(self):
        pass

    def outside(self, sid, **changes):
        """Somebody else changes the model (Synchronize, Properties palette)."""
        for key, value in changes.items():
            if key in ('number', 'name', 'revs', 'blocks'):
                self.state[sid][key] = value
            else:
                self.state[sid]['params']['guid:' + key] = value


class Tx:
    started = []

    def __init__(self, doc, name='Subtransaction'):
        self.doc, self.name, self.state = doc, name, 'Uninitialized'
        self.fail_options = getattr(doc, 'fail_options', False)
        Tx.started.append(self)

    def Start(self):
        self.original = copy.deepcopy(self.doc.state)
        self.state = 'Started'
        return self.state

    def GetStatus(self):
        return self.state

    def GetName(self):
        return self.name

    def Commit(self):
        self.state = 'Committed'
        self.doc.commits.append(self.name)
        return self.state

    Assimilate = Commit

    def RollBack(self):
        self.doc.state = self.original
        self.state = 'RolledBack'
        return self.state

    def GetFailureHandlingOptions(self):
        return NS(SetFailuresPreprocessor=lambda value: None, SetClearAfterRollback=lambda value: None)

    def SetFailureHandlingOptions(self, options):
        if self.fail_options:
            raise RuntimeError('options refused')


class Collector:
    def __init__(self, doc, owner=None):
        self.doc, self.owner, self.items = doc, owner, []

    def OfClass(self, cls):
        self.items = list(self.doc.sheets.values()) if cls is Sheet and self.owner is None else []
        return self

    def OfCategory(self, unused):
        self.items = [Block(self.doc, sid, i) for sid, state in sorted(self.doc.state.items())
                      for i in range(len(state['blocks']))]
        return self

    def WherePasses(self, owner):
        self.items = [item for item in self.items if item.sid == owner]
        return self

    def WhereElementIsNotElementType(self):
        return self

    def __iter__(self):
        return iter(self.items)


class GenericList(list):
    Add = list.append

    def __class_getitem__(cls, unused):
        return cls


def load():
    statuses = NS(**dict((s, s) for s in ('Uninitialized', 'Started', 'Committed', 'RolledBack', 'Pending')))
    db = NS(TransactionStatus=statuses, Transaction=Tx, SubTransaction=Tx, TransactionGroup=Tx,
            IFailuresPreprocessor=object, ViewSheet=Sheet, FamilySymbol=FamilySymbol, Revision=Revision,
            ElementId=int, FilteredElementCollector=Collector, ElementOwnerViewFilter=lambda owner: owner,
            BuiltInCategory=NS(OST_TitleBlocks=TITLE_BLOCKS),
            StorageType=NS(String='String', Integer='Integer', Double='Double', ElementId='ElementId'),
            CheckoutStatus=NS(OwnedByOtherUser='other'), WorksharingUtils=NS())
    revit = ModuleType('Autodesk.Revit')
    revit.DB = db
    ids = ModuleType('bainona.ids')
    ids.id_int = ids.make_id = lambda value: value
    data = ModuleType('bainona.sheet_data')
    data._parameter_readers = lambda doc, keys: dict((key, key) for key in keys)
    data._name = lambda element: element.Name
    data.is_yesno = lambda param: getattr(param, 'yesno', False)
    sheet_csv = ModuleType('bec_sheet_csv')
    # Revit shows Yes/No in the user's language: the snapshot then holds "Ja"/"Nein".
    sheet_csv.param_value_string = lambda p: ({'1': 'Ja', '0': 'Nein'}[str(p.value)] if p.yesno else p.value)
    generic = ModuleType('System.Collections.Generic')
    generic.List = GenericList
    modules = {'Autodesk': ModuleType('Autodesk'), 'Autodesk.Revit': revit, 'Autodesk.Revit.DB': db,
               'bainona.ids': ids, 'bainona.sheet_data': data, 'bec_sheet_csv': sheet_csv,
               'System': ModuleType('System'), 'System.Collections': ModuleType('System.Collections'),
               'System.Collections.Generic': generic}
    loaded = {}
    for name, path in (('bainona.transactions', os.path.join(LIB, 'bainona', 'transactions.py')),
                       ('ssn_apply', os.path.join(TOOL, 'ssn_apply.py')),
                       ('ssn_writes', os.path.join(TOOL, 'ssn_writes.py'))):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, modules):
            spec.loader.exec_module(module)
        modules[name] = loaded[name] = module
    return loaded


STALE = 'changed in Revit since the list was read'


class StaleTests(unittest.TestCase):
    def setUp(self):
        loaded = load()
        self.apply, self.writes = loaded['ssn_apply'], loaded['ssn_writes']
        self.doc = Doc()
        Tx.started = []

    def run_apply(self, edits):
        report = self.apply.apply_edits(self.doc, edits)
        reasons = dict(((sid, field), reason) for sid, field, reason in report['failed'])
        return report, reasons

    def s(self, sid):
        return self.doc.state[sid]

    def test_equal_original_is_written(self):
        report, reasons = self.run_apply([(1, 'guid:p', 'new', 'old'), (1, 'name', 'Roof', 'Plan A-101')])
        self.assertEqual(reasons, {})
        self.assertEqual(sorted(report['applied']), [(1, 'guid:p'), (1, 'name')])
        self.assertEqual((self.s(1)['params']['guid:p'], self.s(1)['name']), ('new', 'Roof'))

    def test_changed_cell_is_refused_and_the_other_cells_of_the_sheet_are_written(self):
        self.doc.outside(1, p='outside')
        report, reasons = self.run_apply([(1, 'guid:p', 'new', 'old'), (1, 'name', 'Roof', 'Plan A-101')])
        self.assertEqual(reasons[(1, 'guid:p')],
                         'changed in Revit since the list was read (now "outside"): check it, then Apply again')
        self.assertEqual(report['applied'], [(1, 'name')])
        self.assertEqual((self.s(1)['params']['guid:p'], self.s(1)['name']), ('outside', 'Roof'))
        self.assertIn('1 failed', report['summary'])
        # The snapshot after this Apply holds "outside": the second Apply sends it and is written.
        report, reasons = self.run_apply([(1, 'guid:p', 'new', 'outside')])
        self.assertEqual((reasons, self.s(1)['params']['guid:p']), ({}, 'new'))

    def test_changed_name_is_refused(self):
        self.doc.outside(2, name='Renamed by a colleague')
        report, reasons = self.run_apply([(2, 'name', 'Roof', 'Plan A-102')])
        self.assertIn('(now "Renamed by a colleague")', reasons[(2, 'name')])
        self.assertEqual(self.s(2)['name'], 'Renamed by a colleague')
        self.assertEqual(self.doc.commits, [])
        self.assertEqual(report['stale'], [(2, 'name')])

    def test_the_stale_list_reaches_the_window(self):
        # Without it the window keeps comparing with the old value and every Apply is refused.
        with open(os.path.join(TOOL, 'ssn_handler.py'), encoding='utf-8') as handler:
            self.assertIn("'stale': list(report['stale'])", handler.read())

    def test_model_already_has_the_new_value_counts_as_applied_without_a_write(self):
        self.doc.outside(1, p='new')
        report, reasons = self.run_apply([(1, 'guid:p', 'new', 'old')])
        self.assertEqual((report['applied'], reasons), ([(1, 'guid:p')], {}))
        self.assertEqual(self.doc.writes, [])
        self.assertEqual(self.doc.commits, [])  # Nothing written: the empty group is rolled back.
        self.assertTrue(report['summary'].startswith('1 change applied'))

    def test_yes_no_compares_in_the_snapshot_form_and_as_words(self):
        report, reasons = self.run_apply([(1, 'guid:yn', 'Yes', 'Nein'), (2, 'guid:yn', 'Yes', 'No')])
        self.assertEqual(reasons, {})
        self.assertEqual((self.s(1)['params']['guid:yn'], self.s(2)['params']['guid:yn']), (1, 1))
        self.doc.outside(3, yn='1')
        report, reasons = self.run_apply([(3, 'guid:yn', 'yes', 'Nein')])
        self.assertEqual((report['applied'], reasons), ([(3, 'guid:yn')], {}))

    def test_a_changed_number_holds_every_renumber(self):
        self.doc.outside(1, number='X-1')
        report, reasons = self.run_apply([(1, 'number', 'B-1', 'A-101'), (2, 'number', 'B-2', 'A-102'),
                                          (2, 'guid:p', 'kept', 'old')])
        self.assertIn('(now "X-1")', reasons[(1, 'number')])
        self.assertIn('held: another renumber is blocked', reasons[(2, 'number')])
        self.assertIn(STALE, reasons[(2, 'number')])
        self.assertEqual((self.s(1)['number'], self.s(2)['number']), ('X-1', 'A-102'))
        self.assertEqual(report['applied'], [(2, 'guid:p')])

    def test_a_number_already_in_the_model_does_not_hold_the_others(self):
        self.doc.outside(1, number='B-1')
        report, reasons = self.run_apply([(1, 'number', 'B-1', 'A-101'), (2, 'number', 'B-2', 'A-102')])
        self.assertEqual(reasons, {})
        self.assertEqual(sorted(report['applied']), [(1, 'number'), (2, 'number')])
        self.assertEqual(self.s(2)['number'], 'B-2')

    def test_renumber_and_name_of_one_sheet_compare_before_the_first_write(self):
        report, reasons = self.run_apply([(1, 'number', 'B-1', 'A-101'), (1, 'name', 'Roof', 'Plan A-101')])
        self.assertEqual(reasons, {})
        self.assertEqual((self.s(1)['number'], self.s(1)['name']), ('B-1', 'Roof'))

    def test_revisions_compare_the_additional_ids(self):
        report, reasons = self.run_apply([(1, 'revisions', (5, 6), (5,))])
        self.assertEqual((reasons, self.s(1)['revs']), ({}, [5, 6]))
        self.doc.outside(2, revs=[6])
        report, reasons = self.run_apply([(2, 'revisions', (5, 6), (5,)), (3, 'revisions', (), (6,))])
        self.assertIn('(now "P02")', reasons[(2, 'revisions')])
        self.assertIn('(now "P01")', reasons[(3, 'revisions')])
        self.assertEqual((self.s(2)['revs'], self.s(3)['revs']), ([6], [5]))
        self.doc.outside(3, revs=[5, 6])
        report, reasons = self.run_apply([(3, 'revisions', (6, 5), (5,))])
        self.assertEqual((report['applied'], reasons), ([(3, 'revisions')], {}))
        self.assertNotIn((3, 'revisions'), self.doc.writes)

    def test_title_block_compares_the_set_of_type_ids(self):
        self.doc.outside(2, blocks=[11])
        report, reasons = self.run_apply([(1, 'title_block', 11, (10,)), (2, 'title_block', 11, (10,)),
                                          (3, 'title_block', 11, (11,))])
        self.assertEqual(sorted(report['applied']), [(1, 'title_block'), (2, 'title_block')])
        self.assertIn('(now "TB : A1")', reasons[(3, 'title_block')])
        self.assertEqual((self.s(1)['blocks'], self.s(3)['blocks']), ([11], [10]))
        self.assertNotIn((2, 'title_block'), self.doc.writes)

    def test_title_block_change_that_changes_a_parameter_does_not_trip_the_parameter_edit(self):
        self.doc.on_type_change[11] = {'guid:p': 'from the type'}
        report, reasons = self.run_apply([(1, 'title_block', 11, (10,)), (1, 'guid:p', 'typed', 'old')])
        self.assertEqual(reasons, {})
        self.assertEqual((self.s(1)['blocks'], self.s(1)['params']['guid:p']), ([11], 'typed'))

    def test_edit_without_an_original_keeps_todays_behaviour(self):
        self.doc.outside(1, p='outside')
        report, reasons = self.run_apply([(1, 'guid:p', 'new'), (2, 'guid:p', 'new', None)])
        self.assertEqual(reasons, {})
        self.assertEqual((self.s(1)['params']['guid:p'], self.s(2)['params']['guid:p']), ('new', 'new'))

    def test_start_rolls_back_when_the_failure_options_throw(self):
        self.doc.fail_options = True
        with self.assertRaises(RuntimeError):
            self.apply._start(self.doc, 'Sheet Studio: test', [])
        self.assertEqual([tx.state for tx in Tx.started], ['RolledBack'])

    def test_apply_and_run_group_leave_nothing_open_when_the_start_throws(self):
        self.doc.fail_options = True
        with self.assertRaises(RuntimeError):
            self.apply.apply_edits(self.doc, [(1, 'guid:p', 'new', 'old')])
        report = self.writes.new_report()
        with self.assertRaises(RuntimeError) as caught:
            self.writes.run_group(self.doc, 'Sheet Studio: test', report, lambda: None)
        self.assertIn('nothing was changed', str(caught.exception))
        self.assertTrue(Tx.started)
        self.assertNotIn('Started', [tx.state for tx in Tx.started])
        self.assertEqual(self.s(1)['params']['guid:p'], 'old')


if __name__ == '__main__':
    unittest.main()
