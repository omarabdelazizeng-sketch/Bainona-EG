# -*- coding: utf-8 -*-
"""Pure Python logic for the Bainona Excel Table tool.

Handles:
- Range parsing (A1 notation, whole sheet = used range; named ranges are out of scope for v1)
- Trimming trailing empty rows and columns
- Column widths calculation from text length (paper mm, min/max bounds, scale factor)
- Row heights calculation from line count (multi-line cells)
- Table layout: text note placements, internal grid line segments, outer border segments
- Merged cells handling (from merge info if present, otherwise none)
- Link record schema v1 serialization, storage and status evaluation

Pure-Python module: runs identically under IronPython 2.7 and CPython 3.
Zero Revit API or WPF dependencies.
"""

from __future__ import division

from collections import namedtuple
import datetime
import io
import json
import os
import re

try:
    _text_type = unicode
    string_types = (basestring,)
except NameError:
    _text_type = str
    string_types = (str,)


def _to_text(val):
    if val is None:
        return u''
    return _text_type(val)


# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------

TextPlacement = namedtuple(
    'TextPlacement',
    ['row', 'col', 'x', 'y', 'text', 'bold', 'alignment']
)


class TableLayout(object):
    """Holds calculated text placements, grid lines and border lines in paper mm."""

    def __init__(self, text_placements, grid_lines, border_lines,
                 col_widths=None, row_heights=None, total_width=0.0, total_height=0.0):
        self.text_placements = list(text_placements)
        self.grid_lines = list(grid_lines)
        self.border_lines = list(border_lines)
        self.col_widths = list(col_widths) if col_widths is not None else []
        self.row_heights = list(row_heights) if row_heights is not None else []
        self.total_width = float(total_width)
        self.total_height = float(total_height)

    def __iter__(self):
        """Allow tuple unpacking: text_placements, grid_lines, border_lines = layout(...)"""
        return iter((self.text_placements, self.grid_lines, self.border_lines))

    def __getitem__(self, item):
        if isinstance(item, int):
            return (self.text_placements, self.grid_lines, self.border_lines)[item]
        elif isinstance(item, string_types):
            if hasattr(self, item):
                return getattr(self, item)
            raise KeyError(item)
        raise TypeError('Invalid index: {0}'.format(item))


# ---------------------------------------------------------------------------
# Range Parsing & Coordinate Helpers
# ---------------------------------------------------------------------------

_CELL_REF_RE = re.compile(r'^\$?([A-Za-z]+)\$?([1-9][0-9]*)$')
_RANGE_RE = re.compile(
    r'^\$?([A-Za-z]+)\$?([1-9][0-9]*)\s*:\s*\$?([A-Za-z]+)\$?([1-9][0-9]*)$'
)


def col_to_letter(col_idx):
    """Convert 0-indexed column integer to Excel column letter (0 -> 'A', 25 -> 'Z', 26 -> 'AA')."""
    if col_idx < 0:
        raise ValueError('Column index must be non-negative: {0}'.format(col_idx))
    res = []
    col = col_idx + 1
    while col > 0:
        col, rem = divmod(col - 1, 26)
        res.append(chr(65 + rem))
    return ''.join(reversed(res))


def letter_to_col(letter):
    """Convert Excel column letter to 0-indexed integer ('A' -> 0, 'Z' -> 25, 'AA' -> 26)."""
    clean = letter.strip().upper()
    if not clean or not clean.isalpha():
        raise ValueError('Invalid column letter: {0}'.format(letter))
    col = 0
    for ch in clean:
        col = col * 26 + (ord(ch) - ord('A') + 1)
    return col - 1


def parse_cell_ref(ref_str):
    """Parse single cell reference (e.g. 'A1', '$B$10') into 0-indexed (row_idx, col_idx)."""
    match = _CELL_REF_RE.match(ref_str.strip())
    if not match:
        raise ValueError("Invalid cell reference: '{0}'".format(ref_str))
    col_str, row_str = match.groups()
    return int(row_str) - 1, letter_to_col(col_str)


