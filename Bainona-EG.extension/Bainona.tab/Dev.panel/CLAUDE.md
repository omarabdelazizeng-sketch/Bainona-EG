# Dev panel — notes for agents

## Ribbon panel visibility

Dev → **Panels** edits `%APPDATA%\Bainona\panels.json` for this Windows user/PC.
`lib/bainona/panel_prefs.py` discovers the tab's registered panel layout, flattens
stack button titles, counts pulldown descendants, and manages groups/hidden names.
Only hidden names and custom groups are saved, so new panels appear shown in
automatic Ungrouped. Dev/Help stay locked in Always on. Groups organize the editor,
not the ribbon order. Cancel/close discards the detached editor snapshot; Apply
saves atomically and updates visibility immediately after ShowDialog returns.

`lib/bainona/ribbon_panels.py` matches the live Bainona tab and panel Source.Title
(folder name or bundle title), with a bounded folder-name Id fallback, then sets
AdWindows `RibbonPanel.IsVisible`. It includes invisible panels so Show all can
restore them. There is no Transaction or Revit document write. `startup.py` runs
on startup and pyRevit Reload; one Idling callback applies saved visibility after
UI creation/rebuild and unsubscribes. Errors are logged without blocking startup.

To add a panel, register its folder name in `Bainona.tab/bundle.yaml` and optionally
tag that exact name in `panel_prefs.DISCIPLINES` with a list such as
`['Mechanical']` or `['MEP', 'Structural']`. Unmapped panels use `['All']` and
appear in every quick pick. Mechanical/Plumbing also include MEP-tagged panels.
The new shared modules need a full Revit restart for initial acceptance; editing
ticks later needs neither Reload nor restart. Offline tests: `test_panel_prefs.py`.
