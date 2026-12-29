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
        self.assertEqual(out['formats'], ['dwg'])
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
            on = plan.overlay_settings(off, {'formats': sorted(saved_formats)}, saved_formats)
            self.assertEqual(on['formats'], saved_formats)
            self.assertFalse(profile_is_dirty(on, saved))

    def test_every_option_of_the_page_reaches_the_profile(self):
        values = {'dgn_options': {'export_xrefs': False}, 'dwf_options': {'dwf_image_quality': 'Low'},
                  'image_options': {'image_type': 'JPEG'}, 'nwc_options': {'coordinates': 'Internal'},
                  'ifc_options': {'ids_check': True, 'ids_path': 'D:\\r.ids'}, 'report_csv': False,
                  'issue_options': {'record': True, 'purpose': 'Construction', 'issued_to': 'X'}, 'view_template': '{View Name}'}
        out = normalize_profile(plan.overlay_settings(default_profile(), values))[0]
        for key, wanted in values.items():
            if key == 'view_template':
                self.assertEqual(out['name_templates']['views'], wanted)
            elif isinstance(wanted, dict):
                self.assertEqual(dict((name, out[key][name]) for name in wanted), wanted)
            else:
                self.assertEqual(out[key], wanted)

    def test_left_out_note(self):
        chosen = settings(formats=['pdf'])
        self.assertEqual(plan.left_out_note(chosen, 'sheets', SHEETS, {1}), '')
        chosen = settings(formats=['pdf', 'nwc', 'ifc'])
        self.assertIn('NWC and IFC export 3D views', plan.left_out_note(chosen, 'sheets', SHEETS, {1}))
        note = plan.left_out_note(chosen, 'views', VIEWS, {11, 12, 13})
        self.assertIn('1 other view is left out', note)
        self.assertIn('1 ticked schedule left out: tick Excel', note)
        self.assertIn('Navisworks exporter', plan.left_out_note(chosen, 'views', VIEWS, {11}, ('nwc',)))
        self.assertIn('1 ticked view left out', plan.left_out_note(settings(formats=['schedules']), 'views', VIEWS, {11, 13}))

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


def view(vid, name, view_type='FloorPlan', **extra):
    return dict({'id': vid, 'unique_id': 'v%d' % vid, 'name': name, 'view_type': view_type, 'source': 'view', 'params': {},
                 'sets': []}, **extra)


VIEWS = plan.place_views([view(11, '{3D}', 'ThreeD'), view(12, 'Level 1'), view(13, 'Doors', 'Schedule', is_schedule=True)],
                         [dict(SHEETS[0], placed_contents=[{'id': 12, 'kind': 'View'}, {'id': 13, 'kind': 'Schedule'}]),
                          dict(SHEETS[1], placed_contents=[{'id': 13, 'kind': 'Schedule'}])])


def view_rows(ticked, chosen, skipped=(), overrides=None, **more):
    return plan.build_rows(VIEWS, chosen, X, ticked, set(skipped), overrides or {}, [], {}, 'views', title='Model', **more)


class ViewTests(unittest.TestCase):
    def test_places(self):
        self.assertEqual([(row['number'], row['sheet_ids']) for row in VIEWS], [('', []), ('A-101', [1]), ('A-101, A-102', [1, 2])])

    def test_only_ticked_views_and_only_files_they_can_make(self):
        chosen = settings(formats=['pdf', 'nwc', 'ifc', 'schedules'])
        self.assertEqual(view_rows(set(), chosen), [])
        rows = view_rows({11, 12, 13}, chosen)
        self.assertEqual([row['key'] for row in rows],
                         ['schedules:combined', 'v11|pdf', 'v11|nwc', 'v11|ifc', 'v12|pdf'])
        self.assertEqual(rows[1]['filename'], 'ThreeD - {3D}.pdf')
        self.assertTrue(all(row['is_selected'] and not row['problems'] for row in rows))
        self.assertNotIn('v11|nwc', [row['key'] for row in view_rows({11}, chosen, unavailable=('nwc',))])

    def test_combined_and_by_type(self):
        chosen = settings(formats=['pdf'], pdf_options={'mode': 'combined'})
        row = view_rows({11, 12, 13}, chosen)[0]
        self.assertEqual((row['key'], row['member_ids']), (plan.COMBINED_KEYS['views'], [11, 12]))
        chosen['pdf_options']['mode'] = 'grouped'
        self.assertEqual([row['filename'] for row in view_rows({11, 12}, chosen)], ['ThreeD.pdf', 'FloorPlan.pdf'])

    def test_image_extension_and_skip(self):
        chosen = settings(formats=['image'], image_options={'image_type': 'JPEG'})
        self.assertEqual(view_rows({12}, chosen)[0]['filename'], 'FloorPlan - Level 1.jpg')


