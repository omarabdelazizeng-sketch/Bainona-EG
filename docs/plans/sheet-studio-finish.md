<!-- Approved by Omar 2026-12-28. Replaces steps 4 and 5 of sheet-studio-rebuild-sheets-page.md. -->
# Finish the new Sheet Studio and retire the old one

## Context

The Sheets panel has two Sheet Studio buttons. **Old** (`col1.stack/Sheet Studio.pushbutton`, 1.4.1.0, frozen) has every feature, but it closes and reopens for each action and has bugs. **New** (`Sheet Studio Next.pushbutton`, 1.5.0.0) stays open while you work in Revit, but it only has the Sheets page.

Goal: bring everything still needed into the new button, one phase at a time, each tested in Revit before the next. Then remove the old button.

The earlier rebuild plan (`docs/plans/sheet-studio-rebuild-sheets-page.md`) stays valid for its rules: grid ticks, one ExternalEvent, Preview before Apply. This plan replaces its remaining steps 4 and 5.

### Your decisions (2026-12-28)

| Topic | Decision |
|---|---|
| First missing page | Export, right after the Sheets page gaps are fixed |
| Excel | One link for both uses: recognises a TIDP table by itself, otherwise you match columns once |
| Placeholders | Inside the Sheets page (filter + Convert), no page of their own. Final pages: **Sheets · Revisions · Export** |
| Old bugs | Not sure which, so check every area of the old tool (Phase 0) |

## What is missing

| Area | New button today | Still needed | Phase |
|---|---|---|---|
| Sheets grid | Edit, multi-row edit, Ctrl+D, Preview, Apply, Sets, column menu | Drawn By, Checked By, In Sheet List, Rev Date, Views columns; filter by any parameter (e.g. Sheet Group); copy / paste a column from Excel; clear value; Ctrl+F | 1 |
| Rename | Prefix, suffix, replace, set | Tokens, counter, match case | 1 |
| Duplicate | 3 modes + suffix | As dependent; choose legends / schedules / revisions; copy title block and sheet parameters | 1 |
| Delete | List and delete | What each deletion affects; option to delete views left unplaced | 1 |
| Export | Nothing | All 8 formats, sheets and views, naming, profiles, folder tree, progress + cancel, issue register, IDS check | 2, 3 |
| New sheets | Blank numbered sheets | From template, views, levels, Excel; placeholders; Convert | 4 |
| Excel | Nothing | Link + sync, plain export / import, export into your formatted template | 5, 6 |
| Revisions | Per-sheet tick list | New Revision, sheet x revision table, Remove Clouds | 7 |

### Problems already found in the new button (from reading the code, not yet run in Revit)

1. **Rename can fail on number shifts.** The preview accepts A-101→A-102 while A-102→A-103, but `ssn_writes._rename` writes row by row with no temporary numbers. `ssn_apply._renumber` already does this correctly.
2. **Delete has lost the old safety checks**: no switch away from an active sheet, no borrowed-element check, no check that placed views survive.
3. **Duplicate has no borrowed-element check**, does not copy sheet or title block parameters, and copies only the first title block without saying so.
4. **New sheet, Duplicate and Rename treat numbers as unique across the whole model**, but Revit 2025 allows repeats in different Sheet Collections.
5. **Drawn By, Checked By and In Sheet List cannot be shown at all**: `sheet_data` leaves them out of the column list. A fix exists on the unmerged `feature/sheet-studio-tidp-link`.
6. New or duplicated sheets are not ticked or scrolled to afterwards.

## Phases

Each phase = one branch from `main`, one PR, one Revit test by you, then the next. I stop after each one.

### Phase 0 — Check every area of the old tool (no tool code)
`docs/sheet-studio-old-tool-check` · nothing to test in Revit for the merge
- Run the old button on a **copy** of a model, area by area, using its own `TEST_CASES.md` (many cases there were never run): Sheets, New Sheets, Placeholders, Revisions + clouds, every export format, Excel round trip, IDS.
- Reproduce the six problems above in the new button.
- Result: `docs/plans/sheet-studio-finish.md` = this list plus a bug table (what happens, cause, which phase fixes it). Bugs in shared `lib/bainona` modules are fixed in the phase that starts using that module.

