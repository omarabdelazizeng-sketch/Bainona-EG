# -*- coding: utf-8 -*-
"""P5 regular schedule element snapshots. Revit calls only on the API thread.

No table cells, formula evaluation, row sorting/grouping or linked-document
traversal. Field descriptors and column decisions are pure detached records.
"""
from bainona import data_link_collect as collect
from bainona import data_link_logic as logic
from bainona.ids import id_int

try:
    unicode
except NameError:
    unicode = str

NOTE = (u'Element view: grouping, sorting and totals are not reproduced. '
        u'Hidden fields are included. Linked rows are read-only.')
# Type / family reference fields change an element's type. That must go through the
# Family : Type column (type changes are applied first); never a raw ElementId write.
TYPE_REFERENCE_PARAMS = ('ELEM_TYPE_PARAM', 'SYMBOL_ID_PARAM', 'ELEM_FAMILY_AND_TYPE_PARAM',
                         'ELEM_FAMILY_PARAM')
TYPE_REFERENCE_REASON = u'Change the type in the Family : Type column'
EXCLUDED_CATEGORIES = ('OST_Sheets', 'OST_Views', 'OST_GenericAnnotation',
                       'OST_Revisions', 'OST_KeynoteTags', 'OST_RvtLinks')


def unavailable(facts):
    """Pure eligibility table; do not infer schedule kinds from display names."""
    for key, label in (('template', 'Template'), ('key', 'Key schedule'),
                       ('material', 'Material takeoff'), ('revision', 'Revision schedule'),
                       ('keynote', 'Keynote schedule'), ('note_block', 'Note block'),
                       ('excluded_category', 'Unavailable category'),
                       ('linked_only', 'Linked rows only')):
        if facts.get(key):
            return label
    return u''


def classify_field(field_type, combined=False, calculated=False):
    """Only direct Instance/ElementType fields can be editable, fail closed."""
    kind = ('CombinedParameter' if combined else 'Formula'
            if calculated and field_type in ('Instance', 'ElementType') else field_type)
    return (kind, u'' if kind in ('Instance', 'ElementType')
            else u'Schedule-only field ({0})'.format(kind))


def map_columns(fields, available, schedule_uid):
    """Definition order, including hidden fields; keys never come from names.

    Revit reports shared TYPE fields as Instance too. Actual parameter owners
    decide that case. An ambiguous/missing owner stays read-only. Synthetic
    read-only keys keep two fields pointing at the same parameter independent.
    """
    result, used = [], set()
    for index, field in enumerate(fields):
        kind, reason = classify_field(field['field_type'], field.get('combined', False),
                                      field.get('calculated', False))
        if field.get('type_reference'):
            reason = TYPE_REFERENCE_REASON
        candidates = [s for s in available if s['key'] == field.get('parameter_key')]
        owner = 'type' if kind == 'ElementType' else 'instance'
        if kind == 'Instance' and field.get('parameter_key', '').startswith('guid:'):
            owners = set(s['owner'] for s in candidates)
            if len(owners) == 1:
                owner = next(iter(owners))
            elif len(owners) > 1:
                reason = u'Schedule-only field (Instance)'
        source = next((s for s in candidates if s['owner'] == owner), None)
        # Non-direct fields may display a parameter ONLY if it exists directly
        # on this element/type. Never walk Room, Material, ProjectInfo or links.
        if reason and source is None and len(candidates) == 1:
            source = candidates[0]
        if not reason and source is not None:
            spec = dict(source)
        else:
            reason = reason or u'Schedule-only field ({0})'.format(kind)
            spec = dict(key=u'schedule:{0}:{1}'.format(schedule_uid, index), owner='instance',
                        storage='String', data_type='', schedule_readonly=reason)
            if source is not None:
                spec['schedule_source'] = dict(source)
        spec.update(name=field.get('heading') or field.get('name') or u'Field {0}'.format(index + 1),
                    schedule_heading=True, schedule_index=index, schedule_field_type=kind,
                    schedule_hidden=bool(field.get('hidden')))
        # Revit normally disallows adding the same schedulable field twice.
        # Keep duplicate presentations, if supplied, without duplicate write keys.
        col = logic.column_id(spec)
        if col in used:
            spec = dict(spec, key=u'schedule:{0}:{1}'.format(schedule_uid, index), owner='instance',
                        schedule_source=dict(source) if source else None,
                        schedule_readonly=u'Schedule-only field ({0})'.format(kind))
        used.add(logic.column_id(spec))
        result.append(spec)
    return result


def _category_ids():
    from Autodesk.Revit import DB
    return set(int(getattr(DB.BuiltInCategory, name)) for name in EXCLUDED_CATEGORIES
               if hasattr(DB.BuiltInCategory, name))


