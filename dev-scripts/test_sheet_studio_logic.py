#!/usr/bin/env python3
"""Sheet Studio pure display/state contracts. No Revit, WPF or packages.

Until 1.77.0 this file also ran the old button's window handlers (ss_window.py) and
its saved-state format (normalise_state). That button is archived; only tests of
lib/bainona code stay here.
"""
import json
import importlib.util
import os
import sys
import tempfile
import unittest
import io
from unittest import mock
from types import ModuleType, SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona import sheet_studio_logic as L


def row(eid, number='A-101', name='Floor plan', group='Architecture', revision='C01'):
    return {'id': eid, 'number': number, 'name': name, 'title_block': 'A1',
            'current_revision': revision, 'params': {'group': group, 'author': 'Omar'}}


class DisplayTests(unittest.TestCase):
    def test_count_labels_for_zero_one_many_and_irregular_plural(self):
        self.assertEqual(L.counted(0, 'sheet'), '0 sheets')
        self.assertEqual(L.counted(1, 'sheet'), '1 sheet')
        self.assertEqual(L.counted(2, 'edit'), '2 edits')
        self.assertEqual(L.counted(1, 'staged edit') + ' applied', '1 staged edit applied')
        self.assertEqual(L.counted(3, 'entry', 'entries'), '3 entries')

    def test_delete_candidates_are_unique_and_exclude_other_sheet_placements(self):
        shared = {'id': 20, 'kind': 'Schedule', 'sheet_ids': [1, 3]}
        legend = {'id': 21, 'kind': 'View', 'sheet_ids': [1, 2]}
        rows = [{'id': 1, 'placed_contents': [shared, legend]},
                {'id': 2, 'placed_contents': [legend, {'id': 22, 'sheet_ids': [2]}]}]
        self.assertEqual([r['id'] for r in L.unplaced_delete_candidates(rows)], [21, 22])

    def test_delete_candidates_fail_closed_on_missing_or_disagreeing_placement_evidence(self):
        rows = [{'id': 1, 'placed_contents': ['unknown', {'id': 20}, {'id': 21, 'sheet_ids': [1]}]},
                {'id': 2, 'placed_contents': [{'id': 21, 'sheet_ids': [1, 9]}, {'id': 22, 'sheet_ids': []}]}]
        self.assertEqual(L.unplaced_delete_candidates(rows), [])

    def test_natural_numbers_and_case(self):
        values = ['A-1001', 'A-101', 'A-11', 'a-2']
        self.assertEqual(sorted(values, key=L.natural_sort_key), ['a-2', 'A-11', 'A-101', 'A-1001'])
        self.assertEqual(L.natural_sort_key(None), L.natural_sort_key(''))

    def test_iso_all_sizes_both_orientations(self):
        for name, w, h in [('A0', 841, 1189), ('A1', 594, 841), ('A2', 420, 594), ('A3', 297, 420), ('A4', 210, 297)]:
            self.assertEqual(L.paper_size_label(w, h), name+' Portrait')
            self.assertEqual(L.paper_size_label(h, w), name+' Landscape')

    def test_custom_and_invalid_sizes(self):
        self.assertEqual(L.paper_size_label(843, 1190), 'A0 Portrait')
        self.assertEqual(L.paper_size_label(900, 1200), '900 x 1200 mm')
        for w, h in [(0, 10), (-1, 10), (float('nan'), 10), (10, float('inf'))]:
            self.assertEqual(L.paper_size_label(w, h), '—')

    def test_search_only_shown_parameters_and_all_terms(self):
        r = row(1)
        self.assertTrue(L.search_matches(r, 'a-101 FLOOR'))
        self.assertFalse(L.search_matches(r, 'Omar'))
        self.assertTrue(L.search_matches(r, 'OMAR floor', ['author']))
        self.assertFalse(L.search_matches(r, 'Omar ceiling', ['author']))
        self.assertTrue(L.search_matches(r, '  '))

    def test_unicode_search(self):
        self.assertTrue(L.search_matches(row(1, name='مخطط'), 'مخطط'))

    def test_or_within_and_across_groups(self):
        filters = {'sets': ['Issue', 'Tender'], 'group': ['Architecture', 'Structure'], 'revision': ['C01']}
        sets = {'Issue': {1}, 'Tender': {2}}
        self.assertTrue(L.filter_matches(row(1), filters, sets, 'group'))
        self.assertTrue(L.filter_matches(row(2, group='Structure'), filters, sets, 'group'))
        self.assertFalse(L.filter_matches(row(3), filters, sets, 'group'))
        self.assertFalse(L.filter_matches(row(1, group='MEP'), filters, sets, 'group'))
        self.assertFalse(L.filter_matches(row(1, revision='C02'), filters, sets, 'group'))

    def test_collection_duplicate_numbers_keep_separate_identity(self):
        a, b = row(100), row(200)
        self.assertEqual(a['number'], b['number'])
        self.assertTrue(L.filter_matches(a, {'sets': ['Set']}, {'Set': {100}}, 'group'))
        self.assertFalse(L.filter_matches(b, {'sets': ['Set']}, {'Set': {100}}, 'group'))
        a['collection'] = 'Tower A'
        self.assertTrue(L.filter_matches(a, {'group': ['Tower A']}, {}, 'collection'))

    def test_empty_values_and_unfiltered_rows(self):
        self.assertTrue(L.filter_matches(row(1), {}, {}, 'group'))
        self.assertTrue(L.filter_matches(row(1), {'revision': []}, {}, 'group'))
        self.assertTrue(L.filter_matches(row(1, revision=''), {'revision': ['(None)']}, {}, 'group'))
        self.assertFalse(L.filter_matches(row(1), {'sets': ['Deleted']}, {}, 'group'))


