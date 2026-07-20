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
