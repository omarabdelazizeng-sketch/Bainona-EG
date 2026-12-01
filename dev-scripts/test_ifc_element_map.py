# -*- coding: utf-8 -*-
"""Unit tests for IFC element mapping and failure matching."""

import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

import bainona.ifc_element_map as iem
from bainona.ifc_guid import guid_to_ifc


class MockId(object):
    def __init__(self, val):
        self.IntegerValue = val
        self.val = val

    def __int__(self):
        return self.val


class MockParameter(object):
    def __init__(self, val):
        self._val = val

    @property
    def HasValue(self):
        return bool(self._val)

    def AsString(self):
        return self._val


class MockElement(object):
    def __init__(self, eid, ifc_guid_param=None):
        self.Id = MockId(eid)
        self._param = MockParameter(ifc_guid_param) if ifc_guid_param else None

    def get_Parameter(self, b_param):
        return self._param


class MockCollector(list):
    def WhereElementIsNotElementType(self):
        return self


class MockExportUtils(object):
    @staticmethod
    def GetExportId(doc, elem_id):
        # Deterministic export guid based on elem_id
        val = int(elem_id)
        return '00000000-0000-0000-0000-{0:012x}'.format(val)


class TestIfcElementMap(unittest.TestCase):
    """Test IFC GlobalId -> Revit element mapping logic."""

    def test_match_ids_failures(self):
        """match_ids_failures correctly annotates failures with Revit element ids and counts."""
        elem_map = {
            '0eJsaMAH51cxdPBeR0vQY3': 101,
            '1A85qSv_X6RP8cpBzQHspX': 102,
        }
        failures = [
            {
                'specification': 'Wall Fire Rating',
                'facet': 'Property Pset_WallCommon.FireRating',
                'expected': '2HR',
                'actual': 'Missing',
                'global_id': '0eJsaMAH51cxdPBeR0vQY3',
                'step_id': '#12',
                'entity_type': 'IfcWall',
            },
            {
                'specification': 'Wall Fire Rating',
                'facet': 'Property Pset_WallCommon.FireRating',
                'expected': '2HR',
                'actual': '1HR',
                'global_id': '3fblXcw2TA0BRtGy_XE1EB',  # Not in map
                'step_id': '#15',
                'entity_type': 'IfcWall',
            },
        ]

        annotated, found, not_found = iem.match_ids_failures(failures, elem_map)
        self.assertEqual(found, 1)
        self.assertEqual(not_found, 1)
        self.assertEqual(len(annotated), 2)

        # First item (found)
        self.assertTrue(annotated[0]['is_found'])
        self.assertEqual(annotated[0]['element_id'], 101)
        self.assertEqual(annotated[0]['element_display'], 'Yes (Id: 101)')
        self.assertTrue(annotated[0]['is_selected'])

        # Second item (not found)
        self.assertFalse(annotated[1]['is_found'])
        self.assertIsNone(annotated[1]['element_id'])
        self.assertEqual(annotated[1]['element_display'], 'No (not found)')
        self.assertFalse(annotated[1]['is_selected'])

    def test_build_ifc_element_map_mock(self):
        """build_ifc_element_map handles primary param and secondary ExportUtils."""
        # Setup mocks in module
        orig_collector = iem.FilteredElementCollector
        orig_export_utils = iem.ExportUtils
        orig_bip = iem.BuiltInParameter

        try:
            stored_gid = '0eJsaMAH51cxdPBeR0vQY3'
            elem1 = MockElement(201, ifc_guid_param=stored_gid)
            elem2 = MockElement(202, ifc_guid_param=None)  # Uses ExportUtils

            iem.FilteredElementCollector = lambda doc: MockCollector([elem1, elem2])
            iem.ExportUtils = MockExportUtils
            iem.BuiltInParameter = type('BIP', (), {'IFC_GUID': 1})()

            mock_doc = object()
            res = iem.build_ifc_element_map(mock_doc)

            # elem1 matched via stored IFC_GUID parameter
            self.assertEqual(res.get(stored_gid), 201)

            # elem2 matched via ExportUtils
            expected_gid2 = guid_to_ifc('00000000-0000-0000-0000-{0:012x}'.format(202))
            self.assertEqual(res.get(expected_gid2), 202)

        finally:
            iem.FilteredElementCollector = orig_collector
            iem.ExportUtils = orig_export_utils
            iem.BuiltInParameter = orig_bip


if __name__ == '__main__':
    unittest.main()
