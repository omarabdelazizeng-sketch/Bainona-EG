# Style Guide — Bainona-EG Extension

> Single reference for code conventions, WPF patterns, naming, and imports.
> Last updated: 2026-05-25

---

## 1. IronPython 2.7 Code Style

| Do NOT write | Write instead | Reason |
|---|---|---|
| `f'hello {x}'` | `'hello {0}'.format(x)` | No f-strings in IronPython 2.7 |
| `print(x)` | `output.print_md(...)` | PyRevit output panel |
| `\n` in `__title__` | Plain text only | Literal `\n` appears in ribbon label |
| `from X import *` | Explicit named imports | Prevents hidden name collisions |
| `except: pass` (bare) | `output.print_md(traceback.format_exc())` | Silent failures hide bugs |
| `clr.AddReference` mid-file | All `clr.AddReference` calls at top of file | Import order matters in IronPython |
| `revit.doc` (rpw shortcut) | `__revit__.ActiveUIDocument.Document` | Avoids rpw dependency |

```python
# -*- coding: utf-8 -*-
__title__  = 'Tool Name'      # plain text — NO \n
__author__ = 'Omar Abdelaziz'
```

`__revit__` is injected by PyRevit — add `# noqa: F821` to silence IDE warnings.

---

## 2. File Encoding

- All `.py` files: `# -*- coding: utf-8 -*-`
- Exception: `lib/oa_utils.py` shim uses `# -*- coding: ascii -*-` (it only re-exports)

---

## 3. Entry Point Pattern

Every script ends with:

```python
if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
```

`run_tool` logs a `[LAUNCH]` entry, wraps `main()` in try/except, and shows a
friendly TaskDialog with the log path if an unhandled exception occurs.

---

## 4. Validation — Required Step 1 of Every `main()`

Fail fast before any Revit writes:

```python
def main():
    # [1] VALIDATE
    if doc.IsFamilyDocument:
        TaskDialog.Show('Tool Name', 'Open a project document first.')
        return
    # add further guards as needed
```

Common guards:
- `doc.IsFamilyDocument == False` — unless you explicitly need a family doc
- `doc.IsWorkshared` — for worksharing tools
- Active view type check — for view-dependent tools
- Selection check — for selection-based tools

---

## 5. Transaction Pattern

```python
t = Transaction(doc, 'Undo-stack description')
try:
    t.Start()
    # Revit writes here
    t.Commit()
except Exception as ex:
    if t.HasStarted():
        try: t.RollBack()
        except Exception: pass
    output.print_md('**[ERROR]** {0}'.format(traceback.format_exc()))
    TaskDialog.Show('Tool Name', str(ex))
    return
```

Or use the helper from `bainona.errors`:

```python
from bainona.errors import safe_transaction
ok = safe_transaction(doc, 'My operation', lambda: do_work(), output, __title__)
```

**Never wrap WPF `ShowDialog()` inside a TransactionGroup.**

---

## 6. WPF Tool Architecture

### Critical rule
No Revit writes inside `ShowDialog()` event handlers. The pattern:

1. Event handlers stash choices into `self.result_*`
2. Handler calls `self.Close()`
3. `script.py` reads `window.result_*` **after** `ShowDialog()` returns and does all Revit work there

### File layout
```
My Tool.pushbutton/
├── script.py         ← thin entry point; Revit writes happen here
├── _window.py        ← OABaseWindow subclass; event handlers only
├── UI.xaml           ← XAML layout
└── icon.png          ← 32x32 PNG
```

---

## 7. WPF Naming Conventions

| Prefix | Meaning | Example |
|---|---|---|
| `UIe_` | Event handler (Click, TextChanged…) | `UIe_btn_reload` |
| `UI_` | Named XAML control (`x:Name="..."`) | `UI_links_grid` |
| `_` | Private helper method | `_rebuild_collection` |

---

## 8. OABaseWindow

All WPF windows inherit from `OABaseWindow` (in `lib/bainona/wpf.py`).

```python
# _window.py
import os, wpf
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'UI.xaml')

class MyWindow(OABaseWindow):
    def __init__(self, doc):
        wpf.LoadComponent(self, PATH_XAML)
        super(MyWindow, self).__init__()   # injects OAStyles, wires chrome

        self.doc           = doc
        self.result_params = None   # None = cancelled; set on confirm

        self._load_data()
```

**Provided by OABaseWindow** (do NOT re-implement unless overriding):
- `UIe_header_drag` — window drag
- `UIe_header_btn_close` — close button
- `UIe_header_btn_minimize` — minimize button
- `UIe_header_btn_maximize` — maximize button
- `_confirm(msg)` → `bool`
- `_alert(msg)` → shows a TaskDialog
- `_get_column(grid, header)` → returns `DataGridColumn` by header text

