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
- **Short tooltips.** They carry no How-To or version, unlike Bainona's other tools: the author asked for that. Both
  are below. `validate.py` accepts it, because neither the tooltip nor the script has a version.
- **Clips.** Four buttons have a `tooltip.mp4` that pyRevit plays in the tooltip: 640 x 400, 0.6 MB in all, drawn, no
  real model. Bainona keeps its tutorial videos out of git. To do the same here, delete the four files; the buttons work
  without them.
- **Status: tested in Revit 2024 on 28.12.2026** on a small one-user model; Settings is still `pending test`.
  Not tested yet: sync, a second user, Revit 2025 / 2027. See `TEST_CASES.md` for what to check in Revit.

## The buttons

### Live Watcher

1.0.0.0 (25.12.2026, tested 28.12.2026)

1. Open Workset Manager and give your workset filters a workset.
2. Leave the watcher on and model as usual.
3. Click this button to pause it; the choice is remembered.

- Starts with Revit; works in workshared project models only.
- An element given a new type moves to the workset that type belongs on.
- Also shows notices: elements on the wrong workset after opening or syncing, and work on a workset a teammate claimed. Choose them in Settings.

Changes:

- 25.12.2026, 1.0.0.0: Short tooltip with a video clip.
- 17.12.2026, 1.0.0.0: Filters, claims and approvals are shared with the author's own plugin. Data from earlier test versions is not read.
- 17.12.2026, 1.0.0.0: Type-change notices show the old and new workset. Rules can use family type parameters and Shared Site.
- 16.12.2026, 1.0.0.0: Reports elements on the wrong workset after open and sync. Follows type changes.
- 15.12.2026, 1.0.0.0: Initial release.

### Manage

1.0.0.0 (25.12.2026, tested 28.12.2026)

1. Worksets page: select a workset, then use the buttons on the right.
2. By category page: pick a workset for a family or type, then Apply.
3. Review page: see what is on the wrong workset; move it or approve it.
4. Workset filters page: pick categories and rules or types, choose the target, Save.
5. Synchronize shares your filters, claims and approvals with the team.

- Filters, claims and approvals are stored in the model, one record per user.
- A claim never locks anything; Make editable does.
- Elements a teammate has checked out are skipped.

Changes:

- 25.12.2026, 1.0.0.0: Short tooltip with a video clip.
- 17.12.2026, 1.0.0.0: Filters, claims and approvals are shared with the author's own plugin. Data from earlier test versions is not read.
- 17.12.2026, 1.0.0.0: Rules offer every type parameter and the Shared Site of links. Tooltips show on greyed-out buttons. Button renamed to Manage.
- 16.12.2026, 1.0.0.0: Stays open while you work. New pages: By category, Review. Filters can match exact types. Replaces Quick Status.
- 15.12.2026, 1.0.0.0: Initial release.

### Review

1.1.0.0 (25.12.2026, tested 28.12.2026)

1. Pick a workset, or All worksets, at the top left.
2. Show finds an element in a view. Press it again for the next view.
3. Move to workset puts the selected red elements on their recommended workset. Pick another in the list to send them there.
4. Approve keeps them where they are; they are not reported again.

- Needs at least one workset filter with a target workset.

Changes:

- 25.12.2026, 1.1.0.0: Short tooltip with a video clip.
- 25.12.2026, 1.1.0.0: One Move to workset button; Recommended is the default in its list. An animated tip shows it the first 5 times.
- 25.12.2026, 1.1.0.0: Columns fit their content; the window grows once if they need more room. Greyed-out buttons say why.
- 17.12.2026, 1.0.0.0: Uses the new filter rules. Button renamed to Review.
- 16.12.2026, 1.0.0.0: Initial release.

### Check

1.0.0.0 (25.12.2026, tested 28.12.2026)

1. Click the button; a notice shows the result.
2. Expand the notice to show or transfer each element.
3. Transfer moves them all; Approve all keeps them where they are.

- When the watcher is not running, the Review page opens instead.

Changes:

- 25.12.2026, 1.0.0.0: Short tooltip with a video clip.
- 17.12.2026, 1.0.0.0: Uses the new filter rules. Button renamed to Check.
- 16.12.2026, 1.0.0.0: Initial release.

### Settings

1.0.0.0 (25.12.2026, pending test)

1. Change what you need and click Save.
2. Restore defaults puts the original values back in the form.

- Saved for this Windows user only, in the Bainona folder under AppData.

Changes:

- 25.12.2026, pending test: Short tooltip.
- 17.12.2026, pending test: Window no longer shows in the Windows taskbar.
- 16.12.2026, pending test: New options: live watcher, wrong-workset notice, show the highlighted element in Review.
- 15.12.2026, 1.0.0.0: Initial release, pending test.
