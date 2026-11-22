# -*- coding: utf-8 -*-
"""The only Data Link Revit boundary. Never retain elements or parameters.

Bootstrap identity/selection is read in the ribbon command's valid API context.
All subsequent collection and model actions run in Execute. Lifecycle callbacks
only compare document identity and notify the UI; refresh is queued to Execute.
"""
from collections import deque
import math
import traceback

from Autodesk.Revit import DB
from Autodesk.Revit.UI import IExternalEventHandler, ExternalEventRequest
from System import Action
from System.Collections.Generic import List

from bainona import data_link_collect as collect
from bainona import data_link_logic as logic
from bainona import data_link_write as writer
from bainona import data_link_values as values
from bainona import data_link_xlsx as excel
from bainona import data_link_rooms as rooms
from bainona import data_link_schedules as schedules
from bainona import data_link_links as links
from bainona.ids import id_int
from bainona.transactions import commit, safe_rollback, CommitFailed, TransactionStatus

try:
    unicode
except NameError:
    unicode = str


def document_key(doc):
    # Revit overrides GetHashCode: stable for wrappers of one OPEN document,
    # different on reopen. A path/title would fail for unsaved files/Save As.
    return int(doc.GetHashCode())


def _freeze(value):
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, (str, unicode)) or value is None:
        return value
    raise ValueError('Requests contain text and tuples only')


