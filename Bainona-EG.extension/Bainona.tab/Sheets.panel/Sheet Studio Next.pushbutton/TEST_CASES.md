# Sheet Studio test cases

Use a **copy** of a model. Changes under `lib/` need a full Revit restart.

## Changed in Revit since the list was read (1.14.1.0)

| # | Do | Expect |
|---|---|---|
| F1 | Type a new name in the grid, change the same sheet's name in Properties, Apply | The cell is not written, stays waiting in red and shows the name it has now; other edits are applied |
| F2 | Apply again | The typed name is written |
| F3 | The same with one of three renumbered sheets | No sheet is renumbered, each says why |

## Last gaps against the old tool (1.14.0.0)

Tested by Claude on 31.12.2026 in Revit 2024, on a copy of Revit's sample project (65 sheets): 89 checks, among them a real PDF
export with a sorted list. The window was driven by code. Not clicked through by the owner.

- **Passed:** G1 to G6. The last run went through the tool's own `script.py`.
- **Found and fixed while testing:** the two new columns squeezed the list until the tick boxes were cut off.
- **Not tested anywhere:** the ribbon button itself with this version, two screens with different scaling (offline tests
  only), Revit versions other than 2024.

| ID | Do this | Expected |
|---|---|---|
| G1 | Move and resize the window, close, open; the same maximised | It comes back as it was; a place off every screen opens centred on Revit's screen |
| G2 | Export: each Show choice, Search | Right rows and counts; a note says how many ticked files are hidden; they are still exported |
| G3 | Click a column header three times | Up, down, back to the export order; the export order never changes |
| G4 | Tick a file while "Unticked" is shown | Only that row leaves; selection and scroll stay |
| G5 | Right-click a cell on Sheets | Tick / Untick selected rows, Invert ticks (shown rows) |
| G6 | Open the column menu and type | The list narrows; Down and Space tick an entry; the box stays visible |

## Phase 7: Revisions page (1.13.0.0)

Tested by Claude on 31.12.2026 in Revit 2024, on a copy of Revit's sample project with 12 test sheets added: 161 checks with
numbering per project and 30 with numbering per sheet. The window was driven by code, the model read back after every write.
Not clicked through by the owner.

- **Passed:** R1 to R12. The last run went through the tool's own `script.py`.
- **Found and fixed while testing:** the select-all box did not follow a search; Shift+click on the tick boxes; "waits for
  Apply" after New revision was overwritten; a family that is not a tag was reported as an unreadable tag.
- **Not tested anywhere:** the ribbon button itself with this version (the Revit bench was in use for another branch), real
  mouse and keyboard use, a workshared model with clouds borrowed by someone else, hundreds of sheets, Revit versions other
  than 2024.

| ID | Do this | Expected |
|---|---|---|
| R1 | Open Revisions | Same ticks and filters as Sheets; counts of sheets and clouds; tick = on the sheet, dot = by a cloud, grey = issued |
| R2 | Click a cell; click it again; Enter on it | Staged in blue, then back |
| R3 | Select three rows, click a cell in one of them | All three change; a row with a cloud stays and the footer says so |
| R4 | Click a dot or an issued revision | Nothing changes; the footer says why |
| R5 | Put on ticked / Take off ticked | Only ticked sheets change; issued revisions are not in the menu |
| R6 | Preview changes, Apply | The model has exactly those revisions; one undo step |
| R7 | New revision with "Put it on the ticked sheets" | Made at once; the sheets wait for Apply |
| R8 | Remove clouds: one revision, only ticked sheets | The list shows place, sheets and tags; only those clouds and their tags go |
| R9 | The same with a cloud in a group placed twice, and on an issued revision | Skipped with the reason; the others go |
| R10 | Remove clouds with Keep on, then off | On: the sheets keep the revision. Off: it leaves sheets that had it only by the cloud |
| R11 | Change a revision in Revit | Banner; Refresh shows it |
| R12 | Search, hide issued revisions, sort, switch pages, close with edits waiting | Table follows; closing asks first |