def parse_range(range_str, total_rows=None, total_cols=None):
    """Parse range string into 0-indexed (min_row, min_col, max_row, max_col).

    Supports:
    - Empty string, None, 'WHOLE', 'ALL': whole used sheet range
    - 'A1:F20': bounding box from A1 to F20
    - 'A1': single cell range (min_row == max_row, min_col == max_col)
    - Named ranges are out of scope for v1: raises ValueError with an explanatory message.
    """
    if range_str is None or not range_str.strip() or range_str.strip().upper() in ('WHOLE', 'ALL', 'USED'):
        min_r = 0
        min_c = 0
        max_r = (total_rows - 1) if (total_rows is not None and total_rows > 0) else None
        max_c = (total_cols - 1) if (total_cols is not None and total_cols > 0) else None
        return min_r, min_c, max_r, max_c

    s = range_str.strip()

    # Range format: A1:F20
    match_range = _RANGE_RE.match(s)
    if match_range:
        c1_str, r1_str, c2_str, r2_str = match_range.groups()
        r1 = int(r1_str) - 1
        c1 = letter_to_col(c1_str)
        r2 = int(r2_str) - 1
        c2 = letter_to_col(c2_str)
        return min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)

    # Single cell format: A1
    match_cell = _CELL_REF_RE.match(s)
    if match_cell:
        c_str, r_str = match_cell.groups()
        r = int(r_str) - 1
        c = letter_to_col(c_str)
        return r, c, r, c

    # Check if this might be a named range or invalid text
    raise ValueError(
        "Named ranges are out of scope for v1: '{0}'. "
        "Please use standard Excel range notation (e.g. A1:F20) or tick whole sheet.".format(s)
    )


# ---------------------------------------------------------------------------
# Slicing & Trimming
# ---------------------------------------------------------------------------

def extract_range(matrix, range_spec=None):
    """Extract a 2D slice from sheet matrix according to range_spec.

    `range_spec` can be a range string ('A1:F20', None) or a 4-tuple
    (min_row, min_col, max_row, max_col).
    Returns dense 2D list of unicode strings.
    """
    if not matrix:
        return []

    total_rows = len(matrix)
    total_cols = max(len(r) for r in matrix) if matrix else 0

    if isinstance(range_spec, tuple) and len(range_spec) == 4:
        min_r, min_c, max_r, max_c = range_spec
    else:
        min_r, min_c, max_r, max_c = parse_range(range_spec, total_rows=total_rows, total_cols=total_cols)

    if max_r is None:
        max_r = total_rows - 1
    if max_c is None:
        max_c = total_cols - 1

    sliced = []
    for r in range(min_r, max_r + 1):
        row_vals = []
        if r < len(matrix):
            orig_row = matrix[r]
            for c in range(min_c, max_c + 1):
                val = orig_row[c] if c < len(orig_row) else u''
                row_vals.append(_to_text(val))
        else:
            for _ in range(min_c, max_c + 1):
                row_vals.append(u'')
        sliced.append(row_vals)

    return sliced


def trim_trailing_empty(cells, keep_min_1x1=True):
    """Trim trailing empty rows and columns from a 2D matrix.

    An empty cell is one whose string value is empty or only whitespace.
    If `keep_min_1x1` is True and the input contained at least one cell,
    a 1x1 matrix `[[u'']]` is returned instead of an empty list.
    """
    if not cells:
        return [[u'']] if keep_min_1x1 else []

    # Copy rows
    rows = [list(r) for r in cells]

    # Trim trailing empty rows
    min_row_count = 1 if keep_min_1x1 else 0
    while len(rows) > min_row_count:
        last_row = rows[-1]
        if all(cell is None or not _to_text(cell).strip() for cell in last_row):
            rows.pop()
        else:
            break

    if not rows:
        return [[u'']] if keep_min_1x1 else []

    # Trim trailing empty columns across all remaining rows
    min_col_count = 1 if keep_min_1x1 else 0
    while len(rows[0]) > min_col_count:
        last_col_idx = len(rows[0]) - 1
        if all(
            last_col_idx >= len(r) or r[last_col_idx] is None or not _to_text(r[last_col_idx]).strip()
            for r in rows
        ):
            for r in rows:
                if len(r) > last_col_idx:
                    r.pop()
        else:
            break

    return rows


