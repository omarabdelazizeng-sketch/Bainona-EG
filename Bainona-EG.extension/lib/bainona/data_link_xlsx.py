# -*- coding: utf-8 -*-
"""Detached Data Link workbook contract. No Revit or WPF imports.

P2a supplies text streaming; the small OOXML side pass retains only errors,
uncached formulas and date cells (information deliberately absent from that API).
Originals are wide rows of JSON cells, indexed by UniqueId, never cell position.
"""
import datetime
import hashlib
import json
import math
import os
import re
import tempfile
import time
import zipfile
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

from bainona import xlsx_core as core
from bainona import data_link_logic as logic
from bainona import data_link_values as values
from bainona import data_link_rooms as rooms

VERSION = '1.0.0.0'
SCHEMA = 'data-link-1'
FIXED = ('element_id', 'unique_id', 'category', 'family', 'type')
HEADERS = ('Element ID', 'UniqueId', 'Category', 'Family', 'Type')
LINK_FIELDS = ('source', 'link_unique_id')
LINK_HEADERS = ('Source', 'Link Instance UniqueId')
NS = '{' + core.NS_SPREADSHEET + '}'


def _json(value):
    return values.text(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                 separators=(',', ':'), allow_nan=False))


def _identity(identity):
    if not isinstance(identity, dict) or not identity.get('creation_guid') or not identity.get('kind'):
        raise ValueError('Missing model identity; export again from the intended model')
    guid = identity['creation_guid'].strip('{}').lower()
    if not re.match(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$', guid) or not guid.replace('-', '').strip('0'):
        raise ValueError('Invalid model creation identity')
    kind = identity['kind']
    required = {'file': ('path',), 'central': ('central_path',),
                'cloud': ('project_guid', 'model_guid')}.get(kind)
    if required is None or any(not identity.get(key) for key in required):
        raise ValueError('Incomplete model identity')
    return dict(identity, creation_guid=guid)


def _baseline(row, col):
    cell = row.get('cells', {}).get(col)
    return None if cell is None else [cell.get('raw'), values.text(cell.get('display')),
                                     bool(cell.get('has_value'))]


class _Styles(object):
    """Lazy per-cell styling: avoids a million-entry overrides dictionary."""
    def __init__(self, rows, specs):
        self.rows, self.specs = rows, specs

    def __contains__(self, position):
        row, column = position
        if logic.is_linked(self.rows[row]) or column >= len(FIXED) + len(self.specs):
            return True
        return column >= len(FIXED) and not self.rows[row].get('cells', {}).get(
            logic.column_id(self.specs[column - len(FIXED)]), {}).get('editable', False)

    def __getitem__(self, position):
        return 2  # xlsx_core grey text style


def schedule_context(meta):
    """Optional P5 source. Existing element/spatial workbook schema is unchanged."""
    if not meta.get('schedule'):
        return None
    try:
        source = json.loads(meta['schedule'])
        if (not isinstance(source, dict) or not source.get('unique_id') or not source.get('name')
                or meta.get('spatial_mode') or meta.get('rows_mode') != 'instances'):
            raise ValueError('Invalid schedule source')
        return source
    except (ValueError, TypeError):
        raise ValueError('Invalid schedule source; export again')


def export_workbook(path, rows, specs, identity, scope='model', rows_mode='instances', choices=None, spatial_mode='', schedule=None):
    """Export only supplied (filtered, ordered) rows; publish atomically."""
    started = time.time()
    identity = _identity(identity)
    choices = choices or {}
    if (not rows and not spatial_mode and not schedule) or any(not row.get('unique_id') or row.get('error') for row in rows):
        raise ValueError('Export requires readable rows with UniqueIds')
    if any(logic.is_linked(row) and not row.get('link_unique_id') for row in rows):
        raise ValueError('Linked rows require a link instance UniqueId')
    if len(set(logic.row_key(row) for row in rows)) != len(rows):
        raise ValueError('Duplicate row identity')
    columns = [logic.column_id(spec) for spec in specs]
    groups, order = {}, []
    if schedule:
        schedule_context(dict(schedule=_json(schedule), spatial_mode=spatial_mode, rows_mode=rows_mode))
        groups['schedule'], order = [], ['schedule']
    if spatial_mode:
        if spatial_mode not in rooms.CATEGORY_IDS or rows_mode != 'instances':
            raise ValueError('Invalid Rooms & Spaces export mode')
        category = rooms.CATEGORY_IDS[spatial_mode]
        if any(r['category_id'] != category for r in rows):
            raise ValueError('Spatial export contains another category')
        groups[category], order = [], [category]
    for row in rows:
        category = 'schedule' if schedule else row['category_id']
        if category not in groups:
            groups[category] = []
            order.append(category)
        groups[category].append(row)
    names = core.make_unique_sheet_names(['_orig', '_meta', '_lookups'] +
                                         [schedule['name'] if schedule else spatial_mode.title() if spatial_mode
                                          else groups[key][0]['category'] for key in order])[3:]
    sheets, catalogue = [], []
    for category, name in zip(order, names):
        members = groups[category]
        selected = [spec for spec in specs if spatial_mode or schedule or any(logic.column_id(spec) in r.get('cells', {}) for r in members)]
        ids = [logic.column_id(spec) for spec in selected]
        validations = {}
        for index, spec in enumerate(selected, len(FIXED)):
            options = (['Yes', 'No'] if values.kind(spec) == 'YesNo' else
                       [item[0] for item in choices.get(logic.column_id(spec), spec.get('choices', ()))])
            if logic.column_id(spec) == logic.TYPE_COLUMN:
                options = [label for row in members for label, tid in
                           row.get('cells', {}).get(logic.TYPE_COLUMN, {}).get('choices', ())]
            if options:
                validations[index] = (sorted(set(options), key=lambda label: (logic._natural_key(label), label))
                                      if logic.column_id(spec) == logic.TYPE_COLUMN else sorted(set(options)))

        def data_rows(members=members, ids=ids):
            for row in members:
                yield ([values.text(row.get(field)) for field in FIXED] +
                       [logic.cell_text(row, col) for col in ids] +
                       [logic.cell_text(row, 'source'), values.text(row.get('link_unique_id'))])

        # WorksheetSpec's constructor copies style dictionaries. Assign this
        # lazy mapping afterwards; rows are single-use streaming generators.
        sheet = core.WorksheetSpec(name, headers=list(HEADERS) + [logic.spec_label(s) for s in selected] + list(LINK_HEADERS),
                                   read_only_cols=list(range(len(FIXED))) + [len(FIXED) + len(ids), len(FIXED) + len(ids) + 1], validations=validations,
                                   column_widths=dict((i, 24 if i != 1 else 44) for i in range(len(FIXED) + len(ids) + 2)))
        sheet.rows = data_rows()
        sheet.cell_styles = _Styles(members, selected)
        sheets.append(sheet)
        catalogue.append(dict(sheet=name, category_id=category, columns=list(FIXED) + ids + list(LINK_FIELDS)))
    digest = hashlib.sha256()

    def originals():
        for row in rows:
            record = [logic.row_key(row), row['category_id'], row.get('type_unique_id', '')]
            record += [_json(_baseline(row, col)) for col in columns]
            if any(len(value) > 32767 for value in record):
                raise ValueError('Original cell exceeds the Excel text limit (32767 characters)')
            digest.update((_json(record) + '\n').encode('utf-8'))
            yield record

    # Compute the digest in a bounded pass; rows are already the grid snapshot.
    for unused in originals():
        pass
    original_hash = digest.hexdigest()
    sheets.append(dict(name='_orig', hidden=True, headers=['UniqueId', 'CategoryId', 'TypeUniqueId'] + columns,
                       rows=originals()))
    meta = dict(schema_version=SCHEMA, model_id=_json(identity), data_link_version=VERSION,
                export_time=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(started)), scope=scope, rows_mode=rows_mode,
                categories=_json(catalogue),
                columns=_json([dict((k, v) for k, v in spec.items() if k != 'choices') for spec in specs]),
                original_count=values.text(len(rows)),
                original_hash=original_hash, export_filter='Visible rows after search and column filters')
    if spatial_mode:
        meta['spatial_mode'] = spatial_mode
    if schedule:
        meta['schedule'] = _json(schedule)
    # Excel truncates individual text cells above 32767 characters on re-save.
    # Large parameter catalogues are stored in bounded _meta cells instead.
    for key in ('columns', 'categories'):
        if len(meta[key]) > 30000:
            content = meta.pop(key)
            chunks = [content[i:i + 30000] for i in range(0, len(content), 30000)]
            meta[key + '_parts'] = values.text(len(chunks))
            for index, chunk in enumerate(chunks):
                meta[key + '_{0:04d}'.format(index)] = chunk
    folder = os.path.dirname(os.path.abspath(path))
    descriptor, temporary = tempfile.mkstemp(prefix='.data-link-', suffix='.xlsx', dir=folder)
    os.close(descriptor)
    try:
        core.write_workbook_streaming(temporary, sheets, meta=meta)
        if hasattr(os, 'replace'):
            os.replace(temporary, path)
        elif os.name == 'nt' and os.path.exists(path):
            from System.IO import File
            File.Replace(temporary, path, None)
        else:
            os.rename(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)
    return dict(rows=len(rows), sheets=len(groups), seconds=time.time() - started)


