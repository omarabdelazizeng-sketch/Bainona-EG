# -*- coding: utf-8 -*-
"""Safety decisions, real scanners/controller and modal handlers against fakes.

These checks do not establish live Revit deletion, worksharing or Undo behaviour.
"""
import csv
import importlib.util
import io
import os
import sys
import tempfile
import types
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'dev-scripts'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
BUTTON = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Template.panel',
                      'col2.stack', 'Model Cleanup.pushbutton')
from bainona import model_cleanup_logic as L
from bainona.transactions import TransactionStatus as TS
import test_merge_purge as MP  # Reuse the existing stateful transaction fake, unchanged.


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


S = load('model_cleanup_script', os.path.join(BUTTON, 'script.py'))
S.make_id = lambda value: value


def row(eid=1, group='text', **kw):
    return L.item(group, eid, 'uid-' + str(eid), kw.pop('name', '001'), **kw)


class Decisions(unittest.TestCase):
    def test_arabic_zeros_blank_unknown_and_default_unticked(self):
        for name in (u'غرفة 001', '001', '', None):
            r = row(name=name)
            self.assertEqual(r['name'], name or '')
            self.assertFalse(r['default_ticked'])
        self.assertTrue(row(used_by_count=None)['protected'])
        with self.assertRaises(ValueError):
            L.item('text', -1, 'uid')
        with self.assertRaises(ValueError):
            L.item('text', 1, '')

    def test_confirmation_is_exact_and_mandatory(self):
        for value in ('delete', 'Delete', ' DELETE', 'DELETE ', 'DELETE\n', '', None):
            self.assertFalse(L.confirmation_ok(value))
            with self.assertRaises(ValueError):
                L.delete_plan([row()], [1], value)
        self.assertTrue(L.confirmation_ok('DELETE'))

    def test_plan_rejects_protected_unknown_duplicate_and_overlapping_ids(self):
        rows = [row(), row(2, protected_reason='Default template.'), row(3, used_by_count=2)]
        for selected in ([], [1, 1], [99], [2], [3]):
            with self.assertRaises(ValueError):
                L.delete_plan(rows, selected, 'DELETE')
        for scan in ([row(), row()], [row(1, allowed_ids=[1, 8])],
                     [row(1, 'families', allowed_ids=[1, 8]), row(8, 'family_types')]):
            with self.assertRaises(ValueError):
                L.delete_plan(scan, [r['id'] for r in scan], 'DELETE')

    def test_order_and_dependent_views_before_parent(self):
        rows = [row(i + 1, g) for i, g in enumerate(L.GROUP_KEYS)]
        rows.append(row(50, 'views', delete_before=[3]))
        plan = L.delete_plan(rows, list(reversed([r['id'] for r in rows])), 'DELETE')
        ids = [r['id'] for r in plan]
        self.assertLess(ids.index(1), ids.index(50))
        self.assertLess(ids.index(50), ids.index(3))
        self.assertLess(ids.index(3), ids.index(6))
        self.assertLess(ids.index(11), ids.index(12))
        with self.assertRaises(ValueError):
            L.delete_plan([row(1, 'views', delete_before=[2]), row(2, 'views', delete_before=[1])], [1, 2], 'DELETE')

    def test_cascade_exact_set_and_family_symbols(self):
        L.check_deleted(row(), [1])
        family = row(1, 'families', allowed_ids=[1, 2, 3])
        L.check_deleted(family, [3, 2, 1])
        for ids in ([1, 2], [2, 3], [1, 2, 3, 9]):
            with self.assertRaises(ValueError):
                L.check_deleted(family, ids)
        with self.assertRaisesRegex(ValueError, 'would also delete 1 elements'):
            L.check_deleted(row(1, 'views'), [1, 100])

    def test_type_internals_declared_separately_are_the_only_extra_ids(self):
        # Live Revit 2025: DimensionType 269 takes 7 internal records with it.
        dim = row(269, 'dimension', allowed_ids=[269, 270, 271], internal_ids=[270, 271])
        self.assertEqual([r['id'] for r in L.delete_plan([dim], [269], 'DELETE')], [269])
        L.check_deleted(dim, [269, 270, 271])
        with self.assertRaises(ValueError):  # extra id not declared as internal
            L.delete_plan([row(5, 'dimension', allowed_ids=[5, 6], internal_ids=[])], [5], 'DELETE')
        with self.assertRaises(ValueError):  # internal not inside the deletion set
            L.delete_plan([row(5, 'dimension', allowed_ids=[5], internal_ids=[6])], [5], 'DELETE')
        with self.assertRaises(ValueError):  # a cascade beyond the internals
            L.check_deleted(dim, [269, 270, 271, 49584])

    def test_spatial_classification_no_inferred_distinction(self):
        for prefix in ('rooms', 'spaces', 'areas'):
            self.assertEqual(L.spatial_group(prefix, False, None), prefix + '_unplaced')
            self.assertEqual(L.spatial_group(prefix, True, 0), prefix + '_zero')
            self.assertIsNone(L.spatial_group(prefix, True, 0.00001))
            with self.assertRaises(ValueError):
                L.spatial_group(prefix, True, None)

    def test_rules_counts_and_report(self):
        rows = [row(1), row(2, protected_reason='Protected')]
        text = next(g for g in L.summaries(rows, [1, 2]) if g['group'] == 'text')
        self.assertEqual((text['total'], text['ticked'], text['protected']), (2, 1, 1))
        reports = [L.report(rows[0], 'Deleted', deleted_count=1), L.report(rows[1], 'Skipped', 'protected')]
        summary = L.report_summary(reports)[0]
        self.assertEqual((summary['deleted'], summary['skipped']), (1, 1))
        self.assertEqual(set(L.RULES), set(L.GROUP_KEYS))


