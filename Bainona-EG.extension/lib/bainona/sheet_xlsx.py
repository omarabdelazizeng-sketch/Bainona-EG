# -*- coding: utf-8 -*-
"""Sheet Studio Excel round-trip module (P4 core).

Pure-Python implementation with zero Revit API or WPF dependencies.
- build_sheet_workbook: exports sheets snapshot to .xlsx using xlsx_core.
- read_sheet_workbook: reads edited .xlsx and produces staged edits and problems.
"""
import json
import os
import re

from bainona.name_tokens import revit_name_error
from bainona.sheet_studio_logic import counted, validate_sheet_edits
from bainona.xlsx_core import (
    WorksheetSpec,
    _iso_now,
    _text,
    read_workbook,
    write_workbook,
)

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


def _parse_column_keys(raw):
    """Parse column keys from JSON list or separated string."""
    if not raw:
        return []
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return [text_type(k) for k in data]
    except Exception:
        pass
    return [text_type(k.strip()) for k in re.split(r'[,|\t\n]+', _text(raw)) if k.strip()]


def build_sheet_workbook(snapshot, column_keys, path, now=None):
    """Build and write a Sheet Studio .xlsx workbook.

    Parameters
    ----------
    snapshot : dict
        Snapshot dictionary from sheet_data.collect_snapshot.
    column_keys : list of str
        Parameter keys to export as additional columns.
    path : str or file-like
        Destination file path or writable stream.
    now : str, optional
        ISO timestamp override for export_time in _meta.
    """
    edit_keys = snapshot.get('edit_keys') or {}
    number_key = edit_keys.get('number', 'builtin:number')
    name_key = edit_keys.get('name', 'builtin:name')
    tb_key = edit_keys.get('title_block', 'title_block_type')

    core_reserved = set(['unique_id', 'UniqueId', number_key, name_key, tb_key, 'number', 'name', 'title_block'])
    clean_param_keys = [k for k in (column_keys or []) if k not in core_reserved]

    all_col_keys = ['unique_id', number_key, name_key, tb_key] + clean_param_keys

    params_by_key = dict((p['key'], p) for p in snapshot.get('parameters', []) if 'key' in p)

    # 1. Header row
    headers = [u'UniqueId', u'Sheet Number', u'Sheet Name', u'Title Block']
    for k in clean_param_keys:
        spec = params_by_key.get(k, {})
        hdr = spec.get('label') or spec.get('name') or k
        headers.append(_text(hdr))

    # 2. Column widths
    column_widths = {0: 14, 1: 18, 2: 32, 3: 26}
    for idx in range(len(clean_param_keys)):
        column_widths[4 + idx] = 20

    # 3. Read-only columns
    read_only_cols = set([0])  # UniqueId is always read-only
    if params_by_key.get(number_key, {}).get('readonly'):
        read_only_cols.add(1)
    if params_by_key.get(name_key, {}).get('readonly'):
        read_only_cols.add(2)
    # Title Block (col 3) is editable via list validation

    for idx, k in enumerate(clean_param_keys):
        spec = params_by_key.get(k, {})
        if spec.get('readonly') or not spec.get('writable', True):
            read_only_cols.add(4 + idx)

    # 4. Validations
    validations = {}
    tb_types = snapshot.get('title_block_types', [])
    tb_labels = [t['label'] for t in tb_types if t.get('label')]
    if tb_labels:
        validations[3] = tb_labels

    for idx, k in enumerate(clean_param_keys):
        spec = params_by_key.get(k, {})
        if spec.get('is_yesno'):
            validations[4 + idx] = [u'Yes', u'No']

    # 5. Rows
    # Row 2 in Excel is a hidden _keys row
    keys_row = [u'_keys', _text(number_key), _text(name_key), _text(tb_key)] + [_text(k) for k in clean_param_keys]
    rows_data = [keys_row]

    for sheet in snapshot.get('rows', []):
        uid = _text(sheet.get('unique_id', ''))
        num = _text(sheet.get('number', ''))
        name = _text(sheet.get('name', ''))
        tb = _text(sheet.get('title_block', ''))
        if tb == u'(None)' and u'(None)' not in tb_labels:
            tb = u''

        row_vals = [uid, num, name, tb]
        params_dict = sheet.get('params', {})
        for k in clean_param_keys:
            val = params_dict.get(k, '')
            row_vals.append(_text(val))
        rows_data.append(row_vals)

    sheet_spec = WorksheetSpec(
        name=u'Sheets',
        headers=headers,
        rows=rows_data,
        column_widths=column_widths,
        read_only_cols=read_only_cols,
        validations=validations,
        freeze_header=True,
        hidden_rows=[0],  # 0-indexed relative to data rows: row 2 in Excel
    )

    # 6. Meta sheet
    export_time = _text(now or _iso_now())
    doc_key = _text(snapshot.get('document_key', ''))
    model_title = _text(snapshot.get('title', ''))

    meta = {
        'schema_version': 1,
        'document_key': doc_key,
        'model_title': model_title,
        'model_id': doc_key,
        'export_time': export_time,
        'column_keys': json.dumps(all_col_keys, ensure_ascii=False),  # IronPython: ASCII mode fails on keys with Latin-1 characters (m2 superscript, degree sign)
    }

    write_workbook(path, [sheet_spec], meta=meta)


