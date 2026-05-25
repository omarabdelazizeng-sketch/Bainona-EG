# TEST_CASES — Family Reloader

## v1.0 baseline

### Window and selection
- [ ] Window opens; all loadable families listed
- [ ] Select individual families
- [ ] Select All / Deselect All
- [ ] Cancel → no families reloaded

### Reload — local model
- [ ] Reload selected families from picked .rfa files
- [ ] Output panel shows success/fail per family
- [ ] Family that was already up to date → reloaded without error
- [ ] Family file not found → error in output, other families still reload

### Reload — workshared model
- [ ] Family checked out by another user → error in output, skip that family
- [ ] Family not checked out → reloads cleanly
- [ ] After reload: model saves or syncs as appropriate

### Post-reload save
- [ ] Non-workshared model → plain Save triggered automatically
- [ ] Workshared + not detached → Sync to Central triggered
- [ ] Workshared + detached → plain Save (not sync attempt)

### Edge cases
- [ ] Family document active (not a project) → tool shows alert, exits cleanly
- [ ] 0 families in project → window opens, grid empty, no crash
- [ ] Family file is read-only on disk → error in output, not crash
- [ ] Mixed selection: some reload OK, some fail → summary shows both counts
