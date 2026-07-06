# View Manager

Batch-edit view properties across the entire model in a spreadsheet-style grid — every
view, every editable property, one bulk transaction.

!!! info "At a glance"
    - **Ribbon:** Bainona → Views → View Manager
    - **Use it to:** batch-edit view properties, rename views, and export/import a view audit
    - **Revit:** 2022 – 2026

## What it does

View Manager lists **every view in the model** — plans, elevations, sections, sheets,
schedules, legends, everything — in one grid, with each editable property as a column:
**Detail Level, Discipline, View Scale, View Template, Visual Style, Title on Sheet, Crop
View, Crop Region Visible, Annotation Crop, Section Box, Scope Box, Far Clipping.**

Edit any cell and the row picks up a gold **modified dot**; the status bar tracks how many
changes are pending. Nothing touches the model until you click **Apply Changes**, which
commits every pending edit in a single undo-able transaction. Alongside batch editing, the
toolbar also offers **Rename** (with a live preview), and **Export/Import CSV** for
round-tripping the whole table.

## When to use it

- Standardizing Detail Level, Discipline, or Visual Style across many views at once
- Assigning view templates to a batch of views without opening each one
- Bulk-renaming a set of views with a shared prefix or suffix
- Auditing every view's settings — export to CSV/spreadsheet, review, and re-import changes

## The window

<figure markdown>
  ![The View Manager window](../../assets/tools/views/view-manager/dialog.png){ loading=lazy }
  <figcaption>Every view in the model with its editable properties as columns. Type-filter pills sit above the grid; the status bar tracks selection and pending changes. Click to zoom.</figcaption>
</figure>

- **Toolbar:** Reload · ✓ All (select all) · ✗ None (deselect) · Rename… · Export CSV ·
  Import CSV, plus a search box
- **Type-filter pills:** All · 3D · Floor Plan · Ceiling Plan · Section · Elevation ·
  Detail · Drafting · Legend · Schedule · Sheet
- **Columns:** View Name · Type · Annotation Crop · Associated Level · Crop Region Visible ·
  Crop View · Detail Level · Discipline · Scope Box · Section Box · Title on Sheet ·
  View Scale · View Template · Visual Style · Far Clipping
- **Status bar:** Selected / Total / Modified / Pending Apply counts

## Step by step

### Batch-editing properties

1. Open **Bainona → Views → View Manager**.
2. Narrow the list with a **type-filter pill** and/or the **search box** if needed.
3. Edit any cell directly in the grid — dropdowns for Detail Level, Discipline, View
   Scale, View Template, Visual Style, and the Yes/No columns; free text for Title on
   Sheet. A gold dot marks each edited row.
4. Repeat across as many rows as you like — the status bar's **Pending Apply** count
   tracks every outstanding change.
5. Click **Apply Changes** to commit everything in one transaction.

### Renaming views

1. Select one or more rows in the grid.
2. Click **Rename…**. For a single view, edit the name directly with a live preview; for
   multiple views, set a **Prefix** and/or **Suffix** applied to each original name.
3. Confirm — the rename runs in its own transaction and the grid refreshes.

### Exporting / importing a view audit

1. Click **Export CSV** to save every view and column to a spreadsheet.
2. Edit the CSV in Excel (or any spreadsheet tool) — editable columns are Detail Level,
   Discipline, View Scale, View Template, Visual Style, Title on Sheet, Annotation Crop,
   Crop View, Crop Region Visible, Section Box, Scope Box, and Far Clipping.
3. Click **Import CSV** and pick the file. Rows are matched by **View Name**; matched rows
   are marked dirty just like a manual edit — nothing is written until you click
   **Apply Changes**.

## Notes & limits

!!! tip "Reload discards pending changes"
    **Reload** re-reads the model from scratch and will ask you to confirm if you have
    unsaved edits — it's the way back if you want to discard everything and start over.

!!! note "Sheets, Schedules, and Legends"
    Some columns (Detail Level, Discipline, and others) don't apply to every view type.
    Applying a change to a Sheet, Schedule, or Legend that doesn't support it is caught
    and reported per-row — it doesn't abort the rest of your batch.

- **Apply Changes** runs as **one bulk transaction** — a single Undo reverts every change
  from that Apply.
- CSV import only updates the **editable** columns listed above; `View Name` is the match
  key and other read-only columns (Type, Associated Level) are ignored on import.
- On the roadmap: **saving and loading V/S (Visibility/Graphics) sets** directly from the grid.