def read_sheet_workbook(path, snapshot):
    """Read an edited Sheet Studio .xlsx workbook and produce staged edits.

    Parameters
    ----------
    path : str or file-like
        Source file path or stream.
    snapshot : dict
        Current model snapshot dictionary.

    Returns
    -------
    dict
        {'edits': [...], 'problems': [...], 'summary': {...}}
    """
    data = read_workbook(path)
    problems = []
    edits = []
    summary = {
        'total_rows': 0,
        'matched_rows': 0,
        'unmatched_rows': 0,
        'edits_count': 0,
        'problems_count': 0,
        'document_key': u'',
        'model_title': u'',
    }

    # 1. Verify _meta worksheet
    if '_meta' not in data:
        problems.append(u'Workbook is missing the required "_meta" worksheet.')
        summary['problems_count'] = len(problems)
        return {'edits': [], 'problems': problems, 'summary': summary}

    meta_rows = data['_meta']
    meta_dict = {}
    for r in meta_rows:
        if len(r) >= 2:
            meta_dict[_text(r[0]).strip()] = _text(r[1]).strip()

    meta_doc_key = meta_dict.get('document_key') or meta_dict.get('model_id') or u''
    meta_title = meta_dict.get('model_title') or meta_dict.get('title') or meta_doc_key
    summary['document_key'] = meta_doc_key
    summary['model_title'] = meta_title

    # 2. Verify model identity (document_key)
    snapshot_doc_key = _text(snapshot.get('document_key', '')).strip()
    if meta_doc_key and snapshot_doc_key and meta_doc_key != snapshot_doc_key:
        msg = u'This workbook was exported from "{0}". Cannot import into current document.'.format(meta_title)
        problems.append(msg)
        summary['problems_count'] = len(problems)
        return {'edits': [], 'problems': problems, 'summary': summary}

    # 3. Locate Sheets worksheet
    sheet_names_lower = dict((s.lower(), s) for s in data)
    if 'sheets' not in sheet_names_lower:
        problems.append(u'Workbook is missing the "Sheets" worksheet.')
        summary['problems_count'] = len(problems)
        return {'edits': [], 'problems': problems, 'summary': summary}

    sheet_matrix = data[sheet_names_lower['sheets']]
    if not sheet_matrix:
        summary['problems_count'] = len(problems)
        return {'edits': [], 'problems': problems, 'summary': summary}

    # 4. Resolve column keys from _meta and workbook _keys row
    raw_col_keys = meta_dict.get('column_keys') or meta_dict.get('columns')
    meta_keys = _parse_column_keys(raw_col_keys) if raw_col_keys else None

    # Check for hidden _keys row in sheet matrix
    data_rows = sheet_matrix[1:] if len(sheet_matrix) > 1 else []
    row_keys = None
    if data_rows and len(data_rows[0]) > 0:
        if any(_text(c).strip().lower() in (u'_keys', u'__keys__') for c in data_rows[0]):
            raw_row = [_text(c).strip() for c in data_rows[0]]
            data_rows = data_rows[1:]
            row_keys = []
            for c in raw_row:
                if c.lower() in (u'_keys', u'__keys__'):
                    row_keys.append('unique_id')
                else:
                    row_keys.append(c)

    edit_keys = snapshot.get('edit_keys') or {}
    number_key = edit_keys.get('number', 'builtin:number')
    name_key = edit_keys.get('name', 'builtin:name')
    tb_key = edit_keys.get('title_block', 'title_block_type')

    # Resolve each column's parameter from actual _keys row of workbook
    if row_keys:
        col_keys = list(row_keys)
    elif meta_keys:
        col_keys = list(meta_keys)
    else:
        col_keys = ['unique_id', number_key, name_key, tb_key]

    # Validate missing and duplicate keys against _meta
    if meta_keys:
        for k in meta_keys:
            if k and k not in col_keys:
                problems.append(u'Column "{0}" from original export is missing from workbook.'.format(k))

    seen_keys = set()
    dup_keys = []
    for k in col_keys:
        if not k:
            continue
        if k in seen_keys:
            if k not in dup_keys:
                dup_keys.append(k)
        else:
            seen_keys.add(k)
    for k in dup_keys:
        problems.append(u'Duplicate column "{0}" found in workbook.'.format(k))

    summary['total_rows'] = len(data_rows)

    # 5. Check for extra columns
    max_cols = max(len(r) for r in sheet_matrix) if sheet_matrix else 0
    expected_col_count = len(meta_keys) if meta_keys else len(col_keys)
    if max_cols > expected_col_count or len(col_keys) > expected_col_count:
        problems.append(u'Extra columns found in workbook were ignored.')

    # 6. Build lookup maps
    snapshot_rows = snapshot.get('rows', [])
    rows_by_uid = {}
    for r in snapshot_rows:
        uid = _text(r.get('unique_id', '')).strip()
        if uid:
            rows_by_uid[uid] = r

    params_by_key = dict((p['key'], p) for p in snapshot.get('parameters', []) if 'key' in p)
    tb_types = snapshot.get('title_block_types', [])
    tb_by_label = dict((t['label'], t['id']) for t in tb_types if t.get('label'))

    uid_col_idx = 0
    if 'unique_id' in col_keys:
        uid_col_idx = col_keys.index('unique_id')

    seen_uids = set()

    # 7. Process rows
    for row in data_rows:
        if not row or not any(bool(_text(c).strip()) for c in row):
            continue

        uid = _text(row[uid_col_idx]).strip() if uid_col_idx < len(row) else u''
        if not uid:
            problems.append(u'Row with empty UniqueId was ignored.')
            continue

        if uid in seen_uids:
            problems.append(u'Duplicate row for UniqueId "{0}" in workbook was ignored.'.format(uid))
            continue
        seen_uids.add(uid)

        if uid not in rows_by_uid:
            summary['unmatched_rows'] += 1
            problems.append(u'Row with UniqueId "{0}" is not in this model (ignored).'.format(uid))
            continue

        summary['matched_rows'] += 1
        s_row = rows_by_uid[uid]
        sid = s_row['id']
        readonly_keys = set(s_row.get('readonly_parameters', []))

        for c_idx, key in enumerate(col_keys):
            if c_idx == uid_col_idx:
                continue
            cell_val = _text(row[c_idx]) if c_idx < len(row) else u''

            if key in (number_key, 'number'):
                orig_val = _text(s_row.get('number', ''))
                new_val = cell_val.strip()
                if new_val != orig_val:
                    if number_key in readonly_keys or 'number' in readonly_keys:
                        problems.append(u'Sheet "{0}": Sheet Number is read-only and cannot be changed.'.format(orig_val))
                    else:
                        edits.append({
                            'id': sid,
                            'unique_id': uid,
                            'key': number_key,
                            'value': new_val,
                            'original': orig_val,
                        })

            elif key in (name_key, 'name'):
                orig_val = _text(s_row.get('name', ''))
                new_val = cell_val
                if new_val != orig_val:
                    if name_key in readonly_keys or 'name' in readonly_keys:
                        problems.append(u'Sheet "{0}": Sheet Name is read-only and cannot be changed.'.format(s_row.get('number', sid)))
                    else:
                        edits.append({
                            'id': sid,
                            'unique_id': uid,
                            'key': name_key,
                            'value': new_val,
                            'original': orig_val,
                        })

            elif key in (tb_key, 'title_block'):
                orig_label = _text(s_row.get('title_block', '')).strip()
                if orig_label == u'(None)':
                    orig_label = u''
                new_label = cell_val.strip()
                if new_label == u'(None)':
                    new_label = u''

                if new_label != orig_label:
                    if not new_label:
                        problems.append(u'Sheet "{0}": Title Block cannot be cleared; must match a valid title block type.'.format(s_row.get('number', sid)))
                    elif new_label not in tb_by_label:
                        problems.append(u'Sheet "{0}": Title Block "{1}" does not match any title block type in this model.'.format(s_row.get('number', sid), new_label))
                    else:
                        new_type_id = tb_by_label[new_label]
                        orig_type_ids = sorted(b['type_id'] for b in s_row.get('title_blocks', []))
                        if not orig_type_ids and orig_label and orig_label in tb_by_label:
                            orig_type_ids = [tb_by_label[orig_label]]
                        if orig_type_ids and all(t == new_type_id for t in orig_type_ids):
                            pass
                        else:
                            edits.append({
                                'id': sid,
                                'unique_id': uid,
                                'key': tb_key,
                                'value': new_type_id,
                                'original': orig_type_ids,
                            })

            else:
                if key not in params_by_key:
                    continue
                spec = params_by_key[key]
                param_label = spec.get('label') or spec.get('name') or key
                orig_val = _text(s_row.get('params', {}).get(key, ''))
                new_val = cell_val
                if new_val != orig_val:
                    is_ro = spec.get('readonly') or not spec.get('writable', True) or key in readonly_keys
                    if is_ro:
                        problems.append(u'Sheet "{0}": Parameter "{1}" is read-only and cannot be changed.'.format(s_row.get('number', sid), param_label))
                    elif spec.get('is_yesno'):
                        low = new_val.strip().lower()
                        if low in (u'yes', u'1', u'true'):
                            clean_v = u'Yes'
                        elif low in (u'no', u'0', u'false'):
                            clean_v = u'No'
                        elif low == u'':
                            clean_v = u''
                        else:
                            problems.append(u'Sheet "{0}": Parameter "{1}" must be Yes, No, or blank.'.format(s_row.get('number', sid), param_label))
                            continue
                        if clean_v != orig_val:
                            edits.append({
                                'id': sid,
                                'unique_id': uid,
                                'key': key,
                                'value': clean_v,
                                'original': orig_val,
                            })
                    else:
                        edits.append({
                            'id': sid,
                            'unique_id': uid,
                            'key': key,
                            'value': new_val,
                            'original': orig_val,
                        })

    # 8. Run validation on sheet number and name changes
    val_errors = validate_sheet_edits(
        snapshot.get('rows', []),
        edits,
        has_collections=snapshot.get('has_collections', False),
        number_key=number_key,
        name_key=name_key,
    )
    for (sid, key), msg in sorted(val_errors.items()):
        problems.append(msg)

    summary['edits_count'] = len(edits)
    summary['problems_count'] = len(problems)

    return {
        'edits': edits,
        'problems': problems,
        'summary': summary,
    }


def get_sheet_workbook_keys(path):
    """Peek at a sheet workbook and return its column keys."""
    data = read_workbook(path)
    sheet_names_lower = dict((s.lower(), s) for s in data)
    if 'sheets' in sheet_names_lower:
        sheet_matrix = data[sheet_names_lower['sheets']]
        data_rows = sheet_matrix[1:] if len(sheet_matrix) > 1 else []
        if data_rows and len(data_rows[0]) > 0:
            if any(_text(c).strip().lower() in (u'_keys', u'__keys__') for c in data_rows[0]):
                keys = []
                for c in data_rows[0]:
                    txt = _text(c).strip()
                    if txt.lower() in (u'_keys', u'__keys__'):
                        keys.append('unique_id')
                    elif txt:
                        keys.append(txt)
                return keys
    if '_meta' in data:
        meta_dict = {}
        for r in data['_meta']:
            if len(r) >= 2:
                meta_dict[_text(r[0]).strip()] = _text(r[1]).strip()
        raw_col_keys = meta_dict.get('column_keys') or meta_dict.get('columns')
        if raw_col_keys:
            parsed = _parse_column_keys(raw_col_keys)
            if parsed:
                return parsed
    return []

