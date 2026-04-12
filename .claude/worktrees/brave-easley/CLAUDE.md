# CLAUDE.md — Bainona-EG Extension

## What This Project Is

A **PyRevit extension** for Autodesk Revit (2021–2026), written in **IronPython 2.7**.
- Runtime: IronPython 2.7 inside Revit — no CPython, no pip, no f-strings
- Framework: pyRevit + Revit API (Autodesk.Revit.DB / UI)
- UI: WPF/XAML for complex tools; rpw FlexForm for simple ones
- Shared libs: `lib/pychilizer/` (third-party) and `lib/oa_utils.py` (ours — keep adding here)

## Folder Structure

```
Bainona-EG.extension/
├── Bainona.tab/
│   ├── Dev.panel/
│   │   └── Family Reloader.pushbutton/script.py
│   ├── Links.panel/
│   │   └── Sync Link Coords.pushbutton/script.py
│   └── Views.panel/
│       ├── Views From Levels.pushbutton/   ← WPF/XAML tool (UI reference)
│       └── Column1.stack/
│           ├── Legends.pulldown/           ← 4 legend tools
│           ├── Sheets.pulldown/            ← RDS, RDS Plus, Renumber
│           └── Views.pulldown/             ← Room Elevations, Plan, Workset3D
├── hooks/
└── lib/
    ├── OAStyles.xaml                       ← shared WPF styles
    ├── oa_utils.py                         ← our shared helpers (currently empty — fill this)
    └── pychilizer/                         ← third-party shared module
        └── database.py, geo.py, units.py, colorize.py, select.py
```

## Before Writing Any New Tool

**Read `Bainona.tab/Links.panel/Sync Link Coords.pushbutton/script.py` from top to bottom first.**
Match its structure exactly. It is the standard.

## Coding Rules

### File header — required on every script.py

```python
# -*- coding: ascii -*-
# Tool Description (one line)
# Author: Omar Abdelaziz

__title__  = 'Display\nName'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0
Date    = DD.MM.YYYY
_____________________________________________________________________
Description:
...
_____________________________________________________________________
How-To:
1. ...
_____________________________________________________________________
TODO:
...
_____________________________________________________________________
"""
```

### Imports — explicit only, never wildcards

```python
from Autodesk.Revit.DB import (Transaction, FilteredElementCollector, ...)
from Autodesk.Revit.UI import TaskDialog, TaskDialogCommonButtons, TaskDialogResult
from pyrevit import script as pyscript

output = pyscript.get_output()
logger = pyscript.get_logger()

uidoc = __revit__.ActiveUIDocument   # noqa: F821
doc   = uidoc.Document
app   = __revit__.Application        # noqa: F821
```

Never `from Autodesk.Revit.DB import *`.
Always get `doc` from `uidoc.Document`. Never use `revit.doc` or `__revit__.ActiveUIDocument.Document` directly.

### Script structure — numbered STEP sections

```python
# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================
output.print_md('**[STEP 1] Imports -- OK**')

# =============================================================================
# STEP 2 -- HELPERS
# =============================================================================

# =============================================================================
# STEP N -- MAIN
# =============================================================================
def main():
    ...

if __name__ == '__main__':
    main()
```

### Error handling — wrap every step

```python
try:
    result = risky_operation()
except Exception as ex:
    output.print_md('**[ERROR] [N-X] What failed:**')
    output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
    TaskDialog.Show('Error [N-X]', str(ex))
    return
```

Never use a bare `except: pass`.

### Transactions — always with rollback

```python
t = Transaction(doc, 'Descriptive name')
try:
    t.Start()
    do_work()
    t.Commit()
except Exception as ex:
    try: t.RollBack()
    except Exception: pass
    output.print_md('**[ERROR] Transaction failed:** {0}'.format(str(ex)))
    return
```

For per-item work (e.g., N families), use one transaction per item so one failure doesn't roll back all others.

### Output — always output.print_md, never bare print

```python
output.print_md('**[STEP N] Doing thing...**')
output.print_md('&nbsp;&nbsp;&nbsp;[OK] Item processed')
output.print_md('&nbsp;&nbsp;&nbsp;[SKIP] Skipped because X')
output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] What went wrong')
```

End every `main()` with a markdown summary table and a `TaskDialog` result popup.

### Cancellation — always handle it

Every `PickObject` and every multi-step dialog must catch cancellation:
```python
except Exception:
    output.print_md('**[SKIP] User cancelled.**')
    return
```

Always check FlexForm return value before reading `form.values`:
```python
ok = form.show()
if not ok:
    sys.exit()
```

## UI Patterns

### Complex tools — WPF/XAML (follow Views From Levels)

- `WindowStyle="None"`, `AllowsTransparency="True"`, `WindowStartupLocation="CenterScreen"`
- Font: `Poppins`, size 12
- Dark theme color tokens: `accent=#FF9A2E`, `bg1=#1C1C1C`, `bg2=#2B2B2B`, `white=#F2F2F2`, `gray=#999999`
- Use `DataGrid` with column templates (ComboBox, TextBox, CheckBox per column type)
- Load styles from `lib/OAStyles.xaml`

### Simple tools — rpw FlexForm

Use `FlexForm` with `Label`, `ComboBox`, `TextBox`, `CheckBox`, `Separator`, `Button`.
Always add `"<None>": None` to any template/type dict so the user can opt out.

## Shared Library Rules

- Any helper used by more than one tool belongs in `lib/oa_utils.py`, not copy-pasted inline.
- `pychilizer/database.py` already has: collectors, `unique_view_name`, `apply_vt`, `set_anno_crop`, `get_name`. Check there before writing your own.
- The room name string `room.Number + " - " + room.get_Parameter(ROOM_NAME).AsString()` is duplicated in 4 tools. Next time it's needed, add a `get_room_label(room)` to `oa_utils.py` instead.

### Duplication rule — enforced on every edit

Before finishing any script, scan it for blocks of 3+ lines that appear more than once
anywhere in the codebase (same file or across tools). If you find one:
1. Extract it into a named function in `lib/oa_utils.py`.
2. Replace every occurrence with a call to that function.
3. Never leave duplicate logic in place "just for now".

The goal: one place to fix means one place to change. If a bug exists in copy-pasted
code, it exists in every copy. Functions fix it everywhere at once.
