# -*- coding: utf-8 -*-
"""Revit adapter. Collectors are read-only; execute() runs AFTER ShowDialog.

See API_MEMBERS.md for the verified API surface and version boundaries.
"""
import math

import clr
from System import Double
from Autodesk.Revit import DB

from bainona.ids import id_int, make_id
from bainona.transactions import commit, assimilate, safe_rollback, CommitFailed, TransactionStatus
from bainona.view_manager_tabs_logic import (
    PLANES, name_error, unique_name, scale_value, transfer_plan, validate_range, ranges_equal,
)
from vm_constants import DETAIL_LEVEL_MAP, DISCIPLINE_MAP
from vm_constants import DETAIL_LEVEL_MAP_INV, DISCIPLINE_MAP_INV

PLANE_ENUMS = (DB.PlanViewPlane.TopClipPlane, DB.PlanViewPlane.CutPlane,
               DB.PlanViewPlane.BottomClipPlane, DB.PlanViewPlane.ViewDepthPlane)
TEMPLATE_FIELDS = ('Name', 'Scale', 'Detail', 'Discipline')


def all_views(doc):
    return list(DB.FilteredElementCollector(doc).OfClass(DB.View))


def editable(doc, element):
    if element is None:
        raise ValueError('Element no longer exists.')
    if doc.IsReadOnly:
        raise ValueError('Document is read-only.')
    if doc.IsWorkshared and DB.WorksharingUtils.GetCheckoutStatus(
            doc, element.Id) == DB.CheckoutStatus.OwnedByOtherUser:
        raise ValueError('Element is owned by another user.')


def _property(view, name, default=''):
    try:
        return getattr(view, name)
    except Exception:
        return default  # a view type may have no scale/discipline/detail level


def _writable(view, builtin):
    parameter = view.get_Parameter(getattr(DB.BuiltInParameter, builtin))
    return parameter is not None and not parameter.IsReadOnly


def looks_up(view):
    if str(view.ViewType) == 'CeilingPlan':
        return True
    direction = _property(view, 'ViewDirection', None)
    # ViewDirection points towards the viewer, opposite to the viewing ray.
    return direction is not None and direction.Z < 0


def template_rows(doc, views=None):
    views = all_views(doc) if views is None else views
    users = {}
    for view in views:
        if not view.IsTemplate:
            users.setdefault(id_int(view.ViewTemplateId), []).append(id_int(view.Id))
    rows = []
    for view in views:
        if not view.IsTemplate:
            continue
        rows.append({
            'Id': id_int(view.Id), 'Name': view.Name, 'Type': str(view.ViewType),
            'Scale': str(_property(view, 'Scale')),
            'Detail': DETAIL_LEVEL_MAP.get(_property(view, 'DetailLevel'), ''),
            'Discipline': DISCIPLINE_MAP.get(_property(view, 'Discipline'), ''),
            'Users': len(users.get(id_int(view.Id), [])),
            'UserIds': users.get(id_int(view.Id), []),
            'CanScale': _writable(view, 'VIEW_SCALE'),
            'CanDetail': _writable(view, 'VIEW_DETAIL_LEVEL'),
            'CanDiscipline': _writable(view, 'VIEW_DISCIPLINE'),
            'Checked': False, '_IsDirty': False, 'Delete': False,
            'RemoveUsers': False, 'SourceId': 0, 'Error': '',
        })
    return sorted(rows, key=lambda r: r['Name'].lower())


def length_units(doc, millimetres=True):
    # GetUnits returns a detached copy. Never call Document.SetUnits.
    units = doc.GetUnits()
    if millimetres:
        options = DB.FormatOptions(DB.UnitTypeId.Millimeters)
        options.Accuracy = 0.001
        units.SetFormatOptions(DB.SpecTypeId.Length, options)
    return units


def format_length(units, value):
    return DB.UnitFormatUtils.Format(units, DB.SpecTypeId.Length, value, True)


def parse_length(units, text):
    value = clr.Reference[Double]()
    if not DB.UnitFormatUtils.TryParse(units, DB.SpecTypeId.Length, text, value):
        raise ValueError('Invalid length: {0}'.format(text))
    number = float(value.Value)
    if math.isnan(number) or math.isinf(number):
        raise ValueError('Length must be finite.')
    return number


def level_data(doc):
    levels = sorted(DB.FilteredElementCollector(doc).OfClass(DB.Level), key=lambda l: l.ProjectElevation)
    # Identity in the caption also handles duplicate visible names.
    mapping = dict((u'{0} [{1}]'.format(l.Name, id_int(l.Id)),
                    (id_int(l.Id), l.ProjectElevation)) for l in levels)
    return mapping


