# Sheet Studio

Find, edit, create, revise and export sheets in one window that stays open while you work in Revit.

!!! info "At a glance"
    - **Ribbon:** Bainona → Sheets → Sheet Studio
    - **Use it to:** filter and edit sheet values in a grid, make new sheets and placeholders, duplicate, rename and delete sheets, manage View/Sheet Sets, keep the sheets in step with an Excel list, put revisions on sheets, and export PDF, DWG and other formats
    - **Tool version:** 1.14.0.0
    - **Tested in:** Revit 2024

## What it does

Sheet Studio shows every sheet of the model in one grid. You can search and filter it, show the
parameters you need as columns, and type new values straight into the cells. Nothing is written
to the model until you press **Apply**, and then all the changes go in one undo step.

The window has three pages, chosen with the tabs at the top: **Sheets**, **Revisions** and
**Export**. The search, the filters and the ticked sheets are the same on all three pages.

The window is not modal. You can keep it open, click in Revit, and come back. When the model
changes outside the window, a banner asks you to **Refresh**.

## When to use it

- Renumber or rename many sheets, or fill in a parameter such as Drawn By on a set of sheets
- Make a set of new sheets from a template sheet, from levels, from views or from an Excel list
- Keep the sheet list in step with a TIDP or another Excel sheet list
- Put a revision on many sheets, or remove revision clouds
- Export a package of sheets to PDF, DWG and other formats, and record it as an issue

## Step by step

### Open the window

1. Click **Bainona → Sheets → Sheet Studio**. The window opens on the **Sheets** page.
2. The window opens where you left it last time, at the same size.
3. The footer shows how many sheets there are and how many are ticked.

### Find sheets: search and filters

1. Type in **Search sheets** at the top left (or press <kbd>Ctrl</kbd>+<kbd>F</kbd>). The search
   looks in the sheet number, the name and the parameter columns you show.
2. Open a filter section on the left and tick options. The sections are:
    - **View/Sheet Sets**
    - **Sheet Collection** (only in a model that has Sheet Collections)
    - **Parameter**: choose a sheet parameter in the list, for example Sheet Group, then tick values
    - **Current revision**
    - **Title block** (also finds sheets with no title block)
    - **Checks**: **Hidden characters** finds sheet or view names with an invisible character
    - **Sheets and placeholders** (only when the model has placeholders)
3. Each option shows how many sheets it has. A closed section with ticked options shows a count
   next to its title.
4. Click **Clear filters** above the grid to clear the search and the filters. The **Sheets and
   placeholders** choice stays as it is.

### Choose the columns

1. Right-click any column header, or click the column icon at the top right of the grid.
2. Tick a column to show it, untick it to hide it. Number and Name are always shown.
3. In a long list, type a few letters to find a parameter.
4. **Show all** shows every column. **Reset to default** goes back to the usual columns.
5. Your choice is remembered for next time.

Drawn By, Checked By and Appears In Sheet List are in the list. Read-only parameters are marked
`(read-only)`.

### Tick sheets

- Tick the box at the start of a row. The box in the header ticks or unticks every row shown.
- <kbd>Shift</kbd>+click selects a range, <kbd>Ctrl</kbd>+click adds one row.
- <kbd>Space</kbd> ticks or unticks the selected rows.
- Right-click a cell for **Tick** / **Untick** of the selected rows and **Invert** of the shown rows.

The toolbar buttons and the Export page work on the ticked sheets.

### Edit values in the grid

1. Click a selected cell again, press <kbd>F2</kbd>, or just start typing.
    - Number, Name and writable parameters are text.
    - Yes/No parameters are a tick box.
    - **Title block** is a list of the loaded title block types.
    - **Revisions on sheet** opens a tick list of the revisions. Revisions that come from a cloud,
      and issued revisions, are locked.
2. To change several sheets at once, select their rows, then edit one cell. The value goes to
   every selected row. In the revision list, only the revisions you click change on the other
   sheets.
