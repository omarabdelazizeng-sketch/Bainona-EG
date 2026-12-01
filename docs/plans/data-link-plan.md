# Data Link — build plan (v2, after one Codex review)

Date: 2026-11-21 · Source: DiRoots comparison (DiRootsOne 2.10.0 SheetLink + OneParameter docs, read
2026-11-21). DiRoots' ideas are rebuilt here as our own tool: our own code, names, icons and help
text. Nothing is taken from DiRoots DLLs or documentation.

## Why

SheetLink is the most useful DiRoots tool and is now behind its Premium tier. Bainona can already
round-trip sheets (Sheet Studio) and views (View Manager), but not element data. Data Link closes
that gap and also covers two items already in `docs/plugin-ideas.html`:
**#2 Batch Parameter Editor** (high priority) and **#4 Room / Space Data Manager**.

## Decisions for Omar (recommendation first)

| # | Topic | Recommendation | Alternative |
|---|---|---|---|
| D1 | Name and place | **Data Link**, large button on `Parameters.panel` beside Batch SP Import | New `Data.panel` |
| D2 | v1 scope | Elements tab (grid + Excel) · Family/Type change · Rooms & Spaces. Then Schedules, linked models, Find & Replace values as later phases | Everything in one release |
| D3 | Window | **Modeless** (keep working in Revit while it is open), but only if the P0 lifetime test passes; otherwise the modal reopen loop Sheet Studio uses | Modal from the start |
| D4 | Backlog | Data Link **replaces** #2 Batch Parameter Editor and #4 Room/Space Data Manager | Keep them separate |
| D5 | Revit versions | 2022 and newer, same as Sheet Studio | — |
| D6 | Not planned | Google Sheets, Morta, live Excel link, panel schedules | — |
| D7 | Excel layout | **One worksheet per category**, so each sheet has only the columns and dropdown lists that apply to it | One sheet for everything |

## Summary

```
TOOL: Data Link              TYPE: WPF (main window + Import Preview dialog + Columns dialog)
PANEL: Parameters.panel — add Parameters.panel/bundle.yaml with layout [Batch SP Import, Data Link]
VERSION: 1.0.0.0, every PR "pending test" until Omar confirms in Revit
BRANCH: feature/data-link-v1 (one branch, one PR per phase)
```

## What the user sees

**Elements tab** (the main one)
- Scope: Whole model · Active view · Current selection. A preselection opens the tool in "Current selection".
- Category tree: Model / Annotation, with element counts, search, Hide Unchecked.
- "Rows are: Instances | Types". Types mode lists every type of the ticked categories, placed or not.
- Columns… dialog: search, add/remove/reorder parameters, each marked Instance / Type; Select All /
  Hide Unchecked. Fixed columns: Element ID, Category, Family, Type.
- Grid: search, column filters, sort, staged edits tinted, **Apply** / **Clear edits**, paste a column
  from Excel, Ctrl/Shift ticking. A cell that cannot be edited for that element is greyed and its
  tooltip says why (formula, driven by a global parameter, read-only, not on this element).
- Back to the model: **Select**, **Show**, **Isolate** (temporary), **Section Box**. Each button is
  enabled only when the ticked rows and the active view support it (types and unplaced rooms have no
  geometry; Section Box uses or creates a non-template 3D view named "Data Link").
- **Export to Excel…** / **Import from Excel…** (Import Preview dialog, below).
- Profiles: save / load / delete scope + categories + columns as JSON, shareable from the office server.

**Import Preview dialog**
- Summary: rows matched, rows not found, cells to change, cells already matching, conflicts, problems.
- Grid of changes only: element, parameter, value now in Revit, value in the file, status.
- Blocking problems per cell: value not valid for the parameter, read-only for that element, a type
  receiving different values on different rows, changed in Revit since export (conflict: keep Revit
  or take the file), owned by another user, a formula cell with no cached value, an Excel error cell.
- Option "Blank cells clear values" (default off; see contract 5). **Stage changes** sends them to the
  grid; the user still presses Apply.

**Family / Type column**: dropdown of the types `GetValidTypes()` allows for that element; written
with `ChangeTypeId`. In Excel the list is per category sheet (broader), and import re-checks each row.

