# -*- coding: utf-8 -*-
"""Detached Room Views regression tests; run with CPython, no Revit required."""
import math
import os
import sys
import unittest
import importlib.util
import types
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'Bainona-EG.extension', 'lib'))
from bainona import room_views_logic as rv


class RoomViewsTests(unittest.TestCase):
    def setUp(self):
        self.room = {'id': 2 ** 40, 'number': '001', 'name': u'غرفة', 'level': 'L01'}
        self.edges = [[(0, 0), (20, 0)], [(20, 0), (20, 10)],
                      [(20, 10), (0, 10)], [(0, 10), (0, 0)]]

    def test_tokens_unicode_zeros_counter_and_literals(self):
        self.assertEqual(rv.build_name('{Number}-{Name}-{Level}-{Dir}-{#}', self.room, 'N', 2),
                         u'001-غرفة-L01-N-3')
        self.assertEqual(rv.build_name('Literal', {}), 'Literal')
        self.assertEqual(rv.build_name('{Number}Plan', {}), 'Plan')
        for pattern in ('', '{Bad}', '{Number', '{}', 'Name:bad'):
            with self.assertRaises(ValueError):
                rv.build_name(pattern, self.room)

    def test_duplicate_suffix_case_insensitive_and_batch(self):
        self.assertEqual(rv.unique_name('Plan', ['PLAN', 'plan (2)', 'Plan (4)']), ('Plan (3)', True))
        settings = {'labels': 'Letters', 'directions': [0, 2]}
        for kind in rv.KINDS:
            settings[kind] = {'enabled': True, 'pattern': '{Number} {Dir} {#}'}
        rows = rv.preview_names([self.room], settings, ['001  1'])
        self.assertEqual(len(rows), 5)
        self.assertTrue(rows[0]['collision'])
        self.assertEqual([r['dir'] for r in rows], ['', 'A', 'C', 'Long', 'Short'])
        self.assertEqual(rows[-1]['name'], '001 Short 5')
        settings['labels'] = 'Numbers'
        self.assertEqual(rv.preview_names([self.room], settings)[1]['dir'], '1')

    def test_project_north_rotation_and_room_edge_winding(self):
        self.assertEqual(rv.elevation_directions([], 0)[0], (0, 1))
        d = rv.elevation_directions([], math.pi / 2)[0]
        self.assertAlmostEqual(d[0], -1)
        self.assertAlmostEqual(d[1], 0)
        a = rv.longest_edge_angle(self.edges)
        self.assertEqual(a, rv.longest_edge_angle([list(reversed(e)) for e in reversed(self.edges)]))
        diagonal = [[(0, 0), (10, 10)], [(10, 10), (8, 12)]]
        dirs = rv.elevation_directions(diagonal, 0, 'Longest edge')
        self.assertAlmostEqual(dirs[1][0], math.sqrt(0.5))
        for i, direction in enumerate(dirs):
            self.assertAlmostEqual(sum(v*v for v in direction), 1)
            self.assertAlmostEqual(sum(direction[j]*dirs[(i+1) % 4][j] for j in range(2)), 0)
        with self.assertRaises(ValueError):
            rv.elevation_directions([], 0, 'Longest edge')

    def test_mm_rectangle_and_invalid_input(self):
        self.assertEqual(rv.crop_box((1, 2, 3), (11, 12, 13), 304.8), ((0, 1, 3), (12, 13, 13)))
        for value in (None, '', 'abc', -1, 'nan', 'inf', True):
            with self.assertRaises(ValueError):
                rv.nonnegative_mm(value)
        with self.assertRaises(ValueError):
            rv.crop_box((0, 0, 0), (0, 2, 3), 0)

    def test_rotated_section_frame_and_depth(self):
        points = [(0, 0), (20, 0), (20, 10), (0, 10)]
        box = rv.section_box(points, (10, 5, 100), (1, 0), 100, 110, 304.8)
        self.assertEqual(box['min'], (-11, -1, 0))
        self.assertEqual(box['max'], (11, 11, 11))
        self.assertEqual(box['z'], (0, -1, 0))
        rotated = rv.section_box(points, (10, 5, 100), (1, 1), 100, 110, 0)
        self.assertAlmostEqual(rotated['max'][2], 30 / math.sqrt(2))
        with self.assertRaises(ValueError):
            rv.section_box(points, (0, 0, 0), (0, 0), 0, 3, 0)


