# -*- coding: utf-8 -*-
"""Unit tests for IFC GlobalId <-> GUID/UUID conversion and validation."""

import os
import sys
import unittest
import uuid

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from bainona.ifc_guid import (
    guid_to_ifc,
    ifc_to_guid,
    is_valid_ifc_guid,
    compress,
    expand,
    validate_global_id,
)


class TestIfcGuid(unittest.TestCase):
    """Test buildingSMART IFC GlobalId encoding and decoding."""

    # Published / known pairs from buildingSMART / IfcOpenShell documentation:
    KNOWN_PAIRS = [
        # Zero UUID:
        ('00000000-0000-0000-0000-000000000000', '0000000000000000000000'),
        # Max UUID (all bits 1):
        ('ffffffff-ffff-ffff-ffff-ffffffffffff', '3$$$$$$$$$$$$$$$$$$$$$'),
        # buildingSMART / IfcOpenShell standard pairs:
        ('284f6916-2911-419b-b9d9-2e86c0e5a883', '0eJsaMAH51cxdPBeR0vQY3'),
        ('4a205d1c-e7e8-466d-9226-ccbf5a476ce1', '1A85qSv_X6RP8cpBzQHspX'),
        ('e996f866-e827-4a00-b6f7-43cfa138138b', '3fblXcw2TA0BRtGy_XE1EB'),
        ('01234567-89ab-cdef-0123-456789abcdef', '018qLdYQlDxm4ZHMU9gytl'),
    ]

    def test_known_pairs_encode(self):
        """Standard known pairs encode correctly from UUID to IFC GlobalId."""
        for u, expected_ifc in self.KNOWN_PAIRS:
            actual = guid_to_ifc(u)
            self.assertEqual(actual, expected_ifc,
                             "Encode failed for {0}: expected {1}, got {2}".format(u, expected_ifc, actual))
            # Test alias
            self.assertEqual(compress(u), expected_ifc)

    def test_known_pairs_decode(self):
        """Standard known pairs decode correctly from IFC GlobalId to UUID."""
        for expected_uuid, ifc_str in self.KNOWN_PAIRS:
            actual = ifc_to_guid(ifc_str)
            self.assertEqual(actual, expected_uuid,
                             "Decode failed for {0}: expected {1}, got {2}".format(ifc_str, expected_uuid, actual))
            # Test alias
            self.assertEqual(expand(ifc_str), expected_uuid)
            # Test non-hyphenated output
            self.assertEqual(ifc_to_guid(ifc_str, hyphenated=False), expected_uuid.replace('-', ''))

    def test_uuid_formats_accepted(self):
        """guid_to_ifc accepts uppercase, braces, plain hex, and uuid.UUID objects."""
        target_ifc = '0eJsaMAH51cxdPBeR0vQY3'
        raw_uuid = '284f6916-2911-419b-b9d9-2e86c0e5a883'
        # Uppercase
        self.assertEqual(guid_to_ifc(raw_uuid.upper()), target_ifc)
        # Braces
        self.assertEqual(guid_to_ifc('{' + raw_uuid + '}'), target_ifc)
        # No hyphens
        self.assertEqual(guid_to_ifc(raw_uuid.replace('-', '')), target_ifc)
        # uuid.UUID instance
        self.assertEqual(guid_to_ifc(uuid.UUID(raw_uuid)), target_ifc)

    def test_roundtrip_1000_random_uuids(self):
        """Round-trip 1000 random UUIDs through guid_to_ifc and ifc_to_guid."""
        for _ in range(1000):
            orig_uuid = str(uuid.uuid4())
            ifc_gid = guid_to_ifc(orig_uuid)
            self.assertEqual(len(ifc_gid), 22)
            self.assertTrue(is_valid_ifc_guid(ifc_gid))
            restored = ifc_to_guid(ifc_gid)
            self.assertEqual(restored, orig_uuid)

    def test_is_valid_ifc_guid(self):
        """Validation logic accepts valid IFC GlobalIds and rejects invalid ones."""
        for _, valid_gid in self.KNOWN_PAIRS:
            self.assertTrue(is_valid_ifc_guid(valid_gid))
            self.assertTrue(validate_global_id(valid_gid))

        # Too short / too long
        self.assertFalse(is_valid_ifc_guid('000000000000000000000'))   # 21 chars
        self.assertFalse(is_valid_ifc_guid('00000000000000000000000')) # 23 chars
        self.assertFalse(is_valid_ifc_guid(''))

        # Non-string types
        self.assertFalse(is_valid_ifc_guid(None))
        self.assertFalse(is_valid_ifc_guid(12345))
        self.assertFalse(is_valid_ifc_guid(['0000000000000000000000']))

        # Invalid characters
        self.assertFalse(is_valid_ifc_guid('000000000000000000000-'))
        self.assertFalse(is_valid_ifc_guid('000000000000000000000@'))
        self.assertFalse(is_valid_ifc_guid('000000000000000000000+'))

        # Invalid leading character (must be [0-3] since top 2 bits cannot exceed 3)
        self.assertFalse(is_valid_ifc_guid('4' + '0' * 21))
        self.assertFalse(is_valid_ifc_guid('A' + '0' * 21))
        self.assertFalse(is_valid_ifc_guid('_' + '0' * 21))
        self.assertFalse(is_valid_ifc_guid('$' + '0' * 21))

    def test_invalid_input_exceptions(self):
        """Invalid GUID or IFC inputs raise ValueError."""
        with self.assertRaises(ValueError):
            guid_to_ifc('not-a-guid')
        with self.assertRaises(ValueError):
            guid_to_ifc(None)
        with self.assertRaises(ValueError):
            guid_to_ifc('12345')

        with self.assertRaises(ValueError):
            ifc_to_guid('invalid_ifc_guid')
        with self.assertRaises(ValueError):
            ifc_to_guid('4' + '0' * 21)
        with self.assertRaises(ValueError):
            ifc_to_guid(None)


if __name__ == '__main__':
    unittest.main()