class View(MP.Element):
    def GetPrimaryViewId(self):
        return self.primary
    def GetDependentViewIds(self):
        return self.dependents
    def AreGraphicsOverridesAllowed(self):
        return self.graphics
    def GetFilters(self):
        if getattr(self, 'filters_error', False):
            raise RuntimeError('Cannot read filters')
        return self.filters


class ViewSheet(View):
    pass


class Family(MP.Element):
    def GetFamilySymbolIds(self):
        return self.symbols


EXTRA = dict((name, type(name, (MP.Element,), {})) for name in (
    'Viewport', 'ScheduleSheetInstance', 'ViewFamilyType', 'ParameterFilterElement',
    'SelectionFilterElement', 'ImportInstance', 'CADLinkType', 'FamilyInstance',
    'FamilySymbol', 'SpatialElement'))
EXTRA.update(View=View, ViewSheet=ViewSheet, Family=Family)


def element(kind, eid, name=None, **values):
    cls = EXTRA.get(kind, MP.CLASSES.get(kind))
    defaults = dict(UniqueId='uid-' + str(eid))
    if issubclass(cls, View):
        defaults.update(IsTemplate=False, ViewTemplateId=-1, ViewType='FloorPlan',
                        primary=-1, dependents=[], filters=[], graphics=True,
                        IsTitleblockRevisionSchedule=False, IsInternalKeynoteSchedule=False)
    if kind == 'ViewSheet':
        defaults.update(IsPlaceholder=False, SheetNumber='A001', ViewType='DrawingSheet')
    if kind == 'Family':
        defaults.update(symbols=[], IsInPlace=False)
    if kind == 'ImportInstance':
        defaults.update(type_id=600, IsLinked=False, ViewSpecific=False, OwnerViewId=-1)
    defaults.update(values)
    return cls(eid, name if name is not None else kind + str(eid), **defaults)


class Doc(MP.Doc):
    def GetElement(self, eid):
        self.touch('GetElement')
        if isinstance(eid, str):
            return next((e for e in self.elements.values() if e.UniqueId == eid), None)
        return self.elements.get(eid)


class Tx(MP.Tx):
    def Start(self):
        status = super(Tx, self).Start()
        callback = getattr(self.doc, 'after_start', None)
        if callback:
            callback(self.doc, self.name)
        return status


