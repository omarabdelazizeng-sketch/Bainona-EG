# -*- coding: utf-8 -*-
# lw_window.py -- modeless WPF window for Standards Manager.
#
# NO Revit writes here. Buttons only set handler.pending_action and raise the
# ExternalEvent; all Revit work runs in lw_handler.LineWeightsHandler.Execute.
#
# Author: Omar Abdelaziz

import os
import re

import clr
clr.AddReference('System.Windows.Forms')

import wpf
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import Visibility
from System.Windows.Forms import FolderBrowserDialog, DialogResult

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from oa_utils import pick_files
import standards_catalog

PATH_XAML  = os.path.join(os.path.dirname(__file__), 'LineWeightsUI.xaml')
_BACKUP_RE = re.compile(r'\.\d{4}\.rvt$', re.IGNORECASE)
_RVT_FILTER = 'Revit Project Files (*.rvt)|*.rvt'


class TargetRow(object):
    """One row in the targets grid. Plain Python object (IronPython INPC is
    unreliable) -- the window rebuilds the collection to refresh the grid."""

    def __init__(self, index, path):
        self.Index      = index
        self.Path       = path
        self.Name       = os.path.basename(path)
        self.Status     = 'Pending'
        self.State      = 'pending'   # pending | active | done | error | skipped
        self.IsSelected = False


class CheckItem(object):
    """One row in the Standards checklist. TwoWay binding writes IsChecked back
    onto this object even without INotifyPropertyChanged -- we only read it,
    never need the UI to react to a code-side change afterwards."""

    def __init__(self, key, label, checked):
        self.Key       = key
        self.Label     = label
        self.IsChecked = checked


