# Match Title — Manual Test Cases
Tool version under test: 1.0.0.0

Run after deploying to `main` and **pyRevit → Reload**. Moves the viewport
**title** offset. Single undo step.

## Core
- [ ] Pick a reference sheet, target other sheets → viewport title position is
      copied across the targets.
- [ ] A **long** view name and a **short** view name both land consistently —
      the title centreline sits at the reference's relative position
      (horizontal length compensation correct). *Eyeball this.*
- [ ] Sheet with **several same-type viewports** → all of their titles align.

## Guardrails
- [ ] Target sheet with **no viewport of the reference's type** → skipped +
      reported, no crash.
- [ ] Reference sheet must have exactly one viewport (otherwise reported).
- [ ] Scope radios (Selected / All / Reference-match) pick the intended target
      set; the reference sheet is excluded from targets.
- [ ] **Reference-match scope** (v1.0.1): with a FloorPlan reference, sheets
      hosting only Sections/Elevations are NOT targeted (filtered out up
      front, not just skip-reported); sheets with at least one FloorPlan
      viewport are targeted.
- [ ] **Reference-match with a bad reference** (0 or 2+ viewports): behaves as
      before — the engine reports "reference must have exactly one viewport".
- [ ] Single **Ctrl+Z** undoes the whole run.

## Compensation rule (v1)
`new_offset.X = ref_offset.X + 0.5 * (ref_width - this_width)` where widths come
from `Viewport.GetLabelOutline()`. If the visual result needs tuning, adjust
this rule in `lib/bec_sheet_engine.py` → `match_titles_from_reference`.

## Cancel and empty (added)
- [ ] Close the window (Cancel / ✕) without Apply → output says "[SKIP] User cancelled.", no viewport titles move.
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
- [ ] SL-c: Revit 2021 does not expose Match Title; Revit 2022 or later does.
- [ ] SL-d: Make a target reject LabelLineLength; the report says its offset applied but line length failed.
- [ ] Q-e: Use a reference with zero or multiple viewports; the engine returns committed=False and reports the invalid reference without starting a transaction.
