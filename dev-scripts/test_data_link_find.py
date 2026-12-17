#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P7 text semantics and real detached window/staging integration, no Revit."""
import os
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_data_link_values import row, spec, values
from test_data_link_editing import detached_window_class
from bainona import data_link_find as find
from bainona import data_link_logic as logic

COL = 'builtin:-100|instance'


def model(texts=('old',), **kwargs):
    rows = [row(uid='u' + str(i), display=t, raw=t, **kwargs) for i, t in enumerate(texts)]
    for i, record in enumerate(rows):
        record['element_id'] = str(21474836550 + i)
    return values.StagedEdits(rows, [spec()]), rows


def preview(staging, rows, **kwargs):
    options = dict(match='not_empty', action='set', replacement='new')
    options.update(kwargs)
    return find.preview(staging, rows, [COL], **options)


class EngineTests(unittest.TestCase):
    def test_match_modes_and_case(self):
        for mode, needle in [('contains', 'aB'), ('exact', 'abAB'), ('starts', 'ab'), ('ends', 'AB')]:
            self.assertTrue(find.transform('Abab', mode, needle, 'set', 'X')[0])
            self.assertFalse(find.transform('Abab', mode, needle, 'set', 'X', True)[0])
        self.assertTrue(find.transform('Abab', 'exact', 'Abab', 'set', 'X', True)[0])

    def test_literal_contains_all_occurrences_preserves_nonmatches(self):
        self.assertEqual(find.transform('A.b a.B aab', 'contains', 'a.b', 'replace', r'\1$'),
                         (True, r'\1$ \1$ aab'))
        self.assertEqual(find.transform('aaaaa', 'contains', 'aa', 'replace', 'X'), (True, 'XXa'))
        self.assertEqual(find.transform('NO', 'contains', 'yes', 'replace', ''), (False, 'NO'))

    def test_exact_and_edge_replace(self):
        cases = [('exact', 'abc', 'X'), ('starts', 'ab', 'Xc'), ('ends', 'bc', 'aX')]
        for mode, needle, expected in cases:
            self.assertEqual(find.transform('abc', mode, needle, 'replace', 'X'), (True, expected))

    def test_empty_none_whitespace_and_empty_replacement(self):
        for value in ('', None):
            self.assertEqual(find.transform(value, 'empty', 'ignored', 'replace', '001'), (True, '001'))
            self.assertEqual(find.transform(value, 'not_empty', '', 'set', '001'), (False, ''))
            self.assertEqual(find.transform(value, 'exact', '', 'set', '001'), (True, '001'))
        self.assertEqual(find.transform(' ', 'not_empty', '', 'replace', ''), (True, ''))
        self.assertFalse(find.transform(' ', 'empty', '', 'clear')[0])
        self.assertEqual(find.transform('one', 'exact', 'one', 'replace', ''), (True, ''))

    def test_blank_find_rejected_without_synthetic_insertions(self):
        for mode in ('contains', 'starts', 'ends'):
            with self.assertRaises(ValueError):
                find.transform('abc', mode, '', 'replace', 'X')
        for match, action in [('regex', 'replace'), ('contains', 'bad')]:
            with self.assertRaises(ValueError):
                find.transform('abc', match, 'a', action)

    def test_arabic_no_normalization_or_diacritic_folding(self):
        self.assertEqual(find.transform('باب 001 باب', 'contains', 'باب', 'replace', 'غرفة'),
                         (True, 'غرفة 001 غرفة'))
        self.assertEqual(find.transform('أ بَاب ا', 'contains', 'باب', 'replace', 'X'), (False, 'أ بَاب ا'))
        self.assertEqual(find.transform('أ', 'exact', 'ا', 'set', 'X'), (False, 'أ'))

    def test_unicode_case_is_simple_and_indices_do_not_expand(self):
        self.assertEqual(find.transform('Éa éA', 'contains', 'éa', 'replace', 'X'), (True, 'X X'))
        self.assertEqual(find.transform('Straße', 'contains', 'SS', 'replace', 'X'), (False, 'Straße'))
        self.assertEqual(find.transform('İX', 'ends', 'x', 'replace', 'Q'), (True, 'İQ'))
        self.assertEqual(find.transform('A😀a', 'contains', 'a', 'replace', 'باب'), (True, 'باب😀باب'))

    def test_prefix_suffix_idempotent_with_chosen_case_rule(self):
        for action, addition in [('prefix', 'OA-'), ('suffix', '-باب')]:
            result = find.transform('001', 'not_empty', '', action, addition)[1]
            self.assertEqual(find.transform(result, 'not_empty', '', action, addition), (True, result))
        self.assertEqual(find.transform('oa-001', 'not_empty', '', 'prefix', 'OA-'), (True, 'oa-001'))
        self.assertEqual(find.transform('oa-001', 'not_empty', '', 'prefix', 'OA-', True), (True, 'OA-oa-001'))
        self.assertEqual(find.transform('', 'empty', '', 'prefix', 'باب'), (True, 'باب'))
        self.assertEqual(find.transform('001', 'not_empty', '', 'suffix', ''), (True, '001'))

    def test_clear_gate_readonly_unchanged_and_missing_counts(self):
        staging, rows = model(('old', 'locked', '', 'unclearable'), can_clear=True)
        rows[1]['cells'][COL].update(editable=False, reason='Driven by global parameter')
        rows[3]['cells'][COL]['can_clear'] = False
        rows.append(dict(unique_id='missing', cells={}))
        result = preview(staging, rows, match='not_empty', action='clear')
        self.assertEqual(result['counts'], dict(scoped_rows=5, matched=3, will_change=1,
            readonly=1, unchanged=0, cannot_clear=1, missing=1, excluded_cells=0))
        self.assertIn('does not support clearing', result['cells'][2]['reason'])
        self.assertFalse(staging.edits)
        self.assertEqual(find.stage_preview(result, staging), 1)
        self.assertEqual(staging.edits[('u0', COL)]['value'], '')
        self.assertNotIn(('u3', COL), staging.edits)
        result = preview(staging, rows, match='empty', action='clear')
        self.assertEqual(result['counts']['unchanged'], 2)

    def test_set_empty_obeys_existing_string_parser(self):
        staging, rows = model(('old',), can_clear=False)
        result = preview(staging, rows, action='set', replacement='')
        self.assertEqual(find.stage_preview(result, staging), 1)
        self.assertEqual(staging.edits[('u0', COL)]['value'], '')
        self.assertFalse(staging.edits[('u0', COL)]['clear'])

    def test_numeric_yesno_and_type_columns_excluded_with_visible_reason(self):
        specs = [spec()] + [dict(spec(storage), key=storage) for storage in ('Integer', 'Double', 'ElementId')]
        specs += [dict(spec('Integer', data_type='autodesk.spec:spec.bool-1.0.0'), key='bool'), dict(logic.TYPE_SPEC)]
        ids = [logic.column_id(s) for s in specs]
        options = find.column_options(specs, list(logic.FIXED_FIELDS) + ids + ids)
        self.assertEqual(len(options), len(specs))
        self.assertEqual([o['id'] for o in options if o['eligible']], [COL])
        self.assertIn('YesNo', options[4]['reason'])
        self.assertTrue(all('Excluded:' in o['reason'] for o in options[1:]))
        staging, rows = model()
        staging.specs.update((logic.column_id(s), s) for s in specs)
        for col in ids[1:]:
            rows[0]['cells'][col] = dict(display='old', raw=1, storage='Integer', editable=True)
        result = find.preview(staging, rows, ids, 'not_empty', action='set', replacement='new')
        self.assertEqual(len(result['excluded_columns']), 5)
        self.assertEqual(len(result['cells']), 1)
        with self.assertRaises(ValueError):
            find.preview(staging, rows, ids[1:], 'not_empty')

    def test_cell_storage_mismatch_is_excluded_even_with_string_spec(self):
        staging, rows = model()
        rows[0]['cells'][COL]['storage'] = 'Double'
        result = preview(staging, rows)
        self.assertEqual(result['counts']['excluded_cells'], 1)
        self.assertFalse(result['cells'])

    def test_multiple_columns_with_identical_labels_keep_parameter_identity(self):
        staging, rows = model(('001',))
        other = dict(spec(), key='shared:another-guid')
        other_col = logic.column_id(other)
        staging.specs[other_col] = other
        rows[0]['cells'][other_col] = dict(rows[0]['cells'][COL], display='باب', raw='باب')
        result = find.preview(staging, rows, [COL, other_col], 'not_empty', action='suffix', replacement='-X')
        self.assertEqual(result['counts']['will_change'], 2)
        find.stage_preview(result, staging)
        self.assertEqual(staging.edits[('u0', COL)]['value'], '001-X')
        self.assertEqual(staging.edits[('u0', other_col)]['value'], 'باب-X')

    def test_unset_string_empty_match_preserves_has_value_baseline(self):
        staging, rows = model((None,), has_value=False)
        result = preview(staging, rows, match='empty', replacement='001')
        find.stage_preview(result, staging)
        edit = staging.edits[('u0', COL)]
        self.assertIsNone(edit['original_raw'])
        self.assertFalse(edit['original_has_value'])
        self.assertEqual(edit['value'], '001')

    def test_ticked_only_zero_ticks_dedup_and_loaded_rows_only(self):
        staging, rows = model(('001', '002', '003'))
        self.assertEqual(preview(staging, rows, ticked_only=True)['counts']['scoped_rows'], 0)
        result = preview(staging, rows + [rows[0]], ticked_only=True, ticked_ids=['u0', 'not-loaded'])
        self.assertEqual([r['unique_id'] for r in result['cells']], ['u0'])
        self.assertEqual(preview(staging, rows[:1])['counts']['scoped_rows'], 1)

    def test_readonly_spatial_schedule_link_and_new_rows_skip_even_with_editable_flag(self):
        for spec_flag in ('spatial_readonly', 'schedule_readonly'):
            staging, rows = model()
            staging.specs[COL][spec_flag] = 'Schedule-only field' if spec_flag == 'schedule_readonly' else True
            self.assertEqual(preview(staging, rows)['counts']['readonly'], 1)
        for flag in ('is_linked', 'is_new', 'error'):
            staging, rows = model()
            rows[0][flag] = True
            self.assertEqual(preview(staging, rows)['counts']['readonly'], 1)

    def test_preview_uses_staged_values_and_preserves_original_baseline(self):
        staging, rows = model(('001 old',))
        staging.stage('u0', COL, 'باب 001')
        before = staging.payload()
        result = preview(staging, rows, match='contains', needle='باب', action='replace', replacement='غرفة')
        self.assertEqual(staging.payload(), before)
        self.assertEqual(result['cells'][0]['current'], 'باب 001')
        find.stage_preview(result, staging)
        edit = staging.edits[('u0', COL)]
        self.assertEqual((edit['value'], edit['original_raw'], edit['original_has_value']), ('غرفة 001', '001 old', True))

    def test_return_to_original_removes_edit_and_preserves_other_cells(self):
        staging, rows = model(('old', 'untouched'))
        staging.stage('u0', COL, 'new')
        staging.stage('u1', COL, 'other edit')
        result = preview(staging, rows[:1], replacement='old')
        find.stage_preview(result, staging)
        self.assertEqual(set(staging.edits), {('u1', COL)})

    def test_rerun_prefix_uses_staged_text_and_is_unchanged(self):
        staging, rows = model(('001', '002'))
        result = preview(staging, rows, action='prefix', replacement='OA-')
        find.stage_preview(result, staging)
        result = preview(staging, rows, action='prefix', replacement='OA-')
        self.assertEqual((result['counts']['will_change'], result['counts']['unchanged']), (0, 2))

    def test_stage_stale_preview_is_atomic(self):
        for mutation in ('text', 'editable', 'storage', 'clear', 'spec'):
            staging, rows = model(('first', 'second'), can_clear=True)
            result = preview(staging, rows, action='clear')
            if mutation == 'text':
                staging.stage('u1', COL, 'later edit')
            elif mutation == 'spec':
                staging.specs[COL]['storage'] = 'Double'
            else:
                rows[1]['cells'][COL][dict(editable='editable', storage='storage', clear='can_clear')[mutation]] = (
                    'Double' if mutation == 'storage' else False)
            before = dict(staging.edits)
            with self.assertRaises(ValueError):
                find.stage_preview(result, staging)
            self.assertEqual(staging.edits, before)

    def test_batch_validation_same_type_conflicts_and_payload_blocking(self):
        staging, rows = model(('a', 'b'))
        type_col = 'builtin:-100|type'
        for record in rows:
            record['cells'][type_col] = record['cells'].pop(COL)
        staging = values.StagedEdits(rows, [spec(owner='type')])
        result = find.preview(staging, rows, [type_col], 'not_empty', action='prefix', replacement='OA-')
        validate = staging.validate = Mock(wraps=staging.validate)
        find.stage_preview(result, staging)
        validate.assert_called_once_with()
        self.assertEqual(len(staging.problems), 2)
        with self.assertRaises(ValueError):
            staging.payload()
        staging.clear()
        self.assertFalse(staging.edits or staging.problems)


