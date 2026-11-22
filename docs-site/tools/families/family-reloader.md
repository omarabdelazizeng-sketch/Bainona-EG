# Family Reloader

Reload one or more RFA families into many Revit projects in a single run, export project families to an organized library, audit family health and model performance, and batch-generate consistent 3D preview thumbnails.

!!! info "At a glance"
    - **Ribbon:** Bainona → Families → Family Reloader
    - **Use it to:** push updated families into several projects at once, export/load family libraries, audit family health, and batch-set 3D family thumbnails
    - **Revit:** 2021 – 2026

!!! warning "Pending live Revit verification"
    The **Family Library**, **Family Health**, and **Family Thumbnail** features were implemented overnight (v1.0.1.0) and pass all automated offline test suites. Live verification in Autodesk Revit is pending. Always test batch family operations on test folders and detached project copies first.

## What it does

Family Reloader is a comprehensive family asset management toolkit for Revit. Beyond batch-reloading families across open and closed projects, clicking **Library…** opens three specialized family utilities:

- **Batch Reload:** Reload multiple `.rfa` files into multiple closed `.rvt` project files or projects currently open in Revit. Workshared models are automatically synchronized, file-based models are saved and closed, and already-open models remain open.
- **Family Library:** Export all loadable families from the active project into categorized folder hierarchies (`<Folder>/<Category>/<Family>.rfa`), or browse external folders to load and update families with search and category filtering.
- **Family Health:** A non-destructive audit dashboard that inspects all families in the project. Flags unplaced families, unused family types, heavy in-place families, bloated families with >50 types, name collisions, and illegal Windows characters. Export complete health reports to Excel or select instances in Revit.
- **Family Thumbnail:** Batch-generate clean, standardized 3D shaded preview images for `.rfa` files across entire directories without annotations, reference planes, or awkward camera angles.

## When to use it

- Rolling out corporate family updates across multiple project models or project templates.
- Extracting all approved families from a completed project into a structured office library folder.
- Auditing a model before milestone submittals to identify unplaced families, in-place families, and naming discrepancies.
- Exporting a comprehensive Family Health report to Excel for BIM manager review.
- Cleaning up messy Windows Explorer thumbnails across a family library folder so preview icons look crisp, centered, and standardized.

## Step by step

### Batch Reload

!!! warning "It saves every project"
    For each project the tool saves (or syncs to central). Read-only files are detected and
    skipped automatically, but make sure you actually want the reload written to disk.

<figure markdown>
  ![The Family Reloader window](../../assets/tools/families/family-reloader/dialog.png){ loading=lazy }
  <figcaption>The Family Reloader window — add families on the left, target projects on the right, then reload. Click to zoom.</figcaption>
</figure>

1. Open **Bainona → Families → Family Reloader**.
2. Under **1 · Family Files (.rfa)**, click **Add Families** and select the `.rfa` files you wish to reload.
3. Under **2 · Projects (.rvt)**, add target projects:
    - Click **Add Files** to browse for closed `.rvt` models.
    - Click **Add Open** to include models already open in your current Revit session (tagged `[Open]`).
4. When the status bar indicates readiness, click **Reload Families**.
5. Review the pyRevit output panel report:
    - **OK:** Family existed and was updated with new parameter values and geometry.
    - **ADDED:** Family did not previously exist; it has been loaded fresh.
    - **SKIP:** Family was already identical, or project file is read-only.
    - **LOCKED:** Family is currently checked out by another user in a workshared model.
6. File-based models are saved/synced and closed automatically; open models stay open.

---

### Family Library

Click **Library…** in the Family Reloader window to open the Family Library dashboard.

#### Exporting to Library
1. In the Family Library window, ensure the **Export to Library** tab is active.
2. All loadable, editable families in the active project appear grouped by category with instance counts.
3. Filter by category, search by name, or use **Select All** / **Select None**.
4. Click **Browse…** and select a destination library folder.
5. Choose export options:
    - **Category subfolders:** When checked, saves families into subfolders by category (`<Folder>/<Category>/<Family>.rfa`). When unchecked, saves flat.
    - **Existing-file policy:** *Skip* (leaves existing files untouched), *Overwrite* (replaces existing files), or *Add date suffix* (`Family (YYYY-MM-DD).rfa`).
6. Click **Export Families**:
    - Family Reloader opens each family in memory, exports it cleanly via `SaveAs`, and closes it without modifying the active project document.
    - File names with non-ASCII or Arabic characters are preserved cleanly, and Windows-forbidden characters are sanitized.

#### Loading from Library
1. Switch to the **Load from Library** tab.
2. Browse to your library folder. Family Reloader scans all `.rfa` files recursively (ignoring `.0001.rfa` backup files).
3. The grid displays Family Name, Category, File Size, Last Modified Date, and whether the family is already loaded in the active model.
4. Filter by category or search by family name, tick the desired families, and click **Load Selected**.
5. Families update existing types or load fresh into the project in a single transaction.

---

### Family Health

Switch to the **Health** tab in the Family Library dialog to audit project families.

