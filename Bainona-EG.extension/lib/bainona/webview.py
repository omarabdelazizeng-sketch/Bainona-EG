# -*- coding: utf-8 -*-
"""
bainona.webview -- an HTML/CSS/JS tool window hosted in WebView2 (Chromium).

SPIKE, pending test. Used only by Dev.panel > HTML Window Test. Nothing else in
the extension depends on it; every real tool is still WPF/XAML.

pyRevit 7 ships the WebView2 SDK (Microsoft.Web.WebView2.Core/.Wpf) for its own
output window, so a Bainona window can host the same control. This module wraps
the plumbing proven live on 19.10.2026 in Revit 2023 (.NET Framework 4.8) and
Revit 2025 (.NET 8), pyRevit 7.0.0.26278, WebView2 Runtime 155:

  * the SDK assemblies are reused if pyRevit already loaded them, otherwise
    referenced from pyRevit's bin folder (pyrevit.BIN_DIR is bin\netfx on 2023,
    bin\netcore on 2025) -- never a second copy. Revit 2025 ships its own older
    SDK (1.0.2045) next to Revit.exe; .NET 8 holds one copy per process, so
    whichever loaded first is the one to use;
  * the browser profile (user-data folder) lives in
    %LOCALAPPDATA%\\Bainona\\WebView2\\<Revit version>. The default would be
    next to Revit.exe in Program Files, which is not writable;
  * the page is served from a local folder through a virtual host
    (https://bainona.example/...), so it can load its own .css/.js files;
  * JS -> Python: window.chrome.webview.postMessage -> WebMessageReceived;
    Python -> JS: PostWebMessageAsJson and ExecuteScriptAsync (whose Task is
    continued with ContinueWith on the UI thread).

The critical WPF rule holds unchanged
-------------------------------------
No Revit writes while the window is open. A page button calls
oa.action('name', data); the host stashes result_action / result_data and
closes; script.py does any Revit work after show_dialog() returns -- exactly
like every XAML tool.

Usage::

    from bainona.webview import OAHtmlWindow, runtime_version

    if runtime_version() is None:
        ...  # tell the user, or fall back to the XAML window
    win = OAHtmlWindow('My Tool', os.path.join(os.path.dirname(__file__), 'web'),
                       data={'rows': rows}, owner_hwnd=__revit__.MainWindowHandle)
    action = win.show_dialog()
    if action == 'apply':
        ...  # Revit writes here, using win.result_data

Page side: the host injects `window.oa` before any page script runs:
    oa.ready.then(function (init) { init.data; init.tokens; })
    oa.post('type', {...})     -- a non-closing message; Python handles it via
                                  win.on('type', fn). fn must not write to Revit.
    oa.on('type', function (msg) {...})   -- messages sent by win.post()
    oa.action('apply', {...})  -- stash the choice and close the window
OAStyles.xaml colours arrive as CSS variables (--BrandNavy, --BrandGold, ...).

Known limits
------------
  * Never host it in a window with AllowsTransparency=True (11 of the XAML
    windows use it): WebView2 is an HWND-based control and does not render in
    a layered window, so this module builds its own chrome without it.
  * WPF elements cannot be drawn over the web view (HWND airspace).
  * Each open starts a browser process group (5-6 msedgewebview2.exe,
    ~175-190 MB private memory while open; Revit's own memory grows by a few
    MB). Page ready after ShowDialog(): ~0.85 s on Revit 2023, ~2.0-2.4 s on
    Revit 2025, where Chromium stalls ~1.7-2 s between receiving the HTML and
    fetching its .css/.js (not network, not GPU; cause unknown). The processes
    exit on their own after closing: under 2 s on 2023, ~6.5 s on 2025.
  * WMI (System.Management) throws on .NET 8; browser_process_ids() comes from
    WebView2 itself instead.
  * Missing WebView2 Runtime: runtime_version() returns None. pyRevit 7's own
    output window needs the same runtime, so it is normally present.
"""

import os
import re
import json
import traceback

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')
clr.AddReference('System.Xaml')
clr.AddReference('System.Drawing')

from System import AppDomain, Action, String, Uri
from System.Diagnostics import Stopwatch
from System.Threading.Tasks import Task, TaskScheduler
from System.Windows import Visibility
from System.Windows.Input import Key
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Markup import XamlReader
from System.Drawing import Color as DrawingColor


VIRTUAL_HOST = 'bainona.example'          # .example is reserved; avoid .local (2 s DNS delay)
_SDK_ASSEMBLIES = ('Microsoft.Web.WebView2.Core', 'Microsoft.Web.WebView2.Wpf')

