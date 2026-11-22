#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Project Parameters contracts and actual script dispatch with stateful API fakes."""
import copy
import importlib.util
import io
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from types import SimpleNamespace as NS
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
BUNDLE = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Parameters.panel', 'col1.stack', 'Project Parameters.pushbutton')
sys.path.insert(0, LIB)
from bainona import project_params_logic as L
from bainona import project_params as A
from bainona.transactions import TransactionStatus as TS

spec = importlib.util.spec_from_file_location('project_params_entry', os.path.join(BUNDLE, 'script.py'))
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)
GUID = '01010101-0000-0000-0000-000000000001'
NEW = '01010101-0000-0000-0000-000000000002'
CATS = [dict(id=1, name='Walls', allows=True), dict(id=2, name='Floors', allows=True),
        dict(id=3, name='Lines', allows=False), dict(id=4, name=u'أبواب 001', allows=True)]
CATALOG = [dict(name=u'001 معامل', guid=NEW, data_type='Text', data_type_id='text',
                sp_file='office.txt', sp_group='Office')]


def existing():
    return [L.row('guid:' + GUID, '001 Shared', True, GUID, 'Text', 'Data', 'instance', True,
                  ['Walls'], [1], data_type_id='text'),
            L.row('parameter:12', '002 Project', False, '', 'Text', 'Identity', 'type', False,
                  ['Walls'], [1], data_type_id='text')]


def creation(**kwargs):
    value = dict(CATALOG[0], action='create', key='guid:' + NEW, binding='instance', group='Data',
                 vary_by_group=True, category_ids=[1, 2])
    value.update(kwargs)
    return value


