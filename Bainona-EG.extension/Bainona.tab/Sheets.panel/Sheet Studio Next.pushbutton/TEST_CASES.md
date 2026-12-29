# Sheet Studio test cases

Use a **copy** of a model. Changes under `lib/` need a full Revit restart.

## Phase 2: Export page, PDF and DWG (1.7.0.0)

Tested by Claude on 29.12.2026 in a fresh Revit 2024, on a copy of Revit's sample project (55 sheets, one named
"Café Kitchen"). The live window was driven by code and Revit really wrote the files. Not clicked through by the owner.

- **Passed from the ribbon button:** X1, X2 (Skip), X3 (one file for all), X4, X5, X7, X8, X9, X10. During X1 the window
  was attacked 17 times (Refresh, Close, document switch): nothing got through.
- **Passed in the same window loaded from the branch, not repeated from the button:** X2 (Keep both), X3 (per group), X6,
  X11, X12, X13 (16 files, same names and sizes as the old button's export function).
- **Changed after the ribbon-button run:** footer messages after a reload, and the hidden name of the combined PDF row.
  Checked again in the live window loaded from the branch (X1 with one combined PDF, X3 one file for all).
- **Found and fixed while testing:** sheet names with accents could stop the export; a "list was refreshed" message
  vanished at once; choosing no DWG setup was reported as a problem on every file.
- **Not tested anywhere:** real mouse and keyboard use, a real office model (the test copy kept stopping on Autodesk's
  "Desktop Connector isn't installed" message while opening), Revit versions other than 2024, deleting content that is
  really outside a title block (the sample has none), network folders.

| ID | Do this | Expected |
|---|---|---|
| X1 | Export page, tick 2 sheets, PDF and DWG with xrefs, Export; click around during the run | 4 files plus xrefs; nothing except Cancel reacts; both windows work again afterwards |
| X2 | Run X1 again with Existing files = Skip, then = Keep both | "Skipped" and nothing new; then files ending in (2) |
| X3 | One file for all sheets; One file per group by a sheet parameter | One PDF with every ticked sheet; one PDF per value |
| X4 | Open one of the PDFs in a program that locks it, export again | That file fails with the reason, the other is exported, the old copy is intact |
| X5 | Export 3 sheets, Cancel after the first | One file exported, two "Skipped: Cancelled by user" |
| X6 | Type the same file name for two ticked files | Both red, Export off with the reason; unticking one turns it on |
| X7 | Tick 2 sheets, then search so only one shows | A note says 1 ticked sheet is hidden; only the shown one is exported |
| X8 | Untick only the DWG of a sheet, then its PDF | The sheet stays ticked until its last file is unticked |
| X9 | Put a sheet parameter in File name; then type `{Sheet Number` | The value appears after one read; the second is red and Export is off |
| X10 | Export with a waiting edit; export after changing the model outside | Refused with "Apply or discard edits first"; the list is refreshed and nothing is exported yet |
| X11 | Save a profile, change a setting, delete the profile | "unsaved changes" shows and goes; settings this page does not show are kept |
| X12 | DWG with both AutoCAD boxes, millimetre setup | "AutoCAD clean-up: ..." in the status tooltip; the DWG opens and its xrefs are found |
| X13 | Same 2 sheets from Sheet Studio (old) | Same file names, folders and count |

## Phase 1: Sheets page (1.6.1.0)

Tested by Claude on 29.12.2026 at the owner's request, in a fresh Revit 2024 on a detached copy with 225 sheets: the
ribbon button, the live window and its dialogs were driven by code, Revit really wrote the changes, and one Undo
brought each case back.

- **Passed:** S2 (filtering), S3, S4 (Copy, Paste, Fill down), S5, S6, S7 (three of the four views options), S8, S9, S10.
  S5 failed first (Apply stayed grey on the first edit), was fixed in 1.6.1.0 and passed again.
- **Run only on rolled-back copies (28.12.2026):** S1, S4 Clear, S7 "empty sheet", S12.
- **S9 limit:** the copy has one revision, so "the other revisions stay" is covered only by the offline tests.
- **Not tested anywhere:** real mouse and keyboard use (S11 included), Revit 2025+ Sheet Collections, elements borrowed
  by someone else, placeholders.

| ID | Do this | Expected |
|---|---|---|
| S1 | Right-click a header, show Drawn By, Checked By and Appears In Sheet List | Three editable columns; the last one is a tick box |
| S2 | Open the parameter filter on the left, choose Sheet Group (or another), tick a value | Only those sheets show; the choice is still there after closing and reopening |
| S3 | Copy a column of names in Excel, select the first cell, Ctrl+V | Values go down in the order shown, all blue; nothing is written before Apply |
| S4 | Select 3 rows, right-click a cell, try Copy, Paste, Fill down, Clear | Same result as Ctrl+C, Ctrl+V, Ctrl+D, Delete |
| S5 | Type in a cell and click Apply changes without pressing Enter | The typed value is in the preview |
| S6 | Tick 3 sheets in a row, Rename selected, New value `A-{#}`, start one number higher | Numbers shift by one, no duplicate-number error, one Undo brings them back |
| S7 | Duplicate a sheet that has views, a legend, a schedule and title block values, once per views option | Same places on the sheet, same values; anything not copied is named in the footer and output window |
| S8 | Delete a sheet while it is the open view, with and without the views box | Another view opens; views stay, or go when ticked; one Undo brings all back |
| S9 | Select 3 sheets with different revisions, open the revision list, click one | Only that revision changes on the three sheets |
| S10 | Create 2 new sheets while a filter is on | The new sheets are visible and are the only ticked ones |
| S11 | Ctrl+F while the grid is active | The cursor is in Search sheets |
| S12 | Sheet Studio (old), Revisions, Remove Clouds with no revision ticked | Nothing is deleted |
