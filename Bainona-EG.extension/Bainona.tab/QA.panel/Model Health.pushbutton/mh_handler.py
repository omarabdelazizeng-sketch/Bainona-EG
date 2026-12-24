# -*- coding: utf-8 -*-
"""mh_handler.py -- Model Health Revit boundary (modeless window, Smart Filter pattern).

The window stays open while you work in Revit. Every Revit call (scan steps,
fix prepare / run, Select / Show / Section Box / Isolate) is a request in ONE queue, run by
Revit through an ExternalEvent, one at a time. The window never touches the
model; it only sends requests and gets plain results back (receive()).

The document facts the window needs (title, model key, workshared, read-only)
are read once in the ribbon command (valid API context) and kept as plain values.
"""

import traceback
from collections import deque

from Autodesk.Revit import DB
from Autodesk.Revit.UI import IExternalEventHandler, ExternalEventRequest
from System import Action
from System.Collections.Generic import List

from bainona.ids import id_int, make_id
from bainona.transactions import commit, safe_rollback, CommitFailed, TransactionStatus
from bainona import health_fixes as hf
from bainona.health_scanner import HealthScanner, model_key

try:
    unicode
except NameError:
    unicode = str

_NO_ISOLATE_VIEWS = tuple(getattr(DB.ViewType, n) for n in (
    'DrawingSheet', 'Schedule', 'ColumnSchedule', 'PanelSchedule', 'ProjectBrowser', 'SystemBrowser',
    'Internal', 'Undefined', 'Report', 'CostReport', 'LoadsReport', 'PresureLossReport', 'Legend')
    if hasattr(DB.ViewType, n))

VIEW_NAME = u'Model Health'          # the reusable 3D view of Show / Section Box

# Elements that do not draw in a 3D view: Revit's own Show (a plan) is used for them.
_NOT_3D_CATS = set(int(getattr(DB.BuiltInCategory, n)) for n in (
    'OST_Rooms', 'OST_Areas', 'OST_MEPSpaces', 'OST_AreaSchemeLines')
    if hasattr(DB.BuiltInCategory, n))


def _u(v):
    if v is None:
        return u''
    try:
        return unicode(v)
    except Exception:
        return u''


def document_key(doc):
    return int(doc.GetHashCode())


