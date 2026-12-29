# -*- coding: utf-8 -*-
# ram_window.py -- Relinquish All Mine window.
# Author: Omar Abdelaziz
#
# Collects the central models to process. NO Revit writes here: the window
# only reads file headers (BasicFileInfo) and stashes the ticked paths in
# result_paths; script.py opens, synchronizes and closes the files after
# ShowDialog() returns.

import os
import json

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

from pyrevit import script  # Must precede wpf.
import wpf
from System.Collections.ObjectModel import ObservableCollection
from System.Windows.Input import Mouse, Cursors

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.files import pick_files
from ram_files import classify, open_paths, scan_folder, file_keys, unchecked
from ram_other_user import load_gate, attempts_left, SETUP_MESSAGE
from ram_other_user_window import OtherUserDialog

PATH_XAML = os.path.join(os.path.dirname(__file__), 'RelinquishAllMineUI.xaml')

# Remembered between runs: the file list, Compact and the comment.
STATE_PATH = os.path.join(os.environ.get('APPDATA', ''), 'Bainona',
                          'relinquish_all_mine.json')
STATE_VERSION = 1

DEFAULT_COMMENT = 'Relinquish All Mine - Bainona'
DOT = u'  ·  '


class CentralRow(object):
    """One model in the grid. Plain object, no INPC (see CLAUDE.md)."""

    def __init__(self, check):
        self.Path = check.path
        self.FileName = check.file_name
        self.Folder = check.folder
        self.Status = check.status
        self.SavedIn = check.saved_in
        # IsReady: your own Relinquish can run it. IsOpenHere: only blocked
        # because it is open/linked in this Revit, so For another user (a
        # second Revit with nothing open) can still run it. Both can be ticked.
        self.IsReady = check.ready
        self.IsOpenHere = bool(check.open_here)
        self.CanTick = check.other_user_ok
        # A central reached through a picked local copy is listed but NOT
        # ticked: the user has to see that a different file will be opened.
        # Open-here rows start unticked too: your own Relinquish skips them.
        self.IsSelected = check.ready and not check.via_local