TABLES = {90: {'unique_id': 't90', 'name': 'Doors'}, 91: {'unique_id': 't91', 'name': 'Walls'}}
WITH_TABLES = [dict(SHEETS[0], placed_contents=[{'id': 90, 'kind': 'Schedule'}, {'id': 99, 'kind': 'Schedule'}]),
               dict(SHEETS[1], placed_contents=[{'id': 90, 'kind': 'Schedule'}, {'id': 91, 'kind': 'Schedule'}]), SHEETS[2]]


class WorkbookTests(unittest.TestCase):
    def rows(self, ticked, chosen, skipped=(), names=None):
        return plan.build_rows(WITH_TABLES, chosen, X, ticked, set(skipped), names or {}, SPECS, {}, schedules=TABLES, title='M')

    def test_schedules_of_the_ticked_sheets(self):
        chosen = settings(formats=['schedules'])
        row = self.rows({1, 2, 3}, chosen)[0]
        self.assertEqual((row['key'], row['member_ids'], row['issue_sheets']), ('schedules:combined', [90, 91], [1, 2]))
        self.assertEqual(row['folder'], '06 Schedules')
        self.assertTrue(row['filename'].endswith('.xlsx'))
        self.assertEqual(self.rows({3}, chosen), [])

    def test_folder_rules_apply_to_schedules(self):
        chosen = settings(formats=['schedules'])
        chosen['folder_tree']['source_overrides']['t91|schedules'] = '05 Models'
        self.assertEqual([(row['folder'], row['member_ids']) for row in self.rows({1, 2}, chosen)],
                         [('06 Schedules', [90]), ('05 Models', [91])])
        # Leaving one workbook out must not rename the other one's row.
        rows = self.rows({1, 2}, chosen, {'schedules:combined'})
        self.assertEqual(sorted((row['key'], row['is_selected']) for row in rows),
                         [('schedules:combined', False), ('schedules:combined:05 models', True)])
        chosen['subfolder_per_format'] = False
        chosen['folder_tree']['source_overrides'].clear()
        self.assertEqual([row['folder'] for row in self.rows({1, 2}, chosen)], [''])

    def test_typed_name_and_untick(self):
        chosen = settings(formats=['schedules'])
        row = self.rows({1}, chosen, names={'schedules:combined': 'All.xlsx'})[0]
        self.assertEqual((row['filename'], row['override']), ('All.xlsx', True))
        self.assertFalse(self.rows({1}, chosen, {'schedules:combined'})[0]['is_selected'])

    def test_unticking_the_dwg_keeps_the_sheet_in_the_workbook(self):
        chosen = settings(formats=['dwg', 'schedules'])
        row = next(row for row in self.rows({1}, chosen) if row['key'] == 'u1|dwg')
        able = lambda sid, fmt: plan.makes_file(next(s for s in WITH_TABLES if s['id'] == sid), fmt, TABLES)
        self.assertEqual(plan.set_file_ticks([row], False, {1}, set(), ['dwg', 'schedules'], ('schedules',), able),
                         ({1}, {'u1|dwg'}))
        row = dict(row, source_id=3, unique_id='u3', key='u3|dwg')
        self.assertEqual(plan.set_file_ticks([row], False, {3}, set(), ['dwg', 'schedules'], ('schedules',), able), (set(), set()))

    def test_a_panel_schedule_does_not_feed_the_workbook(self):
        placed = sheet(7, 'E-1', placed_contents=[{'id': 700, 'kind': 'Schedule'}])
        self.assertFalse(plan.makes_file(placed, 'schedules', TABLES))
        self.assertTrue(plan.makes_file(WITH_TABLES[0], 'schedules', TABLES))

    def test_payload_names_the_sheets(self):
        chosen = settings(formats=['schedules'], issue_options={'record': True, 'purpose': 'Tender', 'issued_to': 'Y'})
        data = json.loads(plan.payload(self.rows({1, 2}, chosen), chosen, X, '', 'sheets', WITH_TABLES))
        self.assertEqual((data['jobs'][0]['format'], data['jobs'][0]['member_ids'], data['jobs'][0]['sheet_ids']),
                         ('xlsx', [90, 91], [1, 2]))
        self.assertEqual([member['number'] for member in data['issue']['members']], ['A-101', 'A-102'])
        self.assertEqual((data['issue']['purpose'], data['issue']['issued_to']), ('Tender', 'Y'))