**Rooms & Spaces tab**: rooms (or spaces) with Number, Name, Level, Phase, Area, Department and added
columns, including unplaced and redundant rooms (flagged). Excel rows with a blank Element ID create
new **unplaced** rooms; they need a Phase and have no Level until placed in Revit. The preview flags a
new row whose Number + Name already exists, so importing the same file twice cannot create duplicates
silently.

**Later tabs**: Schedules (P5), Linked models read-only (P6), Find & Replace values (P7).

## Contracts (fixed before any code)

1. **Identity.** Rows are keyed by `UniqueId` (plus link instance for linked rows), never by Mark,
   number or name. The workbook's `_meta` stores a model identity chosen in P0 from
   `Document.CreationGUID`, the central model path (workshared) and the cloud model GUID; P0 records
   how each behaves for local copies, Save As and detached copies. A workbook whose identity is
   missing or does not match is refused. IDs and keys are always written as text (64-bit safe, via
   `bainona.ids`).
2. **Parameters** are keyed by built-in id, shared GUID or parameter element id, plus owner scope
   (instance or type). Display names are labels only; never `LookupParameter(name)` for writes. The
   column list is the **union of the parameters actually found on the chosen instances and their
   types**, not `GetFilterableParametersInCommon` (that returns only filter-rule parameters).
   Editability is decided **per cell, at the time of the write**: `IsReadOnly`, formula-driven,
   associated global parameter, key-schedule controlled. Data Link never dissociates a global
   parameter or changes a group's vary setting.
3. **Typed values, not display strings.** For each cell the tool keeps the raw value (internal units
   for doubles, int, string, ElementId), `HasValue`, storage type and spec. The grid and Excel show
   the display string (`AsValueString`), but:
   - a cell whose display string is unchanged is **never written** (display rounding would otherwise
     change `1234.56 mm` to `1235 mm`);
   - an edited quantity is parsed with `UnitFormatUtils.TryParse` against the document units and
     written with `Set(double)`; text that does not parse is a problem, never stripped or guessed;
   - strings, integers, Yes/No and ElementId values use typed setters; ElementId cells use
     per-parameter choice lists (names → ids, including special negative choices such as Auto);
     a name matching two elements is a problem;
   - after writing, values are read back and compared raw, with a tolerance for doubles.
4. **Type parameters.** Editing a type value from an instance row changes every instance of that
   type. The grid says "affects N elements"; import blocks a type receiving different values on
   different rows.
5. **Blank cells.** Clearing differs by kind: empty text is allowed for strings; numbers and
   ElementIds are never turned into 0 or a guessed id; `Parameter.ClearValue()` is used only where it
   is supported (shared parameters with "hide when no value"). Anything else that cannot be cleared
   is a problem. On import, blank means "no change" unless "Blank cells clear values" is ticked.
6. **Changed since export (three-way check).** The workbook keeps the exported raw values in a hidden
   `_orig` sheet keyed by row identity + parameter key + owner scope (not by cell position). With
   original O, file value F and current Revit value C: F = O → nothing to do; F = C → already done;
   C = O → write F; otherwise → conflict for the user. The same check runs again at Apply, because
   the model can change while edits are staged. A missing or damaged `_orig` blocks the import.
7. **Pending edits.** The active cell is committed before any action. Export, Import, profile load
   and scope change are blocked while edits are staged; closing with staged edits asks to discard.
8. **Writes report what actually happened.** One `TransactionGroup` per Apply, elements in
   transactions of about **100** (P0 benchmarks this; type changes use smaller chunks). A rejected
   `Set` is caught and reported for that cell without spoiling the transaction, but a failure Revit
   posts at commit rolls back the **whole chunk**; that chunk is retried in halves down to single
   elements, so the bad element is found and the rest still go in. `Pending` is an unresolved state:
   the run stops and nothing after it starts. `RegenerationFailedException` stops the run. The report
   separates committed, rolled back, skipped and unresolved. Logging failure preprocessor only; never
   bulk `DeleteWarning`. (`bainona.transactions.safe_rollback` does not settle `Pending`; P1b decides
   whether the helper needs a change, in its own PR.)
