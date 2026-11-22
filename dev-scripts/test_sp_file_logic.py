#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_sp_file_logic.py -- Unit tests for lib/bainona/sp_file_logic.py.

Runs under CPython 3 in dev-scripts/run_checks.py and validates:
- Byte-for-byte round-trips of both old-format (UTF-8) and new-format (UTF-16 LE BOM) SP files
- Preservation of existing column sets without silent upgrading
- Arabic parameter names and Unicode characters
- Character and whitespace validation for parameter and group names
- Duplicate GUID detection and valid GUID format enforcement
- Operations: add group, rename group, delete empty group, move params, add param,
  duplicate param (with unique ' copy' naming), edit param, delete param, find/replace
- Atomic save and session backup (backup created once per session)
"""

from __future__ import print_function

import io
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB_DIR = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from bainona import sp_file_logic


class TestSPFileLogic(unittest.TestCase):

    def setUp(self):
        self.fixtures_dir = os.path.join(ROOT, 'dev-scripts', 'fixtures', 'sp_files')
        self.new_file = os.path.join(self.fixtures_dir, 'sample_new_utf16le.txt')
        self.old_file = os.path.join(self.fixtures_dir, 'sample_old_utf8.txt')
        self.temp_dir = tempfile.mkdtemp(prefix='sp_test_')

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_roundtrip_new_format_utf16le_bom(self):
        """Byte-for-byte roundtrip of new-format UTF-16 LE with BOM."""
        with open(self.new_file, 'rb') as f:
            original_bytes = f.read()

        model = sp_file_logic.parse(original_bytes)
        self.assertEqual(model['encoding'], 'utf-16-le')
        self.assertTrue(model['has_bom'])
        self.assertEqual(len(model['groups']), 2)
        self.assertEqual(len(model['params']), 3)
        self.assertEqual(len(model['columns']), 9)
        self.assertIn('HIDEWHENNOVALUE', model['columns'])

        # Arabic parameter check
        arabic_p = [p for p in model['params'] if p['group_id'] == 2][0]
        self.assertEqual(arabic_p['name'], u'معامل العزل')
        self.assertEqual(arabic_p['description'], u'معامل العزل الحراري للعنصر')

        # Serialize and check exact byte match
        serialized_text = sp_file_logic.serialize(model)
        serialized_bytes = b'\xff\xfe' + serialized_text.encode('utf-16-le')
        self.assertEqual(serialized_bytes, original_bytes)

    def test_roundtrip_old_format_utf8(self):
        """Byte-for-byte roundtrip of older 6-column format without upgrading columns."""
        with open(self.old_file, 'rb') as f:
            original_bytes = f.read()

        model = sp_file_logic.parse(original_bytes)
        self.assertEqual(model['encoding'], 'utf-8')
        self.assertFalse(model['has_bom'])
        self.assertEqual(len(model['groups']), 1)
        self.assertEqual(len(model['params']), 2)
        self.assertEqual(len(model['columns']), 6)
        self.assertNotIn('DESCRIPTION', model['columns'])
        self.assertNotIn('USERMODIFIABLE', model['columns'])
        self.assertNotIn('HIDEWHENNOVALUE', model['columns'])

        serialized_text = sp_file_logic.serialize(model)
        serialized_bytes = serialized_text.encode('utf-8')
        self.assertEqual(serialized_bytes, original_bytes)

    def test_validation_clean_models(self):
        """Standard valid models must produce zero errors."""
        model_new = sp_file_logic.read_sp_file(self.new_file)
        res_new = sp_file_logic.validate(model_new)
        self.assertTrue(res_new.is_valid)
        self.assertEqual(len(res_new.errors), 0)

        model_old = sp_file_logic.read_sp_file(self.old_file)
        res_old = sp_file_logic.validate(model_old)
        self.assertTrue(res_old.is_valid)
        self.assertEqual(len(res_old.errors), 0)

    def test_validation_forbidden_characters_in_names(self):
        """Revit rejects parameter names with \\ : { } [ ] | ; < > ? ` ~ and tabs/newlines."""
        model = sp_file_logic.read_sp_file(self.new_file)

        # Tab in name
        sp_file_logic.add_parameter(model, 'Bad\tTab', group_id=1)
        res = sp_file_logic.validate(model)
        self.assertFalse(res.is_valid)
        self.assertTrue(any('tab' in e.message.lower() for e in res.errors))

        # Forbidden character
        for bad_char in [u'\\', u':', u'{', u'}', u'[', u']', u'|', u';', u'<', u'>', u'?', u'`', u'~']:
            m = sp_file_logic.read_sp_file(self.new_file)
            sp_file_logic.add_parameter(m, u'Param{0}Name'.format(bad_char), group_id=1)
            r = sp_file_logic.validate(m)
            self.assertFalse(r.is_valid, 'Should reject forbidden char: {0}'.format(bad_char))
            self.assertTrue(any('invalid character' in e.message.lower() for e in r.errors))

        # Empty name
        m_empty = sp_file_logic.read_sp_file(self.new_file)
        m_empty['params'].append({'guid': '3f2b8c14-7a91-4e62-9d05-1c6e8a4b27d9', 'name': '   ', 'group_id': 1})
        r_empty = sp_file_logic.validate(m_empty)
        self.assertFalse(r_empty.is_valid)
        self.assertTrue(any('cannot be empty' in e.message.lower() for e in r_empty.errors))

    def test_validation_duplicate_guids(self):
        """Duplicate GUIDs must be reported as validation errors."""
        model = sp_file_logic.read_sp_file(self.new_file)
        existing_guid = model['params'][0]['guid']

        # Add another parameter with the exact same GUID (even in different case)
        model['params'].append({
            'guid': existing_guid.upper(),
            'name': 'Duplicate GUID Param',
            'datatype': 'TEXT',
            'group_id': 1,
            'visible': 1
        })

        res = sp_file_logic.validate(model)
        self.assertFalse(res.is_valid)
        guid_errors = [e for e in res.errors if e.field == 'guid' and 'duplicate' in e.message.lower()]
        self.assertGreaterEqual(len(guid_errors), 2)

    def test_validation_invalid_guid_format(self):
        """Malformed GUID string must be reported as validation error."""
        model = sp_file_logic.read_sp_file(self.new_file)
        model['params'].append({
            'guid': 'not-a-valid-guid-1234',
            'name': 'Malformed GUID Param',
            'datatype': 'TEXT',
            'group_id': 1,
            'visible': 1
        })
        res = sp_file_logic.validate(model)
        self.assertFalse(res.is_valid)
        self.assertTrue(any('invalid guid' in e.message.lower() for e in res.errors))

    def test_validation_missing_group_reference(self):
        """Parameter pointing to a non-existent group ID must be flagged."""
        model = sp_file_logic.read_sp_file(self.new_file)
        model['params'].append({
            'guid': '00000000-0000-0000-0000-000000000001',
            'name': 'Orphan Param',
            'datatype': 'TEXT',
            'group_id': 999,
            'visible': 1
        })
        res = sp_file_logic.validate(model)
        self.assertFalse(res.is_valid)
        self.assertTrue(any('non-existent group id' in e.message.lower() for e in res.errors))

    def test_validation_duplicate_parameter_names_warn(self):
        """Revit allows duplicate parameter names across groups, but issues a warning."""
        model = sp_file_logic.read_sp_file(self.new_file)
        # Duplicate name in different group
        model['params'].append({
            'guid': '00000000-0000-0000-0000-000000000002',
            'name': model['params'][0]['name'],  # 'Opening Width'
            'datatype': 'TEXT',
            'group_id': 2,
            'visible': 1
        })
        res = sp_file_logic.validate(model)
        self.assertTrue(res.is_valid)  # Still valid (no errors)
        self.assertTrue(res.has_warnings)
        self.assertTrue(any('duplicate parameter name' in w.message.lower() for w in res.warnings))

    def test_group_operations(self):
        """Test add, rename, and delete group."""
        model = sp_file_logic.read_sp_file(self.new_file)

        # Add group
        g3 = sp_file_logic.add_group(model, 'Electrical')
        self.assertEqual(g3['id'], 3)
        self.assertEqual(g3['name'], 'Electrical')
        self.assertEqual(len(model['groups']), 3)

        # Rename group
        renamed = sp_file_logic.rename_group(model, 3, 'Bainona Electrical')
        self.assertEqual(renamed['name'], 'Bainona Electrical')

        # Cannot delete group with parameters
        with self.assertRaises(ValueError):
            sp_file_logic.delete_group(model, 1)

        # Can delete empty group
        ok = sp_file_logic.delete_group(model, 3)
        self.assertTrue(ok)
        self.assertEqual(len(model['groups']), 2)

    def test_parameter_operations(self):
        """Test add, duplicate, edit, delete, and move parameters."""
        model = sp_file_logic.read_sp_file(self.new_file)
        initial_count = len(model['params'])

        # Add parameter
        new_p = sp_file_logic.add_parameter(
            model, 'Ceiling Height', datatype='LENGTH', group_id=1, description='Test'
        )
        self.assertEqual(len(model['params']), initial_count + 1)
        self.assertTrue(sp_file_logic.is_valid_guid(new_p['guid']))
        self.assertEqual(new_p['name'], 'Ceiling Height')

        # Duplicate parameter (should append ' copy')
        dup_p = sp_file_logic.duplicate_parameter(model, new_p['guid'])
        self.assertEqual(dup_p['name'], 'Ceiling Height copy')
        self.assertNotEqual(dup_p['guid'], new_p['guid'])
        self.assertTrue(sp_file_logic.is_valid_guid(dup_p['guid']))

        # Duplicate again (should append ' copy 2')
        dup_p2 = sp_file_logic.duplicate_parameter(model, new_p['guid'])
        self.assertEqual(dup_p2['name'], 'Ceiling Height copy 2')

        # Move parameters
        moved = sp_file_logic.move_params_to_group(model, [dup_p['guid'], dup_p2['guid']], 2)
        self.assertEqual(moved, 2)
        self.assertEqual(dup_p['group_id'], 2)
        self.assertEqual(dup_p2['group_id'], 2)

        # Edit parameter
        edited = sp_file_logic.edit_parameter(model, new_p['guid'], description='Updated desc', visible=0)
        self.assertEqual(edited['description'], 'Updated desc')
        self.assertEqual(edited['visible'], 0)

        # Delete parameter
        deleted = sp_file_logic.delete_parameter(model, dup_p2['guid'])
        self.assertTrue(deleted)
        self.assertFalse(any(p['guid'] == dup_p2['guid'] for p in model['params']))

    def test_find_replace_names(self):
        """Test literal find and replace in parameter names with preview."""
        model = sp_file_logic.read_sp_file(self.new_file)

        # Preview only (case insensitive)
        preview = sp_file_logic.find_replace_names(
            model, 'opening', 'Void', match_case=False, preview_only=True
        )
        self.assertEqual(len(preview), 2)
        self.assertEqual(preview[0]['new_name'], 'Void Width')
        self.assertEqual(preview[1]['new_name'], 'Void Height')
        # Model unchanged
        self.assertEqual(model['params'][0]['name'], 'Opening Width')

        # Apply replacement
        applied = sp_file_logic.find_replace_names(
            model, 'opening', 'Void', match_case=False, preview_only=False
        )
        self.assertEqual(len(applied), 2)
        self.assertEqual(model['params'][0]['name'], 'Void Width')
        self.assertEqual(model['params'][1]['name'], 'Void Height')

        # Case-sensitive replace: 'void' won't match 'Void'
        nomatch = sp_file_logic.find_replace_names(
            model, 'void', 'Hole', match_case=True, preview_only=False
        )
        self.assertEqual(len(nomatch), 0)
        self.assertEqual(model['params'][0]['name'], 'Void Width')

    def test_atomic_save_and_backup_once(self):
        """Save must write atomically and copy backup once per session."""
        target_file = os.path.join(self.temp_dir, 'MySharedParams.txt')
        shutil.copy2(self.new_file, target_file)

        session_state = set()
        model = sp_file_logic.read_sp_file(target_file)
        sp_file_logic.add_parameter(model, 'Extra Param', group_id=1)

        # First save: should create a .bak-<timestamp>.txt
        res1 = sp_file_logic.save_sp_file(target_file, model, session_state=session_state)
        self.assertIsNotNone(res1['backup_path'])
        self.assertTrue(os.path.isfile(res1['backup_path']))
        self.assertTrue('.bak-' in res1['backup_path'])

        # Verify backup contains original content (before adding 'Extra Param')
        bak_model = sp_file_logic.read_sp_file(res1['backup_path'])
        self.assertFalse(any(p['name'] == 'Extra Param' for p in bak_model['params']))

        # Verify saved target contains 'Extra Param'
        saved_model = sp_file_logic.read_sp_file(target_file)
        self.assertTrue(any(p['name'] == 'Extra Param' for p in saved_model['params']))

        # Second save in same session: must NOT create another backup
        sp_file_logic.add_parameter(model, 'Another Param', group_id=1)
        res2 = sp_file_logic.save_sp_file(target_file, model, session_state=session_state)
        self.assertIsNone(res2['backup_path'])


if __name__ == '__main__':
    unittest.main()