class WriterTests(unittest.TestCase):
    """Exercise production room transaction orchestration using a fake document."""
    def _load_writer(self):
        fake_db = types.ModuleType('Autodesk.Revit.DB')
        fake_api = types.ModuleType('Autodesk.Revit')
        fake_api.DB = fake_db
        fake_window = types.ModuleType('rv_window')
        for name in ('OA_RoomViewsWindow', 'Choice', 'RoomRow'):
            setattr(fake_window, name, object)
        fake_utils = types.ModuleType('oa_utils')
        fake_utils.get_view_templates = fake_utils.get_all_levels = lambda doc: []
        modules = {'pyrevit': types.SimpleNamespace(script=object()), 'Autodesk': types.ModuleType('Autodesk'),
                   'Autodesk.Revit': fake_api, 'rv_window': fake_window, 'oa_utils': fake_utils}
        path = os.path.join(os.path.dirname(__file__), '..', 'Bainona-EG.extension', 'Bainona.tab',
                            'Views.panel', 'Column2.stack', 'Room Views.pushbutton', 'script.py')
        with patch.dict(sys.modules, modules):
            spec = importlib.util.spec_from_file_location('room_views_writer', path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        return module

    def _run(self, fail_room=False, fail_group=False, pending=False, fail_readback=False):
        writer = self._load_writer()
        from bainona.transactions import TransactionStatus, CommitFailed
        doc = types.SimpleNamespace(saved=[], GetElement=lambda key: key, Regenerate=lambda: None)
        transactions = []

        class Transaction(object):
            def __init__(self, document, name):
                self.doc, self.name = document, name
                self.status = TransactionStatus.Uninitialized
                transactions.append(self)

            def Start(self):
                self.before = list(self.doc.saved)
                self.status = TransactionStatus.Started

            def GetFailureHandlingOptions(self):
                return types.SimpleNamespace(SetForcedModalHandling=lambda value: None)

            def SetFailureHandlingOptions(self, value):
                return None

            def GetStatus(self):
                return self.status

            def Dispose(self):
                return None

        def commit(tx):
            if pending:
                tx.status = TransactionStatus.Pending
                raise CommitFailed(tx.name, tx.status)
            tx.status = TransactionStatus.Committed

        def assimilate(tx):
            if fail_group:
                raise ValueError('Group failed')
            tx.status = TransactionStatus.Committed

        def rollback(tx):
            if tx.status != TransactionStatus.Started:
                return False
            tx.doc.saved[:] = tx.before
            tx.status = TransactionStatus.RolledBack
            return True

        writer.DB.Transaction = writer.DB.TransactionGroup = Transaction
        writer.DB.TransactionStatus = TransactionStatus
        writer.commit, writer.assimilate, writer.safe_rollback = commit, assimilate, rollback
        writer.make_id = lambda key: key
        writer._room_phase_id = lambda room: 12
        writer._room_geometry = lambda room, document: {'room': room}
        writer._parent = lambda *args: None
        def read_back(*args):
            if fail_readback and transactions[0].status == TransactionStatus.Committed:
                raise ValueError('View not found after commit')
        writer._read_back = read_back
        writer._report_overrides = lambda *args: None

        def callout(document, parent, geo, request, settings, phase_id, problems):
            document.saved.append(geo['room'])
            if fail_room and geo['room'] == 2:
                raise ValueError('Bad room')
            return {'id': geo['room'], 'name': str(geo['room']), 'template': -1}

        writer._callout = callout
        output = types.SimpleNamespace(messages=[], tables=[])
        output.print_md = output.messages.append
        output.print_table = lambda **kw: output.tables.append(kw)
        output.linkify = str
        payload = {'settings': {'callout': {'enabled': True}, 'elevation': {'enabled': False}},
                   'phase_id': 12, 'rooms': [{'id': i, 'number': str(i), 'name': 'Room'} for i in (1, 2, 3)],
                   'names': [{'room_id': i, 'kind': 'callout'} for i in (1, 2, 3)]}
        writer._generate(doc, payload, output)
        return doc, output, transactions

    def test_bad_room_rolls_back_and_later_room_commits(self):
        doc, output, transactions = self._run(fail_room=True)
        self.assertEqual(doc.saved, [1, 3])
        self.assertEqual([row[1] for row in output.tables[0]['table_data']], ['1', '0', '1'])
        self.assertIn('2 views committed', output.messages[-1])

    def test_failed_group_never_reports_rolled_back_views_as_created(self):
        doc, output, transactions = self._run(fail_group=True)
        self.assertEqual(doc.saved, [])
        self.assertIn('0 views committed', output.messages[-1])

    def test_pending_stops_later_rooms_and_reports_unresolved(self):
        doc, output, transactions = self._run(pending=True)
        self.assertEqual(len(transactions), 2)  # group + first room only
        self.assertIn('Unresolved Pending', output.tables[0]['table_data'][0][2])
        self.assertIn('Not run', output.tables[0]['table_data'][1][2])
        self.assertIn('0 views committed', output.messages[-1])

    def test_post_commit_mismatch_is_never_counted_as_verified(self):
        doc, output, transactions = self._run(fail_readback=True)
        self.assertEqual(doc.saved, [1, 2, 3])
        self.assertIn('0 views committed and verified', output.messages[-1])
        self.assertIn('unverified view may remain', output.tables[0]['table_data'][0][2])


class _Type(object):
    def __init__(self, key, name, family, valid_hosts=None):
        self.key, self.type_name, self.family, self.valid_hosts = key, name, family, valid_hosts
        self.label = u'{0} ({1})'.format(name, family)


class CalloutDefaultTests(unittest.TestCase):
    def test_prefers_named_floor_plan_type_over_alphabetical_detail(self):
        types = [_Type(1, 'Annotation Detail', 'Detail', {9}), _Type(2, 'Area Plan', 'FloorPlan', {9}),
                 _Type(3, 'Enlarged Plan', 'FloorPlan', {9})]
        self.assertEqual(rv.default_callout_type(types, [9], [2]).key, 3)

    def test_falls_back_to_host_type_then_first_plan_then_detail(self):
        detail = _Type(1, 'Detail View', 'Detail', {9})
        plan_a, plan_b = _Type(2, 'A Plan', 'FloorPlan', {9}), _Type(3, 'Floor Plan', 'FloorPlan', {9})
        self.assertEqual(rv.default_callout_type([detail, plan_a, plan_b], [9], [3]).key, 3)
        self.assertEqual(rv.default_callout_type([detail, plan_a, plan_b], [9], []).key, 2)
        self.assertEqual(rv.default_callout_type([detail], [9]).key, 1)

    def test_skips_types_invalid_for_any_host(self):
        named_bad = _Type(1, 'Callout', 'FloorPlan', {9})
        plan_ok = _Type(2, 'Floor Plan', 'FloorPlan', {9, 10})
        self.assertEqual(rv.default_callout_type([named_bad, plan_ok], [9, 10]).key, 2)
        self.assertIsNone(rv.default_callout_type([named_bad], [10]))
        self.assertFalse(rv.callout_type_valid(named_bad, [10]))
        self.assertTrue(rv.callout_type_valid(named_bad, []))
        self.assertFalse(rv.callout_type_valid(None, [9]))


if __name__ == '__main__':
    unittest.main()