def _parts(archive):
    """OOXML relationships, independent of private xlsx_core implementation."""
    rel = '{' + core.NS_RELATIONSHIPS + '}id'
    with archive.open('xl/_rels/workbook.xml.rels') as stream:
        targets = dict((r.get('Id'), r.get('Target')) for r in ET.parse(stream).getroot())
    with archive.open('xl/workbook.xml') as stream:
        workbook = ET.parse(stream).getroot()
    result = {}
    for sheet in workbook.iter(NS + 'sheet'):
        target = targets[sheet.get(rel)]
        result[sheet.get('name')] = (target.lstrip('/') if target.startswith('/') else
                                    target if target.startswith('xl/') else 'xl/' + target)
    epoch1904 = any(p.get('date1904') in ('1', 'true') for p in workbook.iter(NS + 'workbookPr'))
    return result, epoch1904


def _quantity_number(raw, percent_code, decimal_symbol):
    """OOXML numbers are invariant; percent formats scale the displayed value.

    Only numeric Double cells use this path. Literal strings (including unit
    suffixes and escaped/quoted percent symbols) retain the user's exact text.
    """
    number = Decimal(raw)
    if not number.is_finite():
        raise ValueError('Non-finite Excel number')
    if percent_code:
        if re.search(r'\[[<>=]', percent_code):
            raise ValueError('Conditional Excel percentage format; enter explicit quantity text')
        code = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', '', percent_code)
        sections = code.split(';')
        section = sections[1] if number < 0 and len(sections) > 1 else (
                  sections[2] if number == 0 and len(sections) > 2 else sections[0])
        count = section.count('%')
        if count > 1:
            raise ValueError('Unsupported Excel percentage format; enter explicit quantity text')
        if count:
            return '{0:f}'.format(number * 100).replace('.', decimal_symbol) + '%'
    return raw.replace('.', decimal_symbol)


