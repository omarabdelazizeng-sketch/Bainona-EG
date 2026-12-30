# -*- coding: utf-8 -*-
"""Write sheets into a copy of the user's own formatted workbook (.xlsx). Pure Python: no Revit or WPF.

describe() reads the layout of the template (a TIDP or any list); fill() writes one row per sheet into a copy.
The package is edited as XML text and never re-serialised: parts that need no change are copied byte for byte,
so logos, styles, drop-down lists and lookup tabs stay as they are. The template itself is only read.
"""
import io
import os
import posixpath
import re
import zipfile

from ssn_excel_plan import plain
from ssn_link_logic import HEADER_ROWS, TABLE, find_header_row, headers_of, looks_like_list
from ssn_link_reader import (MAX_COLUMNS, _CELL_REF_RE, _RELATION_RE, _STRING_RE, _TABLE_RE, _TAB_RE, _VALUE_RE,
                             _ENTITY_RE, _PyParts, _attribute, _cell_formats, _column_index, _entity, _open,
                             _rich_text, _row_values, to_unc)

try:
    text_type = unicode
except NameError:
    text_type = str

MAX_ROW, MAX_COL = 1048576, 16384
UNSUPPORTED = u'This workbook stores its rows in an unsupported way. Open it in Excel, save it, and try again.'
_LETTERS = u'ABCDEFGHIJKLMNOPQRSTUVWXYZ'


class TemplateError(Exception):
    """A message the user can act on."""


def _full_re(name):
    """One element: prefix (group 1), attributes (2), content (3, None when self-closing)."""
    return re.compile(u'<((?:\\w+:)?)' + name + u'(?=[\\s>/])([^>]*?)(?:/>|>(.*?)</\\1' + name + u'\\s*>)', re.DOTALL)


_SHEET_DATA_RE = re.compile(u'<((?:\\w+:)?)sheetData(?=[\\s>/])[^>]*?(/?)>')
_ROW_RE = _full_re(u'row')
_CELL_RE = _full_re(u'c')
_F_RE = _full_re(u'f{1}')  # the <f> element; written so validate.py does not read it as an f-string
_FILLED_RE = re.compile(u'<(?:\\w+:)?(?:v|f|is)(?=[\\s>/])')
_S_CELL_RE = re.compile(u'<(?:\\w+:)?c\\s[^>]*?\\st="s"[^>]*>\\s*<(?:\\w+:)?v>\\s*([0-9]+)\\s*<')
_DIMENSION_RE = _full_re(u'dimension')
_MERGES_RE = _full_re(u'mergeCells')
_MERGE_RE = re.compile(u'<(?:\\w+:)?mergeCell(?=[\\s>/])([^>]*?)/?>')
_AUTOFILTER_RE = _full_re(u'autoFilter')
_FILTER_COLUMN_RE = _full_re(u'filterColumn')
_SORT_RE = _full_re(u'sortState')
_HYPERLINK_RE = _full_re(u'hyperlink')
_SQREF_ELEMENTS = [_full_re(name) for name in
                   (u'conditionalFormatting', u'dataValidation', u'ignoredError', u'protectedRange')]
_CONTAINERS = [(_full_re(outer), re.compile(u'<(?:\\w+:)?' + inner + u'(?=[\\s>/])')) for outer, inner in
               ((u'dataValidations', u'dataValidation'), (u'conditionalFormattings', u'conditionalFormatting'),
                (u'ignoredErrors', u'ignoredError'), (u'protectedRanges', u'protectedRange'),
                (u'hyperlinks', u'hyperlink'))]
_SQREF_CHILD_RE = re.compile(u'(<(?:\\w+:)?sqref>)([^<]*)(</(?:\\w+:)?sqref>)')
_EMPTY_EXT_RE = re.compile(u'<((?:\\w+:)?)ext(?=[\\s>])[^>]*>\\s*</\\1ext\\s*>')
_EMPTY_EXTLST_RE = re.compile(u'<((?:\\w+:)?)extLst(?=[\\s>])[^>]*>\\s*</\\1extLst\\s*>')
_DEFINED_NAME_RE = _full_re(u'definedName')
_CALC_PR_RE = re.compile(u'<((?:\\w+:)?)calcPr(?=[\\s>/])([^>]*?)(/?>)')
_AFTER_CALC_RE = re.compile(u'<(?:\\w+:)?(?:oleSize|customWorkbookViews|pivotCaches|smartTagPr|smartTagTypes|'
                            u'webPublishing|fileRecoveryPr|webPublishObjects|extLst)(?=[\\s>/])|</(?:\\w+:)?workbook\\s*>')
_ROOT_RE = re.compile(u'<((?:\\w+:)?)(?:workbook|sst)(?=[\\s>])')
_OVERRIDE_RE = _full_re(u'Override')
_WHOLE_RELATION_RE = _full_re(u'Relationship')
_AREA_RE = re.compile(u"'(?:[^']|'')*'|((\\$?[A-Za-z]{0,3}\\$?[0-9]+):(\\$?[A-Za-z]{0,3}\\$?))([0-9]+)(?![0-9])")
_SIDE_RE = re.compile(u'^\\$?([A-Za-z]{0,3})\\$?([0-9]{0,7})$')
_ESCAPED_X_RE = re.compile(u'_(x[0-9A-Fa-f]{4}_)')
# Strings, quoted tab names, [structured references] and names are skipped whole; A1 cells, 3:5 rows and A:B columns move.
_FORMULA_RE = re.compile(
    u'"(?:[^"]|"")*"'
    u"|'(?:[^']|'')*'"
    u"|\\[(?:'.|[^\\[\\]']|\\[(?:'.|[^\\[\\]']|\\[(?:'.|[^\\[\\]'])*\\])*\\])*\\]"  # ' escapes a bracket in a header
    u'|(?<![\\w.$])(\\$?)([A-Za-z]{1,3})(\\$?)([0-9]{1,7})(?![\\w(!.\\[])'
    u'|(?<![\\w.$:])(\\$?)([0-9]{1,7}):(\\$?)([0-9]{1,7})(?![\\w(!.:])'
    u'|(?<![\\w.$:])(\\$?)([A-Za-z]{1,3}):(\\$?)([A-Za-z]{1,3})(?![\\w(!.:])'
    u'|(?:[^\\W\\d]|\\\\)[\\w.?\\\\]*', re.UNICODE)

