# -*- coding: utf-8 -*-
"""Sheet Studio -- the window fits the screen it opens on and comes back at its last size and place.

Per user: %APPDATA%\\Bainona\\sheet_studio_window.json. A broken or missing file means the
default size, centred on Revit's screen. Nothing here may stop the window from opening or closing.
"""
import os

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('System.Windows.Forms')
from System import Action, IntPtr
from System.Windows import PresentationSource, WindowStartupLocation, WindowState
from System.Windows.Forms import Screen
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Threading import DispatcherPriority

from bainona.errors import _log_error
from bainona.sheet_studio_logic import load_json, save_json
import ssn_finish_logic as logic

TOOL = 'Sheet Studio'


def geometry_path():
    root = os.environ.get('APPDATA')
    return os.path.join(root, 'Bainona', 'sheet_studio_window.json') if root else None


class WindowFit(object):
    def __init__(self, window):
        self.window = window
        self._maximize = False
        window.SourceInitialized += self.UIe_source_initialized
        window.Loaded += self.UIe_loaded
        window.Closing += self.UIe_closing
        window.Closed += self.UIe_closed

    def _areas(self):
        """(work areas of all screens, work area of Revit's screen), in this window's DIPs."""
        window = self.window
        matrix = PresentationSource.FromVisual(window).CompositionTarget.TransformFromDevice
        scale_x, scale_y = matrix.M11, matrix.M22

        def dips(screen):
            area = screen.WorkingArea
            return (area.Left * scale_x, area.Top * scale_y, area.Right * scale_x, area.Bottom * scale_y)
        helper = WindowInteropHelper(window)
        handle = helper.Owner if helper.Owner != IntPtr.Zero else helper.Handle
        return [dips(screen) for screen in Screen.AllScreens], dips(Screen.FromHandle(handle))

    def UIe_source_initialized(self, sender, args):
        window = self.window
        try:
            path = geometry_path()
            record = logic.read_geometry(load_json(path) if path else None)
            areas, home = self._areas()
            placed = logic.place_window(record, areas, home, (window.Width, window.Height),
                                        (window.MinWidth, window.MinHeight))
            window.WindowStartupLocation = WindowStartupLocation.Manual
            window.MinWidth, window.MinHeight = placed['min_width'], placed['min_height']
            window.Width, window.Height = placed['width'], placed['height']
            window.Left, window.Top = placed['left'], placed['top']
            self._maximize = placed['maximized']
        except Exception as ex:
            _log_error(TOOL, 'Window size', ex)  # The XAML size and centre stay.

    def UIe_loaded(self, sender, args):
        if self._maximize:
            self._maximize = False
            # After the first layout: the base window's maximise reads the screen the window is on.
            self.window.Dispatcher.BeginInvoke(DispatcherPriority.Loaded, Action(self._maximise))

    def _maximise(self):
        try:
            if not getattr(self.window, '_oa_maximized', False):
                self.window.UIe_header_btn_maximize(None, None)
        except Exception as ex:
            _log_error(TOOL, 'Window maximise', ex)

    def UIe_closing(self, sender, args):
        if args.Cancel:
            return
        window = self.window
        try:
            fitted = bool(getattr(window, '_oa_maximized', False))
            maximized = fitted or window.WindowState == WindowState.Maximized
            bounds = getattr(window, '_oa_restore_bounds', None) if fitted else None
            if bounds is None and window.WindowState != WindowState.Normal:
                rect = window.RestoreBounds
                bounds = None if rect.IsEmpty else (rect.Left, rect.Top, rect.Width, rect.Height)
            if bounds is None and window.WindowState == WindowState.Normal:
                bounds = (window.Left, window.Top, window.ActualWidth, window.ActualHeight)
            record = logic.geometry_record(*(tuple(bounds or (None,) * 4) + (maximized,)))
            path = geometry_path()
            if record is not None and path:
                save_json(path, record)  # A failed save only means the default next time.
        except Exception as ex:
            _log_error(TOOL, 'Window size', ex)

    def UIe_closed(self, sender, args):
        window = self.window
        window.SourceInitialized -= self.UIe_source_initialized
        window.Loaded -= self.UIe_loaded
        window.Closing -= self.UIe_closing
        window.Closed -= self.UIe_closed
