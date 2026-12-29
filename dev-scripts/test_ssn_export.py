# -*- coding: utf-8 -*-
"""Offline tests for the Sheet Studio Export page: planning, file ticks, results and layout wiring."""
import ast
import json
import os
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
TOOL = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel', 'Sheet Studio Next.pushbutton')
sys.path[:0] = [os.path.join(ROOT, 'Bainona-EG.extension', 'lib'), TOOL]

import ssn_export_plan as plan  # noqa: E402
import ssn_export_run as run  # noqa: E402
from bainona.export_profiles import default_profile, normalize_profile, profile_is_dirty  # noqa: E402
from bainona.sheet_export import ExportJob  # noqa: E402

SPECS = [{'key': 'p:zone', 'label': 'Zone', 'name': 'Zone'}, {'key': 'p:pack', 'label': 'Package', 'name': 'Package'}]
X = 'D:\\Exports'


def _read(name):
    with open(os.path.join(TOOL, name), 'r', encoding='utf-8-sig') as stream:
        return stream.read()


def sheet(sid, number, name='PLAN', **more):
    data = {'id': sid, 'unique_id': 'u{0}'.format(sid), 'number': number, 'name': name, 'params': {},
            'current_revision': '', 'title_block': 'A1'}
    data.update(more)
    return data


def settings(**values):
    return plan.overlay_settings(default_profile(), dict({'root': X}, **values))


def rows_for(sheets, ticked, chosen=None, skipped=(), overrides=None):
    chosen = chosen or settings(formats=['pdf', 'dwg'])
    return plan.build_rows(sheets, chosen, X, ticked, skipped, overrides or {}, SPECS, {})


SHEETS = [sheet(1, 'A-101'), sheet(2, 'A-102'), sheet(3, 'A-103')]


class SettingsTests(unittest.TestCase):
    def test_what_the_page_does_not_show_survives(self):
        saved = default_profile()
        saved.update({'formats': ['dwf', 'pdf', 'ifc'], 'separator': ' ~ ', 'report_csv': False})
        saved['issue_options']['record'] = True
        saved['name_templates']['views'] = '{View Name}!'
        saved['ifc_options']['ids_path'] = 'D:\\x.ids'
        out = plan.overlay_settings(saved, {'formats': ['dwg'], 'name_template': '{Sheet Number}',
                                            'pdf_options': {'mode': 'combined'}, 'root': X})
        self.assertEqual(out['formats'], ['dwf', 'ifc', 'dwg'])
        for key in ('separator', 'report_csv', 'issue_options', 'ifc_options', 'folder_tree', 'folder_by_format'):
            self.assertEqual(out[key], saved[key], key)
        self.assertEqual(out['name_templates'], {'sheets': '{Sheet Number}', 'views': '{View Name}!'})
        self.assertEqual(out['pdf_options']['raster_quality'], saved['pdf_options']['raster_quality'])
        self.assertEqual(saved['formats'], ['dwf', 'pdf', 'ifc'])  # The saved copy is not touched.
        self.assertEqual(normalize_profile(out)[1], '')

    def test_no_change_is_not_dirty(self):
        saved = default_profile()
        self.assertFalse(profile_is_dirty(plan.overlay_settings(saved, {'formats': ['pdf']}), saved))

    def test_format_off_and_on_gives_the_same_profile(self):
        for saved_formats in (['pdf', 'dwg'], ['dwf', 'dwg', 'pdf']):
            saved = dict(default_profile(), formats=saved_formats)
            off = plan.overlay_settings(saved, {'formats': ['dwg']}, saved_formats)
            on = plan.overlay_settings(off, {'formats': ['pdf', 'dwg']}, saved_formats)
            self.assertEqual(on['formats'], saved_formats)
            self.assertFalse(profile_is_dirty(on, saved))

    def test_missing_note(self):
        self.assertEqual(plan.missing_note(default_profile()), '')
        saved = default_profile()
        saved['formats'] = ['pdf', 'dwf', 'ifc']
        saved['issue_options']['record'] = True
        note = plan.missing_note(saved)
        self.assertIn('DWF and IFC', note)
        self.assertIn('not recorded', note)

    def test_needed_params(self):
        chosen = settings(formats=['pdf'], name_template='{Sheet Number} {Zone}',
                          pdf_options={'mode': 'grouped', 'group_parameter': 'p:pack'})
        self.assertEqual(plan.needed_params(chosen, SPECS), ['p:zone', 'p:pack'])
        chosen['pdf_options']['mode'] = 'combined'
        self.assertEqual(plan.needed_params(chosen, SPECS), ['p:zone'])