class Collector(MP.Collector):
    def WhereElementIsNotElementType(self):
        self.doc.touch('WhereElementIsNotElementType')
        return [e for e in self.doc.elements.values()
                if hasattr(e, 'type_id') and not isinstance(e, EXTRA['FamilySymbol'])]  # Revit: GetTypeId() always answers


FAKE_DB = types.SimpleNamespace(**dict(vars(MP.FAKE_DB), **EXTRA))
FAKE_DB.Transaction = FAKE_DB.TransactionGroup = Tx
FAKE_DB.FilteredElementCollector = Collector
FAKE_DB.BuiltInCategory = types.SimpleNamespace(OST_Lines='Lines', OST_Rooms=101, OST_MEPSpaces=102, OST_Areas=103)


class UIDoc(object):
    def __init__(self, opened=(), active=900):
        self.ActiveView = types.SimpleNamespace(Id=active)
        self.opened = opened
    def GetOpenUIViews(self):
        return [types.SimpleNamespace(ViewId=i) for i in self.opened]


class Scanners(unittest.TestCase):
    def setUp(self):
        S.DB = MP.S.DB = FAKE_DB
        S._style_scanner = MP.S
        S._pending_handles[:] = []
        self.ui = UIDoc()

    def scan(self, doc, group):
        return S._scan_group(doc, self.ui, group)

    def test_template_view_assignments_and_type_defaults_both_protected(self):
        doc = Doc([element('View', 1, IsTemplate=True), element('View', 2, IsTemplate=True),
                   element('View', 3, IsTemplate=True), element('View', 10, ViewTemplateId=1),
                   element('ViewFamilyType', 20, DefaultTemplateId=2)])
        rows = dict((r['id'], r) for r in self.scan(doc, 'templates'))
        self.assertTrue(rows[1]['protected'])
        self.assertTrue(rows[2]['protected'])
        self.assertIn('1 view-type defaults', rows[2]['detail'])
        self.assertFalse(rows[3]['protected'])

    def test_filters_including_selection_and_templates_and_read_failure(self):
        doc = Doc([element('ParameterFilterElement', 1), element('SelectionFilterElement', 2),
                   element('SelectionFilterElement', 3), element('View', 10, filters=[1]),
                   element('View', 11, IsTemplate=True, filters=[2]),
                   element('View', 12, graphics=False, filters_error=True)])
        rows = dict((r['id'], r) for r in self.scan(doc, 'filters'))
        self.assertEqual([rows[i]['used_by_count'] for i in (1, 2, 3)], [1, 1, 0])
        doc.elements[10].filters_error = True
        rows, errors = S._scan(doc, self.ui)
        self.assertFalse(any(r['group'] == 'filters' for r in rows))
        self.assertTrue(any('Cannot read filters' in e for e in errors))

    def test_views_legend_schedule_open_active_system_and_placed_dependents(self):
        views = [element('View', i) for i in range(1, 12)]
        doc = Doc(views + [element('Viewport', 20, ViewId=1, SheetId=100),
                          element('Viewport', 21, ViewId=2, SheetId=100),
                          element('ScheduleSheetInstance', 22, ScheduleId=3, OwnerViewId=100)])
        doc.elements[2].ViewType = 'Legend'
        doc.elements[3].ViewType = 'Schedule'
        doc.elements[4].IsTemplate = True
        doc.elements[5].ViewType = 'ProjectBrowser'
        doc.elements[8].dependents = [1]
        doc.elements[9].IsTitleblockRevisionSchedule = True
        doc.elements[9].ViewType = 'Schedule'
        doc.elements[10].primary = 11
        self.ui = UIDoc(opened=[7], active=6)
        rows = self.scan(doc, 'views')
        self.assertEqual(sorted(r['id'] for r in rows), [10, 11])
        self.assertEqual(next(r for r in rows if r['id'] == 10)['delete_before'], [11])
        self.assertTrue(all(not r['default_ticked'] for r in rows))

    def test_viewport_without_sheet_does_not_count_as_sheet_placement(self):
        doc = Doc([element('View', 1), element('Viewport', 2, ViewId=1, SheetId=-1)])
        self.assertEqual([r['id'] for r in self.scan(doc, 'views')], [1])

    def test_empty_sheets_and_placeholder_are_separate_and_schedules_count(self):
        doc = Doc([element('ViewSheet', i, IsPlaceholder=i == 3) for i in range(1, 6)] +
                  [element('Viewport', 20, ViewId=100, SheetId=1),
                   element('ScheduleSheetInstance', 21, ScheduleId=200, OwnerViewId=2)])
        self.ui = UIDoc(opened=[4])
        rows = self.scan(doc, 'sheets')
        self.assertEqual([r['id'] for r in rows], [4, 5])
        self.assertTrue(rows[0]['protected'])
        self.assertEqual([r['id'] for r in self.scan(doc, 'placeholders')], [3])

    def test_cad_imports_links_view_specific_and_zero_instance_types(self):
        doc = Doc([element('ImportInstance', 1, ViewSpecific=True, OwnerViewId=50),
                   element('ImportInstance', 2, IsLinked=True, type_id=601),
                   element('CADLinkType', 600), element('CADLinkType', 601), element('CADLinkType', 602)])
        rows = self.scan(doc, 'cad')
        self.assertEqual([r['id'] for r in rows], [1, 2, 602])
        self.assertIn('View-specific', rows[0]['detail'])
        self.assertIn('import', rows[0]['detail'])
        self.assertTrue(rows[1]['protected'])

    def test_whole_family_partial_types_in_place_and_system_exclusion(self):
        doc = Doc([element('Family', 1, symbols=[10, 11]),
                   element('Family', 2, symbols=[20, 21]),
                   element('Family', 3, symbols=[30], IsInPlace=True),
                   element('FamilySymbol', 10), element('FamilySymbol', 11),
                   element('FamilySymbol', 20), element('FamilySymbol', 21),
                   element('FamilySymbol', 30), element('FamilyInstance', 100, type_id=20)])
        families = self.scan(doc, 'families')
        self.assertEqual([r['id'] for r in families], [1, 3])
        self.assertEqual(families[0]['allowed_ids'], [1, 10, 11])
        self.assertTrue(families[1]['protected'])
        self.assertEqual([r['id'] for r in self.scan(doc, 'family_types')], [21])

    def test_family_used_only_by_a_tag_is_not_offered(self):
        # A tag is not a FamilyInstance, but it uses the tag family's symbol.
        tag = type('IndependentTag', (MP.Element,), {})(200, 'Door Tag', UniqueId='uid-200', type_id=10)
        doc = Doc([element('Family', 1, symbols=[10]), element('FamilySymbol', 10), tag])
        self.assertEqual(self.scan(doc, 'families'), [])

    def test_room_space_area_groups(self):
        doc = Doc([element('SpatialElement', i, Category=types.SimpleNamespace(Id=cat),
                           Number='001', Location=loc, Area=area)
                   for i, cat, loc, area in ((1, 101, None, 0), (2, 101, object(), 0),
                                             (3, 102, None, 0), (4, 102, object(), 0),
                                             (5, 103, None, 0), (6, 103, object(), 0),
                                             (7, 101, object(), 12))])
        for group, eid in zip(L.GROUP_KEYS[-6:], (1, 2, 3, 4, 5, 6)):
            self.assertEqual([r['id'] for r in self.scan(doc, group)], [eid])

    def test_original_style_scanner_import_and_fail_closed(self):
        imported = S._load_style_scanner()
        imported.make_id = lambda i: i
        doc = Doc([element('TextNoteType', 1), element('TextNoteType', 2),
                   element('TextNote', 10, type_id=1)])
        self.assertEqual(imported._scan_kind(doc, 'text'), MP.S._scan_kind(doc, 'text'))
        self.assertEqual([r['id'] for r in self.scan(doc, 'text')], [2])
        doc.elements[10].type_id = None
        with self.assertRaises(RuntimeError):
            self.scan(doc, 'text')


