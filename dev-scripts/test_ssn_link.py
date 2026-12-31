#!/usr/bin/env python3
"""Sheet Studio Excel link: workbook reader, compare logic and structure. Made-up data only; no Revit or WPF."""
import ast
import os
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel', 'Sheet Studio Next.pushbutton')
sys.path[:0] = [os.path.join(ROOT, 'Bainona-EG.extension', 'lib'), TOOL]
from bainona import xlsx_core as X
import ssn_link_logic as T
import ssn_link_reader as R

NAME, NUMBER, VOLUME = 'name', 'number', 'guid:volume'
MODEL = 'PRJ-FDM-000001'


def link(**extra):
    value = {'v': 1, 'kind': 'tidp', 'id': 'L1', 'path': 'C:\\tidp.xlsx', 'models': [MODEL], 'known_models': [MODEL, 'PRJ-OTHER'],
             'disciplines': [], 'title_block': 'A1 : Sheet', 'params': {'volume': VOLUME}}
    value.update(extra)
    return T.normalise_link(value)


def row(number, name='Plan', excel_row=10, model=MODEL, **extra):
    value = {'project_code': 'PRJ', 'originator': 'BEC', 'volume': 'V1', 'level': 'L1', 'type': 'DWG',
             'discipline': 'ID', 'number': number, 'name': name, 'model': model, 'row': excel_row,
             'models': T.model_names(model)}
    value.update(extra)
    value.setdefault('document', '-'.join(value[k] for k, label in T.FIELDS) + '-' + number)
    return value


def sheet(sid, number, name='Plan', volume='V1', record=None, **extra):
    value = {'id': sid, 'unique_id': 'u%d' % sid, 'number': number, 'name': name,
             'values': {VOLUME: volume}, 'readonly': [], 'record': record}
    value.update(extra)
    return value


def linked(sid, number, name='Plan', volume='V1', base_name=None, base_volume=None, base_number=None):
    record = {'v': 1, 'uid': 'u%d' % sid, 'link': 'L1', 'number': base_number or number, 'document': '',
              'values': {'name': base_name or name, 'volume': base_volume or volume}}
    return sheet(sid, number, name, volume, record)


def run(rows, sheets, the_link=None, project=None):
    return T.compare(rows, sheets, the_link or link(), project)


def only(result):
    assert len(result['items']) == 1, [(i['group'], i['notes']) for i in result['items']]
    return result['items'][0]


