# -*- coding: utf-8 -*-
"""Offline tests: run_tool names the bainona folder when a tool hits ImportError."""

import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
sys.path.insert(0, LIB)
from bainona import errors as E  # noqa: E402


class ImportHintTests(unittest.TestCase):
    def setUp(self):
        self.shown = []
        self.logged = []
        dialog = types.SimpleNamespace(
            Show=lambda title, text: self.shown.append(text))
        ui = types.ModuleType('Autodesk.Revit.UI')
        ui.TaskDialog = dialog
        self.saved = {k: sys.modules.get(k) for k in
                      ('Autodesk', 'Autodesk.Revit', 'Autodesk.Revit.UI')}
        sys.modules['Autodesk'] = types.ModuleType('Autodesk')
        sys.modules['Autodesk.Revit'] = types.ModuleType('Autodesk.Revit')
        sys.modules['Autodesk.Revit.UI'] = ui
        self.real_write = E._write_to_log
        E._write_to_log = lambda lines: self.logged.extend(lines)

    def tearDown(self):
        E._write_to_log = self.real_write
        for key, value in self.saved.items():
            if value is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = value

    def test_import_error_names_the_loaded_folder(self):
        def main():
            raise ImportError('cannot import data_link_collect from bainona')
        E.run_tool(main, 'Data Link')
        text = self.shown[0]
        folder = os.path.join(LIB, 'bainona')
        self.assertIn('cannot import data_link_collect from bainona', text)
        self.assertIn(os.path.normcase(folder), os.path.normcase(text))
        self.assertIn('synced again', text)
        self.assertTrue(any('import hint:' in line for line in self.logged))

    def test_other_errors_have_no_hint(self):
        def main():
            raise ValueError('boom')
        E.run_tool(main, 'Data Link')
        self.assertNotIn('Shared library folder', self.shown[0])
        self.assertFalse(any('import hint:' in line for line in self.logged))


if __name__ == '__main__':
    unittest.main()
