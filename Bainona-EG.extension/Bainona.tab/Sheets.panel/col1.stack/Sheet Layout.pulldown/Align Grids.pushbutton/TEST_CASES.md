# Align Grids — Manual Test Cases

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
