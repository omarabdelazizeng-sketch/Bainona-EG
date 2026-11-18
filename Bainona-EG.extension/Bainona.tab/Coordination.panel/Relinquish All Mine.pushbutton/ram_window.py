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

import wpf
from System.Collections.ObjectModel import ObservableCollection
from System.Windows.Input import Mouse, Cursors

from bainona.wpf import OABaseWindow
from bainona.files import pick_files
from ram_files import classify, open_paths, scan_folder, norm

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
        self.IsReady = check.ready
        self.IsSelected = check.ready


class RelinquishAllMineWindow(OABaseWindow):

    def __init__(self, app):
        wpf.LoadComponent(self, PATH_XAML)
        super(RelinquishAllMineWindow, self).__init__()   # injects OAStyles

        self.app = app

        # Results read by script.py after ShowDialog(). None = cancelled.
        self.result_paths = None
        self.result_compact = False
        self.result_comment = DEFAULT_COMMENT

        self._rows = []
        self._collection = ObservableCollection[CentralRow]()
        self.UI_files_grid.ItemsSource = self._collection

        self.UI_user_label.Text = u'Revit {0}{1}User: {2}'.format(
            app.VersionNumber, DOT, app.Username)
        self.UI_txt_comment.Text = DEFAULT_COMMENT

        self._load_state()
        self._refresh()

    # =========================================================================
    # STATE
    # =========================================================================

    def _load_state(self):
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
            files = [p for p in state.get('files', []) if p]
            if files:
                self._add_paths(files, from_folder=False, quiet=True)
        except Exception:
            # A damaged state file only costs the remembered list.
            pass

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
            existing = set(norm(r.Path) for r in self._rows)
            for path in paths:
                check = classify(path, opened)
                # A folder scan finds plenty of plain project files: keep
                # only workshared ones there. Picked files always get a row,
                # so the user sees why one cannot run.
                if from_folder and not check.workshared:
                    ignored += 1
                    continue
                key = norm(check.path)
                if key in existing:
                    duplicates += 1
                    continue
                existing.add(key)
                self._rows.append(CentralRow(check))
                added += 1
        finally:
            Mouse.OverrideCursor = None

        self._rows.sort(key=lambda r: (not r.IsReady, r.FileName.lower()))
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
        return [r for r in self._rows if r.IsSelected and r.IsReady]

    def _update_counts(self):
        total = len(self._rows)
        ready = len([r for r in self._rows if r.IsReady])
        ticked = len(self._ticked())
        self.UI_count_label.Text = u'{0} files{3}{1} ready{3}{2} ticked'.format(
            total, ready, ticked, DOT)
        self.UI_btn_run.Content = 'Relinquish ({0})'.format(ticked)
        self.UI_btn_run.IsEnabled = ticked > 0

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

    def UIe_btn_tick_all(self, sender, e):
        for row in self._rows:
            row.IsSelected = row.IsReady
        self._refresh()

    def UIe_btn_tick_none(self, sender, e):
        for row in self._rows:
            row.IsSelected = False
        self._refresh()

    def UIe_btn_recheck(self, sender, e):
        if not self._rows:
            return
        ticked = set(norm(r.Path) for r in self._rows if r.IsSelected)
        paths = [r.Path for r in self._rows]
        self._rows = []
        self._add_paths(paths, from_folder=False, quiet=True)
        for row in self._rows:
            row.IsSelected = row.IsReady and norm(row.Path) in ticked
        self._set_status('Re-checked {0} models.'.format(len(self._rows)))
        self._refresh()

    def UIe_row_tick_changed(self, sender, e):
        # The TwoWay binding has already written IsSelected; only the counts move.
        self._update_counts()

    # =========================================================================
    # FOOTER EVENTS
    # =========================================================================

    def UIe_btn_run(self, sender, e):
        ticked = self._ticked()
        if not ticked:
            self._alert('Tick at least one ready model.')
            return
        compact = bool(self.UI_chk_compact.IsChecked)
        msg = ('Relinquish everything borrowed by "{0}" in {1} central model(s)?\n\n'
               'Each model is opened with all worksets closed, synchronized with '
               'Relinquish All{2}, then closed without saving anything else. '
               'Revit is busy until the last one finishes.').format(
                   self.app.Username, len(ticked),
                   ' and Compact' if compact else '')
        if not self._confirm(msg):
            return
        self.result_paths = [r.Path for r in ticked]
        self.result_compact = compact
        self.result_comment = (self.UI_txt_comment.Text or '').strip() or DEFAULT_COMMENT
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_paths = None
        self.Close()
