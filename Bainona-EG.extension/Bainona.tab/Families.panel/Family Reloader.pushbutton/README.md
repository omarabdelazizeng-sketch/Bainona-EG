# Family Reloader — Bainona pyRevit Button

Reload one or more **RFA** families into one or more **RVT** projects —
file-based or already open in the current Revit session — without opening
each one manually.

---

## Location

```
Bainona-EG.extension/
└── Bainona.tab/
    └── Families.panel/
        └── Family Reloader.pushbutton/
            ├── script.py       -- entry point, project/family reload logic
            ├── fr_window.py    -- WPF window (family/project pickers, no Revit writes)
            ├── ui.xaml         -- window layout
            ├── bundle.yaml     -- pyRevit button metadata
            └── icon.png / icon.dark.png
```

---

## Usage

1. Click **Family Reloader**.
2. **Family Files (.rfa)** — click "Add Families" to multi-select one or more
   family files.
3. **Projects (.rvt)** — click "Add Files" to multi-select project files
   and/or "Add Open" to include projects already open in the current Revit
   session.
4. Click **Reload Families**.
5. File-based projects are opened, reloaded, saved/synced, and closed
   automatically. Already-open projects are reloaded and saved/synced in
   place (they stay open).
6. A full **report** appears in the pyRevit output panel showing what was
   reloaded, added, skipped, locked, or errored per family/project, plus a
   summary table and a completion dialog.

---

## Behaviour notes

| Scenario | What happens |
|---|---|
| Family already in project | Overwritten (parameter values updated) |
| Family NOT in project | Loaded fresh, reported as `[ADDED]` |
| Family unchanged | Reported as `[SKIP]` |
| Family locked by another user (workshared) | Skipped, owner name logged |
| Workshared / central file | Opened, reloaded, synced to central, closed |
| Regular (local) file | Opened, reloaded, saved in place, closed |
| Already-open project | Reloaded in place, saved/synced, left open |
| Project file is read-only on disk | Skipped before opening, logged |
| Project already loaded as a Revit Link elsewhere | Skipped, not closed (host project owns it) |
| Error on any family | Logged, tool continues to the next family |
| Error on any project | Logged, tool continues to the next project |

---

## Requirements

- **Revit** 2021 – 2026
- **pyRevit**
- Projects must be accessible on a local or mapped network drive
  (UNC paths like `\\server\share\...` work too)

---

## Known limitations

- **Revit Server / BIM 360 / ACC cloud models** are not supported (they
  require a different open/save workflow).
- If a workshared file has **exclusive checkouts** on family elements, the
  reload may fail for those specific families — check the report.
- The button runs on the **main Revit thread**, so Revit's UI is briefly
  busy while each project is processed.

---

## Author

Omar Abdelaziz
