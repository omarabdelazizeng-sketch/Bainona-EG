# -*- coding: utf-8 -*-
"""Smart Filter Revit boundary. Modeless ExternalEvent queue and model operations.

Bootstrap identity/selection is read in ribbon command API context.
All collections, number unit parsing, and model transactions run in Execute.
"""
from collections import deque
import traceback

from Autodesk.Revit import DB
from Autodesk.Revit.UI import IExternalEventHandler, ExternalEventRequest
from System import Action
from System.Collections.Generic import List

from bainona import data_link_collect as collect
from bainona import data_link_logic as dl_logic
from bainona import smart_filter_logic as sf_logic
from bainona.ids import id_int, make_id
from bainona.transactions import commit, safe_rollback, CommitFailed, TransactionStatus

try:
    unicode
except NameError:
    unicode = str


def _text(val):
    return u'' if val is None else unicode(val)


def document_key(doc):
    return int(doc.GetHashCode())


def _freeze(value):
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, dict):
        return tuple(sorted((_text(k), _freeze(v)) for k, v in value.items()))
    if isinstance(value, (str, unicode, int, float, bool)) or value is None:
        return value
    return _text(value)


def _thaw(frozen):
    if isinstance(frozen, tuple):
        # Check if it represents a dict
        if frozen and all(isinstance(item, tuple) and len(item) == 2 and isinstance(item[0], (str, unicode)) for item in frozen):
            # Check if it was a frozen dict or a tuple of pairs
            # To be safe, distinguish if keys are string
            return dict((k, _thaw(v)) for k, v in frozen)
        return list(_thaw(item) for item in frozen)
    return frozen


def parse_number_value(doc, spec, text_value):
    """Parse number using UnitFormatUtils.TryParse against doc.GetUnits().

    Returns (True, parsed_float) or (False, error_message).
    """
    if text_value is None or _text(text_value).strip() == u'':
        return False, u'Value is empty'
    text_val = _text(text_value).strip()

    data_type = spec.get('data_type') if spec else None
    if data_type:
        try:
            forge_type = DB.ForgeTypeId(data_type)
            units = doc.GetUnits()
            res = DB.UnitFormatUtils.TryParse(units, forge_type, text_val)
            if isinstance(res, tuple):
                success, val = res[0], float(res[1])
            else:
                success, val = res, 0.0
            if success:
                return True, val
        except Exception:
            pass
        # A column with a spec must be parsed in project units. Falling back to
        # float() would read "2100" (mm) as 2100 internal feet and match wrongly.
        return False, u"'{0}' is not a valid value for this column in the project units".format(text_val)

    try:
        return True, float(text_val)
    except (ValueError, TypeError):
        return False, u"Cannot parse '{0}' as a number".format(text_val)


