# -*- coding: utf-8 -*-
"""Offline structure checks for Sheet Studio action dialogs (planning: test_sheet_actions_logic.py)."""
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


if __name__ == '__main__':
    unittest.main()

