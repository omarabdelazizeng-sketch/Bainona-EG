# TEST_CASES — Family Reloader

Tool version under test: 1.0.1.0

## v1.3 baseline

### Window and selection
- [ ] Window opens with two empty lists: "1. Family Files (.rfa)" and "2. Projects (.rvt)"
- [ ] "Add Families" opens a multi-select file dialog; picked .rfa files appear in the left ListBox
- [ ] "Add Files" opens a multi-select file dialog; picked .rvt files appear in the right ListBox
- [ ] "Add Open" appends every currently-open, non-family, non-linked Revit document to the right ListBox, prefixed "[Open]"
- [ ] Re-clicking "Add Families" / "Add Files" / "Add Open" does not create duplicate entries
- [ ] "Clear" (left) empties the family list; "Clear" (right) empties the project list
- [ ] "Reload Families" with 0 families selected shows a warning message box and does not close the window
- [ ] "Reload Families" with 0 projects selected shows a warning message box and does not close the window
- [ ] "Cancel" closes the window with no families reloaded (script.py sees `result_params is None` and exits)

### Reload — file-based project
- [ ] Reload selected families into one or more picked .rvt files
- [ ] Output panel shows a per-family [OK]/[ADDED]/[SKIP]/[ERROR] line and a final per-project summary
- [ ] Family that was already up to date -> [SKIP], no error
- [ ] Family not previously in the project -> [ADDED]
- [ ] Project file is read-only on disk -> [SKIP] read-only, logged, other projects still process
- [ ] Project file is already open as a Revit Link in another open document -> [SKIP] linked, `doc.Close()` is NOT called
- [ ] .rvt fails to open (corrupt path, bad file) -> [ERROR] logged, other projects still process

### Reload — already-open project
- [ ] "Add Open" project reloads in place (no open/close overhead) and stays open afterward
- [ ] Save/Sync still runs for an open project exactly as for a file-based one

### Reload — workshared model (file-based or open)
- [ ] Family checked out by another user -> [LOCKED] with owner name, that family skipped, others still reload
- [ ] Family not checked out -> reloads cleanly
- [ ] After reload: Sync to Central runs automatically (not a plain Save)

### Post-reload save
- [ ] Non-workshared model -> plain Save triggered automatically
- [ ] Workshared + not detached -> Sync to Central triggered
- [ ] Workshared + detached -> plain Save (not sync attempt)
- [ ] Save/Sync failure -> logged as project error, tool moves on to the next project

### Overwrite behaviour (v1.3 fix)
- [ ] Reload a family that already has placed instances in the project (familyInUse=True) ->
      parameter values from the new .rfa actually take effect (verifies the
      `OverwriteFamily.OnFamilyFound` out-parameter fix; previously the
      out-parameter was set on a local variable instead of `.Value` and never
      reached Revit)

### Progress / cancel
- [ ] Progress bar appears and advances per-project while processing runs
- [ ] Clicking Cancel on the progress bar stops before starting the next project;
      already-processed projects are not rolled back

### Edge cases
- [ ] Mixed selection: some families/projects reload OK, some fail -> summary table shows both counts
- [ ] Multiple families reloaded into the same project in one run -> report lists a line per family

## Theme — Field Atlas Blue (pending test, 14.11.2026)

1. Open the tool in Light (default). Header shows the Bainona logo and the title. Buttons are chamfered.
   Expected: grid rows, hover and selection are readable.
2. Dev panel → Theme → Dark, then reopen the tool.
   Expected: same layout as Light. No white boxes, dropdowns or scrollbars.
3. In both themes, open every dropdown and pick a value.
   Expected: the list opens readable and the selected value sticks.
4. In both themes, run the main action: Reload the selected families into one test project.
   Expected: it does exactly what it did before the theme change. The theme must not change behaviour.

## Safe audit fixes (pending test, 14.11.2026)

- [ ] FR-a: Exercise LoadFamily results (False, Family), (True, Family), and a plain bool; declined loads show SKIP, successful existing/new loads show OK/ADDED.

## Family Library (pending test, 22.11.2026)

### Navigation & Modal Flow
- [ ] In Family Reloader window, click "Library...": window closes and opens the Family Library dialog.
- [ ] In Family Library dialog, click "Reload Tool...": returns to the main Family Reloader window.
- [ ] Switching between "Export to Library" and "Load from Library" tabs updates the primary action button ("Export Families" vs "Load Selected").
- [ ] Clicking Close or Esc dismisses the window cleanly without modifying project or disk files.

