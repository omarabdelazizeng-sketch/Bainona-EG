# Sheet Studio — build plan (v3, after two Codex debates)

Date: 2026-11-15 · Mockups: `docs/mockups/sheet-studio/` (approved by Omar 2026-11-15)

## Decisions already made by Omar

| Topic | Decision |
|---|---|
| Shape | One button, one window: Sheets · Placeholders · Revisions · Export tabs + a New Sheets dialog |
| Revit versions | **2022 and newer only.** Newer APIs (Sheet Collections 2025, revision-cloud ids 2023.1) are capability-checked |
| Old buttons | Sheet Creator and Sheet Manager stay until Sheet Studio is proven in Revit; removed in a later PR. Sheet Layout pulldown untouched |
| Export | Revit's own export (`Document.Export` + `PDFExportOptions` / `DWGExportOptions`). No virtual printer |
| Spreadsheet | Real `.xlsx` in v1 (CSV stays as a fallback) |
| Smart Exporter features (added 2026-11-15) | ALL of them: per-file Export List with duplicate blocking, Issue Register, Folder Tree designer, every format (PDF, DWG, DGN, DWF, NWC, IFC, images), views as well as sheets in the queue, Schedules → formatted Excel, IFC checked against an IDS file, DWG post-processing through AutoCAD (embed images, remove what lies outside the title block, hide viewport frames), results summary |
| Still deferred | Full transmittal documents, scheduled/unattended export, linked-model sheets, combined DWG |

## Summary

```
TOOL: Sheet Studio            TYPE: WPF (main window + New Sheets dialog + sub-dialogs)
PANEL: Sheets.panel — new large pushbutton beside col1.stack; add Sheets.panel/bundle.yaml
       with layout [Sheet Studio, col1] so ordering is explicit
VERSION: 1.0.0.0, every PR "pending test" until Omar confirms in Revit
BRANCH: feature/sheet-studio-v1 (one branch, one PR per phase)
```

## Contracts (fixed before any code)

1. **Identity.** Rows are keyed by `ElementId`/`UniqueId`, never by sheet number. Sheet numbers are
   unique per Sheet Collection (Revit 2025+), so validation is collection-aware; no dictionary keyed
   only by number anywhere.
2. **Parameters** are identified by built-in id or shared-parameter GUID, display name only as a
   label. Never `LookupParameter(name)` for writes (same-name collisions). Doubles via
   `SetValueString`; yes/no dropdowns only for real yes/no specs.
3. **Blank cells.** In the grid, clearing a cell clears the value. On import, a blank cell means
   "no change" unless the user ticks "Blank cells clear values" (default off). Stated in the import dialog.