class CompareTests(unittest.TestCase):
    def test_missing_sheet_is_new_and_ticked(self):
        item = only(run([row('000001')], []))
        self.assertEqual((item['group'], item['tick']), (T.GROUP_NEW, True))

    def test_each_model_takes_only_its_own_rows(self):
        result = run([row('000001'), row('000002', model='PRJ-OTHER'),
                      row('000003', model='PRJ-OTHER &\n' + MODEL)], [])
        self.assertEqual([i['row']['number'] for i in result['items']], ['000001', '000003'])
        self.assertEqual((result['in_scope'], result['out_of_scope']), (2, 1))

    def test_discipline_filter_for_teams_whose_rows_name_no_model(self):
        rows = [row('1', model='N/A'), row('2', model='N/A', discipline='AC')]
        result = run(rows, [], link(models=['N/A'], disciplines=['AC']))
        self.assertEqual(only(result)['row']['number'], '2')

    def test_model_name_added_after_linking_is_reported_not_taken(self):
        rows = [row('1'), row('2', model='PRJ-NEW')]
        self.assertEqual(T.new_model_names(rows, link()), ['PRJ-NEW'])
        self.assertEqual(only(run(rows, []))['row']['number'], '1')

    def test_linked_and_equal_is_in_sync(self):
        result = run([row('1')], [linked(1, '1')])
        self.assertEqual((result['items'], result['in_sync']), ([], 1))

    def test_excel_change_is_ticked_and_revit_change_is_not(self):
        item = only(run([row('1', 'New name')], [linked(1, '1', 'Plan')]))
        self.assertEqual((item['group'], item['tick'], item['changes'][0]['side']), (T.GROUP_CHANGED, True, 'Excel'))
        item = only(run([row('1', 'Plan')], [linked(1, '1', 'Mine', base_name='Plan')]))
        self.assertEqual((item['tick'], item['changes'][0]['side']), (False, 'Revit'))
        item = only(run([row('1', 'Theirs')], [linked(1, '1', 'Mine', base_name='Plan')]))
        self.assertEqual((item['tick'], item['changes'][0]['side']), (False, 'both'))

    def test_one_revit_side_change_unticks_the_whole_row(self):
        item = only(run([row('1', 'New name', volume='V1')], [linked(1, '1', 'Plan', 'V9', base_volume='V1')]))
        self.assertEqual((len(item['changes']), item['tick']), (2, False))

    def test_never_linked_same_number_other_name_waits_for_a_person(self):
        item = only(run([row('050521', 'TNH TYPE 2')], [sheet(1, '050521', 'ENTRANCE PLAN')]))
        self.assertEqual((item['group'], item['tick'], item['can_apply']), (T.GROUP_OTHER, False, True))

    def test_never_linked_same_number_and_name_is_linked(self):
        item = only(run([row('1', 'PLAN')], [sheet(1, '1', 'PLAN')]))
        self.assertEqual((item['group'], item['tick'], item['changes']), (T.GROUP_LINK, True, []))
        item = only(run([row('1')], [sheet(1, '1', volume='')]))
        self.assertEqual((item['tick'], item['changes'][0]['new']), (True, 'V1'))

    def test_adopting_never_replaces_a_typed_value_by_default(self):
        item = only(run([row('1')], [sheet(1, '1', volume='2BR')]))
        self.assertEqual((item['group'], item['tick']), (T.GROUP_LINK, False))

    def test_same_words_with_other_punctuation_match_but_wait_for_a_tick(self):
        item = only(run([row('1', 'UNIT -LIVING AREA')], [sheet(1, '1', 'Unit - Living  Area')]))
        self.assertEqual((item['group'], item['tick'], item['changes'][0]['field']), (T.GROUP_LINK, False, 'name'))
        self.assertFalse(T.same_text('PLAN 01', 'PLAN 02'))

    def test_value_typed_in_revit_before_the_tidp_had_one_is_not_replaced(self):
        typed = linked(1, '1', volume='ZZ')
        del typed['record']['values']['volume']
        item = only(run([row('1')], [typed]))
        self.assertEqual((item['group'], item['tick'], item['changes'][0]['side']), (T.GROUP_CHANGED, False, 'unknown'))
        typed['values'][VOLUME] = ''
        self.assertTrue(only(run([row('1')], [typed]))['tick'])

    def test_number_that_lost_its_leading_zeros_is_a_problem(self):
        rows = [row('%06d' % n, 'P%d' % n, n) for n in range(1, 20)] + [row('123', 'Odd', 99)]
        item = run(rows, [])['items'][-1]
        self.assertEqual((item['group'], item['row']['number']), (T.GROUP_PROBLEM, '123'))

    def test_record_without_a_number_is_ignored(self):
        broken = linked(1, '1')
        del broken['record']['number']
        self.assertEqual(only(run([row('1')], [broken]))['group'], T.GROUP_LINK)

    def test_spaces_in_a_sheet_number_do_not_make_a_second_sheet(self):
        self.assertEqual(only(run([row('A 01')], [sheet(1, 'A  01')]))['group'], T.GROUP_LINK)

    def test_blank_tidp_value_never_clears_the_model(self):
        result = run([row('1', volume='')], [linked(1, '1')])
        self.assertEqual(result['in_sync'], 1)

    def test_unwritable_parameter_is_a_note_not_a_change(self):
        item = only(run([row('1')], [sheet(1, '1', volume='X', readonly=[VOLUME])]))
        self.assertEqual(item['changes'], [])
        self.assertIn('cannot be written', item['notes'][0])
        other = sheet(1, '1')
        other['values'] = {}
        self.assertIn('cannot be written', only(run([row('1')], [other]))['notes'][0])

    def test_copied_record_belongs_to_the_other_sheet(self):
        copied = linked(1, '2')
        copied['record']['uid'] = 'u99'
        self.assertIsNone(T.valid_record(copied, link()))
        self.assertEqual(only(run([row('2', 'Else')], [copied]))['group'], T.GROUP_OTHER)

    def test_new_number_with_the_same_description_is_only_a_proposal(self):
        item = only(run([row('2', 'Lobby')], [linked(1, '1', 'Lobby')]))
        self.assertEqual((item['group'], item['tick']), (T.GROUP_NUMBER, False))
        self.assertEqual((item['changes'][0]['key'], item['changes'][0]['old'], item['changes'][0]['new']),
                         (NUMBER, '1', '2'))

    def test_ambiguous_description_is_never_a_number_proposal(self):
        result = run([row('2', 'Lobby'), row('3', 'Lobby', 11)], [linked(1, '1', 'Lobby')])
        self.assertEqual([i['group'] for i in result['items']], [T.GROUP_NEW, T.GROUP_NEW, T.GROUP_GONE])
        result = run([row('3', 'Lobby')], [linked(1, '1', 'Lobby'), linked(2, '2', 'Lobby')])
        self.assertEqual([i['group'] for i in result['items']], [T.GROUP_NEW, T.GROUP_GONE, T.GROUP_GONE])

    def test_unlinked_sheet_with_the_name_is_a_proposal_never_a_second_sheet(self):
        item = only(run([row('2', 'ROOM SCHEDULE -MATRIX')], [sheet(1, '1', 'Room Schedule - Matrix')]))
        self.assertEqual((item['group'], item['tick'], item['changes'][0]['new']), (T.GROUP_NUMBER, False, '2'))
        self.assertIn('Never linked', item['notes'][0])

    def test_name_used_by_several_unlinked_sheets_is_new_but_unticked(self):
        result = run([row('3', 'Lobby')], [sheet(1, '1', 'Lobby'), sheet(2, '2', 'LOBBY')])
        item = result['items'][0]
        self.assertEqual((item['group'], item['tick']), (T.GROUP_NEW, False))
        self.assertIn('sheet 1, 2', item['notes'][0])

    def test_shifted_numbers_point_at_the_sheet_that_has_the_name(self):
        result = run([row('1', 'Roof'), row('2', 'Lobby', 11)], [sheet(1, '1', 'Lobby'), sheet(2, '2', 'Roof')])
        self.assertEqual([i['group'] for i in result['items']], [T.GROUP_OTHER] * 2)
        self.assertIn('sheet 2', result['items'][0]['notes'][-1])

    def test_new_row_named_like_a_linked_sheet_stays_ticked(self):
        result = run([row('1', 'Elevations'), row('2', 'Elevations', 11)], [linked(1, '1', 'Elevations')])
        self.assertEqual((result['items'][0]['group'], result['items'][0]['tick']), (T.GROUP_NEW, True))

    def test_a_drawing_put_into_the_list_shifts_numbers_never_names(self):
        rows = [row('1', 'A'), row('2', 'NEW', 11), row('3', 'B', 12), row('4', 'C', 13)]
        result = run(rows, [linked(1, '1', 'A'), linked(2, '2', 'B'), linked(3, '3', 'C')])
        self.assertEqual([(i['group'], i['row']['number'], i['tick']) for i in result['items']],
                         [(T.GROUP_NEW, '2', False), (T.GROUP_NUMBER, '3', False), (T.GROUP_NUMBER, '4', False)])
        self.assertIn('tick its new number too', result['items'][0]['notes'][-1])
        self.assertEqual([[c['field'] for c in i['changes']] for i in result['items'][1:]], [['number'], ['number']])
        self.assertEqual(result['in_sync'], 1)

    def test_a_drawing_taken_out_or_two_swapped(self):
        result = run([row('1', 'A'), row('2', 'C', 11)], [linked(1, '1', 'A'), linked(2, '2', 'B'), linked(3, '3', 'C')])
        self.assertEqual([(i['group'], i['sheet']['id'], i['tick']) for i in result['items']],
                         [(T.GROUP_NUMBER, 3, False), (T.GROUP_GONE, 2, False)])
        result = run([row('1', 'B'), row('2', 'A', 11)], [linked(1, '1', 'A'), linked(2, '2', 'B')])
        self.assertEqual([(i['group'], i['sheet']['id'], i['tick']) for i in result['items']],
                         [(T.GROUP_NUMBER, 2, False), (T.GROUP_NUMBER, 1, False)])

    def test_renumbered_in_revit_does_not_create_a_second_sheet(self):
        item = only(run([row('1', 'Other words')], [linked(1, 'X1', base_number='1')]))
        self.assertEqual((item['group'], item['tick']), (T.GROUP_NUMBER, False))
        self.assertIn('Renumbered in Revit', item['notes'][0])

    def test_renumbered_onto_another_row_is_not_trusted_as_linked(self):
        result = run([row('1'), row('2', 'Other', 11)], [linked(1, '2', 'Plan', base_number='1')])
        self.assertEqual([i['group'] for i in result['items']], [T.GROUP_NEW, T.GROUP_OTHER])
        self.assertFalse(result['items'][1]['tick'])

    def test_removed_row_is_report_only(self):
        item = only(run([], [linked(1, '1')]))
        self.assertEqual((item['group'], item['can_apply'], item['tick']), (T.GROUP_GONE, False, False))
        self.assertIn('no longer in Excel', item['notes'][0])

    def test_row_that_moved_to_another_model_says_so(self):
        item = only(run([row('1', model='PRJ-OTHER')], [linked(1, '1')]))
        self.assertIn('PRJ-OTHER', item['notes'][1])

    def test_long_number_gets_a_hint_only(self):
        result = run([row('050201', 'RCP')], [sheet(1, 'MD0202_T02_050201', 'X')])
        gone = [i for i in result['items'] if i['group'] == T.GROUP_GONE][0]
        self.assertIn('050201', gone['notes'][0])

    def test_problem_rows_cannot_be_applied(self):
        for number in ('', '------', '#REF!', 'A:1'):
            item = only(run([row(number)], []))
            self.assertEqual((item['group'], item['can_apply']), (T.GROUP_PROBLEM, False), number)
        item = only(run([row('1', '')], []))
        self.assertEqual(item['group'], T.GROUP_PROBLEM)

    def test_repeated_numbers_block_both_rows(self):
        result = run([row('1', 'A', 10), row('1', 'B', 11)], [])
        self.assertEqual([i['group'] for i in result['items']], [T.GROUP_PROBLEM] * 2)
        self.assertIn('row 11', result['items'][0]['notes'][0])

    def test_two_sheets_with_the_number_block_the_row(self):
        result = run([row('1')], [sheet(1, '1'), sheet(2, '1')])
        self.assertEqual(only(result)['group'], T.GROUP_PROBLEM)

    def test_outlier_and_document_mismatch_are_notes(self):
        rows = [row('%06d' % n, 'P%d' % n, n) for n in range(20)] + [
            row('000099', 'Odd', 99, project_code='PRX', document='PRX-WRONG')]
        notes = run(rows, [])['items'][-1]['notes']
        self.assertEqual(len(notes), 2)
        self.assertTrue(run(rows, [])['items'][-1]['tick'])

    def test_project_information_is_compared_never_written(self):
        the_link = link(params={'volume': VOLUME, 'project_code': 'project:Code'})
        item = only(run([row('1')], [], the_link, {'project:Code': 'OTHER'}))
        self.assertIn('Project Information has "OTHER"', item['notes'][0])
        plan = T.build_plan([item], the_link)
        self.assertEqual(plan['create'][0]['values'], {VOLUME: 'V1'})
        self.assertNotIn('project_code', plan['create'][0]['record']['values'])


