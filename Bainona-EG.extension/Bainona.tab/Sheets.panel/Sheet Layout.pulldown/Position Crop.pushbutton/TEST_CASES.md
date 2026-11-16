# Position Crop — Manual Test Cases
Tool version under test: 1.0.0.0

Run after deploying to `main` and **pyRevit → Reload**. Moves the **viewport**
on the sheet, not the view's crop region. Single undo step.

## Center in title block
- [ ] Sheet with one viewport + one title block → drawing centres in the title
      block.
- [ ] X / Y mm offsets shift the viewport correctly (positive X right, positive
      Y up).

## Copy from reference
- [ ] Pick a reference sheet, target other sheets → target viewport position
      matches the reference (relative to its title block).

## Guardrails
- [ ] **Multi-viewport sheet** (more than one viewport of the matching type) →
      skipped + reported (viewports never stacked).
- [ ] Sheet with **no title block** → skipped + reported.
- [ ] Sheet with **multiple title blocks** → skipped + reported.
- [ ] Scope radios (Selected / All / Reference-match) pick the intended target
      set; the reference sheet is never moved onto itself.
- [ ] **Reference-match scope** (v1.0.1): with a FloorPlan reference, sheets
      hosting only Sections/Elevations are NOT targeted (they no longer appear
      in the skip report — they are filtered out up front); sheets with at
      least one FloorPlan viewport are targeted.
- [ ] **Reference-match with a bad reference** (0 or 2+ viewports): behaves as
      before — the engine reports "reference must have exactly one viewport".
- [ ] Single **Ctrl+Z** undoes the whole run.

## Cancel and empty (added)
- [ ] Close the window (Cancel / ✕) without Apply → output says "[SKIP] User cancelled.", no viewport moves.
- [ ] Document with no sheets → dialog "No sheets found in this document.", nothing runs.

## Theme — Field Atlas Blue (pending test, 14.11.2026)

Needs a FULL Revit restart (shared `lib/bec_sheet_ui.xaml` changed).

- **TC-T1 Light:** header shows the Bainona logo + title; buttons, grid, toolbar and footer are readable.
- **TC-T2 Dark:** (Theme button = Dark) same as T1, and no white boxes anywhere.
- **TC-T3 Dropdowns:** the Reference sheet dropdown opens, lists sheets and selects one; radio buttons switch scope/operation.
- **TC-T4 Apply:** Apply still does exactly what it did before the theme change.

## Safe audit fixes (pending test, 14.11.2026)

Restart Revit fully before these shared-library checks.

- [ ] SL-a: Search for a subset, then Select All / Select None; only visible rows change ticks and hidden rows keep their state.
- [ ] SL-b: Open a large sheet set including zero, one and multiple title blocks; status counts stay correct with one bulk title-block query.