class LogicTests(unittest.TestCase):
    def plan(self, requests, **kwargs):
        return L.plan_changes(existing(), requests, CATS, {1, 2, 4}, CATALOG, **kwargs)

    def test_union_dedup_and_no_removal(self):
        original = existing()
        requests = [dict(action='add_categories', key='parameter:12', category_ids=[1, 2]),
                    dict(action='add_categories', key='parameter:12', category_ids=[4, 2])]
        result = self.plan(requests)
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['changes'][0]['category_ids'], [2, 4])
        preview = L.projected_rows(original, result['changes'], CATS)
        self.assertEqual(set(preview[1]['category_ids']), {1, 2, 4})
        self.assertEqual(original, existing())

    def test_immutable_fields_and_forbidden_actions(self):
        for field, value in [('name', 'Renamed'), ('binding', 'instance'), ('group', 'Other'),
                             ('guid', NEW), ('vary_by_group', True), ('data_type', 'Area'), ('is_shared', True)]:
            request = dict(action='add_categories', key='parameter:12', category_ids=[2])
            request[field] = value
            self.assertTrue(self.plan([request])['errors'], field)
        for action in ['remove', 'remove_categories', 'rename', 'change_binding', '', None]:
            self.assertTrue(self.plan([dict(action=action)])['errors'])

    def test_nonbindable_unknown_and_missing_identity(self):
        for ids in ([3], [999], ['invalid']):
            self.assertTrue(self.plan([dict(action='add_categories', key='parameter:12', category_ids=ids)])['errors'])
        self.assertTrue(self.plan([dict(action='add_categories', key='parameter:99', category_ids=[2])])['errors'])

    def test_create_and_collision_guards(self):
        result = self.plan([creation()])
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['changes'][0]['name'], u'001 معامل')
        for item in [creation(guid=GUID), creation(guid='bad'), creation(name='renamed'),
                     creation(data_type='Area'), creation(data_type_id='changed'),
                     creation(sp_file='missing.txt'), creation(category_ids=[]),
                     creation(category_ids=[3]), creation(binding='type'), creation(group='')]:
            self.assertTrue(self.plan([item])['errors'], item)
        self.assertTrue(self.plan([creation(), creation()])['errors'])
        self.assertTrue(self.plan([creation()], reserved=[dict(name='Hidden', key='x', guid=NEW)])['errors'])
        self.assertTrue(self.plan([creation()], reserved=[dict(name=u'001 معامل', key='x', guid='')])['errors'])

    def test_all_or_nothing_staging(self):
        result = self.plan([creation(), dict(action='remove', key='parameter:12')])
        self.assertTrue(result['errors'])
        self.assertEqual(result['changes'], [])

    def workbook(self):
        stream = io.BytesIO()
        L.export_excel(stream, existing(), 'project-A')
        return L.read_excel(io.BytesIO(stream.getvalue()))

    def imported(self, book):
        return L.import_plan(book, existing(), CATS, {1, 2, 4}, 'project-A', CATALOG)

    def test_excel_roundtrip_leading_zeros_arabic_add_and_omission(self):
        book = self.workbook()
        self.assertEqual(book['records'][0]['Name'], '001 Shared')
        self.assertEqual(self.imported(book)['changes'], [])
        book['records'][0]['Categories'] = u'Floors; أبواب 001'
        result = self.imported(book)
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['changes'][0]['category_ids'], [2, 4])
        book['records'][0]['Categories'] = ''
        book['records'] = book['records'][:1]
        self.assertEqual(self.imported(book)['changes'], [])

    def test_excel_rejects_metadata_changes_foreign_file_and_duplicates(self):
        for field, value in [('Name', 'Renamed'), ('Kind', 'project'), ('Binding', 'type'),
                             ('GUID', NEW), ('Vary by Group', 'no'), ('Group', 'Other'),
                             ('Data Type', 'Area'), ('Categories', 'Lines'), ('Categories', 'Missing')]:
            book = self.workbook()
            book['records'][0][field] = value
            self.assertTrue(self.imported(book)['errors'], field)
        book = self.workbook()
        book['document_key'] = 'project-B'
        self.assertTrue(self.imported(book)['errors'])
        book = self.workbook()
        book['records'].append(book['records'][0])
        self.assertTrue(self.imported(book)['errors'])

    def test_excel_new_shared_row_and_blank_invalid_guid(self):
        book = self.workbook()
        record = dict(zip(L.HEADERS, ['guid:' + NEW, u'001 معامل', 'shared', NEW, 'Text', 'Data',
                                     'instance', 'yes', 'Walls; Floors', 'office.txt', 'Office']))
        book['records'].append(record)
        self.assertEqual(self.imported(book)['changes'][0]['action'], 'create')
        record['GUID'] = ''
        self.assertTrue(self.imported(book)['errors'])

    def test_excel_real_file_and_wrong_headers(self):
        with tempfile.TemporaryDirectory(prefix='project-params-') as folder:
            path = os.path.join(folder, 'parameters.xlsx')
            rows = existing() + [L.row('guid:' + NEW, u'001 معامل', True, NEW, 'Text', 'Data', 'type', False,
                                      [u'أبواب 001'], [4])]
            L.export_excel(path, rows, 'project-A')
            book = L.read_excel(path)
            self.assertEqual(book['records'][2]['Name'], u'001 معامل')
            self.assertEqual(book['records'][2]['Categories'], u'أبواب 001')
            L.xlsx_core.write_workbook(path, [dict(name='Parameters', headers=['Wrong'], rows=[])])
            with self.assertRaises(ValueError):
                L.read_excel(path)


class Id(object):
    def __init__(self, value):
        self.Value = value


class Definition(object):
    def __init__(self, number, name, group='Data', vary=False, guid=None):
        self.Id, self.Name, self.ParameterGroup = Id(number), name, group
        self.VariesAcrossGroups, self.GUID = vary, guid

    def GetDataType(self):
        return NS(TypeId='text')

    def SetAllowVaryBetweenGroups(self, doc, value):
        doc.guard('vary')
        if doc.fail_vary:
            raise ValueError('Vary unsupported')
        self.VariesAcrossGroups = value


class ParameterElement(object):
    def __init__(self, definition):
        self.definition, self.Id, self.Name = definition, definition.Id, definition.Name

    def GetDefinition(self):
        return self.definition


class SharedElement(ParameterElement):
    def __init__(self, definition):
        super(SharedElement, self).__init__(definition)
        self.GuidValue = definition.GUID

    @staticmethod
    def Lookup(doc, guid):
        doc.guard('lookup')
        return next((e[2] for e in doc.items.values() if isinstance(e[2], SharedElement)
                     and e[2].GuidValue == guid), None)


class Category(object):
    def __init__(self, value):
        self.Id, self.Name, self.AllowsBoundParameters = Id(value['id']), value['name'], value['allows']

    @staticmethod
    def GetCategory(doc, identity):
        doc.guard('category')
        return doc.cats.get(identity.Value)