class PlanTests(unittest.TestCase):
    def test_create_and_edit_payloads(self):
        result = run([row('1', 'New'), row('2', 'Changed', 11)], [linked(1, '2', 'Plan')])
        plan = T.build_plan(result['items'], link())
        self.assertEqual((plan['create'][0]['number'], plan['create'][0]['fields']), ('1', {VOLUME: 'volume'}))
        self.assertEqual(plan['edits'], [{'id': 1, 'field': NAME, 'value': 'Changed', 'old': 'Plan'}])
        self.assertEqual(plan['records'][0]['record']['values']['name'], 'Changed')

    def test_report_only_items_never_reach_the_plan(self):
        result = run([row('')], [sheet(1, '9')])
        self.assertEqual(T.build_plan(result['items'], link()), {'create': [], 'edits': [], 'records': []})

    def test_a_sheet_is_recorded_only_when_all_its_edits_were_applied(self):
        records = [{'id': 1, 'fields': ['a', 'b']}, {'id': 2, 'fields': []}, {'id': 3, 'fields': ['a']}]
        done = T.finished_records(records, [(1, 'a'), (3, 'a')])
        self.assertEqual([r['id'] for r in done], [2, 3])


class LinkTests(unittest.TestCase):
    def test_unreadable_link_is_none(self):
        good = {'v': 1, 'kind': 'tidp', 'id': 'a', 'path': 'x'}
        for value in (None, [], {}, dict(good, v=2), dict(good, path=''), dict(good, kind='?'), dict(good, id=''),
                      dict(good, kind='list'), dict(good, kind='list', tab='T', header_row=1)):
            self.assertIsNone(T.normalise_link(value))
        self.assertEqual(T.normalise_link(dict(good)), T.normalise_link(T.normalise_link(good)))
        self.assertEqual(T.normalise_link({'v': 1, 'kind': 'tidp', 'id': 'a', 'path': 'x', 'params': {'bad': 'k', 'level': ''}})['params'], {})

    def test_model_suggestion_uses_the_file_name(self):
        rows = [row('1'), row('2', model='PRJ-OTHER')]
        self.assertEqual(T.suggest_models(rows, MODEL + '_detached'), [MODEL])
        self.assertEqual(T.suggest_models(rows, 'Project1'), [])

    def test_parameter_suggestion(self):
        options = [('a', 'BEC_TTLB Volume'), ('b', 'BEC_Document Type'), ('c', 'Family Type'), ('d', 'Level')]
        self.assertEqual([T.suggest_parameter(label, options) for label in ('Volume', 'Type', 'Level', 'Originator')],
                         ['a', 'b', 'd', ''])
        self.assertEqual(T.suggest_parameter('Originator', [('p', 'Author')]), 'p')


