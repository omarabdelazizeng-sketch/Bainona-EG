# Match Title — Manual Test Cases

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
