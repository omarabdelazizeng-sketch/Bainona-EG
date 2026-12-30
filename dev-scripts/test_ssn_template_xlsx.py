#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Sheet Studio: write sheets into a copy of the user's own .xlsx (ssn_template_xlsx). Made-up data only; no Revit."""
import os
import shutil
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Sheets.panel', 'Sheet Studio Next.pushbutton')
sys.path[:0] = [os.path.join(ROOT, 'Bainona-EG.extension', 'lib'), TOOL]
import ssn_link_reader as R
import ssn_template_xlsx as T

MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
RELS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'
NS = 'xmlns="%s" xmlns:r="%s"' % (MAIN, RELS)
DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
CT = 'application/vnd.openxmlformats-officedocument.spreadsheetml.'
PNG = b'\x89PNG\r\n\x1a\nnot really a logo'


def types(*parts):
    body = ''.join('<Override PartName="/%s" ContentType="%s%s+xml"/>' % (name, CT, kind) for name, kind in parts)
    return (DECL + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
            + body + '</Types>')


def rels(*items):
    body = ''.join('<Relationship Id="%s" Type="%s/%s" Target="%s"%s/>' % (
        rid, RELS, kind, target, ' TargetMode="External"' if target.startswith('http') else '')
        for rid, kind, target in items)
    return DECL + '<Relationships xmlns="%s">%s</Relationships>' % (PKG, body)


def inline(ref, text, style=''):
    return '<c r="%s"%s t="inlineStr"><is><t>%s</t></is></c>' % (ref, ' s="%s"' % style if style else '', text)


def shared(ref, index, style='2'):
    return '<c r="%s" s="%s" t="s"><v>%d</v></c>' % (ref, style, index)


STRINGS = ['Sheet register', 'Document Number', 'Sheet Number', 'Sheet Name', 'Status', 'S-001', 'Sample plan', 'WIP',
           'keep me', 'row label', 'S-002', 'Plan A', 'S-003', 'Secret sample']
FORMULA = 'C{0}&amp;"-"&amp;$C$4&amp;"-"&amp;Lists!A{1}&amp;"-"&amp;TIDP[[#This Row],[Sheet Name]]&amp;"C4"'

TIDP_SHEET = (
    DECL + '<worksheet %s xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:x14ac="http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac" mc:Ignorable="x14ac">'
    '<dimension ref="A1:G9"/><sheetViews><sheetView workbookViewId="0"/></sheetViews>'
    '<sheetFormatPr defaultRowHeight="15" x14ac:dyDescent="0.25"/><sheetData>'
    '<row r="1" spans="1:7" ht="30" customHeight="1">' + shared('A1', 0, '1') + '<c r="B1" s="1"/></row>'
    '<row r="3" spans="1:7">' + ''.join(shared(c + '3', i + 1, '1') for i, c in enumerate('BCDE')) + '</row>'
    '<row r="4" spans="1:7" ht="20" customHeight="1" x14ac:dyDescent="0.25"><c r="A4" t="s"><v>9</v></c>'
    '<c r="B4" s="2" t="str"><f>' + FORMULA.format(4, 1) + '</f><v>x</v></c>'
    + shared('C4', 5) + shared('D4', 6) + shared('E4', 7) + '<c r="F4" t="s"><v>8</v></c><c r="G4"><f>C4*2</f><v>2</v></c>'
    '</row><row r="5" spans="1:7" ht="20" customHeight="1" hidden="1">'
    '<c r="B5" s="2" t="str"><f>' + FORMULA.format(5, 2) + '</f><v>y</v></c>'
    + shared('C5', 10) + shared('D5', 11) + shared('E5', 7) + '</row>'
    '<row r="6" spans="1:7" ht="20" customHeight="1">' + shared('C6', 12) + shared('D6', 13) + '<c r="E6" s="2"><v>3</v></c>'
    '</row><row r="9">' + inline('C9', 'Prepared by') + '</row></sheetData>'
    '<mergeCells count="1"><mergeCell ref="A1:E1"/></mergeCells>'
    '<conditionalFormatting sqref="C4:C6"><cfRule type="expression" dxfId="0" priority="1"><formula>LEN(C4)&gt;5</formula>'
    '</cfRule></conditionalFormatting>'
    '<conditionalFormatting sqref="D5:D6"><cfRule type="expression" dxfId="0" priority="2"><formula>TRUE</formula>'
    '</cfRule></conditionalFormatting>'
    '<conditionalFormatting sqref="F1:F20"><cfRule type="expression" dxfId="0" priority="3"><formula>TRUE</formula>'
    '</cfRule></conditionalFormatting>'
    '<dataValidations count="2"><dataValidation type="textLength" sqref="C4:C6 D5"><formula1>1</formula1></dataValidation>'
    '<dataValidation type="whole" sqref="D6"><formula1>1</formula1></dataValidation></dataValidations>'
    '<hyperlinks><hyperlink ref="D5" r:id="rId2"/></hyperlinks>'
    '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'
    '<ignoredErrors><ignoredError sqref="B4:B6" formula="1"/></ignoredErrors>'
    '<tableParts count="1"><tablePart r:id="rId1"/></tableParts>'
    '<extLst><ext uri="{CCE6A557-97BC-4b89-ADB6-D9C93CAAB3DF}" '
    'xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main">'
    '<x14:dataValidations count="1" xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main">'
    '<x14:dataValidation type="list" allowBlank="1"><x14:formula1><xm:f>Lists!$A$1:$A$2</xm:f></x14:formula1>'
    '<xm:sqref>E4:E6</xm:sqref></x14:dataValidation></x14:dataValidations></ext></extLst></worksheet>') % NS

