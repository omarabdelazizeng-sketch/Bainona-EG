# TEST_CASES — Sync Link Coords

## v1.3 baseline

### Window and selection
- [ ] Window opens with link dropdowns populated
- [ ] MEP link and Arch link dropdowns show all loaded links
- [ ] Cancel button → window closes, no changes made

### Cancellation / rollback (v1.3)
- [ ] Cancel the "Syncing link coordinates" progress bar mid-run →
      model is UNCHANGED (nothing moved, created, or deleted) and a
      "Cancelled. No changes were made." dialog appears
- [ ] After a mid-run cancel, no surplus MEP instances are deleted
- [ ] Progress bar also shown for the "Publishing shared sites" phase

### Sync — standard case
- [ ] MEP link has 1 instance, Arch has 10 → 9 new MEP instances created + 1 moved
- [ ] All placed instances are pinned after sync
- [ ] Output panel reports Created / Moved / Deleted counts
- [ ] Summary TaskDialog shows correct counts

### Transform matching
- [ ] MEP instances moved to exact XY position of Arch instances
- [ ] Rotation applied correctly when Arch has rotated placements
- [ ] Sloped Arch placements (Z differs) — MEP follows Z correctly

### Shared coordinate sites
- [ ] PublishCoordinates called for each synced instance
- [ ] Shared site name extracted from Arch instance display name
- [ ] Linked file not loaded → WARN in output, placement still succeeds

### Edge cases
- [ ] Arch has 0 instances → all MEP instances deleted, 0 created
- [ ] MEP already matches Arch (idempotent) → 0 Created, N Moved, 0 Deleted
- [ ] Arch instances with identical origins → tool warns and aborts
- [ ] Transaction failure (locked element) → rollback, error in output, no crash
- [ ] Non-workshared model — runs without worksharing errors
