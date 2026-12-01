# TEST_CASES — Tread Numbers

## Theme — Field Atlas Blue (pending test, 14.11.2026)

Prerequisite: full Revit restart needed (lib/ changed).

- [ ] Light: confirm blue logo, title, section headings, inputs and Place/Cancel buttons fit at the existing window size.
- [ ] Dark: confirm white logo and readable editable font combo, numbering, placement options, circle controls and footer hint.
- [ ] Main controls: change font/size, start/digits, orientation, display rule/N, offset, circle radius/line style and grouping; verify tab navigation and Cancel/Place.
- [ ] Annotation colour: pick black and a custom colour in each theme; the swatch must match the chosen output colour, and switching UI palettes must not alter the annotation settings.

## Approved audit fixes (pending test, 14.11.2026)

- [ ] TN-a: Help explains that a re-run adds numbers; delete the previous detail group before placing again and verify only the new group remains.
- [ ] TN-b: N is disabled on opening and for All/Both ends, enabled only for Every Nth, and its typed value survives switching rules.
- [ ] TN-1 (Section view upper run base elevation):
  - Setup: Stair with multiple runs (e.g. switchback or multi-landing stair) where an upper run has `run.BaseElevation` > 0 relative to the stairs base.
  - Steps: Open a section view cutting the stair, run Tread Numbers, and place numbers.
  - Verify: Numbers on the upper run sit at the correct physical elevation matching the treads in section, rather than being placed 5+ ft too low on the stair's base level.
  - Reproduction of old bug: Old section Z calculation used `(i + 1) * riser_h` without adding `run.BaseElevation`, so upper runs projected relative to the stairs base instead of their run base.
- [ ] TN-2 (Independent riser counting per run):
  - Setup: Multi-run stair where the first run has an error or is unresolvable.
  - Steps: Run Tread Numbers on the stair.
  - Verify: Even if run 1 fails, run 2 starts at its correct continuous number (e.g. if run 1 has 10 risers, run 2 starts at 11, not 1).
  - Reproduction of old bug: Previously, when a run threw during `_placement_points`, the loop continued without advancing `counter += full_count`, shifting subsequent run numbers.
- [ ] TN-3 (Clean rollback on progress cancellation):
  - Setup: Select stairs with multiple runs / high riser count.
  - Steps: Start placing tread numbers and click "Cancel" on the progress bar mid-placement.
  - Verify: The transaction rolls back cleanly, no partial text notes or circles remain in the view, no detail group is created, and the tool reports cancelled rather than "Done."
  - Reproduction of old bug: Previously, progress cancellation merely broke out of `iter_with_progress`, continuing into centring, grouping, and commit, leaving partial annotations and reporting "Done."
- [ ] TN-4 (SubTransaction atomicity for each annotation):
  - Setup: Run Tread Numbers with circle arcs enabled, where one note or circle curve fails (e.g. invalid line style or boundary collision).
  - Steps: Place tread numbers.
  - Verify: Each annotation (text note + 2 circle arcs) is isolated in a SubTransaction. A failure rolls back both note and arcs for that riser with no partial semicircles left behind. Failed annotations are counted and listed in the output report.
  - Reproduction of old bug: Previously, if the second circle arc failed, the text note and first semicircle were already added and remained in the document.
