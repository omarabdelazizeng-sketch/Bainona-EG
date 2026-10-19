# Spike: an HTML/CSS/JS tool window in Revit (WebView2)

Date: 2026-10-19 · Machine: Omar's, Windows 11 (26200), pyRevit 7.0.0.26278,
WebView2 Runtime 155.0.4283.62 (Evergreen, machine-wide) · Revit 2023 (23.0.1.318,
.NET Framework 4.8) and Revit 2025 (25.4.50.35, .NET 8.0.27) · Model: an unsaved
empty project (Project1) in each.

**Verdict: yes, in both Revit 2023 and Revit 2025.** A Bainona tool window can
be built in HTML/CSS/JS inside Revit, using the WebView2 control that pyRevit 7
already ships. All test windows were opened live through the pyRevit agent
(`run_query`, read-only), and none modified the model.
- **Revit 2023:** three windows. Two ran the spike code (a cold and a warm
  profile); the third ran this branch's `lib/bainona/webview.py` with the test
  button's own page.
- **Revit 2025:** five windows, all running the helper (a cold and a warm run,
  plus three diagnostic runs). See [Revit 2025 (.NET 8)](#revit-2025-net-8).

![The test page rendered by lib/bainona/webview.py inside Revit 2023 at 125% DPI](Assets/webview2-html-window-spike.png)

## 1. Can IronPython 2.7 host the WebView2 WPF control?

Yes.

- **Assemblies.** pyRevit had already loaded `Microsoft.Web.WebView2.Core` and
  `.Wpf` 1.0.4129.50 from `%APPDATA%\pyRevit-Master\bin\netfx`, so the helper
  reuses that copy (`clr.AddReference(<loaded assembly>)`) and never loads a
  second version. If they are not loaded yet, it references them from
  `pyrevit.BIN_DIR`.
- **Thread.** Scripts run on Revit's main thread (STA, managed id 1), which is
  what a WPF window needs.
- **User-data folder.** WebView2's default profile folder is next to the host
  exe: `C:\Program Files\Autodesk\Revit 2023\Revit.exe.WebView2`, which is not
  writable. The helper sets `CoreWebView2CreationProperties.UserDataFolder` to
  `%LOCALAPPDATA%\Bainona\WebView2\2023` (one per Revit version, as pyRevit
  does with `%LOCALAPPDATA%\pyRevit\WebView2\2023`). The profile is 16 MB after
  the test runs. Keeping it separate from pyRevit's profile means our browser
  options can never clash with the output window's.
- **Async from IronPython.** `wv.EnsureCoreWebView2Async()` (no argument; IronPython
  picks the overload with the optional parameter) is called from the window's
  `Loaded` event and its `Task` is ignored. Completion arrives through the
  `CoreWebView2InitializationCompleted` event, so no `await` is needed. Tasks
  whose result matters (`ExecuteScriptAsync`, `AddScriptToExecuteOnDocumentCreatedAsync`)
  are continued with
  `task.ContinueWith(Action[Task[String]](fn), TaskScheduler.FromCurrentSynchronizationContext())`,
  which runs `fn` back on the UI thread. This worked on every run, and the
  polling fallback was never needed.
- **Page loading.** `SetVirtualHostNameToFolderMapping('bainona.example', web_dir, Allow)`
  serves the tool's own `index.html` + `.css` + `.js` as `https://bainona.example/...`
  (use `.example`; `.local` adds a DNS delay).

## 2. Does the bridge work both ways?

Yes.

| Direction | API | Result |
|---|---|---|
| JS → Python | `window.chrome.webview.postMessage(obj)` → `WebMessageReceived` (`e.WebMessageAsJson`) | every message arrived |
| Python → JS | `PostWebMessageAsJson(json)` → `message` event | the init payload (rows + 26 colour tokens) arrived |
| Python → JS → Python | `ExecuteScriptAsync('window.htmlTest.toast("...")')` | returned `{"ok": true, "echoed": "..."}` as JSON |
| Round trip, 20 pings JS → Py → JS | | 11.3 ms avg cold, 7.2 ms warm, 5.0 ms in the helper run (max 29–37 ms) |

The round trip is fast enough for button clicks and data requests. It is too
slow for per-keystroke traffic, so filtering and sorting stay in JS.

## 3. Can the page use the OAStyles palette and look better than XAML?

It can use the palette exactly. `oa_tokens()` reads every `SolidColorBrush` from
`lib/OAStyles.xaml` (26 keys) and the page receives them as CSS variables
(`--BrandNavy: #1A3A6B`, `--BrandGold: #C9A227`, ...). The CSS keeps the same
values as fallbacks, and OAStyles.xaml stays the single source.

The screenshot above shows what the CSS gives cheaply: a navy hero with a gold
rule, a segmented filter, a sticky header, hover/selected rows with a gold edge,
status pills, a toast, and crisp text at 125% DPI. In XAML each of those is a
ControlTemplate or style. Whether it is "clearly better" than Link Manager is
Omar's call. No side-by-side screenshot of the XAML window was taken, because
Link Manager will not open on a model with no links.

## 4. Does the critical WPF rule still hold?

Yes, unchanged, and the test enforced it. A page button calls
`oa.action('reload', {ids})`. The host stashes `result_action` / `result_data`
and calls `Close()`. Only after `ShowDialog()` returned did the script call
`doc.GetElement` on the returned ids, which resolved to the real views.
`doc.IsModified` was `False` before and after every run. The page cannot reach
Revit at all (`AreHostObjectsAllowed = False`; only JSON messages cross). The
helper's `.on(type, fn)` handlers run while the window is open, exactly like
XAML event handlers, so the same rule applies to them: answer the page, never
write.

## 5. Cost

| | Cold (first open, new profile) | Warm |
|---|---|---|
| `ShowDialog()` → browser ready | 626 ms | 538–654 ms |
| `ShowDialog()` → page ready (DOMContentLoaded) | 806 ms | 629–849 ms |
| `ShowDialog()` → data rendered | 1140 ms | 871 ms |
| Browser processes while open | 6 `msedgewebview2.exe`, 182 MB private (342 MB working set, shared pages double-counted) | 6, 174–182 MB private |
| Revit's own private memory | +8 MB | +3 MB |
| 2 s after closing | 0 processes | 0 processes |

Every open starts its own browser processes (~0.5–0.6 s of the total). That is
the main cost. Keeping a browser warm between opens would hold ~175 MB resident,
so the helper disposes the control on close.

**Missing runtime.** `CoreWebView2Environment.GetAvailableBrowserVersionString()`
raises `WebView2RuntimeNotFoundException`. Tested by pointing it at a
non-existent runtime folder; the check takes a few ms. `runtime_version()`
turns that into `None` before any window is built, and the test button shows a
TaskDialog with the Evergreen download link. pyRevit 7's own output window
needs the same runtime and shows a "WebView2 Runtime not found" page without
it, so a pyRevit 7 machine normally has it. Windows 11 ships it.

## Revit 2025 (.NET 8)

Everything above holds in Revit 2025: hosting, the bridge both ways,
`ExecuteScriptAsync` results, the navigation guard, the OAStyles tokens, ids
resolved after `ShowDialog()`, and `doc.IsModified` staying False. The page
renders the same. What differs:

- **Assemblies.** `pyrevit.BIN_DIR` is `bin\netcore`, and pyRevit had already
  loaded its 1.0.4129.50 SDK there into the default load context. Revit 2025
  also ships an older SDK, 1.0.2045.28, next to `Revit.exe` (and Dynamo another
  copy). .NET 8 holds one copy per process, so the helper's "reuse whatever is
  loaded" rule matters here. Every API the helper calls also exists in 1.0.2045.
- **WMI is gone.** `clr.AddReference('System.Management')` succeeds, but every
  query throws "System.Management currently is only supported for Windows
  desktop applications". The first test button used WMI for its memory line and
  would have closed itself with an error in 2025. It now uses
  `OAHtmlWindow.browser_process_ids()` (WebView2's own `GetProcessInfos()`) plus
  `System.Diagnostics.Process`. Also on .NET 8, `Microsoft.Win32.Registry` needs
  `clr.AddReference('Microsoft.Win32.Registry')`.
- **Slower page start.** The browser is ready faster than on 2023 (~0.25–0.73 s
  after `ShowDialog()`), but the page needs ~1.6–2.4 s in total to be ready.
  Chromium's own timing shows the HTML arrived 6 ms after navigation started,
  and `app.css`/`app.js` were only requested ~1.7–2.0 s later, with DNS and
  connect at 0. So it is not network or proxy. `--disable-gpu` changed nothing.
  The stall is inside the renderer, and the cause is unknown. The same helper and
  page take ~0.2 s for this step on 2023.
- **Slower exit.** After closing, the browser processes take ~6.5 s to exit
  (under 2 s on 2023). Pumping the UI thread or forcing a GC did not change it.
  They do exit, so nothing leaks, but the button no longer waits for them.

| Revit 2025 | Cold | Warm (4 runs) |
|---|---|---|
| `ShowDialog()` → browser ready | 729 ms | 250–277 ms |
| `ShowDialog()` → page ready | 1642 ms | 2054–2389 ms |
| Browser while open | 5 processes, 189 MB private | 5, 181 MB (100 MB with `--disable-gpu`) |
| Revit's own private memory | +14 MB | +8 MB |
| Bridge round trip | 5.9 ms avg | 4.7–5.5 ms avg |
| Browser exit after close | > 2 s | ~6.5 s |

## Limits found

- **`AllowsTransparency="True"` is incompatible.** WebView2 is an HWND-hosted
  control and does not render in a layered WPF window. 11 of the 32 XAML files
  use `AllowsTransparency="True"`, so an existing tool cannot just drop a
  WebView2 into its window. The helper builds its own chrome without it. This
  comes from WebView2's documented behaviour; it was not reproduced here.
- **Airspace.** WPF elements cannot be drawn over the page.
- **Screen capture.** A desktop `CopyFromScreen` of the window captured
  whatever app was on top. Use `CoreWebView2.CapturePreviewAsync` for
  screenshots of the page.
- **Not yet covered:** a real pyRevit button run (the agent runs scripts through
  an ExternalEvent; a button runs through IExternalCommand, both on the main
  thread), Revit 2024 and 2026, the cause of the Revit 2025 page-start stall, a
  modeless window, and an editable grid whose edits come back in `result_data`.

## What landed

- `lib/bainona/webview.py`: `runtime_version()`, `user_data_folder()`,
  `oa_tokens()`, `OAHtmlWindow`. It injects a small `window.oa` bridge script
  before any page script runs, locks navigation to the page folder, refuses
  pop-ups, turns off browser accelerator keys and context menu (Shift+click
  turns them on with DevTools), and closes on Esc.
- `Dev.panel > HTML Window Test` (1.0.0.0, `pending test`): the read-only test
  window shown above. It reports the click, open time, bridge round trip and
  memory in the output panel. `TEST_CASES.md` lists what to check.
