# -*- coding: utf-8 -*-
"""Read-only Data Link snapshots for Revit 2022+ and IronPython 2.7.

Call on the Revit API thread. No document/element/parameter objects are retained
between calls; only scope/type-id functions return Revit ElementIds. All ids in
detached records are text. This module never starts a transaction or writes.
"""
import time

from bainona.ids import id_int, make_id
from bainona import data_link_logic as logic

try:
    unicode
except NameError:
    unicode = str


# Seconds for the most recent call to each public stage.
last_timings = {}


def _text(value):
    return u'' if value is None else unicode(value)


def _id_text(value):
    return _text(id_int(value))


def _get_element(doc, element_id):
    if isinstance(element_id, (str, unicode)):
        element_id = make_id(element_id)
    return doc.GetElement(element_id)


def _name(element):
    if element is None:
        return u''
    try:
        return _text(element.Name)
    except Exception:
        # IronPython cannot always invoke the ElementType.Name getter.
        from Autodesk.Revit import DB
        return _text(DB.Element.Name.__get__(element))


def _check_mode(rows_mode):
    if rows_mode not in ('instances', 'types'):
        raise ValueError('Unknown rows mode: {0}'.format(rows_mode))


def _category_kind(category):
    from Autodesk.Revit import DB
    if (category is None or category.Parent is not None
            or not category.AllowsBoundParameters):
        return u''
    if id_int(category.Id) in (int(DB.BuiltInCategory.OST_RvtLinks),
                               int(DB.BuiltInCategory.OST_Cameras)):
        return u''
    if category.CategoryType == DB.CategoryType.Model:
        return 'model'
    if category.CategoryType == DB.CategoryType.Annotation:
        return 'annotation'
    return u''


def _in_scope(element):
    from Autodesk.Revit import DB
    return (element is not None
            and not isinstance(element, (DB.ElementType, DB.View, DB.ViewSheet))
            and bool(_category_kind(element.Category)))


def scope_element_ids(doc, uidoc, scope):
    """Return eligible instance ids in the model, active view or selection.

    Invalid view collectors deliberately raise so a caller cannot mistake an
    unsupported active view for an empty model (or silently widen the scope).
    """
    from Autodesk.Revit import DB
    start = time.time()
    try:
        if scope == 'selection':
            elements = (_get_element(doc, eid)
                        for eid in uidoc.Selection.GetElementIds())
        elif scope in ('model', 'view'):
            collector = (DB.FilteredElementCollector(doc, uidoc.ActiveView.Id)
                         if scope == 'view' else DB.FilteredElementCollector(doc))
            elements = collector.WhereElementIsNotElementType()
        else:
            raise ValueError('Unknown scope: {0}'.format(scope))
        return [element.Id for element in elements if _in_scope(element)]
    finally:
        last_timings['scope_element_ids'] = time.time() - start


def collect_categories(doc, element_ids, rows_mode):
    """Category counts in scope, or all types (including unplaced types)."""
    from Autodesk.Revit import DB
    start = time.time()
    try:
        _check_mode(rows_mode)
        categories = {}

        def add(category, amount):
            kind = _category_kind(category)
            if kind:
                key = _id_text(category.Id)
                if key not in categories:
                    categories[key] = {'id': key, 'name': _text(category.Name),
                                       'kind': kind, 'count': 0}
                categories[key]['count'] += amount

        for eid in element_ids:
            element = _get_element(doc, eid)
            if _in_scope(element):
                add(element.Category, 0 if rows_mode == 'types' else 1)
        if rows_mode == 'types':
            for typ in DB.FilteredElementCollector(doc).WhereElementIsElementType():
                add(typ.Category, 1)
        return sorted(categories.values(), key=lambda c: (c['kind'], c['name'], c['id']))
    finally:
        last_timings['collect_categories'] = time.time() - start


def collect_type_ids(doc, category_ids):
    """All types in the selected eligible categories, placed or not."""
    from Autodesk.Revit import DB
    start = time.time()
    try:
        wanted = set(_text(cid) if isinstance(cid, (str, unicode)) else _id_text(cid)
                     for cid in category_ids)
        return [typ.Id for typ in DB.FilteredElementCollector(doc).WhereElementIsElementType()
                if _category_kind(typ.Category) and _id_text(typ.Category.Id) in wanted]
    finally:
        last_timings['collect_type_ids'] = time.time() - start


