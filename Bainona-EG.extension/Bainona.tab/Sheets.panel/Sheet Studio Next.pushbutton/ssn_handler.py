# -*- coding: utf-8 -*-
"""The only Sheet Studio Revit boundary. Never retain elements or Documents.

Every read and write runs in Execute, from a queue of plain-value requests.
Results go back to the window through its Dispatcher. Lifecycle callbacks only
compare document identity and notify the UI. Same pattern as Data Link.
"""
from collections import deque
import json
import traceback

from Autodesk.Revit import DB
from Autodesk.Revit.UI import IExternalEventHandler, ExternalEventRequest
from System import Action
from System.Collections.Generic import List

from bainona.ids import id_int
from bainona.sheet_data import collect_snapshot, SHEET_FIELD_BUILTINS
from bainona import sheet_sets
from bainona.sheet_studio_logic import counted
from bainona.transactions import CommitFailed, TransactionStatus
import ssn_apply

try:
    unicode
except NameError:
    unicode = str

try:
    _SCALARS = (str, unicode, int, long, bool, float)  # noqa: F821 -- IronPython 2.7
except NameError:
    _SCALARS = (str, int, bool, float)


def document_key(doc):
    # Revit overrides GetHashCode: stable for wrappers of one OPEN document,
    # different on reopen. A path/title would fail for unsaved files/Save As.
    return int(doc.GetHashCode())


def _freeze(value):
    if isinstance(value, (list, tuple, set, frozenset)):
        return tuple(_freeze(item) for item in value)
    if value is None or isinstance(value, _SCALARS):
        return value
    raise ValueError('Requests contain plain values and tuples only')


