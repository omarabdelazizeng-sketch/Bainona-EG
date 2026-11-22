# Excel Table 1.0.0.0 -- pending test

Live acceptance checklist for Autodesk Revit 2022-2026 (Revit 2025 primary test target).
Verify in both Light and Dark themes.

## 1. Launch & UI Layout
- [ ] **Ribbon Placement:** Located on `Bainona` tab -> `Sheets` panel as a top-level pushbutton (after `col1.stack`).
- [ ] **Modal Window:** Click `Excel Table`; modal window opens centered on screen with Field Atlas Blue styling.
- [ ] **Header Chrome:** Drag window by header, minimize, maximize/restore, close via header X or Escape key.
- [ ] **Theme Switching:** Window background, borders, inputs, buttons, and text respect `%APPDATA%\Bainona\theme.json` in both light and dark modes.

## 2. File Selection & Validation
- [ ] **Select .xlsx:** Click `Browse...`, pick a valid `.xlsx` file. File path appears in textbox, sheet combo populates with worksheet names, and the first worksheet's 30-row preview loads immediately.
- [ ] **Reject .xls / .xlsm:** In `Browse...`, pick a `.xls` or `.xlsm` file. Inline caution message displays: `"Please save as .xlsx first (.xls and .xlsm formats are not supported)."`. No crash or exception popup.
- [ ] **Sheet Switch:** Switch worksheets in the `Worksheet` ComboBox. Preview grid updates dynamically to reflect the selected worksheet.

## 3. Range Parsing & Trimming
- [ ] **Whole Sheet:** With `Whole sheet` ticked, range textbox is disabled. Trailing empty rows and trailing empty columns are automatically trimmed.
- [ ] **Explicit Range:** Untick `Whole sheet`, enter `A1:F20`. Preview updates to show only columns A through F and rows 1 through 20.
- [ ] **1x1 Cell Range:** Enter `A1`. Table preview displays a single 1x1 cell table without collapsing.
- [ ] **Trailing Blanks:** Enter a range with empty trailing rows/columns (e.g. `A1:Z50` where data ends at `D10`). Trailing blank rows/columns are trimmed cleanly while preserving internal blank cells.
- [ ] **Named Range Rejection:** Enter a named range string (e.g. `MyTable`). Inline warning displays: `"Named ranges are out of scope for v1: 'MyTable'. Please use standard Excel range notation (e.g. A1:F20) or tick whole sheet."` and Create button is disabled.
- [ ] **Arabic / Unicode Cells:** Test a spreadsheet containing Arabic characters (e.g. `جدول التشطيبات`). Text length, column width, and characters render correctly in preview and in Revit.

## 4. Styling Options & Target View
- [ ] **Text Note Type:** Choose an existing Text Note type from the dropdown (e.g. `Bainona 2.5mm`).
- [ ] **Line Styles:** Select `Thin Lines` for grid lines and `Medium Lines` (or `Wide Lines`) for the outer border.
- [ ] **Scale Factor:** Adjust scale (e.g. `3.0` mm/character). Column widths scale proportionally.
- [ ] **Header Row Bold:** Verify header row has bold text when checked; verify normal text when unchecked.
- [ ] **Unique View Name Check:** Under `New drafting view`, type an existing drafting view name. Inline warning displays: `"A view named '<Name>' already exists in this model. Choose a unique name."` and Create button is disabled until a unique name is entered.

## 5. Table Creation (Revit Writes)
- [ ] **Create Table Execution:** Click `Create table`.
  - Exactly one transaction `"Excel Table: create"` runs after dialog returns.
  - A new `ViewDrafting` is created with `Scale = 1` (1 paper mm = 1 model mm / 304.8 ft).
  - Native `TextNote` elements are placed for each non-empty cell with chosen alignment and bold styling.
  - Native `DetailCurve` elements are created with the chosen grid line style and heavier outer border style.
  - Built-in parameter `VIEW_DESCRIPTION` is set to `"Excel Table: <file> | <sheet>!<range>"` (no `LookupParameter` write).
  - Summary report prints in pyRevit output window.
  - Dialog re-opens automatically with status line: `"Created table in drafting view '<Name>' (N cells, M lines)."`.

## 6. Linked Tables & Re-Sync (Update)
- [ ] **Link Record Persistence:** Link record is saved to `%APPDATA%\Bainona\excel_table\links.json` keyed by the drafting view's `UniqueId`.
- [ ] **Linked Tables List:** Switch to `Linked Tables` tab. Table lists:
  - Drafting view name
  - Source workbook file name (with full path tooltip)
  - Sheet & range (e.g. `Sheet1!A1:F20`)
  - Formatted last sync timestamp
  - Status (`Up to date`)
- [ ] **Re-Sync (Update Selected):**
  - Modify cell values in the external Excel file and save.
  - In `Linked Tables` tab, status updates to `Source changed`.
  - Select table and click `Update selected (re-sync)`.
  - Exactly one transaction `"Excel Table: update"` runs.
  - Old `TextNote` and `CurveElement` objects in that drafting view are deleted.
  - Table is redrawn fresh from the Excel file.
  - Status updates back to `Up to date`.
- [ ] **Missing Source Workbook:** Move or rename the Excel file. Status shows `Source missing` and update is prevented with clear inline note.
- [ ] **Deleted Drafting View:** Delete the drafting view inside Revit. Status shows `View deleted`, Update/Open buttons are disabled, and Unlink is offered.
- [ ] **Open View:** Click `Open view`; active view switches to the linked drafting view in Revit.
- [ ] **Unlink:** Click `Unlink`; link record is removed from `links.json` while the drafting view in Revit is preserved untouched.