def _parameter_key(param):
    # Same identity scheme as sheet_data, without importing its UI dependencies.
    if param.IsShared:
        return u'guid:' + _text(param.GUID).lower()
    pid = id_int(param.Id)
    return (u'builtin:' if pid < 0 else u'parameter:') + _text(pid)


def _data_type(definition):
    try:
        return _text(definition.GetDataType().TypeId)
    except (AttributeError, NotImplementedError):
        return u''


def _group(definition):
    from Autodesk.Revit import DB
    try:
        return _text(DB.LabelUtils.GetLabelForGroup(definition.GetGroupTypeId()))
    except AttributeError:
        try:
            return _text(DB.LabelUtils.GetLabelFor(definition.ParameterGroup))
        except AttributeError:
            return u''


def _type(doc, element):
    type_id = element.GetTypeId()
    return _get_element(doc, type_id) if id_int(type_id) not in (None, -1) else None


def discover_parameters(doc, element_ids, rows_mode):
    """Union of actual parameters, sampled once per (category, type) instance.

    Counts use representative weights, not a per-instance parameter scan. They
    describe the input scope (type cells on instance rows count those instances).
    Instance-specific differences inside a sampled group can therefore affect
    discovery/counts; read_rows still checks actual presence on every row.
    """
    from Autodesk.Revit import DB
    start = time.time()
    try:
        _check_mode(rows_mode)
        representatives, types, specs = {}, {}, {}
        for eid in element_ids:
            element = _get_element(doc, eid)
            if element is None:
                continue
            if rows_mode == 'types':
                if isinstance(element, DB.ElementType):
                    types[_id_text(element.Id)] = [element, 1]
                continue
            if not _in_scope(element):
                continue
            key = (_id_text(element.Category.Id), _id_text(element.GetTypeId()))
            if key not in representatives:
                representatives[key] = [element, 0]
            representatives[key][1] += 1

        def scan(element, owner, weight):
            seen = set()
            for param in element.Parameters:
                definition = param.Definition
                if definition is None:
                    continue
                key = _parameter_key(param)
                identity = (key, owner)
                if identity in seen:
                    continue
                seen.add(identity)
                if identity not in specs:
                    specs[identity] = {'key': key, 'name': _text(definition.Name),
                                       'owner': owner, 'storage': str(param.StorageType),
                                       'data_type': _data_type(definition),
                                       'is_shared': bool(param.IsShared),
                                       'group': _group(definition), 'count': 0}
                specs[identity]['count'] += weight

        for element, weight in representatives.values():
            scan(element, 'instance', weight)
            typ = _type(doc, element)
            if typ is not None:
                key = _id_text(typ.Id)
                if key not in types:
                    types[key] = [typ, 0]
                types[key][1] += weight
        for typ, weight in types.values():
            scan(typ, 'type', weight)
        return sorted(specs.values(), key=lambda p: (p['name'],
                      0 if p['owner'] == 'instance' else 1, p['key']))
    finally:
        last_timings['discover_parameters'] = time.time() - start


def _parameter_readers(doc, specs):
    """Resolve keys once; keep failures for per-row reporting, never use names."""
    from Autodesk.Revit import DB
    from System import Enum, Guid
    readers = {}
    for spec in specs:
        key = spec['key']
        if key == 'type':
            continue
        if key in readers:
            continue
        try:
            kind, identity = key.split(':', 1)
            if kind == 'builtin':
                reader = Enum.ToObject(DB.BuiltInParameter, int(identity))
            elif kind == 'guid':
                reader = Guid(identity)
            elif kind == 'parameter':
                pe = doc.GetElement(make_id(identity))
                reader = pe.GetDefinition() if isinstance(pe, DB.ParameterElement) else None
            else:
                raise ValueError('Unknown parameter key: {0}'.format(key))
            readers[key] = (reader, None)
        except Exception as ex:
            readers[key] = (None, ex)
    return readers


def _is_yesno(param):
    """Follow sheet_data.is_yesno: spec identity, never the display name."""
    from Autodesk.Revit import DB
    definition = param.Definition
    if hasattr(definition, 'GetDataType') and hasattr(DB, 'SpecTypeId'):
        boolean = getattr(DB.SpecTypeId, 'Boolean', None)
        if boolean is not None and hasattr(boolean, 'YesNo'):
            return definition.GetDataType() == boolean.YesNo
    legacy = getattr(DB, 'ParameterType', None)
    return bool(legacy is not None and hasattr(definition, 'ParameterType')
                and definition.ParameterType == legacy.YesNo)


