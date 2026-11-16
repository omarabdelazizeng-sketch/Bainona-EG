# -*- coding: utf-8 -*-
"""Portable OOXML Excel (.xlsx) writer and reader.

Pure-Python implementation with zero external dependencies.
- Writer: inline strings (no unwanted numeric coercion), frozen header, column widths,
  header & grey read-only styles, hidden lookup sheet for list data validation via defined names,
  hidden _meta sheet, and 31-char sheet name rules.
- Reader: shared strings, rich-text runs, sparse cells, booleans, formulas (cached value).
- Zip backend: zipfile (ZIP_DEFLATED) with backend seam for .NET ZipArchive.

Pure-Python module for Sheet Studio P2a+. No Revit API or WPF dependencies.
"""
import copy
import datetime
import io
import os
import re
import xml.etree.ElementTree as ET
import zipfile

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


def _text(val):
    return u'' if val is None else text_type(val)


def _iso_now():
    """Return ISO 8601 UTC timestamp compatible with both Python 2.7 and 3.12+."""
    try:
        from datetime import timezone
        return datetime.datetime.now(timezone.utc).isoformat()
    except (ImportError, AttributeError):
        return datetime.datetime.utcnow().isoformat()


# XML namespaces
NS_SPREADSHEET = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
NS_RELATIONSHIPS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
NS_PACKAGE_RELS = 'http://schemas.openxmlformats.org/package/2006/relationships'
NS_CONTENT_TYPES = 'http://schemas.openxmlformats.org/package/2006/content-types'

FORBIDDEN_SHEET_CHARS = frozenset(u'[]:*?/\\')


def sanitize_sheet_name(name, fallback='Sheet'):
    """Sanitize sheet name: max 31 chars, strip forbidden chars []:*?/\\, non-empty."""
    raw = _text(name).strip()
    for ch in FORBIDDEN_SHEET_CHARS:
        raw = raw.replace(ch, u'_')
    raw = raw.strip(' \'')
    if not raw:
        raw = fallback
    if len(raw) > 31:
        raw = raw[:31].rstrip()
    return raw


def make_unique_sheet_names(names):
    """Return deduplicated list of sheet names ensuring case-insensitive uniqueness in Excel."""
    seen_lower = set()
    result = []
    for idx, name in enumerate(names):
        base = sanitize_sheet_name(name, fallback='Sheet{0}'.format(idx + 1))
        cand = base
        counter = 2
        while cand.lower() in seen_lower:
            suffix = ' ({0})'.format(counter)
            avail = 31 - len(suffix)
            cand = base[:avail].rstrip() + suffix
            counter += 1
        seen_lower.add(cand.lower())
        result.append(cand)
    return result


def col_to_letter(col_idx):
    """0-indexed integer to Excel column letter (0 -> 'A', 25 -> 'Z', 26 -> 'AA')."""
    res = []
    col = col_idx + 1
    while col > 0:
        col, rem = divmod(col - 1, 26)
        res.append(chr(65 + rem))
    return ''.join(reversed(res))


def letter_to_col(letter):
    """Excel column letter to 0-indexed integer ('A' -> 0, 'AA' -> 26)."""
    col = 0
    for ch in letter.upper():
        if 'A' <= ch <= 'Z':
            col = col * 26 + (ord(ch) - ord('A') + 1)
    return col - 1


_CELL_REF_RE = re.compile(r'^([A-Za-z]+)(\d+)$')


def split_cell_ref(ref):
    """Split cell reference 'B2' into (col_idx, row_idx) 0-indexed: (1, 1)."""
    m = _CELL_REF_RE.match(ref)
    if not m:
        raise ValueError("Invalid cell reference: {0!r}".format(ref))
    letters, row_str = m.groups()
    return letter_to_col(letters), int(row_str) - 1


def escape_xml(val):
    """Escape text for XML, removing invalid XML 1.0 control characters."""
    s = _text(val)
    clean_chars = []
    for c in s:
        code = ord(c)
        if code in (0x9, 0xA, 0xD) or (0x20 <= code <= 0xD7FF) or (0xE000 <= code <= 0xFFFD):
            clean_chars.append(c)
    clean = u''.join(clean_chars)
    return (clean.replace(u'&', u'&amp;')
                 .replace(u'<', u'&lt;')
                 .replace(u'>', u'&gt;')
                 .replace(u'"', u'&quot;')
                 .replace(u"'", u'&apos;'))


