#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P6 identity, document provenance and fail-closed link contracts (fakes)."""
import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_data_link_collect as f
import test_data_link_write as w
import test_data_link_xlsx as x
import test_data_link_ui as ui
from test_data_link_editing import detached_window_class
from Autodesk.Revit import DB
from bainona import data_link_links as links
from bainona import data_link_collect as collect
from bainona import data_link_rooms as rooms
from bainona import data_link_logic as logic
from bainona import data_link_values as values
from bainona import data_link_find as find
from bainona import data_link_write as writer
from bainona import data_link_xlsx as excel
from bainona import data_link_profiles as profiles
from bainona import xlsx_core as core


def linked_row(uid='u1', link='link-001', **kwargs):
    # Leave editable=True intentionally: identity must override stale metadata.
    return dict(x.row(uid, **kwargs), link_unique_id=link, is_linked=True, source='Architecture : 001')


class IdentityTests(unittest.TestCase):
    def test_identity_is_actual_uid_plus_placement_uid_lossless(self):
        rows = [x.row('001:باب'), linked_row('001:باب'), linked_row('001:باب', 'link-002')]
        keys = [logic.row_key(r) for r in rows]
        self.assertEqual(len(set(keys)), 3)
        self.assertEqual(keys[0], '001:باب')
        self.assertEqual(logic.split_row_key(keys[1]), ('link-001', '001:باب'))
        self.assertEqual(logic.split_row_key(keys[2]), ('link-002', '001:باب'))
        self.assertEqual(rows[1]['element_id'], '9223372036854775806')
        for bad in ('link:garbage', 'link:[]', 'link:["", "001"]'):
            with self.assertRaises(ValueError):
                logic.split_row_key(bad)
            self.assertTrue(logic.is_linked(dict(unique_id=bad)))

    def test_wire_preserves_explicit_link_part(self):
        edit = dict(unique_id='u1', link_unique_id='link-001', column_id=x.COL,
                    text='001 باب', original_raw='old', original_has_value=True)
        frozen = values.freeze_edits([edit])
        thawed = values.thaw_edits(frozen)[0]
        self.assertEqual(logic.split_row_key(thawed['unique_id']), ('link-001', 'u1'))
        self.assertEqual(thawed['text'], '001 باب')

    def test_grid_staging_paste_and_type_affects_do_not_alias_host(self):
        rows = [x.row(), linked_row(), linked_row(link='link-002')]
        staging = values.StagedEdits(rows, [x.spec()])
        self.assertEqual(len(staging.rows), 3)
        for row in rows[1:]:
            self.assertFalse(staging.stage(logic.row_key(row), x.COL, 'changed'))
            for col in list(logic.FIXED_FIELDS) + ['source', logic.TYPE_COLUMN, x.COL, 'missing']:
                self.assertEqual(logic.cell_state(row, col), 'readonly')
        msg = staging.paste_column(rows, 'u1', x.COL, ['001', '002', '003'])
        self.assertIn('2 unavailable', msg)
        self.assertEqual(list(staging.edits), [('u1', x.COL)])
        typed = values.StagedEdits([x.row(col=x.TYPECOL), linked_row(col=x.TYPECOL)],
                                  [x.spec(x.TYPECOL.split('|')[0], 'type')])
        self.assertEqual(typed.affects('u1', x.TYPECOL), 1)
        self.assertEqual(typed.affects(logic.row_key(rows[1]), x.TYPECOL), 0)

    def test_source_search_filter_sort_and_model_actions(self):
        host, linked = x.row(), linked_row()
        self.assertEqual(logic.cell_text(host, 'source'), 'This model')
        self.assertEqual(logic.search_rows([host, linked], 'Architecture', []), [linked])
        self.assertEqual(logic.filter_rows([host, linked], {'source': {'This model'}}), [host])
        self.assertEqual(logic.sort_rows([host, linked], 'source'), [linked, host])
        for rows in ([linked], [host, linked]):
            for enabled, reason in logic.capabilities(rows, {}).values():
                self.assertFalse(enabled)
                self.assertIn('Linked element', reason)

    def test_find_counts_every_placement_readonly_and_stages_host_only(self):
        rows = [x.row(raw='باب 001'), linked_row(raw='باب 001'), linked_row(link='link-002', raw='باب 001')]
        staging = values.StagedEdits(rows, [x.spec()])
        result = find.preview(staging, rows, [x.COL], 'contains', '001', replacement='002')
        self.assertEqual(result['counts']['scoped_rows'], 3)
        self.assertEqual(result['counts']['readonly'], 2)
        self.assertEqual(result['counts']['will_change'], 1)
        self.assertEqual([r['reason'] for r in result['cells'][1:]], ['Linked element'] * 2)
        self.assertEqual(find.stage_preview(result, staging), 1)
        self.assertEqual(list(staging.edits), [('u1', x.COL)])
        result = find.preview(staging, rows, [x.COL], 'not_empty', ticked_only=True,
                              ticked_ids=[logic.row_key(rows[2])])
        self.assertEqual(result['counts']['scoped_rows'], 1)
        self.assertEqual(result['counts']['readonly'], 1)

    def test_profiles_retain_exact_link_ids_and_old_profiles_stay_compatible(self):
        data = dict(version=1, name='001 مكتب', scope='view', rows_mode='instances',
                    category_ids=[], column_ids=[], include_links=True,
                    link_unique_ids=['001:باب', 'link-002', 'link-002'])
        profile, warnings = profiles.normalise_profile(data)
        self.assertFalse(warnings)
        self.assertEqual(profile['link_unique_ids'], ['001:باب', 'link-002'])
        self.assertTrue(profile['include_links'])
        old, unused = profiles.normalise_profile({})
        self.assertNotIn('include_links', old)
        bad, warnings = profiles.normalise_profile(dict(include_links='true', link_unique_ids=[7]))
        self.assertFalse(bad['include_links'])
        self.assertEqual(bad['link_unique_ids'], [])
        self.assertEqual(len(warnings), 2)


