#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P2 workbook acceptance + detached handler/window integration."""
import ast
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'Bainona-EG.extension' / 'lib'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bainona import data_link_xlsx as excel
from bainona import data_link_values as values
from bainona import xlsx_core as core

IDENTITY = dict(kind='file', creation_guid='12345678-1234-1234-1234-123456789012', path='c:\\project.rvt')
COL = 'builtin:-100|instance'
TYPECOL = 'guid:12345678-1234-1234-1234-123456789012|type'
NS = excel.NS
TOOL = ROOT / 'Bainona-EG.extension/Bainona.tab/Parameters.panel/col1.stack/Data Link.pushbutton'


def spec(key='builtin:-100', owner='instance', storage='String', name='Comments', data_type=''):
    return dict(key=key, owner=owner, storage=storage, name=name, data_type=data_type)


def row(uid='u1', raw='old', display=None, storage='String', category='Doors', category_id='-1', col=COL):
    return dict(unique_id=uid, element_id='9223372036854775806', category=category, category_id=category_id,
                family='OA', type='001', type_id='12', type_unique_id='t1', is_type=False, has_geometry=True,
                cells={col:dict(raw=raw, display=str(raw) if display is None else display, storage=storage,
                                has_value=True, editable=True, reason='', can_clear=False)})


def rewrite(path, replacements):
    with zipfile.ZipFile(path) as z:
        parts = {name:z.read(name) for name in z.namelist()}
    for name, transform in replacements.items():
        parts[name] = transform(parts.get(name, b''))
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)


def set_cell(ref, value, kind='inlineStr', formula=None, style=None):
    def transform(data):
        root = ET.fromstring(data)
        cell = next(c for c in root.iter(NS+'c') if c.get('r') == ref)
        cell.clear()
        cell.set('r', ref)
        cell.set('t', kind)
        if style is not None:
            cell.set('s', str(style))
        if formula is not None:
            ET.SubElement(cell, NS+'f').text = formula
        if kind == 'inlineStr':
            ET.SubElement(ET.SubElement(cell, NS+'is'), NS+'t').text = value
        elif value is not None:
            ET.SubElement(cell, NS+'v').text = value
        return ET.tostring(root, encoding='utf-8')
    return transform


class WorkbookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / 'roundtrip.xlsx')
        self.rows, self.specs = [row()], [spec()]
        self.export()

    def export(self, **kwargs):
        return excel.export_workbook(self.path, self.rows, self.specs, IDENTITY, **kwargs)

    def edit(self, value, ref='F2', kind='inlineStr', formula=None, style=None):
        rewrite(self.path, {'xl/worksheets/sheet1.xml':set_cell(ref, value, kind, formula, style)})

    def preview(self, rows=None, **kwargs):
        return excel.preview(excel.read_import(self.path, IDENTITY), self.rows if rows is None else rows, **kwargs)

    def test_three_categories_safe_unique_names_text_ids_readonly_and_lists(self):
        long_name = 'Same/Category Name More Than Thirty One Characters'
        self.rows = [row(category=long_name), row('u2', category=long_name.lower(), category_id='-2'),
                     row('u3', category='_orig', category_id='-3')]
        yes = spec('builtin:-101', storage='Integer', data_type='autodesk.spec:spec.bool-1.0.0')
        self.specs += [yes, spec('builtin:-102', storage='ElementId')]
        self.rows[0]['cells']['builtin:-101|instance'] = dict(self.rows[0]['cells'][COL], storage='Integer', raw=1, display='Yes')
        self.rows[0]['cells'][COL].update(editable=False, reason='Formula')
        report = self.export(choices={COL:[('001','001'),('باب','002')]})
        self.assertEqual((report['rows'], report['sheets']), (3,3))
        names = core.read_sheet_names(self.path)
        self.assertEqual(len(set(n.lower() for n in names)), len(names))
        self.assertTrue(all(len(n)<=31 for n in names))
        data = list(core.iter_sheet_rows(self.path, names[0]))
        self.assertEqual(data[1][:2], ['9223372036854775806','u1'])
        with zipfile.ZipFile(self.path) as z:
            root = ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
            cells = {c.get('r'):c for c in root.iter(NS+'c')}
            self.assertEqual(cells['A2'].get('t'), 'inlineStr')
            self.assertEqual(cells['F2'].get('s'), '2')
            self.assertEqual(len(list(root.iter(NS+'dataValidation'))), 2)
            states = {s.get('name'):s.get('state') for s in ET.fromstring(z.read('xl/workbook.xml')).iter(NS+'sheet')}
            self.assertEqual(states['_orig'], 'hidden')
            self.assertEqual(states['_meta'], 'hidden')

    def test_unchanged_rounded_quantity_never_calls_parser(self):
        self.rows = [row(raw=1.234567891, display='1235 mm', storage='Double')]
        self.specs = [spec(storage='Double')]
        self.export()
        parser = Mock(side_effect=AssertionError('must not parse'))
        result = self.preview(validate=parser)
        self.assertEqual(result['cells'], [])
        parser.assert_not_called()
        # File edited to today's rounded display must not silently round the
        # current raw Revit value, even when both differ from the export.
        self.edit('2000 mm')
        current=[row(raw=2.0000001,display='2000 mm',storage='Double')]
        self.assertEqual(self.preview(current,validate=parser)['counts']['already_matching'],1)
        parser.assert_not_called()

    def test_inline_shared_rich_arabic_and_leading_zeros(self):
        for value in ('0012', 'باب الدور الأول 001'):
            with self.subTest(value=value):
                self.export()
                self.edit(value)
                self.assertEqual(self.preview()['cells'][0]['text'], value)
                rewrite(self.path, {
                    'xl/worksheets/sheet1.xml':set_cell('F2','0','s'),
                    'xl/sharedStrings.xml':lambda _:('<sst xmlns="'+core.NS_SPREADSHEET+'"><si><r><t>'+value+'</t></r></si></sst>').encode()})
                self.assertEqual(self.preview()['cells'][0]['text'], value)

    def test_cached_formulas_errors_uncached_and_error_looking_text(self):
        self.edit('001', kind='str', formula='TEXT(1,"000")')
        self.assertEqual(self.preview()['cells'][0]['text'], '001')
        self.edit(None, kind='n', formula='1+1')
        result = self.preview()
        self.assertIn('no cached', result['cells'][0]['problem'])
        for error in ('#N/A','#VALUE!','#DIV/0!','#REF!','#NAME?','#NUM!','#NULL!','#SPILL!'):
            self.edit(error, kind='e')
            self.assertEqual(self.preview()['counts']['problem'],1)
        self.edit('#N/A')
        self.assertEqual(self.preview()['counts']['change'],1)
        self.edit(None,kind='str',formula='IF(TRUE,"",1)')
        # A cached empty STRING is a legitimate formula result, unlike a
        # numeric formula whose v element has no cached result.
        rewrite(self.path,{'xl/worksheets/sheet1.xml':set_cell('F2','',kind='str',formula='IF(TRUE,"",1)')})
        self.assertEqual(self.preview()['cells'],[])
        self.assertEqual(self.preview(blank_clears=True)['counts']['change'],1)

    def test_excel_dates_builtin_custom_iso_and_1904(self):
        def style(data):
            root = ET.fromstring(data)
            formats = root.find(NS+'numFmts')
            if formats is None:
                formats = ET.SubElement(root, NS+'numFmts')
            ET.SubElement(formats,NS+'numFmt',numFmtId='164',formatCode='yyyy-mm-dd')
            xfs = root.find(NS+'cellXfs')
            ET.SubElement(xfs,NS+'xf',numFmtId='14')
            ET.SubElement(xfs,NS+'xf',numFmtId='164')
            return ET.tostring(root)
        with zipfile.ZipFile(self.path) as z:
            style_index = len(ET.fromstring(z.read('xl/styles.xml')).find(NS+'cellXfs'))
        rewrite(self.path,{'xl/styles.xml':style})
        for index in (style_index,style_index+1):
            self.edit('45292',kind='n',style=index)
            self.assertEqual(self.preview()['cells'][0]['text'],'2024-01-01')
        self.edit('2024-01-02',kind='d')
        self.assertEqual(self.preview()['cells'][0]['text'],'2024-01-02')
        def epoch(data):
            root = ET.fromstring(data)
            ET.SubElement(root,NS+'workbookPr',date1904='1')
            return ET.tostring(root)
        rewrite(self.path,{'xl/workbook.xml':epoch})
        self.edit('0',kind='n',style=style_index)
        self.assertEqual(self.preview()['cells'][0]['text'],'1904-01-01')

    def test_scientific_integer_and_quantity_parse_validation(self):
        self.rows = [row(raw=1,storage='Integer')]
        self.specs = [spec(storage='Integer')]
        self.export()
        self.edit('1.2E+3',kind='n')
        self.assertEqual(self.preview()['cells'][0]['text'],'1200')
        self.edit('1.2E+30',kind='n')
        self.assertEqual(self.preview()['counts']['problem'],1)
        self.rows = [row(raw=1.0,display='1 m',storage='Double')]
        self.specs = [spec(storage='Double')]
        self.export()
        self.edit('2 m')
        self.assertEqual(self.preview()['counts']['problem'],1)
        parser=Mock(return_value=(2.0,False,''))
        self.assertEqual(self.preview(validate=parser)['counts']['change'],1)
        parser.assert_called_once()
        self.assertEqual(self.preview(validate=lambda *args:(None,False,'TryParse failed'))['counts']['problem'],1)

    def test_identity_missing_mismatch_and_damaged_orig_refused(self):
        with self.assertRaisesRegex(ValueError,'identity does not match'):
            excel.read_import(self.path,dict(IDENTITY,path='c:\\different.rvt'))
        rewrite(self.path,{'xl/worksheets/sheet3.xml':lambda data:data.replace(b'model_id',b'missing_id')})
        with self.assertRaisesRegex(ValueError,'identity'):
            excel.read_import(self.path,IDENTITY)
        self.export()
        rewrite(self.path,{'xl/worksheets/sheet2.xml':set_cell('D2','damaged')})
        with self.assertRaisesRegex(ValueError,'damaged'):
            excel.read_import(self.path,IDENTITY)

    def test_conflict_already_matching_missing_rows_and_stage_baseline(self):
        self.edit('file')
        current=[row(raw='now')]
        result=self.preview(current)
        self.assertEqual(result['counts']['conflict'],1)
        staging=values.StagedEdits(current,self.specs)
        self.assertEqual(excel.stage_preview(result,staging),0)
        result['cells'][0]['resolution']='Take file'
        self.assertEqual(excel.stage_preview(result,staging),1)
        self.assertEqual(staging.edits[('u1',COL)]['original_raw'],'now')
        self.assertEqual(self.preview([row(raw='file')])['counts']['already_matching'],1)
        self.assertEqual(self.preview([])['counts']['rows_not_found'],1)

    def test_type_parameter_inconsistency_including_unchanged_rows(self):
        self.specs=[spec(TYPECOL.split('|')[0],'type')]
        self.rows=[row(col=TYPECOL),row('u2',col=TYPECOL)]
        self.export()
        self.edit('new')
        self.assertEqual(self.preview()['counts']['problem'],1)
        self.edit('other',ref='F3')
        self.assertEqual(self.preview()['counts']['problem'],2)
        self.edit('new',ref='F3')
        self.assertEqual(self.preview()['counts']['change'],2)

    def test_blank_cells_off_and_on_text_numbers_and_supported_clear(self):
        self.edit('')
        self.assertEqual(self.preview()['counts']['change'],0)
        self.assertEqual(self.preview(blank_clears=True)['counts']['change'],1)
        self.rows=[row(raw=42,storage='Integer')]
        self.specs=[spec(storage='Integer')]
        self.export()
        self.edit('')
        self.assertEqual(self.preview()['cells'],[])
        self.assertEqual(self.preview(blank_clears=True)['counts']['problem'],1)
        self.rows[0]['cells'][COL]['can_clear']=True
        self.assertEqual(self.preview(blank_clears=True)['counts']['change'],1)

    def test_readonly_absent_ownership_and_type_replacement(self):
        self.edit('new')
        for update,reason in [({'editable':False,'reason':'Formula'},'Formula')]:
            current=copy.deepcopy(self.rows)
            current[0]['cells'][COL].update(update)
            self.assertIn(reason,self.preview(current)['cells'][0]['problem'])
        current=copy.deepcopy(self.rows)
        current[0]['cells'].clear()
        self.assertIn('Not on',self.preview(current)['cells'][0]['problem'])
        current=copy.deepcopy(self.rows)
        current[0]['owned_by_other']=True
        self.assertIn('Owned',self.preview(current)['cells'][0]['problem'])
        self.rows=[row(col=TYPECOL)]
        self.specs=[spec(TYPECOL.split('|')[0],'type')]
        self.export()
        self.edit('new')
        current=copy.deepcopy(self.rows)
        current[0]['type_unique_id']='different'
        self.assertIn('type changed',self.preview(current)['cells'][0]['problem'])

    def test_rows_reordered_match_uniqueid_and_duplicate_ids_refused(self):
        self.rows=[row(),row('u2',raw='second')]
        self.export()
        def reorder(data):
            root=ET.fromstring(data)
            rows=root.find(NS+'sheetData')
            a,b=rows[1],rows[2]
            rows.remove(b)
            rows.insert(1,b)
            # Excel rewrites row and cell coordinates when sorting.
            for index,r in enumerate(rows,1):
                r.set('r',str(index))
                for c in r:
                    c.set('r', ''.join(ch for ch in c.get('r') if ch.isalpha())+str(index))
            return ET.tostring(root)
        rewrite(self.path,{'xl/worksheets/sheet1.xml':reorder})
        self.edit('updated',ref='F2')
        self.assertEqual(self.preview()['cells'][0]['unique_id'],'u2')
        self.edit('u1',ref='B2')
        with self.assertRaisesRegex(ValueError,'duplicated'):
            self.preview()

    def test_type_equivalent_units_stage_without_false_conflict(self):
        self.specs=[spec(TYPECOL.split('|')[0],'type',storage='Double')]
        self.rows=[row(raw=1.0,display='1 m',col=TYPECOL,storage='Double'),
                   row('u2',raw=1.0,display='1 m',col=TYPECOL,storage='Double')]
        self.export()
        self.edit('2 m')
        self.edit('2000 mm',ref='F3')
        result=self.preview(validate=lambda *args:(2.0,False,''))
        staging=values.StagedEdits(self.rows,self.specs)
        self.assertEqual(excel.stage_preview(result,staging),2)
        self.assertFalse(staging.problems)
        self.assertEqual({edit['text'] for edit in staging.edits.values()},{'2 m'})

    def test_export_does_not_embed_choice_catalogue_in_meta_and_chunks_large_specs(self):
        self.specs[0]['choices']=[('Choice '+str(i),str(i)) for i in range(2000)]
        self.specs[0]['group']='x'*31000
        self.export()
        meta=core.read_meta(self.path)
        self.assertNotIn('columns',meta)
        self.assertEqual(meta['columns_parts'],'2')
        imported=excel.read_import(self.path,IDENTITY)
        self.assertNotIn('choices',imported['specs'][0])
        self.assertEqual(imported['specs'][0]['group'],'x'*31000)

    def test_large_import_uses_one_staging_validation(self):
        rows=[row('u'+str(i)) for i in range(2000)]
        staging=values.StagedEdits(rows,[spec()])
        result=dict(cells=[dict(unique_id=r['unique_id'],column_id=COL,text='new',status='change') for r in rows])
        with patch.object(staging,'validate',wraps=staging.validate) as validate:
            self.assertEqual(excel.stage_preview(result,staging),2000)
            validate.assert_called_once()
        self.assertEqual(len(staging.edits),2000)

    def test_foreign_column_headers_and_missing_orig_refused(self):
        self.edit('Other parameter',ref='F1')
        with self.assertRaisesRegex(ValueError,'headers or order'):
            self.preview()
        self.export()
        def remove_orig(data):
            root=ET.fromstring(data)
            sheets=root.find(NS+'sheets')
            for sheet in list(sheets):
                if sheet.get('name')=='_orig':
                    sheets.remove(sheet)
            return ET.tostring(root)
        rewrite(self.path,{'xl/workbook.xml':remove_orig})
        with self.assertRaisesRegex(ValueError,'Missing _orig'):
            self.preview()


