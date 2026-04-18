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
│   │   └── Place Wall Types.pushbutton/
│   ├── Families.panel/
│   │   └── Family Reloader.pushbutton/
│   ├── Links.panel/
│   │   └── Sync Link Coords.pushbutton/   ← WPF/XAML tool (UI brand standard)
│   └── Views.panel/
│       └── Column2.stack/
│           ├── View Manager.pushbutton/
│           └── Views From Levels.pushbutton/
├── hooks/
└── lib/
    ├── OAStyles.xaml                       ← shared WPF styles (Bainona Corporate Light theme)
    ├── oa_utils.py                         ← our shared helpers (currently empty — fill this)
    └── pychilizer/                         ← third-party shared module
        └── database.py, geo.py, units.py, colorize.py, select.py
```

## Before Writing Any New Tool

**Read `docs/new-tool-checklist.md` and follow it exactly.**

**Read `Bainona.tab/Links.panel/Sync Link Coords.pushbutton/script.py` from top to bottom first.**
Match its structure exactly. It is the standard.

## Coding Rules

### File header — required on every script.py

```python
# -*- coding: utf-8 -*-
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

### Complex tools — WPF/XAML (follow Bainona Corporate Light guidelines)

- `WindowStyle="None"`, `AllowsTransparency="True"`, `WindowStartupLocation="CenterScreen"`
- Font (Data/Code): `JetBrains Mono, Roboto Mono, Consolas, Courier New`
- Font (Body text): `Inter, Noto Sans, Segoe UI`
- Font (Brand/Header): `Century Gothic, Trebuchet MS, Segoe UI`
- Theme: **Corporate Light** — white content areas (`#FFFFFF`), `#F0F4FA` panel/header backgrounds
- Color tokens (always use `{DynamicResource}` keys from `lib/OAStyles.xaml`):
  - `BrandNavy / BrandEmerald = #1A3A6B` — primary accent, borders, buttons
  - `BrandGold = #C9A227` — secondary accent (tool name in header)
  - `CyberBlack = #FFFFFF` — main content background
  - `DeepSlate = #F0F4FA` — panel and header background
  - `TextLight = #1A2433` — primary text
  - `TextMuted = #6B7A90` — labels and secondary text
  - `BorderLight = #D1D9E6` — borders and dividers
- UI Aesthetics: `CornerRadius="4"` on buttons and badges, professional clean look
- Button styles: `BrandPrimaryButton` (navy fill), `BrandSecondaryButton` (outlined navy), `BrandGoldButton` (gold fill)
- Use `DataGrid` with column templates (ComboBox, TextBox, CheckBox per column type)
- **`CanUserSortColumns="False"`** on every DataGrid backed by a DataTable (prevents crash)

#### Standard window header pattern

Every WPF tool must use this exact header structure:

```xml
<Grid Background="{DynamicResource DeepSlate}" MouseLeftButtonDown="UIe_header_drag">
    <Grid.ColumnDefinitions>
        <ColumnDefinition Width="Auto"/>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="Auto"/>
    </Grid.ColumnDefinitions>
    <Border Grid.Column="0" Background="{DynamicResource BrandEmerald}"
            CornerRadius="4" Margin="10,0,0,0" Padding="10,4" VerticalAlignment="Center">
        <TextBlock Text="BEC" Foreground="White" FontWeight="Bold" FontSize="14"
                   FontFamily="Century Gothic, Trebuchet MS, Segoe UI"/>
    </Border>
    <TextBlock Grid.Column="1" Text="Tool Name Here"
               Foreground="{DynamicResource BrandEmerald}"
               FontWeight="Bold" FontSize="15"
               FontFamily="Century Gothic, Trebuchet MS, Segoe UI"
               HorizontalAlignment="Center" VerticalAlignment="Center"/>
    <StackPanel Grid.Column="2" Orientation="Horizontal" VerticalAlignment="Center" Margin="0,0,4,0">
        <Button Content="&#x2212;" Width="32" Height="32" Style="{DynamicResource HeaderButtonStyle}" Click="UIe_header_btn_minimize"/>
        <Button x:Name="UI_btn_maximize" Content="&#x25A1;" Width="36" Height="36" FontSize="20" Style="{DynamicResource HeaderButtonStyle}" Click="UIe_header_btn_maximize"/>
        <Button Content="&#x2715;" Width="32" Height="32" Style="{DynamicResource HeaderCloseButtonStyle}" Click="UIe_header_btn_close"/>
    </StackPanel>
</Grid>
```
- **CRITICAL PyRevit WPF Rules:**
  1. **No `x:Class`:** Never include `x:Class` in the root `<Window>` tag. It causes binding crashes (`Specified class name... doesn't match...`).
  2. **Inject styles via Python:** Do not load shared resources using `<ResourceDictionary Source="..."/>` in your XAML. WPF fails to resolve relative URIs at runtime. Instead, inject them in the python class `__init__` *after* `wpf.LoadComponent`:
     ```python
     from System import Uri, UriKind
     from System.Windows import ResourceDictionary
     import os
     
     style_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'lib', 'OAStyles.xaml'))
     if os.path.exists(style_path):
         res_dict = ResourceDictionary()
         res_dict.Source = Uri(style_path, UriKind.Absolute)
         self.Resources.MergedDictionaries.Add(res_dict)
     ```
  3. **Use `{DynamicResource}`:** Because the shared styles are injected by IronPython immediately after parsing, always use `{DynamicResource StyleName}` instead of `{StaticResource}` on your elements to prevent strict-lookup parse crashes.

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