# ---------------------------------------------------------------------------
# Widths, Heights & Merges
# ---------------------------------------------------------------------------

def compute_column_widths(cells, scale=2.5, min_width=20.0, max_width=150.0, padding_x=2.0):
    """Compute column widths in paper mm based on max text character count.

    scale: paper mm per character
    min_width: minimum column width in paper mm
    max_width: maximum column width in paper mm
    padding_x: left and right cell padding in paper mm
    """
    if not cells or not cells[0]:
        return []

    num_cols = max(len(r) for r in cells)
    widths = []

    for c in range(num_cols):
        max_chars = 0
        for r in range(len(cells)):
            if c < len(cells[r]):
                val = cells[r][c]
                if val:
                    lines = _to_text(val).split(u'\n')
                    for line in lines:
                        if len(line) > max_chars:
                            max_chars = len(line)
        raw_width = max_chars * float(scale) + 2.0 * float(padding_x)
        w = max(float(min_width), min(float(max_width), raw_width))
        widths.append(w)

    return widths


def compute_row_heights(cells, base_height=8.0, line_height=4.5, min_height=8.0):
    """Compute row heights in paper mm based on line count of multi-line text cells.

    base_height: default height in paper mm for a 1-line row
    line_height: additional paper mm per extra line of text
    min_height: minimum row height in paper mm
    """
    if not cells:
        return []

    heights = []
    for r in range(len(cells)):
        max_lines = 1
        for c in range(len(cells[r])):
            val = cells[r][c]
            if val:
                lines = _to_text(val).split(u'\n')
                if len(lines) > max_lines:
                    max_lines = len(lines)
        h = max(float(min_height), float(base_height) + (max_lines - 1) * float(line_height))
        heights.append(h)

    return heights


def parse_merge_range(merge_item, row_offset=0, col_offset=0):
    """Parse a merge range specification into 0-indexed (r1, c1, r2, c2) relative to table slice.

    Supports:
    - String e.g. "A1:B2"
    - Tuple / list e.g. (r1, c1, r2, c2)
    - Dict with 'start_row', 'start_col', 'end_row', 'end_col'
    """
    if isinstance(merge_item, string_types):
        r1, c1, r2, c2 = parse_range(merge_item)
    elif isinstance(merge_item, (tuple, list)) and len(merge_item) == 4:
        r1, c1, r2, c2 = merge_item
    elif isinstance(merge_item, dict):
        r1 = merge_item.get('start_row', merge_item.get('r1', 0))
        c1 = merge_item.get('start_col', merge_item.get('c1', 0))
        r2 = merge_item.get('end_row', merge_item.get('r2', r1))
        c2 = merge_item.get('end_col', merge_item.get('c2', c1))
    else:
        return None

    # Adjust for table slice offset
    r1 -= row_offset
    r2 -= row_offset
    c1 -= col_offset
    c2 -= col_offset

    return min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)


# ---------------------------------------------------------------------------
# Table Layout
# ---------------------------------------------------------------------------