class RoundTwoLogicTests(unittest.TestCase):
    def test_hidden_characters_are_visible_without_changing_identity(self):
        raw = 'A-001\u001f'
        self.assertEqual(L.visible_text(raw), 'A-001␟')
        self.assertEqual(L.visible_text('A_001'), 'A_001')
        for value in ('​', '‮', '⁦', '﻿', '͏'):
            self.assertTrue(L.hidden_characters(value))
            self.assertIn('U+', L.visible_text(value))
        self.assertIn('U+001F', L.hidden_character_tip(raw))
        item = row(1)
        item['number'] = raw
        self.assertTrue(L.filter_matches(item, {'checks': ['hidden']}, {}, 'group'))
        self.assertFalse(L.filter_matches(row(2), {'checks': ['hidden']}, {}, 'group'))
        self.assertEqual(item['number'], raw)

    def test_geometry_fits_small_work_area_and_clamps_restored_titlebar(self):
        default = {'width': 1500, 'height': 880, 'left': 0, 'top': 0}
        for area in ((0, 0, 1536, 816), (1920, 0, 3200, 720)):
            g = L.fit_geometry(default, area)
            self.assertGreaterEqual(g['top'], 0)
            self.assertLessEqual(g['left']+g['width'], area[2])
            self.assertLessEqual(g['top']+g['height'], area[3])
            restored = dict(default, left=-5000, top=-32)
            g = L.fit_geometry(restored, area, True)
            self.assertGreaterEqual(g['left'], area[0])
            self.assertGreaterEqual(g['top'], 0)
            self.assertLessEqual(g['top']+g['height'], area[3])

    def test_range_uses_visible_order_and_handles_a_filtered_anchor(self):
        self.assertEqual(L.tick_range([9, 2, 7, 5], 7, 9), [9, 2, 7])
        self.assertEqual(L.tick_range([9, 2, 7, 5], 10, 5), [5])

    def test_range_ticks_filtered_sorted_order(self):
        # Sorted + filtered view: 3 and 8 are hidden, order is not numeric.
        visible = [9, 2, 7, 5, 1]
        self.assertEqual(L.range_ticks(visible, 9, 7, True), [9, 2, 7])      # anchor above
        self.assertEqual(L.range_ticks(visible, 1, 2, True), [2, 7, 5, 1])   # anchor below
        self.assertEqual(L.range_ticks(visible, 3, 5, True), [5])            # anchor filtered out
        self.assertEqual(L.range_ticks(visible, None, 5, True), [5])
        self.assertEqual(L.range_ticks(visible, 9, 5, False), [5])           # no shift
        self.assertEqual(L.range_ticks(visible, 9, 1, True, blocked=[2, 5]), [9, 7, 1])
        self.assertEqual(L.range_ticks(visible, 9, 2, True, blocked=[2]), [9, 2])  # clicked kept
        self.assertEqual(L.range_ticks(visible, 9, 7, True, blocked=[9]), [2, 7])  # anchor may be blocked
        self.assertEqual(L.range_ticks([4, 4, 6], 4, 6, True), [4, 4, 6])    # duplicates fine
        self.assertEqual(L.range_ticks([], 1, 2, True), [2])
        self.assertEqual(visible, [9, 2, 7, 5, 1])                           # input untouched


