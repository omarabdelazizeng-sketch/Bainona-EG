# TEST_CASES — Ramp Builder

## v5.0 baseline

### Path selection
- [ ] Click tool → PickObjects prompt appears
- [ ] Select one straight model line → floor created
- [ ] Select multiple connected lines → chained into one ramp path
- [ ] Select arc → ramp follows arc smoothly
- [ ] Cancel at PickObjects → tool exits cleanly, no error

### Settings window
- [ ] Window opens with last-used settings restored
- [ ] Width field accepts: `2000mm`, `200cm`, `2m`, `6ft`, `48in`
- [ ] Width with no unit → treated as mm
- [ ] Invalid width (text, zero, negative) → validation error, not crash
- [ ] Base level / Top level dropdowns list all levels
- [ ] Swap levels button swaps both level and offset
- [ ] Base offset / Top offset accept negative values
- [ ] Alignment radio (Left / Centre / Right) — applies correctly to floor boundary

### Floor creation
- [ ] Floor created at correct position and width
- [ ] Slope: base elevation correct, top elevation correct
- [ ] Cross-sections are horizontal (not diagonal)
- [ ] Curved path — boundary follows curve, no degenerate edges
- [ ] Floor type assigned correctly
- [ ] Settings saved to config after creation (persist after reload)

### Compliance report (standards check)
- [ ] Enable standards checkbox → standards combo enabled
- [ ] Disable → combo greyed out, no report shown
- [ ] Upload standard JSON → appears in combo
- [ ] Pass case → report shows green ALL PASSED
- [ ] Fail case → report shows red COMPLIANCE FAILED with failing checks

### Sharp corners (v5.1)
- [ ] Two lines meeting at 90° → L-shaped ramp, full width maintained around
      the corner, no diagonal cut across the boundary
- [ ] 90° corner with Left and with Right alignment → corner still square
- [ ] Acute corner (~45°) → boundary mitered, no self-intersection
- [ ] Ramp wider than the shortest leg at a corner → clear "too wide for the
      corner" dialog, no floor created, no Revit error
- [ ] Straight single line → boundary identical to v5.0 (no regression)
- [ ] Arc / spline path → smooth boundary, corner guard does not misfire
- [ ] Straight line joining an arc at an angle → created, no false rejection

### Edge cases
- [ ] Path of zero length → TaskDialog error, not crash
- [ ] SlabShapeEditor not available for selected floor type → graceful message
- [ ] Base level = Top level (flat ramp) → floor created, slope = 0
- [ ] Very long ramp (50 m) → created without timeout or crash
- [ ] Disconnected lines selected → tool sorts them end-to-end
- [ ] Transaction failure → rollback, error TaskDialog

## Theme — Field Atlas Blue (pending test, 14.11.2026)

Prerequisite: full Revit restart needed (lib/ changed).

- [ ] Light: open the centreline, boundary and compliance-report windows; confirm blue logo, left-aligned titles, readable text and unchanged window/control sizes.
- [ ] Dark: open all three windows; confirm themed inputs, dropdowns, profile-grid rows and status panels remain readable with no light patches.
- [ ] Main controls: check floor type, width/alignment, base/top levels and offsets, swap, editable slope rows, auto-solve, standards checkbox/upload and Cancel/Create.
- [ ] Report/chrome: exercise passing and failing reports plus boundary success/warning/error messages; verify status text/icons, scrolling, drag, minimize, maximize and close.

## Approved audit fixes (pending test, 14.11.2026)

- [ ] RB-a: Boundary mode with no Auto segment and a target-rise mismatch reports the achieved profile rise for compliance and prints the target mismatch separately.
- [ ] RB-b: A concave outline with narrow and wide spans on the same rib reports the narrow span; an unmeasured width says not checked and never shows ALL CHECKS PASSED.
- [ ] RB-c: In an imperial model the width label says bare numbers are mm; 6 means 6 mm and 6ft means 6 feet.
- [ ] RB-d: In both modes, enter invalid text in either offset and click Create: a message appears and the window stays open; blank offsets still mean zero.
- [ ] RB-e: Run the TEST_CASES_v6.md ADA width case at 800 mm: it fails against the 900 mm minimum.

## Geometry Guards (pending test, 14.11.2026)

### RB-1: Rejected shape point elevation read-back and reporting
1. Create a ramp path where a shape point fails to stick or returns null from DrawPoint.
   - Old behavior: `_draw_point()` returned `True` even when `DrawPoint()` returned `None`, counting rejected points as successfully shaped without verifying elevations.
   - Expected behavior: `_draw_point()` treats `None` as failure, reads back vertex elevations after shaping, and lists all rejected points with coordinates and reasons.

### RB-2: Roll back floor on unavailable editor or rejected points
1. Attempt to create a ramp with a floor type that does not support `SlabShapeEditor` (or where shape points are rejected).
   - Old behavior: Committed a flat floor to the document despite missing editor or rejected shape points.
   - Expected behavior: The transaction is rolled back via `safe_rollback()`, no flat floor is committed, and an explanatory message is displayed in both modes.

### RB-3: Level ProjectElevation used consistently
1. Open a model with levels where the Elevation Base has an offset (e.g. Survey Point offset from Internal Origin).
2. Create a ramp in Centreline or Boundary mode.
   - Old behavior: Used `Level.Elevation`, mixing coordinate systems and vertically shifting geometry Z and rise calculations.
   - Expected behavior: Uses `Level.ProjectElevation` consistently for base/top level geometry Z and target rise calculations.

### RB-4: Open-chain endpoint start and gap/branch rejection
1. In Centreline or Slope Axis mode, select curves where the middle segment is picked first (e.g., segments B, C, D, A).
   - Old behavior: Chaining started at the first selected curve (B), causing invented bridging segments or backtracking (B->C->D->A).
   - Expected behavior: `sort_chain` identifies the open-chain endpoint (A), walks connected edges sequentially, and rejects gaps or branches with a clear message.

### RB-5: Axis validation endpoint continuity and collinearity
1. In Boundary mode, select slope axis lines that have a gap between them (e.g. 0-10 and 20-30), or parallel lines with a lateral offset.
   - Old behavior: Summed segment lengths without verifying endpoint continuity or collinearity, shifting slope stations.
   - Expected behavior: Rejects discontinuous or non-collinear slope axis segments with a clear error message.

### RB-6: Reject non-arc curves when rebuilding outline
1. In Boundary mode with "Replace curved boundary edges with straight segments" unticked, select an outline containing an ellipse or spline.
   - Old behavior: Rebuilt the ellipse/spline as a circular arc through three points, creating an outline that mismatched the shape samples.
   - Expected behavior: Rejects non-arc curved edges with an informative message prompting the user to redraw as an arc or tick polygonisation.

### RB-7: Corner guard inside/outside side convention
1. In Centreline + Width mode, model an L-shaped path with an asymmetric offset (e.g., right alignment, off_l=0, off_r=3000 mm) with a short 1000 mm segment on a left turn.
   - Old behavior: Corner guard checked `off_l` for left turns, missing the inside fold on `off_r` and crashing Revit during Floor.Create; conversely, it falsely rejected outside-only corners.
   - Expected behavior: Correctly identifies `off_r` as the inside offset for left turns and `off_l` for right turns, rejecting genuine inside folds and accepting outside corners.

### RB-8: Report post-commit errors separately
1. Build a ramp where floor creation and shaping commit successfully, but an error occurs in the compliance check or report window.
   - Old behavior: Reported "Floor creation failed" and instructed retry, leading to duplicate floors being created.
   - Expected behavior: Reports that floor was created successfully along with its element ID, and surfaces the compliance report failure separately.
