# -*- coding: utf-8 -*-
"""Detached Sheet Studio snapshots and read-only parameter loading.

Parameter keys are built-in ids, shared GUIDs or document parameter ids;
display names are labels only. No number-keyed row maps (collections repeat numbers).
"""
import time
from System import Guid, Enum
from Autodesk.Revit import DB
from Autodesk.Revit.Exceptions import InvalidOperationException
from bainona.ids import id_int
from bainona.sheet_studio_logic import natural_sort_key, paper_size_label
from bec_sheet_csv import param_value_string

last_timings = {}

# Fixed columns already expose number/name, drawn/checked by, current revision/date
# and sheet-list membership. Other view/family internals do not belong in this UI.
CHOOSER_BUILTINS = ('SHEET_ISSUE_DATE', 'SHEET_APPROVED_BY', 'SHEET_DESIGNED_BY',
                    'SHEET_CURRENT_REVISION_DESCRIPTION', 'SHEET_CURRENT_REVISION_ISSUED_TO',
                    'SHEET_CURRENT_REVISION_ISSUED_BY', 'SHEET_COLLECTION')


# The old Sheet Studio shows these as fixed columns of its own. The new one asks
# for them as ordinary (editable) parameter columns: collect_snapshot(extra_builtins=...).
SHEET_FIELD_BUILTINS = ('SHEET_DRAWN_BY', 'SHEET_CHECKED_BY', 'SHEET_SCHEDULED')


def _chooser_builtin_ids(extra=()):
    return set(int(getattr(DB.BuiltInParameter, name)) for name in tuple(CHOOSER_BUILTINS) + tuple(extra)
               if hasattr(DB.BuiltInParameter, name))


def _name(element):
    try:
        return element.Name
    except AttributeError:
        return DB.Element.Name.GetValue(element)


def _parameter_key(param):
    if param.IsShared:
        return 'guid:' + str(param.GUID)
    pid = id_int(param.Id)
    return ('builtin:' if pid < 0 else 'parameter:') + str(pid)


def edit_keys():
    return {'number': 'builtin:' + str(int(DB.BuiltInParameter.SHEET_NUMBER)),
            'name': 'builtin:' + str(int(DB.BuiltInParameter.SHEET_NAME)),
            'title_block': 'title_block_type'}


def is_yesno(param):
    """Spec identity, never integer storage or a translated label alone."""
    definition = param.Definition
    if hasattr(definition, 'GetDataType') and hasattr(DB, 'SpecTypeId'):
        boolean = getattr(DB.SpecTypeId, 'Boolean', None)
        if boolean is not None and hasattr(boolean, 'YesNo'):
            return definition.GetDataType() == boolean.YesNo
    legacy = getattr(DB, 'ParameterType', None)
    return bool(legacy is not None and hasattr(definition, 'ParameterType')
                and definition.ParameterType == legacy.YesNo)


def list_sheet_parameters(doc, sheets, extra_builtins=()):
    """Definition descriptors for the chooser, including mixed read-only flags.

    `doc` is deliberately not retained. Duplicate labels are disambiguated by id.
    writable means writable on every sheet where this definition exists; P1b
    must still check ownership and IsReadOnly immediately before any write.
    """
    by_key = {}
    keys_by_id = {}
    allowed = _chooser_builtin_ids(extra_builtins)
    for sheet in sheets:
        for p in sheet.Parameters:
            pid = id_int(p.Id)
            if pid < 0 and pid not in allowed:
                continue
            key = keys_by_id.get(pid)
            if key is None:
                key = _parameter_key(p)
                keys_by_id[pid] = key
            if key not in by_key:
                by_key[key] = {'key': key, 'name': p.Definition.Name,
                               'group': 'Project parameters' if pid > 0 else 'Revit parameters',
                               'readonly': False, 'writable': True,
                               'storage': str(p.StorageType), 'is_yesno': is_yesno(p)}
            item = by_key[key]
            readonly = bool(p.IsReadOnly)
            item['readonly'] = item['readonly'] or readonly
            item['writable'] = item['writable'] and not readonly
    counts = {}
    for item in by_key.values():
        counts[item['name']] = counts.get(item['name'], 0) + 1
    for item in by_key.values():
        item['label'] = item['name'] if counts[item['name']] == 1 else u'{0} [{1}]'.format(item['name'], item['key'])
    return sorted(by_key.values(), key=lambda p: natural_sort_key(p['label']))


