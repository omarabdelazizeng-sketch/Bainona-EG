# Sheet Studio test cases

Use a **copy** of a model. Changes under `lib/` need a full Revit restart.

## Phase 1: Sheets page (1.6.0.0, confirmed by the owner 29.12.2026)

The writes were run on a detached Revit 2024 copy and rolled back (28.12.2026), and the window was driven by code
off-screen. The owner then confirmed it in Revit (29.12.2026). Not tested anywhere: Revit 2025+ Sheet Collections, a workshared model
with elements borrowed by someone else, placeholders.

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
