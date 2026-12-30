# -*- coding: utf-8 -*-
"""Read a linked Excel workbook: one named table, or any tab. Never writes to it.

The team workbooks carry about 12 MB of styled empty rows, so the sheet XML is
sliced row by row instead of being parsed whole. Excel keeps the file open, so it
is opened with FileShare.ReadWrite: the values read are the ones last SAVED.
Values come back as Excel shows them where it matters for a sheet list: dates as
dd/mm/yyyy and numbers with a format such as 000 with their leading zeros.
"""
import datetime
import io
import os
import posixpath
import re
import zipfile

try:
    text_type = unicode
    unichr_compat = unichr
except NameError:
    text_type = str
    unichr_compat = chr


class ReadError(Exception):
    """A message the user can act on."""


_ENTITIES = {u'lt': u'<', u'gt': u'>', u'amp': u'&', u'quot': u'"', u'apos': u"'"}
_ENTITY_RE = re.compile(u'&(#x[0-9A-Fa-f]+|#[0-9]+|[a-z]+);')
_ESCAPE_RE = re.compile(u'_x([0-9A-Fa-f]{4})_')


def _entity(match):
    name = match.group(1)
    if name.startswith(u'#x'):
        return unichr_compat(int(name[2:], 16))
    if name.startswith(u'#'):
        return unichr_compat(int(name[1:]))
    return _ENTITIES.get(name, match.group(0))


def _unescape(value):
    if u'&' in value:
        value = _ENTITY_RE.sub(_entity, value)
    # Excel writes control characters (a line break in a header) as _x000a_.
    if u'_x' in value:
        value = _ESCAPE_RE.sub(lambda m: unichr_compat(int(m.group(1), 16)), value)
    return value


_ATTRIBUTES = {}


def _attribute(tag, name):
    pattern = _ATTRIBUTES.get(name)
    if pattern is None:  # re.search(text, ...) recompiles on every call in IronPython
        pattern = _ATTRIBUTES[name] = re.compile(u'(?:^|\\s)' + name + u'="([^"]*)"')
    match = pattern.search(tag)
    return _unescape(match.group(1)) if match else u''


def _column_index(letters):
    value = 0
    for char in letters.upper():
        value = value * 26 + ord(char) - 64
    return value - 1


def _element_re(name):
    """One element without nested elements of the same name; prefix allowed."""
    return re.compile(u'<(?:\\w+:)?' + name + u'(?=[\\s>/])([^>]*?)(?:/>|>(.*?)</(?:\\w+:)?' +
                      name + u'\\s*>)', re.DOTALL)


_CELL_RE = _element_re(u'c')
_VALUE_RE = _element_re(u'v')
_TEXT_RE = _element_re(u't')
_PHONETIC_RE = _element_re(u'rPh')
_STRING_RE = _element_re(u'si')
_COLUMN_RE = re.compile(u'<(?:\\w+:)?tableColumn(?=[\\s>/])([^>]*)>')
_RELATION_RE = re.compile(u'<(?:\\w+:)?Relationship(?=[\\s>/])([^>]*)>')
_ROW_RE = re.compile(u'<(?:\\w+:)?row(?=[\\s>/])([^>]*)>')
_TABLE_RE = re.compile(u'<(?:\\w+:)?table(?=[\\s>])([^>]*)>')
_REF_RE = re.compile(u'^\\$?([A-Za-z]+)\\$?([0-9]+):\\$?([A-Za-z]+)\\$?([0-9]+)$')
_CELL_REF_RE = re.compile(u'^([A-Za-z]+)([0-9]+)$')
_WHOLE_RE = re.compile(u'^-?[0-9]+\\.0+$')
_FORMAT_RE = re.compile(u'<(?:\\w+:)?numFmt(?=[\\s>/])([^>]*)>')
_STYLES_RE = _element_re(u'cellXfs')
_STYLE_RE = re.compile(u'<(?:\\w+:)?xf(?=[\\s>/])([^>]*)>')
_TAB_RE = re.compile(u'<(?:\\w+:)?sheet(?=[\\s>/])([^>]*)>')
# Quoted text, escaped characters and [conditions] in a number format are not codes.
_LITERAL_RE = re.compile(u'"[^"]*"|\\\\.|\\[[^\\]]*\\]|_.')
_DATE_FORMATS = tuple(range(14, 18)) + (22,) + tuple(range(27, 37)) + tuple(range(50, 59))
MAX_COLUMNS = 200  # Of an ordinary tab: columns further right are not offered.


def _rich_text(body):
    body = _PHONETIC_RE.sub(u'', body or u'')
    return u''.join(_unescape(m.group(2) or u'') for m in _TEXT_RE.finditer(body))


class _PyParts(object):
    def __init__(self, path):
        with io.open(path, 'rb') as stream:
            self._zip = zipfile.ZipFile(io.BytesIO(stream.read()))
        self.names = self._zip.namelist()

    def text(self, name):
        return self._zip.read(name).decode('utf-8-sig')

    def close(self):
        self._zip.close()


