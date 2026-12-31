# -*- coding: utf-8 -*-
"""Family Purge progress: a small owned modeless window. It never calls Revit.

script.py shows it with .Show(), calls set_file / set_family as the work goes,
asks should_stop() after each family, and calls finish() at the end. Closing it
with X only asks to stop, like "Stop after this family".
"""
import os
import time

# pyRevit adds the IronPython WPF search paths; it must precede import wpf.
from pyrevit import script as _pyrevit_paths  # noqa: F401
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('WindowsBase')
import wpf
from System import IntPtr
from System.Windows import WindowStartupLocation
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Threading import (DispatcherPriority, Dispatcher, DispatcherFrame,
                                      DispatcherOperationCallback)
from bainona.wpf import OABaseWindow
from bainona.family_purge_logic import elapsed_text

PATH_XAML = os.path.join(os.path.dirname(__file__), 'FamilyPurgeProgressUI.xaml')


class FamilyPurgeProgress(OABaseWindow):
    """Pump WPF only between families; stopping is cooperative."""

    def __init__(self, title, owner_handle=None):
        self.stop_requested = False
        self._finished = False
        self._started = time.time()
        wpf.LoadComponent(self, PATH_XAML)
        super(FamilyPurgeProgress, self).__init__()
        if owner_handle:
            handle = owner_handle if isinstance(owner_handle, IntPtr) else IntPtr(owner_handle)
            WindowInteropHelper(self).Owner = handle
            self.WindowStartupLocation = WindowStartupLocation.CenterOwner
        self.Title = title
        self.UI_title.Text = title
        self.Closing += self._on_closing

    # -- pumping: same pattern as Sheet Studio's ssn_progress.py ---------------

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
        # Revit blocks this thread while a family is processed, so a click on
        # "Stop after this family" waits in the queue as separate mouse-down/up
        # messages. One Background Invoke processes only part of them: drain
        # repeatedly instead.
        deadline = time.time() + seconds
        while True:
            self._do_events()
            if time.time() >= deadline:
                break
            time.sleep(0.01)

    # -- updates ---------------------------------------------------------------

    def _tick(self):
        self.UI_elapsed.Text = u'Elapsed {0}'.format(elapsed_text(time.time() - self._started))

    def set_file(self, index, total, name):
        self.UI_line_file.Text = u'File {0} of {1}: {2}'.format(index, total, name)
        self.UI_line_family.Text = u'Opening...'
        self.UI_progress_bar.Maximum = 1
        self.UI_progress_bar.Value = 0
        self._tick()
        self.pump()

    def set_family(self, index, total, name):
        self.UI_line_family.Text = u'Family {0} of {1}: {2}'.format(index, total, name)
        self.UI_progress_bar.Maximum = max(1, total)
        self.UI_progress_bar.Value = max(0, index - 1)
        self._tick()
        self.pump()

    def should_stop(self):
        # A short drain so a click made while Revit was busy is seen now.
        self._tick()
        self.pump(0.05)
        return self.stop_requested

    # -- stop / close ----------------------------------------------------------

    def UIe_btn_stop(self, sender, e):
        self.stop_requested = True
        self.UI_btn_stop.IsEnabled = False
        self.UI_btn_stop.Content = u'Stopping after this family...'
        self.UI_progress_note.Text = u'Stop requested. Finished families are kept.'

    def UIe_header_btn_close(self, sender, e):
        self.UIe_btn_stop(sender, e)

    def _on_closing(self, sender, e):
        if not self._finished:
            e.Cancel = True
            self.UIe_btn_stop(sender, e)

    def finish(self):
        self._finished = True
        self.Close()
