# Batch SP Import

Batch-import shared parameters from a shared parameter definition file into multiple Revit project (`.rvt`) and template (`.rte`) files—or the active document in place—in a single run. Includes the integrated **Shared Parameter File Editor** to inspect, modify, and validate shared parameter text files without model writes.

!!! info "At a glance"
    - **Ribbon:** Bainona → Parameters → Batch SP Import
    - **Use it to:** batch-bind shared parameters to multiple projects, manage category mapping groups, and edit shared parameter text files
    - **Revit:** 2021 – 2026

!!! warning "Pending live Revit verification"
    This tool and the newly integrated Shared Parameter File Editor (v1.0.0.0) pass all offline logic suites, transaction checks, and XAML renders. Live verification in Autodesk Revit is pending. Always test batch imports and file edits on disposable project copies and backup your shared parameter files first.

## What it does

Batch SP Import eliminates the repetitive chore of loading shared parameters individually across multiple Revit project files and templates. Driven by a clear 4-step wizard, the tool binds parameters with custom category assignments, UI group placement, and instance/type binding rules across dozens of files simultaneously.

- **4-Step Wizard:** Step through Projects, Parameters, Categories, and Review & Run with clear validation at each phase.
- **Multiple Targets:** Process external closed `.rvt` and `.rte` files, currently open Revit projects, and the active model in place.
- **Named Mapping Groups:** Assign different categories to different parameters in the same run using named mapping groups (e.g. *Doors & Hardware*, *MEP Equipment*, *Structural Elements*).
- **Update Existing Parameters:** Safely union new categories onto existing parameters that share the same GUID without orphaning existing parameter data.
- **Vary Between Groups:** Toggle the "Values can vary by group instance" flag on instance parameters.
- **JSON Configuration:** Save and load complete import setups as `.json` presets. If a shared parameter file is ever lost or moved, Batch SP Import can regenerate temporary definitions from the saved configuration.
- **Shared Parameter File Editor:** Launch an in-place editor directly from Step 2 to add, rename, duplicate, find/replace, or validate shared parameter definitions with automatic timestamped backups.

## When to use it

- Setting up project templates (`.rte`) or rolling out corporate shared parameter standards across project models.
- Binding new compliance or asset-tracking parameters to dozens of discipline models before coordination submittals.
- Editing a shared parameter text file (`.txt`) safely without risking encoding corruption or duplicate GUIDs.
- Updating category bindings for an existing shared parameter without losing already-entered parameter values.

## Step by step

### Batch SP Import Wizard

1. Open **Bainona → Parameters → Batch SP Import**.
2. **Step 1 · Projects:**
    - Click **Add Files** to select target `.rvt` and `.rte` files, or **Add Folder** to scan directories recursively (Revit backup files like `.0001.rvt` are automatically excluded).
    - Click **Add Open** to include projects already open in your current Revit session.
    - Tick **Include active document** to process the currently active model in place.
    - Click **Next**.
