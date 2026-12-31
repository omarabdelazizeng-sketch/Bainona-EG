# -*- coding: utf-8 -*-
"""New sheets planning: pure, no Revit.

plan_new_sheets builds planned rows (number, name, views, problems) from views,
templates, Excel rows or placeholder lists; validate_planned_rows checks them again.
validate_planned_rows is used by sheet_actions_logic. The Revit writers
(create_sheets, convert_placeholders) belonged to the old Sheet Studio and were
removed with it in 1.77.0; the new one writes in ssn_new_writes.py.
"""
from bainona.ids import id_int
from bainona.name_tokens import render_tokens, revit_name_error
from bainona.sheet_studio_logic import hidden_characters

try:
    text_type = unicode
except NameError:
    text_type = str


# =============================================================================
# PURE PLANNING: plan_new_sheets, validate_planned_rows
# =============================================================================

def _parse_excel_source(spec):
    """Extract raw row dicts from Excel workbook path or pre-parsed rows."""
    if 'rows' in spec and spec['rows'] is not None:
        return list(spec['rows'])
    path = spec.get('path')
    if not path:
        return []
    from bainona.xlsx_core import read_workbook
    data = read_workbook(path)
    if not data:
        return []
    sheet_name = None
    for name in data:
        if name.strip().lower() == 'sheets':
            sheet_name = name
            break
    if not sheet_name:
        sheet_name = next(iter(data))
    grid = data[sheet_name]
    if not grid or len(grid) < 2:
        return []
    headers = [text_type(c).strip().lower() for c in grid[0]]
    num_idx = name_idx = tb_idx = views_idx = None
    for idx, h in enumerate(headers):
        if h in ('sheet number', 'number', 'sheet_number'):
            num_idx = idx
        elif h in ('sheet name', 'name', 'sheet_name'):
            name_idx = idx
        elif h in ('title block', 'titleblock', 'title_block'):
            tb_idx = idx
        elif h in ('views', 'placed views', 'view names', 'placed_views'):
            views_idx = idx

    tb_map = spec.get('title_block_name_to_id') or {}
    view_map = spec.get('view_names_to_ids') or {}
    parsed_rows = []
    for r in grid[1:]:
        if not r or not any(bool(text_type(c).strip()) for c in r):
            continue
        num = text_type(r[num_idx]).strip() if num_idx is not None and num_idx < len(r) else ''
        name = text_type(r[name_idx]).strip() if name_idx is not None and name_idx < len(r) else ''
        tb_val = text_type(r[tb_idx]).strip() if tb_idx is not None and tb_idx < len(r) else ''
        views_val = text_type(r[views_idx]).strip() if views_idx is not None and views_idx < len(r) else ''

        tb_id, problems = None, []
        if tb_val:
            if tb_val in tb_map:
                tb_id = tb_map[tb_val]
            else:
                try:
                    tb_id = int(tb_val)
                except ValueError:
                    # Never drop it silently: the sheet would come out without a title block.
                    problems.append(u'Title block "{0}" is not loaded in this model.'.format(tb_val))

        view_items = []
        if views_val:
            # Only "|" separates views: real view names contain commas and semicolons.
            raw_splits = [v.strip() for v in views_val.replace('\n', '|').split('|') if v.strip()]
            for item in raw_splits:
                if item in view_map:
                    view_items.append(view_map[item])
                else:
                    try:
                        view_items.append(int(item))
                    except ValueError:
                        view_items.append(item)

        parsed_rows.append({
            'number': num,
            'name': name,
            'title_block_type_id': tb_id,
            'views': view_items,
            'problems': problems,
        })
    return parsed_rows


def _collection_scope(collection_id):
    """'No Sheet Collection' is -1 in snapshots but None in a spec; one key for both
    (a None/-1 mismatch let new sheets reuse existing numbers -- seen live)."""
    if collection_id in (None, '', -1, '-1'):
        return -1
    try:
        return int(collection_id)
    except (TypeError, ValueError):
        return -1