def format_t_element(text):
    """Format an XML <t> element, adding xml:space="preserve" when whitespace demands it."""
    t = _text(text)
    escaped = escape_xml(t)
    if t.startswith(u' ') or t.endswith(u' ') or u'\n' in t or u'\t' in t:
        return u'<t xml:space="preserve">{0}</t>'.format(escaped)
    return u'<t>{0}</t>'.format(escaped)


# ---------------------------------------------------------------------------
# ZIP Backend Seam
# ---------------------------------------------------------------------------

class ZipBackend(object):
    """Interface for ZIP archive operations."""

    def open_writer(self, target):
        raise NotImplementedError

    def open_reader(self, source):
        raise NotImplementedError


class PyZipBackend(ZipBackend):
    """Default backend using standard Python zipfile with ZIP_DEFLATED."""

    def open_writer(self, target):
        return zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED)

    def open_reader(self, source):
        return zipfile.ZipFile(source, 'r')


DEFAULT_ZIP_BACKEND = PyZipBackend()


# ---------------------------------------------------------------------------
# Worksheet Specification
# ---------------------------------------------------------------------------

class WorksheetSpec(object):
    """Definition for a worksheet in the workbook."""

    def __init__(self, name, headers=None, rows=None, column_widths=None,
                 read_only_cols=None, validations=None, freeze_header=True,
                 hidden=False, hidden_rows=None, merges=None, bold_rows=None,
                 cell_styles=None, freeze_rows=None, bold_style='header'):
        self.name = _text(name)
        self.headers = list(headers or [])
        self.rows = list(rows or [])
        self.column_widths = dict(column_widths or {})  # {col_idx: width}
        self.read_only_cols = set(read_only_cols or [])  # set of col_idx
        self.validations = dict(validations or {})  # {col_idx: [option1, option2]}
        self.freeze_header = bool(freeze_header)
        self.hidden = bool(hidden)
        self.hidden_rows = set(hidden_rows or [])
        self.merges = list(merges or [])  # [(row, col, row_span, col_span)] or ["A1:B2"]
        self.bold_rows = set(bold_rows or [])  # 0-indexed row indices in rows
        self.cell_styles = dict(cell_styles or {})  # {(row, col): style_idx}
        self.freeze_rows = freeze_rows  # optional int row count to freeze
        self.bold_style = bold_style  # 'header' (Navy) or 'plain' (dark bold)


# ---------------------------------------------------------------------------
# XML Generation Helpers
# ---------------------------------------------------------------------------

def _build_content_types_xml(sheet_count, has_lookups=False):
    lines = [
        u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        u'<Types xmlns="{0}">'.format(NS_CONTENT_TYPES),
        u'  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        u'  <Default Extension="xml" ContentType="application/xml"/>',
        u'  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
        u'  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
    ]
    total_sheets = sheet_count + (1 if has_lookups else 0)
    for i in range(1, total_sheets + 1):
        lines.append(
            u'  <Override PartName="/xl/worksheets/sheet{0}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            .format(i)
        )
    lines.append(u'</Types>')
    return u'\n'.join(lines)


def _build_package_rels_xml():
    return (
        u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        u'<Relationships xmlns="{0}">\n'
        u'  <Relationship Id="rId1" Type="{1}/officeDocument" Target="xl/workbook.xml"/>\n'
        u'</Relationships>'
    ).format(NS_PACKAGE_RELS, NS_RELATIONSHIPS)


def _build_workbook_rels_xml(sheet_count, has_lookups=False):
    lines = [
        u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        u'<Relationships xmlns="{0}">'.format(NS_PACKAGE_RELS),
    ]
    total_sheets = sheet_count + (1 if has_lookups else 0)
    for i in range(1, total_sheets + 1):
        lines.append(
            u'  <Relationship Id="rId{0}" Type="{1}/worksheet" Target="worksheets/sheet{0}.xml"/>'
            .format(i, NS_RELATIONSHIPS)
        )
    styles_rid = total_sheets + 1
    lines.append(
        u'  <Relationship Id="rId{0}" Type="{1}/styles" Target="styles.xml"/>'
        .format(styles_rid, NS_RELATIONSHIPS)
    )
    lines.append(u'</Relationships>')
    return u'\n'.join(lines)


