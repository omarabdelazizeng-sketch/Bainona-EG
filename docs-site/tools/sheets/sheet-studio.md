# Sheet Studio

Manage, create, revise, and batch-export sheets from a single unified workspace.

!!! info "At a glance"
    - **Ribbon:** Bainona → Sheets → Sheet Studio
    - **Use it to:** stage and batch-edit sheet numbers and parameters, manage placeholders, assign revisions in a matrix, plan new sheets, and export to PDF/CAD/BIM formats with AutoCAD clean-up and issue registers
    - **Revit:** 2022 – 2026

## What it does

Sheet Studio combines sheet creation, editing, revisions, and multi-format publishing into one centralised environment. From four dedicated tabs—Sheets, Placeholders, Revisions, and Export—you can stage inline edits for sheet numbers and parameters with collision-safe two-pass renumbering, batch-transform names with live previews, plan new sheets from template layouts or unplaced views, convert placeholders natively while keeping their identities, review and assign project revisions in a visual sheet-by-revision matrix, and export drawing packages across PDF, DWG, DGN, DWF, NWC, IFC, images, and Excel schedules into a customizable folder structure complete with AutoCAD clean-up and automated drawing issue logging.

## When to use it

- When auditing, renumbering, or modifying sheet parameters across dozens of sheets with live conflict validation before writing to the model
- When importing or exporting sheet metadata to Excel for round-trip parameter editing
- When creating new drawing packages from template sheets, unplaced views, level-based plans, or placeholder lists
- When converting placeholder sheets into real sheets while retaining their original element IDs and metadata
- When assigning or removing project revisions across multiple sheets in a matrix view
- When exporting publication sets across multiple formats (PDF, DWG, DGN, DWF, NWC, IFC, images) into organized folder hierarchies
- When producing formal drawing issue packages that require an automated, immutable `Issue Register.xlsx`

## Step by step

### Sheets

The **Sheets** tab provides a searchable, editable grid of all non-placeholder sheets in the active model. Changes are staged in memory with tinted cells, allowing you to review renumbering and parameter edits before committing.

<figure markdown>
  ![The Sheets tab](../../assets/tools/sheets/sheet-studio/sheets.png){ loading=lazy }
  <figcaption>The Sheets tab — stage cell edits, modify names, manage sheet sets, and plan new sheets. Click to zoom.</figcaption>
</figure>

1. Open **Bainona → Sheets → Sheet Studio**. The window opens to the **Sheets** tab.
2. Filter the sheet list using the sidebar on the left:
    - **Search:** Type text to filter instantly by sheet number, sheet name, or any visible parameter column.
    - **View/Sheet Sets:** Tick one or more sets to isolate their member sheets (OR logic).
    - **Group by:** Choose a grouping parameter (e.g. Discipline, Sheet Series) from the dropdown and tick specific values.
    - **Current Revision / Title Block:** Filter sheets by assigned revision or loaded title block family.
    - **Checks:** Isolate sheets with warnings, such as hidden whitespace or control characters (e.g. `U+001F`).
    - Click **Reset all** to clear active filters and restore the full sheet list.
3. Choose which parameters to display in the grid:
    - Click **Columns…** on the toolbar to open the parameter chooser.
    - Tick any project, shared, or built-in sheet parameter to add it as an editable column.
    - Column choices persist in your workstation settings across sessions.
4. Edit sheet numbers and parameters directly in the grid:
    - Double-click a cell or begin typing to enter edit mode. Press <kbd>Enter</kbd> to stage the edit or <kbd>Esc</kbd> to cancel.
    - Staged cells are highlighted with an accent tint.
    - Number swaps (e.g. swapping `A-101` and `A-102`) are resolved safely through two-pass renumbering without intermediate conflicts.
    - If a number conflicts with an existing sheet in the same collection, the cell turns red with a descriptive tooltip, and **Apply** is blocked until resolved.
    - Use <kbd>Ctrl</kbd>+<kbd>D</kbd> or right-click **Fill down** to copy a value down across selected cells in a column. You can also paste copied data directly from Excel.