def _facts(schedule):
    definition = schedule.Definition
    return dict(template=schedule.IsTemplate, key=definition.IsKeySchedule,
                material=definition.IsMaterialTakeoff,
                revision=bool(getattr(schedule, 'IsTitleblockRevisionSchedule', False)),
                keynote=bool(getattr(schedule, 'IsInternalKeynoteSchedule', False)),
                note_block=id_int(definition.FamilyId) not in (None, -1),
                excluded_category=id_int(definition.CategoryId) in _category_ids())


def element_ids(doc, schedule):
    from Autodesk.Revit import DB
    return [e.Id for e in DB.FilteredElementCollector(doc, schedule.Id).WhereElementIsNotElementType()]


def _linked_only(doc, schedule):
    from Autodesk.Revit import DB
    if not schedule.Definition.IncludeLinkedFiles:
        return False
    # The host collector cannot expose linked elements. An empty host result or
    # link-instance proxies must not advertise an editable linked schedule.
    return not any(not isinstance(e, DB.RevitLinkInstance) for e in
                   DB.FilteredElementCollector(doc, schedule.Id).WhereElementIsNotElementType())


def catalogue(doc):
    from Autodesk.Revit import DB
    result, warnings = [], []
    for schedule in DB.FilteredElementCollector(doc).OfClass(DB.ViewSchedule):
        try:
            if unavailable(_facts(schedule)) or _linked_only(doc, schedule):
                continue
            result.append(info(doc, schedule))
        except Exception as ex:
            warnings.append(u'{0}: {1}'.format(collect._name(schedule), ex))
    return sorted(result, key=lambda s: (logic._natural_key(s['name']), s['unique_id'])), warnings


def info(doc, schedule):
    from Autodesk.Revit import DB
    cid = schedule.Definition.CategoryId
    category = DB.Category.GetCategory(doc, cid) if id_int(cid) != -1 else None
    return dict(unique_id=unicode(schedule.UniqueId), name=collect._name(schedule),
                category=unicode(category.Name) if category else u'Multiple categories')


def resolve(doc, uid):
    from Autodesk.Revit import DB
    schedule = doc.GetElement(uid)
    if not isinstance(schedule, DB.ViewSchedule) or unavailable(_facts(schedule)) or _linked_only(doc, schedule):
        raise ValueError('Schedule is unavailable or no longer exists; choose a regular schedule')
    return schedule


def _parameter_key(doc, pid):
    from Autodesk.Revit import DB
    value = id_int(pid)
    if value in (None, -1):
        return u''
    if value < 0:
        return u'builtin:' + unicode(value)
    element = doc.GetElement(pid)
    if isinstance(element, DB.SharedParameterElement):
        return u'guid:' + unicode(element.GuidValue).lower()
    if isinstance(element, DB.ParameterElement):
        return u'parameter:' + unicode(value)
    return u''


def specs(doc, schedule, ids):
    fields = []
    definition = schedule.Definition
    for fid in definition.GetFieldOrder():
        field = definition.GetField(fid)
        fields.append(dict(field_type=unicode(field.FieldType), name=field.GetName(),
                           heading=field.ColumnHeading, hidden=field.IsHidden,
                           combined=bool(getattr(field, 'IsCombinedParameterField', False)),
                           calculated=bool(getattr(field, 'IsCalculatedField', False)),
                           parameter_key=_parameter_key(doc, field.ParameterId)))
    from Autodesk.Revit import DB
    type_keys = set(u'builtin:' + unicode(int(getattr(DB.BuiltInParameter, n)))
                    for n in TYPE_REFERENCE_PARAMS if hasattr(DB.BuiltInParameter, n))
    for field in fields:
        if field['parameter_key'] in type_keys:
            field['type_reference'] = True
    return logic.with_type_spec(map_columns(fields, collect.discover_parameters(doc, ids, 'instances'),
                                            unicode(schedule.UniqueId)))


def read_rows(doc, ids, columns):
    """Reuse typed collector; decorate schedule-only cells without computing."""
    from Autodesk.Revit import DB
    direct = [s for s in columns if not s.get('schedule_readonly')]
    rows = collect.read_rows(doc, ids, direct, 'instances')
    link_category = int(DB.BuiltInCategory.OST_RvtLinks)
    for row in rows:
        if row.get('error'):
            continue
        element = doc.GetElement(row['unique_id'])
        for spec in columns:
            reason = spec.get('schedule_readonly')
            if not reason:
                continue
            source = spec.get('schedule_source')
            param = None
            if source:
                owner = collect._type(doc, element) if source['owner'] == 'type' else element
                if owner is not None:
                    param = collect.resolve_parameter(doc, owner, source)
            cell = collect._cell(doc, param) if param is not None else dict(
                raw=None, display=u'\u2014', has_value=False, storage='String', can_clear=False)
            cell.update(editable=False, reason=reason)
            row['cells'][logic.column_id(spec)] = cell
        if row['category_id'] == unicode(link_category):
            for cell in row['cells'].values():
                cell.update(editable=False, reason=u'Linked element')
    return rows