class InstanceBinding(object):
    def __init__(self, cats):
        self.Categories = list(cats)


class TypeBinding(object):
    def __init__(self, cats):
        self.Categories = list(cats)


class CatSet(list):
    def Insert(self, cat):
        self.append(cat)


class BindingMap(object):
    def __init__(self, doc):
        self.doc = doc

    def ForwardIterator(self):
        self.doc.guard('iterator')
        return Iterator(self.doc, list(self.doc.items.values()))

    def ReInsert(self, definition, binding, group):
        self.doc.guard('ReInsert')
        if definition.Name in self.doc.reject:
            return False
        entry = self.doc.items[definition.Id.Value]
        self.doc.reinsert.append((definition.Name, type(binding).__name__, group))
        definition.ParameterGroup = group
        definition.VariesAcrossGroups = False  # Exercise restoration on ReInsert.
        self.doc.items[definition.Id.Value] = (definition, binding, entry[2])
        return True

    def Insert(self, definition, binding, group):
        self.doc.guard('Insert')
        if self.doc.fail_insert:
            raise ValueError('Insert failed')
        internal = Definition(99, definition.Name, group=group, guid=definition.GUID)
        self.doc.items[99] = (internal, binding, SharedElement(internal))
        return True


class Iterator(object):
    def __init__(self, doc, entries):
        self.doc, self.entries, self.index = doc, entries, -1

    def MoveNext(self):
        self.doc.guard('MoveNext')
        self.index += 1
        if self.index >= len(self.entries):
            return False
        self.Key, self.Current = self.entries[self.index][:2]
        return True


class Doc(object):
    IsReadOnly = IsLinked = IsFamilyDocument = IsWorkshared = False

    def __init__(self):
        self.pending, self.calls, self.items = False, [], {}
        self.cats = dict((c['id'], Category(c)) for c in CATS)
        self.Settings = NS(Categories=list(self.cats.values()))
        self.ParameterBindings = BindingMap(self)
        self.reject, self.reinsert = set(), []
        self.fail_insert = self.fail_vary = self.mismatch = self.owned = False
        self.fail_commit = self.fail_group = None
        for r, number in zip(existing(), [11, 12]):
            d = Definition(number, r['name'], r['group'], r['vary_by_group'], r['guid'] or None)
            binding = InstanceBinding if r['binding'] == 'instance' else TypeBinding
            self.items[number] = (d, binding([self.cats[1]]), SharedElement(d) if r['is_shared'] else ParameterElement(d))

    def guard(self, call):
        if self.pending:
            raise AssertionError('API after Pending: ' + call)
        self.calls.append(call)

    def GetElement(self, identity):
        self.guard('GetElement')
        return self.items[identity.Value][2]


class App(object):
    def __init__(self, doc):
        self.doc, self._path, self.fail_read = doc, 'user-original.txt', False
        self.fail_restore, self.changed_source = False, False
        self.Create = NS(NewCategorySet=CatSet, NewInstanceBinding=InstanceBinding, NewTypeBinding=TypeBinding)

    @property
    def SharedParametersFilename(self):
        self.doc.guard('read SP path')
        return self._path

    @SharedParametersFilename.setter
    def SharedParametersFilename(self, value):
        self.doc.guard('set SP path')
        if self.fail_restore and value == 'user-original.txt':
            raise ValueError('Setting restore refused')
        self._path = value

    def OpenSharedParameterFile(self):
        self.doc.guard('OpenSharedParameterFile')
        if self.fail_read:
            raise ValueError('Broken source file')
        definition = Definition(0, 'Changed name' if self.changed_source else CATALOG[0]['name'], guid=NEW)
        return NS(Groups=[NS(Name='Office', Definitions=[definition])])


