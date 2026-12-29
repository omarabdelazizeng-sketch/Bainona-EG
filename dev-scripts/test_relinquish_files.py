# -*- coding: utf-8 -*-
"""Offline tests for Relinquish All Mine row checks (ram_files.classify).

Revit and .NET are stubbed: BasicFileInfo.Extract returns a fake header, so
only the decision logic is tested. Covers the rule that a model open or
linked in THIS Revit blocks your own Relinquish but not "For another user"
(which runs in a second Revit with nothing open).
"""

from __future__ import print_function

import importlib.util
import os
import shutil
import stat
import sys
import tempfile
import types
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
TOOL_DIR = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Coordination.panel',
                        'col1.stack', 'Relinquish All Mine.pushbutton')
# ram_files imports bainona.model_files; pyRevit puts lib/ on sys.path, the test must too.
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)


class _Info(object):
    """Fake BasicFileInfo header."""

    def __init__(self, central=True, central_path='', later=False, current=True,
                 workshared=True):
        self.IsWorkshared = workshared
        self.IsCentral = central
        self.CentralPath = central_path
        self.IsSavedInLaterVersion = later
        self.IsSavedInCurrentVersion = current
        self.Format = '2024'


HEADERS = {}


class _BasicFileInfo(object):
    @staticmethod
    def Extract(path):
        return HEADERS[os.path.normcase(os.path.normpath(path))]


class _FileInfo(object):
    def __init__(self, path):
        self.Exists = False


def _load():
    db = types.ModuleType('Autodesk.Revit.DB')
    db.BasicFileInfo = _BasicFileInfo
    db.ModelPathUtils = object()
    sysio = types.ModuleType('System.IO')
    sysio.FileInfo = _FileInfo
    for name, mod in (('Autodesk', types.ModuleType('Autodesk')),
                      ('Autodesk.Revit', types.ModuleType('Autodesk.Revit')),
                      ('Autodesk.Revit.DB', db),
                      ('System', types.ModuleType('System')),
                      ('System.IO', sysio)):
        sys.modules.setdefault(name, mod)
    sys.modules['Autodesk.Revit.DB'] = db
    sys.modules['System.IO'] = sysio
    spec = importlib.util.spec_from_file_location(
        'ram_files_under_test', os.path.join(TOOL_DIR, 'ram_files.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


F = _load()


class ClassifyOpenHere(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='ram_files_')
        HEADERS.clear()

    def tearDown(self):
        for name in os.listdir(self.tmp):
            os.chmod(os.path.join(self.tmp, name), stat.S_IWRITE | stat.S_IREAD)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _file(self, name, info, read_only=False):
        path = os.path.join(self.tmp, name)
        with open(path, 'wb') as f:
            f.write(b'x')
        HEADERS[os.path.normcase(os.path.normpath(path))] = info
        if read_only:
            os.chmod(path, stat.S_IREAD)
        return path

    def test_ready_central(self):
        path = self._file('A.rvt', _Info())
        check = F.classify(path, [])
        self.assertTrue(check.ready)
        self.assertIsNone(check.open_here)
        self.assertTrue(check.other_user_ok)

    def test_linked_here_blocks_self_not_other_user(self):
        path = self._file('B.rvt', _Info())
        check = F.classify(path, [(path, 'link')])
        self.assertFalse(check.ready)
        self.assertEqual(check.open_here, 'link')
        self.assertTrue(check.other_user_ok)
        self.assertIn('For another user can run it', check.status)

    def test_open_and_local_here(self):
        path = self._file('C.rvt', _Info())
        for state in ('model', 'local'):
            check = F.classify(path, [(path, state)])
            self.assertFalse(check.ready)
            self.assertEqual(check.open_here, state)
            self.assertTrue(check.other_user_ok)

    def test_read_only_wins_over_open_here(self):
        path = self._file('D.rvt', _Info(), read_only=True)
        check = F.classify(path, [(path, 'link')])
        self.assertFalse(check.ready)
        self.assertIsNone(check.open_here)
        self.assertFalse(check.other_user_ok)
        self.assertIn('Read-only', check.status)

    def test_other_version_stays_locked_even_if_linked(self):
        path = self._file('E.rvt', _Info(current=False))
        check = F.classify(path, [(path, 'link')])
        self.assertFalse(check.other_user_ok)
        self.assertIsNone(check.open_here)

    def test_not_workshared_stays_locked(self):
        path = self._file('F.rvt', _Info(workshared=False))
        self.assertFalse(F.classify(path, [(path, 'link')]).other_user_ok)

    def test_picked_local_of_linked_central(self):
        central = self._file('G.rvt', _Info())
        local = self._file('G_user.rvt', _Info(central=False, central_path=central))
        check = F.classify(local, [(central, 'link')])
        self.assertTrue(check.via_local)
        self.assertEqual(check.open_here, 'link')
        self.assertTrue(check.other_user_ok)
        self.assertEqual(check.path, central)

    def test_server_path_linked_here(self):
        path = 'RSN://server/Project/H.rvt'
        check = F.classify(path, [(path, 'link')])
        self.assertEqual(check.open_here, 'link')
        self.assertTrue(check.other_user_ok)
        self.assertFalse(check.ready)

    def test_not_found_and_unchecked_locked(self):
        self.assertFalse(F.classify(os.path.join(self.tmp, 'missing.rvt'), []).other_user_ok)
        self.assertFalse(F.unchecked('X.rvt').other_user_ok)


if __name__ == '__main__':
    unittest.main(verbosity=2)
