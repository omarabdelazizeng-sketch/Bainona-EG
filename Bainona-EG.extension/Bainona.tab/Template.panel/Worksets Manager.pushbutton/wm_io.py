# -*- coding: utf-8 -*-
# Worksets Manager -- workset list files: read and write .xlsx / .csv / .txt.
# Author: Omar Abdelaziz
#
# Pure file I/O, no Revit: safe to call from WPF handlers.
#
# File contract (all three formats carry the same thing):
#   Workset Name | Visible In All Views
#   - Visible is Yes / No, optional (blank = leave as is / Revit default).
#   - .txt is one name per line; a TAB may separate a Yes/No visibility.
#
# Excel goes through the xlrd 1.1 + xlsxwriter that ship inside pyRevit's own
# site-packages, so nothing needs installing and Excel itself need not be on
# the machine. Both are imported lazily: if either is missing or fails on a
# file, only the .xlsx path is affected and the error tells the user to use
# CSV instead.

import codecs
import csv
import os

import wm_model

HEADERS = [u'Workset Name', u'Visible In All Views']

FILE_FILTER_OPEN = ('Workset lists (*.xlsx;*.xls;*.csv;*.txt)|*.xlsx;*.xls;*.csv;*.txt|'
                    'Excel (*.xlsx;*.xls)|*.xlsx;*.xls|CSV (*.csv)|*.csv|'
                    'Text (*.txt)|*.txt')
FILE_FILTER_SAVE = 'Excel (*.xlsx)|*.xlsx|CSV (*.csv)|*.csv|Text (*.txt)|*.txt'


class ListFileError(Exception):
    """A list file could not be read or written; message is user-facing."""


# =============================================================================
# READ
# =============================================================================

def read_list(path):
    """Read a workset list file -> (entries, warnings).

    entries  -- [(name, visible_or_None)]
    warnings -- [text] worth showing the user (numeric cells, skipped rows)
    Raises ListFileError with a user-facing message.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext in ('.xlsx', '.xls'):
        return wm_model.entries_from_table(_read_excel(path))
    if ext == '.csv':
        return wm_model.entries_from_table(_read_csv(path))
    return wm_model.entries_from_lines(_read_text_lines(path))


def _read_excel(path):
    try:
        import xlrd
    except Exception as ex:
        raise ListFileError(
            u'Excel reading is not available in this pyRevit install ({0}).\n'
            u'Save the sheet as CSV and import that instead.'.format(ex))
    try:
        book = xlrd.open_workbook(path)
        sheet = None
        for candidate in book.sheets():
            if candidate.name.strip().lower() == u'worksets':
                sheet = candidate
                break
        if sheet is None:
            sheet = book.sheet_by_index(0)
        table = []
        for i in range(sheet.nrows):
            table.append([_xl_cell(cell) for cell in sheet.row(i)])
        return table
    except Exception as ex:
        raise ListFileError(
            u'Could not read this Excel file:\n{0}\n\nIf it is open in Excel, close '
            u'it and retry; otherwise save it as CSV and import that.'.format(ex))


def _xl_cell(cell):
    """xlrd cell -> plain value. Numbers stay floats so wm_model can warn
    about lost leading zeros; booleans become bools; errors become blank."""
    # xlrd ctypes: 0 empty, 1 text, 2 number, 3 date, 4 boolean, 5 error, 6 blank
    ctype = cell.ctype
    if ctype in (0, 5, 6):
        return u''
    if ctype == 4:
        return bool(cell.value)
    return cell.value


def _read_csv(path):
    try:
        with open(path, 'rb') as f:
            delimiter = _sniff_delimiter(f.readline())
            f.seek(0)
            raw = list(csv.reader(f, delimiter=delimiter))
    except Exception as ex:
        raise ListFileError(u'Could not read CSV:\n{0}'.format(ex))
    return [[_decode(c) for c in row] for row in raw]


def _sniff_delimiter(first_line):
    """Excel writes ';' instead of ',' in locales whose decimal mark is a
    comma. Pick whichever separator the first line actually uses."""
    candidates = [';', '\t', ',']
    counts = [(first_line.count(d), d) for d in candidates]
    best = max(counts)
    return best[1] if best[0] > 0 else ','


def _read_text_lines(path):
    try:
        with open(path, 'rb') as f:
            data = f.read()
    except Exception as ex:
        raise ListFileError(u'Could not read text file:\n{0}'.format(ex))
    return _decode(data).splitlines()


def _decode(value):
    """Raw file bytes -> text. UTF-8 (BOM or not) first, Latin-1 fallback --
    same policy as bec_sheet_csv, so lists saved by Excel or Notepad both read
    cleanly. Always decode: under IronPython a byte string read in 'rb' mode
    is still a `str`, so an isinstance test cannot tell bytes from text."""
    try:
        text = value.decode('utf-8')
    except Exception:
        try:
            text = value.decode('latin-1')
        except Exception:
            text = value
    if text[:1] == u'﻿':
        text = text[1:]
    return text


# =============================================================================
# WRITE
# =============================================================================

def write_list(path, rows):
    """Write (name, visible) pairs to `path`; format from the extension.
    Raises ListFileError with a user-facing message."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == '.xlsx':
            _write_excel(path, rows)
        elif ext == '.csv':
            _write_csv(path, rows)
        else:
            _write_text(path, rows)
    except ListFileError:
        raise
    except Exception as ex:
        raise ListFileError(u'Export failed:\n{0}\n\nIf the file is open in '
                            u'Excel, close it and retry.'.format(ex))


def _yes_no(visible):
    return u'Yes' if visible else u'No'


def _write_excel(path, rows):
    try:
        import xlsxwriter
    except Exception as ex:
        raise ListFileError(u'Excel writing is not available in this pyRevit '
                            u'install ({0}). Export as CSV instead.'.format(ex))
    book = xlsxwriter.Workbook(path)
    try:
        sheet = book.add_worksheet('Worksets')
        bold = book.add_format({'bold': True})
        # Text format on the name column, so a name typed in later as 01
        # stays "01" instead of becoming the number 1.
        as_text = book.add_format({'num_format': '@'})
        sheet.set_column(0, 0, 48, as_text)
        sheet.set_column(1, 1, 22)
        sheet.write_row(0, 0, HEADERS, bold)
        for i, (name, visible) in enumerate(rows, 1):
            sheet.write_string(i, 0, name, as_text)
            sheet.write_string(i, 1, _yes_no(visible))
        sheet.freeze_panes(1, 0)
    finally:
        book.close()


def _write_csv(path, rows):
    # UTF-8 with BOM so Excel opens accented names correctly.
    with open(path, 'wb') as f:
        f.write(codecs.BOM_UTF8)
        w = csv.writer(f)
        w.writerow([h.encode('utf-8') for h in HEADERS])
        for name, visible in rows:
            w.writerow([name.encode('utf-8'), _yes_no(visible).encode('utf-8')])


def _write_text(path, rows):
    with codecs.open(path, 'w', 'utf-8-sig') as f:
        for name, visible in rows:
            f.write(u'{0}\t{1}\r\n'.format(name, _yes_no(visible)))