def special_levels():
    return {'Current': DB.PlanViewRange.Current, 'Level above': DB.PlanViewRange.LevelAbove,
            'Level below': DB.PlanViewRange.LevelBelow, 'Unlimited': DB.PlanViewRange.Unlimited}


def range_controlled(doc, view):
    if view.IsTemplate or id_int(view.ViewTemplateId) == -1:
        return ''
    template = doc.GetElement(view.ViewTemplateId)
    parameter = view.get_Parameter(DB.BuiltInParameter.PLAN_VIEW_RANGE)
    if template and parameter:
        controlled = set(id_int(i) for i in template.GetTemplateParameterIds())
        excluded = set(id_int(i) for i in template.GetNonControlledTemplateParameterIds())
        if id_int(parameter.Id) in controlled - excluded:
            return u'controlled by {0}'.format(template.Name)
    return ''


def read_range(view):
    value = view.GetViewRange()
    try:
        return dict((name, (id_int(value.GetLevelId(plane)), value.GetOffset(plane)))
                    for name, plane in zip(PLANES, PLANE_ENUMS))
    finally:
        value.Dispose()


def range_summary(doc, values):
    units = length_units(doc)
    return '; '.join('{0} [level {1}] + {2}'.format(p, values[p][0], format_length(units, values[p][1])) for p in PLANES)


def range_rows(doc, units, levels, views=None):
    rows = []
    names = dict((val[0], label) for label, val in levels.items())
    names.update(dict((id_int(eid), label) for label, eid in special_levels().items()))
    for view in (all_views(doc) if views is None else views):
        if not isinstance(view, DB.ViewPlan):
            continue
        row = {'Id': id_int(view.Id), 'Name': view.Name, 'Type': str(view.ViewType),
               'Kind': 'Template' if view.IsTemplate else 'View',
               'Checked': False, '_IsDirty': False, 'Error': '',
               'Controlled': range_controlled(doc, view)}
        row['Upward'] = looks_up(view)
        level = view.GenLevel
        row['Current'] = level.ProjectElevation if level else None
        row['OriginalRange'] = {}
        try:
            values = read_range(view)
            row['OriginalRange'] = values
            for plane in PLANES:
                eid, offset = values[plane]
                row[plane + 'Level'] = names.get(eid, 'Unknown level [{0}]'.format(eid))
                row[plane + 'Offset'] = format_length(units, offset)
        except Exception as ex:
            row['Controlled'] = 'Unavailable: {0}'.format(ex)
            for plane in PLANES:
                row[plane + 'Level'], row[plane + 'Offset'] = '', ''
        rows.append(row)
    return sorted(rows, key=lambda r: (r['Kind'], r['Name'].lower()))


def parse_range(row, units, levels):
    parsed, errors = {}, []
    for plane in PLANES:
        try:
            original = row.get('OriginalRange', {}).get(plane)
            text = row[plane + 'Offset']
            # Preserve internal precision of untouched cells; display rounding
            # must never change an offset the user did not edit.
            offset = original[1] if original and text == format_length(units, original[1]) else parse_length(units, text)
            parsed[plane] = (row[plane + 'Level'], offset)
        except ValueError as ex:
            errors.append('{0}: {1}'.format(plane, ex))
    if not errors:
        current = row['Current']
        # Template Current is a relative datum. Adjacent levels remain unresolved.
        if current is None and row['Kind'] == 'Template' and all(
                pair[0] in ('Current', 'Unlimited') for pair in parsed.values()):
            current = 0.0
        errors = validate_range(parsed, dict((k, v[1]) for k, v in levels.items()),
                                current, row.get('Upward', row['Type'] == 'CeilingPlan'))
    if errors:
        return None, '; '.join(errors)
    special = special_levels()
    return dict((plane, (id_int(special[level]) if level in special else levels[level][0], offset))
                for plane, (level, offset) in parsed.items()), ''


def _categories(doc):
    result = []
    seen = set()

    def walk(category):
        if id_int(category.Id) in seen:
            return
        seen.add(id_int(category.Id))
        if category.CategoryType in (DB.CategoryType.Model, DB.CategoryType.Annotation):
            result.append(category.Id)
        for child in category.SubCategories:
            walk(child)

    for category in doc.Settings.Categories:
        walk(category)
    return result