### Phase 1 — Sheets page complete and safe
`feature/sheet-studio-sheets-gaps`
- Send Rename through `ssn_apply.apply_edits`, so there is one renumber path. Port tokens / counter / match case from `ss_dialogs.OA_ModifyNamesWindow` + `name_tokens`.
- Port the safe Delete and Duplicate from `ss_actions.py` (`_switch_active`, `_editable`, `_delete_touched`, `_copy_tb_params`, `_view_is_placed`) into `ssn_writes.py`, with their options in the two dialogs.
- Make number checks collection-aware everywhere with `validate_sheet_edits` / `validate_planned_rows`.
- Missing columns, taking `field_keys()` from commit `3c4de91`; "Filter by" any parameter; copy / paste / clear cells; Ctrl+F; tick and scroll to new sheets.
- Added after Phase 0: fix the two Remove Clouds bugs R1 and R3 in the shared modules now, because the old button is still in use (moved up from Phase 7).

### Phase 2 — Export: PDF and DWG
`feature/sheet-studio-export-core`
- Add the page switch (Sheets · Export; Revisions joins in Phase 7). The left filters, search and ticks are shared, so ticked sheets are what exports.
- New files `ssn_export.py` (page) and `ssn_export_run.py` (runs inside `Execute`), ported from `ss_export.py` and `script._do_export` / `_manifest_result`. The engines are reused as they are: `export_queue`, `export_profiles`, `sheet_export.run_export`, `path_planner`. Saved profiles keep working.
- File list with names, clashes and status; naming tokens; combine / group PDF; PDF Vector / Raster; DWG setup + AutoCAD clean-up; progress with Cancel.
- **Main risk:** the progress window processes clicks while Revit exports, so the Sheet Studio window must be locked during a run. Prove this first, with two sheets, before porting the rest.

### Phase 3 — Export: everything else
`feature/sheet-studio-export-full`
- Views as a source; DGN, DWF, images, NWC, IFC + IDS check + failing elements; Schedules to Excel; Folder Tree; issue record + register; CSV report.

### Phase 4 — New sheets and placeholders
`feature/sheet-studio-new-sheets`
- `New sheet ▾`: Blank · From template · From views · By levels · From Excel · Placeholders. Port `ss_new_sheets.py`; writes stay in `new_sheets.create_sheets` / `convert_placeholders`.
- Placeholders appear in the grid through a filter, with a clear mark and a `Convert…` button. Cells they do not support are grey.
- Comes before Excel because the link creates its sheets through the same code.

### Phase 5 — Excel link (TIDP and any workbook)
`feature/sheet-studio-excel-link`
- Bring `tidp_logic.py`, `tidp_reader.py`, `tidp_store.py` and `test_tidp.py` from `feature/sheet-studio-tidp-link` (not its old-window changes). Use `sheet_studio_sync.diff_excel_rows` for ordinary workbooks. Both give the same preview groups.
- Link bar: file, last sync, Sync now, Relink. Link saved in the model; UNC path stored.
- Your TIDP rules stay: number = Sequential Number, each model takes only its own rows, removed rows are reported only, same number with another name is never renamed by default. The workbook is never written.

### Phase 6 — Excel export
`feature/sheet-studio-excel-export`
- Plain Export / Import (`sheet_xlsx`); Import stages into the grid, then Preview.
- Export into your formatted `.xlsx` template, keeping its formatting. Several templates can be saved. **Needed from you then:** one real template file.

### Phase 7 — Revisions page
`feature/sheet-studio-revisions`
- New Revision, sheet x revision table (staged, same Preview / Apply), Remove Clouds. Port `ss_revisions.py` + dialogs; writes stay in `revisions_engine` and `revision_clouds_logic`.

### Phase 8 — Remove the old button
`refactor/sheet-studio-retire-old`
- Only after you confirm every row of the table above.
- Move the old folder to `archive/`, remove it from the `col1.stack` layout, point the tests that load `ss_*.py` at the new files, and update the docs page, `docs/tool-status.md` and `CLAUDE.md`.
- `Sheet Studio Next` keeps its folder name, so nothing that points to it breaks. Tutorial videos need re-recording: listed, not done here.

## Rules for every phase