1. In the Family Library dialog, click the **Health** tab.
2. The top metric strip provides immediate counts:
    - **All:** Total loadable families in the model.
    - **Issues:** Total families with one or more audit findings.
    - **No Instances:** Families with 0 placed instances (purge candidates).
    - **Unused Types:** Families where one or more types have zero placed instances.
    - **In-Place:** In-place families (which degrade project performance and should be converted to loadable families).
    - **Many Types:** Families containing more than 50 types (candidates for type catalogs).
    - **Duplicates:** Families sharing similar names in the same category (e.g. `Desk`, `Desk (1)`, `Desk - Copy`).
    - **Invalid Chars:** Family names with Windows-forbidden characters that block disk export.
    - **Name = Type:** Families whose name exactly equals a type name in the same category.
3. Click any metric button or tick **Problems only** to isolate matching families in the grid.
4. Take action:
    - **Export to Excel…:** Saves a comprehensive 2-sheet audit workbook (`<model> Family Health <yyyy-MM-dd>.xlsx`) containing executive summary metrics and detailed per-family findings.
    - **Select Instances:** Tick one or more families and click **Select Instances** (or the footer button). The window closes, selects all placed instances of those families in the Revit canvas, and reopens with a selection confirmation.

---

### Family Thumbnails

Switch to the **Thumbnails** tab in the Family Library dialog to batch-standardize preview icons across external `.rfa` libraries.

1. In the Family Library dialog, click the **Thumbnails** tab.
2. Under **1 · Source Folder**, browse to the directory containing family files. Tick **Include sub-folders** to process subdirectories recursively.
3. Choose execution mode:
    - **Save copies to output folder (recommended):** Preserves original files and saves updated families with fresh thumbnails into a separate output folder.
    - **Overwrite originals — keeps a backup of each:** Overwrites files in place. The tool automatically creates a timestamped backup copy in `_thumbnail_backup_<timestamp>/` before touching each family.
4. Configure view and graphic appearance:
    - **Preferred view name:** Default is `Thumbnail`, with fallback to `{3D}`. (If a family has no 3D view, the tool generates a temporary isometric view).
    - **Visual style:** Choose *Shaded* (default), *Realistic*, *Hidden line*, or *Consistent colours*.
    - **Detail level:** Choose *Fine* (default), *Medium*, or *Coarse*.
    - Tick **Fit view to the family** to ensure geometry fills the thumbnail frame without clipping.
    - Tick **Hide annotations & ref planes** to prevent messy green dashed reference planes or dimension strings from showing in preview icons.
5. Tick target families in the grid and click **Set Thumbnails**.
6. The tool opens each family document in the background, sets the preview thumbnail settings, removes temporary `.0001.rfa` files, and reopens with a completion report. When viewed in Windows Explorer (Extra Large Icons) or Revit's File Open dialog, all family icons appear clean and uniform.

## Options

| Tool / Tab | Option | Description |
|:---|:---|:---|
| **Batch Reload** | Add Open | Gathers all non-linked models currently open in the active Revit session. |
| **Family Library** | Category subfolders | Groups exported families into `<Category>` subfolders on disk. |
| **Family Library** | Existing-file policy | `Skip`, `Overwrite`, or `Add date suffix` when file name collisions occur. |
| **Family Health** | Problems only | Toggles grid display to show only families with audit findings. |
| **Family Health** | Export to Excel… | Generates a 2-sheet `.xlsx` report detailing project family health. |
| **Family Health** | Select Instances | Selects all instances of ticked families in the active Revit model. |
| **Thumbnails** | Mode | `Save copies to output folder` or `Overwrite originals` (with automatic backup). |
| **Thumbnails** | Visual Style & Detail | Shaded/Realistic/Hidden Line and Fine/Medium/Coarse graphic settings. |
| **Thumbnails** | Hide annotations | Automatically hides reference planes and dimensions in preview thumbnails. |

## Safety & Undo

- **One Transaction Per Family:** During batch reloading, each family loads in its own transaction. A failure or lock on one family never rolls back other reloaded families in that project.
- **Read-Only Project Protection:** Read-only `.rvt` files are detected and skipped with a clear log entry before any open or reload operation is attempted.
- **Non-Destructive Health Auditing:** Family Health performs zero writes to the Revit database; scanning, metrics calculation, and Excel exports are completely read-only.
- **Thumbnail Overwrite Backups:** Overwriting originals in Family Thumbnail automatically copies original `.rfa` files to a timestamped backup directory (`_thumbnail_backup_<timestamp>/`) and validates matching byte sizes before saving changes.
- **Temporary File Cleanup:** Revit's automatic SaveAs backup files (`.0001.rfa`) created during thumbnail processing are automatically identified and cleaned up from disk.

## Notes & limits

- **Linked Models Skipped:** Projects currently loaded as Revit Links in another open project cannot be written to by Revit API rules and are skipped during Batch Reload. Close the host project first.
- **In-Place Families:** In-place families cannot be exported to `.rfa` libraries; they are flagged in Family Health for conversion to standard loadable families.
- **Nested Families:** To maintain rapid performance on large models, Family Health does not open `.rfa` files to count internal nested families.