9. **Worksharing.** `WorksharingUtils.GetCheckoutStatus` is used to warn early, not as permission.
   At Apply, each element and (for type parameters) its type is re-checked, and the real outcome of
   the write is what gets reported. Group members whose parameter cannot vary by group are reported,
   never ungrouped.
10. **Type changes go first.** `ChangeTypeId` runs before any parameter edit on the same element, in
    its own transaction. If Revit replaces the element and returns a new id, the row is re-resolved
    to it before the parameter edits run.
11. **Linked rows** are read-only everywhere and never written.
12. **Revit access (modeless case).** Every Revit read and write (column discovery, refresh, Apply,
    Select, Isolate) runs inside one `IExternalEventHandler`. The window queues immutable requests;
    one request runs at a time (busy flag); a `Raise()` that is not accepted is reported, and an
    Apply waiting to run is never overwritten. At `Execute` the handler checks it is still the same
    document and re-resolves elements from their UniqueIds; no element or parameter objects are kept
    between calls. The window, handler and event are kept alive explicitly and the window closes on
    document close or switch. A pyRevit Reload closes the window. Only detached data and Excel work
    may run off the Revit thread. If P0 cannot prove this, D3 falls back to the modal reopen loop.

## Revit API

`FilteredElementCollector` (doc, doc + viewId, `OfCategoryId`, `WhereElementIsElementType`),
`Element.Parameters` / `GetOrderedParameters` (ordering only), `Parameter.AsValueString` / `AsDouble` /
`AsInteger` / `AsString` / `AsElementId` / `Set` / `ClearValue` / `HasValue` / `IsReadOnly` /
`GetAssociatedGlobalParameter`, `Definition.GetDataType`, `UnitFormatUtils.TryParse`,
`Element.GetValidTypes` / `ChangeTypeId`, `Document.Create.NewRoom(Phase)` / `NewSpace(Phase)`
(unplaced), `WorksharingUtils.GetCheckoutStatus`, `UIDocument.Selection.SetElementIds`,
`View.CanUseTemporaryVisibilityModes` / `IsolateElementsTemporary`, `View3D.SetSectionBox`,
`ExternalEvent`, `bainona.transactions`, `bainona.ids`.

## Code layout

```
Parameters.panel/Data Link.pushbutton/
  script.py           thin entry; opens one window per Revit session
  dl_window.py        OABaseWindow subclass, handlers only, queues requests
  dl_handler.py       IExternalEventHandler: every Revit read and write, select, isolate
  dl_import.py        Import Preview dialog (window code)
  DataLinkUI.xaml · ImportPreviewUI.xaml · ColumnsUI.xaml · icon.png · bundle.yaml
lib/bainona/
  data_link_collect.py  Revit reads: categories, parameter discovery, typed row values
  data_link_values.py   typed value model: raw/display, parse, compare, clear rules
  data_link_logic.py    pure: staging, three-way check, type conflicts, filters, change sets
  data_link_find.py     pure: loaded-row text preview and adapter to shared StagedEdits
  data_link_xlsx.py     pure: per-category sheets, _meta, _keys, _orig, dropdown lists
  data_link_write.py    Revit writes: chunks, halving retry, read-back, report
  data_link_profiles.py pure: profile JSON schema, load/save
dev-scripts/test_data_link_values.py · test_data_link_logic.py · test_data_link_xlsx.py ·
            test_data_link_profiles.py
```

**Reuse, and its limits.** `xlsx_core` writer/reader, `name_tokens.revit_name_error`,
`bainona.wpf.OABaseWindow`, `bainona.transactions` and `bainona.ids` are used directly. The
`sheet_studio_logic` helpers (`search_matches`, `filter_matches`, `preference_path`) assume sheet
rows and the Sheet Studio folder, so Data Link gets small adapters of its own rather than calling
them unchanged. Anything new in `xlsx_core` (typed cell reading, streaming, per-sheet lists) is added
as new functions next to the old ones, so Sheet Studio's behaviour and tests do not change. Sheet
Studio code is not edited.

## Phases (each `pending test`; L phases may ship as two PRs)