_ATTRS = {}


def _attr_re(name):
    pattern = _ATTRS.get(name)
    if pattern is None:
        pattern = _ATTRS[name] = re.compile(u'\\s' + name + u'="[^"]*"')
    return pattern


def _set_attr(attrs, name, value):
    new = u' {0}="{1}"'.format(name, value)
    pattern = _attr_re(name)
    if pattern.search(attrs):
        return pattern.sub(lambda match: new, attrs, 1)
    return attrs + new


def _drop_attr(attrs, name):
    return _attr_re(name).sub(u'', attrs)


def _escape(text):
    return text.replace(u'&', u'&amp;').replace(u'<', u'&lt;').replace(u'>', u'&gt;')


def _formula_text(text):
    """A formula without its XML entities; _x0041_ is not an escape there and stays."""
    return _ENTITY_RE.sub(_entity, text or u'')


def _letters(index):
    text, index = u'', index + 1
    while index:
        index, rest = divmod(index - 1, 26)
        text = _LETTERS[rest] + text
    return text


def _area(text):
    """(first col, first row, last col, last row), columns from 0; None when unreadable."""
    sides = (text or u'').strip().split(u':')
    if len(sides) > 2:
        return None
    found = []
    for side in sides:
        match = _SIDE_RE.match(side)
        if match is None or not (match.group(1) or match.group(2)):
            return None
        found.append(match)
    start, end = found[0], found[-1]
    return (_column_index(start.group(1)) if start.group(1) else 0, int(start.group(2)) if start.group(2) else 1,
            _column_index(end.group(1)) if end.group(1) else MAX_COL - 1,
            int(end.group(2)) if end.group(2) else MAX_ROW)


def _ref(first_col, first_row, last_col, last_row):
    start = _letters(first_col) + text_type(first_row)
    if (first_col, first_row) == (last_col, last_row):
        return start
    return start + u':' + _letters(last_col) + text_type(last_row)


def _shift_formula(text, rows, cols):
    """The formula as Excel fills it rows down and cols right."""
    def move(match):
        if match.group(2):
            letters, row = match.group(2), int(match.group(4))
            if _column_index(letters) >= MAX_COL:
                return match.group(0)  # A name such as ZZZ1.
            if not match.group(3):
                row += rows
            if not match.group(1) and cols:
                column = _column_index(letters) + cols
                if not 0 <= column < MAX_COL:
                    return u'#REF!'
                letters = _letters(column)
            if not 1 <= row <= MAX_ROW:
                return u'#REF!'
            return match.group(1) + letters + match.group(3) + text_type(row)
        if match.group(6):
            first, last = int(match.group(6)), int(match.group(8))
            first += 0 if match.group(5) else rows
            last += 0 if match.group(7) else rows
            if not (1 <= first <= MAX_ROW and 1 <= last <= MAX_ROW):
                return u'#REF!'
            return u'{0}{1}:{2}{3}'.format(match.group(5), first, match.group(7), last)
        if match.group(10) and cols:
            sides = []
            for fixed, letters in ((match.group(9), match.group(10)), (match.group(11), match.group(12))):
                column = _column_index(letters) + (0 if fixed else cols)
                if not 0 <= column < MAX_COL:
                    return u'#REF!'
                sides.append(fixed + _letters(column))
            return u':'.join(sides)
        return match.group(0)
    return _FORMULA_RE.sub(move, text) if rows or cols else text


# ==================================================================== the package
def _resolve(base, target):
    return target.lstrip(u'/') if target.startswith(u'/') else posixpath.normpath(posixpath.join(base, target))


def _check_kind(path):
    extension = os.path.splitext(path or u'')[1].lower()
    if extension == u'.xls':
        raise TemplateError(u'This is an old .xls workbook. Open it in Excel, save it as .xlsx and choose that file.')
    if extension in (u'.xlsm', u'.xlsb'):
        raise TemplateError(u'Workbooks with macros cannot be a template. Save a copy as .xlsx (Excel Workbook) and '
                            u'choose that file.')
    if extension in (u'.xltx', u'.xltm'):
        raise TemplateError(u'This is an Excel template file. Open it, save it as .xlsx and choose that file.')
    if extension != u'.xlsx':
        raise TemplateError(u'Choose an Excel workbook (.xlsx).')
    if not os.path.isfile(path):
        raise TemplateError(u'The workbook cannot be reached: {0}'.format(path))


def _unreadable(path):
    try:
        with io.open(path, 'rb') as stream:
            head = stream.read(4)
    except EnvironmentError:
        head = b''
    if head == b'\xd0\xcf\x11\xe0':
        return (u'"{0}" is protected with a password (or is an old .xls file renamed). Remove the password in Excel '
                u'(File > Info > Protect Workbook), save it as .xlsx and try again.'.format(os.path.basename(path)))
    return u'"{0}" could not be opened as an Excel workbook: the file is damaged. Open it in Excel, save it again and ' \
           u'try again.'.format(os.path.basename(path))


