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
- Header sorting on a DataGrid without a Sorting handler reorders `grid.Items`, not
  `ItemsSource`: use `grid.Items` for the visible order.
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
- Export never runs with a transaction open, EXCEPT IFC and DWF: DWF throws "requires that
  document is modifiable" without one. Both run inside a transaction that is always rolled back.
- `DGNExportOptions()` has an EMPTY `SeedName` and `Export()` then returns False with no file.
  Use Revit's seed (`<Revit dir>\ACADInterop\V8-Metric|Imperial-Seed2D|3D.dgn`). DGN xrefs are
  named like DWG ones: `<stem>-<view type label> - <view>.dgn`.
- The xref type label is Revit's display label ("Floor Plan", "Area Plan (<area scheme>)"), not
  the ViewFamilyType name. Estimate path length with the LONGEST plausible label.
- MCP `run_query` blocks file export; test exports through the ExternalEvent harness / real button.

## Data
- Revit 2025 Sheet Collections allow two sheets with the same number — key rows by ElementId /
  UniqueId, never by number.
- Parameters are keyed by built-in id or shared GUID, never by display name.
- Results/preview caches must be invalidated when naming rules change (`NAMING_VERSION`).
- "Nothing ticked = every visible row" fallback: EVERY derived list (schedules on sheets, issue
  members) must use the same resolved source list, never re-check `ticked` itself.
- A combined row whose members are other element kinds (schedules workbook) never matches
  inherited sheet ticks: decide its tick explicitly.

## Revit API (IronPython)
- `ElementType.Name` raises AttributeError for some classes (view family types): use
  `DB.Element.Name.GetValue(elem)` as the fallback.
- `SetFailuresPreprocessor` needs a class deriving from `DB.IFailuresPreprocessor`; define it
  lazily inside a function so the module still imports under CPython.
- Pass `List[ElementId]` to methods taking `ICollection<ElementId>`; a Python list does not convert.
- Print settings (`PrintManager.PrintRange`, `ViewSheetSetting`) are document data: change AND
  restore them inside one transaction.
- `System.Guid`, not `DB.Guid`.

## WPF
- A TextBox whose TextChanged rebuilds a heavy list drops typed characters: rebuild only for
  fields that change rows, and debounce (250 ms) the rest.
- When adding a new option value (e.g. a format), update every validator that whitelists values
  (profiles rejected all new formats), and merge new defaults into older saved settings.
- `DataGridColumn` is not a FrameworkElement: it has no `Tag`. Map columns to data in a dict
  keyed by the column object.
- A text field a dialog exists for (names, descriptions) must get focus on `Loaded`.

## Sheet Studio data shapes
- Snapshot rows: `views` is a COUNT; placed views/schedules are in `placed_contents`.
- "No Sheet Collection" is `-1` in snapshots but `None` in specs: normalise before comparing.
- Set records from `list_sets` use `member_ids` (alias `views`), never `view_ids`.
- Sheets and placeholders share one tick set: each tab counts only its own rows.

## IronPython / AutoCAD (P11)
- IronPython 2.7 can miscompile a very large function: an unrelated generator expression failed
  with "SystemError: Sequence contains no elements" after code was added to `run_export`.
  Keep new blocks in their own functions; prefer plain loops in long functions.
- Detect IronPython with `sys.platform == 'cli'`; pyRevit's `sys.version` may not say "IronPython".
- AutoLISP: `0` is TRUE (only `nil` is false) - never emit 0 as "no value" into a condition.
- Core console: no ActiveX/VLA, no Express Tools; `-XREF _Path` and `entmod` on IMAGEDEF work.
- Git Bash rewrites `/i` style switches as paths: run accoreconsole with `MSYS_NO_PATHCONV=1`.
- Revit DWG export writes xref/image paths as absolute paths into wherever it exported (our
  staging folder): make them relative when AutoCAD is available.
- Never let a delegate modify test fixtures in place - copy them first, then check the original.

