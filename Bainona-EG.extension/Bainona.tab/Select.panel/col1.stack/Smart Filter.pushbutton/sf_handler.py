# -*- coding: utf-8 -*-
"""Smart Filter Revit boundary. Modeless ExternalEvent queue and model operations.

Bootstrap identity/selection is read in ribbon command API context.
All collections, number unit parsing, and model transactions run in Execute.
"""
import re
from collections import deque
import traceback

from Autodesk.Revit import DB
from Autodesk.Revit.UI import IExternalEventHandler, ExternalEventRequest
from System import Action
from System.Collections.Generic import List

from bainona import data_link_collect as collect
from bainona import data_link_logic as dl_logic
from bainona import smart_filter_logic as sf_logic
from bainona import smart_filter_visualize as sf_vis
from bainona import smart_filter_contains as sf_cont
from bainona.ids import id_int, make_id
from bainona.transactions import commit, assimilate, safe_rollback, CommitFailed, TransactionStatus


def _param_key(param):
    """Same identity scheme as data_link_collect: builtin id / GUID / parameter id."""
    if param.IsShared:
        return u'guid:' + unicode(param.GUID).lower()
    pid = id_int(param.Id)
    return (u'builtin:' if pid < 0 else u'parameter:') + unicode(pid)


def _param_by_key(doc, element, key):
    from System import Enum, Guid
    kind, identity = key.split(':', 1)
    if kind == 'builtin':
        return element.get_Parameter(Enum.ToObject(DB.BuiltInParameter, int(identity)))
    if kind == 'guid':
        return element.get_Parameter(Guid(identity))
    pe = doc.GetElement(make_id(identity))
    return element.get_Parameter(pe.GetDefinition()) if isinstance(pe, DB.ParameterElement) else None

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

    def _report_failures(self, failures):
        if not failures or not self.output:
            return
        table_data = []
        for kind in sorted(failures.keys()):
            info = failures[kind]
            cnt = info.get('count', 0)
            ex_ids = u', '.join(_text(x) for x in info.get('example_ids', []))
            first_err = _text(info.get('first_error', u''))
            table_data.append([_text(kind), cnt, ex_ids, first_err])

        columns = [u'Kind', u'Count', u'Example IDs', u'First Error']
        title = u'Smart Filter -- Unevaluated Elements'
        try:
            if hasattr(self.output, 'print_table'):
                self.output.print_table(table_data=table_data, columns=columns, title=title)
            elif hasattr(self.output, 'print_md'):
                lines = [
                    u'### {0}'.format(title),
                    u'| {0} |'.format(u' | '.join(columns)),
                    u'| {0} |'.format(u' | '.join([u'---'] * len(columns)))
                ]
                for row in table_data:
                    lines.append(u'| {0} |'.format(u' | '.join(unicode(c) for c in row)))
                self.output.print_md(u'\n'.join(lines))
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
            elif action == 'get_views_for_vis':
                result = self._get_views_for_hide(doc, uidoc.ActiveView)
            elif action == 'visualize_load':
                result = self._visualize_load(doc, uidoc, request)
            elif action == 'visualize_apply':
                result = self._visualize_apply(doc, uidoc, request)
            elif action == 'visualize_clear':
                result = self._visualize_clear(doc, uidoc, request)
            elif action == 'visualize_legend':
                result = self._visualize_legend(doc, uidoc, request)
            elif action == 'contains_load':
                result = self._contains_load(doc, uidoc, request)
            elif action == 'contains_write_parameter':
                result = self._contains_write_parameter(doc, request)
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
        filtered_ids = []
        candidate_failures = {}
        for eid in ids:
            try:
                el = doc.GetElement(eid)
                if el is None:
                    continue
                cat = getattr(el, 'Category', None)
                if cat and unicode(id_int(cat.Id)) in wanted:
                    filtered_ids.append(eid)
            except Exception as ex:
                sf_logic.record_failure(candidate_failures, u'collecting candidates', id_int(eid), unicode(ex))

        total_elements = len(filtered_ids)
        if total_elements == 0:
            failed_count = sum(f['count'] for f in candidate_failures.values())
            if failed_count > 0:
                self._report_failures(candidate_failures)
            return {
                'rows': [],
                'matched_count': 0,
                'total_count': 0,
                'failed_count': failed_count,
                'failures': candidate_failures,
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
        eval_result = sf_logic.evaluate_rows(raw_rows, parsed_rule_set, specs_by_col)
        matched_rows = eval_result.matches
        failures = dict(eval_result.failures)
        failed_count = eval_result.failure_count

        if candidate_failures:
            for k, v in candidate_failures.items():
                if k in failures:
                    failures[k]['count'] += v['count']
                    for ex_id in v['example_ids']:
                        if len(failures[k]['example_ids']) < 5 and ex_id not in failures[k]['example_ids']:
                            failures[k]['example_ids'].append(ex_id)
                else:
                    failures[k] = v
                failed_count += v['count']

        if failed_count > 0:
            self._report_failures(failures)

        return {
            'rows': matched_rows,
            'matched_count': len(matched_rows),
            'total_count': total_elements,
            'failed_count': failed_count,
            'failures': failures,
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

    def _resolve_target_elements(self, doc, uidoc, scope, category_ids, unique_ids=None):
        """Resolve eligible model element instances from unique_ids or scope."""
        if unique_ids:
            elements = []
            for uid in set(unique_ids):
                el = doc.GetElement(uid)
                if el is not None and not isinstance(el, DB.ElementType):
                    elements.append(el)
            return elements

        ids = collect.scope_element_ids(doc, uidoc, scope)
        wanted = set(category_ids) if category_ids else None
        elements = []
        for eid in ids:
            el = doc.GetElement(eid)
            if el is not None and not isinstance(el, DB.ElementType):
                if wanted:
                    cat = getattr(el, 'Category', None)
                    if cat and unicode(id_int(cat.Id)) in wanted:
                        elements.append(el)
                else:
                    elements.append(el)
        return elements

    def _get_solid_fill_pattern_id(self, doc):
        """Find solid fill pattern element ID with fallback to IsSolidFill search."""
        try:
            fp = DB.FillPatternElement.GetFillPatternElementByName(
                doc, DB.FillPatternTarget.Drafting, '<Solid fill>')
            if fp is not None:
                return fp.Id
        except Exception:
            pass
        try:
            for elem in DB.FilteredElementCollector(doc).OfClass(DB.FillPatternElement):
                pat = elem.GetFillPattern()
                if pat is not None and getattr(pat, 'IsSolidFill', False):
                    return elem.Id
        except Exception:
            pass
        return DB.ElementId.InvalidElementId

    def _is_view_template_vg_locked(self, view, doc):
        """Check whether a view's assigned view template locks V/G overrides."""
        if not hasattr(view, 'ViewTemplateId') or view.ViewTemplateId == DB.ElementId.InvalidElementId:
            return False
        template = doc.GetElement(view.ViewTemplateId)
        if template is None:
            return False
        try:
            non_controlled = template.GetNonControlledTemplateParameterIds()
            vg_model_id = DB.ElementId(DB.BuiltInParameter.VIS_GRAPHICS_MODEL)
            if vg_model_id in non_controlled:
                return False
            return True
        except Exception:
            return True

    def _visualize_load(self, doc, uidoc, request):
        # request: ('visualize_load', scope, category_ids, unique_ids, column_id)
        action, scope, category_ids, unique_ids, column_id = request
        elements = self._resolve_target_elements(doc, uidoc, scope, category_ids, unique_ids)
        if not elements or not column_id:
            return {'distinct_items': [], 'column_id': column_id, 'target_count': 0, 'failed_count': 0, 'failures': {}}

        sample_ids = [e.Id for e in elements[:100]]
        specs = collect.discover_parameters(doc, sample_ids, 'instances')
        rule_specs = [s for s in specs if dl_logic.column_id(s) == column_id]
        element_ids = [e.Id for e in elements]
        raw_rows = collect.read_rows(doc, element_ids, rule_specs, 'instances')
        vis_failures = {}
        valid_rows = []
        for r in raw_rows:
            if r.get('error'):
                sf_logic.record_failure(vis_failures, u'visualize value read', r.get('element_id'), r.get('error'))
            else:
                valid_rows.append(r)
        if vis_failures:
            self._report_failures(vis_failures)
        distinct_items = sf_vis.build_distinct_values_list(valid_rows, column_id, specs)

        return {
            'distinct_items': distinct_items,
            'column_id': column_id,
            'target_count': len(elements),
            'failed_count': sum(f['count'] for f in vis_failures.values()),
            'failures': vis_failures
        }

    def _visualize_apply(self, doc, uidoc, request):
        # request: ('visualize_apply', target_view_ids, val_color_map, column_id, unique_ids, scope, category_ids, color_lines, halftone_others)
        target_view_ids = request[1]
        val_color_map = request[2]
        column_id = request[3]
        unique_ids = request[4]
        scope = request[5]
        category_ids = request[6]
        color_lines = bool(request[7])
        halftone_others = bool(request[8])

        elements = self._resolve_target_elements(doc, uidoc, scope, category_ids, unique_ids)
        if not elements:
            raise ValueError('No eligible elements to colour')

        sample_ids = [e.Id for e in elements[:100]]
        specs = collect.discover_parameters(doc, sample_ids, 'instances')
        rule_specs = [s for s in specs if dl_logic.column_id(s) == column_id]
        element_ids = [e.Id for e in elements]
        raw_rows = collect.read_rows(doc, element_ids, rule_specs, 'instances')

        elem_color_map = {}
        vis_failures = {}
        for r in raw_rows:
            if r.get('error'):
                sf_logic.record_failure(vis_failures, u'visualize value read', r.get('element_id'), r.get('error'))
                continue
            uid = r.get('unique_id')
            val = dl_logic.cell_text(r, column_id) or dl_logic.BLANK
            color_hex = val_color_map.get(val, sf_vis.BLANK_COLOR if val == dl_logic.BLANK else '#1D63B8')
            elem = doc.GetElement(uid)
            if elem is not None:
                elem_color_map[elem.Id] = color_hex

        if vis_failures:
            self._report_failures(vis_failures)

        if target_view_ids == ['active'] or not target_view_ids:
            views = [uidoc.ActiveView]
        else:
            views = [doc.GetElement(make_id(vid)) for vid in target_view_ids if doc.GetElement(make_id(vid)) is not None]

        solid_id = self._get_solid_fill_pattern_id(doc)
        tx = DB.Transaction(doc, 'Smart Filter: Visualize')
        skipped_views = []
        modified_views = 0
        total_applied = 0

        try:
            tx.Start()
            for view in views:
                if view is None or view.IsTemplate:
                    continue
                if doc.IsWorkshared and DB.WorksharingUtils.GetCheckoutStatus(doc, view.Id) == DB.CheckoutStatus.OwnedByOtherUser:
                    skipped_views.append(u"{0} (owned by other user)".format(view.Name))
                    continue
                if self._is_view_template_vg_locked(view, doc):
                    skipped_views.append(u"{0} (view template locks V/G)".format(view.Name))
                    continue

                coloured_ids = []
                for eid, hex_code in elem_color_map.items():
                    r, g, b = sf_vis.hex_to_rgb(hex_code)
                    color = DB.Color(r, g, b)
                    ogs = DB.OverrideGraphicSettings()
                    if hasattr(ogs, 'SetSurfaceForegroundPatternId') and solid_id != DB.ElementId.InvalidElementId:
                        ogs.SetSurfaceForegroundPatternId(solid_id)
                        ogs.SetSurfaceForegroundPatternColor(color)
                    if hasattr(ogs, 'SetCutForegroundPatternId') and solid_id != DB.ElementId.InvalidElementId:
                        ogs.SetCutForegroundPatternId(solid_id)
                        ogs.SetCutForegroundPatternColor(color)
                    if hasattr(ogs, 'SetProjectionFillPatternId') and solid_id != DB.ElementId.InvalidElementId:
                        ogs.SetProjectionFillPatternId(solid_id)
                        ogs.SetProjectionFillColor(color)
                    if hasattr(ogs, 'SetCutFillPatternId') and solid_id != DB.ElementId.InvalidElementId:
                        ogs.SetCutFillPatternId(solid_id)
                        ogs.SetCutFillColor(color)
                    if color_lines and hasattr(ogs, 'SetProjectionLineColor'):
                        ogs.SetProjectionLineColor(color)

                    view.SetElementOverrides(eid, ogs)
                    coloured_ids.append(id_int(eid))

                if halftone_others:
                    target_id_set = set(elem_color_map.keys())
                    collector = DB.FilteredElementCollector(doc, view.Id).WhereElementIsNotElementType()
                    for ve in collector:
                        if ve.Id not in target_id_set and not isinstance(ve, DB.ElementType):
                            if hasattr(ve, 'CanBeHidden') and ve.CanBeHidden(view):
                                hogs = DB.OverrideGraphicSettings()
                                hogs.SetHalftone(True)
                                view.SetElementOverrides(ve.Id, hogs)
                                coloured_ids.append(id_int(ve.Id))

                sf_vis.record_view_overrides(unicode(id_int(view.Id)), coloured_ids)
                modified_views += 1
                total_applied += len(coloured_ids)

            commit(tx)
        except Exception:
            safe_rollback(tx)
            raise

        msg = u"Coloured {0:,} elements in {1} view(s)".format(len(elem_color_map), modified_views)
        if skipped_views:
            msg += u" · Skipped: {0}".format(u", ".join(skipped_views))

        return {
            'message': msg,
            'applied_count': total_applied,
            'modified_views': modified_views,
            'skipped_views': skipped_views
        }

    def _visualize_clear(self, doc, uidoc, request):
        target_view_ids = request[1] if len(request) > 1 else None
        records = sf_vis.load_visualize_records()
        views_dict = records.get('views', {})
        if not views_dict:
            return {'message': u'No recorded coloured views to clear'}

        if target_view_ids == ['active'] or not target_view_ids:
            active_id_str = unicode(id_int(uidoc.ActiveView.Id))
            views_to_clear = [active_id_str] if active_id_str in views_dict else list(views_dict.keys())
        else:
            views_to_clear = [unicode(vid) for vid in target_view_ids if unicode(vid) in views_dict]

        if not views_to_clear:
            return {'message': u'No coloured elements recorded in target view(s)'}

        tx = DB.Transaction(doc, 'Smart Filter: Clear colours')
        cleared_count = 0
        cleared_views = 0
        skipped_views = []

        try:
            tx.Start()
            for vid_str in views_to_clear:
                view = doc.GetElement(make_id(vid_str))
                if view is None or view.IsTemplate:
                    continue
                if self._is_view_template_vg_locked(view, doc):
                    skipped_views.append(u"{0} (view template locks V/G)".format(view.Name))
                    continue

                elem_ids = views_dict.get(vid_str, [])
                empty_ogs = DB.OverrideGraphicSettings()
                view_cleared = 0
                for eid_num in elem_ids:
                    try:
                        eid = make_id(eid_num)
                        view.SetElementOverrides(eid, empty_ogs)
                        view_cleared += 1
                    except Exception:
                        pass

                cleared_count += view_cleared
                cleared_views += 1
                sf_vis.clear_view_overrides([vid_str])

            commit(tx)
        except Exception:
            safe_rollback(tx)
            raise

        msg = u"Reset colour overrides on {0:,} elements across {1} view(s)".format(cleared_count, cleared_views)
        if skipped_views:
            msg += u" · Skipped: {0}".format(u", ".join(skipped_views))
        return {'message': msg, 'cleared_count': cleared_count}

    def _visualize_legend(self, doc, uidoc, request):
        column_name = request[1]
        color_items = request[2]

        drafting_vft = next((vft for vft in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType)
                             if vft.ViewFamily == DB.ViewFamily.Drafting), None)
        if drafting_vft is None:
            raise ValueError('No Drafting ViewFamilyType found in project')

        clean_col = re.sub(r'[{}\[\];:<>\?`~\\|]', '', column_name).strip() or 'Parameter'
        base_name = u"Smart Filter Legend - {0}".format(clean_col)
        view_name = base_name
        existing_names = set(v.Name for v in DB.FilteredElementCollector(doc).OfClass(DB.ViewDrafting))
        idx = 1
        while view_name in existing_names:
            view_name = u"{0} ({1})".format(base_name, idx)
            idx += 1

        solid_pattern_id = self._get_solid_fill_pattern_id(doc)
        text_type_id = doc.GetDefaultElementTypeId(DB.ElementTypeGroup.TextNoteType)

        tx = DB.Transaction(doc, 'Smart Filter: Create legend')
        try:
            tx.Start()
            drafting_view = DB.ViewDrafting.Create(doc, drafting_vft.Id)
            drafting_view.Name = view_name

            existing_frts = dict((f.Name, f) for f in DB.FilteredElementCollector(doc).OfClass(DB.FilledRegionType))
            base_frt = DB.FilteredElementCollector(doc).OfClass(DB.FilledRegionType).FirstElement()

            y_pos = 0.0
            swatch_width = 0.5
            swatch_height = 0.25
            row_step = 0.45

            for item in color_items:
                hex_code = sf_vis.normalize_hex(item.get('color', '#1D63B8')).upper()
                r, g, b = sf_vis.hex_to_rgb(hex_code)
                color = DB.Color(r, g, b)
                frt_name = u"SF {0}".format(hex_code)

                frt = existing_frts.get(frt_name)
                if frt is None and base_frt is not None:
                    frt = base_frt.Duplicate(frt_name)
                    if hasattr(frt, 'ForegroundPatternColor'):
                        frt.ForegroundPatternColor = color
                    if hasattr(frt, 'ForegroundPatternId') and solid_pattern_id != DB.ElementId.InvalidElementId:
                        frt.ForegroundPatternId = solid_pattern_id
                    if hasattr(frt, 'Color'):
                        frt.Color = color
                    if hasattr(frt, 'FillPatternId') and solid_pattern_id != DB.ElementId.InvalidElementId:
                        frt.FillPatternId = solid_pattern_id
                    existing_frts[frt_name] = frt

                if frt is not None:
                    p1 = DB.XYZ(0.0, y_pos, 0.0)
                    p2 = DB.XYZ(swatch_width, y_pos, 0.0)
                    p3 = DB.XYZ(swatch_width, y_pos - swatch_height, 0.0)
                    p4 = DB.XYZ(0.0, y_pos - swatch_height, 0.0)
                    loop = DB.CurveLoop()
                    loop.Append(DB.Line.CreateBound(p1, p2))
                    loop.Append(DB.Line.CreateBound(p2, p3))
                    loop.Append(DB.Line.CreateBound(p3, p4))
                    loop.Append(DB.Line.CreateBound(p4, p1))
                    loops = List[DB.CurveLoop]([loop])
                    DB.FilledRegion.Create(doc, frt.Id, drafting_view.Id, loops)

                val = _text(item.get('value', u''))
                cnt = item.get('count', 0)
                text_str = u"{0} ({1:,})".format(val, cnt) if cnt else val
                text_pt = DB.XYZ(swatch_width + 0.15, y_pos - swatch_height * 0.5, 0.0)
                DB.TextNote.Create(doc, drafting_view.Id, text_pt, text_str, text_type_id)

                y_pos -= row_step

            commit(tx)
            try:
                uidoc.RequestViewChange(drafting_view)
            except Exception:
                pass
        except Exception:
            safe_rollback(tx)
            raise

        return {
            'message': u"Created drafting legend view '{0}' with {1} entries".format(view_name, len(color_items)),
            'view_name': view_name
        }

    def _contains_load(self, doc, uidoc, request):
        # request: ('contains_load', container_kind, scope, category_ids, unique_ids)
        container_kind = request[1]
        scope = request[2]
        category_ids = request[3]
        unique_ids = request[4]

        target_elements = self._resolve_target_elements(doc, uidoc, scope, category_ids, unique_ids)

        view = uidoc.ActiveView
        phase = None
        phase_param = view.get_Parameter(DB.BuiltInParameter.VIEW_PHASE) if view else None
        if phase_param and phase_param.AsElementId() != DB.ElementId.InvalidElementId:
            phase = doc.GetElement(phase_param.AsElementId())
        if phase is None:
            phases = list(doc.Phases)
            if phases:
                phase = phases[-1]

        containers_data = []
        areas_data = []
        scope_boxes_data = []

        if container_kind == 'rooms':
            rooms = DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_Rooms).WhereElementIsNotElementType()
            for r in rooms:
                if r.Location is not None and getattr(r, 'Area', 0) > 0:
                    containers_data.append({
                        'id': unicode(id_int(r.Id)),
                        'number': _text(r.Number),
                        'name': _text(r.Name)
                    })
        elif container_kind == 'spaces':
            spaces = DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_MEPSpaces).WhereElementIsNotElementType()
            for s in spaces:
                if s.Location is not None and getattr(s, 'Area', 0) > 0:
                    containers_data.append({
                        'id': unicode(id_int(s.Id)),
                        'number': _text(s.Number),
                        'name': _text(s.Name)
                    })
        elif container_kind == 'areas':
            areas = DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_Areas).WhereElementIsNotElementType()
            opt = DB.SpatialElementBoundaryOptions()
            for a in areas:
                if a.Location is not None and getattr(a, 'Area', 0) > 0:
                    loops = a.GetBoundarySegments(opt)
                    outer_loops = []
                    inner_loops = []
                    if loops:
                        for idx, seg_loop in enumerate(loops):
                            poly = []
                            for seg in seg_loop:
                                c = seg.GetCurve()
                                for p in c.Tessellate():
                                    poly.append((p.X, p.Y))
                            if idx == 0:
                                outer_loops.append(poly)
                            else:
                                inner_loops.append(poly)
                    level = doc.GetElement(a.LevelId) if hasattr(a, 'LevelId') else None
                    elev = level.Elevation if level and hasattr(level, 'Elevation') else 0.0
                    adata = {
                        'id': unicode(id_int(a.Id)),
                        'number': _text(a.Number),
                        'name': _text(a.Name),
                        'outer_loops': outer_loops,
                        'inner_loops': inner_loops,
                        'elevation': elev
                    }
                    areas_data.append(adata)
                    containers_data.append({
                        'id': adata['id'],
                        'number': adata['number'],
                        'name': adata['name']
                    })
        elif container_kind == 'scope_boxes':
            sboxes = DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_VolumeOfInterest).WhereElementIsNotElementType()
            for sb in sboxes:
                box = sb.get_BoundingBox(None)
                if box is None:
                    continue
                trans = {
                    'origin': (box.Transform.Origin.X, box.Transform.Origin.Y, box.Transform.Origin.Z),
                    'basis_x': (box.Transform.BasisX.X, box.Transform.BasisX.Y, box.Transform.BasisX.Z),
                    'basis_y': (box.Transform.BasisY.X, box.Transform.BasisY.Y, box.Transform.BasisY.Z),
                    'basis_z': (box.Transform.BasisZ.X, box.Transform.BasisZ.Y, box.Transform.BasisZ.Z),
                }
                sbdata = {
                    'id': unicode(id_int(sb.Id)),
                    'number': u'',
                    'name': _text(sb.Name),
                    'box_min': (box.Min.X, box.Min.Y, box.Min.Z),
                    'box_max': (box.Max.X, box.Max.Y, box.Max.Z),
                    'transform': trans
                }
                scope_boxes_data.append(sbdata)
                containers_data.append({
                    'id': sbdata['id'],
                    'number': u'',
                    'name': sbdata['name']
                })

        container_counts = {}
        element_rows = []
        contains_failures = {}

        for el in target_elements:
            try:
                loc = el.Location
                loc_point = (loc.Point.X, loc.Point.Y, loc.Point.Z) if hasattr(loc, 'Point') and loc.Point is not None else None
                loc_curve = None
                if loc_point is None and hasattr(loc, 'Curve') and loc.Curve is not None:
                    c = loc.Curve
                    p0, p1 = c.GetEndPoint(0), c.GetEndPoint(1)
                    loc_curve = ((p0.X, p0.Y, p0.Z), (p1.X, p1.Y, p1.Z))
                box = el.get_BoundingBox(None)
                bbox = ((box.Min.X, box.Min.Y, box.Min.Z), (box.Max.X, box.Max.Y, box.Max.Z)) if box else None

                pt_coords = sf_cont.compute_element_test_point(loc_point, loc_curve, bbox)
                matched = None

                if pt_coords is not None:
                    pt_xyz = DB.XYZ(pt_coords[0], pt_coords[1], pt_coords[2])
                    if container_kind == 'rooms':
                        room = doc.GetRoomAtPoint(pt_xyz, phase) if phase else doc.GetRoomAtPoint(pt_xyz)
                        if room is not None and getattr(room, 'Area', 0) > 0:
                            matched = {'id': unicode(id_int(room.Id)), 'number': _text(room.Number), 'name': _text(room.Name)}
                    elif container_kind == 'spaces':
                        space = doc.GetSpaceAtPoint(pt_xyz, phase) if phase else doc.GetSpaceAtPoint(pt_xyz)
                        if space is not None and getattr(space, 'Area', 0) > 0:
                            matched = {'id': unicode(id_int(space.Id)), 'number': _text(space.Number), 'name': _text(space.Name)}
                    elif container_kind == 'areas':
                        matched = sf_cont.match_point_to_area(pt_coords, areas_data)
                    elif container_kind == 'scope_boxes':
                        matched = sf_cont.match_point_to_scope_box(pt_coords, scope_boxes_data)
            except Exception as ex:
                sf_logic.record_failure(contains_failures, u'Contains / room lookup', id_int(el.Id), unicode(ex))
                continue

            cid = matched['id'] if matched else u''
            cnum = matched.get('number', u'') if matched else u''
            cname = matched['name'] if matched else sf_cont.NONE_CONTAINER

            if cid:
                container_counts[cid] = container_counts.get(cid, 0) + 1

            cat_name = el.Category.Name if el.Category else u''
            fam_name = u''
            type_name = u''
            type_id = el.GetTypeId() if hasattr(el, 'GetTypeId') else DB.ElementId.InvalidElementId
            if type_id != DB.ElementId.InvalidElementId:
                typ = doc.GetElement(type_id)
                if typ is not None:
                    type_name = _text(typ.Name)
                    if hasattr(typ, 'FamilyName'):
                        fam_name = _text(typ.FamilyName)

            element_rows.append({
                'unique_id': el.UniqueId,
                'element_id': unicode(id_int(el.Id)),
                'category': cat_name,
                'family': fam_name,
                'type': type_name,
                'container_id': cid,
                'container_number': cnum,
                'container_name': cname,
            })

        for c in containers_data:
            c['count'] = container_counts.get(c['id'], 0)

        # Discover writable text instance parameters. Labels shown in the window
        # map to identity keys (builtin id / GUID / parameter id); the write
        # never looks a parameter up by name (same-name parameters exist).
        found = {}
        for el in target_elements[:50]:
            for p in el.Parameters:
                if (p.Definition is not None and not p.IsReadOnly
                        and p.StorageType == DB.StorageType.String):
                    found.setdefault(_param_key(p), _text(p.Definition.Name))
        names = [n for n in found.values()]
        labels = {}
        for key, name in found.items():
            label = name if names.count(name) == 1 else u'{0} [{1}]'.format(name, key)
            labels[label] = key
        self._contains_param_keys = labels
        sorted_params = sorted(labels.keys())

        if contains_failures:
            self._report_failures(contains_failures)

        return {
            'containers': containers_data,
            'element_rows': element_rows,
            'writable_params': sorted_params,
            'target_count': len(target_elements),
            'failed_count': sum(f['count'] for f in contains_failures.values()),
            'failures': contains_failures
        }

    def _contains_write_parameter(self, doc, request):
        target_uids = request[1]
        matches_by_uid = request[2]
        param_name = request[3]
        token_pattern = request[4]

        key = getattr(self, '_contains_param_keys', {}).get(param_name)
        if not key:
            raise ValueError(u'Run Contains again: the parameter list is out of date')

        tg = DB.TransactionGroup(doc, 'Smart Filter: Write Container Parameter')
        tg.Start()
        written_count = 0
        skipped_owned = 0
        skipped_readonly = 0
        failed_count = 0
        read_back_ok = 0

        batch_size = 100
        try:
            for i in range(0, len(target_uids), batch_size):
                chunk = target_uids[i:i + batch_size]
                tx = DB.Transaction(doc, 'Smart Filter: Write container batch')
                chunk_written, chunk_ok = 0, 0
                try:
                    tx.Start()
                    for uid in chunk:
                        el = doc.GetElement(uid)
                        if el is None:
                            continue
                        if doc.IsWorkshared and DB.WorksharingUtils.GetCheckoutStatus(doc, el.Id) == DB.CheckoutStatus.OwnedByOtherUser:
                            skipped_owned += 1
                            continue
                        param = _param_by_key(doc, el, key)
                        if param is None or param.IsReadOnly:
                            skipped_readonly += 1
                            continue
                        info = matches_by_uid.get(uid, {})
                        cnum = info.get('number', u'')
                        cname = info.get('name', u'')
                        val = sf_cont.format_container_value(token_pattern, cnum, cname)
                        param.Set(val)
                        chunk_written += 1
                        if param.AsString() == val:
                            chunk_ok += 1
                    commit(tx)
                    # Count only what a committed transaction kept.
                    written_count += chunk_written
                    read_back_ok += chunk_ok
                except CommitFailed as ex:
                    if ex.status == TransactionStatus.Pending:
                        raise
                    failed_count += len(chunk)
                except Exception:
                    safe_rollback(tx)
                    failed_count += len(chunk)

            assimilate(tg)
        except CommitFailed as ex:
            if ex.status != TransactionStatus.Pending:
                safe_rollback(tg)
            raise  # Pending: leave the group alone (no further API calls)
        except Exception:
            safe_rollback(tg)
            raise

        batches = (len(target_uids) + batch_size - 1) // batch_size if target_uids else 0
        msg = u"Wrote '{0}' to {1:,} elements in {2} batches (verified: {3:,})".format(
            param_name, written_count, batches, read_back_ok)
        if skipped_owned:
            msg += u" · Skipped {0} owned by other".format(skipped_owned)
        if skipped_readonly:
            msg += u" · Skipped {0} read-only".format(skipped_readonly)
        if failed_count:
            msg += u" · {0} failed".format(failed_count)

        return {'message': msg, 'written_count': written_count}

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
