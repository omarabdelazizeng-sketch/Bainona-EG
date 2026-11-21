#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Staging contracts under CPython; no WPF/Revit required."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                              'Bainona-EG.extension', 'lib'))
from bainona import data_link_values as values


def spec(storage='String', owner='instance', data_type=''):
    return dict(key='builtin:-100', owner=owner, name='Comments', storage=storage, data_type=data_type)


def row(uid='u1', display='old', raw='old', editable=True, has_value=True, typ='10', can_clear=False):
    return dict(unique_id=uid, type_id=typ, type_unique_id='type-' + typ,
                cells={'builtin:-100|instance': dict(display=display, raw=raw, editable=editable,
                       has_value=has_value, storage='String', can_clear=can_clear)})


class ValuesTests(unittest.TestCase):
    col = 'builtin:-100|instance'

    def test_arabic_leading_zeros_empty_string_and_originals(self):
        model = values.StagedEdits([row(display='0012', raw='0012')], [spec()])
        model.stage('u1', self.col, 'باب 001')
        edit = model.edits[('u1', self.col)]
        self.assertEqual(edit['value'], 'باب 001')
        self.assertIn('Was: 0012', model.tooltip('u1', self.col))
        model.stage('u1', self.col, '')
        self.assertEqual(model.edits[('u1', self.col)]['value'], '')
        model.stage('u1', self.col, '0012')
        self.assertFalse(model.edits)

    def test_unchanged_rounded_display_never_stages_double(self):
        model = values.StagedEdits([row(display='1235 mm', raw=4.0503937007874)], [spec('Double')])
        model.stage('u1', self.col, '1235 mm')
        self.assertFalse(model.edits)
        model.stage('u1', self.col, '1234.56 mm')
        self.assertEqual(model.edits[('u1', self.col)]['value'], '1234.56 mm')
        self.assertEqual(float(model.payload()[0][3]), 4.0503937007874)

    def test_integer_yesno_and_bad_storage(self):
        cell = {}
        for typed, expected in [('0012', 12), ('-3', -3), ('+2', 2), ('١٢', 12)]:
            self.assertEqual(values.parse(typed, spec('Integer'), cell), (expected, False, ''))
        for typed in ('1.5', '2e3', 'NaN', str(2**31), ''):
            self.assertTrue(values.parse(typed, spec('Integer'), cell)[2])
        yesno = spec('Integer', data_type='autodesk.spec:spec.bool-1.0.0')
        for typed in ('YES', 'Yes', '1', 'TrUe'):
            self.assertEqual(values.parse(typed, yesno, cell)[0], 1)
        for typed in ('NO', '0', 'fAlSe'):
            self.assertEqual(values.parse(typed, yesno, cell)[0], 0)
        self.assertTrue(values.parse('maybe', yesno, cell)[2])
        self.assertTrue(values.parse('x', spec('None'), cell)[2])

    def test_blanks_clear_only_supported_kinds_and_import_can_defer(self):
        for storage in ('Integer', 'Double', 'ElementId'):
            self.assertTrue(values.parse(' ', spec(storage), {})[2])
            self.assertEqual(values.parse('', spec(storage), {'can_clear': True}), (None, True, ''))
        self.assertEqual(values.parse(' ', spec(), {}), (' ', False, ''))

    def test_choices_special_negative_long_ids_unknown_and_ambiguous(self):
        choices = [('Level 01', '21474836550'), ('Auto', '-2'), ('Duplicate', '1'), ('duplicate', '2')]
        self.assertEqual(values.parse('LEVEL 01', spec('ElementId'), {}, choices)[0], '21474836550')
        self.assertEqual(values.parse('auto', spec('ElementId'), {}, choices)[0], '-2')
        self.assertIn('Ambiguous', values.parse('duplicate', spec('ElementId'), {}, choices)[2])
        self.assertIn('Unknown', values.parse('21474836550', spec('ElementId'), {}, choices)[2])

    def test_absent_and_readonly_never_stage(self):
        absent = dict(unique_id='u2', cells={})
        model = values.StagedEdits([row(editable=False), absent], [spec()])
        self.assertFalse(model.stage('u1', self.col, 'new'))
        self.assertFalse(model.stage('u2', self.col, 'new'))
        self.assertFalse(model.edits)

    def test_type_conflicts_all_cells_and_affects_count_survives_filter(self):
        rows = [row(uid='u1'), row(uid='u2'), row(uid='u3', typ='20')]
        col = 'builtin:-100|type'
        for item in rows:
            item['cells'][col] = item['cells'].pop(self.col)
        model = values.StagedEdits(rows, [spec(owner='type')])
        model.stage('u1', col, 'a')
        self.assertIn('affects 2 elements', model.tooltip('u1', col))
        model.stage('u2', col, 'b')
        self.assertEqual(set(model.problems), {('u1', col), ('u2', col)})
        with self.assertRaises(ValueError):
            model.payload()
        model.stage('u2', col, 'a')
        self.assertFalse(model.problems)
        model.stage('u2', col, 'old')
        self.assertEqual(len(model.edits), 1)

    def test_paste_visible_order_clicked_start_trailing_empty_extra_and_readonly(self):
        rows = [row(uid='u' + str(i), editable=i != 3) for i in range(5)]
        model = values.StagedEdits(rows, [spec()])
        notice = model.paste_column([rows[4], rows[1], rows[3], rows[0]], 'u1', self.col,
                                    ['001', '', 'باب', 'extra', ''])
        self.assertEqual(model.edits[('u1', self.col)]['value'], '001')
        self.assertEqual(model.edits[('u0', self.col)]['value'], 'باب')
        self.assertNotIn(('u4', self.col), model.edits)
        self.assertIn('1 extra', notice)
        self.assertIn('1 unavailable', notice)
        self.assertIn('No current', model.paste_column(rows, 'missing', self.col, ['x']))

    def test_payload_is_detached_and_clear(self):
        model = values.StagedEdits([row()], [spec()])
        model.stage('u1', self.col, '001')
        payload = model.payload()
        model.stage('u1', self.col, '002')
        self.assertEqual(values.thaw_edits(payload)[0]['text'], '001')
        self.assertEqual(values.thaw_edits(payload)[0]['original_raw'], 'old')
        model.clear()
        self.assertFalse(model.edits or model.problems)


if __name__ == '__main__':
    unittest.main()
