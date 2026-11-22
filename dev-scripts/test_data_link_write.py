#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Writer against revit_stubs, with stateful rollback/commit/regeneration fakes.

Fakes are local patches. The shared revit_stubs and existing P1a suites stay
unchanged. These are failure-isolation tests, not live Revit acceptance.
"""
import os
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import revit_stubs
revit_stubs.install()
import test_data_link_collect as f
from Autodesk.Revit import DB
from bainona import data_link_collect as collect
from bainona import data_link_values as values
from bainona import data_link_write as writer
from bainona.transactions import TransactionStatus as TS


class RegenFailed(Exception):
    pass


class Parameter(f.Parameter):
    def Set(self, value):
        self.doc.sets.append((self.eid, value))
        if self.eid in self.doc.reject:
            raise ValueError('Rejected Set')
        self.doc.dirty.add(self.eid)
        self.value = f.ids.id_int(value) if self.StorageType == 'ElementId' else value
        if self.eid in self.doc.mismatch:
            self.value = 'WRONG'
        self.HasValue = True
        return True

    def ClearValue(self):
        self.doc.clears += 1
        self.HasValue = False
        return True


class Document(f.Document):
    IsWorkshared = True

    def __init__(self, elements):
        super(Document, self).__init__(elements)
        self.bad, self.owned, self.reject, self.mismatch = set(), set(), set(), set()
        self.pending, self.regen, self.post_mismatch, self.group_fail = False, False, False, False
        self.sets, self.transactions, self.dirty = [], [], set()
        self.clears = 0
        for element in elements:
            element.GroupId = f.ElementId(-1)
            for param in element._params:
                param.doc, param.eid = self, f.ids.id_int(element.Id)

    def GetElement(self, identity):
        if getattr(self, 'api_pending', False):
            raise AssertionError('No document read after Pending')
        if isinstance(identity, str) and identity.startswith('uid-'):
            return next((e for e in self.elements.values() if e.UniqueId == identity), None)
        return super(Document, self).GetElement(identity)

    def Regenerate(self):
        if self.regen:
            raise RegenFailed('Regeneration failed')
        if hasattr(self, 'regen_hook'):
            self.regen_hook()

    def GetUnits(self):
        return 'units'

    def snapshot(self):
        return [(p, p.value, p.HasValue) for e in self.elements.values() for p in e._params]


class Tx(object):
    def __init__(self, doc, name='cell'):
        self.doc, self.name, self.state = doc, name, TS.Uninitialized
        doc.transactions.append(self)

    def Start(self):
        self.before, self.old_dirty = self.doc.snapshot(), set(self.doc.dirty)
        self.doc.dirty = set()
        self.state = TS.Started
        return self.state

    def GetName(self):
        return self.name

    def GetStatus(self):
        return self.state

    def GetFailureHandlingOptions(self):
        return NS(SetFailuresPreprocessor=lambda value: value)

    def SetFailureHandlingOptions(self, options):
        self.logger = options

    def Commit(self):
        if self.doc.pending:
            self.state = TS.Pending
            self.doc.api_pending = True
        elif self.doc.bad & self.doc.dirty:
            self.RollBack()
        else:
            self.state = TS.Committed
            if self.doc.post_mismatch:
                self.before[0][0].value = 'WRONG AFTER COMMIT'
        return self.state

    def RollBack(self):
        for param, value, has in self.before:
            param.value, param.HasValue = value, has
        self.doc.dirty = self.old_dirty
        self.state = TS.RolledBack
        return self.state


class SubTx(Tx):
    def Commit(self):
        self.doc.dirty.update(self.old_dirty)
        self.state = TS.Committed
        return self.state


class Group(Tx):
    def Assimilate(self):
        if self.doc.group_fail:
            return self.RollBack()
        self.state = TS.Committed
        return self.state


class WriterTests(unittest.TestCase):
    discover_and_read = f.CollectorTests.discover_and_read

    def setUp(self):
        f.CollectorTests.setUp(self)
        import types
        exceptions = types.ModuleType('Autodesk.Revit.Exceptions')
        exceptions.RegenerationFailedException = RegenFailed
        self.extra = patch.multiple(DB, create=True, Transaction=Tx, SubTransaction=SubTx,
            TransactionGroup=Group, CheckoutStatus=NS(OwnedByOtherUser='other'),
            WorksharingUtils=NS(GetCheckoutStatus=lambda doc, eid: 'other' if f.ids.id_int(eid) in doc.owned else 'mine'),
            UnitFormatUtils=NS(TryParse=lambda units, spec, text: (text.endswith(' mm'), 2.5)))
        self.extra.start()
        self.addCleanup(self.extra.stop)
        self.exc_patch = patch.dict(sys.modules, {'Autodesk.Revit.Exceptions': exceptions})
        self.exc_patch.start()
        self.addCleanup(self.exc_patch.stop)
        writer._pending_handles[:] = []

    def build(self, count=4, storage='String', raw='old', display=None, typ=False, data_type=''):
        elements = [f.Element(i+1, self.walls, params=[Parameter(-100, 'Value', storage, raw,
                                                     display=display, data_type=data_type)]) for i in range(count)]
        if typ:
            target = f.ElementType(101, self.walls, params=elements[0]._params)
            for element in elements:
                element._params = []
                element.type_id = target.Id
            elements.append(target)
        doc = Document(elements)
        specs, rows = self.discover_and_read(doc, elements[:count])
        model = values.StagedEdits(rows, specs)
        for row in rows:
            model.stage(row['unique_id'], specs[0]['key'] + '|' + specs[0]['owner'],
                        '2500 mm' if storage == 'Double' else 'new')
        return doc, specs, rows, model

    def test_halving_finds_bad_element_and_other_199_commit(self):
        doc, specs, rows, model = self.build(201)
        doc.bad = {54}
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertEqual(report['counts'], dict(committed=200, rolled_back=1, skipped=0, unresolved=0))
        self.assertEqual(doc.elements[54]._params[0].value, 'old')
        self.assertEqual(doc.elements[55]._params[0].value, 'new')
        self.assertGreater(report['retries'], 0)
        self.assertEqual(doc.transactions[0].name, 'Data Link: Apply')
        self.assertEqual(doc.transactions[0].state, TS.Committed)

    def test_pending_stops_before_next_chunk_no_rollback_no_refresh(self):
        doc, specs, rows, model = self.build(101)
        doc.pending = True
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertTrue(report['unresolved'])
        self.assertEqual(report['counts']['unresolved'], 101)
        self.assertEqual(len(doc.sets), 100)
        self.assertEqual(doc.transactions[0].state, TS.Started)
        self.assertTrue(any(tx.state == TS.Pending for tx in writer._pending_handles))
        # Reopening/retrying in this process cannot bypass the Pending latch.
        again = writer.apply(doc, model.payload(), specs, None)
        self.assertEqual(again['counts']['unresolved'], 101)
        self.assertEqual(len(doc.sets), 100)

    def test_readback_mismatch_rolls_back_cell(self):
        doc, specs, rows, model = self.build()
        doc.mismatch = {2}
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertEqual(report['counts']['committed'], 3)
        self.assertEqual(report['counts']['rolled_back'], 1)
        self.assertIn('Read-back', report['cells'][1]['reason'])
        self.assertEqual(doc.elements[2]._params[0].value, 'old')

    def test_owned_instance_or_type_skipped(self):
        for typ, owned in ((False, {2}), (True, {101}), (True, {2})):
            doc, specs, rows, model = self.build(typ=typ)
            doc.owned = owned
            report = writer.apply(doc, model.payload(), specs, None)
            self.assertEqual(report['counts']['skipped'], 4 if owned == {101} else 1)
            self.assertIn('Owned', next(c['reason'] for c in report['cells'] if c['status'] == 'skipped'))

    def test_live_readonly_global_group_and_stale_value_rechecked(self):
        doc, specs, rows, model = self.build(5)
        doc.elements[1]._params[0].IsReadOnly = True
        doc.elements[2]._params[0].global_id = f.ElementId(999)
        doc.elements[3].GroupId = f.ElementId(200)
        doc.elements[4]._params[0].value = 'changed outside grid'
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertEqual(report['counts']['committed'], 1)
        self.assertEqual(report['counts']['skipped'], 4)
        self.assertEqual([eid for eid, value in doc.sets], [5])

    def test_type_aliases_written_once_and_conflict_never_writes(self):
        doc, specs, rows, model = self.build(typ=True)
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertEqual(report['counts']['committed'], 4)
        self.assertEqual(len(doc.sets), 1)
        doc, specs, rows, model = self.build(typ=True)
        payload = list(model.payload())
        payload[0] = payload[0][:2] + ('different',) + payload[0][3:]
        report = writer.apply(doc, tuple(payload), specs, None)
        self.assertEqual(report['counts']['skipped'], 4)
        self.assertFalse(doc.sets)

    def test_type_changed_since_staging_and_deleted_row(self):
        doc, specs, rows, model = self.build(typ=True)
        doc.elements[1].type_id = f.ElementId(-1)
        del doc.elements[2]
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertEqual(report['counts']['skipped'], 2)

    def test_double_uses_live_spec_and_units_no_parse_no_set(self):
        doc, specs, rows, model = self.build(2, 'Double', 1.23456789, '1235 mm', data_type='length')
        model.stage('uid-2', 'builtin:-100|instance', 'not a number')
        parsed = []
        def parse(units, spec, text):
            parsed.append((units, spec.TypeId, text))
            return text.endswith(' mm'), 2.5
        with patch.object(DB.UnitFormatUtils, 'TryParse', parse):
            report = writer.apply(doc, model.payload(), specs, None)
        self.assertEqual(report['counts']['committed'], 1)
        self.assertEqual(report['counts']['skipped'], 1)
        self.assertEqual(parsed[0], ('units', 'length', '2500 mm'))
        self.assertEqual(doc.sets, [(1, 2.5)])
        self.assertTrue(report['cells'][1]['problem'])

    def test_regeneration_failure_stops_and_rolls_back_apply_group(self):
        doc, specs, rows, model = self.build()
        doc.regen = True
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertTrue(report['stopped'])
        self.assertEqual(len(doc.sets), 1)
        self.assertTrue(all(p.value == 'old' for e in doc.elements.values() for p in e._params))

    def test_post_commit_mismatch_and_group_failure_never_report_committed(self):
        for attr in ('post_mismatch', 'group_fail'):
            doc, specs, rows, model = self.build()
            setattr(doc, attr, True)
            report = writer.apply(doc, model.payload(), specs, None)
            self.assertFalse(report['counts']['committed'])
            self.assertTrue(all(p.value == 'old' for e in doc.elements.values() for p in e._params))

    def test_later_chunk_cannot_silently_change_an_earlier_committed_value(self):
        doc, specs, rows, model = self.build(101)
        def later_change():
            if len(doc.sets) == 101:
                doc.elements[1]._params[0].value = 'Driven by a later chunk'
        doc.regen_hook = later_change
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertEqual(report['counts']['rolled_back'], 101)
        self.assertEqual(report['counts']['committed'], 0)
        self.assertTrue(all(p.value == 'old' for e in doc.elements.values() for p in e._params))

    def test_rejected_set_does_not_spoil_other_cells_and_logger_only_logs(self):
        doc, specs, rows, model = self.build()
        doc.reject = {2}
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertEqual(report['counts']['committed'], 3)
        self.assertEqual(report['counts']['rolled_back'], 1)
        logs = []
        accessor = NS(GetFailureMessages=lambda: [NS(GetSeverity=lambda: 'Warning', GetDescriptionText=lambda: 'Keep me')])
        self.assertEqual(writer._logger(NS(print_md=logs.append)).PreprocessFailures(accessor), 'Continue')
        self.assertIn('Keep me', logs[0])

    def test_tolerance_is_relative_and_nonfinite_never_matches(self):
        self.assertTrue(writer._equal(1000 + 1e-7, 1000, 'Double'))
        self.assertFalse(writer._equal(1e-12, 0, 'Double'))
        self.assertFalse(writer._equal(float('nan'), 0, 'Double'))

    def test_integer_yesno_and_arabic_strings_use_typed_setters(self):
        for storage, raw, display, dtype, typed, expected in (
                ('Integer', 12, '12', '', '0013', 13),
                ('Integer', 1, 'Yes', f.YESNO.TypeId, 'FaLsE', 0),
                ('String', 'old', 'old', '', 'باب 0012', 'باب 0012'),
                ('String', 'old', 'old', '', '', '')):
            doc, specs, rows, unused = self.build(1, storage, raw, display, data_type=dtype)
            model = values.StagedEdits(rows, specs)
            model.stage('uid-1', 'builtin:-100|instance', typed)
            report = writer.apply(doc, model.payload(), specs, None)
            self.assertEqual(report['counts']['committed'], 1)
            self.assertEqual(doc.sets, [(1, expected)])
            self.assertIs(type(doc.sets[0][1]), type(expected))

    def test_elementid_choices_negative_from_unedited_row_and_long_ids(self):
        for wanted, expected in (('طابق 01', 21474836550), ('Auto', -2)):
            doc, specs, rows, unused = self.build(1, 'ElementId', 101, 'Old')
            doc.elements[101] = f.Element(101, name='Old')
            doc.elements[21474836550] = f.Element(21474836550, name='طابق 01')
            specs[0]['choices'] = [('Auto', '-2')]
            choices, dropdowns = collect.element_id_choices(doc, rows, specs)
            choices['builtin:-100|instance'].append(('Auto', '-2'))
            model = values.StagedEdits(rows, specs, choices)
            model.stage('uid-1', 'builtin:-100|instance', wanted)
            report = writer.apply(doc, model.payload(), specs, None)
            self.assertEqual(report['counts']['committed'], 1)
            self.assertEqual(f.ids.id_int(doc.sets[0][1]), expected)

    def test_clearvalue_only_shared_hide_when_no_value_and_rechecked(self):
        parameter = Parameter(200, 'Hidden', 'Integer', 7,
                              guid='a72a0047-9be9-4996-b640-7d07309526c1')
        pe = f.ParameterElement(200, parameter.Definition)
        pe.ShouldHideWhenNoValue = lambda: True
        element = f.Element(1, self.walls, params=[parameter])
        doc = Document([element, pe])
        specs, rows = self.discover_and_read(doc, [element])
        model = values.StagedEdits(rows, specs)
        col = specs[0]['key'] + '|instance'
        model.stage('uid-1', col, '')
        payload = model.payload()
        pe.ShouldHideWhenNoValue = lambda: False
        report = writer.apply(doc, payload, specs, None)
        self.assertEqual(report['counts']['skipped'], 1)
        self.assertEqual(doc.clears, 0)
        pe.ShouldHideWhenNoValue = lambda: True
        report = writer.apply(doc, payload, specs, None)
        self.assertEqual(report['counts']['committed'], 1)
        self.assertEqual(doc.clears, 1)
        self.assertFalse(parameter.HasValue)

    def test_known_reference_kinds_get_dropdowns_unknown_uses_name_matching(self):
        class Level(f.Element):
            pass

        class Collector(f.Collector):
            def OfClass(self, cls):
                self.elements = [e for e in self.elements if isinstance(e, cls)]
                return self

        level = Level(21474836550, name='Level 01')
        doc = Document([level, f.Element(2, name='Other name')])
        spec = dict(key='builtin:-100', owner='instance', storage='ElementId')
        with patch.multiple(DB, create=True, Level=Level, BuiltInParameter=NS(FAMILY_LEVEL_PARAM=-100),
                            FilteredElementCollector=Collector):
            choices, dropdowns = collect.element_id_choices(doc, [], [spec])
        self.assertEqual(choices['builtin:-100|instance'], [('Level 01', '21474836550')])
        self.assertEqual(dropdowns, ['builtin:-100|instance'])
        choices, dropdowns = collect.element_id_choices(doc, [], [spec])
        self.assertFalse(dropdowns)
        self.assertIn(('Other name', '2'), choices['builtin:-100|instance'])


if __name__ == '__main__':
    unittest.main()
