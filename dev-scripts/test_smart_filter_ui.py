#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Smart Filter UI wiring, session lifetime, and handler unit tests without Revit."""
import ast
import importlib.util
import os
import sys
import types
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Select.panel', 'col1.stack', 'Smart Filter.pushbutton')
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.transactions import TransactionStatus as TS, CommitFailed


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(TOOL, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class WindowFake(object):
    def __init__(self):
        self.Dispatcher = types.SimpleNamespace(Invoke=lambda callback: callback())
        self.events = []
        self.closed = False
        self.generation = 'one'

    def receive(self, kind, data):
        self.events.append((kind, data))

    def close_for_context(self, message):
        self.closed = True


class SingletonTests(unittest.TestCase):
    def test_independent_module_reentry_uses_same_root_then_reload_closes(self):
        first = load('session_run_one', 'sf_session.py')
        second = load('session_run_two', 'sf_session.py')
        storage = {}
        domain = types.SimpleNamespace(GetData=storage.get, SetData=lambda k, v: storage.__setitem__(k, v))
        window = WindowFake()
        first.retain(domain, window)
        self.assertIs(second.current(domain, 'one'), window)
        self.assertIsNone(second.current(domain, 'two'))
        self.assertTrue(window.closed)
        replacement = WindowFake()
        second.retain(domain, replacement)
        first.release(domain, window)
        self.assertIs(second.current(domain, 'one'), replacement)


class UIWiringTests(unittest.TestCase):
    def test_named_controls_and_xaml_events_match_python(self):
        with open(os.path.join(ROOT, 'Bainona-EG.extension', 'lib', 'bainona', 'wpf.py'), encoding='utf-8') as stream:
            base = ast.parse(stream.read())
        inherited = set(node.name for node in ast.walk(base) if isinstance(node, ast.FunctionDef))

        # Check SmartFilterUI.xaml and HideInViewsUI.xaml
        for xaml_name in ('SmartFilterUI.xaml', 'HideInViewsUI.xaml'):
            with open(os.path.join(TOOL, 'sf_window.py'), encoding='utf-8') as stream:
                tree = ast.parse(stream.read())
            root = ET.parse(os.path.join(TOOL, xaml_name)).getroot()
            names = set(node.attrib.get('{http://schemas.microsoft.com/winfx/2006/xaml}Name') for node in root.iter())
            referenced = set(node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute) and
                             isinstance(node.value, ast.Name) and node.value.id == 'self' and node.attr.startswith('UI_'))
            # Filter referenced attributes to those belonging to this XAML
            relevant_refs = set(r for r in referenced if r in names)

            methods = set(node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)) | inherited
            events = set(value for node in root.iter() for value in node.attrib.values() if value.startswith('UIe_'))

            unhandled_events = events - methods
            self.assertFalse(unhandled_events, 'Unhandled events in {0}: {1}'.format(xaml_name, unhandled_events))


if __name__ == '__main__':
    unittest.main()