class _Book(object):
    """One saved version of the workbook, read into memory (also while it is open in Excel)."""

    def __init__(self, path):
        _check_kind(path)
        try:
            self.parts = _open(path)
        except Exception:  # not a zip: encrypted, renamed or damaged
            raise TemplateError(_unreadable(path))
        try:
            self._load()
        except TemplateError:
            self.parts.close()
            raise
        except Exception:  # a part that should be there is missing or unreadable
            self.parts.close()
            raise TemplateError(_unreadable(path))

    def _load(self):
        self.names = set(self.parts.names)
        if u'xl/workbook.xml' not in self.names:
            raise TemplateError(u'This file is not an Excel workbook (.xlsx).')
        self.workbook = self.parts.text(u'xl/workbook.xml')
        self.rels = self.parts.text(u'xl/_rels/workbook.xml.rels')
        targets = {}
        for match in _RELATION_RE.finditer(self.rels):
            targets[_attribute(match.group(1), u'Id')] = _resolve(u'xl', _attribute(match.group(1), u'Target'))
        self.tabs = []
        for position, match in enumerate(_TAB_RE.finditer(self.workbook)):
            part = targets.get(_attribute(match.group(1), u'(?:\\w+:)?id'), u'')
            if part.startswith(u'xl/worksheets/') and part in self.names:
                self.tabs.append((_attribute(match.group(1), u'name'), part, position))
        self.from_1904 = bool(re.search(u'date1904="(1|true)"', self.workbook))
        self._strings = self._formats = None
        self._sheets, self._tables = {}, {}

    def text(self, name):
        return self.parts.text(name)

    def strings(self):
        if self._strings is None:
            self._strings = ([_rich_text(m.group(2)) for m in _STRING_RE.finditer(self.text(u'xl/sharedStrings.xml'))]
                             if u'xl/sharedStrings.xml' in self.names else [])
        return self._strings

    def formats(self):
        if self._formats is None:
            self._formats = _cell_formats(self.parts)
        return self._formats

    def sheet(self, part):
        if part not in self._sheets:
            self._sheets[part] = _Sheet(self.text(part))
        return self._sheets[part]

    def tables(self, part):
        """[{'part', 'xml', 'head', 'name', 'area', 'totals', 'header'}] of one tab."""
        if part in self._tables:
            return self._tables[part]
        found = []
        rels = posixpath.join(posixpath.dirname(part), u'_rels', posixpath.basename(part) + u'.rels')
        if rels in self.names:
            for match in _RELATION_RE.finditer(self.text(rels)):
                if not _attribute(match.group(1), u'Type').endswith(u'/table'):
                    continue
                target = _resolve(posixpath.dirname(part), _attribute(match.group(1), u'Target'))
                if target not in self.names:
                    continue
                xml = self.text(target)
                head = _TABLE_RE.search(xml)
                area = _area(_attribute(head.group(1), u'ref')) if head else None
                if area is None:
                    continue
                totals = _attribute(head.group(1), u'totalsRowCount')
                found.append({'part': target, 'xml': xml, 'head': head, 'area': area,
                              'name': _attribute(head.group(1), u'displayName') or _attribute(head.group(1), u'name'),
                              'totals': int(totals) if totals.isdigit() else 0,
                              'header': _attribute(head.group(1), u'headerRowCount') != u'0'})
        self._tables[part] = found
        return found

    def close(self):
        self.parts.close()


class _Sheet(object):
    """The rows of one worksheet, found in one pass: (number, attributes, content or None, start, end)."""

    def __init__(self, xml):
        match = _SHEET_DATA_RE.search(xml)
        if match is None:
            raise TemplateError(UNSUPPORTED)
        self.xml, self.prefix = xml, match.group(1)
        self.start = self.end = match.end()
        if not match.group(2):
            self.end = xml.rfind(u'</' + self.prefix + u'sheetData')
            if self.end < self.start:
                raise TemplateError(UNSUPPORTED)
        self.inner = xml[self.start:self.end]
        self.rows, self.index, last = [], {}, 0
        for row in _ROW_RE.finditer(self.inner):
            number = _attribute(row.group(2), u'r')
            if not number.isdigit() or int(number) <= last:
                raise TemplateError(UNSUPPORTED)
            last = int(number)
            self.index[last] = len(self.rows)
            self.rows.append((last, row.group(2), row.group(3), row.start(), row.end()))

    def row(self, number):
        position = self.index.get(number)
        return None if position is None else self.rows[position]


def _cells(body):
    """[(column, attributes, content or None, whole element)] in column order."""
    found = []
    if not body:
        return found
    for cell in _CELL_RE.finditer(body):
        at = _CELL_REF_RE.match(_attribute(cell.group(2), u'r'))
        if at is None:
            raise TemplateError(UNSUPPORTED)
        found.append((_column_index(at.group(1)), cell.group(2), cell.group(3), cell.group(0)))
    return found


def _filled(body):
    return bool(body) and _FILLED_RE.search(body) is not None


def _has_value(row, first, last):
    if row is None or not row[2]:
        return False
    for cell in _cells(row[2]):
        if first <= cell[0] <= last and _filled(cell[2]):
            return True
    return False


def _values(book, row, first, width):
    if row is None or not row[2]:
        return [u''] * width
    return _row_values(row[2], first, width, book.strings(), book.formats(), book.from_1904)


def _grid(book, sheet):
    """The first rows with a value, as ssn_link_logic reads them."""
    grid = []
    for row in sheet.rows:
        if not row[2] or u'</' not in row[2]:
            continue
        values = _values(book, row, 0, MAX_COLUMNS)
        if any(value.strip() for value in values):
            grid.append((row[0], values))
            if len(grid) >= HEADER_ROWS:
                break
    return grid


def _table_headers(book, sheet, table):
    first, top, last = table['area'][0], table['area'][1], table['area'][2]
    values = _values(book, sheet.row(top), first, last - first + 1)
    return [(text, index + first) for text, index in headers_of(values)]


def _looks_like_list(book, sheet, table):
    values = _values(book, sheet.row(table['area'][1]), table['area'][0], table['area'][2] - table['area'][0] + 1)
    return looks_like_list([(table['area'][1], values)])


def _tidp(tables):
    for table in tables:
        if table['header'] and table['name'].lower() == TABLE.lower():
            return table
    return None


def _choose_tab(book):
    for tab in book.tabs:
        if _tidp(book.tables(tab[1])):
            return tab
    for tab in book.tabs:
        sheet = book.sheet(tab[1])
        for table in book.tables(tab[1]):
            if table['header'] and _looks_like_list(book, sheet, table):
                return tab
        grid = _grid(book, sheet)
        if grid and looks_like_list(grid):
            return tab
    for tab in book.tabs:
        if _grid(book, book.sheet(tab[1])):
            return tab
    raise TemplateError(u'Every tab of this workbook is empty. Add the header row of your list and try again.')


