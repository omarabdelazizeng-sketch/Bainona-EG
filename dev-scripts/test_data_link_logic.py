#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Data Link pure grid contracts. No Revit, WPF or extra packages."""
import copy
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
from bainona import data_link_logic as L


MARK = u'builtin:-1001156|instance'
TYPE_MARK = u'builtin:-1001156|type'
WIDTH = u'parameter:12|type'


def spec(key=u'builtin:-1001156', owner='instance', name=u'Mark'):
    return {'key': key, 'name': name, 'owner': owner, 'storage': 'String',
            'data_type': u'', 'is_shared': False, 'group': u'Identity', 'count': 1}


def cell(display=u'D2', raw=u'D2', storage='String', has_value=True, editable=True):
    return {'display': display, 'raw': raw, 'storage': storage,
            'has_value': has_value, 'editable': editable, 'reason': u''}


def row(eid=u'491913', cells=None, **fields):
    result = {'unique_id': u'uid-' + eid, 'element_id': eid,
              'category': u'Doors', 'category_id': u'-2000023',
              'family': u'OA_Door_Single', 'type': u'D2', 'type_id': u'400001',
              'has_geometry': True, 'is_type': False,
              'cells': {MARK: cell()} if cells is None else cells}
    result.update(fields)
    return result


class ColumnTests(unittest.TestCase):
    def test_owner_is_part_of_identity_and_type_label(self):
        instance, type_spec = spec(), spec(owner='type')
        self.assertEqual(L.column_id(instance), MARK)
        self.assertEqual(L.column_id(type_spec), TYPE_MARK)
        self.assertEqual(L.spec_label(instance), u'Mark')
        self.assertEqual(L.spec_label(spec(owner='type', name=u'Fire Rating')), u'Fire Rating · Type')
        self.assertEqual(L.spec_label(spec(name=u'رقم الباب')), u'رقم الباب')

    def test_no_implicit_parameter_columns(self):
        self.assertEqual(L.default_column_ids([]), [])
        self.assertEqual(L.default_column_ids([spec(), spec(owner='type')]), [])

    def test_order_only_chosen_specs_once_and_preserves_owner(self):
        instance, type_spec = spec(), spec(owner='type')
        specs = [instance, type_spec, spec()]
        self.assertEqual(L.order_specs(specs, [TYPE_MARK, 'gone', MARK, TYPE_MARK]),
                         [type_spec, instance])
        self.assertEqual(L.order_specs(specs, []), [])
        self.assertEqual(L.order_specs([], [MARK]), [])


class CellTests(unittest.TestCase):
    def test_fixed_fields_and_64_bit_text_are_lossless(self):
        item = row(u'9223372036854775807', family=u'001-باب')
        for field in L.FIXED_FIELDS:
            self.assertEqual(L.cell_text(item, field), item[field])
            self.assertEqual(L.cell_state(item, field), 'value')
        self.assertIsInstance(L.cell_text(item, 'element_id'), str)
        self.assertEqual(L.cell_text(item, 'family'), u'001-باب')
        self.assertEqual(L.cell_state(row(family=None), 'family'), 'empty')
        del item['family']
        self.assertEqual(L.cell_state(item, 'family'), 'absent')

    def test_value_empty_absent_and_readonly_are_distinct(self):
        item = row(cells={MARK: cell(u'001'), TYPE_MARK: cell(u'', None, has_value=False),
                          WIDTH: cell(u'2100 mm', 2.1, storage='Double', editable=False)})
        self.assertEqual(L.cell_text(item, MARK), u'001')
        self.assertEqual(L.cell_state(item, MARK), 'value')
        self.assertEqual(L.cell_state(item, TYPE_MARK), 'empty')
        self.assertEqual(L.cell_state(item, 'missing|type'), 'absent')
        self.assertEqual(L.cell_text(item, 'missing|type'), u'')
        self.assertEqual(L.cell_state(item, WIDTH), 'readonly')
        self.assertEqual(L.cell_text(item, WIDTH), u'2100 mm')
        item['cells'][WIDTH] = cell(u'', None, editable=False, has_value=False)
        self.assertEqual(L.cell_state(item, WIDTH), 'readonly')
        self.assertEqual(L.cell_state(row(cells={MARK: cell(u'')}), MARK), 'empty')