class RelinquishAllMineWindow(OABaseWindow):

    def __init__(self, app):
        wpf.LoadComponent(self, PATH_XAML)
        super(RelinquishAllMineWindow, self).__init__()   # injects OAStyles

        self.app = app

        # Results read by script.py after ShowDialog(). None = cancelled.
        # result_action: 'self' (Relinquish button) or 'other_user'.
        self.result_action = None
        self.result_other_user = None
        self.result_paths = None
        self.result_compact = False
        self.result_comment = DEFAULT_COMMENT

        self._rows = []
        self._collection = ObservableCollection[CentralRow]()
        self.UI_files_grid.ItemsSource = self._collection
        enable_range_tick(self.UI_files_grid, lambda item: item.IsSelected,
                          self._set_file_ticks, can_tick=lambda item: item.CanTick,
                          tick_column=0)

        self.UI_user_label.Text = u'Revit {0}{1}User: {2}'.format(
            app.VersionNumber, DOT, app.Username)
        self.UI_txt_comment.Text = DEFAULT_COMMENT

        self._load_state()
        self._refresh()

    # =========================================================================
    # STATE
    # =========================================================================

    def _load_state(self):
        """Restore the remembered list WITHOUT reading the files.

        Reading many headers on a network share freezes Revit, so remembered
        rows come back as "Not checked yet" and unticked; Re-check reads them.
        """
        try:
            if not os.path.isfile(STATE_PATH):
                return
            with open(STATE_PATH, 'r') as f:
                state = json.load(f)
            if state.get('version') != STATE_VERSION:
                return
            self.UI_chk_compact.IsChecked = bool(state.get('compact', False))
            comment = state.get('comment')
            if comment:
                self.UI_txt_comment.Text = comment
            for path in state.get('files', []):
                if path:
                    self._rows.append(CentralRow(unchecked(path)))
            if self._rows:
                self._set_status('{0} remembered models. Click Re-check to read them.'.format(
                    len(self._rows)))
        except Exception:
            # A damaged state file only costs the remembered list.
            self._rows = []

    def save_state(self):
        """Called by script.py after ShowDialog(), whatever the outcome."""
        try:
            folder = os.path.dirname(STATE_PATH)
            if not os.path.isdir(folder):
                os.makedirs(folder)
            state = {
                'version': STATE_VERSION,
                'files': [r.Path for r in self._rows],
                'compact': bool(self.UI_chk_compact.IsChecked),
                'comment': self.UI_txt_comment.Text or '',
            }
            with open(STATE_PATH, 'w') as f:
                json.dump(state, f, indent=2)
        except Exception:
            pass

    # =========================================================================
    # LIST HELPERS
    # =========================================================================

    def _add_paths(self, paths, from_folder, quiet=False):
        """Classify and append paths. Returns (added, duplicates, ignored)."""
        added = duplicates = ignored = 0
        Mouse.OverrideCursor = Cursors.Wait
        try:
            opened = open_paths(self.app)
            seen = set()
            for row in self._rows:
                seen.update(file_keys(row.Path))
            for path in paths:
                check = classify(path, opened)
                # A folder scan finds plenty of plain project files: keep
                # only workshared ones there. Picked files always get a row,
                # so the user sees why one cannot run.
                if from_folder and not check.workshared:
                    ignored += 1
                    continue
                keys = file_keys(check.path)
                if seen.intersection(keys):
                    duplicates += 1
                    continue
                seen.update(keys)
                self._rows.append(CentralRow(check))
                added += 1
        finally:
            Mouse.OverrideCursor = None

        self._rows.sort(key=lambda r: (not r.IsReady, not r.CanTick, r.FileName.lower()))
        if not quiet:
            parts = ['{0} added'.format(added)]
            if duplicates:
                parts.append('{0} already listed'.format(duplicates))
            if ignored:
                parts.append('{0} not workshared, ignored'.format(ignored))
            self._set_status(', '.join(parts) + '.')
        return added, duplicates, ignored

    def _rebuild_collection(self):
        self._collection.Clear()
        for row in self._rows:
            self._collection.Add(row)

    def _ticked(self):
        """Every ticked row that some action can run (yours or For another user)."""
        return [r for r in self._rows if r.IsSelected and r.CanTick]

    def _ticked_ready(self):
        """Ticked rows your own Relinquish can run."""
        return [r for r in self._ticked() if r.IsReady]

    def _update_counts(self):
        total = len(self._rows)
        ready = len([r for r in self._rows if r.IsReady])
        open_here = len([r for r in self._rows if r.IsOpenHere])
        ticked = len(self._ticked())
        text = u'{0} files{3}{1} ready{3}{2} ticked'.format(total, ready, ticked, DOT)
        if open_here:
            text += u'{0}{1} open here (For another user only)'.format(DOT, open_here)
        self.UI_count_label.Text = text
        mine = len(self._ticked_ready())
        self.UI_btn_run.Content = 'Relinquish ({0})'.format(mine)
        self.UI_btn_run.IsEnabled = mine > 0

    def _refresh(self):
        self._rebuild_collection()
        self._update_counts()

    def _set_status(self, text):
        self.UI_status_label.Text = text

    # =========================================================================
    # TOOLBAR EVENTS
    # =========================================================================

    def UIe_btn_add_files(self, sender, e):
        paths = pick_files('Select central models', 'Revit Projects (*.rvt)|*.rvt')
        if not paths:
            return
        self._add_paths(paths, from_folder=False)
        self._refresh()

    def UIe_btn_add_folder(self, sender, e):
        from pyrevit import forms
        root = forms.pick_folder(title='Folder to scan for central models')
        if not root:
            return
        Mouse.OverrideCursor = Cursors.Wait
        try:
            paths, truncated = scan_folder(root)
        finally:
            Mouse.OverrideCursor = None
        if not paths:
            self._set_status('No .rvt files found in {0}.'.format(root))
            return
        self._add_paths(paths, from_folder=True)
        self._refresh()
        if truncated:
            self._alert('The scan stopped after {0} files. Pick a narrower folder '
                        'if a model is missing.'.format(len(paths)))

    def UIe_btn_remove(self, sender, e):
        chosen = list(self.UI_files_grid.SelectedItems)
        if not chosen:
            self._alert('Highlight one or more rows to remove.')
            return
        drop = set(id(r) for r in chosen)
        self._rows = [r for r in self._rows if id(r) not in drop]
        self._set_status('{0} removed.'.format(len(chosen)))
        self._refresh()

    def UIe_btn_clear(self, sender, e):
        if not self._rows:
            return
        if not self._confirm('Remove all {0} models from the list?'.format(len(self._rows))):
            return
        self._rows = []
        self._set_status('List cleared.')
        self._refresh()

    def _set_file_ticks(self, items, value):
        for item in items:
            item.IsSelected = bool(value and item.CanTick)
        self._refresh()

    def UIe_btn_tick_all(self, sender, e):
        self._set_file_ticks(self._rows, True)

    def UIe_btn_tick_none(self, sender, e):
        self._set_file_ticks(self._rows, False)

    def UIe_btn_recheck(self, sender, e):
        if not self._rows:
            return
        ticked = set(r.Path for r in self._rows if r.IsSelected)
        paths = [r.Path for r in self._rows]
        self._rows = []
        self._add_paths(paths, from_folder=False, quiet=True)
        # Keep only ticks the user made; never tick a row they had not ticked.
        for row in self._rows:
            row.IsSelected = row.CanTick and row.Path in ticked
        self._set_status('Re-checked {0} models. Tick the ones to run.'.format(len(self._rows)))
        self._refresh()

    def UIe_row_tick_changed(self, sender, e):
        # The TwoWay binding has already written IsSelected; only the counts move.
        self._update_counts()

    # =========================================================================
    # FOOTER EVENTS
    # =========================================================================

    def UIe_btn_run(self, sender, e):
        ticked = self._ticked_ready()
        skipped = len([r for r in self._ticked() if not r.IsReady])
        if not ticked:
            if skipped:
                self._alert('The ticked models are open or linked in this Revit, so your '
                            'own elements cannot be released from here. Close the model '
                            'that has them open (or linked) and click Re-check, or use '
                            'For another user to release a colleague\'s elements.')
            else:
                self._alert('Tick at least one ready model.')
            return
        compact = bool(self.UI_chk_compact.IsChecked)
        msg = u''
        if skipped:
            msg = (u'{0} ticked model(s) are open or linked in this Revit and will be '
                   u'SKIPPED. Close the model that has them open and click Re-check '
                   u'to include them.\n\n').format(skipped)
        msg += (u'Relinquish everything borrowed by "{0}" in {1} central model(s)?\n\n'
                u'A temporary local copy of each model is opened with all worksets '
                u'closed, synchronized with Relinquish All{2}, then closed and '
                u'deleted. Revit is busy until the last one finishes.\n\n'
                u'IMPORTANT: if you have a local copy of any of these models with '
                u'changes you have NOT synced, sync that local first. Once your '
                u'elements are released, someone else can take them and your '
                u'unsynced changes to them will fail to sync.').format(
                    self.app.Username, len(ticked),
                    ' and Compact' if compact else '')
        if not self._confirm(msg):
            return
        self.result_action = 'self'
        self.result_paths = [r.Path for r in ticked]
        self.result_compact = compact
        self.result_comment = (self.UI_txt_comment.Text or '').strip() or DEFAULT_COMMENT
        self.Close()

    def UIe_btn_other_user(self, sender, e):
        ticked = self._ticked()
        if not ticked:
            self._alert('Tick the models first: the ones where your colleague still '
                        'has borrowed elements.')
            return
        gate = load_gate()
        if gate is None:
            self._alert(SETUP_MESSAGE)
            return
        if attempts_left() <= 0:
            self._alert('Too many wrong passwords in this Revit session. Restart Revit '
                        'to try again.')
            return
        dialog = OtherUserDialog(self.app, gate, len(ticked))
        dialog.Owner = self
        dialog.ShowDialog()
        if not dialog.result_name:
            return
        self.result_action = 'other_user'
        self.result_other_user = dialog.result_name
        self.result_paths = [r.Path for r in ticked]
        self.result_compact = bool(self.UI_chk_compact.IsChecked)
        # Only what the user typed; the "for X by Y" prefix is added later.
        typed = (self.UI_txt_comment.Text or '').strip()
        self.result_comment = '' if typed == DEFAULT_COMMENT else typed
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.result_paths = None
        self.Close()
