#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Sheet Studio write and export safety rules, run offline against fake Revit objects.

Ported in 1.77.0 from the retired button's tests (test_sheet_studio_actions.py,
test_sheet_studio_export_dispatch.py and the folder tests of
test_sheet_studio_folders_profiles.py). They now run the new button's own code:
ssn_apply, ssn_writes, ssn_delete, ssn_duplicate, ssn_export_run, ssn_export_data, ssn_progress.
The real lib/bainona/transactions.py runs against fake status values. This
proves the Python flow, not Revit or CLR behaviour.
"""
import ast
import copy
import csv
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from types import ModuleType, SimpleNamespace as NS
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
TOOL = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel', 'Sheet Studio Next.pushbutton')
sys.path[:0] = [LIB, TOOL]

import bainona.sheet_studio_logic  # noqa: E402,F401 -- imported once, outside the fake modules
import bainona.folder_tree  # noqa: E402,F401
import ssn_export_run as export_run  # noqa: E402


# --------------------------------------------------------------- fake model
class Param:
    IsReadOnly = False
    StorageType = 'String'
    HasValue = True

    def __init__(self, value):
        self.value = value

    def Set(self, value):
        if value == 'FAIL':
            raise ValueError('write failed')
        self.value = value
        return True

    def AsString(self):
        return self.value


class Sheet:
    def __init__(self, sid, number, doc):
        self.Id, self.doc = sid, doc
        self.params = {'number': Param(number), 'name': Param('Name'), 'guid:p': Param('old')}

    @property
    def SheetNumber(self):
        return self.params['number'].value

    @SheetNumber.setter
    def SheetNumber(self, value):
        if value == 'FAIL':
            raise ValueError('number setter failed')
        self.params['number'].value = value

    @property
    def Name(self):
        return self.params['name'].value

    @Name.setter
    def Name(self, value):
        self.params['name'].Set(value)

    def get_Parameter(self, key):
        return self.params.get(key)

    def GetAllPlacedViews(self):
        return [vid for vid, sheets in self.doc.placements.items() if self.Id in sheets]


class View:
    IsTemplate = False

    def __init__(self, vid):
        self.Id, self.Name = vid, 'View ' + str(vid)

    def GetDependentElements(self, unused):
        return []


class Viewport:
    pass


class Other:
    pass


class Doc:
    IsReadOnly = False

    def __init__(self):
        self.IsWorkshared = False
        self.owned = {}                   # element id -> user who borrowed it
        self.sheets = {1: Sheet(1, 'A', self), 2: Sheet(2, 'B', self)}
        self.views = {}
        self.placements = {}              # view id -> ids of the sheets it is on
        self.cascade = {}                 # view id -> other views Revit deletes with it
        self.sheet_cascade = {}           # sheet id -> views Revit deletes with it
        self.pending = self.commit_failure = False
        self.commits = []

    def GetElement(self, eid):
        return self.sheets.get(eid) or self.views.get(eid)

    def Regenerate(self):
        pass

    def snapshot(self):
        sheets = dict((sid, (s, dict((k, p.value) for k, p in s.params.items()))) for sid, s in self.sheets.items())
        return sheets, dict(self.views), copy.deepcopy(self.placements)

    def restore(self, state):
        sheets, views, placements = state
        self.sheets = {}
        for sid, (sheet, values) in sheets.items():
            for key, value in values.items():
                sheet.params[key].value = value
            self.sheets[sid] = sheet
        self.views, self.placements = dict(views), copy.deepcopy(placements)

    def Delete(self, eid):
        if eid in self.sheets:
            del self.sheets[eid]
            for sheet_ids in self.placements.values():
                sheet_ids.discard(eid)
            removed = {eid} | self.sheet_cascade.get(eid, set())
        else:
            removed = {eid} | self.cascade.get(eid, set())
        for vid in removed:
            self.views.pop(vid, None)
            self.placements.pop(vid, None)
        return list(removed)


class Tx:
    """Transaction, SubTransaction and TransactionGroup: snapshot on Start."""

    def __init__(self, doc, name='Subtransaction'):
        self.doc, self.name, self.state = doc, name, 'Uninitialized'

    def Start(self):
        self.original = self.doc.snapshot()
        self.state = 'Started'
        return self.state

    def GetStatus(self):
        return self.state

    def GetName(self):
        return self.name

    def Commit(self):
        if self.doc.pending:
            self.state = 'Pending'
        elif self.doc.commit_failure:
            self.doc.restore(self.original)
            self.state = 'RolledBack'
        else:
            self.state = 'Committed'
            self.doc.commits.append(self.name)
        return self.state

    Assimilate = Commit

    def RollBack(self):
        self.doc.restore(self.original)
        self.state = 'RolledBack'
        return self.state

    def GetFailureHandlingOptions(self):
        return NS(SetFailuresPreprocessor=lambda value: None, SetClearAfterRollback=lambda value: None)

    def SetFailureHandlingOptions(self, options):
        pass


class Collector:
    def __init__(self, doc, owner=None):
        self.doc, self.owner, self.items = doc, owner, []

    def OfClass(self, cls):
        doc = self.doc
        if self.owner is not None:
            self.items = []
        elif cls is Sheet:
            self.items = list(doc.sheets.values())
        elif cls is View:
            self.items = list(doc.views.values()) + list(doc.sheets.values())
        elif cls is Viewport:
            self.items = [NS(ViewId=vid) for vid, sheets in doc.placements.items() if sheets]
        else:
            self.items = []
        return self

    def OfCategory(self, unused):
        self.items = []
        return self

    def WhereElementIsNotElementType(self):
        return self

    def __iter__(self):
        return iter(self.items)


class GenericList(list):
    Add = list.append

    def __class_getitem__(cls, unused):
        return cls


def load_writers():
    """Load the real transactions, ssn_apply, ssn_writes and ssn_delete against the fakes."""
    statuses = NS(**dict((s, s) for s in ('Uninitialized', 'Started', 'Committed', 'RolledBack', 'Pending')))
    db = NS(TransactionStatus=statuses, Transaction=Tx, SubTransaction=Tx, TransactionGroup=Tx,
            IFailuresPreprocessor=object, ViewSheet=Sheet, View=View, ViewPlan=Other, Viewport=Viewport,
            ScheduleSheetInstance=Other, ViewSheetSet=Other, ElementId=int, FamilySymbol=Other, Revision=Other,
            FilteredElementCollector=Collector, BuiltInCategory=NS(OST_TitleBlocks=-2000280), BuiltInParameter=NS(),
            StorageType=NS(String='String', Integer='Integer', Double='Double', ElementId='ElementId',
                           **{'None': 'None'}),
            CheckoutStatus=NS(OwnedByOtherUser='other'),
            WorksharingUtils=NS(
                GetCheckoutStatus=lambda doc, eid: 'other' if eid in doc.owned else 'mine',
                GetWorksharingTooltipInfo=lambda doc, eid: NS(Owner=doc.owned.get(eid))))
    revit = ModuleType('Autodesk.Revit')
    revit.DB = db
    ids = ModuleType('bainona.ids')
    ids.id_int = ids.make_id = lambda value: value
    data = ModuleType('bainona.sheet_data')
    data._parameter_readers = lambda doc, keys: dict((key, key) for key in keys)
    data._name = lambda element: element.Name
    data.is_yesno = lambda param: getattr(param, 'yesno', False)
    data._parameter_key = lambda param: param.key
    data.edit_keys = lambda: {'number': 'number', 'name': 'name', 'title_block': 'title_block_type'}
    data.collect_sheet_rows = lambda doc: [
        {'id': sid, 'placed_contents': [{'id': vid, 'sheet_ids': sorted(doc.placements[vid])}
                                        for vid in sorted(doc.placements) if sid in doc.placements[vid]]}
        for sid in sorted(doc.sheets)]
    sheet_csv = ModuleType('bec_sheet_csv')
    sheet_csv.param_value_string = lambda param: param.value
    engine = ModuleType('bec_sheet_engine')
    engine.match_viewport_title = lambda *args: None
    generic = ModuleType('System.Collections.Generic')
    generic.List = GenericList
    modules = {'Autodesk': ModuleType('Autodesk'), 'Autodesk.Revit': revit, 'Autodesk.Revit.DB': db,
               'bainona.ids': ids, 'bainona.sheet_data': data, 'bec_sheet_csv': sheet_csv, 'bec_sheet_engine': engine,
               'System': ModuleType('System'), 'System.Collections': ModuleType('System.Collections'),
               'System.Collections.Generic': generic}
    loaded = {}
    for name, path in (('bainona.transactions', os.path.join(LIB, 'bainona', 'transactions.py')),
                       ('ssn_apply', os.path.join(TOOL, 'ssn_apply.py')),
                       ('ssn_writes', os.path.join(TOOL, 'ssn_writes.py')),
                       ('ssn_delete', os.path.join(TOOL, 'ssn_delete.py')),
                       ('ssn_duplicate', os.path.join(TOOL, 'ssn_duplicate.py'))):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, modules):
            spec.loader.exec_module(module)
        modules[name] = loaded[name] = module
    return loaded


# --------------------------------------------------------------- cell edits
class ApplySafetyTests(unittest.TestCase):
    def setUp(self):
        loaded = load_writers()
        self.apply, self.tx = loaded['ssn_apply'], loaded['bainona.transactions']
        self.doc = Doc()

    def numbers(self):
        return [self.doc.sheets[i].SheetNumber for i in (1, 2)]

    def test_swap_has_one_renumber_transaction_and_no_temporary_number_survives(self):
        report = self.apply.apply_edits(self.doc, [(1, 'number', 'B'), (2, 'number', 'A')])
        self.assertEqual(self.numbers(), ['B', 'A'])
        self.assertEqual(sorted(report['applied']), [(1, 'number'), (2, 'number')])
        self.assertEqual(self.doc.commits.count('Sheet Studio: renumber sheets'), 1)
        self.assertEqual(self.doc.commits.count(self.apply.GROUP_NAME), 1)

    def test_failed_final_number_rolls_back_every_number(self):
        report = self.apply.apply_edits(self.doc, [(1, 'number', 'FAIL'), (2, 'number', 'A')])
        self.assertEqual(self.numbers(), ['A', 'B'])
        self.assertEqual(report['applied'], [])
        self.assertEqual(len(report['failed']), 2)
        self.assertIn('renumber rolled back', report['failed'][0][2])

    def test_number_is_trimmed_and_a_clash_after_trimming_is_refused(self):
        report = self.apply.apply_edits(self.doc, [(1, 'number', '  C  ')])
        self.assertEqual(self.doc.sheets[1].SheetNumber, 'C')
        self.assertEqual(report['applied'], [(1, 'number')])
        report = self.apply.apply_edits(self.doc, [(1, 'number', '  B  ')])
        self.assertEqual(self.doc.sheets[1].SheetNumber, 'C')
        self.assertEqual(report['applied'], [])
        self.assertIn('Duplicate', report['failed'][0][2])

    def test_failing_sheet_rolls_back_its_other_cells_only(self):
        report = self.apply.apply_edits(self.doc, [(1, 'guid:p', 'new'), (1, 'name', 'FAIL'), (2, 'guid:p', 'valid')])
        self.assertEqual(self.doc.sheets[1].params['guid:p'].value, 'old')
        self.assertEqual(self.doc.sheets[2].params['guid:p'].value, 'valid')
        self.assertEqual(report['applied'], [(2, 'guid:p')])
        self.assertEqual(sorted((sid, field) for sid, field, unused in report['failed']),
                         [(1, 'guid:p'), (1, 'name')])

    def test_borrowed_sheet_fails_and_a_swap_does_not_steal_its_number(self):
        self.doc.IsWorkshared, self.doc.owned = True, {2: 'another user'}
        report = self.apply.apply_edits(self.doc, [(1, 'number', 'B'), (2, 'number', 'A'), (1, 'guid:p', 'valid')])
        self.assertEqual(self.numbers(), ['A', 'B'])
        self.assertEqual(report['applied'], [(1, 'guid:p')])
        reasons = dict(((sid, field), reason) for sid, field, reason in report['failed'])
        self.assertIn('borrowed by another user', reasons[(2, 'number')])
        self.assertIn((1, 'number'), reasons)

    def test_read_only_model_changes_nothing(self):
        self.doc.IsReadOnly = True
        report = self.apply.apply_edits(self.doc, [(1, 'guid:p', 'new')])
        self.assertEqual(self.doc.sheets[1].params['guid:p'].value, 'old')
        self.assertIn('read-only', report['failed'][0][2])

    def test_pending_commit_is_raised_and_the_handle_kept(self):
        self.doc.pending = True
        with self.assertRaises(self.tx.CommitFailed) as caught:
            self.apply.apply_edits(self.doc, [(1, 'number', 'C')])
        self.assertEqual(caught.exception.status, 'Pending')
        self.assertTrue(self.apply._unresolved_handles)

    def test_native_rollback_is_not_reported_as_success(self):
        self.doc.commit_failure = True
        report = self.apply.apply_edits(self.doc, [(1, 'number', 'C')])
        self.assertEqual(self.doc.sheets[1].SheetNumber, 'A')
        self.assertEqual(report['applied'], [])
        self.assertIn('did not commit', report['failed'][0][2])
        self.assertIn('1 failed', report['summary'])

    def test_units_pass_through_set_value_string_and_a_refusal_is_an_error(self):
        param = NS(StorageType='Double', SetValueString=mock.Mock(return_value=True), AsDouble=lambda: 0.82)
        self.assertEqual(self.apply._write_parameter(param, '250 mm'), ('double', 0.82))
        param.SetValueString.assert_called_once_with('250 mm')
        param.SetValueString.return_value = False
        with self.assertRaises(ValueError):
            self.apply._write_parameter(param, 'garbage')

    def test_yesno_words_only_for_real_yesno_parameters(self):
        param = NS(StorageType='Integer', yesno=True, Set=mock.Mock(return_value=True))
        self.apply._write_parameter(param, 'No')
        param.Set.assert_called_once_with(0)
        param.yesno = False
        with self.assertRaises(ValueError):
            self.apply._write_parameter(param, 'No')

    def test_blank_number_clears_never_zero(self):
        param = NS(StorageType='Double', ClearValue=mock.Mock(return_value=True), Set=mock.Mock())
        self.assertEqual(self.apply._write_parameter(param, ''), ('cleared', None))
        param.ClearValue.assert_called_once_with()
        param.Set.assert_not_called()
        param.ClearValue.return_value = False
        with self.assertRaises(ValueError):
            self.apply._write_parameter(param, '')


# --------------------------------------------------------------- delete
class DeleteSafetyTests(unittest.TestCase):
    def setUp(self):
        self.delete = load_writers()['ssn_delete']
        self.doc = Doc()
        self.doc.views = {99: View(99), 100: View(100)}
        self.doc.placements = {99: {1}, 100: {1, 2}}
        self.uidoc = NS(Document=self.doc, ActiveView=NS(Id=200), GetOpenUIViews=lambda: [])

    def run_delete(self, sheet_ids, view_ids=()):
        return self.delete.delete(self.uidoc, ('delete', list(sheet_ids), list(view_ids)))

    def test_default_off_keeps_every_view(self):
        report = self.run_delete([1])
        self.assertEqual(report['done'], [1])
        self.assertEqual(set(self.doc.views), {99, 100})
        self.assertTrue(report['summary'].startswith('Deleted 1 sheet'))

    def test_opt_in_deletes_only_approved_unplaced_views_in_the_same_transaction(self):
        report = self.run_delete([1], [99, 100])
        self.assertNotIn(99, self.doc.views)
        self.assertIn(100, self.doc.views)
        self.assertEqual(self.doc.commits.count('Sheet Studio: Delete sheets'), 2)  # transaction + group
        self.assertIn('1 view deleted', report['summary'])
        self.assertIn('on another sheet now', '\n'.join(report['details']))

    def test_sheet_delete_that_takes_a_placed_view_rolls_back_that_sheet_only(self):
        self.doc.sheet_cascade = {1: {99}}
        report = self.run_delete([1, 2])
        self.assertEqual(report['done'], [2])
        self.assertIn(1, self.doc.sheets)
        self.assertIn(99, self.doc.views)
        self.assertIn('placed on it', '\n'.join(report['details']))

    def test_borrowed_sheet_is_skipped_and_keeps_its_view(self):
        self.doc.IsWorkshared, self.doc.owned = True, {1: 'another user'}
        report = self.run_delete([1, 2], [99, 100])
        self.assertEqual(report['done'], [2])
        self.assertEqual(set(self.doc.views), {99, 100})
        self.assertIn('still on a sheet', '\n'.join(report['details']))

    def test_borrowed_placed_view_blocks_its_sheet(self):
        # Stricter than the retired button: the sheet is skipped, not deleted around the view.
        self.doc.IsWorkshared, self.doc.owned = True, {99: 'another user'}
        report = self.run_delete([1], [99])
        self.assertEqual(report['done'], [])
        self.assertIn(1, self.doc.sheets)
        self.assertIn(99, self.doc.views)
        self.assertIn('borrowed by another user', '\n'.join(report['details']))

    def test_unapproved_cascade_rolls_back_the_view_deletion(self):
        self.doc.cascade[99] = {100}
        report = self.run_delete([1], [99])
        self.assertEqual(report['done'], [1])
        self.assertEqual(set(self.doc.views), {99, 100})
        self.assertIn('did not approve', '\n'.join(report['details']))

    def test_approved_dependent_cascade_counts_both_views_once(self):
        self.doc.placements[100] = {1}
        self.doc.cascade[99] = {100}
        report = self.run_delete([1], [99, 100])
        self.assertEqual(self.doc.views, {})
        self.assertIn('2 views deleted', report['summary'])

    def test_failed_commit_rolls_back_sheets_and_views(self):
        self.doc.commit_failure = True
        report = self.run_delete([1], [99])
        self.assertEqual(report['done'], [])
        self.assertEqual(set(self.doc.sheets), {1, 2})
        self.assertEqual(set(self.doc.views), {99, 100})

    def test_active_view_that_cannot_be_left_is_kept(self):
        self.uidoc.ActiveView = NS(Id=99)
        report = self.run_delete([1], [99])
        self.assertEqual(report['done'], [1])
        self.assertIn(99, self.doc.views)
        self.assertIn('it is the active view', '\n'.join(report['details']))


# --------------------------------------------------------------- duplicate: parameter values
class CopyParam:
    IsReadOnly = False
    HasValue = True

    def __init__(self, key, value, storage='String'):
        self.key, self.value, self.StorageType = key, value, storage
        self.Definition = NS(Name=key)

    def AsString(self):
        return self.value

    def AsDouble(self):
        return self.value

    def Set(self, value):
        self.value = value


class DuplicateValueTests(unittest.TestCase):
    """ssn_duplicate._copy_values: by parameter identity, exact internal values, equal ones left alone."""

    def setUp(self):
        self.duplicate = load_writers()['ssn_duplicate']

    def test_values_copy_by_identity_with_the_exact_internal_double(self):
        source = NS(Parameters=[CopyParam('parameter:5', 0.123456789123, 'Double'), CopyParam('number', 'A')])
        target_value, target_number = CopyParam('parameter:5', 0.0, 'Double'), CopyParam('number', 'A*')
        notes = []
        self.duplicate._copy_values(source, NS(Parameters=[target_number, target_value]), notes)
        self.assertEqual(target_value.value, 0.123456789123)
        self.assertEqual(target_number.value, 'A*')  # the copy keeps its own number
        self.assertEqual(notes, [])

    def test_equal_value_is_not_written_and_a_read_only_one_is_named(self):
        same = CopyParam('parameter:6', 'same')
        same.Set = mock.Mock(side_effect=AssertionError('an unchanged value must not be written'))
        locked = CopyParam('parameter:7', 'old')
        locked.IsReadOnly = True
        source = NS(Parameters=[CopyParam('parameter:6', 'same'), CopyParam('parameter:7', 'new')])
        notes = []
        self.duplicate._copy_values(source, NS(Parameters=[same, locked]), notes)
        same.Set.assert_not_called()
        self.assertEqual(locked.value, 'old')
        self.assertEqual(len(notes), 1)
        self.assertIn('parameter:7', notes[0])


# --------------------------------------------------------------- export run
class Progress:
    finished = []

    def __init__(self, *unused):
        self.cancel_requested = False

    def Show(self):
        pass

    def pump(self):
        pass

    def update_progress(self, *unused):
        pass

    def should_cancel(self):
        return False

    def finish(self):
        Progress.finished.append(True)


class ExportFolderTests(unittest.TestCase):
    """Folders are made only for files the run writes, and removed again when empty."""

    def _patch(self, run_export):
        exporter = ModuleType('bainona.sheet_export')
        exporter.run_export = run_export
        exporter.RevitExportAdapter = lambda *a, **k: object()
        progress = ModuleType('ssn_progress')
        progress.ExportProgressWindow = Progress
        Progress.finished = []
        for patcher in (mock.patch.dict(sys.modules, {'bainona.sheet_export': exporter, 'ssn_progress': progress}),
                        mock.patch.object(export_run.RevitWindowLock, '_enable', return_value=False)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _run(self, root, folders):
        payload = {'root': root, 'jobs': [{'format': 'pdf', 'member_ids': [1], 'primary_stem': 'Plan',
                                           'target_folder': folder, 'job_id': 'job{0}'.format(index)}
                                          for index, folder in enumerate(folders)]}
        uiapp = NS(MainWindowHandle=0, Application=NS(Username='test'))
        return export_run.run(uiapp, NS(Title='Test', PathName='Test.rvt'), payload)

    def test_only_the_target_folder_exists_after_a_successful_run(self):
        seen = []

        def run_export(jobs, root, adapter, **kwargs):
            seen.append(os.path.realpath(root))
            self.assertTrue(os.path.isdir(os.path.join(root, 'PDF')))
            with open(os.path.join(root, 'PDF', 'Plan.pdf'), 'w') as stream:
                stream.write('x')
            return {'files': [], 'errors': []}
        self._patch(run_export)
        with tempfile.TemporaryDirectory() as root:
            report = self._run(root, ['PDF'])
            self.assertNotIn('Export stopped', report['summary'])
            self.assertEqual(seen, [os.path.realpath(root)])
            self.assertEqual(os.listdir(root), ['PDF'])
            self.assertEqual(os.listdir(os.path.join(root, 'PDF')), ['Plan.pdf'])
        self.assertEqual(Progress.finished, [True])

    def test_failed_or_cancelled_run_removes_created_folders_but_keeps_existing_ones(self):
        def failing(jobs, root, adapter, **kwargs):
            self.assertTrue(os.path.isdir(os.path.join(root, 'Keep', 'New', 'Deep')))
            raise RuntimeError('adapter blew up')

        def cancelled(jobs, root, adapter, **kwargs):
            return {'files': [], 'errors': ['cancelled']}
        for runner, stopped in ((failing, True), (cancelled, False)):
            self._patch(runner)
            with tempfile.TemporaryDirectory() as root:
                os.mkdir(os.path.join(root, 'Keep'))
                os.mkdir(os.path.join(root, 'Untouched'))
                summary = self._run(root, ['Keep/New/Deep'])['summary']
                self.assertEqual('Export stopped: adapter blew up' in summary, stopped, summary)
                self.assertEqual(sorted(os.listdir(root)), ['Keep', 'Untouched'])
                self.assertEqual(os.listdir(os.path.join(root, 'Keep')), [])
                self.assertEqual(Progress.finished, [True])

    def test_root_made_by_this_run_is_removed_when_nothing_was_written(self):
        self._patch(lambda *a, **k: {'files': [], 'errors': []})
        with tempfile.TemporaryDirectory() as parent:
            self._run(os.path.join(parent, 'Issue', 'Out'), ['PDF'])
            self.assertEqual(os.listdir(parent), [])
            self.assertEqual(Progress.finished, [True])

    def test_cleanup_problem_never_hides_the_result_or_skips_finish(self):
        self._patch(lambda *a, **k: {'files': [], 'errors': []})
        with tempfile.TemporaryDirectory() as root, \
                mock.patch('bainona.folder_tree.remove_empty_folders', side_effect=RuntimeError('boom')):
            report = self._run(root, ['PDF'])
        self.assertNotIn('Export stopped', report['summary'])
        self.assertIn('boom', '\n'.join(report['details']))
        self.assertEqual(Progress.finished, [True])

    def test_escaping_target_folder_creates_nothing_and_stops_the_batch(self):
        called = []
        self._patch(lambda *a, **k: called.append(1) or {'files': [], 'errors': []})
        with tempfile.TemporaryDirectory() as root:
            report = self._run(root, ['PDF', '../outside'])
            self.assertIn('Export stopped:', report['summary'])
            self.assertEqual(os.listdir(root), [])
            self.assertEqual(called, [])
            self.assertEqual(Progress.finished, [True])


# --------------------------------------------------------------- CSV, progress text, view list
class ExportTextTests(unittest.TestCase):
    def test_unicode_csv_quotes_commas_and_newline(self):
        record = {'relative_path': u'02 PDF/مخطط, "الأول".pdf', 'state': 'failed',
                  'size_bytes': None, 'duration_s': 3.25, 'reason': u'السطر الأول\nالسطر الثاني'}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, '_bainona', 'export.csv')
            self.assertEqual(export_run._write_csv(path, {'files': [record]}), [])
            with open(path, 'rb') as stream:
                content = stream.read()
            self.assertTrue(content.startswith(b'\xef\xbb\xbf'))
            self.assertEqual(content.count(b'\xef\xbb\xbf'), 1)
            with open(path, encoding='utf-8-sig', newline='') as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(rows[0]['file'], record['relative_path'])
            self.assertEqual(rows[0]['reason'], record['reason'])
            self.assertEqual(rows[0]['seconds'], '3.25')

    def test_csv_has_one_bom_even_when_every_write_adds_one(self):
        # IronPython's utf-8-sig writer puts a BOM before EVERY write() call.
        real_open = io.open

        def iron_open(path, mode, encoding=None, **kwargs):
            stream = real_open(path, mode, encoding='utf-8', **kwargs)
            if encoding != 'utf-8-sig':
                return stream

            class SigWriter:
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    stream.close()

                def write(self, value):
                    return stream.write(u'﻿' + value)
            return SigWriter()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'export.csv')
            with mock.patch.object(io, 'open', side_effect=iron_open):
                export_run._write_csv(path, {'files': [{'relative_path': 'one.pdf'}, {'relative_path': 'two.pdf'}]})
            with open(path, 'rb') as stream:
                data = stream.read()
            self.assertTrue(data.startswith(b'\xef\xbb\xbf'))
            self.assertEqual(data.count(b'\xef\xbb\xbf'), 1)

    def test_progress_size_and_duration_text(self):
        path = os.path.join(TOOL, 'ssn_progress.py')
        with open(path, encoding='utf-8') as stream:
            tree = ast.parse(stream.read(), path)
        helper = ast.Module(body=[node for node in tree.body if isinstance(node, ast.FunctionDef)
                                  and node.name == '_size_time'], type_ignores=[])
        scope = {}
        exec(compile(helper, path, 'exec'), scope)
        self.assertEqual(scope['_size_time'](655 * 1024, 5), u'655 KB · 5.0 s')
        self.assertEqual(scope['_size_time'](None, 0), '0.0 s')

    def test_view_list_leaves_out_sheets_templates_unprintable_and_schedule_views(self):
        class ExportView:
            IsTitleblockRevisionSchedule = False

            def __init__(self, vid, name, view_type='FloorPlan', template=False, printable=True):
                self.Id, self.UniqueId, self.Name = vid, 'uid-' + str(vid), name
                self.ViewType, self.IsTemplate, self.CanBePrinted = view_type, template, printable

            def GetType(self):
                return NS(Name=type(self).__name__)

        class ExportSheet(ExportView):
            pass

        class ExportSchedule(ExportView):
            pass

        class SheetSet:
            pass

        revision_table = ExportSchedule(9, 'Revisions', 'Schedule')
        revision_table.IsTitleblockRevisionSchedule = True
        views = [ExportView(1, u'مخطط'), ExportView(2, 'Not printable', printable=False),
                 ExportView(3, 'Template', template=True), ExportSheet(4, 'A-101'),
                 ExportSchedule(5, 'Room schedule', 'Schedule'), ExportView(6, 'Panel', 'PanelSchedule'),
                 ExportView(7, 'Columns', 'ColumnSchedule'), ExportSchedule(8, 'Panel B', 'PanelSchedule'),
                 revision_table]
        sets = [NS(Name='Tender', Views=[views[0]])]

        class ViewCollector:
            def __init__(self, doc):
                pass

            def OfClass(self, cls):
                return sets if cls is SheetSet else [view for view in views if isinstance(view, cls)]

        db = NS(View=ExportView, ViewSheet=ExportSheet, ViewSchedule=ExportSchedule, ViewSheetSet=SheetSet,
                FilteredElementCollector=ViewCollector)
        revit = ModuleType('Autodesk.Revit')
        revit.DB = db
        ids = ModuleType('bainona.ids')
        ids.id_int = int
        spec = importlib.util.spec_from_file_location('ssn_export_data_fixture', os.path.join(TOOL, 'ssn_export_data.py'))
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {'clr': ModuleType('clr'), 'Autodesk': ModuleType('Autodesk'),
                                           'Autodesk.Revit': revit, 'Autodesk.Revit.DB': db, 'bainona.ids': ids}):
            spec.loader.exec_module(module)
        rows = dict((row['id'], row) for row in module.collect_views(object()))
        self.assertEqual(sorted(rows), [1, 5])
        self.assertEqual(rows[1]['name'], u'مخطط')
        self.assertEqual(rows[1]['sets'], ['Tender'])
        self.assertTrue(rows[5]['is_schedule'])


if __name__ == '__main__':
    unittest.main()