## Phase 6: Export into a template (1.12.0.0)

Tested by Claude on 30.12.2026 in Revit 2024, on a copy of Revit's sample project (65 sheets), with a TIDP workbook without
real data; the results were opened in Excel. The live window was driven by code. Not clicked through by the owner.

- **Passed:** M1 to M9. The last run went through the tool's own `script.py`.
- **Found and fixed while testing:** two spaces in a template name stopped the export without a word; a name another template
  has replaced that template; a header row typed without Enter changed the columns unseen; Scale was not offered; a failed
  replacement could lose the file that was there.
- **Not tested anywhere:** the ribbon button itself with this version (the Revit bench was in use for another branch), the
  file pickers, real mouse and keyboard use, a workshared model, a template on a network drive, Revit versions other than 2024.
- **Known limit:** a formula outside the list that points at fixed rows (`=COUNTA(C6:C9)`) keeps those rows. One that names the
  table (`=ROWS(TIDP)`) follows the list.

| ID | Do this | Expected |
|---|---|---|
| M1 | Excel > Export ... into a template, Add your TIDP | Table, header row and columns are found; number, name, model and Originator are chosen; formulas are kept |
| M2 | Export all shown sheets, open the copy | One row per sheet in the grid's order; formulas calculate; borders, drop-downs, table and print area reach the last row; Excel repairs nothing |
| M3 | Tick two sheets (fewer than the sample rows), export again | The choices are remembered; two rows, no sample text left |
| M4 | Save over the template itself | Refused; the template is unchanged |
| M5 | Save over a copy that is open in Excel | A message to close it; the open file is unchanged |
| M6 | Move the template file, open the dialog | "Not there any more"; Find file... keeps the choices |
| M7 | Type a header row without headers, another tab, a name another template has | A clear message; nothing is exported by mistake |
| M8 | Tick placeholders, export | They are in the list |
| M9 | Leave edits waiting in the grid | The Excel button is off and says why |

## Phase 6: Export and import the sheet list (1.11.0.0)

Tested by Claude on 30.12.2026 in Revit 2024, on a copy of Revit's sample project (65 sheets); the file was edited and saved
by Excel itself. The live window was driven by code and Revit really wrote the values. Not clicked through by the owner.

- **Passed:** E1 to E10.
- **Not tested anywhere:** the ribbon button itself with this version (the Revit bench was in use for another branch), the
  file pickers, real mouse and keyboard use, a workshared model with borrowed sheets, Sheet Collections (Revit 2025), Revit
  versions other than 2024. No second reviewer was available for the code.

| ID | Do this | Expected |
|---|---|---|
| E1 | Excel > Export, nothing ticked; then with two sheets ticked | The menu says how many rows; the shown rows, then only the ticked ones, with the columns shown |
| E2 | Import the file again without editing it | "Nothing to import", also after the sheets changed in Revit |
| E3 | In Excel type `001` and `3-4` as numbers, swap two numbers, clear a value, choose a title block, set Yes/No, save, import | All listed as Ready exactly as typed; hidden columns that changed are shown |
| E4 | Put them in the grid, Preview changes, Apply | Waiting in blue, then written; the swapped numbers too |
| E5 | A forbidden character, a number another sheet has | Red and blocked in the grid; the rest applies |
| E6 | Edit a grey cell, an unknown title block, add a row | Not used, with the reason |
| E7 | Change the same value in Revit and in Excel | "Check", not ticked, with the value at export |
| E8 | Import while the file is open in Excel; export over it | Imports what was saved; export says to close it, the file is unchanged |
| E9 | Import another workbook, a broken file, a file from the earlier Sheet Studio | A clear message; the earlier file is compared and says what it cannot know |
| E10 | Tick placeholders, Export | They are in the list |

Speed: 1,500 rows and 10 columns are written in about 1 s and read in about 1 s.

## Phase 5: Excel link (1.10.0.0)

