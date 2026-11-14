# -*- coding: utf-8 -*-
# lw_handler.py -- IExternalEventHandler for Standards Manager.
#
# All Revit work happens here (open / activate / save-sync / close / PostCommand),
# in a valid API context raised by the modeless window OR by the automation
# watcher. NEVER do Revit writes in WPF event handlers.
#
# Which standards get pushed is entirely data-driven: the window resolves the
# user's checklist selection to exact TPS dialog row names via
# standards_catalog.rows_for() and hands them to this handler. Nothing here is
# hard-coded to "Line Weights" -- adding a new standard is a one-line addition
# to standards_catalog.py.
#
# Action state machine (self.pending_action):
#   start           -- begin: ensure source open, advance to first target
#   transfer_done   -- (watcher) save/close current, advance
#   manual_needed   -- (watcher) auto-fill failed -> switch UI to manual, pause
#   repost_tps      -- (manual) re-open the Transfer dialog for hand-completion
#   manual_continue -- (manual) user finished the dialog -> save/close, advance
#   manual_skip     -- (manual) skip this file (no save), advance
#   stop            -- finalize after discarding the current file
#
# Author: Omar Abdelaziz

import os
import datetime
import tempfile
import traceback

from Autodesk.Revit.DB import (
    BasicFileInfo,
    ModelPathUtils,
    OpenOptions,
    WorksharingUtils,
)
from Autodesk.Revit.UI import (
    IExternalEventHandler,
    RevitCommandId,
    PostableCommand,
)

from pyrevit import script as pyscript

from oa_utils import get_save_method, do_save, do_sync
from lw_automation import TPSWatcher

output = pyscript.get_output()


def _short(ex):
    return str(ex).split('\n')[0]