| # | Phase | Size | Contents |
|---|---|---|---|
| P0 | Spikes + mockups | M | Mockup XAML for Elements tab + Import Preview in both themes. Read-only probes (pyRevit MCP): model identity candidates; parameter discovery time on a big model; raw → display → `TryParse` round trip for length, area, angle, currency, slope, number, integer, Yes/No, ElementId (in a rolled-back transaction); 50k-row read time. **Release gate:** `xlsx_core` write/read time and peak memory for 50k rows × 20 columns plus `_orig` under IronPython; if too slow, a streaming writer/reader is added first. **Gate for D3:** modeless window + `ExternalEvent` lifetime test (doc switch, doc close, Reload, rapid clicks) |
| P1a | Elements tab, read-only | L | Window, scope, category tree, parameter discovery, Columns dialog, grid, search/filters, Select/Show/Isolate/Section Box with capability checks, profiles |
| P1b | Grid edits + Apply | L | Contracts 2–5 and 7–9; typed parsing, staged edits, paste column, type-parameter warning, chunked writes with halving retry, write report. **Delivers backlog #2** |
| P2a | Streaming Excel | M | Streaming reader + writer in `xlsx_core` (new functions; Sheet Studio untouched), re-run the benchmark. See P0 findings |
| P2 | Excel round trip — implemented, pending live test (2026-11-22) | L | `data_link_xlsx` + tests; P2a streaming APIs; visible filtered rows exported to per-category sheets, dropdown lists, grey read-only cells, identity + `_orig` integrity checks, three-way Import Preview, blank option, per-cell/bulk conflict resolution and staged edits through unchanged P1b writer. Acceptance fixtures cover Arabic, leading zeros, dates, scientific notation, cached/uncached formulas, errors and 64-bit ids. Real Excel re-save, model identity/lifetime probes and IronPython/Revit acceptance remain pending; see button `TEST_CASES.md`. |
| P3 | Family / Type column — implemented, pending live test (2026-11-22) | M | Fixed per-element valid-type selector; naturally sorted exact Family : Type labels with id suffixes on duplicates; category-union Excel lists with per-element import validation. Contract 10 uses a separate single-element type Transaction before parameter chunks; replacements are re-resolved and reported, parameters are revalidated on the new owner, and Pending stops all further API work. Offline acceptance is registered as test_data_link_types.py; door/wall swaps, replacement behaviour, real Excel re-save and workshared Revit acceptance remain pending in the button TEST_CASES.md. |
| P4 | Rooms & Spaces tab — implemented, pending live test (2026-11-22) | M–L | Shared Elements grid/Columns/staging/Apply/Excel/Import Preview; Rooms and model-gated Spaces; fixed spatial parameters, status/level/phase filters, warning-id-based Redundant flags with explicit fallback. Blank-both-ID Excel rows create unplaced rooms AND spaces using the Phase overloads, exact phase/name/number validation and duplicate guards against all model rows plus earlier file rows, repeated at Apply. Creation chunks run first inside the same Apply group, reuse keyed typed writes, roll back failed rows without orphans, and report ids only after commit/read-back. New rows are review-only until creation; Level is informational until placed. 24 offline P4 tests and four populated light/dark renders; live acceptance and complete API inventory in button TEST_CASES.md. **Delivers backlog #4**, pending Revit acceptance. |
| P5 | Schedules tab — implemented, pending live test (2026-11-22) | M | Element view of a schedule: the elements `FilteredElementCollector(doc, schedule.Id)` returns, with the schedule's **direct instance/type fields** editable and every other field (formula, count, room/material/project-info/link fields) read-only. Searchable regular-schedule picker; key schedules, material takeoffs, sheet/view lists, note blocks, revision/keynote and linked-only schedules stay unavailable. Visible and hidden fields keep definition order and headings; non-direct values show an em dash unless the parameter exists directly on the row. Shared grid/staging/Apply/type selector/Excel/Import Preview, with one worksheet named after the schedule and a fresh field-mapping check on import. Row order and totals are not reproduced; Sheet Studio's formatted Schedules → Excel stays the one-way export. Offline tests, both theme renders and API inventory: button TEST_CASES.md. |
| P6 | Linked models - implemented, pending live test (2026-11-22) | M | Elements scope lists top-level link placements with load status, count and disabled reasons. Selected links contribute whole-document category counts, parameter discovery and instance/type rows; host scope stays host-only, explicitly labelled in the UI. Source is visible throughout the shared grid and Excel. Composite placement/element UniqueId keys prevent collisions; document-local project parameter keys are qualified by placement. Every linked cell, including Family : Type, is read-only; model actions are disabled for linked or mixed ticks. Excel includes grey linked rows and placement identity, imports ignore/count them even when the link is unavailable; Find counts them as read-only. Staging and writer guards refuse linked identities before Revit lookups/transactions. Profiles retain link selections. Offline fakes, both theme renders and P601-P614 live steps/API inventory are in button TEST_CASES.md. No link writes, nested traversal or transaction/Pending changes. |
| P7 | Find & Replace values — implemented, pending live test (2026-11-22) | M | Detached preview over all loaded source rows (including search/filter-hidden rows), optionally ticked only; multi-column String selection with visible numeric/Yes-No/reference exclusions. Contains / Exact / Starts with / Ends with / Is empty / Is not empty, literal Unicode and case toggle; Replace / idempotent Prefix / Suffix / can_clear-gated Clear / Set to. Preview counts and per-cell reasons; Stage uses the existing StagedEdits, original raw/HasValue baseline, type-conflict validation, grid tint, Clear and unchanged Apply writer. Source-grid navigation preserves edits. Offline engine/window/shared-writer tests and populated light/dark WPF renders; P701–P710 and the API inventory are in button TEST_CASES.md. Live IronPython/Revit acceptance remains pending. |
| P8 | Docs | S | CLAUDE.md row, docs-site page, plugin-ideas cards #2/#4 marked merged |