Tested by Claude on 30.12.2026 in Revit 2024, on a copy of Revit's sample project (55 sheets), with workbooks made by Excel
and made-up data. The live window was driven by code and Revit really wrote the sheets. Not clicked through by the owner.

- **Passed:** X1 to X12. The window was loaded from the branch; X12 ran in a fresh Revit through the tool's own `script.py`.
- **Found and fixed while testing:** the first tab was taken although the list was on a later one; a drawing put into the
  middle of the list renamed every sheet under it instead of renumbering; plainer text for a file that is not a workbook.
- **Not tested anywhere:** the ribbon button itself with this version (the Revit bench was in use for another branch), the
  file picker, real mouse and keyboard use, a real TIDP, a workshared model with borrowed sheets, Sheet Collections
  (Revit 2025), Revit versions other than 2024. No second reviewer was available for the code.

| ID | Do this | Expected |
|---|---|---|
| X1 | Excel > Link a workbook, one with a cover tab and a sheet list | The list tab, its header row, number and name are found; two columns to one place are refused |
| X2 | Sync now, Apply | Ticked rows make sheets with their values; `001` / `1-2`, accents and Arabic stay as in Excel; Sync now again shows them as the same |
| X3 | Rows with no number, a repeated number, a forbidden character, an Excel error | Problem, with the reason; cannot be ticked |
| X4 | Tick "Matched, not linked" and "Same number, other drawing", Apply, Undo, Redo | One Undo removes the whole sync |
| X5 | Change the workbook, save it and leave it open in Excel, Refresh | The bar says the file changed; Sync now reads the saved version |
| X6 | Change a value in Revit and in Excel | The row says so and is not ticked |
| X7 | Put a drawing into the middle of the list, so numbers move | "Number changed", unticked; ticked with the new row, all are renumbered; only the new row ticked is refused with the reason |
| X8 | Delete a row in Excel | "Not in Excel": listed only |
| X9 | Link a TIDP | Recognised by itself, model name suggested, only this model's rows; Originator compared with Project Information |
| X10 | Rename the workbook; link a file that is not a workbook; link a newer copy | "File not reachable" and the settings open; a clear message; the sheets stay linked |
| X11 | Relink... > Remove link | The link goes, the sheets stay |
| X12 | Save, close and reopen the model | The link and what was taken for each sheet are still there |

Speed: a workbook with 2,300 styled rows and 200 columns (10 MB of sheet data) opens in about 1 s (7 s the first time) and
syncs in about 1 s. The workbook file was identical before and after every sync.

## Phase 4: New sheets and placeholders (1.9.0.0)

Tested by Claude on 29.12.2026 in Revit 2024, on a copy of Revit's sample project (55 sheets, no placeholders at first).
The live window was driven by code and Revit really made the sheets. Not clicked through by the owner.

- **Passed from the ribbon button, in a fresh Revit:** the menu, Z3, Z5 (one sheet each), Z8 (plain),
  Z12 (placeholders, views, Convert), Z13.
- **Passed in the same window loaded from the branch, not repeated from the button:** Z1, Z2, Z4, Z5 (all on one), Z6, Z7,
  Z8 (with a template), Z9, Z10, Z11.
- **Found and fixed while testing:** a view name with an accent stopped Create; numbers and names in the list could not be
  edited; Convert did not open; views too big for the sheet were not mentioned.
- **Not tested anywhere:** the file pickers of the Excel list, real mouse and keyboard use, a workshared model with borrowed sheets, Sheet Collections (Revit 2025), Revit versions other than 2024,
  a real office model. No second reviewer was available for the code.

