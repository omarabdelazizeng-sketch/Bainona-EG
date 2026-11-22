# -*- coding: utf-8 -*-
"""Pure decisions plus atomic action tests against a stateful fake Revit API.

These prove the controller's guards, not Revit's actual deletion/undo behaviour.
"""
import copy
import importlib.util
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
BUTTON = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Template.panel',
                      'col2.stack', 'Merge & Purge Styles.pushbutton')
sys.path.insert(0, LIB)
from bainona import merge_purge_logic as L
from bainona.transactions import TransactionStatus as TS

spec = importlib.util.spec_from_file_location('merge_purge_script', os.path.join(BUTTON, 'script.py'))
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)
S.make_id = lambda value: value


def row(eid, name='Office', kind='text', uses=0, builtin=False, sig=None, subtype=None):
    return L.style_row(kind, eid, name, uses, builtin, sig, subtype)


class Decisions(unittest.TestCase):
    def test_normalised_names_arabic_blanks_leading_zeros(self):
        self.assertEqual(L.normalise_name('  OFFICE   Copy (2) 1 '), 'office')
        self.assertEqual(L.normalise_name(u'  نص   عربي copy (2)'), u'نص عربي')
        self.assertEqual(L.normalise_name('A 001'), 'a 001')
        self.assertEqual(L.normalise_name('001'), '001')
        self.assertEqual(L.normalise_name(None), '')
        self.assertEqual(L.normalise_name('copy'), 'copy')

    def test_duplicate_name_or_definition_transitive_and_kind_scoped(self):
        rows = [row(1, 'A', sig=('font', 2.5)), row(2, 'A copy', sig=('font', 3)),
                row(3, 'B', sig=('font', 3)), row(4, 'A', kind='line_style'),
                row(5, ''), row(6, '')]
        self.assertEqual(L.duplicate_groups(rows), [[1, 2, 3]])
        self.assertEqual(L.duplicate_groups(list(reversed(rows))), [[1, 2, 3]])
        self.assertEqual(L.duplicate_groups([row(1, sig=(0,)), row(2, sig=(1,))]), [[1, 2]])

    def test_plan_rejects_identity_builtin_missing_mismatch_and_repeat(self):
        rows = [row(1), row(2), row(3, builtin=True), row(4, kind='line_style'), row(5, uses=None)]
        for plan in ([dict(source=1, target=1)], [dict(source=3, target=2)],
                     [dict(source=1, target=4)], [dict(source=1, target=99)],
                     [dict(source=5, target=2)], [dict(source=1, target=5)],
                     [dict(source=1, target=2), dict(source=1, target=3)]):
            with self.assertRaises(ValueError):
                L.validate_plan(rows, plan)
        self.assertTrue(L.validate_plan(rows, [dict(source=1, target=3)]))

    def test_same_subtypes_only_and_unknown_subtype_rejected(self):
        for kind in ('dimension', 'fill_pattern'):
            rows = [row(1, kind=kind, subtype='a'), row(2, kind=kind, subtype='b'),
                    row(3, kind=kind, subtype='a'), row(4, kind=kind)]
            self.assertFalse(L.compatible(rows[0], rows[1]))
            self.assertFalse(L.compatible(rows[3], rows[0]))
            self.assertTrue(L.validate_plan(rows, [dict(source=1, target=3)]))
            self.assertEqual(L.duplicate_groups(rows), [[1, 3]])

    def test_no_chains_or_cycles_but_multiple_sources_can_share_target(self):
        rows = [row(i) for i in range(1, 5)]
        for plan in ([dict(source=1, target=2), dict(source=2, target=3)],
                     [dict(source=1, target=2), dict(source=2, target=1)]):
            with self.assertRaises(ValueError):
                L.validate_plan(rows, plan)
        plan = [dict(source=1, target=3), dict(source=2, target=3)]
        self.assertTrue(L.validate_plan(rows, plan))
        targets = L.valid_targets(rows[2], rows, plan)
        self.assertEqual(targets, [])
        self.assertNotIn(2, [r['id'] for r in L.valid_targets(rows[3], rows, plan)])

    def test_purge_and_cascade_guard(self):
        rows = [row(1), row(2, uses=1), row(3, builtin=True), row(4, uses=None), row(-5)]
        self.assertEqual([r['id'] for r in L.purge_candidates(rows)], [1])
        self.assertTrue(L.validate_deleted_ids(1, [1, 10, 11], [1, 10, 11]))
        for deleted in ([1, 99], [], [10]):
            with self.assertRaises(ValueError):
                L.validate_deleted_ids(1, deleted, [1, 10, 11])

    def test_owned_internals_are_only_categoryless_element_or_graphicsstyle(self):
        # Live Revit 2025: TextNoteType 853316 -> 853317 Element, 853318 GraphicsStyle,
        # 853319 Element, then its TextNote users; a FamilySymbol -> 1 Element.
        deps = [(853316, 'TextNoteType', False), (853317, 'Element', False),
                (853318, 'GraphicsStyle', False), (853319, 'Element', False),
                (853320, 'TextNote', True), (49584, 'ViewFamilyType', False),
                (500, 'Element', True)]
        self.assertEqual(L.owned_internal_ids(853316, deps), [853317, 853318, 853319])
        allowed = [853316] + L.owned_internal_ids(853316, deps)
        self.assertTrue(L.validate_deleted_ids(853316, [853316, 853317, 853318, 853319], allowed))
        with self.assertRaises(ValueError):  # a cascade into a view type stays refused
            L.validate_deleted_ids(853316, [853316, 853317, 49584], allowed)
        self.assertEqual(L.owned_internal_ids(1, []), [])
        # Linear dimension style 288 owns an unnamed base-class ElementType (296).
        self.assertEqual(L.owned_internal_ids(288, [(296, 'ElementType', False, ''),
                                                    (297, 'ElementType', False, 'Arrow 30 Degree'),
                                                    (298, 'ElementType', False, None),
                                                    (299, 'DimensionType', False, '')]), [296])

    def test_optimised_target_filter_matches_full_plan_validation(self):
        rows = [row(1), row(2), row(3), row(4, builtin=True), row(5, uses=None),
                row(6, kind='dimension', subtype='Linear')]
        for plan in ([], [dict(source=1, target=2)],
                     [dict(source=1, target=3), dict(source=2, target=3)]):
            for source in rows:
                expected = []
                remaining = [p for p in plan if p['source'] != source['id']]
                for target in rows:
                    try:
                        L.validate_plan(rows, remaining + [dict(source=source['id'], target=target['id'])])
                        expected.append(target['id'])
                    except ValueError:
                        pass
                actual = [r['id'] for r in L.valid_targets(source, rows, plan)]
                self.assertEqual(sorted(actual), sorted(expected))


