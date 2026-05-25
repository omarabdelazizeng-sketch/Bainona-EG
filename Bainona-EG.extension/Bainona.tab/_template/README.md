# Tool Templates

Copy one of the folders below and rename it to create a new pushbutton.
Replace every `<PLACEHOLDER>` marker before using.

| Template | Use when |
|---|---|
| `Simple_Tool.pushbutton/` | Linear script — no WPF window needed |
| `WPF_Tool.pushbutton/` | Table / multi-step UI — needs a WPF window |

## Steps

1. Copy the template folder alongside your target panel folder
2. Rename it: `My Tool Name.pushbutton`
3. Open `script.py` and replace all `<PLACEHOLDER>` markers
4. For WPF tools: also edit `_window.py` and `UI.xaml`
5. Add an `icon.png` (32×32 PNG)
6. Reload PyRevit (Ctrl+F5)

## Rules

- Import from `bainona.*` directly — never add new functions to `oa_utils.py`
- No Revit writes inside `ShowDialog()` — stash results in `self.result_*`, write in `main()`
- All `__title__` values: plain text, no `\n`
- Every `script.py` must end with `run_tool(main, __title__)`