def layout(cells, options=None):
    """Generate table layout: text placements, grid lines, and outer border lines in paper mm.

    Parameters
    ----------
    cells : list of list of unicode strings
        2D matrix of cell text values
    options : dict, optional
        Layout configuration options:
        - scale : float (default 2.5 mm per char)
        - min_col_width : float (default 20.0 mm)
        - max_col_width : float (default 150.0 mm)
        - padding_x : float (default 2.0 mm)
        - padding_y : float (default 1.5 mm)
        - base_row_height : float (default 8.0 mm)
        - line_height : float (default 4.5 mm)
        - header_bold : bool (default True)
        - alignment : str ('left', 'centre'/'center', 'right'; default 'left')
        - header_alignment : str (optional, overrides alignment for header row)
        - merges : list of merge specs (from read_workbook merge info if present, otherwise none)
        - row_offset : int (row offset if cells was sliced from a sheet, default 0)
        - col_offset : int (col offset if cells was sliced from a sheet, default 0)

    Returns
    -------
    TableLayout object:
        - text_placements: list of TextPlacement(row, col, x, y, text, bold, alignment)
        - grid_lines: list of ((x1, y1), (x2, y2)) internal line segments
        - border_lines: list of ((x1, y1), (x2, y2)) outer bounding line segments
        - col_widths: list of column widths in mm
        - row_heights: list of row heights in mm
        - total_width: float total table width in mm
        - total_height: float total table height in mm
    """
    if options is None:
        options = {}

    scale = options.get('scale', 2.5)
    min_col_width = options.get('min_col_width', 20.0)
    max_col_width = options.get('max_col_width', 150.0)
    padding_x = options.get('padding_x', 2.0)
    padding_y = options.get('padding_y', 1.5)
    base_row_height = options.get('base_row_height', 8.0)
    line_height = options.get('line_height', 4.5)
    header_bold = options.get('header_bold', True)
    default_alignment = options.get('alignment', 'left').lower()
    if default_alignment in ('center', 'centre'):
        default_alignment = 'centre'
    header_alignment = options.get('header_alignment')
    if header_alignment:
        header_alignment = header_alignment.lower()
        if header_alignment in ('center', 'centre'):
            header_alignment = 'centre'

    merges_raw = options.get('merges') or []
    row_offset = options.get('row_offset', 0)
    col_offset = options.get('col_offset', 0)

    if not cells or not cells[0]:
        return TableLayout([], [], [], [], [], 0.0, 0.0)

    num_rows = len(cells)
    num_cols = max(len(r) for r in cells)

    # Compute column widths and row heights
    col_widths = compute_column_widths(
        cells, scale=scale, min_width=min_col_width, max_width=max_col_width, padding_x=padding_x
    )
    row_heights = compute_row_heights(
        cells, base_height=base_row_height, line_height=line_height
    )

    # Calculate column boundaries (X: 0 -> total_width, going positive right)
    col_x = [0.0]
    for w in col_widths:
        col_x.append(col_x[-1] + w)
    total_width = col_x[-1]

    # Calculate row boundaries (Y: 0 -> -total_height, going negative downwards)
    row_y = [0.0]
    for h in row_heights:
        row_y.append(row_y[-1] - h)
    total_height = abs(row_y[-1])

    # Process and filter merges to only those within table bounds
    valid_merges = []
    covered_cells = set()
    merge_map = {}  # (r1, c1) -> (r1, c1, r2, c2)

    for m in merges_raw:
        parsed = parse_merge_range(m, row_offset=row_offset, col_offset=col_offset)
        if parsed is None:
            continue
        r1, c1, r2, c2 = parsed
        # Check overlap with table
        if r2 < 0 or r1 >= num_rows or c2 < 0 or c1 >= num_cols:
            continue
        r1 = max(0, r1)
        r2 = min(num_rows - 1, r2)
        c1 = max(0, c1)
        c2 = min(num_cols - 1, c2)
        valid_merges.append((r1, c1, r2, c2))
        merge_map[(r1, c1)] = (r1, c1, r2, c2)
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                if (r, c) != (r1, c1):
                    covered_cells.add((r, c))

    # 1. Text placements
    text_placements = []
    for r in range(num_rows):
        is_header = (r == 0)
        bold = (is_header and header_bold)
        align = header_alignment if (is_header and header_alignment) else default_alignment

        for c in range(len(cells[r])):
            if (r, c) in covered_cells:
                continue

            text_val = _to_text(cells[r][c])

            # Determine cell extents (taking into account merges)
            if (r, c) in merge_map:
                mr1, mc1, mr2, mc2 = merge_map[(r, c)]
                cell_left = col_x[mc1]
                cell_right = col_x[mc2 + 1]
                cell_top = row_y[mr1]
            else:
                cell_left = col_x[c]
                cell_right = col_x[c + 1]
                cell_top = row_y[r]

            # In Revit drafting views, TextNote origin is at the top of the text
            # box. Padding shifts it downward from the cell top line.
            place_y = cell_top - float(padding_y)

            if align == 'centre':
                place_x = (cell_left + cell_right) / 2.0
            elif align == 'right':
                place_x = cell_right - float(padding_x)
            else:
                place_x = cell_left + float(padding_x)

            placement = TextPlacement(
                row=r,
                col=c,
                x=round(place_x, 4),
                y=round(place_y, 4),
                text=text_val,
                bold=bold,
                alignment=align
            )
            text_placements.append(placement)

    # 2. Outer border segments (Top, Bottom, Left, Right)
    border_lines = [
        ((0.0, 0.0), (round(total_width, 4), 0.0)),
        ((0.0, round(-total_height, 4)), (round(total_width, 4), round(-total_height, 4))),
        ((0.0, 0.0), (0.0, round(-total_height, 4))),
        ((round(total_width, 4), 0.0), (round(total_width, 4), round(-total_height, 4))),
    ]

    # 3. Inner grid lines
    # For horizontal lines: between row r and r+1 (for r from 0 to num_rows - 2)
    # Check if any merge spans across this row boundary
    grid_lines = []

    for r in range(num_rows - 1):
        line_y = round(row_y[r + 1], 4)
        # Find which column intervals are suppressed by merges spanning across row r and r+1
        suppressed_intervals = []
        for mr1, mc1, mr2, mc2 in valid_merges:
            if mr1 <= r < mr2:
                suppressed_intervals.append((col_x[mc1], col_x[mc2 + 1]))

        # Split [0.0, total_width] around suppressed intervals
        suppressed_intervals.sort()
        curr_x = 0.0
        for sx1, sx2 in suppressed_intervals:
            if sx1 > curr_x + 0.001:
                grid_lines.append(((round(curr_x, 4), line_y), (round(sx1, 4), line_y)))
            curr_x = max(curr_x, sx2)
        if curr_x < total_width - 0.001:
            grid_lines.append(((round(curr_x, 4), line_y), (round(total_width, 4), line_y)))

    # For vertical lines: between col c and c+1 (for c from 0 to num_cols - 2)
    # Check if any merge spans across this col boundary
    for c in range(num_cols - 1):
        line_x = round(col_x[c + 1], 4)
        # Find which Y intervals are suppressed by merges spanning across col c and c+1
        suppressed_y = []
        for mr1, mc1, mr2, mc2 in valid_merges:
            if mc1 <= c < mc2:
                # In Y: row_y[mr1] is top (closer to 0), row_y[mr2+1] is bottom (more negative)
                suppressed_y.append((row_y[mr2 + 1], row_y[mr1]))

        # Split [-total_height, 0.0] around suppressed intervals
        # Sort from top (0.0) down to -total_height
        suppressed_y.sort(key=lambda item: item[1], reverse=True)
        curr_y = 0.0
        for sy_bottom, sy_top in suppressed_y:
            if sy_top < curr_y - 0.001:
                grid_lines.append(((line_x, round(curr_y, 4)), (line_x, round(sy_top, 4))))
            curr_y = min(curr_y, sy_bottom)
        if curr_y > -total_height + 0.001:
            grid_lines.append(((line_x, round(curr_y, 4)), (line_x, round(-total_height, 4))))

    return TableLayout(
        text_placements=text_placements,
        grid_lines=grid_lines,
        border_lines=border_lines,
        col_widths=col_widths,
        row_heights=row_heights,
        total_width=total_width,
        total_height=total_height
    )