def _build_styles_xml():
    """Styles: XF 0=Normal, 1=Header (Navy bold), 2=Read-only (Grey), 3=Numeric, 4=Read-only numeric,
    5=Bold text, 6=Bold numeric, 7=Header Navy numeric."""
    return (
        u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        u'<styleSheet xmlns="{0}">\n'
        u'  <numFmts count="1">\n'
        u'    <numFmt numFmtId="164" formatCode="@"/>\n'
        u'  </numFmts>\n'
        u'  <fonts count="3">\n'
        u'    <font>\n'
        u'      <sz val="11"/>\n'
        u'      <color rgb="FF182433"/>\n'
        u'      <name val="Calibri"/>\n'
        u'      <family val="2"/>\n'
        u'    </font>\n'
        u'    <font>\n'
        u'      <b/>\n'
        u'      <sz val="11"/>\n'
        u'      <color rgb="FFFFFFFF"/>\n'
        u'      <name val="Calibri"/>\n'
        u'      <family val="2"/>\n'
        u'    </font>\n'
        u'    <font>\n'
        u'      <b/>\n'
        u'      <sz val="11"/>\n'
        u'      <color rgb="FF182433"/>\n'
        u'      <name val="Calibri"/>\n'
        u'      <family val="2"/>\n'
        u'    </font>\n'
        u'  </fonts>\n'
        u'  <fills count="4">\n'
        u'    <fill><patternFill patternType="none"/></fill>\n'
        u'    <fill><patternFill patternType="gray125"/></fill>\n'
        u'    <fill><patternFill patternType="solid"><fgColor rgb="FF28588C"/><bgColor indexed="64"/></patternFill></fill>\n'
        u'    <fill><patternFill patternType="solid"><fgColor rgb="FFF2F4F7"/><bgColor indexed="64"/></patternFill></fill>\n'
        u'  </fills>\n'
        u'  <borders count="2">\n'
        u'    <border><left/><right/><top/><bottom/><diagonal/></border>\n'
        u'    <border>\n'
        u'      <left style="thin"><color rgb="FFD3D3D3"/></left>\n'
        u'      <right style="thin"><color rgb="FFD3D3D3"/></right>\n'
        u'      <top style="thin"><color rgb="FFD3D3D3"/></top>\n'
        u'      <bottom style="thin"><color rgb="FFD3D3D3"/></bottom>\n'
        u'      <diagonal/>\n'
        u'    </border>\n'
        u'  </borders>\n'
        u'  <cellStyleXfs count="1">\n'
        u'    <xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>\n'
        u'  </cellStyleXfs>\n'
        u'  <cellXfs count="8">\n'
        u'    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"/>\n'
        u'    <xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="center"/></xf>\n'
        u'    <xf numFmtId="0" fontId="0" fillId="3" borderId="1" xfId="0" applyFill="1" applyBorder="1"/>\n'
        u'    <xf numFmtId="1" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>\n'
        u'    <xf numFmtId="1" fontId="0" fillId="3" borderId="1" xfId="0" applyNumberFormat="1" applyFill="1" applyBorder="1"/>\n'
        u'    <xf numFmtId="0" fontId="2" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1"/>\n'
        u'    <xf numFmtId="1" fontId="2" fillId="0" borderId="1" xfId="0" applyFont="1" applyNumberFormat="1" applyBorder="1"/>\n'
        u'    <xf numFmtId="1" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="left" vertical="center"/></xf>\n'
        u'  </cellXfs>\n'
        u'  <cellStyles count="1">\n'
        u'    <cellStyle name="Normal" xfId="0" builtinId="0"/>\n'
        u'  </cellStyles>\n'
        u'</styleSheet>'
    ).format(NS_SPREADSHEET)


