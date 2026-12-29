# -*- coding: utf-8 -*-
"""Schedules to Excel (.xlsx) engine for Sheet Studio P9.

Two-layer architecture:
1. Revit Reader:
   - `read_schedule(doc, view_schedule)`: extracts schedule table data,
     sections (header, body, summary), cell text, merges, column widths,
     and itemization state into a pure grid dictionary.
   - All Revit API imports are located inside functions.
   - Excludes revision schedules and panel schedules.
2. Pure Writer:
   - `parse_numeric_value(val, decimal_symbol='.')`: parses pure numbers
     while preserving leading zeros, units, and non-numeric codes as text.
   - `feet_to_excel_column_width(width_ft)`: converts Revit column widths in feet
     to Excel character widths.
   - `grid_to_sheet(grid, parse_numbers=True)`: maps grid dict to `WorksheetSpec`
     with preserved merges, bold header rows, column widths, and frozen header pane.
   - `write_schedules_workbook(grids, path)`: writes multiple schedules to an
     Excel workbook with unique sanitized sheet names.

Revit API Documentation references (2022-2025):
- ViewSchedule.GetTableData / TableView.GetTableData:
  https://www.revitapidocs.com/2024/7f5dcbc8-aa78-0cb1-9721-36ba95701460.htm
- TableData.GetSectionData:
  https://www.revitapidocs.com/2024/b3b9b478-f7aa-d6ec-ff2c-bce03ec84a32.htm
- TableSectionData.NumberOfRows:
  https://www.revitapidocs.com/2024/9f848ca7-ea65-d0c8-47fb-49ce8bf08e33.htm
- TableSectionData.NumberOfColumns:
  https://www.revitapidocs.com/2024/370217ec-d183-4a0b-8d00-47b29352ef1a.htm
- TableSectionData.FirstRowNumber:
  https://www.revitapidocs.com/2024/3807d9bc-cb9b-4ff0-aa75-c518ca83dcbb.htm
- TableSectionData.FirstColumnNumber:
  https://www.revitapidocs.com/2024/6bb088be-bfa9-15ee-ea02-a7d0c3eb1a44.htm
- ViewSchedule.GetCellText / TableView.GetCellText:
  https://www.revitapidocs.com/2024/5b22b10a-36ee-86df-5858-a28a306ae443.htm
- TableSectionData.GetMergedCell:
  https://www.revitapidocs.com/2024/16e1e695-1f9e-d39b-e853-eb2a297b4ec5.htm
- TableMergedCell (Top, Left, Bottom, Right):
  https://www.revitapidocs.com/2024/d9760773-455b-fcf6-0421-4fa2c64b6300.htm
- TableSectionData.GetColumnWidth:
  https://www.revitapidocs.com/2024/b7324ba2-16e7-1339-d3e9-79815049cf1c.htm
- SectionType (Header, Body, Summary):
  https://www.revitapidocs.com/2024/fbbcbfa0-c088-294b-a9b0-13f0ce51152d.htm
- ScheduleDefinition.IsItemized:
  https://www.revitapidocs.com/2024/3a593740-ea86-77e8-e564-9694ce22c60c.htm
- ViewSchedule.IsTitleblockRevisionSchedule:
  https://www.revitapidocs.com/2024/49ee7dbf-5085-f53d-2495-296bc87f1ba9.htm

Note on hidden columns:
- The Revit API does not expose a `TableSectionData.IsColumnHidden` method or property.
  Instead, when a schedule field is hidden via `ScheduleField.IsHidden = true`, Revit
  automatically omits the column from `TableSectionData`. The code checks for an
  `IsColumnHidden` member dynamically for forward compatibility.
"""
import re

from bainona.xlsx_core import (
    WorksheetSpec,
    make_unique_sheet_names,
    sanitize_sheet_name,
    write_workbook,
)

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)


def _text(val):
    return u'' if val is None else text_type(val)


# ---------------------------------------------------------------------------
# Number Parsing Helper
# ---------------------------------------------------------------------------

_LEADING_ZERO_RE = re.compile(r'^[+-]?0\d+')
_INT_DOT_RE = re.compile(r'^[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)$')
_FLOAT_DOT_RE = re.compile(r'^[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d+$')
_INT_COMMA_RE = re.compile(r'^[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+)$')
_FLOAT_COMMA_RE = re.compile(r'^[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+),\d+$')