def _choose_header(book, tab, sheet, tables, header_row):
    usable = [table for table in tables if table['header']]
    if header_row:
        header_row = int(header_row)
        for table in usable:
            if table['area'][1] == header_row:
                return header_row, table
        return header_row, None
    table = _tidp(usable)
    if table is None:
        for candidate in usable:
            if _looks_like_list(book, sheet, candidate):
                table = candidate
                break
    if table is not None:
        return table['area'][1], table
    grid = _grid(book, sheet)
    if grid and (looks_like_list(grid) or not usable):
        return find_header_row(grid), None
    if usable:
        return usable[0]['area'][1], usable[0]
    raise TemplateError(u'The tab "{0}" is empty. Choose the tab that holds your list.'.format(tab))


def _layout(book, tab, header_row):
    """Where the list is: tab, table, header row, list columns, old list rows, pattern row."""
    if not book.tabs:
        raise TemplateError(u'This workbook has no worksheet.')
    if tab:
        found = [item for item in book.tabs if item[0] == tab]
        if not found:
            raise TemplateError(u'The workbook has no tab "{0}" any more. Choose the tab again.'.format(tab))
        tab_name, part, position = found[0]
    else:
        tab_name, part, position = _choose_tab(book)
    sheet, tables = book.sheet(part), book.tables(part)
    header, table = _choose_header(book, tab_name, sheet, tables, header_row)
    if not 1 <= header < MAX_ROW:
        raise TemplateError(u'Row {0} cannot be the header row.'.format(header))
    if table is not None:
        if table['totals']:
            raise TemplateError(u'The table "{0}" has a Total Row. Turn it off in Excel (Table Design > Total Row), '
                                u'save, and try again.'.format(table['name']))
        headers = _table_headers(book, sheet, table)
        first, last, old_last = table['area'][0], table['area'][2], table['area'][3]
    else:
        headers = headers_of(_values(book, sheet.row(header), 0, MAX_COLUMNS))
        first = headers[0][1] if headers else 0
        last = headers[-1][1] if headers else 0
        old_last = header
        while headers and old_last < MAX_ROW and _has_value(sheet.row(old_last + 1), first, last):
            old_last += 1
    if not headers:
        raise TemplateError(u'Row {0} of the tab "{1}" has no column headers. Choose the header row again.'.format(
            header, tab_name))
    pattern = sheet.row(header + 1)
    return {'tab': tab_name, 'part': part, 'position': position, 'sheet': sheet, 'tables': tables, 'table': table,
            'header_row': header, 'headers': headers, 'first': first, 'last': last, 'old_last': old_last,
            'pattern': pattern, 'pattern_cells': dict((cell[0], cell) for cell in _cells(pattern[2] if pattern else None))}


def describe(path, tab=u'', header_row=0):
    """The template's tabs, list and columns; see the module of the window for the keys."""
    book = _Book(path)
    try:
        lay = _layout(book, tab, header_row)
        first = lay['first']
        samples = _values(book, lay['pattern'], first, lay['last'] - first + 1)
        columns = []
        for text, index in lay['headers']:
            cell = lay['pattern_cells'].get(index)
            columns.append({'header': text, 'letter': _letters(index), 'sample': samples[index - first],
                            'formula': bool(cell and cell[2] and _F_RE.search(cell[2]))})
        return {'tabs': [item[0] for item in book.tabs], 'tab': lay['tab'],
                'table': lay['table']['name'] if lay['table'] else u'', 'header_row': lay['header_row'],
                'rows': lay['old_last'] - lay['header_row'], 'columns': columns}
    finally:
        book.close()


# ==================================================================== fill
class _Plan(object):
    def __init__(self, lay, count):
        self.tab, self.first, self.last = lay['tab'], lay['first'], lay['last']
        self.header = lay['header_row']
        self.pattern = self.header + 1
        self.old_last = lay['old_last']
        self.old_end = max(self.old_last, self.pattern)  # The pattern row counts even when the list is empty.
        self.new_last = self.header + count
        self.region_last = max(self.old_last, self.new_last)

    def blocked(self, number, what):
        return TemplateError(
            u'Row {0} of the tab "{1}" has {2} under the list, and the sheets need rows {3} to {4}. Move it above the '
            u'list, or leave more empty rows under the list.'.format(number, self.tab, what, self.pattern, self.new_last))

    def in_columns(self, area):
        return area[2] >= self.first and area[0] <= self.last

    def inside_columns(self, area):
        return area[0] >= self.first and area[2] <= self.last


def _shared_master(sheet, index, pattern_row):
    """(formula, row, column) of the shared formula `index` above or on the pattern row."""
    for row in sheet.rows:
        if row[0] > pattern_row:
            break
        if not row[2] or u'si="' not in row[2]:
            continue
        for cell in _cells(row[2]):
            formula = _F_RE.search(cell[2] or u'')
            if (formula and formula.group(3) and _attribute(formula.group(2), u'si') == index
                    and _attribute(formula.group(2), u'ref')):
                return _formula_text(formula.group(3)), row[0], cell[0]
    return None