def _editability(doc, param, linked=False):
    # Linked rows always stay read-only, including a future linked type cell.
    if linked:
        return False, u'Linked element'
    if hasattr(param, 'GetAssociatedGlobalParameter'):
        try:
            associated_id = param.GetAssociatedGlobalParameter()
        except Exception:
            associated_id = None
        if associated_id is not None and id_int(associated_id) not in (None, -1):
            name = _name(doc.GetElement(associated_id)) or _id_text(associated_id)
            return False, u'Driven by global parameter {0}'.format(name)
    if param.IsReadOnly:
        return False, u'Read-only in Revit'
    return True, u''


def _cell(doc, param, linked=False):
    storage = str(param.StorageType)
    has_value = bool(param.HasValue)
    raw, display = None, u''
    if storage == 'String':
        raw = _text(param.AsString())
        display = raw
    else:
        if storage == 'Double':
            raw = float(param.AsDouble())
            display = _text(param.AsValueString())
            if has_value and not display:
                from Autodesk.Revit import DB
                actual_spec = param.Definition.GetDataType()
                if actual_spec == getattr(DB.SpecTypeId, 'Number', None):
                    # Number parameters may omit AsValueString; ask Revit to
                    # format the unitless value with the document's locale.
                    display = _text(DB.UnitFormatUtils.Format(doc.GetUnits(), actual_spec, raw, True))
        elif storage == 'Integer':
            raw = int(param.AsInteger())
            display = _text(param.AsValueString())
            if _is_yesno(param):
                if display in (u'', u'0', u'1'):
                    display = u'Yes' if raw else u'No'
            elif not display:
                display = _text(raw)
        elif storage == 'ElementId':
            eid = param.AsElementId()
            raw = _id_text(eid)
            display = _text(param.AsValueString())
            if not display and id_int(eid) not in (None, -1):
                display = _name(doc.GetElement(eid))
    editable, reason = _editability(doc, param, linked)
    return {'display': display, 'raw': raw, 'has_value': has_value,
            'storage': storage, 'editable': editable, 'reason': reason,
            'can_clear': can_clear(doc, param)}


def can_clear(doc, param):
    """Only the documented shared, hide-when-no-value ClearValue case."""
    if not param.IsShared or not hasattr(param, 'ClearValue'):
        return False
    pe = doc.GetElement(param.Id)
    return bool(pe is not None and hasattr(pe, 'ShouldHideWhenNoValue')
                and pe.ShouldHideWhenNoValue())


def resolve_parameter(doc, source, spec):
    reader, error = _parameter_readers(doc, [spec])[spec['key']]
    if error:
        raise error
    return source.get_Parameter(reader) if reader is not None else None


def type_catalogue(doc, sort_keys=None):
    """All type labels make suffixes stable across filtered loads and Apply."""
    from Autodesk.Revit import DB
    return logic.type_choices([(_text(typ.FamilyName), _name(typ), _id_text(typ.Id))
                               for typ in DB.FilteredElementCollector(doc).WhereElementIsElementType()], sort_keys)


