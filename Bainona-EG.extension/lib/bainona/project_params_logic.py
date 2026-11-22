# -*- coding: utf-8 -*-
"""Detached Project Parameters rows, additive plans and portable Excel round trip.

No Revit/WPF imports. Existing metadata is immutable in v1. Missing Excel rows
and missing category names never mean deletion. Plans are revalidated at Apply.
"""
import copy
import uuid

from bainona import xlsx_core

try:
    text_type = unicode
except NameError:
    text_type = str

HEADERS = ['Key', 'Name', 'Kind', 'GUID', 'Data Type', 'Group', 'Binding',
           'Vary by Group', 'Categories', 'SP File', 'SP Group']
IMMUTABLE = ('name', 'is_shared', 'guid', 'data_type', 'group', 'binding', 'vary_by_group')


def text(value):
    return u'' if value is None else text_type(value).strip()


def guid_text(value):
    return text(uuid.UUID(text(value))).lower()


def row(key, name, is_shared, guid, data_type, group, binding, vary_by_group,
        categories, category_ids, **extra):
    """Canonical detached row; category ids and names stay paired and sorted."""
    if binding not in ('instance', 'type'):
        raise ValueError('Unknown binding kind')
    pairs = sorted(set(zip(category_ids, categories)), key=lambda p: text(p[1]).lower())
    result = dict(key=text(key), name=text(name), is_shared=bool(is_shared),
                  guid=guid_text(guid) if guid else '', data_type=text(data_type),
                  group=text(group), binding=binding, vary_by_group=bool(vary_by_group),
                  categories=[text(p[1]) for p in pairs], category_ids=[int(p[0]) for p in pairs])
    result.update(extra)
    return result


def _category_map(categories):
    return dict((int(c['id']), text(c['name'])) for c in categories)


def plan_changes(rows, requests, categories, allowed_ids, catalog=(), reserved=()):
    """Return {changes, errors}; reject the entire staged set if any request is unsafe.

    Catalog entries are detached SP definitions, identified by (path, GUID).
    Reserved includes even unbound SharedParameterElements, so creation cannot
    silently reuse an already-loaded GUID or collide with a hidden definition.
    """
    current = dict((r['key'], r) for r in rows)
    cats = _category_map(categories)
    allowed = set(int(c) for c in allowed_ids)
    names = dict((text(r['name']).lower(), r['key']) for r in list(reserved) + list(rows))
    guids = set(text(r.get('guid')).lower() for r in list(reserved) + list(rows) if r.get('guid'))
    definitions = dict(((text(d['sp_file']), guid_text(d['guid'])), d) for d in catalog)
    changes, errors = {}, []
    for index, source in enumerate(requests):
        try:
            req = copy.deepcopy(source)
            action = req.get('action')
            key = text(req.get('key'))
            ids = set(int(c) for c in req.get('category_ids', []))
            if action == 'add_categories':
                old = current.get(key)
                if old is None:
                    raise ValueError('Parameter identity no longer exists: ' + key)
                for field in IMMUTABLE:
                    if field in req and req[field] != old[field]:
                        raise ValueError('Existing {0} is read-only: {1}'.format(field, old['name']))
                ids -= set(old['category_ids'])
                if not ids:
                    continue
                if not ids.issubset(allowed) or not ids.issubset(set(cats)):
                    raise ValueError('A requested category does not allow bound parameters')
                item = changes.get(key, dict(action=action, key=key, name=old['name'],
                                            binding=old['binding'], category_ids=[]))
                item['category_ids'] = sorted(set(item['category_ids']) | ids)
                changes[key] = item
            elif action == 'create':
                guid = guid_text(req.get('guid'))
                key = 'guid:' + guid
                definition = definitions.get((text(req.get('sp_file')), guid))
                if definition is None:
                    raise ValueError('GUID is not in the selected shared parameter file')
                name = definition['name']
                if guid in guids or key in changes:
                    raise ValueError('GUID is already in the project or staged: ' + guid)
                if text(name).lower() in names:
                    raise ValueError('Parameter name collision: ' + name)
                if req.get('name', name) != name:
                    raise ValueError('Shared definition name must match the source file')
                if req.get('data_type', definition['data_type']) != definition['data_type']:
                    raise ValueError('Shared definition data type must match the source file')
                if req.get('data_type_id', definition['data_type_id']) != definition['data_type_id']:
                    raise ValueError('Shared definition data type changed since preview')
                binding = req.get('binding')
                if binding not in ('instance', 'type'):
                    raise ValueError('Choose instance or type')
                if req.get('vary_by_group') and binding != 'instance':
                    raise ValueError('Only instance parameters can vary by group')
                if not ids or not ids.issubset(allowed) or not ids.issubset(set(cats)):
                    raise ValueError('Choose at least one bindable category')
                if not text(req.get('group')):
                    raise ValueError('Choose a parameter group')
                item = copy.deepcopy(definition)
                item.update(req)
                item.update(action='create', key=key, guid=guid, name=name,
                            category_ids=sorted(ids), is_shared=True, binding=binding,
                            group=text(req['group']), vary_by_group=bool(req.get('vary_by_group')),
                            data_type=definition['data_type'], data_type_id=definition['data_type_id'])
                changes[key] = item
                names[text(name).lower()] = key
            else:
                raise ValueError('Unsupported action: ' + text(action))
        except (ValueError, TypeError, KeyError) as ex:
            errors.append('Row {0}: {1}'.format(index + 1, ex))
    return dict(changes=[] if errors else sorted(changes.values(), key=lambda c: c['name'].lower()),
                errors=errors)


