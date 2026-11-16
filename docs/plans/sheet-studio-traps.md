# Sheet Studio — known traps (read before writing code)

Every one of these was found live in Revit 2025 while building Sheet Studio. Offline
CPython tests did not catch them. Briefs for Codex / Antigravity include this file.

## IronPython 2.7 (pyRevit)
- `float(None)` raises **SystemError**, not TypeError — type-check before converting.
- `chr()` only accepts 0–255; use `unichr` (guard with `try/except NameError`).
- Mixing .NET `Int64` and Python `int` in sets/dicts crashes ("Unable to cast Int64 to Int32").
  Always convert element ids with `bainona.ids.id_int` (returns a plain Python int).
- `io.open(path, 'w', encoding='utf-8-sig')` writes a BOM **before every write() call**.
  Open with `'utf-8'` and write `u'﻿'` once.
- Bare `open()` without `with` leaves files locked.
- `str` is unicode; no f-strings; explicit imports only.
- `from pyrevit import script` must run **before** `import wpf` in any module that imports wpf.
- `ListSortDirection` lives in different assemblies on .NET 8 vs .NET Framework (guarded AddReference).

## WPF
- `DataGridTemplateColumn` never starts editing on a keystroke — handle `PreviewTextInput`
  and call `BeginEdit(e)` (see `UIe_grid_text_input`).
- Rebuilding a list on every `TextChanged` makes typing lag — debounce (~250 ms DispatcherTimer).
- A modeless progress window during a blocking Revit call: drain input between jobs with a
  `DispatcherFrame` DoEvents loop, or clicks (Cancel) are processed several jobs late.
- Nested ScrollViewers / ComboBoxes swallow the mouse wheel — handle `PreviewMouseWheel`.
- Never write to Revit inside `ShowDialog()`: store `result_action` + payload, close, act in
  script.py, reopen with detached session state.
- Theme: every colour `{DynamicResource Token}`; Brand*Button styles with explicit Height;
  underscores in content need a TextBlock (access keys eat them).

## Revit export
- PDF `FileName` is honoured only with `Combine=True`.
- DWG writes companions next to the primary: xref DWGs (`<stem>-<view type> - <view>.dwg`),
  raster images (`<model>-<image>.png`, shared between sheets) and `<stem>.pcp`.
  **Companions must never be renamed** — the primary references them by name.
- Revit shows MODAL message boxes during export (e.g. path too long / file in use) — subscribe
  `UIApplication.DialogBoxShowing` and answer them, or the batch hangs.
- Windows path limit (260) applies to xref companions; check real names per sheet.
- Export never runs with a transaction open (except IFC, rolled back).
- MCP `run_query` blocks file export; test exports through the ExternalEvent harness / real button.

## Data
- Revit 2025 Sheet Collections allow two sheets with the same number — key rows by ElementId /
  UniqueId, never by number.
- Parameters are keyed by built-in id or shared GUID, never by display name.
- Results/preview caches must be invalidated when naming rules change (`NAMING_VERSION`).
