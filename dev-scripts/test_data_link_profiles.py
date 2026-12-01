#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Data Link profile schema and real-file persistence tests, without Revit."""
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from types import ModuleType
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona import data_link_profiles as P


def profile(**fields):
    result = {'version': 1, 'name': u'001 · مراجعة الأبواب', 'scope': 'model',
              'rows_mode': 'instances', 'category_ids': [u'-2000023'],
              'column_ids': [u'builtin:-1001156|instance', u'builtin:-1001156|type']}
    result.update(fields)
    return result


class SchemaTests(unittest.TestCase):
    def test_valid_schema_roundtrip_and_detached_lists(self):
        source = profile()
        clean, warnings = P.normalise_profile(source)
        self.assertEqual(clean, source)
        self.assertEqual(warnings, [])
        clean['column_ids'].append('other|type')
        clean['category_ids'].append('-2000011')
        self.assertEqual(source, profile())
        for scope in ('model', 'view', 'selection'):
            for mode in ('instances', 'types'):
                clean, warnings = P.normalise_profile(profile(scope=scope, rows_mode=mode))
                self.assertEqual((clean['scope'], clean['rows_mode']), (scope, mode))
                self.assertEqual(warnings, [])

    def test_unknown_scope_and_mode_use_defaults_with_warnings(self):
        clean, warnings = P.normalise_profile(profile(scope='linked', rows_mode='rooms'))
        self.assertEqual((clean['scope'], clean['rows_mode']), ('model', 'instances'))
        self.assertEqual(len(warnings), 2)
        self.assertIn('scope', warnings[0])
        self.assertIn('rows_mode', warnings[1])

    def test_drop_nontext_ids_dedupe_in_order_keep_64_bit_text_and_both_owners(self):
        source = profile(category_ids=[u'-2', 3, None, {}, u'-1', u'-2', u'9223372036854775807'],
                         column_ids=['a|type', False, 'a|instance', 'a|type', [], 8])
        original = copy.deepcopy(source)
        clean, warnings = P.normalise_profile(source)
        self.assertEqual(clean['category_ids'], [u'-2', u'-1', u'9223372036854775807'])
        self.assertEqual(clean['column_ids'], ['a|type', 'a|instance'])
        self.assertEqual(len(warnings), 2)
        self.assertEqual(source, original)

    def test_future_versions_are_refused(self):
        for version in (2, 999, 1.5):
            with self.assertRaisesRegex(ValueError, '^Profile was saved by a newer Data Link$'):
                P.normalise_profile(profile(version=version))

    def test_defaults_bad_shapes_and_unknown_fields(self):
        clean, warnings = P.normalise_profile({})
        self.assertEqual(clean, {'version': 1, 'name': '', 'scope': 'model',
                               'rows_mode': 'instances', 'category_ids': [], 'column_ids': []})
        self.assertEqual(warnings, [])
        for source in (None, [], 4, 'bad'):
            self.assertEqual(P.normalise_profile(source)[0], clean)
            self.assertTrue(P.normalise_profile(source)[1])
        bad, warnings = P.normalise_profile(profile(name=5, scope=[], rows_mode={},
                                                   version=True, category_ids='123', column_ids=None))
        self.assertEqual(bad, clean)
        self.assertEqual(len(warnings), 6)
        clean, _ = P.normalise_profile(profile(extra=object()))
        self.assertNotIn('extra', clean)
        json.dumps(clean)

    def test_safe_filename_uses_shared_sanitizer_and_default(self):
        for name in ('', None, '  ', '...', ' . '):
            self.assertEqual(P.safe_profile_filename(name), u'Profile')
        self.assertEqual(P.safe_profile_filename(u'001 أبواب'), u'001 أبواب')
        self.assertEqual(P.safe_profile_filename(u'A/B:*?'), u'A_B___')
        self.assertEqual(P.safe_profile_filename('CON'), '_CON')
        self.assertEqual(P.safe_profile_filename('../office'), '.._office')
        self.assertEqual(P.safe_profile_filename('Name. '), 'Name')

    def test_apply_profile_by_identity_with_ordered_missing_report(self):
        source = profile(category_ids=['-1', '-2', '-3', '-2'],
                         column_ids=['builtin:-1001156|type', 'guid:x|type',
                                     'builtin:-1001156|instance', 'parameter:9223372036854775807|instance'])
        available = [{'id': '-3', 'name': 'Other'}, {'id': '-1', 'name': u'أبواب'}]
        specs = [{'key': 'builtin:-1001156', 'owner': 'instance', 'name': 'Mark'},
                 {'key': 'guid:x', 'owner': 'type', 'name': 'Mark'}]
        original = copy.deepcopy(source)
        cats, columns, missing = P.apply_profile(source, available, specs)
        self.assertEqual(cats, ['-1', '-3'])
        self.assertEqual(columns, ['guid:x|type', 'builtin:-1001156|instance'])
        self.assertEqual(missing, {'category_ids': ['-2'],
            'column_ids': ['builtin:-1001156|type', 'parameter:9223372036854775807|instance']})
        self.assertEqual(source, original)
        self.assertEqual(P.apply_profile({}, [], []), ([], [], {'category_ids': [], 'column_ids': []}))


class FileTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = self.folder.name
        self.path = os.path.join(self.root, u'أبواب.json')

    def test_profiles_dir_appdata_created_only_on_request(self):
        expected = os.path.join(self.root, 'Bainona', 'data_link', 'profiles')
        with mock.patch.dict(os.environ, APPDATA=self.root):
            self.assertFalse(os.path.exists(expected))
            self.assertEqual(P.profiles_dir(), expected)
            self.assertEqual(P.profiles_dir(), expected)
            self.assertTrue(os.path.isdir(expected))

    def test_profiles_dir_home_fallback_without_appdata(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(P.os.path, 'expanduser', return_value=self.root):
            self.assertEqual(P.profiles_dir(), os.path.join(self.root, 'Bainona', 'data_link', 'profiles'))

    def test_save_load_utf8_indent_and_no_temporary_files_after_overwrite(self):
        source = profile()
        P.save_profile(source, self.path)
        self.assertEqual(P.load_profile(self.path), (source, []))
        with io.open(self.path, encoding='utf-8') as stream:
            content = stream.read()
        self.assertIn(u'مراجعة الأبواب', content)
        self.assertIn(u'·', content)
        self.assertNotIn('\\u', content)
        self.assertIn('\n  "', content)
        P.save_profile(profile(scope='selection'), self.path)
        self.assertEqual(P.load_profile(self.path)[0]['scope'], 'selection')
        self.assertEqual(os.listdir(self.root), [os.path.basename(self.path)])

    def test_save_creates_parent_and_accepts_relative_filename(self):
        nested = os.path.join(self.root, 'nested', 'profile.json')
        P.save_profile(profile(), nested)
        self.assertEqual(P.load_profile(nested)[0], profile())
        previous = os.getcwd()
        try:
            os.chdir(self.root)
            P.save_profile(profile(), os.path.basename(self.path))
        finally:
            os.chdir(previous)
        self.assertTrue(os.path.isfile(self.path))

    def test_failed_replace_preserves_old_profile_and_removes_temporary(self):
        P.save_profile(profile(), self.path)
        with mock.patch.object(P.os, 'replace', side_effect=OSError('locked')):
            with self.assertRaisesRegex(OSError, 'locked'):
                P.save_profile(profile(name='New'), self.path)
        self.assertEqual(P.load_profile(self.path)[0], profile())
        self.assertEqual(os.listdir(self.root), [os.path.basename(self.path)])

    def test_write_failure_preserves_old_profile_and_removes_temporary(self):
        P.save_profile(profile(), self.path)
        with mock.patch.object(P.io, 'open', side_effect=IOError('disk full')):
            with self.assertRaisesRegex(IOError, 'disk full'):
                P.save_profile(profile(name='New'), self.path)
        self.assertEqual(P.load_profile(self.path)[0], profile())
        self.assertEqual(os.listdir(self.root), [os.path.basename(self.path)])

    def test_future_version_save_never_touches_old_file(self):
        P.save_profile(profile(), self.path)
        with self.assertRaises(ValueError):
            P.save_profile(profile(version=2), self.path)
        self.assertEqual(P.load_profile(self.path)[0], profile())
        self.assertEqual(os.listdir(self.root), [os.path.basename(self.path)])

    def test_rename_fallback_for_new_file_without_os_replace(self):
        real_replace = os.replace
        with mock.patch.object(P.os, 'replace'):
            del P.os.replace
            with mock.patch.object(P.os, 'rename', side_effect=real_replace) as rename:
                P.save_profile(profile(), self.path)
                self.assertEqual(rename.call_count, 1)
        self.assertEqual(P.load_profile(self.path)[0], profile())
        self.assertEqual(os.listdir(self.root), [os.path.basename(self.path)])

    def test_ironpython_windows_existing_file_uses_atomic_replace(self):
        P.save_profile(profile(), self.path)
        real_replace = os.replace
        system_io = ModuleType('System.IO')
        system_io.File = mock.Mock()
        system_io.File.Replace.side_effect = lambda src, dst, backup: real_replace(src, dst)
        with mock.patch.dict(sys.modules, {'System': ModuleType('System'), 'System.IO': system_io}):
            with mock.patch.object(P.os, 'replace'):
                del P.os.replace
                with mock.patch.object(P.os, 'name', 'nt'):
                    P.save_profile(profile(name='New'), self.path)
        self.assertEqual(system_io.File.Replace.call_count, 1)
        self.assertEqual(P.load_profile(self.path)[0]['name'], 'New')
        self.assertEqual(os.listdir(self.root), [os.path.basename(self.path)])

    def test_corrupt_json_or_utf8_errors_name_the_file(self):
        for content in (b'{broken', b'{"name": "\xff"}'):
            with open(self.path, 'wb') as stream:
                stream.write(content)
            with self.assertRaises(ValueError) as error:
                P.load_profile(self.path)
            self.assertIn(os.path.basename(self.path), str(error.exception))
        with self.assertRaises(OSError):
            P.load_profile(os.path.join(self.root, 'missing.json'))

    def test_load_newer_schema_raises_and_valid_recoveries_return_warnings(self):
        with io.open(self.path, 'w', encoding='utf-8') as stream:
            stream.write(json.dumps(profile(version=2)))
        with self.assertRaisesRegex(ValueError, 'newer Data Link'):
            P.load_profile(self.path)
        with io.open(self.path, 'w', encoding='utf-8') as stream:
            stream.write(json.dumps(profile(scope='bad')))
        clean, warnings = P.load_profile(self.path)
        self.assertEqual(clean['scope'], 'model')
        self.assertTrue(warnings)

    def test_list_profiles_sorted_labels_and_file_fallbacks(self):
        P.save_profile(profile(name='Zulu'), self.path)
        alpha = os.path.join(self.root, 'other.JSON')
        P.save_profile(profile(name='alpha'), alpha)
        corrupt = os.path.join(self.root, 'Broken.json')
        with open(corrupt, 'w') as stream:
            stream.write('{invalid')
        with open(os.path.join(self.root, 'ignore.tmp'), 'w') as stream:
            stream.write('{}')
        os.mkdir(os.path.join(self.root, 'folder.json'))
        self.assertEqual(P.list_profiles(self.root), [('alpha', alpha), ('Broken', corrupt),
                                                    ('Zulu', self.path)])
        self.assertEqual(P.list_profiles(os.path.join(self.root, 'missing')), [])
        with mock.patch.object(P, 'profiles_dir', return_value=self.root):
            self.assertEqual(len(P.list_profiles()), 3)

    def test_delete_profile_and_missing_error(self):
        P.save_profile(profile(), self.path)
        P.delete_profile(self.path)
        self.assertFalse(os.path.exists(self.path))
        with self.assertRaises(OSError):
            P.delete_profile(self.path)


if __name__ == '__main__':
    unittest.main()
