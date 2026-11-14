# TEST_CASES — Views From Levels
Tool version under test: 1.0.2.0
Old label v1.2 = 1.0.2.0.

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
- [ ] Load with unknown template names -> warns without crashing (no template will be applied)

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
- [ ] FloorPlan family not in model -> warns and excludes those tasks from the count, without crashing
- [ ] Non-workshared model — no workset-related errors

## Theme — Field Atlas Blue (pending test, 14.11.2026)
- [ ] Open in Light (default): header shows the Bainona logo and title in the header bar; buttons are chamfered (cut top-left and bottom-right corners).
- [ ] Grid, rows, hover and selection are all readable in Light; no dark-on-dark or white-on-white text.
- [ ] Staged / edited cells tint light blue (BrandAccentSoft), not gold.
- [ ] Dev panel → Theme → Dark, then reopen the tool: same layout, logo and title visible; no white boxes, dropdowns or scrollbars.
- [ ] In Dark, open every ComboBox/dropdown: list opens, the item selects, and the value shows in the control.
- [ ] In Dark, every button still does what it did in Light (no change of behaviour, only colour).

## Safe audit fixes (pending test, 14.11.2026)

- [ ] VFL-a: Load a JSON object, a list containing a non-object, or a row with invalid field types; an error appears and existing discipline rows remain.
- [ ] VFL-b: Load a preset naming missing templates and plan types; load and Generate confirmation warn, and status count equals the valid task count.
- [ ] VFL-b: Simulate a status update failure; its traceback is logged instead of disappearing.
- [ ] Q-h: Switch the open window theme; level checkbox text follows TextPrimary and stays readable.