def _makers(lay, plan, keep):
    """[(column, letter, style, kind, data)] for every list column."""
    makers = []
    for column in range(plan.first, plan.last + 1):
        letter = _letters(column)
        cell = lay['pattern_cells'].get(column)
        style = _attribute(cell[1], u's') if cell else u''
        kind, data = u'blank', None
        if letter in keep and cell is not None:
            formula = _F_RE.search(cell[2] or u'')
            name = next((text for text, index in lay['headers'] if index == column), letter)
            if formula is None:
                kind, data = u'constant', (cell[1], cell[2])
            elif (_attribute(formula.group(2), u't') in (u'array', u'dataTable') or _attribute(cell[1], u'cm')):
                raise TemplateError(u'The column "{0}" ({1}) holds an array formula. Change it to an ordinary formula, '
                                    u'or do not repeat this column.'.format(name, letter))
            else:
                attrs = formula.group(2)
                text, row, at = _formula_text(formula.group(3)), plan.pattern, column
                if _attribute(attrs, u't') == u'shared' and not text:
                    master = _shared_master(lay['sheet'], _attribute(attrs, u'si'), plan.pattern)
                    if master is None:
                        raise TemplateError(UNSUPPORTED)
                    text, row, at = master
                for name_ in (u't', u'ref', u'si'):
                    attrs = _drop_attr(attrs, name_)
                kind, data = u'formula', (attrs, text, row, at)
        makers.append((column, letter, style, kind, data))
    return makers


def _text_cell(prefix, ref, style, text):
    text = _escape(_ESCAPED_X_RE.sub(u'_x005F_\\1', text))
    space = u' xml:space="preserve"' if (text != text.strip() or u'\n' in text or u'\t' in text or u'  ' in text) else u''
    return u'<{0}c r="{1}"{2} t="inlineStr"><{0}is><{0}t{3}>{4}</{0}t></{0}is></{0}c>'.format(
        prefix, ref, u' s="{0}"'.format(style) if style else u'', space, text)


def _new_cells(makers, values, number, prefix):
    cells, row_text = [], text_type(number)
    for column, letter, style, kind, data in makers:
        ref = letter + row_text
        if values.get(letter):
            cells.append((column, _text_cell(prefix, ref, style, values[letter])))
        elif letter in values or kind == u'blank':
            if style:
                cells.append((column, u'<{0}c r="{1}" s="{2}"/>'.format(prefix, ref, style)))
        elif kind == u'formula':
            attrs, text, row, at = data
            cells.append((column, u'<{0}c r="{1}"{2}><{0}f{3}>{4}</{0}f></{0}c>'.format(
                prefix, ref, u' s="{0}"'.format(style) if style else u'', attrs,
                _escape(_shift_formula(text, number - row, column - at)))))
        else:
            attrs, body = data
            attrs = _set_attr(attrs, u'r', ref)
            cells.append((column, u'<{0}c{1}/>'.format(prefix, attrs) if body is None else
                          u'<{0}c{1}>{2}</{0}c>'.format(prefix, attrs, body)))
    return cells


def _note_removed(cell, number, plan, dropped, gone):
    """Shared strings and shared-formula masters of a list cell that goes."""
    attrs, body = cell[1], cell[2]
    if not body:
        return
    if _attribute(attrs, u't') == u's':
        value = _VALUE_RE.search(body)
        if value and (value.group(2) or u'').strip().isdigit():
            dropped.add(int(value.group(2).strip()))
    if u'shared' in body:
        formula = _F_RE.search(body)
        if formula and formula.group(3) and _attribute(formula.group(2), u't') == u'shared':
            area = _area(_attribute(formula.group(2), u'ref'))
            if area and (area[0] < plan.first or area[2] > plan.last or area[3] > plan.region_last):
                gone[_attribute(formula.group(2), u'si')] = (_formula_text(formula.group(3)), number, cell[0], area)


def _unshare(cell, number, gone):
    """A cell that shared a formula with a cell that is gone gets the formula itself."""
    chunk, body = cell[3], cell[2]
    if not body or u'shared' not in body:
        return chunk
    formula = _F_RE.search(body)
    if formula is None or _attribute(formula.group(2), u't') != u'shared' or _attribute(formula.group(2), u'ref'):
        return chunk
    master = gone.get(_attribute(formula.group(2), u'si'))
    if master is None:
        return chunk
    attrs = formula.group(2)
    for name in (u't', u'si', u'ref'):
        attrs = _drop_attr(attrs, name)
    new = u'<{0}f{1}>{2}</{0}f>'.format(formula.group(1), attrs,
                                        _escape(_shift_formula(master[0], number - master[1], cell[0] - master[2])))
    start = chunk.rfind(body)  # The content ends just before </c>.
    return chunk[:start] + body[:formula.start()] + new + body[formula.end():] + chunk[start + len(body):]


def _row_xml(prefix, attrs, cells):
    if not cells:
        return u'<{0}row{1}/>'.format(prefix, attrs)
    return u'<{0}row{1}>{2}</{0}row>'.format(prefix, attrs, u''.join(cells))


def _rebuild_rows(lay, plan, rows, makers, dropped):
    """The new content of sheetData: the list rows rebuilt, every other row copied as it was."""
    sheet, prefix = lay['sheet'], lay['sheet'].prefix
    pattern = lay['pattern']
    pattern_attrs = _drop_attr(_drop_attr(pattern[1], u'spans'), u'hidden') if pattern else u''
    out, gone = [], {}
    for number in range(plan.pattern, plan.region_last + 1):
        row = sheet.row(number)
        if row is None and number > plan.new_last:
            continue
        outside = []
        for cell in _cells(row[2] if row else None):
            if plan.first <= cell[0] <= plan.last:
                if number > plan.old_last and _filled(cell[2]):
                    raise plan.blocked(number, u'a value')
                _note_removed(cell, number, plan, dropped, gone)
            else:
                outside.append(cell)
        cells = [(cell[0], _unshare(cell, number, gone) if gone else cell[3]) for cell in outside]
        if number <= plan.new_last:
            cells.extend(_new_cells(makers, rows[number - plan.pattern], number, prefix))
            cells.sort(key=lambda pair: pair[0])
        if row is not None and (number <= plan.old_last or any([_filled(cell[2]) for cell in outside])):
            attrs = _drop_attr(row[1], u'hidden')
        else:
            attrs = _set_attr(pattern_attrs, u'r', text_type(number))
        out.append(_row_xml(prefix, attrs, [pair[1] for pair in cells]))
    inside = [row for row in sheet.rows if plan.pattern <= row[0] <= plan.region_last]
    if inside:
        start, end = inside[0][3], inside[-1][4]
    else:
        start = end = next((row[3] for row in sheet.rows if row[0] > plan.region_last), len(sheet.inner))
    pieces = [sheet.inner[:start], u''.join(out)]
    if gone:
        reach = max(item[3][3] for item in gone.values())
        for row in sheet.rows:
            if plan.region_last < row[0] <= reach and row[2] and u'shared' in row[2]:
                cells = [_unshare(cell, row[0], gone) for cell in _cells(row[2])]
                pieces.extend([sheet.inner[end:row[3]], _row_xml(prefix, row[1], cells)])
                end = row[4]
    pieces.append(sheet.inner[end:])
    return u''.join(pieces)