class Actions(unittest.TestCase):
    setUp = Scanners.setUp
    scan = Scanners.scan

    def text_doc(self):
        return Doc([element('TextNoteType', i) for i in (1, 2, 3)])

    def run_delete(self, doc, ids=(1, 2), group='text', snapshot=None):
        return S._run_delete(doc, self.ui, snapshot if snapshot is not None else self.scan(doc, group), ids, 'DELETE')

    def test_success_commit_then_one_assimilation(self):
        doc = self.text_doc()
        reports, stopped = self.run_delete(doc)
        self.assertFalse(stopped)
        self.assertEqual([r['result'] for r in reports], ['Deleted', 'Deleted'])
        self.assertEqual([r['deleted_count'] for r in reports], [1, 1])
        self.assertEqual(doc.calls.count('Assimilate'), 1)
        self.assertNotIn(1, doc.elements)

    def test_recount_inside_tx_new_use_is_skipped_and_next_continues(self):
        doc = self.text_doc()
        def after_start(d, name):
            if name == 'Model Cleanup [1]':
                d.elements[10] = element('TextNote', 10, type_id=1)
        doc.after_start = after_start
        reports, stopped = self.run_delete(doc)
        self.assertFalse(stopped)
        self.assertEqual(reports[0]['result'], 'Skipped')
        self.assertIn('now in use', reports[0]['reason'])
        self.assertNotIn('Delete:1', doc.calls)
        self.assertEqual(reports[1]['result'], 'Deleted')

    def test_uniqueid_resolve_prevents_reused_integer_id(self):
        doc = self.text_doc()
        snapshot = self.scan(doc, 'text')
        doc.elements[1].UniqueId = 'replacement'
        reports, stopped = self.run_delete(doc, snapshot=snapshot)
        self.assertEqual(reports[0]['result'], 'Skipped')
        self.assertNotIn('Delete:1', doc.calls)
        self.assertEqual(reports[1]['result'], 'Deleted')

    def test_rechecks_category_rules_after_transaction_started(self):
        fixtures = [
            ('templates', [element('View', 1, IsTemplate=True)],
             element('ViewFamilyType', 9, DefaultTemplateId=1)),
            ('filters', [element('SelectionFilterElement', 1)], element('View', 9, filters=[1])),
            ('views', [element('View', 1)], element('Viewport', 9, ViewId=1, SheetId=100)),
            ('sheets', [element('ViewSheet', 1)], element('ScheduleSheetInstance', 9, ScheduleId=100, OwnerViewId=1)),
            ('families', [element('Family', 1, symbols=[10]), element('FamilySymbol', 10)],
             element('FamilyInstance', 9, type_id=10)),
            ('family_types', [element('Family', 20, symbols=[1, 10]), element('FamilySymbol', 1),
                              element('FamilySymbol', 10), element('FamilyInstance', 8, type_id=10)],
             element('FamilyInstance', 9, type_id=1))]
        for group, elements, new_user in fixtures:
            with self.subTest(group=group):
                doc = Doc(elements)
                def add_user(d, name):
                    if name == 'Model Cleanup [1]':
                        d.elements[new_user.Id] = new_user
                doc.after_start = add_user
                reports, stopped = self.run_delete(doc, ids=[1], group=group)
                self.assertEqual(reports[0]['result'], 'Skipped')
                self.assertNotIn('Delete:1', doc.calls)
        for group, e in (
                ('cad', element('ImportInstance', 1)),
                ('rooms_zero', element('SpatialElement', 1, Category=types.SimpleNamespace(Id=101),
                                       Number='001', Location=object(), Area=0))):
            doc = Doc([e])
            def change_rule(d, name):
                if name == 'Model Cleanup [1]':
                    if group == 'cad':
                        d.elements[1].IsLinked = True
                    else:
                        d.elements[1].Area = 12
            doc.after_start = change_rule
            reports, stopped = self.run_delete(doc, ids=[1], group=group)
            self.assertEqual(reports[0]['result'], 'Skipped')
            self.assertNotIn('Delete:1', doc.calls)

    def test_sheet_titleblock_and_family_extra_dependency_both_roll_back(self):
        for group, elems in (
                ('sheets', [element('ViewSheet', 1), element('FamilyInstance', 99)]),
                ('families', [element('Family', 1, symbols=[10]), element('FamilySymbol', 10),
                              element('FamilySymbol', 99)])):
            doc = Doc(elems)
            doc.cascade[1] = [10, 99] if group == 'families' else [99]
            reports, stopped = self.run_delete(doc, ids=[1], group=group)
            self.assertEqual(reports[0]['result'], 'Skipped')
            self.assertIn('would also delete 1 elements', reports[0]['reason'])
            self.assertIn(1, doc.elements)
            self.assertIn(99, doc.elements)

    def test_view_with_detail_line_refuses_cascade_and_restores_both(self):
        doc = Doc([element('View', 1), element('TextNote', 10, type_id=100)])
        doc.cascade[1] = [10]
        reports, stopped = self.run_delete(doc, ids=[1], group='views')
        self.assertFalse(stopped)
        self.assertEqual(reports[0]['result'], 'Skipped')
        self.assertIn('would also delete 1 elements', reports[0]['reason'])
        self.assertIn(1, doc.elements)
        self.assertIn(10, doc.elements)

    def test_family_exact_symbols_and_new_symbol_rejected(self):
        doc = Doc([element('Family', 1, symbols=[10, 11]), element('FamilySymbol', 10), element('FamilySymbol', 11)])
        snapshot = self.scan(doc, 'families')
        doc.cascade[1] = [10, 11]
        reports, stopped = self.run_delete(doc, ids=[1], group='families')
        self.assertEqual(reports[0]['result'], 'Deleted')
        self.assertEqual(reports[0]['deleted_count'], 3)
        doc = Doc([element('Family', 1, symbols=[10, 11, 12]), element('FamilySymbol', 10),
                   element('FamilySymbol', 11), element('FamilySymbol', 12)])
        reports, stopped = self.run_delete(doc, ids=[1], group='families', snapshot=snapshot)
        self.assertEqual(reports[0]['result'], 'Skipped')
        self.assertNotIn('Delete:1', doc.calls)

    def test_delete_refusal_and_ownership_keep_remaining_jobs(self):
        for owned in (False, True):
            doc = self.text_doc()
            if owned:
                doc.IsWorkshared = True
                doc.owned.add(1)
            else:
                original = doc.Delete
                def refuse(eid):
                    if eid == 1:
                        raise RuntimeError('Nested default cannot be deleted')
                    return original(eid)
                doc.Delete = refuse
            reports, stopped = self.run_delete(doc)
            self.assertFalse(stopped)
            self.assertEqual(reports[0]['result'], 'Skipped' if owned else 'Failed')
            self.assertEqual(reports[1]['result'], 'Deleted')
            self.assertIn(1, doc.elements)

    def test_nested_default_family_refusal_and_owned_symbol(self):
        for owned_symbol in (False, True):
            doc = Doc([element('Family', 1, symbols=[10]), element('FamilySymbol', 10),
                       element('Family', 2, symbols=[20]), element('FamilySymbol', 20)])
            doc.cascade[1], doc.cascade[2] = [10], [20]
            original_delete = doc.Delete
            def delete(eid):
                if eid == 1:
                    raise RuntimeError('Family is used as a nested default; cannot delete')
                return original_delete(eid)
            doc.Delete = delete
            if owned_symbol:
                doc.IsWorkshared = True
                doc.owned.add(10)
            reports, stopped = self.run_delete(doc, group='families')
            self.assertEqual(reports[0]['result'], 'Skipped' if owned_symbol else 'Failed')
            self.assertEqual(reports[1]['result'], 'Deleted')
            self.assertIn(1, doc.elements)
            self.assertIn(10, doc.elements)

    def test_pending_item_or_assimilation_no_api_calls_or_success_claims(self):
        for name in ('Model Cleanup [2]', 'Model Cleanup'):
            doc = self.text_doc()
            doc.commit_status[name] = TS.Pending
            reports, stopped = self.run_delete(doc, ids=[1, 2, 3])
            self.assertTrue(stopped)
            self.assertFalse(any(r['result'] == 'Deleted' for r in reports))
            self.assertTrue(all(r['deleted_count'] == 0 for r in reports))
            self.assertEqual(doc.after_pending_calls, [])
            self.assertEqual(doc.calls[-1], 'Commit:' + name)

    def test_rolledback_item_not_counted_and_next_runs(self):
        doc = self.text_doc()
        doc.commit_status['Model Cleanup [1]'] = TS.RolledBack
        reports, stopped = self.run_delete(doc)
        self.assertEqual([r['result'] for r in reports], ['Failed', 'Deleted'])
        self.assertEqual(reports[0]['deleted_count'], 0)
        self.assertIn(1, doc.elements)

    def test_group_rollback_invalidates_previously_committed_success(self):
        doc = self.text_doc()
        doc.commit_status['Model Cleanup'] = TS.RolledBack
        reports, stopped = self.run_delete(doc)
        self.assertFalse(stopped)
        self.assertEqual([r['result'] for r in reports], ['Failed', 'Failed'])
        self.assertEqual(set(doc.elements), set([1, 2, 3]))

    def test_regeneration_failure_rolls_back_group_and_stops(self):
        doc = self.text_doc()
        doc.regen_fail_at = 2
        reports, stopped = self.run_delete(doc, ids=[1, 2, 3])
        self.assertTrue(stopped)
        self.assertEqual(reports[0]['result'], 'Failed')
        self.assertEqual(reports[2]['result'], 'Not run')
        self.assertEqual(set(doc.elements), set([1, 2, 3]))

    def test_invalid_confirmation_never_constructs_transaction(self):
        doc = self.text_doc()
        with self.assertRaises(ValueError):
            S._run_delete(doc, self.ui, self.scan(doc, 'text'), [1], 'delete')
        self.assertFalse(any(c.startswith('Construct:') for c in doc.calls))