class SheetStudioHandler(IExternalEventHandler):
    def __init__(self, uiapp, output):
        uidoc = uiapp.ActiveUIDocument
        if uidoc is None:
            raise ValueError('Open a project before Sheet Studio')
        doc = uidoc.Document
        if doc.IsFamilyDocument:
            raise ValueError('Sheet Studio works in a project, not a family')
        self.doc_key = document_key(doc)
        self.title = unicode(doc.Title)
        self.output = output
        self.window = None
        self.ext_event = None
        self.busy = False
        self.closed = False
        self.unresolved = False
        self.exporting = False
        self._executing = False
        self._known_ids = set()
        self._queue = deque()
        self._subscriptions = []
        self._watch = None

    def GetName(self):
        return 'Bainona -- Sheet Studio'

    def _log(self):
        try:
            self.output.print_md('**Sheet Studio error**\n```\n{0}\n```'.format(traceback.format_exc()))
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

    # ------------------------------------------------------------------ queue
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
            self._executing = True
            request = self._queue.popleft()
            uidoc = uiapp.ActiveUIDocument
            if uidoc is None or document_key(uidoc.Document) != self.doc_key:
                self._deliver('error', {'message': u'This window belongs to {0}'.format(self.title)})
                return
            doc = uidoc.Document
            action = request[0]
            if action == 'export':
                self._export(uiapp, doc, request[1])
                return
            if action in self._READS:
                self._read(uidoc, action, request[1])
                return
            if action == 'load':
                result = self._load(doc, request[1])
            elif action in ('set_create', 'set_add', 'set_remove', 'set_delete'):
                result = self._set_action(doc, request)
            elif action == 'apply':
                result = self._apply(doc, request)
            else:
                # New sheet / Duplicate / Delete live in ssn_writes (imported
                # here, lazily, so the window loads even before that file exists).
                import ssn_writes
                if action not in ssn_writes.ACTIONS:
                    raise ValueError('Unknown Sheet Studio request')
                report = ssn_writes.run(uidoc, request[:-1])
                self._print_details(u'not done, or worth checking', report['details'])
                result = self._load(doc, request[-1], report['summary'])
                result['new_ids'] = list(report['new_ids'])
            self._deliver('load', result)
        except Exception as ex:
            self._log()
            pending = isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending
            if pending:
                self.unresolved = True
                self._queue.clear()
            self._deliver('error', {'message': (u'Unresolved transaction (Pending). Close Sheet Studio '
                                                u'and resolve Revit failure processing.' if pending
                                                else u'Error: {0}'.format(unicode(ex)))})
        finally:
            self._executing = False
            self.busy = False
            try:
                if self.closed:
                    self._dispose_event()
                else:
                    self._deliver('idle', {'pending': bool(self._queue), 'unresolved': self.unresolved})
                    self.retry()
            except Exception:
                self._log()

    # ----------------------------------------------------------------- export
    def _export(self, uiapp, doc, payload):
        """Run one export with the window locked. ``payload`` is JSON text (see ssn_export).

        The progress window handles clicks between two files, so nothing else may
        react meanwhile: the window is disabled and its timers are stopped here,
        Revit's own window is disabled by the runner.
        """
        import ssn_export_run
        self.exporting = True
        self._deliver('export_lock', {'locked': True})
        try:
            result = ssn_export_run.run(uiapp, doc, json.loads(payload))
        finally:
            self.exporting = False
            self._deliver('export_lock', {'locked': False})
        self._print_details(u'export', result['details'])
        self._deliver('exported', result)
        if result.get('pending'):  # A temporary change is still open: no Revit work may follow.
            self.unresolved = True
            self._queue.clear()
            return
        # A document switch during the run was only noted; act on it now.
        current = uiapp.ActiveUIDocument
        if current is None or document_key(current.Document) != self.doc_key:
            self._close_window(u'Active document changed — Sheet Studio closed')

    # ------------------------------------------------------------------ reads
    _READS = ('export_views', 'new_views', 'link_setup', 'link_compare', 'ids_match', 'ids_select', 'ids_isolate',
              'template_setup', 'template_values', 'revision_clouds')

    def _read(self, uidoc, action, argument):
        """Requests that do not change the sheet list."""
        doc = uidoc.Document
        if action == 'revision_clouds':  # ``argument``: the page's token, sent back so old data can be told apart.
            from bainona.revision_clouds_logic import collect_revision_clouds
            problems = []
            clouds = collect_revision_clouds(doc, problems)
            self._known_ids.update(cloud['cloud_id'] for cloud in clouds)  # A deleted cloud asks for a refresh.
            self._deliver(action, {'clouds': clouds, 'problems': problems, 'token': argument})
            return
        if action in ('export_views', 'new_views'):
            import ssn_export_data
            views = ssn_export_data.collect_views(doc)
            self._known_ids.update(view['id'] for view in views)  # A deleted view asks for a refresh.
            self._deliver(action, {'views': views})
            return
        if action in ('link_setup', 'link_compare'):
            import ssn_link_store
            work = ssn_link_store.setup_info if action == 'link_setup' else ssn_link_store.compare_info
            self._deliver(action, work(doc))
            return
        if action in ('template_setup', 'template_values'):
            import ssn_template_data
            if action == 'template_setup':
                self._deliver(action, ssn_template_data.setup(doc))
            else:
                wanted = json.loads(argument)
                self._deliver(action, ssn_template_data.values(doc, wanted['ids'], wanted['keys']))
            return
        import ssn_ids
        if action == 'ids_match':
            self._deliver('ids_matched', {'failures': ssn_ids.match(doc, json.loads(argument))})
        else:
            work = ssn_ids.select if action == 'ids_select' else ssn_ids.isolate
            self._deliver('note', {'message': work(uidoc, argument)})

    def _load(self, doc, columns, message=u''):
        snapshot = collect_snapshot(doc, list(columns or ()), extra_builtins=SHEET_FIELD_BUILTINS)
        import ssn_export_data
        snapshot.update(ssn_export_data.export_info(doc))
        import ssn_link_store
        snapshot['link'] = ssn_link_store.read_link(doc)
        self._known_ids = set(row['id'] for row in snapshot['rows'])
        self._known_ids.update(s['id'] for s in snapshot.get('sets_list', []))
        snapshot['message'] = message
        return snapshot

    # ----------------------------------------------------------------- writes
    def _set_action(self, doc, request):
        """View/Sheet Set writes. Members are re-read here, never trusted from the UI."""
        action = request[0]
        columns = request[-1]
        if action == 'set_create':
            name, sheet_ids, overwrite = request[1], request[2], bool(request[3])
            sheet_sets.save_set(doc, name, sheet_ids, overwrite=overwrite)
            message = u"Saved set '{0}' with {1}".format(name, counted(len(sheet_ids), 'sheet'))
        else:
            set_id = request[1]
            target = next((s for s in sheet_sets.list_sets(doc) if s['id'] == set_id), None)
            if target is None:
                raise ValueError('That View/Sheet Set no longer exists. Refresh and try again.')
            if action == 'set_delete':
                sheet_sets.delete_set(doc, set_id)
                message = u"Deleted set '{0}'".format(target['name'])
            else:
                sheet_ids = request[2]
                current = self._strict_members(doc, set_id, target['name'])
                if action == 'set_add':
                    members = sheet_sets.add_members(current, sheet_ids)
                    changed = len(members) - len(set(current))
                    verb = u'Added {0} to'
                else:
                    members = sheet_sets.remove_members(current, sheet_ids)
                    changed = len(set(current)) - len(members)
                    verb = u'Removed {0} from'
                    if not members:
                        raise ValueError(u"Removing these sheets would leave '{0}' empty. "
                                         u"Use Delete set… instead.".format(target['name']))
                if changed:
                    sheet_sets.save_set(doc, target['name'], members, overwrite=True)
                message = (verb.format(counted(changed, 'sheet')) + u" set '{0}'".format(target['name'])
                           if changed else u"No change: set '{0}' already matches".format(target['name']))
        return self._load(doc, columns, message)

    def _print_details(self, title, lines):
        if lines:
            self.output.print_md(u'**Sheet Studio: {0}**\n\n'.format(title) +
                                 u'\n'.join(u'- ' + line for line in lines))

    def _apply(self, doc, request):
        """Staged cell edits: ('apply', ((sheet_id, field, value, value in the list), ...), columns)."""
        report = ssn_apply.apply_edits(doc, request[1])
        self._print_details(u'edits not applied', report['details'])
        result = self._load(doc, request[-1], report['summary'])
        result['apply_report'] = {'applied': list(report['applied']), 'failed': list(report['failed']),
                                  'stale': list(report['stale'])}
        return result

    @staticmethod
    def _strict_members(doc, set_id, name):
        """Members read for a write. Unlike sheet_sets.list_sets, a failed read raises:
        an unreadable set must never be saved back as if it were empty."""
        from bainona.ids import make_id
        element = doc.GetElement(make_id(int(set_id)))
        if not isinstance(element, DB.ViewSheetSet):
            raise ValueError(u"That View/Sheet Set no longer exists. Refresh and try again.")
        try:
            return [id_int(view.Id) for view in element.Views]
        except Exception as ex:
            raise ValueError(u"Could not read the sheets in set '{0}' ({1}); nothing was changed.".format(name, ex))

    # ------------------------------------------------------------- lifecycle
    def subscribe(self, uiapp):
        # Keep sources/delegates only for symmetric unsubscribe, never Documents.
        app = uiapp.Application
        app.DocumentClosing += self.UIe_document_closing
        self._subscriptions.append(('closing', app))
        app.DocumentChanged += self.UIe_document_changed
        self._subscriptions.append(('changed', app))
        uiapp.ViewActivated += self.UIe_view_activated
        self._subscriptions.append(('view', uiapp))

    def _watch_filter(self):
        if self._watch is None:
            filters = List[DB.ElementFilter]()
            filters.Add(DB.ElementClassFilter(DB.ViewSheet))
            filters.Add(DB.ElementClassFilter(DB.ViewSheetSet))
            filters.Add(DB.ElementClassFilter(DB.Revision))
            filters.Add(DB.ElementClassFilter(DB.RevisionCloud))
            filters.Add(DB.ElementCategoryFilter(DB.BuiltInCategory.OST_TitleBlocks))
            self._watch = DB.LogicalOrFilter(filters)
        return self._watch

    def UIe_document_changed(self, sender, args):
        """Signal only. Our own writes (inside Execute) are not 'outside' changes."""
        try:
            if self.closed or self._executing:
                return
            if document_key(args.GetDocument()) != self.doc_key:
                return
            watch = self._watch_filter()
            changed = (args.GetAddedElementIds(watch).Count or args.GetModifiedElementIds(watch).Count
                       or any(id_int(i) in self._known_ids for i in args.GetDeletedElementIds()))
            if changed and self.window is not None:
                window = self.window
                window.Dispatcher.BeginInvoke(Action(lambda: window.receive('model_changed', {})))
        except Exception:
            self._log()

    def UIe_document_closing(self, sender, args):
        try:
            if document_key(args.Document) == self.doc_key:
                if self.exporting:
                    if args.Cancellable:
                        args.Cancel()
                    return
                self._close_window(u'Document closing — Sheet Studio closed')
        except Exception:
            self._log()

    def UIe_view_activated(self, sender, args):
        try:
            if document_key(args.Document) != self.doc_key and not self.exporting:
                self._close_window(u'Active document changed — Sheet Studio closed')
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
                if kind == 'closing':
                    source.DocumentClosing -= self.UIe_document_closing
                elif kind == 'changed':
                    source.DocumentChanged -= self.UIe_document_changed
                else:
                    source.ViewActivated -= self.UIe_view_activated
            except Exception:
                self._log()
        self._subscriptions = []
        self.window = None
        if not self.busy:
            self._dispose_event()
