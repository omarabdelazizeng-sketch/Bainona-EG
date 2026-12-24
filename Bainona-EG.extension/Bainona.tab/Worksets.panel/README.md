# Worksets panel

Five tools for workshared models: **Live Watcher**, **Manage** (the Workset Manager), **Review**, **Check** and
**Settings**.
Revit 2024 to 2026. Everything the panel needs is in this folder, except Bainona's own window theme
(`lib/OAStyles.xaml`, `lib/bainona/`), which it uses from the extension.

## Install

1. Copy the `Worksets.panel` folder into `Bainona-EG.extension/Bainona.tab/`.
2. In `Bainona-EG.extension/Bainona.tab/bundle.yaml`, add `  - Worksets` to `layout:` where the panel should
   appear (next to `Coordination`, for example).
3. Restart Revit.

With pyRevit 7 and its new loader the panel shows even without step 2, as the last panel. Do step 2 anyway: the
older loader skips panels that are not listed, and so does the Dev > Panels window.

`startup.py` does not change. The Live Watcher button starts the watcher when pyRevit builds the ribbon.

To remove the panel, delete the folder and the `layout:` line, then restart Revit.

## Update

Delete the old `Worksets.panel` folder, then copy the new one: copying over it would leave removed buttons behind.
Restart Revit. **Do not edit files in it:** the folder is generated from
the author's own plugin, so the next version overwrites local changes. Send changes to the author instead.

## What it stores

| What | Where |
|---|---|
| Workset filters, claims and approvals, one record per user | In the model, in DataStorage elements (schema `IMMWorksetsUserData`). They go on the workset `IMM_Config` if the model has one; the tool never creates it. |
| Personal settings, watcher on/off, activity | `%APPDATA%\Bainona\worksets_*.json` |

## Good to know

- **The author's IMM plugin has the same tools.** If both are installed, switch one Live Watcher off. Otherwise both
  move the same new elements. Filters, claims and approvals are the same data in both, so users of either plugin see each other's.
  Personal settings are separate.
- **Overlap with Coordination.** Workset Rules assigns worksets when you run it; Live Watcher does it while you model.
  Workset Manager's "Relinquish all" does the same job as Relinquish All Mine.
- **Differences from Bainona's code rules.** Workset Manager is modeless: it stays open while you work, and each change
  runs in Revit's API context as its own transaction. Also, control names do not use the `UI_` / `UIe_` prefixes. Both come from the original
  plugin.
- **Status: pending test.** See `TEST_CASES.md` for what to check in Revit.
