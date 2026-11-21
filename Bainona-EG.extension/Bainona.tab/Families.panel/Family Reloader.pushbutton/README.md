# Family Reloader — Bainona pyRevit Button

Reload one or more **RFA** families into one or more **RVT** projects —
file-based or already open in the current Revit session — without opening
each one manually. Also includes a **Family Library** manager to export
the active project's loadable families into a structured disk library and
browse/load library families into the project.

---

## Location

```
Bainona-EG.extension/
├── lib/
│   └── bainona/
│       └── family_library_logic.py -- safe naming, conflict policies, library scan
└── Bainona.tab/
    └── Families.panel/
        └── Family Reloader.pushbutton/
            ├── script.py            -- entry point, reload & library orchestration
            ├── fr_window.py         -- WPF window (batch reload dialog)
            ├── ui.xaml              -- batch reload layout
            ├── fl_window.py         -- WPF window (family library dialog)
            ├── FamilyLibraryUI.xaml -- family library layout (Export / Load tabs)
            ├── bundle.yaml          -- pyRevit button metadata
            └── icon.png / icon.dark.png
```

---

## Usage

### 1. Batch Reload
1. Click **Family Reloader**.
2. **Family Files (.rfa)** — click "Add Families" to multi-select one or more family files.
3. **Projects (.rvt)** — click "Add Files" to multi-select project files and/or "Add Open" to include projects already open in Revit.
4. Click **Reload Families**.
5. File-based projects are opened, reloaded, saved/synced, and closed automatically. Already-open projects are reloaded and saved/synced in place.

### 2. Export to Library
1. Click **Library...** in the main Family Reloader window.
2. Under the **Export to Library** tab, specify the target library folder.
3. Choose whether to create category subfolders (default on).
4. Choose the existing-file conflict policy:
   - **Skip existing** (default): never overwrites an existing file.
   - **Overwrite**: replaces existing file.
   - **Add date suffix**: appends `(yyyy-mm-dd)` and `(2)`, `(3)`... until a free name is found.
5. Filter or search families, tick categories or individual families, and click **Export Families**.

### 3. Load from Library
1. In the Family Library window, switch to the **Load from Library** tab.
2. Select or browse to a library folder on disk. The tool scans all `.rfa` files, ignoring Revit backup files (`*.0001.rfa`).
3. Filter by category, search by family name, and inspect size, modification date, and whether the family is already loaded in the active project.
4. Tick the desired families and click **Load Selected**.

---

## Behaviour & Safety Notes

| Scenario | What happens |
|---|---|
| Export families | Read-only from project (`doc.EditFamily` + `SaveAs` + `Close(False)`). The project document is never modified. |
| Existing file on export | Handled by chosen policy: Skip (default), Overwrite, or Add date suffix. No files are ever deleted or moved. |
| Load from library | Transaction per family with `OverwriteFamily` load options. If a family already exists, its parameter values are updated. |
| Pending transaction on load | A pending transaction halts the load batch immediately to preserve model integrity. |
| Family already in project (reload) | Overwritten (parameter values updated). |
| Family NOT in project (reload) | Loaded fresh, reported as `[ADDED]`. |
| Family unchanged | Reported as `[SKIP]`. |
| Family locked by another user | Skipped, owner name logged. |
| Workshared / central file | Opened, reloaded, synced to central, closed. |
| Regular (local) file | Opened, reloaded, saved in place, closed. |
| Already-open project | Reloaded in place, saved/synced, left open. |

---

## Requirements

- **Revit** 2021 – 2026
- **pyRevit**
- Projects and library folders must be accessible on a local or mapped network drive (UNC paths work too)

---

## Known limitations

- **Revit Server / BIM 360 / ACC cloud models** are not supported for batch opening (they require a different open/save workflow).
- If a workshared file has **exclusive checkouts** on family elements, the reload may fail for those specific families — check the report.

---

## Author

Omar Abdelaziz