class Element(object):
    def __init__(self, eid, name='', **values):
        self.Id, self.Name = eid, name
        self.Parameters = []
        self.__dict__.update(values)

    def GetTypeId(self):
        return self.type_id

    def ChangeTypeId(self, tid):
        if getattr(self, 'refuse', False):
            return -1
        if getattr(self, 'fail', False):
            raise RuntimeError('Cannot change grouped element')
        self.type_id = tid
        return -1


CLASSES = dict((name, type(name, (Element,), {})) for name in (
    'TextNoteType', 'TextNote', 'DimensionType', 'Dimension', 'FilledRegionType',
    'FilledRegion', 'CurveElement', 'LinePatternElement', 'FillPatternElement',
    'Material', 'GraphicsStyle'))
COLOR = types.SimpleNamespace(Red=10, Green=20, Blue=30)


class Pattern(object):
    def __init__(self, target='Drafting', solid=False):
        self.Target, self.IsSolidFill, self.HostOrientation = target, solid, 'ToView'

    def GetFillGrids(self):
        return []

    def GetSegments(self):
        return []


CLASSES['FillPatternElement'].GetFillPattern = lambda self: self.pattern
CLASSES['LinePatternElement'].GetLinePattern = lambda self: Pattern()
CLASSES['LinePatternElement'].GetSolidPatternId = staticmethod(lambda: -3000010)