TABLE_XML = (DECL + '<table xmlns="%s" id="1" name="TIDP" displayName="TIDP" ref="B3:E6" totalsRowShown="0">'
             '<autoFilter ref="B3:E6"><filterColumn colId="1"><filters><filter val="S-001"/></filters></filterColumn>'
             '<filterColumn colId="2" hiddenButton="1"/></autoFilter>'
             '<sortState ref="B4:E6"><sortCondition ref="C4:C6"/></sortState><tableColumns count="4">'
             '<tableColumn id="1" name="Document Number"/><tableColumn id="2" name="Sheet Number"/>'
             '<tableColumn id="3" name="Sheet Name"/><tableColumn id="4" name="Status"/></tableColumns>'
             '<tableStyleInfo name="TableStyleMedium2" showRowStripes="1"/></table>') % MAIN

STYLES = (DECL + '<styleSheet xmlns="%s"><numFmts count="1"><numFmt numFmtId="164" formatCode="000"/></numFmts>'
          '<fonts count="1"><font/></fonts><fills count="1"><fill/></fills><borders count="1"><border/></borders>'
          '<cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="3"><xf numFmtId="0"/><xf numFmtId="0"/>'
          '<xf numFmtId="164"/></cellXfs></styleSheet>') % MAIN


def tidp_parts():
    return {
        '[Content_Types].xml': types(('xl/workbook.xml', 'sheet.main'), ('xl/worksheets/sheet1.xml', 'worksheet'),
                                     ('xl/worksheets/sheet2.xml', 'worksheet'), ('xl/worksheets/sheet3.xml', 'worksheet'),
                                     ('xl/tables/table1.xml', 'table'), ('xl/sharedStrings.xml', 'sharedStrings'),
                                     ('xl/styles.xml', 'styles'), ('xl/calcChain.xml', 'calcChain')),
        '_rels/.rels': rels(('rId1', 'officeDocument', 'xl/workbook.xml')),
        'xl/workbook.xml': DECL + '<workbook %s><workbookPr/><bookViews><workbookView/></bookViews><sheets>'
        '<sheet name="Cover" sheetId="3" r:id="rId3"/><sheet name="TIDP" sheetId="1" r:id="rId1"/>'
        '<sheet name="Lists" sheetId="2" r:id="rId2"/></sheets><definedNames>'
        '<definedName name="_xlnm.Print_Area" localSheetId="0">Cover!$A$1:$G$6</definedName>'
        '<definedName name="_xlnm.Print_Area" localSheetId="1">TIDP!$A$1:$G$6</definedName></definedNames>'
        '<calcPr calcId="191029"/></workbook>' % NS,
        'xl/_rels/workbook.xml.rels': rels(('rId1', 'worksheet', 'worksheets/sheet1.xml'),
                                           ('rId2', 'worksheet', 'worksheets/sheet2.xml'),
                                           ('rId3', 'worksheet', 'worksheets/sheet3.xml'), ('rId4', 'styles', 'styles.xml'),
                                           ('rId5', 'sharedStrings', 'sharedStrings.xml'),
                                           ('rId6', 'calcChain', 'calcChain.xml')),
        'xl/worksheets/sheet1.xml': TIDP_SHEET,
        'xl/worksheets/_rels/sheet1.xml.rels': rels(('rId1', 'table', '../tables/table1.xml'),
                                                    ('rId2', 'hyperlink', 'https://example.com/a')),
        'xl/worksheets/sheet2.xml': DECL + '<worksheet %s><sheetData><row r="1">%s</row><row r="2">%s</row></sheetData>'
        '</worksheet>' % (NS, inline('A1', 'Lists'), shared('A2', 11, '0')),
        'xl/worksheets/sheet3.xml': DECL + '<worksheet %s><sheetData><row r="1">%s</row></sheetData></worksheet>' % (
            NS, inline('A1', 'Cover page')),
        'xl/tables/table1.xml': TABLE_XML,
        'xl/sharedStrings.xml': DECL + '<sst xmlns="%s" count="16" uniqueCount="%d">%s</sst>' % (
            MAIN, len(STRINGS), ''.join('<si><t>%s</t></si>' % text for text in STRINGS)),
        'xl/styles.xml': STYLES,
        'xl/calcChain.xml': DECL + '<calcChain xmlns="%s"><c r="B4" i="2"/><c r="B5"/></calcChain>' % MAIN,
        'xl/media/image1.png': PNG,
    }


REGISTER = (
    DECL + '<worksheet %s><dimension ref="A1:E8"/><sheetData>'
    '<row r="1">' + inline('A1', 'Drawing register') + '</row>'
    '<row r="2">' + inline('A2', 'Sheet number') + inline('B2', 'Sheet name') + inline('D2', 'Rev') + '</row>'
    '<row r="3" spans="1:5" s="4" customFormat="1">' + inline('A3', 'S1', '1') + inline('B3', 'Plan', '1') +
    '<c r="C3" s="1"/><c r="D3" s="1" t="str"><f t="shared" ref="D3:E4" si="0">A3&amp;"/"&amp;B3</f><v>S1/Plan</v></c>'
    '<c r="E3" t="str"><f t="shared" si="0"/><v>Plan/</v></c></row>'
    '<row r="4" spans="1:5">' + inline('A4', 'S2') + inline('B4', 'Section') +
    '<c r="D4" t="str"><f t="shared" si="0"/><v>S2/Section</v></c><c r="E4" t="str"><f t="shared" si="0"/><v>x</v></c>'
    '</row><row r="5" spans="1:5"/>'
    '<row r="8">' + inline('A8', 'Total') + '</row></sheetData>'
    '<autoFilter ref="A2:D4"><filterColumn colId="0"><filters><filter val="S1"/></filters></filterColumn></autoFilter>'
    '<mergeCells count="4"><mergeCell ref="A1:D1"/><mergeCell ref="B2:C2"/><mergeCell ref="B3:C3"/>'
    '<mergeCell ref="B4:C4"/></mergeCells></worksheet>') % NS