class ModelHealthHandler(IExternalEventHandler):

    def __init__(self, uiapp, output):
        uidoc = uiapp.ActiveUIDocument
        if uidoc is None:
            raise ValueError('Open a project model first.')
        doc = uidoc.Document
        self.doc_key = document_key(doc)
        self.title = _u(doc.Title)
        self.model = model_key(doc)
        self.workshared = bool(doc.IsWorkshared)
        self.read_only = bool(doc.IsReadOnly)
        self.can_purge = hasattr(doc, 'GetUnusedElements')
        self.output = output
        self.window = None
        self.ext_event = None
        self.busy = False
        self.closed = False
        self.unresolved = False
        self._queue = deque()
        self._subscriptions = []
        self._scanner = None

    def GetName(self):
        return 'Bainona -- Model Health'

    # ------------------------------------------------------------------ plumbing
    def _log(self, title=u'error'):
        try:
            self.output.print_md(u'**Model Health - %s**\n```\n%s\n```' % (title, traceback.format_exc()))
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

    @property
    def pending(self):
        return bool(self._queue)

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
        if not accepted:
            self._deliver('busy', {'message': u'Revit is busy - it will run as soon as Revit is free.'})

    def Execute(self, uiapp):
        request = None
        try:
            if self.closed or self.unresolved or not self._queue:
                return
            self.busy = True
            request = self._queue.popleft()
            uidoc = uiapp.ActiveUIDocument
            if uidoc is None or document_key(uidoc.Document) != self.doc_key:
                if request[0].startswith('scan'):
                    self._scanner = None
                self._deliver('error', {'action': request[0],
                                        'message': u'This window belongs to %s - switch back to that model.' % self.title})
                return
            doc = uidoc.Document
            action = request[0]
            if action == 'scan_start':
                result = self._scan_start(doc, request)
            elif action == 'scan_step':
                result = self._scan_step(request[1])
            elif action == 'scan_finish':
                result = self._scan_finish(request[1])
            elif action == 'prepare_fix':
                result = {'cid': request[1], 'plan': hf.prepare(doc, request[1], request[2])}
            elif action == 'run_fix':
                result = self._run_fix(doc, request[1], request[2])
            elif action == 'select':
                result = self._select(uidoc, doc, request[1])
            elif action in ('show', 'section_box'):
                result = self._show(uidoc, doc, request[1], action == 'section_box')
            elif action == 'zoom':
                result = self._zoom(uidoc, request[1], request[2], request[3], request[4])
            elif action == 'isolate':
                result = self._isolate(uidoc, doc, request[1])
            else:
                raise ValueError('Unknown Model Health request: %s' % action)
            self._deliver(action, result)
        except Exception as ex:
            self._log()
            action = request[0] if request else u''
            if action.startswith('scan'):
                self._scanner = None
            pending = isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending
            if pending:
                self.unresolved = True
                self._queue.clear()
            self._deliver('error', {
                'action': action,
                'message': (u'Revit left a transaction open (Pending). Close Model Health and finish the Revit '
                            u'message first.' if pending else u'Error: %s' % _u(ex)),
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

    # ------------------------------------------------------------------ scan (read only)
    def _scan_start(self, doc, request):
        _, excluded, version, approved = request
        self._scanner = HealthScanner(doc, excluded, version, approved)
        steps = self._scanner.steps
        return {'labels': [s[0] for s in steps],
                'skipped': [bool(self._scanner.step_skipped(i)) for i in range(len(steps))]}

    def _scan_step(self, index):
        if self._scanner is None:
            raise ValueError('The scan was stopped - press NEW SCAN again.')
        self._scanner.run_step(index)
        return {'index': index}

    def _scan_finish(self, cancelled):
        if self._scanner is None:
            raise ValueError('The scan was stopped - press NEW SCAN again.')
        scanner, self._scanner = self._scanner, None
        r = scanner.finish(cancelled)
        return {'result': r, 'errors': list(scanner.errors or [])}

    # ------------------------------------------------------------------ fixes (one transaction each)
    def _run_fix(self, doc, plan, items):
        try:
            n, messages = hf.run(doc, plan, items)
        except CommitFailed as ex:
            if ex.status == TransactionStatus.Pending:
                raise                          # Execute stops the queue
            self._log(u'fix "%s" failed (nothing was changed)' % plan.title)
            return {'n': 0, 'ok': False, 'message': u'Fix failed - nothing was changed: %s' % _u(ex)}
        except Exception as ex:
            self._log(u'fix "%s" failed (nothing was changed)' % plan.title)
            return {'n': 0, 'ok': False, 'message': u'Fix failed - nothing was changed: %s' % _u(ex)}
        if messages:
            try:
                self.output.print_md(u'**Model Health - Revit reported while fixing "%s":**' % plan.title)
                for m in messages[:50]:
                    self.output.print_md(u'- ' + m)
            except Exception:
                pass
        if not n:
            return {'n': 0, 'ok': True,
                    'message': u'Nothing was changed - the items were already fine or Revit refused them.'}
        what = u'workset(s)' if plan.id == 'D5' else u'element(s)'
        return {'n': n, 'ok': True,
                'message': u'Fixed: %d %s. Ctrl+Z in Revit undoes it. Scanning again ...' % (n, what)}

    # ------------------------------------------------------------------ elements
    @staticmethod
    def _ids(doc, ints, no_types=False):
        ids = List[DB.ElementId]()
        for n in ints:
            try:
                e = doc.GetElement(make_id(n))
            except Exception:
                e = None
            if e is None or (no_types and isinstance(e, DB.ElementType)):
                continue
            ids.Add(e.Id)
        return ids

    def _select(self, uidoc, doc, ints):
        ids = self._ids(doc, ints)
        if ids.Count == 0:
            return {'message': u'None of these elements is in the model any more.'}
        uidoc.Selection.SetElementIds(ids)
        return {'message': u'%d element(s) selected in Revit.' % ids.Count}

    # ------------------------------------------------------------------ Show / Section Box
    # Model elements open in ONE reusable 3D view named "Model Health": Show turns its
    # section box off and zooms to the elements, Section Box boxes them. The view is
    # made the first time and reused (and reset) every time after that.
    # Views open themselves; 2D / room-type elements use Revit's own Show.
    def _sort_for_show(self, doc, ints):
        model, flat, views = [], [], []
        for n in ints:
            try:
                e = doc.GetElement(make_id(n))
            except Exception:
                e = None
            if e is None or isinstance(e, DB.ElementType):
                continue
            if isinstance(e, DB.View):
                views.append(e)
                continue
            box = None
            try:
                box = e.get_BoundingBox(None)
            except Exception:
                pass
            cat = e.Category
            if box is None or id_int(e.OwnerViewId) != -1 or (cat is not None and id_int(cat.Id) in _NOT_3D_CATS):
                flat.append(e)
            else:
                model.append((e, box))
        return model, flat, views

    @staticmethod
    def _bounds(boxes):
        xs, ys, zs = [], [], []
        for b in boxes:
            for x in (b.Min.X, b.Max.X):
                for y in (b.Min.Y, b.Max.Y):
                    for z in (b.Min.Z, b.Max.Z):
                        p = b.Transform.OfPoint(DB.XYZ(x, y, z))
                        xs.append(p.X)
                        ys.append(p.Y)
                        zs.append(p.Z)
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))

    @staticmethod
    def _pad(lo, hi, part, least):
        d = [max((hi[i] - lo[i]) * part, least) for i in range(3)]
        return tuple(lo[i] - d[i] for i in range(3)), tuple(hi[i] + d[i] for i in range(3))

    @staticmethod
    def _find_3d(doc, name):
        for v in DB.FilteredElementCollector(doc).OfClass(DB.View3D):
            try:
                if not v.IsTemplate and v.Name == name:
                    return v
            except Exception:
                pass
        return None

    def _owned_by_other(self, doc, eid):
        if not doc.IsWorkshared:
            return False
        try:
            return DB.WorksharingUtils.GetCheckoutStatus(doc, eid) == DB.CheckoutStatus.OwnedByOtherUser
        except Exception:
            return False

    def _health_view(self, doc, lo, hi, section_box):
        """Get (or make) the 'Model Health' 3D view and set it up - ONE transaction."""
        name = VIEW_NAME
        view = self._find_3d(doc, name)
        if view is not None and self._owned_by_other(doc, view.Id):
            name = u'%s - %s' % (VIEW_NAME, _u(doc.Application.Username))   # a colleague has it: use my own
            view = self._find_3d(doc, name)
            if view is not None and self._owned_by_other(doc, view.Id):
                raise ValueError(u'The "%s" view is owned by another user.' % name)
        t = DB.Transaction(doc, u'Model Health - %s -- Bainona-EG' % (u'Section Box' if section_box else u'Show'))
        try:
            t.Start()
            if view is None:
                type_id = doc.GetDefaultElementTypeId(DB.ElementTypeGroup.ViewType3D)
                if id_int(type_id) == -1:
                    vft = next((x for x in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType)
                                if x.ViewFamily == DB.ViewFamily.ThreeDimensional), None)
                    if vft is None:
                        raise ValueError('This model has no 3D view type.')
                    type_id = vft.Id
                view = DB.View3D.CreateIsometric(doc, type_id)
                view.Name = name
            if id_int(view.ViewTemplateId) != -1:
                view.ViewTemplateId = DB.ElementId.InvalidElementId     # a template could hide or lock the box
            try:
                mode = DB.TemporaryViewMode.TemporaryHideIsolate
                if view.IsInTemporaryViewMode(mode):
                    view.DisableTemporaryViewMode(mode)
            except Exception:
                pass
            if section_box:
                box = DB.BoundingBoxXYZ()
                box.Min, box.Max = DB.XYZ(*lo), DB.XYZ(*hi)
                view.SetSectionBox(box)
                view.IsSectionBoxActive = True
            else:
                view.IsSectionBoxActive = False
            commit(t)
        except CommitFailed:
            raise
        except Exception:
            safe_rollback(t)
            raise
        return view

    def _show(self, uidoc, doc, ints, section_box):
        model, flat, views = self._sort_for_show(doc, ints)
        if not model:
            if section_box:
                return {'message': u'Section Box works on model (3D) elements - these are views, 2D or '
                                   u'room-type elements. Use Show.'}
            if len(views) == 1 and not flat:
                v = views[0]
                if v.IsTemplate:
                    return {'message': u'"%s" is a view template - it can\'t be opened.' % _u(v.Name)}
                uidoc.RequestViewChange(v)
                return {'message': u'Opening the view "%s".' % _u(v.Name)}
            if not flat:
                return {'message': u'Nothing to show (types or elements no longer in the model).'}
            ids = List[DB.ElementId]([e.Id for e in flat])
            uidoc.Selection.SetElementIds(ids)
            try:
                uidoc.ShowElements(ids)
            except Exception as ex:
                return {'message': u'Revit can\'t show these elements: %s' % _u(ex)}
            return {'message': u'Showing %d element(s).' % ids.Count}

        lo, hi = self._bounds([b for _, b in model])
        if section_box:
            box_lo, box_hi = self._pad(lo, hi, 0.05, 1.5)       # about 0.45 m around the elements
        else:
            box_lo, box_hi = lo, hi
        view = self._health_view(doc, box_lo, box_hi, section_box)
        ids = List[DB.ElementId]([e.Id for e, _ in model])
        uidoc.Selection.SetElementIds(ids)
        zoom_lo, zoom_hi = self._pad(box_lo, box_hi, 0.25, 2.0)
        message = u'%s %d element(s) in the 3D view "%s".' % (
            u'Section box around' if section_box else u'Showing', ids.Count, _u(view.Name))
        left = len(flat) + len(views)
        if left:
            message += u' %d view / 2D item(s) left out - pick them alone to show them.' % left
        if id_int(uidoc.ActiveView.Id) == id_int(view.Id):
            return self._zoom(uidoc, id_int(view.Id), zoom_lo, zoom_hi, message)
        uidoc.RequestViewChange(view)
        # Revit opens the view after this call returns; the zoom runs as the next request.
        self._queue.appendleft(('zoom', id_int(view.Id), zoom_lo, zoom_hi, message))
        return {'message': u'Opening the "%s" view ...' % _u(view.Name)}

    def _zoom(self, uidoc, view_id, lo, hi, message):
        if id_int(uidoc.ActiveView.Id) != view_id:
            return {'message': message + u' (open that view to see them)'}
        for uv in uidoc.GetOpenUIViews():
            if id_int(uv.ViewId) == view_id:
                try:
                    uv.ZoomAndCenterRectangle(DB.XYZ(*lo), DB.XYZ(*hi))
                except Exception:
                    pass
                break
        return {'message': message}

    def _isolate(self, uidoc, doc, ints):
        view = doc.ActiveView
        if view is None or view.IsTemplate or view.ViewType in _NO_ISOLATE_VIEWS:
            return {'message': u'Isolate works in a model view - open a plan, section or 3D view first.'}
        try:
            if not view.CanUseTemporaryVisibilityModes():
                return {'message': u'This view can\'t isolate elements.'}
        except Exception:
            pass
        ids = List[DB.ElementId]()
        vid = id_int(view.Id)
        for n in ints:
            try:
                e = doc.GetElement(make_id(n))
            except Exception:
                e = None
            if e is None or isinstance(e, DB.ElementType):
                continue
            if id_int(e.OwnerViewId) not in (-1, vid):
                continue                                    # drawn in another view
            try:
                if not e.CanBeHidden(view):
                    continue
            except Exception:
                continue
            ids.Add(e.Id)
        if ids.Count == 0:
            return {'message': u'None of these elements can be isolated in the active view.'}
        t = DB.Transaction(doc, u'Model Health - Isolate -- Bainona-EG')
        try:
            t.Start()
            view.IsolateElementsTemporary(ids)
            commit(t)
        except CommitFailed as ex:
            if ex.status == TransactionStatus.Pending:
                raise
            return {'message': u'Isolate failed: %s' % _u(ex)}
        except Exception as ex:
            safe_rollback(t)
            return {'message': u'Isolate failed: %s' % _u(ex)}
        try:
            uidoc.Selection.SetElementIds(ids)
            uidoc.RefreshActiveView()
        except Exception:
            pass
        return {'message': u'%d element(s) isolated in %s (temporary - Reset in the view control bar).'
                           % (ids.Count, _u(view.Name))}

    # ------------------------------------------------------------------ lifetime
    def subscribe(self, uiapp):
        uiapp.Application.DocumentClosing += self.UIe_document_closing
        self._subscriptions.append(uiapp.Application)

    def UIe_document_closing(self, sender, args):
        try:
            if document_key(args.Document) == self.doc_key and self.window is not None:
                window = self.window
                window.Dispatcher.Invoke(Action(lambda: window.close_for_context(u'Model closing')))
        except Exception:
            self._log()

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
        self._scanner = None
        for app in self._subscriptions:
            try:
                app.DocumentClosing -= self.UIe_document_closing
            except Exception:
                self._log()
        self._subscriptions = []
        self.window = None
        if not self.busy:
            self._dispose_event()