def type_cell(doc, element, catalogue, names, by_id=None, sort_keys=None, choices_cache=None):
    """Detached per-element selector. Ownership is an early warning only."""
    from Autodesk.Revit import DB
    is_type = isinstance(element, DB.ElementType)
    tid = element.Id if is_type else element.GetTypeId()
    valid, valid_numbers, reason = [], [], u''
    if not is_type:
        try:
            valid_numbers = [id_int(eid) for eid in element.GetValidTypes()]
            valid = [unicode(cid) if cid is not None else u'' for cid in valid_numbers]
        except Exception as ex:
            reason = u'Cannot read valid types: {0}'.format(ex)
    if getattr(doc, 'IsLinked', False):
        reason = u'Linked element'
    elif is_type:
        reason = u'Types-mode row cannot change type'
    elif id_int(getattr(element, 'GroupId', None)) not in (None, -1):
        reason = u'Group member cannot change type'
    elif getattr(doc, 'IsWorkshared', False) and DB.WorksharingUtils.GetCheckoutStatus(doc, element.Id) == DB.CheckoutStatus.OwnedByOtherUser:
        reason = u'Owned by another user'
    elif not valid and not reason:
        reason = u'No valid types for this element'
    raw = _id_text(tid)
    by_id = by_id if by_id is not None else dict((cid, name) for name, cid in catalogue)
    label = by_id.get(raw, u'')
    # Sort Python integers rather than reparsing/lexically sorting every label.
    # Keep the original API order (and any duplicates) in valid_type_ids.
    cache_key = (_id_text(element.Category.Id) if element.Category is not None else u'',
                 None in valid_numbers, tuple(sorted(set(cid for cid in valid_numbers if cid is not None))))
    choices = choices_cache.get(cache_key) if choices_cache is not None else None
    if choices is None:
        choices = [(by_id[cid], cid) for cid in set(valid) if cid in by_id]
        choices.sort(key=lambda item: sort_keys[item[0]] if sort_keys is not None else
                     (logic._natural_key(item[0]), item[0]))
        if choices_cache is not None:
            choices_cache[cache_key] = choices
    return dict(raw=raw, display=label, has_value=id_int(tid) not in (None, -1),
                storage='ElementId', editable=not bool(reason), reason=reason, can_clear=False,
                valid_type_ids=valid, choices=choices,
                catalogue=catalogue, type_names=names)


def element_id_choices(doc, rows, specs):
    """Per-column names/ids; negative choices are ONLY ones actually observed.

    Revit has no universal parameter-valid-values API. Known reference kinds
    offer dropdowns. Other columns use document-name matching as candidates;
    Set and read-back remain the authority on per-element restrictions.
    """
    from Autodesk.Revit import DB
    reference_groups = (
        ('Level', ('FAMILY_LEVEL_PARAM', 'INSTANCE_REFERENCE_LEVEL_PARAM',
                   'WALL_BASE_CONSTRAINT', 'WALL_HEIGHT_TYPE', 'ROOM_LEVEL_ID',
                   'SCHEDULE_LEVEL_PARAM', 'ROOF_BASE_LEVEL_PARAM',
                   'FAMILY_BASE_LEVEL_PARAM', 'FAMILY_TOP_LEVEL_PARAM')),
        ('Phase', ('PHASE_CREATED', 'PHASE_DEMOLISHED', 'ROOM_PHASE', 'ROOM_PHASE_ID')),
        ('Material', ('MATERIAL_ID_PARAM', 'STRUCTURAL_MATERIAL_PARAM')))
    by_key = {}
    for class_name, names in reference_groups:
        for name in names:
            builtin = getattr(DB.BuiltInParameter, name, None)
            if builtin is not None:
                by_key['builtin:' + _text(int(builtin))] = class_name
    cache, choices, dropdowns = {}, {}, []
    for spec in specs:
        if logic.column_id(spec) == logic.TYPE_COLUMN:
            dropdowns.append(logic.TYPE_COLUMN)
            continue
        if spec['storage'] != 'ElementId':
            continue
        column = spec['key'] + '|' + spec['owner']
        class_name = by_key.get(spec['key'])
        cls = getattr(DB, class_name, None) if class_name else None
        if cls is not None:
            cache_key = class_name
            dropdowns.append(column)
        else:
            cache_key = 'names'
        if cls is None and rows and not any(
                (row.get('cells', {}).get(column) or {}).get('editable') for row in rows):
            # Read-only everywhere (e.g. a host reference): no model-wide name list.
            cache_key = 'none'
            cache.setdefault(cache_key, [])
        if cache_key not in cache:
            if cls is None:
                # Unknown target class: name-match across types and instances. Revit
                # refuses to iterate a collector with no filter (seen live on a door
                # schedule), so the two complementary Where* filters are required.
                cache[cache_key] = [(_name(element), _id_text(element.Id))
                                    for where in ('WhereElementIsElementType', 'WhereElementIsNotElementType')
                                    for element in getattr(DB.FilteredElementCollector(doc), where)()
                                    if _name(element)]
            else:
                cache[cache_key] = [(_name(element), _id_text(element.Id))
                                    for element in DB.FilteredElementCollector(doc).OfClass(cls)
                                    if _name(element)]
        candidates = set(cache[cache_key])
        for row in rows:
            cell = row.get('cells', {}).get(column)
            raw = cell.get('raw') if cell else None
            if raw in (None, u'', '') or not cell.get('display'):
                continue  # unset ElementId parameter reads as ''
            try:
                negative = int(raw) < 0
            except (TypeError, ValueError):
                continue
            if negative:
                candidates.add((cell['display'], cell['raw']))
        choices[column] = sorted(candidates)
    return choices, dropdowns


