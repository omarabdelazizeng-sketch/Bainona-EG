#!/usr/bin/env python3
"""Offline failure-path fixtures, not proof of Revit/CLR behavior."""
import copy
import importlib.util
import os
import sys
import unittest
from types import ModuleType, SimpleNamespace as NS
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))
PATH = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel', 'col1.stack',
                    'Sheet Studio.pushbutton', 'ss_actions.py')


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
    IsValidObject = True
    GroupId = -1
    IsPlaceholder = False

    def __init__(self, sid, number):
        self.Id, self.UniqueId = sid, 'uid' + str(sid)
        self.params = {'builtin:-1': Param(number), 'builtin:-2': Param('Name'),
                       'guid:p': Param('old')}

    @property
    def SheetNumber(self):
        return self.params['builtin:-1'].value

    @SheetNumber.setter
    def SheetNumber(self, value):
        if value == 'FAIL':
            raise ValueError('number setter failed')
        self.params['builtin:-1'].value = value

    @property
    def Name(self):
        return self.params['builtin:-2'].value

    @Name.setter
    def Name(self, value):
        self.params['builtin:-2'].Set(value)

    def get_Parameter(self, key):
        return self.params.get(key)


class Doc:
    IsReadOnly = False
    IsWorkshared = False

    def __init__(self):
        self.sheets = {1: Sheet(1, 'A'), 2: Sheet(2, 'B')}
        self.pending = False
        self.commit_failure = False
        self.commits = []

    def GetElement(self, sid):
        return self.sheets.get(sid)

    def Regenerate(self):
        pass

    def snapshot(self):
        return {sid: {key: p.value for key, p in sheet.params.items()}
                for sid, sheet in self.sheets.items()}

    def restore(self, state):
        for sid in set(self.sheets) - set(state):
            del self.sheets[sid]
        for sid, params in state.items():
            if sid not in self.sheets:
                self.sheets[sid] = Sheet(sid, '')
            for key, value in params.items():
                self.sheets[sid].params[key].value = value


class Tx:
    def __init__(self, doc, name='Subtransaction'):
        self.doc, self.name, self.state = doc, name, 'Uninitialized'

    def Start(self):
        self.original = copy.deepcopy(self.doc.snapshot())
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
        return NS(SetFailuresPreprocessor=lambda value: None,
                  SetClearAfterRollback=lambda value: None,
                  SetForcedModalHandling=lambda value: None)

    def SetFailureHandlingOptions(self, options):
        pass


def load_actions():
    statuses = NS(**{s: s for s in ('Uninitialized', 'Started', 'Committed', 'RolledBack', 'Pending')})
    db = NS(TransactionStatus=statuses, Transaction=Tx, SubTransaction=Tx, TransactionGroup=Tx,
            IFailuresPreprocessor=object, ViewSheet=Sheet,
            BuiltInParameter=NS(),
            StorageType=NS(String='String', Integer='Integer', Double='Double', ElementId='ElementId'),
            CheckoutStatus=NS(OwnedByOtherUser='other'))
    revit = ModuleType('Autodesk.Revit')
    revit.DB = db
    ids = ModuleType('bainona.ids')
    ids.id_int = ids.make_id = lambda value: value
    data = ModuleType('bainona.sheet_data')
    data._parameter_readers = lambda doc, keys: {key: key for key in keys}
    data._parameter_key = lambda param: param.key
    data.edit_keys = lambda: {'number': 'builtin:-1', 'name': 'builtin:-2', 'title_block': 'title_block_type'}
    data.is_yesno = lambda param: getattr(param, 'yesno', False)
    data._name = lambda sheet: sheet.Name
    data.collect_sheet_rows = lambda doc: [
        {'id': sid, 'number': s.SheetNumber, 'name': s.Name, 'collection_id': -1, 'params': {}}
        for sid, s in doc.sheets.items()]
    csv = ModuleType('bec_sheet_csv')
    csv.param_value_string = lambda param: param.value
    modules = {'Autodesk': ModuleType('Autodesk'), 'Autodesk.Revit': revit,
               'Autodesk.Revit.DB': db, 'bainona.ids': ids, 'bainona.sheet_data': data,
               'bec_sheet_csv': csv, 'bec_sheet_engine': ModuleType('bec_sheet_engine')}
    # Load the REAL transaction wrappers against fake Revit status values.
    tx_spec = importlib.util.spec_from_file_location('actions_test_transactions',
        os.path.join(ROOT, 'Bainona-EG.extension', 'lib', 'bainona', 'transactions.py'))
    tx_module = importlib.util.module_from_spec(tx_spec)
    with mock.patch.dict(sys.modules, modules):
        tx_spec.loader.exec_module(tx_module)
    modules['bainona.transactions'] = tx_module
    spec = importlib.util.spec_from_file_location('sheet_studio_actions_fixture', PATH)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    module._blocks = lambda doc, sheet: []
    return module