# ---------------------------------------------------------------------------
# Link Records Schema & Persistence
# ---------------------------------------------------------------------------

LINK_SCHEMA_VERSION = 1


def _iso_now():
    """Return ISO 8601 UTC timestamp compatible with both Python 2.7 and 3."""
    try:
        from datetime import timezone
        return datetime.datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    except (ImportError, AttributeError):
        return datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


def default_links_path():
    """Return default storage path for excel_table link records: %APPDATA%/Bainona/excel_table/links.json."""
    app_data = os.environ.get('APPDATA') or os.path.expanduser('~')
    return os.path.join(app_data, 'Bainona', 'excel_table', 'links.json')


def create_link_record(source_path, sheet, range_str, view_unique_id,
                       text_type, line_style, border_style, scale, header_bold,
                       last_sync=None, source_mtime=None):
    """Build a link record dict conforming to schema v1."""
    if source_mtime is None and os.path.isfile(source_path):
        try:
            source_mtime = os.path.getmtime(source_path)
        except (IOError, OSError):
            source_mtime = 0.0
    elif source_mtime is None:
        source_mtime = 0.0

    return {
        'source_path': _to_text(os.path.abspath(source_path)),
        'sheet': _to_text(sheet),
        'range': _to_text(range_str if range_str else u''),
        'view_unique_id': _to_text(view_unique_id),
        'text_type': _to_text(text_type),
        'line_style': _to_text(line_style),
        'border_style': _to_text(border_style),
        'scale': float(scale),
        'header_bold': bool(header_bold),
        'last_sync': _to_text(last_sync or _iso_now()),
        'source_mtime': float(source_mtime)
    }


