#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P3 acceptance fakes: labels, row permissions, type-first writes and Excel.

Existing suites/fakes are reused without editing them. Transactions here also
restore element identity/type, so replacement and rollback tests are meaningful.
"""
import copy
import ast
import os
import sys
import tempfile
import subprocess
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET
import zipfile
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_data_link_write as w
import test_data_link_xlsx as x
from Autodesk.Revit import DB
from bainona import data_link_logic as logic
from bainona import data_link_collect as collect
from bainona import data_link_values as values
from bainona import data_link_write as writer
from bainona import data_link_xlsx as excel

f, TS, TYPE = w.f, w.TS, logic.TYPE_COLUMN


class TypeElement(f.Element):
    IsValidObject = True

    def GetValidTypes(self):
        return [f.ElementId(tid) for tid in self.valid]

    def GetTypeId(self):
        if not self.IsValidObject:
            raise AssertionError('Old wrapper used after replacement')
        return self.type_id

    def ChangeTypeId(self, tid):
        doc, desired = self.doc, f.ids.id_int(tid)
        eid = f.ids.id_int(self.Id)
        doc.operations.append(('type', eid, desired, doc.transactions[-1].name))
        if desired not in self.valid:
            raise ValueError('Invalid type')
        doc.dirty.add(eid)
        self.type_id = tid
        if doc.disappear:
            self._params = []
        if doc.type_mismatch:
            self.type_id = f.ElementId(101)
        if doc.replace:
            fresh = TypeElement(eid + 1000, self.Category, desired, self._params)
            fresh.doc, fresh.valid, fresh.GroupId = doc, self.valid, f.ElementId(-1)
            self.IsValidObject = False
            del doc.elements[eid]
            doc.elements[eid + 1000] = fresh
            for param in fresh._params:
                param.eid = eid + 1000
            return fresh.Id
        return f.ElementId(-1)


class TypeParameter(w.Parameter):
    def Set(self, value):
        self.doc.operations.append(('parameter', self.eid, value, self.doc.transactions[-1].name))
        return super(TypeParameter, self).Set(value)


class TypeDocument(w.Document):
    def __init__(self, elements):
        super(TypeDocument, self).__init__(elements)
        self.operations = []
        self.replace = self.disappear = self.type_mismatch = False
        for element in elements:
            if isinstance(element, TypeElement):
                element.doc = self


class TypeState(object):
    def Start(self):
        self.before_elements = dict(self.doc.elements)
        self.before_types = [(e, e.type_id, list(e._params), getattr(e, 'IsValidObject', True))
                             for e in self.doc.elements.values()]
        self.before_param_ids = [(p, p.eid) for e in self.doc.elements.values() for p in e._params]
        return super(TypeState, self).Start()

    def RollBack(self):
        result = super(TypeState, self).RollBack()
        self.doc.elements = dict(self.before_elements)
        for element, tid, params, valid in self.before_types:
            element.type_id, element._params, element.IsValidObject = tid, params, valid
        for param, eid in self.before_param_ids:
            param.eid = eid
        return result


class TypeTx(TypeState, w.Tx):
    pass


class TypeSub(TypeState, w.SubTx):
    pass


class TypeGroup(TypeState, w.Group):
    pass


class LabelTests(unittest.TestCase):
    def test_natural_order_arabic_leading_zeros_dedupe_and_collision(self):
        records = [('باب', 'D10', '21474836550'), ('باب', 'D2', '22'),
                   ('باب', 'D02', '21'), ('باب', 'D2', '23'),
                   ('باب', 'D2 [22]', '24'), ('باب', 'D2', '22')]
        choices, names = logic.type_choices(records)
        self.assertEqual(len(choices), 5)
        self.assertEqual(len(set(label for label, tid in choices)), 5)
        self.assertEqual(choices[0], ('باب : D02', '21'))
        self.assertEqual(choices[-1][1], '21474836550')
        cell = dict(catalogue=choices, type_names=names, valid_type_ids=['22'])
        label = next(label for label, tid in choices if tid == '22')
        self.assertEqual(logic.parse_type_label(label, cell), ('22', False, ''))
        self.assertEqual(logic.parse_type_label('باب : D2', cell)[2], 'ambiguous type name')
        self.assertIn('not valid', logic.parse_type_label('باب : D10', cell)[2])
        self.assertIn('Unknown', logic.parse_type_label(label.lower(), cell)[2])
        self.assertIn('Unknown', logic.parse_type_label('', cell)[2])

    def test_write_plan_is_stable_and_type_first_even_when_input_is_parameter_first(self):
        a = dict(unique_id='a', column_id='guid:width|type')
        b = dict(unique_id='b', column_id=TYPE)
        c = dict(unique_id='a', column_id=TYPE)
        d = dict(unique_id='b', column_id='builtin:1|instance')
        self.assertEqual(logic.write_plan([a,b,c,d]), ([b,c], [a,d]))


class TypeWriteTests(unittest.TestCase):
    def setUp(self):
        w.WriterTests.setUp(self)
        self.tx_patch = patch.multiple(DB, Transaction=TypeTx, SubTransaction=TypeSub, TransactionGroup=TypeGroup)
        self.tx_patch.start()
        self.addCleanup(self.tx_patch.stop)

    def build(self, with_parameter=True, type_parameter=False, count=1):
        params = lambda raw: [TypeParameter(-100, 'Width' if type_parameter else 'Comments',
                                          'String', raw)] if with_parameter else []
        first = f.ElementType(101, self.walls, params=params('old') if type_parameter else [], name='D2', family='باب')
        second = f.ElementType(102, self.walls, params=params('new type default') if type_parameter else [], name='D10', family='باب')
        elements = [TypeElement(i+1, self.walls, 101, [] if type_parameter else params('old')) for i in range(count)]
        for element in elements:
            element.valid = [101, 102]
        doc = TypeDocument(elements + [first, second])
        specs = logic.with_type_spec(collect.discover_parameters(doc, [e.Id for e in elements], 'instances'))
        rows = collect.read_rows(doc, [e.Id for e in elements], specs, 'instances')
        model = values.StagedEdits(rows, specs)
        for row in rows:
            if with_parameter:
                model.stage(row['unique_id'], 'builtin:-100|' + ('type' if type_parameter else 'instance'), 'edited')
            model.stage(row['unique_id'], TYPE, 'باب : D10')
        return doc, specs, rows, model

    def test_collector_per_element_valid_types_and_readonly_reasons(self):
        doc, specs, rows, model = self.build(count=5)
        doc.elements[1].valid = []
        doc.elements[2].GroupId = f.ElementId(88)
        doc.owned = {3}
        doc.elements[4].valid = [101]
        rows = collect.read_rows(doc, [f.ElementId(i) for i in range(1,6)], specs, 'instances')
        self.assertIn('No valid', rows[0]['cells'][TYPE]['reason'])
        self.assertIn('Group', rows[1]['cells'][TYPE]['reason'])
        self.assertIn('Owned', rows[2]['cells'][TYPE]['reason'])
        self.assertEqual(rows[3]['cells'][TYPE]['choices'], [('باب : D2','101')])
        types = collect.read_rows(doc, [f.ElementId(101)], specs, 'types')
        self.assertIn('Types-mode', types[0]['cells'][TYPE]['reason'])
        doc.IsLinked = True
        self.assertIn('Linked', collect.read_rows(doc, [f.ElementId(5)], specs, 'instances')[0]['cells'][TYPE]['reason'])

    def test_staging_clear_and_effective_new_type_conflicts(self):
        doc, specs, rows, model = self.build(count=2, type_parameter=True)
        self.assertEqual(len(model.edits), 4)
        self.assertEqual(model.edits[('uid-1',TYPE)]['value'], '102')
        model.clear()
        self.assertFalse(model.edits)
        self.assertEqual(rows[0]['cells'][TYPE]['display'], 'باب : D2')
        # Same old type, two different new types: no shared-target conflict.
        model.stage('uid-1', TYPE, 'باب : D10')
        model.stage('uid-1', 'builtin:-100|type', 'one')
        model.stage('uid-2', 'builtin:-100|type', 'two')
        self.assertFalse(model.problems)
        model.stage('uid-2', TYPE, 'باب : D10')
        self.assertEqual(len(model.problems), 2)

    def test_type_before_instance_and_type_parameter_in_separate_transactions(self):
        for type_param in (False, True):
            with self.subTest(type_parameter=type_param):
                doc, specs, rows, model = self.build(type_parameter=type_param)
                report = writer.apply(doc, model.payload(), specs, None)
                self.assertEqual(report['counts']['committed'], 2, report)
                self.assertEqual([op[0] for op in doc.operations], ['type','parameter'])
                self.assertTrue(doc.operations[0][3].startswith('Data Link: Change type'))
                self.assertNotEqual(doc.operations[0][3], doc.operations[1][3])
                if type_param:
                    self.assertEqual(doc.elements[101]._params[0].value, 'old')
                    self.assertEqual(doc.elements[102]._params[0].value, 'edited')
                cell = next(c for c in report['cells'] if c['column_id'] == TYPE)
                self.assertIn('باب : D2 -> باب : D10; replaced no', cell['reason'])

    def test_replacement_re_resolves_before_parameter_and_reports_new_identity(self):
        doc, specs, rows, model = self.build()
        doc.replace = True
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertEqual(report['counts']['committed'], 2, report)
        self.assertEqual(report['replacements'], {'uid-1':'uid-1001'})
        self.assertEqual(doc.sets, [(1001,'edited')])
        cell = next(c for c in report['cells'] if c['column_id'] == TYPE)
        self.assertTrue(cell['replaced'])
        self.assertIn('element 1 -> 1001; row re-resolved to uid-1001',cell['reason'])

    def test_width_quantity_is_parsed_after_type_change_on_the_new_type(self):
        doc, unused, unused_rows, unused_model = self.build(type_parameter=True)
        for tid, number in ((101,0.2),(102,0.4)):
            param = doc.elements[tid]._params[0]
            param.StorageType, param.value, param.display = 'Double',number,str(number*1000)+' mm'
            param.Definition.data_type = f.ForgeTypeId('length')
        specs = logic.with_type_spec(collect.discover_parameters(doc,[doc.elements[1].Id],'instances'))
        rows = collect.read_rows(doc,[doc.elements[1].Id],specs,'instances')
        model = values.StagedEdits(rows,specs)
        model.stage('uid-1','builtin:-100|type','350 mm')
        model.stage('uid-1',TYPE,'باب : D10')
        parsed_on_types = []
        def parse(units, spec, text):
            parsed_on_types.append(f.ids.id_int(doc.elements[1].GetTypeId()))
            return True,0.35
        with patch.object(DB.UnitFormatUtils,'TryParse',parse):
            report = writer.apply(doc,model.payload(),specs,None)
        self.assertEqual(report['counts']['committed'],2,report)
        self.assertEqual(parsed_on_types,[102])
        self.assertEqual(doc.elements[101]._params[0].value,0.2)
        self.assertEqual(doc.elements[102]._params[0].value,0.35)

    def test_later_parameter_cannot_change_the_committed_type_silently(self):
        doc, specs, rows, model = self.build()
        doc.regen_hook = lambda: setattr(doc.elements[1],'type_id',f.ElementId(101)) if doc.sets else None
        report = writer.apply(doc,model.payload(),specs,None)
        self.assertEqual(report['counts']['committed'],0,report)
        self.assertEqual(report['counts']['rolled_back'],2,report)
        self.assertEqual(f.ids.id_int(doc.elements[1].GetTypeId()),101)

    def test_disappeared_instance_or_type_parameter_reported_without_set(self):
        for type_param in (False, True):
            doc, specs, rows, model = self.build(type_parameter=type_param)
            if type_param:
                doc.elements[102]._params = []
            else:
                doc.disappear = True
            report = writer.apply(doc, model.payload(), specs, None)
            self.assertEqual(report['counts']['committed'], 1, report)
            self.assertIn('no longer', next(c for c in report['cells'] if c['column_id'] != TYPE)['reason'])
            self.assertFalse(doc.sets)
            self.assertEqual(f.ids.id_int(doc.elements[1].GetTypeId()), 102)

    def test_live_group_owned_linked_invalid_type_and_stale_rechecked(self):
        for reason in ('group','owned','linked','valid','stale'):
            with self.subTest(reason=reason):
                doc, specs, rows, model = self.build()
                if reason == 'group': doc.elements[1].GroupId = f.ElementId(88)
                if reason == 'owned': doc.owned = {1}
                if reason == 'linked': doc.IsLinked = True
                if reason == 'valid': doc.elements[1].valid = [101]
                if reason == 'stale': doc.elements[1].type_id = f.ElementId(103)
                report = writer.apply(doc, model.payload(), specs, None)
                self.assertEqual(report['counts']['committed'], 0, report)
                self.assertFalse(doc.operations)

    def test_parameter_stale_before_type_is_not_rebaselined_away(self):
        doc, specs, rows, model = self.build()
        doc.elements[1]._params[0].value = 'external edit'
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertEqual(report['counts']['committed'], 1)
        self.assertFalse(doc.sets)
        self.assertIn('Changed in Revit', next(c for c in report['cells'] if c['column_id'] != TYPE)['reason'])

    def test_type_commit_rejection_isolated_and_readback_mismatch_rolls_back(self):
        doc, specs, rows, model = self.build(with_parameter=False, count=2)
        doc.bad = {1}
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertEqual(report['counts'], dict(committed=1, rolled_back=1, skipped=0, unresolved=0), report)
        self.assertEqual(f.ids.id_int(doc.elements[1].GetTypeId()), 101)
        self.assertEqual(f.ids.id_int(doc.elements[2].GetTypeId()), 102)
        doc, specs, rows, model = self.build()
        doc.type_mismatch = True
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertEqual(report['counts']['rolled_back'], 1)
        self.assertFalse(doc.sets)
        self.assertEqual(f.ids.id_int(doc.elements[1].GetTypeId()), 101)

    def test_pending_type_stops_next_element_and_all_parameters_without_api_reads(self):
        doc, specs, rows, model = self.build(count=2)
        doc.pending = True
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertTrue(report['unresolved'])
        self.assertEqual(report['counts']['unresolved'], 4)
        self.assertEqual(len(doc.operations), 1)
        self.assertFalse(doc.sets)
        self.assertTrue(writer.has_unresolved())

    def test_apply_group_rollback_restores_replacement_and_clears_remap(self):
        doc, specs, rows, model = self.build()
        doc.replace, doc.group_fail = True, True
        report = writer.apply(doc, model.payload(), specs, None)
        self.assertFalse(report['counts']['committed'])
        self.assertEqual(report['replacements'], {})
        self.assertIn(1, doc.elements)
        self.assertNotIn(1001, doc.elements)
        self.assertEqual(doc.elements[1]._params[0].value, 'old')


class TypeExcelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = os.path.join(self.temp.name, 'types.xlsx')
        self.choices, self.names = logic.type_choices([('باب','D2','101'),('باب','D10','102'),
                                                     ('باب','D20','103'),('باب','D20','104')])
        self.specs = [dict(logic.TYPE_SPEC), x.spec()]
        self.rows = [x.row(), x.row('u2')]
        for row, valid in zip(self.rows, (['101','102'],['101','103','104'])):
            row.update(type_id='101', type_unique_id='uid-101')
            row['cells'][TYPE] = dict(raw='101', display='باب : D2', storage='ElementId',
                has_value=True, editable=True, reason='', can_clear=False, valid_type_ids=valid,
                choices=[p for p in self.choices if p[1] in valid], catalogue=self.choices, type_names=self.names)
        self.export()

    def export(self):
        excel.export_workbook(self.path, self.rows, self.specs, x.IDENTITY)

    def edit(self, value):
        x.rewrite(self.path, {'xl/worksheets/sheet1.xml':x.set_cell('F2',value)})

    def preview(self, rows=None):
        return excel.preview(excel.read_import(self.path, x.IDENTITY), self.rows if rows is None else rows)

    def test_category_union_dropdown_exact_mapping_and_roundtrip_staging(self):
        lookup = list(x.core.iter_sheet_rows(self.path, '_lookups'))
        self.assertEqual([r[0] for r in lookup], [p[0] for p in self.choices])
        self.assertEqual(self.preview()['cells'], [])
        self.edit('باب : D10')
        result = self.preview()
        self.assertEqual(result['counts']['change'], 1)
        staged = values.StagedEdits(self.rows, self.specs)
        self.assertEqual(excel.stage_preview(result, staged), 1)
        self.assertEqual(staged.edits[('u1',TYPE)]['value'], '102')

    def test_typo_ambiguity_wrong_case_blank_and_invalid_for_element(self):
        for label, expected in (('باب : typo','Unknown'),('باب : d10','Unknown'),
                                ('باب : D20','ambiguous type name'),('باب : D20 [103]','not valid')):
            self.edit(label)
            result = self.preview()
            self.assertEqual(result['counts']['problem'],1, result)
            self.assertIn(expected,result['cells'][0]['problem'])
        self.edit('')
        self.assertEqual(self.preview()['cells'],[])
        result = excel.preview(excel.read_import(self.path, x.IDENTITY), self.rows, blank_clears=True)
        self.assertEqual(result['counts']['problem'],1)

    def test_type_three_way_conflict_and_apply_baseline(self):
        self.edit('باب : D10')
        current = copy.deepcopy(self.rows)
        current[0]['cells'][TYPE].update(raw='103',display='باب : D20 [103]')
        result = self.preview(current)
        self.assertEqual(result['counts']['conflict'],1)
        result['cells'][0]['resolution'] = 'Take file'
        staged = values.StagedEdits(current,self.specs)
        excel.stage_preview(result,staged)
        self.assertEqual(staged.edits[('u1',TYPE)]['original_raw'],'103')

    def test_readonly_type_cell_export_and_import_problem(self):
        self.rows[0]['cells'][TYPE].update(editable=False,reason='Group member cannot change type')
        self.export()
        with zipfile.ZipFile(self.path) as archive:
            root = ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
        self.assertEqual(next(c for c in root.iter(excel.NS+'c') if c.get('r') == 'F2').get('s'),'2')
        self.edit('باب : D10')
        result = self.preview()
        self.assertIn('Group',result['cells'][0]['problem'])

    def test_converging_type_parameter_file_values_block_and_split_values_do_not(self):
        type_param = x.spec('builtin:-101', owner='type', name='Width')
        self.specs.append(type_param)
        for row, tid, uid in zip(self.rows, ('101','102'), ('uid-101','uid-102')):
            row.update(type_id=tid,type_unique_id=uid)
            row['cells'][TYPE].update(raw=tid,display='باب : D2' if tid == '101' else 'باب : D10',
                                      valid_type_ids=['101','102'])
            row['cells']['builtin:-101|type'] = dict(raw='old',display='old',storage='String',
                editable=True,has_value=True,reason='',can_clear=False)
        self.export()
        x.rewrite(self.path, {'xl/worksheets/sheet1.xml':lambda data:
            x.set_cell('H3','two')(x.set_cell('H2','one')(x.set_cell('F2','باب : D10')(data)))})
        result = self.preview()
        self.assertEqual(result['counts']['problem'],2,result)
        self.assertEqual(result['counts']['change'],1,result)
        x.rewrite(self.path, {'xl/worksheets/sheet1.xml':x.set_cell('F2','باب : D2')})
        self.assertEqual(self.preview()['counts']['problem'],0)


class IntegrationTests(unittest.TestCase):
    def test_ui_uses_each_rows_choices_and_stages_the_selected_label(self):
        from test_data_link_editing import detached_window_class
        cls = detached_window_class()
        class Combo(object):
            def __init__(self):
                self.Text = 'Family : T1'
            def Focus(self):
                pass
        cls.UIe_prepare_edit.__globals__.update(ComboBox=Combo,TextBox=type('TextEditor',(object,),{}))
        a,b = x.row('a'),x.row('b')
        for row,valid in ((a,['1','2']),(b,['1','3'])):
            row['cells'][TYPE] = dict(display='Family : T1',raw='1',has_value=True,editable=True,
                storage='ElementId',valid_type_ids=valid,choices=[('Family : T'+i,i) for i in valid])
        win = cls.__new__(cls)
        win._row_by_id = {'a':a,'b':b}
        win._grid_keys = {'column':TYPE}
        win._staged = values.StagedEdits([a,b],[dict(logic.TYPE_SPEC)])
        win._find_editor = lambda editor:editor
        win._paint_edits, win._update_controls = Mock(),Mock()
        for uid,expected in (('a',['Family : T1','Family : T2']),('b',['Family : T1','Family : T3'])):
            editor = Combo()
            args = NS(Row=NS(Item={'Key':uid}),Column='column',EditingElement=editor,EditAction='commit')
            win.UIe_prepare_edit(None,args)
            self.assertEqual(editor.ItemsSource,expected)
            editor.Text = expected[1]
            win.UIe_end_edit(None,args)
            self.assertEqual(win._staged.edits[(uid,TYPE)]['text'],expected[1])

    def test_production_noneditable_type_combo_selects_text_in_both_wpf_themes(self):
        import run_checks
        powershell = run_checks.find_wpf_powershell()
        if powershell is None:
            self.skipTest('No PowerShell/WPF')
        source = (x.TOOL/'dl_window.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        markup = next(node.value.func.value.value for node in ast.walk(tree)
                      if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id == 'editor_markup' for t in node.targets))
        extra = next(node.value.value for node in ast.walk(tree) if isinstance(node,ast.Assign)
                     and any(isinstance(t,ast.Name) and t.id == 'extra' for t in node.targets)
                     and isinstance(node.value,ast.Constant) and 'IsEditable="False"' in str(node.value.value))
        xml = markup.format('ComboBox',4,extra).replace("'","''")
        lib = str(x.ROOT/'Bainona-EG.extension/lib').replace("'","''")
        command = r'''
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml, System.Data
foreach ($theme in @('light','dark')) {
    $template = [Windows.Markup.XamlReader]::Parse('__XML__')
    $combo = $template.LoadContent()
    foreach ($path in @('__LIB__\OAStyles.xaml', $(if ($theme -eq 'dark') { '__LIB__\themes\OAColors.Dark.xaml' }))) {
        if (-not $path) { continue }
        $dict = New-Object Windows.ResourceDictionary
        [Windows.ResourceDictionary].GetProperty('Source').SetValue($dict,[Uri]$path,$null)
        $combo.Resources.MergedDictionaries.Add($dict)
    }
    $table = New-Object Data.DataTable
    [void]$table.Columns.Add('C4',[string])
    [void]$table.Rows.Add('Door : D2')
    $combo.DataContext = $table.DefaultView[0]
    $combo.ItemsSource = @('Door : D2','Door : D10')
    $combo.Text = 'Door : D2'
    if ($combo.IsEditable) { throw 'Type selector allowed free typing' }
    $combo.SelectedIndex = 1
    if ($combo.Text -ne 'Door : D10') { throw ('Type selection lost text: ' + $combo.Text) }
    if ($table.Rows[0].C4 -ne 'Door : D2') { throw 'Selection changed original snapshot' }
    Write-Output ('PASS type ComboBox selection and snapshot in ' + $theme)
}
'''.replace('__XML__',xml).replace('__LIB__',lib)
        result = subprocess.run([powershell,'-NoProfile','-NonInteractive','-STA','-Command',command],
                                cwd=str(x.ROOT),capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_replacement_refresh_uses_new_uid_and_refreshes_new_type_aliases(self):
        from test_data_link_ui import HandlerTests
        HandlerTests.setUpClass()
        case = HandlerTests()
        case.setUp()
        handler = case.handler
        handler._loaded_rows = [x.row('old'),x.row('other')]
        handler._loaded_rows[1]['type_unique_id'] = 'new-type'
        handler._loaded_specs = [dict(logic.TYPE_SPEC)]
        new = NS(Id=10,GetTypeId=lambda:20)
        typ = NS(UniqueId='new-type')
        other = NS(Id=11)
        doc = NS(GetElement=lambda uid: {'new':new,20:typ,'other':other}.get(uid))
        payload = values.freeze_edits([dict(unique_id='old',column_id=TYPE,text='Family : Type',
            original_raw='101',original_has_value=True,type_unique_id='old-type')])
        result = dict(report=dict(replacements={'old':'new'}),rows=[])
        with patch.object(case.mod.collect,'read_rows',side_effect=lambda doc,ids,specs,mode:
                [x.row('new' if ids[0] == 10 else 'other')]), \
             patch.object(case.mod.collect,'element_id_choices',return_value=({},[TYPE])):
            handler._refresh_applied(doc,payload,result)
        self.assertEqual([r['unique_id'] for r in result['rows']],['new','other'])
        self.assertEqual(result['rows'][0]['previous_unique_id'],'old')

    def test_window_remaps_ticks_and_failed_parameter_edit_after_replacement(self):
        from test_data_link_editing import detached_window_class
        cls = detached_window_class()
        win = cls.__new__(cls)
        original, fresh = x.row('old'),x.row('new')
        fresh['previous_unique_id'] = 'old'
        win._rows, win._specs, win._ticked = [original],[x.spec()],{'old'}
        win._staged = values.StagedEdits([original],win._specs)
        win._staged.stage('old',x.COL,'edited')
        win._set_rows = Mock()
        report = dict(unresolved=False,replacements={'old':'new'},cells=[
            dict(unique_id='old',column_id=x.COL,status='rolled_back',reason='Rejected Set')])
        win._receive_apply(dict(message='done',report=report,rows=[fresh],choices={},dropdowns=[]))
        self.assertEqual(win._ticked,{'new'})
        self.assertIn(('new',x.COL),win._staged.edits)
        self.assertEqual(win._staged.problems[('new',x.COL)],'Rejected Set')
        self.assertEqual(win._set_rows.call_args.args[0][0]['unique_id'],'new')


if __name__ == '__main__':
    unittest.main()
