# New Tool Checklist — Bainona-EG Extension

A step-by-step guide for adding a new tool to the Bainona-EG PyRevit extension.
Updated: 2026-05-25 to reflect `OABaseWindow`, `bainona.*` modules, and `run_tool`.

---

## 1. Two Tool Types

| | **Simple tool** | **WPF tool** |
|---|---|---|
| **UI** | TaskDialog only | Custom WPF window (XAML) |
| **Files** | `script.py` only | `script.py` + `_window.py` + `UI.xaml` |
| **Reference** | `Family Reloader`, `Sync Link Coords` | `Views From Levels`, `View Manager` |
| **When to use** | Linear flow, 1–3 inputs | Table editing, multi-step, progress bar |

**Start from a template — don't copy a working tool.**
Templates live in `Bainona.tab/_template/`. See the README there.

---

## 2. How PyRevit Discovers Tools

```
Bainona-EG.extension/
└── Bainona.tab/
    └── {Panel}.panel/
        └── My Tool.pushbutton/      ← button label = folder name before suffix
            └── script.py
```

- `__title__` in `script.py` overrides the folder name as the ribbon label
- **No `\n` in `__title__`** — PyRevit handles wrapping; `\n` prints a literal newline
- `lib/` is auto-added to `sys.path`
- `__revit__` is injected by PyRevit — add `# noqa: F821` to silence IDE warnings

---

## 3. Required Files

### Simple tool
```
My Tool.pushbutton/
├── script.py
└── icon.png          (32×32 px — copy a placeholder if needed)
```

### WPF tool
```
My Tool.pushbutton/
├── script.py         (thin entry point)
├── _window.py        (OABaseWindow subclass, all event handlers)
├── UI.xaml           (XAML layout)
└── icon.png
```

Both types: add `tooltip.mp4`, a short clip that plays in the tooltip, after the first Revit test has passed. Rules and the
maker: [tooltip-clips.md](tooltip-clips.md).

---

## 4. script.py boilerplate

### Simple tool

```python
# -*- coding: utf-8 -*-
# <Tool description>
# Author: Omar Abdelaziz

__title__  = 'Tool Name'     # plain text, no \n
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = DD.MM.YYYY

<Description>
"""

import traceback

from Autodesk.Revit.DB import Transaction
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument   # noqa: F821
doc    = uidoc.Document


def main():

    # [1] VALIDATE (always first -- fail fast before any Revit writes)
    if not doc.IsFamilyDocument is False:
        TaskDialog.Show('Tool Name', 'Open a project document first.')
        return
    # add more validation here (selection, worksharing, active view type, etc.)

    # [2] DO WORK
    t = Transaction(doc, 'Tool Name')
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

    TaskDialog.Show('Tool Name -- Done', 'Complete.')


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
```

### WPF tool entry point

```python
# -*- coding: utf-8 -*-
# <Tool description>
# Author: Omar Abdelaziz

__title__  = 'Tool Name'
__author__ = 'Omar Abdelaziz'

import traceback
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript
from _window import MyToolWindow

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument   # noqa: F821
doc    = uidoc.Document


def main():

    # [1] VALIDATE before showing the window
    # ...

    # [2] Show window -- NO Revit writes inside ShowDialog()
    try:
        window = MyToolWindow(doc)
    except Exception as ex:
        output.print_md('**[ERROR]** {0}'.format(traceback.format_exc()))
        TaskDialog.Show('Tool Name', str(ex))
        return

    window.ShowDialog()

    if window.result_params is None:
        return   # cancelled

    # [3] Do all Revit work HERE, after ShowDialog() returns
    # ...


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
```

---

## 5. WPF Window class (_window.py)

Inherit from `OABaseWindow`. It auto-injects OAStyles and provides:
`UIe_header_drag`, `UIe_header_btn_close`, `UIe_header_btn_minimize`,
`UIe_header_btn_maximize`, `_confirm(msg)`, `_alert(msg)`, `_get_column(grid, header)`.

```python
# -*- coding: utf-8 -*-
import os, wpf
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'UI.xaml')


class MyToolWindow(OABaseWindow):

    def __init__(self, doc):
        wpf.LoadComponent(self, PATH_XAML)
        super(MyToolWindow, self).__init__()   # injects OAStyles

        self.doc           = doc
        self.result_params = None   # set on confirm; None if cancelled

        self._load_data()

    def _load_data(self):
        pass   # populate controls from doc

    # --- Events ---

    def UIe_btn_ok(self, sender, e):
        # validate, then stash results:
        self.result_params = {'key': 'value'}
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.Close()

    # header chrome is inherited -- do NOT re-implement unless you need
    # to override (e.g. reset result_params on X close)
```

