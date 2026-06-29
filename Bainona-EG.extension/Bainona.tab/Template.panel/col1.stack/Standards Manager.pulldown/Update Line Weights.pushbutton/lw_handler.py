# -*- coding: utf-8 -*-
# lw_handler.py -- IExternalEventHandler for Update Line Weights.
#
# This is where ALL Revit work happens (open / activate / save-sync / close /
# PostCommand). It runs in a valid Revit API context, raised by the modeless
# window via ExternalEvent.Raise(). NEVER do Revit writes in the window's WPF
# event handlers -- they only set self.pending_action and raise the event.
#
# Author: Omar Abdelaziz

import os
import datetime
import tempfile
import traceback

from Autodesk.Revit.DB import (
    BasicFileInfo,
    ModelPathUtils,
    WorksharingUtils,
)
from Autodesk.Revit.UI import (
    IExternalEventHandler,
    RevitCommandId,
    PostableCommand,
)

from pyrevit import script as pyscript

from oa_utils import get_save_method, do_save, do_sync

output = pyscript.get_output()


def _short(ex):
    """First line of an exception message, for compact status text."""
    return str(ex).split('\n')[0]


class LineWeightsHandler(IExternalEventHandler):
    """Drives the batch loop one step per ExternalEvent.Raise().

    State carried across raises:
        self.window        -- the modeless OA_LineWeightsWindow (set after Show)
        self.template_path -- office-standard source .rvt (kept open all batch)
        self.template_name -- display name for the Transfer dialog hint
        self.rows          -- list of TargetRow (Index/Name/Path/Status)
        self.current_doc   -- the target currently open & active (or None)
        self.active_row    -- its TargetRow (or None)
    """

    def __init__(self, template_path, rows):
        self.window        = None
        self.template_path = template_path
        self.template_name = os.path.basename(template_path)
        self.rows          = rows
        self.current_doc   = None
        self.active_row    = None
        self.finished      = False

        self.pending_action = None   # 'next' | 'skip' | 'finish'

        self.done    = 0
        self.skipped = 0
        self.errors  = 0

    # =========================================================================
    # IExternalEventHandler
    # =========================================================================

    def GetName(self):
        return 'Bainona-EG -- Update Line Weights'

    def Execute(self, uiapp):
        if self.finished:
            return
        try:
            action = self.pending_action
            if action == 'next':
                self._do_next(uiapp)
            elif action == 'skip':
                self._do_skip(uiapp)
            elif action == 'finish':
                self._do_finish(uiapp)
        except Exception as ex:
            output.print_md('**[ERROR]** {0}'.format(_short(ex)))
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            self._status('Error: {0}'.format(_short(ex)))
        finally:
            self.pending_action = None

    # =========================================================================
    # ACTIONS
    # =========================================================================

    def _do_next(self, uiapp):
        """Save+close the current target (if any) and open the next one,
        then pop the Transfer Project Standards dialog on it."""
        prev_doc, prev_row = self.current_doc, self.active_row

        nxt_doc, nxt_row = self._open_next_openable(uiapp)

        if nxt_doc is not None:
            # The new target is now active, so the previous one is inactive
            # and safe to save + close.
            if prev_doc is not None:
                self._save_and_close(prev_doc, prev_row)

            self.current_doc, self.active_row = nxt_doc, nxt_row
            nxt_row.Status = 'OPEN -- transfer now, then Save & Next'
            self._refresh()
            self._instruct(
                "Target open: '{0}'.\n"
                "In the Transfer Project Standards dialog: set 'Copy from' = "
                "'{1}', tick ONLY 'Line Weights', click OK. Then come back here "
                "and click 'Start / Save & Next'.".format(
                    nxt_row.Name, self.template_name))
            self._status('{0} done, {1} skipped, {2} errors.'.format(
                self.done, self.skipped, self.errors))
            self._post_tps(uiapp)
        else:
            # Queue exhausted -- close the final target then finalize.
            if prev_doc is not None:
                self._activate_template(uiapp)
                self._save_and_close(prev_doc, prev_row)
                self.current_doc, self.active_row = None, None
            self._finalize('All target files processed.')

    def _do_skip(self, uiapp):
        """Discard the current target (no save) and advance."""
        self._discard_current(uiapp)
        self._do_next(uiapp)

    def _do_finish(self, uiapp):
        """Stop the batch. Save+close the current target, mark the rest
        'Not processed', leave the template open."""
        if self.current_doc is not None:
            self._activate_template(uiapp)
            self._save_and_close(self.current_doc, self.active_row)
            self.current_doc, self.active_row = None, None
        for row in self.rows:
            if row.Status == 'Pending':
                row.Status = 'Not processed'
        self._finalize('Stopped by user.')

    # =========================================================================
    # HELPERS -- document lifecycle
    # =========================================================================

    def _open_next_openable(self, uiapp):
        """Open the next Pending target as the active document, skipping any
        that cannot be processed. Returns (doc, row) or (None, None)."""
        while True:
            row = self._next_pending_row()
            if row is None:
                return None, None

            self._status('Opening: {0} ...'.format(row.Name))
            doc, skip = self._open_target(uiapp, row.Path)
            if skip is not None:
                row.Status = 'Skipped -- {0}'.format(skip)
                self.skipped += 1
                self._refresh()
                continue
            return doc, row

    def _open_target(self, uiapp, path):
        """Open one target active. Returns (doc, None) or (None, skip_reason)."""
        if not os.path.exists(path):
            return None, 'file not found'
        if not os.access(path, os.W_OK):
            return None, 'read-only'

        # Workshared central models: create a fresh local first, then open it,
        # so syncing propagates back to central rather than editing it directly.
        is_workshared = False
        try:
            bfi = BasicFileInfo.Extract(path)
            is_workshared = bool(bfi.IsWorkshared)
        except Exception:
            is_workshared = False

        open_path = path
        if is_workshared:
            try:
                open_path = self._create_local(path)
            except Exception as ex:
                # Fall back to opening the file directly (e.g. already a local).
                output.print_md(
                    '&nbsp;&nbsp;[local] CreateNewLocal failed, opening directly: '
                    '{0}'.format(_short(ex)))
                open_path = path

        try:
            uidoc = uiapp.OpenAndActivateDocument(open_path)
        except Exception as ex:
            return None, 'open failed: {0}'.format(_short(ex))

        doc = uidoc.Document
        if doc.IsLinked:
            return None, 'loaded as a Revit Link elsewhere'
        if doc.IsFamilyDocument:
            try:
                doc.Close(False)
            except Exception:
                pass
            return None, 'family document'
        return doc, None

    def _create_local(self, central_path):
        """CreateNewLocal in a temp dir; returns the local file path."""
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

    def _save_and_close(self, doc, row):
        """Save (or sync) then close a non-active document; update its row."""
        try:
            method = get_save_method(doc)
            if method == 'sync':
                do_sync(doc, output)
            else:
                do_save(doc)
            if row is not None:
                row.Status = 'Done -- line weights updated'
            self.done += 1
        except Exception as ex:
            if row is not None:
                row.Status = 'Error saving -- {0}'.format(_short(ex))
            self.errors += 1
            output.print_md('**[ERROR saving {0}]** {1}'.format(
                row.Name if row else '?', _short(ex)))
        finally:
            try:
                doc.Close(False)
            except Exception:
                pass
            self._refresh()

    def _discard_current(self, uiapp):
        """Close the current target without saving and mark it skipped."""
        if self.current_doc is None:
            return
        self._activate_template(uiapp)
        try:
            self.current_doc.Close(False)
        except Exception:
            pass
        if self.active_row is not None:
            self.active_row.Status = 'Skipped by user'
        self.skipped += 1
        self.current_doc, self.active_row = None, None
        self._refresh()

    def _activate_template(self, uiapp):
        """Bring the (already-open) template to front so the active target can
        be closed. Activating an open file does not reopen it."""
        try:
            uiapp.OpenAndActivateDocument(self.template_path)
        except Exception as ex:
            output.print_md('&nbsp;&nbsp;[template] activate failed: {0}'.format(
                _short(ex)))

    def _post_tps(self, uiapp):
        """Pop the Transfer Project Standards dialog on the active document."""
        try:
            cid = RevitCommandId.LookupPostableCommandId(
                PostableCommand.TransferProjectStandards)
            if cid is not None and uiapp.CanPostCommand(cid):
                uiapp.PostCommand(cid)
            else:
                self._instruct(
                    "Open Manage -> Transfer Project Standards manually for "
                    "'{0}', tick ONLY 'Line Weights', then click "
                    "'Start / Save & Next'.".format(
                        self.active_row.Name if self.active_row else ''))
        except Exception as ex:
            output.print_md('&nbsp;&nbsp;[tps] PostCommand failed: {0}'.format(
                _short(ex)))

    # =========================================================================
    # HELPERS -- queue + window
    # =========================================================================

    def _next_pending_row(self):
        for row in self.rows:
            if row.Status == 'Pending':
                return row
        return None

    def _finalize(self, message):
        self.finished = True
        output.print_md('---')
        output.print_md('### Update Line Weights -- summary')
        output.print_md('- Updated : **{0}**'.format(self.done))
        output.print_md('- Skipped : **{0}**'.format(self.skipped))
        output.print_md('- Errors  : **{0}**'.format(self.errors))
        output.print_md(
            '\nThe source template is still open. You can close it now.')
        self._instruct('{0} The template is still open -- close it when ready.'
                       .format(message))
        self._status('Finished: {0} updated, {1} skipped, {2} errors.'.format(
            self.done, self.skipped, self.errors))
        if self.window is not None:
            try:
                self.window.set_finished()
            except Exception:
                pass

    def _refresh(self):
        if self.window is not None:
            try:
                self.window.refresh_rows()
            except Exception:
                pass

    def _instruct(self, text):
        if self.window is not None:
            try:
                self.window.set_instruction(text)
            except Exception:
                pass

    def _status(self, text):
        if self.window is not None:
            try:
                self.window.set_status(text)
            except Exception:
                pass