def read_rows(doc, element_ids, specs, rows_mode, progress=None):
    """Detached rows with typed cells; an unreadable element becomes an error row."""
    from Autodesk.Revit import DB
    start = time.time()
    try:
        _check_mode(rows_mode)
        element_ids, specs = list(element_ids), list(specs)
        readers = _parameter_readers(doc, specs)
        has_type_column = any(logic.column_id(s) == logic.TYPE_COLUMN for s in specs)
        type_sort_keys, type_choices_cache = {}, {}
        catalogue, type_names = type_catalogue(doc, type_sort_keys) if has_type_column else ([], [])
        type_labels = dict((cid, name) for name, cid in catalogue)
        rows, total = [], len(element_ids)
        for index, eid in enumerate(element_ids):
            row = {'unique_id': u'', 'element_id': u'', 'category': u'',
                   'source': u'This model',
                   'category_id': u'', 'family': u'', 'type': u'', 'type_id': u'',
                   'type_unique_id': u'',
                   'has_geometry': False, 'is_type': rows_mode == 'types', 'cells': {}}
            try:
                row['element_id'] = _text(eid) if isinstance(eid, (str, unicode)) else _id_text(eid)
                element = _get_element(doc, eid)
                if element is None:
                    raise ValueError('Element is no longer available')
                row['unique_id'] = _text(element.UniqueId)
                row['is_type'] = isinstance(element, DB.ElementType)
                category = element.Category
                if category is not None:
                    row['category'], row['category_id'] = _text(category.Name), _id_text(category.Id)
                typ = element if row['is_type'] else _type(doc, element)
                if typ is not None:
                    row['family'], row['type'] = _text(typ.FamilyName), _name(typ)
                    row['type_id'] = _id_text(typ.Id)
                    row['type_unique_id'] = _text(typ.UniqueId)
                row['has_geometry'] = (not row['is_type']
                                       and element.get_BoundingBox(None) is not None)
                # P6 can reuse this hook when it supplies elements from a link.
                linked = bool(getattr(doc, 'IsLinked', False))
                cells = {}
                for spec in specs:
                    if logic.column_id(spec) == logic.TYPE_COLUMN:
                        cells[logic.TYPE_COLUMN] = type_cell(doc, element, catalogue, type_names, type_labels,
                                                            type_sort_keys, type_choices_cache)
                        continue
                    owner = spec['owner']
                    if row['is_type'] and owner != 'type':
                        continue
                    source = typ if owner == 'type' else element
                    if source is None:
                        continue
                    reader, error = readers[spec['key']]
                    if error is not None:
                        # A column whose parameter no longer resolves (e.g. a stale
                        # profile) stays absent on every row instead of failing rows.
                        continue
                    param = source.get_Parameter(reader) if reader is not None else None
                    if param is not None:
                        cells[u'{0}|{1}'.format(spec['key'], owner)] = _cell(doc, param, linked)
                row['cells'] = cells
            except Exception as ex:
                row['cells'] = {}
                row['error'] = _text(ex)
            rows.append(row)
            if progress is not None and (index + 1) % 500 == 0:
                progress(index + 1, total)
        return rows
    finally:
        last_timings['read_rows'] = time.time() - start


def view_info(doc, view):
    """Detached visibility capabilities of the supplied active view."""
    from Autodesk.Revit import DB
    start = time.time()
    try:
        can_temp_vis = False
        if view is not None and hasattr(view, 'CanUseTemporaryVisibilityModes'):
            try:
                can_temp_vis = bool(view.CanUseTemporaryVisibilityModes())
            except Exception:
                # Some view kinds expose the method but reject the operation.
                can_temp_vis = False
        return {'is_3d': isinstance(view, DB.View3D),
                'is_template': bool(view.IsTemplate) if view is not None else False,
                'can_temp_vis': can_temp_vis, 'name': _name(view)}
    finally:
        last_timings['view_info'] = time.time() - start