# Window chrome. Deliberately NO AllowsTransparency -- see "Known limits".
_WINDOW_XAML = u'''
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        WindowStyle="None" ResizeMode="CanResize" ShowInTaskbar="False"
        WindowStartupLocation="CenterOwner" Background="#F5F7FA">
  <WindowChrome.WindowChrome>
    <WindowChrome CaptionHeight="0" ResizeBorderThickness="6"
                  GlassFrameThickness="0" CornerRadius="0" UseAeroCaptionButtons="False"/>
  </WindowChrome.WindowChrome>
  <Grid>
    <Grid.RowDefinitions>
      <RowDefinition Height="34"/>
      <RowDefinition Height="*"/>
    </Grid.RowDefinitions>
    <Border x:Name="UI_header" Grid.Row="0" Background="#1A3A6B">
      <DockPanel LastChildFill="True">
        <Button x:Name="UI_btn_close" DockPanel.Dock="Right" Content="&#x2715;" Width="46"
                Background="Transparent" Foreground="White" BorderThickness="0"
                FontSize="13" Cursor="Hand" ToolTip="Close"/>
        <TextBlock x:Name="UI_title" Foreground="White" VerticalAlignment="Center"
                   Margin="14,0,0,0" FontFamily="Segoe UI" FontSize="12.5" FontWeight="SemiBold"/>
      </DockPanel>
    </Border>
    <Grid x:Name="UI_host" Grid.Row="1">
      <TextBlock x:Name="UI_loading" Text="Starting the HTML view..."
                 HorizontalAlignment="Center" VerticalAlignment="Center" Foreground="#6B7A90"/>
    </Grid>
  </Grid>
</Window>
'''

# Injected before any page script runs. The one place the page-side protocol lives.
_BRIDGE_JS = u'''
(function () {
  if (window.oa) { return; }
  var host = window.chrome && window.chrome.webview;
  var handlers = {};
  var resolveReady;
  var oa = {
    ready: new Promise(function (r) { resolveReady = r; }),
    tokens: {},
    data: null,
    post: function (type, payload) {
      var msg = Object.assign({ type: type }, payload || {});
      if (host) { host.postMessage(msg); }
    },
    action: function (name, data) { oa.post('__action', { action: name, data: data === undefined ? null : data }); },
    on: function (type, fn) { handlers[type] = fn; }
  };
  window.oa = oa;
  if (!host) { return; }
  host.addEventListener('message', function (ev) {
    var m = ev.data || {};
    if (m.type === '__init') {
      oa.tokens = m.tokens || {};
      oa.data = m.data;
      var root = document.documentElement.style;
      Object.keys(oa.tokens).forEach(function (k) { root.setProperty('--' + k, oa.tokens[k]); });
      resolveReady(m);
      return;
    }
    var fn = handlers[m.type];
    if (fn) { fn(m); }
  });
  document.addEventListener('DOMContentLoaded', function () { oa.post('__ready'); });
  // Esc closes like the X button, unless the page called preventDefault().
  window.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape' && !ev.defaultPrevented) { oa.action(null); }
  });
})();
'''


# =============================================================================
# RUNTIME + ASSEMBLIES
# =============================================================================

def _ensure_sdk():
    """Reference the WebView2 SDK. Reuses the copy pyRevit already loaded so
    the AppDomain never holds two versions; otherwise loads pyRevit's own."""
    loaded = dict((a.GetName().Name, a) for a in AppDomain.CurrentDomain.GetAssemblies())
    for name in _SDK_ASSEMBLIES:
        if name in loaded:
            clr.AddReference(loaded[name])
            continue
        folders = []
        try:
            import pyrevit
            folders += [pyrevit.BIN_DIR, os.path.join(pyrevit.BIN_DIR, 'netfx')]
        except Exception:
            pass
        found = None
        for folder in folders:
            path = os.path.join(folder, name + '.dll')
            if os.path.isfile(path):
                found = path
                break
        if found is None:
            raise IOError('WebView2 SDK not found ({0}.dll). This needs pyRevit 7 '
                          'or later.'.format(name))
        clr.AddReferenceToFileAndPath(found)


def runtime_version():
    """WebView2 Runtime version string, or None when the SDK or the runtime is
    missing. Never raises; cheap (~1 ms), so call it before building a window."""
    try:
        _ensure_sdk()
        from Microsoft.Web.WebView2.Core import CoreWebView2Environment
        return CoreWebView2Environment.GetAvailableBrowserVersionString()
    except Exception:
        return None