- Every Revit read / write only in `ssn_handler.Execute`; `bainona.transactions` helpers; borrowed elements refused; values read back.
- Each page gets its own file. `ssn_window.py` is already 1,420 lines and only gains the page switch.
- Every grid gets Shift+click + Space (`enable_range_tick`); shared colours and buttons only; light and dark renders checked.
- The old button stays frozen until Phase 8 and is your fallback meanwhile.
- Version: starts `pending test`; each confirmed feature phase raises `c` (1.6.0.0, 1.7.0.0, …) in both files.
- Work split follows your default: Codex / second account implement, I plan and review, second account reviews the diff before your Revit test.

## Verification (each phase)

1. `python dev-scripts/run_checks.py`, with new offline tests added to `CHECKS` (number shift, collections, export jobs, placeholder filter, link compare).
2. `dev-scripts/render_xaml.ps1`, light and dark, for each new or changed window.
3. `py -3 dev-scripts/revit_bench.py <branch>`, then the phase's cases in a new `TEST_CASES.md`, on a **copy** of a model. Phases that change `lib/` need a full Revit restart.
4. The same job done in both buttons gives the same result (Export: same file names, folders and count).
5. You confirm → version bump in the same PR → merge → bench back to `main`. GitHub did not respond from this PC today, so publishing goes through Sync Bainona if that continues.

## First step after approval

Phase 0. I need Revit open on a **copy** of a model with sheets, revisions and a few placeholders. I will say what Revit will show before each run.

---

## Phase 0 results (2026-12-28)

Three read-only code audits (sheets, export, revisions), then the serious findings were run in Revit 2024 as
rolled-back dry runs on a detached copy of a 225-sheet architectural model.

**Proof** column: **Revit** = reproduced in Revit · **Test** = reproduced offline with a stand-in exporter ·
**Code** = the cause was re-read and confirmed in the code · **Audit** = reported by the audit only; confirm it
when its phase starts.

### Fix first: can lose data or stop the work

| ID | Tool | What happens | Cause | Proof | Phase |
|---|---|---|---|---|---|
| R1 | Old | Remove Clouds with **no** revision ticked deletes **every** cloud (3 of 3 deleted) | `filter_clouds` reads an empty list as "no filter" | Revit | 1 (moved up from 7) |
| R3 | Old | Remove Clouds does not open when revisions are numbered per sheet | `revisions_engine.collect_revisions` reads `RevisionNumber` without the guard `sheet_data` has | Revit | 1 (moved up from 7) |
| N7 / R2 / A2 | New | Several sheets selected, Revisions edited: the others lose revisions only they had. Ctrl+D copies the whole list too | `_open_revisions` stages one row's list on all targets; it must add / remove only the ticks that changed | Revit | 1 |
| R2b | New | Issued revisions can be added to or removed from a sheet; Revit's API does not refuse | `_write_revisions` has no issued check | Revit | 1 |
| N1 | New | Rename that shifts numbers (A-101→A-102→A-103) renames only part of the sheets. The same edit through Apply works | `ssn_writes._rename` has no temporary numbers | Revit | 1 |
| N2 | New | Deleting the active sheet fails; no borrowed check; no check that placed views survive | `_delete` lost the old safety steps | Revit (active sheet), Code (rest) | 1 |
| E5 | Both | One file open in another program stops the whole export; later files are never made and the run reports badly | `_safe_move` is not caught per file in `run_export` | Test | 2 |
| E1 | Both | AutoCAD clean-up can overwrite the wrong xref, only if an xref disappears during the run | `zip` of two lists of different length in `autocad_post.process_group` | Code | 2 |
| E2 | Both | The issue register workbook can be deleted and not replaced if the rename fails (it can be rebuilt) | remove, then rename; use `File.Replace` | Code | 3 |
| A1 | Old | Add to set can wipe a set whose members could not be read. The new button already re-reads them | `list_sets` hides the read error | Code | none: goes with the old button |

### Phase 1 — Sheets page

