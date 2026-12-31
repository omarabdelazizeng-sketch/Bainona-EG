# -*- coding: utf-8 -*-
"""Sheet Studio -- the window fits the screen it opens on and comes back at its last size and place.

Per user: %APPDATA%\\Bainona\\sheet_studio_window.json. A broken or missing file means the
default size, centred on Revit's screen. Nothing here may stop the window from opening or closing.
"""
import ctypes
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


class _Rect(ctypes.Structure):
    _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long), ('right', ctypes.c_long), ('bottom', ctypes.c_long)]


def _screen_scale(screen):
    """Device pixels per DIP of one screen (GetDpiForMonitor, Windows 8.1+). Raises when it cannot tell."""
    user32, shcore = ctypes.WinDLL('user32'), ctypes.WinDLL('shcore')
    user32.MonitorFromRect.restype = ctypes.c_void_p
    user32.MonitorFromRect.argtypes = [ctypes.POINTER(_Rect), ctypes.c_uint]
    shcore.GetDpiForMonitor.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_uint),
                                        ctypes.POINTER(ctypes.c_uint)]
    bounds = screen.Bounds
    rect = _Rect(bounds.Left, bounds.Top, bounds.Right, bounds.Bottom)
    monitor = user32.MonitorFromRect(ctypes.byref(rect), 2)  # MONITOR_DEFAULTTONEAREST
    dpi_x, dpi_y = ctypes.c_uint(0), ctypes.c_uint(0)
    if not monitor or shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) != 0:
        raise ValueError('GetDpiForMonitor failed')
    if not 48 <= dpi_x.value <= 960:
        raise ValueError('GetDpiForMonitor gave {0}'.format(dpi_x.value))
    return dpi_x.value / 96.0


class WindowFit(object):
    def __init__(self, window):
        self.window = window
        self._maximize, self._placed = False, None
        window.SourceInitialized += self.UIe_source_initialized
        window.Loaded += self.UIe_loaded
        window.Closing += self.UIe_closing
        window.Closed += self.UIe_closed

    def _now(self):
        """Device pixels per DIP that WPF uses for this window right now."""
        return PresentationSource.FromVisual(self.window).CompositionTarget.TransformToDevice.M11

    def _areas(self):
        """(work areas of all screens, Revit's screen), in device pixels, each with its own scale.
        When the scale of a screen cannot be read, every screen gets this window's scale (as before)."""
        now = self._now()
        try:
            scales = [_screen_scale(screen) for screen in Screen.AllScreens]
        except Exception as ex:
            _log_error(TOOL, 'Screen scaling', ex)
            scales = [now] * len(Screen.AllScreens)

        def area(screen, scale):
            work = screen.WorkingArea
            return (work.Left, work.Top, work.Right, work.Bottom, scale)
        areas = [area(screen, scale) for screen, scale in zip(Screen.AllScreens, scales)]
        helper = WindowInteropHelper(self.window)
        handle = helper.Owner if helper.Owner != IntPtr.Zero else helper.Handle
        home = Screen.FromHandle(handle)
        found = [one for screen, one in zip(Screen.AllScreens, areas) if screen.DeviceName == home.DeviceName]
        return areas, found[0] if found else area(home, now)

    def _apply(self):
        """Puts the placed window on screen with the scale WPF uses for it now."""
        window = self.window
        values = logic.window_values(self._placed, self._now())
        window.MinWidth, window.MinHeight = values['MinWidth'], values['MinHeight']
        window.Width, window.Height = values['Width'], values['Height']
        window.Left, window.Top = values['Left'], values['Top']

    def UIe_source_initialized(self, sender, args):
        window = self.window
        self._placed = None
        try:
            path = geometry_path()
            record = logic.read_geometry(load_json(path) if path else None)
            areas, home = self._areas()
            self._placed = logic.place_window(record, areas, home, (window.Width, window.Height),
                                              (window.MinWidth, window.MinHeight))
            window.WindowStartupLocation = WindowStartupLocation.Manual
            self._apply()
            self._maximize = self._placed['maximized']
        except Exception as ex:
            self._placed = None
            _log_error(TOOL, 'Window size', ex)  # The XAML size and centre stay.

    def UIe_loaded(self, sender, args):
        # Again once the window is on its screen: WPF may have changed its scale on the way there.
        self.window.Dispatcher.BeginInvoke(DispatcherPriority.Loaded, Action(self._settle))

    def _settle(self):
        try:
            if self._placed is not None and not getattr(self.window, '_oa_maximized', False):
                self._apply()
        except Exception as ex:
            _log_error(TOOL, 'Window size', ex)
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
            if bounds is not None:  # Device pixels: compared later with each screen's own pixels.
                now = self._now()
                bounds = tuple(value * now for value in bounds)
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