class LineWeightsHandler(IExternalEventHandler):

    def __init__(self):
        self.window     = None
        self.ext_event  = None       # set by script.py
        self._watcher   = None

        self.source_path = None      # cached so cleanup works even if window is None
        self.current_doc = None      # the target currently open & active
        self.active_row  = None
        self.source_open = False
        self.finished    = False
        self.stop_requested   = False
        self.cancel_requested = False

        self.watcher_action = None   # set only by watcher thread (SM-6)
        self.pending_action = None   # set by window UI buttons
        self.last_log       = None   # filled by the watcher thread; flushed here

        self.done = 0
        self.skipped = 0
        self.errors = 0

    # =========================================================================
    # IExternalEventHandler
    # =========================================================================

    def GetName(self):
        return 'Bainona-EG -- Standards Manager'

    def Execute(self, uiapp):
        self._flush_log()
        if self.finished:
            return
        try:
            # SM-1: Window closed -> cancel watcher, abandon current file, stop batch
            if self.cancel_requested:
                if self._watcher is not None:
                    self._watcher.cancel()
                if self.current_doc is not None:
                    self._discard_current(uiapp)
                self._finalize('Cancelled -- window closed.')
                return

            # SM-6: Watcher actions handled via separate slot
            w_action = self.watcher_action
            self.watcher_action = None
            if w_action == 'transfer_done':
                self._on_transfer_done(uiapp)
                return
            elif w_action == 'manual_needed':
                self._on_manual_needed()
                return
            elif w_action == 'transfer_error':
                self._on_transfer_error(uiapp)
                return

            action = self.pending_action
            self.pending_action = None
            if action == 'start':
                self._start(uiapp)
            elif action == 'repost_tps':
                self._post_tps(uiapp)
            elif action == 'manual_continue':
                self._on_transfer_done(uiapp)
            elif action == 'manual_skip':
                self._discard_current(uiapp)
                self._advance(uiapp)
            elif action == 'stop':
                self._on_stop(uiapp)
        except Exception as ex:
            output.print_md('**[ERROR]** {0}'.format(_short(ex)))
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            self._status('Error: {0}'.format(_short(ex)))
        finally:
            self.pending_action = None

    # =========================================================================
    # ACTIONS
    # =========================================================================

    def _start(self, uiapp):
        self.done = self.skipped = self.errors = 0
        self.stop_requested = False
        self.cancel_requested = False
        self.finished = False

        if self.window is not None:
            self.source_path = self.window.source_path
            # SM-3: Source document can never be a target
            if self.source_path:
                src = os.path.normcase(os.path.abspath(self.source_path))
                kept = [r for r in self.window.targets
                        if os.path.normcase(os.path.abspath(r.Path)) != src]
                if len(kept) != len(self.window.targets):
                    self.window.targets = kept
                    self.window._reindex()
            for row in self.window.targets:
                row.State = 'pending'
                row.Status = 'Pending'
            self._refresh()

            if not self.window.targets:
                self._finalize('No target project files to process.')
                return

        if not self._ensure_source_open(uiapp):
            self._finalize('Could not open the source file.')
            return
        self._advance(uiapp)

    def _on_transfer_done(self, uiapp):
        row = self.active_row
        # Counted as done only once the save / sync has actually succeeded;
        # _save_and_close_current marks the row as an error otherwise.
        if self._save_and_close_current(uiapp) and row is not None:
            row.State = 'done'
            row.Status = 'Done -- {0} updated'.format(self._labels_text())
            self.done += 1
            self._refresh()
        if self.stop_requested:
            self._finalize('Stopped by user.')
        else:
            self._advance(uiapp)

    def _on_manual_needed(self):
        if self.active_row is not None:
            self.active_row.Status = 'Needs manual transfer'
        self._refresh()
        self._mode('manual')
        name = self.active_row.Name if self.active_row else 'this file'
        src_path = self.source_path or (self.window.source_path if self.window else None)
        src_name = os.path.basename(src_path) if src_path else 'source standard'
        self._instruct(
            "Auto-fill could not complete for '{0}'. Click 'Open Transfer "
            "Dialog', set Copy from = '{1}', tick ONLY {2}, click OK; "
            "then click 'Continue'. Or 'Skip File'.".format(
                name, src_name,
                self._labels_text(quote=True)))
        self._status('Manual step needed for {0}.'.format(name))

    def _on_transfer_error(self, uiapp):
        """SM-5: If Duplicate Types prompt could not be answered, mark row as
        an error, close target without saving, and proceed."""
        if self.current_doc is not None:
            self._activate_source(uiapp)
            try:
                self.current_doc.Close(False)
            except Exception:
                pass
            self.current_doc = None
        if self.active_row is not None:
            self.active_row.State = 'error'
            self.active_row.Status = 'Error -- Duplicate Types prompt could not be answered'
            self.errors += 1
            self.active_row = None
        self._refresh()
        if self.stop_requested:
            self._finalize('Stopped by user.')
        else:
            self._advance(uiapp)

    def _on_stop(self, uiapp):
        self.stop_requested = True
        # If a file is open and paused (not mid-transfer), discard it unsaved.
        if self.current_doc is not None:
            self._discard_current(uiapp)
        self._finalize('Stopped by user.')

    # =========================================================================
    # CORE LOOP
    # =========================================================================

    def _advance(self, uiapp):
        """Open the next pending target active, post the Transfer dialog, and
        start the automation watcher. Skips unopenable files. Finalizes when
        the queue is empty."""
        if self.stop_requested:
            self._finalize('Stopped by user.')
            return

        src_path = self.source_path or (self.window.source_path if self.window else None)
        src_norm = os.path.normcase(os.path.abspath(src_path)) if src_path else None

        while True:
            row = self._next_pending_row()
            if row is None:
                self._activate_source(uiapp)
                self._finalize('All target files processed.')
                return

            # SM-3: The source document can never be a target
            if src_norm and os.path.normcase(os.path.abspath(row.Path)) == src_norm:
                row.State = 'skipped'
                row.Status = 'Skipped -- source file cannot be a target'
                self.skipped += 1
                self._refresh()
                continue

            self._status('Opening: {0} ...'.format(row.Name))
            doc, skip, is_error = self._open_target(uiapp, row.Path)
            if skip is not None:
                if is_error:
                    row.State = 'error'
                    row.Status = 'Skipped -- {0}'.format(skip)
                    self.errors += 1
                else:
                    row.State = 'skipped'
                    row.Status = 'Skipped -- {0}'.format(skip)
                    self.skipped += 1
                self._refresh()
                continue

            self.current_doc = doc
            self.active_row  = row
            row.State  = 'active'
            row.Status = 'Transferring {0}...'.format(self._labels_text())
            self._refresh()
            self._mode('running')
            self._status('{0} done / {1} skipped / {2} errors  --  working on {3}'
                         .format(self.done, self.skipped, self.errors, row.Name))
            self._post_tps(uiapp)
            self._start_watcher()
            return

    # =========================================================================
    # DOCUMENT LIFECYCLE
    # =========================================================================

    def _ensure_source_open(self, uiapp):
        app  = uiapp.Application
        path = self.source_path or (self.window.source_path if self.window else None)
        if not path:
            return False
        if self._find_open_doc(app, path) is not None:
            self.source_open = True
            return True
        try:
            mp = ModelPathUtils.ConvertUserVisiblePathToModelPath(path)
            app.OpenDocumentFile(mp, OpenOptions())
            self.source_open = True
            return True
        except Exception as ex:
            output.print_md('**[ERROR opening source]** {0}'.format(_short(ex)))
            return False

    def _find_open_doc(self, app, path):
        if not path:
            return None
        target = os.path.normcase(os.path.abspath(path))
        for d in app.Documents:
            try:
                if d.PathName and os.path.normcase(os.path.abspath(d.PathName)) == target:
                    return d
            except Exception:
                pass
        return None

    def _open_target(self, uiapp, path):
        if not os.path.exists(path):
            return None, 'file not found', True
        if not os.access(path, os.W_OK):
            return None, 'read-only', False

        # SM-2: Target already open in this Revit session must NOT be reused
        app = uiapp.Application
        target_norm = os.path.normcase(os.path.abspath(path))
        for d in app.Documents:
            try:
                if d.PathName and os.path.normcase(os.path.abspath(d.PathName)) == target_norm:
                    return None, 'already open in Revit; close it and run again', False
                if d.IsWorkshared:
                    try:
                        c_mp = d.GetWorksharingCentralModelPath()
                        if c_mp is not None:
                            cp = ModelPathUtils.ConvertModelPathToUserVisiblePath(c_mp)
                            if cp and os.path.normcase(os.path.abspath(cp)) == target_norm:
                                return None, 'already open in Revit; close it and run again', False
                    except Exception:
                        pass
            except Exception:
                pass

        is_workshared = False
        try:
            is_workshared = bool(BasicFileInfo.Extract(path).IsWorkshared)
        except Exception:
            is_workshared = False

        open_path = path
        if is_workshared:
            try:
                open_path = self._create_local(path)
            except Exception as ex:
                output.print_md('&nbsp;&nbsp;[local] CreateNewLocal failed: {0}'.format(_short(ex)))
                # SM-8: Skip that file with an error row; NEVER open/sync central directly
                return None, 'could not create local copy: {0}'.format(_short(ex)), True

        try:
            uidoc = uiapp.OpenAndActivateDocument(open_path)
        except Exception as ex:
            return None, 'open failed: {0}'.format(_short(ex)), True

        doc = uidoc.Document
        if doc.IsLinked:
            return None, 'loaded as a Revit Link elsewhere', False
        if doc.IsFamilyDocument:
            try:
                doc.Close(False)
            except Exception:
                pass
            return None, 'family document', False
        return doc, None, False

    def _create_local(self, central_path):
        stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        base  = os.path.join(tempfile.gettempdir(), 'Bainona-EG-LW-locals')
        if not os.path.isdir(base):
            os.makedirs(base)
        name = '{0}_LW_{1}.rvt'.format(
            os.path.splitext(os.path.basename(central_path))[0], stamp)
        local_path = os.path.join(base, name)
        central_mp = ModelPathUtils.ConvertUserVisiblePathToModelPath(central_path)
        local_mp   = ModelPathUtils.ConvertUserVisiblePathToModelPath(local_path)
        WorksharingUtils.CreateNewLocal(central_mp, local_mp)
        return local_path

    def _save_and_close_current(self, uiapp):
        """Save or sync the current target, then close it. Returns True only
        when the changes reached their real destination (the file itself, or
        central for a workshared model)."""
        if self.current_doc is None:
            return False
        doc, row = self.current_doc, self.active_row
        self._activate_source(uiapp)        # so the target is no longer active
        ok = False
        try:
            if get_save_method(doc) == 'sync':
                try:
                    do_sync(doc, output, 'Standards Manager -- Bainona-EG')
                    ok = True
                except Exception as ex_sync:
                    # Central unreachable / busy: keep the work in the local copy
                    # so nothing is lost, but this is NOT a success -- central did
                    # not get the standards, and the local is a temp file.
                    do_save(doc)
                    local_path = doc.PathName
                    if row is not None:
                        row.State = 'error'
                        row.Status = ('NOT synced -- central did not get the standards; '
                                      'changes only in the local copy {0} ({1})'.format(
                                          local_path, _short(ex_sync)))
                    self.errors += 1
                    output.print_md('**[ERROR sync {0}]** {1} -- changes saved only in '
                                    'the local copy `{2}`.'.format(
                                        row.Name if row else '?', _short(ex_sync), local_path))
            else:
                do_save(doc)
                ok = True
        except Exception as ex:
            ok = False
            if row is not None:
                row.State = 'error'
                row.Status = 'Error saving -- {0}'.format(_short(ex))
            self.errors += 1
            output.print_md('**[ERROR saving {0}]** {1}'.format(
                row.Name if row else '?', _short(ex)))
        finally:
            try:
                doc.Close(False)
            except Exception:
                pass
            self.current_doc, self.active_row = None, None
            self._refresh()
        return ok

    def _discard_current(self, uiapp):
        if self.current_doc is None:
            return
        self._activate_source(uiapp)
        try:
            self.current_doc.Close(False)
        except Exception:
            pass
        if self.active_row is not None and self.active_row.State != 'done':
            self.active_row.State = 'skipped'
            self.active_row.Status = 'Skipped by user'
            self.skipped += 1
        self.current_doc, self.active_row = None, None
        self._refresh()

    def _activate_source(self, uiapp):
        src_path = self.source_path or (self.window.source_path if self.window else None)
        if not src_path:
            return
        try:
            uiapp.OpenAndActivateDocument(src_path)
        except Exception as ex:
            output.print_md('&nbsp;&nbsp;[source] activate failed: {0}'.format(
                _short(ex)))

    def _post_tps(self, uiapp):
        try:
            cid = RevitCommandId.LookupPostableCommandId(
                PostableCommand.TransferProjectStandards)
            if cid is not None and uiapp.CanPostCommand(cid):
                uiapp.PostCommand(cid)
            else:
                self._instruct('Open Manage -> Transfer Project Standards '
                               'manually, tick ONLY {0}, then Continue.'.format(
                                   self._labels_text(quote=True)))
        except Exception as ex:
            output.print_md('&nbsp;&nbsp;[tps] PostCommand failed: {0}'.format(
                _short(ex)))

    # =========================================================================
    # WATCHER + WINDOW
    # =========================================================================

    def _start_watcher(self):
        if self._watcher is None:
            self._watcher = TPSWatcher(self, self.ext_event)
        src_path = self.source_path or (self.window.source_path if self.window else None)
        src_name = os.path.basename(src_path) if src_path else ''
        src_noext = os.path.splitext(src_name)[0]
        selected_rows = self.window.selected_tps_rows if self.window else []
        self._watcher.start(src_name, src_noext, selected_rows)

    def _labels_text(self, quote=False):
        labels = self.window.selected_labels if self.window is not None else []
        if not labels:
            return 'the selected standards'
        if quote:
            labels = ["'{0}'".format(l) for l in labels]
        if len(labels) == 1:
            return labels[0]
        return ', '.join(labels[:-1]) + ' and ' + labels[-1]

    def _next_pending_row(self):
        if self.window is None:
            return None
        for row in self.window.targets:
            if row.State == 'pending':
                return row
        return None

    def _flush_log(self):
        if self.last_log:
            for line in self.last_log:
                try:
                    output.print_md(line)
                except Exception:
                    pass
            self.last_log = None

    def _finalize(self, message):
        self.finished = True
        if self.window is not None:
            for row in self.window.targets:
                if row.State == 'pending':
                    row.State = 'skipped'
                    row.Status = 'Not processed'
        output.print_md('---')
        output.print_md('### Standards Manager -- summary')
        output.print_md('- Standards: **{0}**'.format(self._labels_text()))
        output.print_md('- Updated : **{0}**'.format(self.done))
        output.print_md('- Skipped : **{0}**'.format(self.skipped))
        output.print_md('- Errors  : **{0}**'.format(self.errors))
        output.print_md('\nThe source file is still open -- you can close it now.')
        self._mode('done')
        self._instruct(None)
        self._status('Finished: {0} updated / {1} skipped / {2} errors. {3}'.format(
            self.done, self.skipped, self.errors, message))
        self._refresh()

    def _refresh(self):
        self._safe(lambda: self.window.refresh_rows())

    def _instruct(self, text):
        self._safe(lambda: self.window.set_instruction(text))

    def _status(self, text):
        self._safe(lambda: self.window.set_status(text))

    def _mode(self, mode):
        self._safe(lambda: self.window.set_mode(mode))

    def _safe(self, fn):
        if self.window is None:
            return
        try:
            fn()
        except Exception:
            pass
