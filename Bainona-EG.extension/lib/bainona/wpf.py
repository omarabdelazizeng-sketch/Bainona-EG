# -*- coding: utf-8 -*-
"""
bainona.wpf -- Shared WPF base class for all Bainona-EG tool windows.

Introduces OABaseWindow, which every WPF tool window should inherit from
instead of System.Windows.Window directly.  It centralises the repeated
plumbing that was copy-pasted across every tool.

Audit findings resolved by this module
---------------------------------------
  5  -- OAStyles.xaml injection (ResourceDictionary / MergedDictionaries.Add)
  6  -- UIe_header_drag   (DragMove on left-button press)
  7  -- UIe_header_btn_close  (self.Close())
  8  -- UIe_header_btn_minimize / UIe_header_btn_maximize (WindowState toggle + icon)
  12 -- _confirm() / _alert()  MessageBox wrappers using self.Title as caption
  13 -- _get_column()  DataGrid column lookup by header text

Migration guide for subclasses
--------------------------------
  1. Change:  class OA_MyToolWindow(Window):
     To:      class OA_MyToolWindow(OABaseWindow):

  2. In __init__, call wpf.LoadComponent(self, PATH_XAML) FIRST (unchanged),
     then call super(OA_MyToolWindow, self).__init__() to trigger style injection.

  3. Remove from the subclass:
       - the OAStyles.xaml injection block
       - UIe_header_drag
       - UIe_header_btn_close
       - UIe_header_btn_minimize
       - UIe_header_btn_maximize
       - _confirm / _alert / _get_column  (if present)

  4. Remove imports that are now only used by the removed code:
       Uri, UriKind, Window, WindowState, ResourceDictionary, MouseButtonState

  5. Subclasses that need custom close behaviour (e.g. setting result_action = None
     before closing -- Builder Work Manager, Batch SP Import) must OVERRIDE
     UIe_header_btn_close and call self.Close() themselves.

IronPython / CLR note
----------------------
OABaseWindow.__init__ does NOT call super(OABaseWindow, self).__init__() (i.e. does
not explicitly call Window.__init__()).  In IronPython 2.7 the underlying .NET
constructor runs automatically via the CLR bridge during object creation (__new__);
calling Window.__init__() again causes double-initialisation and can corrupt the
window state.  This matches the existing pattern in every *_window.py in this
codebase -- none of them call super().__init__() either.
"""

import os
import sys

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Windows.Forms')

from System import Uri, UriKind
from System.Windows import (
    Window,
    WindowState,
    MessageBox,
    MessageBoxButton,
    MessageBoxResult,
    PresentationSource,
    ResourceDictionary,
)
from System.Windows.Input import MouseButtonState
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Forms import Screen