class Category(object):
    def __init__(self, cid, name, projection, cut=None, patterns=None):
        self.Id, self.Name = cid, name
        self.SubCategories = []
        self.LineColor = COLOR
        self.styles = {'Projection': projection, 'Cut': cut}
        self.patterns = patterns or {'Projection': -1, 'Cut': -1}

    def GetGraphicsStyle(self, style):
        return self.styles[style]

    def GetLineWeight(self, style):
        return 1

    def GetLinePatternId(self, style):
        return self.patterns[style]

    def SetLinePatternId(self, tid, style):
        self.patterns[style] = tid


class Categories(list):
    def get_Item(self, key):
        return self[0]


class Doc(object):
    def __init__(self, elements=(), categories=()):
        self.elements = dict((e.Id, e) for e in elements)
        self.Settings = types.SimpleNamespace(Categories=Categories(categories))
        self.IsWorkshared = False
        self.owned = set()
        self.cascade = {}
        self.commit_status = {}
        self.pending = False
        self.calls = []
        self.after_pending_calls = []
        self.regen_fail = False
        self.regen_count = 0
        self.regen_fail_at = None

    def touch(self, operation):
        if self.pending:
            self.after_pending_calls.append(operation)
            raise AssertionError('API after Pending: ' + operation)
        self.calls.append(operation)

    def GetElement(self, eid):
        self.touch('GetElement')
        return self.elements.get(eid)

    def Regenerate(self):
        self.touch('Regenerate')
        self.regen_count += 1
        if self.regen_fail or self.regen_count == self.regen_fail_at:
            raise RegenerationFailedException('Document cannot regenerate')

    def Delete(self, eid):
        self.touch('Delete:{0}'.format(eid))
        deleted = [eid] + self.cascade.get(eid, [])
        for i in deleted:
            self.elements.pop(i, None)
        for cat in self.Settings.Categories:
            cat.SubCategories = [c for c in cat.SubCategories if c.Id != eid]
        return deleted


class RegenerationFailedException(Exception):
    pass


class Tx(object):
    def __init__(self, doc, name):
        doc.touch('Construct:' + name)
        self.doc, self.name, self.status = doc, name, TS.Uninitialized

    def GetName(self):
        self.doc.touch('GetName')
        return self.name

    def GetStatus(self):
        self.doc.touch('GetStatus')
        return self.status

    def Start(self):
        self.doc.touch('Start:' + self.name)
        self.snapshot = copy.deepcopy((self.doc.elements, self.doc.Settings.Categories))
        self.status = TS.Started
        return self.status

    def Commit(self):
        self.doc.touch('Commit:' + self.name)
        status = self.doc.commit_status.get(self.name, TS.Committed)
        if status == TS.RolledBack:
            self.RollBack()
        self.status = status
        if status == TS.Pending:
            self.doc.pending = True
        return status

    def RollBack(self):
        self.doc.touch('RollBack:' + self.name)
        self.doc.elements, self.doc.Settings.Categories = copy.deepcopy(self.snapshot)
        self.status = TS.RolledBack
        return self.status

    def Assimilate(self):
        self.doc.touch('Assimilate')
        return self.Commit()


class Collector(object):
    def __init__(self, doc):
        doc.touch('Collector')
        self.doc = doc

    def OfClass(self, cls):
        self.doc.touch('OfClass')
        return [e for e in self.doc.elements.values() if isinstance(e, cls)]


def checkout(doc, eid):
    doc.touch('Checkout:{0}'.format(eid))
    return 'Other' if eid in doc.owned else 'Free'


FAKE_DB = types.SimpleNamespace(
    TransactionStatus=TS, Transaction=Tx, TransactionGroup=Tx, FilteredElementCollector=Collector,
    BuiltInParameter=types.SimpleNamespace(), StorageType=types.SimpleNamespace(),
    BuiltInCategory=types.SimpleNamespace(OST_Lines='Lines'),
    GraphicsStyleType=types.SimpleNamespace(Projection='Projection', Cut='Cut'),
    WorksharingUtils=types.SimpleNamespace(GetCheckoutStatus=checkout),
    CheckoutStatus=types.SimpleNamespace(OwnedByOtherUser='Other'), **CLASSES)


