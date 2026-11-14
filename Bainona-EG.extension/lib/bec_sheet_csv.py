# -*- coding: utf-8 -*-
# bec_sheet_csv.py -- Shared CSV round-trip logic for the Sheets-panel tools.
# Author: Omar Abdelaziz
#
# Used by Sheet Creator (import/create + export) and, later, Sheet Manager
# (grid round-trip). Parsing and writing are pure Python; the two doc-touching
# helpers (collect_sheet_rows, apply_row) do READS and parameter WRITES only --
# apply_row must be called inside the caller's transaction.
#
# CSV contract
# ------------
#   Header row required. Reserved headers (any capitalisation, spaces ignored):
#     SheetNumber -- match key on import (update if it exists, create if not)
#     SheetName   -- sheet name
#     Views       -- pipe-separated view names to place on the sheet
#   Every other header is treated as a sheet PARAMETER NAME and must match the
#   Revit parameter name exactly (e.g. "Drawn By", "Sheet Issue Date").
#
# Files are written UTF-8 with BOM so Excel opens them with correct accents.

import csv

from bainona.ids import id_int
from Autodesk.Revit.DB import StorageType

# Reserved headers, compared via _norm_header().
RESERVED_HEADERS = ('sheetnumber', 'sheetname', 'views')


def _norm_header(header):
    """Lower-case a header and drop spaces/underscores for comparison."""
    return (header or '').strip().lower().replace(' ', '').replace('_', '')


def is_reserved(header):
    return _norm_header(header) in RESERVED_HEADERS


def _dec(s):
    """Decode UTF-8 (with or without BOM), then the Windows ANSI code page,
    then Latin-1."""
    if not isinstance(s, str):
        return s
    try:
        out = s.decode('utf-8')
    except Exception:
        try:
            from System import Array, Byte
            from System.Text import Encoding
            out = Encoding.Default.GetString(Array[Byte](bytearray(s)))
        except Exception:
            try:
                out = s.decode('latin-1')
            except Exception:
                return s
    if out and out[:1] == u'\ufeff':
        out = out[1:]
    return out


def parse(path):
    """Parse a sheets CSV.

    Returns (headers, rows):
      headers -- [unicode] as written in the file (original capitalisation)
      rows    -- [{header: unicode value}] blank rows skipped

    A first row containing 'sheet' plus 'number' or 'name' is the header row.
    Headerless two-column files (v1 format) still work: the columns are taken
    as SheetNumber, SheetName.
    """
    with open(path, 'rb') as f:
        header_line = f.readline()
        delimiter = ';' if ';' in header_line and ',' not in header_line else ','
        f.seek(0)
        raw = list(csv.reader(f, delimiter=delimiter))
    if not raw:
        return [], []

    first = [_dec(c) for c in raw[0]]
    joined = ' '.join(first).lower()
    if 'sheet' in joined and ('number' in joined or 'name' in joined):
        headers = [h.strip() for h in first]
        data = raw[1:]
    else:
        headers = [u'SheetNumber', u'SheetName']
        data = raw

    rows = []
    for r in data:
        if not r:
            continue
        vals = [_dec(c).strip() for c in r]
        if not any(vals):
            continue
        row = {}
        for i, h in enumerate(headers):
            if not h:
                continue
            row[h] = vals[i] if i < len(vals) else u''
        rows.append(row)
    return headers, rows


def write_csv(path, headers, rows):
    """Write rows (list of {header: value}) to `path` as UTF-8-with-BOM CSV.
    Pure Python -- safe to call from a WPF handler."""
    with open(path, 'wb') as f:
        f.write('\xef\xbb\xbf')
        w = csv.writer(f)
        w.writerow([_enc(h) for h in headers])
        for row in rows:
            w.writerow([_enc(row.get(h, u'')) for h in headers])


def _enc(value):
    if value is None:
        return ''
    if isinstance(value, unicode):          # noqa: F821 -- IronPython 2.7
        return value.encode('utf-8')
    return str(value)


# =============================================================================
# Revit reads -- export snapshot
# =============================================================================