## Risks

- **Excel size.** `xlsx_core` builds whole sheets in memory; one million cells (two with `_orig`)
  may need hundreds of MB. P0 measures it; streaming is the fix, a size cap with a clear message the
  fallback.
- **Unit parsing** is locale- and spec-sensitive (decimal comma, feet-inches, currency, slope). P0
  records what `TryParse` accepts in the office's Revit versions; anything else is a problem cell.
- **Modeless lifetime** (Reload, document switch, garbage collection, queued requests) is the most
  likely source of hard-to-reproduce bugs; that is why D3 is gated on P0.
- **Chunk retries** on a large failing batch cost time; the report says how many retries ran.
- Type parameters edited from instance rows affect elements outside the scope; the grid says so.
- Element ids from `ChangeTypeId` replacements, unplaced rooms with no geometry, and group members
  all need their own handling and test cases.

## Testing

Every PR: `python dev-scripts/run_checks.py`; offline tests for the pure modules (values, three-way
check, xlsx, profiles); XAML renders in both themes; a TEST_CASES.md section per phase; Omar's Revit
run before the version moves. Acceptance model: a real workshared project with at least 10k elements,
opened as a local file.

## P0 findings (2026-11-21)

**Done**
- Mockups: `docs/mockups/data-link/` (Elements, Rooms & Spaces, Import Preview, Columns), rendered in
  light and dark by `render.ps1`; all 8 renders load. Two assumptions to confirm: valid cells can be
  staged while problem cells are skipped; Phase of existing rooms is read-only.
- Excel benchmark: `dev-scripts/bench_xlsx_core.py` (runs under CPython and IronPython).

**Excel gate: FAILED as the module stands.** CPython 3.13, 20 columns, round trip verified cell by cell:

| Rows | `_orig` | Write s | File MB | Read s | Peak MB |
|---:|:---:|---:|---:|---:|---:|
| 5,000 | yes | 0.8 | 0.8 | 1.3 | 230 |
| 20,000 | yes | 3.2 | 3.2 | 5.6 | 838 |
| 50,000 | no | 4.0 | 4.0 | 7.7 | 1,099 |
| 50,000 | yes | 8.0 | 8.1 | 15.1 | **2,057** |

Time is acceptable even at IronPython's expected 2–5x (about 1–2 minutes for the largest case), but
2 GB of memory inside Revit is not. The reader holds whole XML trees and dense matrices; hot spots
are `read_workbook`, `_build_worksheet_xml`, `escape_xml`, `_local_tag` (14 million calls),
`split_cell_ref` and `col_to_letter`.

