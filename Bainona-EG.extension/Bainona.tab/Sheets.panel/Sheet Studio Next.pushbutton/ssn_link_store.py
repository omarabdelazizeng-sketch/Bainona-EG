# -*- coding: utf-8 -*-
"""Sheet Studio Excel link: what is saved in the model, and the reads for it. Call ONLY from Execute.

Extensible Storage, one schema with one JSON text field: on a DataStorage element
it is the link; on a ViewSheet it is what was last taken from Excel for that sheet.
A released schema can never change, so versions live inside the JSON.
"""
import json

from Autodesk.Revit import DB

from bainona.ids import id_int, make_id
from bainona.sheet_data import (SHEET_FIELD_BUILTINS, _name, _parameter_readers, is_yesno, list_sheet_parameters)
from bec_sheet_csv import param_value_string
from ssn_link_logic import link_fields, normalise_link

SCHEMA_GUID = 'c1a4b0de-58f3-4a86-9b62-7e0f3d92a514'
SCHEMA_NAME = 'BainonaSheetExcelLink'
FIELD = 'Json'

try:
    text_type = unicode
except NameError:
    text_type = str


def _schema(create=False):
    from System import Guid, String
    from Autodesk.Revit.DB.ExtensibleStorage import AccessLevel, Schema, SchemaBuilder
    guid = Guid(SCHEMA_GUID)
    schema = Schema.Lookup(guid)
    if schema is None and create:
        builder = SchemaBuilder(guid)
        builder.SetSchemaName(SCHEMA_NAME)
        builder.SetDocumentation('Bainona Sheet Studio: Excel link')
        builder.SetReadAccessLevel(AccessLevel.Public)
        builder.SetWriteAccessLevel(AccessLevel.Public)
        builder.AddSimpleField(FIELD, String)
        schema = builder.Finish()
    return schema


def _read(element, schema):
    from System import String
    entity = element.GetEntity(schema)
    if entity is None or not entity.IsValid():
        return None
    try:
        return json.loads(entity.Get[String](FIELD))
    except ValueError:
        return None  # Not JSON: treated as not linked, never guessed.


def _write(element, schema, value):
    from System import String
    from Autodesk.Revit.DB.ExtensibleStorage import Entity
    entity = Entity(schema)
    # IronPython: the default ASCII mode fails on letters like é.
    entity.Set[String](FIELD, text_type(json.dumps(value, sort_keys=True, ensure_ascii=False)))
    element.SetEntity(entity)


def holders(doc):
    """DataStorage elements that hold the link; more than one only after two people linked at once."""
    from System import Guid
    from Autodesk.Revit.DB.ExtensibleStorage import DataStorage, ExtensibleStorageFilter
    if _schema() is None:
        return []
    found = list(DB.FilteredElementCollector(doc).OfClass(DataStorage)
                 .WherePasses(ExtensibleStorageFilter(Guid(SCHEMA_GUID))))
    return sorted(found, key=lambda element: id_int(element.Id))


def read_link(doc):
    schema = _schema()
    for holder in holders(doc):
        link = normalise_link(_read(holder, schema))
        if link is not None:
            return link
    return None


def write_link(doc, link):
    """Inside an open transaction. One holder is kept; the write is read back."""
    from Autodesk.Revit.DB.ExtensibleStorage import DataStorage
    found = holders(doc)
    holder = found[0] if found else DataStorage.Create(doc)
    schema = _schema(create=True)
    _write(holder, schema, link)
    if normalise_link(_read(holder, schema)) != link:
        raise ValueError(u'the saved link did not read back')


def write_record(sheet, record):
    """Inside an open transaction."""
    _write(sheet, _schema(create=True), dict(record, uid=sheet.UniqueId))


# ------------------------------------------------------------------ reads
def _sheets(doc):
    return list(DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet))


def project_values(doc):
    """Project Information texts, keyed the way the link stores them."""
    values = {}
    for param in doc.ProjectInformation.Parameters:
        values.setdefault(u'project:' + param.Definition.Name, param_value_string(param))
    return values


def _bound_parameters(doc):
    """Text and Yes/No parameters bound to Sheets, for a model that has no sheet to read them from yet."""
    category = int(DB.BuiltInCategory.OST_Sheets)
    found = []
    iterator = doc.ParameterBindings.ForwardIterator()
    while iterator.MoveNext():
        definition, binding = iterator.Key, iterator.Current
        if not isinstance(binding, DB.InstanceBinding) or not any(
                id_int(item.Id) == category for item in binding.Categories):
            continue
        try:
            spec = definition.GetDataType()
            kind = ('text' if spec == DB.SpecTypeId.String.Text else
                    'yesno' if spec == DB.SpecTypeId.Boolean.YesNo else None)
        except AttributeError:
            return []  # Revit 2021: without a sheet to read from, only number and name are offered.
        if kind is None:
            continue
        element = doc.GetElement(definition.Id)
        key = (u'guid:' + str(element.GuidValue) if isinstance(element, DB.SharedParameterElement)
               else u'parameter:' + str(id_int(definition.Id)))
        found.append([key, definition.Name, kind])
    return sorted(found, key=lambda item: item[1].lower())


def setup_info(doc):
    """What an Excel column can go to: {'targets': [[key, label, kind]], 'project': {...}}."""
    sheets = _sheets(doc)
    # A placeholder has some parameters read-only that every real sheet can take.
    real = [sheet for sheet in sheets if not sheet.IsPlaceholder] or sheets
    targets = []
    for spec in list_sheet_parameters(doc, real, SHEET_FIELD_BUILTINS):
        kind = ('yesno' if spec['is_yesno'] else
                {'String': 'text', 'Integer': 'whole'}.get(spec['storage'].split('.')[-1]))
        if spec['writable'] and kind:
            targets.append([spec['key'], spec['label'], kind])
    return {'targets': targets or _bound_parameters(doc), 'project': project_values(doc)}


def compare_info(doc):
    """The saved link and every sheet as it is now, for ssn_link_logic.compare()."""
    link = read_link(doc)
    if link is None:
        return {'link': None, 'sheets': [], 'project': {}}
    schema = _schema()
    keys = [target for unused, unused2, target in link_fields(link) if not target.startswith('project:')]
    readers = _parameter_readers(doc, keys)
    rows = []
    for sheet in _sheets(doc):
        values, readonly = {}, []
        for key, identity in readers.items():
            param = sheet.get_Parameter(identity)
            if param is None:
                continue
            values[key] = ((u'Yes' if param.AsInteger() == 1 else u'No') if is_yesno(param)
                           else param_value_string(param))
            if param.IsReadOnly:
                readonly.append(key)
        rows.append({'id': id_int(sheet.Id), 'unique_id': sheet.UniqueId, 'number': sheet.SheetNumber,
                     'name': _name(sheet), 'values': values, 'readonly': readonly,
                     'record': _read(sheet, schema), 'is_placeholder': bool(sheet.IsPlaceholder)})
    return {'link': link, 'sheets': rows, 'project': project_values(doc)}