def _annotations(path, sheet_name, quantity_columns=(), decimal_symbol='.'):
    """Retain special cell kinds without retaining XML trees or dense matrices."""
    result = {}
    with zipfile.ZipFile(path) as archive:
        parts, epoch1904 = _parts(archive)
        dates, percentages = set(), {}
        quantity_columns = set(quantity_columns)
        if 'xl/styles.xml' in archive.namelist():
            with archive.open('xl/styles.xml') as stream:
                styles = ET.parse(stream).getroot()
            custom = dict((int(x.get('numFmtId')), x.get('formatCode', '')) for x in styles.iter(NS + 'numFmt'))
            formats = {9: '0%', 10: '0.00%'}
            formats.update(custom)
            xfs = styles.find(NS + 'cellXfs')
            for index, xf in enumerate(xfs if xfs is not None else ()):
                number = int(xf.get('numFmtId', '0'))
                code = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', '', custom.get(number, '')).lower()
                if number in tuple(range(14, 23)) + (45, 46, 47) or re.search(r'[ydhs]|m{2}', code):
                    dates.add(index)
                percent_code = formats.get(number, '')
                if '%' in re.sub(r'"[^"]*"|\\.', '', percent_code):
                    percentages[index] = percent_code
        with archive.open(parts[sheet_name]) as stream:
            events = ET.iterparse(stream, events=('start', 'end'))
            unused, root = next(events)
            next_row = 0
            container = None
            for event, row in events:
                if event == 'start' and row.tag == NS + 'sheetData':
                    container = row
                if event != 'end' or row.tag != NS + 'row':
                    continue
                row_index = int(row.get('r', str(next_row + 1))) - 1
                next_row = row_index + 1
                next_col = 0
                for cell in row:
                    if cell.tag != NS + 'c':
                        continue
                    col = core.split_cell_ref(cell.get('r'))[0] if cell.get('r') else next_col
                    next_col = col + 1
                    kind = cell.get('t', 'n')
                    cached = cell.find(NS + 'v')
                    # Escape the one-letter OOXML tag: the repository's old
                    # f-string regex otherwise misidentifies this string.
                    formula = cell.find(NS + '\x66')
                    problem, converted = '', None
                    if kind == 'e':
                        problem = 'Excel error: ' + (cached.text if cached is not None and cached.text else '(unknown)')
                    elif formula is not None and (cached is None or (cached.text is None and kind != 'str')):
                        problem = 'Formula has no cached value; calculate and save in Excel'
                    elif kind == 'd':
                        converted = cached.text if cached is not None else ''
                    elif kind == 'n' and int(cell.get('s', '0')) in dates and cached is not None and cached.text:
                        try:
                            serial = float(cached.text)
                            base = datetime.datetime(1904, 1, 1) if epoch1904 else datetime.datetime(1899, 12, 30)
                            if not epoch1904 and serial < 60:
                                serial += 1  # Excel's fictional 1900-02-29
                            date = base + datetime.timedelta(days=serial)
                            converted = date.isoformat() if date.time() != datetime.time() else date.date().isoformat()
                        except (ValueError, OverflowError):
                            problem = 'Invalid Excel date'
                    elif kind == 'n' and col in quantity_columns and cached is not None and cached.text:
                        try:
                            converted = _quantity_number(cached.text, percentages.get(int(cell.get('s', '0')), ''),
                                                         decimal_symbol)
                        except (ValueError, InvalidOperation) as ex:
                            problem = values.text(ex)
                    if problem or converted is not None:
                        result[(row_index, col)] = (problem, converted)
                row.clear()
                if container is not None:
                    container.remove(row)
    return result


