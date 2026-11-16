# Align Grids — Manual Test Cases
Tool version under test: 1.0.0.0

Run after deploying to `main` and **pyRevit → Reload**. Each run should be a
single undo step (Ctrl+Z).

## Panel / wiring
- [ ] Sheets panel shows a stacked column: **Title Block Manager** + the
      **Sheet Layout** pulldown (Align Grids / Position Crop / Match Title).
- [ ] Theme matches (navy/gold/emerald, Century Gothic, rounded corners,
      "BEC" header badge). DataGrid scrollbar renders correctly.

## Reach-the-crop mode
- [ ] **Active view**: open a plan with grids + annotation crop ON → run →
      every straight grid snaps to the annotation crop boundary.
- [ ] **Selected views + type filter**: tick several views, filter by type →
      grids align across all picked views.
- [ ] **Annotation crop OFF** view → skipped + reported, no crash.
- [ ] **Arc / curved grid** → skipped + reported, no crash.
- [ ] Single **Ctrl+Z** undoes the whole run.

## Copy-from-reference mode (default)
- [ ] Sibling plans with **matching** crops: pick reference, tick targets,
      "Copy to Selected Views" → grids look identical to the reference.
- [ ] Siblings with **different** crop sizes → crop-mismatch reported; with the
      fallback checkbox ON, those targets get reach-the-crop instead (heads sit
      on each target's own crop).
- [ ] A grid **missing** in one target view → skipped + reported, no crash.
- [ ] **Cross-type**: reference = plan, a section in the target list → section
      filtered out by the eligibility guard (reported as not matching).

## Cancel (added)
- [ ] Close the window (Cancel / ✕) without running anything → output says "[SKIP] User cancelled.", no grid moves, no undo entry.

## Theme — Field Atlas Blue (pending test, 14.11.2026)
- [ ] Open in Light (default): header shows the Bainona logo and title in the header bar; buttons are chamfered (cut top-left and bottom-right corners).
- [ ] Grid, rows, hover and selection are all readable in Light; no dark-on-dark or white-on-white text.
- [ ] Staged / edited cells tint light blue (BrandAccentSoft), not gold.
- [ ] Dev panel → Theme → Dark, then reopen the tool: same layout, logo and title visible; no white boxes, dropdowns or scrollbars.
- [ ] In Dark, open every ComboBox/dropdown: list opens, the item selects, and the value shows in the control.
- [ ] In Dark, every button still does what it did in Light (no change of behaviour, only colour).

## Safe audit fixes (pending test, 14.11.2026)

- [ ] SL-e: In copy mode choose a reference with no annotation crop; a clear message blocks the run before any grid changes.
- [ ] SL-e: Use Run on Active View from a sheet or 3D view; the message says the view type is not supported.
- [ ] Q-a: Launch Align Grids; the output has no Imports -- OK line.