class SmartFilterHandler(IExternalEventHandler):
    def __init__(self, uiapp, output):
        uidoc = uiapp.ActiveUIDocument
        if uidoc is None:
            raise ValueError('Open a project before Smart Filter')
        doc = uidoc.Document
        self.doc_key = document_key(doc)
        self.title = _text(doc.Title)
        self.initial_scope = 'selection' if uidoc.Selection.GetElementIds().Count else 'model'
        self.output = output
        self.window = None
        self.ext_event = None
        self.busy = False
        self.closed = False
        self.unresolved = False
        self._queue = deque()
        self._subscriptions = []

    def GetName(self):
        return 'Bainona -- Smart Filter'

    def _log(self):
        try:
            self.output.print_md('**Smart Filter error**\n```\n{0}\n```'.format(traceback.format_exc()))
        except Exception:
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
        self._queue.append(request)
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
        self._deliver('busy', {
            'busy': accepted,
            'pending': True,
            'message': u'Working…' if accepted else u'Revit is busy — try again'
        })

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

            if action == 'load_counts':
                result = self._load_counts(doc, uidoc, request)
            elif action == 'discover':
                result = self._discover(doc, uidoc, request)
            elif action == 'run':
                result = self._run_filter(doc, uidoc, request)
            elif action in ('select', 'show', 'isolate', 'section_box'):
                result = self._model_action(doc, uidoc, action, request[1])
            elif action == 'hide_in_views':
                result = self._hide_in_views(doc, request[1], request[2], request[3])
            elif action == 'save_selection_set':
                result = self._save_selection_set(doc, request[1], request[2], request[3])
            elif action == 'get_views_for_hide':
                result = self._get_views_for_hide(doc, uidoc.ActiveView)
            else:
                raise ValueError('Unknown Smart Filter request: {0}'.format(action))

            self._deliver(action, result)
        except Exception as ex:
            self._log()
            pending = isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending
            if pending:
                self.unresolved = True
                self._queue.clear()
            self._deliver('error', {
                'message': (u'Unresolved transaction (Pending). Close Smart Filter '
                            u'and resolve Revit failure processing.' if pending
                            else u'Error: {0}'.format(unicode(ex)))
            })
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

    def _load_counts(self, doc, uidoc, request):
        action, scope = request[0], request[1]
        ids = collect.scope_element_ids(doc, uidoc, scope)
        categories = collect.collect_categories(doc, ids, 'instances')
        view = collect.view_info(doc, uidoc.ActiveView)
        return {
            'categories': categories,
            'view': view,
            'scope': scope,
            'selection_empty': scope == 'selection' and not uidoc.Selection.GetElementIds().Count,
            'timings': dict(collect.last_timings)
        }

    def _discover(self, doc, uidoc, request):
        action, scope, category_ids = request[0], request[1], request[2]
        ids = collect.scope_element_ids(doc, uidoc, scope)
        wanted = set(category_ids)
        filtered_ids = [eid for eid in ids
                        if unicode(id_int(doc.GetElement(eid).Category.Id)) in wanted]
        specs = collect.discover_parameters(doc, filtered_ids, 'instances')
        return {
            'specs': specs,
            'category_ids': category_ids,
            'scope': scope,
            'timings': dict(collect.last_timings)
        }

    def _run_filter(self, doc, uidoc, request):
        # request: ('run', scope, category_ids, rule_set, rule_column_ids)
        action, scope, category_ids, rule_set, rule_column_ids = request
        ids = collect.scope_element_ids(doc, uidoc, scope)
        wanted = set(category_ids)
        filtered_ids = [eid for eid in ids
                        if unicode(id_int(doc.GetElement(eid).Category.Id)) in wanted]

        total_elements = len(filtered_ids)
        if total_elements == 0:
            return {
                'rows': [],
                'matched_count': 0,
                'total_count': 0,
                'specs': [],
                'problems': []
            }

        # Discover specs for these categories
        all_specs = collect.discover_parameters(doc, filtered_ids, 'instances')
        specs_by_col = dict((dl_logic.column_id(s), s) for s in all_specs)

        # Parse number values in the rule set on the Revit API thread using doc.GetUnits()
        parsed_rule_set, parse_problems = self._parse_numbers_in_set(doc, rule_set, specs_by_col)
        if parse_problems:
            return {
                'rows': [],
                'matched_count': 0,
                'total_count': total_elements,
                'specs': all_specs,
                'problems': parse_problems
            }

        # Validate the set
        validation_problems = sf_logic.validate_set(parsed_rule_set, specs_by_col)
        if validation_problems:
            return {
                'rows': [],
                'matched_count': 0,
                'total_count': total_elements,
                'specs': all_specs,
                'problems': validation_problems
            }

        # Collect rows using only columns used in rules
        used_cols = sf_logic.rule_set_columns(parsed_rule_set)
        rule_specs = [specs_by_col[col] for col in used_cols if col in specs_by_col]

        raw_rows = collect.read_rows(doc, filtered_ids, rule_specs, 'instances')

        # Evaluate rules over detached rows
        matched_rows = [row for row in raw_rows
                        if sf_logic.evaluate(row, parsed_rule_set, specs_by_col)]

        return {
            'rows': matched_rows,
            'matched_count': len(matched_rows),
            'total_count': total_elements,
            'specs': all_specs,
            'used_columns': used_cols,
            'problems': []
        }

    def _parse_numbers_in_set(self, doc, item, specs_by_col):
        """Recursively parse user-entered numbers into float internal values."""
        if not isinstance(item, dict):
            return item, []

        problems = []
        if 'items' in item:
            new_items = []
            for child in item.get('items', []):
                new_child, child_problems = self._parse_numbers_in_set(doc, child, specs_by_col)
                new_items.append(new_child)
                problems.extend(child_problems)
            return {'join': item.get('join', 'and'), 'items': new_items}, problems

        # Single rule
        col = item.get('column_id') or item.get('column')
        op = item.get('operator')
        val = item.get('value')
        spec = specs_by_col.get(col)
        new_val = val

        if spec and sf_logic.spec_storage_type(spec) == 'number':
            if sf_logic.operator_requires_value(op):
                success, parsed = parse_number_value(doc, spec, val)
                if not success:
                    problems.append(u"Value '{0}' on '{1}' cannot be parsed: {2}".format(
                        val, spec.get('name', col), parsed))
                else:
                    new_val = parsed

        return {'column_id': col, 'operator': op, 'value': new_val}, problems

    def _model_action(self, doc, uidoc, action, unique_ids):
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
            tx = DB.Transaction(doc, 'Smart Filter: Isolate')
            try:
                tx.Start()
                view.IsolateElementsTemporary(ids)
                commit(tx)
            except Exception:
                safe_rollback(tx)
                raise
        elif action == 'section_box':
            view = self._section_box(doc, bounds)
            try:
                uidoc.RequestViewChange(view)
            except Exception as ex:
                return {'message': u'Section box committed; view activation failed: {0}'.format(unicode(ex))}

        return {
            'action': action,
            'count': len(elements),
            'message': u'{0}: {1:,} elements · skipped {2} missing, {3} types, {4} without geometry'.format(
                action.replace('_', ' ').title(), len(elements), missing, types, geometryless)
        }

    def _check_view_owner(self, doc, view):
        if doc.IsWorkshared and DB.WorksharingUtils.GetCheckoutStatus(doc, view.Id) == DB.CheckoutStatus.OwnedByOtherUser:
            raise ValueError('The view is owned by another user')

    def _section_box(self, doc, bounds):
        points = []
        for box in bounds:
            for x in (box.Min.X, box.Max.X):
                for y in (box.Min.Y, box.Max.Y):
                    for z in (box.Min.Z, box.Max.Z):
                        points.append(box.Transform.OfPoint(DB.XYZ(x, y, z)))
        low = DB.XYZ(min(p.X for p in points) - 1, min(p.Y for p in points) - 1, min(p.Z for p in points) - 1)
        high = DB.XYZ(max(p.X for p in points) + 1, max(p.Y for p in points) + 1, max(p.Z for p in points) + 1)

        view = next((v for v in DB.FilteredElementCollector(doc).OfClass(DB.View3D)
                     if not v.IsTemplate and v.Name == 'Smart Filter'), None)
        if view is not None:
            self._check_view_owner(doc, view)

        tx = DB.Transaction(doc, 'Smart Filter: Section Box')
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
                view.Name = 'Smart Filter'
            box = DB.BoundingBoxXYZ()
            box.Min, box.Max = low, high
            view.SetSectionBox(box)
            view.IsSectionBoxActive = True
            commit(tx)
        except Exception:
            safe_rollback(tx)
            raise
        return view

    def _get_views_for_hide(self, doc, active_view):
        """Collect project views of same kind with types for the hide dialog."""
        views_collector = DB.FilteredElementCollector(doc).OfClass(DB.View)
        active_family = None
        if hasattr(active_view, 'ViewType'):
            active_family = str(active_view.ViewType)

        views_data = []
        for v in views_collector:
            if v.IsTemplate:
                continue
            v_type_str = str(v.ViewType) if hasattr(v, 'ViewType') else ''
            # Views of the same general kind (or all model views)
            has_template = v.ViewTemplateId != DB.ElementId.InvalidElementId
            template_name = u''
            if has_template:
                tmpl = doc.GetElement(v.ViewTemplateId)
                if tmpl:
                    template_name = _text(tmpl.Name)

            views_data.append({
                'id': _text(id_int(v.Id)),
                'name': _text(v.Name),
                'view_type': v_type_str,
                'is_same_kind': v_type_str == active_family if active_family else True,
                'has_template': has_template,
                'template_name': template_name
            })

        views_data.sort(key=lambda item: (not item['is_same_kind'], item['view_type'], item['name'].lower()))
        return {'views': views_data, 'active_type': active_family or ''}

    def _hide_in_views(self, doc, unique_ids, view_id_strings, action_mode):
        """Hide or unhide elements in selected views in one transaction."""
        element_ids = []
        for uid in set(unique_ids):
            elem = doc.GetElement(uid)
            if elem is not None and not isinstance(elem, DB.ElementType):
                element_ids.append(elem.Id)

        if not element_ids:
            return {'message': u'No eligible elements to hide/unhide', 'skipped_views': []}

        e_id_list = List[DB.ElementId](element_ids)
        tx = DB.Transaction(doc, 'Smart Filter: Hide in views')
        skipped_views = []
        modified_count = 0

        try:
            tx.Start()
            for vid_str in view_id_strings:
                view = doc.GetElement(make_id(vid_str))
                if view is None or view.IsTemplate:
                    continue

                if doc.IsWorkshared and DB.WorksharingUtils.GetCheckoutStatus(doc, view.Id) == DB.CheckoutStatus.OwnedByOtherUser:
                    skipped_views.append(u'{0} (owned by other user)'.format(_text(view.Name)))
                    continue

                # Check if a view template controls visibility
                if view.ViewTemplateId != DB.ElementId.InvalidElementId:
                    skipped_views.append(u'{0} (controlled by view template)'.format(_text(view.Name)))
                    continue

                try:
                    if action_mode == 'unhide':
                        view.UnhideElements(e_id_list)
                    else:
                        # Only hide elements that can be hidden in this view
                        hideable = List[DB.ElementId]()
                        for eid in element_ids:
                            el = doc.GetElement(eid)
                            if el and el.CanBeHidden(view):
                                hideable.Add(eid)
                        if hideable.Count > 0:
                            view.HideElements(hideable)
                    modified_count += 1
                except Exception as ex:
                    skipped_views.append(u'{0} ({1})'.format(_text(view.Name), unicode(ex)))

            commit(tx)
        except Exception:
            safe_rollback(tx)
            raise

        msg = u'{0} elements in {1} {2}'.format(
            u'Hid' if action_mode == 'hide' else u'Unhid',
            modified_count,
            u'view' if modified_count == 1 else u'views'
        )
        if skipped_views:
            msg += u' · Skipped {0} views'.format(len(skipped_views))

        return {
            'message': msg,
            'modified_count': modified_count,
            'skipped_views': skipped_views
        }

    def _save_selection_set(self, doc, unique_ids, name, overwrite):
        """Save elements as a named Revit SelectionFilterElement."""
        name = _text(name).strip()
        if not name:
            raise ValueError('Selection set name cannot be empty')

        existing = next((f for f in DB.FilteredElementCollector(doc).OfClass(DB.SelectionFilterElement)
                         if _text(f.Name) == name), None)

        if existing is not None and not overwrite:
            return {'exists': True, 'name': name}

        element_ids = []
        for uid in set(unique_ids):
            elem = doc.GetElement(uid)
            if elem is not None and not isinstance(elem, DB.ElementType):
                element_ids.append(elem.Id)

        if not element_ids:
            raise ValueError('No eligible elements to save in selection set')

        e_id_list = List[DB.ElementId](element_ids)
        tx = DB.Transaction(doc, 'Smart Filter: Save selection set')
        try:
            tx.Start()
            if existing is not None:
                existing.SetElementIds(e_id_list)
                filter_elem = existing
            else:
                filter_elem = DB.SelectionFilterElement.Create(doc, name)
                filter_elem.SetElementIds(e_id_list)
            commit(tx)
        except Exception:
            safe_rollback(tx)
            raise

        return {
            'exists': False,
            'name': name,
            'count': len(element_ids),
            'message': u"Selection set '{0}' saved ({1} elements)".format(name, len(element_ids))
        }

    def subscribe(self, uiapp):
        uiapp.Application.DocumentClosing += self.UIe_document_closing
        self._subscriptions.append(('document', uiapp.Application))
        uiapp.ViewActivated += self.UIe_view_activated
        self._subscriptions.append(('view', uiapp))

    def UIe_document_closing(self, sender, args):
        try:
            if document_key(args.Document) == self.doc_key:
                self._close_window(u'Document closing — Smart Filter closed')
        except Exception:
            self._log()

    def UIe_view_activated(self, sender, args):
        try:
            if document_key(args.Document) != self.doc_key:
                self._close_window(u'Active document changed — Smart Filter closed')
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