def plan_new_sheets(spec, existing_rows=None, has_collections=False):
    """Pure planner for generating planned sheet rows with validations.

    Parameters
    ----------
    spec : dict
        Specification for the new sheets run:
        - source: 'views', 'template', 'excel', 'placeholders'
        - number_pattern / number_template: string with tokens (e.g. 'A-{#}')
        - name_pattern / name_template: string with tokens (e.g. '{Level Name}')
        - start, step, pad: int for counter token {#}
        - title_block_type_id: int/ElementId or None
        - template_sheet_id: int/ElementId or None
        - collection_id: int/ElementId or None
        - views: list of view IDs (int) or dicts with metadata
        - groups: list of view groups if multi-view layout is requested
        - levels: list of dicts [{'id': ..., 'name': ..., 'elevation': ...}]
        - count: int (for count-based template or placeholders)
        - path: path to Excel workbook (for source='excel')
        - rows: pre-parsed rows (for source='excel')
        - view_types: dict mapping view_id -> type name (e.g. 'Legend', 'Schedule')
    existing_rows : list of dict, optional
        Current model sheet rows from collect_sheet_rows / snapshot.
    has_collections : bool, optional
        Whether Revit 2025+ sheet collections are supported and active.

    Returns
    -------
    list of dict
        Each dict has:
        {
            'number': str,
            'name': str,
            'title_block_type_id': int or None,
            'views': [int],
            'template_sheet_id': int or None,
            'level_id': int or None,
            'placeholder': bool,
            'collection_id': int or None,
            'problems': [str]
        }
    """
    spec = spec or {}
    source = spec.get('source', 'views')
    existing_rows = list(existing_rows or [])

    start = spec.get('start', 1)
    step = spec.get('step', 1)
    pad = spec.get('pad', 0)
    collection_id = spec.get('collection_id')
    tb_type_id = spec.get('title_block_type_id')
    template_sheet_id = spec.get('template_sheet_id')
    view_types = spec.get('view_types') or {}

    raw_items = []
    if source == 'views':
        # Default: one sheet per view (UX amendment 8)
        groups = spec.get('groups')
        if groups is not None:
            for g in groups:
                raw_items.append({
                    'views': g.get('views', []),
                    'view_meta': g.get('view_meta'),
                    'number': g.get('number'),
                    'name': g.get('name'),
                })
        else:
            views = spec.get('views', [])
            for v in views:
                if isinstance(v, dict):
                    raw_items.append({
                        'views': [v.get('id')],
                        'view_meta': v,
                    })
                else:
                    raw_items.append({
                        'views': [v],
                        'view_meta': {'id': v, 'name': text_type(v)},
                    })
    elif source == 'template':
        if 'levels' in spec:
            levels = spec.get('levels') or []
            if levels:
                for lvl in levels:
                    raw_items.append({
                        'level': lvl,
                        'level_id': lvl.get('id'),
                        'views': [],
                    })
            else:
                # Explicit empty level selection: zero rows planned
                pass
        else:
            count = max(1, int(spec.get('count', 1)))
            for _ in range(count):
                raw_items.append({
                    'views': [],
                })
    elif source == 'excel':
        excel_rows = _parse_excel_source(spec)
        for r in excel_rows:
            raw_items.append({
                'number': r.get('number'),
                'name': r.get('name'),
                'title_block_type_id': r.get('title_block_type_id'),
                'views': r.get('views', []),
                'problems': r.get('problems'),
            })
    elif source == 'placeholders':
        count = spec.get('count')
        if count is not None:
            for _ in range(max(1, int(count))):
                raw_items.append({'views': [], 'placeholder': True})
        elif spec.get('items'):
            for it in spec['items']:
                raw_items.append({
                    'number': it.get('number'),
                    'name': it.get('name'),
                    'views': [],
                    'placeholder': True,
                })
        else:
            raw_items.append({'views': [], 'placeholder': True})

    # Prepare existing index for collision detection
    # Existing sheets and placeholders
    existing_numbers = set()
    existing_placed_views = set()
    for erow in existing_rows:
        num = text_type(erow.get('number', '')).strip()
        scope = _collection_scope(erow.get('collection_id')) if has_collections else None
        if num:
            existing_numbers.add((scope, num))
        for item in erow.get('placed_contents', []):
            if isinstance(item, dict) and 'id' in item:
                existing_placed_views.add(id_int(item['id']))
        for vid in erow.get('placed_views', []):
            existing_placed_views.add(id_int(vid))
        # Sheet Studio snapshots store 'views' as a COUNT (int); only a list
        # carries ids (seen live: iterating the int crashed the dialog).
        views = erow.get('views', [])
        if isinstance(views, (list, tuple, set)):
            for vid in views:
                existing_placed_views.add(id_int(vid))

    planned = []
    batch_numbers = set()
    batch_placed_views = set()

    default_num_pattern = spec.get('number_pattern') or spec.get('number_template')
    default_name_pattern = spec.get('name_pattern') or spec.get('name_template')

    if not default_num_pattern:
        if source == 'placeholders':
            default_num_pattern = 'P-{#}'
        else:
            default_num_pattern = 'A-{#}'

    for index, item in enumerate(raw_items):
        is_placeholder = bool(item.get('placeholder') or source == 'placeholders')
        row_tb = item.get('title_block_type_id', tb_type_id)
        row_views = list(item.get('views', []))
        row_level_id = item.get('level_id')

        # Build token values
        token_values = dict(spec.get('token_values') or {})
        view_meta = item.get('view_meta') or {}
        if view_meta:
            token_values['View Name'] = text_type(view_meta.get('name', ''))
            token_values['View Type'] = text_type(view_meta.get('type', ''))
            token_values['View'] = text_type(view_meta.get('name', ''))
        elif row_views and len(row_views) == 1:
            token_values['View Name'] = text_type(row_views[0])
            token_values['View'] = text_type(row_views[0])

        level = item.get('level') or {}
        if level:
            token_values['Level Name'] = text_type(level.get('name', ''))
            token_values['Level Elevation'] = text_type(level.get('elevation', ''))
            token_values['Level'] = text_type(level.get('name', ''))

        row_context = {'token_values': token_values}

        # Resolve number
        num_token_err = None
        if item.get('number') is not None:
            num = text_type(item['number']).strip()
        else:
            try:
                num = render_tokens(default_num_pattern, row_context, index=index, start=start, step=step, pad=pad).strip()
            except Exception as ex:
                num = u''
                num_token_err = u'Sheet number token error: {0}'.format(ex)

        # Resolve name
        name_token_err = None
        if item.get('name') is not None:
            name = text_type(item['name']).strip()
        elif default_name_pattern:
            try:
                name = render_tokens(default_name_pattern, row_context, index=index, start=start, step=step, pad=pad).strip()
            except Exception as ex:
                name = u''
                name_token_err = u'Sheet name token error: {0}'.format(ex)
        else:
            if level:
                name = text_type(level.get('name', u''))
            elif view_meta and view_meta.get('name'):
                name = text_type(view_meta['name'])
            elif source == 'placeholders':
                name = u'Placeholder {0}'.format(index + 1)
            else:
                name = u'Sheet {0}'.format(index + 1)

        problems = list(item.get('problems') or [])
        if num_token_err:
            problems.append(num_token_err)
        if name_token_err:
            problems.append(name_token_err)

        # 1. Revit name validity
        num_err = revit_name_error(num, allow_blank=False, field='Sheet number')
        if num_err:
            problems.append(num_err)

        name_err = revit_name_error(name, allow_blank=True, field='Sheet name')
        if name_err:
            problems.append(name_err)

        # 2. Hidden characters
        hidden_num = hidden_characters(num)
        if hidden_num:
            problems.append(u'Sheet number contains hidden characters: {0}'.format(
                u', '.join(u'U+{0:04X}'.format(ord(c)) for c in hidden_num)))

        hidden_nm = hidden_characters(name)
        if hidden_nm:
            problems.append(u'Sheet name contains hidden characters: {0}'.format(
                u', '.join(u'U+{0:04X}'.format(ord(c)) for c in hidden_nm)))

        # 3. Collection-aware collision
        scope = _collection_scope(collection_id) if has_collections else None
        if num:
            scope_key = (scope, num)
            if scope_key in existing_numbers:
                scope_label = 'this Sheet Collection' if has_collections and scope not in (None, -1) else 'the document'
                problems.append(u'Duplicate sheet number "{0}" in {1}.'.format(num, scope_label))
            elif scope_key in batch_numbers:
                scope_label = 'this Sheet Collection' if has_collections and scope not in (None, -1) else 'the batch'
                problems.append(u'Duplicate sheet number "{0}" in {1}.'.format(num, scope_label))
            else:
                batch_numbers.add(scope_key)

        # 4. View placement rules
        # Excel rows name their views; a name that matched no view stays text.
        # Report it instead of passing it on (id_int would crash, or the sheet
        # would silently come out empty).
        resolved_views = []
        for v in row_views:
            # int() accepts int, IronPython long (ElementId.Value) and digit strings;
            # id_int() returns None for long, which rejected real ids (seen live).
            try:
                int(v)
                ok = not isinstance(v, bool)
            except (TypeError, ValueError):
                ok = False
            if ok:
                resolved_views.append(int(v))
            else:
                problems.append(u'View "{0}" was not found, or more than one view has that name '
                                u'(use the exact name of a view that is not on a sheet yet).'.format(v))
        row_views = resolved_views
        # Regular views cannot be placed on more than one sheet; legends and schedules may repeat
        for v in row_views:
            vid = id_int(v)
            v_kind = text_type(view_types.get(vid, '')).lower()
            is_repeatable = ('legend' in v_kind or 'schedule' in v_kind)
            if not is_repeatable:
                if vid in existing_placed_views:
                    problems.append(u'View {0} is already placed on another sheet.'.format(vid))
                elif vid in batch_placed_views:
                    problems.append(u'View {0} is placed on multiple sheets in this batch.'.format(vid))
                else:
                    batch_placed_views.add(vid)

        planned.append({
            'number': num,
            'name': name,
            'title_block_type_id': row_tb,
            'views': [id_int(v) for v in row_views],
            'template_sheet_id': template_sheet_id,
            'level_id': row_level_id,
            'placeholder': is_placeholder,
            'collection_id': collection_id,
            'problems': problems,
        })

    return planned