def range_errors(view, values):
    """Validate a detached PlanViewRange; setters here do not edit the view."""
    value = view.GetViewRange()
    try:
        for name, plane in zip(PLANES, PLANE_ENUMS):
            eid, offset = values[name]
            value.SetLevelId(plane, make_id(eid))
            value.SetOffset(plane, offset)
        return [str(error) for error in view.CheckPlanViewRangeValidity(value)]
    finally:
        value.Dispose()


def _link_ids(doc):
    return [element.Id for cls in (DB.RevitLinkType, DB.RevitLinkInstance)
            for element in DB.FilteredElementCollector(doc).OfClass(cls)]


def transfer_snapshot(doc, view):
    """Read real capabilities rather than enabling version-sensitive setters blindly."""
    graphics = view.AreGraphicsOverridesAllowed()
    result = {'id': id_int(view.Id), 'type': str(view.ViewType), 'name': view.Name,
              'filters': [], 'categories_count': 0, 'links_count': 0,
              'can_categories': graphics, 'can_filters': graphics,
              'can_links': graphics and all(hasattr(view, m) for m in ('GetLinkOverrides', 'SetLinkOverrides', 'RemoveLinkOverrides')),
              'can_range': isinstance(view, DB.ViewPlan),
              'can_scale': _writable(view, 'VIEW_SCALE'),
              'can_detail': _writable(view, 'VIEW_DETAIL_LEVEL'),
              'can_style': graphics,
              'detail': str(_property(view, 'DetailLevel')), 'scale': _property(view, 'Scale'),
              'style': str(_property(view, 'DisplayStyle')), 'range': 'source plan range',
              'links_reason': ''}
    result['range_reason'] = 'View range requires a supported plan template.'
    if result['can_range']:
        try:
            result['range'] = range_summary(doc, read_range(view))
            result['range_reason'] = ''
        except Exception as ex:
            result['can_range'] = False
            result['range_reason'] = str(ex)
    if graphics:
        # GetFilters supplies membership; GetOrderedFilters preserves priority.
        result['filters'] = [id_int(i) for i in view.GetFilters()]
        if hasattr(view, 'GetOrderedFilters'):
            result['filters'] = [id_int(i) for i in view.GetOrderedFilters()]
        for eid in _categories(doc):
            if view.CanCategoryBeHidden(eid) or view.IsCategoryOverridable(eid):
                result['categories_count'] += 1
    if result['can_links']:
        try:
            for eid in _link_ids(doc):
                settings = view.GetLinkOverrides(eid)
                result['links_count'] += 1
                if settings is not None:
                    try:
                        if int(doc.Application.VersionNumber) < 2025 and str(settings.LinkVisibilityType) == 'Custom':
                            raise ValueError('Custom link display needs Revit 2025 or newer.')
                    finally:
                        settings.Dispose()
        except Exception as ex:
            result['can_links'] = False
            result['links_reason'] = str(ex)
    else:
        result['links_reason'] = 'Linked-model display is unavailable for this view type or Revit version.'
    return result


def _set_range(view, values):
    value = view.GetViewRange()
    try:
        for name, plane in zip(PLANES, PLANE_ENUMS):
            eid, offset = values[name]
            value.SetLevelId(plane, make_id(eid))
            value.SetOffset(plane, offset)
        errors = list(view.CheckPlanViewRangeValidity(value))
        if errors:
            raise ValueError('Revit range validation: {0}'.format(', '.join(str(e) for e in errors)))
        view.SetViewRange(value)
    finally:
        value.Dispose()
    actual = read_range(view)
    if not ranges_equal(actual, values):
        raise ValueError('View range read-back did not match requested values.')


