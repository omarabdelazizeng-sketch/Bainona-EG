#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P5 field decisions plus real workbook/handler/shared-writer acceptance fakes."""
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
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_data_link_types as t
import test_data_link_xlsx as x
from Autodesk.Revit import DB
from bainona import data_link_collect as collect
from bainona import data_link_logic as logic
from bainona import data_link_schedules as schedules
from bainona import data_link_values as values
from bainona import data_link_write as writer
from bainona import data_link_xlsx as excel

w, f = t.w, t.f
GUID = '12345678-1234-1234-1234-123456789012'


def field(kind='Instance', key='builtin:-100', heading='Mark', **kwargs):
    return dict(field_type=kind, parameter_key=key, heading=heading, name='Parameter label', **kwargs)


class PureTests(unittest.TestCase):
    def test_field_classification_table_and_unknown_fail_closed(self):
        for kind in ('Instance', 'ElementType'):
            self.assertEqual(schedules.classify_field(kind), (kind, ''))
        for kind in ('Formula', 'Count', 'Room', 'FromRoom', 'ToRoom', 'Space', 'Material',
                     'MaterialQuantity', 'StructuralMaterial', 'ProjectInfo', 'PhysicalInstance',
                     'PhysicalType', 'RevitLinkInstance', 'RevitLinkType', 'ViewBased',
                     'Percentage', 'CombinedParameter', 'Analytical', 'CustomField', 'FutureKind'):
            self.assertEqual(schedules.classify_field(kind), (kind, 'Schedule-only field (' + kind + ')'))
        self.assertEqual(schedules.classify_field('Instance', combined=True)[0], 'CombinedParameter')
        self.assertEqual(schedules.classify_field('Instance', calculated=True)[0], 'Formula')
        self.assertEqual(schedules.classify_field('Percentage', calculated=True)[0], 'Percentage')

    def test_parameter_identity_owner_order_hidden_headings_and_blank_fallback(self):
        available = [x.spec(name='Wrong label'), x.spec('guid:' + GUID, 'type'),
                     x.spec('parameter:601', 'instance')]
        fields = [field(heading='رمز الباب', hidden=True), field('ElementType', 'guid:' + GUID, '001'),
                  field(key='parameter:601', heading=''), field('Formula', '', 'Calculated'),
                  field(key='builtin:-999', heading='Missing')]
        specs = schedules.map_columns(fields, available, 'uid-900')
        self.assertEqual([s['key'] for s in specs[:3]], ['builtin:-100', 'guid:' + GUID, 'parameter:601'])
        self.assertEqual([s['owner'] for s in specs[:3]], ['instance', 'type', 'instance'])
        self.assertEqual([logic.spec_label(s) for s in specs], ['رمز الباب', '001', 'Parameter label', 'Calculated', 'Missing'])
        self.assertTrue(specs[0]['schedule_hidden'])
        self.assertEqual(specs[3]['schedule_readonly'], 'Schedule-only field (Formula)')
        self.assertEqual(specs[4]['schedule_readonly'], 'Schedule-only field (Instance)')

    def test_type_reference_field_is_readonly_and_points_to_family_type(self):
        # Live: a door schedule's Type field (ELEM_TYPE_PARAM) was an editable raw
        # ElementId, bypassing the Family : Type column's type-first ordering.
        f = field(key='builtin:-1002050', heading='Type')
        f['type_reference'] = True
        specs = schedules.map_columns([f], [x.spec('builtin:-1002050')], 'uid-901')
        self.assertEqual(specs[0]['schedule_readonly'], schedules.TYPE_REFERENCE_REASON)
        self.assertTrue(specs[0]['key'].startswith('schedule:'))

    def test_shared_type_fields_reported_instance_use_actual_owner(self):
        spec = x.spec('guid:' + GUID, 'type')
        mapped = schedules.map_columns([field(key=spec['key'])], [spec], 's')[0]
        self.assertEqual(mapped['owner'], 'type')
        self.assertNotIn('schedule_readonly', mapped)
        both = schedules.map_columns([field(key=spec['key'])], [spec, dict(spec, owner='instance')], 's')[0]
        self.assertIn('schedule_readonly', both)

    def test_readonly_direct_source_does_not_collide_with_editable_field(self):
        fields = [field(), field('ViewBased'), field('Count', '', 'Count')]
        mapped = schedules.map_columns(fields, [x.spec()], 's')
        self.assertEqual(len(set(logic.column_id(s) for s in mapped)), 3)
        self.assertEqual(mapped[1]['schedule_source']['key'], 'builtin:-100')
        self.assertNotIn('schedule_source', mapped[2])

    def test_unavailable_schedule_kinds_do_not_use_localized_names(self):
        self.assertFalse(schedules.unavailable({}))
        for kind in ('template', 'key', 'material', 'revision', 'keynote', 'note_block',
                     'excluded_category', 'linked_only'):
            self.assertTrue(schedules.unavailable({kind: True}))