def parse_numeric_value(val, decimal_symbol='.'):
    """Parse pure numeric values into int or float.

    Rules:
    - Pure numbers and decimals (with thousands separators and document's decimal symbol)
      become int or float.
    - Values with leading zeros ("001", "-007") stay text.
    - Values with units ("45 m²", "100 mm", "12.5 kg") stay text.
    - Non-numeric strings, codes ("A-101"), and empty strings stay text.
    """
    if val is None:
        return u''
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return val

    s = _text(val).strip()
    if not s:
        return s

    # Leading zeros check: "001", "0123", "-007" must stay text
    # Note: "0", "0.0", "0.5" are allowed
    if _LEADING_ZERO_RE.match(s):
        return val

    if decimal_symbol == ',':
        # Comma is decimal separator, dot is thousands separator
        if _INT_COMMA_RE.match(s):
            clean = s.replace(u'.', u'')
            try:
                return int(clean)
            except ValueError:
                return val
        if _FLOAT_COMMA_RE.match(s):
            clean = s.replace(u'.', u'').replace(u',', u'.')
            try:
                return float(clean)
            except ValueError:
                return val
    else:
        # Dot is decimal separator, comma is thousands separator
        if _INT_DOT_RE.match(s):
            clean = s.replace(u',', u'')
            try:
                return int(clean)
            except ValueError:
                return val
        if _FLOAT_DOT_RE.match(s):
            clean = s.replace(u',', u'')
            try:
                return float(clean)
            except ValueError:
                return val

    return val


# ---------------------------------------------------------------------------
# Column Width Converter
# ---------------------------------------------------------------------------

def feet_to_excel_column_width(width_ft):
    """Convert Revit schedule column width in feet to Excel character width.

    In Revit, `TableSectionData.GetColumnWidth(c)` returns decimal feet on sheet.
    1 ft = 12 inches; ~8.5-10 characters per inch in Calibri 11 => factor ~100.
    A column of 0.15 ft (1.8 inches) converts to 15.0 characters.
    Clamped to a minimum readable width of 8.0.
    """
    if width_ft is None:
        return 12.0
    try:
        w_float = float(width_ft)
    except (ValueError, TypeError):
        return 12.0
    if w_float <= 0.0:
        return 8.0
    w = round(w_float * 100.0, 1)
    return max(w, 8.0)


# ---------------------------------------------------------------------------
# Revit Reader Layer
# ---------------------------------------------------------------------------