def _transfer(doc, source, target, options, mode):
    source_info, target_info = transfer_snapshot(doc, source), transfer_snapshot(doc, target)
    plan = transfer_plan(source_info, target_info, options, mode)
    if plan['errors']:
        raise ValueError('; '.join(plan['errors']))
    if options.get('categories'):
        for eid in _categories(doc):
            if source.IsCategoryOverridable(eid):
                if not target.IsCategoryOverridable(eid):
                    raise ValueError('Target cannot override category {0}.'.format(id_int(eid)))
                settings = source.GetCategoryOverrides(eid)
                try:
                    target.SetCategoryOverrides(eid, settings)
                finally:
                    settings.Dispose()
            if source.CanCategoryBeHidden(eid):
                if not target.CanCategoryBeHidden(eid):
                    raise ValueError('Target cannot hide category {0}.'.format(id_int(eid)))
                target.SetCategoryHidden(eid, source.GetCategoryHidden(eid))
        target.AreModelCategoriesHidden = source.AreModelCategoriesHidden
        target.AreAnnotationCategoriesHidden = source.AreAnnotationCategoriesHidden
    if options.get('filters'):
        filters = plan['operations']['filters']
        for eid in filters['remove']:
            target.RemoveFilter(make_id(eid))
        for eid in filters['add']:
            target.AddFilter(make_id(eid))
        for eid in filters['copy']:
            element_id = make_id(eid)
            settings = source.GetFilterOverrides(element_id)
            try:
                target.SetFilterOverrides(element_id, settings)
            finally:
                if hasattr(settings, 'Dispose'):
                    settings.Dispose()
            target.SetFilterVisibility(element_id, source.GetFilterVisibility(element_id))
            if hasattr(source, 'GetIsFilterEnabled') and hasattr(target, 'SetIsFilterEnabled'):
                target.SetIsFilterEnabled(element_id, source.GetIsFilterEnabled(element_id))
    if options.get('links'):
        for eid in _link_ids(doc):
            settings = source.GetLinkOverrides(eid)
            if settings is None:
                target.RemoveLinkOverrides(eid)
            else:
                try:
                    target.SetLinkOverrides(eid, settings)
                finally:
                    settings.Dispose()
    if options.get('range'):
        _set_range(target, read_range(source))
    for key, member in (('detail', 'DetailLevel'), ('scale', 'Scale'), ('style', 'DisplayStyle')):
        if options.get(key):
            setattr(target, member, getattr(source, member))
            if getattr(target, member) != getattr(source, member):
                raise ValueError('{0} read-back mismatch.'.format(key))
    return '; '.join(plan['preview'])


def _templates(doc, payload):
    rows = payload['rows']
    live = all_views(doc)
    names = dict((id_int(v.Id), v.Name) for v in live)
    users = {}
    for v in live:
        if not v.IsTemplate:
            users.setdefault(id_int(v.ViewTemplateId), []).append(v)
    reports = []
    # Validate the final name namespace, then move renamed templates aside so
    # swaps/chains do not fail against names that this same apply will release.
    final_names = dict(names)
    for row in rows:
        final_names.pop(row['Id'], None)
    occupied = list(final_names.values())
    for row in rows:
        if row['Delete']:
            continue
        error = name_error(row['Name'], occupied)
        if error or not DB.NamingUtils.IsValidName(row['Name']):
            raise ValueError(u'{0}: {1}'.format(row['Name'], error or 'Invalid Revit name.'))
        occupied.append(row['Name'])
    for row in rows:
        if row['Id'] > 0 and (row['Delete'] or row['Name'] != names.get(row['Id'])):
            view = doc.GetElement(make_id(row['Id']))
            editable(doc, view)
            view.Name = unique_name('Bainona temporary {0}'.format(row['Id']), occupied + list(names.values()))
            names[row['Id']] = view.Name
    # Duplicate before deleting a source template in the same staged batch.
    duplicates = {}
    for row in rows:
        if row['SourceId'] and not row['Delete']:
            source = doc.GetElement(make_id(row['SourceId']))
            editable(doc, source)
            # View.Duplicate does not support view templates. CopyElement is the
            # same-document copy API and returns dependencies as well as the copy.
            copied = DB.ElementTransformUtils.CopyElement(doc, source.Id, DB.XYZ.Zero)
            templates = [doc.GetElement(eid) for eid in copied]
            templates = [v for v in templates if isinstance(v, DB.View) and v.IsTemplate]
            if len(templates) != 1:
                raise ValueError('Template copy did not produce exactly one template.')
            duplicates[row['Id']] = templates[0]
    for row in sorted(rows, key=lambda r: bool(r['Delete'])):
        if row['Id'] < 0 and row['Delete']:
            continue
        original = payload['originals'].get(row['Id'], {})
        view = doc.GetElement(make_id(row['SourceId'] or row['Id']))
        editable(doc, view)
        if not view.IsTemplate:
            raise ValueError('Element is no longer a template.')
        if row['Delete']:
            attached = users.get(row['Id'], [])
            if attached and (not row['RemoveUsers'] or set(id_int(v.Id) for v in attached) != set(row['UserIds'])):
                raise ValueError('Associated views changed; review the delete confirmation again.')
            for user in attached:
                editable(doc, user)
                user.ViewTemplateId = DB.ElementId.InvalidElementId
            deleted = set(id_int(i) for i in doc.Delete(view.Id))
            if deleted != set([row['Id']]):
                raise ValueError('Deletion would also delete dependent elements; entire template apply cancelled.')
            names.pop(row['Id'], None)
            reports.append(u'Deleted {0}; removed from {1} views'.format(row['Name'], len(attached)))
            continue
        error = name_error(row['Name'], [n for eid, n in names.items() if eid != row['Id']])
        if error or not DB.NamingUtils.IsValidName(row['Name']):
            raise ValueError(u'{0}: {1}'.format(row['Name'], error or 'Invalid Revit name.'))
        if row['SourceId']:
            view = duplicates[row['Id']]
        if row['Name'] != original.get('Name'):
            view.Name = row['Name']
        for field, member, values in (('Scale', 'Scale', None), ('Detail', 'DetailLevel', DETAIL_LEVEL_MAP_INV),
                                      ('Discipline', 'Discipline', DISCIPLINE_MAP_INV)):
            if row['Can' + field] and row[field] != original.get(field):
                value = scale_value(row[field]) if values is None else values[row[field]]
                setattr(view, member, value)
                if getattr(view, member) != value:
                    raise ValueError('{0} read-back mismatch.'.format(field))
        if view.Name != row['Name']:
            raise ValueError('Name read-back mismatch.')
        names[id_int(view.Id)] = view.Name
        reports.append(u'Updated {0} [{1}]'.format(view.Name, id_int(view.Id)))
    return reports