class Schedule(f.View):
    def __init__(self, eid=900, name='جدول الأبواب', category=-2000011, fields=()):
        super(Schedule, self).__init__(eid, name=name)
        self.IsInternalKeynoteSchedule = self.IsTitleblockRevisionSchedule = False
        self.fields = list(fields)
        self.Definition = NS(CategoryId=f.ElementId(category), FamilyId=f.ElementId(-1),
                             IsKeySchedule=False, IsMaterialTakeoff=False, IncludeLinkedFiles=False,
                             GetFieldOrder=lambda: list(range(len(self.fields))),
                             GetField=lambda fid: self.fields[fid])


class SharedParameterElement(f.ParameterElement):
    GuidValue = GUID


class Link(f.Element):
    pass


class Collector(f.Collector):
    def OfCategory(self, category):
        self.elements = [e for e in self.elements if e.Category and f.ids.id_int(e.Category.Id) == int(category)]
        return self

    def ToElementIds(self):
        return [e.Id for e in self.elements]

    def OfClass(self, cls):
        self.elements = [e for e in self.elements if isinstance(e, cls)]
        return self


def api_field(kind, pid, heading, hidden=False):
    return NS(FieldType=kind, ParameterId=f.ElementId(pid), ColumnHeading=heading,
              GetName=lambda: 'API name', IsHidden=hidden, IsCombinedParameterField=False,
              IsCalculatedField=kind == 'Formula')


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        t.TypeWriteTests.setUp(self)
        categories = NS(OST_RvtLinks=-2001352, OST_Cameras=-2000500, OST_Sheets=-2003100,
                        OST_Views=-2000279, OST_GenericAnnotation=-2000150,
                        OST_Revisions=-2006070, OST_KeynoteTags=-2005029,
                        OST_Rooms=-2000160, OST_MEPSpaces=-2003600)
        self.api = patch.multiple(DB, create=True, ViewSchedule=Schedule,
                                  SharedParameterElement=SharedParameterElement,
                                  RevitLinkInstance=Link, BuiltInCategory=categories,
                                  FilteredElementCollector=Collector,
                                  Category=NS(GetCategory=lambda doc, eid: self.walls))
        self.api.start()
        self.addCleanup(self.api.stop)

    def build(self):
        typ = f.ElementType(101, self.walls, [t.TypeParameter(-101, 'Type Mark', value='T01')], name='D2', family='باب')
        other = f.ElementType(102, self.walls, [t.TypeParameter(-101, 'Type Mark', value='T02')], name='D10', family='باب')
        door = t.TypeElement(1, self.walls, 101, [t.TypeParameter(-100, 'Mark', value='001')])
        door.valid = [101, 102]
        unrelated = t.TypeElement(2, self.walls, 101, [t.TypeParameter(-100, 'Mark', value='002')])
        unrelated.valid = [101, 102]
        schedule = Schedule(fields=[api_field('Instance', -100, 'رقم الباب', True),
                                    api_field('ElementType', -101, 'Type code'),
                                    api_field('Formula', -1, 'Calculated'),
                                    api_field('ViewBased', -100, 'Readonly Mark')])
        doc = t.TypeDocument([door, unrelated, typ, other, schedule])
        doc.view_members[900] = {1, 101}  # collector must still exclude types
        return doc, schedule

    def handler(self, doc):
        import test_data_link_ui as ui
        modules = ui.fake_modules()
        modules['Autodesk.Revit.DB'] = DB
        modules['Autodesk.Revit'].DB = DB
        doc.Title, doc.GetHashCode = 'P5 test', lambda: 1
        uidoc = NS(Document=doc, Selection=NS(GetElementIds=lambda: ui.Ids()), ActiveView=f.View(999, name='Plan'))
        with patch.dict(sys.modules, modules):
            module = ui.load('dl_handler_p5_test', 'dl_handler.py')
        handler = module.DataLinkHandler(NS(ActiveUIDocument=uidoc), None)
        handler._model_identity = Mock(return_value=x.IDENTITY)
        return handler, uidoc

    def test_picker_excludes_all_unavailable_kinds_and_linked_only_but_keeps_mixed(self):
        doc, regular = self.build()
        for index, flag in enumerate(('IsTemplate', 'key', 'material', 'IsInternalKeynoteSchedule', 'IsTitleblockRevisionSchedule')):
            schedule = Schedule(910 + index)
            if flag in ('key', 'material'):
                setattr(schedule.Definition, 'IsKeySchedule' if flag == 'key' else 'IsMaterialTakeoff', True)
            else:
                setattr(schedule, flag, True)
            doc.elements[910 + index] = schedule
        for index, category in enumerate(schedules.EXCLUDED_CATEGORIES):
            doc.elements[920 + index] = Schedule(920 + index, category=getattr(DB.BuiltInCategory, category))
        linked = Schedule(930)
        linked.Definition.IncludeLinkedFiles = True
        doc.elements[930], doc.view_members[930] = linked, set()
        regular.Definition.IncludeLinkedFiles = True
        listed, warnings = schedules.catalogue(doc)
        self.assertEqual([s['unique_id'] for s in listed], [regular.UniqueId])
        self.assertFalse(warnings)
        doc.view_members[900] = set()
        self.assertFalse(schedules.catalogue(doc)[0])

    def test_field_parameter_key_builtin_shared_project_and_invalid(self):
        doc, schedule = self.build()
        definition = f.Definition('Project')
        doc.elements[601] = f.ParameterElement(601, definition)
        doc.elements[602] = SharedParameterElement(602, definition)
        expected = [(-100, 'builtin:-100'), (601, 'parameter:601'), (602, 'guid:' + GUID), (-1, ''), (9999, '')]
        for pid, key in expected:
            self.assertEqual(schedules._parameter_key(doc, f.ElementId(pid)), key)

    def test_handler_load_exact_scope_readonly_placeholder_and_direct_display(self):
        doc, schedule = self.build()
        handler, uidoc = self.handler(doc)
        picker = handler._load(doc, uidoc, ('load', 'model', 'instances', (), (), '', ''))
        self.assertEqual(len(picker['schedules']), 1)
        self.assertFalse(picker['rows'])
        loaded = handler._load(doc, uidoc, ('load', 'model', 'instances', (), (), '', schedule.UniqueId))
        self.assertEqual([r['element_id'] for r in loaded['rows']], ['1'])
        self.assertIn(900, doc.collectors)
        self.assertEqual([s['name'] for s in loaded['specs']], ['Family : Type', 'رقم الباب', 'Type code', 'Calculated', 'Readonly Mark'])
        cells = loaded['rows'][0]['cells']
        self.assertEqual(cells['builtin:-100|instance']['display'], '001')
        self.assertTrue(cells['builtin:-101|type']['editable'])
        formula, viewbased = [s for s in loaded['specs'] if s.get('schedule_readonly')]
        self.assertEqual(cells[logic.column_id(formula)]['display'], '—')
        self.assertEqual(cells[logic.column_id(viewbased)]['display'], '001')
        self.assertFalse(cells[logic.column_id(formula)]['editable'])
        staged = values.StagedEdits(loaded['rows'], loaded['specs'])
        self.assertFalse(staged.stage('uid-1', logic.column_id(formula), '900'))
        with self.assertRaisesRegex(writer._CellProblem, 'Schedule-only'):
            writer._guard(doc, loaded['rows'][0], viewbased)
        self.assertFalse(doc.sets)

    def test_shared_apply_mark_type_parameter_type_selector_and_refresh(self):
        doc, schedule = self.build()
        handler, uidoc = self.handler(doc)
        loaded = handler._load(doc, uidoc, ('load', 'model', 'instances', (), (), '', schedule.UniqueId))
        staging = values.StagedEdits(loaded['rows'], loaded['specs'])
        staging.stage('uid-1', 'builtin:-100|instance', '0007')
        staging.stage('uid-1', 'builtin:-101|type', 'باب جديد')
        staging.stage('uid-1', logic.TYPE_COLUMN, 'باب : D10')
        result = handler._apply(doc, staging.payload())
        self.assertEqual(result['report']['counts']['committed'], 3)
        self.assertEqual(doc.elements[1]._params[0].value, '0007')
        self.assertEqual(doc.elements[102]._params[0].value, 'باب جديد')
        self.assertEqual(doc.elements[101]._params[0].value, 'T01')
        self.assertEqual(doc.elements[2]._params[0].value, '002')
        formula = next(s for s in loaded['specs'] if s.get('schedule_field_type') == 'Formula')
        self.assertEqual(result['rows'][0]['cells'][logic.column_id(formula)]['reason'], 'Schedule-only field (Formula)')

    def test_excel_single_schedule_sheet_multicategory_orig_grey_and_shared_import(self):
        doc, schedule = self.build()
        handler, uidoc = self.handler(doc)
        loaded = handler._load(doc, uidoc, ('load', 'model', 'instances', (), (), '', schedule.UniqueId))
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'schedule.xlsx')
            handler._export(doc, ('export', path, ('uid-1',), 'model', 'instances'))
            self.assertEqual(excel.core.read_sheet_names(path)[0], schedule.Name)
            with zipfile.ZipFile(path) as archive:
                root = ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
                formula_cell = next(c for c in root.iter(x.NS + 'c') if c.get('r') == 'I2')
                self.assertEqual(formula_cell.get('s'), '2')
            x.rewrite(path, {'xl/worksheets/sheet1.xml': x.set_cell('G2', '0009')})
            imported = handler._import(doc, path)
            self.assertEqual(imported['previews'][0]['counts']['change'], 1)
            staging = values.StagedEdits(imported['rows'], imported['specs'])
            excel.stage_preview(imported['previews'][0], staging)
            handler.adopt_import(imported['rows'], imported['specs'], 'instances', '', schedules.info(doc, schedule))
            self.assertEqual(handler._apply(doc, staging.payload())['report']['counts']['committed'], 1)
            self.assertEqual(doc.elements[1]._params[0].value, '0009')
            x.rewrite(path, {'xl/worksheets/sheet1.xml': x.set_cell('I2', '20')})
            preview = handler._import(doc, path)['previews'][0]
            self.assertTrue(any(c['status'] == 'problem' and 'Schedule-only' in c['problem'] for c in preview['cells']))
            # Same workbook machinery, one visible sheet even for multiple categories.
            rows = copy.deepcopy(loaded['rows']) + [x.row('second-category', category_id='-99')]
            excel.export_workbook(path, rows, loaded['specs'], x.IDENTITY, schedule=schedules.info(doc, schedule))
            book = excel.read_import(path, x.IDENTITY)
            self.assertEqual(len(book['rows']), 2)
            self.assertEqual(len(json.loads(book['meta']['categories'])), 1)

    def test_import_refuses_changed_definition_and_missing_schedule(self):
        doc, schedule = self.build()
        handler, uidoc = self.handler(doc)
        handler._load(doc, uidoc, ('load', 'model', 'instances', (), (), '', schedule.UniqueId))
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'stale.xlsx')
            handler._export(doc, ('export', path, ('uid-1',), 'model', 'instances'))
            schedule.fields[0].FieldType = 'Room'
            with self.assertRaisesRegex(ValueError, 'fields changed'):
                handler._import(doc, path)
            schedule.Definition.IsKeySchedule = True
            with self.assertRaisesRegex(ValueError, 'unavailable'):
                handler._import(doc, path)

    def test_empty_regular_schedule_exports_header_only_with_all_columns(self):
        doc, schedule = self.build()
        doc.view_members[900] = set()
        handler, uidoc = self.handler(doc)
        handler._load(doc, uidoc, ('load', 'model', 'instances', (), (), '', schedule.UniqueId))
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'empty.xlsx')
            result = handler._export(doc, ('export', path, (), 'model', 'instances'))
            self.assertEqual((result['rows'], result['sheets']), (0, 1))
            self.assertFalse(excel.read_import(path, x.IDENTITY)['rows'])

    def test_link_proxy_cells_and_selector_stay_readonly_in_mixed_schedule(self):
        doc, schedule = self.build()
        proxy = Link(3, f.Category(-2001352, 'Links'), params=[w.Parameter(-100, 'Mark', value='LINK')])
        doc.elements[3] = proxy
        doc.view_members[900] = {1, 3}
        schedule.Definition.IncludeLinkedFiles = True
        columns = schedules.specs(doc, schedule, schedules.element_ids(doc, schedule))
        rows = schedules.read_rows(doc, schedules.element_ids(doc, schedule), columns)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(not c['editable'] and c['reason'] == 'Linked element'
                            for c in rows[1]['cells'].values()))