def read_import(path, identity, decimal_symbol='.'):
    """Refuse missing/mismatched identity or damaged originals before staging."""
    current = _identity(identity)
    if decimal_symbol not in ('.', ','):
        raise ValueError('Unsupported document decimal symbol')
    meta = core.read_meta(path)
    try:
        exported = _identity(json.loads(meta.get('model_id', 'null')))
    except (ValueError, TypeError, AttributeError):
        raise ValueError('Workbook model identity is missing or invalid')
    if exported != current:
        raise ValueError('Workbook belongs to another model; identity does not match')
    if meta.get('schema_version') != SCHEMA:
        raise ValueError('Unsupported Data Link workbook schema')
    try:
        for key in ('columns', 'categories'):
            if key not in meta and key + '_parts' in meta:
                meta[key] = u''.join(meta[key + '_{0:04d}'.format(i)]
                                    for i in range(int(meta[key + '_parts'])))
        specs, catalogue = json.loads(meta['columns']), json.loads(meta['categories'])
        schedule = schedule_context(meta)
        if schedule and (len(catalogue) != 1 or catalogue[0]['category_id'] != 'schedule'):
            raise ValueError('Invalid schedule worksheet mapping')
        spatial_mode = meta.get('spatial_mode', '')
        if spatial_mode and (spatial_mode not in rooms.CATEGORY_IDS or meta.get('rows_mode') != 'instances'):
            raise ValueError('Invalid spatial mode')
        if spatial_mode:
            required = set(logic.column_id(s) for s in rooms.fixed_specs(spatial_mode))
            if not required.issubset(logic.column_id(s) for s in specs):
                raise ValueError('Missing fixed spatial columns')
            specs = rooms.chosen_specs(specs, [logic.column_id(s) for s in specs], spatial_mode)
        if meta.get('scope') not in ('model', 'view', 'selection') or meta.get('rows_mode') not in ('instances', 'types'):
            raise ValueError('Scope or row mode damaged')
        columns = [logic.column_id(s) for s in specs]
        positions = dict((col, i + 3) for i, col in enumerate(columns))
        if len(set(columns)) != len(columns) or any(s['owner'] not in ('instance', 'type') for s in specs):
            raise ValueError('Invalid parameter keys')
        names = core.read_sheet_names(path)
        if '_orig' not in names:
            raise ValueError('Missing _orig')
        originals, digest = {}, hashlib.sha256()
        for index, record in enumerate(core.iter_sheet_rows(path, '_orig')):
            if index == 0:
                if record != ['UniqueId', 'CategoryId', 'TypeUniqueId'] + columns:
                    raise ValueError('Original column keys damaged')
                continue
            if len(record) != 3 + len(columns) or not record[0] or record[0] in originals:
                raise ValueError('Original row damaged or duplicated')
            digest.update((_json(record) + '\n').encode('utf-8'))
            originals[record[0]] = record
        if len(originals) != int(meta['original_count']) or digest.hexdigest() != meta['original_hash']:
            raise ValueError('Original values are missing or damaged')
        rows, seen = [], set()
        for category in catalogue:
            name, keys = category['sheet'], category['columns']
            linked_columns = keys[-2:] == list(LINK_FIELDS)
            parameter_keys = keys[len(FIXED):-2] if linked_columns else keys[len(FIXED):]
            if name not in names or keys[:len(FIXED)] != list(FIXED) or any(k not in columns for k in parameter_keys):
                raise ValueError('Category sheet or column mapping missing')
            by_column = dict((logic.column_id(s), s) for s in specs)
            quantities = [i for i, key in enumerate(keys) if key in by_column and by_column[key]['storage'] == 'Double']
            annotations = _annotations(path, name, quantities, decimal_symbol)
            for index, record in enumerate(core.iter_sheet_rows(path, name)):
                if index == 0:
                    expected = list(HEADERS) + [logic.spec_label(by_column[k]) for k in parameter_keys] + (list(LINK_HEADERS) if linked_columns else [])
                    if record != expected:
                        raise ValueError('Column headers or order changed; export a new workbook')
                    continue
                if not any(record):
                    continue
                record += [''] * max(0, len(keys) - len(record))
                element_uid = record[1]
                link_uid = record[len(FIXED) + len(parameter_keys) + 1] if linked_columns else ''
                uid = logic.row_key(dict(unique_id=element_uid, link_unique_id=link_uid)) if element_uid else ''
                if link_uid and not element_uid:
                    raise ValueError('Linked row is missing its element UniqueId')
                is_new = bool(spatial_mode and not uid and not record[0])
                if not is_new and (not uid or uid in seen or uid not in originals):
                    raise ValueError('Missing, duplicated or unexported UniqueId: ' + uid)
                if spatial_mode and not is_new and not record[0]:
                    raise ValueError('Existing spatial rows require both Element ID and UniqueId; blank both to create')
                if spatial_mode and category['category_id'] != rooms.CATEGORY_IDS[spatial_mode]:
                    raise ValueError('Wrong category for spatial workbook')
                uid = 'new:{0}:{1}'.format(name, index + 1) if is_new else uid
                seen.add(uid)
                original = [uid, category['category_id'], ''] if is_new else originals[uid]
                if not schedule and original[1] != category['category_id']:
                    raise ValueError('Row moved to a different category sheet')
                cells = []
                for column, key in enumerate(parameter_keys, len(FIXED)):
                    problem, converted = annotations.get((index, column), ('', None))
                    baseline = None if is_new else json.loads(original[positions[key]])
                    if baseline is not None and (not isinstance(baseline, list) or len(baseline) != 3):
                        raise ValueError('Original cell damaged')
                    cells.append(dict(column_id=key, text=converted if converted is not None else record[column],
                                      original=baseline, problem=problem))
                rows.append(dict(unique_id=uid if is_new else element_uid, link_unique_id=link_uid,
                                 is_linked=bool(link_uid), source=record[-2] if linked_columns else 'This model',
                                 element_id=record[0], category=record[2],
                                 type_unique_id=original[2], cells=cells, is_new=is_new))
        return dict(rows=rows, specs=specs, meta=meta)
    except (KeyError, TypeError, IndexError, ValueError) as ex:
        raise ValueError('Invalid Data Link workbook: ' + values.text(ex))


