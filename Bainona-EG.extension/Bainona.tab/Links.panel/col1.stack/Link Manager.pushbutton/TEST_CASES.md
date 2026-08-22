# TEST_CASES — Link Manager

## v1.4 baseline

### Window launch
- [ ] Window opens, grid populated with all loaded Revit links
- [ ] Status column reflects each link's actual state (Loaded / Not Loaded / etc.)
- [ ] Path Status column correct (Local / Server / Relative)
- [ ] Instance count matches number of instances in model
- [ ] Level column shows host level or nearest level by Z
- [ ] Workset column visible and correct (workshared model)
- [ ] Workset column hidden (non-workshared model)
- [ ] Attachment column shows Attach / Overlay
- [ ] Pinned column shows Y / N / Multiple / —
- [ ] Size + Modified columns populate for on-disk links; show — for cloud/missing

### Audit columns / logging (v1.3)
- [ ] Per-link output messages show the real link name (never "id 12345")
      even for links whose .Name property is awkward

### Reload
- [ ] Reload selected — reloads only checked links
- [ ] Reload All — reloads all links regardless of selection
- [ ] Previously unloaded link — reloads correctly
- [ ] Link with broken path — shows error in output panel, does not crash

### Unload
- [ ] Unload selected — link unloads, status changes to Not Loaded
- [ ] Attempting to unload an already-unloaded link — graceful skip

### Remove
- [ ] Remove shows confirmation dialog before deleting
- [ ] Cancelling confirmation — nothing deleted
- [ ] Confirmed remove — link removed from model and grid
- [ ] Removing a link with multiple instances — all instances removed

### Set Workset
- [ ] Workset picker lists all user worksets
- [ ] Assign workset — link type moves to selected workset
- [ ] Assign to current workset (no-op) — no crash

### Apply Worksets (v1.4)
- [ ] Workset cell is a dropdown listing every user workset (workshared model)
- [ ] Change one row's Workset → Apply Worksets moves that link's instances only
- [ ] Change several rows to DIFFERENT worksets → all applied in one click,
      one Undo reverts every one of them
- [ ] Rows left untouched are not written (check output log line count)
- [ ] No workset changed → "No workset changes detected" message, no transaction
- [ ] Set a row back to its original workset → treated as no change
- [ ] Row reading "Multiple" → picking a real workset unifies all its instances
- [ ] Link with 0 placed instances → logged as "No instances placed", no crash
- [ ] Non-workshared model → Workset dropdown has nothing to pick and the
      Apply Worksets button is hidden
- [ ] Search filter active → edits made on filtered-out rows still apply
- [ ] **PINNED link → workset actually changes, and the link is still pinned
      afterwards** (Revit refuses workset moves on pinned elements; the tool
      unpins, writes, re-pins inside the one transaction)
- [ ] Undo after applying → workset AND pin state both revert in one step
- [ ] Link owned by another user → reported as a failure naming the owner,
      never as a success
- [ ] Reported "Succeeded" count matches what Revit's Properties palette shows
      for every link (writes are re-read after commit, so a refused write can
      never be counted as OK)

### Apply Levels
- [ ] Change a link's Level in the grid → Apply Levels shows a confirm dialog
- [ ] Cancelling the confirm — nothing changed
- [ ] Confirmed — selected links' instances re-host to the chosen level
- [ ] No level changed → "No level changes detected" message, no transaction

### Pin All / Unpin All (v1.2)
- [ ] Pin All — every instance of ticked links becomes pinned; Pinned column → Y
- [ ] Unpin All — every instance unpinned; Pinned column → N
- [ ] No links ticked → "Tick at least one link first" message

### Bulk Repath (v1.2)
- [ ] Repath opens the sub-dialog seeded with the ticked links
- [ ] Preview shows New Path + Resolves (Yes/No/No match/Skipped cloud)
- [ ] Apply before Preview → blocked with a prompt
- [ ] Only rows whose new path resolves on disk are written (WillApply)
- [ ] Cloud / BIM 360 / RSN links are skipped, never repathed
- [ ] Cancel — no paths changed
- [ ] ⚠ Verify LoadFrom write against a live model (flagged unverified in code)

### Export (v1.2)
- [ ] Export prints the full audit table to the output panel
- [ ] Save as .csv → opens cleanly in Excel (unicode/em dash intact)
- [ ] Save as .html → branded report, missing links flagged red
- [ ] Cancel the save dialog → summary still printed, no file written

### Edge cases
- [ ] Model with 0 links — window opens, grid empty, no crash
- [ ] Non-workshared model — Set Workset button hidden or disabled
- [ ] Link file on disconnected server — error logged, other links unaffected
- [ ] CAD / PDF links — currently out of scope (gracefully omitted from grid)
