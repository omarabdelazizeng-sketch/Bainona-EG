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

## From CSV (regression, unchanged in v2.1)
- [ ] Two-column CSV with header row → one blank sheet per row.

## General
- [ ] Whole run is a single Ctrl+Z.
- [ ] Cancel (✕) creates nothing.