## Patterns from EF-Tools (Erik Frits)

Reference extension: `C:/Users/omara/AppData/Roaming/MyRevitExtension/EF-Tools.extension/`
Key lib files: `lib/Snippets/_context_manager.py`, `_selection.py`, `_convert.py`, `_filters.py`, `lib/GUI/WPF_Base.py`, `lib/GUI/SelectFromDict.py`

### Transaction context manager
```python
import contextlib
@contextlib.contextmanager
def oa_transaction(doc, title):
    t = Transaction(doc, title)
    t.Start()
    try:
        yield
        t.Commit()
    except Exception:
        t.RollBack()
        raise
# Usage: with oa_transaction(doc, 'Create Views'): ViewPlan.Create(...)
```
Add to `lib/oa_utils.py` when used by more than one tool.

### WPF — never run Revit writes inside ShowDialog event handlers

Transactions inside WPF button-click handlers appear to commit (valid `ElementId`s, no errors) but **all changes are silently discarded**. `TransactionGroup.Assimilate()` also silently fails.

**Rule:** WPF window = data collection only. All Revit writes run in `main()` after `ShowDialog()` returns.
```python
def main():
    window = MyWindow(data)
    window.ShowDialog()
    if window.result_params is None:
        return                       # cancelled
    _run_generation(window.result_params)  # ← Revit writes here
```

### DataGrid checkboxes — use DataGridCheckBoxColumn, not DataGridTemplateColumn

`DataGridTemplateColumn` renders a CheckBox with default `False` and writes it back via `UpdateSourceTrigger=PropertyChanged`, overwriting any initial `True` values in the DataTable. Use `DataGridCheckBoxColumn` instead.

### Version branching
```python
rvt_year = int(app.VersionNumber)

# FilterStringRule: caseSensitive arg removed in 2022
if rvt_year >= 2022:
    fRule = FilterStringRule(pvp, condition, value)
else:
    fRule = FilterStringRule(pvp, condition, value, True)

# Units: UnitTypeId replaces DisplayUnitType in 2021
if rvt_year >= 2021:
    from Autodesk.Revit.DB import UnitTypeId
else:
    from Autodesk.Revit.DB import DisplayUnitType
```

### .NET generic list trick (IronPython)
```python
from System.Collections.Generic import List
list_of_items = List[type(ListItem())]()   # works when List[ListItem]() fails
list_of_items.Add(ListItem('name', element))
```

### ISelectionFilter — reusable classes
```python
class ISelectionFilter_Classes(ISelectionFilter):
    def __init__(self, allowed_types): self.allowed_types = allowed_types
    def AllowElement(self, element):   return type(element) in self.allowed_types
    def AllowReference(self, ref, pt): return False
```

### PickObjects with preselection
Pass currently selected references as the 4th argument so they stay checked:
```python
pre_refs = List[Reference]([Reference(e) for e in pre_selected])
refs = selection.PickObjects(ObjectType.Element, ISF, 'Select', pre_refs)
```

### get_selected_X with fallback picker
Check current selection first; if empty, open a GUI picker:
```python
selected = [doc.GetElement(e) for e in uidoc.Selection.GetElementIds()
            if type(doc.GetElement(e)) in ALLOWED_TYPES]
if not selected:
    all_elems = {e.Name: e for e in FilteredElementCollector(doc)...}
    selected = select_from_dict(all_elems)
```

### Failsafe rename loop
```python
name = desired_name
for _ in range(50):
    try: elem.Name = name; break
    except Exception: name += '*'
```

### DragMove re-import (non-blocking windows)
Module-level imports may be unavailable in event handlers of non-blocking (`.Show()`) windows. Re-import at point of use:
```python
def header_drag(self, sender, e):
    from System.Windows.Window import DragMove
    from System.Windows.Input import MouseButtonState
    if e.LeftButton == MouseButtonState.Pressed:
        DragMove(self)
```

### Set selection after creating elements
```python
uidoc.Selection.SetElementIds(List[ElementId](new_element_ids))
```

### codecs.open for UTF-8 JSON
```python
import codecs, json
with codecs.open(path, 'r', encoding='utf-8') as f:
    data = json.load(f)
```

## Self-Review Rule — enforced on every change

After writing or editing any code, re-read the full affected file before reporting done.
Check for:
- Unused or missing imports introduced by the change
- Names referenced that no longer exist (deleted helpers, renamed vars)
- Transaction / TransactionGroup left open if an unexpected exception escapes
- Edge cases in the logic just changed (off-by-one, wrong condition, etc.)
- Any duplication created by the change (see Duplication rule above)

Fix every issue found before handing back to the user. The goal: the user should never
have to re-run the tool just to hit a second bug caused by the same edit.