class SearchFilterTests(unittest.TestCase):
    def test_search_each_fixed_field_and_only_chosen_parameters(self):
        item = row(u'9223372036854775807', cells={MARK: cell(u'001-باب'),
                                                TYPE_MARK: cell(u'Hidden value')})
        for query in ('9223372036854775807', 'DOORS', 'oa_door_single', 'd2'):
            self.assertEqual(L.search_rows([item], query, []), [item])
        self.assertEqual(L.search_rows([item], u'001-باب', [MARK]), [item])
        self.assertEqual(L.search_rows([item], u'باب', []), [])
        self.assertEqual(L.search_rows([item], 'hidden', [MARK]), [])
        self.assertEqual(L.search_rows([item], 'HIDDEN VALUE', [TYPE_MARK]), [item])
        self.assertEqual(L.search_rows([item], 'uid-', [MARK]), [])

    def test_search_literal_regex_characters_and_arabic(self):
        items = [row(u'1', {MARK: cell(u'باب [A].*')}), row(u'2', {MARK: cell(u'plain')})]
        for query in (u'باب', '[', '.', '*', '[a].*'):
            self.assertEqual(L.search_rows(items, query, [MARK]), [items[0]])
        self.assertEqual(L.search_rows(items, '.*plain', [MARK]), [])
        self.assertEqual(L.search_rows(items, '   ', []), items)
        self.assertEqual(L.search_rows(iter(items), None, []), items)

    def test_search_casefold_when_available(self):
        item = row(cells={MARK: cell(u'Straße')})
        self.assertEqual(L.search_rows([item], 'STRASSE', [MARK]), [item])

    def test_filter_and_across_columns_or_within_values(self):
        a = row(u'1', {MARK: cell(u'001')})
        b = row(u'2', {MARK: cell(u'002')}, category=u'Walls')
        c = row(u'3', {MARK: cell(u'003')})
        self.assertEqual(L.filter_rows([a, b, c], {MARK: {'001', '002'}, 'category': {'Doors'}}), [a])
        self.assertEqual(L.filter_rows([a, b, c], {}), [a, b, c])
        self.assertEqual(L.filter_rows([a, b], {MARK: set()}), [])
        self.assertEqual(L.filter_rows([a], {MARK: {'1'}}), [])

    def test_blank_filters_include_empty_absent_and_readonly_empty(self):
        items = [row(u'1', {}), row(u'2', {MARK: cell(u'', None, has_value=False)}),
                 row(u'3', {MARK: cell(u'', None, editable=False)}), row(u'4')]
        self.assertEqual(L.filter_rows(items, {MARK: {u'(blank)'}}), items[:3])
        self.assertEqual(L.filter_rows([row(family=u'')], {'family': {u'(blank)'}}), [row(family=u'')])

    def test_distinct_values_natural_sorted_blank_first_and_arabic(self):
        values = [u'D10', u'D2', u'', u'D2', u'باب10', u'باب2']
        items = [row(str(i), {MARK: cell(value)}) for i, value in enumerate(values)] + [row(cells={})]
        self.assertEqual(L.distinct_values(items, MARK), [u'(blank)', u'D2', u'D10', u'باب2', u'باب10'])
        self.assertEqual(L.distinct_values([], MARK), [])
        self.assertEqual(L.distinct_values([row(family=u'')], 'family'), [u'(blank)'])


class SortingTests(unittest.TestCase):
    def test_natural_stable_both_directions_and_leading_zeros(self):
        items = [row(u'1', type=u'D10'), row(u'2', type=u'D2'),
                 row(u'3', type=u'd02'), row(u'4', type=u'')]
        self.assertEqual(L.sort_rows(items, 'type'), [items[i] for i in (1, 2, 0, 3)])
        self.assertEqual(L.sort_rows(items, 'type', True), [items[i] for i in (0, 1, 2, 3)])
        self.assertEqual(items[0]['type'], u'D10')

    def test_numeric_raw_values_override_display_including_zero_negatives(self):
        items = [row(u'1', {WIDTH: cell(u'1 mm', 10.0, 'Double')}),
                 row(u'2', {WIDTH: cell(u'100 mm', 2.0, 'Double')}),
                 row(u'3', {WIDTH: cell(u'0 mm', 0, 'Integer')}),
                 row(u'4', {WIDTH: cell(u'-1 mm', -1, 'Integer')})]
        self.assertEqual(L.sort_rows(items, WIDTH), list(reversed(items)))
        self.assertEqual(L.sort_rows(items, WIDTH, True), items)

    def test_all_blank_kinds_last_in_both_directions_stable(self):
        items = [row(u'1', {}), row(u'2', {WIDTH: cell(u'2', 2, 'Double')}),
                 row(u'3', {WIDTH: cell(u'', None, 'Double', False)}),
                 row(u'4', {WIDTH: cell(u'10', 10, 'Double')}),
                 row(u'5', {WIDTH: cell(u'', None, editable=False)})]
        self.assertEqual(L.sort_rows(items, WIDTH), [items[i] for i in (1, 3, 0, 2, 4)])
        self.assertEqual(L.sort_rows(items, WIDTH, True), [items[i] for i in (3, 1, 0, 2, 4)])

    def test_numeric_equal_raw_stability_and_elementid_stays_text(self):
        a = row(u'1', {WIDTH: cell(u'Rounded A', 1, 'Double')})
        b = row(u'2', {WIDTH: cell(u'Rounded B', 1, 'Double')})
        for descending in (False, True):
            self.assertEqual(L.sort_rows([a, b], WIDTH, descending), [a, b])
        a['cells'][WIDTH] = cell(u'D10', u'9223372036854775807', 'ElementId')
        b['cells'][WIDTH] = cell(u'D2', u'4000000000', 'ElementId')
        self.assertEqual(L.sort_rows([a, b], WIDTH), [b, a])
        self.assertEqual(L.sort_rows([row(u'9000000001'), row(u'9000000000')], 'element_id'),
                         [row(u'9000000000'), row(u'9000000001')])

    def test_arabic_digits_and_numeric_text_fallback(self):
        a = row(u'1', {MARK: cell(u'باب١٠')})
        b = row(u'2', {MARK: cell(u'باب٢')})
        self.assertEqual(L.sort_rows([a, b], MARK), [b, a])
        a['cells'][MARK] = cell(u'10', None, 'Double')
        b['cells'][MARK] = cell(u'2', None, 'Double')
        self.assertEqual(L.sort_rows([a, b], MARK), [b, a])