def default_group_key(specs, has_collections):
    for name in ('Sheet Group', 'Discipline'):
        match = next((p['key'] for p in specs if p['name'] == name), None)
        if match:
            return match
    return 'collection' if has_collections else 'title_block'


def _parameter_readers(doc, keys):
    """Resolve identity once, then use direct lookup without scanning Parameters."""
    readers = {}
    for key in keys:
        kind, identity = key.split(':', 1)
        if kind == 'guid':
            readers[key] = Guid(identity)
        elif kind == 'builtin':
            readers[key] = Enum.ToObject(DB.BuiltInParameter, int(identity))
        elif kind == 'parameter':
            from bainona.ids import make_id
            definition = doc.GetElement(make_id(int(identity)))
            if definition:
                readers[key] = definition.GetDefinition()
    return readers


def load_parameter_values(doc, sheet_ids, keys):
    """Read-only modal callback result: plain values, ids and identity keys."""
    from bainona.ids import make_id
    readers = _parameter_readers(doc, keys)
    values = {}
    for sid in sheet_ids:
        sheet = doc.GetElement(make_id(sid))
        if not isinstance(sheet, DB.ViewSheet):
            continue
        values[sid] = {}
        for key, identity in readers.items():
            param = sheet.get_Parameter(identity)
            if param is not None:
                values[sid][key] = param_value_string(param)
    return values


def title_block_types(doc):
    rows = []
    for typ in (DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_TitleBlocks)
                .WhereElementIsElementType()):
        rows.append({'id': id_int(typ.Id),
                     'label': u'{0} : {1}'.format(typ.FamilyName, _name(typ))})
    return sorted(rows, key=lambda row: natural_sort_key(row['label']))


def collect_revisions(doc):
    start = time.time()
    rows = []
    for rev in DB.FilteredElementCollector(doc).OfClass(DB.Revision):
        try:
            number = rev.RevisionNumber
        except InvalidOperationException:
            # Per-sheet numbering has no single project-wide revision number.
            number = 'Seq {0}'.format(rev.SequenceNumber)
        rows.append({'id': id_int(rev.Id), 'sequence': rev.SequenceNumber,
                     'number': number, 'date': rev.RevisionDate or '',
                     'description': rev.Description or '', 'issued': bool(rev.Issued),
                     'issued_to': rev.IssuedTo or '', 'issued_by': rev.IssuedBy or ''})
    last_timings['revisions_ms'] = (time.time()-start)*1000
    return sorted(rows, key=lambda r: r['sequence'])


def collect_view_sheet_sets(doc):
    start = time.time()
    result = {}
    for saved in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheetSet):
        result[_name(saved)] = set(id_int(v.Id) for v in saved.Views if isinstance(v, DB.ViewSheet))
    last_timings['sets_ms'] = (time.time()-start)*1000
    return result


def collect_levels(doc):
    start = time.time()
    levels = []
    level_cls = getattr(DB, 'Level', None)
    if not level_cls or not doc:
        return levels
    try:
        for lvl in DB.FilteredElementCollector(doc).OfClass(level_cls):
            levels.append({
                'id': id_int(lvl.Id),
                'name': _name(lvl),
                'elevation': getattr(lvl, 'Elevation', 0.0),
                # As Revit shows it, in the project's own units.
                'elevation_text': param_value_string(_bip(lvl, 'LEVEL_ELEV')),
            })
    except Exception:
        pass
    last_timings['levels_ms'] = (time.time()-start)*1000
    return sorted(levels, key=lambda l: (l['elevation'], natural_sort_key(l['name'])))


def _bip(sheet, name):
    bip = getattr(DB.BuiltInParameter, name, None)
    return sheet.get_Parameter(bip) if bip is not None else None