def table_workbook(path, cells, headers, ref='C9:F12', shared=(), extra_rows=''):
    columns = ''.join('<tableColumn id="%d" name="%s"/>' % (i + 1, h) for i, h in enumerate(headers))
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('xl/tables/table2.xml', '<table xmlns="x" id="2" name="Other" displayName="Other" ref="A1:B2"/>')
        z.writestr('xl/tables/table1.xml', '<table xmlns="x" id="1" name="TIDP" displayName="TIDP" ref="%s">'
                   '<tableColumns>%s</tableColumns></table>' % (ref, columns))
        z.writestr('xl/workbook.xml', '<workbook><sheets><sheet name="Plan &amp; list" sheetId="9" r:id="rId7"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<R><Relationship Id="rId7" Target="worksheets/sheet3.xml"/></R>')
        z.writestr('xl/worksheets/_rels/sheet3.xml.rels',
                   '<Relationships><Relationship Id="rId1" Target="../tables/table1.xml"/></Relationships>')
        z.writestr('xl/sharedStrings.xml', '<sst>%s</sst>' % ''.join('<si>%s</si>' % s for s in shared))
        z.writestr('xl/worksheets/sheet3.xml', '<worksheet><sheetData>%s%s</sheetData></worksheet>' % (cells, extra_rows))


class ReaderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        self.path = os.path.join(folder, 'book.xlsx')

    def test_only_the_named_table_up_to_its_last_row(self):
        cells = ('<row r="9"><c r="C9" t="s"><v>0</v></c></row>'
                 '<row r="10" spans="1:9"><c r="A10"><v>9</v></c><c r="C10" t="s"><v>1</v></c><c r="D10" s="4"/>'
                 '<c r="E10" t="str"><f>CONCAT(A1,"&lt;")</f><v>A &amp; B</v></c><c r="F10"><v>46338.0</v></c></row>'
                 '<row r="11" s="3"/>'
                 '<row r="12"><c r="F12" t="inlineStr"><is><t>in</t><t xml:space="preserve"> line</t></is></c></row>')
        table_workbook(self.path, cells, ['One', 'Two_x000a_Lines', 'Three', 'Four'],
                       shared=['<t>One</t>', '<r><t>000</t></r><rPh sb="0"><t>no</t></rPh><r><t>001</t></r>'],
                       extra_rows='<row r="13"><c r="C13"><v>1</v></c></row>')
        book = R.Book(self.path)
        data = book.table('tidp')
        self.assertEqual(book.tabs, ['Plan & list'])
        self.assertEqual(data['headers'], ['One', 'Two\nLines', 'Three', 'Four'])
        self.assertEqual(data['rows'], [(10, ['000001', '', 'A & B', '46338']), (12, ['', '', '', 'in line'])])
        self.assertTrue(book.stamp)
        self.assertEqual([number for number, values in book.grid('Plan & list')], [9, 10, 12, 13])

    def test_missing_table_and_missing_file_are_messages(self):
        table_workbook(self.path, '', ['One'])
        self.assertIsNone(R.Book(self.path).table('NOPE'))
        self.assertIsNone(R.Book(self.path).grid('NOPE'))
        with self.assertRaises(R.ReadError):
            R.Book(self.path + 'x')
        with open(self.path, 'w') as stream:
            stream.write('not a workbook')
        with self.assertRaises(R.ReadError):
            R.Book(self.path)

    def test_reading_leaves_the_workbook_unchanged(self):
        table_workbook(self.path, '<row r="10"><c r="C10"><v>1</v></c></row>', ['One'])
        with open(self.path, 'rb') as stream:
            before = stream.read()
        R.Book(self.path).table('TIDP')
        R.Book(self.path).grid('Plan & list')
        with open(self.path, 'rb') as stream:
            self.assertEqual(stream.read(), before)

    def test_rows_to_drawings(self):
        headers = [label.replace(' ', '\n') for key, label in T.COLUMNS]
        base = dict((key, 'x') for key, label in T.COLUMNS)
        drawing = dict(base, type='DWG', number=' 000001 ', name='A\nB', model='M1 &\nM2')
        table = {'headers': headers, 'rows': [(10, [drawing[k] for k, label in T.COLUMNS]),
                                              (11, [dict(base, type='MOD')[k] for k, label in T.COLUMNS])]}
        rows = T.tidp_rows(table)
        self.assertEqual([(r['row'], r['number'], r['name'], r['models']) for r in rows],
                         [(10, '000001', 'A B', ['M1', 'M2'])])
        with self.assertRaises(T.LinkError):
            T.tidp_rows({'headers': headers[1:], 'rows': []})

    def test_drive_without_mapping_stays(self):
        self.assertEqual(R.to_unc('C:\\a\\b.xlsx'), 'C:\\a\\b.xlsx')


    def test_values_come_back_as_excel_shows_them(self):
        """Bug A18: a list typed as 001 or 1-2 must not come back as a number or a date serial."""
        cells = ('<row r="1"><c r="A1" s="1"><v>7</v></c><c r="B1" s="2"><v>46338</v></c><c r="C1" s="3"><v>46338.5</v></c>'
                 '<c r="D1"><v>1.1000000000000001</v></c><c r="E1" t="b"><v>1</v></c><c r="F1" t="e"><v>#N/A</v></c>'
                 '<c r="G1" t="str"><v>007</v></c><c r="H1" s="4"><v>12</v></c><c r="I1" s="1"><v>1234</v></c></row>'
                 '<row r="2"><c r="A2" s="1"/><c r="B2" s="2"/></row>')
        table_workbook(self.path, cells, ['One'])
        with zipfile.ZipFile(self.path, 'a') as z:
            z.writestr('xl/styles.xml', '<styleSheet><numFmts><numFmt numFmtId="164" formatCode="000"/>'
                       '<numFmt numFmtId="165" formatCode="[$-409]d\\-mmm\\-yy;@"/><numFmt numFmtId="166" '
                       'formatCode="0&quot; day&quot;"/></numFmts><cellStyleXfs><xf numFmtId="14"/></cellStyleXfs>'
                       '<cellXfs><xf numFmtId="0"/><xf numFmtId="164"/><xf numFmtId="14"/><xf numFmtId="165"/>'
                       '<xf numFmtId="166"/></cellXfs></styleSheet>')
        grid = R.Book(self.path).grid('Plan & list')
        self.assertEqual(len(grid), 1)
        self.assertEqual(grid[0][1][:9], ['007', '12/11/2026', '12/11/2026', '1.1', 'TRUE', '#N/A', '007', '12', '1234'])

    def test_first_days_of_1900_and_the_1904_calendar(self):
        self.assertEqual(R._number_text('1', 'date', False), '01/01/1900')
        self.assertEqual(R._number_text('61', 'date', False), '01/03/1900')
        self.assertEqual(R._number_text('0', 'date', True), '01/01/1904')
        self.assertEqual(R._number_text('0.5', 'date', False), '0.5')

    def test_reads_what_the_shared_writer_makes(self):
        """The same cells through xlsx_core, with text that looks like a number, a line break and an odd character."""
        rows = [[u'001', u'Plan\nupper', u'x\x0by'], [u'1-2', u'R\xe9sum\xe9 \u0645', u'']]
        X.write_workbook(self.path, [X.WorksheetSpec('Sheets', headers=['Sheet Number', 'Sheet Name', 'Note'], rows=rows)])
        grid = R.Book(self.path).grid('Sheets')
        self.assertEqual([values[:2] for number, values in grid[1:]], [rows[0][:2], rows[1][:2]])


