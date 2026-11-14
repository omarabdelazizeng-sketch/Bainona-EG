# Sheet Manager — Manual Test Cases
Tool version under test: 1.2.0.0

Run after deploying to `main`. v4.0 touches `lib/bec_sheet_csv.py`, so a
**full Revit restart** is required (pyRevit Reload is NOT enough).

## Editable grid (v4.0)
- [ ] Double-click a Sheet Number cell, change it → cell tints gold; Apply →
      sheet renumbered in Revit.
- [ ] Edit two sheets' numbers to SWAP them (A-101 ↔ A-102) → Apply succeeds
      (two-pass temp renumber, no collision error).
- [ ] Stage a DUPLICATE number on two rows → Apply is blocked in the window
      with the duplicate listed; nothing closes, nothing written.
- [ ] Stage a BLANK number → blocked the same way.
- [ ] Edit a Sheet Name → tinted, applied on Apply.
- [ ] Forbidden characters (`: { } [ ] | ; < > ? \` ~`) typed into number/name
      are stripped on Apply, not crashed on.
- [ ] Clear Edits → all tinted cells revert, status counter goes to 0.

## Parameter columns (v4.0)
- [ ] Columns... → picker lists writable sheet parameters (Drawn By,
      Checked By, project params). Read-only params (e.g. Current Revision)
      are NOT offered.
- [ ] Add "Drawn By", edit a cell → Apply writes the value (check sheet
      properties in Revit).
- [ ] Clearing a text parameter cell blanks the parameter on Apply.
- [ ] Yes/No project parameter accepts yes/no/true/false/1/0.
- [ ] Re-opening Columns... and unticking a column removes it (staged edits in
      that column are discarded).

## CSV round-trip (v4.0)
- [ ] Export CSV → file contains SheetNumber, SheetName + the currently shown
      parameter columns, with STAGED values (edit a cell first to confirm).
- [ ] Edit the file in Excel, Import CSV → values land as tinted STAGED edits,
      matched by Sheet Number; model untouched until Apply.
- [ ] Import with a row whose number doesn't exist → reported as skipped
      ("Sheet Manager never creates sheets"), other rows still stage.
- [ ] Import with an unknown column header → reported as ignored.
- [ ] Import auto-adds parameter columns present in the file (if writable).

## Build Number / Build Name (v4.2)
- [ ] Tick 3 sheets → Build Number... → pattern `A-{#}`, start 101, pad 3 →
      preview shows `A-101, A-102, A-103`; Stage on ticked → cells tint gold;
      Apply → numbers written.
- [ ] Pattern `{Drawn By}-{#}` → parameter value substituted per sheet
      (empty when the parameter is blank).
- [ ] Pattern `{Name}` in Build Number (no counter) on 2 sheets with the same
      name → blocked with "duplicate numbers" message.
- [ ] Build Name with pattern `{Number} - {Name}` → names staged accordingly.
- [ ] Unknown token `{Nope}` resolves to empty string, no crash.
- [ ] Counter fields rejecting non-numbers show the hint in the preview box.
- [ ] Cancel stages nothing.

## Duplicate... (v4.1)
- [ ] Tick 2 sheets → Duplicate... → 2 copies each → 4 new sheets, numbers
      are source + `*` (de-duplicated), names identical.
- [ ] "Duplicate views" ticked → each plan/section on the source is duplicated
      WITH detailing and the copy sits at the same position on the new sheet.
- [ ] "Duplicate views" unticked → copies are empty (title block only).
- [ ] "Keep legends" → the SAME legend appears on the copy at the same spot.
- [ ] "Keep schedules" → the SAME schedule re-placed; the title block's
      revision schedule is NOT duplicated.
- [ ] "Copy revisions" → additional-revision set matches the source.
- [ ] "Copy title block parameter values" → Drawn By / dates etc. carried over.
- [ ] Duplicate with staged (tinted) edits pending → blocked with a message
      telling you to Apply first.
- [ ] Copies count outside 1-50 → blocked in the dialog.

## Placeholders tab (v4.3)
- [ ] Existing placeholder sheets are listed with number / name.
- [ ] New Placeholder → row appears "to create" (tinted); Apply → placeholder
      exists in the Project Browser.
- [ ] Edit a placeholder's number/name → tinted "edited"; Apply → written.
- [ ] Delete Ticked → rows leave the grid (staged); Apply → deleted from the
      model. Clear Edits BEFORE Apply restores them.
- [ ] Duplicate number staged across a SHEET and a PLACEHOLDER → Apply blocked
      in-window (shared namespace).
- [ ] Convert Ticked... with a title block + no template → real sheets with
      the same number / name / parameter values; placeholders gone.
- [ ] Convert with a template + "Populate views" → duplicated views placed at
      the template's positions; legends/schedules follow their checkboxes.
- [ ] Convert with title block "— none —" → real sheet without a title block.
- [ ] Convert while staged edits pend → blocked with a message.
- [ ] Apply order sanity: delete placeholder P-100 and renumber a sheet to
      P-100 in the same Apply → succeeds (deletes run first).

## Remembered columns (v4.4)
- [ ] Columns... → add "Drawn By" / "Checked By" → close the window → reopen
      Sheet Manager → both columns are restored with values populated.
- [ ] Delete (or corrupt) `%APPDATA%\Bainona\sheet_manager_columns.json` →
      window opens with no parameter columns and no crash.
- [ ] Open in a project missing one of the saved parameter names → that
      column is silently skipped, the rest still restore.