def edit(sid, key, value, original):
    return {'id': sid, 'unique_id': 'uid'+str(sid), 'key': key,
            'value': value, 'original': original}


class ApplySafetyTests(unittest.TestCase):
    def setUp(self):
        self.actions = load_actions()
        self.doc = Doc()

    def test_swap_has_one_renumber_transaction_and_no_temporary_number_survives(self):
        result = self.actions.apply_edits(self.doc, [edit(1, 'builtin:-1', 'B', 'A'),
                                                      edit(2, 'builtin:-1', 'A', 'B')])
        self.assertEqual([self.doc.sheets[i].SheetNumber for i in (1, 2)], ['B', 'A'])
        self.assertEqual(len(result['applied_edits']), 2)
        self.assertEqual(self.doc.commits.count('Sheet Studio: Renumber sheets'), 1)

    def test_failed_final_number_rolls_back_all_temporary_numbers(self):
        result = self.actions.apply_edits(self.doc, [edit(1, 'builtin:-1', 'FAIL', 'A'),
                                                      edit(2, 'builtin:-1', 'A', 'B')])
        self.assertEqual([self.doc.sheets[i].SheetNumber for i in (1, 2)], ['A', 'B'])
        self.assertEqual(result['applied_edits'], [])
        self.assertFalse(result['unresolved'])

    def test_number_trim_matches_validation_but_existing_numbers_stay_raw(self):
        result = self.actions.apply_edits(self.doc, [edit(1, 'builtin:-1', '  C  ', 'A')])
        self.assertEqual(self.doc.sheets[1].SheetNumber, 'C')
        self.assertEqual(len(result['applied_edits']), 1)
        result = self.actions.apply_edits(self.doc, [edit(1, 'builtin:-1', '  B  ', 'C')])
        self.assertEqual(self.doc.sheets[1].SheetNumber, 'C')
        self.assertEqual(result['applied_edits'], [])

    def test_failed_transaction_configuration_rolls_back_started_transaction(self):
        started = []

        class BrokenOptions(Tx):
            def Start(self):
                started.append(self)
                return super().Start()

            def GetFailureHandlingOptions(self):
                raise ValueError('failure options unavailable')

        with mock.patch.object(self.actions.DB, 'Transaction', BrokenOptions):
            with self.assertRaises(ValueError):
                self.actions._start(self.doc, 'test', [])
        self.assertEqual(started[0].GetStatus(), 'RolledBack')

    def test_failing_sheet_rolls_back_its_other_cells_only(self):
        result = self.actions.apply_edits(self.doc, [edit(1, 'guid:p', 'new', 'old'),
            edit(1, 'builtin:-2', 'FAIL', 'Name'), edit(2, 'guid:p', 'valid', 'old')])
        self.assertEqual(self.doc.sheets[1].params['guid:p'].value, 'old')
        self.assertEqual(self.doc.sheets[2].params['guid:p'].value, 'valid')
        self.assertEqual(result['applied_edits'], [{'id': 2, 'key': 'guid:p'}])

    def test_owned_row_skipped_and_swap_does_not_steal_its_number(self):
        self.actions._editable = lambda doc, elements: 'owned by Ahmed' if elements[0].Id == 2 else ''
        result = self.actions.apply_edits(self.doc, [edit(1, 'builtin:-1', 'B', 'A'),
            edit(2, 'builtin:-1', 'A', 'B'), edit(1, 'guid:p', 'valid', 'old')])
        self.assertEqual([self.doc.sheets[i].SheetNumber for i in (1, 2)], ['A', 'B'])
        self.assertEqual(result['applied_edits'], [{'id': 1, 'key': 'guid:p'}])
        self.assertIn('owned by Ahmed', result['skipped'][2])

    def test_stale_value_never_overwritten(self):
        result = self.actions.apply_edits(self.doc, [edit(1, 'guid:p', 'new', 'stale')])
        self.assertEqual(self.doc.sheets[1].params['guid:p'].value, 'old')
        self.assertEqual(result['applied_edits'], [])
        self.assertIn('stale edit', result['skipped'][1])

    def test_pending_is_unresolved_not_claimed_rolled_back(self):
        self.doc.pending = True
        result = self.actions.apply_edits(self.doc, [edit(1, 'builtin:-1', 'C', 'A')])
        self.assertTrue(result['unresolved'])
        self.assertIn('unconfirmed', result['summary'])
        self.assertEqual(result['applied_edits'], [])
        self.assertNotIn('Operation rolled back', result['summary'])

    def test_native_rollback_does_not_report_success(self):
        self.doc.commit_failure = True
        result = self.actions.apply_edits(self.doc, [edit(1, 'builtin:-1', 'C', 'A')])
        self.assertFalse(result['unresolved'])
        self.assertEqual(self.doc.sheets[1].SheetNumber, 'A')
        self.assertEqual(result['applied_edits'], [])

    def test_units_pass_through_set_value_string(self):
        param = NS(StorageType='Double', SetValueString=mock.Mock(return_value=True))
        self.actions._write_param(param, '250 mm')
        param.SetValueString.assert_called_once_with('250 mm')

    def test_yesno_only_real_yesno_specs_accept_words(self):
        param = NS(StorageType='Integer', yesno=True, Set=mock.Mock(return_value=True))
        self.actions._write_param(param, 'No')
        param.Set.assert_called_once_with(0)
        param.yesno = False
        with self.assertRaises(ValueError):
            self.actions._write_param(param, 'No')

    def test_blank_numeric_attempts_clear_never_zero_or_silent_skip(self):
        param = NS(StorageType='Double', ClearValue=mock.Mock(return_value=True), Set=mock.Mock())
        self.actions._write_param(param, '')
        param.ClearValue.assert_called_once_with()
        param.Set.assert_not_called()
        param.ClearValue.return_value = False
        with self.assertRaises(ValueError):
            self.actions._write_param(param, '')

    def test_family_local_parameter_copy_uses_identity_and_exact_internal_double(self):
        class Numeric(Param):
            StorageType = 'Double'

            def AsDouble(self):
                return self.value

        source_param, target_param = Numeric(0.123456789123), Numeric(0)
        source_param.key = target_param.key = 'parameter:5'
        source_number, target_number = Param('A'), Param('A*')
        source_number.key = target_number.key = 'builtin:-1'
        src_block = NS(Id=11, Parameters=[source_param, source_number])
        dst_block = NS(Id=12, Parameters=[target_param, target_number])
        self.actions._blocks = lambda doc, sheet: [src_block if sheet.Id == 1 else dst_block]
        expected = self.actions._copy_tb_params(self.doc, self.doc.sheets[1], self.doc.sheets[2])
        self.assertEqual(target_param.value, source_param.value)
        self.assertEqual(target_number.value, 'A*')
        self.assertEqual(expected, [(12, 'parameter:5', source_param.value)])
        with mock.patch.object(self.doc, 'GetElement', return_value=dst_block):
            self.actions._verify_tb_copy(self.doc, expected)
            target_param.value = 0.12
            with self.assertRaises(ValueError):
                self.actions._verify_tb_copy(self.doc, expected)

    def test_equal_titleblock_parameter_is_verified_without_calling_set(self):
        source_param, target_param = Param('same'), Param('same')
        source_param.key = target_param.key = 'parameter:5'
        target_param.Set = mock.Mock(side_effect=AssertionError('unchanged value must not be written'))
        src_block = NS(Id=11, Parameters=[source_param])
        dst_block = NS(Id=12, Parameters=[target_param])
        self.actions._blocks = lambda doc, sheet: [src_block if sheet.Id == 1 else dst_block]
        expected = self.actions._copy_tb_params(self.doc, self.doc.sheets[1], self.doc.sheets[2])
        self.assertEqual(expected, [(12, 'parameter:5', 'same')])
        target_param.Set.assert_not_called()

    def test_refused_unit_string_only_succeeds_when_parser_proves_same_raw_value(self):
        param = NS(StorageType='Double', SetValueString=mock.Mock(return_value=False))
        self.actions._double_text_matches = mock.Mock(return_value=True)
        self.actions._write_param(param, '0.25 m', self.doc)
        self.actions._double_text_matches.assert_called_once_with(self.doc, param, '0.25 m')
        self.actions._double_text_matches.return_value = False
        with self.assertRaises(ValueError):
            self.actions._write_param(param, 'garbage', self.doc)

    def test_delete_cascade_into_view_rolls_back_row_and_other_sheet_commits(self):
        class DeleteDoc(Doc):
            def __init__(self):
                super().__init__()
                self.views = {99}

            def snapshot(self):
                return {'sheets': super().snapshot(), 'views': set(self.views)}

            def restore(self, state):
                super().restore(state['sheets'])
                self.views = set(state['views'])

            def GetElement(self, eid):
                if eid == 99:
                    return NS(Id=99) if eid in self.views else None
                return super().GetElement(eid)

            def Delete(self, sid):
                del self.sheets[sid]
                if sid == 1:
                    self.views.remove(99)
                    return [1, 99]
                return [sid]

        doc = DeleteDoc()
        self.actions._switch_active = lambda uidoc, ids: ''
        self.actions._delete_touched = lambda doc, sheet: [sheet]
        self.actions._placed_definitions = lambda doc, sheet: {99}
        uidoc = NS(Document=doc, ActiveView=NS(Id=100))
        result = self.actions.delete_sheets(uidoc, [1, 2])
        self.assertEqual(result['deleted_ids'], [2])
        self.assertIn(1, doc.sheets)
        self.assertNotIn(2, doc.sheets)
        self.assertIn(99, doc.views)
        self.assertIn('view/schedule definition', result['skipped'][1])

    def test_unexpected_rollback_state_is_unresolved(self):
        tx = NS(GetStatus=lambda: 'Error')
        with self.assertRaises(self.actions.UnresolvedTransaction):
            self.actions._rollback(tx)