class Exports(unittest.TestCase):
    def test_csv_unicode_bom_single_and_excel_literal_strings(self):
        with tempfile.TemporaryDirectory() as folder:
            rows = [row(name=u'غرفة 001'), row(2, name='=1+2'), row(3, name='001')]
            csv_path = os.path.join(folder, 'review.csv')
            S._export(csv_path, rows, [1], ['Failed scan'])
            with open(csv_path, 'rb') as stream:
                raw = stream.read()
            self.assertEqual(raw.count(b'\xef\xbb\xbf'), 1)
            data = list(csv.reader(io.StringIO(raw.decode('utf-8-sig'))))
            self.assertEqual(data[1][3], u'غرفة 001')
            self.assertEqual(data[2][3], "'=1+2")
            self.assertEqual(data[3][3], '001')
            path = os.path.join(folder, 'review.xlsx')
            S._export(path, rows, [1], ['Failed scan'])
            with zipfile.ZipFile(path) as workbook:
                sheet = workbook.read('xl/worksheets/sheet1.xml').decode('utf-8')
                rules = workbook.read('xl/worksheets/sheet2.xml').decode('utf-8')
                self.assertNotIn('<f>', sheet)
                self.assertIn('Failed scan', rules)


def load_window():
    class Base(object):
        def Close(self):
            self.closes += 1
    class Collection(list):
        def Add(self, value):
            self.append(value)
    class Generic(object):
        def __getitem__(self, cls):
            return Collection
    modules = {}
    for name in ('pyrevit', 'wpf', 'System', 'System.Collections', 'System.Collections.ObjectModel',
                 'System.Windows', 'System.Windows.Controls', 'System.Windows.Threading', 'bainona.wpf'):
        modules[name] = types.ModuleType(name)
    modules['pyrevit'].script = object()
    modules['System'].TimeSpan = object()
    modules['System.Collections.ObjectModel'].ObservableCollection = Generic()
    modules['System.Windows.Controls'].TreeViewItem = object
    modules['System.Windows.Threading'].DispatcherTimer = object
    modules['bainona.wpf'].OABaseWindow = Base
    originals = dict((k, sys.modules.get(k)) for k in modules)
    try:
        sys.modules.update(modules)
        return load('model_cleanup_window', os.path.join(BUTTON, 'mc_window.py'))
    finally:
        for key, original in originals.items():
            if original is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = original