class Tx(object):
    def __init__(self, doc, name):
        self.doc, self.name, self.status = doc, name, TS.Uninitialized

    def Start(self):
        self.doc.guard('start ' + self.name)
        self.snapshot = copy.deepcopy(self.doc.items)
        self.status = TS.Started
        return self.status

    def GetStatus(self):
        self.doc.guard('status')
        return self.status

    def Commit(self):
        self.doc.guard('commit')
        if self.doc.fail_commit == 'pending':
            self.doc.pending = True
            self.status = TS.Pending
        elif self.doc.fail_commit == 'rollback':
            self.doc.items = self.snapshot
            self.status = TS.RolledBack
        else:
            self.status = TS.Committed
            if self.doc.mismatch:
                self.doc.items[11][1].Categories = []
        return self.status

    def RollBack(self):
        self.doc.guard('rollback')
        self.doc.items = self.snapshot
        self.status = TS.RolledBack


class Group(Tx):
    def Assimilate(self):
        self.doc.guard('assimilate')
        if self.doc.fail_group == 'pending':
            self.doc.pending = True
            self.status = TS.Pending
        elif self.doc.fail_group == 'rollback':
            self.doc.items = self.snapshot
            self.status = TS.RolledBack
        else:
            self.status = TS.Committed
        return self.status


