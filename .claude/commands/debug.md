# /debug — IronPython/WPF Debug Agent

You are diagnosing a bug in the Bainona-EG PyRevit extension.
Work systematically. Do not guess. Read the actual code before suggesting fixes.

## Step 1 — Get the Error

Ask the user for:
1. The exact error message (full traceback if available)
2. Which tool is failing
3. What action triggered it (button click, dialog open, specific selection)
4. Whether it was working before (regression) or never worked

## Step 2 — Read the Relevant Files

Read ALL files for the failing tool before diagnosing:
- `script.py`
- `_window.py` (if WPF tool)
- `UI.xaml` (if WPF tool)
- `Bainona-EG.extension/lib/oa_utils.py` if the tool imports from it

## Step 3 — Run the Automated Validator

```
python dev-scripts/validate.py
```

Report its output. Fix any issues it finds first before deeper investigation.

## Step 4 — Systematic Diagnosis Checklist

Work through these in order. Stop at the first confirmed cause.

### Encoding / Syntax
- [ ] File header: `# -*- coding: ascii -*-` present?
- [ ] No f-strings (`f'...'`) — IronPython 2.7 does not support them
- [ ] No walrus operator, no `match` statements, no type hints
- [ ] All strings use `.format()` or `%` formatting

### Imports
- [ ] All `clr.AddReference()` calls at top of file (never inside functions)
- [ ] No `from rpw import ...` (rpw is not available in this extension)
- [ ] `__revit__` usage has `# noqa: F821` comment

### WPF / Transaction Architecture (if WPF tool)
- [ ] Are any Revit writes (Transaction, doc.Delete, etc.) happening inside
  a WPF event handler or inside `ShowDialog()`? → This is the #1 silent bug.
  Move ALL Revit writes to script.py, after `ShowDialog()` returns.
- [ ] Is `TransactionGroup` wrapping a `ShowDialog()` call? → Never allowed.
- [ ] DataGrid: `CanUserSortColumns="False"` present?
- [ ] XAML loaded with absolute path via `Uri(style_path, UriKind.Absolute)`?

### Revit API
- [ ] Check LESSONS_LEARNED.md for known issues with this API area
- [ ] `RevitLinkType.Name` → use `Element.Name.GetValue()` instead
- [ ] Transaction rollback path present in every try/except?
- [ ] `doc.Regenerate()` called after `Activate()` on a FamilySymbol?

### ObservableCollection / DataGrid
- [ ] After Python-side changes to `IsSelected`, is `_rebuild_collection()`
  called to refresh the UI? (TwoWay binding only handles user checkbox clicks)

## Step 5 — Propose the Fix

- Show the exact lines to change (before/after)
- Explain WHY this caused the bug, not just what to change
- After fixing, add an entry to `LESSONS_LEARNED.md` if this was a non-obvious
  API behaviour or WPF quirk that took real time to diagnose

## Step 6 — Verify

After applying the fix, remind the user:
1. Reload PyRevit (pyRevit tab → Reload or Ctrl+F5)
2. Test the exact action that triggered the bug
3. Check the pyRevit output panel for any remaining errors
