# -*- coding: utf-8 -*-
"""Owned modeless export progress; no Revit work is performed by this window."""
import os

# pyRevit adds the IronPython WPF search paths; it must precede import wpf.
from pyrevit import script as _pyrevit_paths  # noqa: F401
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('WindowsBase')
import wpf
from System import IntPtr
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import WindowStartupLocation
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Threading import (DispatcherPriority, Dispatcher, DispatcherFrame,
                                      DispatcherOperationCallback)
import time
from bainona.path_planner import format_extension
from bainona.wpf import OABaseWindow

try:
    text_type = unicode
except NameError:
    text_type = str


def _duration(value):
    if value is None:
        return 'Estimating...'
    seconds = max(0, int(value))
    return '{0:02d}:{1:02d}:{2:02d}'.format(seconds // 3600, (seconds // 60) % 60, seconds % 60)


def _size_time(size, seconds):
    duration = '{0:.1f} s'.format(max(0, seconds))
    if size is None:
        return duration
    size = max(0, size)
    label = ('{0:.1f} MB'.format(size / (1024.0 * 1024.0)) if size >= 1024 * 1024 else
             '{0:.0f} KB'.format(size / 1024.0) if size >= 1024 else '{0} B'.format(size))
    return u'{0} · {1}'.format(label, duration)


class ProgressRow(object):
    def __init__(self, job, index):
        self.JobId = job.job_id
        self.Number = str(index)
        self.Name = job.primary_stem
        extension = format_extension(job.format, options=job.options)
        self.Format = extension[1:].upper()
        self.FileName = job.primary_stem + extension
        self.Status = 'Queued'
        self.StatusIcon = u'\ue823'
        self.SizeTime = ''
        self.Reason = ''


class ExportProgressWindow(OABaseWindow):
    """Pump WPF only at runner progress boundaries; cancellation is cooperative."""
    def __init__(self, jobs, document_title='', owner_handle=None):
        self.cancel_requested = False
        self._finished = False
        self._rows = [ProgressRow(job, i + 1) for i, job in enumerate(jobs)]
        self._by_id = dict((r.JobId, r) for r in self._rows)
        self._job_started = {}
        self._completed = set()
        wpf.LoadComponent(self, os.path.join(os.path.dirname(__file__), 'ExportProgressNextUI.xaml'))
        super(ExportProgressWindow, self).__init__()
        if owner_handle:
            handle = owner_handle if isinstance(owner_handle, IntPtr) else IntPtr(owner_handle)
            WindowInteropHelper(self).Owner = handle
            self.WindowStartupLocation = WindowStartupLocation.CenterOwner
        self.UI_progress_subtitle.Text = u'{0} · Batch of {1} files'.format(document_title, len(jobs))
        self.UI_progress_bar.Maximum = max(1, len(jobs))
        self.UI_progress_bar.Value = 0
        self._collection = ObservableCollection[ProgressRow]()
        for row in self._rows:
            self._collection.Add(row)
        self.UI_export_progress_grid.ItemsSource = self._collection
        self.Closing += self._on_closing

    def _do_events(self):
        # Classic WPF DoEvents: a nested frame that ends only after every queued
        # higher-priority item (render, mouse down/up) has been processed.
        frame = DispatcherFrame()

        def _exit(arg):
            arg.Continue = False
            return None

        self.Dispatcher.BeginInvoke(DispatcherPriority.Background,
                                    DispatcherOperationCallback(_exit), frame)
        Dispatcher.PushFrame(frame)

    def pump(self, seconds=0.0):
        # Revit's Export blocks this thread, so a click on "Cancel after this
        # file" waits in the queue as separate mouse-down/up messages. One
        # Background Invoke processed only part of them: live, a cancel clicked
        # during file 2 took effect after file 5. Drain repeatedly instead.
        deadline = time.time() + seconds
        while True:
            self._do_events()
            if time.time() >= deadline:
                break
            time.sleep(0.01)

    def update_progress(self, event):
        index, total = event.get('index', 0), event.get('total', len(self._rows))
        state, job_id = event.get('state', 'planned'), event.get('job_id', '')
        elapsed = event.get('elapsed_s')
        elapsed = elapsed if elapsed is not None else 0
        row = self._by_id.get(job_id)
        name = row.FileName if row is not None else event.get('stem', '')
        if state == 'planned':
            self._job_started[job_id] = elapsed
            self.UI_progress_headline.Text = u'Exporting {0} of {1} · {2}'.format(index, total, name)
        else:
            self._completed.add(job_id)
            self.UI_progress_headline.Text = u'{0} {1} of {2} · {3}'.format(state.capitalize(), index, total, name)
        if row is not None:
            row.Status = 'Exporting' if state == 'planned' else state.capitalize()
            row.StatusIcon = {'Exported': u'\ue73e', 'Failed': u'\ue711',
                              'Skipped': u'\ue711', 'Exporting': u'\ue895'}.get(row.Status, u'\ue823')
            row.Reason = event.get('message', '')
            if state != 'planned':
                row.SizeTime = _size_time(event.get('size_bytes'), event.get(
                    'duration_s', max(0, elapsed - self._job_started.get(job_id, elapsed))))
            self.UI_export_progress_grid.Items.Refresh()
            self.UI_export_progress_grid.ScrollIntoView(row)
        complete = len(self._completed)
        self.UI_progress_bar.Value = complete
        self.UI_progress_percent.Text = '{0:.0f}% completed'.format(100.0 * complete / max(1, total))
        self.UI_progress_message.Text = event.get('message', '')
        self.UI_progress_elapsed.Text = 'Elapsed: ' + _duration(elapsed)
        self.UI_progress_remaining.Text = 'Remaining: ' + _duration(event.get('eta_s'))
        self.UI_progress_speed.Text = '{0:.1f} s/file'.format(float(elapsed) / complete) if complete else ''
        counts = dict((s, sum(1 for r in self._rows if r.Status == s))
                      for s in ('Exported', 'Failed', 'Skipped', 'Exporting', 'Queued'))
        self.UI_progress_counts.Text = u'{0} exported · {1} failed · {2} skipped · {3} pending'.format(
            counts['Exported'], counts['Failed'], counts['Skipped'], counts['Queued'])
        self.pump()

    def should_cancel(self):
        self.pump(0.15)
        return self.cancel_requested

    def UIe_btn_cancel_export(self, sender, e):
        self.cancel_requested = True
        self.UI_cancel_export.IsEnabled = False
        self.UI_cancel_export.Content = 'Stopping after this file...'
        self.UI_progress_message.Text = 'Cancel requested. Finished files are kept.'

    def UIe_header_btn_close(self, sender, e):
        self.UIe_btn_cancel_export(sender, e)

    def _on_closing(self, sender, e):
        if not self._finished:
            e.Cancel = True
            self.UIe_btn_cancel_export(sender, e)

    def finish(self):
        self._finished = True
        self.Close()