| ID | Do this | Expected |
|---|---|---|
| Z1 | New sheet > Blank sheets, 3, name `Blank {#}` | A-101 to A-103, ticked, with the usual title block |
| Z2 | Blank sheets, change a number and a name in the list, Create | The sheets have what you typed |
| Z3 | Placeholders, 2 | They appear marked Placeholder; the filter Sheets and placeholders appears |
| Z4 | From a template sheet, Copy with detailing, 2 | Title block, views, legends and schedules in the same places |
| Z5 | From views: 5 ticked, one sheet each; then all on one sheet | 5 sheets named after the views; then 1 sheet with all 5 |
| Z6 | All on one sheet with views bigger than the sheet | Made, and the footer says some run over the edge |
| Z7 | Excel list with a used number, an unknown title block, an unknown view, a repeated number, a view used twice | 5 rows in red with the reason; only the good rows are made |
| Z8 | Tick placeholders, Convert..., plain and with a template sheet | Real sheets, same number and name |
| Z9 | One per level, name `{Level Name} at {Level Elevation}`, step 10 | One sheet per ticked level with its elevation |
| Z10 | Placeholder: change the name, Duplicate, Delete; its Title block cell | All work; the cell is grey |
| Z11 | Tick a sheet and placeholders: Save as a set, then Export page | Only the sheet is in the set and in the file list |
| Z12 | Undo after each action | One Undo removes one action completely |
| Z13 | From views with a template sheet chosen | Each view takes the place of the template's view of the same kind |

## Phase 3: Export page, everything else (1.8.0.0)

Tested by Claude on 29.12.2026 in Revit 2024, on a copy of Revit's sample project. The live window was driven by code and
Revit really wrote the files. Not clicked through by the owner.

- **Passed from the ribbon button, in a fresh Revit:** Y1 (without DWG), Y2, Y3 (first issue), Y7 (dialog and file list),
  Y8 (select), Y10.
- **Passed in the same window loaded from the branch, not repeated from the button:** Y1 with DWG, Y3 (second issue),
  Y4, Y5, Y6, Y7 (export), Y8 (new 3D view), Y9, Y11.
- **Found and fixed while testing:** a DGN of a shaded 3D view failed because Revit asked about elements DGN cannot hold;
  the file name example showed the Excel file.
- **Not tested anywhere:** the IDS checker itself (not installed on this PC: Y8 and Y9 used made-up results for real
  elements of the exported IFC), dragging files in Folders, real mouse and keyboard use, a real office model, Revit
  versions other than 2024, network folders, a project with decimal commas (offline test only), saved DGN setups (the sample has none).

| ID | Do this | Expected |
|---|---|---|
| Y1 | Views and schedules, tick a 3D view, a plan, a schedule and a legend, all formats, Export | One Excel file; NWC and IFC for the 3D view only, with a note; every other view in every other format |
| Y2 | Sheets, tick 2 with a schedule on one, all formats but NWC / IFC, CSV on | Excel file with that schedule; `_bainona` has the CSV |
| Y3 | Record as issue "Tender", export; again as "Construction" | Two new folders; `Issue Register.xlsx` lists both, with the sheets |
| Y4 | Leave the register open in Excel, export an issue, close it, press Update register | "register not updated"; the button appears, then goes, and the issue is in the register |
| Y5 | Images as JPEG, export, then Existing files = Skip | `.jpg` files; "Exists, will skip" |
| Y6 | Views: one PDF for all, then one per view type | One PDF; one PDF per type |
| Y7 | Folders..., new folder, put the Excel file in it, OK, Export | The list and the disk show the file there; the profile shows unsaved changes |
| Y8 | IFC with an IDS check that fails, Failing elements, Select; then Show in a new 3D view | The elements are selected; a new view shows only them; elements not in the model cannot be ticked |
| Y9 | IDS check on without a file; checker not installed | Export off with the reason; a note says the IFC is exported without the check |
| Y10 | Cancel after the first of 4 files | One exported, three "Cancelled by user" |
| Y11 | Same 2 sheets, PDF / DWG / DGN / DWF / images, compared with files exported earlier by Sheet Studio (old) (retired in 1.77.0) | Same file names and folders; sizes within 1 % |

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
| X13 | Same 2 sheets, compared with files exported earlier by Sheet Studio (old) (retired in 1.77.0) | Same file names, folders and count |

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
| S12 | Revisions page, Remove clouds with no revision ticked (run in Sheet Studio (old) until it was retired in 1.77.0) | Nothing is deleted |
