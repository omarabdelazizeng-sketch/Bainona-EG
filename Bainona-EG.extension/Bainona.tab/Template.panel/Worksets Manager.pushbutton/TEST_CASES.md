# Worksets Manager — Manual Test Cases (v0.9)

Run after deploying to `main`, on a **local copy of a workshared test model**.
v0.9 touches no `lib/` module, so a pyRevit **Reload** is enough. A second user
(or a second local copy) is needed for the ownership cases.

The pure logic (list parsing, validation, changeset, temp names) is covered
offline by `python dev-scripts/test_worksets_manager.py`. These cases cover what
only Revit can show.

## Load (phase 1)
- [ ] Output panel prints `Worksets Manager v0.9` and the script path.
- [ ] Grid lists every user workset, sorted by name, with Visible in all views,
      Elements, Owner. Active workset says so in Note.
- [ ] A **closed** workset shows `— (closed)` in Elements, never `0`.
- [ ] Worksets you own show Owner `You`; owned by another user shows their name.
- [ ] Non-workshared model → message, no window. Family document → same.

## Export (phase 1)
- [ ] **xlsx smoke test.** Export → `.xlsx` → opens in Excel. Sheet `Worksets`,
      header bold and frozen, column A formatted as Text, Yes/No in column B.
- [ ] Export `.csv` → opens in Excel with accents intact (UTF-8 BOM).
- [ ] Export `.txt` → one `name<TAB>Yes/No` per line.
- [ ] Export with staged edits → message says staged changes are included.

## Import list / standards check (phase 2)
- [ ] **xlsx smoke test.** Import the exported `.xlsx` → every row `On list`,
      no Missing rows. This proves xlrd reads xlsx under IronPython.
- [ ] Import `.csv` and `.txt` the same way → same result.
- [ ] Import a CSV saved by Excel with `;` separators → reads correctly.
- [ ] **Arabic names.** Save a list with Arabic workset names from Excel as
      plain "CSV (Comma delimited)" (ANSI, code page 1256) → names import
      correctly, with a warning saying which code page was used. Repeat on
      Revit 2025/2026 (.NET 8).
- [ ] Same list saved as "CSV UTF-8" → no warning, names correct.
- [ ] Same list saved as "Unicode Text" (.txt, UTF-16) → names correct.
- [ ] A workset named `#Links` survives export → import as a `.txt` (no
      comment syntax).
- [ ] List with a name not in the model → grey italic **Missing** row; nothing
      staged (status shows 0 staged changes).
- [ ] Model workset not on the list → Standard `Not on list` (red).
- [ ] List says `No` for a visible workset → `On list (visibility differs)`.
- [ ] Excel cell `01` typed as a number → import warning about lost leading
      zeros.
- [ ] Rename a row to a list name → its `Not on list` clears and the matching
      Missing row disappears. Rename it away → the Missing row returns.
- [ ] Missing rows cannot be edited (name or checkbox).
- [ ] Clear List → flags and Missing rows gone.

## Create (phase 2)
- [ ] Tick two Missing rows → Add Missing → they become `New` (gold).
- [ ] Add Missing with none ticked → asks to stage all.
- [ ] Add Workset → `New Workset` row (then `New Workset 2`), name editable.
- [ ] Untick Visible on a New row → Apply → workset created with Visible in
      all views OFF (check Collaborate > Worksets).
- [ ] Apply → preview lists every change → confirm → report `[OK] Created ...`.

## Rename (phase 3)
- [ ] Edit a name in the grid → gold cell, Status `Renamed`.
- [ ] Start editing a name, type, press **Escape** → the old name is back and
      nothing is staged.
- [ ] Edit a name and press **Tab** → edit kept, no error, grid redraws.
- [ ] Find `AR_` Replace `ARC_` on ticked rows → only ticked rows change.
- [ ] Prefix / Suffix / Match case behave like Renamer > Worksets.
- [ ] **Swap** two names (A ↔ B) → Apply succeeds.
- [ ] Rename A → Z **and** Add Workset named A in the same Apply → succeeds.
- [ ] Duplicate staged name (also differing only in case) → both rows red,
      Apply blocked with the list of problems, window stays open.
- [ ] Name with `: { } [ ] | ; < > ? \ \` ~` → red, Apply blocked.
- [ ] Clear Edits on ticked rows → only those revert; New rows removed.

## Apply: one Undo, verification, ownership
- [ ] After a mixed Apply (create + rename + visibility), **one** Undo entry
      `Worksets Manager` reverts all of it. This confirms the TransactionGroup
      assimilates with RenameWorkset / Workset.Create.
- [ ] No `WM_TEMP_` names left after any Apply.
- [ ] A workset you named `WM_TEMP_Archive` yourself does not make an
      unrelated Apply report a failure.
- [ ] Rename a workset owned by user 2 → preview warns it will be skipped →
      report `[SKIP] ... owned by <user>`; the rest applies.
- [ ] Swap A ↔ B where user 2 owns A → Apply stops with "would collide",
      nothing changed, and the message lists what was checked out to you.
- [ ] After Apply, report says which worksets you now own; Synchronize with
      Central releases them.
