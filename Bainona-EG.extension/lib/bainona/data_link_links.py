# -*- coding: utf-8 -*-
"""P6 read-only top-level link adapter. Call only inside Execute.

API objects are local to a single handler call; catalogue/rows are detached.
Each placement contributes its own rows, even when it shares a document with
another placement. No traversal, transactions or writes to linked documents.
"""
from bainona import data_link_collect as collect
from bainona import data_link_logic as logic
from bainona.ids import id_int

NOTE = (u'v1: top-level link instances only. Ticked links use their whole document; '
        u'host scope applies to this model only. Linked rows are read-only; '
        u'Select / Show / Isolate / Section Box are disabled for linked ticks.')


def catalogue(doc):
    """One checkbox per placement; unavailable/unplaced files remain visible."""
    from Autodesk.Revit import DB
    types = dict((id_int(t.Id), t) for t in
                 DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkType))
    groups = {}
    for instance in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance):
        groups.setdefault(id_int(instance.GetTypeId()), []).append(instance)
    result = []
    for tid, typ in types.items():
        reason = u''
        try:
            if typ.IsNestedLink:
                continue
        except Exception as ex:
            reason = u'Cannot verify top-level link: {0}'.format(ex)
        try:
            name = collect._name(typ)
        except Exception:
            name = u'Link type {0}'.format(tid)
        members = groups.get(tid, [])
        try:
            loaded = bool(DB.RevitLinkType.IsLoaded(doc, typ.Id))
            load_reason = u'' if loaded else u'Unloaded link'
        except Exception as ex:
            loaded, load_reason = False, u'Cannot read load status: {0}'.format(ex)
        for instance in members or [None]:
            uid, label = u'', name
            problem = reason or load_reason
            if instance is None:
                problem = problem or u'No placed instances'
            else:
                try:
                    uid, label = collect._text(instance.UniqueId), collect._name(instance) or name
                    if not problem and instance.GetLinkDocument() is None:
                        problem = u'Linked document is unavailable (unloaded or closed workset)'
                except Exception as ex:
                    problem = u'Cannot read linked document: {0}'.format(ex)
            result.append(dict(unique_id=uid, name=label, instance_count=len(members),
                               loaded=loaded, enabled=not bool(problem), reason=problem,
                               status=(u'Loaded' if loaded else u'Not loaded')))
    return sorted(result, key=lambda r: (logic._natural_key(r['name']), r['unique_id']))


def resolve(doc, link_uid):
    """Re-resolve a placement in the host; never return a nested source."""
    from Autodesk.Revit import DB
    instance = doc.GetElement(link_uid)
    if not isinstance(instance, DB.RevitLinkInstance):
        raise ValueError('Link instance no longer exists; refresh linked models')
    typ = doc.GetElement(instance.GetTypeId())
    if typ is None or typ.IsNestedLink:
        raise ValueError('Only top-level link instances are supported in v1')
    linked_doc = instance.GetLinkDocument()
    if linked_doc is None:
        raise ValueError('Linked document is unavailable; refresh linked models')
    return linked_doc, dict(unique_id=collect._text(instance.UniqueId), name=collect._name(instance))


def batches(doc, uidoc, scope, link_uids):
    """Transient source batches, never retained on the handler/window."""
    from Autodesk.Revit import DB
    result = [dict(doc=doc, ids=collect.scope_element_ids(doc, uidoc, scope), link=None)]
    for uid in sorted(set(link_uids)):
        linked_doc, link = resolve(doc, uid)
        ids = [e.Id for e in DB.FilteredElementCollector(linked_doc).WhereElementIsNotElementType()
               if collect._in_scope(e)]
        result.append(dict(doc=linked_doc, ids=ids, link=link))
    return result


def categories(batches, mode):
    merged = {}
    for batch in batches:
        for category in collect.collect_categories(batch['doc'], batch['ids'], mode):
            key = category['id']
            if key not in merged:
                merged[key] = dict(category, count=0)
            merged[key]['count'] += category['count']
    return sorted(merged.values(), key=lambda c: (c['kind'], c['name'], c['id']))


def choose_categories(batch, category_ids, mode):
    doc = batch['doc']
    if mode == 'types':
        batch['ids'] = collect.collect_type_ids(doc, category_ids)
    else:
        wanted = set(category_ids)
        batch['ids'] = [eid for eid in batch['ids']
                        if collect._id_text(doc.GetElement(eid).Category.Id) in wanted]


def _prefix(link):
    return u'linked:{0}:'.format(link['unique_id'])


def discover(batches, mode):
    merged = {}
    for batch in batches:
        for spec in collect.discover_parameters(batch['doc'], batch['ids'], mode):
            # Non-shared ParameterElement ids are document-local. Coincident
            # ids in the host or a second link MUST NOT merge or grant writes.
            if batch['link'] and spec['key'].startswith('parameter:'):
                spec = dict(spec, key=_prefix(batch['link']) + spec['key'])
            col = logic.column_id(spec)
            if col not in merged:
                merged[col] = dict(spec, count=0)
            merged[col]['count'] += spec.get('count', 0)
    return logic.with_type_spec(sorted(merged.values(), key=lambda s: (s['name'], s['owner'], s['key'])))


def read_rows(batch, specs, mode):
    link = batch['link']
    local, mapping = [], {}
    for spec in specs:
        key = spec['key']
        if key.startswith('linked:'):
            if not link or not key.startswith(_prefix(link)):
                continue
            own = dict(spec, key=key[len(_prefix(link)):])
        elif link and key.startswith('parameter:'):
            continue
        else:
            own = spec
        local.append(own)
        mapping[logic.column_id(own)] = logic.column_id(spec)
    rows = collect.read_rows(batch['doc'], batch['ids'], local, mode)
    for row in rows:
        row['cells'] = dict((mapping[col], cell) for col, cell in row['cells'].items())
        if link:
            row.update(link_unique_id=link['unique_id'], is_linked=True, source=link['name'])
            for cell in row['cells'].values():
                cell.update(editable=False, reason=u'Linked element', can_clear=False)
    return rows