### Export to Library (FL-2 & FL-3)
- [ ] Active project loadable families (`family.IsEditable and not family.IsInPlace`) are displayed grouped by category with counts `Category (N)`.
- [ ] Checking/unchecking a category checkbox checks/unchecks all its member families.
- [ ] Unchecking some families in a category puts the category checkbox into indeterminate (three-state) mode.
- [ ] Search box filters categories and families in real-time, auto-expanding categories that contain matching families.
- [ ] "Select All" checks every family across all categories; "Select None" unchecks all.
- [ ] Target folder selection via "Browse..." sets and remembers the folder in `%APPDATA%\Bainona\family_library.json`.
- [ ] Export with "Category subfolders" checked saves files to `<folder>/<Category>/<Family>.rfa`; unchecked saves directly to `<folder>/<Family>.rfa`.
- [ ] Existing-file policy — Skip (default): existing .rfa files on disk are skipped (`Skipped existing`), remaining families export.
- [ ] Existing-file policy — Overwrite: existing .rfa files on disk are overwritten (`Saved`).
- [ ] Existing-file policy — Add date suffix: existing .rfa files resolve to `<Family> (YYYY-MM-DD).rfa`; multiple collisions resolve to `(2)`, `(3)`, etc.
- [ ] Families with Arabic or Unicode characters (e.g. `باب داخلي خشب`) export with intact names.
- [ ] Invalid Windows filename characters (`<>:"/\\|?*`) and reserved names (`CON`, `PRN`, `AUX`) are sanitized safely.
- [ ] Project document is strictly unmodified by Export (`doc.EditFamily` + `SaveAs` + `fam_doc.Close(False)`).
- [ ] Output panel displays per-family status and a summary table (`Family | Category | Result | Path`).
- [ ] Dialog reopens with a status message reporting the export counts (`Export finished: N saved, S skipped, F failed.`).

### Library Browser & Load (FL-4)
- [ ] Select or browse to a library folder: tool scans all `.rfa` files recursively.
- [ ] Files at root level receive category `(root)`; files inside subfolders receive the top-level subfolder as category.
- [ ] Revit backup files (`*.0001.rfa`) are ignored during scan.
- [ ] DataGrid displays columns: Family, Category, Size, Modified, and Loaded (Yes/No matching families already in the active project).
- [ ] Category dropdown filters list by specific category or `(All)`.
- [ ] Search box filters list by family name or category (case-insensitive literal match).
- [ ] "Select All" / "Select None" checks / unchecks all visible rows.
- [ ] Clicking "Load Selected" loads each checked family in its own transaction named "Family Reloader: load from library".
- [ ] Families already in the project update their parameter values via `LOAD_OPTS` (`[OK] Updated`).
- [ ] Families not previously in the project load fresh (`[LOADED] Loaded fresh`).
- [ ] Families with no changes report `[UNCHANGED]`.
- [ ] Locked families in workshared models are skipped with owner reported.
- [ ] A pending transaction halts the load run immediately to preserve project state.
- [ ] Summary report is printed in the output panel and dialog reopens with a status message (`Load finished: L loaded, U updated, S unchanged, F failed.`).

## Family Health (pending test, 22.11.2026)

### Navigation & Layout (FH-3)
- [ ] In Family Library dialog, switch to the "Health" tab.
- [ ] Summary metric strip displays counts for: All, Issues, No Instances, Unused Types, In-Place, Many Types, Duplicates, Invalid Chars, Name = Type.
- [ ] Clicking a summary metric button filters the grid to families matching that check; clicking it again or clicking "All" clears the filter.
- [ ] Category dropdown filters families by category or `(All)`.
- [ ] Search box filters families in real-time by family name, category, or findings text.
- [ ] "Problems only" checkbox filters list to show only families with one or more findings.
- [ ] "Select All" checks all visible families; "Select None" unchecks all.
- [ ] Count label updates dynamically (`N / M families selected`).
- [ ] DataGrid displays columns: Family, Category, Types, Unused, Instances, In-Place, Shared, Host, Findings.
- [ ] No delete/purge button appears in v1 (purge functionality belongs to Model Cleanup tool).

### Health Checks Logic (FH-1 & FH-2)
- [ ] Unplaced family (`instance_count == 0`) flags `[WARN] No instances placed in project (purge candidate)`.
- [ ] Placed family with unused types flags `[INFO] N of M type(s) have no instances`.
- [ ] In-place family flags `[WARN] In-place family (degrades model performance)`.
- [ ] Family with > 50 types flags `[WARN] Family has many types (N > 50)`.
- [ ] Families with duplicate-like names in the same category (e.g. `Desk`, `Desk (1)`, `Desk - Copy`) flag `[WARN] Possible duplicate of '...' in category '...'`.
- [ ] Families with Windows-forbidden chars (`<>:"/\\|?*`) or non-ASCII characters flag `[WARN] Name contains ... (blocks export)`.
- [ ] Family whose name equals another family's type name in the same category flags `[WARN] Family name matches a type name of family '...' (confusing schedules)`.
- [ ] Entire inspection is strictly read-only: no Revit transactions are started during collection or evaluation.
- [ ] Nested family count is omitted (`None`) to maintain high performance on large models without opening RFAs.