**Critical WPF rule:** No Revit writes inside any event handler. Stash everything
into `self.result_*` and do the writes in `script.py` after `ShowDialog()` returns.

---

## 6. Validation (required Step 1 of every main())

Every `main()` must validate before doing any work. Fail fast with a clear
`TaskDialog.Show` message.

Checklist — validate what applies to your tool:

- [ ] `doc.IsFamilyDocument == False` (unless you need a family doc)
- [ ] `doc.IsWorkshared` matches requirements
- [ ] Active view is the correct type (e.g. Plan, Sheet)
- [ ] Selection contains the expected element types
- [ ] Required families / levels / worksets exist
- [ ] Not inside a transaction group from another tool

---

## 7. Import from bainona.* — never add to oa_utils.py

`oa_utils.py` is now a backwards-compatibility shim. **New tools import directly:**

| Need | Import from |
|---|---|
| Link helpers | `from bainona.links import get_link_type_name_map, ...` |
| View / level / template helpers | `from bainona.views import get_all_views, get_all_levels, ...` |
| Workset / save / sync helpers | `from bainona.worksets import get_user_worksets, do_sync, ...` |
| Family ownership | `from bainona.families import is_family_in_doc, get_family_owner` |
| File picker | `from bainona.files import pick_files` |
| Geometry / transforms | `from bainona.geometry import transforms_are_distinct` |
| Parameter get/set | `from bainona.params import set_param, get_param_value` |
| Error logging / run_tool | `from bainona.errors import run_tool, report_error, safe_transaction` |
| OABaseWindow | `from bainona.wpf import OABaseWindow` |

Add new helpers to the appropriate `bainona/*.py` module if used by more than one
tool. Rule of three: extract on the third copy, not the second.

---

## 8. IronPython 2.7 Rules

| Do NOT use | Use instead |
|---|---|
| `f'hello {x}'` | `'hello {0}'.format(x)` |
| `print(x)` | `output.print_md(...)` |
| `\n` in `__title__` | Plain text — PyRevit wraps automatically |
| `from X import *` | Explicit imports only |
| bare `except: pass` | Always log: `output.print_md(traceback.format_exc())` |
| `revit.doc` (rpw shortcut) | `__revit__.ActiveUIDocument.Document` |
| `clr.AddReference` mid-file | All at top of file |

---

## 9. Before Promoting to Main

- [ ] All items in this tool's `TEST_CASES.md` ticked
- [ ] Tool version is `x.c.v.b` (see `CLAUDE.md` > Versioning), the same string in `__doc__` AND `bundle.yaml`; a new tool is `1.0.0.0` with a `pending test` Last Updates line until its first Revit run passes
- [ ] `tooltip.mp4` made and seen playing in Revit (`docs/tooltip-clips.md`), unless the button has no workflow
- [ ] `CHANGELOG.md` entry under `[Unreleased]` (the extension-wide version, bumped by `/pr`)
- [ ] Any new shared helper added to `bainona/*.py`, not copy-pasted
- [ ] PyRevit reload done in a clean Revit session — button appears, no Python errors
- [ ] Report Bug dialog shows a `[LAUNCH]` entry for this tool after clicking it

---

## 10. Quick Pre-Commit Checklist

- [ ] Folder ends with `.pushbutton`, has `icon.png`
- [ ] `__title__` is plain text (no `\n`)
- [ ] All imports explicit (no wildcards), all used
- [ ] `run_tool(main, __title__)` is the entry point
- [ ] Step 1 of `main()` is validation
- [ ] No Revit writes inside `ShowDialog()` handlers
- [ ] Tick grids: wire `bainona.grid_ticks.enable_range_tick` with `tick_column` after ItemsSource for Shift-click on the boxes, Shift/Ctrl selection + Space, editor guards, protected-row skips, and the existing tick/count/refresh path.
- [ ] Every step that can fail has try/except with `output.print_md` + `TaskDialog`
- [ ] No bare `except: pass`
- [ ] Every transaction has a rollback path
- [ ] New helpers go in `bainona/*.py`, not `oa_utils.py`
