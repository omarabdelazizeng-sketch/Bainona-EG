# TEST_CASES — Builder Work Manager

Tool version under test: 1.2.0.0

## v2.0 (preview grid + categories + round void + schedule)

### Input screen
- [ ] Window opens; MEP link dropdown lists loaded links that contain any
      swept MEP category (duct / pipe / cable tray / conduit / flex)
- [ ] Rectangular void family picker lists loaded Generic Model types
- [ ] Round void family picker shows "(none — square void…)" first, then types
- [ ] Three clearance fields (duct / pipe / other) accept numbers; reject text
- [ ] Param-name fields default to dx / dz / dy and d
- [ ] Cancel / close → no detection, no openings placed

### Detection (read-only, before any write)
- [ ] Duct clashing with structural beam → clash detected
- [ ] Pipe clashing with structural slab → clash detected
- [ ] Cable tray clashing with wall → detected, shape = rect, W×H read
- [ ] Conduit clashing with slab → detected, shape = round, Ø read
- [ ] Flex duct/pipe clashing → detected (direction approximated from endpoints)
- [ ] Round duct → shape = round, Ø read
- [ ] MEP skimming a structural element (< tolerance) → NOT detected
- [ ] No clashes → "No new clashes found" TaskDialog, no crash, no preview
- [ ] Section unreadable → [WARN] in output, element skipped (not a crash)

### Preview grid
- [ ] Grid lists one row per detected clash with MEP Type, MEP Id, Host
      Element, Shape, Opening Size, Depth, Level
- [ ] All rows checked by default; count label shows "N of N selected"
- [ ] Select All / Select None / Invert update both checkboxes and the count
- [ ] Clicking a single checkbox updates the count live
- [ ] Cancel / close at preview → nothing placed

### Placement (single transaction, after preview)
- [ ] Only checked rows are placed; deselected rows are skipped
- [ ] Void placed at midpoint of each clash, rotated to MEP direction
- [ ] Rectangular MEP → rect void, dx / dz set to size + clearance
- [ ] Round MEP + round family chosen → round void, d set to Ø + clearance
- [ ] Round MEP + no round family → square void (W = H = Ø) — v1 fallback
- [ ] Depth param dy = struct thickness + 2×extra (pokes through both faces)
- [ ] Read-only / type size param → PARAM FAIL logged, void still placed
- [ ] Void cut applied to host structural element
- [ ] Each placed void tagged Comments = OA_CLASH_OPENING

### Report schedule
- [ ] "Bainona - Builder Work Manager" schedule exists after a run
- [ ] Schedule is clickable from the output panel (linkify)
- [ ] Re-running does NOT create a duplicate schedule (idempotent)
- [ ] Schedule shows Family/Type, Level, Comments, Count (size params appear
      only when the family uses shared parameters — acceptable if blank)

### Re-run safety
- [ ] Second run with no model change → all clashes reported skipped, 0 placed
- [ ] Existing tagged void within ~15 mm of a clash → that clash skipped

### Edge cases
- [ ] Sloped MEP element → void gets 3D rotation
- [ ] Foundation / in-place family that refuses AddInstanceVoidCut → WARN in
      output, not a crash
- [ ] MEP in a group → cut may refuse — logged, not a crash
- [ ] Transaction failure → rollback, error in output, no partial commit
- [ ] Selected link or family deleted between screens → graceful error message

### Performance
- [ ] On a large model, each structural element's solids are extracted once
      (cache), not once per MEP run — detection completes in reasonable time

## Theme — Field Atlas Blue (pending test, 14.11.2026)

1. Open the tool in Light (default). Header shows the Bainona logo and the title. Buttons are chamfered.
   Expected: grid rows, hover and selection are readable.
2. Dev panel → Theme → Dark, then reopen the tool.
   Expected: same layout as Light. No white boxes, dropdowns or scrollbars.
3. In both themes, open every dropdown and pick a value.
   Expected: the list opens readable and the selected value sticks.
4. In both themes, run the main action: Run Detection, then Place from the preview grid.
   Expected: it does exactly what it did before the theme change. The theme must not change behaviour.

## Geometry Guards (pending test, 14.11.2026)

### BWM-1 (B2) — Rectangular service real width and height
1. Model a horizontal 600x100 mm cable tray (or duct) penetrating perpendicularly through a 200 mm concrete wall, with default 50 mm clearance.
2. Run Builder Work Manager and run detection.
   - Old behavior: Clash opening was sized ~751 x 751 mm square (`max(w, h)` used across both axes).
   - Expected behavior: Opening is sized ~700 x 200 mm (`(600 + 2c) x (100 + 2c)`), properly oriented to the tray.

### BWM-2 (B4) — Split multiple host crossings
1. Model an MEP run that passes through two wings or flanges of the same structural element with open space between them (or a U-shaped host crossed twice).
2. Run detection.
   - Old behavior: Generated a single long bridged opening spanning from the first entry to the second exit across the empty space.
   - Expected behavior: Two distinct openings are created, one for each contiguous inside interval; the gap between them remains uncut.

### BWM-3 — Host-aware clash deduplication
1. Create a junction where a structural wall and a structural column or beam intersect at the same position, and route an MEP pipe through the junction.
2. Run detection.
   - Old behavior: Dedup compared midpoint position alone; the second coincident clash was dropped and only one host was cut.
   - Expected behavior: Deduplication checks host ID + position + size; both the wall and beam retain their cut opening.

### BWM-4 (B3) — Lintel width along wall direction
1. Model a North-South wall (running along Y; thickness along global X).
2. Route a 1200 mm wide duct through the wall, with lintel enabled and threshold = 900 mm.
3. Run detection and placement.
   - Old behavior: Checked global X extent (`opening_w_ft` ~ 200 mm wall thickness) against the 900 mm threshold and failed to flag a lintel.
   - Expected behavior: Projects opening width along the wall direction (~1300 mm along Y), flags Has Lintel = 1, and sets Lintel Width = span + 300 mm bearing.

### BWM-5 (B9) — Nearest level uses ProjectElevation
1. Open a model with levels where the Elevation base has an offset (e.g. Survey Point offset from Internal Origin).
2. Run Builder Work Manager and place openings.
   - Old behavior: `nearest_level` compared geometry Z against `Level.Elevation`, assigning openings to the wrong level when an elevation base offset existed.
   - Expected behavior: `nearest_level` compares geometry Z with `Level.ProjectElevation`, correctly matching internal coordinates.