---

## 9. OAStyles.xaml — Color Tokens

Use `{DynamicResource <token>}` in XAML. Never hardcode hex colors.

| Token | Value | Use |
|---|---|---|
| `BrandNavy` | `#1A3A6B` | Primary color, headers |
| `BrandEmerald` | green | Accent — header bar, borders |
| `BrandGold` | `#C9A227` | Secondary accent |
| `BrandWarning` | `#DC2626` | Errors, destructive actions |
| `CyberBlack` | dark | DataGrid background |
| `DeepSlate` | mid-dark | Header/footer bars |
| `BgAlt` | light | Toolbar background |
| `BgCard` | white | Input backgrounds |
| `TextLight` | near-white | Primary text on dark backgrounds |
| `TextMuted` | grey | Labels, hints |
| `BorderLight` | `#D1D9E6` | Grid borders, dividers |

### Predefined button styles
- `BrandPrimaryButton` — main confirm action
- `BrandSecondaryButton` — secondary / cancel
- `BrandGoldButton` — special/export
- `HeaderButtonStyle` — buttons inside the header bar
- `HeaderCloseButtonStyle` — X close button in header

### Loading OAStyles at runtime

```python
style_path = os.path.abspath(os.path.join(
    os.path.dirname(__file__), '..', '..', '..', 'lib', 'OAStyles.xaml'))
res_dict = ResourceDictionary()
res_dict.Source = Uri(style_path, UriKind.Absolute)
self.Resources.MergedDictionaries.Add(res_dict)
```

**Always use absolute URI** — relative URIs fail in PyRevit.
OABaseWindow does this automatically; you do not need to do it manually when inheriting.

---

## 10. DataGrid Pattern (ObservableCollection)

```python
from System.Collections.ObjectModel import ObservableCollection

class MyData(object):
    def __init__(self, ...):
        self.IsSelected = False   # TwoWay binding in DataGrid

# In window __init__:
self._all_items  = list(data)
self._collection = ObservableCollection[MyData]()
self._rebuild_collection()
self.UI_my_grid.ItemsSource = self._collection

def _rebuild_collection(self):
    # Called after any Python-side IsSelected change (toolbar buttons)
    # NOT needed for user checkbox clicks — TwoWay binding handles those
    self._collection.Clear()
    for item in self._all_items:
        self._collection.Add(item)
```

Do **not** use `INotifyPropertyChanged` — IronPython's INPC is unreliable.
For programmatic updates to cell values, call `_rebuild_collection()` to refresh the grid.

---

## 11. Import Conventions

Import from `bainona.*` sub-modules directly. Do **not** add new functions to `oa_utils.py`.

| Need | Import |
|---|---|
| Link helpers | `from bainona.links import get_link_type_name_map, ...` |
| View / level / template helpers | `from bainona.views import get_all_views, get_all_levels, ...` |
| Workset / save / sync | `from bainona.worksets import get_user_worksets, do_sync, ...` |
| Family ownership | `from bainona.families import is_family_in_doc, get_family_owner` |
| File picker | `from bainona.files import pick_files` |
| Geometry / transforms | `from bainona.geometry import transforms_are_distinct` |
| Parameter get/set | `from bainona.params import set_param, get_param_value` |
| Error logging | `from bainona.errors import run_tool, report_error, safe_transaction` |
| WPF base window | `from bainona.wpf import OABaseWindow` |

`oa_utils.py` is a backwards-compatibility shim only. Existing tools still work through it,
but new tools and new helpers always go into `bainona/*.py`.

---

## 12. Adding a New Shared Helper

Rule of three: extract on the **third** usage, not the second.

1. Identify which `bainona/*.py` module the helper belongs to (or create a new one)
2. Write the function there
3. If an existing tool still uses a copy, update it to import from the module
4. Update `CLAUDE.md` → `oa_utils.py — Functions Available` table

---

## 13. Output Panel vs TaskDialog

| When | Use |
|---|---|
| Per-item progress (loop results) | `output.print_md(...)` |
| Fatal validation failure | `TaskDialog.Show(...)` + `return` |
| Unhandled exception | `run_tool` does this automatically |
| Summary at end of tool | `TaskDialog.Show(...)` with count |

Never use `print()` — it writes to stdout which PyRevit does not show.

---

## 14. Versioning Bumps

Edit both `VERSION.md` (number only) and `CHANGELOG.md` (`[Unreleased]` section) for every PR.

| Change type | Bump |
|---|---|
| Bug fix, text/icon change | Patch: `1.0.x` |
| New tool, new feature | Minor: `1.x.0` |
| Breaking architectural change | Major: `x.0.0` |