W = load_window()


class Window(unittest.TestCase):
    def setUp(self):
        w = W.ModelCleanupWindow.__new__(W.ModelCleanupWindow)
        w._rows = [row(1), row(2, protected_reason='Protected'), row(3, 'views')]
        w._index = dict((r['id'], r) for r in w._rows)
        w._selected, w._group, w._busy, w.closes = set(), 'text', False, 0
        w._nodes = dict((key, types.SimpleNamespace()) for key in L.GROUP_KEYS)
        for key in ('UI_confirm', 'UI_delete', 'UI_summary', 'UI_search', 'UI_group_title', 'UI_rule',
                    'UI_select_all', 'UI_items', 'UI_visible', 'UI_status'):
            setattr(w, key, types.SimpleNamespace(Text=''))
        w.result_action, w.result_payload, w.confirmation = None, [], ''
        w._refresh_grid()
        self.w = w

    def test_confirmation_and_payload_and_export_close_without_model_work(self):
        w = self.w
        w.UI_confirm.Text = 'DELETE'
        w.UIe_confirm(None, None)
        self.assertFalse(w.UI_delete.IsEnabled)
        w.UIe_select_all(None, None)
        self.assertEqual(w._selected, set([1]))
        self.assertEqual(w.UI_confirm.Text, '')
        w.UI_confirm.Text = 'delete'
        w.UIe_delete(None, None)
        self.assertEqual(w.closes, 0)
        w.UI_confirm.Text = 'DELETE'
        w.UIe_confirm(None, None)
        self.assertTrue(w.UI_delete.IsEnabled)
        w.UIe_delete(None, None)
        self.assertEqual((w.result_action, w.result_payload, w.confirmation, w.closes), ('delete', [1], 'DELETE', 1))

    def test_views_are_per_view_and_tick_disarms_and_protected_ignored(self):
        w = self.w
        w._group = 'views'
        w.UIe_select_all(None, None)
        self.assertEqual(w._selected, set())
        w.UI_confirm.Text = 'DELETE'
        w.UIe_tick(types.SimpleNamespace(DataContext=types.SimpleNamespace(Id=3), IsChecked=True), None)
        self.assertEqual(w._selected, set([3]))
        self.assertEqual(w.UI_confirm.Text, '')
        w.UIe_tick(types.SimpleNamespace(DataContext=types.SimpleNamespace(Id=2), IsChecked=True), None)
        self.assertNotIn(2, w._selected)
        w._refresh_grid()
        self.assertFalse(w.UI_select_all.IsEnabled)

    def test_search_never_drops_hidden_selection_and_export_does_not_need_delete(self):
        w = self.w
        w.UIe_select_all(None, None)
        w.UI_search.Text = 'no matching row'
        w._refresh_grid()
        self.assertEqual(len(w.UI_items.ItemsSource), 0)
        self.assertEqual(w._selected, set([1]))
        w.UIe_xlsx(None, None)
        self.assertEqual(w.result_action, 'xlsx')
        self.assertEqual(w.session_state['selected'], ['uid-1'])



class TestTypeReferencedFamilies(unittest.TestCase):
    def test_type_referenced_family_is_never_offered(self):
        from bainona.model_cleanup_logic import unused_reason
        self.assertIn('type parameters', unused_reason('families', {'used_by_count': 0, 'type_referenced': True}))
        self.assertIn('type parameters', unused_reason('family_types', {'used_by_count': 0, 'type_referenced': True}))
        self.assertEqual(unused_reason('families', {'used_by_count': 0}), '')


if __name__ == '__main__':
    unittest.main(verbosity=2)