def _fix_ranges(sqref, plan):
    """A range that starts on the pattern row and stays in the list ends on the new last row; one on later
    sample rows only goes; every other range stays."""
    kept = []
    for piece in sqref.split():
        area = _area(piece)
        if area is None or not plan.in_columns(area) or area[3] > plan.old_end or area[1] < plan.pattern:
            kept.append(piece)
        elif plan.inside_columns(area):
            if area[1] == plan.pattern:
                kept.append(_ref(area[0], area[1], area[2], plan.new_last))
        elif area[1] != plan.pattern:
            kept.append(piece)  # Also covers other columns.
        else:  # The other columns keep their rows, the list columns follow the list.
            if area[0] < plan.first:
                kept.append(_ref(area[0], area[1], plan.first - 1, area[3]))
            kept.append(_ref(max(area[0], plan.first), area[1], min(area[2], plan.last), plan.new_last))
            if area[2] > plan.last:
                kept.append(_ref(plan.last + 1, area[1], area[2], area[3]))
    return u' '.join(kept)


def _fix_sqref(match, plan):
    whole, attrs = match.group(0), match.group(2)
    sqref = _attribute(attrs, u'sqref')
    if sqref:
        new = _fix_ranges(sqref, plan)
        if new == sqref:
            return whole
        if not new:
            return u''
        head = match.start(2) - match.start(0)
        return whole[:head] + _set_attr(attrs, u'sqref', new) + whole[head + len(attrs):]
    child = _SQREF_CHILD_RE.search(whole)
    if child is None:
        return whole
    new = _fix_ranges(child.group(2), plan)
    return whole[:child.start(2)] + new + whole[child.end(2):] if new else u''


def _fix_merges(match, plan):
    refs = [_attribute(item.group(1), u'ref') for item in _MERGE_RE.finditer(match.group(3) or u'')]
    result = []
    for ref in refs:
        area = _area(ref)
        if area is None or not plan.in_columns(area) or area[3] <= plan.header or area[1] > plan.region_last:
            result.append(ref)
        elif not plan.inside_columns(area):
            raise TemplateError(u'The merged cells {0} on the tab "{1}" join a list column with a cell beside the list. '
                                u'Unmerge them in Excel and try again.'.format(ref, plan.tab))
        elif area[1] == area[3] == plan.pattern:
            result.append(ref)
            for number in range(plan.pattern + 1, plan.new_last + 1):
                result.append(_ref(area[0], number, area[2], number))
        elif area[1] >= plan.pattern and area[3] <= plan.old_last:
            continue
        elif area[1] > plan.old_last:
            raise plan.blocked(area[1], u'merged cells')
        else:
            raise TemplateError(u'The merged cells {0} on the tab "{1}" cross the list. Unmerge them in Excel and try '
                                u'again.'.format(ref, plan.tab))
    if not result:
        return u''
    prefix = match.group(1)
    return u'<{0}mergeCells count="{1}">{2}</{0}mergeCells>'.format(
        prefix, len(result), u''.join([u'<{0}mergeCell ref="{1}"/>'.format(prefix, ref) for ref in result]))


def _fix_filter(match, plan):
    """An autofilter over the list covers the new rows, without saved criteria."""
    area = _area(_attribute(match.group(2), u'ref'))
    if area is None or area[1] != plan.header or not plan.in_columns(area):
        return match.group(0)
    buttons = []
    for column in _FILTER_COLUMN_RE.finditer(match.group(3) or u''):
        if _attribute(column.group(2), u'hiddenButton') or _attribute(column.group(2), u'showButton'):
            buttons.append(u'<{0}filterColumn{1}/>'.format(column.group(1), column.group(2)))
    prefix = match.group(1)
    attrs = _set_attr(match.group(2), u'ref', _ref(area[0], plan.header, area[2], plan.new_last))
    if not buttons:
        return u'<{0}autoFilter{1}/>'.format(prefix, attrs)
    return u'<{0}autoFilter{1}>{2}</{0}autoFilter>'.format(prefix, attrs, u''.join(buttons))


def _drop_sort(match, plan):
    area = _area(_attribute(match.group(2), u'ref'))
    if area and plan.in_columns(area) and area[1] <= plan.old_end and area[3] >= plan.header:
        return u''
    return match.group(0)


def _drop_link(match, plan):
    area = _area(_attribute(match.group(2), u'ref'))
    if area and plan.in_columns(area) and area[1] >= plan.pattern and area[3] <= plan.old_last:
        return u''
    return match.group(0)


def _fix_container(xml, outer, inner):
    def fix(match):
        count = len(inner.findall(match.group(3) or u''))
        if not count:
            return u''
        attrs = match.group(2)
        if not _attribute(attrs, u'count'):
            return match.group(0)
        head = match.start(2) - match.start(0)
        return match.group(0)[:head] + _set_attr(attrs, u'count', text_type(count)) + match.group(0)[head + len(attrs):]
    return outer.sub(fix, xml)


def _fix_head(xml, plan):
    def fix(match):
        area = _area(_attribute(match.group(2), u'ref'))
        if area is None:
            return match.group(0)
        last = plan.new_last if (area[3] == plan.old_last or area[3] < plan.new_last) else area[3]
        ref = _ref(min(area[0], plan.first), min(area[1], plan.header), max(area[2], plan.last), last)
        return u'<{0}dimension{1}/>'.format(match.group(1), _set_attr(match.group(2), u'ref', ref))
    return _DIMENSION_RE.sub(fix, xml, 1)