def _size(inst):
    w = _bip(inst, 'SHEET_WIDTH')
    h = _bip(inst, 'SHEET_HEIGHT')
    return paper_size_label(w.AsDouble()*304.8 if w else 0,
                            h.AsDouble()*304.8 if h else 0)


def _collect_rows(doc, sheets, specs, revisions):
    start = time.time()
    title_blocks, schedules, type_names = {}, {}, {}
    contents, placements, view_names = {}, {}, {}
    # ONE document-wide instance collector per category, never per sheet.
    for inst in (DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_TitleBlocks)
                 .WhereElementIsNotElementType()):
        tid = id_int(inst.GetTypeId())
        if tid not in type_names:
            typ = doc.GetElement(inst.GetTypeId())
            type_names[tid] = u'{0} : {1}'.format(typ.FamilyName, _name(typ)) if typ else u'(Unknown type)'
        title_blocks.setdefault(id_int(inst.OwnerViewId), []).append(
            {'id': id_int(inst.Id), 'type_id': tid, 'label': type_names[tid], 'size': _size(inst)})
    for inst in DB.FilteredElementCollector(doc).OfClass(DB.Viewport):
        sid, vid = id_int(inst.SheetId), id_int(inst.ViewId)
        placements.setdefault(vid, set()).add(sid)
        contents.setdefault(sid, set()).add((vid, 'View'))
    for inst in DB.FilteredElementCollector(doc).OfClass(DB.ScheduleSheetInstance):
        if not inst.IsTitleblockRevisionSchedule:
            sid = id_int(inst.OwnerViewId)
            schedules[sid] = schedules.get(sid, 0) + 1
            vid = id_int(inst.ScheduleId)
            placements.setdefault(vid, set()).add(sid)
            contents.setdefault(sid, set()).add((vid, 'Schedule'))
    last_timings['title_blocks_schedules_ms'] = (time.time()-start)*1000
    rev_by_id = dict((r['id'], r) for r in revisions)
    readers = _parameter_readers(doc, [p['key'] for p in specs])
    collection_names = {}
    supports_collections = hasattr(DB, 'SheetCollection') and hasattr(DB.ViewSheet, 'SheetCollectionId')
    if supports_collections:
        collection_names = dict((id_int(c.Id), _name(c)) for c in
                                DB.FilteredElementCollector(doc).OfClass(DB.SheetCollection))
    rows = []
    core_keys = edit_keys()
    for sheet in sheets:
        sid = id_int(sheet.Id)
        blocks = title_blocks.get(sid, [])
        params, readonly_parameters = {}, []
        for key, identity in readers.items():
            param = sheet.get_Parameter(identity)
            params[key] = param_value_string(param)
            if param is None or param.IsReadOnly:
                readonly_parameters.append(key)
        current = rev_by_id.get(id_int(sheet.GetCurrentRevision()), {})
        current_number = current.get('number', '')
        if current_number.startswith('Seq '):
            current_number = sheet.GetRevisionNumberOnSheet(sheet.GetCurrentRevision())
        additional = set(id_int(i) for i in sheet.GetAdditionalRevisionIds())
        all_revs = set(id_int(i) for i in sheet.GetAllRevisionIds())
        # Inferred cloud-driven = all minus additional. An additional revision
        # can ALSO have clouds; membership alone cannot distinguish that overlap.
        scheduled = _bip(sheet, 'SHEET_SCHEDULED')
        row = {'id': sid, 'unique_id': sheet.UniqueId, 'number': sheet.SheetNumber,
               'name': _name(sheet), 'is_placeholder': bool(sheet.IsPlaceholder),
               'title_block': u'; '.join(sorted(set(b['label'] for b in blocks))) or u'(None)',
               'title_blocks': blocks,
               'size': u'; '.join(sorted(set(b['size'] for b in blocks))) or u'—',
               'current_revision': current_number or str(current.get('sequence', '')),
               'revision_sequence': current.get('sequence', ''),
               'revision_date': current.get('date', ''), 'revision_description': current.get('description', ''),
               'views': sheet.GetAllPlacedViews().Count, 'schedules': schedules.get(sid, 0),
               'in_sheet_list': bool(scheduled.AsInteger()) if scheduled else False,
               'collection': collection_names.get(id_int(sheet.SheetCollectionId), '') if supports_collections else '',
               'collection_id': id_int(sheet.SheetCollectionId) if supports_collections else -1,
               'additional_revisions': sorted(additional), 'all_revisions': sorted(all_revs),
               'cloud_revisions': sorted(all_revs-additional), 'params': params,
               'readonly_parameters': readonly_parameters}
        row['placed_contents'] = []
        from bainona.ids import make_id
        for vid, kind in sorted(contents.get(sid, set())):
            if vid not in view_names:
                view = doc.GetElement(make_id(vid))
                view_names[vid] = _name(view) if view else '(Unavailable)'
            row['placed_contents'].append({'id': vid, 'label': view_names[vid], 'kind': kind,
                                           'sheet_ids': sorted(placements.get(vid, set()))})
        for field in ('number', 'name'):
            row['params'][core_keys[field]] = row[field]
            param = sheet.get_Parameter(_parameter_readers(doc, [core_keys[field]])[core_keys[field]])
            if param is None or param.IsReadOnly:
                row['readonly_parameters'].append(core_keys[field])
        for field, bip in (('drawn_by', 'SHEET_DRAWN_BY'), ('checked_by', 'SHEET_CHECKED_BY')):
            row[field] = param_value_string(_bip(sheet, bip))
        rows.append(row)
    last_timings['rows_ms'] = (time.time()-start)*1000
    return sorted(rows, key=lambda r: (natural_sort_key(r['number']), r['id']))