def _equal(a, b, storage):
    if storage == 'Double':
        return (not any(math.isnan(float(x)) or math.isinf(float(x)) for x in (a, b)) and
                abs(float(a) - float(b)) <= 1e-9 * max(abs(float(a)), abs(float(b)), 1e-300))
    return a == b


def preview(workbook, current_rows, choices=None, blank_clears=False, validate=None,
            creation_context=None, validate_new=None):
    """Pure three-way decisions; validate(row,spec,text) runs on API thread.

    validate returns (parsed, clear, problem); its detached results can be
    cached by the caller for checkbox recalculation inside the preview dialog.
    """
    by_uid = dict((logic.row_key(r), r) for r in current_rows)
    specs = dict((logic.column_id(s), s) for s in workbook['specs'])
    counts = dict(rows_matched=0, rows_not_found=0, change=0, already_matching=0, conflict=0, problem=0)
    spatial_mode = workbook['meta'].get('spatial_mode', '')
    creations = []
    occupied = set((creation_context or {}).get('occupied', ()))
    if spatial_mode:
        counts['new_unplaced'] = 0
    review, typed = [], {}
    # Type parameters on rows changing type target the NEW type. Include
    # unchanged cells too so converging rows cannot silently disagree.
    target_types = {}
    for file_row in workbook['rows']:
        if logic.is_linked(file_row):
            continue
        if file_row.get('is_new'):
            fields = dict((c['column_id'], c['text']) for c in file_row['cells'])
            record = dict(unique_id=file_row['unique_id'], mode=spatial_mode,
                          phase=fields.get(rooms.PHASE, ''), level=fields.get(rooms.LEVEL, ''),
                          parameters=dict((col, text) for col, text in fields.items()
                                          if col not in rooms.READ_ONLY and (text != '' or blank_clears)))
            ctx = creation_context or {}
            phase_id, problems = rooms.validate_new(record, ctx.get('phases', ()), ctx.get('levels', ()), occupied)
            record['phase_id'] = phase_id
            problems.extend(c['problem'] for c in file_row['cells'] if c['problem'])
            if not creation_context:
                problems.append('Creation requires live model validation')
            for col, text in record['parameters'].items():
                spec = specs[col]
                if spec['owner'] != 'instance' or spec.get('spatial_readonly') or col == logic.TYPE_COLUMN:
                    problems.append(logic.spec_label(spec) + ': cannot set this column on a new row')
                elif validate_new:
                    problem = validate_new(spec, text)
                    if problem:
                        problems.append(logic.spec_label(spec) + ': ' + problem)
                else:
                    unused, unused_clear, problem = values.parse(text, spec, {}, (choices or {}).get(col, ()))
                    if problem or spec['storage'] == 'Double':
                        problems.append(problem or 'Quantity requires document-unit TryParse validation')
            if not problems:
                creations.append(record)
                counts['new_unplaced'] += 1
            review.append(dict(unique_id=file_row['unique_id'], column_id=rooms.CREATE_COLUMN, text='',
                               status='problem' if problems else 'new', type_unique_id='', element='(new)',
                               category=spatial_mode.title(), parameter='Create unplaced ' + spatial_mode.rstrip('s'),
                               current='', file=u'{0} · {1} · {2}'.format(fields.get(rooms.NUMBER, ''), fields.get(rooms.NAME, ''), record['phase']),
                               problem='; '.join(problems), resolution='Keep Revit',
                               detail='Level is information only; unplaced rooms/spaces have no level until placed in Revit.'))
            continue
        row = by_uid.get(file_row['unique_id'])
        if row is None:
            continue
        target_types[row['unique_id']] = ('type-id:' + row['type_id'] if row.get('type_id') else
                                         row.get('type_unique_id') or row['unique_id'])
        for file_cell in file_row['cells']:
            if file_cell['column_id'] == logic.TYPE_COLUMN and file_cell['text']:
                tid, unused, problem = logic.parse_type_label(file_cell['text'], row.get('cells', {}).get(logic.TYPE_COLUMN, {}))
                if not problem:
                    target_types[row['unique_id']] = 'type-id:' + tid
    for file_row in workbook['rows']:
        if logic.is_linked(file_row):
            counts['linked_ignored'] = counts.get('linked_ignored', 0) + 1
            continue
        if file_row.get('is_new'):
            continue  # Creation was reviewed above; it is not a missing model row.
        row = by_uid.get(file_row['unique_id'])
        if row is None or row.get('error'):
            counts['rows_not_found'] += 1
            continue
        counts['rows_matched'] += 1
        for file_cell in file_row['cells']:
            col, original, typed_text = file_cell['column_id'], file_cell['original'], file_cell['text']
            spec, cell = specs[col], row.get('cells', {}).get(col)
            status, problem = 'unchanged', file_cell['problem']
            parsed, clear = None, False
            changed = original is None or typed_text != original[1]
            if not typed_text and not blank_clears and not problem:
                continue
            if not changed and not problem:
                if spec['owner'] == 'type' and original is not None:
                    typed.setdefault((target_types.get(row['unique_id']) or row.get('type_unique_id') or row['unique_id'], col), []).append(
                        (None, not original[2], original[0]))
                continue  # Preserve rounded display strings; never reparse.
            if cell is not None and typed_text == values.text(cell.get('display')) and not problem:
                counts['already_matching'] += 1
                if spec['owner'] == 'type':
                    typed.setdefault((target_types.get(row['unique_id']) or row.get('type_unique_id') or row['unique_id'], col), []).append(
                        (None, not cell.get('has_value'), cell.get('raw')))
                continue  # Same as manual staging: don't round current raw data.
            if not problem and (cell is None or not cell.get('editable')):
                problem = (cell.get('reason') or 'Read-only for this element') if cell else 'Not on this element'
            if not problem and spec['owner'] == 'type' and row.get('type_unique_id') != file_row['type_unique_id']:
                problem = 'Element type changed since export'
            if not problem and row.get('owned_by_other'):
                problem = 'Owned by another user'
            if not problem:
                # Numeric Excel cells may use scientific notation even for an
                # integer. Normalize exactly, without float/64-bit precision loss.
                if values.kind(spec) == 'Integer' and re.match(r'^[+-]?(?:\d+\.?\d*|\.\d+)[eE][+-]?\d+$', typed_text):
                    try:
                        number = Decimal(typed_text)
                        if number == number.to_integral_value() and abs(number) <= 2147483648:
                            typed_text = values.text(int(number))
                    except InvalidOperation:
                        problem = 'Invalid numeric value'
                if not problem:
                    parsed, clear, problem = (validate(row, spec, typed_text) if validate else
                        values.parse(typed_text, spec, cell, (choices or {}).get(col, ())))
                    if spec['storage'] == 'Double' and not clear and validate is None:
                        problem = 'Quantity requires document-unit TryParse validation'
            if problem:
                status = 'problem'
            else:
                matches_current = (not cell.get('has_value') if clear else cell.get('has_value') and
                                   _equal(parsed, cell.get('raw'), spec['storage']))
                matches_original = (original is not None and
                    (not original[2] if clear else original[2] and _equal(parsed, original[0], spec['storage'])))
                current_unchanged = (original is not None and cell.get('has_value') == original[2] and
                                    (not original[2] or _equal(cell.get('raw'), original[0], spec['storage'])))
                status = ('unchanged' if matches_original else 'already_matching' if matches_current else
                          'change' if current_unchanged else 'conflict')
                if spec['owner'] == 'type':
                    typed.setdefault((target_types.get(row['unique_id']) or row.get('type_unique_id') or row['unique_id'], col), []).append(
                        (len(review), clear, parsed))
            review.append(dict(unique_id=row['unique_id'], column_id=col, text=typed_text, status=status,
                               type_unique_id=target_types.get(row['unique_id']) if spec['owner'] == 'type' else '',
                               element=row['element_id'], category=row['category'], parameter=logic.spec_label(spec),
                               current=values.text(cell.get('display')) if cell else '', file=file_cell['text'],
                               problem=problem, resolution='Keep Revit'))
    for entries in typed.values():
        if len(set((clear, parsed) for index, clear, parsed in entries)) > 1:
            for index, clear, parsed in entries:
                if index is not None:
                    review[index].update(status='problem', problem='Different file values for the same type parameter')
        else:
            # StagedEdits compares detached Double texts before Apply parses
            # units. Equivalent type quantities use one validated spelling.
            indices = [index for index, clear, parsed in entries if index is not None]
            if indices:
                for index in indices:
                    review[index]['text'] = review[indices[0]]['text']
    for cell in review:
        if cell['status'] in counts:
            counts[cell['status']] += 1
    return dict(counts=counts, cells=[c for c in review if c['status'] not in ('unchanged', 'already_matching')],
                creations=creations)


def stage_preview(result, staging):
    """Use the same staging API as manual edits; no Revit writes."""
    count = 0
    for record in result.get('creations', ()):
        staging.stage_new(record)
    for cell in result['cells']:
        if cell['status'] == 'change' or (cell['status'] == 'conflict' and cell['resolution'] == 'Take file'):
            if staging.stage(cell['unique_id'], cell['column_id'], cell['text'], validate=False):
                count += 1
    staging.validate()  # Once for the batch; per-cell validation would be O(n^2).
    return count
