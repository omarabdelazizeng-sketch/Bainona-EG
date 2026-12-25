# -*- coding: utf-8 -*-
"""Offline tests for Relinquish All Mine "For another user" (ram_other_user.py)."""

from __future__ import print_function

import base64
import codecs
import datetime
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
TOOL_DIR = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Coordination.panel',
                        'col1.stack', 'Relinquish All Mine.pushbutton')


def _load():
    spec = importlib.util.spec_from_file_location(
        'ram_other_user_under_test', os.path.join(TOOL_DIR, 'ram_other_user.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


R = _load()

INI_TEXT = (u'[Colors]\r\nBackgroundColor=16777215\r\n\r\n'
            u'[Options]\r\nUsername=requester\r\nSomeKey=Ünïcode value\r\n'
            u'[Recent File List]\r\nFile1=C:\\x\\y.rvt\r\n')

T0 = datetime.datetime(2026, 12, 16, 10, 0, 0)


def _job(**kw):
    job = {'version': 1, 'id': 'abc', 'created_utc': R.utc_iso(T0), 'as_user': 'Colleague',
           'state': 'waiting', 'child_pid': None,
           'original_username_line': 'Username=requester'}
    job.update(kw)
    return job


class UsernameTests(unittest.TestCase):

    def test_ok_strips(self):
        self.assertEqual(R.validate_username('  Colleague ', 'requester'), (True, 'Colleague'))

    def test_empty(self):
        self.assertFalse(R.validate_username('   ', 'requester')[0])
        self.assertFalse(R.validate_username(None, 'requester')[0])

    def test_too_long(self):
        self.assertTrue(R.validate_username('a' * 64, 'x')[0])
        self.assertFalse(R.validate_username('a' * 65, 'x')[0])

    def test_control_characters(self):
        for bad in ('a\rb', 'a\nb', 'a\tb', 'a\x00b', 'a\x0bb', u'a\u2028b', u'a\x85b'):
            self.assertFalse(R.validate_username(bad, 'x')[0], repr(bad))

    def test_own_name_refused(self):
        ok, msg = R.validate_username('REQUESTER', 'requester')
        self.assertFalse(ok)
        self.assertIn('normal Relinquish button', msg)


class IniTests(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'Revit.ini')

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _write(self, data):
        with open(self.path, 'wb') as f:
            f.write(data)

    def _read(self):
        with open(self.path, 'rb') as f:
            return f.read()

    def test_utf16_bom_crlf_round_trip(self):
        original = codecs.BOM_UTF16_LE + INI_TEXT.encode('utf-16-le')
        self._write(original)
        text, enc = R.read_ini_text(self.path)
        self.assertEqual(enc, R.ENC_UTF16_LE_BOM)
        self.assertEqual(R.get_username_line(text), 'Username=requester')
        R.write_ini_text(self.path, R.set_username(text, 'Colleague X'), enc)
        changed = self._read()
        expected = codecs.BOM_UTF16_LE + INI_TEXT.replace(
            u'Username=requester', u'Username=Colleague X').encode('utf-16-le')
        self.assertEqual(changed, expected)
        # Everything outside the Username line is byte-identical.
        prefix, rest = INI_TEXT.split(u'Username=requester')
        n = len(codecs.BOM_UTF16_LE + prefix.encode('utf-16-le'))
        self.assertEqual(changed[:n], original[:n])
        self.assertEqual(changed[-len(rest.encode('utf-16-le')):], rest.encode('utf-16-le'))
        # Write the unchanged text back: identical bytes.
        R.write_ini_text(self.path, text)
        self.assertEqual(self._read(), original)

    def test_utf8_with_and_without_bom(self):
        for bom, enc in ((codecs.BOM_UTF8, R.ENC_UTF8_BOM), (b'', R.ENC_UTF8)):
            data = bom + INI_TEXT.replace(u'\r\n', u'\n').encode('utf-8')
            self._write(data)
            text, got = R.read_ini_text(self.path)
            self.assertEqual(got, enc)
            R.write_ini_text(self.path, text, got)
            self.assertEqual(self._read(), data)

    def _add_and_restore(self, text, bom=codecs.BOM_UTF16_LE, enc='utf-16-le', meanwhile=None):
        """(text while impersonated, text after the restore)."""
        self._write(bom + text.encode(enc))
        read, encoding = R.read_ini_text(self.path)
        self.assertIsNone(R.get_username_line(read))
        self.assertIsNone(R.ini_username(self.path))
        added = R.username_addition(read)
        R.write_ini_text(self.path, R.set_username(read, 'Colleague'), encoding)
        self.assertEqual(R.ini_username(self.path), 'Colleague')
        during = R.read_ini_text(self.path)[0]
        if meanwhile:
            R.write_ini_text(self.path, meanwhile(during), encoding)
        self.assertTrue(R.restore_username(self.path, 'Colleague', '', added))
        after = self._read()
        self.assertFalse(R.restore_username(self.path, 'Colleague', '', added))
        self.assertEqual(self._read(), after)
        return during, after[len(bom):].decode(enc)

    def test_no_line_partitions_exists(self):
        text = (u'[Windows]\r\nMaximized=1\r\n[Partitions]\r\n'
                u'WorksharingDisplayFrequency=5\r\n[AppFrame]\r\nTheme=0\r\n')
        during, after = self._add_and_restore(text)
        self.assertEqual(during, text.replace(
            u'[Partitions]\r\n', u'[Partitions]\r\nUsername=Colleague\r\n'))
        self.assertEqual(after, text)

    def test_no_line_no_section(self):
        text = u'[Windows]\r\nMaximized=1\r\n'
        during, after = self._add_and_restore(text)
        self.assertEqual(during, text + u'[Partitions]\r\nUsername=Colleague\r\n')
        self.assertEqual(after, text)
        lf = text.replace(u'\r\n', u'\n')
        self.assertEqual(self._add_and_restore(lf, b'', 'utf-8')[1], lf)

    def test_no_line_file_without_final_line_end(self):
        for text in (u'[Windows]\r\nMaximized=1', u'[Windows]\r\nA=1\r\n[Partitions]'):
            during, after = self._add_and_restore(text)
            self.assertTrue(during.endswith(u'[Partitions]\r\nUsername=Colleague\r\n'))
            self.assertEqual(after, text)
        # Revit wrote its own key behind ours: that line keeps its line end.
        key = u'WorksharingDisplayFrequency=5\r\n'
        _, after = self._add_and_restore(text, meanwhile=lambda t: t + key)
        self.assertEqual(after, text + u'\r\n' + key)

    def test_no_line_existing_empty_section_stays(self):
        for text in (u'[Partitions]\r\n', u'[Partitions]\r\n[AppFrame]\r\nTheme=0\r\n', u''):
            self.assertEqual(self._add_and_restore(text)[1], text)

    def test_no_line_section_kept_when_revit_used_it(self):
        text = u'[Windows]\r\nMaximized=1\r\n'
        key = u'WorksharingDisplayFrequency=5\r\n'
        _, after = self._add_and_restore(text, meanwhile=lambda t: t + key)
        self.assertEqual(after, text + u'[Partitions]\r\n' + key)

    def test_no_line_never_removes_another_name(self):
        self._write(u'[Partitions]\nUsername=Someone\n'.encode('utf-8'))
        before = self._read()
        self.assertFalse(R.restore_username(self.path, 'Colleague', '', R.ADDED_LINE))
        self.assertFalse(R.restore_username(self.path, 'Someone', '', 'junk'))
        self.assertEqual(self._read(), before)

    def test_two_username_lines_raise(self):
        with self.assertRaises(ValueError):
            R.get_username_line(u'Username=a\r\nUsername=b\r\n')
        with self.assertRaises(ValueError):
            R.set_username(u'Username=a\r\nUsername=b\r\n', 'c')

    def test_set_username_rejects_line_break(self):
        with self.assertRaises(ValueError):
            R.set_username(INI_TEXT, 'a\r\nUsername=b')

    def test_restore_only_when_still_impersonated(self):
        original = codecs.BOM_UTF16_LE + INI_TEXT.encode('utf-16-le')
        impersonated = INI_TEXT.replace(u'Username=requester', u'Username=Colleague')
        # Revit rewrote another key meanwhile: that change must survive.
        rewritten = impersonated.replace(u'BackgroundColor=16777215', u'BackgroundColor=0')
        self._write(codecs.BOM_UTF16_LE + rewritten.encode('utf-16-le'))
        self.assertTrue(R.restore_username(self.path, 'colleague', 'Username=requester'))
        expected = rewritten.replace(u'Username=Colleague', u'Username=requester')
        self.assertEqual(self._read(), codecs.BOM_UTF16_LE + expected.encode('utf-16-le'))

        # Someone else's name now: leave it alone.
        other = INI_TEXT.replace(u'Username=requester', u'Username=Someone')
        self._write(codecs.BOM_UTF16_LE + other.encode('utf-16-le'))
        before = self._read()
        self.assertFalse(R.restore_username(self.path, 'Colleague', 'Username=requester'))
        self.assertEqual(self._read(), before)

        # Already restored: no write.
        self._write(original)
        self.assertFalse(R.restore_username(self.path, 'Colleague', 'Username=requester'))
        self.assertEqual(self._read(), original)

    def test_restore_refuses_bad_original_line(self):
        self._write(codecs.BOM_UTF16_LE + INI_TEXT.replace(
            u'requester', u'Colleague').encode('utf-16-le'))
        before = self._read()
        self.assertFalse(R.restore_username(self.path, 'Colleague', 'Other=1'))
        self.assertFalse(R.restore_username(self.path, 'Colleague', 'Username=a\r\nX=1'))
        self.assertFalse(R.restore_username(self.path, 'Colleague', ''))
        self.assertEqual(self._read(), before)

    def test_restore_missing_file(self):
        self.assertFalse(R.restore_username(os.path.join(self.dir, 'none.ini'), 'a', 'Username=b'))


class LockedIniTests(unittest.TestCase):
    """A Revit.ini that cannot be written must not leave the job half open."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.appdata = os.environ.get('APPDATA')
        os.environ['APPDATA'] = self.dir
        self.ini = os.path.join(self.dir, 'Revit.ini')
        self.restore = R.restore_username

    def tearDown(self):
        R.restore_username = self.restore
        if self.appdata is None:
            del os.environ['APPDATA']
        else:
            os.environ['APPDATA'] = self.appdata
        shutil.rmtree(self.dir, ignore_errors=True)

    def _lock(self):
        def locked(*args):
            raise IOError('Revit.ini is in use')
        R.restore_username = locked

    def _fail(self):
        with open(self.ini, 'wb') as f:
            f.write(b'[Partitions]\nUsername=Colleague\n')
        job = _job(original_username_line='', username_added=R.ADDED_LINE, log=[])
        said = []
        R.fail_start(job, self.ini, 'Could not start a second Revit: x', said.append)
        return R.load_job(), ' '.join(said)

    def test_failed_start_restores(self):
        job, said = self._fail()
        self.assertEqual(job['state'], 'failed')
        self.assertIsNone(R.ini_username(self.ini))
        self.assertNotIn('still shows', said)

    def test_failed_start_with_locked_ini(self):
        self._lock()
        job, said = self._fail()
        self.assertEqual(job['state'], 'failed')
        self.assertFalse(R.job_is_active(job, T0))
        self.assertTrue(R.needs_safety_restore(job, R.ini_username(self.ini), T0))
        self.assertIn('still shows "Colleague"', said)

    def test_try_restore_never_raises(self):
        self._lock()
        self.assertFalse(R.try_restore(self.ini, 'Colleague', '', R.ADDED_LINE, 'x'))

    def test_child_claims_job_with_locked_ini(self):
        self._lock()
        job = _job(username_added=R.ADDED_LINE, original_username_line='', revit_version='2024')
        R.write_job(job)

        class App(object):
            Username, VersionNumber = 'Colleague', '2024'
            CurrentUsersDataFolderPath = self.dir

        class UiApp(object):
            Application = App
        registered = []
        saved = R._my_process, R._now, R._register_idle
        R._my_process = lambda: (7, T0)
        R._now = lambda: T0
        R._register_idle = lambda uiapp, key, on_idle: registered.append(key)
        try:
            R._handle_startup(UiApp, None)
        finally:
            R._my_process, R._now, R._register_idle = saved
        self.assertEqual(registered, [R.ENV_CHILD])
        self.assertEqual(R.load_job()['state'], 'running')


class JobTests(unittest.TestCase):

    def test_job_is_active(self):
        self.assertTrue(R.job_is_active(_job(), T0 + datetime.timedelta(minutes=59, seconds=59)))
        self.assertFalse(R.job_is_active(_job(), T0 + datetime.timedelta(minutes=60)))
        self.assertTrue(R.job_is_active(_job(state='running'), T0))
        for state in ('done', 'failed', 'abandoned'):
            self.assertFalse(R.job_is_active(_job(state=state), T0))
        self.assertFalse(R.job_is_active(_job(created_utc='garbage'), T0))
        self.assertFalse(R.job_is_active(None, T0))

    def test_should_claim(self):
        start = T0 + datetime.timedelta(seconds=5)
        now = T0 + datetime.timedelta(seconds=50)
        self.assertTrue(R.should_claim(_job(), 'colleague', start, now))
        self.assertTrue(R.should_claim(_job(), 'Colleague', T0, now))          # same second
        self.assertFalse(R.should_claim(_job(), 'Colleague',
                                        T0 - datetime.timedelta(seconds=1), now))
        self.assertFalse(R.should_claim(_job(), 'requester', start, now))
        self.assertFalse(R.should_claim(_job(state='running'), 'Colleague', start, now))
        self.assertTrue(R.should_claim(_job(), 'Colleague', start,
                                       T0 + datetime.timedelta(minutes=9, seconds=59)))
        self.assertFalse(R.should_claim(_job(), 'Colleague', start,
                                        T0 + datetime.timedelta(minutes=10)))
        self.assertFalse(R.should_claim(_job(), 'Colleague', start,
                                        T0 - datetime.timedelta(seconds=1)))

    def test_should_claim_pid(self):
        start = T0 + datetime.timedelta(seconds=5)
        now = T0 + datetime.timedelta(seconds=50)
        self.assertTrue(R.should_claim(_job(child_pid=42), 'Colleague', start, now, my_pid=42))
        self.assertFalse(R.should_claim(_job(child_pid=42), 'Colleague', start, now, my_pid=7))
        self.assertTrue(R.should_claim(_job(child_pid=None), 'Colleague', start, now, my_pid=7))

    def test_needs_safety_restore(self):
        now = T0 + datetime.timedelta(minutes=1)
        for state in ('done', 'failed', 'abandoned'):
            self.assertTrue(R.needs_safety_restore(_job(state=state), 'colleague', now))
            self.assertFalse(R.needs_safety_restore(_job(state=state), 'requester', now))
        self.assertFalse(R.needs_safety_restore(_job(), 'Colleague',
                                                T0 + datetime.timedelta(minutes=9, seconds=59)))
        self.assertTrue(R.needs_safety_restore(_job(), 'Colleague',
                                               T0 + datetime.timedelta(minutes=10)))
        self.assertFalse(R.needs_safety_restore(_job(state='running'), 'Colleague',
                                                T0 + datetime.timedelta(minutes=30)))
        self.assertTrue(R.needs_safety_restore(_job(state='running'), 'Colleague',
                                               T0 + datetime.timedelta(minutes=60)))
        self.assertFalse(R.needs_safety_restore(_job(state='done'), None, now))

    def test_job_round_trip_and_comment(self):
        folder = tempfile.mkdtemp()
        try:
            path = os.path.join(folder, 'sub', 'job.json')
            job = _job(paths=[u'S:\\Prj\\Ä.rvt'], results=[])
            R.write_job(job, path)
            self.assertEqual(R.load_job(path), job)
            self.assertFalse([n for n in os.listdir(os.path.dirname(path)) if n.endswith('.tmp')])
            with open(path, 'w') as f:
                f.write('{broken')
            self.assertIsNone(R.load_job(path))
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        self.assertEqual(R.build_comment('X', 'Y', ''), 'Relinquished for X by Y via Bainona')
        self.assertEqual(R.build_comment('X', 'Y', ' note '),
                         'Relinquished for X by Y via Bainona - note')

    def test_summarize(self):
        job = _job(state='done', results=[
            {'path': 'C:\\a.rvt', 'outcome': 'Released', 'detail': 'Synchronized', 'seconds': 3},
            {'path': 'C:\\b.rvt', 'outcome': 'Failed', 'detail': 'Sync failed: x', 'seconds': 1}])
        released, skipped, failed, text = R.summarize(job)
        self.assertEqual((released, skipped, failed), (1, 0, 1))
        self.assertIn('a.rvt -- Released', text)
        self.assertIn('nothing was released', R.summarize(_job(state='abandoned', results=[]))[3])


class PasswordTests(unittest.TestCase):

    def _gate(self, password, iterations=10000):
        salt = os.urandom(16)
        digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
        return {'version': 1, 'algorithm': 'pbkdf2-sha256', 'iterations': iterations,
                'salt_b64': base64.b64encode(salt).decode('ascii'),
                'hash_b64': base64.b64encode(digest).decode('ascii')}

    def test_verify(self):
        gate = self._gate(u'correct horse ä')
        self.assertTrue(R.verify_password(u'correct horse ä', gate))
        self.assertFalse(R.verify_password(u'correct horse a', gate))
        self.assertFalse(R.verify_password(u'', gate))
        self.assertFalse(R.verify_password(u'x', None))

    def test_load_gate(self):
        folder = tempfile.mkdtemp()
        try:
            path = os.path.join(folder, 'gate.json')
            self.assertIsNone(R.load_gate(path))
            gate = self._gate('long enough pw')
            with open(path, 'w') as f:
                json.dump(gate, f)
            self.assertEqual(R.load_gate(path), gate)
            for bad in (dict(gate, version=2), dict(gate, algorithm='md5'),
                        dict(gate, iterations=5), dict(gate, salt_b64='!!')):
                with open(path, 'w') as f:
                    json.dump(bad, f)
                self.assertIsNone(R.load_gate(path), bad)
            with open(path, 'w') as f:
                f.write('not json')
            self.assertIsNone(R.load_gate(path))
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_attempt_counter(self):
        R._FAILS[0] = 0
        self.assertEqual(R.attempts_left(), 3)
        R.record_failed_attempt()
        R.record_failed_attempt()
        self.assertEqual(R.attempts_left(), 1)
        R.record_failed_attempt()
        self.assertEqual(R.attempts_left(), 0)
        R._FAILS[0] = 0

    def test_setter_script_matches(self):
        spec = importlib.util.spec_from_file_location(
            'set_pw', os.path.join(ROOT, 'dev-scripts', 'set_relinquish_password.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        gate = module.build_gate('a long password', iterations=10000)
        self.assertTrue(R.verify_password('a long password', gate))
        self.assertEqual(module.ITERATIONS, 200000)


class StaticTests(unittest.TestCase):

    def test_no_dotnet_import_at_module_level(self):
        for name in ('clr', 'System', 'Autodesk'):
            self.assertNotIn(name, R.__dict__)
        self.assertNotIn('clr', sys.modules)


if __name__ == '__main__':
    unittest.main()
