# -*- coding: utf-8 -*-
"""Offline checks for the new Sheet Studio button (Sheets page, step 1 shell).

Runs with plain CPython, no Revit and no WPF:
- every XAML file in the button parses as XML;
- every UIe_* event handler named in XAML exists as a method in ssn_window.py
  (or is inherited from OABaseWindow in lib/bainona/wpf.py);
- bundle.yaml and script.py carry the same x.c.v.b version and the same
  pending-test line, and both declare the persistent engine;
- Sheets.panel/bundle.yaml lists the new button before col1, and the old
  button is titled "Sheet Studio (old)".
"""
import io
import os
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel')
BUTTON = os.path.join(PANEL, 'Sheet Studio Next.pushbutton')
OLD_BUNDLE = os.path.join(PANEL, 'col1.stack', 'Sheet Studio.pushbutton', 'bundle.yaml')
BASE_WINDOW = os.path.join(ROOT, 'Bainona-EG.extension', 'lib', 'bainona', 'wpf.py')

VERSION = '1.4.1.0'
PENDING = '[02.12.2026] pending test -- Sheets page rebuilt as an open window: search, collapsible filters, column menu, Sets'


def read(path):
    with io.open(path, encoding='utf-8') as stream:
        return stream.read()


def methods(path):
    return set(re.findall(r'^\s+def (\w+)\(self', read(path), re.M))


def xaml_files():
    return sorted(name for name in os.listdir(BUTTON) if name.endswith('.xaml'))


class SheetStudioNextTests(unittest.TestCase):
    def test_folder_has_expected_files(self):
        for name in ('script.py', 'bundle.yaml', 'icon.png', 'ssn_window.py', 'ssn_handler.py',
                     'ssn_session.py', 'SheetStudioNextUI.xaml'):
            self.assertTrue(os.path.isfile(os.path.join(BUTTON, name)), name)

    def test_xaml_parses(self):
        self.assertIn('SheetStudioNextUI.xaml', xaml_files())
        for name in xaml_files():
            ET.parse(os.path.join(BUTTON, name))

    def test_every_xaml_handler_exists(self):
        available = methods(os.path.join(BUTTON, 'ssn_window.py')) | methods(BASE_WINDOW)
        missing = []
        for name in xaml_files():
            for element in ET.parse(os.path.join(BUTTON, name)).getroot().iter():
                for attribute, value in element.attrib.items():
                    if value.startswith('UIe_') and value not in available:
                        missing.append('{0}: {1}="{2}"'.format(name, attribute, value))
        self.assertEqual(missing, [])

    def test_click_and_selection_handlers_are_named(self):
        # Every Click / SelectionChanged in the new XAML must go to a UIe_ handler.
        for name in xaml_files():
            for element in ET.parse(os.path.join(BUTTON, name)).getroot().iter():
                for attribute in ('Click', 'SelectionChanged'):
                    value = element.get(attribute)
                    if value is not None:
                        self.assertTrue(value.startswith('UIe_'), '{0}: {1}={2}'.format(name, attribute, value))

    def test_versions_match_and_pending_line_in_both(self):
        bundle = read(os.path.join(BUTTON, 'bundle.yaml'))
        script = read(os.path.join(BUTTON, 'script.py'))
        bundle_version = re.search(r'Version\s*=\s*([\d.]+)', bundle).group(1)
        script_version = re.search(r'Version\s*=\s*([\d.]+)', script).group(1)
        self.assertEqual(bundle_version, VERSION)
        self.assertEqual(script_version, VERSION)
        self.assertIn(PENDING, bundle)
        self.assertIn(PENDING, script)
        self.assertIn('02.12.2026', bundle)

    def test_persistent_engine_and_title(self):
        bundle = read(os.path.join(BUTTON, 'bundle.yaml'))
        script = read(os.path.join(BUTTON, 'script.py'))
        self.assertRegex(bundle, r'(?m)^title: Sheet Studio\s*$')
        self.assertRegex(bundle, r'(?m)^engine:\s*\n\s+persistent: true\s*$')
        self.assertRegex(script, r'(?m)^__persistentengine__ = True\s*$')

    def test_sheets_panel_layout(self):
        layout = re.findall(r'(?m)^\s*-\s*(.+?)\s*$', read(os.path.join(PANEL, 'bundle.yaml')))
        self.assertEqual(layout, ['Sheet Studio Next', 'col1'])

    def test_old_button_renamed_only(self):
        self.assertRegex(read(OLD_BUNDLE), r'(?m)^title: Sheet Studio \(old\)\s*$')
        self.assertIn('Version = 1.4.1.0', read(OLD_BUNDLE))

    def test_no_import_from_old_folder(self):
        for name in os.listdir(BUTTON):
            if name.endswith('.py'):
                source = read(os.path.join(BUTTON, name))
                self.assertNotRegex(source, r'(?m)^\s*(from|import)\s+ss_(window|sets|actions|dialogs)\b', name)

    def test_main_grid_wires_range_ticks(self):
        source = read(os.path.join(BUTTON, 'ssn_window.py'))
        self.assertIn('enable_range_tick(grid', source)


if __name__ == '__main__':
    unittest.main(verbosity=2)