5. Batch-modify sheet numbers and names:
    - Tick one or more sheets and click **Modify Names…**.
    - Switch between **Find & Replace**, **Prefix & Suffix**, or **Token builder** (`{Sheet Number}`, `{Sheet Name}`, `{#}` auto-counter with start/step/padding, or custom parameters).
    - Review the live before-and-after table and conflict warnings, then click **OK** to stage the generated names into the grid.
6. Swap title blocks on selected sheets:
    - Tick the target sheets in the grid.
    - Click **Title Block ▾** on the toolbar and select a loaded title block type. All title block instances on the ticked sheets are staged for replacement.
7. Duplicate existing sheets:
    - Tick one or more sheets and click **Duplicate…**.
    - Specify the number of copies (1 to 10) and configure options: duplicate views with detailing, keep placed legends, keep placed schedules, copy additional revisions, and duplicate title block parameter values.
8. Delete unneeded sheets:
    - Tick the sheets to remove and click **Delete**.
    - A confirmation dialog displays the sheets and lists any placed views that will become unplaced. Optionally check **Delete placed views** if the views themselves should be removed from the project.
9. Perform Excel round-trip editing:
    - Click **Export Excel** to save the currently visible sheets and displayed parameter columns into an `.xlsx` workbook.
    - Edit sheet names and parameter values in Excel (the key metadata column is locked to prevent mismatches).
    - Click **Import Excel** and select the edited file. Changed cells are staged in the grid with an import summary dialog detailing the changes.
10. Manage View/Sheet Sets:
    - Click **Sets ▾** on the toolbar to access set management options.
    - Choose **Save ticked as new set…** to create a new `ViewSheetSet` from ticked sheets.
    - Use **Add ticked to set…** or **Remove ticked from set…** to modify existing sets, or **Delete set…** to delete an obsolete set.
11. Plan and batch-create new sheets:
    - Click **New Sheets…** on the toolbar to open the sheet creation wizard.
    - Select a source method:
        - **Template Sheet:** Pick an existing sheet as a layout template. Optionally check **One sheet per level** to generate plans across chosen levels.
        - **Views:** Browse unplaced model views; ticking views plans one sheet per view.
        - **Excel:** Import a sheet list from a spreadsheet template.
        - **Placeholders:** Specify a count, number prefix, start number, step, and name to create placeholder rows.
    - Configure numbering rules (prefix, start, step, padding) and title block type.
    - Verify the live preview table (rows with number collisions turn red) and click **Create sheets**.
12. Commit changes:
    - Click **Apply** in the footer to write all staged edits (renumbers, parameter updates, title block swaps) to Revit in a single transactional step.
    - Click **Clear Edits** at any time to discard all staged edits and return to model values.

!!! warning "Staged edits must be applied or cleared first"
    You cannot run **Export**, **New Sheets…**, **Duplicate…**, **Convert Ticked…**, or **Import Excel** while uncommitted edits are staged in the grid. Either click **Apply** to write them to the model or click **Clear Edits** to discard them.

!!! tip "Excel import ignores blank cells by default"
    When importing an Excel file, blank cells are treated as "no change" to prevent accidental clearing of existing Revit parameters. If you intentionally want blank cells in Excel to wipe Revit parameter values, tick **Blank cells clear values** in the import dialog.

!!! note "Revit 2025 sheet collections"
    In Revit 2025 and newer, Revit allows duplicate sheet numbers across different Sheet Collections. Sheet Studio is collection-aware: it permits matching numbers in distinct collections and only flags duplicate number errors when sheets reside within the same collection or outside collections.

---

### Placeholders

The **Placeholders** tab lists all placeholder sheets currently in the project. Placeholders reserve sheet numbers in schedules and sheet lists without loading title blocks or viewports.