class DataLinkHandler(IExternalEventHandler):
    def __init__(self, uiapp, output):
        uidoc = uiapp.ActiveUIDocument
        if uidoc is None:
            raise ValueError('Open a project before Data Link')
        doc = uidoc.Document
        self.doc_key = document_key(doc)
        self.title = unicode(doc.Title)
        self.initial_scope = 'selection' if uidoc.Selection.GetElementIds().Count else 'model'
        self.output = output
        self.window = None
        self.ext_event = None
        self.busy = False
        self.closed = False
        self.unresolved = writer.has_unresolved()
        self._queue = deque()
        self._subscriptions = []
        self._loaded_specs, self._loaded_rows = [], []
        self._loaded_mode = 'instances'
        self._loaded_spatial = ''
        self._loaded_schedule = None

    def _read_rows(self, doc, ids, specs, mode, spatial_mode=None, schedule=None):
        schedule = self._loaded_schedule if schedule is None else schedule
        rows = (schedules.read_rows(doc, ids, specs) if schedule else
                collect.read_rows(doc, ids, specs, mode))
        spatial_mode = self._loaded_spatial if spatial_mode is None else spatial_mode
        if spatial_mode:
            rooms.decorate(doc, rows, spatial_mode)
        return rows

    def GetName(self):
        return 'Bainona -- Data Link'

    def _log(self):
        try:
            self.output.print_md('**Data Link error**\n```\n{0}\n```'.format(traceback.format_exc()))
        except Exception:
            # Logging must never propagate out of an external-event callback.
            pass

    def _deliver(self, kind, data):
        if self.closed or self.window is None:
            return
        try:
            window = self.window
            window.Dispatcher.Invoke(Action(lambda: window.receive(kind, data)))
        except Exception:
            self._log()

    def submit(self, request):
        if self.closed or self.unresolved:
            return
        self._queue.append(_freeze(request))
        self.retry()

    def retry(self):
        if self.closed or self.busy or self.unresolved or not self._queue:
            return
        try:
            accepted = self.ext_event.Raise() == ExternalEventRequest.Accepted
        except Exception:
            self._log()
            accepted = False
        self.busy = accepted
        self._deliver('busy', {'busy': accepted, 'pending': True,
                              'message': u'Working…' if accepted else u'Revit is busy — try again'})
        # A refused Raise never removes or replaces the head request.

    def Execute(self, uiapp):
        try:
            if self.closed or self.unresolved or not self._queue:
                return
            self.busy = True
            request = self._queue.popleft()
            uidoc = uiapp.ActiveUIDocument
            if uidoc is None or document_key(uidoc.Document) != self.doc_key:
                self._deliver('error', {'message': u'This window belongs to {0}'.format(self.title)})
                return
            doc = uidoc.Document
            action = request[0]
            if action in ('load', 'discover'):
                result = self._load(doc, uidoc, request)
            elif action == 'apply':
                result = self._apply(doc, request[1])
                if result['report']['unresolved']:
                    self.unresolved = True
                    self._queue.clear()
            elif action == 'export':
                result = self._export(doc, request)
            elif action == 'import':
                result = self._import(doc, request[1])
            elif action in ('select', 'show', 'isolate', 'section_box'):
                result = self._model_action(doc, uidoc, action, request[1])
            else:
                raise ValueError('Unknown Data Link request')
            self._deliver(action, result)
        except Exception as ex:
            self._log()
            pending = isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending
            if pending:
                self.unresolved = True
                self._queue.clear()
            self._deliver('error', {'message': (u'Unresolved transaction (Pending). Close Data Link '
                                               u'and resolve Revit failure processing.' if pending
                                               else u'Error: {0}'.format(unicode(ex)))})
        finally:
            self.busy = False
            try:
                if self.closed:
                    self._dispose_event()
                else:
                    self._deliver('idle', {'pending': bool(self._queue), 'unresolved': self.unresolved})
                    self.retry()
            except Exception:
                self._log()

    def _model_identity(self, doc):
        """Conservative persistent identity; no title/hash or local-copy fallback.

        CreationGUID is capability checked (not available on every supported
        Revit). Older versions refuse Excel rather than silently weakening it.
        Local files use the central path; standalone Save As changes the path.
        Detached copies are refused until saved as their own authoritative file.
        """
        import ntpath
        if getattr(doc, 'IsDetached', False):
            raise ValueError('Save the detached model before using Excel round trip')
        creation = getattr(doc, 'CreationGUID', None)
        if creation is None:
            raise ValueError('This Revit version cannot supply Document.CreationGUID; Excel round trip is unavailable')
        identity = dict(creation_guid=unicode(creation).lower())
        if getattr(doc, 'IsModelInCloud', False):
            if not hasattr(doc, 'GetCloudModelPath'):
                raise ValueError('Cloud model identity is unavailable')
            path = doc.GetCloudModelPath()
            identity.update(kind='cloud', project_guid=unicode(path.GetProjectGUID()).lower(),
                            model_guid=unicode(path.GetModelGUID()).lower())
        elif doc.IsWorkshared:
            path = doc.GetWorksharingCentralModelPath()
            if path is None:
                raise ValueError('Central model identity is unavailable')
            identity.update(kind='central', central_path=ntpath.normcase(ntpath.normpath(
                unicode(DB.ModelPathUtils.ConvertModelPathToUserVisiblePath(path)))))
        else:
            path = unicode(doc.PathName)
            if not path:
                raise ValueError('Save the model before using Excel round trip')
            identity.update(kind='file', path=ntpath.normcase(ntpath.normpath(path)))
        return identity

    def _export(self, doc, request):
        unused, path, unique_ids, scope, mode = request
        rows = self._read_identities(doc, unique_ids, self._loaded_specs, mode)
        host_rows = [row for row in rows if not logic.is_linked(row)]
        choices, unused = collect.element_id_choices(doc, host_rows, self._loaded_specs)
        # Use the P1b guards for GREY styling too, including type ownership,
        # formula/key schedule/global parameter and group restrictions.
        for row in rows:
            if logic.is_linked(row):
                continue
            for spec in self._loaded_specs:
                col = logic.column_id(spec)
                cell = row.get('cells', {}).get(col)
                if cell is not None:
                    try:
                        if col == logic.TYPE_COLUMN:
                            if not cell['editable']:
                                raise ValueError(cell['reason'])
                        else:
                            writer._guard(doc, row, spec)
                    except Exception as ex:
                        cell.update(editable=False, reason=unicode(ex))
        result = excel.export_workbook(path, rows, self._loaded_specs, self._model_identity(doc),
                                       scope, mode, choices, self._loaded_spatial, self._loaded_schedule)
        result['message'] = u'Exported {rows:,} visible rows / {sheets} worksheets in {seconds:.1f} s'.format(**result)
        return result

    def _read_identities(self, doc, identities, specs, mode):
        """Fresh per-document reads; restore the exact filtered export order."""
        groups = {}
        for key in identities:
            link_uid, uid = logic.split_row_key(key)
            groups.setdefault(link_uid, []).append(uid)
        rows = []
        for link_uid, unique_ids in groups.items():
            source, link = links.resolve(doc, link_uid) if link_uid else (doc, None)
            ids = []
            for uid in unique_ids:
                element = source.GetElement(uid)
                if element is None:
                    raise ValueError('An exported row was deleted; reload rows first')
                ids.append(element.Id)
            if link:
                rows.extend(links.read_rows(dict(doc=source, ids=ids, link=link), specs, mode))
            else:
                rows.extend(self._read_rows(doc, ids, specs, mode))
        by_key = dict((logic.row_key(row), row) for row in rows)
        return [by_key[key] for key in identities]

    def _import(self, doc, path):
        units = doc.GetUnits()
        decimal_symbol = ',' if (hasattr(DB, 'DecimalSymbol') and
                                 getattr(units, 'DecimalSymbol', None) == DB.DecimalSymbol.Comma) else '.'
        workbook = excel.read_import(path, self._model_identity(doc), decimal_symbol)
        specs = workbook['specs']
        spatial_mode = workbook['meta'].get('spatial_mode', '')
        schedule = excel.schedule_context(workbook['meta'])
        if schedule:
            current_schedule = schedules.resolve(doc, schedule['unique_id'])
            current = schedules.specs(doc, current_schedule, schedules.element_ids(doc, current_schedule))
            # File metadata cannot grant writes to a formula/combined/linked
            # field. Refuse stale definition mappings; export again instead.
            signature = lambda ss: [(logic.column_id(s), s['key'], s['owner'], s['storage'],
                                     s.get('schedule_readonly', ''), s.get('schedule_field_type', '')) for s in ss]
            if signature(specs) != signature(current):
                raise ValueError('Schedule fields changed since export; export a new workbook')
            specs = workbook['specs'] = current
        if spatial_mode == 'spaces' and not rooms.collect_ids(doc, 'spaces'):
            raise ValueError('Spaces mode is available only when the model has MEP spaces')
        ids = []
        for row in workbook['rows']:
            if row.get('is_new') or logic.is_linked(row):
                continue
            element = doc.GetElement(row['unique_id'])
            if element is not None:
                ids.append(element.Id)
        rows = self._read_rows(doc, ids, specs, workbook['meta']['rows_mode'], spatial_mode, schedule or {})
        choices, dropdowns = collect.element_id_choices(doc, rows, specs)
        cache = {}

        def validate(row, spec, text):
            key = (row['unique_id'], logic.column_id(spec), text)
            if key not in cache:
                try:
                    if logic.column_id(spec) == logic.TYPE_COLUMN:
                        cell = row['cells'][logic.TYPE_COLUMN]
                        if not cell['editable']:
                            raise ValueError(cell['reason'])
                        cache[key] = logic.parse_type_label(text, cell)
                        return cache[key]
                    owner, param = writer._guard(doc, row, spec)
                    parsed, clear = writer._desired(doc, {'text': text}, spec, param,
                                                    choices.get(logic.column_id(spec), ()))
                    cache[key] = (parsed, clear, u'')
                except Exception as ex:
                    cache[key] = (None, False, unicode(ex))
            return cache[key]

        # BOTH checkbox states are parsed here. The dialog later switches
        # detached results only; there are no Revit calls during ShowDialog.
        creation_context = rooms.context(doc, spatial_mode) if spatial_mode else None

        def validate_new(spec, text):
            if getattr(doc, 'IsLinked', False) or getattr(doc, 'IsReadOnly', False):
                return 'Document is read-only'
            parsed, clear, problem = values.parse(text, spec, {}, choices.get(logic.column_id(spec), ()))
            if not problem and spec['storage'] == 'Double':
                try:
                    actual = DB.ForgeTypeId(spec['data_type'])
                    success, parsed = DB.UnitFormatUtils.TryParse(doc.GetUnits(), actual, text)
                    if not success:
                        problem = 'Cannot parse quantity in document units'
                    elif math.isnan(parsed) or math.isinf(parsed):
                        problem = 'Quantity must be finite'
                except Exception as ex:
                    problem = unicode(ex)
            return problem

        previews = [excel.preview(workbook, rows, choices, flag, validate, creation_context, validate_new)
                    for flag in (False, True)]
        return dict(path=path, workbook=workbook, rows=rows, specs=specs, choices=choices,
                    dropdowns=dropdowns, previews=previews,
                    schedules=schedules.catalogue(doc)[0] if schedule else [],
                    categories=collect.collect_categories(doc, ids, workbook['meta']['rows_mode']))

    def adopt_import(self, rows, specs, mode, spatial_mode='', schedule=None):
        """Detached state only, called after Stage; Cancel leaves state intact."""
        self._loaded_rows, self._loaded_specs, self._loaded_mode = rows, specs, mode
        self._loaded_spatial = spatial_mode
        self._loaded_schedule = schedule

    def _load(self, doc, uidoc, request):
        action, scope, mode, category_ids, column_ids = request[:5]
        spatial_mode = request[5] if len(request) > 5 else ''
        schedule_uid = request[6] if len(request) > 6 else None
        link_uids = request[7] if len(request) > 7 else ()
        has_spaces = bool(rooms.collect_ids(doc, 'spaces'))
        if schedule_uid is not None:
            return self._load_schedule(doc, uidoc, schedule_uid, has_spaces)
        self._loaded_schedule = None
        if spatial_mode:
            if spatial_mode not in rooms.CATEGORY_IDS or (spatial_mode == 'spaces' and not has_spaces):
                raise ValueError('Spaces mode is available only when the model has MEP spaces')
            ids = rooms.collect_ids(doc, spatial_mode)
            available = collect.discover_parameters(doc, ids, 'instances')
            specs = rooms.chosen_specs(available, [logic.column_id(s) for s in available], spatial_mode)
            chosen = rooms.chosen_specs(specs, column_ids, spatial_mode)
            result = dict(categories=[], view=collect.view_info(doc, uidoc.ActiveView), selection_empty=False,
                          rows=[], specs=specs, scope='model', rows_mode='instances', counts_only=False,
                          spatial_mode=spatial_mode, has_spaces=has_spaces)
            if action == 'load':
                result['rows'] = collect.read_rows(doc, ids, chosen, 'instances')
                result['message'] = rooms.decorate(doc, result['rows'], spatial_mode)
                result['choices'], result['dropdowns'] = collect.element_id_choices(doc, result['rows'], chosen)
                self._loaded_specs = [dict(s, choices=result['choices'].get(logic.column_id(s), ())) for s in chosen]
                self._loaded_rows, self._loaded_mode, self._loaded_spatial = result['rows'], 'instances', spatial_mode
            return result
        link_catalogue = links.catalogue(doc)
        available_links = set(r['unique_id'] for r in link_catalogue if r['enabled'])
        unavailable = set(link_uids) - available_links
        link_uids = tuple(uid for uid in link_uids if uid in available_links)
        sources = links.batches(doc, uidoc, scope, link_uids) if link_uids else [
            dict(doc=doc, ids=collect.scope_element_ids(doc, uidoc, scope), link=None)]
        categories = links.categories(sources, mode) if link_uids else collect.collect_categories(doc, sources[0]['ids'], mode)
        result = {'categories': categories, 'view': collect.view_info(doc, uidoc.ActiveView),
                  'selection_empty': scope == 'selection' and not uidoc.Selection.GetElementIds().Count,
                  'rows': [], 'specs': [], 'scope': scope, 'rows_mode': mode,
                  'counts_only': not category_ids, 'has_spaces': has_spaces, 'spatial_mode': ''}
        result['links'] = link_catalogue
        if unavailable:
            result['message'] = u'{0} selected link instances unavailable; skipped. Refresh linked models.'.format(len(unavailable))
        self._loaded_spatial = ''
        if not category_ids:
            return result
        for batch in sources:
            links.choose_categories(batch, category_ids, mode)
        specs = links.discover(sources, mode)
        result['specs'] = specs
        if action == 'load':
            chosen = logic.with_type_spec(logic.order_specs(specs, column_ids))
            result['rows'] = [row for batch in sources for row in links.read_rows(batch, chosen, mode)]
            host_rows = [row for row in result['rows'] if not logic.is_linked(row)]
            result['choices'], result['dropdowns'] = collect.element_id_choices(doc, host_rows, chosen)
            self._loaded_specs = [dict(spec, choices=result['choices'].get(logic.column_id(spec), ()))
                                  for spec in chosen]
            self._loaded_rows = result['rows']
            self._loaded_mode = mode
        result['timings'] = dict(collect.last_timings)
        return result

    def _load_schedule(self, doc, uidoc, uid, has_spaces):
        catalogue, warnings = schedules.catalogue(doc)
        result = dict(categories=[], view=collect.view_info(doc, uidoc.ActiveView), selection_empty=False,
                      rows=[], specs=[], scope='model', rows_mode='instances', counts_only=False,
                      spatial_mode='', has_spaces=has_spaces, schedules=catalogue, schedule=None,
                      message=u'Choose a regular schedule, then Load rows.')
        if uid:
            schedule = schedules.resolve(doc, uid)
            ids = schedules.element_ids(doc, schedule)
            columns = schedules.specs(doc, schedule, ids)
            result.update(specs=columns, rows=schedules.read_rows(doc, ids, columns),
                          schedule=schedules.info(doc, schedule), message=schedules.NOTE)
            result['choices'], result['dropdowns'] = collect.element_id_choices(doc, result['rows'], columns)
            self._loaded_schedule = result['schedule']
            self._loaded_specs = [dict(s, choices=result['choices'].get(logic.column_id(s), ())) for s in columns]
            self._loaded_rows = result['rows']
        else:
            self._loaded_schedule, self._loaded_specs, self._loaded_rows = None, [], []
        self._loaded_spatial, self._loaded_mode = '', 'instances'
        if warnings:
            result['message'] += u' Could not inspect {0} schedules: {1}'.format(len(warnings), '; '.join(warnings))
        return result

    def _apply(self, doc, payload):
        report = writer.apply(doc, payload, self._loaded_specs, self.output)
        result = {'report': report, 'rows': [], 'choices': {}, 'dropdowns': []}
        counts = report['counts']
        result['message'] = u'Apply: {committed} committed; {rolled_back} rolled back; {skipped} skipped; {unresolved} unresolved'.format(**counts)
        if report.get('created'):
            result['message'] += u' · {0} new unplaced: {1}'.format(len(report['created']),
                                     ', '.join(r['element_id'] for r in report['created']))
        if report['unresolved']:
            result['message'] += u' · Stopped. Resolve Revit failures and restart Revit.'
            return result  # Pending / regeneration failure: absolutely no refresh.
        try:
            self._refresh_applied(doc, payload, result)
        except Exception as ex:
            # The write report must survive a later read/choice-list error.
            self._log()
            self.unresolved = True
            self._queue.clear()
            result['refresh_failed'] = True
            result['message'] += u' · Writes finished; refresh failed: {0}. Close and reopen Data Link.'.format(ex)
        return result

    def _refresh_applied(self, doc, payload, result):
        edits = [edit for edit in values.thaw_edits(payload) if not logic.is_linked(edit)]
        affected = set(edit['unique_id'] for edit in edits)
        type_ids = set(edit['type_unique_id'] for edit in edits
                       if edit['column_id'].endswith('|type'))
        replacements = result['report'].get('replacements', {})
        replacements = dict(replacements)
        replacements.update((r['source_unique_id'], r['unique_id']) for r in result['report'].get('created', ()))
        for edit in edits:
            if edit['column_id'] == logic.TYPE_COLUMN:
                element = doc.GetElement(replacements.get(edit['unique_id'], edit['unique_id']))
                if element is not None:
                    typ = doc.GetElement(element.GetTypeId())
                    if typ is not None:
                        type_ids.add(unicode(typ.UniqueId))
        affected.update(row['unique_id'] for row in self._loaded_rows
                        if row.get('type_unique_id') in type_ids)
        rows = []
        for row in self._loaded_rows:
            if logic.is_linked(row) or row['unique_id'] not in affected:
                rows.append(row)
                continue
            if row.get('is_new') and row['unique_id'] not in replacements:
                rows.append(row)  # Failed creations remain reviewable and staged.
                continue
            element = doc.GetElement(replacements.get(row['unique_id'], row['unique_id']))
            if element is None:
                fresh = dict(row, cells={}, error='Element no longer exists')
            else:
                # Spatial status is decorated once for the complete list below.
                fresh = self._read_rows(doc, [element.Id], self._loaded_specs, self._loaded_mode, '')[0]
                if fresh['unique_id'] != row['unique_id']:
                    fresh['previous_unique_id'] = row['unique_id']
            result['rows'].append(fresh)
            rows.append(fresh)
        if self._loaded_spatial:
            rooms.decorate(doc, rows, self._loaded_spatial)
        self._loaded_rows = rows
        result['choices'], result['dropdowns'] = collect.element_id_choices(
            doc, [row for row in rows if not logic.is_linked(row)], self._loaded_specs)

    def _model_action(self, doc, uidoc, action, unique_ids):
        if any(unicode(uid).startswith(logic.LINK_PREFIX) for uid in unique_ids):
            raise ValueError('Linked element: model actions are unavailable in v1; untick linked rows')
        elements, missing, types, geometryless = [], 0, 0, 0
        for uid in set(unique_ids):
            element = doc.GetElement(uid)
            if element is None:
                missing += 1
            elif isinstance(element, DB.ElementType):
                types += 1
            else:
                elements.append(element)
        bounds = []
        if action in ('isolate', 'section_box'):
            geometric = []
            for element in elements:
                box = element.get_BoundingBox(None)
                if box is None:
                    geometryless += 1
                else:
                    geometric.append(element)
                    bounds.append(box)
            elements = geometric
        if not elements:
            raise ValueError('No eligible elements remain ({0} missing, {1} types, {2} without geometry)'
                             .format(missing, types, geometryless))
        ids = List[DB.ElementId]([element.Id for element in elements])
        if action in ('select', 'show'):
            uidoc.Selection.SetElementIds(ids)
            if action == 'show':
                uidoc.ShowElements(ids)
        elif action == 'isolate':
            view = uidoc.ActiveView
            if view.IsTemplate or not view.CanUseTemporaryVisibilityModes():
                raise ValueError('This view cannot temporarily isolate elements')
            self._check_view_owner(doc, view)
            tx = DB.Transaction(doc, 'Data Link: Isolate')
            try:
                tx.Start()
                view.IsolateElementsTemporary(ids)
                commit(tx)
            except Exception:
                safe_rollback(tx)
                raise
        elif action == 'section_box':
            view = self._section_box(doc, bounds)
            # RequestViewChange is legal from ExternalEvent AFTER commit.
            try:
                uidoc.RequestViewChange(view)
            except Exception as ex:
                return {'message': u'Section box committed; view activation failed: {0}'.format(unicode(ex))}
        return {'message': u'{0}: {1:,} elements · skipped {2} missing, {3} types, {4} without geometry'
                .format(action.replace('_', ' ').title(), len(elements), missing, types, geometryless)}

    def _check_view_owner(self, doc, view):
        if doc.IsWorkshared and DB.WorksharingUtils.GetCheckoutStatus(doc, view.Id) == DB.CheckoutStatus.OwnedByOtherUser:
            raise ValueError('The view is owned by another user')

    def _section_box(self, doc, bounds):
        points = []
        for box in bounds:
            # Bounding boxes may have a transform: union all eight WORLD corners.
            for x in (box.Min.X, box.Max.X):
                for y in (box.Min.Y, box.Max.Y):
                    for z in (box.Min.Z, box.Max.Z):
                        points.append(box.Transform.OfPoint(DB.XYZ(x, y, z)))
        low = DB.XYZ(min(p.X for p in points) - 1, min(p.Y for p in points) - 1, min(p.Z for p in points) - 1)
        high = DB.XYZ(max(p.X for p in points) + 1, max(p.Y for p in points) + 1, max(p.Z for p in points) + 1)
        view = next((v for v in DB.FilteredElementCollector(doc).OfClass(DB.View3D)
                     if not v.IsTemplate and v.Name == 'Data Link'), None)
        if view is not None:
            self._check_view_owner(doc, view)
        tx = DB.Transaction(doc, 'Data Link: Section Box')
        try:
            tx.Start()
            if view is None:
                type_id = doc.GetDefaultElementTypeId(DB.ElementTypeGroup.ViewType3D)
                if id_int(type_id) == -1:
                    family_type = next((v for v in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType)
                                        if v.ViewFamily == DB.ViewFamily.ThreeDimensional), None)
                    if family_type is None:
                        raise ValueError('No 3D view family type is available')
                    type_id = family_type.Id
                view = DB.View3D.CreateIsometric(doc, type_id)
                view.Name = 'Data Link'
            box = DB.BoundingBoxXYZ()
            box.Min, box.Max = low, high
            view.SetSectionBox(box)
            view.IsSectionBoxActive = True
            commit(tx)
        except Exception:
            safe_rollback(tx)
            raise
        return view

    def subscribe(self, uiapp):
        # Keep sources/delegates only for symmetric unsubscribe, never Documents.
        uiapp.Application.DocumentClosing += self.UIe_document_closing
        self._subscriptions.append(('document', uiapp.Application))
        uiapp.ViewActivated += self.UIe_view_activated
        self._subscriptions.append(('view', uiapp))

    def UIe_document_closing(self, sender, args):
        try:
            if document_key(args.Document) == self.doc_key:
                self._close_window(u'Document closing — Data Link closed')
        except Exception:
            self._log()

    def UIe_view_activated(self, sender, args):
        try:
            if document_key(args.Document) != self.doc_key:
                self._close_window(u'Active document changed — Data Link closed')
            else:
                self._deliver('view_changed', {})
        except Exception:
            self._log()

    def _close_window(self, message):
        if self.window is not None:
            window = self.window
            window.Dispatcher.Invoke(Action(lambda: window.close_for_context(message)))

    def _dispose_event(self):
        if self.ext_event is not None:
            try:
                self.ext_event.Dispose()
            except Exception:
                self._log()
            self.ext_event = None

    def dispose(self):
        self.closed = True
        self._queue.clear()
        for kind, source in self._subscriptions:
            try:
                if kind == 'document':
                    source.DocumentClosing -= self.UIe_document_closing
                else:
                    source.ViewActivated -= self.UIe_view_activated
            except Exception:
                self._log()
        self._subscriptions = []
        self.window = None
        if not self.busy:
            self._dispose_event()
