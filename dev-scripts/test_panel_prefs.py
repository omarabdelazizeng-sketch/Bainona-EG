# -*- coding: utf-8 -*-
"""Offline panel preferences, ribbon doubles and one-shot startup tests."""

import copy
import io
import os
import shutil
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(ROOT, 'Bainona-EG.extension')
sys.path.insert(0, os.path.join(EXT, 'lib'))
from bainona import panel_prefs as P
from bainona import ribbon_panels as R


class PanelPrefsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix='bainona-panels-')
        self.panels = P.discover_panels(EXT)
        self.prefs = P.merge(P.defaults(), self.panels)

    def tearDown(self):
        shutil.rmtree(self.temp)

    def write(self, path, content):
        path = os.path.join(self.temp, path)
        folder = os.path.dirname(path)
        if not os.path.isdir(folder):
            os.makedirs(folder)
        with io.open(path, 'w', encoding='utf-8') as stream:
            stream.write(content)
        return path

    def group(self, name):
        return next(g for g in self.prefs['groups'] if g['name'] == name)

    def test_real_discovery(self):
        self.assertEqual([p['name'] for p in self.panels], [
            'Dev', 'Links', 'Views', 'Families', 'model', 'Structure',
            'Parameters', 'Select', 'Template', 'Coordination', 'Worksets', 'Electrical', 'Sheets', 'QA', 'Help'])
        by_name = dict((p['name'], p) for p in self.panels)
        self.assertEqual([p['name'] for p in self.panels if p['locked']], ['Dev', 'Help'])
        self.assertEqual(by_name['Dev']['buttons'], ['About', 'Theme', 'Panels'])
        self.assertEqual(by_name['Dev']['count'], 3)
        self.assertEqual(by_name['Links']['buttons'], ['Link Manager', 'Link to All Sites', 'Sync Link Coords', 'DWG Layers'])
        self.assertEqual(by_name['Links']['count'], 4)
        self.assertEqual(by_name['Help']['buttons'], ['Report Bug', 'View Logs'])
        self.assertEqual(by_name['Parameters']['buttons'], ['Batch SP Import', 'Data Link', 'Project Parameters', 'Parameter Link', 'Parameter Extractor'])
        self.assertEqual(by_name['Parameters']['count'], 5)
        self.assertEqual(by_name['Electrical']['buttons'], ['Panel Load Bridge', 'Panel Filling'])
        self.assertEqual(by_name['Select']['buttons'], ['Smart Filter', '3D Ruler'])
        self.assertEqual(by_name['Select']['count'], 2)
        self.assertEqual(by_name['Coordination']['buttons'], ['Builder Work Manager', 'Relinquish All Mine', 'Workset Rules'])
        self.assertEqual(by_name['Coordination']['count'], 3)
        # Live Watcher is a .smartbutton; Settings sits in the slide-out
        self.assertEqual(by_name['Worksets']['buttons'], ['Live Watcher', 'Manage', 'Review', 'Check', 'Settings'])
        self.assertEqual(by_name['Worksets']['count'], 5)
        self.assertEqual(by_name['Worksets']['tags'], ['All'])
        self.assertEqual(by_name['Sheets']['count'], 6)  # Sheet Studio + Sheet Layout (4) + Excel Table
        self.assertEqual(by_name['Sheets']['buttons'][:2], ['Sheet Studio', 'Sheet Layout'])
        self.assertNotIn('Sheet Studio (old)', by_name['Sheets']['buttons'])  # archived in 1.77.0
        self.assertEqual(by_name['Template']['count'], 22)
        self.assertEqual(by_name['Sheets']['buttons'].count('Sheet Layout'), 1)
        self.assertNotIn('Align Grids', by_name['Sheets']['buttons'])
        self.assertEqual(by_name['Families']['buttons'], ['Family Purge', 'Family Reloader'])
        self.assertEqual(by_name['model']['buttons'], ['Ramp Builder', 'Tread Numbers', 'Renumber'])
        self.assertEqual(by_name['model']['count'], 3)
        self.assertEqual(by_name['model']['tags'], ['Architecture'])
        self.assertEqual(by_name['QA']['buttons'], ['Model Health'])
        self.assertEqual(by_name['QA']['count'], 1)
        self.assertEqual(by_name['QA']['tags'], ['All'])  # model check: every discipline

    def test_discovery_layout_title_fallback_and_recursive_count(self):
        self.write('Bainona.tab/bundle.yaml', u'layout: [Second, First]\n')
        self.write('Bainona.tab/First.panel/a.pushbutton/bundle.yaml', u'title: First button\n')
        self.write('Bainona.tab/Second.panel/bundle.yaml', u'title: "Renamed Panel"\nlayout:\n  - Stack\n')
        self.write('Bainona.tab/Second.panel/Stack.stack/bundle.yaml', u'layout: [Z, A]\n')
        self.write('Bainona.tab/Second.panel/Stack.stack/Z.pushbutton/bundle.yaml', u'title: "Two\\nLines"\n')
        self.write('Bainona.tab/Second.panel/Stack.stack/A.pulldown/bundle.yaml', u"title: 'It''s a menu'\n")
        self.write('Bainona.tab/Second.panel/Stack.stack/A.pulldown/Nested.stack/Fallback.pushbutton/script.py', u'# test\n')
        self.write('Bainona.tab/Second.panel/Excluded.pushbutton/script.py', u'# test\n')
        panels = P.discover_panels(self.temp)
        self.assertEqual([p['name'] for p in panels], ['Second', 'First'])
        self.assertEqual(panels[0]['title'], 'Renamed Panel')
        self.assertEqual(panels[0]['buttons'], ['Two Lines', "It's a menu"])
        self.assertEqual(panels[0]['count'], 2)
        self.assertEqual(panels[0]['tags'], ['All'])

    def test_first_run_and_merge_does_not_modify_input(self):
        self.assertEqual([g['name'] for g in self.prefs['groups']], [P.ALWAYS_ON, P.UNGROUPED])
        self.assertEqual(self.group(P.ALWAYS_ON)['panels'], ['Dev', 'Help'])
        self.assertEqual(len(self.group(P.UNGROUPED)['panels']), 13)
        self.assertEqual(self.prefs['hidden'], [])
        original = copy.deepcopy(self.prefs)
        merged = P.merge(self.prefs, self.panels)
        merged['groups'][0]['panels'].append('altered')
        self.assertEqual(self.prefs, original)

    def test_merge_new_removed_duplicate_and_locked(self):
        prefs = {'version': 1, 'groups': [
            {'name': 'Daily', 'panels': ['Links', 'Gone', 'Help', 'Links']},
            {'name': 'Others', 'panels': ['Links', 'Views']},
            {'name': ' daily ', 'panels': ['Sheets']}],
            'hidden': ['Dev', 'Help', 'Gone', 'Electrical']}
        new = {'name': 'NewPanel', 'title': 'NewPanel', 'tags': ['All'],
               'buttons': [], 'count': 0, 'locked': False}
        merged = P.merge(prefs, self.panels + [new])
        self.assertEqual(merged['hidden'], ['Electrical'])
        self.assertEqual(merged['groups'][1]['panels'], ['Links'])
        self.assertEqual(merged['groups'][2]['panels'], ['Views'])
        self.assertIn('NewPanel', merged['groups'][-1]['panels'])
        self.assertNotIn('NewPanel', merged['hidden'])
        all_members = [n for g in merged['groups'] for n in g['panels']]
        self.assertEqual(len(all_members), len(set(all_members)))
        self.assertNotIn('Gone', all_members)
        self.assertEqual(P.merge(merged, self.panels + [new]), merged)

    def test_presets(self):
        common = set(p['name'] for p in self.panels if p['tags'] == ['All'])
        extras = {'Structural': set(['Structure', 'Coordination']),
                  'Mechanical': set(['Coordination']),
                  'Electrical': set(['Electrical']),
                  'Plumbing': set(['Coordination']),
                  'Architecture': set(['model'])}
        for preset in P.PRESETS:
            expected = (set(p['name'] for p in self.panels) if preset == 'All'
                        else common | set(P.LOCKED_PANELS) | extras[preset])
            P.apply_preset(self.prefs, self.panels, preset)
            self.assertEqual(set(P.preset_panels(self.panels, preset)), expected)
            self.assertEqual(set(p['name'] for p in self.panels) - set(self.prefs['hidden']), expected)
        with self.assertRaises(ValueError):
            P.preset_panels(self.panels, 'Unknown')

    def test_create_rename_validation(self):
        self.assertEqual(P.create_group(self.prefs, '  Daily  '), 'Daily')
        for invalid in ('', '   ', 'daily', 'Always on', 'UNGROUPED'):
            with self.assertRaises(ValueError):
                P.create_group(self.prefs, invalid)
        P.create_group(self.prefs, 'Other')
        for invalid in ('', 'Other', 'Ungrouped'):
            with self.assertRaises(ValueError):
                P.rename_group(self.prefs, 'Daily', invalid)
        self.assertEqual(P.rename_group(self.prefs, 'Daily', ' daily '), 'daily')
        with self.assertRaises(ValueError):
            P.rename_group(self.prefs, P.ALWAYS_ON, 'Changed')

    def test_move_delete_and_automatic_groups(self):
        P.create_group(self.prefs, 'Daily')
        P.set_panel_visible(self.prefs, 'Links', False)
        P.move_panel(self.prefs, 'Links', 'Daily')
        self.assertIn('Links', self.group('Daily')['panels'])
        self.assertIn('Links', self.prefs['hidden'])
        for panel, target in [('Dev', 'Daily'), ('Help', 'Daily'), ('Links', P.ALWAYS_ON), ('Gone', 'Daily')]:
            with self.assertRaises(ValueError):
                P.move_panel(self.prefs, panel, target)
        for name in (P.ALWAYS_ON, P.UNGROUPED):
            with self.assertRaises(ValueError):
                P.delete_group(self.prefs, name)
        P.delete_group(self.prefs, 'Daily')
        self.assertIn('Links', self.group(P.UNGROUPED)['panels'])
        self.assertIn('Links', self.prefs['hidden'])
        P.create_group(self.prefs, 'Everything')
        for name in list(self.group(P.UNGROUPED)['panels']):
            P.move_panel(self.prefs, name, 'Everything')
        self.assertNotIn(P.UNGROUPED, [g['name'] for g in self.prefs['groups']])
        P.move_panel(self.prefs, 'Links', P.UNGROUPED)
        self.assertEqual(self.group(P.UNGROUPED)['panels'], ['Links'])

    def test_group_state(self):
        self.assertIs(P.group_state(self.prefs, P.UNGROUPED), True)
        P.set_panel_visible(self.prefs, 'Links', False)
        self.assertIsNone(P.group_state(self.prefs, P.UNGROUPED))
        P.set_group_visible(self.prefs, P.UNGROUPED, False)
        self.assertIs(P.group_state(self.prefs, P.UNGROUPED), False)
        P.set_group_visible(self.prefs, P.UNGROUPED, True)
        self.assertIs(P.group_state(self.prefs, P.UNGROUPED), True)
        P.set_group_visible(self.prefs, P.ALWAYS_ON, False)
        self.assertIs(P.group_state(self.prefs, P.ALWAYS_ON), True)
        P.create_group(self.prefs, 'Empty')
        self.assertIs(P.group_state(self.prefs, 'Empty'), False)

    def test_load_defaults(self):
        path = os.path.join(self.temp, 'missing.json')
        self.assertEqual(P.load(path), P.defaults())
        for content in (u'{invalid', u'[]', u'null', u'{"version":2}',
                        u'{"version":1,"groups":[],"hidden":"Dev"}',
                        u'{"version":1,"groups":[{"name":null}],"hidden":[]}'):
            self.write('bad.json', content)
            self.assertEqual(P.load(os.path.join(self.temp, 'bad.json')), P.defaults())

    def test_save_load_roundtrip_and_replace_failure(self):
        path = os.path.join(self.temp, 'Bainona', 'panels.json')
        P.create_group(self.prefs, u'Office \u0645\u062c\u0645\u0648\u0639\u0629')
        P.move_panel(self.prefs, 'Links', u'Office \u0645\u062c\u0645\u0648\u0639\u0629')
        self.prefs['hidden'] = ['Electrical', 'Dev', 'Help']
        P.save(self.prefs, path)
        loaded = P.load(path)
        self.assertEqual(loaded['hidden'], ['Electrical'])
        self.assertEqual(len(loaded['groups']), 1)
        self.assertEqual(P.merge(loaded, self.panels)['groups'], self.prefs['groups'])
        P.save(loaded, path)  # Existing destination must be replaced as well.
        with io.open(path, 'rb') as stream:
            before = stream.read()
        replace = P._atomic_replace
        def fail(source, target):
            raise IOError('Simulated denied replacement')
        try:
            P._atomic_replace = fail
            with self.assertRaises(IOError):
                P.save(P.defaults(), path)
        finally:
            P._atomic_replace = replace
        with io.open(path, 'rb') as stream:
            self.assertEqual(stream.read(), before)
        self.assertEqual(os.listdir(os.path.dirname(path)), ['panels.json'])