<figure markdown>
  ![The Placeholders tab](../../assets/tools/sheets/sheet-studio/placeholders.png){ loading=lazy }
  <figcaption>The Placeholders tab — batch-create placeholders and convert them to real sheets with title blocks. Click to zoom.</figcaption>
</figure>

1. Click the **Placeholders** tab at the top of the window.
2. Create new placeholder sheets:
    - Click **Add…** on the toolbar.
    - Enter the count, sheet number prefix, starting number, increment step, and default sheet name.
    - Click **Create** to add the placeholders to the model.
3. Manage existing placeholders:
    - Tick placeholder rows in the grid (use <kbd>Shift</kbd>+click for range selection or the header checkbox).
    - Click **Duplicate** to produce copies of selected placeholders.
    - Click **Delete** to permanently remove selected placeholders from the project.
4. Convert placeholders into real sheets:
    - Tick the placeholders you want to convert.
    - Click **Convert Ticked to Sheets…** to open the conversion dialog.
    - Select the target **Title Block** family and type.
    - Optionally pick a **Template sheet** to copy placed viewports, legends, schedules, or notes from an existing sheet onto the new sheets.
    - Click **Convert**. The tool converts the placeholders in place and reopens Sheet Studio on the Sheets tab with the newly converted sheets ticked and highlighted.

!!! note "Native element conversion preserves identities"
    Conversion uses Revit's native `ViewSheet.ConvertToRealSheet()`. Unlike tools that delete and recreate sheets, this preserves the sheet's original `ElementId`, `UniqueId`, parameter values, and View/Sheet Set memberships.

---

### Revisions

The **Revisions** tab provides a central matrix for managing project revisions and sheet revision sequences without navigating sheets individually.

<figure markdown>
  ![The Revisions tab](../../assets/tools/sheets/sheet-studio/revisions.png){ loading=lazy }
  <figcaption>The Revisions tab — project revisions list and sheet-by-revision matrix with cloud and issued locks. Click to zoom.</figcaption>
</figure>

1. Click the **Revisions** tab.
2. The left pane displays all project revisions in order:
    - Columns show Sequence, Revision Number/Label, Date, Description, and Issued status.
    - Click **New Revision…** to create a new revision in the model, filling in Description, Date, Issued to, and Issued by.
3. Inspect and edit revision assignments in the matrix on the right:
    - Each row represents a sheet, and each column represents a project revision.
    - **Additional revisions (`✓`):** Click any editable cell to stage adding or removing that revision on the sheet. The cell turns tinted with an accent background.
    - **Cloud-based revisions (`●`):** A circle icon indicates that a revision cloud associated with that revision is placed on the sheet. These cells are locked with a lock icon.
    - **Issued revisions:** Revisions marked as Issued in the project are locked and cannot be added or removed.
4. Batch-assign revisions to multiple sheets:
    - Tick target sheets in the matrix grid.
    - In the toolbar above the matrix, pick a revision from the dropdown and click **Add** or **Remove**.
5. Review the **Current Rev** column:
    - As you stage additions or removals, the **Current Rev** column updates live to reflect what will appear in each sheet's title block.
6. Commit revision changes:
    - Click **Apply** in the footer to commit all staged revision assignments to the model.
    - Click **Clear Edits** to discard staged revision changes.

!!! warning "Revision clouds cannot be removed in the matrix"
    Cells displaying `●` indicate revisions driven by revision clouds placed directly on the sheet or its viewports. Revit requires that the revision cloud itself be deleted from the drawing before the revision can be unassigned from the sheet.

!!! tip "Additional revisions vs clouds"
    Revit permits a sheet to have both a revision cloud and an additional revision entry for the same revision sequence. A `✓` without a lock indicates that the revision is assigned through the sheet's *Revisions on Sheet* table.

---

### Export