class WindowTests(unittest.TestCase):
    def window(self):
        import test_data_link_editing as editing
        cls = editing.detached_window_class()
        cls._spatial_layout.__globals__.update(rooms=__import__('bainona.data_link_rooms', fromlist=['rooms']))
        window = cls.__new__(cls)
        window._ready, window._syncing = True, False
        window._spatial_mode, window._schedule_mode, window._schedule_uid = '', False, 'uid-900'
        window._scope, window._mode = 'view', 'types'
        window._checked, window._columns = {'-10'}, ['builtin:-100|type']
        window._room_columns, window._element_state = {'rooms': [], 'spaces': []}, None
        window._filters, window._ticked = {}, set()
        window.UI_tabs, window.UI_room_mode = NS(SelectedIndex=2), NS(SelectedIndex=0)
        window._guard_staged = Mock(return_value=True)
        window._set_rows, window._request = Mock(), Mock()
        for name in ('UI_element_sidebar', 'UI_room_sidebar', 'UI_schedule_sidebar', 'UI_profiles_panel',
                     'UI_data_heading', 'UI_grid_hint'):
            setattr(window, name, NS())
        return window

    def test_tabs_share_grid_and_restore_elements_state_and_staged_guard(self):
        window = self.window()
        args = NS(OriginalSource=window.UI_tabs)
        window.UIe_tab(None, args)
        self.assertTrue(window._schedule_mode)
        self.assertEqual(window._spatial_mode, '')
        self.assertEqual(window.UI_schedule_sidebar.Visibility, 'visible')
        self.assertEqual(window.UI_profiles_panel.Visibility, 'collapsed')
        self.assertIn('totals are not reproduced', window.UI_grid_hint.Text)
        window.UI_tabs.SelectedIndex = 0
        window._guard_staged.return_value = False
        window.UIe_tab(None, args)
        self.assertEqual(window.UI_tabs.SelectedIndex, 2)
        window._guard_staged.return_value = True
        window.UI_tabs.SelectedIndex = 1
        window.UIe_tab(None, args)
        self.assertFalse(window._schedule_mode)
        self.assertEqual(window._spatial_mode, 'rooms')
        window.UI_tabs.SelectedIndex = 0
        window.UIe_tab(None, args)
        self.assertEqual((window._scope, window._mode, window._checked, window._columns),
                         ('view', 'types', {'-10'}, ['builtin:-100|type']))

    def test_schedule_request_is_detached_search_is_literal_and_selection_is_stable(self):
        window = self.window()
        del window._request  # exercise the actual immutable request builder
        window.handler = NS(submit=Mock())
        window._schedule_mode = True
        window._request('load')
        request = window.handler.submit.call_args.args[0]
        self.assertEqual(request[-2:], ('', 'uid-900'))
        self.assertIsInstance(request[3], tuple)
        window._schedules = [dict(unique_id='uid-900', name='جدول 001', category='أبواب'),
                             dict(unique_id='uid-901', name='Walls', category='Walls')]
        window.UI_schedule_search = NS(Text='أبواب')
        window.UI_schedule_list, window.UI_schedule_count = NS(), NS()
        window._render_schedules()
        self.assertEqual(window.UI_schedule_list.ItemsSource, ['جدول 001'])
        self.assertEqual(window.UI_schedule_list.SelectedIndex, 0)
        window.UI_schedule_search.Text = '['
        window._render_schedules()
        self.assertFalse(window.UI_schedule_list.ItemsSource)
        self.assertEqual(window._schedule_uid, 'uid-900')


if __name__ == '__main__':
    unittest.main()
