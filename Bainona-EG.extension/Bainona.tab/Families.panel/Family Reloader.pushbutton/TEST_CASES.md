# TEST_CASES — Family Reloader

Tool version under test: 1.0.1.0

## v1.3 baseline

### Window and selection
- [ ] Window opens with two empty lists: "1. Family Files (.rfa)" and "2. Projects (.rvt)"
- [ ] "Add Families" opens a multi-select file dialog; picked .rfa files appear in the left ListBox
- [ ] "Add Files" opens a multi-select file dialog; picked .rvt files appear in the right ListBox
- [ ] "Add Open" appends every currently-open, non-family, non-linked Revit document to the right ListBox, prefixed "[Open]"
- [ ] Re-clicking "Add Families" / "Add Files" / "Add Open" does not create duplicate entries
- [ ] "Clear" (left) empties the family list; "Clear" (right) empties the project list
- [ ] "Reload Families" with 0 families selected shows a warning message box and does not close the window
- [ ] "Reload Families" with 0 projects selected shows a warning message box and does not close the window
- [ ] "Cancel" closes the window with no families reloaded (script.py sees `result_params is None` and exits)

### Reload — file-based project
- [ ] Reload selected families into one or more picked .rvt files
- [ ] Output panel shows a per-family [OK]/[ADDED]/[SKIP]/[ERROR] line and a final per-project summary
- [ ] Family that was already up to date -> [SKIP], no error
- [ ] Family not previously in the project -> [ADDED]
- [ ] Project file is read-only on disk -> [SKIP] read-only, logged, other projects still process
- [ ] Project file is already open as a Revit Link in another open document -> [SKIP] linked, `doc.Close()` is NOT called
- [ ] .rvt fails to open (corrupt path, bad file) -> [ERROR] logged, other projects still process

### Reload — already-open project
- [ ] "Add Open" project reloads in place (no open/close overhead) and stays open afterward
- [ ] Save/Sync still runs for an open project exactly as for a file-based one

### Reload — workshared model (file-based or open)
- [ ] Family checked out by another user -> [LOCKED] with owner name, that family skipped, others still reload
- [ ] Family not checked out -> reloads cleanly
- [ ] After reload: Sync to Central runs automatically (not a plain Save)

### Post-reload save
- [ ] Non-workshared model -> plain Save triggered automatically
- [ ] Workshared + not detached -> Sync to Central triggered
- [ ] Workshared + detached -> plain Save (not sync attempt)
- [ ] Save/Sync failure -> logged as project error, tool moves on to the next project

### Overwrite behaviour (v1.3 fix)
- [ ] Reload a family that already has placed instances in the project (familyInUse=True) ->
      parameter values from the new .rfa actually take effect (verifies the
      `OverwriteFamily.OnFamilyFound` out-parameter fix; previously the
      out-parameter was set on a local variable instead of `.Value` and never
      reached Revit)

### Progress / cancel
- [ ] Progress bar appears and advances per-project while processing runs
- [ ] Clicking Cancel on the progress bar stops before starting the next project;
      already-processed projects are not rolled back

### Edge cases
- [ ] Mixed selection: some families/projects reload OK, some fail -> summary table shows both counts
- [ ] Multiple families reloaded into the same project in one run -> report lists a line per family

## Theme — Field Atlas Blue (pending test, 14.11.2026)

1. Open the tool in Light (default). Header shows the Bainona logo and the title. Buttons are chamfered.
   Expected: grid rows, hover and selection are readable.
2. Dev panel → Theme → Dark, then reopen the tool.
   Expected: same layout as Light. No white boxes, dropdowns or scrollbars.
3. In both themes, open every dropdown and pick a value.
   Expected: the list opens readable and the selected value sticks.
4. In both themes, run the main action: Reload the selected families into one test project.
   Expected: it does exactly what it did before the theme change. The theme must not change behaviour.

## Safe audit fixes (pending test, 14.11.2026)

- [ ] FR-a: Exercise LoadFamily results (False, Family), (True, Family), and a plain bool; declined loads show SKIP, successful existing/new loads show OK/ADDED.
