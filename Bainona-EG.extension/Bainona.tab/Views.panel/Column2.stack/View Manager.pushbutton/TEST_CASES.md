# TEST_CASES — View Manager
Tool version under test: 1.1.1.0
Current version 1.1.1.0 (v1.4 = old label).

Run these manually before every version bump. Tick each as verified.
Add new rows when a user reports a bug (before fixing it).

## v1.4 baseline

### Window launch
- [ ] Window opens without Python errors in output panel
- [ ] All views load in the main grid (correct row count vs. Project Browser)

### Filtering / search
- [ ] Filter by view type (Plan, Section, Elevation, 3D, Sheet, Legend)
- [ ] Search by name — partial match works
- [ ] Clear filter restores all rows

### Editing — single row
- [ ] Change Detail Level (Coarse/Medium/Fine) — value committed, undo available
- [ ] Change Discipline — value committed
- [ ] Change Scale — value committed
- [ ] Change View Template (assign + clear to None)
- [ ] Toggle Crop View on/off
- [ ] Toggle Crop Region Visible on/off
- [ ] Toggle Section Box (3D views only)

### Editing — multi-row (bulk edit)
- [x] NOT IMPLEMENTED — selecting multiple rows and editing one cell only
      updates that single row; there is no propagate-to-selected-rows logic
      in `UIe_views_cell_edit_ending` (unlike Views From Levels' discipline
      grid). Each row must be edited individually, or use Export/Import CSV
      for bulk changes.
- [ ] Select rows of mixed types (e.g. a Floor Plan + a Schedule), edit a
      property applicable to both — only rows where the property is
      supported are actually changed on Apply; unsupported rows log a
      [WARN] with the failing property and reason; other supported writes continue (Q-i).

### Apply Changes
- [ ] Apply Changes commits all pending edits in one transaction
- [ ] Undo (Ctrl+Z in Revit) reverts ALL changes from that apply, not just one
- [ ] After Apply / Reload, the grid still respects the active type-filter pill + search (filter is re-applied, not silently dropped)

### Edge cases
- [ ] 0 views in model (empty project) — window opens, grid empty, no crash
- [ ] View with no template — shows `<None>` without error
- [ ] Model with 200+ views — loads in reasonable time (< 5s)
- [ ] Read-only parameter — graceful skip, not crash
- [ ] Edit only the View Template (or another non-Detail-Level column) on a
      Schedule, Sheet, or Legend row, then Apply — the edit is applied
      (row no longer dirty, value persists after Reload). Before the v1.4
      fix, `write_detail_level`/`write_discipline` threw unhandled for these
      view types and silently discarded the whole row's pending edits.

### Add new scenario when a bug is reported
<!-- Format: - [ ] Scenario that triggered the bug [reported YYYY-MM-DD] -->

### Cancel (added)
- [ ] Make pending edits, then click Cancel -> a discard prompt appears; decline keeps the window open, accept closes without writing staged edits.

## Theme — Field Atlas Blue (pending test, 14.11.2026)
- [ ] Open in Light (default): header shows the Bainona logo and title in the header bar; buttons are chamfered (cut top-left and bottom-right corners).
- [ ] Grid, rows, hover and selection are all readable in Light; no dark-on-dark or white-on-white text.
- [ ] Staged / edited cells tint light blue (BrandAccentSoft), not gold.
- [ ] Dev panel → Theme → Dark, then reopen the tool: same layout, logo and title visible; no white boxes, dropdowns or scrollbars.
- [ ] In Dark, open every ComboBox/dropdown: list opens, the item selects, and the value shows in the control.
- [ ] In Dark, every button still does what it did in Light (no change of behaviour, only colour).

## Safe audit fixes (pending test, 14.11.2026)

- [ ] VM-a: Load a Hidden Line view; the label reads Hidden Line and Apply keeps HLR. Unmapped styles display blank and are not overwritten; available realistic/textures styles round-trip.
- [ ] VM-b: Load a Plumbing view; Plumbing remains selected on Apply. Unknown disciplines, unreadable scales and blank property choices cause no replacement writes; clearing Title on Sheet still writes the intended blank.
- [ ] VM-c: Export and re-import an unchanged CSV; ElementId is present and no new dirty row appears.
- [ ] VM-c: Import matching IDs with renamed labels, then an older CSV without IDs; IDs match first, unique name/type pairs match next, and ambiguous or unmatched rows log SKIP.
- [ ] VM-c: Import invalid booleans, templates, scope boxes, styles, detail levels, disciplines and scales; each bad cell logs its row/column/value and is not staged.
- [ ] VM-c: Import a quoted title containing literal quote characters; its quotes are preserved in the staged value.
- [ ] VM-d: With pending edits, invoke Rename, Cancel, header close and Alt+F4; declining the discard prompt preserves the grid and edits.
- [ ] VM-e: Search for names containing [, * and %; each symbol is matched literally with no filter error.
- [ ] Q-b: The tooltip and How-To describe a marker dot without gold wording.
- [ ] Q-i/VM-f: Force a supported property setter to throw; the row logs WARN with the property and reason, counts as a warning, and later supported fields still apply.

## Safety wave 1 (pending test, 14.11.2026)

### VM-1 - write only cells changed from their loaded values

1. Open View Manager on a floor plan with editable scale, detail level and crop settings. Record the loaded values.
2. Change only Title on Sheet and Apply. In a scratch writer harness record setter calls: only Title on Sheet may be written. Previously every column in the dirty row was written, even those never edited.
3. Export CSV, change only TitleOnSheet for that ElementId, import it and Apply. Expect the same single-cell write; unchanged CSV columns must not be written.
4. Edit Scale and then restore its original displayed value before Apply. Expect no Scale setter call, even though the row was marked dirty. Clear a nonblank Title on Sheet and Apply: the deliberate blank must still be written.
5. Apply, Reload, then edit again: comparisons must use the newly loaded snapshot. In a harness mutate an untouched live property after loading: applying another cell must not restore that live property to its old grid value.

### VM-2 - assign the template before other edited properties

1. Prepare a floor-plan template that leaves Scale uncontrolled and carries a default scale different from the view's loaded scale.
2. In the same row change View Template and Scale to a third value, then Apply; repeat through CSV staging.
3. Expect the template to be assigned before the Scale setter and the edited scale to remain. Check setter order in the scratch harness. Previously Scale was written first and template assignment could replace it.
4. Change only View Template and Apply: untouched grid fields must not be written back after the template is applied.

### VM-3 - invalid templates must not discard other cell edits

1. Create a floor-plan template named Plan Only and find a section view for which IsValidViewTemplate(PlanOnly_id) is False.
2. On that section row select Plan Only and change Title on Sheet; Apply. Repeat with a CSV staging both values.
3. Expect a warning that template Plan Only does not fit this view type, the original template preserved, and Title on Sheet updated. Previously the template setter could throw outside the per-property handling and abandon the row's later edits.
4. In the writer harness make IsValidViewTemplate throw, then make ViewTemplateId assignment throw; each must return a View Template reason while subsequent changed cells still apply. Removing a template through <None> and assigning a valid template must continue to work.