def validate_planned_rows(planned, existing_rows=None, has_collections=False):
    """Revalidate planned sheet rows for name/number validity and collisions.

    Collection-aware: sheets in different Sheet Collections may share numbers
    when has_collections is True.
    """
    existing_numbers = set()
    existing_placed_views = set()
    view_types = {}
    for erow in (existing_rows or []):
        enum = erow.get('number')
        ecoll = erow.get('collection_id')
        if enum:
            scope = _collection_scope(ecoll) if has_collections else None
            existing_numbers.add((scope, enum))
        for pv in erow.get('placed_views', []):
            existing_placed_views.add(id_int(pv))
        for content in erow.get('placed_contents', []):
            if content.get('id'):
                cid = id_int(content['id'])
                existing_placed_views.add(cid)
                if content.get('kind'):
                    view_types[cid] = content['kind']

    batch_numbers = set()
    batch_placed_views = set()

    for item in planned:
        num = text_type(item.get('number', '')).strip()
        name = text_type(item.get('name', '')).strip()
        collection_id = item.get('collection_id')
        row_views = item.get('views') or []

        # Keep existing non-collision problems (e.g. token rendering or view lookup errors)
        old_problems = item.get('problems') or []
        problems = [p for p in old_problems
                    if not (p.startswith('Sheet number') or p.startswith('Sheet name')
                            or 'Duplicate sheet number' in p or 'already placed' in p or 'multiple sheets in this batch' in p)]

        # 1. Revit name validity
        num_err = revit_name_error(num, allow_blank=False, field='Sheet number')
        if num_err:
            problems.append(num_err)

        name_err = revit_name_error(name, allow_blank=True, field='Sheet name')
        if name_err:
            problems.append(name_err)

        # 2. Hidden characters
        hidden_num = hidden_characters(num)
        if hidden_num:
            problems.append(u'Sheet number contains hidden characters: {0}'.format(
                u', '.join(u'U+{0:04X}'.format(ord(c)) for c in hidden_num)))

        hidden_nm = hidden_characters(name)
        if hidden_nm:
            problems.append(u'Sheet name contains hidden characters: {0}'.format(
                u', '.join(u'U+{0:04X}'.format(ord(c)) for c in hidden_nm)))

        # 3. Collection-aware collision
        scope = _collection_scope(collection_id) if has_collections else None
        if num:
            scope_key = (scope, num)
            if scope_key in existing_numbers:
                scope_label = 'this Sheet Collection' if has_collections and scope not in (None, -1) else 'the document'
                problems.append(u'Duplicate sheet number "{0}" in {1}.'.format(num, scope_label))
            elif scope_key in batch_numbers:
                scope_label = 'this Sheet Collection' if has_collections and scope not in (None, -1) else 'the batch'
                problems.append(u'Duplicate sheet number "{0}" in {1}.'.format(num, scope_label))
            else:
                batch_numbers.add(scope_key)

        # 4. View placement rules
        for v in row_views:
            vid = id_int(v)
            if vid is None:
                continue
            v_kind = text_type(view_types.get(vid, '')).lower()
            is_repeatable = ('legend' in v_kind or 'schedule' in v_kind)
            if not is_repeatable:
                if vid in existing_placed_views:
                    problems.append(u'View {0} is already placed on another sheet.'.format(vid))
                elif vid in batch_placed_views:
                    problems.append(u'View {0} is placed on multiple sheets in this batch.'.format(vid))
                else:
                    batch_placed_views.add(vid)

        item['problems'] = problems
    return planned