class DeleteViewsTests(unittest.TestCase):
    """Real backend flow with transactional fake placements; no native API claim."""
    def setUp(self):
        self.actions = load_actions()

        class View:
            IsTemplate = False
            def __init__(self, vid):
                self.Id, self.Name = vid, 'View ' + str(vid)

        class DeleteDoc(Doc):
            def __init__(self):
                super().__init__()
                self.views = {99: View(99), 100: View(100)}
                self.placements = {99: {1}, 100: {1, 2}}
                self.cascade = {}

            def snapshot(self):
                return (super().snapshot(), copy.deepcopy(self.views), copy.deepcopy(self.placements))

            def restore(self, state):
                super().restore(state[0])
                self.views, self.placements = copy.deepcopy(state[1:])

            def GetElement(self, eid):
                return self.views.get(eid) or super().GetElement(eid)

            def Delete(self, eid):
                if eid in self.sheets:
                    del self.sheets[eid]
                    for sheet_ids in self.placements.values():
                        sheet_ids.discard(eid)
                    return [eid]
                removed = {eid} | self.cascade.get(eid, set())
                for vid in removed:
                    self.views.pop(vid, None)
                    self.placements.pop(vid, None)
                return list(removed)

        self.doc = DeleteDoc()
        actions = self.actions
        actions.DB.View = View
        class Collector:
            def __init__(self, doc, owner=None):
                self.doc, self.owner = doc, owner
            def OfClass(self, cls):
                if cls is View:
                    return list(self.doc.views.values()) + list(self.doc.sheets.values())
                return []
            def WhereElementIsNotElementType(self):
                return []
        actions.DB.FilteredElementCollector = Collector
        actions._view_is_placed = lambda doc, vid: bool(doc.placements.get(vid))
        actions._switch_active = lambda uidoc, ids: ''
        actions._delete_touched = lambda doc, sheet: [sheet]
        actions._editable = lambda doc, elements: ''
        actions._placed_definitions = lambda doc, sheet: {
            vid for vid, placements in doc.placements.items() if sheet.Id in placements}
        actions.collect_sheet_rows = lambda doc: [
            {'id': sid, 'placed_contents': [{'id': vid, 'label': view.Name,
                'sheet_ids': sorted(doc.placements[vid])} for vid, view in doc.views.items()
                if sid in doc.placements.get(vid, set())]} for sid in doc.sheets]
        self.uidoc = NS(Document=self.doc, ActiveView=NS(Id=200))

    def test_default_off_preserves_every_definition(self):
        result = self.actions.delete_sheets(self.uidoc, [1])
        self.assertEqual(result['deleted_ids'], [1])
        self.assertEqual(result['deleted_view_ids'], [])
        self.assertEqual(set(self.doc.views), {99, 100})
        self.assertTrue(result['summary'].startswith('1 sheet deleted'))

    def test_opt_in_deletes_only_approved_unplaced_views_in_same_transaction(self):
        result = self.actions.delete_sheets(self.uidoc, [1], [99, 100])
        self.assertEqual(result['deleted_view_ids'], [99])
        self.assertIn(100, self.doc.views)
        self.assertEqual(self.doc.commits.count('Sheet Studio: Delete sheets'), 2)  # tx + group
        self.assertIn('1 view deleted', result['summary'])

    def test_skipped_sheet_keeps_its_view(self):
        self.actions._editable = lambda doc, elements: 'owned by Ahmed' if elements[0].Id == 1 else ''
        result = self.actions.delete_sheets(self.uidoc, [1, 2], [99, 100])
        self.assertEqual(result['deleted_ids'], [2])
        self.assertEqual(result['deleted_view_ids'], [])
        self.assertEqual(set(self.doc.views), {99, 100})

    def test_owned_view_is_kept_while_sheet_is_deleted(self):
        self.actions._editable = lambda doc, elements: 'owned by Ahmed' if elements[0].Id == 99 else ''
        result = self.actions.delete_sheets(self.uidoc, [1], [99])
        self.assertEqual(result['deleted_ids'], [1])
        self.assertEqual(result['deleted_view_ids'], [])
        self.assertIn('owned by Ahmed', '\n'.join(result['details']))

    def test_unapproved_cascade_rolls_back_view_deletion(self):
        self.doc.cascade[99] = {100}
        result = self.actions.delete_sheets(self.uidoc, [1], [99])
        self.assertEqual(result['deleted_ids'], [1])
        self.assertEqual(result['deleted_view_ids'], [])
        self.assertEqual(set(self.doc.views), {99, 100})
        self.assertIn('unapproved', '\n'.join(result['details']))

    def test_approved_dependent_cascade_counts_both_views_once(self):
        self.doc.placements[100] = {1}
        self.doc.cascade[99] = {100}
        result = self.actions.delete_sheets(self.uidoc, [1], [99, 100])
        self.assertEqual(result['deleted_view_ids'], [99, 100])
        self.assertEqual(self.doc.views, {})

    def test_outer_failure_rolls_back_sheets_and_views(self):
        self.doc.commit_failure = True
        result = self.actions.delete_sheets(self.uidoc, [1], [99])
        self.assertEqual(result['deleted_ids'], [])
        self.assertEqual(result['deleted_view_ids'], [])
        self.assertEqual(set(self.doc.sheets), {1, 2})
        self.assertEqual(set(self.doc.views), {99, 100})

    def test_failed_active_view_switch_preserves_active_definition(self):
        self.uidoc.ActiveView = NS(Id=99)
        self.actions._switch_active = lambda uidoc, ids: 'no safe view'
        result = self.actions.delete_sheets(self.uidoc, [1], [99])
        self.assertEqual(result['deleted_view_ids'], [])
        self.assertIn(99, self.doc.views)


if __name__ == '__main__':
    unittest.main()
