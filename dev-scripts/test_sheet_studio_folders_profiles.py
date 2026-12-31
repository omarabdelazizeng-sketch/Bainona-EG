#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P3b offline acceptance: routing, tree edits, directory safety and profiles."""
import copy
import datetime
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona import folder_tree as F, export_profiles as P
from bainona.export_queue import build_export_rows, group_pdf_rows, DEFAULT_TEMPLATE


def source(uid='one', sid=1, group=''):
    return {'id': sid, 'unique_id': uid, 'number': 'A-101', 'name': 'Plan',
            'token_values': {'Sheet Group': group}, 'params': {}}


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.tree = F.FolderTreeProfile(folder_templates=['CAD', 'PDF'],
                                        format_defaults={'pdf': 'PDF', 'dwg': 'CAD'})

    def test_override_format_default_root_and_subfolder_toggle(self):
        row = source()
        self.tree.source_overrides['one|pdf'] = 'Special'
        self.assertEqual(F.resolve_folder_for_source(self.tree, row, 'pdf'), 'Special')
        self.assertEqual(F.resolve_folder_for_source(self.tree, row, 'dwg'), 'CAD')
        self.assertEqual(F.resolve_folder_for_source(self.tree, row, 'xlsx'), '')
        self.assertEqual(F.resolve_folder_for_source(self.tree, row, 'dwg', subfolder_per_format=False), '')
        self.assertEqual(F.resolve_folder_for_source(self.tree, row, 'pdf', subfolder_per_format=False), 'Special')
        self.tree.source_overrides['one|pdf'] = ''
        self.assertEqual(F.resolve_folder_for_source(self.tree, row, 'pdf'), '')

    def test_legacy_override_still_reads_and_format_specific_override_wins(self):
        self.tree.source_overrides = {'one': 'Legacy', 'one|pdf': 'PDF only'}
        self.assertEqual(F.resolve_folder_for_source(self.tree, source(), 'pdf'), 'PDF only')
        self.assertEqual(F.resolve_folder_for_source(self.tree, source(), 'dwg'), 'Legacy')

    def test_queue_resolves_tokens_per_file_and_reports_empty_error(self):
        self.tree.format_defaults['pdf'] = '{yyyy}-{MM}-{dd} {Purpose}/{Sheet Group}/PDF'
        today = datetime.datetime.now()  # date tokens always come from the clock
        context = {'Purpose': 'Tender'}
        with tempfile.TemporaryDirectory() as root:
            rows = build_export_rows([source(group='Architecture'), source('two', 2)], ['pdf'],
                                     DEFAULT_TEMPLATE, {}, root, folder_tree=self.tree,
                                     context_tokens=context)
            self.assertEqual(rows[0]['folder'], today.strftime('%Y-%m-%d') + ' Tender/Architecture/PDF')
            self.assertEqual(rows[1]['folder'], today.strftime('%Y-%m-%d') + ' Tender/PDF')
            self.tree.empty_value_rule = F.EMPTY_RULE_ERROR
            row = build_export_rows([source()], ['pdf'], DEFAULT_TEMPLATE, {}, root,
                                    folder_tree=self.tree, context_tokens=context)[0]
            self.assertIn('empty value', row['problem'])
            self.tree.empty_value_rule = F.EMPTY_RULE_FALLBACK
            self.assertIn('Unassigned', F.resolve_folder_for_source(self.tree, source(), 'pdf', context))

    def test_invalid_folder_input_never_gets_normalised_into_a_safe_path(self):
        for value in ('/outside', '\\outside', 'C:/outside', '../bad', 'a/../b',
                      'a:b', 'a*', 'CON', 'trailing.', 'trailing ', 'a\x00b', '{broken', '{}'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                F.resolve_folder_template(value)
        for name in ('PDF', 'pdf', '..', '/absolute', 'a/b', ''):
            with self.subTest(name=name), self.assertRaises(ValueError):
                F.edit_folder(self.tree, name=name)
        self.assertEqual(F.resolve_folder_template('{guid:identity}', row={
            'params': {'guid:identity': 'Architecture'}}), 'Architecture')

    def test_edit_copy_rename_subtree_rewrites_assignments_and_delete_goes_to_root(self):
        self.tree.folder_templates.append('PDF/Plans')
        self.tree.source_overrides['one|pdf'] = 'PDF/Plans'
        renamed = F.edit_folder(self.tree, 'PDF', 'Documents', 'rename')
        self.assertEqual(self.tree.source_overrides['one|pdf'], 'PDF/Plans')
        self.assertEqual(renamed.source_overrides['one|pdf'], 'Documents/Plans')
        self.assertEqual(renamed.format_defaults['pdf'], 'Documents')
        deleted = F.edit_folder(renamed, 'Documents', action='delete')
        self.assertEqual(deleted.format_defaults['pdf'], '')
        self.assertEqual(deleted.source_overrides['one|pdf'], '')

    def test_creation_list_is_planned_rows_and_parents_only(self):
        # Templates, format defaults and empty_folders stay in the profile but
        # never create folders: only folders that receive a planned file do.
        self.tree.folder_templates = ['{yyyy} {Purpose}/Empty', 'PDF/{Sheet Group}/Plans']
        self.tree.empty_folders = ['Reports/Archive']
        folders = F.get_folders_to_create(['PDF/Architecture/Plans'])
        self.assertEqual(folders, ['PDF', 'PDF/Architecture', 'PDF/Architecture/Plans'])
        self.assertEqual(self.tree.empty_folders, ['Reports/Archive'])
        with self.assertRaises(ValueError):
            F.get_folders_to_create(['../outside'])

    def test_creation_preflight_rejects_escape_and_file_folder_clashes(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(F.creation_paths(root, ['Reports']), [os.path.join(os.path.realpath(root), 'Reports')])
            self.assertFalse(os.path.exists(os.path.join(root, 'Reports')))
            with self.assertRaises(ValueError):
                F.creation_paths(root, ['Reports.pdf/Child'], ['Reports.pdf'])
            with open(os.path.join(root, 'occupied'), 'w') as stream:
                stream.write('existing')
            with self.assertRaises(ValueError):
                F.creation_paths(root, ['occupied'])
            realpath = os.path.realpath
            with mock.patch.object(F.os.path, 'realpath', side_effect=lambda p: realpath(root + '-outside')
                                   if p.endswith('Junction') else realpath(p)):
                with self.assertRaises(ValueError):
                    F.creation_paths(root, ['Junction'])

    def test_combined_pdf_does_not_discard_member_folder_errors(self):
        self.tree.source_overrides['two|pdf'] = 'Other'
        sources = [source(), source('two', 2)]
        with tempfile.TemporaryDirectory() as root:
            rows = build_export_rows(sources, ['pdf'], DEFAULT_TEMPLATE, {}, root, folder_tree=self.tree)
            combined = group_pdf_rows(rows, sources, 'combined', root=root)[0]
            self.assertIn('different folders', combined['problem'])

    def test_file_folder_collision_blocks_queue_row(self):
        # A configured-but-unused folder creates nothing, so it cannot clash (T2).
        self.tree.folder_templates.append('PDF/A-101 - Plan.pdf/Child')
        with tempfile.TemporaryDirectory() as root:
            row = build_export_rows([source()], ['pdf'], DEFAULT_TEMPLATE, {}, root, folder_tree=self.tree)[0]
            self.assertEqual(row['problem'], '')
            # A folder that really receives a file may not equal another planned file.
            self.tree.source_overrides['two|pdf'] = 'PDF/A-101 - Plan.pdf/Child'
            rows = build_export_rows([source(), source('two', 2)], ['pdf'], DEFAULT_TEMPLATE, {}, root,
                                     folder_tree=self.tree)
            self.assertIn('file and folder share', rows[0]['problem'] + rows[1]['problem'])


class ProfileWorkflowTests(unittest.TestCase):
    def test_save_as_overwrite_delete_and_case_insensitive_name_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = P.default_profile()
            settings['folder_tree']['source_overrides']['one|pdf'] = 'Review'
            name = P.save_as_name('Tender', P.list_profiles(directory))
            P.save_profile(name, settings, directory)
            with self.assertRaises(ValueError):
                P.save_as_name('tender', P.list_profiles(directory))
            self.assertEqual(P.save_as_name('tender', P.list_profiles(directory), True), 'Tender')
            settings['root'] = 'C:/Issue'
            P.save_profile('tender', settings, directory)
            self.assertEqual(P.list_profiles(directory), [P.OFFICE_DEFAULT, 'Tender'])
            self.assertEqual(P.load_profile('Tender', directory)[0], settings)
            P.delete_profile('Tender', directory)
            self.assertEqual(P.load_last_profile(directory)[0], P.OFFICE_DEFAULT)
            for name in ('', ' ', 'CON', 'NUL.txt', 'a/b', 'a:b', 'trailing.', 'Office default'):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    P.save_as_name(name, [])

    def test_dirty_caption_includes_every_setting_and_source_switch_is_not_dirty(self):
        saved = P.default_profile()
        self.assertEqual(P.profile_caption('Tender', copy.deepcopy(saved), saved), 'Tender')
        changes = [('formats', ['pdf', 'dwg']), ('root', 'C:/Issue'), ('separator', '_'),
                   ('subfolder_per_format', False), ('report_csv', False), ('open_folder', True),
                   ('existing_policy', 'skip')]
        for key, value in changes:
            settings = copy.deepcopy(saved)
            settings[key] = value
            self.assertEqual(P.profile_caption('Tender', settings, saved), 'Tender *', key)
        for key, subkey, value in [('pdf_options', 'color_depth', 'Grayscale'),
                                    ('dwg_options', 'export_xrefs', False),
                                    ('dwg_options', 'clean_viewport_frames', True),
                                    ('dwg_options', 'clean_outside_titleblock', True),
                                    ('name_templates', 'views', '{View Name}'),
                                    ('folder_tree', 'source_overrides', {'one|pdf': ''})]:
            settings = copy.deepcopy(saved)
            settings[key][subkey] = value
            self.assertTrue(P.profile_is_dirty(settings, saved), (key, subkey))
        settings = copy.deepcopy(saved)
        settings['name_template'] = settings['name_templates']['views']
        self.assertFalse(P.profile_is_dirty(settings, saved))

    def test_legacy_profile_migrates_folders_and_corrupt_tree_recovers_visibly(self):
        normalized, message = P.normalize_profile({'folder_by_format': {'pdf': 'Old PDF', 'dwg': 'Old CAD'}})
        self.assertFalse(message)
        self.assertEqual(normalized['folder_tree']['format_defaults']['pdf'], 'Old PDF')
        for bad in ({'folder_templates': ['../outside']}, {'source_overrides': {'one': []}},
                    {'folder_templates': ['PDF', 'pdf']}, {'schema_version': 'oops'}):
            normalized, message = P.normalize_profile({'folder_tree': bad})
            self.assertTrue(message)
            self.assertEqual(normalized, P.default_profile())

    def test_folder_restore_remains_tolerant_of_corrupt_values_and_version(self):
        tree = F.restore_profile_json({'schema_version': 'broken',
                                       'folder_templates': ['Valid', None, '../outside'],
                                       'source_overrides': {'uid|pdf': [], 'good|pdf': ''}})
        self.assertEqual(tree.folder_templates, ['Valid'])
        self.assertEqual(tree.source_overrides, {'good|pdf': ''})


# The export folder tests ran the retired button's _do_export; since 1.77.0 they run
# the new button's ssn_export_run.run in test_ssn_safety.ExportFolderTests.


if __name__ == '__main__':
    unittest.main()