class Items(list):
    @property
    def Count(self):
        return len(self)

    def Add(self, item):
        self.append(item)


class Table(object):
    def __init__(self):
        self.Columns = NS(Add=lambda *args: None)
        self.records = []
        self.Rows = NS(Add=lambda *args: self.records.append(args))
        self.DefaultView = self.records


class WindowTests(unittest.TestCase):
    def setUp(self):
        cls = detached_window_class()
        cls.UIe_find_preview.__globals__.update(find=find, DataTable=Table, String=str, Boolean=bool)
        self.w = w = cls.__new__(cls)
        w._staged, w._rows = model(('old 001', 'باب 002'))
        w._specs, w._fields = list(w._staged.specs.values()), [COL]
        w._ready, w._syncing, w._find_active = True, False, True
        w._busy = w._pending = w._unresolved = w._reviewing = w.closed = False
        w._editor, w._committing, w._find_result = None, False, None
        w._spatial_mode, w._schedule_mode, w._schedule_info = '', False, None
        w._scope, w._mode, w._checked, w._columns = 'model', 'instances', {'-1'}, [COL]
        w._ticked, w._display = {'u0'}, {}
        w._visible = []  # Search-hidden rows still belong to loaded scope.
        w._filters = {'some filter': {'a'}}
        w.handler = NS(submit=Mock())
        w._update_controls, w._render_find_columns = Mock(), Mock()
        w.UI_find_columns = NS(SelectedItems=Items([{'Id': COL}]))
        w.UI_find_match, w.UI_find_action = NS(SelectedIndex=5), NS(SelectedIndex=4)
        w.UI_find_text, w.UI_find_value = NS(Text=''), NS(Text='غرفة 003')
        w.UI_find_case, w.UI_find_ticked = NS(IsChecked=False), NS(IsChecked=False)
        for name in ('UI_find_preview', 'UI_find_stage', 'UI_find_counts', 'UI_find_empty',
                     'UI_find_workspace', 'UI_data_workspace', 'UI_profile_prompt', 'UI_find_source',
                     'UI_find_run', 'UI_find_options', 'UI_prompt_label', 'UI_profile_name', 'UI_prompt_confirm'):
            setattr(w, name, NS())
        w.UI_tabs = NS(SelectedIndex=3)

    def test_preview_stage_paints_and_uses_unchanged_apply_request(self):
        w = self.w
        w.UIe_find_preview(None, None)
        self.assertEqual(w._find_result['counts']['will_change'], 2)
        self.assertFalse(w._staged.edits)
        self.assertFalse(w.handler.submit.called)
        w.UIe_find_stage(None, None)
        self.assertIsNone(w._find_result)
        self.assertEqual(len(w._staged.edits), 2)
        self.assertFalse(w.UI_find_stage.IsEnabled)
        w.UIe_apply(None, None)
        w.handler.submit.assert_called_once_with(('apply', w._staged.payload()))
        self.assertEqual(values.thaw_edits(w._staged.payload())[0]['original_raw'], 'old 001')

    def test_ticked_only_and_no_ticks_do_not_fall_back_to_all(self):
        w = self.w
        w.UI_find_ticked.IsChecked = True
        w.UIe_find_preview(None, None)
        self.assertEqual(w._find_result['counts']['will_change'], 1)
        w._ticked.clear()
        w.UIe_find_preview(None, None)
        self.assertFalse(w._find_result['cells'])

    def test_source_navigation_keeps_same_grid_and_staging_in_all_three_modes(self):
        w = self.w
        for source_index, spatial, schedule in ((0, '', False), (1, 'rooms', False), (2, '', True)):
            w._spatial_mode, w._schedule_mode, w._find_active = spatial, schedule, False
            w._staged.stage('u0', COL, 'typed first')
            staging, rows, filters, ticks = w._staged, w._rows, w._filters, w._ticked
            w.UI_tabs.SelectedIndex = 3
            args = NS(OriginalSource=w.UI_tabs)
            w.UIe_tab(None, args)
            w.UI_tabs.SelectedIndex = source_index
            w.UIe_tab(None, args)
            self.assertIs(w._staged, staging)
            self.assertIs(w._rows, rows)
            self.assertIs(w._filters, filters)
            self.assertIs(w._ticked, ticks)
            self.assertEqual(w.UI_data_workspace.Visibility, 'visible')
            self.assertFalse(w.handler.submit.called)

    def test_other_source_is_blocked_while_find_edits_staged(self):
        w = self.w
        w._staged.stage('u0', COL, 'new')
        w.UI_tabs.SelectedIndex = 1
        w.UIe_tab(None, NS(OriginalSource=w.UI_tabs))
        self.assertEqual(w.UI_tabs.SelectedIndex, 3)
        self.assertFalse(w.handler.submit.called)

    def test_rule_changes_and_clear_invalidate_preview(self):
        w = self.w
        w.UIe_find_preview(None, None)
        w.UIe_find_changed(None, None)
        self.assertIsNone(w._find_result)
        w.UIe_find_preview(None, None)
        w._staged.clear()
        w._paint_edits()
        self.assertIsNone(w._find_result)

    def test_load_component_events_guarded_and_busy_cannot_stage(self):
        w = self.w
        w._ready = False
        w.UIe_find_changed(None, None)
        w.UIe_find_preview(None, None)
        w.UIe_find_stage(None, None)
        w._update_controls.assert_not_called()
        w._ready = True
        w.UIe_find_preview(None, None)
        for flag in ('_busy', '_pending', '_unresolved', '_reviewing'):
            setattr(w, flag, True)
            w.UIe_find_stage(None, None)
            setattr(w, flag, False)
        self.assertFalse(w._staged.edits)

    def test_clear_and_close_use_existing_discard_prompt_in_source_tab(self):
        w = self.w
        w._staged.stage('u0', COL, 'new')
        for action in ('clear', 'close'):
            w._discard_prompt(action)
            self.assertEqual(w.UI_tabs.SelectedIndex, 0)
            self.assertEqual(w._prompt_action, action)
            self.assertEqual(w.UI_profile_prompt.Visibility, 'visible')


