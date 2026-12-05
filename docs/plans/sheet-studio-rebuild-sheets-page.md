# Sheet Studio rebuild — Page 1: Sheets

## Context
Omar finds Sheet Studio's Sheets page complicated and not working in practice. Main causes found in code:
- Every action (Duplicate, Title Block, Rename…) closes the window, runs in `script.py`, and reopens it (`ss_window.py` sets `result_action`, ~1313).
- Apply is hidden until an edit exists; Title Block / Revision cells are read-only (lock icons).
- Left filter panel, Sets and Columns… are unexplained clutter.

Goal: rebuild page by page into a simple tool that needs no explanation (DiRoots-like, with improvements). This plan covers **only the Sheets page**. Placeholders / Revisions / Export get their own plans later.

## Decisions (Omar, 2026-12-02)
| Topic | Decision |
|---|---|
| Window | Stays open while Revit works (modeless + one ExternalEvent) |
| Other pages | Hidden in the new window for now. Old tool stays as a **Sheet Studio (old)** button until each page is rebuilt |
| Filters | Keep search + Sets + Collection / Revision / Title Block / Checks filters. **Each filter is collapsible**: header only, click to show its options |
| Sets | Keep: create / add / remove / delete a set from ticked sheets, and filter by set |
| Columns | Right-click any column header → tick parameters to show/hide. `Columns…` button removed |
| Title Block button | Removed. Title block is a dropdown cell per row |
| Edits | Cells turn yellow (staged) → **Preview changes** (before → after list, untick to skip) → **Apply** in one undo step |
| Excel link | Link stays saved **inside the model**. Sync: new rows create sheets, changed values update, rows missing from Excel are **reported only** (Omar deletes). Preview before Apply |
| Excel export | **Fill Omar's formatted .xlsx template**: find header row, map headers to parameters once, fill one row per sheet, keep formatting. Several templates can be saved |

## Grid rule — every grid in this tool, from day one (not added later)
Applies to the main sheets grid AND every dialog list (Preview changes, Excel sync preview, Rename preview, Duplicate list, Sets picker, column menu lists).
- **Shift+click** selects the range between two rows; **Ctrl+click** adds / removes one row.
- **Space** ticks / unticks all selected rows (any unticked → tick all; all ticked → untick all); counts and buttons update.
- Space does nothing while typing in a cell, TextBox or ComboBox.
- Wired with `bainona.grid_ticks.enable_range_tick` in each window's `__init__`. Written into every brief; a review fails any grid without it. Live-tested with real key presses.

## Assumptions (say if wrong)
- Excel rows match sheets by a hidden **sheet ID column** (UniqueId) first, then Sheet Number (+ Sheet Collection on Revit 2025, where numbers may repeat across collections). Rows without an ID (typed by hand) match by number. Duplicate keys after normalising (101.0 = "101") are blocked in the preview.
- **Revisions on sheet** cell = popover with a tick per project revision (adds/removes additional revisions; cloud-driven ones shown locked). Current revision is read back from Revit, never promised.
- Title block cell: 0 title blocks → cell disabled, "no title block"; 2+ → shows "2 title blocks", change needs an explicit "change all" tick.
- Multi-edit: select several rows, change one cell → the same value goes to all selected rows (plus Ctrl+D fill down).
- Duplicate keeps today's engine (`bec_sheet_engine.duplicate_sheet`: views, legends, schedules, revisions, collections) behind a simpler dialog.

## Layout (new window)
Toolbar: `New sheet ▾` (Blank · From Excel link) · `Duplicate` · `Rename selected…` (prefix / suffix / find-replace with live preview) · `Delete` · `Sets ▾` · `Excel ▾` (Link file · Sync · Export with template · Manage templates).
Left: search + collapsible filter sections. Centre: full-width grid. Blue link bar when an Excel file is linked (file, last sync, `Sync now`). Footer: counts · `Undo changes` · `Preview` · `Apply N changes`.

## Build steps (each = its own branch + PR, merged after Omar's UI check)
Branch names: `feature/sheet-studio-sheets-shell`, `-editing`, `-create`, `-excel-link`, `-excel-template`.

Ribbon while both exist: new code in a NEW folder `Sheets.panel/Sheet Studio Next.pushbutton` (title "Sheet Studio"), placed as a big button before `col1` in `Sheets.panel/bundle.yaml`. Old folder stays where it is (its ~10 tests keep their paths); only its title becomes "Sheet Studio (old)".

Window rules (from Codex review): persistent engine (`__persistentengine__ = True` + bundle `engine: persistent: true`), one long-lived ExternalEvent handler with a request queue, active-document check, results back via Dispatcher, singleton session closed on pyRevit Reload, events disposed on close (Data Link `script.py` / `dl_handler.py` / `dl_session.py` / `dl_window.py`). Every Revit write only inside `Execute`, with `bainona.transactions` helpers. "Model changed — Refresh" banner instead of wiping staged edits.