class LinkType(f.ElementType):
    def __init__(self, eid, name, nested=False, loaded=True):
        super(LinkType, self).__init__(eid, name=name)
        self.IsNestedLink, self.loaded = nested, loaded

    @staticmethod
    def IsLoaded(doc, eid):
        return doc.GetElement(eid).loaded


class LinkInstance(f.Element):
    def __init__(self, eid, typ, linked_doc, name='Architecture : 001', error=None):
        super(LinkInstance, self).__init__(eid, f.Category(-2001352, 'Links'), typ.Id.Value, name=name)
        self.linked_doc, self.error = linked_doc, error

    def GetLinkDocument(self):
        if self.error:
            raise ValueError(self.error)
        return self.linked_doc


class Document(f.Document):
    def __init__(self, elements=(), linked=False):
        super(Document, self).__init__(elements)
        self.IsLinked, self.lookups = linked, []

    def GetElement(self, key):
        self.lookups.append(key)
        if isinstance(key, str) and key.startswith('uid-'):
            return next((e for e in self.elements.values() if e.UniqueId == key), None)
        return super(Document, self).GetElement(key)


class Collector(f.Collector):
    def __init__(self, *args):
        super(Collector, self).__init__(*args)
        self.filtered = False

    def OfClass(self, cls):
        self.filtered = True
        self.elements = [e for e in self.elements if isinstance(e, cls)]
        return self

    def WhereElementIsNotElementType(self):
        self.filtered = True
        return super(Collector, self).WhereElementIsNotElementType()

    def WhereElementIsElementType(self):
        self.filtered = True
        return super(Collector, self).WhereElementIsElementType()

    def __iter__(self):
        if not self.filtered:
            raise AssertionError('Unfiltered collector')
        return super(Collector, self).__iter__()


