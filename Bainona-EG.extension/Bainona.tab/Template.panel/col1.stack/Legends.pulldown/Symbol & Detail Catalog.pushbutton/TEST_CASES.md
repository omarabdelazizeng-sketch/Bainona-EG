# TEST_CASES — Symbol & Detail Catalog

## Theme — Field Atlas Blue (pending test, 14.11.2026)

Prerequisite: full Revit restart needed (lib/ changed).

- [ ] Light: confirm blue logo, left-aligned title and readable category list/options at the existing window size.
- [ ] Dark: confirm white logo, readable category checkboxes, dropdowns/inputs and Generate/Cancel buttons.
- [ ] Main controls: exercise All/None, category selection, label text style, grouping, auto-create view, columns and all spacing fields.
- [ ] Navigation: use a long category list, verify scrolling and tab focus, then confirm header drag/minimize/close and Cancel/Generate validation.

## Approved audit fixes (pending test, 14.11.2026)

- [ ] LG-c: Reject NaN/infinity in each layout field, columns 0 or 1.5, and row offset 0 or negative with a message; accept whole columns >= 1 and positive row offset. Help describes category/view-dependent placement.
- [ ] SDC-1 (Atomic placement, regeneration, and label per row):
  - Setup: Select symbol/detail categories containing at least one incompatible or corrupted symbol (or simulate a bounding box / label creation failure).
  - Steps: Run Symbol & Detail Catalog.
  - Verify: Placement, regeneration, and labeling for each row execute inside a single SubTransaction. When a row fails, its SubTransaction rolls back and leaves no orphaned family instance behind; remaining rows succeed. If a regeneration failure occurs (`RegenerationFailedException`), the entire transaction aborts immediately.
  - Reproduction of old bug: Previously, instance placement was committed before bounding-box/label processing, leaving behind orphaned symbol instances when subsequent steps threw.