UX additions (from Antigravity): ticked counts on buttons ("Delete (3)"), column chooser icon at the grid's top-right (same menu as right-click), count badge on a collapsed filter that is active ("Title Block (2)") + "Clear filters", Preview grouped Blocked / New / Changed / Missing-in-Excel with badges, link bar states (none / linked / file not found → Relink).

0. **Codex read-only review of this plan** (try to break it: API limits, workshared ownership, xlsx template filling). Adjust plan.
1. **Shell** — new modeless window + ExternalEvent handler; grid loads from `sheet_data.collect_snapshot`; search; collapsible filters with badges; Sets filter **and Sets ▾ actions** (existing `sheet_sets.py`); right-click header + chooser icon column menu (saved in `%APPDATA%\Bainona\sheet_studio_columns.json`); Shift-click + Space ticks; Refresh + model-changed banner.
2. **Editing** — Number / Name / parameter text cells, Title block + Revision dropdown cells, multi-row edit, staged colouring, Preview dialog, Apply (one TransactionGroup, read-back verify, failures listed per sheet).
3. **Create / Duplicate / Rename selected / Delete / Sets ▾** — all run through the ExternalEvent, grid refreshes in place.
4. **Excel link** — link wizard (file, tab, header row, column → field mapping, Number required); saved in one `DataStorage` element with an extensible-storage schema (fixed GUID + stored schema version; a shape change = new GUID). Re-read before Apply; ownership conflicts reported. Store a shared path (UNC, not a mapped drive). Sync → preview (Blocked / New / Changed / Missing in Excel) → Apply. Never deletes.
5. **Export with template** — template list in `%APPDATA%\Bainona\sheet_studio_templates.json` (path, tab, header row, mapping); export copies the template and edits only the target worksheet XML (inline strings, keep style ids, top-left of merges, update dimension). Unsupported structures (Excel Tables over the data area, formulas in the fill area) are refused with a clear message. Excel COM only as an optional fallback when Excel is installed.

Roles (`/orchestrator`, account 1 = plan + review only):
- **Claude account 2** (`claude-delegate`, `CLAUDE_CONFIG_DIR=C:\Users\omara\.claude-acct2`) — implements most steps (main lane, saves account 1 usage and time).
- **Codex** — step 0 plan attack, read-only verification of each diff, and a parallel lane on disjoint files (e.g. offline tests, xlsx template filler).
- **Antigravity** — read-only research of DiRoots-style sheet manager UX for step 1 polish.
- **Claude account 1 (this session)** — briefs, reviews every diff, runs the gate, live test, PRs.

## Reuse
- `lib/bainona/sheet_data.py` — rows, parameters, title block types, revisions, sets
- `lib/bainona/sheet_sets.py` — View/Sheet Set writes
- `lib/bainona/sheet_xlsx.py` + `data_link_xlsx.py` — xlsx read/write
- `lib/bainona/bec_sheet_engine.py` — sheet create/rename writes
- Data Link `dl_handler.py` / `dl_window.py` — modeless window + single ExternalEvent pattern
- `lib/bainona/grid_ticks.enable_range_tick`, `OABaseWindow`, Brand button styles
- Sync Link Coords v2.8 — right-click header show/hide + JSON persistence pattern
- Water-Proofing — fixed-GUID pattern for things saved in the model

## Version
Normal `x.c.v.b` rule, no jump to 2.0.0.0. The new Sheet Studio continues from **1.4.1.0**:
- Each step's PR leaves the number as it is and adds a `pending test` line (both `bundle.yaml` and `script.py`).
- Step confirmed working in Revit → `c` +1 (1.5.0.0, 1.6.0.0, …). Confirmed fix → `v` +1. Failed attempt → `b` +1.
- Sheet Studio (old) stays frozen at 1.4.1.0.

## Verification (each step)
- `python dev-scripts/run_checks.py`; new offline tests for pure logic (Excel diff, rename preview, mapping) added to `CHECKS`
- `dev-scripts/render_xaml.ps1` light + dark screenshots of every new window
- Live test in Revit on a test copy (`bainona-live-test` skill):
  - Step 1: window stays open, search, filters collapse + badges, column menu remembered, Sets create / add / remove / delete / filter, Shift-click + Space, model-changed banner, closes on pyRevit Reload
  - Step 2 onward: editable cells, title block / revisions dropdowns, multi-row edit, Preview → Apply, Revit Undo
  - Step 3: New sheet, Duplicate, Rename selected, Delete
- Step 4: edit the linked xlsx (add / change / remove rows), Sync, check preview and model
- Step 5: open the exported file in real Excel, check formatting kept
- Omar reviews the UI before each merge to main