PARAM, FLAG, COUNT = 'guid:p', 'builtin:-9', 'parameter:5'


def list_link(**extra):
    value = {'v': 1, 'kind': 'list', 'id': 'L1', 'path': 'C:\\list.xlsx', 'tab': 'Sheets', 'header_row': 3, 'columns': [
        {'key': 'number', 'label': 'number', 'header': 'Sheet No.', 'kind': 'text'},
        {'key': 'name', 'label': 'name', 'header': 'Title', 'kind': 'text'},
        {'key': PARAM, 'label': 'Zone', 'header': 'Zone', 'kind': 'text'},
        {'key': FLAG, 'label': 'In list', 'header': 'Listed', 'kind': 'yesno'}]}
    value.update(extra)
    return T.normalise_link(value)


def grid(*rows):
    return [(1, ['Drawing list', '', '', '']), (3, ['Sheet No.', 'Title', 'Zone', 'Listed'])] + [
        (number, list(values)) for number, values in enumerate(rows, 4)]


def model_sheet(sid, number, name='Plan', zone='', listed='Yes', record=None):
    return {'id': sid, 'unique_id': 'u%d' % sid, 'number': number, 'name': name, 'record': record, 'readonly': [],
            'values': {PARAM: zone, FLAG: listed}}


class ListTests(unittest.TestCase):
    """Any workbook that is not a TIDP: columns matched once, then the same compare."""

    def sync(self, rows, sheets, the_link=None):
        the_link = the_link or list_link()
        return T.compare(T.list_rows(grid(*rows), the_link), sheets, the_link)

    def test_the_header_row_and_the_columns_are_found(self):
        rows = grid(['A-101', 'Plan', 'Z1', 'yes'])
        self.assertEqual(T.find_header_row(rows), 3)
        self.assertEqual(T.list_columns(rows, 3)[2], ('Zone', 'Z1'))
        chosen = T.suggest_columns(['Sheet No.', 'Title', 'Zone', 'Other', 'Number'], [(PARAM, 'zone'), ('k', 'Title')])
        self.assertEqual(chosen, {'Sheet No.': 'number', 'Title': 'name', 'Zone': PARAM})
        self.assertEqual(T.find_header_row([(2, ['', 'only text']), (5, ['a', 'b', 'c'])]), 5)
        self.assertEqual(T.find_header_row([]), 0)
        self.assertTrue(T.looks_like_list(rows))
        self.assertFalse(T.looks_like_list([(2, ['Project', 'Name of client']), (4, ['Note'])]) or T.looks_like_list([]))
        self.assertEqual([h for h, i in T.headers_of(['Date', '', 'date', 'A\nB'])], ['Date', 'date (2)', 'A B'])

    def test_new_changed_same_and_missing(self):
        base = T.make_record('u2', {'number': 'A-102', 'name': 'Old', PARAM: 'Z', FLAG: 'Yes'}, list_link())
        result = self.sync([['A-101', 'New', 'Z1', 'no'], ['A-102', 'Better', 'Z', 'x'], ['', '', '', ''],
                            ['A-103', 'Plan', '', '']],
                           [model_sheet(2, 'A-102', 'Old', 'Z', record=base), model_sheet(3, 'A-103'), model_sheet(4, 'B-1')])
        self.assertEqual([(i['group'], i['tick']) for i in result['items']],
                         [(T.GROUP_NEW, True), (T.GROUP_CHANGED, True), (T.GROUP_LINK, True), (T.GROUP_GONE, False)])
        plan = T.build_plan([i for i in result['items'] if i['tick']], list_link())
        self.assertEqual(plan['create'][0]['values'], {PARAM: 'Z1', FLAG: 'No'})
        self.assertEqual(plan['edits'], [{'id': 2, 'field': 'name', 'value': 'Better', 'old': 'Old'}])
        self.assertEqual([r['id'] for r in plan['records']], [2, 3])

    def test_same_number_with_another_name_is_never_ticked(self):
        item = self.sync([['1', 'Roof', '', '']], [model_sheet(1, '1', 'Lobby')])['items'][0]
        self.assertEqual((item['group'], item['tick']), (T.GROUP_OTHER, False))

    def test_a_record_from_another_workbook_does_not_count(self):
        base = T.make_record('u1', {'number': '1', 'name': 'Lobby', PARAM: '', FLAG: ''}, list_link(id='OLD'))
        item = self.sync([['1', 'Roof', '', '']], [model_sheet(1, '1', 'Lobby', record=base)])['items'][0]
        self.assertEqual((item['group'], item['tick']), (T.GROUP_OTHER, False))

    def test_values_that_do_not_fit_are_named_and_left_out(self):
        columns = list_link()['columns'] + [{'key': COUNT, 'label': 'Count', 'header': 'Count', 'kind': 'whole'}]
        the_link = list_link(columns=columns)
        rows = [(3, ['Sheet No.', 'Title', 'Zone', 'Listed', 'Count']), (4, ['1', 'Plan', '#N/A', 'maybe', '2.5'])]
        row = T.list_rows(rows, the_link)[0]
        self.assertEqual((row[PARAM], row[FLAG], row[COUNT], len(row['errors'])), ('', '', '', 3))
        item = T.compare([row], [], the_link)['items'][0]
        self.assertEqual((item['group'], len(item['notes'])), (T.GROUP_NEW, 3))

    def test_problem_rows(self):
        result = self.sync([['', 'No number', '', ''], ['#REF!', 'x', '', ''], ['A:1', 'x', '', ''], ['1', 'a', '', ''],
                            ['1', 'b', '', '']], [])
        self.assertEqual(set(i['group'] for i in result['items']), {T.GROUP_PROBLEM})
        self.assertIn('"Sheet No." is empty', result['items'][0]['notes'][0])

    def test_without_a_name_column_the_number_is_enough(self):
        the_link = list_link(columns=[c for c in list_link()['columns'] if c['key'] != 'name'])
        result = self.sync([['1', 'Anything', 'Z', ''], ['2', 'x', '', '']], [model_sheet(1, '1', 'Lobby')], the_link)
        self.assertEqual([(i['group'], i['tick']) for i in result['items']], [(T.GROUP_NEW, True), (T.GROUP_LINK, True)])
        self.assertEqual([c['field'] for c in result['items'][1]['changes']], [PARAM])

    def test_short_numbers_are_fine_in_an_ordinary_list(self):
        rows = [['%03d' % n, 'P%d' % n, '', ''] for n in range(1, 20)] + [['7', 'Odd', '', '']]
        self.assertEqual(set(i['group'] for i in self.sync(rows, [])['items']), {T.GROUP_NEW})

    def test_a_line_break_or_extra_space_is_not_a_change(self):
        """Bug A6: a value that only differs in invisible spacing came back as an edit every time."""
        base = T.make_record('u1', {'number': '1', 'name': 'Roof plan', PARAM: 'Z', FLAG: ''}, list_link())
        result = self.sync([['1', 'Roof\n plan', ' Z ', '']], [model_sheet(1, '1', 'Roof  plan', 'Z', record=base)])
        self.assertEqual((result['items'], result['in_sync']), ([], 1))

    def test_a_column_that_is_gone_is_a_clear_message(self):
        with self.assertRaises(T.LinkError) as caught:
            T.list_rows([(3, ['Sheet No.', 'Zone', 'Listed'])], list_link())
        self.assertIn('Title', str(caught.exception))


