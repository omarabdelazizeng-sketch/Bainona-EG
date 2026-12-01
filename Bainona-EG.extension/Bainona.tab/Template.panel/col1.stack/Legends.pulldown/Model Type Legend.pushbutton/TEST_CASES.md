# TEST_CASES — Model Type Legend

## Theme — Field Atlas Blue (pending test, 14.11.2026)

Prerequisite: full Revit restart needed (lib/ changed).

- [ ] Light: confirm blue logo, left-aligned title and readable category, appearance and layout sections at the existing window size.
- [ ] Dark: confirm white logo and readable category checks, spacing/text-style dropdowns, layout inputs and action buttons.
- [ ] Main controls: select walls/floors/ceilings/roofs, spacing/text style, bold labels, build-up, used-only and columns/gaps; verify Generate validation.
- [ ] Navigation: tab through controls and scroll to the final layout fields; confirm drag/minimize/close and Cancel work as before.

## Approved audit fixes (pending test, 14.11.2026)

- [ ] LG-b: The option reads Bold labels; toggle it and confirm it still controls every label.
- [ ] MT-1 (Unit formatting with spec id):
  - Setup: Project in metric units (millimetres). Select wall/floor types with compound build-up layers (e.g. 250 mm structure layer).
  - Steps: Run Model Type Legend with build-up included.
  - Verify: Thicknesses display formatted in project units (e.g. "250 mm" or "250"), never as raw unlabeled decimal feet ("0.820").
  - Reproduction of old bug: Old `_spec_or_unit` passed unit identifier (`UnitTypeId`) where `UnitFormatUtils.Format` expected spec identifier (`SpecTypeId.Length`), causing format failure and falling back to raw feet.
- [ ] MT-2 (Associated level resolution):
  - Setup: Open an unassociated Floor Plan view (where `view.GenLevel` is None).
  - Steps: Run Model Type Legend.
  - Verify: Tool prints a clear skip message and stops without creating sample walls or falling back to the project's lowest level.
  - Reproduction of old bug: Previously, when level lookup failed, the lowest level in the project was silently substituted.
- [ ] MT-3 (Per-row SubTransaction isolation):
  - Setup: Include multiple model types where one type has an invalid geometry or fails during label creation.
  - Steps: Run Model Type Legend.
  - Verify: The failed row is rolled back cleanly via SubTransaction with no leftover orphan copied components or walls; other rows complete successfully. If regeneration fails, outer transaction rolls back completely.
  - Reproduction of old bug: Previously, a failure after copying the seed component left the copied element in the view while reporting the row as skipped.
- [ ] MT-4 (Missing bounding box rejection):
  - Setup: Legend component whose bounding box resolves to None.
  - Steps: Run Model Type Legend.
  - Verify: The row raises ValueError, is rolled back via SubTransaction, and is reported skipped with a reason, rather than treating the target coordinate as a relative translation offset.
  - Reproduction of old bug: Missing bounding box previously set `delta = target`, treating an absolute point as a relative move delta and displacing the seed away from the origin.
