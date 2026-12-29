# -*- coding: utf-8 -*-
"""Sheet Studio P5: New Sheets and Placeholders engine.

Provides pure planning (plan_new_sheets) and transaction-isolated Revit actions
(create_sheets, convert_placeholders) for batch sheet creation from views,
templates, Excel workbooks, and placeholder lists.
"""
import uuid

from bainona.ids import id_int, make_id
from bainona.name_tokens import render_tokens, revit_name_error
from bainona.sheet_studio_logic import counted, hidden_characters
from bainona.transactions import assimilate, commit, safe_rollback

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


class UnresolvedTransaction(Exception):
    pass


def _report():
    return {
        'summary': '',
        'details': [],
        'unresolved': False,
        'new_ids': [],
        'converted_ids': [],
        'skipped': {},
    }


def _status(tx):
    if tx is None:
        return None
    try:
        from Autodesk.Revit import DB
        return tx.GetStatus()
    except Exception:
        return getattr(tx, 'state', None)


def _rollback(tx):
    if tx is None:
        return
    try:
        from Autodesk.Revit import DB
        state = tx.GetStatus()
        if state == DB.TransactionStatus.Pending:
            raise UnresolvedTransaction('Revit transaction is Pending; its final outcome is unresolved.')
        if state == DB.TransactionStatus.Started:
            safe_rollback(tx)
            if tx.GetStatus() != DB.TransactionStatus.RolledBack:
                raise UnresolvedTransaction('Revit did not confirm rollback.')
    except UnresolvedTransaction:
        raise
    except Exception:
        safe_rollback(tx)


def _commit(tx):
    try:
        commit(tx)
    except Exception:
        try:
            from Autodesk.Revit import DB
            if tx.GetStatus() == DB.TransactionStatus.Pending:
                raise UnresolvedTransaction('Revit returned Pending.')
        except UnresolvedTransaction:
            raise
        except Exception:
            pass
        raise


def _failures_preprocessor(details):
    """IFailuresPreprocessor that logs Revit failures into `details`.

    Built lazily: the class must derive from the .NET interface (a plain object
    is refused by SetFailuresPreprocessor), and the module must still import
    offline under CPython."""
    from Autodesk.Revit import DB

    class _Failures(DB.IFailuresPreprocessor):
        def PreprocessFailures(self, accessor):
            has_error = False
            for failure in accessor.GetFailureMessages():
                details.append(u'Revit: ' + failure.GetDescriptionText())
                if failure.GetSeverity() == DB.FailureSeverity.Error:
                    has_error = True
            return (DB.FailureProcessingResult.ProceedWithRollBack if has_error
                    else DB.FailureProcessingResult.Continue)

    return _Failures()


def _start(doc, name, details):
    from Autodesk.Revit import DB
    tx = DB.Transaction(doc, name)
    try:
        if tx.Start() != DB.TransactionStatus.Started:
            raise RuntimeError('Could not start ' + name)
        options = tx.GetFailureHandlingOptions()
        if hasattr(options, 'SetFailuresPreprocessor'):
            options.SetFailuresPreprocessor(_failures_preprocessor(details))
        if hasattr(options, 'SetClearAfterRollback'):
            options.SetClearAfterRollback(True)
        if hasattr(options, 'SetForcedModalHandling'):
            options.SetForcedModalHandling(True)
        tx.SetFailureHandlingOptions(options)
    except Exception:
        _rollback(tx)
        raise
    return tx


def _group(doc, name):
    from Autodesk.Revit import DB
    group = DB.TransactionGroup(doc, name)
    try:
        if group.Start() != DB.TransactionStatus.Started:
            raise RuntimeError('Could not start ' + name)
    except Exception:
        _rollback(group)
        raise
    return group


def _assimilate(group):
    try:
        assimilate(group)
    except Exception:
        try:
            from Autodesk.Revit import DB
            if group.GetStatus() == DB.TransactionStatus.Pending:
                raise UnresolvedTransaction('Transaction group completion is Pending; outcome unresolved.')
        except UnresolvedTransaction:
            raise
        except Exception:
            pass
        raise


def _finish_failure(report, group, tx, ex):
    if isinstance(ex, UnresolvedTransaction):
        report['unresolved'] = True
        report['details'].append(text_type(ex))
        report['summary'] = 'Unresolved Revit transaction — stopped; applied counts are unconfirmed'
        return
    try:
        _rollback(tx)
        _rollback(group)
    except UnresolvedTransaction as rollback_ex:
        report['unresolved'] = True
        report['details'].append(text_type(rollback_ex))
    report['details'].append(text_type(ex))
    if report['unresolved']:
        report['summary'] = 'Unresolved Revit transaction — stopped; applied counts are unconfirmed'
    else:
        report['new_ids'] = []
        report['converted_ids'] = []
        report['summary'] = 'Operation rolled back — no changes applied'