### Excel Export & Instance Selection (FH-3)
- [ ] Click "Export to Excel...": `SaveFileDialog` prompts with default `<model> Family Health <yyyy-MM-dd>.xlsx`.
- [ ] Saved workbook contains two sheets: `Summary` (project metadata, metrics breakdown, category breakdown) and `Families` (full family rows and findings).
- [ ] Tick one or more families and click "Select Instances" (or footer action button):
  - If 0 families ticked: warning message box prompts to select at least one family.
  - If families ticked: window closes, `script.py` selects all instances of those families in Revit (`uidoc.Selection.SetElementIds`, no transaction), and window reopens on the Health tab with status reporting selected instance count.

## Family Thumbnails (pending test, 22.11.2026)

### Navigation & UI Controls (FT-2)
- [ ] In Family Library dialog, switch to the "Thumbnails" tab.
- [ ] Primary action button in footer updates to read "Set Thumbnails".
- [ ] Select or browse to a source folder via "Browse...":
  - Path is stored and persisted in `%APPDATA%\Bainona\family_thumbnail.json`.
  - Grid automatically scans and displays all `.rfa` files in the folder.
- [ ] "Include sub-folders" checkbox:
  - Checked (default): recursively lists families across subdirectories, showing relative path in "Sub-folder / Path" column.
  - Unchecked: lists only `.rfa` files residing directly at the top level of the source folder.
- [ ] Revit backup files (`*.0001.rfa`) are filtered out during folder scan.
- [ ] Real-time search box filters families by stem name or relative path.
- [ ] "Select All" / "Select None" checks / unchecks all visible family rows.
- [ ] Count label updates dynamically (`N / M families selected`).
- [ ] Mode radio buttons:
  - "Save copies to output folder" (default): Output folder row is visible; results will be saved to separate destination.
  - "Overwrite originals — keeps a backup of each": Output folder row is collapsed; prompts confirmation before running.
- [ ] View & graphic options:
  - Preferred view name (default "Thumbnail", fallback `{3D}`).
  - Visual style dropdown (Shaded [default], Realistic, Hidden line, Consistent colours).
  - Detail level dropdown (Fine [default], Medium, Coarse).
  - "Fit view to the family" checkbox (checked by default).
  - "Hide annotations & ref planes" checkbox (checked by default).

### Copies Mode on 3 Families (FT-3)
- [ ] Prepare 3 test families in source folder:
  - Family A: contains a dedicated 3D view named "Thumbnail".
  - Family B: contains only default 3D view named "{3D}".
  - Family C: contains no 3D views (e.g. only 2D plan/elevation views).
- [ ] Pick output folder (e.g. `D:\TestThumbnails\Output`).
- [ ] Keep default mode "Save copies to output folder", visual style "Shaded", detail level "Fine".
- [ ] Tick all 3 families and click "Set Thumbnails":
  - Family A uses its "Thumbnail" view for preview.
  - Family B uses its default "{3D}" view for preview.
  - Family C creates a temporary isometric 3D view, sets display style and detail level, and hides annotations/reference planes.
  - All 3 files are saved to `<output folder>/<rel_path>`. Original files remain completely unmodified.
  - Temporary SaveAs `.0001.rfa` files created next to the outputs are automatically removed.
  - Summary table in pyRevit output panel displays: `File | View Used | Result | Target Path | Backup Path`.
  - Window reopens on Thumbnails tab with status line: `Thumbnails finished: 3 saved, 0 skipped, 0 failed.`.
- [ ] Inspect generated `.rfa` files in Windows Explorer (Extra Large Icons) and in Revit's native "Load Family" file dialog:
  - All 3 families display clear, correctly framed 3D shaded thumbnails without annotations or reference planes.

### Overwrite Mode with Automatic Backup (FT-3)
- [ ] Select a test family in source folder.
- [ ] Choose "Overwrite originals — keeps a backup of each".
- [ ] Click "Set Thumbnails":
  - Confirmation dialog pops warning of in-place overwrite with automatic backup.
  - Click "No" -> dialog aborts without modifying any files.
  - Click "Yes" -> tool proceeds.
- [ ] Before modifying the family, tool copies the original file to `<source_folder>/_thumbnail_backup_<yyyymmdd-HHMMSS>/<rel_path>` and verifies matching byte size.
- [ ] Family file is saved in place with new thumbnail preview.
- [ ] Verify backup file exists in the timestamped backup folder and is identical to the original pre-run file.
- [ ] Verify original file on disk now displays the updated thumbnail preview in Windows Explorer.

### Read-Only File Handling (FT-3)
- [ ] Mark one `.rfa` file in the source folder as read-only via Windows file properties (`attrib +r file.rfa`).
- [ ] Run in "Overwrite originals" mode:
  - Read-only file is identified and skipped (`Skipped: Read-only file`).
  - Remaining writable files in the batch continue processing without interruption.
  - Summary table reports `Skipped: Read-only file` for the protected file.
  - Window reopens with status reporting `N saved, 1 skipped, 0 failed`.

### Transaction Safety & Document Independence (FT-3)
- [ ] Active project document is never touched or dirtied by thumbnail operations (all work occurs on independent family documents opened via `app.OpenDocumentFile`).
- [ ] If a family document transaction encounters `TransactionStatus.Pending`, the tool halts that specific file (closing without saving) and continues with the next family file.



