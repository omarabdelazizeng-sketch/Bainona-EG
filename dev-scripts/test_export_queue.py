#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Actual Export List output contracts; no Revit, WPF or extra packages."""
import copy
import datetime
import io
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona.export_queue import (build_export_rows, group_pdf_rows,
                                  queue_to_jobs, resolve_root,
                                  select_export_sources, source_key)


def source(eid, number='A-101', name='Floor plan', ticked=False, **extra):
    result = {'id': eid, 'unique_id': 'uid-{0}'.format(eid), 'number': number,
              'name': name, 'size': 'A1', 'ticked': ticked, 'params': {}}
    result.update(extra)
    return result


def queue(sources, formats=None, template='{Sheet Number} - {Sheet Name}',
          folders=None, root='', overrides=None, specs=None, policy='overwrite'):
    return build_export_rows(sources, formats or ['pdf'], template,
                             folders or {}, root, overrides or {}, specs or [], policy)


class ExportQueueTests(unittest.TestCase):
    def test_empty_tokens_drop_adjacent_separators_without_changing_name_values(self):
        row = source(1, '', '00 - Zero Level', view_type='FloorPlan')
        for pattern, expected in (
                ('{Sheet Number} - {Sheet Name}', '00 - Zero Level'),
                ('{View Type} - {Sheet Number} - {Sheet Name}', 'FloorPlan - 00 - Zero Level'),
                ('{Sheet Name} - {Sheet Number} - {Current Revision}', '00 - Zero Level'),
                ('{Sheet Number} - Issue - {Sheet Name}', 'Issue - 00 - Zero Level'),
                ('{Current Revision}_{Sheet Number}_{Sheet Name}', '00 - Zero Level'),
                ('{Sheet Number}.{Sheet Name}.{Current Revision}', '00 - Zero Level')):
            with self.subTest(pattern=pattern):
                self.assertEqual(queue([row], template=pattern)[0]['stem'], expected)
        rows = queue([row, source(2, '', '00 - Zero Level', view_type='CeilingPlan')],
                     template='{View Type} - {View Name}')
        self.assertFalse(any(r['has_collision'] for r in rows))
        self.assertEqual(rows[0]['stem'], 'FloorPlan - 00 - Zero Level')

    def test_arabic_filenames_survive_and_inputs_are_detached(self):
        sources = [source(1, name=u'مخطط الدور الأرضي')]
        before = copy.deepcopy(sources)
        rows = queue(sources)
        self.assertEqual(rows[0]['filename'], u'A-101 - مخطط الدور الأرضي.pdf')
        self.assertEqual(rows[0]['status'], 'Ready')
        self.assertEqual(sources, before)
        rows[0]['member_ids'].append(999)
        self.assertEqual(sources, before)

    def test_duplicate_names_are_blocked_case_insensitively(self):
        rows = queue([source(1, 'A*01'), source(2, 'a:01')], template='{Sheet Number}')
        self.assertTrue(all(row['has_collision'] for row in rows))
        self.assertTrue(all(row['status'] == 'Duplicate name' for row in rows))
        self.assertIn('multiple files', rows[0]['problem'])
        with self.assertRaises(ValueError):
            queue_to_jobs(rows)

    def test_override_is_per_unique_id_and_format_and_is_literal(self):
        rows = queue([source(1)], ['pdf', 'dwg'], overrides={'uid-1|pdf': 'Manual {name}.PDF'})
        self.assertEqual(rows[0]['stem'], 'Manual {name}')
        self.assertTrue(rows[0]['override'])
        self.assertEqual(rows[1]['stem'], 'A-101 - Floor plan')
        self.assertEqual(rows[0]['key'], 'uid-1|pdf')

    def test_root_length_is_part_of_path_budget(self):
        rows = queue([source(1)], root='C:/' + 'long' * 65)
        self.assertEqual(rows[0]['status'], 'Too long')
        self.assertIn('Path length', rows[0]['problem'])

    def test_per_format_folders_and_extensions(self):
        rows = queue([source(1)], ['pdf', 'dwg'], folders={'pdf': '02 PDF', 'dwg': '01 CAD'})
        self.assertEqual([row['folder'] for row in rows], ['02 PDF', '01 CAD'])
        self.assertEqual([row['filename'][-4:] for row in rows], ['.pdf', '.dwg'])
        self.assertTrue(all(row['status'] == 'Ready' for row in rows))

    def test_ticked_vs_visible_rule_never_considers_hidden_ticks(self):
        visible = [source(1), source(2, 'A-102', ticked=True), source(3, 'A-103')]
        self.assertEqual([row['id'] for row in select_export_sources(visible)], [2])
        self.assertEqual(len(queue(visible, ['pdf', 'dwg'])), 2)
        # Hidden ticks are absent from the visible list: use all remaining rows.
        visible = [visible[0], visible[2]]
        self.assertEqual([row['source_id'] for row in queue(visible)], [1, 3])
        self.assertEqual(queue([]), [])

    def test_loaded_parameters_and_project_revision_view_tokens(self):
        specs = [{'key': 'guid:author', 'name': 'Author', 'label': 'Author'}]
        row = source(1, current_revision='C02', revision_date='2026-11-16',
                     project_number='P10', project_name='Hospital', view_type='FloorPlan',
                     params={'guid:author': u'عمر'})
        template = '{Author}_{Current Revision}_{Project Number}_{View Name}_{View Type}'
        rows = queue([row], template=template, specs=specs)
        self.assertEqual(rows[0]['stem'], u'عمر_C02_P10_Floor plan_FloorPlan')

    def test_unknown_tokens_are_visible_blockers(self):
        rows = queue([source(1)], template='{Unknown}')
        self.assertEqual(rows[0]['status'], 'Failed')
        self.assertIn('Unknown token', rows[0]['problem'])

    def test_unsafe_relative_folder_is_blocked(self):
        row = queue([source(1)], folders={'pdf': '../outside'})[0]
        self.assertEqual(row['status'], 'Failed')
        self.assertIn('traversal', row['problem'])

    def test_existing_file_policies_and_clashes_with_existing_files(self):
        directory = tempfile.mkdtemp(prefix='bainona-queue-')
        try:
            with io.open(os.path.join(directory, 'A-101.pdf'), 'w', encoding='utf-8') as stream:
                stream.write('old')
            skipped = queue([source(1)], root=directory,
                            template='{Sheet Number}', policy='skip')[0]
            self.assertEqual(skipped['status'], 'Skipped')
            self.assertEqual(skipped['problem'], '')
            self.assertTrue(skipped['notes'])
            self.assertEqual(len(queue_to_jobs([skipped])), 1)
            self.assertEqual(queue([source(1)], root=directory,
                                   template='{Sheet Number}', policy='suffix')[0]['stem'], 'A-101 (2)')
            for policy in ('overwrite', 'skip', 'suffix'):
                rows = queue([source(1), source(2)], root=directory,
                             template='{Sheet Number}', policy=policy)
                self.assertTrue(all(row['has_collision'] for row in rows))
                self.assertTrue(all(row['status'] == 'Duplicate name' for row in rows))
        finally:
            shutil.rmtree(directory)

    def test_image_type_sets_the_extension_and_finds_the_existing_file(self):
        folder = tempfile.mkdtemp()
        try:
            open(os.path.join(folder, 'A-101.jpg'), 'w').close()
            rows = build_export_rows([source(1)], ['image'], '{Sheet Number}', {}, folder, existing_policy='skip',
                                     format_options={'image': {'image_type': 'JPEG'}})
            self.assertEqual((rows[0]['filename'], rows[0]['action']), ('A-101.jpg', 'skip'))
            rows = build_export_rows([source(1)], ['image'], '{Sheet Number}', {}, folder, existing_policy='skip')
            self.assertEqual((rows[0]['filename'], rows[0]['action']), ('A-101.png', 'export'))
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_combined_pdf_is_one_file_with_ordered_members(self):
        sources = [source(3), source(1), source(2)]
        # Per-source collision is irrelevant when those members make one PDF.
        rows = group_pdf_rows(queue(sources), sources, 'combined', root='C:/Issue Set')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['member_ids'], [3, 1, 2])
        self.assertEqual(rows[0]['stem'], 'Issue Set combined')
        self.assertEqual(rows[0]['status'], 'Ready')
        jobs = queue_to_jobs(rows, {'pdf': {'color_depth': 'Grayscale'}})
        self.assertEqual(jobs[0]['options']['color_depth'], 'Grayscale')
        self.assertEqual(jobs[0]['row_keys'], ['uid-3|pdf', 'uid-1|pdf', 'uid-2|pdf',
                                             'group:Issue Set combined|pdf'])

    def test_grouped_pdf_empty_values_and_member_order_and_dwg_are_retained(self):
        sources = [source(1, 'A-1', params={'group': 'Arch'}),
                   source(2, 'A-2', params={'group': ''}),
                   source(3, 'A-3', params={'group': 'Arch'})]
        rows = group_pdf_rows(queue(sources, ['pdf', 'dwg']), sources,
                              'grouped', 'group', 'C:/Issue')
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]['member_ids'], [1, 3])
        self.assertEqual(rows[1]['stem'], 'Ungrouped')
        self.assertEqual([row['format'] for row in rows[2:]], ['dwg', 'dwg', 'dwg'])

    def test_grouped_pdf_names_carry_the_parameter_prefix(self):
        sources = [source(1, 'A-1', params={'group': '01'}), source(2, 'A-2', params={'group': ''})]
        rows = group_pdf_rows(queue(sources), sources, 'grouped', 'group', 'C:/Issue',
                              group_label='Current Revision')
        self.assertEqual([row['stem'] for row in rows], ['Rev 01', 'Ungrouped'])
        rows = group_pdf_rows(queue(sources), sources, 'grouped', 'group', 'C:/Issue',
                              group_label='Discipline')
        self.assertEqual(rows[0]['stem'], 'Discipline 01')

    def test_grouped_pdf_sanitized_group_clashes_are_blocked(self):
        sources = [source(1, params={'group': 'A*B'}), source(2, params={'group': 'A:B'})]
        rows = group_pdf_rows(queue(sources), sources, 'grouped', 'group')
        self.assertTrue(all(row['has_collision'] for row in rows))

    def test_group_override_and_individual_selection(self):
        sources = [source(1), source(2)]
        rows = group_pdf_rows(queue(sources), sources, 'combined', root='C:/Issue',
                              overrides={'group:Issue combined|pdf': 'Renamed'})
        self.assertEqual(rows[0]['stem'], 'Renamed')
        rows[0]['is_selected'] = False
        self.assertEqual(queue_to_jobs(rows), [])

    def test_date_root_resolves_only_supported_tokens(self):
        self.assertEqual(resolve_root('C:/{yyyy}-{MM}-{dd}', datetime.datetime(2026, 11, 16)),
                         'C:/2026-11-16')
        self.assertEqual(source_key(source(1), 'PDF'), 'uid-1|pdf')


if __name__ == '__main__':
    unittest.main()