def register_parts(sheet=REGISTER, extra=None):
    parts = {
        '[Content_Types].xml': types(('xl/workbook.xml', 'sheet.main'), ('xl/worksheets/sheet1.xml', 'worksheet')),
        '_rels/.rels': rels(('rId1', 'officeDocument', 'xl/workbook.xml')),
        'xl/workbook.xml': DECL + '<workbook %s><sheets><sheet name="Register" sheetId="1" r:id="rId1"/></sheets>'
        '<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">Register!$A$2:$D$4'
        '</definedName></definedNames><extLst><ext uri="{00000000-0000-0000-0000-000000000001}">'
        '<t:note xmlns:t="urn:example"/></ext></extLst></workbook>' % NS,
        'xl/_rels/workbook.xml.rels': rels(('rId1', 'worksheet', 'worksheets/sheet1.xml')),
        'xl/worksheets/sheet1.xml': sheet,
    }
    parts.update(extra or {})
    return parts


PREFIXED = (
    DECL + '<x:worksheet xmlns:x="%s"><x:dimension ref="A1:B3"/><x:sheetData>'
    '<x:row r="1"><x:c r="A1" t="inlineStr"><x:is><x:t>Sheet number</x:t></x:is></x:c>'
    '<x:c r="B1" t="inlineStr"><x:is><x:t>Sheet name</x:t></x:is></x:c></x:row>'
    '<x:row r="2"><x:c r="A2" t="inlineStr"><x:is><x:t>P-1</x:t></x:is></x:c>'
    '<x:c r="B2" t="inlineStr"><x:is><x:t>Old one</x:t></x:is></x:c></x:row>'
    '<x:row r="3"><x:c r="A3" t="inlineStr"><x:is><x:t>P-2</x:t></x:is></x:c></x:row>'
    '</x:sheetData></x:worksheet>') % MAIN


def local(tag):
    return tag.rsplit('}', 1)[-1]


def read_sheet(data):
    """([(row number, attributes)], {ref: {'attrs', 'f', 'v', 'text', 'col'}}, [refs in file order])."""
    root = ET.fromstring(data)
    rows, cells, order = [], {}, []
    for row in root.iter():
        if local(row.tag) != 'row':
            continue
        rows.append((int(row.get('r')), dict(row.attrib)))
        for cell in row:
            item = {'attrs': dict(cell.attrib), 'f': None, 'v': None, 'text': None}
            for child in cell:
                if local(child.tag) in ('f', 'v'):
                    item[local(child.tag)] = child.text or ''
                elif local(child.tag) == 'is':
                    item['text'] = ''.join(t.text or '' for t in child.iter() if local(t.tag) == 't')
            cells[cell.get('r')] = item
            order.append(cell.get('r'))
    return rows, cells, order


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.template = os.path.join(self.folder, 'Template.xlsx')
        self.target = os.path.join(self.folder, 'Out.xlsx')

    def tearDown(self):
        shutil.rmtree(self.folder)

    def build(self, parts, path=None):
        path = path or self.template
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as package:
            for name, data in parts.items():
                package.writestr(name, data if isinstance(data, bytes) else data.encode('utf-8'))
        return path

    def read(self, path=None):
        with zipfile.ZipFile(path or self.target) as package:
            return dict((name, package.read(name)) for name in package.namelist())

    def text(self, name, path=None):
        return self.read(path)[name].decode('utf-8')

    def assert_well_formed(self, path=None):
        for name, data in self.read(path).items():
            if name.endswith('.xml') or name.endswith('.rels'):
                ET.fromstring(data)

    def assert_unchanged(self, before, *names):
        after = self.read()
        for name in names:
            self.assertEqual(after[name], before[name].encode('utf-8') if not isinstance(before[name], bytes)
                             else before[name], name)

    def assert_no_tmp(self):
        self.assertFalse(os.path.exists(self.target + '.tmp'))

    def assert_error(self, words, *args):
        with self.assertRaises(T.TemplateError) as caught:
            T.fill(*args)
        for word in words:
            self.assertIn(word, str(caught.exception))
        self.assert_no_tmp()
        return str(caught.exception)


def sheets(count, start=1):
    return [{'C': '%03d' % (start + i), 'D': 'Plan %d' % (start + i)} for i in range(count)]


