# Sheet Manager — Manual Test Cases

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