def _fix_tail(xml, plan):
    xml = _MERGES_RE.sub(lambda match: _fix_merges(match, plan), xml)
    for pattern in _SQREF_ELEMENTS:
        xml = pattern.sub(lambda match: _fix_sqref(match, plan), xml)
    xml = _HYPERLINK_RE.sub(lambda match: _drop_link(match, plan), xml)
    xml = _AUTOFILTER_RE.sub(lambda match: _fix_filter(match, plan), xml)
    xml = _SORT_RE.sub(lambda match: _drop_sort(match, plan), xml)
    for outer, inner in _CONTAINERS:
        xml = _fix_container(xml, outer, inner)
    return _EMPTY_EXTLST_RE.sub(u'', _EMPTY_EXT_RE.sub(u'', xml))


def _fix_table(table, plan):
    head = table['head']
    xml = table['xml']
    attrs = _set_attr(head.group(1), u'ref', _ref(plan.first, plan.header, plan.last, plan.new_last))
    xml = xml[:head.start(1)] + attrs + xml[head.end(1):]
    xml = _AUTOFILTER_RE.sub(lambda match: _fix_filter(match, plan), xml)
    return _SORT_RE.sub(u'', xml)


def _fix_workbook(xml, position, plan):
    def print_end(match):
        area = _area(match.group(2) + u':' + match.group(3) + match.group(4)) if match.group(4) else None
        if area is None or area[1] > plan.pattern or not plan.in_columns(area):
            return match.group(0)
        if area[3] == plan.old_last or plan.old_last < area[3] < plan.new_last:
            return match.group(1) + text_type(plan.new_last)
        return match.group(0)

    def filter_end(match):  # The same rows as the autofilter itself.
        area = _area(match.group(2) + u':' + match.group(3) + match.group(4)) if match.group(4) else None
        if area is None or area[1] != plan.header or not plan.in_columns(area):
            return match.group(0)
        return match.group(1) + text_type(plan.new_last)

    def name(match):
        attrs, body = match.group(2), match.group(3)
        if (not body or _attribute(attrs, u'localSheetId') != text_type(position)
                or _attribute(attrs, u'name') not in (u'_xlnm.Print_Area', u'_xlnm._FilterDatabase')):
            return match.group(0)
        start, stop = match.start(3) - match.start(0), match.end(3) - match.start(0)
        return match.group(0)[:start] + _AREA_RE.sub(
            print_end if _attribute(attrs, u'name').endswith(u'Print_Area') else filter_end, body) + match.group(0)[stop:]
    xml = _DEFINED_NAME_RE.sub(name, xml)
    calc = _CALC_PR_RE.search(xml)
    if calc is not None:
        return xml[:calc.start(2)] + _set_attr(calc.group(2), u'fullCalcOnLoad', u'1') + xml[calc.end(2):]
    root, after = _ROOT_RE.search(xml), _AFTER_CALC_RE.search(xml)
    if after is None:
        raise TemplateError(UNSUPPORTED)
    return xml[:after.start()] + u'<{0}calcPr fullCalcOnLoad="1"/>'.format(root.group(1) if root else u'') + \
        xml[after.start():]


def _drop_calc_chain(book, texts, removed):
    """Excel rebuilds the calculation chain; a stale one makes it repair the file."""
    rels, parts = [], []
    for match in _WHOLE_RELATION_RE.finditer(book.rels):
        if _attribute(match.group(2), u'Type').endswith(u'/calcChain'):
            rels.append(match.group(0))
            parts.append(_resolve(u'xl', _attribute(match.group(2), u'Target')))
    if u'xl/calcChain.xml' in book.names and u'xl/calcChain.xml' not in parts:
        parts.append(u'xl/calcChain.xml')
    if not parts:
        return
    if rels:
        text = book.rels
        for chunk in rels:
            text = text.replace(chunk, u'')
        texts[u'xl/_rels/workbook.xml.rels'] = text
    removed.update(part for part in parts if part in book.names)
    if u'[Content_Types].xml' in book.names:
        names = set(u'/' + part for part in parts)
        types = book.text(u'[Content_Types].xml')
        new = _OVERRIDE_RE.sub(lambda match: u'' if _attribute(match.group(2), u'PartName') in names
                               else match.group(0), types)
        if new != types:
            texts[u'[Content_Types].xml'] = new


def _blank_strings(book, texts, dropped):
    """Sample texts used only by removed cells are emptied; the indexes stay."""
    if not dropped or u'xl/sharedStrings.xml' not in book.names:
        return
    unused = set(dropped)
    for name in book.names:
        if name.startswith(u'xl/worksheets/') and name.endswith(u'.xml') and u'/_rels/' not in name:
            for match in _S_CELL_RE.finditer(texts.get(name) or book.text(name)):
                unused.discard(int(match.group(1)))
            if not unused:
                return
    xml = book.text(u'xl/sharedStrings.xml')
    root = _ROOT_RE.search(xml)
    prefix = root.group(1) if root else u''
    pieces, position = [], 0
    for index, match in enumerate(_STRING_RE.finditer(xml)):
        if index in unused:
            pieces.extend([xml[position:match.start()], u'<{0}si><{0}t/></{0}si>'.format(prefix)])
            position = match.end()
    pieces.append(xml[position:])
    texts[u'xl/sharedStrings.xml'] = u''.join(pieces)


