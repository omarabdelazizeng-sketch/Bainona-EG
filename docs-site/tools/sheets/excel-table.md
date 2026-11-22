# Excel Table

Bring spreadsheet calculation tables, matrices, and general notes from Microsoft Excel (`.xlsx`) workbooks into native Revit drafting views as crisp, scalable vector Text Notes and Detail Curves, with one-click re-synchronization when external spreadsheets change.

!!! info "At a glance"
    - **Ribbon:** Bainona → Sheets → Excel Table
    - **Use it to:** place Excel spreadsheets onto sheets as crisp vector drafting views and re-sync them when external files change
    - **Revit:** 2022 – 2026

!!! warning "Pending live Revit verification"
    This tool was implemented overnight (v1.0.0.0) and passed all offline logic and unit tests. Live verification in Autodesk Revit is pending. Always test table imports and re-syncs on a disposable test project first.

## What it does

Design drawings frequently require non-BIM calculation tables—such as structural design criteria, code compliance summaries, hydraulic calculations, and general specifications authored in Microsoft Excel—to be placed on sheets. Pasting bitmap screenshots produces blurry, pixelated prints, while AutoCAD OLE links suffer from font substitutions and broken file paths.

Excel Table imports Excel worksheets directly into native Revit drafting views using standard Revit elements:

- **Crisp Vector Graphic Elements:** Converts spreadsheet cells into native Revit **Text Notes** and cell borders into **Detail Curves** at exact 1:1 paper scale ($1\text{ paper mm} = 1\text{ model mm} = 1/304.8\text{ ft}$).
- **Formatting Fidelity:** Honors text alignments (left, center, right), column widths, row heights, and bold header styles.
- **Persistent Link Registry:** Tracks all imported tables in a local JSON link registry (`%APPDATA%\Bainona\excel_table\links.json`), monitoring file modification timestamps (`source_mtime`) and drafting view `UniqueId` references.
- **One-Click Re-Synchronization:** Select any linked table from the Linked Tables list and click **Update selected** to refresh cell text and grid geometry in place without deleting or replacing the drafting view on your sheets.

## When to use it

- Placing large code-compliance matrices, occupancy calculations, or design criteria tables onto drawing sheets.
- Displaying structural load summaries or connection design calculations authored in Excel.
- Putting general notes or specification tables onto drawing sheets with sharp vector text that prints cleanly to PDF and CAD.
- Keeping tables updated throughout the design cycle as engineering spreadsheets evolve.

## Step by step

### Creating a New Table

1. Open **Bainona → Sheets → Excel Table**.
2. Under **1 · Source Spreadsheet**:
    - Click **Browse…** and select an `.xlsx` workbook.
    - Choose the target **Worksheet** from the dropdown.
    - Specify the range (e.g. `A1:F20`), or tick **Whole sheet** to automatically detect and trim the used data area.
3. Under **2 · Graphic Options**:
    - **Text Note Type:** Choose a loaded Revit text type (e.g. `Bainona 2.5mm Arial`).
    - **Grid Line Style:** Select a line style for internal cell division lines (e.g. `Thin Lines`).
    - **Border Line Style:** Select a line style for the table's outer boundary (e.g. `Medium Lines` or `Wide Lines`).
    - **Paper Scale:** Set column width scaling (default is $2.5\text{ mm}$ per character).
    - **Header row bold:** Check to render the first row in bold text.
4. Under **3 · Destination**:
    - Choose **Create new drafting view** and enter a view name (e.g. `General Notes Table`), or select an existing drafting view to overwrite.
5. Review the 30-row live preview table, then click **Create table**:
    - The window closes and Revit generates the drafting view, placing Text Notes and Detail Curves.
    - The new drafting view can now be dragged from the Project Browser directly onto any drawing sheet.

---

### Managing & Updating Linked Tables

1. Open **Bainona → Sheets → Excel Table** and look at the **Linked Tables** tab.
2. The table displays all active links in the project with their status:
    - **`Up to date`:** Spreadsheet has not changed since last import.
    - **`Source changed`:** Excel file timestamp is newer than the last sync.
    - **`Source missing`:** The source `.xlsx` file cannot be found at the recorded path.
    - **`View deleted`:** The associated Revit drafting view was deleted.
3. Select one or more linked records and:
    - Click **Update selected** to re-read the Excel spreadsheet and regenerate the table contents in place.
    - Click **Open view** to navigate directly to the drafting view in Revit.
    - Click **Unlink** to remove the link tracking record while leaving the existing drafting view intact in the project.

## Options

| Option / Setting | Panel | Description |
|:---|:---|:---|
| **Source Workbook** | Source | Path to the `.xlsx` file. (Legacy `.xls` or `.xlsm` formats are rejected). |
| **Worksheet** | Source | Dropdown listing all visible worksheets in the workbook. |
| **Range** | Source | Specific cell bounds (e.g. `A1:K35`) or `Whole sheet`. |
| **Text Note Type** | Formatting | Revit TextNoteType used for cell contents. |
| **Grid Line Style** | Formatting | Revit GraphicsStyle applied to interior cell grid lines. |
| **Border Line Style** | Formatting | Revit GraphicsStyle applied to the outer boundary border. |
| **Paper Scale** | Formatting | Character width scale in millimeters per character (default 2.5 mm/char). |
| **Header row bold** | Formatting | Toggles bold text styling on the top row of the table. |
| **Update selected** | Linked Tables | Re-reads external spreadsheets and updates existing drafting views. |

## Safety & Undo

- **Atomic Transactions:** Creating or updating a table occurs within a single Revit transaction. All generated Text Notes and Detail Curves are committed together; pressing <kbd>Ctrl</kbd>+<kbd>Z</kbd> rolls back the entire table operation cleanly.
- **Drafting View Identity Preservation:** When updating a linked table, the tool updates elements inside the existing drafting view rather than creating a new view. Any viewports already placed on sheets remain placed and positioned without disruption.
- **Link Metadata Safety:** Link records are stored locally in `%APPDATA%\Bainona\excel_table\links.json` and tagged inside the drafting view's `VIEW_DESCRIPTION` built-in parameter. No dummy project parameters or shared parameters are added to your model.
- **Non-Destructive File Reading:** Excel Table uses a pure-Python reader (`xlsx_core`) that reads workbooks without opening Microsoft Excel in the background and without locking the `.xlsx` file for other users.

## Notes & limits

- **File Formats:** Only modern OpenXML workbooks (`.xlsx`) are supported. Binary `.xls` files must be saved as `.xlsx` before importing.
- **Complex Excel Features:** Merged cells, embedded formulas, images, conditional formatting, and sparklines are not transferred; cell text and numbers are rendered as static text.
- **Drafting Views:** Tables are created inside 2D Drafting Views. Native Revit Schedule Views (`ViewSchedule`) are planned for a future release.