def _build_workbook_xml(sheet_specs, defined_names=None):
    lines = [
        u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        u'<workbook xmlns="{0}" xmlns:r="{1}">'.format(NS_SPREADSHEET, NS_RELATIONSHIPS),
        u'  <sheets>',
    ]
    for idx, spec in enumerate(sheet_specs):
        sheet_id = idx + 1
        rid = u'rId{0}'.format(sheet_id)
        name_esc = escape_xml(spec.name)
        state_attr = u' state="hidden"' if spec.hidden else u''
        lines.append(u'    <sheet name="{0}" sheetId="{1}" r:id="{2}"{3}/>'.format(
            name_esc, sheet_id, rid, state_attr))
    lines.append(u'  </sheets>')

    if defined_names:
        lines.append(u'  <definedNames>')
        for def_name, def_formula in defined_names:
            lines.append(u'    <definedName name="{0}">{1}</definedName>'.format(
                escape_xml(def_name), escape_xml(def_formula)))
        lines.append(u'  </definedNames>')

    lines.append(u'</workbook>')
    return u'\n'.join(lines)


def _build_worksheet_xml(spec, validation_map=None):
    """Build sheet XML adhering strictly to OOXML element sequence."""
    lines = [
        u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        u'<worksheet xmlns="{0}">'.format(NS_SPREADSHEET),
    ]

    # 1. sheetViews (frozen header)
    freeze_rows = getattr(spec, 'freeze_rows', None)
    if freeze_rows is None:
        freeze_rows = 1 if spec.freeze_header else 0

    if freeze_rows > 0:
        top_left = u'A{0}'.format(freeze_rows + 1)
        lines.append(
            u'  <sheetViews>\n'
            u'    <sheetView workbookViewId="0">\n'
            u'      <pane ySplit="{0}" topLeftCell="{1}" activePane="bottomLeft" state="frozen"/>\n'
            u'    </sheetView>\n'
            u'  </sheetViews>'.format(freeze_rows, top_left)
        )
    else:
        lines.append(
            u'  <sheetViews>\n'
            u'    <sheetView workbookViewId="0"/>\n'
            u'  </sheetViews>'
        )

    lines.append(u'  <sheetFormatPr defaultRowHeight="15"/>')

    # 2. cols (widths)
    if spec.column_widths:
        lines.append(u'  <cols>')
        for col_idx in sorted(spec.column_widths.keys()):
            width = spec.column_widths[col_idx]
            col_1based = col_idx + 1
            lines.append(u'    <col min="{0}" max="{0}" width="{1}" customWidth="1"/>'.format(
                col_1based, width))
        lines.append(u'  </cols>')

    # 3. sheetData
    lines.append(u'  <sheetData>')

    # Row 1: Headers
    if spec.headers:
        lines.append(u'    <row r="1">')
        for col_idx, header in enumerate(spec.headers):
            cell_ref = u'{0}1'.format(col_to_letter(col_idx))
            lines.append(u'      <c r="{0}" s="1" t="inlineStr"><is>{1}</is></c>'.format(
                cell_ref, format_t_element(header)))
        lines.append(u'    </row>')

    # Rows 2+: Data
    start_row = 2 if spec.headers else 1
    bold_rows = getattr(spec, 'bold_rows', set()) or set()
    cell_styles = getattr(spec, 'cell_styles', {}) or {}
    bold_style = getattr(spec, 'bold_style', 'header')
    bold_text_style = 1 if bold_style == 'header' else 5
    bold_num_style = 7 if bold_style == 'header' else 6

    for row_idx, row in enumerate(spec.rows):
        r_num = start_row + row_idx
        hidden_rows = getattr(spec, 'hidden_rows', set()) or set()
        is_hidden = bool(hidden_rows and (row_idx in hidden_rows or r_num in hidden_rows))
        hidden_attr = u' hidden="1"' if is_hidden else u''
        lines.append(u'    <row r="{0}"{1}>'.format(r_num, hidden_attr))
        is_bold_row = row_idx in bold_rows
        for col_idx, val in enumerate(row):
            cell_ref = u'{0}{1}'.format(col_to_letter(col_idx), r_num)
            is_readonly = col_idx in spec.read_only_cols
            is_numeric = isinstance(val, (int, float)) and not isinstance(val, bool)

            if (row_idx, col_idx) in cell_styles:
                style_idx = cell_styles[(row_idx, col_idx)]
            elif is_bold_row:
                style_idx = bold_num_style if is_numeric else bold_text_style
            elif is_numeric:
                style_idx = 4 if is_readonly else 3
            else:
                style_idx = 2 if is_readonly else 0

            if is_numeric:
                lines.append(u'      <c r="{0}" s="{1}"><v>{2}</v></c>'.format(
                    cell_ref, style_idx, val))
            else:
                val_text = _text(val)
                lines.append(u'      <c r="{0}" s="{1}" t="inlineStr"><is>{2}</is></c>'.format(
                    cell_ref, style_idx, format_t_element(val_text)))
        lines.append(u'    </row>')

    lines.append(u'  </sheetData>')

    # 4. mergeCells (MUST be after sheetData and before dataValidations / pageMargins)
    formatted_merges = []
    if getattr(spec, 'merges', None):
        for m in spec.merges:
            if isinstance(m, (tuple, list)) and len(m) == 4:
                r, c, r_span, c_span = m
                if r_span > 1 or c_span > 1:
                    start_r = start_row + r
                    start_c = c
                    end_r = start_r + r_span - 1
                    end_c = start_c + c_span - 1
                    start_ref = u'{0}{1}'.format(col_to_letter(start_c), start_r)
                    end_ref = u'{0}{1}'.format(col_to_letter(end_c), end_r)
                    formatted_merges.append(u'{0}:{1}'.format(start_ref, end_ref))
            elif isinstance(m, string_types):
                if u':' in m:
                    formatted_merges.append(m)

    if formatted_merges:
        lines.append(u'  <mergeCells count="{0}">'.format(len(formatted_merges)))
        for ref in formatted_merges:
            lines.append(u'    <mergeCell ref="{0}"/>'.format(escape_xml(ref)))
        lines.append(u'  </mergeCells>')

    # 4. dataValidations (MUST be after sheetData and before pageMargins)
    if validation_map:
        lines.append(u'  <dataValidations count="{0}">'.format(len(validation_map)))
        for col_idx in sorted(validation_map.keys()):
            defined_name = validation_map[col_idx]
            col_letter = col_to_letter(col_idx)
            sqref = u'{0}2:{0}1048576'.format(col_letter)
            lines.append(
                u'    <dataValidation type="list" allowBlank="1" showInputMessage="1" '
                u'showErrorMessage="1" sqref="{0}">\n'
                u'      <formula1>{1}</formula1>\n'
                u'    </dataValidation>'.format(sqref, escape_xml(defined_name))
            )
        lines.append(u'  </dataValidations>')

    # 5. pageMargins
    lines.append(
        u'  <pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'
    )
    lines.append(u'</worksheet>')
    return u'\n'.join(lines)


