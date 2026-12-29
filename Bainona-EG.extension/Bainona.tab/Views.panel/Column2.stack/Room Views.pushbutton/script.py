# -*- coding: utf-8 -*-
"""Room Views entry point. All model writes follow the modal dialog."""
__title__ = 'Room Views'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Date = 21.11.2026

Description:
Create callouts, interior elevations and two sections per host-model room.
Linked rooms are out of scope for v1.

How-To:
1. Choose a phase, filter rooms and tick placed rooms with a non-zero area.
2. Choose a host floor plan per level for callouts and elevation markers.
3. Enable view kinds, select types/templates, offsets and naming patterns.
4. Check the naming preview and count, then click Create.
5. Review the per-room read-back report. Undo Room Views reverses the batch.
Templates can control scale, detail, phase and crop; conflicts are reported.

Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [23.11.2026] pending test -- Default callout type: a Floor Plan type named Callout/Enlarged, else the host plan's own type, else the first Floor Plan type, Detail only as a last resort, all checked valid for the host plans; labels show the family, e.g. Callout (Floor Plan); a saved choice is kept only while valid; Create is blocked when the callout type is not valid for a host plan.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
- [21.11.2026] pending test -- First build
"""
import math
import os

from pyrevit import script as pyscript
from Autodesk.Revit import DB

from bainona.ids import id_int, make_id
from bainona.transactions import commit, assimilate, safe_rollback, CommitFailed
from bainona.name_tokens import text_type
from bainona import room_views_logic as logic
from oa_utils import get_view_templates, get_all_levels
from rv_window import OA_RoomViewsWindow, Choice, RoomRow


def _name(element):
    try:
        return text_type(element.Name)
    except Exception:
        return text_type(DB.Element.Name.__get__(element))


def _phase_id(view):
    parameter = view.get_Parameter(DB.BuiltInParameter.VIEW_PHASE)
    return id_int(parameter.AsElementId()) if parameter else -1


def _room_phase_id(room):
    parameter = room.get_Parameter(DB.BuiltInParameter.ROOM_PHASE_ID)
    return id_int(parameter.AsElementId()) if parameter else -1


def _collect(doc):
    """Only host-model rooms; all DTO identities remain Python int/long."""
    phases = [Choice(id_int(p.Id), _name(p)) for p in doc.Phases]
    levels = [Choice(id_int(l.Id), _name(l)) for l in get_all_levels(doc)]
    level_names = dict((l.key, l.label) for l in levels)
    rooms = []
    for room in DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_Rooms).WhereElementIsNotElementType():
        try:
            level_id = id_int(room.LevelId)
            name_parameter = room.get_Parameter(DB.BuiltInParameter.ROOM_NAME)
            rooms.append(RoomRow({'id': id_int(room.Id), 'number': text_type(room.Number),
                                  'name': text_type(name_parameter.AsString() or '') if name_parameter else _name(room),
                                  'level': level_names.get(level_id, '<Unplaced>'), 'level_id': level_id,
                                  'area': room.Area, 'placed': room.Location is not None,
                                  'phase_id': _room_phase_id(room)}))
        except Exception as ex:
            pyscript.get_logger().warning('Room %s could not be listed: %s', id_int(room.Id), ex)
    rooms.sort(key=lambda r: (r.Level, r.Number, r.data['id']))
    plans, existing = [], []
    for view in DB.FilteredElementCollector(doc).OfClass(DB.View):
        existing.append(_name(view))
        if not view.IsTemplate and isinstance(view, DB.ViewPlan) and view.ViewType == DB.ViewType.FloorPlan and view.GenLevel:
            plans.append(Choice(id_int(view.Id), _name(view), _phase_id(view), id_int(view.GenLevel.Id),
                                type_id=id_int(view.GetTypeId())))
    plans.sort(key=lambda p: (p.label.lower(), p.key))
    types = dict((kind, []) for kind in logic.KINDS)
    callout_families = {DB.ViewFamily.FloorPlan: ('FloorPlan', 'Floor Plan'), DB.ViewFamily.Detail: ('Detail', 'Detail')}
    for typ in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType):
        family = typ.ViewFamily
        if family in callout_families:
            code, caption = callout_families[family]
            valid = set()
            for plan in plans:
                try:
                    if DB.ViewSection.IsViewFamilyTypeValidForCallout(doc, typ.Id, make_id(plan.key)):
                        valid.add(plan.key)
                except Exception:
                    pass
            types['callout'].append(Choice(id_int(typ.Id), u'{0} ({1})'.format(_name(typ), caption),
                                           family=code, valid_hosts=valid, type_name=_name(typ)))
        for kind, families in [('elevation', (DB.ViewFamily.Elevation,)), ('section', (DB.ViewFamily.Section,))]:
            if family in families:
                types[kind].append(Choice(id_int(typ.Id), _name(typ)))
    for values in types.values():
        values.sort(key=lambda c: (c.label.lower(), c.key))
    templates = [Choice(-1, '<None>')] + [Choice(id_int(eid), name) for name, eid in sorted(get_view_templates(doc).items())]
    phase_id = _phase_id(doc.ActiveView)
    return rooms, phases, levels, plans, types, templates, existing, phase_id


def _xyz(point):
    return DB.XYZ(point[0], point[1], point[2])


def _tuple(point):
    return (point.X, point.Y, point.Z)


def _room_geometry(room, doc):
    bbox = room.get_BoundingBox(None)
    if bbox is None or room.Location is None or room.Area <= 0:
        raise ValueError('Room is not placed or has zero area.')
    point = room.Location.Point
    level = doc.GetElement(room.LevelId)
    if level is None:
        raise ValueError('Room level no longer exists.')
    options = DB.SpatialElementBoundaryOptions()
    try:
        boundaries = room.GetBoundarySegments(options)
        loops = []
        for boundary in boundaries or []:
            segments = []
            for segment in boundary:
                curve = segment.GetCurve()
                segments.append([_tuple(p) for p in curve.Tessellate()])
            if segments:
                loops.append(segments)
    finally:
        options.Dispose()
    segments = [s for loop in loops for s in loop]
    points = [p for segment in segments for p in segment]
    if not points:
        points = [(x, y, bbox.Min.Z) for x in (bbox.Min.X, bbox.Max.X) for y in (bbox.Min.Y, bbox.Max.Y)]
    return {'min': _tuple(bbox.Min), 'max': _tuple(bbox.Max), 'origin': _tuple(point),
            'bottom': level.Elevation, 'top': bbox.Max.Z, 'loops': loops,
            'segments': segments, 'points': points}


def _set_phase(view, phase_id):
    parameter = view.get_Parameter(DB.BuiltInParameter.VIEW_PHASE)
    if not parameter:
        raise ValueError('Created view does not expose a phase parameter.')
    if id_int(parameter.AsElementId()) != phase_id:
        if parameter.IsReadOnly or not parameter.Set(make_id(phase_id)):
            raise ValueError('Template/host prevents setting the chosen room phase.')


def _common(doc, view, request, settings, phase_id, problems):
    config = settings[request['kind']]
    # New types may provide a default template; explicit <None> clears it.
    template_id = make_id(config['template_id'])
    if config['template_id'] != -1 and not view.IsValidViewTemplate(template_id):
        raise ValueError('Template is incompatible with {0}.'.format(request['kind']))
    view.ViewTemplateId = template_id
    _set_phase(view, phase_id)
    try:
        view.Scale = int(config['scale'])
    except Exception as ex:
        problems.append('Scale controlled/unavailable: {0}'.format(ex))
    if view.Scale != config['scale']:
        problems.append('Template scale {0} overrides requested {1}.'.format(view.Scale, config['scale']))
    if request['kind'] == 'callout':
        try:
            view.DetailLevel = getattr(DB.ViewDetailLevel, settings['detail'])
        except Exception as ex:
            problems.append('Detail level controlled/unavailable: {0}'.format(ex))
        if view.DetailLevel != getattr(DB.ViewDetailLevel, settings['detail']):
            problems.append('Template overrides requested detail level.')
    used = [_name(v) for v in DB.FilteredElementCollector(doc).OfClass(DB.View) if id_int(v.Id) != id_int(view.Id)]
    view.Name = logic.unique_name(request['requested'], used)[0]
    return {'id': id_int(view.Id), 'name': _name(view), 'template': config['template_id'],
            'scale': config['scale'], 'detail': settings['detail'] if request['kind'] == 'callout' else None}


def _polygon_area(segments):
    points = [p for segment in segments for p in segment[:-1]]
    return sum(points[i][0] * points[(i+1) % len(points)][1] -
               points[(i+1) % len(points)][0] * points[i][1] for i in range(len(points))) / 2.0


def _shaped_crop(doc, view, geo, offset, problems):
    """Polygonal crops only; arcs tessellated to lines as required by Revit."""
    manager = None
    transaction = DB.SubTransaction(doc)
    try:
        transaction.Start()
        if not hasattr(view, 'GetCropRegionShapeManager'):
            raise ValueError('This Revit view has no crop-shape API.')
        manager = view.GetCropRegionShapeManager()
        if not manager.CanHaveShape or not geo['loops']:
            raise ValueError('View disallows shaped crops or room boundary is unavailable.')
        # Crop API supports one loop: choose the largest outer outline, report holes/islands.
        outer = max(geo['loops'], key=lambda s: abs(_polygon_area(s)))
        if len(geo['loops']) > 1:
            problems.append('Room has multiple boundary loops; crop uses the largest outer outline only.')
        if any(len(s) > 2 for s in outer):
            problems.append('Curved room edges approximated by tessellated straight crop segments.')
        points = [(p[0], p[1], geo['bottom']) for segment in outer for p in segment[:-1]]
        if _polygon_area(outer) < 0:
            points.reverse()
        loop = DB.CurveLoop()
        for i, point in enumerate(points):
            following = points[(i+1) % len(points)]
            loop.Append(DB.Line.CreateBound(_xyz(point), _xyz(following)))
        if offset > 0:
            loop = DB.CurveLoop.CreateViaOffset(loop, offset / logic.MM_PER_FOOT, DB.XYZ.BasisZ)
        if not manager.IsCropRegionShapeValid(loop):
            raise ValueError('Offset boundary is invalid for a crop (small edges or self-intersection).')
        manager.SetCropShape(loop)
        doc.Regenerate()
        commit(transaction, 'Room-shaped crop')
    except Exception as ex:
        if isinstance(ex, CommitFailed) and ex.status == DB.TransactionStatus.Pending:
            raise
        safe_rollback(transaction)
        if transaction.GetStatus() == DB.TransactionStatus.Started:
            raise RuntimeError('Crop rollback failed; room must roll back.')
        problems.append('Room-shaped crop unavailable; kept rectangle: {0}'.format(ex))
    finally:
        if manager:
            manager.Dispose()
        if transaction.GetStatus() != DB.TransactionStatus.Pending:
            transaction.Dispose()


def _callout(doc, parent, geo, request, settings, phase_id, problems):
    typ = make_id(settings['callout']['type_id'])
    if not DB.ViewSection.IsViewFamilyTypeValidForCallout(doc, typ, parent.Id):
        raise ValueError('Callout family type is not valid for the selected host plan.')
    # Project all room bbox corners onto the host axes: rotated plan crops must contain the room.
    pad = settings['callout_offset'] / logic.MM_PER_FOOT
    corners = [DB.XYZ(x, y, geo['bottom']) for x in (geo['min'][0], geo['max'][0]) for y in (geo['min'][1], geo['max'][1])]
    right, up = parent.RightDirection, parent.UpDirection
    xs, ys = [p.DotProduct(right) for p in corners], [p.DotProduct(up) for p in corners]
    z = geo['bottom']
    p1 = right.Multiply(min(xs)-pad).Add(up.Multiply(min(ys)-pad))
    p2 = right.Multiply(max(xs)+pad).Add(up.Multiply(max(ys)+pad))
    view = DB.ViewSection.CreateCallout(doc, parent.Id, typ, DB.XYZ(p1.X, p1.Y, z), DB.XYZ(p2.X, p2.Y, z))
    record = _common(doc, view, request, settings, phase_id, problems)
    doc.Regenerate()
    view.CropBoxActive = True
    crop = view.CropBox
    inverse = crop.Transform.Inverse
    local = [inverse.OfPoint(point) for point in corners]
    crop.Min = DB.XYZ(min(p.X for p in local)-pad, min(p.Y for p in local)-pad, crop.Min.Z)
    crop.Max = DB.XYZ(max(p.X for p in local)+pad, max(p.Y for p in local)+pad, crop.Max.Z)
    view.CropBox = crop
    if settings['crop'] == 'Room boundary':
        _shaped_crop(doc, view, geo, settings['callout_offset'], problems)
    return record


def _elevation_crop(view, geo, settings, depth=None):
    crop = view.CropBox
    if crop is None:
        raise ValueError('Elevation has no crop box.')
    inverse = crop.Transform.Inverse
    low = geo['bottom'] - settings['bottom'] / logic.MM_PER_FOOT
    high = geo['top'] + settings['top'] / logic.MM_PER_FOOT
    local = [inverse.OfPoint(DB.XYZ(p[0], p[1], z)) for p in geo['points'] for z in (low, high)]
    side = settings['side'] / logic.MM_PER_FOOT
    crop.Min = DB.XYZ(min(p.X for p in local)-side, min(p.Y for p in local), crop.Min.Z)
    crop.Max = DB.XYZ(max(p.X for p in local)+side, max(p.Y for p in local), crop.Max.Z)
    view.CropBoxActive = True
    view.CropBox = crop
    direction = (view.ViewDirection.X, view.ViewDirection.Y)
    near, far = logic.projected_extents(geo['points'], geo['origin'], direction)
    if depth is None:
        depth = max(abs(near), abs(far)) + side
    clip = view.get_Parameter(DB.BuiltInParameter.VIEWER_BOUND_FAR_CLIPPING)
    if clip and not clip.IsReadOnly:
        clip.Set(2)  # Clip without line (0 none / 1 with line / 2 without line)
    parameter = view.get_Parameter(DB.BuiltInParameter.VIEWER_BOUND_OFFSET_FAR)
    if not parameter or parameter.IsReadOnly or not parameter.Set(depth):
        raise ValueError('Elevation far depth is unavailable or controlled by the template.')


def _elevations(doc, parent, geo, requests, settings, phase_id, problems):
    axes = logic.elevation_directions(geo['segments'], settings['rotation'], settings['align'])
    marker = DB.ElevationMarker.CreateElevationMarker(doc, make_id(settings['elevation']['type_id']),
                                                     _xyz(geo['origin']), int(settings['elevation']['scale']))
    # Read real view vectors; marker index-to-compass order is not assumed.
    views = [marker.CreateElevation(doc, parent.Id, i) for i in range(4)]
    doc.Regenerate()
    initial = views[0].ViewDirection
    # ViewDirection points TOWARDS the viewer; labels describe looking at the wall.
    angle = math.atan2(-axes[0][1], -axes[0][0]) - math.atan2(initial.Y, initial.X)
    origin = _xyz(geo['origin'])
    DB.ElementTransformUtils.RotateElement(doc, marker.Id, DB.Line.CreateBound(origin, origin.Add(DB.XYZ.BasisZ)), angle)
    doc.Regenerate()
    by_direction = {}
    for view in views:
        vector = view.ViewDirection
        scores = [-vector.X*a[0]-vector.Y*a[1] for a in axes]
        index = max(range(4), key=lambda i: scores[i])
        if scores[index] < 0.9999 or index in by_direction:
            raise ValueError('Elevation marker orientation could not be verified.')
        by_direction[index] = view
    # Remove unticked directions inside the same room transaction, before naming/read-back.
    for index in range(4):
        if index not in settings['directions']:
            doc.Delete(by_direction[index].Id)
    records = []
    labels = logic.LABELS[settings['labels']]
    for request in requests:
        view = by_direction[labels.index(request['dir'])]
        records.append(_common(doc, view, request, settings, phase_id, problems))
        doc.Regenerate()
        _elevation_crop(view, geo, settings)
    return records


def _section(doc, geo, request, settings, phase_id, problems):
    angle = logic.longest_edge_angle(geo['segments'])
    along = (math.cos(angle), math.sin(angle))
    if request['dir'] == 'Short':
        along = (-along[1], along[0])
    box = logic.section_box(geo['points'], geo['origin'], along, geo['bottom'], geo['top'], settings['section_offset'])
    transform = DB.Transform.Identity
    transform.Origin = _xyz(geo['origin'])
    transform.BasisX, transform.BasisY, transform.BasisZ = _xyz(box['x']), _xyz(box['y']), _xyz(box['z'])
    bbox = DB.BoundingBoxXYZ()
    bbox.Transform, bbox.Min, bbox.Max = transform, _xyz(box['min']), _xyz(box['max'])
    view = DB.ViewSection.CreateSection(doc, make_id(settings['section']['type_id']), bbox)
    record = _common(doc, view, request, settings, phase_id, problems)
    doc.Regenerate()
    padding = settings['section_offset']
    _elevation_crop(view, geo, {'side': padding, 'top': padding, 'bottom': padding}, box['max'][2])
    return record


def _read_back(doc, records, phase_id):
    for record in records:
        view = doc.GetElement(make_id(record['id']))
        if view is None or _name(view) != record['name'] or id_int(view.ViewTemplateId) != record['template'] or _phase_id(view) != phase_id:
            raise ValueError('Read-back failed for view {0}.'.format(record['id']))


def _report_overrides(doc, records, problems):
    for record in records:
        view = doc.GetElement(make_id(record['id']))
        if view.Scale != record['scale']:
            message = 'Template controls scale for {0}: requested {1}, actual {2}.'.format(record['name'], record['scale'], view.Scale)
            if message not in problems:
                problems.append(message)
        if record['detail'] and view.DetailLevel != getattr(DB.ViewDetailLevel, record['detail']):
            message = 'Template controls detail level for ' + record['name']
            if message not in problems:
                problems.append(message)


def _parent(doc, room_data, payload):
    key = payload['hosts'].get(room_data['level_id'])
    parent = doc.GetElement(make_id(key)) if key is not None else None
    if parent is None or parent.IsTemplate or not isinstance(parent, DB.ViewPlan) or parent.ViewType != DB.ViewType.FloorPlan:
        raise ValueError('Host floor plan no longer exists or is invalid.')
    if id_int(parent.GenLevel.Id) != room_data['level_id'] or _phase_id(parent) != payload['phase_id']:
        raise ValueError('Host plan must match the room level and chosen phase.')
    if doc.IsWorkshared and DB.WorksharingUtils.GetCheckoutStatus(doc, parent.Id) == DB.CheckoutStatus.OwnedByOtherUser:
        raise ValueError('Host plan is owned by another user. Release it before creating annotations.')
    return parent


def _generate(doc, payload, output):
    settings, phase_id = payload['settings'], payload['phase_id']
    group = DB.TransactionGroup(doc, 'Room Views')
    results = []
    group_ok, pending = False, False
    try:
        group.Start()
        for room_data in payload['rooms']:
            label = u'{0} / {1}'.format(room_data['number'], room_data['name'])
            transaction = DB.Transaction(doc, 'Room Views - ' + room_data['number'])
            records, problems = [], []
            committed = False
            try:
                room = doc.GetElement(make_id(room_data['id']))
                if room is None or _room_phase_id(room) != phase_id:
                    raise ValueError('Room no longer exists in the chosen phase.')
                geo = _room_geometry(room, doc)
                parent = _parent(doc, room_data, payload) if settings['callout']['enabled'] or settings['elevation']['enabled'] else None
                transaction.Start()
                # Keep failure processing synchronous so Pending cannot be mistaken for success.
                options = transaction.GetFailureHandlingOptions()
                options.SetForcedModalHandling(True)
                transaction.SetFailureHandlingOptions(options)
                requests = [r for r in payload['names'] if r['room_id'] == room_data['id']]
                for request in requests:
                    if request['kind'] == 'callout':
                        records.append(_callout(doc, parent, geo, request, settings, phase_id, problems))
                elevations = [r for r in requests if r['kind'] == 'elevation']
                if elevations:
                    records.extend(_elevations(doc, parent, geo, elevations, settings, phase_id, problems))
                for request in requests:
                    if request['kind'] == 'section':
                        records.append(_section(doc, geo, request, settings, phase_id, problems))
                doc.Regenerate()
                _read_back(doc, records, phase_id)
                _report_overrides(doc, records, problems)
                commit(transaction)
                committed = True
            except Exception as ex:
                pending = isinstance(ex, CommitFailed) and ex.status == DB.TransactionStatus.Pending
                rolled_back = safe_rollback(transaction)
                problems.append(('Unresolved Pending; stopped batch: ' if pending else 'Room failed: ') + text_type(ex))
                if not committed and not pending and transaction.GetStatus() == DB.TransactionStatus.Started and not rolled_back:
                    raise RuntimeError('Room transaction could not roll back; stopped batch.')
                records = []
            finally:
                if not pending:
                    transaction.Dispose()
            results.append({'room': label, 'records': records, 'problems': problems, 'committed': committed})
            if pending:
                break
        if not pending:
            assimilate(group)
            group_ok = True
    except Exception as ex:
        pending = pending or (isinstance(ex, CommitFailed) and ex.status == DB.TransactionStatus.Pending)
        rolled_back = safe_rollback(group)
        output.print_md('**Batch {0}: {1}**'.format('rolled back' if rolled_back else 'unresolved/failed', text_type(ex)))
    finally:
        if not group_ok and not pending:
            safe_rollback(group)
        if not pending:
            group.Dispose()
    rows = []
    count = 0
    for result in results:
        records = result['records'] if group_ok and result['committed'] else []
        problems = result['problems']
        if records:
            verified = []
            for record in records:
                try:
                    _read_back(doc, [record], phase_id)
                    _report_overrides(doc, [record], problems)
                    verified.append(record)
                except Exception as ex:
                    problems.append('POST-COMMIT READ-BACK FAILED; unverified view may remain (id {0}): {1}'.format(record['id'], ex))
            records = verified
            count += len(records)
        elif result['committed']:
            problems.append('Batch not confirmed committed; views not counted.')
        for record in records:
            output.print_md(u'View {0}: {1} | template id {2}'.format(output.linkify(make_id(record['id'])), record['name'], record['template']))
        rows.append([result['room'], str(len(records)), u'; '.join(problems) or 'Exists / name / template / phase verified'])
    for room_data in payload['rooms'][len(results):]:
        rows.append([room_data['number'], '0', 'Not run; batch stopped with unresolved failure processing.'])
    output.print_table(table_data=rows, columns=['Room', 'Views created', 'Problems / read-back'])
    output.print_md('**{0} views committed and verified. {1} rooms requested. Model not saved or synced by this tool.**'.format(count, len(payload['rooms'])))


def main():
    uidoc = __revit__.ActiveUIDocument  # noqa: F821
    output = pyscript.get_output()
    if uidoc is None:
        output.print_md('**Open a project model first.**')
        return
    doc = uidoc.Document
    if doc.IsFamilyDocument or doc.IsReadOnly or doc.IsModifiable:
        output.print_md('**Room Views needs a writable project with no open API transaction.**')
        return
    output.print_md('**Room Views | Version = 1.0.0.0 | pending test**')
    output.print_md('Source: `{0}`'.format(os.path.abspath(__file__)))
    data = _collect(doc)
    window = OA_RoomViewsWindow(*data)
    window.ShowDialog()
    if window.result_action == 'create':
        _generate(doc, window.result_payload, output)


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
