# Position Crop — Manual Test Cases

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