def collect_sheet_rows(doc, extra_param_names=()):
    """Collect plain rows, accepting identity keys or unambiguous display names."""
    start = time.time()
    sheets = list(DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet))
    specs = list_sheet_parameters(doc, sheets)
    wanted = set(extra_param_names)
    specs = [p for p in specs if p['key'] in wanted or p['label'] in wanted]
    rows = _collect_rows(doc, sheets, specs, collect_revisions(doc))
    last_timings['total_ms'] = (time.time()-start)*1000
    return rows


def collect_snapshot(doc, selected_columns=(), group_by='', extra_builtins=()):
    """Definitions once without formatting; values only for visible extra fields.

    The separately supplied modal loader closes over Document but returns only
    detached values. All writes still happen after ShowDialog returns.
    """
    start = time.time()
    last_timings.clear()
    sheets = list(DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet))
    specs = list_sheet_parameters(doc, sheets, extra_builtins)
    last_timings['definitions_ms'] = (time.time()-start)*1000
    has_collections = hasattr(DB, 'SheetCollection') and hasattr(DB.ViewSheet, 'SheetCollectionId')
    valid = set(p['key'] for p in specs)
    group_by = group_by if group_by in valid or group_by in ('collection', 'title_block') else default_group_key(specs, has_collections)
    selected_columns = [key for key in selected_columns if key in valid]
    wanted = set(selected_columns + [group_by])
    revisions = collect_revisions(doc)
    rows = _collect_rows(doc, sheets, [p for p in specs if p['key'] in wanted], revisions)
    sets_list = []
    try:
        from bainona.sheet_sets import list_sets
        sets_list = list_sets(doc)
    except Exception:
        pass
    if sets_list:
        sets = dict((s['name'], set(s['member_ids'])) for s in sets_list)
    else:
        sets = collect_view_sheet_sets(doc)
    levels = collect_levels(doc)
    block_types = title_block_types(doc)
    last_timings['total_ms'] = (time.time()-start)*1000
    return {'title': doc.Title, 'document_key': doc.PathName or doc.Title,
            'rows': rows, 'parameters': specs, 'revisions': revisions, 'sets': sets,
            'sets_list': sets_list, 'levels': levels,
            'has_collections': has_collections, 'selected_columns': selected_columns,
            'edit_keys': edit_keys(), 'title_block_types': block_types,
            'group_by': group_by, 'loaded_parameters': sorted(wanted & valid),
            'timings': dict(last_timings)}