def param_value_string(param):
    """Display string for a parameter (what the user would see in Revit)."""
    try:
        st = param.StorageType
        if st == StorageType.String:
            return param.AsString() or u''
        vs = param.AsValueString()
        if vs is not None:
            return vs
        if st == StorageType.Integer:
            return u'{0}'.format(param.AsInteger())
        if st == StorageType.Double:
            return u'{0}'.format(param.AsDouble())
        if st == StorageType.ElementId:
            eid = param.AsElementId()
            return u'{0}'.format(id_int(eid)) if eid is not None else u''
    except Exception:
        pass
    return u''


def collect_param_names(sheets):
    """Union of instance-parameter names across `sheets`, sorted. The two
    built-ins exported as SheetNumber / SheetName are excluded."""
    names = set()
    for s in sheets:
        try:
            for p in s.Parameters:
                try:
                    n = p.Definition.Name
                except Exception:
                    continue
                if n and n not in ('Sheet Number', 'Sheet Name'):
                    names.add(n)
        except Exception:
            pass
    return sorted(names)


def collect_writable_param_data(doc, sheets):
    """(sorted names, {sheet_id_int: {name: value}}) for every WRITABLE
    String / Integer / Double instance parameter across `sheets` -- the set
    Sheet Manager can offer as editable grid columns. Read-only collection.

    Names containing [ or ] are skipped: they would break the WPF indexer
    binding paths the dynamic columns use.
    """
    names = set()
    values = {}
    for s in sheets:
        row = {}
        try:
            for p in s.Parameters:
                try:
                    n = p.Definition.Name
                except Exception:
                    continue
                if not n or n in ('Sheet Number', 'Sheet Name'):
                    continue
                if '[' in n or ']' in n or ',' in n or '^' in n:
                    continue
                try:
                    if p.IsReadOnly:
                        continue
                    st = p.StorageType
                except Exception:
                    continue
                if st not in (StorageType.String, StorageType.Integer,
                              StorageType.Double):
                    continue
                names.add(n)
                row[n] = param_value_string(p)
        except Exception:
            pass
        try:
            values[id_int(s.Id)] = row
        except Exception:
            pass
    return sorted(names), values


def collect_sheet_rows(doc, sheets, param_names):
    """Snapshot rows for export: [{SheetNumber, SheetName, <param>: value}].
    Read-only."""
    rows = []
    for s in sheets:
        row = {}
        try:
            row[u'SheetNumber'] = s.SheetNumber
            row[u'SheetName'] = s.Name
        except Exception:
            continue
        for n in param_names:
            try:
                p = s.LookupParameter(n)
                row[n] = param_value_string(p) if p is not None else u''
            except Exception:
                row[n] = u''
        rows.append(row)
    return rows


# =============================================================================
# Revit writes -- import (caller owns the transaction)
# =============================================================================

def apply_row(doc, sheet, row, headers):
    """Write the non-reserved columns of `row` onto `sheet` as parameters.

    Caller owns the transaction. Empty cells are skipped (they never blank an
    existing value). Returns (applied_count, errors:[str]).
    """
    applied = 0
    errors = []
    for h in headers:
        if not h or is_reserved(h):
            continue
        value = (row.get(h) or u'').strip()
        if not value:
            continue
        try:
            param = sheet.LookupParameter(h)
        except Exception:
            param = None
        if param is None:
            errors.append(u'column "{0}": no such sheet parameter'.format(h))
            continue
        if param.IsReadOnly:
            errors.append(u'column "{0}": parameter is read-only'.format(h))
            continue
        try:
            st = param.StorageType
            if st == StorageType.String:
                param.Set(value)
            elif st == StorageType.Integer:
                low = value.lower()
                if low in ('yes', 'true', 'y'):
                    param.Set(1)
                elif low in ('no', 'false', 'n'):
                    param.Set(0)
                else:
                    param.Set(int(value))
            elif st == StorageType.Double:
                # SetValueString parses in the document's display units.
                if not param.SetValueString(value):
                    raise Exception("could not parse '{0}' for {1}".format(value, h))
            else:
                errors.append(u'column "{0}": unsupported parameter type'.format(h))
                continue
            applied += 1
        except Exception as ex:
            errors.append(u'column "{0}": {1}'.format(h, str(ex)))
    return applied, errors


def views_from_row(row):
    """Split the reserved Views cell ("Plan L1|Section A") into a clean list
    of view names. Returns [] when the column is absent/empty."""
    for h in row.keys():
        if _norm_header(h) == 'views':
            raw = row.get(h) or u''
            return [p.strip() for p in raw.split(u'|') if p.strip()]
    return []