class CollectorTests(unittest.TestCase):
    def setUp(self):
        f.CollectorTests.setUp(self)
        self.patch = patch.multiple(DB, RevitLinkType=LinkType, RevitLinkInstance=LinkInstance,
                                    FilteredElementCollector=Collector, create=True)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.host_element = f.Element(1, self.walls, params=[f.Parameter(-100, 'Comments', value='host')])
        self.link_element = f.Element(1, self.walls, params=[f.Parameter(-100, 'Comments', value='باب 001')])
        self.link_doc = Document([self.link_element], linked=True)
        typ = LinkType(100, 'Architecture.rvt')
        self.a = LinkInstance(101, typ, self.link_doc)
        self.b = LinkInstance(102, typ, self.link_doc, 'Architecture : 002')
        self.host = Document([self.host_element, typ, self.a, self.b])
        self.uidoc = NS(ActiveView=NS(Id=f.ElementId(90)), Selection=NS(GetElementIds=lambda: [self.host_element.Id]))

    def test_catalogue_counts_placements_and_disables_unavailable_without_nested(self):
        unloaded = LinkType(200, 'Unloaded.rvt', loaded=False)
        unreadable = LinkType(300, 'Unreadable.rvt')
        nested = LinkType(400, 'Nested.rvt', nested=True)
        unplaced = LinkType(500, 'Unplaced.rvt')
        more = [unloaded, unreadable, nested, unplaced,
                LinkInstance(201, unloaded, None, 'Unloaded'),
                LinkInstance(301, unreadable, None, 'Unreadable', 'No access'),
                LinkInstance(401, nested, self.link_doc, 'Nested')]
        self.host.elements.update((e.Id.Value, e) for e in more)
        records = links.catalogue(self.host)
        self.assertEqual(len(records), 5)
        enabled = [r for r in records if r['enabled']]
        self.assertEqual([r['instance_count'] for r in enabled], [2, 2])
        reasons = ' '.join(r['reason'] for r in records if not r['enabled'])
        for expected in ('Unloaded', 'No access', 'No placed instances'):
            self.assertIn(expected, reasons)
        self.assertTrue(all(not hasattr(r, 'GetLinkDocument') for r in records))
        json.dumps(records, ensure_ascii=False)

    def test_scope_counts_rows_and_reads_use_own_document_per_placement(self):
        batches = links.batches(self.host, self.uidoc, 'selection', ['uid-101', 'uid-102'])
        categories = links.categories(batches, 'instances')
        self.assertEqual(categories[0]['count'], 3)
        for batch in batches:
            links.choose_categories(batch, ['-2000011'], 'instances')
        specs = links.discover(batches, 'instances')
        rows = [row for batch in batches for row in links.read_rows(batch, specs, 'instances')]
        self.assertEqual(len(set(logic.row_key(row) for row in rows)), 3)
        self.assertEqual([r['cells'][x.COL]['display'] for r in rows], ['host', 'باب 001', 'باب 001'])
        self.assertEqual([r['source'] for r in rows], ['This model', 'Architecture : 001', 'Architecture : 002'])
        self.assertEqual(rows[1]['unique_id'], self.link_element.UniqueId)
        for row in rows[1:]:
            self.assertEqual(row['cells'][logic.TYPE_COLUMN]['reason'], 'Linked element')
            self.assertTrue(all(not c['editable'] and c['reason'] == 'Linked element' for c in row['cells'].values()))
        json.dumps(rows, ensure_ascii=False)

    def test_types_mode_counts_and_reads_unplaced_link_types(self):
        typ = f.ElementType(11, self.walls, name='001 باب')
        self.link_doc.elements[11] = typ
        batches = links.batches(self.host, self.uidoc, 'model', ['uid-101', 'uid-102'])
        self.assertEqual(links.categories(batches, 'types')[0]['count'], 2)
        for batch in batches:
            links.choose_categories(batch, ['-2000011'], 'types')
        rows = [r for batch in batches for r in links.read_rows(batch, links.discover(batches, 'types'), 'types')]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r['is_type'] and not r['cells'][logic.TYPE_COLUMN]['editable'] for r in rows))

    def test_parameter_element_ids_are_namespaced_by_link(self):
        for doc, element, text in ((self.host, self.host_element, 'host 007'),
                                   (self.link_doc, self.link_element, 'linked 007')):
            param = f.Parameter(7, 'Office code', value=text)
            element._params.append(param)
            doc.elements[7] = f.ParameterElement(7, param.Definition)
        batches = links.batches(self.host, self.uidoc, 'model', ['uid-101', 'uid-102'])
        specs = links.discover(batches, 'instances')
        cols = [logic.column_id(s) for s in specs if s['name'] == 'Office code']
        self.assertEqual(len(cols), 3)
        rows = [r for batch in batches for r in links.read_rows(batch, specs, 'instances')]
        for row, expected in zip(rows, ['host 007', 'linked 007', 'linked 007']):
            cells = [c['display'] for col, c in row['cells'].items() if col in cols]
            self.assertEqual(cells, [expected])

    def test_resolve_refuses_unloaded_missing_and_nested(self):
        self.a.linked_doc = None
        for uid in ('uid-101', 'uid-999'):
            with self.assertRaises(ValueError):
                links.resolve(self.host, uid)
        self.host.elements[100].IsNestedLink = True
        with self.assertRaisesRegex(ValueError, 'top-level'):
            links.resolve(self.host, 'uid-102')

    def test_real_handler_load_merges_counts_columns_rows_and_retains_only_detached_data(self):
        tree = ast.parse((x.TOOL / 'dl_handler.py').read_text(encoding='utf-8'))
        method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_load')
        module = ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[]))
        namespace = dict(collect=collect, links=links, logic=logic, rooms=rooms, unicode=str)
        exec(compile(module, 'p6_handler_load', 'exec'), namespace)
        handler = NS()
        request = ('load', 'model', 'instances', ('-2000011',), (x.COL,), '', None, ('uid-101', 'uid-102'))
        with patch.object(rooms, 'collect_ids', return_value=[]), \
                patch.object(collect, 'view_info', return_value={}), \
                patch.object(collect, 'element_id_choices', return_value=({}, [])):
            result = namespace['_load'](handler, self.host, self.uidoc, request)
            self.assertEqual(result['categories'][0]['count'], 3)
            self.assertEqual(len(result['rows']), 3)
            self.assertEqual(len(set(logic.row_key(r) for r in result['rows'])), 3)
            json.dumps(handler._loaded_rows, ensure_ascii=False)
            json.dumps(handler._loaded_specs, ensure_ascii=False)
            self.a.linked_doc = None
            result = namespace['_load'](handler, self.host, self.uidoc, request)
            self.assertEqual(len(result['rows']), 2)
            self.assertIn('1 selected link instances unavailable', result['message'])
            self.assertFalse(next(r for r in result['links'] if r['unique_id'] == 'uid-101')['enabled'])


