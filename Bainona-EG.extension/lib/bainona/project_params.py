# -*- coding: utf-8 -*-
"""Small read adapters copied from Batch SP Import's scan/restore approach.

No entry-point import, no sp_file_logic dependency, and no document writes.
Call SP readers only after the modal window returns (they switch app settings).
DB is explicit so the adapters can be exercised with offline fakes.
"""
from bainona.ids import id_int
from bainona import project_params_logic as logic


class SPFileRestoreError(Exception):
    """The app setting could not be restored; stop rather than reuse a wrong baseline."""


def restore_sp_file(app, path):
    try:
        app.SharedParametersFilename = path or ''
        if (app.SharedParametersFilename or '') != (path or ''):
            raise ValueError('Revit did not retain the original shared parameter file setting')
    except Exception as ex:
        raise SPFileRestoreError('Shared parameter file setting restore failed: {0}'.format(ex))


def data_type(definition, DB):
    if hasattr(definition, 'GetDataType'):
        value = definition.GetDataType()
        return DB.LabelUtils.GetLabelForSpec(value), value.TypeId
    value = definition.ParameterType
    return DB.LabelUtils.GetLabelFor(value), str(value)


def group_value(definition, DB):
    # Use the enum while available; modern-only APIs use ForgeTypeId.
    if hasattr(DB, 'BuiltInParameterGroup') and hasattr(definition, 'ParameterGroup'):
        value = definition.ParameterGroup
        return value, DB.LabelUtils.GetLabelFor(value)
    if hasattr(definition, 'GetGroupTypeId') and hasattr(DB.LabelUtils, 'GetLabelForGroup'):
        value = definition.GetGroupTypeId()
        return value, DB.LabelUtils.GetLabelForGroup(value)
    raise ValueError('This Revit version has no supported parameter-group API')


def group_options(DB):
    import clr
    from System import Enum
    result = {}
    if hasattr(DB, 'BuiltInParameterGroup'):
        for value in Enum.GetValues(DB.BuiltInParameterGroup):
            result[DB.LabelUtils.GetLabelFor(value)] = value
    elif hasattr(DB, 'GroupTypeId'):
        for prop in clr.GetClrType(DB.GroupTypeId).GetProperties():
            value = prop.GetValue(None, None)
            result[DB.LabelUtils.GetLabelForGroup(value)] = value
        result[DB.LabelUtils.GetLabelForGroup(DB.ForgeTypeId())] = DB.ForgeTypeId()
    return result


def scan_bindings(doc, DB):
    """GUID/ParameterElement-id identity; merge split category entries by key."""
    rows, entries = {}, {}
    iterator = doc.ParameterBindings.ForwardIterator()
    while iterator.MoveNext():
        definition, binding = iterator.Key, iterator.Current
        if not isinstance(binding, (DB.InstanceBinding, DB.TypeBinding)):
            raise ValueError('Unsupported parameter binding: ' + definition.Name)
        element = doc.GetElement(definition.Id)
        shared = isinstance(element, DB.SharedParameterElement)
        guid = str(element.GuidValue).lower() if shared else ''
        key = 'guid:' + guid if shared else 'parameter:' + str(id_int(definition.Id))
        kind = 'instance' if isinstance(binding, DB.InstanceBinding) else 'type'
        group_id, label = group_value(definition, DB)
        type_label, type_id = data_type(definition, DB)
        cats = dict((id_int(c.Id), c.Name) for c in binding.Categories)
        if key in rows:
            previous = rows[key]
            if previous['binding'] != kind or previous['group'] != label:
                raise ValueError('Conflicting binding entries: ' + definition.Name)
            cats.update(dict(zip(previous['category_ids'], previous['categories'])))
        rows[key] = logic.row(key, definition.Name, shared, guid, type_label, label,
                              kind, definition.VariesAcrossGroups,
                              list(cats.values()), list(cats.keys()), data_type_id=type_id)
        entries[key] = dict(definition=definition, binding=binding, group_id=group_id)
    return sorted(rows.values(), key=lambda r: r['name'].lower()), entries


def category_rows(doc):
    return sorted([dict(id=id_int(c.Id), name=c.Name, allows=bool(c.AllowsBoundParameters))
                   for c in doc.Settings.Categories], key=lambda c: c['name'].lower())


def reserved_rows(doc, DB):
    return [dict(key='parameter:' + str(id_int(e.Id)), name=e.Name,
                 guid=str(e.GuidValue).lower() if isinstance(e, DB.SharedParameterElement) else '')
            for e in DB.FilteredElementCollector(doc).OfClass(DB.ParameterElement)]


def read_catalog(app, path, DB):
    """Read only; the user's SP setting is restored even on parser errors."""
    saved = app.SharedParametersFilename
    try:
        app.SharedParametersFilename = path
        source = app.OpenSharedParameterFile()
        if source is None:
            raise ValueError('Shared parameter file could not be opened')
        result = []
        for group in source.Groups:
            for definition in group.Definitions:
                label, type_id = data_type(definition, DB)
                result.append(dict(name=definition.Name, guid=str(definition.GUID).lower(),
                                   data_type=label, data_type_id=type_id,
                                   sp_file=path, sp_group=group.Name))
        return result
    finally:
        restore_sp_file(app, saved)