class Object(object):
    def __init__(self, **values):
        self.__dict__.update(values)


class RibbonTests(unittest.TestCase):
    def setUp(self):
        self.records = P.discover_panels(EXT)
        self.panels = [Object(Source=Object(Title=p['title'], Id=''), Id='', IsVisible=True)
                       for p in self.records]
        self.tab = Object(Title='Bainona', Id='Bainona', Panels=self.panels)
        self.ribbon = Object(Tabs=[self.tab])
        self.old_get = R._get_ribbon
        R._get_ribbon = lambda: self.ribbon

    def tearDown(self):
        R._get_ribbon = self.old_get

    def test_hidden_panels_are_restored_and_locked_cannot_hide(self):
        applied, missing = R.apply_visibility(['Electrical', 'Dev', 'Help'])
        self.assertEqual(len(applied), 15)
        self.assertEqual(missing, [])
        index = [p['name'] for p in self.records].index('Electrical')
        self.assertFalse(self.panels[index].IsVisible)
        self.assertTrue(self.panels[0].IsVisible)
        self.assertTrue(self.panels[-1].IsVisible)
        R.apply_visibility([])
        self.assertTrue(all(p.IsVisible for p in self.panels))

    def test_title_id_case_and_missing(self):
        renamed = Object(Source=Object(Title='Display caption', Id=''), Id='')
        self.assertIs(R._find_panel([renamed], {'name': 'Folder', 'title': 'Display caption'}), renamed)
        self.panels[1].Source.Title = '  LINKS  '
        self.panels[2].Source.Title = 'Different title'
        self.panels[2].Source.Id = 'CustomCtrl_%Bainona%Views'
        applied, missing = R.apply_visibility(['Links', 'Views'])
        self.assertEqual(missing, [])
        self.assertFalse(self.panels[1].IsVisible)
        self.assertFalse(self.panels[2].IsVisible)
        self.panels[2].Source.Id = 'CustomCtrl_%Bainona%ViewsExtra'
        applied, missing = R.apply_visibility([])
        self.assertEqual(missing, ['Views'])
        self.ribbon.Tabs = []
        applied, missing = R.apply_visibility([])
        self.assertEqual(applied, [])
        self.assertEqual(len(missing), 15)

    def test_ambiguous_panels_and_api_failure_do_not_raise(self):
        self.panels.append(Object(Source=Object(Title='Links'), Id='', IsVisible=True))
        applied, missing = R.apply_visibility(['Links'])
        self.assertEqual(missing, ['Links'])
        class RefusesVisibility(object):
            Source = Object(Title='Electrical', Id='')
            Id = ''
            @property
            def IsVisible(self):
                return True
            @IsVisible.setter
            def IsVisible(self, value):
                raise RuntimeError('Unavailable property')
        index = [p['name'] for p in self.records].index('Electrical')
        self.panels[index] = RefusesVisibility()
        applied, missing = R.apply_visibility(['Electrical'])
        self.assertIn('Electrical', missing)
        self.assertIn('Dev', applied)