def _changes(book, lay, rows, keep):
    """({part: new text}, {removed part}) for the copy."""
    plan = _Plan(lay, len(rows))
    if plan.new_last > MAX_ROW:
        raise TemplateError(u'Too many sheets: the list would go past the last row of a worksheet.')
    for letter in sorted(set(letter for row in rows for letter in row) | keep):
        column = _column_index(letter) if letter.isalpha() and len(letter) <= 3 else -1
        if not plan.first <= column <= plan.last:
            raise TemplateError(u'Column {0} is not in the list (columns {1} to {2}). Choose the columns again.'.format(
                letter, _letters(plan.first), _letters(plan.last)))
    for table in lay['tables']:
        area = table['area']
        if table is not lay['table'] and plan.in_columns(area) and area[3] > plan.old_last and area[1] <= plan.new_last:
            raise plan.blocked(max(area[1], plan.old_last + 1), u'another table')
    sheet = lay['sheet']
    dropped = set()
    inner = _rebuild_rows(lay, plan, rows, _makers(lay, plan, keep), dropped)
    head = _fix_head(sheet.xml[:sheet.start], plan)
    tail = _fix_tail(sheet.xml[sheet.end:], plan)
    texts, removed = {lay['part']: head + inner + tail}, set()
    if lay['table'] is not None:
        texts[lay['table']['part']] = _fix_table(lay['table'], plan)
    texts[u'xl/workbook.xml'] = _fix_workbook(book.workbook, lay['position'], plan)
    _drop_calc_chain(book, texts, removed)
    _blank_strings(book, texts, dropped)
    return texts, removed


def _write_package(parts, path, texts, removed):
    if isinstance(parts, _PyParts):
        source = parts._zip
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as target:
            for info in source.infolist():
                if info.filename in removed:
                    continue
                copy = zipfile.ZipInfo(info.filename, info.date_time)
                copy.compress_type, copy.external_attr = info.compress_type, info.external_attr
                data = texts[info.filename].encode('utf-8') if info.filename in texts else source.read(info.filename)
                target.writestr(copy, data)
        return
    from System.IO import FileAccess, FileMode, FileShare, FileStream
    from System.IO.Compression import CompressionLevel, ZipArchive, ZipArchiveMode
    from System.Text import UTF8Encoding
    encoding = UTF8Encoding(False)
    stream = FileStream(path, FileMode.Create, FileAccess.ReadWrite, getattr(FileShare, 'None'))  # a keyword in Py3
    try:
        archive = ZipArchive(stream, ZipArchiveMode.Create, True)
        try:
            for entry in list(parts._zip.Entries):
                name = entry.FullName
                if name in removed:
                    continue
                target = archive.CreateEntry(name, CompressionLevel.Optimal).Open()
                try:
                    if name in texts:
                        data = encoding.GetBytes(texts[name])
                        target.Write(data, 0, data.Length)
                    else:
                        source = entry.Open()
                        try:
                            source.CopyTo(target)
                        finally:
                            source.Close()
                finally:
                    target.Close()
        finally:
            archive.Dispose()
    finally:
        stream.Close()


def _verify(path, lay, rows):
    """Read the copy back: every row is there and every written text reads as written."""
    parts = _open(path)
    try:
        sheet = _Sheet(parts.text(lay['part']))
    finally:
        parts.close()
    first, width = lay['first'], lay['last'] - lay['first'] + 1
    for index, values in enumerate(rows):
        number = lay['header_row'] + 1 + index
        row = sheet.row(number)
        if row is None:
            raise TemplateError(u'Row {0} was missing when the copy was read back. Nothing was saved.'.format(number))
        found = _row_values(row[2] or u'', first, width, [], [], False)
        for letter, text in values.items():
            if found[_column_index(letter) - first] != text:
                raise TemplateError(u'Row {0}, column {1} did not read back as written. Nothing was saved.'.format(
                    number, letter))


def _remove(path):
    if os.path.isfile(path):
        try:
            os.remove(path)
        except EnvironmentError:  # nothing more can be done; the caller reports the first error
            return


def _same_file(left, right):
    def key(path):
        return os.path.normcase(to_unc(os.path.realpath(os.path.abspath(path)))).lower()
    return key(left) == key(right)


def _replace(temporary, target):
    """Put the finished copy in place; a file already there is kept until that worked."""
    backup = u''
    try:
        if os.path.exists(target):
            backup = target + u'.bak'
            number = 1
            while os.path.exists(backup):
                number += 1
                backup = u'{0}.bak{1}'.format(target, number)
            os.rename(target, backup)  # Fails while the file is open in Excel.
    except EnvironmentError:
        _remove(temporary)
        raise TemplateError(u'"{0}" could not be replaced. Close it in Excel, or choose another name.'.format(
            os.path.basename(target)))
    try:
        os.rename(temporary, target)
    except EnvironmentError as ex:
        kept = u''
        if backup:
            try:
                os.rename(backup, target)
            except EnvironmentError:
                kept = u' The file that was there is now called "{0}".'.format(os.path.basename(backup))
        _remove(temporary)
        raise TemplateError(u'The file could not be written: {0}{1}'.format(ex, kept))
    if backup:
        _remove(backup)


def fill(template, target, tab, header_row, values, keep):
    """Write one list row per dict of `values` into a copy of `template` at `target`; returns the row count.

    values: [{column letter: text}]; keep: letters that repeat the first list row's own cell (formula or constant).
    """
    rows = [dict((text_type(letter).upper(), plain(text)) for letter, text in item.items()) for item in values or []]
    if not rows:
        raise TemplateError(u'There are no sheets to write. Tick or show at least one sheet.')
    if _same_file(template, target):
        raise TemplateError(u'Choose another file name for the copy: the template itself is never changed.')
    if os.path.splitext(target)[1].lower() != u'.xlsx':
        raise TemplateError(u'Save the copy as an .xlsx file.')
    keep = set(text_type(letter).upper() for letter in keep or ())
    temporary = target + u'.tmp'
    book = _Book(template)
    try:
        lay = _layout(book, tab, header_row)
        texts, removed = _changes(book, lay, rows, keep)
        try:
            _write_package(book.parts, temporary, texts, removed)
            _verify(temporary, lay, rows)
        except TemplateError:
            _remove(temporary)
            raise
        except Exception as ex:
            _remove(temporary)
            raise TemplateError(u'The file could not be written: {0}'.format(ex))
    finally:
        book.close()
    _replace(temporary, target)
    return len(rows)