class WriterTests(unittest.TestCase):
    def setUp(self):
        self.doc = Doc()
        self.app = App(self.doc)
        self.DB = NS(InstanceBinding=InstanceBinding, TypeBinding=TypeBinding,
            SharedParameterElement=SharedElement, ParameterElement=ParameterElement, Category=Category,
            BuiltInParameterGroup=object, LabelUtils=NS(GetLabelFor=lambda v: v, GetLabelForSpec=lambda v: 'Text'),
            FilteredElementCollector=lambda doc: NS(OfClass=lambda cls: [e[2] for e in doc.items.values()]),
            Transaction=Tx, TransactionGroup=Group,
            WorksharingUtils=NS(GetCheckoutStatus=lambda doc, identity: 'other' if doc.owned else 'mine',
                                GetModelUpdatesStatus=lambda doc, identity: 'same'),
            CheckoutStatus=NS(OwnedByOtherUser='other'),
            ModelUpdatesStatus=NS(CurrentWithCentral='same', NotYetInCentral='new',
                                  UpdatedInCentral='updated', DeletedInCentral='deleted'))
        self.patches = [patch.object(S, 'DB', self.DB), patch.object(S, 'make_id', Id)]
        for p in self.patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in reversed(self.patches)])
        S._pending_refs[:] = []

    def additions(self):
        return [dict(action='add_categories', key=r['key'], name=r['name'], category_ids=[2]) for r in existing()]

    def apply(self, requests=None):
        return S.apply_plan(self.app, self.doc, requests if requests is not None else self.additions(),
                            {'Data': 'Data', 'Identity': 'Identity'}, CATALOG)

    def test_actual_writer_union_same_kind_group_and_vary_preserved(self):
        result = self.apply()
        self.assertEqual(result['count'], 2)
        self.assertEqual([r['status'] for r in result['report']], ['Applied', 'Applied'])
        rows, unused = A.scan_bindings(self.doc, self.DB)
        self.assertEqual([r['binding'] for r in rows], ['instance', 'type'])
        self.assertEqual([r['group'] for r in rows], ['Data', 'Identity'])
        self.assertTrue(rows[0]['vary_by_group'])
        self.assertEqual([set(r['category_ids']) for r in rows], [{1, 2}, {1, 2}])

    def test_create_setting_restored_empty_setting_and_vary(self):
        for original in ('user-original.txt', ''):
            self.doc = Doc()
            self.app = App(self.doc)
            self.app._path = original
            result = self.apply([creation()])
            self.assertEqual(result['count'], 1)
            self.assertEqual(self.app._path, original)
            self.assertTrue(self.doc.items[99][0].VariesAcrossGroups)

    def test_source_read_insert_and_vary_failures_restore_sp_setting(self):
        self.app.fail_read = True
        with self.assertRaises(ValueError):
            A.read_catalog(self.app, 'broken.txt', self.DB)
        self.assertEqual(self.app._path, 'user-original.txt')
        self.app.fail_read = False
        for flag in ('fail_insert', 'fail_vary'):
            setattr(self.doc, flag, True)
            result = self.apply([creation()])
            self.assertEqual(result['count'], 0)
            self.assertNotIn(99, self.doc.items)
            self.assertEqual(self.app._path, 'user-original.txt')
            setattr(self.doc, flag, False)

    def test_catalog_read_is_detached_and_setting_restored(self):
        catalog = A.read_catalog(self.app, 'office.txt', self.DB)
        self.assertEqual(catalog, CATALOG)
        self.assertEqual(self.app._path, 'user-original.txt')

    def test_pending_transaction_stops_all_api_calls_and_setting_already_restored(self):
        self.doc.fail_commit = 'pending'
        result = self.apply([creation()])
        self.assertTrue(result['pending'])
        self.assertEqual(result['count'], 0)
        self.assertEqual(self.doc.calls[-1], 'commit')
        self.assertEqual(self.app._path, 'user-original.txt')
        self.assertIn('Insert', self.doc.calls)
        self.assertEqual(len(S._pending_refs), 2)
        self.assertTrue(all(r['status'] == 'Unresolved' for r in result['report']))

    def test_pending_never_starts_next_parameter(self):
        self.doc.fail_commit = 'pending'
        result = self.apply()
        self.assertTrue(result['pending'])
        self.assertEqual(len([c for c in self.doc.calls if c.startswith('start Project Parameters:')]), 1)
        self.assertEqual([r['status'] for r in result['report']], ['Unresolved', 'Not run'])

    def test_source_change_refused_and_sp_restore_failure_stops_batch(self):
        self.app.changed_source = True
        result = self.apply([creation()])
        self.assertEqual(result['count'], 0)
        self.assertNotIn(99, self.doc.items)
        self.assertEqual(self.app._path, 'user-original.txt')
        self.app.changed_source = False
        self.app.fail_restore = True
        self.doc.calls[:] = []
        result = self.apply([creation()] + self.additions())
        self.assertTrue(result['stop'])
        self.assertEqual(result['count'], 0)
        self.assertNotIn(99, self.doc.items)
        self.assertNotIn('assimilate', self.doc.calls)
        self.assertEqual(len(self.doc.items[11][1].Categories), 1)

    def test_worksharing_changed_deleted_and_new_in_local(self):
        self.doc.IsWorkshared = True
        for status in ['updated', 'deleted', 'new', 'same']:
            self.DB.WorksharingUtils.GetModelUpdatesStatus = lambda doc, identity, value=status: value
            result = self.apply()
            if status in ('updated', 'deleted'):
                self.assertEqual(result['count'], 0)
                self.assertTrue(all('central' in r['note'] for r in result['report']))
            elif status == 'new':
                self.assertEqual(result['count'], 2)
            else:
                self.assertTrue(all(r['status'] == 'Skipped' for r in result['report']))

    def test_pending_group_stops_all_api_calls(self):
        self.doc.fail_group = 'pending'
        result = self.apply()
        self.assertTrue(result['pending'])
        self.assertEqual(result['count'], 0)
        self.assertEqual(self.doc.calls[-1], 'assimilate')

    def test_failed_row_continues_and_no_false_commit_success(self):
        self.doc.reject.add('001 Shared')
        result = self.apply()
        self.assertEqual(result['count'], 1)
        self.assertEqual([r['status'] for r in result['report']], ['Failed', 'Applied'])
        self.doc.fail_commit = 'rollback'
        self.assertEqual(self.apply()['count'], 0)

    def test_post_commit_mismatch_rolls_back_entire_group(self):
        self.doc.mismatch = True
        result = self.apply()
        self.assertEqual(result['count'], 0)
        self.assertEqual(result['report'][0]['status'], 'Rolled back')
        self.assertEqual(len(self.doc.items[11][1].Categories), 1)

    def test_group_rollback_counts_nothing(self):
        self.doc.fail_group = 'rollback'
        result = self.apply()
        self.assertEqual(result['count'], 0)
        self.assertTrue(all(r['status'] == 'Rolled back' for r in result['report']))
        self.assertEqual(len(self.doc.items[11][1].Categories), 1)

    def test_owned_parameter_skipped(self):
        self.doc.IsWorkshared, self.doc.owned = True, True
        result = self.apply()
        self.assertEqual(result['count'], 0)
        self.assertTrue(all('owned' in r['note'] for r in result['report']))

    def test_nonbindable_plan_refused_before_transaction(self):
        requests = self.additions()
        requests[0]['category_ids'] = [3]
        result = self.apply(requests)
        self.assertTrue(all(r['status'] == 'Refused' for r in result['report']))
        self.assertFalse(any(c.startswith('start') for c in self.doc.calls))

    def test_existing_historical_nonbindable_category_is_preserved(self):
        self.doc.items[12][1].Categories.append(self.doc.cats[3])
        result = self.apply()
        self.assertEqual(result['count'], 2)
        self.assertEqual(set(c.Id.Value for c in self.doc.items[12][1].Categories), {1, 2, 3})

    def test_modern_group_api_and_fallback(self):
        definition = NS(GetGroupTypeId=lambda: 'forge:identity')
        modern = NS(LabelUtils=NS(GetLabelForGroup=lambda value: 'Identity'))
        self.assertEqual(A.group_value(definition, modern), ('forge:identity', 'Identity'))
        legacy = Definition(1, 'Test', 'Data')
        self.assertEqual(A.group_value(legacy, self.DB), ('Data', 'Data'))

    def test_modal_apply_reopens_and_pending_never_reopens(self):
        for pending in (False, True):
            self.doc = Doc()
            self.app = App(self.doc)
            self.doc.ProjectInformation = NS(UniqueId='project-A')
            self.doc.fail_commit = 'pending' if pending else None
            windows, messages = [], []
            requests = self.additions()

            class Window(object):
                def __init__(window, rows, cats, groups, identity, reserved, session):
                    self.assertFalse(self.doc.pending)
                    windows.append(window)
                    window.session = copy.deepcopy(session)
                    window.result_action = 'apply' if len(windows) == 1 else None
                    window.result_payload = None

                def ShowDialog(window):
                    # This fake dialog only stores detached choices; writer is invoked by main afterwards.
                    window.session['staged'] = copy.deepcopy(requests) if len(windows) == 1 else []

            output = NS(print_md=lambda value: messages.append(value), print_table=lambda *a, **k: None)
            pyrevit = NS(DB=self.DB, script=NS(get_output=lambda: output))
            uiapp = NS(ActiveUIDocument=NS(Document=self.doc), Application=self.app)
            with patch.dict(sys.modules, {'pyrevit': pyrevit, 'pp_window': NS(ProjectParamsWindow=Window)}), \
                    patch.object(S, '__revit__', uiapp, create=True), \
                    patch.object(A, 'group_options', lambda db: {'Data': 'Data', 'Identity': 'Identity'}):
                S.main()
            self.assertEqual(len(windows), 1 if pending else 2)
            if pending:
                self.assertEqual(self.doc.calls[-1], 'commit')
            else:
                self.assertIn('2 applied and verified', windows[1].session['status'])


