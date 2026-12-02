# -*- coding: utf-8 -*-
"""Offline structure and pure-helper checks for Sheet Studio action dialogs."""
import ast
import os
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
TOOL = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel',
                    'Sheet Studio Next.pushbutton')
XAMLS = ('NewSheetsNextUI.xaml', 'DuplicateNextUI.xaml',
         'RenameNextUI.xaml', 'DeleteNextUI.xaml')
EVENT_ATTRIBUTES = re.compile(
    r'\b(?:Click|Checked|Unchecked|Loaded|SelectionChanged|TextChanged|'
    r'MouseLeftButtonDown|CellEditEnding)="(UIe_[A-Za-z0-9_]+)"')


def _read(path):
    with open(path, 'r', encoding='utf-8') as stream:
        return stream.read()

def _production_increment():
    tree = ast.parse(_read(os.path.join(TOOL, 'ssn_actions.py')))
    function = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == 'increment_sheet_number')
    module = ast.Module(body=[function], type_ignores=[])
    namespace = {'text_type': str, 're': re}
    exec(compile(module, 'ssn_actions.increment_sheet_number', 'exec'), namespace)
    return namespace['increment_sheet_number']


class SheetStudioActionTests(unittest.TestCase):
    def test_xaml_parses_and_handlers_exist(self):
        source = _read(os.path.join(TOOL, 'ssn_actions.py'))
        tree = ast.parse(source)
        handlers = set(node.name for node in ast.walk(tree)
                       if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)))
        for name in XAMLS:
            path = os.path.join(TOOL, name)
            root = ET.parse(path).getroot()
            self.assertIsNotNone(root)
            xaml = _read(path)
            for handler in EVENT_ATTRIBUTES.findall(xaml):
                self.assertIn(handler, handlers, '{0} references missing {1}'.format(name, handler))

    def test_increment_preserves_leading_zeroes(self):
        increment = _production_increment()
        self.assertEqual(increment('A-009'), 'A-010')
        self.assertEqual(increment('A-009', 11), 'A-020')
        self.assertEqual(increment('SHEET'), 'SHEET1')
        self.assertEqual(increment(u'\u0634\u064a\u062a-002'), u'\u0634\u064a\u062a-003')


if __name__ == '__main__':
    unittest.main()