3. Keys, also in the right-click menu of a cell:
    - <kbd>Ctrl</kbd>+<kbd>C</kbd> / <kbd>Ctrl</kbd>+<kbd>V</kbd>: copy and paste a column, also
      from Excel. A pasted column goes down from the first selected row.
    - <kbd>Ctrl</kbd>+<kbd>D</kbd>: fill down.
    - <kbd>Delete</kbd>: clear the value.
    - <kbd>Esc</kbd>: cancel the cell edit.
4. Edited cells turn blue and wait. The footer shows how many changes wait.
5. Red cells are blocked: a duplicate or empty number, or hidden or forbidden characters. Hover
   over the cell to see why.
6. Grey cells are read-only (Current revision, Revision date, Views, read-only parameters).

### Apply or discard the changes

1. Click **Preview changes** (or **Apply N changes**). A list shows every change, before and after.
2. Untick a change to skip it. It stays waiting in the grid.
3. A sheet with several title blocks changes all of them only when you tick that row.
4. Click **Apply N changes**. Everything goes into the model in one undo step.
5. If Revit refuses a change, that cell stays red and waiting. The reason is in the footer and in
   the output window.
6. **Discard edits** forgets every waiting change. The model is not touched.

!!! warning "Apply or discard first"
    While changes are waiting, the toolbar buttons (New sheet, Duplicate, Rename selected,
    Delete, Convert, Sets, Excel) are off. Their tooltip says **Apply or discard edits first**.

### New sheet

