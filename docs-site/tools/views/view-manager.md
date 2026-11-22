# View Manager

Batch-edit view properties across the entire model in a spreadsheet-style grid. Manage view templates, transfer visibility settings between templates, and standardize plan view ranges across multiple views and templates simultaneously.

!!! info "At a glance"
    - **Ribbon:** Bainona → Views → View Manager
    - **Use it to:** batch-edit view properties, rename views, export/import view audits, manage view templates, transfer template settings, and batch-edit plan view ranges
    - **Revit:** 2022 – 2026

!!! warning "Pending live Revit verification"
    The **View Templates**, **Template Transfer**, and **View Range** tabs were implemented overnight (v1.1.1.0) and pass all offline logic test suites and WPF rendering checks. Live verification in Autodesk Revit is pending. Always test template modifications and batch view range updates on a disposable project copy first.

## What it does

View Manager provides a central command station for all view settings in Autodesk Revit. Operating across four dedicated tabs—**Views**, **View Templates**, **Template Transfer**, and **View Range**—it lets you audit and modify view settings across the entire model in bulk without opening views individually.

- **Views Tab:** Displays every view in the model (plans, elevations, sections, sheets, schedules, legends) in an editable grid. Edit View Scale, Detail Level, Discipline, View Template, Visual Style, Title on Sheet, Crop boundaries, Annotation Crop, Section Box, Scope Box, and Far Clipping. Includes live batch renaming and CSV round-trip export/import.
- **View Templates Tab:** Inspect and edit all View Templates in the project. Rename templates, duplicate them, edit Scale, Detail Level, and Discipline inline, and delete obsolete templates with safety guards that report how many views are assigned to them.
- **Template Transfer Tab:** Transfer specific settings (Model Categories, Annotation Categories, Filters, Scale, Discipline, etc.) from a source View Template to multiple compatible target templates with preview validation.
- **View Range Tab:** Batch-edit primary range (Top, Cut Plane, Bottom) and View Depth across all Plan Views and Plan View Templates. View Range values display in millimeters or project units, with live validation that blocks invalid planes.

## When to use it

- Standardizing Scale, Detail Level, or Discipline across dozens of views before a drawing issue.
- Assigning view templates to newly created views without hunting through the Project Browser.
- Auditing every view in the model via CSV export to Excel and re-importing parameter modifications.
- Duplicating or cleaning up View Templates across project disciplines.
- Copying updated filter overrides or category visibility from an architectural template to structural or MEP templates.
- Correcting cut planes and view depths across all floor levels (e.g. standardizing cut plane at $1200\text{ mm}$ and bottom at $0\text{ mm}$).

## Step by step

### Views Tab

<figure markdown>
  ![The View Manager window](../../assets/tools/views/view-manager/dialog.png){ loading=lazy }
  <figcaption>The Views tab — type-filter pills, editable property columns, and status bar. Click to zoom.</figcaption>
</figure>

1. Open **Bainona → Views → View Manager**. The window opens to the **Views** tab.
2. Narrow the list using the **type-filter pills** (All, 3D, Floor Plan, Ceiling Plan, Section, Elevation, Detail, Drafting, Legend, Schedule, Sheet) or the search box.
3. Edit cells directly in the grid:
    - Use dropdowns for View Scale, Detail Level, Discipline, View Template, Visual Style, and Yes/No toggles.
    - Type free text for **Title on Sheet**.
    - A gold dot marks each modified row, and the status bar tracks pending changes.
4. Batch-rename views:
    - Select one or more rows and click **Rename…**.
    - Enter a **Prefix** and/or **Suffix**, or edit the name directly with a live preview. Click **OK** to stage the rename.
5. Export or import view audits:
    - Click **Export CSV** to save all visible views and properties to a spreadsheet.
    - Edit properties in Excel and click **Import CSV** to stage updates back into the grid (matched by View Name).
6. Click **Apply Changes** in the footer to commit all staged edits in a single undoable transaction.

---

### View Templates Tab

1. Click the **View Templates** tab.
2. All project View Templates are listed with their Type, View Count, Scale, Detail Level, and Discipline.
3. Edit template properties:
    - Edit template **Name**, **Scale**, **Detail Level**, and **Discipline** directly in the grid.
4. Duplicate templates:
    - Tick one or more templates and click **Duplicate**.
    - New copies are generated with `(Copy)` appended to their names.
