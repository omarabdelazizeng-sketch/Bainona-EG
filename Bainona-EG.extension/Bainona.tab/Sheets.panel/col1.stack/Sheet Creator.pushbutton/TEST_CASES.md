# Sheet Creator — Manual Test Cases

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