class OA_LineWeightsWindow(OABaseWindow):
    """Single-window batch UI. Pick a source, tick which standards to push,
    add targets, click Run; the handler drives the Transfer Project Standards
    dialog for every file."""

    def __init__(self, handler, ext_event):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_LineWeightsWindow, self).__init__()   # injects OAStyles

        self.handler   = handler
        self.ext_event = ext_event
        self.Closed += self.UIe_closed

        self.source_path = None
        self.targets     = []           # list[TargetRow]
        self.mode        = 'idle'       # idle | running | manual | done

        # Resolved on Run(); read by the handler.
        self.selected_tps_rows = []
        self.selected_labels   = []

        self._collection = ObservableCollection[TargetRow]()
        self.UI_grid.ItemsSource = self._collection
        enable_range_tick(self.UI_grid, lambda row: row.IsSelected,
                          self._set_target_ticks, tick_column=0)

        self.standard_items = [
            CheckItem(item.key, item.label, item.default_checked)
            for item in standards_catalog.all_items()
        ]
        self._standards_collection = ObservableCollection[CheckItem]()
        for item in self.standard_items:
            self._standards_collection.Add(item)
        self.UI_standards_list.ItemsSource = self._standards_collection

    # =========================================================================
    # CALLED BY THE HANDLER (runs on the Revit UI thread -- direct updates OK)
    # =========================================================================

    def _set_target_ticks(self, items, value):
        for row in items:
            row.IsSelected = value
        self.refresh_rows()

    def refresh_rows(self):
        self._collection.Clear()
        for row in self.targets:
            self._collection.Add(row)
        self.UI_count.Text = '{0} targets'.format(len(self.targets))

    def set_status(self, text):
        self.UI_status.Text = text

    def set_instruction(self, text):
        if text:
            self.UI_instruction.Text = text
            self.UI_instruction_panel.Visibility = Visibility.Visible
        else:
            self.UI_instruction_panel.Visibility = Visibility.Collapsed

    def set_mode(self, mode):
        """idle | running | manual | done -- toggles footer buttons."""
        self.mode = mode
        auto_vis   = Visibility.Visible if mode in ('idle', 'running', 'done') else Visibility.Collapsed
        manual_vis = Visibility.Visible if mode == 'manual' else Visibility.Collapsed
        self.UI_panel_auto.Visibility   = auto_vis
        self.UI_panel_manual.Visibility = manual_vis

        self.UI_btn_run.IsEnabled  = (mode == 'idle')
        self.UI_btn_stop.IsEnabled = (mode in ('running', 'manual'))
        if mode in ('idle', 'done'):
            self.set_instruction(None)

    # =========================================================================
    # EDITING EVENTS (only allowed while idle)
    # =========================================================================

    def UIe_btn_browse_source(self, sender, e):
        if self.mode != 'idle':
            return
        picked = pick_files('Select the office-standard source file', _RVT_FILTER)
        if picked:
            self.source_path = picked[0]
            self.UI_source_path.Text = picked[0]
            src = os.path.normcase(os.path.abspath(picked[0]))
            kept = [r for r in self.targets
                    if os.path.normcase(os.path.abspath(r.Path)) != src]
            if len(kept) != len(self.targets):
                self.targets = kept
                self._reindex()
                self.refresh_rows()
                self.set_status('Source set; removed the source from the targets.')

    def UIe_btn_add_files(self, sender, e):
        if self.mode != 'idle':
            return
        self._add_paths(pick_files('Select target project files', _RVT_FILTER))

    def UIe_btn_add_folder(self, sender, e):
        if self.mode != 'idle':
            return
        dlg = FolderBrowserDialog()
        dlg.Description = 'Select a folder of .rvt project files'
        if dlg.ShowDialog() != DialogResult.OK:
            return
        folder = dlg.SelectedPath
        try:
            found = [os.path.join(folder, f) for f in os.listdir(folder)
                     if f.lower().endswith('.rvt')]
        except Exception:
            found = []
        self._add_paths(found)

    def UIe_btn_remove(self, sender, e):
        if self.mode != 'idle':
            return
        self.targets = [r for r in self.targets if not r.IsSelected]
        self._reindex()
        self.refresh_rows()

    def UIe_btn_clear(self, sender, e):
        if self.mode != 'idle':
            return
        self.targets = []
        self.refresh_rows()

    # =========================================================================
    # RUN / STOP / CLOSE
    # =========================================================================

    def UIe_btn_run(self, sender, e):
        if self.mode != 'idle':
            return
        if not self.source_path:
            self._alert('Pick a source standard file first.')
            return
        # Revalidate at Run as well as when either file picker changes.
        src = os.path.normcase(os.path.abspath(self.source_path))
        self.targets = [r for r in self.targets
                        if os.path.normcase(os.path.abspath(r.Path)) != src]
        self._reindex()
        self.refresh_rows()
        if not self.targets:
            self._alert('Add at least one target project file other than the source.')
            return

        checked_keys = [item.Key for item in self.standard_items if item.IsChecked]
        if not checked_keys:
            self._alert('Tick at least one standard to push.')
            return

        self.selected_tps_rows = standards_catalog.rows_for(checked_keys)
        self.selected_labels   = standards_catalog.labels_for(checked_keys)

        labels_text = ', '.join(self.selected_labels)
        if not self._confirm(
                'Push {0}\n\nto {1} file(s) from:\n{2}\n\n'
                'This transfers the WHOLE category from the source -- e.g. '
                'ticking Materials replaces/adds ALL materials, not a subset. '
                'The tool will open each file and transfer automatically. '
                'Continue?'.format(
                    labels_text, len(self.targets),
                    os.path.basename(self.source_path))):
            return
        self.set_mode('running')
        self._raise('start')

    def UIe_btn_stop(self, sender, e):
        if self.mode not in ('running', 'manual'):
            return
        if not self._confirm('Stop after the current file? Remaining files '
                             'will be left untouched.'):
            return
        # Do not overwrite the watcher's completion message. The current file
        # still follows its normal transfer and save/sync path.
        self.handler.stop_requested = True
        self.UI_btn_stop.IsEnabled = False
        self.set_status('Stopping after the current file. Finish any manual step first.')

    def UIe_btn_close(self, sender, e):
        self.UIe_header_btn_close(sender, e)

    def UIe_header_btn_close(self, sender, e):
        if self.mode in ('running', 'manual'):
            if not self._confirm('Close and cancel the batch? No more targets will '
                                 'be processed. The current file will be abandoned '
                                 'without saving. Cancel any open Revit dialog '
                                 'so the tool can close that file.'):
                return
        self.Close()

    def UIe_closed(self, sender, e):
        # Also covers the title-bar X, Alt+F4 and owner shutdown. No Revit API
        # calls here: cleanup runs through the ExternalEvent.
        self.handler.cancel_requested = True
        self.handler.window = None
        if self.handler._watcher is not None:
            self.handler._watcher.cancel()
        self.ext_event.Raise()

    # =========================================================================
    # MANUAL-MODE EVENTS
    # =========================================================================

    def UIe_btn_open_dialog(self, sender, e):
        self._raise('repost_tps')

    def UIe_btn_skip_manual(self, sender, e):
        self._raise('manual_skip')

    def UIe_btn_continue(self, sender, e):
        self._raise('manual_continue')

    # =========================================================================
    # INTERNAL
    # =========================================================================

    def _raise(self, action):
        self.handler.pending_action = action
        self.ext_event.Raise()

    def _add_paths(self, paths):
        if not paths:
            return
        src_norm = (os.path.normcase(os.path.abspath(self.source_path))
                    if self.source_path else None)
        existing = set(os.path.normcase(os.path.abspath(r.Path)) for r in self.targets)
        for p in paths:
            norm = os.path.normcase(os.path.abspath(p))
            if _BACKUP_RE.search(p):
                continue
            if norm == src_norm:
                continue
            if norm in existing:
                continue
            existing.add(norm)
            self.targets.append(TargetRow(len(self.targets) + 1, p))
        self._reindex()
        self.refresh_rows()

    def _reindex(self):
        for i, row in enumerate(self.targets):
            row.Index = i + 1