class WriterTests(unittest.TestCase):
    setUp = w.WriterTests.setUp
    discover_and_read = w.WriterTests.discover_and_read
    build = w.WriterTests.build

    def test_writer_refuses_forged_parameter_type_and_creation_before_any_api_call(self):
        doc = NS(GetElement=Mock(side_effect=AssertionError('Must not resolve a linked identity in host')))
        for col in (x.COL, logic.TYPE_COLUMN, 'create|instance'):
            edit = dict(unique_id='uid-1', link_unique_id='placement', column_id=col, text='new',
                        original_raw='old', original_has_value=True, type_unique_id='type')
            with self.subTest(column=col), patch.object(writer.collect, 'read_rows', side_effect=AssertionError('No reads')):
                report = writer.apply(doc, values.freeze_edits([edit]), [x.spec()], None)
                self.assertEqual(report['counts'], dict(committed=0, rolled_back=0, skipped=1, unresolved=0))
                self.assertEqual(report['cells'][0]['reason'], 'Linked element')
            for guard in (lambda: writer._guard(doc, edit, x.spec()), lambda: writer._type_guard(doc, edit)):
                with self.assertRaisesRegex(Exception, 'Linked element'):
                    guard()
        doc.GetElement.assert_not_called()

    def test_mixed_payload_changes_host_only_even_when_uid_collides(self):
        doc, specs, rows, staging = self.build(1)
        forged = dict(next(iter(staging.edits.values())), link_unique_id='placement')
        report = writer.apply(doc, staging.payload() + values.freeze_edits([forged]), specs, None)
        self.assertEqual(report['counts'], dict(committed=1, rolled_back=0, skipped=1, unresolved=0))
        self.assertEqual(doc.sets, [(1, 'new')])


class WorkbookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / 'links.xlsx')
        self.rows = [x.row(), linked_row(raw='باب 001'), linked_row(link='link-002', raw='باب 001')]
        self.specs = [x.spec()]
        excel.export_workbook(self.path, self.rows, self.specs, x.IDENTITY)

    def test_export_keeps_actual_uid_source_placement_and_greys_all_linked_cells(self):
        data = list(core.iter_sheet_rows(self.path, 'Doors'))
        self.assertEqual(data[0][-2:], ['Source', 'Link Instance UniqueId'])
        self.assertEqual(data[1][-2:], ['This model', ''])
        self.assertEqual(data[2][1], 'u1')
        self.assertEqual(data[2][-2:], ['Architecture : 001', 'link-001'])
        originals = list(core.iter_sheet_rows(self.path, '_orig'))
        self.assertEqual(len(set(r[0] for r in originals[1:])), 3)
        with zipfile.ZipFile(self.path) as archive:
            root = ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
        for cell in root.iter(excel.NS + 'c'):
            if cell.get('r').endswith(('3', '4')):
                self.assertEqual(cell.get('s'), '2', cell.get('r'))

    def test_import_ignores_edited_linked_rows_and_does_not_validate_or_create_them(self):
        x.rewrite(self.path, {'xl/worksheets/sheet1.xml': lambda data:
            x.set_cell('F4', None, 'n', '1+1')(x.set_cell('F3', 'changed link')(x.set_cell('F2', '001 host')(data)))})
        workbook = excel.read_import(self.path, x.IDENTITY)
        validator = Mock(return_value=('001 host', False, ''))
        for clear in (False, True):
            result = excel.preview(workbook, [self.rows[0]], blank_clears=clear, validate=validator)
            self.assertEqual(result['counts']['linked_ignored'], 2)
            self.assertEqual(result['counts']['rows_not_found'], 0)
            self.assertEqual(result['counts']['problem'], 0)
            staging = values.StagedEdits(self.rows, self.specs)
            self.assertEqual(excel.stage_preview(result, staging), 1)
            self.assertEqual(list(staging.edits), [('u1', x.COL)])
        self.assertEqual(validator.call_count, 2)

    def test_renaming_source_cannot_grant_link_writes_and_no_current_link_is_needed(self):
        x.rewrite(self.path, {'xl/worksheets/sheet1.xml': lambda data:
            x.set_cell('G3', 'This model')(x.set_cell('F3', 'attempt')(data))})
        workbook = excel.read_import(self.path, x.IDENTITY)
        result = excel.preview(workbook, [self.rows[0]], validate=Mock(side_effect=AssertionError('No linked validation')))
        self.assertEqual(result['counts']['linked_ignored'], 2)
        self.assertEqual(result['cells'], [])

    def test_damaged_link_identity_refused_and_duplicate_same_placement_refused(self):
        x.rewrite(self.path, {'xl/worksheets/sheet1.xml': x.set_cell('H3', 'unknown-placement')})
        with self.assertRaisesRegex(ValueError, 'unexported'):
            excel.read_import(self.path, x.IDENTITY)
        with self.assertRaisesRegex(ValueError, 'Duplicate row identity'):
            excel.export_workbook(self.path, [linked_row(), linked_row()], self.specs, x.IDENTITY)
        invalid = dict(x.row(), is_linked=True)
        with self.assertRaisesRegex(ValueError, 'link instance UniqueId'):
            excel.export_workbook(self.path, [invalid], self.specs, x.IDENTITY)

    def test_legacy_host_workbooks_without_source_columns_remain_readable(self):
        excel.export_workbook(self.path, [x.row()], self.specs, x.IDENTITY)
        meta = core.read_meta(self.path)
        categories = json.loads(meta['categories'])
        categories[0]['columns'] = categories[0]['columns'][:-2]
        meta['categories'] = excel._json(categories)
        data = [r[:-2] for r in core.iter_sheet_rows(self.path, 'Doors')]
        orig = list(core.iter_sheet_rows(self.path, '_orig'))
        core.write_workbook_streaming(self.path, [dict(name='Doors', headers=data[0], rows=data[1:]),
            dict(name='_orig', hidden=True, headers=orig[0], rows=orig[1:])], meta=meta)
        book = excel.read_import(self.path, x.IDENTITY)
        self.assertFalse(book['rows'][0]['is_linked'])
        self.assertEqual(excel.preview(book, [x.row()])['cells'], [])


class HandlerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ui.HandlerTests.setUpClass.__func__(cls)

    setUp = ui.HandlerTests.setUp

    def test_model_actions_reject_linked_and_mixed_before_host_lookup(self):
        key = logic.row_key(linked_row())
        for action in ('select', 'show', 'isolate', 'section_box'):
            with self.assertRaisesRegex(ValueError, 'Linked element'):
                self.handler._model_action(self.doc, self.uidoc, action, ('u1', key))
        self.assertFalse(self.doc.lookups)

    def test_export_reresolves_each_document_and_keeps_requested_order(self):
        own = NS(GetElement=Mock(return_value=NS(Id=2)))
        self.doc.elements['u1'] = NS(Id=1)
        host, linked = x.row(), linked_row()
        key = logic.row_key(linked)
        with patch.object(self.mod.links, 'resolve', return_value=(own, dict(unique_id='link-001', name='Architecture'))), \
                patch.object(self.handler, '_read_rows', return_value=[host]), \
                patch.object(self.mod.links, 'read_rows', return_value=[linked]) as read:
            result = self.handler._read_identities(self.doc, (key, 'u1'), [], 'instances')
        self.assertEqual(result, [linked, host])
        own.GetElement.assert_called_once_with('u1')
        self.assertEqual(self.doc.lookups, ['u1'])
        self.assertIs(read.call_args[0][0]['doc'], own)

    def test_import_never_resolves_linked_uid_in_host_even_if_unloaded(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'linked.xlsx')
            excel.export_workbook(path, [linked_row()], [x.spec()], x.IDENTITY)
            self.doc.GetUnits = lambda: NS()
            with patch.object(self.handler, '_model_identity', return_value=x.IDENTITY), \
                    patch.object(self.handler, '_read_rows', return_value=[]) as read, \
                    patch.object(self.mod.collect, 'element_id_choices', return_value=({}, [])), \
                    patch.object(self.mod.collect, 'collect_categories', return_value=[]):
                result = self.handler._import(self.doc, path)
            self.assertEqual(read.call_args[0][1], [])
            self.assertFalse(self.doc.lookups)
            self.assertTrue(all(p['counts']['linked_ignored'] == 1 for p in result['previews']))


class WindowTests(unittest.TestCase):
    def test_new_events_are_guarded_during_loadcomponent(self):
        cls = detached_window_class()
        window = cls.__new__(cls)
        window._ready = False
        window.UIe_include_links(None, None)
        window.UIe_link_tick(None, None)

    def test_scope_request_contains_placement_uids_and_staged_edits_block_it(self):
        cls = detached_window_class()
        window = cls.__new__(cls)
        window._scope, window._mode, window._checked, window._columns = 'view', 'instances', {'-1'}, []
        window._include_links, window._link_checked = True, {'link-002', 'link-001'}
        window._guard_staged = Mock(return_value=True)
        window.handler = NS(submit=Mock())
        window._request('load')
        self.assertEqual(window.handler.submit.call_args[0][0],
                         ('load', 'view', 'instances', ('-1',), (), '', None, ('link-001', 'link-002')))
        window._guard_staged.return_value = False
        window._request('load')
        self.assertEqual(window.handler.submit.call_count, 1)

    def test_begin_edit_uses_identity_even_if_link_cell_claims_editable(self):
        cls = detached_window_class()
        window = cls.__new__(cls)
        row = linked_row()
        key = logic.row_key(row)
        window._row_by_id, window._grid_keys = {key: row}, {'column': x.COL}
        event = NS(Row=NS(Item={'Key': key}), Column='column', Cancel=False)
        window.UIe_begin_edit(None, event)
        self.assertTrue(event.Cancel)


if __name__ == '__main__':
    unittest.main()