# ---------------------------------------------------------------------------
# Public Writer API
# ---------------------------------------------------------------------------

def write_workbook(file_or_path, sheets, meta=None, zip_backend=None):
    """Write an OOXML .xlsx workbook.

    Parameters
    ----------
    file_or_path : str or file-like
        Target destination path or open writable bytes stream.
    sheets : list of WorksheetSpec or list of dict
        Worksheets to include in the workbook.
    meta : dict, optional
        Key-value metadata dictionary for the hidden '_meta' sheet.
    zip_backend : ZipBackend, optional
        Custom zip backend implementation (defaults to PyZipBackend).
    """
    backend = zip_backend or DEFAULT_ZIP_BACKEND

    # Normalize sheet specs
    specs = []
    raw_names = []
    for s in sheets:
        if isinstance(s, WorksheetSpec):
            spec = s
        elif isinstance(s, dict):
            spec = WorksheetSpec(
                name=s.get('name', 'Sheet'),
                headers=s.get('headers'),
                rows=s.get('rows'),
                column_widths=s.get('column_widths'),
                read_only_cols=s.get('read_only_cols'),
                validations=s.get('validations'),
                freeze_header=s.get('freeze_header', True),
                hidden=s.get('hidden', False),
                hidden_rows=s.get('hidden_rows'),
                merges=s.get('merges'),
                bold_rows=s.get('bold_rows'),
                cell_styles=s.get('cell_styles'),
                freeze_rows=s.get('freeze_rows'),
                bold_style=s.get('bold_style', 'header'),
            )
        else:
            raise ValueError('Each sheet must be a WorksheetSpec or dict.')
        specs.append(spec)
        raw_names.append(spec.name)

    # Deduplicate sheet names
    unique_names = make_unique_sheet_names(raw_names)
    for spec, uname in zip(specs, unique_names):
        spec.name = uname

    # Prepare hidden lookup sheet if any sheet has data validation
    lookup_columns = []
    defined_names = []
    sheet_val_maps = []  # [{col_idx: defined_name}] per sheet

    for sheet_idx, spec in enumerate(specs):
        v_map = {}
        for col_idx, options in (spec.validations or {}).items():
            if options:
                lookup_col_idx = len(lookup_columns)
                def_name = u'Lookup_{0}_{1}'.format(sheet_idx + 1, col_idx + 1)
                lookup_columns.append(list(options))
                # Formula pointing to _lookups sheet: '_lookups'!$A$1:$A$N
                col_let = col_to_letter(lookup_col_idx)
                formula = u"'_lookups'!${0}$1:${0}${1}".format(col_let, len(options))
                defined_names.append((def_name, formula))
                v_map[col_idx] = def_name
        sheet_val_maps.append(v_map)

    has_lookups = bool(lookup_columns)
    lookup_spec = None
    if has_lookups:
        # Construct rows for _lookups sheet
        max_rows = max(len(col) for col in lookup_columns)
        lookup_rows = []
        for r in range(max_rows):
            row_vals = []
            for col in lookup_columns:
                row_vals.append(col[r] if r < len(col) else u'')
            lookup_rows.append(row_vals)
        lookup_spec = WorksheetSpec(
            name=u'_lookups',
            headers=None,
            rows=lookup_rows,
            freeze_header=False,
            hidden=True,
        )

    # Prepare hidden _meta sheet if meta is provided
    meta_spec = None
    if meta is not None:
        meta_dict = dict(meta)
        meta_rows = [
            [u'schema_version', _text(meta_dict.get('schema_version', 1))],
            [u'model_id', _text(meta_dict.get('model_id', ''))],
            [u'export_time', _text(meta_dict.get('export_time', _iso_now()))],
        ]
        # Additional custom metadata
        for k in sorted(meta_dict.keys()):
            if k not in ('schema_version', 'model_id', 'export_time'):
                meta_rows.append([_text(k), _text(meta_dict[k])])
        meta_spec = WorksheetSpec(
            name=u'_meta',
            headers=[u'Key', u'Value'],
            rows=meta_rows,
            column_widths={0: 20, 1: 40},
            freeze_header=True,
            hidden=True,
        )

    # All sheets in workbook
    all_sheet_specs = list(specs)
    if lookup_spec:
        all_sheet_specs.append(lookup_spec)
    if meta_spec:
        all_sheet_specs.append(meta_spec)

    total_sheet_count = len(all_sheet_specs)

    # Build ZIP archive
    archive = backend.open_writer(file_or_path)
    try:
        def _write(rel_path, xml_content):
            bytes_payload = xml_content.encode('utf-8') if isinstance(xml_content, text_type) else xml_content
            archive.writestr(rel_path, bytes_payload)

        # 1. [Content_Types].xml
        _write(
            '[Content_Types].xml',
            _build_content_types_xml(total_sheet_count)
        )

        # 2. _rels/.rels
        _write(
            '_rels/.rels',
            _build_package_rels_xml()
        )

        # 3. xl/styles.xml
        _write(
            'xl/styles.xml',
            _build_styles_xml()
        )

        # 4. xl/workbook.xml
        _write(
            'xl/workbook.xml',
            _build_workbook_xml(all_sheet_specs, defined_names=defined_names)
        )

        # 5. xl/_rels/workbook.xml.rels
        _write(
            'xl/_rels/workbook.xml.rels',
            _build_workbook_rels_xml(total_sheet_count)
        )

        # 6. Worksheets
        for idx, spec in enumerate(all_sheet_specs):
            sheet_part = 'xl/worksheets/sheet{0}.xml'.format(idx + 1)
            v_map = sheet_val_maps[idx] if idx < len(sheet_val_maps) else None
            _write(sheet_part, _build_worksheet_xml(spec, validation_map=v_map))

    finally:
        archive.close()