class _NetParts(object):
    """IronPython: FileShare.ReadWrite works while the workbook is open in Excel."""

    def __init__(self, path):
        import clr
        for name in ('System.IO.Compression', 'System.IO.Compression.ZipFile'):
            try:
                clr.AddReference(name)
            except Exception:  # absent on one of the two runtimes, by design
                pass
        from System.IO import FileStream, FileMode, FileAccess, FileShare, MemoryStream
        from System.IO.Compression import ZipArchive
        source = FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete)
        try:
            memory = MemoryStream()
            source.CopyTo(memory)
        finally:
            source.Close()
        memory.Position = 0
        self._zip = ZipArchive(memory)
        self._entries = dict((entry.FullName, entry) for entry in self._zip.Entries)
        self.names = list(self._entries)

    def text(self, name):
        from System.IO import StreamReader
        from System.Text import Encoding
        reader = StreamReader(self._entries[name].Open(), Encoding.UTF8)
        try:
            return reader.ReadToEnd()
        finally:
            reader.Close()

    def close(self):
        self._zip.Dispose()


def _open(path):
    try:
        import clr  # noqa: F401 -- IronPython only
    except ImportError:
        return _PyParts(path)
    return _NetParts(path)


def to_unc(path):
    """Mapped drive -> UNC where Windows records the mapping (W: differs per PC)."""
    path = (path or u'').strip()
    if len(path) < 3 or path[1] != ':':
        return path
    root = None
    try:
        from Microsoft.Win32 import Registry
        key = Registry.CurrentUser.OpenSubKey('Network\\' + path[0].upper())
        if key is not None:
            try:
                root = key.GetValue('RemotePath')
            finally:
                key.Close()
    except Exception:  # CPython tests, or an unreadable registry: keep the path
        root = None
    return text_type(root).rstrip('\\') + path[2:] if root else path


def stamp(path):
    """Modified time and size, or '' when the file cannot be reached."""
    try:
        info = os.stat(path)
    except (EnvironmentError, ValueError):
        return u''
    return u'{0}|{1}'.format(int(info.st_mtime), int(info.st_size))


def _format_kind(number_format):
    """'date', the number of digits for a format such as 0000, or None."""
    code = _LITERAL_RE.sub(u'', number_format.split(u';')[0]).lower()
    if u'y' in code or (u'd' in code and u'm' in code):
        return 'date'
    return len(code) if len(code) > 1 and not code.strip(u'0') else None


def _cell_formats(parts):
    """What matters of every cell style, by its index."""
    if 'xl/styles.xml' not in parts.names:
        return []
    xml = parts.text('xl/styles.xml')
    custom = {}
    for match in _FORMAT_RE.finditer(xml):
        custom[_attribute(match.group(1), u'numFmtId')] = _format_kind(_attribute(match.group(1), u'formatCode'))
    styles = _STYLES_RE.search(xml)
    found = []
    for match in _STYLE_RE.finditer(styles.group(2) or u'' if styles else u''):
        number = _attribute(match.group(1), u'numFmtId')
        found.append(custom[number] if number in custom else
                     'date' if number.isdigit() and int(number) in _DATE_FORMATS else None)
    return found


def _number_text(text, kind, from_1904):
    """A stored number as Excel shows it."""
    if _WHOLE_RE.match(text):
        text = text.split(u'.')[0]
    if kind == 'date':
        try:
            days = float(text) + (1462 if from_1904 else 0)
            # Excel counts from 1900 and believes that year had a 29 February.
            start = datetime.date(1899, 12, 30 if days >= 60 else 31)
            day = start + datetime.timedelta(days=int(days))
            return u'{0:02d}/{1:02d}/{2:04d}'.format(day.day, day.month, day.year) if days >= 1 else text
        except (ValueError, OverflowError):
            return text
    if kind and text.isdigit():
        return text.zfill(kind)
    if u'.' in text:
        try:
            short = text_type('%.15g' % float(text))  # 1.1 is stored as 1.1000000000000001.
        except ValueError:
            return text
        return text if u'e' in short.lower() else short
    return text


def _find_table(parts, table):
    for name in sorted(parts.names):
        if not (name.startswith('xl/tables/') and name.endswith('.xml')):
            continue
        xml = parts.text(name)
        head = _TABLE_RE.search(xml)
        if head is None:
            continue
        labels = (_attribute(head.group(1), u'displayName'), _attribute(head.group(1), u'name'))
        if table.lower() not in [label.lower() for label in labels]:
            continue
        ref = _REF_RE.match(_attribute(head.group(1), u'ref'))
        if ref is None:
            raise ReadError(u'The table "{0}" has no readable range.'.format(table))
        columns = [_attribute(m.group(1), u'name') for m in _COLUMN_RE.finditer(xml)]
        totals = _attribute(head.group(1), u'totalsRowCount')
        return name, ref, columns, int(totals) if totals.isdigit() else 0
    return None