| ID | Tool | What happens | Proof |
|---|---|---|---|
| N3 / A5 | New | Duplicate: no borrowed check; 18 sheet parameters and the title block's Sheet Issue Date not copied; only the first title block, silently | Revit (parameters), Code (rest) |
| A9 | Old | Duplicate never copies sheet parameters for real sheets, only for placeholders. Do not port as it is | Revit |
| D1 | Both | Duplicate "views only" on a sheet with a drafting view: the new sheet has no view, a stray empty view is left, and success is reported | Revit |
| A11 | New | Duplicate with suffix `*` always fails: "Duplicate number already exists" | Revit |
| N4 / A10 | New | A number used in another Sheet Collection is refused (Revit 2025+) | Code |
| N5 / A13 | New | Drawn By, Checked By, In Sheet List cannot be shown | Revit |
| N6 / A15 | New | New or duplicated sheets are not ticked | Code |
| A12 | New | Type in a cell, then click Preview / Delete / … at once: the last edit can be missed | Code (timing needs a click test) |
| A14 | New | New sheet and Duplicate accept forbidden or hidden characters | Audit |
| A8 | Old | A hidden character makes two sheets look identically numbered. The new Apply already refuses it; move the check into the shared validation | Revit |

### Phase 2 — Export: PDF and DWG

| ID | Tool | What happens | Proof |
|---|---|---|---|
| P1 | New | During an export the open window still takes clicks and can start a second action: lock everything except Cancel | Audit |
| P2 | New | Switching or closing the document during an export closes the window under the running export | Audit |
| P3 | New | Timers and the pyRevit reload check fire during an export: stop them first | Audit |
| P4 | New | An unrelated Revit dialog during an export is cancelled and fails the current file | Audit |
| P5 | New | The old page reads Revit from its click handlers and sends dicts; the new queue accepts plain tuples only | Audit |
| E4 | Old | Combined PDF can leave out sheets that became visible, or bring back an unticked one | Code |
| E6 | Both | DWG with xrefs into a long folder passes the path check, then fails on the move | Audit |
| E11 | Both | "Skip existing" keeps the old DWG but still adds the new xrefs beside it | Test |
| E13 | Both | Clean-up on a sheet without a title block reports "0 deleted" as if it ran | Audit |
| E20 | Old | Unusual separator dropped from a saved profile | Audit |

**Fixed in 1.67.0** (Sheet Studio 1.7.0.0): all rows above, plus E1 and E5.

### Phase 3 — Export: everything else

| ID | Tool | What happens | Proof |
|---|---|---|---|
| E7 | Both | JPG / TIFF images are listed as `.png`, so skip / suffix checks the wrong file (moved from Phase 2: images are here) | Test |
| E15, E16, E17 | Old | Views list empty on reopen; view ticks lost; unsuitable rows can be ticked (moved from Phase 2: views are here) | Audit |
| E3 | Old | IDS result never shows after an export and "Failing elements…" stays disabled: `normalise_state` drops it | Code |
| E8 | Old | IDS report open in Excel marks a good IFC as Failed | Code |
| E9 | Old | Schedules workbook ignores the folder settings | Code |
| E10 | Old | Renaming the schedules workbook is undone | Audit |
| E12 | Old | "Isolated N elements" can be reported when nothing was isolated | Audit |
| E14 | Both | Comma-decimal projects: `1.234` is written as 1.234 instead of 1234 | Audit |
| P6 | Both | A DWF / IFC transaction left Pending is not noticed | Audit |
| E18, E19, E21, E22, E23, E24 | Both | Empty purpose tokens in folders; column widths; DGN xref count; empty issue folder left; profile shown as changed; unreadable issue skipped silently | E21 Code, rest Audit |

**Fixed in 1.68.0** (Sheet Studio 1.8.0.0): all rows above in the new button. In the old button only the ones in shared
`lib/` code: E7, E8, E14, P6, E19, E24. Found while testing and fixed in both: a DGN of a 3D view failed on Revit's question about
elements that DGN cannot hold.

### Phase 4 — New sheets and placeholders

| ID | Tool | What happens | Proof |
|---|---|---|---|
| A7 | Old | From Excel with an unknown title block name: shown as Ready, then created with no title block | Revit (sheet made with none), Code (name dropped) |
| A16, A17, A19, A20, A21 | Old | Views column shows raw text; "One sheet per ticked view" does nothing; skipped rows undercounted; `{Level Elevation}` empty; wrong count in the number preview | Audit |

