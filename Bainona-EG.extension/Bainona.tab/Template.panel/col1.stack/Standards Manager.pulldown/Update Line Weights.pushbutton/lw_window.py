# -*- coding: utf-8 -*-
# lw_window.py -- modeless WPF window for Update Line Weights.
#
# NO Revit writes here. Buttons only set handler.pending_action and raise the
# ExternalEvent; all Revit work runs in lw_handler.LineWeightsHandler.Execute.
#
# Author: Omar Abdelaziz

import os

import wpf
from System.Collections.ObjectModel import ObservableCollection
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'LineWeightsUI.xaml')


class TargetRow(object):
    """One row in the queue grid. Plain Python object (IronPython INPC is
    unreliable) -- the window rebuilds the collection to refresh the grid."""

    def __init__(self, index, path):
        self.Index  = index
        self.Path   = path
        self.Name   = os.path.basename(path)
        self.Status = 'Pending'


class OA_LineWeightsWindow(OABaseWindow):
    """Modeless wizard driving the per-file Transfer Project Standards loop."""

    def __init__(self, rows, template_path, handler, ext_event):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_LineWeightsWindow, self).__init__()   # injects OAStyles

        self.rows          = rows
        self.template_path = template_path
        self.handler       = handler
        self.ext_event     = ext_event
        self.finished      = False

        self._collection = ObservableCollection[TargetRow]()
        self.refresh_rows()
        self.UI_grid.ItemsSource = self._collection

        self.UI_source_label.Text = 'Source standard: {0}'.format(
            os.path.basename(template_path))

    # =========================================================================
    # METHODS CALLED BY THE HANDLER (same UI thread -- direct updates are safe)
    # =========================================================================

    def refresh_rows(self):
        self._collection.Clear()
        for row in self.rows:
            self._collection.Add(row)

    def set_instruction(self, text):
        self.UI_instruction.Text = text

    def set_status(self, text):
        self.UI_status.Text = text

    def set_finished(self):
        self.finished = True
        self.UI_btn_next.IsEnabled = False
        self.UI_btn_skip.IsEnabled = False
        self.UI_btn_finish.Content = 'Close'

    # =========================================================================
    # EVENTS  (no Revit writes -- raise the external event)
    # =========================================================================

    def UIe_btn_next(self, sender, e):
        if self.finished:
            return
        self.handler.pending_action = 'next'
        self.ext_event.Raise()

    def UIe_btn_skip(self, sender, e):
        if self.finished:
            return
        if self.handler.current_doc is None:
            self._alert('No file is open yet. Click "Start / Save & Next" first.')
            return
        self.handler.pending_action = 'skip'
        self.ext_event.Raise()

    def UIe_btn_finish(self, sender, e):
        if self.finished:
            self.Close()
            return
        if not self._confirm('Stop the batch now? The current file will be '
                             'saved; remaining files will be left untouched.'):
            return
        self.handler.pending_action = 'finish'
        self.ext_event.Raise()

    def UIe_header_btn_close(self, sender, e):
        if not self.finished:
            if not self._confirm('Close the window and abandon the batch? '
                                 'Any file left open will NOT be saved by the '
                                 'tool.'):
                return
        self.Close()