class CategoryTickTests(unittest.TestCase):
    def test_category_grouping_search_hide_unchecked_and_no_mutation(self):
        categories = [{'id': u'1', 'name': u'Walls', 'kind': 'model', 'count': 12},
                      {'id': u'2', 'name': u'Doors', 'kind': 'model', 'count': 2},
                      {'id': u'3', 'name': u'أبواب [A]', 'kind': 'annotation', 'count': 3}]
        original = copy.deepcopy(categories)
        tree = L.category_tree(categories)
        self.assertEqual([group['label'] for group in tree], [u'Model', u'Annotation'])
        self.assertEqual(tree[0]['items'], [categories[1], categories[0]])
        self.assertEqual(L.category_tree(categories, 'DOOR')[0]['items'], [categories[1]])
        self.assertEqual(L.category_tree(categories, u'أبواب [')[0]['items'], [categories[2]])
        self.assertEqual(L.category_tree(categories, hide_unchecked=True, checked_ids=['3']),
                         [tree[1]])
        self.assertEqual(L.category_tree(categories, hide_unchecked=True), [])
        self.assertEqual(L.category_tree(categories, 'missing'), [])
        self.assertEqual(categories, original)
        self.assertEqual(L.category_tree([]), [])

    def test_tick_range_in_current_order_and_missing_anchor(self):
        ids = [u'9223372036854775807', u'2', u'9000000000', u'3']
        self.assertEqual(L.tick_range(ids, ids[2], ids[0]), ids[:3])
        self.assertEqual(L.tick_range(ids, ids[0], ids[2]), ids[:3])
        self.assertEqual(L.tick_range(ids, ids[1], ids[1]), [ids[1]])
        self.assertEqual(L.tick_range(ids, 'filtered-out', ids[3]), [ids[3]])
        self.assertEqual(L.tick_range(ids, ids[0], 'gone'), ['gone'])
        self.assertEqual(L.tick_range([], None, ids[0]), [ids[0]])


class CapabilityStatusTests(unittest.TestCase):
    def setUp(self):
        self.view = {'is_3d': False, 'is_template': False, 'can_temp_vis': True, 'name': u'Level 1'}

    def test_no_ticks_and_all_types(self):
        self.assertEqual(set(L.capabilities([], self.view).values()), {(False, 'Tick rows first')})
        result = L.capabilities([row(is_type=True)], self.view)
        self.assertEqual(result['select'], (False, 'Types cannot be selected in the model'))
        self.assertEqual(result['show'], result['select'])
        self.assertFalse(result['isolate'][0])
        self.assertFalse(result['section_box'][0])

    def test_geometry_and_mixed_ticks(self):
        result = L.capabilities([row(is_type=True), row(has_geometry=False)], self.view)
        self.assertTrue(result['select'][0])
        self.assertTrue(result['show'][0])
        self.assertFalse(result['isolate'][0])
        self.assertFalse(result['section_box'][0])
        self.assertTrue(result['isolate'][1])
        result = L.capabilities([row(is_type=True), row()], self.view)
        self.assertEqual(set(result.values()), {(True, u'')})

    def test_isolate_view_gates_never_block_section_box(self):
        for changes in ({'is_template': True}, {'can_temp_vis': False},
                        {'is_template': True, 'is_3d': True}):
            result = L.capabilities([row()], dict(self.view, **changes))
            self.assertFalse(result['isolate'][0])
            self.assertTrue(result['isolate'][1])
            self.assertEqual(result['section_box'], (True, u''))
            self.assertEqual(result['select'], (True, u''))
        self.assertTrue(L.capabilities([row()], dict(self.view, is_3d=True))['isolate'][0])

    def test_status_counts_filtered_singular_and_staged(self):
        self.assertEqual(L.status_text(1240, 1240, 3), u'1,240 rows · 3 ticked')
        self.assertEqual(L.status_text(0, 0, 0), u'0 rows · 0 ticked')
        self.assertEqual(L.status_text(1, 1, 1, 1), u'1 row · 1 ticked · 1 cell staged')
        self.assertEqual(L.status_text(1240, 20, 1000, 2400),
                         u'Showing 20 of 1,240 rows · 1,000 ticked · 2,400 cells staged')


if __name__ == '__main__':
    unittest.main()
