# Sheet Creator — Manual Test Cases
Tool version under test: 1.0.0.0

Run after deploying to `main`. v2.1 touches `lib/bec_sheet_engine.py`, so a
**full Revit restart** is required (pyRevit Reload is NOT enough).

## From Views — Simple stack (regression, unchanged behaviour)
- [ ] Drag 3 views onto one card → sheet created, views placed in the classic
      two-column stack.
- [ ] "One sheet per ticked view" still creates one prefilled card per ticked
      view (name = view name, number blank).
- [ ] Duplicate sheet numbers still get the `*` suffix.

## From Views — Copy from template sheet (v2.1)
- [ ] Prepare a template: one sheet with 2-3 views placed where you want them.
- [ ] Pick "Copy from template sheet" + that sheet; card with the same number
      of views → each view lands on a template viewport centre, in reading
      order (top row first, left to right).
- [ ] Card with MORE views than the template has slots → extras continue in
      the two-column stack (no crash, no stacking on one point).
- [ ] Card with FEWER views → only the first slots are used.
- [ ] Template with a legend + "Keep legends" ticked → legend re-placed on
      every new sheet at the template position. Unticked → no legend.
- [ ] Template with a schedule + "Keep schedules" ticked → schedule re-placed
      at the template position. The title block's revision schedule is NOT
      duplicated.
- [ ] Template combo lists only sheets that have at least one viewport; with
      no such sheet in the project the radio is disabled with a tooltip.
- [ ] Template mode with no template selected → blocked with a message, window
      stays open.

## Auto-number (v2.3)
- [ ] 3 cards, prefix `A-`, start `101`, step `1` → Number cards → cards read
      A-101, A-102, A-103 (in card order).
- [ ] Start `001` → padding kept: A-001, A-002...
- [ ] Step `2` → A-101, A-103, A-105.
- [ ] Non-numeric start/step → blocked with a message.
- [ ] No cards → friendly message.

## From CSV — round-trip (v2.2)
- [ ] **Export Sheets to CSV...** → column picker lists sheet parameters →
      file opens in Excel with SheetNumber, SheetName + picked columns
      (accents render correctly — UTF-8 BOM).
- [ ] Legacy two-column CSV with header row → one blank sheet per row
      (v1 behaviour preserved).
- [ ] Legacy two-column CSV **without** header row → still works
      (columns taken as SheetNumber, SheetName).
- [ ] Row with an EXISTING SheetNumber → sheet updated: name changed,
      parameter columns written, no duplicate sheet created.
- [ ] Row with a NEW SheetNumber → sheet created with the picked title block.
- [ ] Parameter column with exact Revit name (e.g. "Drawn By") → value set.
- [ ] Unknown parameter column → reported per sheet, run continues.
- [ ] Read-only parameter column (e.g. "Current Revision") → reported, not fatal.
- [ ] Empty cell → existing value NOT blanked.
- [ ] `Views` column "Plan A|Section B" → both views placed (stack layout);
      unknown or ambiguous view names reported.
- [ ] Preview grid shows every CSV column, not just number/name.

## Placeholders (v2.4)
- [ ] "Create new rows as placeholder sheets" ticked → new CSV rows become
      placeholders (visible in the Project Browser as placeholders, no title
      block); existing rows still update normally.
- [ ] Placeholder rows with a Views column → views skipped + reported.
- [ ] With the checkbox ticked, no title block selection is required.

## General
- [ ] Whole run is a single Ctrl+Z.
- [ ] Cancel (✕) creates nothing.

## Theme — Field Atlas Blue (pending test, 14.11.2026)
- [ ] Open in Light (default): header shows the Bainona logo and title in the header bar; buttons are chamfered (cut top-left and bottom-right corners).
- [ ] Grid, rows, hover and selection are all readable in Light; no dark-on-dark or white-on-white text.
- [ ] Staged / edited cells tint light blue (BrandAccentSoft), not gold.
- [ ] Dev panel → Theme → Dark, then reopen the tool: same layout, logo and title visible; no white boxes, dropdowns or scrollbars.
- [ ] In Dark, open every ComboBox/dropdown: list opens, the item selects, and the value shows in the control.
- [ ] In Dark, every button still does what it did in Light (no change of behaviour, only colour).

## Safe audit fixes (pending test, 14.11.2026)

Restart Revit fully before these shared-library checks.

- [ ] SC-a: Preview a CSV with SheetName but no SheetNumber header; Create / Update is blocked with a header and delimiter hint.
- [ ] SC-b: Load a valid CSV, then select an unreadable file; the path, rows, headers and preview clear, and Create cannot reuse the old rows.
- [ ] SC-c: Put an empty card between two populated cards and auto-number; only populated cards receive consecutive numbers.
- [ ] SC-d: Tick views in a different order from the displayed list; One sheet per ticked view creates cards in display order.
- [ ] SC-e: With schedules, panel schedules and column schedules in the model, none appear in the draggable views list.
- [ ] SC-f: Export Sheets to CSV; only writable parameters appear in the column picker.
- [ ] SC-g: Cancel both a From Views run and a CSV run after a few rows; summary and final dialog show processed / total and committed counts.
- [ ] SC-h: Request a taken number and provoke rejected number/name assignments; suffix choices and failures appear in the report without changing creation order.
- [ ] CSV-a: Import SheetNumber;SheetName with semicolons; preview columns split correctly and rows create/update by number.
- [ ] CSV-b: Import Arabic text saved in the Windows ANSI code page; preview and sheet names retain the text.
- [ ] SM-d: Import a double parameter that SetValueString rejects; the parse failure is reported without writing it as internal units.
- [ ] Q-a: Launch Sheet Creator; the output has no Imports -- OK line.

## Safety wave 1 (pending test, 14.11.2026)

### SC-1 - CSV upsert must recognize an existing placeholder

1. Create placeholder A101 named Old name with a writable Drawn By parameter.
2. Import CSV with headers SheetNumber,SheetName,Drawn By and row A101,Updated name,Tester. Run Create / Update from CSV.
3. Expect the same placeholder ElementId updated to Updated name / Tester, one updated row, zero new sheets, and no A101* sheet. Previously the existing lookup omitted placeholders and created a duplicate with a suffix.
4. Re-import the same CSV with Create new rows as placeholder sheets both off and on; each run must update the same placeholder. If Views is supplied, it must still be reported as skipped on a placeholder.

### SC-2 - resolve names before checking placement eligibility

1. Place a floor plan named Already placed on A100. Import a CSV row for A101 with Views=Already placed.
2. Expect the name to resolve and the existing CanAddViewToSheet check to report that it is already on a sheet or unsupported. Previously it was incorrectly reported as not found or not placeable by the filtered name lookup.
3. In a scratch fixture provide two non-template non-sheet views with the exact name Duplicate, one already placed and the other unplaced; import Views=Duplicate. Expect an ambiguous-name message and neither view placed. Previously filtering the placed view out selected the remaining one silently.
4. Include a schedule and an unplaced floor plan in the CSV name fixture: both names resolve; eligibility stays with CanAddViewToSheet. Include a ViewSheet and a template named OnlySheet / OnlyTemplate: neither belongs in the name map. Unique eligible views still place normally.
