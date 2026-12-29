# TEST_CASES: Family Purge

Tool version: 1.1.0.0, tested 28-29.12.2026 on copies in Revit 2024 and 2025. Use this list again after a change, on copies of models.
Not tested yet: this version from the ribbon button, a second real user, Shift-click with a real mouse.

### Ticking (both grids)
- [ ] One click on a tick box ticks it, the next click unticks it, and the button number follows
- [ ] Shift-click on a second tick box ticks everything between; locked rows stay unticked
- [ ] Untick one, Shift-click another: everything between is unticked
- [ ] Highlight rows with Shift or Ctrl, click one of their tick boxes: all highlighted rows follow
- [ ] Space ticks and unticks the highlighted rows, several times in a row
- [ ] The same after sorting, filtering and scrolling

### Scan
- [ ] Sizes match a manual Save As of three families
- [ ] Stop keeps what was measured; the rest say "Not measured"
- [ ] A second scan is much faster and gives the same sizes
- [ ] Structural model: rebar shapes say "Rebar shape: size only", cannot be ticked, and are not counted as
      cleanable or unused. The same for a rebar shape `.rfa` file, and the scan does not hang on it

- [ ] A closed model whose links are missing, and a family with odd constraints: no warning window opens

### Clean inside, open model
- [ ] Placements, type values, tags and dimensions unchanged; Undo brings the family back
- [ ] A family with a Family Type parameter keeps all its choices
- [ ] The model is not saved by the tool
- [ ] Revit warnings raised meanwhile are listed in the output, and still show in Review Warnings

### Delete unused
- [ ] An unused family in an open model is deleted; Undo brings it back
- [ ] Only unused families go; refused while a workset is closed
- [ ] Refused in a local that is behind central, until Reload Latest

### Closed files
- [ ] `.rvt` and `.rfa`: the backup exists, the file is smaller and opens cleanly
- [ ] Test central: synced, nothing left borrowed
- [ ] A central in which you hold elements is skipped with that reason, also when you borrow them in a second
      Revit while the tool runs; they stay borrowed
- [ ] A family borrowed by someone else and a file from an older Revit are skipped with a reason

### Relinquish All Mine (its file checks moved to a shared module)
- [ ] File statuses are the same as before