class Actions(unittest.TestCase):
    def setUp(self):
        S.DB = FAKE_DB
        S._pending_handles[:] = []

    def text_doc(self):
        return Doc([CLASSES['TextNoteType'](1, 'Office copy'), CLASSES['TextNoteType'](2, 'Office'),
                    CLASSES['TextNoteType'](3, 'Unused'), CLASSES['TextNoteType'](4, 'Unused copy'),
                    CLASSES['TextNote'](10, type_id=1), CLASSES['TextNote'](11, type_id=1)])

    def merge(self, doc, plan=None, kind='text', snapshot=None):
        return S._run_action(doc, 'merge', plan or [dict(source=1, target=2)],
                             snapshot if snapshot is not None else S._scan_kind(doc, kind))

    def test_used_text_type_moves_all_users_and_deletes_source(self):
        doc = self.text_doc()
        reports, stopped = self.merge(doc)
        self.assertFalse(stopped)
        self.assertNotIn(1, doc.elements)
        self.assertEqual([doc.elements[i].type_id for i in (10, 11)], [2, 2])
        self.assertEqual(reports[0]['moved'], 2)
        self.assertEqual(reports[0]['result'], 'Merged')
        self.assertEqual(doc.calls.count('Assimilate'), 1)

    def test_remaining_users_roll_back_source_and_continue_next(self):
        doc = self.text_doc()
        doc.elements[11].refuse = True
        reports, stopped = self.merge(doc, [dict(source=1, target=2), dict(source=3, target=4)])
        self.assertFalse(stopped)
        self.assertIn('still used by 1', reports[0]['result'])
        self.assertEqual(reports[0]['moved'], 0)
        self.assertEqual(doc.elements[10].type_id, 1)
        self.assertNotIn(3, doc.elements)
        self.assertNotIn('Delete:1', doc.calls)

    def test_cascading_delete_rolls_back_changes_and_preserves_dependent(self):
        doc = self.text_doc()
        doc.cascade[1] = [10]
        reports, stopped = self.merge(doc)
        self.assertFalse(stopped)
        self.assertIn('unexpected dependent', reports[0]['result'])
        self.assertIn(1, doc.elements)
        self.assertEqual(doc.elements[10].type_id, 1)

    def test_owned_user_or_source_prevents_any_move(self):
        for owned in (1, 10):
            doc = self.text_doc()
            doc.IsWorkshared = True
            doc.owned.add(owned)
            reports, stopped = self.merge(doc)
            self.assertFalse(stopped)
            self.assertIn('owned by others', reports[0]['result'])
            self.assertEqual(doc.elements[11].type_id, 1)
            self.assertNotIn('Delete:1', doc.calls)

    def test_purge_recounts_inside_transaction_and_rejects_new_users(self):
        doc = self.text_doc()
        snapshot = S._scan_kind(doc, 'text')
        doc.elements[12] = CLASSES['TextNote'](12, type_id=3)
        reports, stopped = S._run_action(doc, 'purge', [3, 4], snapshot)
        self.assertFalse(stopped)
        self.assertIn('still used by 1', reports[0]['result'])
        self.assertIn(3, doc.elements)
        self.assertNotIn(4, doc.elements)

    def test_pending_commit_stops_all_api_calls_and_does_not_start_next(self):
        doc = self.text_doc()
        name = 'Merge & Purge Styles: merge [1]'
        doc.commit_status[name] = TS.Pending
        reports, stopped = self.merge(doc, [dict(source=1, target=2), dict(source=3, target=4)])
        self.assertTrue(stopped)
        self.assertEqual(len(reports), 2)
        self.assertIn('Pending', reports[0]['result'])
        self.assertEqual(reports[1]['result'], 'Not run')
        self.assertEqual(doc.calls[-1], 'Commit:' + name)
        self.assertEqual(doc.after_pending_calls, [])
        self.assertEqual(len(S._pending_handles), 2)

    def test_pending_assimilation_stops_without_rollback_or_status_read(self):
        doc = self.text_doc()
        name = 'Merge & Purge Styles: merge'
        doc.commit_status[name] = TS.Pending
        reports, stopped = self.merge(doc)
        self.assertTrue(stopped)
        self.assertIn('final outcome unknown', reports[0]['result'])
        self.assertEqual(doc.calls[-1], 'Commit:' + name)
        self.assertEqual(doc.after_pending_calls, [])

    def test_rolled_back_commit_is_not_reported_as_success(self):
        doc = self.text_doc()
        doc.commit_status['Merge & Purge Styles: merge [1]'] = TS.RolledBack
        reports, stopped = self.merge(doc)
        self.assertFalse(stopped)
        self.assertIn('Not applied', reports[0]['result'])
        self.assertEqual(reports[0]['moved'], 0)
        self.assertIn(1, doc.elements)

    def test_regeneration_failure_aborts_group_including_earlier_sources(self):
        doc = self.text_doc()
        # First (unused) merge completes, second merge fails at regeneration.
        doc.regen_fail_at = 3
        reports, stopped = self.merge(doc, [dict(source=3, target=4), dict(source=1, target=2)])
        self.assertTrue(stopped)
        self.assertIn('regeneration failed', reports[0]['result'])
        self.assertIn(3, doc.elements)
        self.assertIn(1, doc.elements)
        self.assertEqual(doc.elements[10].type_id, 1)

    def test_failed_group_assimilation_restores_previously_committed_sources(self):
        doc = self.text_doc()
        doc.commit_status['Merge & Purge Styles: merge'] = TS.RolledBack
        reports, stopped = self.merge(doc)
        self.assertFalse(stopped)
        self.assertIn('not finalized', reports[0]['result'])
        self.assertEqual(reports[0]['moved'], 0)
        self.assertIn(1, doc.elements)
        self.assertEqual(doc.elements[10].type_id, 1)

    def test_all_curve_elements_in_two_views_and_builtin_source_locked(self):
        a, b, cut = [CLASSES['GraphicsStyle'](i) for i in (1, 2, 30)]
        root = Category(-100, 'Lines', None)
        root.SubCategories = [Category(20, 'A', a, cut), Category(-21, '<Thin Lines>', b)]
        doc = Doc([a, b, cut, CLASSES['CurveElement'](10, LineStyle=a, OwnerViewId=100),
                   CLASSES['CurveElement'](11, LineStyle=a, OwnerViewId=200)], [root])
        doc.cascade[20] = [1, 30]
        rows = S._scan_kind(doc, 'line_style')
        self.assertTrue(next(r for r in rows if r['id'] == 2)['is_builtin'])
        reports, stopped = self.merge(doc, kind='line_style')
        self.assertFalse(stopped)
        self.assertEqual(reports[0]['result'], 'Merged')
        self.assertEqual(doc.elements[10].LineStyle.Id, 2)
        self.assertEqual(doc.elements[11].LineStyle.Id, 2)
        self.assertEqual(len(root.SubCategories), 1)

    def test_category_and_nested_projection_cut_line_pattern_slots(self):
        root = Category(-100, 'Walls', None, patterns={'Projection': 1, 'Cut': 9})
        sub = Category(20, 'Sub', None, patterns={'Projection': 1, 'Cut': 1})
        root.SubCategories = [sub]
        doc = Doc([CLASSES['LinePatternElement'](1, 'Dash copy'),
                   CLASSES['LinePatternElement'](2, 'Dash')], [root])
        reports, stopped = self.merge(doc, kind='line_pattern')
        self.assertFalse(stopped)
        self.assertEqual(reports[0]['moved'], 3)
        self.assertEqual(root.patterns, {'Projection': 2, 'Cut': 9})
        self.assertEqual(sub.patterns, {'Projection': 2, 'Cut': 2})

    def test_fill_pattern_region_and_material_all_six_slots(self):
        region = CLASSES['FilledRegionType'](10, 'Region', ForegroundPatternId=1, BackgroundPatternId=1)
        material = CLASSES['Material'](11, 'Mat', **dict((slot, 1) for slot in S.MATERIAL_SLOTS))
        doc = Doc([CLASSES['FillPatternElement'](1, 'Hatch copy', pattern=Pattern()),
                   CLASSES['FillPatternElement'](2, 'Hatch', pattern=Pattern()), region, material])
        reports, stopped = self.merge(doc, kind='fill_pattern')
        self.assertFalse(stopped)
        self.assertEqual(reports[0]['moved'], 6)
        self.assertEqual([getattr(material, slot) for slot in S.MATERIAL_SLOTS], [2] * 4)
        self.assertEqual([getattr(region, slot) for slot in S.REGION_SLOTS], [2] * 2)

    def test_solid_fill_and_dimension_subtype_enforced_by_live_action(self):
        doc = Doc([CLASSES['FillPatternElement'](1, 'Solid', pattern=Pattern(solid=True)),
                   CLASSES['FillPatternElement'](2, 'Hatch', pattern=Pattern())])
        with self.assertRaises(ValueError):
            self.merge(doc, kind='fill_pattern')
        doc = Doc([CLASSES['DimensionType'](1, 'A', StyleType='Linear'),
                   CLASSES['DimensionType'](2, 'B', StyleType='Angular')])
        with self.assertRaises(ValueError):
            self.merge(doc, kind='dimension')
        self.assertFalse(any(c.startswith('Start:') for c in doc.calls))

    def test_scan_error_never_becomes_zero_usage(self):
        doc = self.text_doc()
        saved = S._collect
        def failing(doc, cls):
            if cls == 'TextNote':
                raise RuntimeError('Usage collection denied')
            return saved(doc, cls)
        try:
            S._collect = failing
            rows, errors = S._scan(doc)
            self.assertFalse(any(r['kind'] == 'text' for r in rows))
            self.assertTrue(any('Usage collection denied' in e for e in errors))
        finally:
            S._collect = saved