class IssueTests(unittest.TestCase):
    def test_files_are_planned_inside_the_issue_folder(self):
        chosen = settings(formats=['pdf'], pdf_options={'mode': 'combined'})
        row = plan.build_rows(SHEETS, chosen, 'D:\\Out', {1}, set(), {}, SPECS, {}, issue_folder='2026 Tender (n)')[0]
        self.assertEqual(row['full_path'].replace('/', '\\'), 'D:\\Out\\2026 Tender (n)\\02 PDF\\Out combined.pdf')
        self.assertEqual(json.loads(plan.payload([row], chosen, 'D:\\Out', ''))['root'], 'D:\\Out')

    def test_purpose_and_ids_file_are_required(self):
        good = rows_for(SHEETS, {1})
        chosen = settings(issue_options={'record': True, 'purpose': ' '})
        self.assertIn('purpose', plan.block_reason(good, X, ['pdf'], settings=chosen))
        ifc = view_rows({11}, settings(formats=['ifc'], ifc_options={'ids_check': True}))
        chosen = settings(formats=['ifc'], ifc_options={'ids_check': True})
        self.assertIn('IDS file', plan.block_reason(ifc, X, ['ifc'], 'views', chosen))
        self.assertEqual(plan.block_reason(ifc, X, ['ifc'], 'views', chosen, ids_ready=False), '')
        job = json.loads(plan.payload(ifc, chosen, X, '', 'views', ids_ready=False))['jobs'][0]
        self.assertIs(job['options']['ids_check'], False)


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
        self.assertIn('Tick a format', plan.block_reason([], X, []))
        self.assertIn('IFC needs a 3D view', plan.block_reason([], X, ['ifc']))
        self.assertIn('Tick views', plan.block_reason([], X, ['ifc'], 'views'))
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
        results, summary, unused = self.read([self.record(), self.record(primary=False, path='02 PDF/x.dwg'),
                                              self.record(primary=False, path='02 PDF/x.png'),
                                              self.record(primary=False, path='02 PDF/x.pcp')])
        self.assertEqual(summary, '1 file exported (+1 linked file and 2 support files)')
        self.assertEqual(results['a']['companion_text'], '1 linked file and 2 support files')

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

    def test_lost_ids_report_does_not_fail_the_ifc(self):
        ifc = dict(self.record(path='05 Models/a.ifc'), format='ifc', reason='IDS: 1 passed, 0 failed')
        report = dict(self.record(primary=False, state='failed', reason='report is open', path='05 Models/a IDS.xlsx'),
                      format='xlsx')
        result = self.read([ifc, report])[0]['a']
        self.assertEqual(result['state'], 'exported')
        self.assertEqual(result['reason'], 'IDS: 1 passed, 0 failed; report is open')

    def test_ids_failures(self):
        check = {'ok': True, 'specifications': [{'name': 'Walls', 'status': 'fail', 'failures': [{'global_id': 'g'}]},
                                                {'name': 'Doors', 'status': 'pass', 'failures': []}]}
        found = run.ids_failures({'files': [{'filename': 'a.ifc', 'ids_check': check}, {'filename': 'b.pdf'}]})
        self.assertEqual(found, [{'file': 'a.ifc', 'summary': 'IDS: 1 passed, 1 failed',
                                  'failures': [{'global_id': 'g', 'specification': 'Walls'}]}])

    def test_csv(self):
        text = run.csv_text({'files': [dict(self.record(reason='say "no", then'), duration_s=1.5)]})
        self.assertEqual(text, 'file,state,size,seconds,reason\r\n'
                               '"02 PDF/A-1.pdf","exported","10","1.5","say ""no"", then"\r\n')

    def test_register_gets_sheets_not_schedules(self):
        manifest = {'jobs': [{'job_id': 'w', 'member_ids': [90]}, {'job_id': 'p', 'member_ids': [1]}], 'files': []}
        copied = run.for_register(manifest, {'w': [1, 2], 'p': [1]})
        self.assertEqual([job['member_ids'] for job in copied['jobs']], [[1, 2], [1]])
        self.assertEqual(manifest['jobs'][0]['member_ids'], [90])

    def test_the_issue_number_replaces_its_placeholder(self):
        item = {'format': 'pdf', 'member_ids': [1], 'primary_stem': 'A ' + plan.ISSUE_ID,
                'target_folder': '02 PDF/' + plan.ISSUE_ID, 'job_id': 'k', 'sheet_ids': [1]}
        jobs, keys, sheets = run._build_jobs([item], '20261229-101010-abcd')
        self.assertEqual((jobs[0].primary_stem, jobs[0].target_folder),
                         ('A 20261229-101010-abcd', '02 PDF/20261229-101010-abcd'))
        self.assertEqual((keys, sheets), ({'k': ['k']}, {'k': [1]}))
        self.assertEqual(len(plan.ISSUE_ID), len('20261229-101010-abcd'))  # Path lengths stay right.

    def test_never_started(self):
        for files in ([], [self.record(state='planned')]):
            results, unused, details = self.read(files, ['Disk full'])
            self.assertEqual((results['a']['state'], results['a']['reason']), ('failed', 'Disk full'))
            self.assertIn('Disk full', details)


