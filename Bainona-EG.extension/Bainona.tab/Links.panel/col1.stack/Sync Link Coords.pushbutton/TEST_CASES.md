# TEST_CASES — Sync Link Coords

## v2.0 baseline

> `lib/bainona/links.py` changed, so verify after a **full Revit restart**,
> not a pyRevit Reload.

### Non-destructiveness — the point of v2.0
- [ ] Run **Site Audit** on the MEP link, save `before.csv`
- [ ] Run a full sync
- [ ] Re-run Site Audit on the MEP link, save `after.csv`
- [ ] `before.csv` and `after.csv` are **identical**
- [ ] Revit never prompts to save the MEP file

### Mirrored placements
- [ ] Mirror one AR instance, run a sync → it is **skipped**, named in the
      output panel and in the summary dialog
- [ ] On that run, surplus deletion is **skipped** and no MEP instance is deleted
- [ ] All AR instances mirrored → run stops with a clear message, nothing changed
- [ ] No mirrored instances → surplus deletion behaves as before

### Window and selection
- [ ] Window opens with link dropdowns populated
- [ ] MEP link and Arch link dropdowns show all loaded links
- [ ] Cancel button → window closes, no changes made

### Cancellation / rollback
- [ ] Cancel the "Syncing link coordinates" progress bar mid-run →
      model is UNCHANGED (nothing moved, created, or deleted) and a
      "Cancelled. No changes were made." dialog appears
- [ ] After a mid-run cancel, no surplus MEP instances are deleted

### Sync — standard case
- [ ] MEP link has 1 instance, Arch has 10 → 9 new MEP instances created + 1 moved
- [ ] All placed instances are pinned after sync
- [ ] Output panel reports Created / Moved / Deleted / Mirrored-skipped counts
- [ ] Summary TaskDialog shows correct counts
- [ ] Output logs each placement as "verified"

### Transform matching
- [ ] MEP instances moved to exact XY position of Arch instances
- [ ] Rotation applied correctly when Arch has rotated placements
- [ ] Sloped Arch placements (Z differs) — MEP follows Z correctly

### Verification guard
- [ ] Temporarily perturb a target transform in code → the run rolls back,
      names the offending site and its deltas, and changes nothing

### Edge cases
- [ ] Arch has 0 usable instances → clear message, nothing changed
- [ ] MEP already matches Arch (idempotent) → 0 Created, N Moved, 0 Deleted
- [ ] Arch instances with identical origins AND angles → tool warns and aborts
- [ ] Transaction failure (locked element) → rollback, error in output, no crash
- [ ] Non-workshared model — runs without worksharing errors
- [ ] Revit warnings appear in the output panel prefixed `[REVIT]`, not swallowed
- [ ] Properties shows `<Not Shared>` — expected, geometry still correct
