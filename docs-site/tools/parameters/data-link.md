# Data Link

Browse and batch-edit Revit element and type parameters in a high-performance modeless workspace. Filter across categories, configure custom parameter columns, inspect elements in the Revit canvas, and round-trip data with Microsoft Excel using a collision-safe three-way import preview.

!!! info "At a glance"
    - **Ribbon:** Bainona → Parameters → Data Link
    - **Use it to:** audit and batch-edit instance and type parameters, round-trip multi-category data through Excel, manage room/space data, and inspect model geometry
    - **Revit:** 2022 – 2026

!!! warning "Pending live Revit verification"
    This tool was implemented overnight (v1.0.0.0) and passed all offline unit test suites, WPF rendering checks, and API preflights. Live verification in Autodesk Revit is pending. Always test batch edits and Excel imports on a detached or disposable project copy first.

## What it does

Data Link provides a central data management hub for Autodesk Revit. Operating in a modeless window that stays accessible while you continue working in Revit, it reads element and type parameters across multiple categories without slowing down your active session.

- **Elements tab:** Collect instances or types across model and annotation categories by scope (Whole model, Active view, or Current selection). Customize visible parameter columns with an intuitive column picker, search and filter cell data, stage edits inline with visual tints, and navigate directly to Revit geometry using Select, Show, Isolate, or Section Box.
- **Family & Type selector:** Change family types directly in the grid using a validated dropdown of types permitted by `GetValidTypes()`, committing changes safely via `ChangeTypeId`.
- **Rooms & Spaces tab:** Inspect rooms and MEP spaces with room number, name, level, phase, area, and department. Easily identify unplaced or redundant rooms, and plan new unplaced rooms via Excel import.
- **Excel round-trip with 3-way Import Preview:** Export visible rows and columns to `.xlsx` workbooks structured with one worksheet per category. When importing, an interactive preview analyzes every change, categorizing cells into matched, modified, conflicting, and problematic rows before staging changes into the grid.
- **Schedules tab:** Reserved for future releases to allow direct round-tripping of Revit Schedule Views.

## When to use it

- Auditing parameters across thousands of model elements simultaneously without creating temporary Revit schedules.
- Batch-updating element parameters (e.g. Comments, Marks, Finishes, Fire Ratings) across multiple categories in a single interface.
- Changing family types across multiple placed instances in bulk.
- Sending clean parameter sheets to consultants or quantity surveyors via Excel, then importing updated data with full conflict detection.
- Pre-planning unplaced rooms and department allocations from an architectural program spreadsheet before modeling begins.
- Locating, isolating, or section-boxing specific elements in 3D views during model audits.

## Step by step

### Elements Tab

1. Open **Bainona → Parameters → Data Link**. The window opens modelessly, allowing you to interact with Revit while keeping Data Link open.
2. Select your collection **Scope**:
    - **Whole model:** Collects all elements in the active project.
    - **Active view:** Restricts collection to elements visible in your current Revit view.
    - **Current selection:** Operates only on elements currently selected in Revit. (If you launch Data Link with elements preselected, it defaults to this scope).
3. Choose row mode:
    - **Instances:** Displays placed element instances.
    - **Types:** Displays all family types belonging to the selected categories, whether placed in the model or unused.
4. Filter and select categories:
    - Browse or search the category tree on the left. Toggle **Hide Unchecked** to collapse unused categories.
    - Tick the target categories, then click **Load rows**.
5. Configure displayed parameter columns:
    - Click **Columns…** in the toolbar to open the Column Chooser dialog.
    - Search for parameters across instances and types. Tick desired parameters and use **Up** / **Down** to arrange column order.
    - Fixed identification columns (**Element ID**, **Category**, **Family**, **Type**) always stay pinned to the left.
    - Click **OK** to reload the table with chosen columns.
6. Edit parameter values in the grid:
    - Double-click any writable cell or press <kbd>Enter</kbd> to begin editing. Press <kbd>Enter</kbd> or <kbd>Tab</kbd> to stage the edit, or <kbd>Esc</kbd> to cancel.
    - Edited cells are highlighted in an accent tint (`BrandAccentSoft`).
    - Copy and paste single-column data from Excel using <kbd>Ctrl</kbd>+<kbd>V</kbd>.
    - Read-only cells (formula-driven, controlled by global parameters, or read-only built-in parameters) are greyed out; hover over any disabled cell to view the exact lock reason.
    - In the **Type** column, select from the dropdown to stage a family type swap.
7. Locate elements in Revit:
    - Tick one or more instance rows in the grid.
    - **Select:** Highlights the ticked elements in Revit's active selection.
    - **Show:** Focuses and zooms to the elements in Revit.
    - **Isolate:** Temporarily isolates the elements in the active view (using temporary hide/isolate).
    - **Section Box:** Creates or updates a dedicated non-template 3D view named `Data Link`, fitting the 3D section box tightly around the selected elements plus a 1-foot clearance buffer.
8. Commit changes:
    - Review the staged edit count in the status bar.
    - Click **Apply** to execute writes to Revit.
    - Click **Clear edits** to discard staged changes and restore current Revit model values.

---

### Rooms & Spaces Tab