def _editable(doc, elements):
    """Check editability before writing; returns reason string or empty."""
    if doc.IsReadOnly:
        return 'document is read-only'
    seen = set()
    for element in elements:
        if element is None:
            return 'an element no longer exists'
        eid = id_int(element.Id)
        if eid in seen:
            continue
        seen.add(eid)
        if not getattr(element, 'IsValidObject', True):
            return 'element {0} is no longer valid'.format(eid)
        if hasattr(element, 'GroupId') and id_int(element.GroupId) not in (None, -1):
            return 'element {0} belongs to a group'.format(eid)
        if not getattr(doc, 'IsWorkshared', False):
            continue
        try:
            from Autodesk.Revit import DB
            status = DB.WorksharingUtils.GetCheckoutStatus(doc, element.Id)
            if status == DB.CheckoutStatus.OwnedByOtherUser:
                tooltip = DB.WorksharingUtils.GetWorksharingTooltipInfo(doc, element.Id)
                owner = tooltip.Owner if tooltip and tooltip.Owner else 'another user'
                return 'owned by {0} (element {1})'.format(owner, eid)
            if hasattr(DB.WorksharingUtils, 'GetModelUpdatesStatus'):
                update = DB.WorksharingUtils.GetModelUpdatesStatus(doc, element.Id)
                if update in (DB.ModelUpdatesStatus.UpdatedInCentral, DB.ModelUpdatesStatus.DeletedInCentral):
                    return 'element {0} is not current with central ({1})'.format(eid, update)
        except Exception as ex:
            return 'could not check worksharing status: ' + text_type(ex)
    return ''


# =============================================================================
# 1. PURE PLANNING: plan_new_sheets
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


# =============================================================================
# 2. REVIT ACTIONS: create_sheets & convert_placeholders
# =============================================================================

def _copy_tb_values(src, dst):
    """Copy writable title block instance values, except the sheet's own number and name.

    A title block exposes Sheet Number / Sheet Name; copying them from the template
    collides with the template sheet's number and Revit rolls the whole batch back
    (seen live). Failures are reported per parameter and are not fatal.
    """
    from Autodesk.Revit import DB
    skip = set()
    for name in ('SHEET_NUMBER', 'SHEET_NAME', 'ELEM_TYPE_PARAM', 'ELEM_FAMILY_PARAM',
                 'ELEM_FAMILY_AND_TYPE_PARAM', 'SYMBOL_ID_PARAM'):
        bip = getattr(DB.BuiltInParameter, name, None)
        if bip is not None:
            skip.add(int(bip))
    errors = []
    for p in src.Parameters:
        try:
            if p.IsReadOnly or not p.HasValue:
                continue
            definition = p.Definition
            bip_id = getattr(definition, 'BuiltInParameter', None)
            if bip_id is not None and int(bip_id) in skip:
                continue
            q = dst.get_Parameter(definition)
            if q is None or q.IsReadOnly or q.StorageType != p.StorageType:
                continue
            st = p.StorageType
            if st == DB.StorageType.String:
                q.Set(p.AsString() or u'')
            elif st == DB.StorageType.Integer:
                q.Set(p.AsInteger())
            elif st == DB.StorageType.Double:
                q.Set(p.AsDouble())
            elif st == DB.StorageType.ElementId:
                q.Set(p.AsElementId())
        except Exception as ex:
            errors.append(u'title block value "{0}" not copied: {1}'.format(
                getattr(p.Definition, 'Name', '?'), ex))
    return errors