1. Click **New sheet ▾** and choose a source:
    - **Blank sheets…**: how many, first number, step, name and title block.
    - **From a template sheet…**: choose a sheet. New sheets get its title block with its values.
      Under **Its views** choose **Leave them out**, **Copy without detailing**, **Copy with
      detailing** or **Copy as dependent views**. Tick **Legends**, **Schedules** and
      **Sheet values** to copy those too.
    - **One per level…**: tick levels. The name can use `{Level Name}` and `{Level Elevation}`.
    - **From views…**: tick views that are not on a sheet yet, legends and schedules. Choose
      **One sheet for each view** or **All on one sheet**. With a template sheet, views go where
      the template has its views; without one, they are laid out side by side.
    - **From an Excel list…**: see [Excel list for new sheets](#excel-list-for-new-sheets).
    - **Placeholders…**: see [Placeholders](#placeholders).
2. In the name, `{#}` is a counter and `{Sheet Number}` the new number. For **One per level…**
   and **From views…**, the **Insert value** list next to the name adds these and the level or
   view values.
3. The list on the right, **Sheets to create**, shows every sheet before it is made.
   Double-click a number or a name to change it.
4. Rows with a problem are red, say why in **Problem**, and are left out.
5. Click **Create N sheets**. The new sheets are ticked for you, also when a filter is on.

#### Excel list for new sheets

1. Choose **New sheet ▾ → From an Excel list…**.
2. Click **Save an empty list…** to get a file with the right columns: **Sheet Number**,
   **Sheet Name**, **Title Block** (optional) and **Views** (optional, separated by `|`).
3. Fill it in, save it, then click **Choose…** and pick it. The file is only read.
4. A row with a used number, an unknown title block or an unknown view is shown with the reason
   and is not made.

### Placeholders

A placeholder is a line in the sheet list with no drawing: it has no title block and no views.

1. Choose **New sheet ▾ → Placeholders…**, set how many, the first number and the name, then
   click **Create N placeholders**.
2. Once the model has placeholders, the filter **Sheets and placeholders** appears. Tick
   **Placeholders** there to show them. They are marked `Placeholder` in the grid.
3. To make real sheets, tick the placeholders and click **Convert…**. Choose a title block and,
   if you want, a **Template sheet (optional)** to copy views, legends and schedules from. Click
   **Convert N placeholders**. The sheets keep their number and name.
4. Placeholders can be renamed, duplicated and deleted. Their Title block cell is grey.

!!! note "Placeholders stay out of Export and Sets"
    A placeholder cannot be exported or put in a View/Sheet Set. When you tick sheets and
    placeholders together, only the sheets go into the set or the export.

### Duplicate

1. Tick the sheets and click **Duplicate (N)**.
2. Set **Copies per sheet** and the **Number suffix**.
3. Under **Views** choose **No views**, **Copy without detailing**, **Copy with detailing** or
   **Copy as dependent views**.
4. Under **Also copy** tick **Legends**, **Schedules**, **Revisions that are not issued** and
   **Sheet values (dates, names, project parameters)**.
5. Click **Duplicate sheets**. Title blocks are always copied with their values. Anything that
   was not copied is listed in the footer and the output window.

Text, lines and images drawn on the sheet itself are not copied.

### Rename selected

1. Tick the sheets and click **Rename selected… (N)**.
2. Choose the **Field**: **Sheet number** or **Sheet name**.
3. Choose the **Change**:
    - **Prefix** or **Suffix**: text before or after.
    - **Find and replace**, with **Match case**.
    - **Set to**: a new value built from sheet values and a counter, for example
      `{Sheet Group}-{#}`. Pick a value and click **Insert**. Set the counter **start**, **step**
      and **digits**.
4. Check the list: **Current**, **New** and **Status**. Untick a row in **Use** to leave it out.
5. Click **Rename N sheets**. The new values are written in one undo step. Numbers can shift
   (A-101 to A-102 while A-102 moves on) without a duplicate-number error.

!!! tip "Parameter not in the Insert list?"
    Show that parameter as a column first. Only the parameters shown as columns are offered.

### Delete

1. Tick the sheets and click **Delete (N)**.
2. The list shows each sheet and the views and schedules on it.
3. Tick **Also delete the views left without a sheet** to delete those views too. Views you do
   not delete stay in the model.
4. Click **Delete sheets**. Revit's Undo brings everything back in one step.

### Sets

Click **Sets ▾**. The menu works on the ticked sheets:

- **Create set from N ticked sheets…**: type a set name. Tick **Replace the existing set with
  this name** to overwrite a set.
- **Add N ticked sheets to set…**
- **Remove N ticked sheets from set…**
- **Delete set…**

### Excel

Click **Excel ▾**. The Excel button is off while changes are waiting.

#### Link a workbook

Use this to keep the sheets in step with a TIDP or any other Excel sheet list.

1. Click **Excel ▾ → Link a workbook…** and **Choose…** the file.
2. A TIDP is recognised by itself. Under **Drawings of this model**, tick the model names that
   mean this Revit file.
3. For any other list, check the **Tab** and the **Header row**, and choose for each **Column in
   Excel** where it **Goes to**. Sheets are found by their number. Columns you leave out are
   ignored.
4. Choose the **Title block for new sheets** and click **Link**. The link is saved in the model.
5. A bar above the grid now shows the file, the last sync, and **Excel file changed since then**
   when the workbook was saved again.
6. Click **Sync now**. A list shows what is different, by group: **New**, **Changed**,
   **Matched, not linked**, **Same number, other drawing**, **Number changed**, **Not in Excel**
   and **Problem**.
7. Safe rows are ticked. Rows you must decide on are not ticked: the same number with another
   name, a number that moved, a value that was changed in Revit too.
8. Click **Apply**. The ticked rows are written in one undo step.
9. **Relink…** changes the file, the columns or the title block for new sheets.
   **Remove link** removes the link; the sheets stay.

!!! note "The workbook is only read"
    Sync reads the workbook as it was last saved and never changes it. A blank cell never clears
    a value. A sheet that is not in Excel is listed, never deleted. Dates arrive as dd/mm/yyyy.

#### Export the sheet list

1. Click **Excel ▾ → Export the ticked … rows…** (or **Export the shown … rows…** when nothing
   is ticked).
2. The file has the columns shown in the grid. Grey cells are read-only.
3. What you type in Excel stays as typed, for example `001` or `1-2`.

#### Export into a template

Use this to fill your own formatted workbook, such as a TIDP.

1. Click **Excel ▾ → Export the ticked … rows into a template…**.
2. Click **Add…** and pick your `.xlsx` file once. Check the **Tab** and the **Header row**.
3. For each **Column in Excel**, choose what it is **Filled with**: a sheet value, a parameter,
   Project Information, or the formula or value of its first row.
4. Click **Export…** and choose where to save. A copy is written; your template is never changed.
5. Logo, colours, drop-down lists and formulas are kept. The sample rows under the header are
   replaced by the sheets. Your choices are saved on this PC.

#### Import an exported list

1. Edit a list you exported with **Excel ▾ → Export**, save it, then click
   **Excel ▾ → Import an exported list…**.
2. A list shows the cells you changed: **Now in Revit** and **In Excel**. A value that was also
   changed in Revit is not ticked.
3. Click **Put in the grid**. The ticked values go into the grid in blue. Nothing goes to Revit
   yet: **Preview changes** and **Apply** come next.
4. New rows in the file are listed, not made. Use **New sheet** for those.

### Revisions page

1. Click the **Revisions** tab at the top.
2. The top part, **REVISIONS IN THE MODEL**, lists the revisions with their date, description,
   issued to and by, and how many sheets and clouds each one has.
3. The table below has one row per sheet and one column per revision.
    - A tick means the revision is on the sheet.
    - A dot means a revision cloud puts it there. It cannot be clicked off.
    - Issued revisions are grey and locked. Tick **Show issued revisions in the table** to see
      their columns.
4. Click a cell to put a revision on a sheet or take it off. With several rows selected, all of
   them change. The change waits in blue.
5. **Put on ticked ▾** and **Take off ticked ▾** do the same for every ticked sheet.
6. Click **Preview changes**, then **Apply**, as on the Sheets page.

#### New revision

1. Click **New revision…** and fill in **Description**, **Date**, **Issued to** and **Issued by**.
2. Tick **Put it on the ticked sheets** if you want it there.
3. Click **Create revision**. The revision is made at once, not issued. Putting it on the sheets
   waits for **Apply**.

#### Remove clouds

1. Click **Remove clouds…**.
2. Tick the revisions under **Revisions with clouds**.
3. Under **Clouds drawn** choose **Anywhere**, **Drawn on sheets** or **Drawn in views**.
4. Under **On sheets** choose **All sheets** or **Only the ticked sheets**.
5. Tick **Keep the revisions on the sheets** to leave the revision schedule as it is. Otherwise a
   revision that is only there because of its cloud leaves the sheet.
6. **What happens** lists every cloud before it is deleted, with its tags, and the reason when
   one cannot be deleted.
7. Click **Delete clouds**.

### Export page

1. Click the **Export** tab at the top.
2. Choose what to export:
    - **Sheets**: the sheets ticked on any page, limited to the ones the search and filters show.
    - **Views and schedules**: tick them in the list that opens. Needed for NWC and IFC (3D views)
      and for schedules that are not on a sheet.
3. Under **Formats** tick **PDF**, **DWG**, **DGN**, **DWF**, **Images**, **NWC**, **IFC** or
   **Excel**. Each ticked format shows its own settings:
    - **PDF**: **One file per sheet**, **One file for all sheets** or **One file per group**
      (choose **Group by**). **Colour**, **Processing** (Vector or Raster), **Image quality**, and
      what to **Leave out of the PDF**.
    - **DWG**: an **Export setup** saved in the model, **Views as separate xref files**, and two
      AutoCAD clean-up steps: **AutoCAD: do not plot viewport frames** and
      **AutoCAD: delete content outside the title block**. They need AutoCAD on this PC.
    - **DGN**: an export setup and **Views as separate reference files**.
    - **DWF**: image quality and **Include element properties**.
    - **Images**: file type (PNG, JPEG, TIFF) and resolution (150, 300 or 600 DPI).
    - **NWC**: coordinates and **Include linked models**. Needs a 3D view.
    - **IFC**: IFC version and **Export base quantities**. Needs a 3D view. Tick **Check the file
      against an IDS file** when the IDS checker is installed on this PC; **Failing elements…**
      then lists what failed, and can **Select in Revit** or **Show in a new 3D view**.
    - **Excel**: schedules in one workbook, one tab each: those placed on the ticked sheets, or the
      ticked schedules.
4. **File name**: type a pattern. **Insert value ▾** adds the sheet number, revision, date, a sheet
   parameter and more.
5. **Folder**: click **Browse…**. **Folders…** lets you rename folders, choose a folder for each
   format, or put single files somewhere else. Tick **Separate folder for each format** if you
   want one.
6. **Existing files**: **Overwrite**, **Skip existing** or **Keep both, add (2)**.
7. Check the file list. It shows every file before it is made.
    - **Show**, **Search** and the column headers only change what you see, never what is
      exported. A third click on a header goes back to the export order.
    - Untick a file to leave it out.
    - Double-click a file name to type another one. Right-click → **Use the pattern again** undoes
      that.
    - Files with the same name, or a path that is too long, turn red and stop the export until you
      fix or untick them.
8. Click **Export N files**. A progress window shows each file. **Cancel after this file** stops
   after the current file; finished files are kept. While exporting, everything else is locked.
9. Each file then shows **Exported**, **Failed** or **Skipped**. Tick **Open the folder when
   done** to open it. **Save a report of the files (CSV)** writes a report in the `_bainona`
   folder inside the export folder.

#### Record an export as an issue

1. Tick **Record this export as an issue**, choose the **Purpose** and type **Issued to**.
2. The files go to a new folder of their own, and the issue is added to `Issue Register.xlsx` in
   the export folder.
3. If `Issue Register.xlsx` was open in Excel, the register is not updated. Close it and click
   **Update register**.

#### Profiles

Under **Profile**, **Save**, **Save as…** and **Delete** keep a whole set of export settings.
`Profile · unsaved changes` shows when the settings differ from the saved profile. Profiles made
in the earlier Sheet Studio work here too.

## Common questions

**Why are the toolbar buttons grey?**
Changes are waiting in the grid. Click **Apply N changes** or **Discard edits** first. Duplicate,
Rename selected and Delete also need at least one ticked sheet.

**I edited a cell but nothing changed in Revit.**
Edits wait in blue until you click **Preview changes** and **Apply**.

**A cell is red. What is wrong?**
Hover over it. Common reasons: the number is used by another sheet, the number is empty, or the
text has a hidden or forbidden character.

**Can two sheets have the same number?**
Only in different Sheet Collections (Revit 2025 and newer). Sheet Studio allows that.

**How do I undo?**
Each Apply, Create, Duplicate, Rename, Delete and Sync is one step in Revit's Undo.

**Why is a sheet I ticked not exported?**
With **Sheets** chosen, only the ticked sheets that the search and filters show are exported.
Clear the filters, or check that the sheet is not a placeholder.

**Why is a revision locked?**
A dot means a revision cloud puts it on the sheet: remove the cloud (for example with **Remove
clouds…**). Issued revisions cannot be added or removed.

**The banner says "Model changed".**
Something changed in Revit outside the window. Click **Refresh**. Waiting edits are kept.

**What happens if I close the window with edits waiting?**
Sheet Studio asks first.

## What changed for users of the old Sheet Studio

- The window stays open. It no longer closes and reopens after each action.
- Three pages instead of four tabs. **Placeholders** are now in the Sheets grid, through the
  **Sheets and placeholders** filter, with **Convert…** on the toolbar.
- **Columns…** is now the column icon or a right-click on a column header.
- **Modify Names…** is now **Rename selected…**. **New Sheets…** is now the **New sheet ▾** menu.
- The **Title Block ▾** button is gone: change the **Title block** cell instead (select several
  rows to change them all).
- **Export Excel** and **Import Excel** are now in the **Excel ▾** menu, which also links a TIDP
  or any sheet list.
- **Clear Edits** is now **Discard edits**. **Apply** always shows the list of changes first.
- Export profiles from the old window work in the new one.

## Notes & limits

- Every change waits until **Apply**, except the toolbar actions (New sheet, Duplicate, Rename
  selected, Delete, Sets), **Sync now → Apply**, **New revision** and **Remove clouds**, which
  write when you confirm their dialog.
- Sheets borrowed by someone else in a workshared model are refused before Duplicate and Delete.
- AutoCAD clean-up needs AutoCAD installed on this PC.
- NWC needs the Navisworks exporter installed. NWC and IFC export 3D views only.
- The IDS check needs the IDS checker installed on this PC. Without it, the IFC is exported
  without the check.
- Tested in Revit 2024. Other Revit versions are not tested yet.
