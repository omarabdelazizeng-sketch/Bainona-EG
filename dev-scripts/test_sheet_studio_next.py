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

VERSION = '1.12.0.0'
PENDING = '[02.12.2026] 1.5.0.0 -- Sheets page rebuilt as an open window: search, collapsible filters, column menu, Sets'
PENDING_EDITING = ('[02.12.2026] 1.5.0.0 -- Editing in the grid (text, Yes/No, Title block, Revisions on sheet), '
                   'multi-row edit and Ctrl+D, Preview changes and Apply in one undo step; '
                   'toolbar New sheet / Duplicate / Rename selected / Delete')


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
                     'ssn_session.py', 'SheetStudioNextUI.xaml', 'ssn_apply.py', 'ssn_preview.py',
                     'PreviewChangesUI.xaml'):
            self.assertTrue(os.path.isfile(os.path.join(BUTTON, name)), name)

    def test_xaml_parses(self):
        self.assertIn('SheetStudioNextUI.xaml', xaml_files())
        for name in xaml_files():
            ET.parse(os.path.join(BUTTON, name))

    def test_every_xaml_handler_exists(self):
        # Dialog classes live in several ssn_*.py files (ssn_preview, ssn_actions, ...).
        available = methods(BASE_WINDOW)
        for name in os.listdir(BUTTON):
            if name.startswith('ssn_') and name.endswith('.py'):
                available |= methods(os.path.join(BUTTON, name))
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
        self.assertIn(PENDING_EDITING, bundle)
        self.assertIn(PENDING_EDITING, script)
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

    def test_revisions_page_is_a_tab_with_its_own_host(self):
        controls = named(MAIN_XAML)
        for name in ('UI_tab_revisions', 'UI_page_revisions', 'UI_revisions_host'):
            self.assertIn(name, controls)
        self.assertEqual(controls['UI_tab_revisions'].get('Click'), 'UIe_page_changed')
        source = read(os.path.join(BUTTON, 'ssn_window.py'))
        self.assertNotRegex(source, r'(?m)^(import|from)\s+ssn_revisions\b')  # Loaded on first open only.
        self.assertIn('enable_range_tick(self.UI_table', read(os.path.join(BUTTON, 'ssn_revisions.py')))

    def test_preview_grid_wires_range_ticks(self):
        source = read(os.path.join(BUTTON, 'ssn_preview.py'))
        self.assertIn('enable_range_tick(grid', source)
        self.assertIn('can_tick=lambda row: row.CanSelect', source)


def named(path):
    return dict((element.get(X_NAME), element) for element in ET.parse(path).getroot().iter()
                if element.get(X_NAME))


X_NAME = '{http://schemas.microsoft.com/winfx/2006/xaml}Name'
MAIN_XAML = os.path.join(BUTTON, 'SheetStudioNextUI.xaml')