class TickTests(unittest.TestCase):
    def tick(self, keys, value, ticked, skipped, joined=(), mode='per_sheet'):
        chosen = settings(formats=['pdf', 'dwg'], pdf_options={'mode': mode})
        rows = [row for row in rows_for(SHEETS, ticked, chosen, skipped) if row['key'] in keys]
        self.assertEqual(len(rows), len(keys))
        return plan.set_file_ticks(rows, value, ticked, skipped, ['pdf', 'dwg'], joined)

    def test_one_file_of_an_unticked_sheet(self):
        self.assertEqual(self.tick(['u1|dwg'], True, set(), set()), ({1}, {'u1|pdf'}))

    def test_both_files(self):
        self.assertEqual(self.tick(['u1|pdf', 'u1|dwg'], True, set(), set()), ({1}, set()))

    def test_untick_one_then_the_last(self):
        ticked, skipped = self.tick(['u1|pdf'], False, {1, 2}, set())
        self.assertEqual((ticked, skipped), ({1, 2}, {'u1|pdf'}))
        self.assertEqual(self.tick(['u1|dwg'], False, ticked, skipped), ({2}, set()))

    def test_dwg_tick_with_a_combined_pdf(self):
        # Ticking adds the sheet to the PDF; unticking the DWG keeps it there.
        self.assertEqual(self.tick(['u1|dwg'], True, {2}, set(), ('pdf',), 'combined'), ({1, 2}, set()))
        self.assertEqual(self.tick(['u1|dwg'], False, {1, 2}, set(), ('pdf',), 'combined'), ({1, 2}, {'u1|dwg'}))

    def test_group_row_toggles_only_itself(self):
        chosen = settings(formats=['pdf'], pdf_options={'mode': 'combined'})
        rows = rows_for(SHEETS, {1, 2}, chosen)
        ticked, skipped = plan.set_file_ticks(rows, False, {1, 2}, set(), ['pdf'], ('pdf',))
        self.assertEqual((ticked, skipped), ({1, 2}, {rows[0]['key']}))
        self.assertFalse(rows_for(SHEETS, ticked, chosen, skipped)[0]['is_selected'])

    def test_prune(self):
        kept = plan.prune_skipped({'u1|pdf', 'u2|pdf', 'gone|pdf', 'group:x|pdf'}, SHEETS, {1})
        self.assertEqual(kept, {'u1|pdf', 'group:x|pdf'})


