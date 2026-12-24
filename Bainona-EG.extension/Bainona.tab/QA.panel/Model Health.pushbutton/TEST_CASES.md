# Model Health 1.0.0.0 -- test cases (Revit 2025, English UI)

New lib modules: a pyRevit **Reload** is enough the first time (a full Revit restart after later edits to them).
Status: pending test. Offline checks done: pure modules (defs, standards, store, report) under CPython,
all four XAML files parsed and rendered with OAStyles (light + dark).

## Open / first scan
1. New model (never scanned): the button opens Settings with the blue "First scan" note and SAVE & SCAN only.
2. SAVE & SCAN: progress row shows "Step n of 9", Cancel works ("Cancelling after this step ...").
3. After the scan: ring, verdict, chips, date line "Scanned ... | First scan of this model".
4. Close and open again: "Showing the last saved scan (...)" in the status bar, no automatic scan.
5. Ctrl+Z history in Revit is empty after a scan (scan is read-only).

## Main window
6. Click an area card: grid shows only that area; "All areas" clears it.
7. Show: All / Fail + Warn / Fail / Warn / Pass / N/A / Excluded. Search by id, name, value.
8. Pick a check with elements: Select (selects in Revit), Copy IDs (";" list), double-click a row = Show.
8b. Click an Element ID (blue link): that one element is shown (same as Show).
8c. Show on model elements: a 3D view "Model Health" is made the first time and opened, section box off,
    zoomed to the elements, elements selected. Show again on other elements: the SAME view is reused (no new views).
8d. Section Box: the same "Model Health" view gets a section box around the elements (+ about 0.45 m) and zooms to it.
    Show after it turns the box off again. One Ctrl+Z step each ("Model Health - Show / Section Box").
8e. Show on a view (e.g. V3 / V1 rows): that view opens. On 2D / view-specific elements or rooms: Revit's own Show
    (opens a plan). Section Box on those: message, nothing changes.
8f. Workshared, a colleague owns the "Model Health" view: your own "Model Health - <user>" view is used.
8g. NEW SCAN after Show: the "Model Health" view is not counted in the view checks.
9. Isolate in a plan view: elements temporarily isolated, the window stays open. Isolate on a sheet: message.
10. Light and dark theme (Bainona theme setting): pills, cards, ring readable.

## Modeless window (Revit stays usable)
M1. Open Model Health: you can click, select, draw and change views in Revit while it is open.
M2. Click the Model Health button again: no second window - the open one comes to the front (also when minimized).
M3. NEW SCAN, then pan / zoom / select in Revit during the scan: Revit answers between the steps; the scan ends normally.
M4. Start a Revit command (e.g. Wall, still placing) and press NEW SCAN / Select / FIX: the request waits
    ("Revit is busy ...") and runs as soon as you finish or Esc the command.
M5. Select / Show / Isolate: the elements are selected / shown / isolated; the window stays open, status bar says how many.
M6. FIX: list opens, APPLY -> one Ctrl+Z step "Model Health - ..."; the model is scanned again; the window stays open.
M7. Open a second model and make it active, then press NEW SCAN or FIX: message "This window belongs to <model>".
    Switch back: it works again.
M8. Close the model while the window is open: the window closes by itself.
M9. pyRevit Reload while the window is open: the window closes by itself; the button opens a fresh one.
M11. Drag the window (and the Settings / History / Fix windows) by any empty part of the top bar: it moves.
M10. Close the window during a scan: no error, nothing keeps running (the pyRevit output stays quiet).
## Fixes (each = one Ctrl+Z)
11. D1 with unpinned levels/grids: FIX -> list -> APPLY TO n -> "Fixed: n element(s)" and the model is scanned again.
11b. Click "Auto-fix" in the Fix column of a row: that row is selected and its fix list opens at once
    (same as selecting it and pressing FIX below). Hover underlines it. Rows without a fix show nothing.
12. F3, L3: pins. L5: Attachment -> Overlay.
13. D2 / D3 in a model without the datum / scope-box workset: confirm says "will be created"; workset created.
14. L6: each Revit link (and its type) moved to "X-<link name>". CAD links are not in L6 any more.. L7: CAD links (not Current View Only) on another workset -> FIX -> moved (instance + type) to "X-LINK-CAD",
    workset created when missing. Current View Only CAD links are not listed and not moved.
14c. D5 FIX: list of empty user worksets, all ticked. DELETE n -> worksets gone (one Ctrl+Z), model rescanned.
     Active workset: shows a note and is not deleted. Owned by another user: in Skipped.. D5: tick 2, APPROVE 2 -> window rescans, D5 value shows "(+2 approved)" and they no longer count.
     Open FIX again: approved rows unticked, Detail "Approved - kept empty"; tick one, UNAPPROVE 1 -> counts again.
     Saving Settings (what to check) keeps the approvals.. Approve until D5 passes: the Fix column shows "Edit" (FIX button below reads EDIT) and still opens the list,
     so approved worksets can be unapproved. No empty worksets at all: "nothing to delete or approve".
15. V2 / V4 / G3 / C2: red DELETE n button; untick some rows (also Shift-select + Space); only ticked ones deleted.
16. C1: summary rows per category, DELETE n; up to 5 purge passes.
17. FIX SAFE ITEMS: one row per sub-fix (F3, D1, L3, D2, D3, L6, L7); untick one; only the rest applied.
18. Workshared, element owned by another user: listed under "Skipped ... owned by <user>", not changed.
19. Nothing to fix (already fine): "Nothing to fix - it is already fine."
20. Non-workshared model: D2 / D3 / L6 / L7 FIX says there are no worksets; workset checks N/A.

## Settings
21. Untick a few checks: they show Excluded, not counted in the score; date line gets "settings changed" next time.
22. Untick everything -> "Tick at least one check."
23. Standards: change a threshold, Warn < Pass for a LOWER rule -> error list; valid change -> "custom standards".
24. Shared file: Browse to a new .ini on the server, SAVE -> file written; second PC pointing to it uses the same values.
25. Reset to default, Import, Export round trip.. Change the CAD-link workset name, SAVE & SCAN: L7 now checks against the new name; the change counts in "differ from the default".

## History / export
26. HISTORY after 3+ scans: chart with bands, dashed segment after a settings change, area line from the combo,
    cancelled scans listed but not drawn. Double-click a dot or row -> opens that scan in the main window.
27. EXPORT English: HTML opens in the browser (print to PDF on A4), .xlsx next to it (Summary, Checks, Fix plan,
    History, one sheet per area; coloured statuses).
28. EXPORT Arabic: right-to-left page and sheets, numbers not flipped, file name ends with _AR.
29. Excel file open while exporting again: clear message, no crash.