def projected_rows(rows, plan, categories):
    """Apply detached plans for grid preview only."""
    result = dict((r['key'], copy.deepcopy(r)) for r in rows)
    cats = _category_map(categories)
    for change in plan:
        key = change['key']
        if change['action'] == 'create':
            result[key] = copy.deepcopy(change)
        item = result[key]
        ids = set(item.get('category_ids', [])) | set(change['category_ids'])
        item['category_ids'] = sorted(ids)
        item['categories'] = [cats.get(c, str(c)) for c in sorted(ids)]
        item['staged'] = True
    return sorted(result.values(), key=lambda r: r['name'].lower())


def export_excel(path, rows, document_key):
    data = []
    for r in rows:
        data.append([r['key'], r['name'], 'shared' if r['is_shared'] else 'project',
                     r['guid'], r['data_type'], r['group'], r['binding'],
                     'yes' if r['vary_by_group'] else 'no', u'; '.join(r['categories']),
                     r.get('sp_file', ''), r.get('sp_group', '')])
    xlsx_core.write_workbook(path, [dict(name='Parameters', headers=HEADERS, rows=data,
        column_widths=dict(enumerate([44, 32, 14, 40, 25, 25, 15, 18, 65, 50, 25])),
        read_only_cols=[0, 1, 2, 3, 4, 5, 6, 7])],
        meta={'tool': 'project-parameters-v1', 'document_key': document_key})


def read_excel(path):
    book = xlsx_core.read_workbook(path)
    sheet = book.get('Parameters', [])
    if not sheet or sheet[0] != HEADERS:
        raise ValueError('Expected the Project Parameters workbook headers')
    meta = dict((r[0], r[1]) for r in book.get('_meta', []) if len(r) >= 2)
    if meta.get('tool') != 'project-parameters-v1':
        raise ValueError('Not a Project Parameters v1 workbook')
    records = []
    for values in sheet[1:]:
        if not any(text(v) for v in values):
            continue
        values = list(values) + [''] * len(HEADERS)
        records.append(dict(zip(HEADERS, [text(v) for v in values[:len(HEADERS)]])))
    return dict(records=records, document_key=meta.get('document_key', ''))


def import_plan(workbook, rows, categories, allowed_ids, document_key, catalog=(), reserved=()):
    if not document_key or workbook.get('document_key') != document_key:
        return dict(changes=[], errors=['Workbook belongs to another project; export this project first.'])
    current = dict((r['key'], r) for r in rows)
    names = {}
    for cat in categories:
        names.setdefault(text(cat['name']), []).append(int(cat['id']))
    requests, errors, seen = [], [], set()
    for index, record in enumerate(workbook['records']):
        try:
            key = record['Key']
            if key in seen:
                raise ValueError('Duplicate parameter identity')
            seen.add(key)
            ids = []
            for name in record['Categories'].split(';'):
                if not text(name):
                    continue
                matches = names.get(text(name), [])
                if len(matches) != 1:
                    raise ValueError('Unknown or ambiguous category: ' + name)
                ids.append(matches[0])
            if record['Vary by Group'].lower() not in ('yes', 'no'):
                raise ValueError('Vary by Group must be yes or no')
            metadata = dict(name=record['Name'], is_shared=record['Kind'] == 'shared',
                            guid=guid_text(record['GUID']) if record['GUID'] else '',
                            data_type=record['Data Type'], group=record['Group'],
                            binding=record['Binding'], vary_by_group=record['Vary by Group'].lower() == 'yes')
            if record['Kind'] not in ('shared', 'project'):
                raise ValueError('Kind must be shared or project')
            req = dict(metadata, key=key, category_ids=ids)
            if key in current:
                req['action'] = 'add_categories'
            else:
                if not metadata['is_shared'] or key != 'guid:' + metadata['guid']:
                    raise ValueError('Unknown identity; new rows must be shared GUID definitions')
                req.update(action='create', sp_file=record['SP File'], sp_group=record['SP Group'])
            requests.append(req)
        except (ValueError, KeyError, TypeError) as ex:
            errors.append('Excel row {0}: {1}'.format(index + 2, ex))
    result = plan_changes(rows, requests, categories, allowed_ids, catalog, reserved)
    result['errors'] = errors + result['errors']
    if result['errors']:
        result['changes'] = []
    return result