class ApplyTests(unittest.TestCase):
    def test_staged_find_payload_uses_existing_writer_and_live_guards(self):
        # Use the existing stateful transaction/collector fake without changing
        # its implementation. This proves the real writer accepts the P7 wire.
        from test_data_link_write import WriterTests
        from bainona import data_link_write as writer
        helper = WriterTests()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        doc, specs, rows, staging = helper.build(3, raw='باب 001')
        staging.clear()
        col = logic.column_id(specs[0])
        result = find.preview(staging, rows, [col], 'contains', 'باب', 'replace', 'غرفة')
        find.stage_preview(result, staging)
        self.assertFalse(doc.sets or doc.transactions)
        self.assertEqual(doc.elements[1]._params[0].value, 'باب 001')
        # Change one value and one ownership after Preview/Stage. Apply rechecks
        # both and commits the remaining row using the original shared writer.
        doc.elements[2]._params[0].value = 'Concurrent edit'
        doc.owned.add(3)
        report = writer.apply(doc, staging.payload(), specs, None)
        self.assertEqual(report['counts'], dict(committed=1, skipped=2, rolled_back=0, unresolved=0))
        self.assertEqual(doc.elements[1]._params[0].value, 'غرفة 001')
        self.assertEqual(doc.elements[2]._params[0].value, 'Concurrent edit')
        self.assertEqual(doc.elements[3]._params[0].value, 'باب 001')


if __name__ == '__main__':
    unittest.main()