1. Switch to the **Rooms & Spaces** tab.
2. Filter rooms by phase and status (Placed, Unplaced, Redundant).
3. Inspect and edit room attributes: Number, Name, Department, Comments, and custom shared parameters.
4. To create new unplaced rooms from Excel:
    - Export the rooms table to Excel.
    - Add new rows in Excel leaving the **Element ID** column completely blank, while filling in **Room Name**, **Number**, and **Phase**.
    - Import the spreadsheet: Data Link identifies rows without IDs as candidate new unplaced rooms and validates that the Number + Name combination does not already exist.
    - Click **Apply** to generate the unplaced rooms in the project database.

---

### Excel Round-Trip & Import Preview

1. In Data Link, configure your filtered view and columns.
2. Click **Export Excel…**:
    - Choose a destination `.xlsx` file.
    - Data Link exports the visible, filtered rows into an Excel workbook formatted with one worksheet per Revit category.
    - A hidden `_meta` sheet stores model identity tokens (`CreationGUID`, central model path) to ensure the file is not accidentally imported into the wrong project.
3. Edit parameter values in Microsoft Excel. Do not modify or clear key identifier columns (Element ID, Unique ID).
4. In Data Link, click **Import Excel…** and select the modified workbook:
    - The **Import Preview** dialog opens before any data is staged into the Revit grid.
    - The summary banner categorizes changes: *Matched Rows*, *Rows Not Found*, *Cells to Change*, *Cells Unchanged*, *Conflicts*, and *Problems*.
    - The preview table highlights changes:
        - **Green (Update):** Writable cell with a valid typed value.
        - **Amber (Conflict):** Value was modified in Revit after the Excel export occurred (choose whether to keep Revit or take Excel).
        - **Red (Problem):** Blocked change (value violates unit format, attempts to write a read-only parameter, assigns conflicting type values, or element is owned by another user).
    - Toggle **Blank cells clear values** (default is off, preventing blank Excel cells from unintentionally wiping Revit parameters).
5. Click **Stage changes** to push valid updates into the Data Link grid, review them, and click **Apply** to write to Revit.

---

### Saved Profiles

- Save complex scope, category selections, and column layouts into reusable JSON profiles stored in `%APPDATA%\Bainona\data_link\profiles\`.
- Export profiles to share standardized auditing views with team members or store them on the office network.

## Options

| Option / Control | Location | Description |
|:---|:---|:---|
| **Scope** | Elements header | `Whole model`, `Active view`, or `Current selection`. Determines which elements are collected. |
| **Row Mode** | Elements header | `Instances` (placed instances) or `Types` (all project family types in selected categories). |
| **Columns…** | Toolbar | Opens the parameter chooser dialog to add, remove, and reorder parameter columns. |
| **Select / Show** | Toolbar | Highlights or zooms to ticked elements in the active Revit view. |
| **Isolate** | Toolbar | Applies temporary view isolation to ticked elements in the active view. |
| **Section Box** | Toolbar | Generates or updates a dedicated 3D view (`Data Link`) cropped tightly to ticked geometry. |
| **Blank cells clear values** | Import Preview | When checked, empty Excel cells clear Revit parameter values. When unchecked, empty cells are ignored. |
| **Apply** | Footer | Commits all staged grid edits to Revit in verified 100-element transactions. |
| **Clear edits** | Footer | Discards all in-memory staged edits and returns to active model values. |

## Safety & Undo

- **Modeless Lifecycle & Singleton Safety:** Only one instance of Data Link can run at a time per Revit session. Launching Data Link while it is open brings the existing window to the foreground without duplicating collectors or event subscriptions. If Revit is reloaded or the project document is closed, Data Link unhooks cleanly and closes its window.
- **Identity Integrity:** Elements are strictly resolved by Revit `UniqueId` rather than element names or Marks. Parameter writes resolve strictly by built-in ID, shared parameter GUID, or ParameterElement definition—never by fuzzy name lookups (`LookupParameter`).
- **Typed Unit Handling:** Numerical quantities are parsed with Revit's `UnitFormatUtils.TryParse` against active document units before writing. Values whose display strings have not changed are never written, preventing cumulative rounding drift.
- **Type Parameter Warning:** When editing a type parameter from an instance row, Data Link warns that modifying the value affects all instances of that type across the project.
- **Transactional Chunks & Undo:** Apply operations run inside a single parent `TransactionGroup` ("Data Link") with sub-transactions batched at 100 elements. If a failure occurs on one element, that sub-transaction is rolled back while independent batches commit. Pressing <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit rolls back the entire Apply operation in a single undo step.
- **Worksharing Protection:** Before writing, Data Link checks `WorksharingUtils.GetCheckoutStatus`. Elements checked out by another team member are skipped and reported in the completion log without crashing the batch.

## Notes & limits

- **Modeless Focus:** External events are queued to Revit when you click Apply or model navigation buttons. If Revit is in an active command or modal dialog, Data Link displays `"Revit is busy — try again"`.
- **Schedules Tab:** Direct round-tripping of Revit Schedule Views is reserved for Phase 5.
- **Linked Models:** In v1, Data Link edits elements in the host project only. Reading parameters from linked RVT models arrives in Phase 6.
- **Nongraphic Elements:** Annotation elements, view templates, and unplaced rooms cannot be isolated or section-boxed in 3D views.