**Decision:** P2 starts with **P2a — streaming Excel**: new `iter_rows`-style reader (`iterparse`,
clear each finished row, compare namespaced tags directly) and a writer that streams row XML into the
zip entry with cached column letters. Added next to the existing functions, so Sheet Studio is
unchanged. Target: 50k rows + `_orig` under 400 MB peak, re-measured in CPython and inside Revit.
Until P2a lands, P1 is unaffected (no Excel).

**P2a CPython rerun (2026-11-22): memory target PASSED.** CPython 3.13.15, Windows 11,
20 columns, hidden `_orig` included in every case; every data cell verified. Each case ran in a
fresh process with `--no-tracemalloc`. Peak below is the absolute native process working-set
high-water mark from the untraced build/write/read pass (MiB = 1024² bytes); file size is decimal MB.
The streaming path builds single-use row generators and consumes rows without retaining matrices.
Its independent verification reopens the workbook and compares every cell outside the timed stages.

| Rows | Path | Write s | File MB | Read s | Native peak MiB |
|---:|:---|---:|---:|---:|---:|
| 5,000 | Legacy | 0.833 | 0.819 | 1.254 | 219.1 |
| 5,000 | Streaming | 0.366 | 0.819 | 1.610 | 26.1 |
| 20,000 | Legacy | 3.351 | 3.246 | 6.161 | 799.2 |
| 20,000 | Streaming | 1.621 | 3.246 | 6.947 | 26.0 |
| 50,000 | Legacy | 8.826 | 8.089 | 16.790 | 1,961.2 |
| 50,000 | Streaming | 4.128 | 8.089 | 16.608 | **26.1** |

50k + `_orig` fell from 1,961.2 to 26.1 MiB (about 27.4 decimal MB), a **98.7% reduction**,
below the 400 MB target. Reproduce with
`python -B dev-scripts/bench_xlsx_core.py --rows 50000 --cols 20 --orig --no-tracemalloc`,
then add `--streaming`; repeat for `--rows 5000` and `--rows 20000`. Raw workbook/JSON evidence:
`%TEMP%/bainona-p2a-7efd8732a13b48b5b44117df9197a866/`.

New APIs: `write_workbook_streaming`, `iter_sheet_rows`, `read_sheet_names`, `read_meta`.
All existing `xlsx_core` functions/signatures and the three existing Excel test files are unchanged.
`test_xlsx_stream.py` passes 10 tests, including reader parity over all 20 cases from the existing
Excel fixture suites, writer XML/style parity, generator consumption, old-ZIP temporary-file
fallback/cleanup, sparse/empty/merged rows, Arabic/leading zeros, rich/shared text, cached formulas,
booleans, and repeated/reordered row indices. The reader checks row order in an XML-only pass;
unusual row order uses a disk spool. Shared-string texts are retained when present.

Repository gate rerun: **43 passed, 1 failed**. All Excel and WPF checks pass; the existing real
AutoCAD test fails at `test_autocad_post.py:349` because Core Console exits during profile setup
("Problem with setting up current profile"), before opening the copied drawing. Test-generated
`acad.err` and `Microsoft/` were removed. IronPython/Revit execution remains unverified; the older
ZIP writer path was exercised through a Python-2-style ZIP adapter under CPython.

**Still to run (needs a responding Revit with a large workshared model):** model-identity probe,
typed round trip per spec, parameter discovery time, 50k-row read time, the benchmark under
pyRevit's IronPython, and the modeless lifetime test that decides D3.

## Review log

- **v1 → v2 (Codex review, 2026-11-21).** Display strings replaced by typed raw values (precision
  loss); per-cell failure isolation replaced by chunk rollback + halving retry; `Pending` stops the
  run; column list built from real parameters, not filterable-common; editability per cell;
  `ClearValue` limits; unplaced rooms need Phase only (no Level); `ChangeTypeId` may replace the
  element; three-way check keyed by identity and re-run at Apply; model identity left to a P0 probe;
  modeless window made conditional on a P0 lifetime test; schedules limited to direct fields of
  regular schedules; per-row Excel dropdowns replaced by per-category sheets; Sheet Studio helpers
  wrapped in adapters instead of reused unchanged; Excel acceptance widened to dates, formulas and
  errors.
