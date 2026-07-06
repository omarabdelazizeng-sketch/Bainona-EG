# TEST_CASES — Views From Levels

## v1.2 baseline

### Window launch
- [ ] Window opens, levels panel populated and sorted by elevation
- [ ] All levels checked by default
- [ ] Status bar shows correct view count formula

### Level selection
- [ ] Select All / Deselect All buttons work
- [ ] Status bar updates as levels are toggled
- [ ] Generating with 0 levels selected shows alert (not crash)

### Discipline table
- [ ] Default rows pre-populated (HVAC, Plumbing, Electrical, Fire Fighting)
- [ ] Add row — new row appears with defaults
- [ ] Remove row — selected row deleted; status bar updates
- [ ] Add two rows with identical Name+Suffix (e.g. two "+Add Row" clicks
      left unrenamed), select the second one, Remove Row — the SECOND
      row is deleted, not the first (regression test for v1.2 fix)
- [ ] Edit Name, Prefix, Suffix in-cell
- [ ] Toggle FP / CP checkboxes
- [ ] Assign FP Template / CP Template from dropdown
- [ ] Generating with all disciplines disabled shows alert

### Preset save / load
- [ ] Save preset — JSON file created, readable
- [ ] Load preset — disciplines grid populated from file
- [ ] Load with unknown template names — loads without crash (falls back to No Template)

### View generation
- [ ] Floor Plan views created per level × discipline
- [ ] Ceiling Plan views created when CP ticked
- [ ] View name = Prefix + Level + Suffix
- [ ] Duplicate name → gets (2), (3) suffix
- [ ] View template assigned if selected (not <None>)
- [ ] Template = <None> → no template assigned, view opens clean
- [ ] Cancel on confirmation dialog → no views created
- [ ] After generation: post-dialog offers to save preset

### Edge cases
- [ ] Model with 1 level only
- [ ] Discipline prefix and suffix both empty → view name = level name
- [ ] FloorPlan family not in model — tool reports error, does not crash
- [ ] Non-workshared model — no workset-related errors