4. **Pending edits.** The active grid cell is committed before any action. Export, Duplicate, New
   Sheets, Convert and Excel import are blocked while edits are staged ("Apply or clear edits
   first"); closing with staged edits asks to discard.
5. **Atomicity.** Independent rows (title-block swap, param writes, deletes) each get a
   sub-transaction inside one `TransactionGroup`, so one failing row is reported and the rest
   commit. Coupled operations (renumber with swaps) roll back as a whole. Before writing, check
   editability (worksharing ownership) of every element touched: sheet, its title-block
   instances, revisions, saved sets. `TransactionStatus.Pending` is treated as unresolved
   failure, never reported as rolled back.
6. **Placeholders are converted with the native `ViewSheet.ConvertToRealSheet(titleBlockTypeId)`**
   (since Revit 2011), which keeps the element, its UniqueId, parameters and set membership.
   Optional template content is added afterwards with the engine's copy helpers. Sheet Studio does
   NOT reuse `bec_sheet_engine.convert_placeholder` (it deletes and recreates).
7. **Export output.** Before exporting, plan every output path: sanitise to Windows rules (sheet
   numbers may contain `*` etc.), detect case-insensitive collisions after sanitising, existing
   files (ask: overwrite / skip / add suffix), empty or reserved names, and a conservative path
   budget (240 chars, more headroom for DWG companions). After exporting, record the files that
   actually exist (manifest), because PDF `Export()` can return false after a partial success.
8. **Version adapters.** New APIs are wrapped in capability checks (`hasattr`), ids via `bainona.ids`.

## Revit API
`ViewSheet` (Create, CreatePlaceholder, ConvertToRealSheet, IsPlaceholder, Get/SetAdditionalRevisionIds,
GetCurrentRevision, GetRevisionNumberOnSheet), `Viewport.Create`, `ScheduleSheetInstance`,
`Revision` (Create, Issued, sequence), `Revision.GetAllRevisionCloudIds` (2023.1+ only) /
`RevisionCloud.GetSheetIds` (older fallback), title-block `FamilyInstance.ChangeTypeId`,
`PrintManager.ViewSheetSetting` / `ViewSheetSet`, `PDFExportOptions`, `DWGExportOptions.GetPredefinedOptions`,
`BaseExportOptions.GetPredefinedSetupNames`, `Document.Export`, `bainona.transactions`.

## Code layout

Reuse unchanged (old buttons import them): `bec_sheet_engine` (layout, place views, template
extras, copy contents, duplicate, placeholders list/create), `bec_sheet_csv` (CSV fallback), `OABaseWindow`.

New, under `lib/bainona/` (full Revit restart needed after each change):

| Module | Offline-tested | Purpose |
|---|---|---|
| `name_tokens.py` | yes | Tokens `{Sheet Number}` `{Sheet Name}` `{#}` (start/step/pad) `{any parameter}` `{Project …}` `{yyyy}{MM}{dd}`; two policies: Revit-name rules and Windows-filename rules |
| `xlsx_core.py` | yes | Portable OOXML package logic + XML. Writer: inline strings, text-formatted columns, styles (header, grey read-only), widths, frozen header, list validation via named ranges on a hidden lookup sheet, a hidden `_meta` sheet (schema version, model GUID, export time). Reader: shared strings, rich-text runs, sparse cells, booleans/numbers, formulas → cached value |
| `xlsx_io.py` | n/a | ZIP backend: `System.IO.Compression.ZipArchive` inside Revit, `zipfile` under CPython tests |
| `sheet_data.py` | no | Row collection, staged edit model, collection-aware validation, two-pass renumber (port, with parity tests vs Sheet Manager), delete, rename, title-block swap |
| `sheet_export.py` | no | Output planning (contract 7), PDF + DWG runners, manifest, report, profiles JSON in `%APPDATA%\Bainona\sheet_studio\profiles\` |

## Export rules (from the debate)

- **PDF, one file per sheet:** one `Export` call per sheet with `[id]`, `Combine = True` and
  `FileName` = the resolved name stem (Revit ignores `FileName` when `Combine = False`).
- **PDF, combined / grouped:** one call per group with the ordered id list, `Combine = True`,
  `FileName` = group name. `PaperFormat = ExportPaperFormat.Default` ("use sheet size"); mixed
  sizes are verified in P0 (page sizes, orientation, order).
- **DWG:** `GetPredefinedOptions(doc, setup)` per sheet; the UI checkbox maps to
  `MergedViews = not export_xrefs`; the name passed is a filename **or prefix**, so the manifest
  records the root file and its companion xref files; companions are never renamed.

### Output model (fixed before P2)
- An **export job** = one Revit export call (one sheet → one PDF, a group → one combined PDF,
  one sheet → one DWG, several schedules → one workbook). A job has **source members** (sheets /
  views), one **primary file** and zero or more **companion files** (DWG xrefs, image suffixes).
- The **Export List** shows one row per primary file, expandable to its members and companions;
  the header reads "N files will be created" ("+ companions" until Revit has written them).
- **Collisions** are checked on the resolved, case-insensitive FULL path, companions included;
  the same file name in two folders is fine. Red rows block Export until renamed (double-click).
- Every file moves through **exported → post-processed → checked → issued → recorded**; each
  run and attempt has an id; retry is idempotent and never overwrites a good earlier output;
  a crash between writing files and updating the register is recoverable from the run manifest.
- **Transaction policy:** exports run with no transaction open, except IFC (see below). A failed
  file never stops the batch, but an unresolved transaction or document state DOES stop it.

### Formats
| Format | Route | Notes |
|---|---|---|
| PDF | `Document.Export(folder, ids, PDFExportOptions)` | Per file: `[id]` + `Combine=True` + `FileName` (Revit ignores `FileName` when `Combine=False`). Groups: ordered ids. Sheets use `PaperFormat=Default` ("use sheet size"); **standalone views need an explicit paper size, orientation and zoom** |
| DWG | `DWGExportOptions.GetPredefinedOptions(doc, setup)` | `MergedViews = not export_xrefs`; name is a filename **or prefix** → manifest records companions; companions move with their DWG, never renamed. Views export model space (no paper); schedules only when placed on a sheet |
| DGN | `DGNExportOptions.GetPredefinedOptions` | Same companion handling as DWG |
| DWF | `DWFExportOptions` with a `ViewSet` | Own settings (merge, paper, data); transaction behaviour proven in P0 |
| Images | `Document.ExportImage(ImageExportOptions)` | `SetOfViews` + one source per job; `FilePath` is a prefix and Revit appends names, so export to a staging folder and move to the planned name; `PixelSize` + `FitDirection` fix one dimension |
| NWC | `NavisworksExportOptions` | Only if `OptionalFunctionalityUtils.IsNavisworksExporterAvailable()`; view scope needs an existing non-template 3D view; returns void, so the file is verified afterwards |
| IFC | `IFCExportOptions` (native baseline) | **Needs an open transaction** (Revit 2022–2026): one transaction per job, GUID storage off, export to staging, roll back in `finally`, verify the rollback status before continuing. Tested versions offered: IFC2x3 CV2.0, IFC4 RV, IFC4 DTV (no `Default`); the installed open-source exporter's configurations are a later adapter |
| Schedules → Excel | `ViewSchedule.GetTableData` + `GetCellText` + `GetMergedCell` | Header/Body grid as rendered (titles, grouped headings, totals live in Body); numbers parsed with `UnitFormatUtils.TryParse` and marked display precision; identifiers and combined values stay text; hidden columns and itemize-off respected |

A **format × source matrix** (sheet, plan, 3D ortho/perspective, each schedule type) is proven in P0
and drives which formats a row may use.

### Folder Tree
Profiles store a **versioned tree of relative folder templates**, per-format defaults and
per-source overrides (by element UniqueId). Dragging a file onto a folder changes its assignment
and re-runs path validation. Project/issue tokens (date, purpose, issue id) may name empty folders;
`{Sheet Group}`-type tokens resolve per file with a stated rule for empty values. Absolute paths,
`..` and file/folder name clashes are rejected. Only folders that receive a file (plus their parents) are created; folders from the tree that get no file are never created, and folders a run created but left empty are removed when it ends.

### Issue Register
- One **shared project issue root** chosen once and saved with the project's profile (not derived
  from the local `.rvt` path). Each issue gets a folder `{yyyy}-{MM}-{dd} {Purpose} ({issue id})`
  so two issues on the same day never collide.
- Each run writes an immutable **manifest** (JSON) first. The register `Issue Register.xlsx` is
  then **regenerated** from all manifests under an exclusive lock and swapped in through a
  temporary file in the same folder. If Excel holds it open, the issue still completes and the
  register shows **update pending** until the next run. The workbook is owned by the tool: user
  edits to it are not preserved (documented).
- Sheets **Files** and **Members**: project, model, issue / run / attempt id, date, user, purpose,
  issued to, sheet number, name, collection, revision and the revision shown on the sheet,
  format, relative file, size, hash, status (issued / failed / skipped).
- Production issuing is enabled only once P4b passes in Revit.

### IFC + IDS check (P10)
Runs the check with an **external, pinned CPython + IfcOpenShell `ifctester`** process on the
exported IFC and reads back structured results into an Excel report (IFC and IDS hashes, schema,
checker version, specification, requirement, expected / actual, reason, IFC GlobalId, STEP id;
plus invalid IDS, unsupported features and zero-applicability results). If the runtime is not
installed the check shows **Not run** with how to install it. Claimed v1 subset: IDS 1.0 entity
applicability + entity / attribute / property / classification requirements with literal or
enumeration values; anything else is reported **Unsupported**, never silently passed. A Revit-side
pre-check before export may come later, labelled as a pre-check, never as IFC certification.

### AutoCAD post-processing (P11)
- Full AutoCAD only (not LT), licensed, detected from `HKLM\SOFTWARE\Autodesk\AutoCAD\R…` and its
  install path, with a manual path override. Absent → options greyed with the reason.
- Runs outside Revit's process on a **scratch copy of the whole DWG + companions group**, with a
  timeout, cancellation, captured output and a structured "done" marker; the original is replaced
  only after the result reopens cleanly. A failure leaves Revit's DWG untouched.
- **Viewport frames:** moved to a dedicated non-plot layer (Revit's export setup maps them,
  usually to `G-ANNO-NPLT`) and that layer turned off; shared layers are never changed.
- **Outside the title block:** v1 deletes only entities **wholly outside** the verified title-block
  boundary on the layout; crossing or unknown geometry is kept and listed; model space is not
  trimmed in v1.
- **Embed images:** headless binding is not possible (rasters cannot bind; `RasterImageDef.Embed`
  is unimplemented), so this is a separate desktop-AutoCAD OLE step, verified by reopening; where
  it cannot embed, the images are packaged next to the DWG and reported as such.
## UX amendments (Antigravity review, 2026-11-15 — `sheet-studio-ux-review.md`)
- **Export tab has no Apply / Clear Edits.** Its primary action is "Export N files". If sheet edits are staged, an amber bar offers "Apply edits first" or "Discard" instead of a silent block.
- **Live export progress** in its own small window (the main window is closed during Revit work): "Exporting 4 of 24: A-102.pdf", elapsed and remaining time, "Cancel after this file". Checked between files.
- **One "Modify Names…" dialog** (Find & Replace / Prefix & Suffix / Token builder) replaces Rename, Build Number and Build Name.
- **"Export Excel" and "Import Excel"** are two separate buttons.
- **Shift+click range ticking, Space to tick, Select All / None / Invert;** toolbar actions work on ticked rows and say how many ("Delete (3)").
- **"Filters active (n) · Reset all"** at the top of the sidebar; the filter sidebar is shared by the Sheets and Export tabs.
- **Zero-result and error states are always visible** (never an empty grid, never a silent handler failure).
- **New Sheets → From Views defaults to one sheet per view;** multi-view cards are an "Advanced layout" option. **From Template Sheet can create one sheet per chosen Level** (names and numbers from the levels), and the preview grid is editable before creating.
- **Ctrl+D fill-down** for parameter columns (P1b).
- **Token chips are removable (×) and reorderable;** the Export List shows one row per file per format, with format chips per row.
- **Pre-flight file check:** files locked by Acrobat/Bluebeam are flagged before exporting (Overwrite / Skip / Add suffix).
- **Hidden characters** in sheet numbers or names (e.g. `A-001` faking a duplicate) are shown and listed under a "Checks" filter.

## Window flow
Modal reopen loop (Codex agreed): window stores `result_action` + payload and closes → script does
the Revit work → reopens. A detached **session state** carries tab, filters, ticks, sort, column
layout, window size/position, a scroll anchor (first visible sheet id) and the last report.
Acceptance test: reopening must land on the same rows without visible jump beyond a redraw.


## Phases (each `pending test`; L/XL phases ship as several PRs)

| # | Phase | Size | Contents |
|---|---|---|---|
| P0 | Spikes + mockups | M | Commit plan, mockups, renderer. MCP read-only probes in Revit 2023: ZipArchive xlsx round trip, `ConvertToRealSheet` keeps UniqueId (rolled back), sets and revisions API, Navisworks exporter present, AutoCAD install + licence readiness, CPython/ifctester availability. **Export probes cannot run through MCP (it blocks file export).** A temporary `Export Probe` button (PR #166) was removed in 1.41.1: it exported without asking and froze Revit (about 90 s per A0 PDF). Export behaviour is now verified inside P2b/P3a/P8 themselves, behind the real export dialog, starting with a few sheets. Already learned: PDF `FileName` is honoured only with `Combine=True` (Revit's own name otherwise); Revit 2025 models can hold two sheets with the same number; a heavy A0 cover sheet takes about 90 s to export, so the Export tab must show progress, time estimates and allow cancelling between files |
| P1a | Shell + read-only Sheets tab | M | Window from mockup XAML, data, parameter columns, filters, search, session state + reopen loop |
| P1b | Sheets tab writes | L | Contracts 1–5: staged edits, Apply/Clear, Delete, Rename, Build Number/Name, Title Block swap, Duplicate |
| P2a | Output model + xlsx writer | M | Pure modules + offline tests: jobs / files / companions / manifest / publication states, path planner + collision check, profile + folder-tree schema, `name_tokens`, `xlsx_core` writer |
| P2b | PDF export + Export List | L | Re-drawn Export mockup first; queue (sheets + views), Export List, PDF options, preview, status, retry, report, results summary |
| P3a | DWG export | M | Setups, xref option, companions |
| P3b | Folder Tree + profiles | M | Folder Tree dialog, per-format defaults, drag-to-folder, profiles UI |
| P4 | Excel round trip | L | `xlsx_core` reader (shared strings, rich text, sparse cells) + import with conflict rules; Excel-resave acceptance with Arabic text and leading zeros |
| P4b | Issue Register | M–L | Issue root, manifests, lock + regenerate, update-pending state, Files/Members sheets; revision read-out on sheets pulled forward from P6 |
| P5 | New Sheets + Placeholders | L | Dialog (Template, Views, Excel, Placeholders); native conversion |
| P6 | Revisions | L | Matrix and New Revision (contract details as above) |
| P7 | View/Sheet Sets | M | Save / add / filter with the print-setting snapshot and restore |
| P8a–d | More formats | XL | One adapter per PR: DGN+DWF, images, NWC, IFC (native, rollback verified) |
| P9 | Schedules → Excel | L | Grid export with merges, styles, parsed numbers; schedule fixtures |
| P10 | IFC + IDS check | XL | External ifctester runner, results → Excel, Not run / Unsupported states |
| P11a–c | DWG via AutoCAD | XL | (a) process harness + detection, (b) viewport-frame layer + outside-title-block cleanup, (c) desktop OLE image embedding |
| P12 | Docs + retire | M | CLAUDE.md row, docs-site page; remove Sheet Creator / Sheet Manager after Omar confirms P1–P7 |

## Risks
- AutoCAD steps depend on a licensed full AutoCAD per PC; always optional, never block Revit's DWG.
- IDS checking depends on an external Python runtime being installed and pinned; without it the check is "Not run".
- IFC is the one export that needs a transaction; a rollback that does not verify stops the batch.
- Revit 2023 testing proves 2023 only: exact Revit / exporter / AutoCAD / checker versions are recorded, other versions need their own acceptance.
- Combined PDFs with mixed sizes and 200-sheet timing are unproven until P0.
- Modal reopen may flicker on big models; fallback is modeless + ExternalEvent (Standards Manager pattern).
- Title-block-less sheets allowed everywhere; grouped/pinned content guarded, never auto-ungrouped.
- Excel dropdowns and grey columns are advisory; import re-validates everything.
- Token/renumber logic is duplicated with the frozen old buttons until P12 (parity tests guard it).

## Testing
Every PR: `python dev-scripts/run_checks.py`; mockup renders regenerated from the real XAML in both
themes; offline tests for `name_tokens` and `xlsx_core`; a TEST_CASES.md section per phase;
Omar's Revit run before the version moves.
