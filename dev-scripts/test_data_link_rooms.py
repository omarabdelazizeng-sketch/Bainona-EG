#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P4 decisions, real workbook round trip, and stateful API-boundary failures.

Existing test suites/fakes are imported unchanged. These do not prove Revit's
warning population or IronPython overload resolution; see TEST_CASES.md.
"""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_data_link_write as w
import test_data_link_xlsx as x
from Autodesk.Revit import DB
from bainona import data_link_rooms as rooms
from bainona import data_link_logic as logic
from bainona import data_link_values as values
from bainona import data_link_write as writer
from bainona import data_link_collect as collect
from bainona import data_link_xlsx as excel

f, TS = w.f, w.TS
EXTRA = 'builtin:-100|instance'


def record(uid='new:Rooms:2', number='001', name='غرفة اجتماعات', phase='المرحلة الأولى', mode='rooms'):
    return dict(unique_id=uid, mode=mode, phase=phase, phase_id='801', level='',
                parameters={rooms.NUMBER: number, rooms.NAME: name})


class PureTests(unittest.TestCase):
    def test_status_uses_location_then_warning_and_zero_area(self):
        self.assertEqual(rooms.status(False, 0, True, True), 'Unplaced')
        self.assertEqual(rooms.status(True, 0), 'Not enclosed')
        self.assertEqual(rooms.status(True, 0, True), 'Redundant')
        self.assertEqual(rooms.status(True, 12.5, True), 'Placed')
        self.assertEqual(rooms.status(True, 12.5, False, True), 'Placed')

    def test_exact_phase_matching_arabic_case_whitespace_and_ambiguity(self):
        phases = [('المرحلة الأولى', '801'), ('New Construction', '802')]
        self.assertEqual(rooms.validate_new(record(), phases, [], set()), ('801', []))
        for phase in ('', ' المرحلة الأولى', 'المرحلة الأولى ', 'new construction', 'New Construction '):
            self.assertTrue(rooms.validate_new(record(phase=phase), phases, [], set())[1])
        self.assertTrue(rooms.validate_new(record(), phases + [phases[0]], [], set())[1])

    def test_required_names_level_information_and_leading_zeros(self):
        for key in (rooms.NUMBER, rooms.NAME):
            row = record()
            row['parameters'][key] = '  '
            self.assertTrue(rooms.validate_new(row, [('المرحلة الأولى', '801')], [], set())[1])
        row = dict(record(), level='Level 01')
        self.assertFalse(rooms.validate_new(row, [('المرحلة الأولى', '801')], ['Level 01'], set())[1])
        self.assertTrue(rooms.validate_new(row, [('المرحلة الأولى', '801')], ['Level 02'], set())[1])
        self.assertNotEqual(rooms.duplicate_key('P', '001', 'Room'), rooms.duplicate_key('P', '1', 'Room'))

    def test_duplicate_guard_model_file_phase_and_invalid_predecessor(self):
        row = record()
        occupied = {rooms.duplicate_key(row['phase'], '001', row['parameters'][rooms.NAME])}
        self.assertIn('already exists', rooms.validate_new(row, [(row['phase'], '801')], [], occupied)[1][0])
        occupied = set()
        self.assertFalse(rooms.validate_new(row, [(row['phase'], '801')], [], occupied)[1])
        self.assertTrue(rooms.validate_new(row, [(row['phase'], '801')], [], occupied)[1])
        later_phase = dict(row, phase='Existing')
        self.assertFalse(rooms.validate_new(later_phase, [('Existing', '802')], [], occupied)[1])
        occupied = set()
        invalid = dict(row, level='Missing')
        rooms.validate_new(invalid, [(row['phase'], '801')], [], occupied)
        self.assertTrue(rooms.validate_new(row, [(row['phase'], '801')], [], occupied)[1])

    def test_new_staging_freezes_creation_without_forking_edit_wire(self):
        row = record()
        specs = rooms.fixed_specs('rooms')
        staging = values.StagedEdits([rooms.staged_row(row, specs)], specs)
        staging.stage_new(row)
        staging.validate()
        self.assertFalse(staging.problems)
        payload = staging.payload()
        row['parameters'][rooms.NAME] = 'changed after submit'
        restored = json.loads(values.thaw_edits(payload)[0]['text'])
        self.assertEqual(restored['parameters'][rooms.NAME], 'غرفة اجتماعات')
        staging.clear()
        self.assertFalse(staging.edits)

    def test_new_rows_cannot_be_used_for_model_actions(self):
        row = rooms.staged_row(record(), rooms.fixed_specs('rooms'))
        self.assertFalse(any(flag for flag, reason in logic.capabilities([row], {}).values()))


class WorkbookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / 'rooms.xlsx')
        self.specs = rooms.fixed_specs('rooms') + [x.spec()]
        self.ctx = dict(phases=[('المرحلة الأولى', '801')], levels=['Level 01'], occupied=set())

    def export(self, mode='rooms', rows=None):
        self.specs = rooms.fixed_specs(mode) + [x.spec()]
        excel.export_workbook(self.path, rows or [], self.specs, x.IDENTITY, spatial_mode=mode)

    def append(self, entries):
        def transform(data):
            root = ET.fromstring(data)
            sheet = root.find(x.NS + 'sheetData')
            start = len(sheet) + 1
            for index, entry in enumerate(entries, start):
                row = ET.SubElement(sheet, x.NS + 'row', r=str(index))
                cells = [''] * 5 + [entry.get(logic.column_id(s), '') for s in self.specs]
                cells[0], cells[1] = entry.get('element_id', ''), entry.get('unique_id', '')
                for col, value in enumerate(cells):
                    cell = ET.SubElement(row, x.NS + 'c', r=excel.core.col_to_letter(col) + str(index), t='inlineStr')
                    ET.SubElement(ET.SubElement(cell, x.NS + 'is'), x.NS + 't').text = value
            return ET.tostring(root, encoding='utf-8')
        x.rewrite(self.path, {'xl/worksheets/sheet1.xml': transform})

    def new_entry(self, number='001'):
        return {rooms.NUMBER: number, rooms.NAME: 'غرفة اجتماعات', rooms.PHASE: 'المرحلة الأولى',
                rooms.LEVEL: 'Level 01', rooms.DEPARTMENT: 'الإدارة', EXTRA: '001'}

    def preview(self, **kwargs):
        return excel.preview(excel.read_import(self.path, x.IDENTITY), [], creation_context=self.ctx, **kwargs)

    def test_empty_template_three_new_rows_stage_and_reimport_no_duplicates(self):
        self.export()
        self.append([self.new_entry(n) for n in ('001', '002', '003')])
        book = excel.read_import(self.path, x.IDENTITY)
        self.assertEqual(book['meta']['spatial_mode'], 'rooms')
        self.assertEqual(excel.core.read_sheet_names(self.path)[0], 'Rooms')
        result = self.preview()
        self.assertEqual(result['counts']['new_unplaced'], 3)
        self.assertEqual(result['counts']['rows_not_found'], 0)
        self.assertEqual({c['status'] for c in result['cells']}, {'new'})
        self.assertIn('information only', result['cells'][0]['detail'])
        self.assertEqual(result['creations'][0]['parameters'][rooms.DEPARTMENT], 'الإدارة')
        self.ctx['occupied'] = {rooms.duplicate_key(r['phase'], r['parameters'][rooms.NUMBER], r['parameters'][rooms.NAME])
                                for r in result['creations']}
        repeated = self.preview()
        self.assertEqual((repeated['counts']['new_unplaced'], repeated['counts']['problem']), (0, 3))

    def test_duplicate_rows_missing_fields_and_formula_errors_are_row_problems(self):
        self.export()
        self.append([self.new_entry(), self.new_entry(), dict(self.new_entry('003'), **{rooms.PHASE: ''})])
        result = self.preview()
        self.assertEqual((result['counts']['new_unplaced'], result['counts']['problem']), (1, 2))
        x.rewrite(self.path, {'xl/worksheets/sheet1.xml': x.set_cell('F2', None, 'n', '1+1')})
        result = self.preview()
        self.assertEqual(result['counts']['new_unplaced'], 1)
        self.assertIn('no cached', result['cells'][0]['problem'])

    def test_blank_options_do_not_change_creation_validation(self):
        self.export()
        self.append([self.new_entry(), dict(self.new_entry('002'), **{rooms.NAME: ''})])
        self.assertEqual(self.preview()['counts'], self.preview(blank_clears=True)['counts'])
        self.export()
        self.append([dict(self.new_entry(), **{rooms.DEPARTMENT: ''})])
        self.assertNotIn(rooms.DEPARTMENT, self.preview()['creations'][0]['parameters'])
        self.assertEqual(self.preview(blank_clears=True)['creations'][0]['parameters'][rooms.DEPARTMENT], '')

    def test_identity_and_original_integrity_still_block_new_rows(self):
        self.export()
        self.append([self.new_entry()])
        with self.assertRaises(ValueError):
            excel.read_import(self.path, dict(x.IDENTITY, path='other.rvt'))
        x.rewrite(self.path, {'xl/worksheets/sheet2.xml': lambda data: data.replace(b'UniqueId', b'Changed!')})
        with self.assertRaises(ValueError):
            self.preview()

    def test_one_blank_identity_is_never_silently_created_and_elements_unchanged(self):
        self.export()
        self.append([dict(self.new_entry(), element_id='123')])
        with self.assertRaises(ValueError):
            self.preview()
        excel.export_workbook(self.path, [x.row()], [x.spec()], x.IDENTITY)
        self.append([self.new_entry()])
        with self.assertRaises(ValueError):
            excel.read_import(self.path, x.IDENTITY)

    def test_spaces_template_omits_department_and_creates_unplaced(self):
        self.export('spaces')
        self.append([self.new_entry()])
        result = self.preview()
        self.assertEqual(result['counts']['new_unplaced'], 1)
        self.assertEqual(result['creations'][0]['mode'], 'spaces')
        self.assertNotIn(rooms.DEPARTMENT, result['creations'][0]['parameters'])


class SpatialCollector(f.Collector):
    def OfCategory(self, category):
        self.elements = [e for e in self.elements if e.Category is not None and f.ids.id_int(e.Category.Id) == category]
        return self

    def OfClass(self, cls):
        self.elements = [e for e in self.elements if isinstance(e, cls)]
        return self

    def ToElementIds(self):
        return [e.Id for e in self.elements]


class Phase(f.Element):
    pass


class Level(f.Element):
    pass


class SpatialState(object):
    def Start(self):
        self.before_elements = dict(self.doc.elements)
        return super(SpatialState, self).Start()

    def RollBack(self):
        result = super(SpatialState, self).RollBack()
        self.doc.elements = dict(self.before_elements)
        return result


class SpatialTx(SpatialState, w.Tx):
    pass


class SpatialGroup(SpatialState, w.Group):
    pass


class SpatialDocument(w.Document):
    def __init__(self):
        super(SpatialDocument, self).__init__([Phase(801, name='المرحلة الأولى'), Level(802, name='Level 01')])
        self.Phases = [self.elements[801]]
        self.Create = NS(NewRoom=lambda phase: self.create(phase, 'rooms'),
                         NewSpace=lambda phase: self.create(phase, 'spaces'))
        self.next_id, self.operations = 901, []

    def create(self, phase, mode):
        eid = self.next_id
        self.next_id += 1
        self.operations.append(('create', mode, self.transactions[-1].name if self.transactions else 'fixture'))
        specs = rooms.fixed_specs(mode) + [x.spec()]
        params = [w.Parameter(int(s['key'].split(':')[1]), s['name'], s['storage'],
                   801 if logic.column_id(s) == rooms.PHASE else -1 if s['storage'] == 'ElementId' else
                   0.0 if s['storage'] == 'Double' else '', readonly=s.get('spatial_readonly', False)) for s in specs]
        element = f.Element(eid, f.Category(int(rooms.CATEGORY_IDS[mode]), mode.title()), params=params, geometry=False)
        element.Location, element.Area, element.GroupId = None, 0.0, f.ElementId(-1)
        for param in params:
            param.doc, param.eid = self, eid
        self.elements[eid] = element
        return element

    def GetWarnings(self):
        return []


class ApiTests(unittest.TestCase):
    setUp = w.WriterTests.setUp

    def build(self, mode='rooms'):
        self.spatial = patch.multiple(DB, create=True, FilteredElementCollector=SpatialCollector,
                         Phase=Phase, Level=Level, Transaction=SpatialTx, TransactionGroup=SpatialGroup,
                         BuiltInCategory=NS(OST_Rooms=-2000160, OST_MEPSpaces=-2003600, OST_RvtLinks=-2001352, OST_Cameras=-2000500))
        self.spatial.start()
        self.addCleanup(self.spatial.stop)
        self.specs = rooms.fixed_specs(mode) + [x.spec()]
        return SpatialDocument()

    def payload(self, records):
        staging = values.StagedEdits([], self.specs)
        for row in records:
            staging.stage_new(row)
        return staging.payload()

    def test_create_three_postcommit_ids_added_params_and_reimport_apply_guard(self):
        doc = self.build()
        records = [record('new:' + n, number=n) for n in ('001', '002', '003')]
        records[0]['parameters'].update({rooms.DEPARTMENT: 'الإدارة', EXTRA: '001'})
        payload = self.payload(records)
        report = writer.apply(doc, payload, self.specs, None)
        self.assertEqual(report['counts']['committed'], 3)
        self.assertEqual(len(report['created']), 3)
        self.assertTrue(all(doc.GetElement(r['unique_id']).Location is None for r in report['created']))
        self.assertEqual(doc.elements[901].get_Parameter(-100).value, '001')
        self.assertEqual(doc.transactions[0].state, TS.Committed)
        again = writer.apply(doc, payload, self.specs, None)
        self.assertEqual((len(again['created']), again['counts']['skipped']), (0, 3))
        self.assertEqual(len([e for e in doc.elements.values() if hasattr(e, 'Area')]), 3)

    def test_atomic_creation_set_rejection_halves_and_no_orphans(self):
        doc = self.build()
        # Reject the required name, even on retry; a rolled-back new element
        # must disappear instead of remaining with Revit's default number/name.
        original = doc.create
        def create(phase, mode):
            element = original(phase, mode)
            param = element.get_Parameter(-1006900)
            setter = param.Set
            param.Set = lambda text: False if text == 'BAD' else setter(text)
            return element
        doc.create = create
        report = writer.apply(doc, self.payload([record('new:1'), record('new:2', '002', 'BAD'), record('new:3', '003')]), self.specs, None)
        self.assertEqual((report['counts']['committed'], report['counts']['rolled_back']), (2, 1))
        self.assertGreater(report['retries'], 0)
        self.assertEqual(len([e for e in doc.elements.values() if hasattr(e, 'Area')]), 2)

    def test_pending_creation_stops_all_edits_no_further_document_reads(self):
        doc = self.build()
        existing = doc.create(doc.Phases[0], 'rooms')
        rows = collect.read_rows(doc, [existing.Id], self.specs, 'instances')
        staging = values.StagedEdits(rows, self.specs)
        staging.stage(existing.UniqueId, EXTRA, 'must not be written')
        for index in range(101):
            staging.stage_new(record('new:{0:03d}'.format(index), number=str(index)))
        doc.pending = True
        report = writer.apply(doc, staging.payload(), self.specs, None)
        self.assertTrue(report['unresolved'])
        self.assertFalse(report['created'])
        self.assertTrue(writer.has_unresolved())
        self.assertEqual(len(doc.transactions), 2)
        self.assertEqual(doc.transactions[0].state, TS.Started)
        self.assertEqual(len(doc.operations), 101)  # fixture plus first 100; no second chunk
        self.assertEqual(existing.get_Parameter(-100).value, '')

    def test_failed_group_removes_created_ids_and_elements(self):
        doc = self.build()
        doc.group_fail = True
        report = writer.apply(doc, self.payload([record()]), self.specs, None)
        self.assertFalse(report['created'])
        self.assertEqual(report['counts']['committed'], 0)
        self.assertEqual(set(doc.elements), {801, 802})

    def test_new_space_uses_phase_overload(self):
        doc = self.build('spaces')
        report = writer.apply(doc, self.payload([record(mode='spaces')]), self.specs, None)
        self.assertEqual(len(report['created']), 1)
        self.assertEqual(doc.operations[0][1], 'spaces')

    def test_stale_phase_duplicate_and_linked_documents_do_not_create(self):
        doc = self.build()
        bad = dict(record(), phase='New phase')
        report = writer.apply(doc, self.payload([bad]), self.specs, None)
        self.assertEqual(report['counts']['skipped'], 1)
        self.assertFalse(doc.operations)
        doc.IsLinked = True
        report = writer.apply(doc, self.payload([record()]), self.specs, None)
        self.assertEqual(report['counts']['skipped'], 1)
        self.assertFalse(doc.operations)

    def test_warning_ids_localization_winner_and_fallback(self):
        doc = self.build()
        for number in range(3):
            doc.create(doc.Phases[0], 'rooms')
        doc.elements[901].Location, doc.elements[901].Area = object(), 14.2
        doc.elements[902].Location = object()
        doc.GetWarnings = lambda: [NS(GetFailureDefinitionId=lambda: 'redundant',
                                      GetFailingElements=lambda: [f.ElementId(901), f.ElementId(902), f.ElementId(903)])]
        with patch.object(DB, 'BuiltInFailures', NS(RoomFailures=NS(RoomsInSameRegionRooms='redundant', RoomNotEnclosedRooms='open')), create=True):
            rows = collect.read_rows(doc, rooms.collect_ids(doc, 'rooms'), self.specs, 'instances')
            self.assertFalse(rooms.decorate(doc, rows, 'rooms'))
            self.assertEqual([r['status'] for r in rows], ['Placed', 'Redundant', 'Unplaced'])
        with patch.object(DB, 'BuiltInFailures', NS(), create=True):
            self.assertIn('unavailable', rooms.decorate(doc, rows, 'rooms'))
            self.assertEqual(rows[1]['status'], 'Not enclosed')

    def handler(self, doc):
        import test_data_link_ui as ui
        modules = ui.fake_modules()
        modules['Autodesk.Revit.DB'] = DB
        modules['Autodesk.Revit'].DB = DB
        doc.Title, doc.GetHashCode = 'P4 test', lambda: 1
        uidoc = NS(Document=doc, Selection=NS(GetElementIds=lambda: ui.Ids()),
                   ActiveView=NS(IsTemplate=False, Name='Plan'))
        with patch.dict(sys.modules, modules):
            module = ui.load('dl_handler_p4_test', 'dl_handler.py')
        handler = module.DataLinkHandler(NS(ActiveUIDocument=uidoc), None)
        handler._model_identity = Mock(return_value=x.IDENTITY)
        return handler, uidoc

    def test_handler_load_fixed_columns_and_creation_import_apply_refresh(self):
        doc = self.build()
        handler, uidoc = self.handler(doc)
        loaded = handler._load(doc, uidoc, ('load', 'model', 'instances', (), (), 'rooms'))
        self.assertFalse(loaded['rows'])
        self.assertFalse(loaded['has_spaces'])
        self.assertEqual([logic.column_id(s) for s in handler._loaded_specs],
                         [logic.column_id(s) for s in rooms.fixed_specs('rooms')])
        helper = WorkbookTests()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        helper.export()
        helper.append([helper.new_entry(n) for n in ('001', '002', '003')])
        imported = handler._import(doc, helper.path)
        preview = imported['previews'][0]
        self.assertEqual(preview['counts']['new_unplaced'], 3)
        rows = [rooms.staged_row(r, imported['specs']) for r in preview['creations']]
        staging = values.StagedEdits(rows, imported['specs'])
        excel.stage_preview(preview, staging)
        handler.adopt_import(rows, imported['specs'], 'instances', 'rooms')
        result = handler._apply(doc, staging.payload())
        self.assertEqual(len(result['report']['created']), 3)
        self.assertEqual(len(result['rows']), 3)
        self.assertTrue(all(r['previous_unique_id'].startswith('new:') and r['status'] == 'Unplaced' for r in result['rows']))
        self.assertFalse(any(r.get('is_new') for r in handler._loaded_rows))
        self.assertEqual(handler._import(doc, helper.path)['previews'][0]['counts']['new_unplaced'], 0)

    def test_spaces_mode_load_is_guarded_by_actual_spaces(self):
        doc = self.build('spaces')
        handler, uidoc = self.handler(doc)
        with self.assertRaises(ValueError):
            handler._load(doc, uidoc, ('load', 'model', 'instances', (), (), 'spaces'))
        doc.create(doc.Phases[0], 'spaces')
        result = handler._load(doc, uidoc, ('load', 'model', 'instances', (), (), 'spaces'))
        self.assertTrue(result['has_spaces'])
        self.assertEqual(result['rows'][0]['status'], 'Unplaced')
        self.assertNotIn(rooms.DEPARTMENT, [logic.column_id(s) for s in handler._loaded_specs])

    def test_existing_spatial_excel_edits_reuse_orig_units_and_writer_guards(self):
        doc = self.build()
        created = writer.apply(doc, self.payload([record()]), self.specs, None)['created'][0]
        handler, uidoc = self.handler(doc)
        handler._load(doc, uidoc, ('load', 'model', 'instances', (), (EXTRA,), 'rooms'))
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'rooms.xlsx')
            handler._export(doc, ('export', path, (created['unique_id'],), 'model', 'instances'))
            x.rewrite(path, {'xl/worksheets/sheet1.xml': x.set_cell('G2', 'اسم جديد')})
            imported = handler._import(doc, path)
            preview = imported['previews'][0]
            self.assertEqual((preview['counts']['change'], preview['counts']['problem']), (1, 0))
            staging = values.StagedEdits(imported['rows'], imported['specs'], imported['choices'])
            excel.stage_preview(preview, staging)
            report = writer.apply(doc, staging.payload(), imported['specs'], None)
            self.assertEqual(report['counts']['committed'], 1)
            self.assertEqual(doc.GetElement(created['unique_id']).get_Parameter(-1006900).value, 'اسم جديد')
            x.rewrite(path, {'xl/worksheets/sheet1.xml': x.set_cell('J2', '50 m2')})
            problems = handler._import(doc, path)['previews'][0]
            self.assertTrue(any(c['column_id'] == rooms.AREA and c['status'] == 'problem' for c in problems['cells']))


class WindowTests(unittest.TestCase):
    def test_creation_success_replaces_synthetic_grid_identity(self):
        import test_data_link_editing as editing
        cls = editing.detached_window_class()
        cls._receive_apply.__globals__.update(rooms=rooms, json=json)
        window = cls.__new__(cls)
        new = record()
        window._specs = rooms.fixed_specs('rooms')
        window._rows = [rooms.staged_row(new, window._specs)]
        window._staged = values.StagedEdits(window._rows, window._specs)
        window._staged.stage_new(new)
        window._set_rows = Mock()
        fresh = dict(window._rows[0], unique_id='uid-901', previous_unique_id=new['unique_id'],
                     element_id='901', is_new=False, status='Unplaced')
        report = dict(unresolved=False, cells=[dict(unique_id=new['unique_id'], column_id=rooms.CREATE_COLUMN,
                      status='committed', reason='Created unplaced element 901')])
        window._receive_apply(dict(report=report, rows=[fresh], choices={}, dropdowns=[], message='created'))
        self.assertFalse(window._staged.edits)
        self.assertEqual(window._set_rows.call_args.args[0][0]['unique_id'], 'uid-901')

    def test_failed_creation_stays_staged_with_reason_and_clear_discards_it(self):
        import test_data_link_editing as editing
        cls = editing.detached_window_class()
        cls._receive_apply.__globals__.update(rooms=rooms, json=json)
        window = cls.__new__(cls)
        new = record()
        window._specs = rooms.fixed_specs('rooms')
        window._rows = [rooms.staged_row(new, window._specs)]
        window._staged = values.StagedEdits(window._rows, window._specs)
        window._staged.stage_new(new)
        window._set_rows = Mock()
        report = dict(unresolved=False, cells=[dict(unique_id=new['unique_id'], column_id=rooms.CREATE_COLUMN,
                      status='rolled_back', reason='Rejected Number')])
        window._receive_apply(dict(report=report, rows=[], choices={}, dropdowns=[], message='failed'))
        self.assertIn((new['unique_id'], rooms.CREATE_COLUMN), window._staged.problems)
        window._staged.clear()
        self.assertFalse(window._staged.edits)


if __name__ == '__main__':
    unittest.main()