def read_schedule(doc, view_schedule):
    """Read a Revit ViewSchedule into a pure Python grid dictionary.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document or None
        Revit document containing the schedule.
    view_schedule : Autodesk.Revit.DB.ViewSchedule
        Schedule view to read.

    Returns
    -------
    dict
        {
            'name': str,
            'sections': [
                {'kind': 'header'|'body'|'summary', 'rows': [[cell text...]]}
            ],
            'merges': [(row, col, row_span, col_span)],
            'column_widths_ft': [float...],
            'is_itemized': bool,
        }

    Raises
    ------
    ValueError
        If the schedule is a revision schedule or panel schedule.
    """
    # Exclude revision schedules:
    # `IsTitleblockRevisionSchedule` identifies internal schedules that only
    # exist within title blocks. They cannot be exported as standalone schedules.
    if getattr(view_schedule, 'IsTitleblockRevisionSchedule', False):
        name = getattr(view_schedule, 'Name', 'Revision Schedule')
        raise ValueError(
            "Revision schedule '{0}' cannot be exported as a standalone schedule "
            "(internal to title blocks).".format(name)
        )

    # Exclude panel schedules:
    # Panel schedules are `PanelScheduleView` (in Autodesk.Revit.DB.Electrical),
    # not ViewSchedule. They represent a slot/circuit branch template layout
    # rather than a tabular ScheduleDefinition.
    type_name = view_schedule.__class__.__name__
    if (type_name == 'PanelScheduleView' or
            getattr(view_schedule, 'IsPanelSchedule', False) or
            'PanelSchedule' in type_name):
        name = getattr(view_schedule, 'Name', 'Panel Schedule')
        raise ValueError(
            "Panel schedule '{0}' is not supported by read_schedule "
            "(PanelScheduleView uses a specialized slot template).".format(name)
        )

    # Import SectionType dynamically
    try:
        from Autodesk.Revit.DB import SectionType
        section_types = [
            (SectionType.Header, 'header'),
            (SectionType.Body, 'body'),
            (SectionType.Summary, 'summary'),
        ]
    except ImportError:
        # Offline or mock fallback
        class MockSectionType(object):
            Header = 'Header'
            Body = 'Body'
            Summary = 'Summary'

        section_types = [
            (MockSectionType.Header, 'header'),
            (MockSectionType.Body, 'body'),
            (MockSectionType.Summary, 'summary'),
        ]

    schedule_name = _text(getattr(view_schedule, 'Name', 'Schedule'))

    # Determine is_itemized from schedule definition
    is_itemized = True
    definition = getattr(view_schedule, 'Definition', None)
    if definition is not None and hasattr(definition, 'IsItemized'):
        try:
            is_itemized = bool(definition.IsItemized)
        except Exception:
            pass

    # Retrieve TableData
    table_data = None
    if hasattr(view_schedule, 'GetTableData'):
        table_data = view_schedule.GetTableData()

    if table_data is None:
        return {
            'name': schedule_name,
            'sections': [],
            'merges': [],
            'column_widths_ft': [],
            'is_itemized': is_itemized,
        }

    sections = []
    merges = []
    seen_merges = set()
    column_widths_ft = []
    section_start_row = 0

    for st_val, kind in section_types:
        section_data = None
        if hasattr(table_data, 'GetSectionData'):
            try:
                section_data = table_data.GetSectionData(st_val)
            except Exception:
                section_data = None

        if section_data is None:
            continue

        num_rows = getattr(section_data, 'NumberOfRows', 0)
        num_cols = getattr(section_data, 'NumberOfColumns', 0)
        if num_rows <= 0 or num_cols <= 0:
            continue

        first_row = getattr(section_data, 'FirstRowNumber', 0)
        first_col = getattr(section_data, 'FirstColumnNumber', 0)

        # Skip hidden columns if the API exposes it (TableSectionData.IsColumnHidden)
        visible_cols = []
        for c in range(first_col, first_col + num_cols):
            if hasattr(section_data, 'IsColumnHidden'):
                try:
                    if section_data.IsColumnHidden(c):
                        continue
                except Exception:
                    pass
            visible_cols.append(c)

        col_map = {c: i for i, c in enumerate(visible_cols)}

        # The body has every column; a title or header section may have only one.
        if not column_widths_ft or kind == 'body':
            column_widths_ft = []
            for c in visible_cols:
                w_ft = 0.15
                if hasattr(section_data, 'GetColumnWidth'):
                    try:
                        w_ft = float(section_data.GetColumnWidth(c))
                    except Exception:
                        w_ft = 0.15
                column_widths_ft.append(w_ft)

        # Read cell texts
        section_rows = []
        for r in range(first_row, first_row + num_rows):
            row_cells = []
            for c in visible_cols:
                cell_text = u''
                if hasattr(view_schedule, 'GetCellText'):
                    try:
                        cell_text = view_schedule.GetCellText(st_val, r, c)
                    except Exception:
                        cell_text = u''
                if not cell_text and hasattr(section_data, 'GetCellText'):
                    try:
                        cell_text = section_data.GetCellText(r, c)
                    except Exception:
                        cell_text = u''
                row_cells.append(_text(cell_text))
            section_rows.append(row_cells)

        # Read merged cells
        for r in range(first_row, first_row + num_rows):
            for c in visible_cols:
                if hasattr(section_data, 'GetMergedCell'):
                    merged = None
                    try:
                        merged = section_data.GetMergedCell(r, c)
                    except Exception:
                        merged = None

                    if merged is not None:
                        top = getattr(merged, 'Top', getattr(merged, 'top', None))
                        bottom = getattr(merged, 'Bottom', getattr(merged, 'bottom', None))
                        left = getattr(merged, 'Left', getattr(merged, 'left', None))
                        right = getattr(merged, 'Right', getattr(merged, 'right', None))

                        if (top is not None and bottom is not None and
                                left is not None and right is not None):
                            if bottom > top or right > left:
                                global_r = section_start_row + (top - first_row)
                                global_c = col_map.get(left, left - first_col)
                                r_span = bottom - top + 1
                                c_span = (col_map.get(right, right - first_col) - global_c + 1
                                          if left in col_map and right in col_map
                                          else right - left + 1)
                                m_key = (global_r, global_c, r_span, c_span)
                                if m_key not in seen_merges:
                                    seen_merges.add(m_key)
                                    merges.append(m_key)

        section_start_row += num_rows
        sections.append({'kind': kind, 'rows': section_rows})

    return {
        'name': schedule_name,
        'sections': sections,
        'merges': merges,
        'column_widths_ft': column_widths_ft,
        'is_itemized': is_itemized,
    }


