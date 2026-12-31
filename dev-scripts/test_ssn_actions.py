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
XAMLS = ('DuplicateNextUI.xaml',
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


class _Control(object):
    IsEnabled = Content = Text = Visibility = ToolTip = None


class ApplyWhileTypingTests(unittest.TestCase):
    """Runs the window's real _update_buttons with stand-in controls."""

    def _buttons(self, staged=(), problems=(), editing=None, idle=True):
        tree = ast.parse(_read(os.path.join(TOOL, 'ssn_window.py')))
        method = next(node for node in ast.walk(tree)
                      if isinstance(node, ast.FunctionDef) and node.name == '_update_buttons')
        scope = {'counted': lambda n, word: '{0} {1}{2}'.format(n, word, '' if n == 1 else 's'),
                 'WAIT_FOR_EDITS': 'wait', 'Visibility': type('V', (), {'Visible': 1, 'Collapsed': 0})}
        exec(compile(ast.Module(body=[method], type_ignores=[]), 'ssn_window.py', 'exec'), scope)
        window = type('Window', (), {})()
        window._idle, window._ticked, window._visible = (lambda: idle), (lambda: []), []
        window._loaded_once, window._sent = True, set()
        window._staged, window._problems, window._editing = dict.fromkeys(staged), dict.fromkeys(problems), editing
        window._link_bar = type('Bar', (), {'update_controls': lambda self: None})()
        window._revisions_page = None  # Not opened yet.
        window._write_buttons, window._button_tips = [_Control() for unused in range(6)], [None] * 6
        for name in ('UI_btn_convert', 'UI_staged_count', 'UI_blocked_count', 'UI_btn_discard', 'UI_btn_preview', 'UI_btn_apply'):
            setattr(window, name, _Control())
        scope['_update_buttons'](window)
        return window.UI_btn_apply.IsEnabled, window.UI_btn_preview.IsEnabled, window.UI_btn_apply.Content

    def test_nothing_to_apply(self):
        self.assertEqual(self._buttons(), (False, False, 'Apply 0 changes'))

    def test_first_edit_still_being_typed(self):
        self.assertEqual(self._buttons(editing={'field': 'name'}), (True, True, 'Apply changes'))

    def test_not_while_revit_is_working(self):
        self.assertFalse(self._buttons(editing={'field': 'name'}, idle=False)[0])

    def test_staged_and_blocked(self):
        self.assertEqual(self._buttons(staged=['a']), (True, True, 'Apply 1 change'))
        self.assertEqual(self._buttons(staged=['a'], problems=['a'])[0], False)


if __name__ == '__main__':
    unittest.main()