def create_sheets(doc, planned, options=None):
    """Create sheets in Revit inside a TransactionGroup with per-sheet subtransactions.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    planned : list of dict
        Planned sheet specifications (e.g. from plan_new_sheets).
    options : dict, optional
        Execution options:
        - force: bool, create even if row has problems (default False)
        - keep_legends: bool, duplicate/copy legends from template
        - keep_schedules: bool, place schedules from template
        - copy_template_extras: bool, copy both legends and schedules

    Returns
    -------
    dict
        Report dict matching ss_actions shape:
        {'summary': str, 'details': list, 'unresolved': bool,
         'new_ids': list, 'skipped': dict}
    """
    import bec_sheet_engine
    from Autodesk.Revit import DB

    options = options or {}
    report = _report()
    if not planned:
        report['summary'] = 'No sheets planned'
        return report

    # Pre-flight editability check
    if doc.IsReadOnly:
        report['summary'] = 'Document is read-only'
        for s in planned:
            report['skipped'][s.get('number', 'unknown')] = 'document is read-only'
        return report

    group = tx = None
    created_ids = []
    created_notes = []

    try:
        group = _group(doc, 'Sheet Studio: Create sheets')
        tx = _start(doc, 'Sheet Studio: Create sheets batch', report['details'])

        for row in planned:
            number = text_type(row.get('number', '')).strip()
            name = text_type(row.get('name', ''))
            is_placeholder = bool(row.get('placeholder'))
            problems = row.get('problems') or []

            if problems and not options.get('force'):
                reason = '; '.join(problems)
                report['skipped'][number or 'blank'] = reason
                report['details'].append(u'{0}: skipped — {1}'.format(number or 'Sheet', reason))
                continue

            sub = DB.SubTransaction(doc)
            try:
                if sub.Start() != DB.TransactionStatus.Started:
                    raise RuntimeError('Could not start per-sheet subtransaction')

                if is_placeholder:
                    sheet = DB.ViewSheet.CreatePlaceholder(doc)
                else:
                    tb_type_id = row.get('title_block_type_id')
                    tb_id = make_id(tb_type_id) if tb_type_id else DB.ElementId.InvalidElementId
                    sheet = DB.ViewSheet.Create(doc, tb_id)

                if number:
                    sheet.SheetNumber = number
                if name:
                    sheet.Name = name

                if hasattr(sheet, 'SheetCollectionId') and row.get('collection_id') not in (None, -1):
                    sheet.SheetCollectionId = make_id(row['collection_id'])

                # View placement
                views = row.get('views') or []
                tmpl_id = row.get('template_sheet_id')
                tmpl = doc.GetElement(make_id(tmpl_id)) if tmpl_id else None
                if views:
                    slots = None
                    if tmpl is not None:
                        layout = bec_sheet_engine.get_sheet_layout(doc, tmpl)
                        slots = layout.get('slots')
                    placed, v_errs = bec_sheet_engine.place_views_on_sheet(doc, sheet, views, slots=slots)
                    if v_errs:
                        report['details'].extend(v_errs)
                elif tmpl is not None and options.get('duplicate_views'):
                    c_errs = bec_sheet_engine.copy_sheet_contents(doc, tmpl, sheet, {'duplicate_views': True})
                    if c_errs:
                        report['details'].extend(c_errs)

                # Template extras (legends & schedules)
                if tmpl is not None and (options.get('copy_template_extras') or options.get('keep_legends') or options.get('keep_schedules')):
                    layout = bec_sheet_engine.get_sheet_layout(doc, tmpl)
                    keep_leg = options.get('keep_legends', options.get('copy_template_extras', True))
                    keep_sch = options.get('keep_schedules', options.get('copy_template_extras', True))
                    _, extra_errs = bec_sheet_engine.place_template_extras(doc, sheet, layout, keep_leg, keep_sch)
                    if extra_errs:
                        report['details'].extend(extra_errs)

                # Title block parameters
                if tmpl is not None and options.get('copy_tb_params'):
                    doc.Regenerate()
                    src_tbs = bec_sheet_engine._sheet_title_block_instances(doc, tmpl)
                    dst_tbs = bec_sheet_engine._sheet_title_block_instances(doc, sheet)
                    if src_tbs and dst_tbs:
                        tb_errs = _copy_tb_values(src_tbs[0], dst_tbs[0])
                        if tb_errs:
                            report['details'].extend(tb_errs)

                doc.Regenerate()
                _commit(sub)
                new_id = id_int(sheet.Id)
                created_ids.append(new_id)
                created_notes.append(u'Created {0} — {1} [id {2}]'.format(sheet.SheetNumber, sheet.Name, new_id))
            except UnresolvedTransaction:
                raise
            except Exception as ex:
                _rollback(sub)
                report['skipped'][number or 'blank'] = text_type(ex)
                report['details'].append(u'{0}: {1}'.format(number or 'Sheet', text_type(ex)))

        _commit(tx)
        tx = None
        _assimilate(group)
        report['new_ids'] = created_ids
        report['details'].extend(created_notes)
        report['summary'] = u'{0} created · {1} skipped'.format(
            counted(len(created_ids), 'sheet'), counted(len(report['skipped']), 'row'))
    except Exception as ex:
        _finish_failure(report, group, tx, ex)

    return report