def load_detached_window():
    """Load the real handlers with tiny CLR/WPF stand-ins, without Revit."""
    class Base(object):
        def FindResource(self, key):
            return key
        def Close(self):
            self.closes += 1
    class Collection(list):
        def Add(self, item):
            self.append(item)
    class Generic(object):
        def __getitem__(self, cls):
            return Collection
    modules = {}
    for name in ('pyrevit', 'wpf', 'System', 'System.Collections',
                 'System.Collections.ObjectModel', 'System.Windows',
                 'System.Windows.Controls', 'System.Windows.Media',
                 'System.Windows.Threading', 'bainona.wpf'):
        modules[name] = types.ModuleType(name)
    modules['pyrevit'].script = object()
    modules['System'].TimeSpan = object()
    modules['System.Collections.ObjectModel'].ObservableCollection = Generic()
    modules['System.Windows'].Visibility = types.SimpleNamespace(Visible='Visible', Collapsed='Collapsed')
    modules['System.Windows.Controls'].ComboBox = type('ComboBox', (object,), {})
    modules['System.Windows.Controls'].ScrollViewer = object
    modules['System.Windows.Media'].VisualTreeHelper = object()
    modules['System.Windows.Threading'].DispatcherTimer = object
    modules['bainona.wpf'].OABaseWindow = Base
    originals = dict((name, sys.modules.get(name)) for name in modules)
    try:
        sys.modules.update(modules)
        spec = importlib.util.spec_from_file_location('merge_purge_window', os.path.join(BUTTON, 'mp_window.py'))
        window = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(window)
        return window
    finally:
        for name, original in originals.items():
            if original is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original