def _pending(ex):
    """A Pending commit: Revit still owns the outcome, so make no further API calls."""
    return isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending


def execute(doc, action, payload, output):
    """One undo item; transfer/range failures are isolated per target transaction."""
    if action == 'templates':
        transaction = DB.Transaction(doc, 'Bainona: View Templates')
        try:
            transaction.Start()
            reports = _templates(doc, payload)
            commit(transaction)
            for report in reports:
                output.print_md(u'[OK] {0}'.format(report))
            return {'safe': True, 'applied': [int(r['Id']) for r in payload['rows']]}
        except Exception as ex:
            if _pending(ex):
                output.print_md(u'**[UNRESOLVED] Template transaction is Pending: {0}**'.format(ex))
                return {'safe': False, 'applied': []}
            safe_rollback(transaction)
            output.print_md(u'**[FAILED] No template changes committed: {0}**'.format(ex))
            return {'safe': True, 'applied': []}
    group = DB.TransactionGroup(doc, 'Bainona: {0}'.format(action))
    reports = []
    applied = []
    try:
        group.Start()
        for item in payload['targets']:
            transaction = DB.Transaction(doc, 'Bainona: {0} [{1}]'.format(action, item['Id']))
            try:
                view = doc.GetElement(make_id(item['Id']))
                editable(doc, view)
                transaction.Start()
                if action == 'transfer':
                    source = doc.GetElement(make_id(payload['source']))
                    report = _transfer(doc, source, view, payload['options'], payload['mode'])
                else:
                    if range_controlled(doc, view):
                        raise ValueError(range_controlled(doc, view))
                    _set_range(view, item['values'])
                    report = 'Range read-back verified'
                commit(transaction)
                # Read back again after Commit (including failure processing).
                if action == 'ranges':
                    actual = read_range(view)
                    if not ranges_equal(actual, item['values']):
                        raise ValueError('Post-commit read-back mismatch; inspect this view.')
                    report += ': ' + range_summary(doc, actual)
                reports.append((item['Name'], 'OK', report))
                applied.append(int(item['Id']))
            except Exception as ex:
                if _pending(ex):
                    output.print_md(u'**[UNRESOLVED] {0}: Pending; batch stopped. {1}**'.format(item['Name'], ex))
                    return {'safe': False, 'applied': []}
                status = 'FAILED'
                if transaction.GetStatus() == DB.TransactionStatus.Committed:
                    status = 'UNRESOLVED (committed)'
                safe_rollback(transaction)
                reports.append((item['Name'], status, str(ex)))
        assimilate(group)
    except Exception as ex:
        if _pending(ex):
            output.print_md(u'**[UNRESOLVED] Group Pending: {0}**'.format(ex))
            return {'safe': False, 'applied': []}
        safe_rollback(group)
        output.print_md(u'**[FAILED] Group did not commit: {0}**'.format(ex))
        return {'safe': True, 'applied': []}
    for name, status, report in reports:
        output.print_md(u'**[{0}] {1}**: {2}'.format(status, name, report))
    return {'safe': True, 'applied': applied}