**Fixed in 1.69.0** (Sheet Studio 1.9.0.0): all rows above in the new button. In the old button only A7 (shared `lib/`
code). Changed from the plan: the writes are in the new `ssn_new_writes.py`, not in `new_sheets.create_sheets` /
`convert_placeholders`, so New sheets and Duplicate copy a sheet with the same code.

### Phases 5 and 6 — Excel

| ID | Tool | What happens | Proof |
|---|---|---|---|
| A6 | Old | Numbers with a control character come back as a false edit | Audit |
| A18 | Old | `001` or `1-2` typed in the exported file turns into a number or date | Audit |

**Phase 5 done in 1.72.0** (Sheet Studio 1.10.0.0). A6 and A18 are handled where the link reads Excel: hidden characters are
reported as a problem, `001` and `1-2` arrive as Excel shows them. Their export and import side stays in Phase 6. Changed from
the plan: ordinary workbooks use the same compare engine as the TIDP, not `diff_excel_rows`, because only that one knows what
was taken last time and can tell a moved number from another drawing.

**Phase 6, plain part done in 1.73.0** (Sheet Studio 1.11.0.0): export and import of the sheet list; A6 and A18 fixed. Changed
from the plan: not `sheet_xlsx`, because a file made there cannot tell an edit from a value that is simply older than the
model.

**Phase 6, template part done in 1.74.0** (Sheet Studio 1.12.0.0): export into the user's own formatted workbook, tried with
the office's TIDP layout. Phase 6 is complete.

**Phase 7 done in 1.75.0** (Sheet Studio 1.13.0.0): Revisions page with New revision and Remove clouds.

**Old and new compared, 1.76.0** (Sheet Studio 1.14.0.0): 69 things the old button does were checked against the new one.
59 were there; the gaps worth having were added (export list view, tick menu, column search, window memory). Left out on
purpose: the separator picker (type it in the file name pattern), remembered column widths and filters, the details panel, and
the schedule switch (Views and schedules replaces it). Only Phase 8, removing the old button, is left.

**Changed in Revit since the list was read, 1.76.1** (Sheet Studio 1.14.1.0): found while the old button's tests were moved. The
old one refused such a cell, the new one overwrote it. Every edit now carries the value the list had and is compared with the
model before the first write. A Refresh in between does not hide the change. Live: 36 of 36 checks, plus an Excel sync that wrote a name, a date and a Yes/No.

**Phase 8 done in 1.77.0** (Sheet Studio stays 1.14.1.0): the old button is off the ribbon and its code is in
`archive/sheet-studio-old/`, not loaded by pyRevit. Its tests were pointed at the new button (`test_ssn_safety.py`) or dropped
where the new one already has a test; lib code only it used was removed (`new_sheets.create_sheets` /
`convert_placeholders`, `sheet_studio_logic.normalise_state` / `clear_selection_state` / `decode_state`).

### Phase 7 — Revisions

| ID | Tool | What happens | Proof |
|---|---|---|---|
| R7 | Old | One cloud on an issued revision blocks the whole Remove Clouds; nothing is deleted | Revit |
| R5 | Old | Filter by sheets misses a view placed on two sheets, and mixes sheets with the same number in different collections | Code |
| R6, R8, R9, R10 | Old | One borrowed or grouped cloud rolls everything back; clouds in dependent views missed; "updated" reported when nothing changed; tag count wrong | Audit |
| R4 | Old | A Pending transaction after New Revision is ignored | Audit |
| R11, R12, R13, R14 | Old | Wrong current-revision preview; filters kept from another model; Select All ticks hidden sheets; wrong discard count | Audit |

### Worked correctly in Revit

- Renumber shift through Apply in the new button.
- New sheets from views (a view already on a sheet is refused) and from a template.
- Placeholders: create, list, number clash, Convert (same element id and parameters kept).
- Excel export then import of 225 untouched sheets: 0 false edits, 0 problems.
- New Revision; Remove Clouds keeps the revision on the sheet (with project numbering).
- Delete in the old button, including the active sheet.

### Not checked yet

- A real export of any format from Revit (PDF, DWG, DGN, DWF, images, NWC, IFC, IDS). The test connection does not
  allow exports, so it needs the button itself.
- The windows themselves by clicking (A12 timing, menus, focus).
- Revit 2025+ Sheet Collections (N4) and elements borrowed by another user: not possible on this copy.
