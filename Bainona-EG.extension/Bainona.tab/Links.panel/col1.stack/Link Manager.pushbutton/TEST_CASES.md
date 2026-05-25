# TEST_CASES — Link Manager

## v1.1 baseline

### Window launch
- [ ] Window opens, grid populated with all loaded Revit links
- [ ] Status column reflects each link's actual state (Loaded / Not Loaded / etc.)
- [ ] Path Status column correct (Local / Server / Relative)
- [ ] Instance count matches number of instances in model
- [ ] Level column shows host level or nearest level by Z
- [ ] Workset column visible and correct (workshared model)
- [ ] Workset column hidden (non-workshared model)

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

### Edge cases
- [ ] Model with 0 links — window opens, grid empty, no crash
- [ ] Non-workshared model — Set Workset button hidden or disabled
- [ ] Link file on disconnected server — error logged, other links unaffected
- [ ] CAD / PDF links — currently out of scope (gracefully omitted from grid)