3. **Step 2 · Parameters:**
    - Select your shared parameter file (`.txt`). Data Link remembers recent files in a quick-access dropdown.
    - All parameter definitions in the file appear in the table with their GUID, Data Type, and Group.
    - Tick the parameters you wish to import.
    - Set the **Binding Type** (*Instance* or *Type*), **UI Group** (where the parameter appears in Revit's Properties Palette), and whether values can **Vary by group instance** (instance parameters only).
    - Assign each parameter to a **Mapping Group** (e.g. *Architectural*, *MEP*).
    - To edit the shared parameter text file itself, click **Edit SP file…** (see [Shared Parameter File Editor](#shared-parameter-file-editor) below).
    - Click **Next**.
4. **Step 3 · Categories:**
    - Manage your named mapping groups (create, rename, or remove groups).
    - For each mapping group, tick the Revit categories that its assigned parameters should bind to.
    - Click **Next**.
5. **Step 4 · Review & Run:**
    - Review the complete execution summary: target files, parameters, bindings, and categories.
    - Toggle **Update existing parameters**:
        - *Off (default):* Parameters already in a project are skipped.
        - *On:* If a parameter with the same GUID exists, its category bindings are unioned with new categories without overwriting existing data. If a different GUID exists with the same name, it is flagged as a conflict and protected.
    - Click **Run Import**.
    - For closed files, Batch SP Import opens each document in the background, applies parameter bindings, saves (or synchronizes to central for workshared models), and closes the file. Active and open documents stay open after processing.
    - Review the detailed per-file and per-parameter report in the pyRevit output window.

---

### Shared Parameter File Editor

The **Shared Parameter File Editor** provides a dedicated, safe interface to manage shared parameter definitions without manually editing tab-delimited text files in Notepad.

1. In Step 2 of the Batch SP Import wizard, click **Edit SP file…**. (The wizard closes and the editor opens).
2. The editor loads the active Revit shared parameter file by default (`app.SharedParametersFilename`), displaying an encoding badge (**UTF-16 LE BOM** or **UTF-8**), column count, and parameter count. Click **Open…** to browse for any other `.txt` file.
3. Manage parameter groups on the left:
    - Click **+ Group** to create a new group. The tool automatically assigns the next valid numeric group ID.
    - Click **Rename** to rename the selected group; all member parameters update instantly.
    - Click **Delete** to delete an empty group. Non-empty groups are protected from deletion until their parameters are moved or deleted.
4. Edit parameter definitions in the grid:
    - Double-click **Name** or **Description** to edit inline.
    - Change **Group** via the dropdown to move a parameter to another group, or select multiple rows and click **Move to Group…**.
    - Select a **Data Type** from common Revit types (Text, Integer, Length, Area, Yes/No) or retain custom `ForgeTypeId` identifiers verbatim.
    - Click **+ Add Param** to generate a new definition with a fresh, cryptographically unique UUID4 GUID.
    - Click **Duplicate** to clone an existing parameter with a fresh GUID and an incremented name (e.g. `Param copy`).
    - Click the copy icon on any row to copy its GUID to the Windows clipboard.
5. Batch Find & Replace:
    - Click **Find / Replace…** to open the batch rename overlay.
    - Enter search text and replacement text.
    - Click **Preview** to review candidate renames and validation checks before applying.
    - Click **Apply Replace** to stage name updates across the grid.
6. Validation checks:
    - Rows with validation errors display an exclamation icon (`!`) with an explanatory tooltip.
    - Prohibited characters (`\ : { } [ ] | ; < > ? ` ~` or tabs and newlines) and empty names are flagged in red.
    - Duplicate GUIDs are blocked from saving.
    - Duplicate parameter names across different groups produce an amber warning icon.
7. Save changes:
    - The **Save** button is disabled whenever validation errors are unresolved.
    - When you click **Save**, the editor creates an automatic timestamped backup file in the same directory (`<filename>.bak-<yyyymmdd-HHMMSS>.txt`) on the first save of the session.
    - Files are saved atomically, preserving original text encoding and column spacing.
    - Click **Close** to exit the editor. The Batch SP Import wizard reopens automatically with your updated parameter list.

## Options

| Option / Setting | Location | Description |
|:---|:---|:---|
| **Include active document** | Wizard Step 1 | Binds parameters to the currently open project model in place without closing it. |
| **Add Open** | Wizard Step 1 | Collects all non-family, non-linked projects currently open in Revit. |
| **Binding Type** | Wizard Step 2 | `Instance` (binds to individual elements) or `Type` (binds to family types). |
| **UI Group** | Wizard Step 2 | Specifies the group heading under which the parameter appears in the Properties Palette. |
| **Vary by group** | Wizard Step 2 | Enables "Values can vary by group instance" on instance parameters. Ignored for Type parameters. |
| **Mapping Groups** | Wizard Step 2 & 3 | Named category sets that control which categories each parameter row attaches to. |
| **Update existing parameters** | Wizard Step 4 | When enabled, unions categories onto existing parameters sharing the same GUID. |
| **Save / Load Config** | Header Toolbar | Saves or loads the complete multi-project import setup as a reusable `.json` preset. |
| **Edit SP file…** | Wizard Step 2 | Opens the modal Shared Parameter File Editor window. |

## Safety & Undo

- **Automatic Backups:** The Shared Parameter File Editor writes a timestamped backup (`.bak-<timestamp>.txt`) before overwriting any shared parameter text file on disk.
- **Atomic File Writing:** SP files are written using atomic file swaps, preventing corrupt or truncated files if a power failure or system interruption occurs during save.
- **Guid Conflict Protection:** When importing, if a parameter in the model shares the same name but has a different GUID, Batch SP Import skips it with a `[CONFLICT]` warning, ensuring existing project data is never corrupted.
- **Worksharing Safety:** Workshared central models are synchronized automatically upon completion (`SynchronizeWithCentral`); non-workshared models receive a standard save. Corrupt or unopenable models are logged and skipped without halting the batch run.
- **Active Document Preservation:** The active document is never closed or detached during batch execution.

## Notes & limits

- **Family Documents:** Batch SP Import targets project files (`.rvt`) and project templates (`.rte`). Family files (`.rfa`) cannot have shared parameters bound to them via project binding and are refused.
- **Revit Compatibility:** Shared parameter files saved by the editor are strictly compatible with native Revit; you can open the saved file in Revit's native **Manage → Shared Parameters** dialog without corruption warnings.
- **Reopen Loop:** Closing the Shared Parameter File Editor automatically returns you to Step 2 of the Batch SP Import wizard with fresh parameter rows loaded.
