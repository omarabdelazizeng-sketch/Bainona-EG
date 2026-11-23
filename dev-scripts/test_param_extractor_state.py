# -*- coding: utf-8 -*-
"""PE-1: detached session filtering and reopen wiring, without Revit or WPF."""
import ast
import copy
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'Bainona-EG.extension' / 'lib'))
from bainona import param_extractor_logic as PE

BUNDLE = (ROOT / 'Bainona-EG.extension' / 'Bainona.tab' / 'Parameters.panel' /
          'col2.stack' / 'Parameter Extractor.pushbutton')


def payload(scope='view'):
    return {'scope': scope, 'category_ids': ['-1'], 'mappings': [{
        'property_id': 'location_point_x', 'target': 'shared:001|instance',
        'coordinate_system': 'shared', 'decimals': 0, 'unit': 'ft'}]}


PARAMS = [
    {'key': 'shared:000', 'name': 'First', 'owner': 'instance', 'storage': 'String'},
    {'key': 'shared:001', 'name': u'\u0625\u062d\u062f\u0627\u062b\u064a 001',
     'owner': 'instance', 'storage': 'String'}]
CATS = [{'id': '-1', 'name': 'Walls', 'count': 4},
        {'id': '-2', 'name': 'Doors', 'count': 3}]


class StateFilteringTests(unittest.TestCase):
    def test_valid_choices_and_extra_options_are_detached(self):
        for scope in ('model', 'view', 'selection'):
            source = payload(scope)
            source['options'] = {'name': u'\u0628\u0627\u0628 001', 'blank': ''}
            restored, notices = PE.restore_state(source, CATS, PARAMS)
            self.assertEqual(restored, source)
            self.assertEqual(notices, [])
            restored['mappings'][0]['unit'] = 'm'
            restored['options']['name'] = 'changed'
            self.assertEqual(source['mappings'][0]['unit'], 'ft')
            self.assertEqual(source['options']['name'], u'\u0628\u0627\u0628 001')

    def test_stale_property_and_target_are_dropped_with_notices(self):
        source = payload()
        source['category_ids'] += ['-999']
        source['mappings'] += [
            {'property_id': 'retired_property', 'target': 'shared:001|instance'},
            {'property_id': 'level_name', 'target': 'shared:gone|instance'}]
        original = copy.deepcopy(source)
        restored, notices = PE.restore_state(source, CATS, PARAMS)
        self.assertEqual(restored['category_ids'], ['-1'])
        self.assertEqual(restored['mappings'], original['mappings'][:1])
        self.assertIn('retired_property', ' '.join(notices))
        self.assertIn('shared:gone|instance', ' '.join(notices))
        self.assertIn('-999', ' '.join(notices))
        self.assertEqual(source, original)

    def test_readonly_type_or_incompatible_target_is_dropped(self):
        for changes in ({'readonly': True}, {'owner': 'type'}, {'storage': 'Integer'}):
            params = [dict(PARAMS[1], **changes)]
            restored, notices = PE.restore_state(payload(), CATS, params)
            self.assertEqual(restored['mappings'], [])
            self.assertEqual(len(notices), 1)

    def test_no_surviving_ticks_does_not_tick_new_categories(self):
        source = payload()
        source['category_ids'] = [-999]
        restored, notices = PE.restore_state(source, CATS, [])
        self.assertEqual(restored['category_ids'], [])
        self.assertEqual(restored['mappings'], [])
        self.assertEqual(len(notices), 2)

    def test_empty_ticks_and_integer_category_ids(self):
        source = payload()
        source['category_ids'] = []
        restored, notices = PE.restore_state(source, CATS, PARAMS)
        self.assertEqual(restored['category_ids'], [])
        source['category_ids'] = [-1]
        restored, notices = PE.restore_state(source, CATS, PARAMS)
        self.assertEqual(restored['category_ids'], ['-1'])


class Collection(list):
    def Add(self, value):
        self.append(value)

    def Clear(self):
        del self[:]


class GenericCollection(object):
    def __getitem__(self, unused):
        return Collection


