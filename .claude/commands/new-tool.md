# /new-tool — Scaffold a New PyRevit Pushbutton

You are creating a complete, ready-to-run new tool for the Bainona-EG extension.
The user will describe what the tool should do. Your job is to build every file
it needs so they can reload PyRevit and the button appears immediately.

## Step 1 — Understand the Request

Ask the user (or read their message) for:
- Tool name (becomes folder name, e.g. "Sheet Batch Creator")
- Which panel it belongs in (Coordination, Links, Views, Families, model, Dev)
- Tool type: Simple (script.py only) or WPF (script.py + _window.py + UI.xaml)
- One-sentence description of what it does

If any of the above is missing or ambiguous, ask before proceeding.

## Step 2 — Determine the Folder Path

Use this pattern:
```
Bainona-EG.extension/Bainona.tab/{Panel}.panel/{Tool Name}.pushbutton/
```

If it belongs in a stack, confirm the stack name with the user first.

## Step 3 — Read These Files Before Writing Anything

- `Bainona-EG.extension/lib/oa_utils.py` — note available helpers
- `Bainona-EG.extension/lib/OAStyles.xaml` — note available style tokens
- `docs/new-tool-checklist.md` — follow its rules exactly
- `CLAUDE.md` — review IronPython rules and WPF patterns

## Step 4 — Create the Files

### For a Simple tool, create:

**`script.py`** — Use the boilerplate from `docs/new-tool-checklist.md` exactly.
Fill in the tool name, description, and a sensible starting implementation
based on what the user described. Do NOT use f-strings. Use `# -*- coding: ascii -*-`.

**`bundle.yaml`** — Use this template:
```yaml
title: {Tool Name}
tooltip: >
  Version = 1.0.0.0
  Date    = {today's date DD.MM.YYYY}
  {one-line description}
author: Omar Abdelaziz
```

Do NOT add a Revit version range by default. If a tool genuinely cannot run in
some Revit version, the ONLY keys pyRevit reads are `min_revit_version` and
`max_revit_version` (whole years, compared as integers;
`pyrevit/extensions/__init__.py`). `min_revit_ver` / `max_revit_ver` — which
this template used to suggest — are silently ignored, and a `max_revit_version`
hides the button in every newer Revit until someone edits it.

**`icon.png` / `icon.dark.png`** — Do NOT generate image files. Instead, print
this instruction for the user:
> **Icons needed:** Copy `icon.png` and `icon.dark.png` from any existing
> pushbutton folder as a placeholder. Replace with final art later.

### For a WPF tool, also create:

**`{tool_name}_window.py`** — Window subclass following the pattern in CLAUDE.md.
All event handlers prefixed `UIe_`. No Revit writes inside handlers. Stash
results into `self.result_*` attributes. Close with `self.Close()`.

**`{ToolName}UI.xaml`** — Full XAML layout following the Bainona Corporate
theme: CyberBlack background, BrandEmerald accent, BrandNavy headers,
draggable header bar with minimize + close buttons, action bar at bottom.
Use `{DynamicResource ...}` for all colors. `CanUserSortColumns="False"` on
any DataGrid.
For every tick DataGrid, wire `bainona.grid_ticks.enable_range_tick` with `tick_column` after ItemsSource: Shift-click on a box ticks a range, Extended Shift/Ctrl selection, Space toggles selected tickable rows through existing refresh/count code, preserves selection, and ignores editors, cell edits, Ctrl/Alt, and protected rows.

## Step 5 — Update the Backlog

Open `docs/plugin-ideas.html`. If this tool exists as a "To Do" card, update
its status button text to "WIP". If it is not in the backlog, do nothing —
do not add ad-hoc entries.

## Step 6 — Report to the User

Print a summary:
- Files created (with paths)
- Which oa_utils helpers were used
- What the user still needs to do manually (icons, Revit test, CHANGELOG)
- That the tooltip clip comes after the first passed Revit test (`docs/tooltip-clips.md`); do not make it now
- Reminder: run `python dev-scripts/validate.py` before committing
