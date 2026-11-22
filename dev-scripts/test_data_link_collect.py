#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline collector contracts; fakes do not establish live Revit acceptance.

Extend revit_stubs only inside each test's patch context. Existing shared fakes
and their behaviour are untouched. Getters record reads; any write API fails.
"""
import json
import os
import sys
import unittest
import uuid
from types import SimpleNamespace as NS
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'dev-scripts'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
import revit_stubs

revit_stubs.install()
from Autodesk.Revit import DB
import System
from bainona import ids
from bainona import data_link_collect as collect


class ElementId(object):
    def __init__(self, value):
        self.Value = int(value)

    @property
    def IntegerValue(self):
        raise AssertionError('64-bit ids must use Value')


ElementId.InvalidElementId = ElementId(-1)


class ForgeTypeId(object):
    def __init__(self, value):
        self.TypeId = value

    def __eq__(self, other):
        return isinstance(other, ForgeTypeId) and self.TypeId == other.TypeId


YESNO = ForgeTypeId('autodesk.spec:spec.bool-1.0.0')


class Category(object):
    def __init__(self, cid, name, kind='Model', bound=True, parent=None):
        self.Id, self.Name = ElementId(cid), name
        self.CategoryType, self.AllowsBoundParameters, self.Parent = kind, bound, parent


class Definition(object):
    def __init__(self, name, data_type='', group='identity'):
        self.Name = name
        self.data_type, self.group = ForgeTypeId(data_type), ForgeTypeId(group)

    def GetDataType(self):
        return self.data_type

    def GetGroupTypeId(self):
        return self.group


class Parameter(object):
    def __init__(self, pid, name, storage='String', value='', display=None,
                 guid=None, has_value=True, readonly=False, global_id=-1,
                 data_type=''):
        self.Id, self.Definition = ElementId(pid), Definition(name, data_type)
        self.StorageType, self.value, self.display = storage, value, display
        self.HasValue, self.IsReadOnly = has_value, readonly
        self.IsShared, self.GUID = guid is not None, uuid.UUID(guid) if guid else None
        self.global_id = ElementId(global_id)

    def AsString(self):
        return self.value

    def AsDouble(self):
        return self.value

    def AsInteger(self):
        return self.value

    def AsElementId(self):
        return ElementId(self.value)

    def AsValueString(self):
        return self.display

    def GetAssociatedGlobalParameter(self):
        return self.global_id

    def Set(self, *args):
        raise AssertionError('Collector must not write parameters')


class Element(object):
    def __init__(self, eid, category=None, type_id=-1, params=(), name='', geometry=True):
        self.Id, self.UniqueId = ElementId(eid), 'uid-{0}'.format(eid)
        self.Category, self.type_id, self._params = category, ElementId(type_id), list(params)
        self.Name, self.geometry = name, geometry
        self.parameter_scans, self.lookups = 0, []

    @property
    def Parameters(self):
        self.parameter_scans += 1
        return self._params

    def GetTypeId(self):
        return self.type_id

    def get_BoundingBox(self, view):
        if view is not None:
            raise AssertionError('Bounding box must be read in model coordinates')
        return object() if self.geometry else None

    def get_Parameter(self, identity):
        self.lookups.append(identity)
        for param in self._params:
            if isinstance(identity, Definition) and param.Definition is identity:
                return param
            if isinstance(identity, uuid.UUID) and param.IsShared and param.GUID == identity:
                return param
            if isinstance(identity, int) and ids.id_int(param.Id) == identity:
                return param
        return None

    def LookupParameter(self, name):
        raise AssertionError('Display-name parameter lookup is forbidden')


class ElementType(Element):
    def __init__(self, eid, category=None, params=(), name='200 mm', family='Basic Wall'):
        super(ElementType, self).__init__(eid, category, params=params, name=name)
        self.FamilyName = family

    def get_BoundingBox(self, view):
        raise AssertionError('Types must never request geometry')


class View(Element):
    IsTemplate = False

    def CanUseTemporaryVisibilityModes(self):
        return True


class ViewSheet(View):
    pass


class View3D(View):
    pass


class ParameterElement(Element):
    def __init__(self, eid, definition):
        super(ParameterElement, self).__init__(eid)
        self.definition = definition

    def GetDefinition(self):
        return self.definition


class Document(object):
    IsLinked = False
    IsModified = False

    def __init__(self, elements=()):
        self.elements = {ids.id_int(e.Id): e for e in elements}
        self.view_members, self.collectors = {}, []

    def GetElement(self, eid):
        return self.elements.get(ids.id_int(eid))


class Collector(object):
    def __init__(self, doc, view_id=None):
        doc.collectors.append(ids.id_int(view_id))
        self.elements = list(doc.elements.values())
        if view_id is not None:
            members = doc.view_members[ids.id_int(view_id)]
            self.elements = [e for e in self.elements
                             if ids.id_int(e.Id) in members]

    def WhereElementIsNotElementType(self):
        self.elements = [e for e in self.elements if not isinstance(e, ElementType)]
        return self

    def WhereElementIsElementType(self):
        self.elements = [e for e in self.elements if isinstance(e, ElementType)]
        return self

    def __iter__(self):
        return iter(self.elements)


def no_transaction(*args, **kwargs):
    raise AssertionError('Collector must never open a transaction')


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.db_patch = mock.patch.multiple(DB, create=True,
            ElementType=ElementType, Element=Element, View=View, ViewSheet=ViewSheet,
            View3D=View3D, ElementId=ElementId, ParameterElement=ParameterElement,
            FilteredElementCollector=Collector, Transaction=no_transaction,
            CategoryType=NS(Model='Model', Annotation='Annotation', Internal='Internal'),
            BuiltInCategory=NS(OST_RvtLinks=-2001352, OST_Cameras=-2000500),
            BuiltInParameter=object,
            SpecTypeId=NS(Boolean=NS(YesNo=YESNO)),
            ParameterType=NS(YesNo='YesNo'),
            LabelUtils=NS(GetLabelForGroup=lambda group: 'Group: ' + group.TypeId,
                          GetLabelFor=lambda group: 'Legacy: ' + group))
        self.db_patch.start()
        self.addCleanup(self.db_patch.stop)
        self.system_patch = mock.patch.multiple(System, create=True,
            Guid=uuid.UUID, Enum=NS(ToObject=lambda enum, value: int(value)), Int64=int)
        self.system_patch.start()
        self.addCleanup(self.system_patch.stop)
        self.ids_patch = mock.patch.object(ids, 'ElementId', ElementId)
        self.ids_patch.start()
        self.addCleanup(self.ids_patch.stop)
        collect.last_timings.clear()
        self.walls = Category(-2000011, u'Walls')
        self.annotations = Category(-2000300, u'Annotations', 'Annotation')

    def discover_and_read(self, doc, elements, mode='instances'):
        eids = [e.Id for e in elements]
        specs = collect.discover_parameters(doc, eids, mode)
        return specs, collect.read_rows(doc, eids, specs, mode)

    def test_scope_filters_model_view_and_selection_identically(self):
        elements = [Element(1, self.walls), Element(2, self.annotations),
                    View(3, self.annotations), ViewSheet(4, self.annotations),
                    ElementType(5, self.walls), Element(6),
                    Element(7, Category(-7, 'Internal', 'Internal')),
                    Element(8, Category(-8, 'Subcategory', parent=self.walls)),
                    Element(9, Category(-2001352, 'Links')),
                    Element(10, Category(-2000500, 'Cameras')),
                    Element(11, Category(-11, 'Disallowed', bound=False)),
                    Element(12, Category(-12, 'Analytical', 'AnalyticalModel'))]
        doc = Document(elements)
        doc.view_members[90] = set(range(1, 13))
        uidoc = NS(ActiveView=NS(Id=ElementId(90)),
                   Selection=NS(GetElementIds=lambda: [e.Id for e in elements] + [ElementId(999)]))
        for scope in ('model', 'view', 'selection'):
            self.assertEqual([ids.id_int(eid) for eid in collect.scope_element_ids(doc, uidoc, scope)], [1, 2])
        self.assertEqual(doc.collectors, [None, 90])
        doc.view_members[90] = {2}
        self.assertEqual([ids.id_int(eid) for eid in collect.scope_element_ids(doc, uidoc, 'view')], [2])

    def test_invalid_scope_mode_and_view_do_not_widen_scope(self):
        doc = Document()
        uidoc = NS(ActiveView=NS(Id=ElementId(90)))
        with self.assertRaises(ValueError):
            collect.scope_element_ids(doc, uidoc, 'typo')
        with self.assertRaises(KeyError):
            collect.scope_element_ids(doc, uidoc, 'view')
        for function in (collect.collect_categories, collect.discover_parameters):
            with self.assertRaises(ValueError):
                function(doc, [], 'typo')
        with self.assertRaises(ValueError):
            collect.read_rows(doc, [], [], 'typo')

    def test_categories_types_include_unplaced_types_and_zero_type_scope_category(self):
        wall = Element(1, self.walls, 101)
        room_cat = Category(-2000160, 'Rooms')
        room = Element(2, room_cat, geometry=False)
        types = [ElementType(101, self.walls), ElementType(102, self.walls),
                 ElementType(103, self.annotations),
                 ElementType(104, Category(-2001352, 'Links')),
                 ElementType(105, Category(-105, 'Disallowed', bound=False)),
                 ElementType(106, Category(-106, 'Internal', kind='Internal')),
                 ElementType(107, Category(-107, 'Subcategory', parent=self.walls))]
        doc = Document([wall, room] + types)
        instances = collect.collect_categories(doc, [wall.Id, room.Id], 'instances')
        self.assertEqual({c['id']: c['count'] for c in instances},
                         {'-2000011': 1, '-2000160': 1})
        categories = collect.collect_categories(doc, [wall.Id, room.Id], 'types')
        self.assertEqual({c['id']: c['count'] for c in categories},
                         {'-2000011': 2, '-2000160': 0, '-2000300': 1})
        self.assertEqual(next(c['kind'] for c in categories if c['id'] == '-2000300'), 'annotation')
        self.assertEqual([ids.id_int(i) for i in collect.collect_type_ids(doc, ['-2000011'])], [101, 102])
        self.assertEqual([ids.id_int(i) for i in collect.collect_type_ids(doc, [self.annotations.Id])], [103])
        self.assertEqual(collect.collect_type_ids(doc, []), [])
        self.assertEqual(len(collect.collect_categories(doc, [], 'types')), 2)

    def test_identity_scheme_duplicate_labels_owner_scope_and_definition_lookup(self):
        shared_guid = '01234567-89ab-cdef-0123-456789abcdef'
        builtin = Parameter(-100, u'نفس الاسم', value=u'0012')
        shared = Parameter(200, u'نفس الاسم', value=u'عربي', guid=shared_guid)
        project = Parameter(2147483655, u'نفس الاسم', value=u'')
        type_param = Parameter(-100, u'نفس الاسم', value=u'Type value')
        typ = ElementType(101, self.walls, [type_param])
        instance = Element(1, self.walls, 101, [builtin, shared, project])
        doc = Document([typ, instance, ParameterElement(2147483655, project.Definition)])
        specs, rows = self.discover_and_read(doc, [instance])
        identities = [(s['key'], s['owner']) for s in specs]
        self.assertEqual(identities, [('builtin:-100', 'instance'),
                         ('guid:' + shared_guid, 'instance'),
                         ('parameter:2147483655', 'instance'), ('builtin:-100', 'type')])
        cells = rows[0]['cells']
        self.assertEqual(cells['builtin:-100|instance']['raw'], u'0012')
        self.assertEqual(cells['guid:' + shared_guid + '|instance']['raw'], u'عربي')
        self.assertEqual(cells['parameter:2147483655|instance']['raw'], u'')
        self.assertEqual(cells['builtin:-100|type']['raw'], 'Type value')
        self.assertIs(instance.lookups[2], project.Definition)
        self.assertEqual(set(specs[0]), {'key', 'name', 'owner', 'storage', 'data_type',
                                       'is_shared', 'group', 'count'})
        self.assertEqual(specs[1]['is_shared'], True)
        self.assertEqual(specs[0]['group'], 'Group: identity')
        self.assertEqual(len({r['unique_id'] for r in rows}), 1)

    def test_absent_cells_are_omitted_including_type_without_parameter(self):
        first = Element(1, self.walls, 101, [Parameter(-100, 'Only here', value='x')])
        second = Element(2, self.walls, 102)
        orphan = Element(3, self.walls, geometry=False)
        typ1 = ElementType(101, self.walls, [Parameter(-200, 'Type-only', value='y')])
        typ2 = ElementType(102, self.walls)
        doc = Document([first, second, orphan, typ1, typ2])
        specs, rows = self.discover_and_read(doc, [first, second, orphan])
        self.assertEqual(len(rows[0]['cells']), 2)
        self.assertEqual(rows[1]['cells'], {})
        self.assertEqual(rows[2]['cells'], {})
        self.assertEqual((rows[2]['family'], rows[2]['type'], rows[2]['type_id']), ('', '', ''))
        self.assertFalse(rows[2]['has_geometry'])
        # An invalid/stale ParameterElement is absent, never looked up by name.
        spec = dict(specs[0], key='parameter:999')
        self.assertEqual(collect.read_rows(doc, [first.Id], [spec], 'instances')[0]['cells'], {})

    def test_weighted_sampling_scans_one_instance_per_category_type_and_each_type_once(self):
        typ1 = ElementType(101, self.walls, [Parameter(-200, 'Type-only')])
        typ2 = ElementType(102, self.walls, [Parameter(-200, 'Type-only'), Parameter(-201, 'Extra')])
        # Same type id in another category still needs its own representative.
        instances = [Element(i, self.walls, 101 if i <= 5 else 102,
                             [Parameter(-100, 'Common')]) for i in range(1, 9)]
        instances.append(Element(9, self.annotations, 101, [Parameter(-300, 'Annotation only')]))
        doc = Document(instances + [typ1, typ2])
        specs = collect.discover_parameters(doc, [e.Id for e in instances], 'instances')
        counts = {(s['key'], s['owner']): s['count'] for s in specs}
        self.assertEqual(counts, {('builtin:-100', 'instance'): 8,
                         ('builtin:-300', 'instance'): 1, ('builtin:-200', 'type'): 9,
                         ('builtin:-201', 'type'): 3})
        self.assertEqual(sum(e.parameter_scans for e in instances), 3)
        self.assertEqual((typ1.parameter_scans, typ2.parameter_scans), (1, 1))

    def test_types_mode_only_type_parameters_and_one_count_per_type(self):
        types = [ElementType(101, self.walls, [Parameter(-100, 'Common')]),
                 ElementType(102, self.walls, [Parameter(-100, 'Common')])]
        instance = Element(1, self.walls, 101, [Parameter(-300, 'Instance only')])
        doc = Document(types + [instance])
        specs, rows = self.discover_and_read(doc, types, 'types')
        self.assertEqual([(s['owner'], s['count']) for s in specs], [('type', 2)])
        for row in rows:
            self.assertTrue(row['is_type'])
            self.assertFalse(row['has_geometry'])
            self.assertEqual(set(row['cells']), {'builtin:-100|type'})
            self.assertEqual(row['type_id'], row['element_id'])
        self.assertEqual(instance.parameter_scans, 0)
        mixed = specs + [dict(specs[0], owner='instance')]
        row = collect.read_rows(doc, [types[0].Id], mixed, 'types')[0]
        self.assertEqual(set(row['cells']), {'builtin:-100|type'})

    def test_missing_definitions_and_older_definition_api(self):
        skipped = Parameter(-1, 'No definition')
        skipped.Definition = None
        old = Parameter(-2, 'Legacy')
        old.Definition = NS(Name='Legacy', ParameterGroup='PG_DATA', ParameterType='YesNo')
        element = Element(1, self.walls, params=[skipped, old])
        specs = collect.discover_parameters(Document([element]), [element.Id], 'instances')
        self.assertEqual(len(specs), 1)
        self.assertEqual(specs[0]['data_type'], '')
        self.assertEqual(specs[0]['group'], 'Legacy: PG_DATA')
        self.assertTrue(collect._is_yesno(old))

    def test_double_preserves_internal_precision_and_string_blanks(self):
        params = [Parameter(-100, 'Length', 'Double', 4.0503937007874, '1235 mm',
                            data_type='autodesk.spec.aec:length-2.0.0'),
                  Parameter(-101, 'Unformatted', 'Double', 1.25),
                  Parameter(-102, 'Blank', 'String', None, has_value=False),
                  Parameter(-103, 'No storage', 'None', None, has_value=False),
                  Parameter(-104, 'Unset double', 'Double', 0.0, has_value=False)]
        element = Element(1, self.walls, params=params)
        specs, rows = self.discover_and_read(Document([element]), [element])
        cells = rows[0]['cells']
        self.assertEqual(cells['builtin:-100|instance']['raw'], 4.0503937007874)
        self.assertEqual(cells['builtin:-100|instance']['display'], '1235 mm')
        self.assertEqual(cells['builtin:-101|instance']['display'], '')
        self.assertEqual(cells['builtin:-102|instance']['raw'], '')
        self.assertFalse(cells['builtin:-102|instance']['has_value'])
        self.assertIsNone(cells['builtin:-103|instance']['raw'])
        self.assertEqual(cells['builtin:-104|instance']['raw'], 0.0)
        self.assertFalse(cells['builtin:-104|instance']['has_value'])
        self.assertEqual(next(s['data_type'] for s in specs if s['key'] == 'builtin:-100'),
                         'autodesk.spec.aec:length-2.0.0')

    def test_yesno_is_spec_based_and_keeps_localized_display(self):
        params = [Parameter(-100, 'A', 'Integer', 1, '1', data_type=YESNO.TypeId),
                  Parameter(-101, 'B', 'Integer', 0, data_type=YESNO.TypeId),
                  Parameter(-102, 'C', 'Integer', 1, u'نعم', data_type=YESNO.TypeId),
                  Parameter(-103, 'Yes/No', 'Integer', 12),
                  Parameter(-104, 'Formatted integer', 'Integer', 5, '5 items')]
        element = Element(1, self.walls, params=params)
        _, rows = self.discover_and_read(Document([element]), [element])
        cells = rows[0]['cells']
        self.assertEqual([cells['builtin:{0}|instance'.format(pid)]['display']
                          for pid in range(-100, -105, -1)], ['Yes', 'No', u'نعم', '12', '5 items'])
        self.assertEqual(cells['builtin:-100|instance']['raw'], 1)

    def test_64bit_ids_are_text_in_all_detached_records_and_elementid_name_fallback(self):
        big = 2 ** 40 + 37
        category = Category(big + 1, u'فئة')
        typ = ElementType(big + 2, category)
        target = Element(big + 3, name=u'مرجع')
        params = [Parameter(-100, 'Reference', 'ElementId', big + 3),
                  Parameter(-101, 'Special', 'ElementId', -2, 'Auto'),
                  Parameter(-102, 'Invalid', 'ElementId', -1)]
        element = Element(big, category, big + 2, params)
        doc = Document([element, typ, target])
        specs, rows = self.discover_and_read(doc, [element])
        row = rows[0]
        self.assertEqual((row['element_id'], row['category_id'], row['type_id']),
                         (str(big), str(big + 1), str(big + 2)))
        self.assertEqual(row['cells']['builtin:-100|instance']['raw'], str(big + 3))
        self.assertEqual(row['cells']['builtin:-100|instance']['display'], u'مرجع')
        self.assertEqual(row['cells']['builtin:-101|instance']['raw'], '-2')
        self.assertEqual(row['cells']['builtin:-101|instance']['display'], 'Auto')
        self.assertEqual(row['cells']['builtin:-102|instance']['raw'], '-1')
        self.assertEqual(collect.collect_categories(doc, [element.Id], 'instances')[0]['id'], str(big + 1))
        self.assertEqual(collect.read_rows(doc, [str(big)], specs, 'instances')[0], row)
        json.dumps({'specs': specs, 'rows': rows})  # No CLR objects escape in records.

    def test_global_parameter_readonly_and_linked_reasons(self):
        global_element = Element(900, name=u'ارتفاع')
        params = [Parameter(-100, 'Global', global_id=900, readonly=True),
                  Parameter(-101, 'Read-only', readonly=True),
                  Parameter(-102, 'Editable')]
        element = Element(1, self.walls, params=params)
        doc = Document([element, global_element])
        specs, rows = self.discover_and_read(doc, [element])
        cells = rows[0]['cells']
        self.assertEqual(cells['builtin:-100|instance']['reason'], u'Driven by global parameter ارتفاع')
        self.assertFalse(cells['builtin:-100|instance']['editable'])
        self.assertEqual(cells['builtin:-101|instance']['reason'], 'Read-only in Revit')
        self.assertFalse(cells['builtin:-101|instance']['editable'])
        self.assertTrue(cells['builtin:-102|instance']['editable'])
        self.assertEqual(cells['builtin:-102|instance']['reason'], '')
        doc.IsLinked = True
        for cell in collect.read_rows(doc, [element.Id], specs, 'instances')[0]['cells'].values():
            self.assertFalse(cell['editable'])
            self.assertEqual(cell['reason'], 'Linked element')
        self.assertFalse(doc.IsModified)

    def test_missing_global_api_is_supported(self):
        class LegacyParameter(object):
            IsReadOnly = True
        self.assertEqual(collect._editability(Document(), LegacyParameter()),
                         (False, 'Read-only in Revit'))

    def test_element_failure_discards_partial_cells_and_continues(self):
        good_param = Parameter(-100, 'Good', value='0010')
        failing_param = Parameter(-101, 'Broken', 'Double', 2.0)
        failing_param.AsDouble = mock.Mock(side_effect=RuntimeError(u'خطأ قراءة'))
        good = Element(1, self.walls, params=[good_param])
        broken = Element(2, self.walls, params=[good_param, failing_param])
        following = Element(3, self.walls, params=[good_param])
        doc = Document([good, broken, following])
        specs = [{'key': 'builtin:-100', 'owner': 'instance'},
                 {'key': 'builtin:-101', 'owner': 'instance'}]
        rows = collect.read_rows(doc, [good.Id, broken.Id, ElementId(999), following.Id], specs, 'instances')
        self.assertEqual(rows[1]['cells'], {})
        self.assertEqual(rows[1]['error'], u'خطأ قراءة')
        self.assertEqual(rows[2]['cells'], {})
        self.assertEqual(rows[2]['element_id'], '999')
        self.assertIn('error', rows[2])
        self.assertEqual(rows[3]['cells']['builtin:-100|instance']['raw'], '0010')
        self.assertNotIn('error', rows[3])

    def test_system_family_name_and_ironpython_name_fallback(self):
        typ = ElementType(101, self.walls, name='Exterior 200', family='Basic Wall')
        wall = Element(1, self.walls, 101)
        doc = Document([wall, typ])
        row = collect.read_rows(doc, [wall.Id], [], 'instances')[0]
        self.assertEqual((row['family'], row['type']), ('Basic Wall', 'Exterior 200'))
        self.assertTrue(row['has_geometry'])
        class IronPythonType(ElementType):
            @property
            def Name(self):
                raise AttributeError('Unreadable property')

            @Name.setter
            def Name(self, value):
                self.fallback_name = value

        typ = IronPythonType(102, self.walls, name=u'نوع حائط')
        doc = Document([typ])
        with mock.patch.object(DB, 'Element', NS(Name=NS(__get__=lambda e: e.fallback_name))):
            row = collect.read_rows(doc, [typ.Id], [], 'types')[0]
        self.assertEqual(row['type'], u'نوع حائط')

    def test_progress_every_500_rows_including_errors_and_timings_in_seconds(self):
        element = Element(1, self.walls)
        doc = Document([element])
        progress = mock.Mock()
        eids = [element.Id] * 1001
        eids[499] = ElementId(999)
        rows = collect.read_rows(doc, eids, [], 'instances', progress)
        self.assertEqual(len(rows), 1001)
        self.assertIn('error', rows[499])
        self.assertEqual(progress.call_args_list, [mock.call(500, 1001), mock.call(1000, 1001)])
        with mock.patch.object(collect.time, 'time', side_effect=[10.0, 10.125]):
            collect.collect_type_ids(doc, [])
        self.assertEqual(collect.last_timings['collect_type_ids'], 0.125)

    def test_elementid_choices_unknown_class_filters_before_iterating(self):
        # Live Revit 2025: a door schedule with a non Level/Phase/Material ElementId
        # field threw "The collector does not have a filter applied" on Load.
        thing = Element(12, self.walls)
        thing.Name = u'Thing'
        class Strict(object):
            def __init__(self, doc):
                self.filtered = False
            def WhereElementIsElementType(self):
                self.filtered = True
                return []
            def WhereElementIsNotElementType(self):
                self.filtered = True
                return [thing]
            def __iter__(self):
                raise AssertionError('iterated without a filter')
        spec = dict(key='builtin:-999', owner='instance', storage='ElementId', name='Ref')
        rows = [dict(cells={'builtin:-999|instance': dict(raw=u'', display=u'', editable=True)}),  # unset id
                dict(cells={})]
        with mock.patch.object(DB, 'FilteredElementCollector', Strict):
            choices, dropdowns = collect.element_id_choices(None, rows, [spec])
        self.assertEqual(choices['builtin:-999|instance'], [(u'Thing', u'12')])
        self.assertEqual(dropdowns, [])

    def test_view_info_guards_missing_and_unsupported_visibility(self):
        doc = Document()
        view = View3D(1, name=u'منظور')
        view.IsTemplate = True
        self.assertEqual(collect.view_info(doc, view),
                         {'is_3d': True, 'is_template': True, 'can_temp_vis': True, 'name': u'منظور'})
        view.CanUseTemporaryVisibilityModes = mock.Mock(side_effect=RuntimeError('unsupported'))
        self.assertFalse(collect.view_info(doc, view)['can_temp_vis'])
        self.assertFalse(collect.view_info(doc, NS(Name='Old view', IsTemplate=False))['can_temp_vis'])
        self.assertEqual(collect.view_info(doc, None),
                         {'is_3d': False, 'is_template': False, 'can_temp_vis': False, 'name': ''})


if __name__ == '__main__':
    unittest.main(verbosity=2)