class BoundaryTests(unittest.TestCase):
    def test_identity_capabilities_fail_closed_and_central_locals_share_identity(self):
        from test_data_link_ui import HandlerTests
        HandlerTests.setUpClass()
        case=HandlerTests()
        case.setUp()
        doc=types.SimpleNamespace(CreationGUID=IDENTITY['creation_guid'],IsWorkshared=False,
                                  PathName='C:\\Project.rvt',IsDetached=False)
        self.assertEqual(case.handler._model_identity(doc),IDENTITY)
        doc.PathName='C:\\Saved As.rvt'
        self.assertNotEqual(case.handler._model_identity(doc),IDENTITY)
        doc.IsDetached=True
        with self.assertRaisesRegex(ValueError,'detached'):
            case.handler._model_identity(doc)
        doc.IsDetached=False
        doc.IsWorkshared=True
        doc.GetWorksharingCentralModelPath=lambda:'central'
        with patch.object(case.mod.DB,'ModelPathUtils',types.SimpleNamespace(
                ConvertModelPathToUserVisiblePath=lambda p:'W:\\Office\\Central.rvt'),create=True):
            first=case.handler._model_identity(doc)
            doc.PathName='C:\\Another local.rvt'
            self.assertEqual(first,case.handler._model_identity(doc))
        doc.IsModelInCloud=True
        doc.GetCloudModelPath=lambda:types.SimpleNamespace(GetProjectGUID=lambda:'project-guid',GetModelGUID=lambda:'model-guid')
        self.assertEqual(case.handler._model_identity(doc)['model_guid'],'model-guid')
        del doc.CreationGUID
        with self.assertRaisesRegex(ValueError,'CreationGUID'):
            case.handler._model_identity(doc)

    def test_conflict_resolution_initial_binding_does_not_rebuild_and_type_choice_propagates(self):
        tree=ast.parse((TOOL/'dl_import.py').read_text(encoding='utf-8'))
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef))
        cls.bases=[ast.Name(id='object',ctx=ast.Load())]
        module=ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[]))
        namespace={}
        exec(compile(module,'detached_preview','exec'),namespace)
        window=namespace['ImportPreviewWindow'].__new__(namespace['ImportPreviewWindow'])
        a=dict(unique_id='u1',column_id=TYPECOL,type_unique_id='t1',status='conflict')
        b=dict(a,unique_id='u2')
        window._ready=True
        window._cells={'0':a}
        window._resolutions={}
        window._previews=[dict(cells=[a,b]),dict(cells=[a,b])]
        window._refresh=Mock()
        sender=types.SimpleNamespace(DataContext={'Key':'0'},SelectedValue='Keep Revit')
        window.UIe_resolution(sender,None)
        window._refresh.assert_not_called()
        sender.SelectedValue='Take file'
        window.UIe_resolution(sender,None)
        self.assertEqual(window._resolutions,{('u1',TYPECOL):'Take file',('u2',TYPECOL):'Take file'})
        window._refresh.assert_called_once()

    def test_handler_validates_both_blank_modes_without_writing(self):
        from test_data_link_ui import HandlerTests
        HandlerTests.setUpClass()
        case=HandlerTests()
        case.setUp()
        handler,mod=case.handler,case.mod
        case.doc.GetUnits=lambda:types.SimpleNamespace(DecimalSymbol='Dot')
        workbook=dict(rows=[dict(unique_id='u1',type_unique_id='t1',cells=[dict(column_id=COL,text='new',original=['old','old',True],problem='')])],
                      specs=[spec()],meta=dict(rows_mode='instances'))
        case.doc.elements['u1']=types.SimpleNamespace(Id=1)
        with patch.object(handler,'_model_identity',return_value=IDENTITY), \
             patch.object(mod.excel,'read_import',return_value=workbook), \
             patch.object(mod.collect,'read_rows',return_value=[row()]), \
             patch.object(mod.collect,'element_id_choices',return_value=({},[])), \
             patch.object(mod.collect,'collect_categories',return_value=[]), \
             patch.object(mod.writer,'_guard',return_value=(object(),object())) as guard, \
             patch.object(mod.writer,'_desired',return_value=('new',False)) as desired, \
             patch.object(mod.writer,'apply') as write:
            result=handler._import(case.doc,'file.xlsx')
            self.assertEqual([p['counts']['change'] for p in result['previews']],[1,1])
            guard.assert_called_once()
            desired.assert_called_once()
            write.assert_not_called()

    def test_preview_ui_wiring_and_no_api_in_window(self):
        base=ast.parse((ROOT/'Bainona-EG.extension/lib/bainona/wpf.py').read_text(encoding='utf-8'))
        inherited={n.name for n in ast.walk(base) if isinstance(n,ast.FunctionDef)}
        source=(TOOL/'dl_import.py').read_text(encoding='utf-8')
        tree=ast.parse(source)
        xaml=ET.parse(TOOL/'ImportPreviewUI.xaml').getroot()
        names={n.get('{http://schemas.microsoft.com/winfx/2006/xaml}Name') for n in xaml.iter()}
        refs={n.attr for n in ast.walk(tree) if isinstance(n,ast.Attribute) and isinstance(n.value,ast.Name)
              and n.value.id=='self' and n.attr.startswith('UI_')}
        self.assertFalse(refs-names)
        events={v for n in xaml.iter() for v in n.attrib.values() if v.startswith('UIe_')}
        methods={n.name for n in ast.walk(tree) if isinstance(n,ast.FunctionDef)}|inherited
        self.assertFalse(events-methods)
        self.assertNotIn('Autodesk',source)
        for n in xaml.iter():
            self.assertFalse(any('{StaticResource' in value for value in n.attrib.values()))
            if n.tag==NS.replace(core.NS_SPREADSHEET,'http://schemas.microsoft.com/winfx/2006/xaml/presentation')+'Button':
                self.assertIn('Brand',n.get('Style'))
                self.assertIn('Height',n.attrib)


if __name__=='__main__':
    unittest.main()