class RowTests(unittest.TestCase):
    def test_one_row_per_sheet_and_format(self):
        rows = rows_for(SHEETS, {2}, skipped={'u2|dwg'})
        self.assertEqual([row['key'] for row in rows], ['u1|pdf', 'u1|dwg', 'u2|pdf', 'u2|dwg', 'u3|pdf', 'u3|dwg'])
        self.assertEqual([row['key'] for row in rows if row['is_selected']], ['u2|pdf'])

    def test_clash_counts_only_ticked_files(self):
        same = [sheet(1, 'A-1'), sheet(2, 'A-1'), sheet(3, 'A-2')]
        self.assertEqual(plan.block_reason(rows_for(same, {1, 3}), X), '')
        rows = rows_for(same, {1, 2, 3})
        self.assertEqual([row['status'] for row in rows if row['source_id'] == 1], ['Duplicate name'] * 2)
        self.assertIn('4 files have a problem', plan.block_reason(rows, X))

    def test_combined_pdf_has_the_ticked_sheets_in_order(self):
        chosen = settings(formats=['pdf', 'dwg'], pdf_options={'mode': 'combined'})
        rows = rows_for([SHEETS[2], SHEETS[0], SHEETS[1]], {1, 3}, chosen)
        self.assertEqual(rows[0]['member_ids'], [3, 1])
        self.assertEqual([row['format'] for row in rows], ['pdf', 'dwg', 'dwg', 'dwg'])
        self.assertEqual(rows_for(SHEETS, set(), settings(formats=['pdf'], pdf_options={'mode': 'combined'})), [])

    def test_combined_pdf_keeps_tick_and_name_when_the_folder_changes(self):
        chosen = settings(formats=['pdf'], pdf_options={'mode': 'combined'})
        for root in ('D:\\One', 'D:\\Two'):
            row = plan.build_rows(SHEETS, chosen, root, {1}, set(), {plan.COMBINED_KEY: 'Set'}, SPECS, {})[0]
            self.assertEqual((row['key'], row['filename'], row['is_selected']), (plan.COMBINED_KEY, 'Set.pdf', True))
            row = plan.build_rows(SHEETS, chosen, root, {1}, {plan.COMBINED_KEY}, {}, SPECS, {})[0]
            self.assertFalse(row['is_selected'])
        job = json.loads(plan.payload(rows_for(SHEETS, {1, 2}, chosen), chosen, X, ''))['jobs'][0]
        self.assertEqual(job['member_ids'], [1, 2])

    def test_grouped_pdf(self):
        some = [sheet(1, 'A-1', current_revision='02'), sheet(2, 'A-2', current_revision='01'),
                sheet(3, 'A-3', current_revision='02')]
        chosen = settings(formats=['pdf'], pdf_options={'mode': 'grouped', 'group_parameter': 'current_revision'})
        rows = rows_for(some, {1, 2, 3}, chosen)
        self.assertEqual([(row['filename'], row['member_ids']) for row in rows],
                         [('Rev 02.pdf', [1, 3]), ('Rev 01.pdf', [2])])
        chosen['pdf_options']['group_parameter'] = 'title_block'
        self.assertEqual([row['filename'] for row in rows_for(some, {1, 2}, chosen)], ['Title Block A1.pdf'])
        # Leaving one group out keeps the other's members and never changes them.
        chosen['pdf_options']['group_parameter'] = 'current_revision'
        left = rows_for(some, {1, 2, 3}, chosen, {rows[0]['key']})
        self.assertEqual([(r['filename'], r['member_ids']) for r in left if r['is_selected']], [('Rev 01.pdf', [2])])

    def test_a_group_never_shares_the_combined_pdf_key(self):
        some = [sheet(1, 'A-1', current_revision=' all sheets')]
        chosen = settings(formats=['pdf'], pdf_options={'mode': 'grouped', 'group_parameter': 'current_revision'})
        row = rows_for(some, {1}, chosen, {plan.COMBINED_KEY}, {plan.COMBINED_KEY: 'Set'})[0]
        self.assertTrue(row['is_selected'])
        self.assertNotEqual((row['key'], row['filename']), (plan.COMBINED_KEY, 'Set.pdf'))

    def test_typed_name(self):
        rows = rows_for(SHEETS[:1], {1}, overrides={'u1|pdf': 'My plan'})
        self.assertEqual([row['filename'] for row in rows], ['My plan.pdf', 'A-101 - PLAN.dwg'])

    def test_folders(self):
        rows = rows_for(SHEETS[:1], {1})
        self.assertEqual([row['folder'] for row in rows], ['02 PDF', '01 CAD'])
        flat = rows_for(SHEETS[:1], {1}, settings(formats=['pdf'], subfolder_per_format=False))
        self.assertEqual(flat[0]['folder'], '')


class PayloadTests(unittest.TestCase):
    def test_every_job_builds_an_export_job(self):
        chosen = settings(formats=['pdf', 'dwg'], dwg_options={'export_xrefs': False}, open_folder=True)
        rows = rows_for(SHEETS, {1, 3}, chosen, {'u3|dwg'})
        data = json.loads(plan.payload(rows, chosen, X, 'Mine'))
        self.assertEqual((data['root'], data['policy'], data['profile'], data['open_folder']), (X, 'overwrite', 'Mine', True))
        self.assertEqual([job['job_id'] for job in data['jobs']], ['u1|pdf', 'u1|dwg', 'u3|pdf'])
        self.assertIs(data['jobs'][1]['options']['export_xrefs'], False)
        for job in data['jobs']:
            made = ExportJob(job['format'], job['member_ids'], job['primary_stem'], job['target_folder'], job['options'],
                             job_id=job['job_id'])
            self.assertEqual(made.member_ids, job['member_ids'])

    def test_names_that_are_not_ascii_stay_as_they_are(self):
        chosen = settings(formats=['pdf'])
        text = plan.payload(rows_for([sheet(1, 'A-1', u'D\u00e9tail \u0645')], {1}, chosen), chosen, X, '')
        self.assertIn(u'D\u00e9tail \u0645', text)  # Not \\u00e9: IronPython cannot write that form.

    def test_block_reason(self):
        good = rows_for(SHEETS, {1})
        self.assertEqual(plan.block_reason(good, X, ['pdf']), '')
        self.assertIn('Choose a folder', plan.block_reason(good, ' '))
        for bad in ('Exports', 'D:Exports', '\\Exports'):
            self.assertIn('full path', plan.block_reason(good, bad), bad)
        self.assertEqual(plan.block_reason(good, '\\\\server\\share'), '')
        self.assertIn('PDF or DWG', plan.block_reason([], X, ['dwf']))
        self.assertIn('Tick sheets', plan.block_reason(rows_for(SHEETS, set()), X, ['pdf']))


