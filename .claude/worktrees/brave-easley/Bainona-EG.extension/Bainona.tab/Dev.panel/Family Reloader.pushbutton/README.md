# Family Reloader — ef-pyrevit Button

Reload one or more **RFA** families into one or more **RVT** projects
**without having to open them manually**.

---

## Installation

Drop the entire `ReloadFamilies.pushbutton/` folder into any panel inside
your ef-pyrevit extension:

```
YourExtension.extension/
└── YourTab.tab/
    └── Families.panel/           ← or any other panel
        └── ReloadFamilies.pushbutton/
            ├── script.py
            ├── bundle.yaml
            └── icon.png          (optional)
```

Then **reload pyRevit** (`pyRevit → Reload`). The button will appear in the panel.

---

## Usage

1. Click **Family Reloader**.
2. **Step 1 — Pick families**: select one or more `.rfa` files (multi-select supported).
3. **Step 2 — Pick projects**: select one or more `.rvt` files (multi-select supported).
4. Confirm the operation.
5. Revit will open each project in the background, reload every selected family, save, and close.
6. A full **report** appears in the pyRevit output panel showing what was reloaded, skipped, locked, or errored.

---

## Behaviour notes

| Scenario | What happens |
|---|---|
| Family already in project | Overwritten (parameters preserved) |
| Family NOT in project | Skipped (logged in report) |
| Family locked by another user | Skipped with owner name logged in report |
| Workshared / central file | Opened normally, synced to central, closed |
| Regular (local) file | Opened normally, saved in place, closed |
| Error on any family | Logged, script continues to next family |
| Error on any project | Logged, script continues to next project |

---

## Requirements

- **Revit** 2021 – 2026
- **pyRevit** 4.8+
- Projects must be accessible on a local or mapped network drive  
  (UNC paths like `\\server\share\...` work too)

---

## Known limitations

- **Revit Server / BIM 360 / ACC cloud models** are not supported in this
  version (they require a different open/save workflow).
- If a workshared file has **exclusive checkouts** on family elements, the
  reload may fail for those specific families. Check the report.
- The button runs on the **main Revit thread**, so Revit's UI will be
  briefly busy while each project is processed. Do not interact with Revit
  during the run.

---

## Author

Omar Abdelaziz