class LayoutTests(unittest.TestCase):
    def test_xaml_and_code_agree(self):
        for files, layouts in ((('ssn_export.py',), ('ExportPageUI.xaml', 'ProfileNameUI.xaml')),
                               (('ssn_export_views.py',), ('ExportViewsUI.xaml',)),
                               (('ssn_export_dialogs.py',),
                                ('FolderTreeNextUI.xaml', 'IdsFailuresNextUI.xaml', 'ProfileNameUI.xaml'))):
            self.check_layout(u'\n'.join(_read(name) for name in files), layouts)

    def check_layout(self, source, layouts):
        methods = set(re.findall(r'def (UIe_\w+)', source))
        for name in layouts:
            xaml = _read(name)
            ET.fromstring(xaml.encode('utf-8'))
            for handler in re.findall(r'"(UIe_\w+)"', xaml):
                if not handler.startswith('UIe_header_'):  # From OABaseWindow.
                    self.assertIn(handler, methods, name)
            self.assertNotRegex(xaml, r'"#[0-9A-Fa-f]{6}')
        named = set(re.findall(r'x:Name="(UI_\w+)"', u''.join(_read(name) for name in layouts)))
        used = set(re.findall(r'self\.(UI_\w+)', source))
        self.assertEqual(sorted(used - named), [])

    def test_no_revit_api_on_the_page(self):
        for name in ('ssn_export.py', 'ssn_export_plan.py', 'ssn_export_views.py', 'ssn_export_dialogs.py'):
            self.assertNotIn('Autodesk', _read(name))

    def test_every_format_has_a_box_and_a_card(self):
        xaml = _read('ExportPageUI.xaml')
        for fmt in plan.PAGE_FORMATS:
            self.assertIn('x:Name="UI_format_{0}"'.format(fmt), xaml)
            self.assertIn('x:Name="UI_card_{0}"'.format(fmt), xaml)


if __name__ == '__main__':
    unittest.main()