class UIContractTests(unittest.TestCase):
    def test_handlers_exist_and_all_buttons_use_theme_resources(self):
        with io.open(os.path.join(BUNDLE, 'pp_window.py'), encoding='utf-8') as f:
            source = f.read()
        with io.open(os.path.join(BUNDLE, 'ProjectParamsUI.xaml'), encoding='utf-8') as f:
            self.assertNotIn('StaticResource', f.read())
        root = ET.parse(os.path.join(BUNDLE, 'ProjectParamsUI.xaml')).getroot()
        for element in root.iter():
            for value in element.attrib.values():
                if value.startswith('UIe_'):
                    self.assertIn('def ' + value + '(', source + 'def UIe_header_drag( def UIe_header_btn_minimize( def UIe_header_btn_maximize(')
            if element.tag.endswith('}Button'):
                self.assertTrue(element.get('Style', '').startswith('{DynamicResource Brand'))
                self.assertIsNotNone(element.get('Height'))
            for prop in ('Background', 'Foreground', 'BorderBrush'):
                value = element.get(prop)
                if value:
                    self.assertTrue(value.startswith('{DynamicResource '), value)
        self.assertNotIn('Autodesk', source)
        self.assertNotIn('SharedParametersFilename =', source)
        self.assertNotIn('Transaction(', source)

    def test_metadata_tooltip_matches_doc_exactly(self):
        self.assertTrue(S.__persistentengine__)
        import textwrap
        with io.open(os.path.join(BUNDLE, 'bundle.yaml'), encoding='utf-8') as f:
            body = f.read().split('tooltip: |\n', 1)[1].split('\nauthor:', 1)[0]
        self.assertEqual(textwrap.dedent(body).strip(), S.__doc__.strip())


if __name__ == '__main__':
    unittest.main(verbosity=2)
