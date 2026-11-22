#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""View Manager decisions plus transaction/API adapter regression tests.

Fakes establish dispatch/rollback semantics, not Revit acceptance.
"""
import ast
import copy
import importlib.util
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / 'Bainona-EG.extension' / 'lib'
BUTTON = ROOT / 'Bainona-EG.extension/Bainona.tab/Views.panel/Column2.stack/View Manager.pushbutton'
sys.path.insert(0, str(LIB))
from bainona.view_manager_tabs_logic import (
    FILTER_MODES, PLANES, compatible, filter_plan, name_error,
    resolve_plane, scale_value, transfer_plan, unique_name, validate_range, ranges_equal,
)


class LogicTests(unittest.TestCase):
    def test_unique_names_unicode_zeros_and_case(self):
        self.assertEqual(unique_name(u'مخطط 001 (copy)', [u'مخطط 001 (copy)']), u'مخطط 001 (copy) (2)')
        self.assertEqual(unique_name('A', ['a', 'A (2)', 'A (3)']), 'A (4)')
        self.assertEqual(unique_name('001', []), '001')

    def test_names_reject_invalid_blank_duplicate(self):
        for name in ('', '  ', 'bad:name', 'bad\nname', 'bad|name', ' x'):
            self.assertTrue(name_error(name), repr(name))
        self.assertTrue(name_error('Template', ['template']))
        self.assertFalse(name_error(u'قالب 001'))
        with self.assertRaises(ValueError):
            unique_name('', [])

    def test_scale(self):
        self.assertEqual(scale_value('1:0050'), 50)
        self.assertEqual(scale_value('100'), 100)
        for value in ('', '0', '-2', '1:0', '2.5', '24001', 'None'):
            with self.assertRaises(ValueError):
                scale_value(value)

    def test_type_family_not_broad_plan(self):
        self.assertTrue(compatible({'id': 1, 'type': 'FloorPlan'}, {'id': 2, 'type': 'FloorPlan'}))
        self.assertFalse(compatible({'id': 1, 'type': 'FloorPlan'}, {'id': 2, 'type': 'CeilingPlan'}))
        self.assertFalse(compatible({'id': 1, 'type': 'Section'}, {'id': 1, 'type': 'Section'}))

    def test_filter_modes(self):
        self.assertEqual(filter_plan([1, 2], [2, 3], FILTER_MODES[0]), {'remove': [], 'add': [1], 'copy': [1]})
        self.assertEqual(filter_plan([1, 2], [2, 3], FILTER_MODES[1]), {'remove': [], 'add': [1], 'copy': [1, 2]})
        self.assertEqual(filter_plan([1, 2], [2, 3], FILTER_MODES[2]), {'remove': [2, 3], 'add': [1, 2], 'copy': [1, 2]})
        self.assertEqual(filter_plan([], [2], FILTER_MODES[2])['remove'], [2])
        with self.assertRaises(ValueError):
            filter_plan([], [], 'unexpected')

    def test_transfer_preview_and_capabilities(self):
        source = {'id': 1, 'type': 'FloorPlan', 'filters': [10, 11], 'scale': 100, 'categories_count': 7}
        target = {'id': 2, 'type': 'FloorPlan', 'filters': [11], 'scale': 50, 'can_links': False}
        plan = transfer_plan(source, target, {'filters': True, 'scale': True, 'categories': True})
        self.assertFalse(plan['errors'])
        self.assertEqual(plan['operations']['filters']['copy'], [10])
        self.assertIn('scale: 50 -> 100', plan['preview'])
        self.assertIn('Write categories: 7', plan['preview'])
        self.assertTrue(transfer_plan(source, target, {'links': True})['errors'])
        self.assertTrue(transfer_plan(source, target, {})['errors'])
        self.assertTrue(transfer_plan(dict(source, type='Section'), dict(target, type='Section'), {'range': True})['errors'])

    def test_valid_ranges_absolute_and_relative(self):
        planes = {'Top': ('L1', 10), 'Cut': ('Current', 4), 'Bottom': ('L1', 0), 'Depth': ('L1', -1)}
        self.assertEqual(validate_range(planes, {'L1': 0, 'L2': 12}, 0), [])
        self.assertEqual(resolve_plane('Level above', 0, {'L1': 0, 'L2': 12}, 0), 12)
        self.assertEqual(resolve_plane('Level below', 0, {'L1': 0, 'L2': 12}, 12), 0)

    def test_all_invalid_orderings(self):
        valid = dict(zip(PLANES, [('L', 10), ('L', 4), ('L', 0), ('L', -1)]))
        for plane, offset in (('Cut', 11), ('Bottom', 5), ('Depth', 1)):
            changed = dict(valid, **{plane: ('L', offset)})
            self.assertTrue(validate_range(changed, {'L': 0}), plane)
        self.assertTrue(validate_range(dict(valid, Cut=('Unlimited', 0)), {'L': 0}))

    def test_unlimited_and_rcp(self):
        planes = {'Top': ('Unlimited', 0), 'Cut': ('L', 4), 'Bottom': ('L', 0), 'Depth': ('Unlimited', 0)}
        self.assertFalse(validate_range(planes, {'L': 0}))
        self.assertFalse(validate_range(planes, {'L': 0}, reflected=True))
        planes['Top'], planes['Depth'] = ('L', 10), ('L', 11)
        self.assertFalse(validate_range(planes, {'L': 0}, reflected=True))
        self.assertTrue(validate_range(planes, {'L': 0}))

    def test_bad_offsets_levels_and_template_adjacent(self):
        for offset in (None, float('nan'), float('inf'), 'bad'):
            self.assertTrue(validate_range(dict((p, ('Current', offset)) for p in PLANES), {}, 0))
        for level in ('Missing', 'Level above', 'Level below', 'Current'):
            self.assertTrue(validate_range(dict((p, (level, 0)) for p in PLANES), {}))
        # Equal planes are valid; do not reject boundaries through float rounding.
        self.assertFalse(validate_range(dict((p, ('L', 0)) for p in PLANES), {'L': 0}))

    def test_range_readback_tolerance_and_identity(self):
        expected = dict((p, (1, 1.0)) for p in PLANES)
        self.assertTrue(ranges_equal(dict((p, (1, 1.0 + 1e-9)) for p in PLANES), expected))
        self.assertFalse(ranges_equal(dict((p, (2, 1.0)) for p in PLANES), expected))


class Tx(object):
    log = []
    next_status = {}

    def __init__(self, doc, name):
        self.name, self.status, self.doc = name, 0, doc

    def Start(self):
        self.status = 1
        self.saved = copy.deepcopy(self.doc.values)
        self.log.append(('start', self.name))

    def Commit(self):
        self.status = self.next_status.get(self.name, 2)
        self.log.append(('commit', self.name, self.status))
        if self.status == 3:
            self.doc.values = self.saved
        return self.status

    def Assimilate(self):
        return self.Commit()

    def RollBack(self):
        self.status = 3
        self.doc.values = self.saved
        self.log.append(('rollback', self.name))

    def GetStatus(self):
        return self.status

    def GetName(self):
        return self.name


def load_api():
    db = types.SimpleNamespace(
        PlanViewPlane=types.SimpleNamespace(TopClipPlane=0, CutPlane=1, BottomClipPlane=2, ViewDepthPlane=3),
        Transaction=Tx, TransactionGroup=Tx,
        TransactionStatus=types.SimpleNamespace(Pending=4, Committed=2),
        CheckoutStatus=types.SimpleNamespace(OwnedByOtherUser=2))
    modules = {
        'clr': types.SimpleNamespace(Reference=None), 'System': types.SimpleNamespace(Double=float),
        'Autodesk': types.ModuleType('Autodesk'), 'Autodesk.Revit': types.SimpleNamespace(DB=db),
        'vm_constants': types.SimpleNamespace(DETAIL_LEVEL_MAP={}, DISCIPLINE_MAP={},
                            DETAIL_LEVEL_MAP_INV={}, DISCIPLINE_MAP_INV={}),
    }
    spec = importlib.util.spec_from_file_location('vm_tabs_api_test', str(BUTTON / 'vm_tabs_api.py'))
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    module.make_id = lambda i: i
    return module


class AdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = load_api()

    def setUp(self):
        Tx.log, Tx.next_status = [], {}
        self.doc = types.SimpleNamespace(IsReadOnly=False, IsWorkshared=False, values={})
        self.doc.GetElement = lambda i: types.SimpleNamespace(Id=i)
        self.output = types.SimpleNamespace(lines=[])
        self.output.print_md = self.output.lines.append
        self.payload = {'source': 1, 'options': {}, 'mode': FILTER_MODES[0],
                        'targets': [{'Id': i, 'Name': 'T{0}'.format(i)} for i in (2, 3, 4)]}

    def transfer(self, doc, source, target, options, mode):
        doc.values[target.Id] = 'modified'
        if target.Id == 3:
            raise ValueError('One unsupported target')
        return 'copied'

    def test_failed_target_rolls_back_and_others_commit_one_undo(self):
        with patch.object(self.api, '_transfer', self.transfer):
            result = self.api.execute(self.doc, 'transfer', self.payload, self.output)
        self.assertEqual(result, {'safe': True, 'applied': [2, 4]})
        self.assertEqual(self.doc.values, {2: 'modified', 4: 'modified'})
        self.assertEqual(sum(1 for row in Tx.log if row[:2] == ('commit', 'Bainona: transfer')), 1)
        self.assertTrue(any('[FAILED] T3' in line for line in self.output.lines))

    def test_pending_stops_before_next_target_and_no_false_success(self):
        Tx.next_status['Bainona: transfer [2]'] = 4
        with patch.object(self.api, '_transfer', self.transfer):
            result = self.api.execute(self.doc, 'transfer', self.payload, self.output)
        self.assertFalse(result['safe'])
        self.assertFalse(any('T4' in line for line in self.output.lines))
        self.assertFalse(any('[OK]' in line for line in self.output.lines))
        self.assertFalse(any(row[0] == 'rollback' for row in Tx.log))

    def test_group_rollback_does_not_report_target_success(self):
        Tx.next_status['Bainona: transfer'] = 3
        with patch.object(self.api, '_transfer', self.transfer):
            result = self.api.execute(self.doc, 'transfer', self.payload, self.output)
        self.assertTrue(result['safe'])
        self.assertFalse(result['applied'])
        self.assertFalse(self.doc.values)
        self.assertFalse(any('[OK]' in line for line in self.output.lines))

    def test_worksharing_checked_before_write(self):
        self.doc.IsWorkshared = True
        self.api.DB.WorksharingUtils = types.SimpleNamespace(GetCheckoutStatus=lambda d, i: 2)
        with patch.object(self.api, '_transfer', self.transfer):
            result = self.api.execute(self.doc, 'transfer', self.payload, self.output)
        self.assertFalse(self.doc.values)
        self.assertFalse(result['applied'])

    def test_range_readback_and_control(self):
        payload = {'targets': [{'Id': 2, 'Name': 'Plan', 'values': dict((p, (20, 10)) for p in PLANES)}]}
        with patch.object(self.api, 'range_controlled', lambda d, v: 'controlled by T'):
            result = self.api.execute(self.doc, 'ranges', payload, self.output)
        self.assertFalse(result['applied'])
        with patch.object(self.api, 'range_controlled', lambda d, v: ''), \
                patch.object(self.api, '_set_range', lambda v, x: None), \
                patch.object(self.api, 'read_range', lambda v: payload['targets'][0]['values']), \
                patch.object(self.api, 'range_summary', lambda d, v: 'actual range'):
            result = self.api.execute(self.doc, 'ranges', payload, self.output)
        self.assertEqual(result['applied'], [2])

    def test_three_filter_modes_api_calls(self):
        class View(object):
            def __init__(self, ids):
                self.ids, self.calls = ids, []

            def RemoveFilter(self, i): self.calls.append(('remove', i))
            def AddFilter(self, i): self.calls.append(('add', i))
            def GetFilterOverrides(self, i): return 'override-' + str(i)
            def GetFilterVisibility(self, i): return False
            def SetFilterOverrides(self, i, value): self.calls.append(('override', i, value))
            def SetFilterVisibility(self, i, value): self.calls.append(('visible', i, value))

        source = View([10, 11])
        for mode in FILTER_MODES:
            target = View([11, 12])
            def snapshot(doc, view):
                return {'id': 1 if view is source else 2, 'type': 'FloorPlan', 'filters': view.ids}
            with patch.object(self.api, 'transfer_snapshot', snapshot):
                self.api._transfer(self.doc, source, target, {'filters': True}, mode)
            planned = filter_plan(source.ids, target.ids, mode)
            self.assertEqual([c[1] for c in target.calls if c[0] == 'remove'], planned['remove'])
            self.assertEqual([c[1] for c in target.calls if c[0] == 'override'], planned['copy'])

    def test_upward_direction_is_opposite_view_normal(self):
        for kind, z, expected in (('FloorPlan', 1, False), ('CeilingPlan', -1, True),
                                  ('EngineeringPlan', -1, True), ('EngineeringPlan', 1, False)):
            view = types.SimpleNamespace(ViewType=kind, ViewDirection=types.SimpleNamespace(Z=z))
            self.assertEqual(self.api.looks_up(view), expected)

    def test_range_readback_mismatch_is_reported_unresolved(self):
        payload = {'targets': [{'Id': 2, 'Name': 'Plan', 'values': dict((p, (20, 10)) for p in PLANES)}]}
        with patch.object(self.api, 'range_controlled', lambda d, v: ''), \
                patch.object(self.api, '_set_range', lambda v, x: None), \
                patch.object(self.api, 'read_range', lambda v: dict((p, (20, 11)) for p in PLANES)):
            result = self.api.execute(self.doc, 'ranges', payload, self.output)
        self.assertFalse(result['applied'])
        self.assertTrue(any('UNRESOLVED (committed)' in line for line in self.output.lines))

    def test_precise_untouched_offsets_survive_formatted_rounding(self):
        values = {'Top': (1, 10.0000000123), 'Cut': (1, 4.0000000123),
                  'Bottom': (1, 0.0000000123), 'Depth': (1, -1.0000000123)}
        row = {'OriginalRange': values, 'Current': 0, 'Kind': 'View', 'Type': 'FloorPlan'}
        for plane, pair in values.items():
            row[plane + 'Level'], row[plane + 'Offset'] = 'L', str(round(pair[1], 3))
        with patch.object(self.api, 'format_length', lambda units, x: str(round(x, 3))), \
                patch.object(self.api, 'parse_length', side_effect=AssertionError('Untouched cell parsed')), \
                patch.object(self.api, 'special_levels', lambda: {}):
            actual, error = self.api.parse_range(row, None, {'L': (1, 0)})
        self.assertFalse(error)
        self.assertEqual(actual, values)

    def test_category_overrides_include_non_hideable_categories(self):
        class Settings(object):
            disposed = False
            def Dispose(self): self.disposed = True
        class View(object):
            AreModelCategoriesHidden = True
            AreAnnotationCategoriesHidden = False
            def IsCategoryOverridable(self, i): return True
            def CanCategoryBeHidden(self, i): return False
            def GetCategoryOverrides(self, i): return settings
            def SetCategoryOverrides(self, i, value): calls.append(('override', i, value))
        source, target, settings, calls = View(), View(), Settings(), []
        def snapshot(doc, view):
            return {'id': 1 if view is source else 2, 'type': 'FloorPlan', 'categories_count': 1}
        with patch.object(self.api, 'transfer_snapshot', snapshot), patch.object(self.api, '_categories', lambda d: [20]):
            self.api._transfer(self.doc, source, target, {'categories': True}, FILTER_MODES[0])
        self.assertEqual(calls, [('override', 20, settings)])
        self.assertTrue(settings.disposed)


class TemplateTests(unittest.TestCase):
    def setUp(self):
        self.api = load_api()
        self.elements, self.calls = {}, []
        elements = self.elements
        class View(object):
            def __init__(self, eid, name, template=True, template_id=-1):
                self.Id, self._name, self.IsTemplate = eid, name, template
                self.ViewTemplateId = template_id
                self.Scale, self.DetailLevel, self.Discipline = 100, 'Fine', 'Architectural'
            @property
            def Name(self): return self._name
            @Name.setter
            def Name(self, value):
                if any(v.Id != self.Id and v.Name.lower() == value.lower() for v in elements.values()):
                    raise ValueError('Duplicate name in Revit fake')
                self._name = value
        self.View = View
        self.api.DB.View = View
        self.api.DB.NamingUtils = types.SimpleNamespace(IsValidName=lambda n: not name_error(n))
        self.api.DB.ElementId = types.SimpleNamespace(InvalidElementId=-1)
        self.api.DB.XYZ = types.SimpleNamespace(Zero='zero')
        self.api.DETAIL_LEVEL_MAP_INV = {'Fine': 'Fine'}
        self.api.DISCIPLINE_MAP_INV = {'Architectural': 'Architectural'}
        self.doc = types.SimpleNamespace(IsReadOnly=False, IsWorkshared=False)
        self.doc.GetElement = lambda i: self.elements.get(i)
        def delete(i):
            self.calls.append(('delete', i))
            self.elements.pop(i)
            return [i]
        self.doc.Delete = delete
        def duplicate(doc, eid, translation):
            i = max(self.elements) + 100
            self.elements[i] = View(i, 'Automatic copy ' + str(i))
            self.calls.append(('copy', eid, i, translation))
            return [i]
        self.api.DB.ElementTransformUtils = types.SimpleNamespace(CopyElement=duplicate)
        self.api.all_views = lambda doc: list(self.elements.values())
        for i, name in ((1, 'A'), (2, 'B')):
            self.elements[i] = View(i, name)

    def row(self, eid, name, **changes):
        row = dict(Id=eid, SourceId=0, Name=name, Scale='100', Detail='Fine', Discipline='Architectural',
                   CanScale=True, CanDetail=True, CanDiscipline=True, Delete=False, RemoveUsers=False, UserIds=[])
        row.update(changes)
        return row

    def test_rename_swaps(self):
        first, second = self.row(1, 'A'), self.row(2, 'B')
        payload = {'rows': [dict(first, Name='B'), dict(second, Name='A')], 'originals': {1:first, 2:second}}
        self.api._templates(self.doc, payload)
        self.assertEqual((self.elements[1].Name, self.elements[2].Name), ('B', 'A'))

    def test_copy_before_source_delete(self):
        payload = {'rows': [self.row(1, 'A', Delete=True), self.row(-1, 'A (copy)', SourceId=1)],
                   'originals': {1:self.row(1,'A')}}
        self.api._templates(self.doc, payload)
        self.assertEqual([r[0] for r in self.calls], ['copy', 'delete'])
        self.assertNotIn(1, self.elements)
        self.assertEqual([v.Name for v in self.elements.values() if v.Id != 2], ['A (copy)'])

    def test_used_delete_requires_consent_and_unchanged_user_set(self):
        self.elements[10] = self.View(10, 'Plan', template=False, template_id=1)
        for consent, ids in ((False, [10]), (True, [])):
            payload = {'rows': [self.row(1, 'A', Delete=True, RemoveUsers=consent, UserIds=ids)], 'originals': {}}
            with self.assertRaises(ValueError):
                self.api._templates(self.doc, payload)
        self.assertEqual(self.elements[10].ViewTemplateId, 1)
        self.api._templates(self.doc, {'rows':[self.row(1,'A',Delete=True,RemoveUsers=True,UserIds=[10])], 'originals':{}})
        self.assertEqual(self.elements[10].ViewTemplateId, -1)
        self.assertNotIn(1, self.elements)


class WiringTests(unittest.TestCase):
    def test_no_revit_writes_in_windows(self):
        for name in ('vm_window.py', 'vm_tabs_window.py'):
            tree = ast.parse((BUTTON / name).read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    self.assertNotIn(node.func.attr, ('Transaction', 'TransactionGroup', 'SetViewRange',
                        'SetCategoryOverrides', 'SetFilterOverrides', 'Delete', 'Duplicate', 'Commit', 'Assimilate'))

    def test_tooltip_pending_line_and_howto_match(self):
        import re
        script = (BUTTON / 'script.py').read_text(encoding='utf-8')
        bundle = (BUTTON / 'bundle.yaml').read_text(encoding='utf-8')
        line = next(s for s in script.splitlines() if s.startswith('- [21.11.2026]'))
        self.assertIn('  ' + line, bundle)
        self.assertIn('Version = 1.1.1.0', script)
        self.assertIn('Version = 1.1.1.0', bundle)
        howto = script.split('How-To:\n\n', 1)[1].split('\n_____________________________________________________________________', 1)[0].strip()
        bundle_howto = bundle.split('  How-To:\n\n', 1)[1].split('\n\n  Last Updates:', 1)[0]
        self.assertEqual(howto, '\n'.join(s[2:] for s in bundle_howto.splitlines()).strip())

    def test_xaml_names_and_events_resolve(self):
        import xml.etree.ElementTree as ET
        root = ET.parse(str(BUTTON / 'ViewManagerUI.xaml')).getroot()
        xname = '{http://schemas.microsoft.com/winfx/2006/xaml}Name'
        names = [el.attrib[xname] for el in root.iter() if xname in el.attrib]
        self.assertEqual(len(names), len(set(names)))
        sources = '\n'.join((BUTTON / p).read_text(encoding='utf-8') for p in ('vm_window.py', 'vm_tabs_window.py'))
        sources += (LIB / 'bainona/wpf.py').read_text(encoding='utf-8')
        for el in root.iter():
            for value in el.attrib.values():
                if value.startswith('UIe_'):
                    self.assertIn('def ' + value + '(', sources)


if __name__ == '__main__':
    unittest.main(verbosity=2)