class StateTests(unittest.TestCase):
    """Preference files (load_json / save_json), used by the new button's window memory."""

    def test_missing_corrupt_preferences_and_file_roundtrip(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, 'sub', 'state.json')
            self.assertIsNone(L.load_json(path))
            state = {'search': 'مخطط', 'columns': {'Number': 90}}
            self.assertEqual(L.save_json(path, state), '')
            self.assertEqual(L.load_json(path), state)
            with open(path, 'w') as stream:
                stream.write('{invalid')
            self.assertEqual(L.load_json(path, {}), {})

    def test_latin1_text_is_written_as_utf8_not_ascii_escapes(self):
        # IronPython's ensure_ascii=True encoder fails on "·" (seen live when closing
        # Sheet Studio after an export with AutoCAD clean-up notes). Keep UTF-8 output.
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, 'state.json')
            value = {'reason': 'Exported · AutoCAD clean-up', 'unit': 'Area m²'}
            self.assertEqual(L.save_json(path, value), '')
            with io.open(path, encoding='utf-8') as stream:
                raw = stream.read()
            self.assertIn('·', raw)
            self.assertNotIn('\\u00b7', raw)
            self.assertEqual(L.load_json(path), value)

    def test_save_failure_is_visible_and_preserves_previous_on_serialize_error(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, 'state.json')
            L.save_json(path, {'okay': True})
            self.assertTrue(L.save_json(path, {'bad': object()}))
            self.assertEqual(L.load_json(path), {'okay': True})
            self.assertTrue(L.save_json(root, {}))

    def test_failed_atomic_replace_keeps_previous_file(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, 'state.json')
            L.save_json(path, {'old': True})
            with mock.patch.object(L.os, 'replace', side_effect=OSError('locked')):
                self.assertTrue(L.save_json(path, {'new': True}))
            self.assertEqual(L.load_json(path), {'old': True})
            self.assertEqual(os.listdir(root), ['state.json'])

    def test_json_round_trip_of_a_detached_value(self):
        value = {'tab': 2, 'filters': {'sets': ['Issued']}}
        self.assertEqual(json.loads(json.dumps(value)), value)