def user_data_folder(revit_version):
    """Per-user, per-Revit-version browser profile. Created if missing."""
    folder = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')),
                          'Bainona', 'WebView2', str(revit_version))
    if not os.path.isdir(folder):
        os.makedirs(folder)
    return folder


def oa_tokens(xaml_path=None):
    """Every SolidColorBrush colour in lib/OAStyles.xaml as {key: '#RRGGBB'},
    so HTML pages use the same palette as the XAML windows."""
    if xaml_path is None:
        xaml_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                 'OAStyles.xaml')
    try:
        with open(xaml_path, 'rb') as f:
            text = f.read().decode('utf-8', 'replace')
    except (IOError, OSError):
        return {}
    pattern = r'<SolidColorBrush\s+x:Key="(\w+)"\s+Color="(#[0-9A-Fa-f]{6,8})"'
    return dict(re.findall(pattern, text))


# =============================================================================
# WINDOW
# =============================================================================

class OAHtmlWindow(object):
    """A modal WPF window whose whole body is one WebView2 page.

    Composition, not a Window subclass: the WPF Window is self.window.
    """

    def __init__(self, title, page_dir, page='index.html', data=None,
                 width=1180, height=680, owner_hwnd=None, revit_version=None,
                 dev_tools=False):
        _ensure_sdk()
        from Microsoft.Web.WebView2.Wpf import WebView2, CoreWebView2CreationProperties

        self._clock = Stopwatch.StartNew()
        self.timings = []           # [(label, ms since construction)]
        self.errors = []            # tracebacks caught inside WPF/WebView2 handlers
        self.result_action = None   # set by oa.action() in the page; None = closed/cancelled
        self.result_data = None
        self.browser_version = None
        self.profile_dir = None     # WebView2 user-data folder (set below)
        self._handlers = {}
        self._core = None
        self._page_dir = os.path.abspath(page_dir)
        self._page = page
        self._data = data
        self._dev_tools = dev_tools
        self._origin = 'https://{0}/'.format(VIRTUAL_HOST)

        if revit_version is None:
            try:
                revit_version = __revit__.Application.VersionNumber   # noqa: F821
            except Exception:
                revit_version = 'default'
        self.profile_dir = user_data_folder(revit_version)

        self.window = XamlReader.Parse(_WINDOW_XAML)
        self.window.Title = title
        self.window.Width = width
        self.window.Height = height
        self.window.MinWidth = 640
        self.window.MinHeight = 400
        self.window.FindName('UI_title').Text = title
        if owner_hwnd is not None:
            WindowInteropHelper(self.window).Owner = owner_hwnd

        props = CoreWebView2CreationProperties()
        props.UserDataFolder = self.profile_dir
        self._wv = WebView2()
        self._wv.CreationProperties = props
        self._wv.DefaultBackgroundColor = DrawingColor.FromArgb(255, 0xF5, 0xF7, 0xFA)
        self.window.FindName('UI_host').Children.Add(self._wv)

        self._wv.CoreWebView2InitializationCompleted += self._safe(self._on_core_ready)
        self.window.Loaded += self._safe(self._on_loaded)
        self.window.Closed += self._safe(self._on_closed)
        self.window.PreviewKeyDown += self._safe(self._on_key)
        self.window.FindName('UI_header').MouseLeftButtonDown += self._safe(self._on_drag)
        self.window.FindName('UI_btn_close').Click += self._safe(lambda s, e: self.close(None))
        self._mark('constructed')

    # ---- public API ---------------------------------------------------------

    def on(self, msg_type, fn):
        """Handle oa.post(msg_type, ...) from the page with fn(msg_dict).
        Runs while the window is open: read Revit if you must, never write."""
        self._handlers[msg_type] = fn

    def post(self, obj):
        """Send a JSON-able dict to the page (received by oa.on(obj['type']))."""
        if self._core is not None:
            self._core.PostWebMessageAsJson(json.dumps(obj))

    def run_js(self, script, callback=None):
        """ExecuteScriptAsync. callback(result) gets the decoded JSON value."""
        if self._core is None:
            return
        task = self._core.ExecuteScriptAsync(script)
        if callback is None:
            return

        def done(t):
            if t.IsFaulted:
                self.errors.append('run_js failed: {0}'.format(t.Exception))
                return
            raw = t.Result
            callback(json.loads(raw) if raw else None)
        task.ContinueWith(Action[Task[String]](self._safe(done)),
                          TaskScheduler.FromCurrentSynchronizationContext())

    def browser_process_ids(self):
        """Ids of this window's msedgewebview2.exe processes, from WebView2 itself
        (GetProcessInfos). Empty until the browser has started. Used instead of
        WMI, which throws on Revit 2025+ (.NET 8)."""
        if self._core is None:
            return []
        return [int(info.ProcessId) for info in self._core.Environment.GetProcessInfos()]

    def close(self, action, data=None):
        """Stash the result and close. The only way a result leaves the window."""
        self.result_action = action
        self.result_data = data
        self.window.Close()

    def show_dialog(self):
        """Modal. Returns result_action (None when closed or cancelled)."""
        self._mark('show_dialog')
        self.window.ShowDialog()
        self._mark('dialog_returned')
        return self.result_action

    # ---- internals ----------------------------------------------------------

    def _mark(self, label):
        self.timings.append((label, round(self._clock.Elapsed.TotalMilliseconds, 1)))

    def _safe(self, fn):
        """An exception escaping a WPF/WebView2 event handler can take Revit
        down; log it and close the window instead."""
        def wrapper(*args):
            try:
                return fn(*args)
            except Exception:
                self.errors.append(traceback.format_exc())
                try:
                    self.window.Close()
                except Exception:
                    pass
        return wrapper

    def _on_loaded(self, sender, e):
        self._mark('window_loaded')
        self._wv.EnsureCoreWebView2Async()

    def _on_core_ready(self, sender, e):
        self._mark('core_ready')
        if not e.IsSuccess:
            self.errors.append('WebView2 failed to start: {0}'.format(e.InitializationException))
            self.window.Close()
            return
        from Microsoft.Web.WebView2.Core import CoreWebView2HostResourceAccessKind
        core = self._wv.CoreWebView2
        self._core = core
        self.browser_version = core.Environment.BrowserVersionString
        st = core.Settings
        st.AreDefaultContextMenusEnabled = self._dev_tools
        st.AreDevToolsEnabled = self._dev_tools
        st.AreBrowserAcceleratorKeysEnabled = self._dev_tools   # no F5 / Ctrl+P / Ctrl+F
        st.IsStatusBarEnabled = False
        st.IsZoomControlEnabled = False
        st.AreHostObjectsAllowed = False
        core.SetVirtualHostNameToFolderMapping(VIRTUAL_HOST, self._page_dir,
                                               CoreWebView2HostResourceAccessKind.Allow)
        core.NavigationStarting += self._safe(self._on_navigation_starting)
        core.NewWindowRequested += self._safe(self._on_new_window)
        core.WebMessageReceived += self._safe(self._on_message)
        core.NavigationCompleted += self._safe(self._on_navigation_completed)

        # Navigate only once the bridge script is registered.
        def navigate(t):
            self._mark('navigate')
            self.window.FindName('UI_loading').Visibility = Visibility.Collapsed
            self._wv.Source = Uri(self._origin + self._page)
        task = core.AddScriptToExecuteOnDocumentCreatedAsync(_BRIDGE_JS)
        task.ContinueWith(Action[Task[String]](self._safe(navigate)),
                          TaskScheduler.FromCurrentSynchronizationContext())

    def _on_navigation_starting(self, sender, e):
        if not any(label == 'navigation_starting' for label, _ in self.timings):
            self._mark('navigation_starting')
        # The page has a bridge to Python: never let it leave the local folder.
        if not e.Uri.startswith(self._origin):
            e.Cancel = True
            self.errors.append('Blocked navigation to {0}'.format(e.Uri))

    def _on_new_window(self, sender, e):
        e.Handled = True

    def _on_navigation_completed(self, sender, e):
        if e.IsSuccess:
            self._mark('page_loaded')
        elif str(e.WebErrorStatus) != 'OperationCanceled':   # a blocked navigation, logged already
            self.errors.append('Page failed to load: {0}'.format(e.WebErrorStatus))

    def _on_message(self, sender, e):
        if not e.Source.startswith(self._origin):
            return
        msg = json.loads(e.WebMessageAsJson)
        kind = msg.get('type')
        if kind == '__ready':
            self._mark('page_ready')
            self.post({'type': '__init', 'tokens': oa_tokens(), 'data': self._data})
        elif kind == '__action':
            self._mark('page_action')
            self.close(msg.get('action'), msg.get('data'))
        elif kind in self._handlers:
            self._handlers[kind](msg)

    def _on_key(self, sender, e):
        if e.Key == Key.Escape:
            self.close(None)

    def _on_drag(self, sender, e):
        self.window.DragMove()

    def _on_closed(self, sender, e):
        # Ends the browser processes; they exit within ~2 s.
        try:
            self._wv.Dispose()
        except Exception:
            self.errors.append('Dispose: ' + traceback.format_exc())