class StartupTests(unittest.TestCase):
    def test_one_shot_reload_and_failure_cleanup(self):
        class Event(object):
            def __init__(self):
                self.handlers = []
            def __iadd__(self, handler):
                self.handlers.append(handler)
                return self
            def __isub__(self, handler):
                self.handlers.remove(handler)
                return self
        app = Object(Idling=Event())
        registry, calls, warnings = {}, [], []
        envvars = types.ModuleType('pyrevit.coreutils.envvars')
        envvars.get_pyrevit_env_var = lambda key: registry.get(key)
        envvars.set_pyrevit_env_var = lambda key, value: registry.update({key: value})
        core = types.ModuleType('pyrevit.coreutils')
        core.envvars = envvars
        pyrevit = types.ModuleType('pyrevit')
        pyrevit.HOST_APP = Object(uiapp=app)
        pyrevit.script = Object(get_logger=lambda: Object(warning=warnings.append))
        class HandlerType(object):
            def __getitem__(self, event_type):
                def wrap(callback):
                    def invoke(sender, args):
                        return callback(sender, args)
                    return invoke
                return wrap
        system = types.ModuleType('System')
        system.EventHandler = HandlerType()
        events = types.ModuleType('Autodesk.Revit.UI.Events')
        events.IdlingEventArgs = object
        modules = {'pyrevit': pyrevit, 'pyrevit.coreutils': core,
                   'pyrevit.coreutils.envvars': envvars, 'System': system,
                   'Autodesk': types.ModuleType('Autodesk'),
                   'Autodesk.Revit': types.ModuleType('Autodesk.Revit'),
                   'Autodesk.Revit.UI': types.ModuleType('Autodesk.Revit.UI'),
                   'Autodesk.Revit.UI.Events': events}
        originals = dict((key, sys.modules.get(key)) for key in modules)
        old_apply, old_load = R.apply_visibility, P.load
        path = os.path.join(EXT, 'startup.py')
        with io.open(path, 'r', encoding='utf-8') as stream:
            code = compile(stream.read(), path, 'exec')
        try:
            sys.modules.update(modules)
            R.apply_visibility = lambda hidden: (calls.append(hidden) or ([], []))
            P.load = lambda: {'version': 1, 'groups': [], 'hidden': ['Electrical', 'Dev']}
            for unused in range(2):
                exec(code, {'__file__': path})
                self.assertEqual(len(app.Idling.handlers), 1)
                self.assertEqual(calls, [])  # Never apply to the old ribbon.
            app.Idling.handlers[0](app, None)
            self.assertEqual(calls, [['Electrical']])
            self.assertEqual(app.Idling.handlers, [])
            def fail(hidden):
                raise RuntimeError('Simulated ribbon failure')
            R.apply_visibility = fail
            exec(code, {'__file__': path})
            app.Idling.handlers[0](app, None)
            self.assertEqual(app.Idling.handlers, [])
            self.assertTrue(warnings)
            pyrevit.HOST_APP.uiapp = None
            exec(code, {'__file__': path})  # Registration failures also stay local.
            self.assertEqual(app.Idling.handlers, [])
        finally:
            R.apply_visibility, P.load = old_apply, old_load
            for key, value in originals.items():
                if value is None:
                    sys.modules.pop(key, None)
                else:
                    sys.modules[key] = value


if __name__ == '__main__':
    unittest.main(verbosity=2)