def validate_link_record(record):
    """Validate that a dict contains all required link record fields. Returns (is_valid, missing_fields)."""
    if not isinstance(record, dict):
        return False, ['record must be a dict']
    required = [
        'source_path', 'sheet', 'range', 'view_unique_id',
        'text_type', 'line_style', 'border_style', 'scale',
        'header_bold', 'last_sync', 'source_mtime'
    ]
    missing = [k for k in required if k not in record]
    return (len(missing) == 0), missing


def load_link_records(file_path=None):
    """Load link records dictionary from JSON file. Returns dict of {view_unique_id: record}."""
    path = file_path or default_links_path()
    if not os.path.isfile(path):
        return {}
    try:
        with io.open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, dict):
            # Keyed by view_unique_id
            return data
        return {}
    except Exception:
        return {}


def save_link_records(records, file_path=None):
    """Save link records dictionary to JSON file atomically."""
    path = file_path or default_links_path()
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)

    tmp_path = path + '.tmp'
    payload = json.dumps(records, indent=2, ensure_ascii=False)
    with io.open(tmp_path, 'w', encoding='utf-8') as f:
        f.write(_to_text(payload))

    if hasattr(os, 'replace'):
        os.replace(tmp_path, path)
    else:
        if os.path.exists(path):
            os.remove(path)
        os.rename(tmp_path, path)


def get_link_status(record, doc=None):
    """Determine link status string: 'Up to date', 'Source changed', 'Source missing', or 'View deleted'."""
    unique_id = record.get('view_unique_id')

    # If Revit doc is supplied, verify view exists
    if doc is not None and unique_id:
        try:
            view = doc.GetElement(unique_id)
            if view is None:
                return 'View deleted'
        except Exception:
            return 'View deleted'

    source_path = record.get('source_path', '')
    if not os.path.isfile(source_path):
        return 'Source missing'

    saved_mtime = record.get('source_mtime', 0.0)
    try:
        current_mtime = os.path.getmtime(source_path)
        # Small tolerance (1.0 sec) for filesystem precision
        if current_mtime > saved_mtime + 1.0:
            return 'Source changed'
    except (IOError, OSError):
        return 'Source missing'

    return 'Up to date'