- [ ] Changing the Columns... set (or importing a CSV that auto-adds a
      column) updates the JSON file — check the file's contents after each.

## Title blocks + revisions (regression, unchanged behaviour)
- [ ] Per-row Target Title Block swap still works; highlight-and-cascade still
      changes all highlighted rows.
- [ ] Sheet with no title block gets one placed at origin.
- [ ] Tick sheets → Add to ticked / Remove from ticked still updates the
      additional-revision set.

## General
- [ ] Cell edits, title blocks, and revisions commit in separate transactions;
      per-sheet errors reported, run continues.
- [ ] Cancel (✕) writes nothing.

## Empty state (added)
- [ ] Model with no sheets: "[SKIP] No sheets found." output and a dialog "No sheets found in this document."; no window opens, no crash.

## Theme — Field Atlas Blue (pending test, 14.11.2026)
- [ ] Open in Light (default): header shows the Bainona logo and title in the header bar; buttons are chamfered (cut top-left and bottom-right corners).
- [ ] Grid, rows, hover and selection are all readable in Light; no dark-on-dark or white-on-white text.
- [ ] Staged / edited cells tint light blue (BrandAccentSoft), not gold.
- [ ] Dev panel → Theme → Dark, then reopen the tool: same layout, logo and title visible; no white boxes, dropdowns or scrollbars.
- [ ] In Dark, open every ComboBox/dropdown: list opens, the item selects, and the value shows in the control.
- [ ] In Dark, every button still does what it did in Light (no change of behaviour, only colour).

## Safe audit fixes (pending test, 14.11.2026)

Restart Revit fully before these shared-library checks.

- [ ] SM-a: Blank an existing placeholder number, enter only forbidden characters, or stage A:101 beside A101; Apply stays open and names the affected rows. A truly blank new placeholder still uses the Revit default.
- [ ] SM-b: Import the same SheetNumber twice; the first row is staged, the sheet is counted once, and the duplicate number is reported.
- [ ] SM-c: Remove an additional revision that also has a cloud on the sheet; the output warns that the revision remains through clouds.
- [ ] SM-d: Enter a double-parameter value that SetValueString rejects; the output reports the value and parameter, and no raw-number fallback is written.
- [ ] CSV-a: Import a semicolon CSV with SheetNumber;SheetName;Drawn By; columns and values stage correctly.
- [ ] CSV-b: Import Arabic text saved in the Windows ANSI code page; the staged text is readable and survives Apply.
- [ ] Q-a/Q-b: Launch without the Imports -- OK line; the tooltip describes tinted cells without gold wording.
- [ ] Q-c: Simulate a Columns picker exception; a traceback appears in the output and the column set stays unchanged.
- [ ] Q-d: Make viewport placement fail after duplicating a view during Duplicate or Convert; the error is reported and that duplicate view is deleted.
- [ ] Q-d: Make schedule collection or revision-status reading fail during a copy; the report includes the failure.

## Safety wave 1 (pending test, 14.11.2026)

Restart Revit fully for the changed shared sheet engine. Use a disposable model.

### SM-1 - legal temporary numbers and atomic final renumbering

1. Create sheets A101 and A102. In Sheet Manager swap their numbers and stage a name/parameter edit on one row; Apply.
2. Expect the complete swap and staged edits to commit. The old ~BEC0~ temporary number contains a forbidden character, so parking failed and a swap could fail or partly apply.
3. In a scratch harness pin the timestamp to 123456; create an existing real sheet and placeholder using BECTMP-123456-0 and BECTMP-123456-0-. Repeat the swap. Expect unused legal temporary numbers (also distinct from staged final numbers), and no BECTMP number left after Apply.
4. In that harness force one final SheetNumber assignment to throw only after all temporary assignments succeed. Apply the two-row swap plus the name/parameter edit. Expect both original numbers and all original cell values restored, zero committed edit counts, the failing original row identified, and the message No sheet numbers were changed. Previously a successful final row and another row's temporary number could be committed together.
5. During pass 2 verify that the progress bar offers no cancellation and visits every staged row. Force a temporary assignment failure separately: the entire cell-edit transaction must also roll back.

### SM-2 - a failed conversion must restore its placeholder

1. Create placeholders P101 and P102 with names and writable text parameters; record their ElementIds and values.
2. In a scratch Revit driver call _do_convert([P101_id], {'titleblock_id': 2147483646}) using an unused, invalid title-block id. This reaches ViewSheet.Create after deleting P101 and then throws. Previously the outer transaction could commit the deletion alone.
3. Expect P101 still to exist with the same ElementId, number, name and parameters, no replacement real sheet, and a failed conversion count.
4. In the scratch harness make the first ViewSheet.Create throw after deletion and allow the second to succeed in one _do_convert([P101_id, P102_id], valid_options) call. Expect P101 restored, P102 converted, correct counts, and taken_numbers still reserving P101. Repeat with the first SubTransaction Commit returning RolledBack: it must also restore P101 and allow the next row.
5. Run a normal successful conversion and undo the outer transaction; the original placeholders must return. Optional per-cell/content warnings retain their existing reporting behavior.

### SM-3 - duplicate numbers must include placeholders

1. Create a real sheet A101 and a placeholder A101*.
2. Tick A101 in Sheet Manager, choose Duplicate, one copy, and apply.
3. Expect a real copy numbered A101**. Previously the real-sheet-only taken set chose A101*, the setter collided with the placeholder, and the copy could keep a generated number with an error.