class ResultTests(unittest.TestCase):
    """What the page shows for each file after a run."""

    def read(self, files, errors=(), jobs=('a',)):
        return run.read_result({'files': files, 'errors': list(errors)}, dict((j, [j, j + '-sheet']) for j in jobs), X)

    @staticmethod
    def record(job='a', state='exported', primary=True, reason='', path='02 PDF/A-1.pdf'):
        return {'job_id': job, 'state': state, 'is_primary': primary, 'reason': reason, 'relative_path': path,
                'size_bytes': 10}

    def test_exported_with_linked_files(self):
        results, summary, details = self.read([self.record(), self.record(primary=False, path='02 PDF/x.dwg')])
        self.assertEqual(results['a']['state'], 'exported')
        self.assertEqual(results['a']['companions'], 1)
        self.assertEqual(results['a']['full_path'], os.path.join(X, '02 PDF' + os.sep + 'A-1.pdf'))
        self.assertIs(results['a'], results['a-sheet'])
        self.assertEqual((summary, details), ('1 file exported (+1 linked file)', []))

    def test_failed_and_skipped(self):
        results, summary, details = self.read(
            [self.record(state='failed', reason='locked'), self.record('b', 'skipped', reason='exists')], jobs=('a', 'b'))
        self.assertEqual((results['a']['state'], results['a']['reason']), ('failed', 'locked'))
        self.assertEqual(results['b']['state'], 'skipped')
        self.assertEqual(summary, '0 files exported, 1 failed, 1 skipped')
        self.assertEqual(len(details), 2)

    def test_lost_linked_file_is_a_failure(self):
        results = self.read([self.record(), self.record(primary=False, state='failed', reason='in use')])[0]
        self.assertEqual((results['a']['state'], results['a']['reason']), ('failed', 'in use'))

    def test_never_started(self):
        for files in ([], [self.record(state='planned')]):
            results, unused, details = self.read(files, ['Disk full'])
            self.assertEqual((results['a']['state'], results['a']['reason']), ('failed', 'Disk full'))
            self.assertIn('Disk full', details)


class LayoutTests(unittest.TestCase):
    def test_xaml_and_code_agree(self):
        source = _read('ssn_export.py')
        tree = ast.parse(source)
        methods = set(node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef))
        for name in ('ExportPageUI.xaml', 'ProfileNameUI.xaml'):
            xaml = _read(name)
            ET.fromstring(xaml.encode('utf-8'))
            for handler in re.findall(r'"(UIe_\w+)"', xaml):
                if handler not in ('UIe_header_drag', 'UIe_header_btn_close'):  # From OABaseWindow.
                    self.assertIn(handler, methods, name)
            self.assertNotRegex(xaml, r'"#[0-9A-Fa-f]{6}')
        named = set(re.findall(r'x:Name="(UI_\w+)"', _read('ExportPageUI.xaml') + _read('ProfileNameUI.xaml')))
        used = set(re.findall(r'self\.(UI_\w+)', source))
        self.assertEqual(sorted(used - named), [])

    def test_no_revit_api_on_the_page(self):
        self.assertNotIn('Autodesk', _read('ssn_export.py'))
        self.assertNotIn('Autodesk', _read('ssn_export_plan.py'))


if __name__ == '__main__':
    unittest.main()