def _sheet_of(parts, table_part):
    for name in parts.names:
        if not (name.startswith('xl/worksheets/_rels/') and name.endswith('.rels')):
            continue
        for match in _RELATION_RE.finditer(parts.text(name)):
            target = _attribute(match.group(1), u'Target')
            if target.startswith('/'):
                full = target.lstrip('/')
            else:
                full = posixpath.normpath(posixpath.join('xl/worksheets', target))
            if full == table_part:
                return 'xl/worksheets/' + posixpath.basename(name)[:-len('.rels')]
    raise ReadError(u'The table is not placed on any sheet of this workbook.')


def _cell_text(tag, body, strings, formats, from_1904):
    kind = _attribute(tag, u't')
    if kind == u'inlineStr':
        return _rich_text(body)
    value = _VALUE_RE.search(body or u'')
    if value is None:
        return u''
    text = _unescape(value.group(2) or u'')
    if kind == u's':
        try:
            return strings[int(text)]
        except (IndexError, ValueError):
            return u''
    if kind == u'b':
        return u'TRUE' if text == u'1' else u'FALSE'
    if kind in (u'str', u'e'):
        return text
    style = _attribute(tag, u's')
    style = formats[int(style)] if style.isdigit() and int(style) < len(formats) else None
    return _number_text(text, style, from_1904)


def _row_values(body, first_col, width, strings, formats, from_1904):
    values = [u''] * width
    for cell in _CELL_RE.finditer(body):
        at = _CELL_REF_RE.match(_attribute(cell.group(1), u'r'))
        if at is None:
            continue
        index = _column_index(at.group(1)) - first_col
        if index >= width:
            break  # rows carry 200 more styled cells; Excel writes them in order
        if index >= 0:
            values[index] = _cell_text(cell.group(1), cell.group(2), strings, formats, from_1904)
    return values


class Book(object):
    """One saved version of a workbook, read into memory and closed again at once."""

    def __init__(self, path):
        self.path = path
        self.stamp = stamp(path)
        if not self.stamp:
            raise ReadError(u'The workbook cannot be reached: {0}'.format(path))
        try:
            self._parts = _open(path)
            workbook = self._parts.text('xl/workbook.xml')
        except Exception as ex:
            raise ReadError(u'This file could not be opened as an Excel workbook (.xlsx): {0}'.format(ex))
        self._targets = {}
        for match in _RELATION_RE.finditer(self._parts.text('xl/_rels/workbook.xml.rels')):
            target = _attribute(match.group(1), u'Target')
            self._targets[_attribute(match.group(1), u'Id')] = (
                target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join('xl', target)))
        self._tabs = [(_attribute(m.group(1), u'name'), self._targets.get(_attribute(m.group(1), u'(?:\\w+:)?id'), u''))
                      for m in _TAB_RE.finditer(workbook)]
        self._tabs = [(name, part) for name, part in self._tabs if part.startswith('xl/worksheets/')]
        self._from_1904 = bool(re.search(u'date1904="(1|true)"', workbook))
        self._strings = self._formats = None

    @property
    def tabs(self):
        return [name for name, unused in self._tabs]

    def _read(self, part, first_row, last_row, first_col, width):
        """[(excel row, [text, ...])]; rows without any value are left out."""
        parts = self._parts
        if self._strings is None:
            self._formats = _cell_formats(parts)
            self._strings = ([_rich_text(m.group(2)) for m in _STRING_RE.finditer(parts.text('xl/sharedStrings.xml'))]
                             if 'xl/sharedStrings.xml' in parts.names else [])
        xml = parts.text(part)
        rows = []

        def add(number, body):
            if u'</' in body:  # Styled empty cells have no closing tag; whole rows of them are common.
                rows.append((number, _row_values(body, first_col, width, self._strings, self._formats,
                                                 self._from_1904)))
        # finditer, never search(xml, position): IronPython copies the tail of this
        # 12 MB string on every positioned search.
        pending = None  # (row number, start of its cells)
        for opened in _ROW_RE.finditer(xml):
            if pending is not None:
                add(pending[0], xml[pending[1]:opened.start()])
                pending = None
            number = _attribute(opened.group(1), u'r')
            if not number.isdigit():
                raise ReadError(u'This workbook stores its rows in an unsupported way. Save it again from Excel.')
            number = int(number)
            if last_row and number > last_row:
                break
            if number >= first_row and not opened.group(1).rstrip().endswith(u'/'):
                pending = (number, opened.end())
        if pending is not None:
            add(pending[0], xml[pending[1]:].split(u'sheetData>')[0])
        return rows

    def table(self, name):
        """{'headers': [...], 'rows': [(excel row, [text, ...])]}, or None when there is no such table."""
        found = _find_table(self._parts, name)
        if found is None:
            return None
        part, ref, headers, totals = found
        first_row = int(ref.group(2))
        rows = self._read(_sheet_of(self._parts, part), first_row + 1, int(ref.group(4)) - totals,
                          _column_index(ref.group(1)), len(headers))
        return {'headers': headers, 'rows': rows}

    def grid(self, tab):
        """Every row of a tab that has a value, or None when the tab is gone."""
        part = next((part for name, part in self._tabs if name == tab), None)
        if part is None:
            return None
        return [(number, values) for number, values in self._read(part, 1, 0, 0, MAX_COLUMNS)
                if any(value.strip() for value in values)]