class WindowWiringTests(unittest.TestCase):
    def setUp(self):
        # Execute the real view models and constructor with detached UI/API fakes.
        # No Revit, WPF, profile folder or document writes are available here.
        tree = ast.parse((BUNDLE / 'pe_window.py').read_text(encoding='utf-8-sig'))
        classes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
        controls = set(node.attr for node in ast.walk(tree)
                       if isinstance(node, ast.Attribute) and node.attr.startswith('UI_'))

        def load_ui(window, unused):
            for name in controls:
                setattr(window, name, SimpleNamespace(Text='', IsChecked=False,
                        Items=Collection(), SelectedIndex=-1))

        self.scopes = []
        def scope_ids(doc, uidoc, scope):
            self.scopes.append(scope)
            return [10]

        self.env = {'logic': PE, 'wpf': SimpleNamespace(LoadComponent=load_ui),
                    'OABaseWindow': object, 'ObservableCollection': GenericCollection(),
                    'PATH_XAML': '', 'scope_element_ids': scope_ids,
                    'collect_categories': lambda *args: CATS,
                    'discover_parameters': lambda *args: PARAMS}
        exec(compile(ast.Module(body=classes, type_ignores=[]), '<pe_window classes>', 'exec'), self.env)
        self.window_cls = self.env['ParameterExtractorWindow']
        self.profiles = patch.object(PE, 'list_profiles', return_value=[])
        self.profiles.start()
        self.addCleanup(self.profiles.stop)

    def test_first_open_keeps_existing_defaults(self):
        window = self.window_cls(None, None)
        self.assertEqual(window.current_scope, 'model')
        self.assertEqual(window._selected_category_ids(), ['-1', '-2'])
        self.assertEqual(len(window._mapping_rows), 0)

    def test_reopen_preserves_choices_and_last_summary(self):
        for scope in ('model', 'view', 'selection'):
            window = self.window_cls(None, None, initial_state=payload(scope), last_summary='Updated 4')
            self.assertEqual(window.current_scope, scope)
            self.assertEqual(window._selected_category_ids(), ['-1'])
            self.assertEqual([m.to_dict() for m in window._mapping_rows], payload(scope)['mappings'])
            self.assertIn('Updated 4', window.UI_status_text.Text)
            self.assertEqual(self.scopes[-1], scope)

    def test_missing_target_never_redirects_to_first_dropdown_item(self):
        source = payload()
        source['mappings'][0]['target'] = 'shared:gone|instance'
        window = self.window_cls(None, None, initial_state=source, last_summary='Updated 4')
        self.assertEqual(len(window._mapping_rows), 0)
        self.assertIn('Updated 4', window.UI_status_text.Text)
        self.assertIn('Dropped mapping', window.UI_status_text.Text)
        self.assertIn('shared:gone', window.UI_status_text.ToolTip)

    def test_profile_load_still_replaces_session_choices(self):
        window = self.window_cls(None, None, initial_state=payload())
        profile = payload('selection')
        profile['category_ids'] = ['-2']
        profile['mappings'][0]['coordinate_system'] = 'project'
        window._apply_profile(profile)
        self.assertEqual(window.current_scope, 'selection')
        self.assertEqual(window._selected_category_ids(), ['-2'])
        self.assertEqual([m.to_dict() for m in window._mapping_rows], profile['mappings'])

    def test_main_reopens_with_the_previous_payload_and_summary(self):
        tree = ast.parse((BUNDLE / 'script.py').read_text(encoding='utf-8-sig'))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'main')
        opened = []
        def make_window(*args, **kwargs):
            opened.append(kwargs)
            first = len(opened) == 1
            return SimpleNamespace(ShowDialog=lambda: None,
                    result_action='extract' if first else None,
                    result_payload=payload() if first else None)
        env = {'output': SimpleNamespace(print_md=lambda *args: None),
               'os': os, '__file__': str(BUNDLE / 'script.py'),
               'doc': SimpleNamespace(IsFamilyDocument=False, ActiveProjectLocation=None), 'uidoc': None,
               'get_project_base_point_position': lambda doc: None,
               'project_location_transform': lambda loc: None,
               'make_preview_sampler': lambda *args: None,
               'ParameterExtractorWindow': make_window,
               'execute_extraction': lambda *args: 'Updated 4'}
        exec(compile(ast.Module(body=[main], type_ignores=[]), '<pe main>', 'exec'), env)
        env['main']()
        self.assertEqual(len(opened), 2)
        self.assertIsNone(opened[0]['initial_state'])
        self.assertEqual(opened[1]['initial_state'], payload())
        self.assertEqual(opened[1]['last_summary'], 'Updated 4')


if __name__ == '__main__':
    unittest.main(verbosity=2)