# ---------------------------------------------------------------------------
# Public Reader API
# ---------------------------------------------------------------------------

def _local_tag(tag):
    """Strip XML namespace from tag name."""
    return tag.split('}', 1)[-1] if '}' in tag else tag


def read_workbook(file_or_path, zip_backend=None):
    """Read an OOXML .xlsx workbook and return a dictionary of rows by sheet name.

    Returns
    -------
    dict of {sheet_name: [[row0_col0, row0_col1, ...], [row1_col0, ...], ...]}
    All cell values are returned as plain text/unicode strings.
    Handles shared strings, rich-text runs, sparse cells, numbers, booleans, and formulas.
    """
    backend = zip_backend or DEFAULT_ZIP_BACKEND
    archive = backend.open_reader(file_or_path)
    try:
        namelist = set(archive.namelist())

        # 1. Parse shared strings table (xl/sharedStrings.xml) if present
        shared_strings = []
        if 'xl/sharedStrings.xml' in namelist:
            sst_data = archive.read('xl/sharedStrings.xml')
            sst_root = ET.fromstring(sst_data)
            for si in sst_root:
                if _local_tag(si.tag) == 'si':
                    # Extract all text inside <t> tags (handles both direct <t> and <r><t>)
                    text_parts = []
                    for elem in si.iter():
                        if _local_tag(elem.tag) == 't' and elem.text:
                            text_parts.append(elem.text)
                    shared_strings.append(u''.join(text_parts))

        # 2. Parse workbook relationships (xl/_rels/workbook.xml.rels)
        # Map rId -> worksheet target (e.g. 'worksheets/sheet1.xml')
        rid_to_target = {}
        if 'xl/_rels/workbook.xml.rels' in namelist:
            rels_data = archive.read('xl/_rels/workbook.xml.rels')
            rels_root = ET.fromstring(rels_data)
            for rel in rels_root:
                rid = rel.attrib.get('Id')
                target = rel.attrib.get('Target', '')
                if target:
                    # Root-prefixed targets resolve from package root; relative targets resolve against xl/
                    if target.startswith('/'):
                        target = target.lstrip('/')
                    elif not target.startswith('xl/'):
                        target = 'xl/' + target.lstrip('/')
                    rid_to_target[rid] = target

        # 3. Parse workbook sheet list (xl/workbook.xml)
        wb_data = archive.read('xl/workbook.xml')
        wb_root = ET.fromstring(wb_data)
        sheets_info = []  # [(sheet_name, target_part)]

        for elem in wb_root.iter():
            if _local_tag(elem.tag) == 'sheet':
                sname = elem.attrib.get('name', 'Sheet')
                rid = None
                for attr_key, attr_val in elem.attrib.items():
                    if attr_key.endswith('id'):
                        rid = attr_val
                        break
                target_part = rid_to_target.get(rid)
                if not target_part:
                    # Fallback by sheet index
                    sheet_num = len(sheets_info) + 1
                    target_part = 'xl/worksheets/sheet{0}.xml'.format(sheet_num)
                sheets_info.append((sname, target_part))

        # 4. Parse each worksheet
        result = {}
        for sname, target_part in sheets_info:
            if target_part not in namelist:
                continue

            sheet_data = archive.read(target_part)
            sheet_root = ET.fromstring(sheet_data)

            rows_by_index = {}  # {row_idx: {col_idx: value}}
            max_row_idx = -1
            max_col_idx = -1

            for row_elem in sheet_root.iter():
                if _local_tag(row_elem.tag) == 'row':
                    r_str = row_elem.attrib.get('r')
                    row_idx = (int(r_str) - 1) if r_str and r_str.isdigit() else (max_row_idx + 1)
                    if row_idx > max_row_idx:
                        max_row_idx = row_idx

                    for c_elem in row_elem:
                        if _local_tag(c_elem.tag) == 'c':
                            c_ref = c_elem.attrib.get('r')
                            if c_ref:
                                col_idx, _ = split_cell_ref(c_ref)
                            else:
                                col_idx = max_col_idx + 1
                            if col_idx > max_col_idx:
                                max_col_idx = col_idx

                            cell_type = c_elem.attrib.get('t', 'n')

                            # Extract cell value
                            val_str = u''
                            if cell_type == 's':
                                # Shared string index
                                v_elem = None
                                for ch in c_elem:
                                    if _local_tag(ch.tag) == 'v':
                                        v_elem = ch
                                        break
                                if v_elem is not None and v_elem.text:
                                    try:
                                        idx = int(v_elem.text.strip())
                                        if 0 <= idx < len(shared_strings):
                                            val_str = shared_strings[idx]
                                    except ValueError:
                                        pass
                            elif cell_type == 'inlineStr':
                                # Inline string inside <is>
                                parts = []
                                for elem in c_elem.iter():
                                    if _local_tag(elem.tag) == 't' and elem.text:
                                        parts.append(elem.text)
                                val_str = u''.join(parts)
                            elif cell_type == 'b':
                                # Boolean
                                v_elem = None
                                for ch in c_elem:
                                    if _local_tag(ch.tag) == 'v':
                                        v_elem = ch
                                        break
                                if v_elem is not None and v_elem.text:
                                    val_str = u'TRUE' if v_elem.text.strip() == '1' else u'FALSE'
                            else:
                                # Number, formula cached value, or error
                                v_elem = None
                                for ch in c_elem:
                                    if _local_tag(ch.tag) == 'v':
                                        v_elem = ch
                                        break
                                if v_elem is not None and v_elem.text:
                                    val_str = _text(v_elem.text)

                            rows_by_index.setdefault(row_idx, {})[col_idx] = val_str

            # Assemble dense matrix preserving sparse gaps
            sheet_matrix = []
            if max_row_idx >= 0:
                for r in range(max_row_idx + 1):
                    row_dict = rows_by_index.get(r, {})
                    row_list = []
                    # Dense list up to the row's own max column or global max column
                    row_max_col = max(row_dict.keys()) if row_dict else -1
                    target_cols = max(row_max_col + 1, 0)
                    for c in range(target_cols):
                        row_list.append(row_dict.get(c, u''))
                    sheet_matrix.append(row_list)

            result[sname] = sheet_matrix

        return result

    finally:
        archive.close()


