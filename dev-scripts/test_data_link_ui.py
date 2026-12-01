#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Request lifetime and model-action safety, using a deliberately small Revit fake.

These prove queue/singleton decisions, not Revit or IronPython integration.
"""
import importlib.util
import os
import sys
import types
import unittest
import ast
import xml.etree.ElementTree as ET
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Parameters.panel', 'col1.stack', 'Data Link.pushbutton')
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona.transactions import TransactionStatus as TS, CommitFailed


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(TOOL, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Ids(list):
    @property
    def Count(self):
        return len(self)


class GenericList(object):
    def __class_getitem__(cls, key):
        return Ids


class Event(object):
    def __init__(self):
        self.callbacks = []

    def __iadd__(self, callback):
        self.callbacks.append(callback)
        return self

    def __isub__(self, callback):
        self.callbacks.remove(callback)
        return self


class Window(object):
    def __init__(self):
        self.Dispatcher = types.SimpleNamespace(Invoke=lambda callback: callback())
        self.events = []
        self.closed = False
        self.generation = 'one'

    def receive(self, kind, data):
        self.events.append((kind, data))

    def close_for_context(self, message):
        self.closed = True


class RaiseEvent(object):
    def __init__(self, results=('Accepted',)):
        self.results = list(results)
        self.calls = 0
        self.disposed = False

    def Raise(self):
        self.calls += 1
        return self.results.pop(0) if self.results else 'Accepted'

    def Dispose(self):
        self.disposed = True


class Doc(object):
    Title = '001 مشروع'
    IsWorkshared = False

    def __init__(self, key=11):
        self.key = key
        self.elements = {}
        self.lookups = []

    def GetHashCode(self):
        return self.key

    def GetElement(self, uid):
        self.lookups.append(uid)
        return self.elements.get(uid)


class Element(object):
    def __init__(self, eid, box=None):
        self.Id = eid
        self.box = box

    def get_BoundingBox(self, view):
        return self.box


class ElementType(Element):
    pass


class XYZ(object):
    def __init__(self, x, y, z):
        self.X, self.Y, self.Z = x, y, z


class Transaction(object):
    status = TS.Committed
    instances = []

    def __init__(self, doc, name):
        self.name, self.state = name, TS.Uninitialized
        self.instances.append(self)

    def Start(self):
        self.state = TS.Started

    def GetStatus(self):
        return self.state

    def GetName(self):
        return self.name

    def Commit(self):
        self.state = self.status
        return self.state

    def RollBack(self):
        self.state = TS.RolledBack


def fake_modules():
    names = ('Autodesk', 'Autodesk.Revit', 'Autodesk.Revit.DB', 'Autodesk.Revit.UI',
             'System', 'System.Collections', 'System.Collections.Generic')
    modules = dict((name, types.ModuleType(name)) for name in names)
    db = modules['Autodesk.Revit.DB']
    db.ElementType, db.ElementId, db.XYZ, db.Transaction = ElementType, int, XYZ, Transaction
    db.ElementTypeGroup = types.SimpleNamespace(ViewType3D=1)
    db.BoundingBoxXYZ = lambda: types.SimpleNamespace()
    modules['Autodesk.Revit'].DB = db
    ui = modules['Autodesk.Revit.UI']
    ui.IExternalEventHandler = object
    ui.ExternalEventRequest = types.SimpleNamespace(Accepted='Accepted')
    modules['System'].Action = lambda callback: callback
    modules['System.Collections.Generic'].List = GenericList
    return modules


class HandlerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.modules = fake_modules()
        with patch.dict(sys.modules, cls.modules):
            cls.mod = load('dl_handler_test', 'dl_handler.py')

    def setUp(self):
        self.doc = Doc()
        self.selection = types.SimpleNamespace(GetElementIds=lambda: Ids(), SetElementIds=lambda ids: setattr(self, 'selected', list(ids)))
        self.uidoc = types.SimpleNamespace(Document=self.doc, Selection=self.selection, ShowElements=lambda ids: setattr(self, 'shown', list(ids)))
        self.uiapp = types.SimpleNamespace(ActiveUIDocument=self.uidoc, Application=types.SimpleNamespace(DocumentClosing=Event()), ViewActivated=Event())
        self.logs = []
        self.handler = self.mod.DataLinkHandler(self.uiapp, types.SimpleNamespace(print_md=self.logs.append))
        self.handler.ext_event = RaiseEvent()
        self.handler.window = Window()
        self.window = self.handler.window
        Transaction.instances = []
        Transaction.status = TS.Committed

    def test_busy_raise_keeps_immutable_request_for_retry(self):
        event = self.handler.ext_event = RaiseEvent(('Denied', 'Pending', 'Accepted'))
        mutable = ['select', ['uid-001']]
        self.handler.submit(mutable)
        mutable[1].append('must-not-leak')
        self.assertEqual(tuple(self.handler._queue), (('select', ('uid-001',)),))
        self.assertFalse(self.handler.busy)
        self.handler.retry()
        self.assertEqual(len(self.handler._queue), 1)
        self.handler.retry()
        self.assertTrue(self.handler.busy)
        self.assertEqual(event.calls, 3)

    def test_one_request_at_a_time_and_reresolve_after_model_changes(self):
        self.doc.elements['u'] = Element(100)
        self.handler.submit(('select', ('u',)))
        self.handler.submit(('show', ('u',)))
        self.assertEqual(self.handler.ext_event.calls, 1)
        self.handler.Execute(self.uiapp)
        self.assertEqual(self.selected, [100])
        self.doc.elements['u'] = Element(200)
        self.handler.Execute(self.uiapp)
        self.assertEqual(self.shown, [200])
        self.assertEqual(self.doc.lookups, ['u', 'u'])

    def test_wrong_document_and_exception_never_escape(self):
        self.handler.submit(('select', ('u',)))
        self.uidoc.Document = Doc(12)
        self.handler.Execute(self.uiapp)
        self.assertFalse(self.doc.lookups)
        self.assertIn('belongs to', self.window.events[-2][1]['message'])
        self.uidoc.Document = self.doc
        self.handler.submit(('unknown',))
        self.handler.Execute(self.uiapp)
        self.assertTrue(self.logs)
        self.assertFalse(self.handler.busy)

    def test_select_skips_types_missing_and_deduplicates(self):
        self.doc.elements.update(u=Element(42), t=ElementType(99))
        self.handler.submit(('select', ('u', 'u', 't', 'missing')))
        self.handler.Execute(self.uiapp)
        self.assertEqual(self.selected, [42])
        message = [data['message'] for kind, data in self.window.events if kind == 'select'][0]
        self.assertIn('1 missing, 1 types', message)
        self.assertFalse(Transaction.instances)

    def test_isolate_has_checked_commit_and_geometry_skip(self):
        self.doc.elements.update(u=Element(42, object()), n=Element(43))
        isolated = []
        self.uidoc.ActiveView = types.SimpleNamespace(IsTemplate=False, CanUseTemporaryVisibilityModes=lambda: True, IsolateElementsTemporary=lambda ids: isolated.extend(ids))
        result = self.handler._model_action(self.doc, self.uidoc, 'isolate', ('u', 'n'))
        self.assertEqual(isolated, [42])
        self.assertIn('1 without geometry', result['message'])
        self.assertEqual(Transaction.instances[0].state, TS.Committed)
        Transaction.status = TS.RolledBack
        with self.assertRaises(CommitFailed):
            self.handler._model_action(self.doc, self.uidoc, 'isolate', ('u',))

    def test_pending_stops_queue(self):
        def fail(*args):
            raise CommitFailed('fake', TS.Pending)
        self.handler._model_action = fail
        self.handler.submit(('isolate', ('u',)))
        self.handler.submit(('show', ('u',)))
        self.handler.Execute(self.uiapp)
        self.assertTrue(self.handler.unresolved)
        self.assertFalse(self.handler._queue)
        self.assertIn('Unresolved', [d['message'] for k, d in self.window.events if k == 'error'][0])

    def test_apply_dispatch_and_unresolved_report_stop_following_requests(self):
        counts = dict(committed=0, rolled_back=0, skipped=0, unresolved=1)
        result = dict(report=dict(unresolved=True, counts=counts), message='Unresolved Apply')
        with patch.object(self.handler, '_apply', return_value=result) as apply:
            mutable = ['apply', [['uid-1', 'builtin:-100|instance', 'new', 'old', '1', '']]]
            self.handler.submit(mutable)
            mutable[1][0][2] = 'must not leak'
            self.handler.submit(('show', ('u',)))
            self.handler.Execute(self.uiapp)
            apply.assert_called_once_with(self.doc, (('uid-1', 'builtin:-100|instance', 'new', 'old', '1', ''),))
        self.assertTrue(self.handler.unresolved)
        self.assertFalse(self.handler._queue)
        self.assertEqual([d for k, d in self.window.events if k == 'apply'], [result])

    def test_apply_reload_includes_other_rows_sharing_edited_type(self):
        rows = [dict(unique_id='u', type_unique_id='t'), dict(unique_id='v', type_unique_id='t'),
                dict(unique_id='other', type_unique_id='other-type')]
        self.handler._loaded_rows = rows
        self.handler._loaded_specs = [dict(key='builtin:-100', owner='type')]
        self.doc.elements.update(u=Element(1), v=Element(2))
        refreshed = [dict(unique_id='u', type_unique_id='t', cells={}), dict(unique_id='v', type_unique_id='t', cells={})]
        report = dict(unresolved=False, cells=[], counts=dict(committed=1, rolled_back=0, skipped=0, unresolved=0))
        with patch.object(self.mod.writer, 'apply', return_value=report), \
                patch.object(self.mod.collect, 'read_rows', side_effect=[[refreshed[0]], [refreshed[1]]]) as read, \
                patch.object(self.mod.collect, 'element_id_choices', return_value=({}, [])):
            result = self.handler._apply(self.doc, (('u', 'builtin:-100|type', 'new', 'old', '1', 't'),))
        self.assertEqual(result['rows'], refreshed)
        self.assertEqual(read.call_count, 2)
        self.assertIs(self.handler._loaded_rows[-1], rows[-1])

    def test_apply_unresolved_never_calls_refresh_collectors(self):
        report = dict(unresolved=True, cells=[], counts=dict(committed=0, rolled_back=0, skipped=0, unresolved=1))
        with patch.object(self.mod.writer, 'apply', return_value=report), \
                patch.object(self.mod.collect, 'read_rows') as read:
            result = self.handler._apply(self.doc, ())
        self.assertFalse(read.called)
        self.assertFalse(result['rows'])

    def test_refresh_failure_keeps_actual_write_report_and_locks_window(self):
        report = dict(unresolved=False, cells=[], counts=dict(committed=1, rolled_back=0, skipped=0, unresolved=0))
        with patch.object(self.mod.writer, 'apply', return_value=report), \
                patch.object(self.handler, '_refresh_applied', side_effect=RuntimeError('Cannot refresh')):
            result = self.handler._apply(self.doc, ())
        self.assertIs(result['report'], report)
        self.assertTrue(result['refresh_failed'])
        self.assertTrue(self.handler.unresolved)
        self.assertIn('1 committed', result['message'])

    def test_section_box_transforms_all_corners_and_adds_one_foot(self):
        db = self.modules['Autodesk.Revit.DB']
        view = types.SimpleNamespace(IsTemplate=False, Name='Data Link')
        view.SetSectionBox = lambda box: setattr(view, 'box', box)
        # Rotation swaps/reverses axes. Transforming only Min/Max fails this.
        box = types.SimpleNamespace(Min=XYZ(0, 1, 2), Max=XYZ(2, 4, 5),
                                    Transform=types.SimpleNamespace(OfPoint=lambda p: XYZ(10-p.Y, p.X, p.Z)))
        with patch.object(db, 'View3D', object, create=True), patch.object(db, 'FilteredElementCollector', lambda doc: types.SimpleNamespace(OfClass=lambda cls: [view]), create=True):
            self.handler._section_box(self.doc, [box])
        self.assertEqual((view.box.Min.X, view.box.Min.Y, view.box.Min.Z), (5, -1, 1))
        self.assertEqual((view.box.Max.X, view.box.Max.Y, view.box.Max.Z), (10, 3, 6))
        self.assertTrue(view.IsSectionBoxActive)

    def test_subscriptions_removed_and_window_closes_on_switch(self):
        self.handler.subscribe(self.uiapp)
        self.assertEqual(len(self.uiapp.ViewActivated.callbacks), 1)
        self.handler.UIe_view_activated(None, types.SimpleNamespace(Document=Doc(12)))
        self.assertTrue(self.window.closed)
        event = self.handler.ext_event
        self.handler.dispose()
        self.assertEqual(self.uiapp.ViewActivated.callbacks, [])
        self.assertEqual(self.uiapp.Application.DocumentClosing.callbacks, [])
        self.assertTrue(event.disposed)


class SingletonTests(unittest.TestCase):
    def test_independent_module_reentry_uses_same_root_then_reload_closes(self):
        first = load('session_run_one', 'dl_session.py')
        second = load('session_run_two', 'dl_session.py')
        storage = {}
        domain = types.SimpleNamespace(GetData=storage.get, SetData=lambda k, v: storage.__setitem__(k, v))
        window = Window()
        first.retain(domain, window)
        self.assertIs(second.current(domain, 'one'), window)
        self.assertIsNone(second.current(domain, 'two'))
        self.assertTrue(window.closed)
        replacement = Window()
        second.retain(domain, replacement)
        first.release(domain, window)
        self.assertIs(second.current(domain, 'one'), replacement)


class UIWiringTests(unittest.TestCase):
    def test_named_controls_and_xaml_events_match_python(self):
        with open(os.path.join(ROOT, 'Bainona-EG.extension', 'lib', 'bainona', 'wpf.py'), encoding='utf-8') as stream:
            base = ast.parse(stream.read())
        inherited = set(node.name for node in ast.walk(base) if isinstance(node, ast.FunctionDef))
        for py, xaml in (('dl_window.py', 'DataLinkUI.xaml'), ('dl_columns.py', 'ColumnsUI.xaml')):
            with open(os.path.join(TOOL, py), encoding='utf-8') as stream:
                tree = ast.parse(stream.read())
            root = ET.parse(os.path.join(TOOL, xaml)).getroot()
            names = set(node.attrib.get('{http://schemas.microsoft.com/winfx/2006/xaml}Name') for node in root.iter())
            referenced = set(node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute) and
                             isinstance(node.value, ast.Name) and node.value.id == 'self' and node.attr.startswith('UI_'))
            self.assertFalse(referenced - names, (py, referenced - names))
            methods = set(node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)) | inherited
            events = set(value for node in root.iter() for value in node.attrib.values() if value.startswith('UIe_'))
            self.assertFalse(events - methods, (xaml, events - methods))


if __name__ == '__main__':
    unittest.main()