The **Export** tab is a high-volume multi-format publisher. It handles file naming, folder generation, PDF combining, DWG xref management, AutoCAD clean-up, and automated drawing issue registration.

<figure markdown>
  ![The Export tab](../../assets/tools/sheets/sheet-studio/export.png){ loading=lazy }
  <figcaption>The Export tab — multi-format export queue, live naming preview, Folder Tree, and Issue Register settings. Click to zoom.</figcaption>
</figure>

1. Click the **Export** tab.
2. Choose the source items to export:
    - Select **Sheets** to export sheets from the project (shares the filters and ticks from the Sheets tab).
    - Select **Views** to export printable non-sheet views (floor plans, ceiling plans, 3D views, elevations, and sections) or schedules.
3. Select desired output formats in the right-hand settings panel:
    - **PDF:** Configurable as single files or combined packages.
    - **DWG:** AutoCAD drawings with export setup and xref options.
    - **DGN:** MicroStation export setups and xref settings.
    - **DWF:** Autodesk DWF format with image quality controls.
    - **Images:** High-resolution raster images (PNG, JPG, TIFF) at 150, 300, or 600 DPI.
    - **NWC:** Navisworks cache models from 3D views.
    - **IFC:** Industry Foundation Classes models from 3D views (IFC4 or IFC2x3 CV2.0).
    - **Schedules → Excel:** Multi-tab Excel workbook (`<model> Schedules <yyyy-MM-dd>.xlsx`) containing placed or standalone schedules.
4. Configure PDF and DWG export options:
    - **PDF modes:**
        - **One file per sheet:** Creates individual PDF files.
        - **One combined file:** Merges all exported sheets into a single PDF.
        - **Combined, grouped by:** Merges sheets into separate PDFs based on a parameter (e.g. Discipline or Package).
        - Set **Colour** (Color, Grayscale, Black Lines), **Raster quality**, and toggle the four hide options (crop boundaries, scope boxes, reference planes, unreferenced view tags).
    - **DWG options:** Select a saved export setup and choose whether to export views on sheets and links as external references (xrefs).
5. Enable AutoCAD clean-up for DWG exports:
    - **Viewport frames to non-plot layer:** Moves paper-space viewport boundary lines to `G-ANNO-NPLT` (set to Plot = No, Off).
    - **Delete entities wholly outside title block:** Removes rogue annotations or elements outside the sheet border in paper space.
    - When clean-up runs, image and xref paths are automatically converted to relative paths (`.\<filename>`).
6. Customise file naming rules:
    - Use the token chips under **File Naming** to construct the output pattern (e.g. `{Sheet Number} - {Sheet Name}`).
    - Click **+ Add token ▾** to insert tokens such as `{Current Revision}`, `{Revision Date}`, `{Project Number}`, `{Project Name}`, `{yyyy}`, `{MM}`, `{dd}`, or custom parameter values.
    - Tokens can be clicked to remove (`×`) or edited directly in the template box.
    - Check the live **Preview** box to see how names resolve.
    - To override a specific file name, double-click the **File Name** cell in the queue grid. Right-click to restore token naming.
7. Set output destinations and folder hierarchy:
    - Specify the **Issue root folder** (supports `{yyyy}`, `{MM}`, `{dd}` date tokens).
    - Click **Folder Tree…** to open the Folder Tree designer. You can create subfolders (e.g. `01 CAD`, `02 PDF`, `05 Models`), configure format routing defaults, and drag specific files into custom folders.
    - Toggle **Subfolder per format** for standard folder separation.
    - Choose an **Existing files** policy: *Overwrite*, *Skip existing*, or *Add (2) suffix*.
8. Configure drawing issue logging:
    - Tick **Record this export as an issue**.
    - Enter the **Purpose** (e.g. *Tender*, *Construction*, *For Approval*) and the **Issued to** recipient.
    - When exported, files are placed in an issue subfolder (`<yyyy-MM-dd> <Purpose> (<issue_id>)`), an immutable JSON manifest is logged under `_register/issues/`, and `Issue Register.xlsx` is automatically generated or updated.