class OABaseWindow(Window):
    """Base class for every Bainona-EG WPF tool window.

    Provides shared window chrome (drag / close / minimise / maximise),
    OAStyles.xaml injection, and common helper methods.

    Concrete subclass skeleton::

        import wpf
        from bainona.wpf import OABaseWindow

        PATH_XAML = os.path.join(os.path.dirname(__file__), 'MyToolUI.xaml')

        class OA_MyToolWindow(OABaseWindow):
            def __init__(self):
                wpf.LoadComponent(self, PATH_XAML)        # XAML must be first
                super(OA_MyToolWindow, self).__init__()   # injects OAStyles
                # ... your own init code here
    """

    def __init__(self):
        # NOTE: Window.__init__() is intentionally NOT called here.
        # See module docstring (IronPython / CLR note) for the reason.
        self._inject_oa_styles()

    # =========================================================================
    # STYLE INJECTION  (audit finding 5)
    # =========================================================================

    def _inject_oa_styles(self):
        """Locate lib/OAStyles.xaml relative to the concrete subclass file and
        merge it into this window's ResourceDictionary.

        Strategy: resolve __file__ from the module that defines the *concrete*
        subclass (not from wpf.py itself), then walk upward through parent
        directories until we find a sibling lib/OAStyles.xaml.  This handles
        both 3-segment depth (e.g. Families.panel/<tool>/) and 4-segment depth
        (e.g. Links.panel/col1.stack/<tool>/) automatically, with no hardcoded
        path depth per tool.

        Fails silently if the file cannot be found, preserving the existing
        behaviour of every window that used the inline injection block.
        """
        try:
            mod = sys.modules.get(self.__class__.__module__)
            if mod is None:
                return
            subclass_file = getattr(mod, '__file__', None)
            if subclass_file is None:
                return

            current = os.path.dirname(os.path.abspath(subclass_file))
            style_path = None

            for _ in range(9):                                  # max levels up (covers pulldown-in-stack nesting)
                candidate = os.path.join(current, 'lib', 'OAStyles.xaml')
                if os.path.exists(candidate):
                    style_path = candidate
                    break
                parent = os.path.dirname(current)
                if parent == current:                           # reached fs root
                    break
                current = parent

            if style_path:
                res_dict = ResourceDictionary()
                res_dict.Source = Uri(style_path, UriKind.Absolute)
                self.Resources.MergedDictionaries.Add(res_dict)

        except Exception:
            pass                                                # fail silently

    # =========================================================================
    # WINDOW CHROME  (audit findings 6, 7, 8)
    # =========================================================================

    def UIe_header_drag(self, sender, e):
        """Drag the window when the user presses the left mouse button on the
        header area.  XAML wires this to MouseLeftButtonDown on the header."""
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()

    def UIe_header_btn_close(self, sender, e):
        """Close the window.

        Subclasses that must also reset a result_action field before closing
        (e.g. Builder Work Manager, Batch SP Import) should override this method::

            def UIe_header_btn_close(self, sender, e):
                self.result_action = None
                self.Close()
        """
        self.Close()

    def UIe_header_btn_minimize(self, sender, e):
        """Minimise the window to the taskbar."""
        self.WindowState = WindowState.Minimized

    def UIe_header_btn_maximize(self, sender, e):
        """Toggle a taskbar-aware 'maximise' and update the button icon.

        Every tool window is borderless (WindowStyle=None + WindowChrome).
        Maximising such a window with WindowState.Maximized overshoots the
        monitor work area, so the window extends behind the Windows taskbar and
        the bottom section (action bar) becomes unreachable. Instead we resize
        the Normal-state window to the work area of the monitor it is on, so the
        taskbar and all content stay visible. The previous bounds are stashed
        and restored on toggle-off.

        Expects a XAML control with x:Name='UI_btn_maximize'.
        Icon characters are standardised to the literal forms:
          u'□'  (WHITE SQUARE, U+25A1)        -- window is normal / restored
          u'❐'  (HEAVY RIGHT-POINTING BRACKET, U+2750) -- window is maximised
        """
        # Restore if currently maximised -- either our work-area maximise or a
        # native fallback maximise (see the work_area is None branch below).
        if getattr(self, '_oa_maximized', False) or self.WindowState == WindowState.Maximized:
            self.WindowState = WindowState.Normal
            bounds = getattr(self, '_oa_restore_bounds', None)
            if bounds is not None:
                self.Left, self.Top, self.Width, self.Height = bounds
            self._oa_maximized = False
            self._set_maximize_icon(False)
            return

        self._oa_restore_bounds = (self.Left, self.Top, self.Width, self.Height)
        work_area = self._work_area_dips()
        if work_area is not None:
            self.WindowState = WindowState.Normal
            self.Left, self.Top, self.Width, self.Height = work_area
            self._oa_maximized = True
        else:
            # Could not resolve the work area -- fall back to native maximise.
            self.WindowState = WindowState.Maximized
        self._set_maximize_icon(True)

    def _set_maximize_icon(self, maximized):
        """Set the maximise-button glyph. Silent if the control is absent."""
        try:
            self.UI_btn_maximize.Content = u'❐' if maximized else u'□'
        except Exception:
            pass

    def _work_area_dips(self):
        """Work area (taskbar excluded) of the monitor this window is on, as a
        (left, top, width, height) tuple in WPF device-independent units.

        WinForms Screen reports the work area in physical device pixels; we
        convert to DIPs via this window's DPI transform so the result is correct
        on scaled (125% / 150%) displays. Returns None if it cannot be resolved
        (e.g. before the window has an HWND), in which case the caller falls
        back to a native maximise.
        """
        try:
            handle = WindowInteropHelper(self).Handle
            work = Screen.FromHandle(handle).WorkingArea      # device pixels
            source = PresentationSource.FromVisual(self)
            if source is None or source.CompositionTarget is None:
                return None
            m = source.CompositionTarget.TransformFromDevice  # device px -> DIP
            return (work.Left * m.M11, work.Top * m.M22,
                    work.Width * m.M11, work.Height * m.M22)
        except Exception:
            return None

    # =========================================================================
    # COMMON HELPERS  (audit findings 12, 13)
    # =========================================================================

    def _confirm(self, message):
        """Show a Yes/No MessageBox captioned with self.Title.

        Returns True if the user clicked Yes, False otherwise.
        Uses self.Title so the dialog caption always matches the window title
        rather than a hardcoded string (the previous per-window pattern).
        """
        result = MessageBox.Show(
            message,
            self.Title,
            MessageBoxButton.YesNo
        )
        return result == MessageBoxResult.Yes

    def _alert(self, message):
        """Show an OK-only MessageBox captioned with self.Title."""
        MessageBox.Show(message, self.Title, MessageBoxButton.OK)

    def _get_column(self, datagrid, header_text):
        """Return the DataGridColumn whose Header text matches header_text.

        Returns None if no column matches.  Used to show/hide columns
        dynamically (e.g. hiding the Workset column on non-workshared docs).
        """
        for col in datagrid.Columns:
            if str(col.Header) == header_text:
                return col
        return None
