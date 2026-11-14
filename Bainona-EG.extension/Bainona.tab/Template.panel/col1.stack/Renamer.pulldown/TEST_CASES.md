# TEST_CASES — Shared Renamer

## Theme — Field Atlas Blue (pending test, 14.11.2026)

Prerequisite: full Revit restart needed (lib/ changed).

- [ ] Light: open a renamer using bec_rename_ui.xaml; confirm the blue logo and readable Setup, Review and Results screens where reachable.
- [ ] Dark: confirm the white logo on all three headers and themed runtime review-grid rows, category tabs, warning/error/info banners and result log.
- [ ] Main controls: edit prefix/find/replace/suffix and case sensitivity, scan, select/deselect review rows, go Back and confirm Run is enabled only for a selection; Cancel/Close must behave as before.
- [ ] Shared parameters/navigation: exercise existing-file and reconstruct modes, browse/save paths, long names, scrolling and keyboard focus; verify banner contrast and header drag/minimize/close.

## Approved audit fixes (pending test, 14.11.2026)

- [ ] RN-a: Deselect the last row manually: Run disables; tick one row: Run enables; invoking Run with no ticks leaves the window open.
- [ ] RN-b: With case sensitivity off, Find a literal name and replace it with backslashes, backreferences or a trailing backslash: preview stays responsive and preserves the replacement literally.
- [ ] RN-c: Setup goes to Review, Back returns to Setup, and Run closes the window before results appear; no unused results panel is shown.
- [ ] RN-d: Scan text, dimension and filled-region types, including one unreadable name: the remaining types in that class still appear.
- [ ] RN-e: Context shows sheet number, family name, room number, parent category or annotation style class for the matching renamer, is read-only, and is blank elsewhere.
- [ ] RN-f: Existing-file mode promises editing and a .bak; reconstruction mode describes the new file without a .bak; force each file phase to fail and verify the final error count includes the failure.
- [ ] RN-g: On a non-workshared document, Worksets Scan shows Worksets need a workshared project instead of Found 0.
