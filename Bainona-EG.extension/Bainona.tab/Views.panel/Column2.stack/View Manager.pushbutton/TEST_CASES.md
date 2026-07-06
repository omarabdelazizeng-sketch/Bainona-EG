# TEST_CASES — View Manager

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
      [WARN] and are skipped (v1.4 fix — see write_detail_level/write_discipline)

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