def convert_placeholders(doc, sheet_ids, title_block_type_id, template_sheet_id=None, options=None):
    """Convert placeholder sheets to real sheets via native ViewSheet.ConvertToRealSheet.

    Preserves sheet element identity (UniqueId), parameters and sets.
    Optionally populates contents from a template sheet.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    sheet_ids : list of int or ElementId
    title_block_type_id : int or ElementId or None
    template_sheet_id : int or ElementId, optional
    options : dict, optional
        Copy options for template contents (keep_legends, keep_schedules, duplicate_views).

    Returns
    -------
    dict
        Report dict.
    """
    import bec_sheet_engine
    from Autodesk.Revit import DB

    options = options or {}
    report = _report()
    tb_id = make_id(title_block_type_id) if title_block_type_id else DB.ElementId.InvalidElementId

    sources = []
    for sid in sorted(set(int(sid) for sid in sheet_ids)):
        sheet = doc.GetElement(make_id(sid))
        if not isinstance(sheet, DB.ViewSheet) or not getattr(sheet, 'IsPlaceholder', False):
            report['skipped'][sid] = 'not a placeholder sheet or no longer exists'
            report['details'].append(u'Sheet id {0}: skipped — not a placeholder'.format(sid))
            continue
        reason = _editable(doc, [sheet])
        if reason:
            report['skipped'][sid] = reason
            report['details'].append(u'{0} [id {1}]: skipped — {2}'.format(sheet.SheetNumber, sid, reason))
        else:
            sources.append(sheet)

    if not sources:
        report['summary'] = 'No eligible placeholder sheets to convert'
        return report

    template = doc.GetElement(make_id(template_sheet_id)) if template_sheet_id else None

    group = tx = None
    converted = []
    conv_notes = []

    try:
        group = _group(doc, 'Sheet Studio: Convert placeholders')
        tx = _start(doc, 'Sheet Studio: Convert placeholders batch', report['details'])

        native = hasattr(DB.ViewSheet, 'ConvertToRealSheet')
        taken = None
        if not native:
            taken = set(s.SheetNumber for s in
                        DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet))

        for sheet in sources:
            sid = id_int(sheet.Id)
            if not native:
                # Older Revit: no API conversion -- recreate the sheet
                # (number, name and parameters restored; the element id changes).
                label = u'{0} — {1}'.format(sheet.SheetNumber, sheet.Name)
                try:
                    new_sheet, c_errs = bec_sheet_engine.convert_placeholder(
                        doc, sheet, title_block_type_id, template_sheet_id, options, taken)
                    report['details'].extend(c_errs)
                    converted.append(id_int(new_sheet.Id))
                    conv_notes.append(u'Converted placeholder {0} [new id {1}]'.format(
                        label, id_int(new_sheet.Id)))
                except UnresolvedTransaction:
                    raise
                except Exception as ex:
                    report['skipped'][sid] = text_type(ex)
                    report['details'].append(u'{0} [id {1}]: {2}'.format(label, sid, text_type(ex)))
                continue
            sub = DB.SubTransaction(doc)
            try:
                sub.Start()
                # Native Revit conversion keeps UniqueId and ElementId
                sheet.ConvertToRealSheet(tb_id)
                if sheet.IsPlaceholder:
                    raise ValueError('ConvertToRealSheet did not clear placeholder status')

                # Optional template content
                if template is not None:
                    c_errs = bec_sheet_engine.copy_sheet_contents(doc, template, sheet, options)
                    if c_errs:
                        report['details'].extend(c_errs)

                doc.Regenerate()
                _commit(sub)
                converted.append(sid)
                conv_notes.append(u'Converted placeholder {0} — {1} [id {2}]'.format(sheet.SheetNumber, sheet.Name, sid))
            except UnresolvedTransaction:
                raise
            except Exception as ex:
                _rollback(sub)
                report['skipped'][sid] = text_type(ex)
                report['details'].append(u'{0} [id {1}]: {2}'.format(sheet.SheetNumber, sid, text_type(ex)))

        _commit(tx)
        tx = None
        _assimilate(group)
        report['converted_ids'] = converted
        report['new_ids'] = converted
        report['details'].extend(conv_notes)
        report['summary'] = u'{0} converted · {1} skipped'.format(
            counted(len(converted), 'placeholder'), counted(len(report['skipped']), 'row'))
    except Exception as ex:
        _finish_failure(report, group, tx, ex)

    return report