class Describe(Base):
    def test_tidp_tab_chosen_by_its_table(self):
        self.build(tidp_parts())
        found = T.describe(self.template)
        self.assertEqual(found['tabs'], ['Cover', 'TIDP', 'Lists'])
        self.assertEqual((found['tab'], found['table'], found['header_row'], found['rows']), ('TIDP', 'TIDP', 3, 3))
        self.assertEqual([(c['header'], c['letter'], c['sample'], c['formula']) for c in found['columns']],
                         [('Document Number', 'B', 'x', True), ('Sheet Number', 'C', 'S-001', False),
                          ('Sheet Name', 'D', 'Sample plan', False), ('Status', 'E', 'WIP', False)])

    def test_plain_tab(self):
        self.build(register_parts())
        found = T.describe(self.template)
        self.assertEqual((found['tab'], found['table'], found['header_row'], found['rows']), ('Register', '', 2, 2))
        self.assertEqual([(c['header'], c['letter'], c['sample'], c['formula']) for c in found['columns']],
                         [('Sheet number', 'A', 'S1', False), ('Sheet name', 'B', 'Plan', False),
                          ('Rev', 'D', 'S1/Plan', True)])

    def test_repeated_header_and_named_tab(self):
        sheet = REGISTER.replace(inline('D2', 'Rev'), inline('D2', 'Sheet  name'))
        self.build(register_parts(sheet))
        found = T.describe(self.template, u'Register', 2)
        self.assertEqual([c['header'] for c in found['columns']], ['Sheet number', 'Sheet name', 'Sheet name (2)'])
        with self.assertRaises(T.TemplateError):
            T.describe(self.template, u'Gone')

    def test_first_tab_with_values_when_nothing_looks_like_a_list(self):
        parts = tidp_parts()
        parts['xl/tables/table1.xml'] = TABLE_XML.replace('"TIDP"', '"Other"')
        for index in range(1, 5):
            parts['xl/sharedStrings.xml'] = parts['xl/sharedStrings.xml'].replace(
                '<t>%s</t>' % STRINGS[index], '<t>Field %d</t>' % index)
        self.build(parts)
        self.assertEqual(T.describe(self.template)['tab'], 'Cover')

    def test_file_kinds(self):
        for name, word in (('a.xls', 'old .xls'), ('a.xlsm', 'macros'), ('a.xltx', 'template file'), ('a.csv', '.xlsx')):
            with self.assertRaises(T.TemplateError) as caught:
                T.describe(os.path.join(self.folder, name))
            self.assertIn(word, str(caught.exception))
        locked = os.path.join(self.folder, 'locked.xlsx')
        with open(locked, 'wb') as stream:
            stream.write(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' + b'\0' * 600)
        with self.assertRaises(T.TemplateError) as caught:
            T.describe(locked)
        self.assertIn('password', str(caught.exception))
        broken = os.path.join(self.folder, 'broken.xlsx')
        with open(broken, 'wb') as stream:
            stream.write(b'PK\x03\x04 this is not a zip')
        with self.assertRaises(T.TemplateError) as caught:
            T.describe(broken)
        self.assertIn('damaged', str(caught.exception))
        with self.assertRaises(T.TemplateError):
            T.describe(os.path.join(self.folder, 'missing.xlsx'))


class FillTidp(Base):
    def setUp(self):
        Base.setUp(self)
        self.parts = tidp_parts()
        self.build(self.parts)

    def fill(self, count, keep=('B', 'E')):
        return T.fill(self.template, self.target, u'TIDP', 3, sheets(count), set(keep))

    def test_more_rows_than_samples(self):
        before = self.read(self.template)
        self.assertEqual(self.fill(5), 5)
        self.assertEqual(self.read(self.template), before)  # a: the template is never changed
        self.assert_well_formed()
        self.assert_no_tmp()
        self.assert_unchanged(self.parts, 'xl/styles.xml', 'xl/worksheets/sheet2.xml', 'xl/worksheets/sheet3.xml',
                              'xl/media/image1.png', '_rels/.rels', 'xl/worksheets/_rels/sheet1.xml.rels')
        rows, cells, order = read_sheet(self.read()['xl/worksheets/sheet1.xml'])
        numbers = [number for number, attrs in rows]
        self.assertEqual(numbers, [1, 3, 4, 5, 6, 7, 8, 9])
        attrs = dict(rows)
        self.assertNotIn('hidden', attrs[5])  # d: hidden rows inside the list are shown
        self.assertEqual((attrs[7].get('ht'), attrs[7].get('customHeight'), attrs[7].get('spans')), ('20', '1', None))
        for row_number in range(4, 9):  # b: inline text with the style of the pattern cell
            self.assertEqual(cells['C%d' % row_number]['text'], '%03d' % (row_number - 3))
            self.assertEqual(cells['C%d' % row_number]['attrs'].get('s'), '2')
            self.assertEqual(cells['D%d' % row_number]['text'], 'Plan %d' % (row_number - 3))
            self.assertEqual(cells['E%d' % row_number]['v'], '7')  # kept constant
            self.assertIsNone(cells['B%d' % row_number]['v'])  # c: cached value dropped
            self.assertNotIn('t', cells['B%d' % row_number]['attrs'])
        self.assertEqual(cells['B7']['f'], 'C7&"-"&$C$4&"-"&Lists!A4&"-"&TIDP[[#This Row],[Sheet Name]]&"C4"')
        self.assertEqual(cells['B4']['f'], 'C4&"-"&$C$4&"-"&Lists!A1&"-"&TIDP[[#This Row],[Sheet Name]]&"C4"')
        self.assertEqual((cells['A4']['v'], cells['F4']['v'], cells['G4']['f']), ('9', '8', 'C4*2'))  # outside: untouched
        self.assertEqual(cells['C9']['text'], 'Prepared by')
        for row_number in sorted(set(int(ref[1:]) for ref in order)):
            columns = [R._column_index(ref[0]) for ref in order if int(ref[1:]) == row_number]
            self.assertEqual(columns, sorted(columns))
        sheet = self.text('xl/worksheets/sheet1.xml')
        self.assertIn('<conditionalFormatting sqref="C4:C8">', sheet)  # e
        self.assertNotIn('D5:D6', sheet)
        self.assertIn('sqref="F1:F20"', sheet)
        self.assertIn('<dataValidations count="1"><dataValidation type="textLength" sqref="C4:C8">', sheet)
        self.assertIn('<xm:sqref>E4:E8</xm:sqref>', sheet)
        self.assertIn('<ignoredError sqref="B4:B8"', sheet)
        self.assertNotIn('hyperlink', sheet)
        self.assertIn('<mergeCell ref="A1:E1"/>', sheet)
        self.assertIn('<dimension ref="A1:G9"/>', sheet)
        table = self.text('xl/tables/table1.xml')  # d
        self.assertIn('ref="B3:E8"', table)
        self.assertIn('<autoFilter ref="B3:E8"><filterColumn colId="2" hiddenButton="1"/></autoFilter>', table)
        self.assertNotIn('S-001', table)
        self.assertNotIn('sortState', table)
        self.assertIn('name="Sheet Number"', table)
        workbook = self.text('xl/workbook.xml')  # f, c
        self.assertIn('localSheetId="1">TIDP!$A$1:$G$8<', workbook)
        self.assertIn('localSheetId="0">Cover!$A$1:$G$6<', workbook)
        self.assertIn('<calcPr calcId="191029" fullCalcOnLoad="1"/>', workbook)
        names = self.read()
        self.assertNotIn('xl/calcChain.xml', names)
        self.assertNotIn('calcChain', self.text('xl/_rels/workbook.xml.rels'))
        self.assertNotIn('calcChain', self.text('[Content_Types].xml'))
        strings = [si for si in ET.fromstring(names['xl/sharedStrings.xml']) if local(si.tag) == 'si']  # h
        texts = [''.join(t.text or '' for t in si.iter() if local(t.tag) == 't') for si in strings]
        self.assertEqual(len(texts), len(STRINGS))
        for index, text in enumerate(STRINGS):
            self.assertEqual(texts[index], '' if index in (5, 6, 10, 12, 13) else text, index)
        book = R.Book(self.target).table('TIDP')
        self.assertEqual([row[0] for row in book['rows']], [4, 5, 6, 7, 8])

    def test_fewer_rows_than_samples(self):
        self.fill(2)
        self.assert_well_formed()
        rows, cells, order = read_sheet(self.read()['xl/worksheets/sheet1.xml'])
        self.assertIn((6, {'r': '6', 'spans': '1:7', 'ht': '20', 'customHeight': '1'}), rows)
        self.assertFalse([ref for ref in order if ref.endswith('6')])
        self.assertEqual(cells['C5']['text'], '002')
        sheet = self.text('xl/worksheets/sheet1.xml')
        self.assertIn('sqref="C4:C5"', sheet)
        self.assertIn('<xm:sqref>E4:E5</xm:sqref>', sheet)
        self.assertIn('<dataValidations count="1">', sheet)
        self.assertIn('<ignoredError sqref="B4:B5"', sheet)
        self.assertIn('ref="B3:E5"', self.text('xl/tables/table1.xml'))
        self.assertIn('TIDP!$A$1:$G$5<', self.text('xl/workbook.xml'))

    def test_one_row(self):
        self.fill(1)
        self.assert_well_formed()
        sheet = self.text('xl/worksheets/sheet1.xml')
        self.assertIn('<conditionalFormatting sqref="C4">', sheet)
        self.assertIn('<xm:sqref>E4</xm:sqref>', sheet)
        self.assertIn('ref="B3:E4"', self.text('xl/tables/table1.xml'))
        self.assertIn('TIDP!$A$1:$G$4<', self.text('xl/workbook.xml'))
        self.assertEqual(R.Book(self.target).table('TIDP')['rows'][0][1][1:3], ['001', 'Plan 1'])

    def test_texts_come_back_as_written(self):
        odd = ['A & B <c>', ' lead', 'two\nlines', '_x000a_ stays', '001', 'tab\there', 'x' * 300]
        values = [{'C': text, 'D': 'n'} for text in odd]
        T.fill(self.template, self.target, u'TIDP', 3, values[:5], set())
        rows = R.Book(self.target).table('TIDP')['rows']
        self.assertEqual([row[1][1] for row in rows], odd[:5])
        self.assertEqual([row[1][0] for row in rows], [''] * 5)  # neither kept nor written: empty with its style
        _, cells, _ = read_sheet(self.read()['xl/worksheets/sheet1.xml'])
        self.assertEqual(cells['B4']['attrs'], {'r': 'B4', 's': '2'})

    def test_footer_under_the_list(self):
        message = self.assert_error(['Row 9', 'above the list', 'more empty rows'],
                                    self.template, self.target, u'TIDP', 3, sheets(6), set())
        self.assertNotIn('\n', message)
        self.assertFalse(os.path.exists(self.target))

    def test_another_table_under_the_list(self):
        parts = tidp_parts()
        parts['xl/worksheets/sheet1.xml'] = TIDP_SHEET.replace(inline('C9', 'Prepared by'), '').replace(
            '<tablePart r:id="rId1"/>', '<tablePart r:id="rId1"/><tablePart r:id="rId3"/>').replace(
            'tableParts count="1"', 'tableParts count="2"')
        parts['xl/worksheets/_rels/sheet1.xml.rels'] = rels(
            ('rId1', 'table', '../tables/table1.xml'), ('rId2', 'hyperlink', 'https://example.com/a'),
            ('rId3', 'table', '../tables/table2.xml'))
        parts['xl/tables/table2.xml'] = TABLE_XML.replace('"TIDP"', '"Other"').replace('B3:E6', 'D8:E9').replace(
            'id="1"', 'id="2"')
        self.build(parts)
        self.assert_error(['Row 8', 'another table'], self.template, self.target, u'TIDP', 3, sheets(5), set())
        self.assertEqual(T.fill(self.template, self.target, u'TIDP', 3, sheets(4), set()), 4)

    def test_totals_row(self):
        parts = tidp_parts()
        parts['xl/tables/table1.xml'] = TABLE_XML.replace('totalsRowShown="0"', 'totalsRowCount="1"')
        self.build(parts)
        self.assert_error(['Total Row'], self.template, self.target, u'TIDP', 3, sheets(2), set())
        with self.assertRaises(T.TemplateError):
            T.describe(self.template)

    def test_array_formulas(self):
        for old, new in (('<f>C4&amp;', '<f t="array" ref="B4">C4&amp;'),
                         ('<c r="B4" s="2" t="str">', '<c r="B4" s="2" cm="1">')):
            parts = tidp_parts()
            parts['xl/worksheets/sheet1.xml'] = TIDP_SHEET.replace(old, new, 1)
            self.build(parts)
            self.assert_error(['Document Number', '(B)', 'array formula'], self.template, self.target, u'TIDP', 3,
                              sheets(2), set(['B']))
            self.assertEqual(T.fill(self.template, self.target, u'TIDP', 3, sheets(2), set()), 2)  # not kept: no problem

    def test_wrong_calls(self):
        self.assert_error(['no sheets'], self.template, self.target, u'TIDP', 3, [], set())
        self.assert_error(['template itself'], self.template, self.template.upper(), u'TIDP', 3, sheets(1), set())
        self.assert_error(['Column H'], self.template, self.target, u'TIDP', 3, [{'H': 'x'}], set())
        self.assert_error(['Column A'], self.template, self.target, u'TIDP', 3, sheets(1), set(['A']))
        self.assert_error(['.xlsx'], self.template, self.target[:-1], u'TIDP', 3, sheets(1), set())
        self.assertFalse(os.path.exists(self.target))

    def test_target_open_in_excel(self):
        with open(self.target, 'wb') as stream:
            stream.write(b'old')
        real = os.rename

        def locked(path, new):
            if os.path.normcase(path) == os.path.normcase(self.target):
                raise PermissionError(13, 'in use')
            real(path, new)
        with mock.patch.object(T.os, 'rename', side_effect=locked):
            self.assert_error(['Out.xlsx', 'Close it in Excel'], self.template, self.target, u'TIDP', 3, sheets(2), set())
        with open(self.target, 'rb') as stream:
            self.assertEqual(stream.read(), b'old')
        self.assertEqual(self.fill(2), 2)  # replaces an existing file that is not open
        self.assertEqual(sorted(os.listdir(self.folder)), ['Out.xlsx', 'Template.xlsx'])

    def test_old_file_survives_a_failed_replacement(self):
        with open(self.target, 'wb') as stream:
            stream.write(b'old')
        real = os.rename

        def broken(path, new):
            if path.endswith('.tmp'):
                raise PermissionError(13, 'scanned')
            real(path, new)
        with mock.patch.object(T.os, 'rename', side_effect=broken):
            self.assert_error(['could not be written'], self.template, self.target, u'TIDP', 3, sheets(2), set())
        with open(self.target, 'rb') as stream:
            self.assertEqual(stream.read(), b'old')
        self.assertEqual(sorted(os.listdir(self.folder)), ['Out.xlsx', 'Template.xlsx'])

    def test_template_reached_by_another_path(self):
        with mock.patch.object(T, 'to_unc', side_effect=lambda path: path.lower().replace('out.xlsx', 'template.xlsx')):
            self.assert_error(['template itself'], self.template, self.target, u'TIDP', 3, sheets(1), set())

    def edit(self, name, *pairs):
        for old, new in pairs:
            self.assertIn(old, self.parts[name])
            self.parts[name] = self.parts[name].replace(old, new)
        self.build(self.parts)

    def test_rules_that_also_cover_other_columns(self):
        self.edit('xl/worksheets/sheet1.xml', ('sqref="C4:C6 D5"', 'sqref="A4:F6"'), ('sqref="D5:D6"', 'sqref="A5:F6"'))
        self.fill(5)
        sheet = self.text('xl/worksheets/sheet1.xml')
        self.assertIn('sqref="A4:A6 B4:E8 F4:F6"', sheet)
        self.assertIn('sqref="A5:F6"', sheet)

    def test_merge_with_a_cell_beside_the_list(self):
        for ref in ('A5:B5', 'E4:G4'):
            self.parts = tidp_parts()
            self.edit('xl/worksheets/sheet1.xml', ('<mergeCell ref="A1:E1"/>', '<mergeCell ref="%s"/>' % ref))
            self.assert_error([ref, 'Unmerge'], self.template, self.target, u'TIDP', 3, sheets(2), set())

    def test_print_area_beside_or_below_the_list(self):
        for area, wanted in (('TIDP!$F$1:$G$6', 'TIDP!$F$1:$G$6'), ('TIDP!$A$1:$G$7,TIDP!$F$1:$G$6',
                             'TIDP!$A$1:$G$8,TIDP!$F$1:$G$6'), ('TIDP!$A$1:$G$20', 'TIDP!$A$1:$G$20')):
            self.parts = tidp_parts()
            self.edit('xl/workbook.xml', ('TIDP!$A$1:$G$6', area))
            self.fill(5)
            self.assertIn('>%s<' % wanted, self.text('xl/workbook.xml'))

    def test_formula_escapes_stay(self):
        self.edit('xl/worksheets/sheet1.xml', ('<f>C4&amp;', '<f>"_x005F_x0041_ _x0007_"&amp;C4&amp;'))
        self.fill(2)
        self.assertIn('<f>"_x005F_x0041_ _x0007_"&amp;C5&amp;', self.text('xl/worksheets/sheet1.xml'))

    def test_tags_closed_in_full(self):
        self.edit('xl/worksheets/sheet1.xml', ('<dimension ref="A1:G9"/>', '<dimension ref="A1:G9"></dimension>'))
        self.edit('xl/_rels/workbook.xml.rels', ('Target="calcChain.xml"/>', 'Target="calcChain.xml"></Relationship>'))
        self.edit('[Content_Types].xml', ('calcChain+xml"/>', 'calcChain+xml"></Override>'))
        self.fill(2)
        self.assert_well_formed()
        self.assertNotIn('calcChain', self.text('[Content_Types].xml') + self.text('xl/_rels/workbook.xml.rels'))

    def test_row_with_a_note_beside_the_list_keeps_its_height(self):
        self.edit('xl/worksheets/sheet1.xml', ('<row r="9">', '<row r="7" ht="60" customHeight="1">' + inline('G7', 'note') +
                                               '</row><row r="9">'))
        self.fill(5)
        rows, cells, _ = read_sheet(self.read()['xl/worksheets/sheet1.xml'])
        self.assertEqual((dict(rows)[7]['ht'], dict(rows)[8]['ht'], cells['G7']['text']), ('60', '20', 'note'))

    def test_read_back_failure_leaves_nothing(self):
        with mock.patch.object(T, '_row_values', return_value=['?'] * 4):
            self.assert_error(['did not read back'], self.template, self.target, u'TIDP', 3, sheets(2), set())
        self.assertFalse(os.path.exists(self.target))


class FillPlain(Base):
    def test_plain_list_with_shared_formula_merges_and_filter(self):
        parts = register_parts()
        self.build(parts)
        values = [{'A': 'N%d' % i, 'B': 'Name %d' % i} for i in range(1, 6)]
        self.assertEqual(T.fill(self.template, self.target, u'Register', 2, values, set(['D'])), 5)
        self.assert_well_formed()
        names = self.read()
        self.assertNotIn('xl/sharedStrings.xml', names)
        rows, cells, _ = read_sheet(names['xl/worksheets/sheet1.xml'])
        attrs = dict(rows)
        self.assertEqual([number for number, unused in rows], [1, 2, 3, 4, 5, 6, 7, 8])
        self.assertEqual(attrs[3], {'r': '3', 'spans': '1:5', 's': '4', 'customFormat': '1'})
        self.assertEqual(attrs[5], {'r': '5', 's': '4', 'customFormat': '1'})  # self-closing row takes the pattern
        self.assertEqual(attrs[7], {'r': '7', 's': '4', 'customFormat': '1'})
        self.assertEqual((cells['D3']['f'], cells['D7']['f']), ('A3&"/"&B3', 'A7&"/"&B7'))  # shared -> plain
        self.assertNotIn('t', cells['D3']['attrs'])
        self.assertEqual((cells['E3']['f'], cells['E4']['f']), ('B3&"/"&C3', 'B4&"/"&C4'))  # orphans keep their formula
        self.assertEqual(cells['E4']['v'], 'x')
        self.assertEqual(cells['C6']['attrs'], {'r': 'C6', 's': '1'})
        self.assertEqual(cells['A8']['text'], 'Total')
        sheet = names['xl/worksheets/sheet1.xml'].decode('utf-8')
        self.assertNotIn('si="0"', sheet)
        self.assertIn('<autoFilter ref="A2:D7"/>', sheet)
        self.assertIn('<mergeCells count="7"><mergeCell ref="A1:D1"/><mergeCell ref="B2:C2"/><mergeCell ref="B3:C3"/>'
                      '<mergeCell ref="B4:C4"/><mergeCell ref="B5:C5"/><mergeCell ref="B6:C6"/><mergeCell ref="B7:C7"/>'
                      '</mergeCells>', sheet)
        self.assertIn('<dimension ref="A1:E8"/>', sheet)
        workbook = names['xl/workbook.xml'].decode('utf-8')
        self.assertIn('>Register!$A$2:$D$7<', workbook)
        self.assertIn('</definedNames><calcPr fullCalcOnLoad="1"/><extLst>', workbook)
        grid = dict(R.Book(self.target).grid('Register'))
        self.assertEqual(grid[7][:2], ['N5', 'Name 5'])

    def test_filter_over_an_empty_row(self):
        parts = register_parts(REGISTER.replace('<autoFilter ref="A2:D4">', '<autoFilter ref="A2:D5">'))
        parts['xl/workbook.xml'] = parts['xl/workbook.xml'].replace('$D$4', '$D$5')
        self.build(parts)
        T.fill(self.template, self.target, u'Register', 2, [{'A': str(i)} for i in range(4)], set())
        self.assertIn('<autoFilter ref="A2:D6"/>', self.text('xl/worksheets/sheet1.xml'))
        self.assertIn('>Register!$A$2:$D$6<', self.text('xl/workbook.xml'))

    def test_fewer_rows_drop_old_merges(self):
        self.build(register_parts())
        T.fill(self.template, self.target, u'Register', 2, [{'A': 'only'}], set())
        sheet = self.text('xl/worksheets/sheet1.xml')
        self.assertIn('<mergeCells count="3"><mergeCell ref="A1:D1"/><mergeCell ref="B2:C2"/><mergeCell ref="B3:C3"/>'
                      '</mergeCells>', sheet)
        self.assertIn('<autoFilter ref="A2:D3"/>', sheet)
        _, cells, _ = read_sheet(self.read()['xl/worksheets/sheet1.xml'])
        self.assertNotIn('A4', cells)
        self.assertEqual(cells['E4']['f'], 'B4&"/"&C4')
        self.assertEqual(cells['D3']['attrs'], {'r': 'D3', 's': '1'})  # not kept, no value: empty with its style

    def test_footer_and_merge_under_the_list(self):
        self.build(register_parts())
        values = [{'A': str(i)} for i in range(6)]
        self.assert_error(['Row 8', 'a value'], self.template, self.target, u'Register', 2, values, set())
        sheet = REGISTER.replace('<mergeCell ref="B4:C4"/>', '<mergeCell ref="B4:C4"/><mergeCell ref="A6:B6"/>').replace(
            'count="4"', 'count="5"')
        self.build(register_parts(sheet))
        self.assert_error(['Row 6', 'merged cells'], self.template, self.target, u'Register', 2, values[:4], set())
        sheet = REGISTER.replace('<mergeCell ref="B4:C4"/>', '<mergeCell ref="B4:C5"/>')
        self.build(register_parts(sheet))
        self.assert_error(['B4:C5', 'Unmerge'], self.template, self.target, u'Register', 2, values[:1], set())

    def test_prefixed_sheet(self):
        self.build(register_parts(PREFIXED))
        found = T.describe(self.template)
        self.assertEqual((found['header_row'], found['rows']), (1, 2))
        T.fill(self.template, self.target, u'Register', 1, [{'A': 'Q-%d' % i, 'B': 'N'} for i in range(4)], set())
        self.assert_well_formed()
        sheet = self.text('xl/worksheets/sheet1.xml')
        self.assertIn('<x:dimension ref="A1:B5"/>', sheet)
        self.assertIn('<x:row r="5"><x:c r="A5" t="inlineStr"><x:is><x:t>Q-3</x:t></x:is></x:c>', sheet)
        self.assertNotIn('Old one', sheet)
        grid = R.Book(self.target).grid('Register')
        self.assertEqual([values[:2] for unused, values in grid][1:], [['Q-%d' % i, 'N'] for i in range(4)])

    def test_quick_with_many_cells(self):
        header = ''.join(inline(R_letter(i) + '1', 'Head %d' % i) for i in range(10))
        body = ''.join('<row r="%d">%s</row>' % (n, inline('A%d' % n, 'old')) for n in range(2, 4))
        empty = ''.join('<row r="%d" spans="1:10">%s</row>' % (n, ''.join('<c r="%s%d" s="1"/>' % (R_letter(i), n)
                                                                         for i in range(10))) for n in range(4, 20000))
        sheet = DECL + '<worksheet %s><sheetData><row r="1">%s</row>%s%s</sheetData></worksheet>' % (NS, header, body, empty)
        self.build(register_parts(sheet))
        values = [dict((R_letter(i), 'v%d-%d' % (n, i)) for i in range(10)) for n in range(12000)]
        started = time.time()
        self.assertEqual(T.fill(self.template, self.target, u'Register', 1, values, set()), 12000)
        self.assertLess(time.time() - started, 30)
        grid = R.Book(self.target).grid('Register')
        self.assertEqual(len(grid), 12001)
        self.assertEqual(grid[-1][1][9], 'v11999-9')


def R_letter(index):
    return T._letters(index)


class Formulas(unittest.TestCase):
    def test_fill_down(self):
        shift = T._shift_formula
        self.assertEqual(shift('A1+$A$1+A$1+$A1', 2, 0), 'A3+$A$1+A$1+$A3')
        self.assertEqual(shift("Sheet2!B2+'My tab'!C3+'It''s A1'!$D$4", 1, 0), "Sheet2!B3+'My tab'!C4+'It''s A1'!$D$4")
        self.assertEqual(shift('"A1"&TIDP[[#This Row],[A1]]&T[@B2]', 5, 0), '"A1"&TIDP[[#This Row],[A1]]&T[@B2]')
        self.assertEqual(shift('SUM(3:4)+SUM($3:4)+LOG10(A1)+_xlfn.CONCAT(A1:B2)', 1, 0),
                         'SUM(4:5)+SUM($3:5)+LOG10(A2)+_xlfn.CONCAT(A2:B3)')
        self.assertEqual(shift('A1+1.5E3+TRUE', 1, 1), 'B2+1.5E3+TRUE')
        self.assertEqual(shift('A1', -1, 0), '#REF!')
        self.assertEqual(shift('XFD1+A1', 0, 1), '#REF!+B1')

    def test_names_and_columns(self):
        shift = T._shift_formula
        self.assertEqual(shift(u"TIDP[[#This Row],[Ref'] A1]]&C4", 1, 0), u"TIDP[[#This Row],[Ref'] A1]]&C5")
        self.assertEqual(shift(u'ZZZ1+C4', 1, 1), u'ZZZ1+D5')
        self.assertEqual(shift(u'Caf\u00e9A1*2+\u0645\u062c\u0645\u0648\u0639B4+B4', 1, 0),
                         u'Caf\u00e9A1*2+\u0645\u062c\u0645\u0648\u0639B4+B5')
        self.assertEqual(shift(u'VLOOKUP(A4,A:$Z,2)+SUM(B:B)', 1, 1), u'VLOOKUP(B5,B:$Z,2)+SUM(C:C)')
        self.assertEqual(shift(u'VLOOKUP(A4,A:Z,2)', 1, 0), u'VLOOKUP(A5,A:Z,2)')

    def test_ranges(self):
        self.assertEqual(T._area('C4:AG12'), (2, 4, 32, 12))
        self.assertEqual(T._area('$A$1'), (0, 1, 0, 1))
        self.assertEqual(T._area('A:B'), (0, 1, 1, T.MAX_ROW))
        self.assertEqual(T._ref(2, 4, 2, 4), 'C4')
        self.assertEqual([T._letters(i) for i in (0, 25, 26, 701, 702)], ['A', 'Z', 'AA', 'ZZ', 'AAA'])


if __name__ == '__main__':
    unittest.main()