5. Delete templates:
    - Tick the templates you wish to remove and click **Delete**.
    - If a template is currently assigned to views, View Manager flags it with an inline prompt: *"Also remove from N views"*. You must check this consent box to stage the deletion.
6. Click **Apply Changes** to commit template creations, renames, and deletions.

---

### Template Transfer Tab

1. Click the **Template Transfer** tab.
2. Select your **Source Template** from the dropdown.
3. Select which setting categories to transfer:
    - Model Categories V/G, Annotation Categories V/G, Analytical V/G, Import Categories V/G.
    - View Filters (choose Filter Mode: *Replace*, *Merge*, or *Union*).
    - Other settings: Model Display, Detail Level, Discipline, View Scale, Sun Path, Shadows.
4. In the target list, tick all compatible View Templates you want to receive these settings.
5. Review the live before-and-after preview for each target template.
6. Click **Transfer Settings** to execute the transfer across all selected templates.

---

### View Range Tab

1. Click the **View Range** tab.
2. Choose to display **Plan Views** or **Plan View Templates**.
3. The grid displays all plan views/templates with their four range planes:
    - **Top Clip Plane:** Level and Offset.
    - **Cut Plane:** Level and Offset.
    - **Bottom Clip Plane:** Level and Offset.
    - **View Depth:** Level and Offset.
4. Offsets display in millimeters by default, or toggle **Project Units**.
5. Edit offsets directly in the grid, or tick multiple rows and use the toolbar to batch-set a plane offset across all selected views.
6. Template-controlled views:
    - If a view's View Range is locked by an assigned View Template, the row displays a lock icon and cells are read-only. Edit the parent View Template instead.
7. Validation:
    - View Manager validates geometric range rules in real time: Top must be $\ge$ Cut Plane, Cut Plane must be $\ge$ Bottom, and Bottom must be $\ge$ View Depth.
    - Invalid rows highlight in red with an explanatory tooltip and are blocked from committing.
8. Click **Apply Changes** to update all valid view ranges in Revit.

## Options

| Tab | Action / Control | Description |
|:---|:---|:---|
| **Views** | Type-Filter Pills | Filter view list by type (Plans, 3D, Sections, Elevations, Sheets, Legends, etc.). |
| **Views** | Rename… | Batch-rename selected views using prefix, suffix, or inline editing with live preview. |
| **Views** | Export / Import CSV | Round-trip view audit tables through external spreadsheets. |
| **View Templates** | Duplicate / Delete | Clone templates or delete unused templates with view-assignment protection. |
| **Template Transfer** | Setting Checkboxes | Pick which graphic categories (Model, Annotation, Filters, Scale) transfer. |
| **Template Transfer** | Filter Mode | `Replace` (overwrites filters), `Merge` (adds new filters), or `Union`. |
| **View Range** | Unit Toggle | Switches offset display between millimeters (`mm`) and active project units. |
| **View Range** | Batch Set | Sets Top, Cut, Bottom, or View Depth offset across all ticked rows. |
| **All Tabs** | Reload | Rereads active model state from scratch, prompting to discard uncommitted edits. |
| **All Tabs** | Apply Changes | Commits staged changes for the active tab in a single undoable transaction. |

## Safety & Undo

- **Single Undo Transaction:** Clicking **Apply Changes** commits all modifications on the active tab within one bulk transaction. Pressing <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit reverts every change from that Apply operation.
- **Template Deletion Consent:** A View Template assigned to views cannot be deleted accidentally; the tool requires explicit confirmation to unassign the template from dependent views.
- **View Range Geometric Sanity:** View Manager verifies that Cut Plane sits between Top and Bottom before sending values to Revit's `PlanViewRange` API, preventing Revit exception dialogs.
- **Unsupported View Guards:** Attempting to assign parameters that do not apply to specific view types (e.g. Detail Level on a Sheet or Schedule) is caught per row without aborting the rest of the batch.

## Notes & limits

- **Template-Controlled Properties:** Cells locked by an assigned View Template cannot be edited directly in the Views tab; assign a different template or adjust the template in the View Templates tab.
- **CSV Matching:** CSV import matches rows strictly by **View Name**. Read-only columns (View Type, Associated Level) are ignored during import.
- **Independent Tab Applies:** Apply Changes operates on the currently active tab. Switch tabs and apply each category independently.