class SheetStudioEditingTests(unittest.TestCase):
    """Step 2: toolbar, editable grid, staged footer, preview, writer."""

    def test_toolbar_buttons_and_styles(self):
        controls = named(MAIN_XAML)
        expected = {'UI_btn_new': 'BrandPrimaryButton', 'UI_btn_duplicate': 'BrandSecondaryButton',
                    'UI_btn_rename': 'BrandSecondaryButton', 'UI_btn_delete': 'BrandDangerButton',
                    'UI_btn_sets': 'BrandSecondaryButton', 'UI_btn_refresh': 'BrandSecondaryButton'}
        for name, style in expected.items():
            self.assertIn(name, controls)
            self.assertIn(style, controls[name].get('Style'), name)
        order = [element.get(X_NAME) for element in controls['UI_toolbar_actions'].iter()
                 if element.get(X_NAME)]
        self.assertEqual(order, ['UI_toolbar_actions', 'UI_btn_new', 'UI_btn_duplicate', 'UI_btn_rename',
                                 'UI_btn_delete', 'UI_btn_convert', 'UI_btn_sets', 'UI_btn_excel'])
        for name in ('UI_btn_new', 'UI_btn_duplicate', 'UI_btn_rename', 'UI_btn_delete', 'UI_btn_sets'):
            self.assertEqual(controls[name].get('ToolTipService.ShowOnDisabled'), 'True', name)

    def test_footer_staging_controls(self):
        controls = named(MAIN_XAML)
        for name in ('UI_staged_count', 'UI_blocked_count', 'UI_btn_discard', 'UI_btn_preview', 'UI_btn_apply'):
            self.assertIn(name, controls)
        self.assertIn('BrandPrimaryButton', controls['UI_btn_apply'].get('Style'))
        self.assertNotIn('Visibility', controls['UI_btn_apply'].attrib)  # Visible always, disabled at 0.

    def test_grid_is_editable_with_edit_events(self):
        grid = named(MAIN_XAML)['UI_sheets_grid']
        self.assertEqual(grid.get('IsReadOnly'), 'False')
        for event, handler in (('BeginningEdit', 'UIe_begin_edit'), ('PreparingCellForEdit', 'UIe_prepare_edit'),
                               ('CellEditEnding', 'UIe_end_edit'), ('PreviewTextInput', 'UIe_grid_text'),
                               ('PreviewKeyDown', 'UIe_grid_key')):
            self.assertEqual(grid.get(event), handler)
        source = read(MAIN_XAML)
        for member in ('SortMemberPath="Number"', 'SortMemberPath="Name"', 'SortMemberPath="TitleBlock"',
                       'SortMemberPath="Revisions"', 'SortMemberPath="CurrentRevision"'):
            self.assertIn(member, source)
        # Staged / blocked / read-only colours come from theme tokens.
        for token in ('BrandAccentSoft', 'BrandDanger', 'BgAlt'):
            self.assertIn('{DynamicResource ' + token + '}', source)

    def test_new_xaml_uses_theme_tokens_only(self):
        for name in ('SheetStudioNextUI.xaml', 'PreviewChangesUI.xaml', 'RevisionsPageUI.xaml', 'NewRevisionUI.xaml',
                     'RemoveCloudsUI.xaml'):
            source = read(os.path.join(BUTTON, name))
            self.assertNotRegex(source, r'="#[0-9A-Fa-f]{3,8}"', name)
            self.assertNotRegex(source, r'="(White|Black)"', name)

    def test_preview_dialog_columns(self):
        root = ET.parse(os.path.join(BUTTON, 'PreviewChangesUI.xaml')).getroot()
        headers = [element.get('Header') for element in root.iter() if element.get('Header')]
        self.assertEqual(headers, ['Sheet number', 'Sheet name', 'Field', 'Current', 'New', 'Status'])
        controls = named(os.path.join(BUTTON, 'PreviewChangesUI.xaml'))
        for name in ('UI_preview_grid', 'UI_pill_changes', 'UI_pill_blocked', 'UI_btn_apply'):
            self.assertIn(name, controls)

    def test_window_calls_codex_actions_lazily(self):
        source = read(os.path.join(BUTTON, 'ssn_window.py'))
        self.assertNotRegex(source, r'(?m)^(import|from)\s+ssn_actions\b')
        for call in ('ssn_new_sheets.ask(self,', 'ssn_actions.duplicate_request(self,',
                     'ssn_actions.rename_edits(self,', 'ssn_actions.delete_request(self,'):
            self.assertIn(call, source)
        self.assertEqual(source.count("self._submit_write(('apply',"), 1)  # Rename uses it too.
        self.assertIn('validate_sheet_edits(self._all_data', source)

    def test_handler_dispatch(self):
        source = read(os.path.join(BUTTON, 'ssn_handler.py'))
        self.assertNotRegex(source, r'(?m)^(import|from)\s+ssn_writes\b')
        self.assertIn("elif action == 'apply':", source)
        self.assertIn('action not in ssn_writes.ACTIONS', source)
        self.assertIn('ssn_writes.run(uidoc, request[:-1])', source)
        self.assertIn("result['new_ids'] = list(report['new_ids'])", source)

    def test_every_control_used_in_code_exists_in_its_xaml(self):
        files = {'ssn_window.py': ('SheetStudioNextUI.xaml', 'SaveSetUI.xaml', 'PickSetUI.xaml'),
                 'ssn_actions.py': ('DuplicateNextUI.xaml', 'RenameNextUI.xaml',
                                    'DeleteNextUI.xaml'),
                 'ssn_preview.py': ('PreviewChangesUI.xaml',),
                 'ssn_revisions.py': ('RevisionsPageUI.xaml',),
                 'ssn_revisions_dialogs.py': ('NewRevisionUI.xaml', 'RemoveCloudsUI.xaml')}
        for code, xamls in files.items():
            known = set(name for xaml in xamls for name in named(os.path.join(BUTTON, xaml)))
            used = set(re.findall(r'self\.(UI_\w+)', read(os.path.join(BUTTON, code))))
            self.assertEqual(sorted(used - known), [], code)

    def test_rename_preview_never_enters_edit_mode(self):
        # Items.Refresh() raises while a row is in edit mode; ticking refreshes on every click.
        self.assertRegex(read(os.path.join(BUTTON, 'RenameNextUI.xaml')), r'x:Name="UI_preview"[^>]*IsReadOnly="True"')

    def test_toolbar_writers_are_safe(self):
        writes, duplicate, delete = (read(os.path.join(BUTTON, name)) for name in
                                     ('ssn_writes.py', 'ssn_duplicate.py', 'ssn_delete.py'))
        self.assertIn("ACTIONS = ('new_sheets', 'convert', 'duplicate', 'delete', 'link_save', 'link_remove', 'link_sync',\n"
                      "           'revision_new', 'clouds_remove')", writes)
        for source in (writes, duplicate, delete):
            self.assertNotRegex(source, r'\.(Commit|Assimilate)\(\)')
            self.assertNotIn('DeleteWarning', source)
        for source in (duplicate, delete):
            self.assertIn('_blocked_reason(doc,', source)
        # The active view is left before the transaction opens.
        self.assertLess(delete.index('switch_error = _switch_active('), delete.index('run_group(doc,'))
        # Equal box centres moved the drawing by 2 ft; Create refused parts of a split schedule.
        self.assertIn('SetBoxCenter(_aligned_center(', duplicate)
        self.assertNotIn('ScheduleSheetInstance.Create', duplicate)
        self.assertIn('revision.Issued', read(os.path.join(BUTTON, 'ssn_apply.py')))

    def test_writer_is_one_undo_step_with_read_back(self):
        source = read(os.path.join(BUTTON, 'ssn_apply.py'))
        self.assertIn("GROUP_NAME = 'Sheet Studio: apply edits'", source)
        self.assertIn('DB.TransactionGroup(doc, GROUP_NAME)', source)
        for call in ('assimilate(group)', 'commit(tx)', 'safe_rollback(', '.ChangeTypeId(',
                     '.SetAdditionalRevisionIds(', 'GetAdditionalRevisionIds()', 'validate_sheet_edits('):
            self.assertIn(call, source)
        self.assertNotRegex(source, r'\.(Commit|Assimilate)\(\)')
        self.assertNotIn('DeleteWarning', source)
        self.assertNotIn('PublishCoordinates', source)


if __name__ == '__main__':
    unittest.main(verbosity=2)