class CollectorTests(unittest.TestCase):
    """Exercise the real adapter against a minimal read-only Revit boundary.

    This verifies identity, bulk collection and revision fallbacks; it does not
    claim to prove CLR overloads or API availability in an installed Revit.
    """
    def test_snapshot_bulk_maps_definitions_and_revision_membership(self):
        class Id:
            def __init__(self, value):
                self.Value = value

        class InvalidOperation(Exception):
            pass

        class Param:
            def __init__(self, pid, value, name='Discipline', shared=False):
                self.Id, self.value = Id(pid), value
                self.Definition = NS(Name=name)
                self.IsShared, self.IsReadOnly = shared, shared
                self.GUID = 'shared-guid'
                self.StorageType = 'String'

            def AsDouble(self):
                return self.value / 304.8

            def AsInteger(self):
                return int(self.value)

        class Sheet:
            def __init__(self, sid, collection, additional):
                self.Id, self.UniqueId = Id(sid), 'uid-'+str(sid)
                self.SheetNumber, self.Name = 'A-101', 'Plan'
                self.SheetCollectionId = Id(collection)
                self.IsPlaceholder = False
                self.Parameters = [Param(10, 'Architecture'), Param(99, 'Team A', name='Team', shared=True),
                                   Param(-50, '2026-11-15', name='Sheet Issue Date'),
                                   Param(-100, 'A-101', name='Sheet Number')]
                self.additional = additional

            def get_Parameter(self, bip):
                if isinstance(bip, str) and bip == 'shared-guid':
                    return self.Parameters[1]
                if hasattr(bip, 'Name'):
                    return next(p for p in self.Parameters if p.Definition.Name == bip.Name)
                if bip == -50:
                    return self.Parameters[2]
                if bip == -100:
                    return self.Parameters[3]
                if bip == -101:
                    return Param(-101, self.Name, name='Sheet Name')
                return Param(-20, 1 if bip == -3 else 'OA')

            def GetCurrentRevision(self):
                return Id(5)

            def GetRevisionNumberOnSheet(self, rid):
                return '01'

            def GetAdditionalRevisionIds(self):
                return [Id(v) for v in self.additional]

            def GetAllRevisionIds(self):
                return [Id(5)]

            def GetAllPlacedViews(self):
                return NS(Count=2)

        class Revision:
            SequenceNumber, RevisionDate, Description, Issued = 1, '2026-11-15', 'Issue', True
            IssuedTo, IssuedBy = 'Client', None  # None: Revit gives no text, the row says ''

            def __init__(self):
                self.Id = Id(5)

            @property
            def RevisionNumber(self):
                raise InvalidOperation('per sheet')

        class TitleBlock:
            def __init__(self):
                self.OwnerViewId, self.Id = Id(101), Id(701)

            def GetTypeId(self):
                return Id(70)

            def get_Parameter(self, bip):
                return Param(-30, 841 if bip == -1 else 594)

        class Schedule:
            def __init__(self, owner, revision=False):
                self.OwnerViewId, self.IsTitleblockRevisionSchedule = Id(owner), revision
                self.ScheduleId = Id(401 if revision else 400)

        class Viewport:
            def __init__(self, sheet_id, view_id):
                self.SheetId, self.ViewId = Id(sheet_id), Id(view_id)

        class Symbol:
            def __init__(self):
                self.Id, self.FamilyName, self.Name = Id(70), 'Office', 'A1'

        class Collection:
            def __init__(self, cid, name):
                self.Id, self.Name = Id(cid), name

        class SavedSet:
            Name = 'Issue'
            Views = [Sheet(101, 10, [])]

        data = {Sheet: [Sheet(101, 10, []), Sheet(202, 20, [5])], Revision: [Revision()],
                TitleBlock: [TitleBlock()], Schedule: [Schedule(101), Schedule(101, True)],
                Viewport: [Viewport(101, 900), Viewport(202, 900),
                           Viewport(101, 901), Viewport(202, 902)], Symbol: [Symbol()],
                Collection: [Collection(10, 'Tower A'), Collection(20, 'Tower B')], SavedSet: [SavedSet()]}
        calls = []

        class Collector:
            def __init__(self, doc):
                pass

            def OfClass(self, cls):
                calls.append(cls)
                self.rows = data[cls]
                return self

            def OfCategory(self, category):
                return self

            def WhereElementIsNotElementType(self):
                self.OfClass(TitleBlock)
                return self

            def WhereElementIsElementType(self):
                self.OfClass(Symbol)
                return self

            def __iter__(self):
                return iter(self.rows)

        db = ModuleType('Autodesk.Revit.DB')
        db.ViewSheet, db.Revision, db.ScheduleSheetInstance = Sheet, Revision, Schedule
        db.Viewport = Viewport
        db.SheetCollection, db.ViewSheetSet, db.FilteredElementCollector = Collection, SavedSet, Collector
        db.BuiltInCategory = NS(OST_TitleBlocks='titleblocks')
        bips = ('SHEET_WIDTH', 'SHEET_HEIGHT', 'SHEET_SCHEDULED', 'SHEET_DRAWN_BY', 'SHEET_CHECKED_BY', 'SHEET_APPROVED_BY', 'SHEET_DESIGNED_BY', 'SHEET_ISSUE_DATE')
        db.BuiltInParameter = NS(**dict((key, -index-1) for index, key in enumerate(bips)))
        db.BuiltInParameter.SHEET_ISSUE_DATE = -50
        db.BuiltInParameter.SHEET_NUMBER, db.BuiltInParameter.SHEET_NAME = -100, -101
        # Capability checking is on the class, as for CLR properties.
        Sheet.SheetCollectionId = None
        revit = ModuleType('Autodesk.Revit')
        revit.DB = db
        exceptions = ModuleType('Autodesk.Revit.Exceptions')
        exceptions.InvalidOperationException = InvalidOperation
        csv = ModuleType('bec_sheet_csv')
        formatted = []
        def format_value(p):
            if p:
                formatted.append(p.Id.Value)
            return str(p.value) if p else ''
        csv.param_value_string = format_value
        system = ModuleType('System')
        system.Guid = lambda value: value
        system.Enum = NS(ToObject=lambda kind, value: value)
        modules = {'Autodesk': ModuleType('Autodesk'), 'Autodesk.Revit': revit,
                   'Autodesk.Revit.DB': db, 'Autodesk.Revit.Exceptions': exceptions, 'bec_sheet_csv': csv,
                   'System': system}
        path = os.path.join(ROOT, 'Bainona-EG.extension', 'lib', 'bainona', 'sheet_data.py')
        spec = importlib.util.spec_from_file_location('sheet_data_offline_fixture', path)
        adapter = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, modules):
            spec.loader.exec_module(adapter)
            elements = {sheet.Id.Value: sheet for sheet in data[Sheet]}
            elements.update({70: data[Symbol][0],
                             10: NS(GetDefinition=lambda: NS(Name='Discipline')),
                             400: NS(Name='Schedule'), 900: NS(Name='Shared legend'),
                             901: NS(Name='Plan 1'), 902: NS(Name='Plan 2')})
            doc = NS(Title='Test', PathName='model.rvt',
                     GetElement=lambda eid: elements.get(eid.Value))
            with mock.patch('bainona.ids.make_id', side_effect=Id):
                result = adapter.collect_snapshot(doc)
                self.assertEqual(formatted.count(10), 2)
                self.assertNotIn(99, formatted)
                self.assertNotIn(-50, formatted)
                self.assertNotIn(-100, formatted)
                chosen = adapter.collect_snapshot(doc, ['guid:shared-guid', 'builtin:-50'])
                self.assertEqual(chosen['rows'][0]['params']['guid:shared-guid'], 'Team A')
                self.assertEqual(chosen['rows'][0]['params']['builtin:-50'], '2026-11-15')
                self.assertNotIn('builtin:-100', [p['key'] for p in chosen['parameters']])
                self.assertTrue(all(p['group'] in ('Project parameters', 'Revit parameters') for p in chosen['parameters']))
                values = adapter.load_parameter_values(doc, [101, 202], ['guid:shared-guid', 'builtin:-50'])
                self.assertEqual(values, {101: {'guid:shared-guid': 'Team A', 'builtin:-50': '2026-11-15'},
                                          202: {'guid:shared-guid': 'Team A', 'builtin:-50': '2026-11-15'}})
        self.assertEqual(len(result['rows']), 2)
        self.assertEqual([r['number'] for r in result['rows']], ['A-101', 'A-101'])
        a, b = result['rows']
        self.assertEqual((a['id'], b['id']), (101, 202))
        self.assertEqual((a['collection'], b['collection']), ('Tower A', 'Tower B'))
        self.assertEqual((a['collection_id'], b['collection_id']), (10, 20))
        self.assertEqual(result['edit_keys'], {'number': 'builtin:-100', 'name': 'builtin:-101',
                                               'title_block': 'title_block_type'})
        self.assertEqual(result['title_block_types'], [{'id': 70, 'label': 'Office : A1'}])
        self.assertEqual(a['title_blocks'][0]['id'], 701)
        self.assertEqual(a['title_blocks'][0]['type_id'], 70)
        legend = next(item for item in a['placed_contents'] if item['id'] == 900)
        self.assertEqual(legend['sheet_ids'], [101, 202])
        schedule = next(item for item in a['placed_contents'] if item['id'] == 400)
        self.assertEqual(schedule['kind'], 'Schedule')
        self.assertEqual(schedule['sheet_ids'], [101])
        self.assertEqual(a['size'], 'A1 Landscape')
        self.assertEqual(a['schedules'], 1)
        self.assertEqual(a['views'], 2)
        self.assertEqual(a['cloud_revisions'], [5])
        self.assertEqual(b['cloud_revisions'], [])
        self.assertEqual(a['current_revision'], '01')
        self.assertEqual(result['revisions'][0]['number'], 'Seq 1')
        self.assertEqual(result['revisions'][0]['issued_to'], 'Client')
        self.assertEqual(result['revisions'][0]['issued_by'], '')
        self.assertEqual(result['sets'], {'Issue': {101}})
        self.assertEqual(a['params']['parameter:10'], 'Architecture')
        self.assertNotIn('guid:shared-guid', a['params'])
        self.assertEqual(len(set(p['label'] for p in result['parameters'])), 3)
        self.assertTrue(any(p['readonly'] for p in result['parameters']))
        self.assertEqual(calls.count(TitleBlock), 2)
        self.assertEqual(calls.count(Symbol), 2)
        self.assertEqual(calls.count(Viewport), 2)
        self.assertEqual(calls.count(Schedule), 2)
        self.assertEqual(calls.count(Sheet), 2)
        self.assertGreaterEqual(result['timings']['total_ms'], 0)
        # Older APIs expose neither the class nor the property.
        del db.SheetCollection
        del Sheet.SheetCollectionId
        with mock.patch.dict(sys.modules, modules):
            with mock.patch('bainona.ids.make_id', side_effect=Id):
                older = adapter.collect_snapshot(doc)
        self.assertFalse(older['has_collections'])
        self.assertEqual([r['collection'] for r in older['rows']], ['', ''])


if __name__ == '__main__':
    unittest.main()
