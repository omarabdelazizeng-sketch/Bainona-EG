# TEST_CASES — View Manager
Tool version under test: 1.1.1.0
Current version 1.1.1.0 (v1.4 = old label).

## Template and range tabs — pending test, 21.11.2026

Offline verification does not establish Revit acceptance. Use a disposable copy
of a project containing floor, reflected ceiling, structural and section
templates, two levels, model/annotation overrides, overlapping filters, and a
loaded Revit link. Restart Revit fully because a shared library was added.
Do not save or sync the test copy back to the production model.

### VT-1 — View Templates

- [ ] Open all four tabs in Light and Dark; inspect dropdowns, disabled controls,
      one-click ticks, blue staged rows, and red validation borders/tooltips.
- [ ] Compare every template's name, type, discipline, scale and detail level to
      Revit. Check the usage count against all views using its ViewTemplateId,
      including views omitted from the original Views grid.
- [ ] Change name, scale, detail and discipline inline. Unsupported properties
      cannot enter edit mode. Cancel and decline the discard prompt: edits remain.
      Accept: no model change. Reopen, repeat, Apply Templates, and verify values.
- [ ] Try blank/duplicate names, prohibited punctuation, Arabic names and leading
      zeros. Invalid names/scales are red and block template Apply. Reverting a
      cell to its loaded value clears its staged state.
- [ ] Tick templates and Duplicate twice: names end in ` (copy)` and a unique
      numeric suffix; no Revit element exists until Apply. Check all copied
      template settings and the new zero usage count after Apply.
- [ ] Stage a duplicate and deletion of its source in the same batch. The copy
      survives; deleting a staged duplicate before Apply creates nothing.
- [ ] Stage deletion of an unused template; confirm inline, then Cancel the main
      window: nothing is deleted. Repeat and Apply: only the intended template is
      deleted. Undo once restores the whole template batch.
- [ ] Delete a used template: unchecked `also remove from N views` blocks staging.
      Tick it, stage and Apply: exactly those N views have template `<None>` and
      the template is removed. Undo once restores the template and assignments.
- [ ] In a workshared test, a template or associated view owned by another user
      causes a reported failure and rolls back the entire template Apply.
- [ ] Rename… ticked rows using find/replace/prefix/suffix, including Arabic and
      literal punctuation. Review the staged names; test a two-template name swap.
- [ ] Combine search (including `[`, `*`, `%`), type, discipline, Has associated
      views and Hide Unchecked. Unticking while Hide Unchecked is active removes
      the row; Tick none works without collection-modified exceptions.

### VT-2 — Template Transfer

- [ ] Select a floor-plan source. The source itself and other view types are
      disabled targets with an explanatory tooltip. Tick two compatible targets.
- [ ] Copy only category overrides: model/annotation overrides, subcategories,
      per-category hiding and model/annotation master visibility match the
      source. Unticked settings remain unchanged.
- [ ] Source filters A/B, target B/C: Add only missing adds A with source
      overrides/visibility/enabled state, preserving target B/C. Add and overwrite
      also overwrites B. Replace all removes B/C then adds source A/B, preserving
      the source filter priority order. Repeat with an empty source filter list.
- [ ] Check per-target previews before Apply, including counts for category/link
      writes, filter add/remove/settings counts, actual range references/offsets,
      and before/after scalar values. Choosing no copy settings blocks Apply.
- [ ] On Revit 2022/2023, linked-model display is disabled with a version tooltip.
      On 2024, custom source display disables it with the specific limitation.
      On 2025+, test By Host, By Linked View, custom settings, type overrides and
      instance overrides. Source inheritance clears explicit target overrides.
- [ ] Copy plan range, detail level, scale and visual style individually and in
      combination. Compare results to native Revit; non-plan range is disabled.
- [ ] Cause one target to fail (ownership/unsupported setting): its transaction
      rolls back; the other targets commit and each target has a truthful output
      report. One Undo reverses every successful target in the batch.

### VT-3 — View Range

- [ ] Compare plan views AND plan templates to native View Range. Verify Top,
      Cut, Bottom and Depth level IDs and offsets, including Current, Level
      above/below, Unlimited, and levels using shared elevation display.
- [ ] Template-controlled view range reads `controlled by <template>` next to its
      identity and is read-only. A template that excludes View Range leaves the
      view editable. Templates themselves remain editable.
- [ ] Tick rows, choose each of the eight batch columns, and Stage for ticked.
      Only ticked editable rows change. Apply writes all valid staged rows,
      including edits made inline without a tick.
- [ ] Enter mm, explicit `m`/`ft` suffixes, project units, decimal comma under a
      matching locale, negative values and invalid text. Change the units selector
      with no staged changes. With staged edits it refuses the change.
- [ ] Cut above Top, Bottom above Cut and (downward plan) Depth above Bottom turn
      red BEFORE Apply. A valid row alongside them still applies; invalid rows
      remain staged after the window reopens and are never written.
- [ ] For reflected ceilings and upward structural plans, depth must be at/above
      Top instead. Check both structural view directions in the native dialog.
- [ ] Template Current-only ranges validate against a relative zero datum.
      Templates mixing unresolved adjacent levels with no associated level are
      reported red; choose explicit levels to resolve them before Apply.
- [ ] Edit one offset and verify other offsets retain their original internal
      precision despite display rounding. Output shows actual level IDs and mm
      offsets read back after Commit; mismatch is reported unresolved.
- [ ] One failed range transaction does not stop later views. One Undo reverses
      successful range changes; inspect the output for every target.

### Modal workflow and existing Views regression

- [ ] Stage independent edits in Views, Templates and Range. Apply one tab: its
      model writes happen after the modal closes; reopening preserves staged edits
      in other tabs and refreshes untouched values from the model.
- [ ] Preserve the Views type-filter pill/search, edited cells and CSV behavior
      across Apply. Rename still uses the existing dialog and discard prompt.
- [ ] Apply only Title on Sheet: the original Views writer sets only that cell.
      A changed template is still assigned before other changed properties.
- [ ] Reload all tabs warns before discarding staging; Cancel, Esc, header close
      and Alt+F4 offer the discard prompt. Enter applies the active tab.
- [ ] A native transaction returning Pending is reported UNRESOLVED and stops
      the dispatcher; no further target is attempted and no success is invented.

API inventory and version boundaries: [API_MEMBERS.md](API_MEMBERS.md).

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