W = load_detached_window()


class Confirmation(unittest.TestCase):
    def setUp(self):
        w = W.MergePurgeWindow.__new__(W.MergePurgeWindow)
        w._rows = [row(1, uses=12), row(2), row(3), row(4)]
        w._index = dict((r['id'], r) for r in w._rows)
        w._plan, w._purge = [dict(source=1, target=2)], set()
        w._armed, w._groups, w._busy = None, {}, False
        w.result_action, w.result_payload = None, []
        w.session_state, w.closes = {}, 0
        for name in ('UI_merge', 'UI_delete', 'UI_confirm', 'UI_scope', 'UI_styles',
                     'UI_plan', 'UI_plan_title', 'UI_count', 'UI_warning_box', 'UI_status'):
            setattr(w, name, types.SimpleNamespace())
        w.UI_kind = types.SimpleNamespace(SelectedIndex=0)
        w.UI_search = types.SimpleNamespace(Text='')
        w.UI_duplicates = types.SimpleNamespace(IsChecked=False)
        w.UI_unused = types.SimpleNamespace(IsChecked=False)
        w._refresh()
        self.w = w

    def test_merge_requires_two_clicks_and_only_then_returns_detached_payload(self):
        w = self.w
        w._confirm_action('merge')
        self.assertIsNone(w.result_action)
        self.assertEqual(w.closes, 0)
        self.assertEqual(w.UI_merge.Content, 'Delete 1 styles')
        self.assertEqual(w.UI_merge.Style, 'BrandDangerButton')
        self.assertIn('12 users/slots', w.UI_confirm.Text)
        w._confirm_action('merge')
        self.assertEqual(w.result_action, 'merge')
        self.assertEqual(w.result_payload, [dict(source=1, target=2)])
        self.assertEqual(w.closes, 1)

    def test_plan_or_filter_edit_disarms_confirmation(self):
        w = self.w
        w._confirm_action('merge')
        w._plan.append(dict(source=3, target=4))
        w._refresh()
        self.assertIsNone(w._armed)
        w._confirm_action('merge')
        self.assertIsNone(w.result_action)
        self.assertEqual(w.UI_merge.Content, 'Delete 2 styles')
        w.UI_search.Text = 'hidden'
        w.UIe_filter(None, None)
        self.assertIsNone(w._armed)
        self.assertEqual(len(w.UI_plan.ItemsSource), 2)
        self.assertEqual(len(w.UI_styles.ItemsSource), 0)

    def test_purge_needs_its_own_two_clicks_and_close_cancels(self):
        w = self.w
        w._purge.add(3)
        w._refresh()
        w._confirm_action('merge')
        w._confirm_action('purge')
        self.assertIsNone(w.result_action)
        self.assertEqual(w.UI_delete.Style, 'BrandDangerButton')
        self.assertEqual(w.UI_merge.Style, 'BrandPrimaryButton')
        w.UIe_close(None, None)
        self.assertIsNone(w.result_action)
        w._confirm_action('purge')
        self.assertEqual(w.result_action, 'purge')
        self.assertEqual(w.result_payload, [3])

    def test_deferred_binding_events_do_not_clear_staged_targets(self):
        w = self.w
        sender = W.ComboBox()
        sender.DataContext = types.SimpleNamespace(Id=1)
        sender.SelectedValue = None
        sender.IsKeyboardFocusWithin = sender.IsDropDownOpen = False
        w.UIe_target(sender, None)
        self.assertEqual(w._plan, [dict(source=1, target=2)])

    def test_staged_sources_and_targets_cannot_be_ticked_for_purge(self):
        w = self.w
        by_id = dict((r.Id, r) for r in w.UI_styles.ItemsSource)
        self.assertFalse(by_id[1].CanPurge)
        self.assertFalse(by_id[2].CanPurge)
        self.assertTrue(by_id[3].CanPurge)

    def test_warning_appears_for_staged_pattern_purge(self):
        w = self.w
        pattern = row(9, kind='line_pattern')
        w._rows.append(pattern)
        w._index[9] = pattern
        w._purge.add(9)
        w._refresh()
        self.assertEqual(w.UI_warning_box.Visibility, 'Visible')


if __name__ == '__main__':
    unittest.main(verbosity=2)