# ---------------------------------------------------------------------------
# Pure Writer Layer
# ---------------------------------------------------------------------------

def grid_to_sheet(grid, parse_numbers=True, decimal_symbol='.'):
    """Convert a pure schedule grid dictionary to a WorksheetSpec.

    Parameters
    ----------
    grid : dict
        Schedule grid dictionary from `read_schedule` or fake test grid.
    parse_numbers : bool, optional
        Whether to convert pure numbers/decimals to numeric cells (default True).
    decimal_symbol : str, optional
        Decimal separator ('.' or ',').

    Returns
    -------
    WorksheetSpec
        Configured worksheet spec with bold header section rows, column widths,
        preserved merges, and frozen header pane.
    """
    raw_name = grid.get('name', 'Schedule')
    sheet_name = sanitize_sheet_name(raw_name)

    sections = grid.get('sections', [])
    all_rows = []
    header_row_indices = set()

    for section in sections:
        kind = section.get('kind', 'body')
        for row in section.get('rows', []):
            row_idx = len(all_rows)
            if kind == 'header':
                header_row_indices.add(row_idx)

            parsed_row = []
            for cell_val in row:
                if parse_numbers and kind != 'header':
                    val = parse_numeric_value(cell_val, decimal_symbol=decimal_symbol)
                else:
                    val = cell_val
                parsed_row.append(val)
            all_rows.append(parsed_row)

    # Column widths conversion from feet to Excel character widths
    widths_ft = grid.get('column_widths_ft', [])
    col_widths = {i: feet_to_excel_column_width(w) for i, w in enumerate(widths_ft)}

    # Merged cells
    merges = list(grid.get('merges', []))

    # Frozen header row: freeze all header section rows (or row 1 if headers exist)
    freeze_count = (max(header_row_indices) + 1) if header_row_indices else (1 if all_rows else 0)

    return WorksheetSpec(
        name=sheet_name,
        headers=None,  # All rows are stored uniformly in rows
        rows=all_rows,
        column_widths=col_widths,
        merges=merges,
        bold_rows=header_row_indices,
        freeze_header=bool(freeze_count > 0),
        freeze_rows=freeze_count if freeze_count > 0 else None,
        bold_style='header',
    )


def write_schedules_workbook(grids, path, meta=None, parse_numbers=True,
                             decimal_symbol='.', zip_backend=None):
    """Write one or more schedule grids into an Excel (.xlsx) workbook.

    Each schedule is exported to its own worksheet with:
    - Unique, sanitized sheet names (max 31 chars, forbidden characters stripped).
    - Bold header section styling.
    - Column widths converted from feet.
    - Merged cells preserved.
    - Frozen header pane.

    Parameters
    ----------
    grids : list of dict
        List of schedule grid dictionaries.
    path : str or file-like
        Target file path or open writable bytes stream.
    meta : dict, optional
        Metadata dictionary for the hidden '_meta' sheet.
    parse_numbers : bool, optional
        Whether to convert pure numbers/decimals to numeric cells (default True).
    decimal_symbol : str, optional
        Decimal separator ('.' or ',').
    zip_backend : ZipBackend, optional
        Custom ZIP backend.
    """
    if not grids:
        empty_spec = WorksheetSpec(name='Schedules', rows=[])
        write_workbook(path, [empty_spec], meta=meta, zip_backend=zip_backend)
        return

    # Deduplicate and sanitize sheet names across all schedules
    raw_names = [g.get('name', 'Schedule') for g in grids]
    unique_names = make_unique_sheet_names(raw_names)

    sheets = []
    for grid, uname in zip(grids, unique_names):
        spec = grid_to_sheet(grid, parse_numbers=parse_numbers, decimal_symbol=decimal_symbol)
        spec.name = uname
        sheets.append(spec)

    write_workbook(path, sheets, meta=meta, zip_backend=zip_backend)