class StructureTests(unittest.TestCase):
    MODULES = ('ssn_link.py', 'ssn_link_logic.py', 'ssn_link_reader.py', 'ssn_link_store.py', 'ssn_link_writes.py')

    def read(self, name):
        with open(os.path.join(TOOL, name), encoding='utf-8-sig') as stream:
            return stream.read()

    def test_every_control_and_handler_exists(self):
        source = self.read('ssn_link.py') + self.read('ssn_actions.py')
        for name in ('ExcelLinkUI.xaml', 'ExcelSyncUI.xaml'):
            text = self.read(name)
            ET.fromstring(text)
            self.assertEqual(re.findall(r'="(?:White|Black|#[0-9A-Fa-f]{6,8})"', text), [])
            for handler in re.findall(r'="(UIe_\w+)"', text):
                self.assertIn('def {0}('.format(handler), source, handler)
        controls = set(re.findall(r'x:Name="(UI_\w+)"', self.read('ExcelLinkUI.xaml') + self.read('ExcelSyncUI.xaml')
                                  + self.read('SheetStudioNextUI.xaml')))
        used = set(re.findall(r'(?:self|window)\.(UI_\w+)', self.read('ssn_link.py')))
        self.assertEqual(used - controls, set())

    def test_only_the_handler_side_touches_revit(self):
        for name in self.MODULES:
            names = set()
            for node in ast.walk(ast.parse(self.read(name))):
                if isinstance(node, ast.ImportFrom):
                    names.add(node.module)
            revit = any((module or '').startswith('Autodesk') for module in names)
            self.assertEqual(revit, name in ('ssn_link_store.py', 'ssn_link_writes.py'), name)

    def test_the_workbook_is_only_read(self):
        source = self.read('ssn_link.py') + self.read('ssn_link_reader.py') + self.read('ssn_link_writes.py')
        for word in ('write_workbook', 'SaveFileDialog', "'wb'", 'FileAccess.Write', 'FileAccess.ReadWrite', '.Save('):
            self.assertNotIn(word, source)
        self.assertIn('FileAccess.Read, FileShare.ReadWrite', source)

    def test_no_sheet_is_ever_deleted(self):
        source = self.read('ssn_link_writes.py')
        self.assertEqual(re.findall(r'doc\.Delete\(([^)]*)\)', source), ['holder.Id'])


if __name__ == '__main__':
    unittest.main()