9. Save or load export profiles:
    - Under **Profile**, use **Save**, **Save As…**, or **Delete** to store your complete export configuration (formats, PDF options, naming patterns, folder tree, and issue settings) for recurring issue cycles.
10. Run the export:
    - Review the queue table. Any rows with destination collisions or paths exceeding Windows limits appear in red and disable the export button until resolved.
    - Click **Export N files**. The main window closes and a dedicated modal progress window appears.
    - The progress dialog displays file-by-file status, percentage, elapsed time, and estimated time remaining.
    - To halt the export safely, click **Cancel after this file**. The tool finishes the currently exporting file, cleanly skips the remaining queue, and preserves already exported files.
    - Once finished, Sheet Studio reopens, displaying the status of each file in the queue and offering to open the export folder.

!!! note "Navisworks Exporter required for NWC"
    NWC export requires the Autodesk Navisworks Exporter utility to be installed. If the exporter is missing, the NWC option is disabled and an explanatory tooltip is shown.

!!! warning "3D views required for NWC and IFC"
    NWC and IFC exports operate strictly on 3D views. If sheets or 2D views are queued with NWC or IFC enabled, their status displays "Not supported for this format" and they are skipped without failing the rest of the batch.

!!! caution "AutoCAD clean-up safeguards"
    AutoCAD post-processing requires a full, licensed installation of AutoCAD (AutoCAD LT is not supported). To prevent data loss:
    - It operates on a temporary scratch copy and only overwrites the export file if AutoCAD reopens and verifies the drawing cleanly.
    - It refuses to delete entities if the drawing units differ from the title block outline.
    - It refuses to delete if more than 10% of entities would be removed.

!!! warning "Windows path length limit (260 characters)"
    Before creating files, Sheet Studio's path planner checks the full path length of every primary file and its DWG companions (xrefs and raster images). If any path would exceed 260 characters, the row turns red with a "Too long" warning and blocks export before any files are generated.

---

## Notes & limits

- **Tool version:** 1.0.0.0 (`pending test`). All phases and features reflect the completed build and will be verified in production Revit environments.
- **Legacy tools:** Sheet Creator and Sheet Manager remain available on the ribbon in `col1.stack` during testing and will be retired once Sheet Studio is fully validated.
- **Revit versions:** Fully supported on Revit 2022 through 2026. Newer features (such as Sheet Collections in Revit 2025+ and revision cloud IDs in Revit 2023.1+) are capability-checked and degrade gracefully in earlier Revit versions.
- **No virtual printer required:** PDF export uses Revit's native `Document.Export(..., PDFExportOptions)` API introduced in Revit 2022. No external PDF printers or PDF driver installations are needed.
- **Worksharing safety:** Before writing edits or deleting elements, Sheet Studio checks worksharing ownership. Any sheet, title block, or revision owned by another user is skipped and listed in the detailed results report, allowing other independent modifications to commit.
- **Failure isolation:** Independent row operations (parameter updates, title block changes, sheet deletions) run inside separate sub-transactions. If an error occurs on one sheet, only that sheet is rolled back, and the remaining sheets commit. Coupled operations (such as two-pass renumbering) roll back as a complete set if a collision occurs.
- **Issue Register lock handling:** If `Issue Register.xlsx` is open in Microsoft Excel when an export completes, the exported drawing files and the immutable JSON manifest are still written successfully. The tool displays an amber notice: `Issue Register.xlsx is open in Excel — it will update on the next issue`. The register will automatically synchronize on the subsequent issue run.
- **DWG companions:** When exporting DWGs with xrefs enabled, companion xref drawings and raster images are tracked by the engine and shared across sheets where applicable. Companion files are never renamed to ensure CAD drawing links remain intact.