def validate_xlsx_structure(file_or_path, zip_backend=None):
    """Verify that an .xlsx package contains all required parts and valid relationships.

    Returns (is_valid, missing_parts_list).
    """
    backend = zip_backend or DEFAULT_ZIP_BACKEND
    archive = backend.open_reader(file_or_path)
    try:
        namelist = set(archive.namelist())
        required = [
            '[Content_Types].xml',
            '_rels/.rels',
            'xl/workbook.xml',
            'xl/_rels/workbook.xml.rels',
            'xl/styles.xml',
        ]
        missing = [req for req in required if req not in namelist]
        # At least one sheet should exist
        has_sheet = any(name.startswith('xl/worksheets/sheet') for name in namelist)
        if not has_sheet:
            missing.append('xl/worksheets/sheet1.xml')

        # Structural validation for worksheet XML and mergeCells
        for name in sorted(namelist):
            if name.startswith('xl/worksheets/sheet') and name.endswith('.xml'):
                try:
                    data = archive.read(name)
                    root = ET.fromstring(data)
                    tags = [_local_tag(child.tag) for child in root]
                    sd_idx = tags.index('sheetData') if 'sheetData' in tags else -1
                    mc_idx = tags.index('mergeCells') if 'mergeCells' in tags else -1
                    dv_idx = tags.index('dataValidations') if 'dataValidations' in tags else -1
                    pm_idx = tags.index('pageMargins') if 'pageMargins' in tags else -1

                    if mc_idx != -1:
                        if sd_idx != -1 and mc_idx < sd_idx:
                            missing.append('{0}: mergeCells must follow sheetData'.format(name))
                        if dv_idx != -1 and mc_idx > dv_idx:
                            missing.append('{0}: mergeCells must precede dataValidations'.format(name))
                        if pm_idx != -1 and mc_idx > pm_idx:
                            missing.append('{0}: mergeCells must precede pageMargins'.format(name))
                except Exception as ex:
                    missing.append('{0}: XML parse error: {1}'.format(name, ex))

        return (len(missing) == 0), missing
    finally:
        archive.close()
