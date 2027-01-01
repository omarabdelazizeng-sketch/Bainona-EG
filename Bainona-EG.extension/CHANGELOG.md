# Changelog

All notable changes to Bainona-EG are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [1.77.1]
### Fixed (developer script, nothing to test in Revit)
- **`dev-scripts/revit_bench.py`** works on a PC that cannot reach GitHub: a branch that another machine fetched
  into the repository in the last 12 hours is tested, and its age is printed. Older or unconfirmed copies are
  still refused, and so is a branch that GitHub says is gone.
- `revit_bench.py origin/<branch>` tests GitHub's copy when the local branch is behind it; the warning about a
  newer copy on GitHub now shows that command.

## [1.77.0]
### Added (Panel Load Bridge 1.7.0.0, confirmed in Revit 2024; Reload is enough after 1.76.2)
- **Leftover loads.** Deleting a copied board in Revit leaves its small load families behind, and pasting a board or its
  loads brings in loads with no circuit; copying the board again then doubled them. The tool now counts the loads no panel
  uses when it starts and offers to delete them with their empty circuits, in one undo step. Loads on a panel, pinned or
  grouped loads, loads borrowed by someone else and circuits that hold a real device are left alone.

## [1.76.2]
### Fixed (Panel Load Bridge 1.6.3.0, tested in Revit 2024 by Claude; `lib/` changed, full Revit restart needed)
- **Running it again updates boards in place.** Only the load and power factor of a copied board change; its name, feeder,
  position, workset and circuits stay as the team left them. New carriers are added only for a new load type.
- A load type removed from the link no longer stops the run: its carriers go to zero and the log says so.
- A linked SMDP's own load uses its own diversity, so the load after diversity matches the link (ESMDB-B1: 216.86 kW, was 214.72).
- A circuit that ends at an empty control panel is counted. ESMDB-B2 was 45 kW short.
- Carrier families renamed in the model (`BEC_Load_...`) are reused, so no second set of load families is loaded.
- A board that fails to update keeps its old values and the run goes on with the others.
- "Compare with source" shows the load after diversity.

## [1.76.1]
### Fixed (Sheet Studio 1.14.1.0, tested in Revit 2024 by Claude; no `lib/` change, Reload is enough after 1.75.0)
- **Apply, Rename and Excel sync** no longer overwrite a value that somebody changed in Revit after the list was read. That
  cell is not written, stays waiting and says the value it has now; the other cells are applied. Apply again writes it.
- A title block hidden on its sheet counts when you change its type, as it does in the list.
- A change that cannot be prepared no longer leaves a transaction open.

## [1.76.0]
### Added (Sheet Studio 1.14.0.0, tested in Revit 2024 by Claude; no `lib/` change, Reload is enough after 1.75.0)
- **Export list:** Show (all, ticked, unticked, problems, failed) with counts, search, sorting by column, Paper and
  Orientation. They change the view only, never what is exported or its order.
- **Sheets page:** Tick / Untick selected rows and Invert ticks in the cell menu; a search box in the column menu.
- **Window:** fits the screen it opens on and comes back at its last size and place, also with screens of different scaling.

These were the last things only Sheet Studio (old) had.

## [1.75.0]
### Added (Sheet Studio 1.13.0.0, tested in Revit 2024 by Claude; `lib/` changed, restart Revit)
- **Revisions page:** the revisions of the model with their sheet and cloud counts, and a table of sheets and revisions. Click
  a cell, or use Put on / Take off ticked; the changes wait for Preview and Apply with all other edits.
- **New revision...** and **Remove clouds...**, which lists every cloud, where it is drawn, its sheets and tags before
  anything is deleted, with the reason when a cloud cannot be.
### Fixed (Remove Clouds, both Sheet Studio buttons)
- One cloud that cannot be deleted (issued revision, group placed twice) no longer stops all the others.
- Clouds in views, dependent views and legends count for every sheet that shows them.

## [1.74.0]
### Added (Sheet Studio 1.12.0.0, tested in Revit 2024 by Claude; no `lib/` change, Reload is enough after 1.73.0)
- **Excel > Export into a template:** the ticked or shown sheets go into a copy of your own formatted `.xlsx`, a TIDP or any
  list. Choose once what each column gets; the choices are saved per user, for several templates. Logo, colours, drop-down
  lists, formulas, table and print area follow the new number of rows. The template itself is never changed.
- A list that would run over something under it, a Total Row or an array formula is refused with what to do.

## [1.73.0]
### Added (Sheet Studio 1.11.0.0, tested in Revit 2024 by Claude; `lib/` changed, restart Revit)
- **Excel menu on the Sheets page:** export the ticked or shown rows with the columns shown, edit them in Excel, import the
  file back. The changed cells go into the grid as waiting edits, then Preview changes and Apply. Link a workbook moved here.
- The file keeps a hidden copy of what was exported, so only cells changed in Excel come back. A value changed in Revit too
  is not ticked. Files from the earlier Sheet Studio can be imported.
### Fixed (new Sheet Studio only)
- `001` or `1-2` typed in the exported list stays text; hidden characters no longer come back as changes.

## [1.72.0]
### Added (Sheet Studio 1.10.0.0, tested in Revit 2024 by Claude; no `lib/` change, Reload is enough)
- **Excel link on the Sheets page:** a TIDP is recognised by itself, any other sheet list is matched once (tab, header row,
  columns). Sync now shows new sheets, changed values, moved numbers and problems; only ticked rows are written, in one undo
  step. The link and what was last taken for each sheet are saved in the model. The workbook is never written.
- A value changed in both places, a number that moved and a number with another name wait for a person: never ticked by
  default. Sheets missing from Excel are listed, never deleted.
- Numbers such as `001` and `1-2`, accents and Arabic arrive as Excel shows them; dates arrive as dd/mm/yyyy.

## [1.69.0]
### Added (Sheet Studio 1.9.0.0, tested in Revit 2024 by Claude; `lib/` changed, restart Revit)
- **New sheet menu:** blank sheets, from a template sheet, one per level, from views (one sheet each or all on one), from
  an Excel list, placeholders. One window shows every sheet before it is made; numbers and names can be changed there.
- **Placeholders in the Sheets page:** a filter shows them with a mark; Convert... makes real sheets, plain or like a
  template sheet. Export and Sets leave them out.
### Changed
- A view that does not fit is still placed, and the footer says that it runs over the sheet edge.
### Fixed
- **Excel list (both Sheet Studio buttons):** a row with an unknown title block is reported; it used to be made without one.
- **Title block filter:** "(no title block)" and "2 title blocks" find their sheets; they showed nothing.

## [1.68.0]
### Added (Sheet Studio 1.8.0.0, tested in Revit 2024 by Claude; `lib/` changed, restart Revit)
- **Export page: everything the old Export had.** Views and schedules as a source, with their own search and filters;
  DGN, DWF, images, NWC, IFC and schedules to Excel; the IDS check with Failing elements (select, or a new 3D view);
  a folder dialog (names, one per format, single files elsewhere); the issue record with its register; a CSV report.
### Fixed (both Sheet Studio buttons use this code)
- **DGN:** Revit's question about elements a DGN cannot hold is answered with "Export to DGN" and noted on the file; it
  used to fail the file.
- **Images:** JPG and TIFF files are planned with their real extension, so "skip existing" and clashes see them.
- **IFC:** an IDS report that is open in Excel no longer marks a good IFC as failed.
- **Schedules to Excel:** decimal commas are read as the project shows them; column widths come from the table itself.
- **Issue register:** an issue record that cannot be read is reported; the failure list of an IDS check stays out of it.
- **DWF / IFC:** the run stops when Revit has not finished undoing the temporary change these formats need.

## [1.67.0]
### Added (Sheet Studio 1.7.0.0, tested in Revit 2024 by Claude; `lib/` changed, restart Revit)
- **Export page: PDF and DWG.** The ticked sheets become a list of files with name, folder and status before anything is
  written. One PDF per sheet, one for all or one per group; Vector / Raster; DWG setup, xrefs and AutoCAD clean-up; file
  name patterns; saved profiles (the same files the earlier tool uses); progress with Cancel. While Revit exports, the
  window and Revit are locked except for Cancel.
### Fixed (both Sheet Studio buttons use this code)
- **Export:** one file open in another program fails alone and the rest are still exported; its old copy stays. "Skip
  existing" no longer adds new xrefs beside a kept DWG. Long final folders are checked before xrefs are moved. Revit's
  save reminders no longer fail a file.
- **AutoCAD clean-up:** says when a sheet has no title block; a missing xref can no longer be mixed up with another one;
  content inside a second title block is kept.
- **Sheet Studio:** ticking "replace" for one saved set no longer carries over when another name is typed.

## [1.66.1]
### Fixed (Sheet Studio 1.6.1.0, tested in Revit 2024 by Claude)
- **Sheet Studio:** Apply and Preview changes work while the first value is still being typed. They stayed grey until
  Enter was pressed.
### Changed
- **Records:** 1.66.0 said the owner had confirmed Sheet Studio 1.6.0.0. That was wrong: it was merged before a live
  test. Claude tested it in Revit 2024 on 29.12.2026, after the merge; see the tool's `TEST_CASES.md`.

## [1.66.0]
### Added (Sheet Studio 1.6.0.0, tested in Revit 2024 after the merge; `lib/` changed, restart Revit)
- **Sheets page completed.** Filter by any sheet parameter; Drawn By, Checked By, Appears In Sheet List, Revision date
  and Views columns; copy / paste a column (also from Excel), clear, fill down, right-click cell menu; Ctrl+F.
- **Rename selected:** sheet values and a counter in the new text, match case, untick rows to leave out.
- **Duplicate:** as dependent views; choose legends, schedules, revisions and sheet values. Every title block is copied
  with its values, split schedules are copied whole, and copied views keep their exact place on the sheet.
- **Delete:** shows which views are left without a sheet and can delete them in the same undo step.
### Fixed
- **Sheet Studio:** renames can shift numbers; numbers are checked per Sheet Collection (Revit 2025+); borrowed elements
  are refused before Duplicate and Delete; deleting the sheet you are looking at works; a value still being typed is
  no longer lost when a toolbar button is clicked; editing revisions on several sheets changes only the revisions you
  click; issued revisions are never added or removed; new sheets are ticked and scrolled to.
- **Remove Clouds (both Sheet Studio buttons use this code):** with no revision ticked it deleted every cloud; now it
  deletes nothing. Models that number revisions per sheet no longer stop the revision list from loading.

## [1.65.0]
### Added (Family Purge 1.1.0.0, tested in Revit 2024 and 2025; `lib/` changed, restart Revit)
- **Family Purge** (Families panel): lists the families of open models, closed models and `.rfa` files with their
  real sizes. **Clean inside** removes unused content in each ticked family and loads it back; **Delete unused**
  removes families Revit lists as unused. Originals are kept in `Documents\Bainona Family Backups`. Open models are
  not saved; closed ones are saved after a backup copy, or synced when workshared. Revit warnings never stop a scan;
  they are listed after a clean or delete.
- **Tick grids:** `enable_range_tick` has a new option, `tick_column`. Shift-click on a tick box ticks the range, and
  a click on a highlighted row's tick box changes every highlighted row. Only Family Purge uses it so far.
- **Checks:** `dev-scripts/wpf_clicks` runs a tool window outside Revit and clicks it for real.
### Changed
- **Relinquish All Mine:** its file checks moved to `lib/bainona/model_files.py`, shared with Family Purge. No change
  in behaviour intended.

## [1.64.0]
### Added (tooltip clips; the Renumber clip was seen playing in Revit 2024)
- **Tooltip clip maker** `dev-scripts/make_tooltip_clip.ps1`: draws the short clip that pyRevit plays when the mouse rests
  on a button, from a small scene file and the tool's real window with made-up data. Nothing to install. The idea and
  look come from IMM-Tools by Islam Abohadia (MIT); the maker is our own.
- **Rules** for clips on all buttons: `docs/tooltip-clips.md`. `test_tooltip_clips.py` checks size, length and scenes.
- **Renumber** has the first clip made this way.
- `render_xaml.ps1`: `-SetProps`, `-Bounds`, `-Scale`, `-Width` and `-Height`.

## [1.62.0]
### Changed (Worksets panel, tested in Revit 2024: Review 1.1.0.0; Live Watcher, Manage, Check 1.0.0.0)
- **Worksets panel**, the author's update of 25.12.2026 (Islam Abohadia), merged with the 1.61.0 review fixes, which
  the office server copy does not have:
  - **Review**: one **Move to workset** button; "Recommended" is the default in its list. A short animated tip shows it
    the first 5 times. Columns fit their content, and greyed-out buttons say why.
  - **Tooltips** are short and, except for Settings, play a small clip. Versions, How-To and history moved to the
    panel's `README.md`.
  - Fixed here: the workset picked for **Move to workset** stays picked when the page reloads (it fell back to
    "Recommended"); the tip's timer stops when the window closes; personal settings are replaced in one step, so an
    interrupted save cannot lose the Live Watcher on / off choice.
  - Tested on a small one-user model. Settings is still `pending test`; sync and a second user are not tested yet.
  - Needs a full Revit restart (the panel's own `lib/` changed).

## [1.61.2]
### Changed (repository checks and workflow, nothing to test in Revit)
- **Checks:** `run_checks.py` runs four checks at a time and the window render test six windows at a time. Same 95
  checks, about 20 seconds instead of more than two minutes on the office PC.
- **Workflow:** tool code is reviewed by the second Claude account before the Revit test and before publishing, so
  its findings do not cost another round on GitHub (`.claude/skills/test-in-revit/SKILL.md`).

## [1.61.1]
### Fixed (Relinquish All Mine 1.1.2.0, tested in Revit 2024)
- **Relinquish All Mine, For another user:** works on a PC whose Revit.ini has no `Username=` line. It used to
  stop with "Revit.ini has 0 "Username=" lines; expected exactly one". Such a file is normal: Revit then uses
  a default name. The line is added under `[Partitions]` for the second Revit and removed again afterwards.
- **Relinquish All Mine, For another user:** a Revit.ini that is locked for a moment no longer leaves the run
  "still active" for up to 60 minutes; the tool says so and puts the name back on the next run or Revit start.

## [1.61.0]
### Added (pending test: Worksets panel, five tools at 1.0.0.0)
- **New Worksets panel**, next to Coordination. Written by Islam Abohadia and first deployed only from the office
  server; this release brings it into the repository, with three review fixes (below).
  - **Live Watcher** (on / off): puts each new, pasted or retyped element on the workset its filter names, inside
    the same undo step. Does nothing in a model without workset filters that have a target workset.
  - **Manage**: worksets, claims, By category, Review and Workset filters pages. Stays open while you work.
  - **Review** and **Check**: elements on the wrong workset; move them or approve them.
  - **Settings** (slide-out): personal options.
- **Panels button**: lists the Worksets panel, and now counts toggle buttons (`.smartbutton`) such as Live Watcher.
  Needs a full Revit restart (shared lib).
- **Worksets review fixes** (differences from the server copy):
  - Saves now check that Revit really committed (`bainona.transactions.commit`); a rolled-back save keeps your
    unsaved edits instead of reporting success. Same check in the default 3D view and workset isolate.
  - Manage keeps unsaved filter edits after a claim change, a new workset, or deleting an unrelated workset.

## [1.60.6]
### Added (docs, nothing to test in Revit)
- **Planning skills setup:** `CLAUDE.md` gets an "Agent skills" block and `docs/agents/` explains it, for
  the Matt Pocock planning skills (`/wayfinder`, `/grill-with-docs`, `/to-spec`, `/to-tickets`). Their
  tickets are local markdown files in the main checkout's `.scratch/` (now in `.gitignore`), never
  GitHub Issues, because the repo is public. A glossary and ADRs will live at the repo root once needed.

## [1.60.5]
### Fixed (Relinquish All Mine 1.1.1.0)
- **Relinquish All Mine:** each model is now released from a temporary LOCAL copy (made with
  `WorksharingUtils.CreateNewLocal` in `%TEMP%\Bainona_RAM`, deleted afterwards) instead of opening the
  central file itself, and a failed open is retried (a second fresh local copy, then the central
  directly). For another user failed on a real office central with "A managed exception was thrown by
  Revit or by one of its external applications": the journals showed that in the newly started second
  Revit the FIRST open sometimes crashes inside Revit ("catch SelectedPartitionsForEdit", local copy and
  central alike; the Steel Connections add-in error that follows is only a side effect), while the next
  open works. Failure messages now include the .NET inner exception.
- **Relinquish All Mine 1.1.1.0** confirms this fix and the 1.59.2 open/linked fix, tested in Revit 2024: a real office central released for a colleague through the local copy (18 s), and a test user's 3 levels + 1 workset released on the final code; `%TEMP%\Bainona_RAM` was empty afterwards.


## [1.60.4]
### Fixed (Panel Load Bridge 1.6.2.0, tested in Revit)
- **Panel Load Bridge, theme**: a thin divider now separates the grid toolbar from the grid, and the workset box in
  the first window matches the board box. Both windows were checked offline in Light and Dark; the old "Corporate
  Light" colours were already gone. Tool files only: a pyRevit Reload is enough.

## [1.60.3]
### Fixed
- **sync-to-server.bat**: after copying, a list-only robocopy pass checks that the server matches the
  checkout and reports the sync as FAILED if any file is still missing or different. This catches a server
  copy that has a tool's button but not the shared `lib\bainona` modules it imports, which is what made
  Data Link stop with `cannot import data_link_collect from bainona` on a colleague's PC. The script also
  warns, and asks Y/N, when the checkout is not on `main` or the extension folder has uncommitted changes,
  because the server is for confirmed work only.
- **Error dialog** (`bainona/errors.py`, every tool, tested in Revit 17.12.2026): when a tool stops on an ImportError,
  the dialog and `errors.log` name the `lib\bainona` folder that was loaded and say to re-sync and restart
  Revit. Needs a full Revit restart (shared lib).

## [1.60.2]
### Fixed
- **DWG Layers toolbar** (DWG Layers 1.0.1.0, tested in Revit): on a window that was not maximised the buttons were cut off
  ("Select Nor", "Apply Profil", "Set Weigl") and "Hide all" slid under "Save Profile". Buttons now size to
  their labels and both toolbar rows wrap to a second line when the window is narrow. "Show all" / "Hide all"
  are renamed "Show ticked" / "Hide ticked": they only ever acted on ticked layers.

## [1.60.1]
### Changed (Symbol & Detail Catalog 1.0.1.0, tested in Revit)
- Template > Legends: the **List Symbols & Detail Catalog** button is now titled **List Symbols & Details**
  (shorter on the ribbon; folder name unchanged).

## [1.60.0]
### Added (pending test: Model Health 1.0.0.0)
- Model Health was written by Walid Qasim and first deployed from the office server; this release brings it into the repository unchanged.
- **New QA panel: Model Health 1.0.0.0.** Moved from the stand-alone Model Health add-in, in the Bainona look
  (Field Atlas Blue, light / dark). Read-only scan of 38 checks in 8 areas, scored 0 - 100, with progress and Cancel;
  every scan is saved to `%APPDATA%\Bainona\health\<model>\`. Area cards, status filter and search, element list with
  Select / Show / Isolate / Copy IDs. One-click fixes (F3, D1, L3, L5, D2, D3, D5, L6, L7, V2, V4, G3, C2, C1) and FIX SAFE
  ITEMS: the list is shown and ticked first, each fix is one transaction (one Ctrl+Z), elements owned by others or
  changed in central are skipped and listed. Fix warnings are recorded, never deleted. Settings: what to check per
  model, office standards (thresholds, weights, workset names; optional shared .ini). History: score over time.
  Export: HTML report + Excel file (status colours, right-to-left sheets) in English or Arabic.
  Built-in standards (first use on any PC): datum workset "Shared Levels and Grids", scope-box workset
  "BEC-AR-SCOPE BOXES & REFERENCE PLANS", link prefixes "X-" | "X-LINK", CAD-link workset "X-LINK-CAD", model size (F1) Pass <= 200 MB / Warn <= 300 MB, Good from 85, Needs follow-up from 65.
  New check L7 (not in the original 37): CAD links (not Current View Only) must be on the CAD-link workset;
  its FIX moves them there (instance + type) and is part of FIX SAFE ITEMS. L6 now checks Revit links only.
  D5 (empty worksets) FIX lists the empty user worksets: DELETE the ticked ones (anything Revit still keeps on
  them is moved, never deleted) or APPROVE the ones the model keeps empty on purpose - approved ones stop counting
  (saved per model on this PC, UNAPPROVE undoes it; when D5 passes the link reads "Edit" and still opens it). Clicking "Auto-fix" in the checks grid opens that check's fix.
  The QA panel sits between Sheets and Help. Icon: shield with a pulse line and a green check badge.
- New pure modules `lib/bainona/health_defs.py`, `health_standards.py`, `health_store.py`, `health_report.py`;
  Revit modules `health_scanner.py`, `health_fixes.py`. New, so a pyRevit Reload is enough the first time.


## [1.59.2]
### Fixed (pending test: Relinquish All Mine)
- **Relinquish All Mine -- For another user:** models open or linked in the current Revit could not be
  ticked, so a colleague's elements could not be released while a host model that links them was open.
  Those rows are now tickable (status in the caution colour: "Linked in an open model: For another user
  can run it; ..."), because the release runs in a second Revit with nothing open. Your own Relinquish
  still skips them and says so in its confirmation. Read-only, other-version, not-workshared and missing
  files stay locked for both. The Status column shows its full text as a tooltip.
- `dev-scripts/test_relinquish_files.py`: offline tests of `ram_files.classify` (Revit stubbed), in CHECKS.


## [1.59.1]
### Changed
- **Relinquish All Mine 1.1.0.0:** "For another user" tested in Revit 2024 (automated: a test user's
  borrowed levels and workset released through the second Revit, Revit.ini username restored, second
  Revit closed by itself). Version raised from 1.0.0.0 `pending test`.


## [1.59.0]
### Added (pending test: Relinquish All Mine 1.0.0.0)
- **Relinquish All Mine -- For another user:** releases a colleague's borrowed elements in the ticked
  centrals when they forgot to relinquish. Behind a shared password (only a salted PBKDF2 hash is stored,
  set with `dev-scripts/set_relinquish_password.py`; no hash file = feature off, 3 wrong tries per Revit
  session). The tool writes a job file, puts the colleague's name in the `Username=` line of Revit.ini,
  starts a second Revit (which runs under that name), and puts your name back as soon as that Revit starts.
  The second Revit opens each central with worksets closed, syncs with every relinquish option and the
  comment "Relinquished for X by Y via Bainona", then exits by itself; the first Revit shows the summary.
  Safety restores of the username run in both Revits and at every later Revit start.
- `ram_core.py` (open/sync/close of one central, moved out of `script.py` unchanged) and
  `dev-scripts/test_relinquish_other_user.py` (23 offline tests).


## [1.58.1]
### Changed
- **Electrical panel:** Panel Load Bridge and Panel Filling now sit in one stack (`Electrical.panel/col1.stack`)
  as two small buttons, so the panel takes about half the ribbon width. Tool code and versions unchanged.


## [1.58.0]
### Added (pending test: Panel Filling 1.0.0.0)
- **Panel Filling** (Electrical panel), ported from a colleague's BEC extension button. Fills the BEC panel
  schedule fields of every circuit on one panel: Load Name (load classifications), Location (host space or
  room, else a tagged room in a linked model, on the device's own storey; "-" when unknown, a hand-typed
  Location kept), and Number / Type / Power-T 1-4 per device type (linear lights per metre). A themed preview
  grid with per-circuit ticks comes first; nothing is written until Write is clicked, in one undo step.
  Changes from the original: each value is converted to the parameter's own unit type (an unknown unit type
  is refused, never guessed), missing BEC parameters are named before the preview, Revit 2026 element ids,
  linked rooms keyed by link type instead of document title, same-named panels kept apart. The colleague's
  diagnostic "Find Param" button was not ported.
  A slot value Revit cannot clear (anything but a shared parameter hidden when empty) is never forced to 0:
  the preview names it, that slot (used or unused) is left whole instead of half-updated, and a refused
  clear or Load Name change is reported as a failure.
  A linear light type where any fixture has no load gets no per-metre rate (the preview warns) instead of
  a rate understated by spreading the known kW over all its metres.


## [1.57.2]
### Fixed (confirmed: Panel Load Bridge 1.6.1.0)
- **Panel Load Bridge: no more duplicate distribution systems.** Copying a DP out of a link brought a
  renamed copy of its distribution system ("230/400V-3PH 37"), one per DP: 242 in the FDM model. Every
  Build now ends by moving each board onto the model's own system of that name and deleting the copies,
  which also tidies copies made before. Only exact copies are merged (same phase, wires and voltages; a
  differently named system is never touched), and the step rolls back whole if a board would lose a circuit. Live on the FDM model: 232 boards moved,
  242 copies deleted, 3827 fed circuits before and after, 7 distribution systems left.
### Changed
- **Shared `OAFilterChip` style** in `lib/OAStyles.xaml`: the Panel Load Bridge filter chips no longer
  carry their own button template.

## [1.57.1]
### Confirmed
- **Panel Load Bridge 1.6.0.0, remaining cases** on merged main: a host DP moved onto the MDP, a D.S with no
  circuit given one (120 kW, 400 V, 3 poles), reruns over a linked SMDP and a linked D.S copy update them
  without duplicates, an SMDP target offers no busbars, and a broken kinds file gives a [WARN] instead of a
  crash. Not reproducible on the FDM model: an un-fed host DP, a linked busbar, a voltage-refused D.S.

## [1.57.0]
### Confirmed
- **Panel Load Bridge 1.6.0.0** (the feed-this-board flow below) and **1.5.2.0** (1.56.3) tested on the live
  FDM model (Revit 2024.2): host SMDP, busbar and D.S into MDB-01, linked SMDP and linked D.S copied (160 kW load
  check matches), SMDP into SMDP, loop refused, This level only, Kind override with Rescan, linked-DP update in
  place. Not tried: host DP, linked busbar, reruns on new D.S/busbar copies.
### Added
- **Panel Load Bridge: one "feed this board" flow.** The two modes (Fill an SMDP with DPs, Connect SMDPs to
  the MDP) are replaced by one: pick a host MDP or SMDP and "This level only" / "All levels", then one grid
  offers everything that board can take -- host and linked SMDPs, DPs, D.S (isolators, e.g. BEC-ELE-ISO
  fixtures) and busbar tap-off units -- with filter chips per kind and Host / Links. An SMDP may feed another
  SMDP; a board that already feeds the target (up its feeder chain) is shown disabled as a loop. Host D.S get
  a circuit created or moved; linked D.S are copied on the model's own type (tag `OA_PANEL_BRIDGE|DS|...`),
  circuited, and their load checked against the source within 1 VA; linked busbars are copied like linked
  SMDPs (tag `|BUSBAR|`). A Kind dropdown per row is remembered per family and type in
  `%APPDATA%\Bainona\panel_load_bridge_kinds.json`; Rescan re-reads the model with it. Shared
  `panel_roles.py` changed (BUSBAR and DS kinds): full Revit restart required.

## [1.56.3]
### Fixed (confirmed 1.5.2.0)
- **Panel Load Bridge: no more renamed duplicate board families.** A board family edited in a
  linked file was copied in as a renamed second family (IBA_DB1, "DB-EP 2", ...SURFACE1,
  "06 WAY SMDB 2"). A copy is now switched to the model's own type of the same family and type
  name before it is wired, and the renamed family is deleted when unused. Copies made earlier
  keep their family. If switching changes the connector voltage (06 WAY SMDB is 415 V in the FDM model, 400 V in
  the podium link, and its Voltage parameter is text) the copy goes back to the link's own type.

## [1.56.2]
### Confirmed
- **Panel Load Bridge 1.5.1.0.** The feeder-detection fix from 1.56.1 confirmed from the ribbon on the live FDM
  model after a full Revit restart: SMDB-RF now reads "feeder on selected MDP: yes", a second Connect lists it
  "already connected" (linked rows show "copy exists -> update"), and the model has one feeder from MDB-01 to it.
  The run again completed 39 of 39 rows with all 50 copies matching their source.

## [1.56.1]
### Confirmed
- **Panel Load Bridge 1.5.0.0.** Connect SMDPs to the MDP confirmed from the ribbon on the live FDM electrical model
  (Revit 2024.2): 39 of 39 rows, and all 50 copies (19 podium SMDBs, 9 townhouse SMDBs and the 22 DPs they feed)
  match their source on connected load, estimated demand and phase A/B/C. Covers 1.55.0, 1.56.0 and PR #217 (top-level
  Overlay links scanned, each linked SMDP copied with the DPs it feeds, phase split fix, "Compare with source" table).
  Not exercised: MDP feeder moves, Fill moving a stand-in between boards, the board-capacity prompt.
### Fixed (`pending test`)
- **Panel Load Bridge: feeder detection ignores circuits with no panel.** A board that also sat on a panel-less
  circuit was reported "feeder on selected MDP: no" after Connect and would have been offered as unfed again on a
  re-run. `lib/bainona/electrical.py` `feeder_circuit()` now prefers the leftover circuit that has a panel.
  **A full Revit restart is needed.**

## [1.56.0]
### Added (`pending test`)
- **Panel Load Bridge: Connect SMDPs to the MDP.** A second run, picked at the top of the first window, with
  "Fill an SMDP with DPs" (the existing run) as the default. Pick the host MDP; the grid lists every SMDP in the host
  and in every loaded link, including links attached inside other links, with no level filter. Host SMDPs are only
  circuited to the MDP. An SMDP fed by another panel starts unticked; ticking it MOVES its feeder, and the confirm
  dialog counts those moves. SMDPs inside links are copied into the host (tag `OA_PANEL_BRIDGE|SMDP|<link>|<panel>`)
  with their own panel name, distribution system and the chosen workset. Their DIRECT loads go on carrier families,
  and circuits that feed a DP or transformer are skipped and listed. A re-run updates an existing copy instead of
  copying it again. Each row is its own transaction, and the first linked copy is verified before the rest.
- **Panel Load Bridge: an SMDP copy is a fill target.** "Fill an SMDP with DPs" now offers SMDP copies made by the
  Connect run. When the target is a copy, it finishes by printing the copy's total, the source SMDP's total in its
  link, and how many DP stand-ins it holds.
- Shared `lib/bainona/electrical.py` gained `loads_by_classification_direct` (direct loads without panel-feeding
  circuits). New pure module `lib/bainona/panel_bridge_logic.py`. **A full Revit restart is needed.**

## [1.55.0]
### Changed (`pending test`)
- **Panel Load Bridge: DP / SMDP by family type.** A panel is a DP, SMDP or MDP when its family name or type name
  contains that word (DB counts as DP, SMDB as SMDP, MDB, MSMDB and EMDB as MDP). The first window offers only SMDP boards; the grid offers only DP
  panels from the links, and each link that held other panels gets one line saying how many were skipped.
### Added (`pending test`)
- **Panel Load Bridge: Source column and Tower filter.** Source shows the link placement and, for a link attached inside
  another link (podium apartments), its parent links. The Tower box starts with the T-code from the SMDP's name
  (e.g. T01) and keeps only rows whose Source contains it; hidden rows are never built, named or ticked by Select All.
  New module `lib/bainona/panel_roles.py` (new, so a pyRevit Reload is enough the first time).

## [1.54.3]
### Fixed
- **Batch SP Import 1.0.1.0 (confirmed live)**, four bugs found in a live test by Claude in Revit 2023 on dummy models
  (report: `docs/test-runs/batch-sp-import-2026-12-08.md`):
  - picking a file that is not a shared-parameter file showed "Unexpected error ... tool was stopped" and left a dead
    wizard on screen; it now says "Could not open" and the wizard keeps working;
  - your Revit shared-parameter file setting is put back on every exit, also when the wizard fails;
  - an unreadable parameter binding in a target document is skipped with a warning instead of stopping the run;
  - a mapping group keeps its categories when none of its rows is ticked while you visit the Categories step,
    and Save Config writes them.

## [1.54.2]
### Changed
- **CLAUDE.md trimmed from ~82,000 to ~15,000 characters** so every Claude session (and every colleague) loads
  only rules. Per-tool status and release history moved verbatim to `docs/tool-status.md`; shared-coordinates detail
  and Link Manager state to `Links.panel/CLAUDE.md`; ribbon panel visibility to `Dev.panel/CLAUDE.md`; docs-site and
  video notes to `docs/docs-site-notes.md`. The layout tree now lists every current button.
- **Last clean-up before going public**: remaining client codes in Sheet Studio test notes, a test and the docs skill
  replaced with placeholders; a private product-planning note and an obsolete internal SheetGen comparison page removed;
  `/pr` reminder follows the test-before-merge flow. No tool changed.

## [1.54.1]
### Changed
- **Test in Revit before merge.** Every change is now tried in Revit while its PR is still open and merges only once it
  works; the tool version bump goes into that same PR. New `dev-scripts/revit_bench.py <branch>` puts a worktree
  branch on the folder pyRevit loads (detached; refuses if that folder has edits; says Reload vs full restart) and
  `revit_bench.py main` puts it back; repo skill `.claude/skills/test-in-revit`, CLAUDE.md "Test BEFORE merge",
  CONTRIBUTING and the PR template describe the flow. Offline test `test_revit_bench.py` added to the gate. No tool changed.

## [1.54.0]
### Added
- **Sheet Studio rebuild, step 1 (`pending test`).** New button `Sheets.panel/Sheet Studio Next.pushbutton`
  (ribbon title **Sheet Studio**): the Sheets page as a window that stays open while you work, built on one
  ExternalEvent (Data Link pattern, persistent engine). Search, five filter sections that collapse to their
  header (count badge when active), right-click header / corner-icon column menu remembered in
  `%APPDATA%\Bainona\sheet_studio_columns.json`, View/Sheet Sets (create, add, remove, delete, filter),
  Shift-click + Space ticking, and a "Model changed - Refresh" banner. Plan: Sheets page decisions of 02.12.2026.
- **Sheet Studio rebuild, steps 2 + 3 (`pending test`, same PR).** Editing in the grid: Number, Name and
  writable parameters, Yes/No ticks, a Title block dropdown per row (0 / 2+ title blocks handled), a
  Revisions on sheet tick list (cloud and issued revisions locked); one value typed with several rows
  selected goes to all of them, Ctrl+D fills down. Staged cells are highlighted, blocked ones red;
  Preview changes lists every change before **Apply N changes** writes them in one undo step (sheets
  re-read, borrowed elements refused, values read back, failed edits stay staged). Toolbar: New sheet,
  Duplicate (empty / views / views + detailing), Rename selected (prefix / suffix / find and replace /
  set to, live preview) and Delete, each with its own dialog. Files `ssn_apply.py`, `ssn_preview.py`,
  `ssn_actions.py`, `ssn_writes.py`; tests `test_ssn_actions.py`.
- `lib/bainona/sheet_studio_sync.py`: Revit-free logic for the coming Excel link (match by hidden sheet ID,
  then number; new / changed / missing / blocked rows; never deletes) and the Rename selected preview.
  Tests: `test_sheet_studio_sync.py`, `test_sheet_studio_next.py`.
### Changed
- **Sheet Studio 1.5.0.0**: steps 1-3 confirmed in Revit by the owner. Fixed before confirmation: the grid's
  title block dropdown and text editors were white with pale text in dark mode.
- The current tool stays as **Sheet Studio (old)** (title only, version 1.4.1.0) until every page is rebuilt.

## [1.53.4]
### Removed
- **Outdated notes**: `TODO_FROM_REFACTOR.md` (every item resolved), `migration_audit.md` (the move to
  `bundle.yaml` is finished) and `audit/duplication.md` (May 2026 audit). `.coderabbit.yaml` no longer lists the
  deleted `lib/Samples` and `lib/pychilizer` folders. `diroots-vs-bainona.html` is now git-ignored. No tool changed.

## [1.53.3]
### Changed
- **Docs site videos now come from the private media repo.** The tutorial clips moved from this repo's
  `docs-media` release to the `docs-media` release of the private `Bainona-EG-media` repo (the team video
  studio, which also holds the video template), so they stay private when this repo is public.
  `dev-scripts/fetch_docs_media.py` reads from there; it needs a `gh` account with access to that repo.
  Docs and dev script only; no tool changed.

## [1.53.2]
Repository cleanup before the repository goes public. No tool behaviour changes.
### Removed
- **Unused third-party code**: `lib/Samples/` (course sample files), `lib/pychilizer/` (GPL-3.0, which does not fit
  this MIT repository) and the `command-before-exec[ID_FILE_IMPORT]` hook, whose whole body was commented out.
  Nothing imported any of them.
- **`.claude/settings.local.json`** is no longer tracked (now in `.gitignore`).
### Changed
- **Office server path** is no longer stored in the repository: `sync-to-server.bat`, `install-extension-local.bat`
  and `update-plugin.bat` read it from the `BAINONA_SERVER_ROOT` environment variable (the first two ask for it when
  it is not set). Set it once with `setx BAINONA_SERVER_ROOT "\\server\share\Extensions"`; the installer saves the
  path it registers. `sync-to-server.bat` now refuses a target folder that is not a Bainona copy and asks for `Y`
  before mirroring.
- **Client and project names** in test cases and notes replaced with neutral placeholders (`PROJ-A`, `TWR-A`, ...).

## [1.53.1]
### Added
- **Repository: pull-request checks and contributor guide.** Every PR to `main` now runs the no-Revit gate
  (`dev-scripts/run_checks.py`, including the WPF render checks) on GitHub Actions as the `checks` status;
  `CODEOWNERS` makes the maintainer's review required; `.coderabbit.yaml` configures CodeRabbit AI review with the
  project's hard rules; new `CONTRIBUTING.md`, `SECURITY.md` and issue templates. No tool changed.

## [1.53.0]
**Sheet Studio is now 1.4.1.0.** Tested from the real ribbon button in Revit 2024.2 on 2026-11-30; accepted by the owner.
Shared `lib/bainona` modules changed: a full Revit restart is needed.
### Added
- **Sheet Studio, Export: PDF Processing** (Vector / Raster) beside Colour. Raster quality still applies. Profiles saved
  before this load as Vector. Raster changes the views only: Revit keeps text and title block lines as vector.
- **Sheet Studio, Export: Shift+click** ticks or unticks a range in the Export list (in the order shown, after search,
  filter and sort) and in the "Tick printable views" list.
- **Sheet Studio, Export settings: one card per format**, shown only while that format is ticked. Hidden values are kept.
### Changed
- **Sheet Studio starts clean**: a fresh launch has no ticks, renamed files or old export results. Settings, profile,
  filters, sort, columns and window position are kept, and a reopen after an export still shows its results.
### Fixed
- **Sheet Studio, Export folders**: only folders that receive a file are created. Folders a run created and left empty
  (failed or cancelled export) are removed, folders that existed before are never touched, and the `~stg-` folder is
  always removed; if Windows refuses, the run's manifest names it.

## [1.52.3]
### Fixed
- **Sheet Studio tests**: the folder preflight test no longer fails on a PC whose TEMP folder is a Windows short
  path (`USERNA~1`). Test only; the tool itself is unchanged.

## [1.52.2]
### Changed
- **Link to All Sites is now 1.2.1.0**: both fixes from 1.52.0/1.52.1 are confirmed -- the computed fallback
  places mirrored sites (7 of 7 with a normal reference, 7 of 7 with a mirrored one), and the site dialog
  run reports progress in the output window (10 of 10, progress 0..10). Tested by running the button's own
  code in Revit 2024.2 through the agent runtime; accepted by the owner.

## [1.52.1]
### Fixed
- **Link to All Sites** (`pending test`): progress now shows in the output window. pyRevit's progress bar in
  Revit's title bar froze at "0 of N", showed "Cancelling..." and stayed on screen after the run, because
  Revit's Location and Site dialog opens and closes once per copy.
### Changed
- **Link to All Sites is now 1.2.0.0**: the "Revit site dialog" method was confirmed in Revit 2024.2 from the
  button (94 copies of one apartment, 47 of them mirrored, placed, named and verified in one run). The
  mirrored fix in the computed fallback is still `pending test`. LESSONS_LEARNED has the traps.

## [1.52.0]
### Added
- **Link to All Sites: copies now get their site NAME** (`pending test`, tool version stays 1.1.0.0). New
  default method "Revit site dialog": each copy is created the way linking "Auto - By Shared Coordinates"
  does, and the tool answers Revit's own Location and Site dialog for you (selects the site, presses OK --
  never Duplicate / Rename / Delete). Revit places the copy and Properties shows its site instead of
  `<Not Shared>`; mirrored sites come out mirrored; nothing is written to the linked file. Every copy is
  still checked against the site's position, and the linked file's sites are compared before and after; any
  mismatch rolls the run back. Needs Revit in English. About 1-4 s per copy. Tried first through the agent
  runtime by rebuilding the AR federated model into an empty file: 264 of 264 copies matched the original.
### Fixed
- **Link to All Sites, computed method** (now "Computed (fallback)"): a mirrored site no longer fails the
  whole run -- the copy is mirrored and then aligned, and the formula check also compares handedness.

## [1.51.2]
### Fixed
- **DWG Layers** (`pending test`): the DWG list and layer grid show only DWGs visible in the target views
  (a view-specific import in its owner view, a model DWG when the view's collector returns it). Changing
  the target views refilters the list and unticks layers that drop out; edits on DWGs outside the target
  views are never applied. Clear message when no DWG is in the target views.
- **Room Views** (`pending test`): the default callout type is an enlarged floor-plan type that Revit accepts
  for the host plan (a type named Callout/Enlarged, else the host plan's own type, else the first floor-plan
  type, a Detail type only as a last resort). Labels show the family, e.g. `Callout (Floor Plan)`; a saved
  choice is kept only while valid, and Create is blocked up front when the type cannot be used on a host plan.
- **Parameter Extractor** (`pending test`): after Extract the window reopens with the same scope, ticked
  categories and mappings; categories or mappings that no longer fit are dropped and listed beside the summary.
- **Family Health** (Family Reloader, `pending test`): a family with no placed instances is called a purge
  candidate only when Revit's own Purge Unused check (`Document.GetUnusedElements`) agrees. Families kept
  by other types (callout heads, section marks, level heads...) now read "No placed instances (retained by
  Revit)" as info; if Revit cannot answer, "check before purging". Needs a full Revit restart (shared lib).

## [1.51.0]
### Added
- **Every tick grid: Shift+click and Space** (`pending test`). Click a row, Shift+click another and every row
  between is selected (Ctrl+click adds one); Space ticks or unticks all selected rows (if any is unticked it
  ticks them all, otherwise it unticks them all). Rows the tool would not let you tick are skipped; Space
  still types normally in search boxes and cell editors. 41 grids in 25 tools, through one shared helper
  `lib/bainona/grid_ticks.py` (`enable_range_tick`), each wired to the tool's own tick path so counts and
  buttons update as with a mouse click. Grids with several tick columns (Views From Levels, Batch SP Import,
  SP File Editor) toggle the column of the current cell. New rule in CLAUDE.md, the new-tool checklist and
  `/new-tool`, so future grids get it too. Needs a full Revit restart (new shared module).

## [1.50.1]
### Changed
- **Compact ribbon**: the new buttons sit in columns of up to three small buttons instead of one large
  button each. Parameters = two columns (Batch SP Import, Data Link, Project Parameters | Parameter Link,
  Parameter Extractor); Coordination, Select and Sheets = one column each (Excel Table joins Sheet Studio
  and Sheet Layout). Folders moved into `col1.stack` / `col2.stack`; no tool code changed. DWG Layers stays
  a large button because the Links column is already full and a one-button column renders nothing.

## [1.50.0]
### Added
Free equivalents of the DiRoots plugins. Every new tool is Version 1.0.0.0 `pending test`; most were
run live in Revit 2025 on a test copy (2026-11-22), which found and fixed the crashes listed under Fixed.
- **Data Link** (Parameters): one modeless grid for Elements, Rooms & Spaces, Schedules and Find & Replace,
  with an Excel round trip (Import Preview, three-way conflict check), a Family : Type column, unplaced
  room/space creation from Excel, and linked models shown read-only. Verified chunked Apply.
- **Parameter Link**, **Parameter Extractor**, **Project Parameters** (Parameters): fill a parameter from
  other parameters and text; write coordinates, bounding box, ids and orientation into parameters; add,
  edit and bind project parameters per category.
- **SP File Editor** inside Batch SP Import: edit a shared parameter file's groups and parameters.
- **Smart Filter** and **3D Ruler** (new **Select** panel): rule-based filtering with nested logic, then
  Select / Show / Isolate / Section Box / selection sets; true 3D distance between two picked points
  (host or linked) in Internal, Project or Shared coordinates.
- **DWG Layers** (Links): hide and override linked/imported DWG layers across views; template-controlled
  views are skipped and reported.
- **Excel Table** (Sheets): draw an Excel range as text notes and lines.
- **Align Viewports** (Sheet Layout pulldown): align plan viewports to a reference sheet.
- **Sheet Studio**: Remove Clouds dialog (revision clouds) and an IDS failures list after an IFC check.
- **Merge & Purge Styles** and **Model Cleanup** (Template): merge duplicate annotation/graphic styles
  and delete unused styles and types; families are refused, and only a type's own internal records are deleted with it.
- **Room Views** (Views): callouts, interior elevations and two sections per host-model room.
- **View Manager**: View Templates, Template Transfer and View Range tabs with staged edits.
- **Family Library** inside Family Reloader: browse, health check and thumbnails.
- **Renumber** (model): number elements in an order you control (pick, line, path or sort), with
  prefix / start / step / pad / suffix and tokens such as `{Level}`.
- **Workset Rules** (Coordination): assign elements to user worksets by ordered rules (category, family
  and type patterns, level, parameter conditions), previewed before writing.
- **Relinquish All Mine (Coordination panel, `pending test`, tool version
  1.0.0.0).** Releases every element and workset you have borrowed in one
  or many workshared central models, with no project open (works from the
  Revit start screen). Each ticked central is opened with all worksets
  closed, synchronized with every relinquish option on, then closed.
  Runs in every Revit version pyRevit runs in, 2024 to 2027.
- Safety: a central saved in another Revit version is never opened (it
  would be upgraded); a picked local copy shows its central unticked and
  says so; a model open in this session, as a local or as a link, is
  skipped, even when it was opened through a mapped drive and listed
  through its UNC path; a document that was already open is never closed.
### Fixed
- Live-test fixes before merge: Revit 2025 / IronPython crashes (`ListSortDirection` needs
  `System.ComponentModel.TypeConverter`, `DataGridLength` for column widths, `Element.Name` read via
  `__get__`, `get_Parameter` with a BuiltInParameter), blank rows and a duplicate column in Smart Filter,
  `{Level}` never resolving in Renumber, Parameter Extractor's category list multiplying on one click.
- New gate `dev-scripts/test_revit_runtime_pitfalls.py` catches those patterns before Revit.

## [1.49.8]
### Changed
- **Repository housekeeping**: Codex's generated copies of CLAUDE.md and the slash commands
  (`AGENTS.md`, `.agents/`) and the local `Video Sample/` folder are git-ignored, so they never land on
  office PCs or drift from the originals. The BIM AI assistant planning handoff
  (`docs/claude-code-bim-ai-product-handoff.md`) is now kept in git. No plugin code changed.

## [1.49.7]
### Changed
- **Docs site restyled in the plugin's Field Atlas Blue theme** (`docs-site/stylesheets/extra.css`): the
  tool windows' colours in light and dark, Oxanium headings, IBM Plex Sans body, JetBrains Mono code,
  square corners and chamfered buttons, a light header bar with the blue logo (white logo in dark mode),
  theme-coloured callouts, a new home hero.
- **Sheet Studio docs page with the video tutorial**: the page from PR #176 is merged, its placeholder
  screenshots replaced by real ones, and the eight tutorial sections are embedded where each feature is
  explained (Bulk editing, Excel and New Sheets as tabs). Notes updated: 1.0.0.0 verified, Sheet
  Creator and Sheet Manager retired. The retired Sheet Manager page and its nav entry are removed.
- **Videos are kept out of git**: they live in the private GitHub release `docs-media`;
  `dev-scripts/fetch_docs_media.py` downloads them into the git-ignored `docs-site/assets/videos/`
  (pyRevit clones the whole repo, so committed video would reach every office PC).
- `docs-hooks/site_paths.py` (mkdocs hook) resolves `@site/...` in raw `<video>` tags, so the
  videos also load on the Arabic copy of the page (one folder deeper).
### Fixed
- `VERSION.md` was empty since 1.49.3; it carries the version again.

## [1.49.6]
### Fixed
- **Sheet Studio Revisions grid: a single click did nothing** (it took a double-click). The click often
  reports the cell text Run, which is not a Visual, and walking up from it threw. The walk now falls
  back to the logical tree. Verified live: one click stages the revision.

## [1.49.5]
### Fixed (`pending test`)
- **Sheet Studio: exports of views whose names contain braces failed** (Revit's default 3D view
  is "{3D}"). The run-time pre-flight re-read the finished file name as a naming template and
  stopped with "Unknown token {3D}"; the name is now passed as a value. Found while recording the
  IFC + IDS tutorial.

## [1.49.4]
### Changed
- **Sheets panel: Sheet Studio and Sheet Layout share one stacked column** (`Sheets.panel/col1.stack`,
  order Sheet Studio, Sheet Layout). Test paths updated.

## [1.49.3]
### Fixed
- **Empty Electrical panel and missing Sheet Layout on the ribbon.** Removing Phase Balancer and
  the old Sheets buttons left `col1.stack` folders holding a single item, and pyRevit draws nothing
  for a one-item stack. Panel Load Bridge and the Sheet Layout pulldown now sit directly in their
  panels (Sheets panel layout: Sheet Studio, Sheet Layout).

## [1.49.2]
### Changed
- **Sheet Studio is released as 1.0.0.0** (was `pending test`). Verified live in Revit 2025 from
  the ribbon: sheet editing, New Sheets, placeholders, revisions, and export of PDF, DWG with AutoCAD
  clean-up, DGN, DWF, images, IFC with the IDS check and Schedules to Excel, with the issue register.
  Not yet live-tested: NWC (exporter not installed) and the revision grid on a workshared model.

## [1.49.1]
### Fixed (`pending test`)
- **Sheet Studio: "Could not save Sheet Studio preferences" on close after an export.** IronPython's
  JSON encoder in ASCII mode fails on Latin-1 characters such as the · in export notes (AutoCAD
  clean-up, IDS). Preferences, and the Excel round-trip column keys, are now written as UTF-8.

## [1.49.0]
### Removed
- **Sheet Creator and Sheet Manager are retired; Sheet Studio replaces both.** Their folders are
  removed from `Sheets.panel/col1.stack` (Sheet Layout stays there). Sheet Studio covers creating
  sheets (New Sheets: from a template, views, Excel or placeholders), editing them (staged grid,
  Modify Names, Title Block, Duplicate, Delete, Excel round trip), placeholders, revisions and
  export. The shared `bec_sheet_engine.py` / `bec_sheet_csv.py` libraries stay because Sheet
  Studio uses them. Restore either button from git history before 1.49.0 if needed. The docs-site
  pages for the old buttons stay until the docs redesign.

## [1.48.3]
### Fixed (`pending test`)
- **Sheet Studio Sheets, New Sheets, Revisions and Excel (code audit).** Excel import maps each
  column by the workbook's `_keys` row (reordered columns no longer write into the wrong
  parameter), reads root-prefixed worksheet paths, and loads the workbook's parameter columns
  before comparing. Failed revision-grid edits stay staged after Apply. Creating a revision under
  per-sheet numbering no longer reports a false failure. Duplicate works for placeholders.
  New Sheets from a template now applies "Views (duplicates)" and "Title block parameters"
  (without copying the template's Sheet Number), revalidates edited preview rows, plans nothing
  when no level is ticked, and flags name token errors.

## [1.48.2]
### Fixed (`pending test`)
- **Sheet Studio export engine (code audit).** A companion file (image, xref) no longer overwrites
  another export's file from the same run; it is marked failed with the reason. Replacing an
  existing export keeps a backup until the new file is in place. AutoCAD clean-up measures MTEXT
  by its real height and keeps anything it cannot measure. Unticked schedules no longer reach the
  schedules workbook, schedules keep their Folder Tree folder (one workbook per folder), and
  "Export schedules placed on ticked sheets" now works when unticked.

## [1.48.1]
### Removed
- **Panel Phase Balancer is off the Electrical ribbon.** It was never run in Revit (`pending test`
  since 1.39.0). The code is kept unchanged in `archive/phase-balancer/` (outside the extension,
  so pyRevit does not load it and `validate.py` does not scan it); the README there has the
  restore steps. Its offline test left `run_checks.py` and moved into the archive folder.
  Panel Load Bridge is now the only Electrical button (a one-item stack shows as a plain
  button). The 1.39.0 entry below stays as history.

## [1.48.0]
### Added (`pending test`)
- **Sheet Studio: IDS check of exported IFC files (P10).** Check IFC exports against
  Information Delivery Specification (IDS 1.0) files using an external CPython runtime with
  IfcOpenShell and `ifctester`. Exports write a companion `<stem> IDS report.xlsx` workbook
  (Summary, Failures, Specifications) next to the IFC and append pass/fail/unsupported summary
  notes to the manifest. Options are saved in profiles and greyed with installation instructions
  when the runtime is missing. A check failure or crash never fails the export.

## [1.47.0]
### Added (`pending test`)
- **Sheet Studio: AutoCAD clean-up for DWG exports (P11a-b).** Needs full AutoCAD (not LT),
  found automatically; the options are greyed with the reason when it is missing. Runs
  AutoCAD's core console on a scratch copy of each sheet's DWG group, reopens the result to
  verify it, and only then replaces the files. A clean-up failure never fails the export.
  - **Viewport frames to a non-plot layer:** paper-space viewports go to `G-ANNO-NPLT`
    (Plot = No, Off). Other layers are never changed.
  - **Delete entities wholly outside the title block** (paper space): uses the title-block
    outline Revit reports; anything crossing or of unknown size is kept. Refuses to delete
    when the drawing units differ from the outline, or when more than 10% would go.
  - Whenever the clean-up runs, xref and image paths are made relative (`.\<file>`):
    Revit writes them pointing into the temporary export folder, which is deleted.
- **Tested by Claude in Revit 2025.4** (AutoCAD 2027): A-110 exported with both options from
  Sheet Studio; viewport layer off/no-plot, 0 entities deleted (correct: everything lies inside
  the title block), 2 xrefs + 4 images relative, verified by reopening in AutoCAD; about 16 s
  per sheet. Not tested: a drawing with real content outside the title block, cancel during
  clean-up, desktop image embedding (P11c, not built).

### Fixed (found in review and live testing)
- IronPython stopped the export with "Sequence contains no elements" (a compiler fault
  triggered by the new code inside the export runner) and then with "no attribute
  TimeoutExpired" (IronPython not detected); both fixed, and clean-up errors can no longer stop
  an export.
- An issue was recorded even when no file was exported.

## [1.46.0]
### Added (`pending test`)
- **Sheet Studio: New Sheets, placeholders, revisions matrix and View/Sheet sets.** Tool
  version unchanged until you confirm it.
  - **New Sheets...** (Sheets tab): from a template sheet (optionally one per level), from
    views not yet on a sheet, from an Excel list, or as placeholders. Numbering with
    prefix / start / step / padding, a live preview that flags duplicates (per Sheet
    Collection) and other problems, and "Create N sheets".
  - **Placeholders tab:** Add, Delete and **Convert** to real sheets (native conversion keeps
    the sheet; title block required, template content optional).
  - **Revisions tab:** **New Revision...**, and a sheet x revision matrix: click a cell to
    add/remove an additional revision (cloud and issued cells are locked), Add/Remove for
    all ticked sheets, Current Rev updates live, Apply / Clear Edits.
  - **Sets ▾:** save ticked sheets as a new set, add to / remove from a set, delete a set.
- **Tested by Claude in Revit 2025.4** (test copy, worktree code): 2 sheets from a template
  (template's title block), 2 placeholders created then converted, a revision cell staged and
  applied, revision 02 created with Enter, a set saved (4), extended (5) and deleted; all read
  back from the model. Not tested live: From Views / From Excel sources, one-sheet-per-level,
  Remove from set.

### Fixed (found live while testing the above)
- New Sheets crashed on open; duplicate sheet numbers were not detected in Revit 2025 models
  with Sheet Collections; the title block defaulted to the first type instead of the template's.
- The Revisions tab crashed while building the matrix.
- "Add ticked to set" would have replaced the set with only the ticked sheets.
- Placeholder counts included ticked sheets; placeholders now reopen on their own tab; new
  sheets hidden by the current filter are pointed out; set/revision errors no longer close the
  tool; name fields get focus when their dialog opens.

## [1.45.0]
### Added (`pending test`)
- **Sheet Studio: Excel round trip, more export formats, Issue Register, Schedules to
  Excel, Folder Tree and export profiles.** Tool version unchanged until you confirm it.
  - **Export Excel / Import Excel** (Sheets tab): a real .xlsx of the visible sheets and
    displayed columns (locked headers, hidden key row); importing stages the changed cells
    (tinted) with a summary, and Apply writes them.
  - **More formats:** DGN, DWF, Images (PNG/JPG/TIFF + DPI), NWC (when the Navisworks
    exporter is installed) and IFC, each with its own options and default folder
    (`01 CAD`, `03 DWF`, `04 Images`, `05 Models`). NWC/IFC accept 3D views only.
  - **Schedules -> Excel:** one workbook `<model> Schedules <date>.xlsx` in `06 Schedules`,
    one tab per schedule: schedules placed on the exported sheets, or picked in Views.
  - **Record this export as an issue:** files go to `<root>\<date> <Purpose> (<id>)`,
    an immutable issue record (files with SHA-256, member sheets) is saved under
    `_register`, and `Issue Register.xlsx` is regenerated (an open copy is reported and
    updated on the next issue).
  - **Folder Tree** designer and **named export profiles** (Save / Save As / Delete,
    dirty `*`, Save / Discard / Cancel when switching).
  - Engines for the next phases (no UI yet): new sheets and placeholders (native
    conversion keeps the sheet id), revision matrix, View/Sheet sets.
- **Tested by Claude in Revit 2025.4** (test copy, worktree code): Excel export -> edit
  in real Excel (Arabic name + renamed sheet) -> import (2 staged) -> Apply -> values
  read back from the model; DGN (sheet + view xrefs + images), DWF (6/6), PNG (6/6),
  schedules workbook (6 tabs, opens in Excel, totals match Revit), two issues recorded
  and the register opens in Excel; engines run live (create real + placeholder sheet,
  convert placeholder, add revision, save/overwrite a sheet set; all rolled back).
  Not tested live: NWC (exporter not installed), IFC, the register "open in Excel" path.

### Fixed (found live while testing the above)
- Profiles rejected every new format ("must contain PDF and/or DWG") and reset to defaults.
- New formats landed in the root folder when the saved Folder Tree predated them.
- DGN wrote nothing (empty seed file) -> Revit's own seed is used. DWF failed ("document
  must be modifiable") -> exported inside a rolled-back transaction.
- The DGN/DWG xref path check under-counted Area Plan labels and let a too-long path through.
- Schedules on sheets were dropped when no sheet was ticked, and arrived unticked when the
  format was added after others. Issue members were empty.
- Typing in "Issued to" lost characters; folder/name typing now debounced. Enter/Esc work
  in the name prompt. Shorter format chips (IMG, XLSX) and a wider Folder column.

## [1.44.1]
### Fixed (`pending test`)
- **Sheet Studio export polish** (found by Claude testing 1.44.0 from the real
  ribbon in Revit 2025; all re-verified live):
  - **Cancel stopped several files late.** Between files the progress window now
    drains every queued click before checking Cancel; live, a cancel clicked
    during file 1 stopped the batch right after it (before: file 2 -> stopped
    after file 5).
  - **Grouped PDFs are named after the group parameter:** "Rev 01.pdf" instead
    of a bare "01.pdf" (blank values stay "Ungrouped"). Results saved under the
    old naming rules no longer overwrite the preview name.
  - Wording: "Export 1 file", "1 file exported, 0 failed, 5 skipped" (no
    "+0 companion files"), and "Mixed" in the Paper column of combined rows.

## [1.44.0]
### Added (`pending test`)
- **Sheet Studio: PDF and DWG export (P2).** Tool version unchanged until you
  confirm it in Revit.
  - **Export tab** (built to the approved mockup): the same filters as the Sheets
    tab, a Sheets / Views source, and one row per output file with a live file
    name, folder, paper and status. Duplicate names and paths that are too long
    are shown in red with the reason and block Export.
  - **PDF:** one file per sheet, one combined file, or combined per group
    (any parameter); colour, raster quality and the four hide options.
    **DWG:** the model's export setups, views as xrefs or merged.
  - **Naming and output:** removable name tokens (separate patterns for sheets
    and views; a blank token drops its separator), per-file rename, issue root
    with date tokens, a subfolder per format, overwrite / skip / add " (2)",
    a CSV report, open the folder when done, and saved export profiles.
  - **Progress window:** file-by-file status, elapsed and remaining time, and
    "Cancel after this file". Finished files are kept; results show on each row
    after the window reopens.
  - **Export engine** (new shared modules `export_model`, `path_planner`,
    `folder_tree`, `xlsx_core`, `sheet_export`, `export_queue`,
    `export_profiles`): files are written to a short staging folder, then moved;
    a run manifest is saved after every file; DWG xref, image and .pcp companions
    are recorded and never renamed (identical ones are shared between sheets);
    Revit dialogs during export are answered automatically and the file fails
    with Revit's message instead of the batch hanging; xref names that would
    pass the Windows path limit fail fast with a clear sentence. The `.xlsx`
    writer opens in Excel without a repair prompt (Schedules / Excel round trip
    arrive in later phases).
  - **Tested by Claude in Revit 2025.4** on a copy of a 46-sheet project, into a
    scratch folder: PDF (3-7 s per sheet) and DWG with xrefs (6-11 s) exported
    with correct names and folders; shared images kept their names; the CSV and
    manifest were written; cancelled-dialog and long-path failures were reported
    without hanging; Views mode, ticks and search were exercised. Combined /
    grouped PDF and profiles are not yet verified live.
  - Other formats, Folder Tree and Issue Register are visible but disabled
    ("Arrives in a later phase").
  - Needs a full Revit restart (new shared `lib/` modules).

## [1.43.0]
### Added (`pending test`)
- **Sheet Studio P1b: editing sheets** (tool stays 1.0.0.0 until Omar confirms).
  - **Edit in the grid:** Number, Name and writable parameters; edits stay
    staged (tinted) until Apply. Duplicate or invalid numbers turn red with the
    reason ("Same number as A-104 — THIRD FLOOR") and block Apply.
  - **Apply:** number swaps work (two-pass, the sheets keep their identity);
    each sheet's parameters are written separately so one failure doesn't undo
    the rest; workshared elements owned by others are skipped and reported. The
    window reopens on the same rows with a result line ("6 edits applied").
  - **Modify Names...:** Find & Replace, Prefix & Suffix and a token builder,
    with a live old/new preview and conflict check.
  - **Delete** (lists the views that become unplaced, optionally deletes them
    too), **Duplicate** (1–10 copies, detailing / legends / schedules /
    revisions / title-block values), **Title Block** change, **Ctrl+D** fill-down
    and pasting a column from Excel.
  - **Tested by Claude in Revit 2025.4** on a copy of a real 46-sheet project:
    swap, rename, Modify Names, duplicate, title block, delete (+2 views),
    Ctrl+D fill-down and pasting a 3-row Arabic column all verified in the model.
  - Needs a full Revit restart (shared `lib/` changes).

### Fixed (`pending test`)
- **Sheet Studio: typing into a cell starts editing it.** The editable columns
  are template columns, which WPF never puts into edit mode on a keystroke, so
  only F2 or double-click worked. The first typed character now opens the
  editor and replaces the value (verified in Revit 2025).
- **`bainona.ids.id_int` returns a plain Python int.** On Revit 2024+
  `ElementId.Value` is a .NET Int64, and IronPython set operations mixing it with
  Python ints raise "Unable to cast Int64 to Int32" (found live: Sheet Studio
  Delete crashed safely before deleting anything). Every tool using `id_int`
  benefits.

## [1.42.1]
### Fixed (`pending test`)
- **Sheet Studio did not open from the ribbon** ("No module named _wpf").
  `script.py` imported the window module, and with it `wpf`, before anything
  from pyRevit; pyRevit has to be imported first to set up the path that makes
  `wpf` loadable in a button run (same rule as RampBuilder and Link Manager).
  Claude's test harness always had pyRevit loaded, which hid it. Found by
  clicking the real ribbon button in Revit 2025 after the 1.42.0 merge; the
  fix was verified the same way. Window first paint: about 2.9 s after the
  click, of which about 2 s is pyRevit and Python start-up.

## [1.42.0]
### Added (`pending test`)
- **Sheet Studio (Sheets panel, new button, 1.0.0.0), phase P1a: read-only.**
  One window to browse sheets, placeholders and revisions. Editing and export
  buttons are shown but disabled until the next phases.
  - **Sheets tab:** search as you type; combine filters for View/Sheet Sets,
    a chosen Group by parameter (Sheet Collection on Revit 2025+), current
    revision and title block; tick rows (Shift+click for a range, Space,
    Select All / None / Invert); add parameter columns from a short, grouped
    list (Columns...).
  - **Checks:** sheet numbers or names with hidden characters (for example
    `A-001` plus an invisible U+001F used to fake a duplicate number) are
    shown in orange and listed under Checks.
  - **Placeholders and Revisions tabs** (read-only), with cloud-driven
    revisions marked with a lock.
  - **Remembers your place:** tab, filters, ticks, columns, sort and window
    size, per user in `%APPDATA%\Bainona\sheet_studio\`. The window always
    fits the screen. Errors are logged to `errors.log` and shown in red.
  - **Tested by Claude in Revit 2025.4** on a copy of a real 46-sheet project:
    data read in about 0.2 s (was 0.75-1.0 s before tuning), window built in
    about 0.7 s. Three IronPython-only crashes were found and fixed during the
    test. Needs a full Revit restart (new shared `lib/bainona/` modules).
  - Sheet Creator and Sheet Manager are unchanged.

## [1.41.1]
### Removed
- **Export Probe** (Sheets panel). It started exporting PDF, DWG, IFC and other
  test files as soon as it was clicked, with no window, warning or cancel, and
  on a real 46-sheet A0 project one PDF took about 90 seconds, so Revit froze
  for a long time. The export behaviour it was meant to measure will be checked
  inside Sheet Studio's own export phases instead, behind a proper dialog.
  First results kept in the plan: PDF `FileName` is used only when combining,
  and Revit 2025 allows two sheets with the same number (Sheet Collections).

## [1.41.0]
### Added (`pending test`)
- **Sheet Studio, P0 (planning and probes).** The redesign that will replace
  Sheet Creator and Sheet Manager with one button (Sheets, Placeholders,
  Revisions and Export tabs, plus a New Sheets dialog).
  - **Plan:** `docs/plans/sheet-studio-plan.md`, reviewed twice by Codex.
  - **Mockups:** `docs/mockups/sheet-studio/`, real WPF windows rendered in
    light and dark (approved 2026-11-15).
  - **Export Probe** (Sheets panel, temporary, 1.0.0.0). Click it once on a
    real project: it exports test PDF, DWG, DGN, DWF, image, NWC and IFC files
    to `Desktop\SheetStudio_P0\<time>\` and writes `report.md` /
    `report.json`. It changes nothing in the model; only the IFC test opens a
    transaction, and it is always rolled back. It will be removed once the
    export phases are built.
  - `dev-scripts/render_xaml.ps1`: optional `-SampleData` and `-Tab`.
  - Sheet Creator and Sheet Manager are unchanged.

## [1.40.2]
### Changed (`pending test`)
- **Ribbon takes less space.**
  - **Dev:** one stack of three: About, Theme, Panels.
  - **Help:** a stack with Report Bug and View Logs (View Logs moved from Dev).
  - **Electrical:** Panel Load Bridge and Phase Balancer are now stacked.
  - Each stack's order is set in its `bundle.yaml` layout.
  - Panels now finds the extension folder by walking up, so it no longer
    depends on how deep the button sits.
  - No tool behaviour changed. Panels saved in `panels.json` keep working,
    because the panel names are the same.

## [1.40.1]
### Fixed (`pending test`)
- **Window header buttons have a default 32 x 32 size**
  (`HeaderButtonStyle`, inherited by `HeaderCloseButtonStyle`). A header button
  with no Width shrank to its glyph, so Level Elevation's minimize and close
  buttons crowded into the corner. The new-tool template had the same gap, so
  future tools would have inherited it. Windows that set their own size are
  unchanged. A pyRevit Reload is enough.
- **Panels:** the footer now says "1 custom group" (singular).

## [1.40.0]
### Added (`pending test`)
- **Panels** (Dev panel, new tool, 1.0.0.0). Choose which Bainona ribbon
  panels appear on this PC.
  - **Quick pick:** All, Structural, Mechanical, Electrical, Plumbing or
    Architecture, or tick panels by hand.
  - **Your own groups:** create, rename and delete groups, move panels with
    Move to or by dragging, and hide a whole group with one tick.
  - **Saved per user** in `%APPDATA%\Bainona\panels.json`, never in a model.
    It stores the hidden panels, so new panels appear by default.
  - **Applies immediately**, and is re-applied at the first idle moment after
    Revit starts or pyRevit reloads.
  - **Dev and Help** can never be hidden. Hidden panels still load their tools.
  - New shared modules: `lib/bainona/panel_prefs.py` (discovery, groups,
    presets, settings) and `lib/bainona/ribbon_panels.py` (live ribbon
    visibility), plus the extension `startup.py`.
  - Tag a new panel's discipline in `panel_prefs.DISCIPLINES`; an untagged
    panel counts as "All".

## [1.39.1]
### Fixed (`pending test`)
- **Chamfered buttons no longer have gaps at their cut corners.** The shared
  button template placed the label in the same grid as the 6 px corner shapes.
  A button sized to its text (no Width) spread the label's width into the
  corner columns, so the top and bottom edges stopped short of the diagonals.
  The label is now a separate layer (`lib/OAStyles.xaml`). This fixes every
  auto-width button in every tool. A pyRevit Reload is enough.
- **Every action button now uses the shared chamfer styles.** The Renamer
  window (all 16 renamers) and View Manager (its main window, type-filter pills
  and Rename dialog) had their own rounded buttons.
### Added
- **Regression guards in `run_checks.py`** (they run when Windows PowerShell +
  WPF are available):
  - `test_chamfer_buttons.ps1` pixel-checks the outlines of auto-width and
    fixed-width buttons in both themes. It fails on the old template.
  - `test_render_all_xaml.ps1` checks that every tool window loads.
  - `validate.py` warns when a tool XAML defines its own Button template.
  - A matching rule is added to CLAUDE.md.

## [1.39.0]
### Added (`pending test`)
- **Panel Phase Balancer** (Electrical panel, new tool, 1.0.0.0). Proposes
  moving unlocked 1-pole circuits between phases A/B/C of a 3-phase panel so
  each phase stays within the target unbalance (default 10%). The window shows
  every move and the before/after per-phase load before anything is changed.
  Apply makes one transaction per panel and only moves circuits through an
  empty slot (`CanMoveSlotTo`). It never changes the panel's slot count. It
  reads the loads back and rolls the panel back if the result differs from the
  preview. The balancing is pure Python (`pb_balance.py`), with tests in
  `dev-scripts/test_phase_balancer.py`.

### Fixed (audit follow-ups, all `pending test`, no tool version changed)
- **Revit 2026 element ids.** Revit 2026 removed `ElementId.IntegerValue`.
  Every id is now read through the new `lib/bainona/ids.py` (`id_int`,
  `make_id`), which uses `.Value` on Revit 2024 and later. Workset ids keep
  `IntegerValue`. The new `dev-scripts/test_element_ids.py` blocks any return
  of the old reads.
- **Standards Manager:** closing the window stops the batch. A target that is
  already open in Revit is skipped, never saved or closed. The source can never
  be a target. The Duplicate Types prompt is answered with Overwrite. The
  dialog watcher only drives this Revit session.
- **Panel Load Bridge:**
  - On re-runs, a classification no longer in the source has its carriers set
    to 0 VA, and a classification new in the source gets carriers.
  - Carriers that share a phase split that phase's load.
  - Every built or updated panel is verified, not only the first.
  - A failed tag stamp, or a carrier that can't be circuited, is reported.
- **Shared Parameters renamer** works again on IronPython 2.7. It renames by
  exact GUID (`OA_A` no longer touches `OA_AX`), keeps the file's encoding, and
  restores a `.bak` copy if the model step fails.
- **Legends:**
  - Model Type Legend prints lengths in project units and uses the view's own
    level.
  - The 3D model text option is removed from Annotation Legend; it could never
    work in a project.
  - Annotation Legend's "Bold headers" option works.
  - In all three legends, each row is atomic.
- **Tread Numbers:** in sections, upper runs now sit at the right height. A
  failed run no longer shifts the numbering. Cancel rolls everything back.
- **Builder Work Manager:**
  - Trays and ducts get openings sized to their real width x height.
  - A run that crosses the same host twice gets two openings.
  - Duplicate clashes are matched by host + position + size.
  - Lintel width is measured along the wall.
  - `nearest_level` compares with `Level.ProjectElevation`.
- **RampBuilder:**
  - A rejected slope point rolls the floor back; no flat floor is left behind.
  - The slope is read back after shaping.
  - Elevations use `ProjectElevation`.
  - Sketch chains with gaps or branches, and broken or non-collinear axes, are
    rejected.
  - Only true arcs are rebuilt as arcs.
  - The corner check's left/right convention is fixed.

### Known open item
- Panel Load Bridge's `_host_level` still compares geometry Z with
  `Level.Elevation`. It was left unchanged because the tool was verified live.
  It matters only when the project base point elevation is not 0.

## [1.38.4]
### Fixed (data-safety wave 1, all `pending test`)
- **Sync Link Coords:** existing MEP instances are matched to AR placements by
  SITE first, then by nearest position, never by list order, and an instance
  whose mirroring differs from the target is never reused (S2). The same link
  can no longer be picked as both target and source (S3).
- **Sheet Manager:** renumbering parks sheets on legal temporary numbers
  (`BECTMP-...`, not `~BEC1~`); if any final number fails, the whole edit is
  rolled back ("No sheet numbers were changed"), and that step cannot be
  cancelled half-way. A failed placeholder conversion restores the
  placeholder. Duplicate counts placeholder numbers as taken.
- **Sheet Creator:** re-importing a CSV updates existing placeholders instead
  of creating `*` duplicates; CSV view names are matched across all views and
  an ambiguous name is skipped.
- **View Manager:** Apply writes only the cells you changed, writes the view
  template first, and skips a template that does not fit the view type while
  keeping the row's other edits.

## [1.38.3]
### Fixed (all `pending test`)
- **Every tool now notices when Revit undoes its work.** Revit can finish a
  transaction as "rolled back" without raising an error (for example when you
  cancel its warning dialog); every tool used to report that as success. A new
  shared helper, `lib/bainona/transactions.py` (`commit`, `assimilate`,
  `safe_rollback`), is used for all 45 commit points in 20 tools, and success
  messages are printed only after Revit confirms the commit.
  - **Sync Link Coords:** a sync Revit rolled back can no longer lead to
    Publish (audit finding S1).
  - **Panel Load Bridge, Builder Work Manager, Link Manager, Sheet Manager,
    RampBuilder, Tread Numbers, legends, renamers and the rest:** a rolled-back
    step is reported as failed and its dependent steps stop.
- CLAUDE.md Transaction Rules: always finish with `commit()` / `assimilate()`.

## [1.38.2]
### Fixed (extension audit, batch 4 -- model, legends, renamers, dev tools, all `pending test`)
- **Field Atlas Blue theme** on RampBuilder (3 windows), Tread Numbers, the 3
  Legends, Level Elevation and the shared Renamer window, light and dark.
- **RampBuilder:** the compliance report checks the rise actually built (and
  prints any gap to the target), the NARROWEST width (it took the widest), and
  an unmeasured width no longer counts as passed. Width label says bare
  numbers are millimetres; an invalid offset is refused instead of becoming 0.
- **Tread Numbers:** "N (every Nth)" is enabled only for Every Nth; tooltip
  says a re-run adds numbers (delete the old group first).
- **Legends:** Annotation Legend's 3D type picker follows its checkbox and the
  tooltip says 3D model text is not available in project views; Model Type
  Legend's "Bold headers" is now "Bold labels"; Symbol & Detail Catalog rejects
  impossible layout numbers.
- **Renamer:** Run button follows the ticks; backslashes in a replacement are
  literal (`` no longer crashes); one unreadable annotation style no longer
  hides the rest; new read-only Context column (sheet number, family, room
  number, parent category, style class) to tell same-named rows apart; clearer
  Shared Parameters and Worksets messages. Level Elevation precision limited
  to 0-6.
- **About / Report Bug:** version test reads VERSION.md; Report Bug reads only
  the end of the log.

## [1.38.1]
### Fixed (extension audit, batch 3 -- sheets and views, all `pending test`)
- **Every Sheets and Views window** (Sheet Manager and its 3 dialogs, Sheet
  Creator, Align Grids, Position Crop / Match Title, View Manager and its
  rename dialog, Views From Levels) now uses the Field Atlas Blue theme, light
  and dark.
- **Tabs (shared style):** a tab's heading font and weight no longer leak into
  everything inside the tab.
- **View Manager:** Hidden Line views were read as the wrong visual style and
  Plumbing views as Coordination, and Apply wrote those wrong values back on
  any edit of the row. Unreadable values are now left alone. Writes that do not
  take (e.g. controlled by a template) are reported as [WARN] instead of [OK].
  CSV import matches by element id (then name + type), validates every value
  and stages only real changes. Rename and Close ask before discarding pending
  edits. Search accepts `[`, `*`, `%`.
- **Sheet Manager:** duplicate / blank number checks use the cleaned numbers
  and cover placeholders; duplicate numbers in an imported CSV are reported; a
  revision kept on a sheet by a cloud is flagged on removal; an unparseable
  number in a length/area parameter is an error instead of being written as
  feet. Failed view copies during Duplicate are deleted instead of left behind.
- **Sheet Creator:** CSV files saved with `;` and in the Windows code page
  (e.g. Arabic) are read correctly; a CSV with no SheetNumber column is
  refused; a failed CSV load clears the old preview; Auto-number skips empty
  cards; "one sheet per ticked view" follows the list order; schedules are no
  longer offered (they can't be placed); a cancelled run says how many sheets
  were created; number substitutions (`A105 -> A105*`) are reported.
- **Position Crop / Match Title:** Select All / None act on the filtered rows
  only; title blocks are collected once (faster on big models); Match Title
  needs Revit 2022 and reports a title line length it could not apply.
- **Align Grids:** refuses a reference view with no annotation crop and an
  unsupported active view, with a clear message.
- **Views From Levels:** a bad preset file no longer wipes the table; missing
  templates and plan types are warned about and counted consistently.
- **Family Reloader:** declined loads now show `[SKIP]` instead of OK.

## [1.38.0]
### Added
- **New look for every tool window: the "Field Atlas Blue" theme, in light
  and dark (`pending test`).** Built on the logo blue #28588C, with 45-degree
  chamfered button corners taken from the wordmark and no gold. Proposal and
  alternatives: `docs/theme-options/`.
  - Colours moved out of `lib/OAStyles.xaml` into
    `lib/themes/OAColors.Light.xaml` and `OAColors.Dark.xaml`. Every existing
    key name is kept, so no tool XAML breaks; the gold keys now hold the azure
    accent, so `BrandGoldButton` becomes the accent button.
  - Bundled fonts in `lib/fonts` (SIL OFL): Oxanium for headings, IBM Plex
    Sans for body text, JetBrains Mono for numbers. They load from the
    extension folder; nothing needs installing.
  - Default styles for text boxes, dropdowns, checkboxes, radio buttons, data
    grids, tabs, lists, scrollbars and tooltips, so dark mode leaves no white
    controls behind.
  - New button styles `BrandAccentButton` and `BrandDangerButton`, and text
    styles `OAWindowTitle`, `OASectionHeading`, `OAMonoText`.
  - `OABaseWindow` applies the saved theme, the body font and the main text
    colour to every window, and puts the logo (blue on light, white on dark)
    into any header that has an `Image x:Name="UI_brand_logo"`.
- **Theme button (Dev panel, `pending test`, tool version 1.0.0.0).** Pick
  Light, Dark or Auto (follow Revit's own theme, Revit 2024+). Saved per user
  in `%APPDATA%\Bainona\theme.json`; light is the default.
- `dev-scripts/render_xaml.ps1`: renders any tool window to a PNG in the light
  or dark theme without Revit, using the real WPF parser, so a broken XAML is
  caught before it reaches Revit.

### Fixed (extension audit, batches 1-2, all `pending test`)
- **Link to All Sites:** the advice to "assign the site by hand in Properties"
  now says "Move instance to <site>" and warns never to use "Record current
  position as", which publishes the computed position into the linked file.
- **Batch SP Import:** your shared-parameter file setting is restored on every
  exit (it was read after the wizard had already changed it, so it stayed
  switched); one file that fails to open no longer stops the batch; family
  documents are refused; an Untitled active document is not saved; Select All
  acts on the filtered rows only; Add Folder skips `.0001.rvt` backups.
- **Builder Work Manager:** Un-merge in the preview now changes what is placed
  (the merged opening was placed anyway); an empty mark prefix continues
  numbering; a cancelled placement says how many openings were not placed.
- **Standards Manager:** a failed sync is reported as an error (changes only in
  the temporary local copy) instead of "Done"; the source file is dropped from
  the targets.
- **Link Manager:** Select All / Only Missing no longer tick rows hidden by the
  search filter (Remove then deleted them); the Remove confirm lists the links;
  Repath refuses a stale preview.
- **Panel Load Bridge:** a cancelled build reports "Cancelled after N of M".
- Sync history comments now name the tool (`oa_utils.do_sync(comment=...)`);
  every window above uses the Field Atlas Blue theme with the logo header.
- Findings that change what is written to the model are listed in the audit
  PRs for the owner's decision and are NOT in this release.

### Changed
- `BrandPrimaryButton` text is now white (`TextOnNavy`). It used the main text
  colour before (about 1.4:1 on navy), which is why many windows set the text
  colour on each primary button by hand.

## [1.37.0]
### Added
- **Water-Proofing (new Structure panel, `pending test`, tool version
  1.0.0.0).** Calculates the waterproofing area of foundation slabs (Floor
  elements in Structural Foundations) as top face + all side faces, bottom
  excluded -- the same rule as the footing family formula
  L*W + 2*(L+W)*T -- and writes it to the instance parameter
  "Water-Proofing". Works on the selected slabs, or every foundation slab
  in the model when nothing is selected. Footing family instances and
  linked models are never touched.
- On the first run it creates the "Water-Proofing" project parameter
  (shared, Area, Instance, Structural Foundations, grouped under
  Structural) through a temporary shared parameter file and restores your
  own shared parameter file setting afterwards. An existing compatible
  "Water-Proofing" parameter (Area, Instance) is reused instead. Footing
  instances may then show two "Water-Proofing" entries; the report says so.
- The report lists each slab's Area, Waterproofing and a check value
  (Area + Perimeter x Thickness), flags slabs more than 5% off it (usually
  slopes or joins), and lists every skipped slab with its reason: owned by
  another user, not current with central, read-only parameter, a group the
  parameter cannot vary in, or no valid solid. Unchanged values are not
  rewritten, and no transaction is opened when nothing changed.

## [1.36.0]
### Added
- **Sync Link Coords -- an automatic safety snapshot around every publish of
  shared sites (`pending test`, tool version stays 1.3.1.0).** Once you confirm
  the publish, and before anything is written to the discipline file, the tool
  saves a read-only CSV snapshot of ALL shared sites in that file to
  `%APPDATA%\Bainona\site_snapshots`. If the snapshot cannot be saved, nothing
  is published. After the write it re-reads the file, saves an "after"
  snapshot and prints a before/after table that flags any site this run was
  not expected to change. The four publish gates are unchanged.
- **Site Audit -- Compare mode (`pending test`).** Pick a CSV saved earlier
  (a Site Audit export or a Sync Link Coords snapshot) and Site Audit reads
  the current sites of the documents that CSV names, then prints only what
  changed, was added or was removed, with each changed cell as
  `before -> after (+delta)`. A document that is not open now is named and
  skipped, never reported as "removed".
- New shared module `lib/bainona/site_snapshots.py` (read, save and diff
  shared sites; read-only, writes only CSV files). It is new under `lib/`:
  do a FULL Revit restart, not just a pyRevit Reload.

### Changed
- **Site Audit moved inside Link Manager.** It is now the **Site Audit**
  toolbar button in Link Manager (between Unpin All and Export), with the
  same Audit sites mode plus the new Compare mode. The code lives in
  `lm_audit.py` and runs after the window closes, so no Revit work happens
  inside the dialog. Link Manager needs at least one RVT link to open, so
  Site Audit is reached only on models that have one. The tool versions stay
  at Link Manager 1.3.0.0 and Sync Link Coords 1.3.1.0 until the owner
  confirms them in Revit.
- Docs: Site Audit, Link Manager, Sync Link Coords and the shared-coordinates
  recovery guide describe the new location, the Compare mode and the
  automatic snapshot.

### Removed
- The standalone **Site Audit** ribbon button (`SiteAudit.pushbutton`) and
  its `Links.panel` layout slot. Nothing is lost -- the same Audit mode is
  inside Link Manager.

## [1.35.0]
### Added
- **Panel Load Bridge v2.3 -- a stand-in DP now carries the source DP's overall
  diversity, so the board's native panel schedule shows it.** The schedule's
  red columns (Connected R/Y/B/Total) already matched. Its yellow columns
  (Overall Diversity and True Load R/Y/B/Total) read each circuit's power
  factor and true load, which were left at 1.0 and so showed connected load.
  The tool now reads the source DP's overall diversity (Total Estimated
  Demand / Total Connected) and writes it to every carrier's new
  `BEC Bridge PF` instance parameter. The board's schedule then shows the
  source's Load After Diversity per phase and its Overall Diversity. Connected
  load, Total Estimated Demand and demand factors are unchanged, and the
  schedule template is not touched.
- The 7 carrier families (`PLB_Load_*.rfa`) gain the `BEC Bridge PF` instance
  parameter (default 1.0, drives the connector's Power Factor). Families
  already loaded in a model by v2.2 are reloaded once, on first use, with
  their circuits and loads kept.
- The first built panel is also verified on diversity: the run stops if the
  stand-in's feeder circuit does not report the expected power factor.
- `lib/bainona/electrical.py` changed (`panel_diversity`, `feeder_circuit`,
  `circuit_power_factor`): do a FULL Revit restart, not just a pyRevit Reload.

## [1.34.1]
### Fixed
- **Panel Load Bridge (still v2.2) -- a mixed-classification circuit no longer
  loses its load when the first classification has no carrier family.** A
  circuit can carry several classifications (for example
  `SOCKETS - NORMAL; SOCKET-1`). When it cannot be split per connector, the
  tool puts its whole load on one classification -- until now always the first
  listed, which was dropped if that class has no `PLB_Load_*` family. It now
  goes to the first listed classification that HAS a family, so the load lands
  on the stand-in and the board's schedule total is no longer short.
- Empty circuits (no devices, 0 VA) no longer raise a "no load classification"
  warning in the picker. A circuit that does carry load but has no
  classification is still reported.
- The full Status text now shows as a tooltip on the review grid, since the
  column cuts long messages off.
- `lib/bainona/electrical.py` changed: do a FULL Revit restart, not just a
  pyRevit Reload.

## [1.34.0]
### Changed
- **Panel Load Bridge v2.2 — the load is carried by empty carrier families, not
  real devices copied out of the link.** v2.0 copied about three real devices
  per load type per DP into the host. That made the federated model heavy and
  failed whenever a device was face-hosted or under Copy/Monitor. Now only the
  DP itself is copied; each classification's load rides on a tiny family with
  no geometry and no host, placed fresh in the host.

  Seven families ship in `Panel Load Bridge.pushbutton/families/`:
  `PLB_Load_` + `LIGTHING` (spelled as in the model), `SOCKET`, `SOCKET-1`,
  `HVAC`, `WH`, `Motor`, `Spare`. Each has one Power-Balanced, single-pole,
  power-factor-1.0 connector, and two instance parameters: `BEC Bridge Load`
  (apparent power) and `BEC Bridge Voltage`. Load classification cannot be
  changed from a project document, which is why there is one family per
  classification. `families/FAMILY_SPEC.md` says how to add another.

  Kept as before: three carriers per classification so the phase split is
  reproduced, the first-panel self-check, in-place update on re-run, the
  distribution-system and REVIT-180706 guards. A classification with no family
  is named in that panel's problems and its load is left out.

  **Limits:** kW equals kVA (power factor 1.0); the element and circuit count
  per DP is not reduced, only the geometry and the family/type clutter.

  Removed from `script.py`: the EditFamily "adjustable family" repair, the
  type-level and private-type load-parameter guessing, and the pilot repair
  loop. `lib/bainona/electrical.py` is untouched; `representative_devices` is
  now unused.

  **Not yet verified end to end in Revit.** The carrier families themselves
  were built and tested in a live model; the rewritten tool paths are checked
  offline only. Does not fix the separate DP copy failure (a face-hosted or
  monitored DP) or the long board list in the picker.

---

## [1.33.1]
### Fixed
- **Sync Link Coords v2.3 (fix) — nested links now appear, and say why when
  they do not.** The tool stays at v2.3. The first v2.3 build showed nothing
  on a real federated model: ticking *Show nested links* left the Arch box
  and grid unchanged. A nested link instance
  whose document did not resolve through `GetLinkDocument()` was skipped
  silently, with the reason only in a status-line tooltip that never showed
  once a source was selected.

  `collect_nested_placements` now also finds the nested document by **exact
  path** among the open linked documents (never by title), lists a nested
  placement even when its own document cannot be opened (with a note, and
  without following links inside it), reports overlay links explicitly, and
  falls back to the Revit Links category if the class collector returns
  nothing. The window shows **"N found"** on the checkbox, and when the first
  scan finds nothing it pops up what was read in each project (link instances
  seen, documents opened, found by path, not open, overlays).

  Also fixes a latent bug in `link_doc_for_type` (used by Link to All Sites
  and the publish step): its path fallback called
  `ModelPathUtils.ModelPathToUserVisiblePath`, which does not exist — the real
  API is `ConvertModelPathToUserVisiblePath` — so the fallback never ran and
  the swallowed exception hid it.

  Changed `lib/bainona/links.py`: needs a **full Revit restart**.

---

## [1.33.0]
### Added
- **Sync Link Coords v2.3 — optional nested-link sources.**
  A federated model often links a project whose `-AR` links are attached
  *inside* it. The tool could not see them: Revit's host collector returns
  top-level link instances only, and the window filtered every nested link
  type out of both dropdowns. Simply removing that filter would have been a
  trap — a nested type has **zero** host instances, so it would have listed
  "0 instances", and it can never be a *target* because Revit will not move or
  create an instance that lives inside another linked file.

  A new **Show nested links (inside linked projects)** checkbox, **off by
  default** (off = v2.2 behaviour, unchanged), adds the nested AR links to the
  **Arch (source) box only**. The MEP box stays top-level.

  `lib/bainona/links.py` gains `collect_nested_placements(host_doc)`, a purely
  read-only walk: host instance → its linked document → every link instance in
  that document, recursing (depth cap 4, cycle guard). Each nested placement is
  composed into host coordinates (`parent_total.Multiply(child_total)`). Rows are
  one per parent placement × nested placement, labelled in a **Via (parent
  link)** column; the grid also gains **X / Y / Angle** columns so a position can
  be eyeballed before syncing. Unloaded / overlay / unreadable nested links are
  counted and reported, never silently dropped, and any such note suppresses
  surplus deletion for the run.

  **Nested sources never publish shared sites** — a fifth restriction beside the
  four publishing gates. The composed position is only as good as the parent
  project's placement here; publishing it would write a possibly-wrong site into
  a file other projects link. Geometry is still placed and read-back verified;
  the instances read `<Not Shared>`.

  A nested run prints the tool version, extension version, the executing
  `script.py` path and, for the first row, the parent / local / composed
  transforms. **Unverified in Revit:** the composition assumes a nested
  instance's `GetTotalTransform()` is relative to its owning project. Compare one
  row's X / Y / Angle against the same unit in the parent project before
  trusting a large run. Needs a **full Revit restart** (lib change).

## [1.32.0]
### Added
- **Sync Link Coords v2.1 — mirrored placements are reproduced, not skipped.**
  Handed flat types are placed mirrored by the architect and the discipline link
  has to follow. v1.3 placed an *unmirrored* copy at the mirrored position —
  right spot, wrong hand, invisible on screen; v2.0 skipped them outright, which
  on a 50/50 handed project left half the units unsynced (22 of 44 on the model
  that surfaced this).

  The instance is now mirrored once about a vertical plane through its own
  origin, then aligned by the existing move-and-rotate. That is exact rather
  than approximate: with both frames keeping `BasisZ = +Z`, `BasisY` is fixed at
  ±(`BasisZ` × `BasisX`) by handedness alone, so matching handedness plus
  matching `BasisX` matches the whole frame — no decomposition needed.

  `verify_placement` now compares handedness as well as origin and angle.
  Without it a mirrored and an unmirrored placement read as **identical**
  whenever their `BasisX` lines up — precisely the pair it exists to tell apart,
  and precisely the v1.3 bug it would have waved through.

  `apply_transform` gains `allow_mirror`, defaulting `False`, so **Link to All
  Sites is unchanged** — it still raises on a reflected target. The only
  behaviour it inherits is the stricter check, which can make it reject a
  placement it used to accept but never the reverse.

### Changed
- **Sync Link Coords v2.2 — shared-site publishing restored behind four gates.**
  v2.0 stripped `PublishCoordinates` from *both* link tools after it corrupted
  live apartment files. That over-corrected. The corruption came from **Link to
  All Sites**, which *derives* placements from site transforms — its
  `_compute_transform` used `R(A_H − A_S)` for rotation and `R(−A_H)` for
  translation, so every rotated site was out by `2·A_S`, and publishing wrote
  that derived error into the linked file as truth.

  Sync Link Coords derives nothing. It reads `GetTotalTransform()` off an AR
  instance a human placed through the UI and copies it verbatim, so what it
  publishes is the architect's own coordinate. `_compute_transform` never
  existed in this tool.

  What actually made v1.3's publish unsafe *here* — all three now fixed:
  1. mirrored placements published at the wrong hand (fixed in v2.1);
  2. `_get_linked_doc` matched documents by **bidirectional title substring**,
     so `…-EL-000002` matched `…-EL-0000021` and `PublishCoordinates` was handed
     a `ProjectLocation` from the wrong document — now `link_doc_for_type`;
  3. the failure preprocessor called `DeleteWarning` on everything, eating
     Revit's own *"the coordinate system of the linked file will be changed"*
     prompt — now `LoggingFailuresPreprocessor`.

  Gates: runs only after the placement transaction commits, so nothing
  unverified is published; non-mirrored only; only onto site names that already
  exist in the target file (it never creates one); and an explicit confirmation
  naming the file and stating that Undo will not reverse it.

  Mirrored placements can never be published — a `ProjectLocation` is a rigid
  transform and cannot express a reflection. Those stay `<Not Shared>`:
  geometry correct, label impossible.

- **`CLAUDE.md` — the `PublishCoordinates` rule now draws the line at *derived*
  vs *copied*, not at the API call.** The previous blanket "banned in this
  extension" wording contradicted the shipped code and would have had the next
  session delete this again.

> **Not yet verified in Revit.** Two assumptions need a live run:
> `ElementTransformUtils.CanMirrorElements`/`MirrorElements` accepting a
> `RevitLinkInstance`, and the gated publish behaving as expected. Both fail
> closed — a refused mirror raises and rolls the whole run back, and publishing
> requires an explicit Yes. Run **Site Audit** on the MEP file before and after
> the first publish.

---

## [1.31.0]
### Added
- **Tooltip-vs-script version cross-check in `dev-scripts/validate.py`.** A tool
  carries its version twice — in `script.py`'s `__doc__` and in the
  `bundle.yaml` tooltip — and only the tooltip is ever shown on the ribbon, so
  it is the one forgotten on release. When both files carry a version and they
  disagree, the gate now fails.

  It found two stale tooltips on its first run that the manual audit in 1.30.1
  had missed: **Match Title** and **Position Crop**, both reading 1.0 while
  their code shipped 1.0.1 (commit `45dc042` bumped the scripts and never
  touched the bundles). Both tooltips corrected, with the v1.0.1 note the
  bundles never got.

  Versioning stays opt-in: 16 of 40 pushbuttons carry no version in either file
  and are skipped. A tool versioned in only one of the two raises a warning,
  since there is nothing to cross-check it against.

  Verified by simulating the failure — bump `script.py`, leave the tooltip, and
  the gate fails; bump both and it passes. A `Last Updates` line of the form
  `- [date] v9.9 -- ...` is not mistaken for the version.

### Fixed
- **Match Title** and **Position Crop** tooltips: 1.0 -> 1.0.1, and both now
  record what 1.0.1 changed (reference-match scope targets only sheets hosting
  a viewport of the reference's view type).
- **Panel Load Bridge** `script.py` and **Level Elevation** `bundle.yaml` each
  carried a version in only one of their two files. Both now carry it in both,
  so the cross-check applies to them.

---

## [1.30.1]
### Fixed
- **Four ribbon tooltips were behind their code.** The tooltip in a bundle's
  `bundle.yaml` is the only version string a user ever reads, and it is the one
  that gets forgotten on a release. An audit found: Sheet Manager 3.0 vs 4.4,
  Sheet Creator 1.0 vs 2.4, Link to All Sites 3.1 vs 3.3, Panel Load Bridge
  1.0 vs 2.0.

  Panel Load Bridge was the damaging one. Its How-To still opened with "build
  ONE stand-in DP by hand the way you want them all" and pick it as the
  template — the v1.0 workflow. v2.0 removed that entirely: it borrows the DP
  and one real device per load classification straight out of the link, and
  starts from the SMDB. Anyone following the tooltip was doing an hour of work
  the tool no longer reads. Rewritten from the script docstring.

  Sheet Manager's `script.py` header was also a release behind — the column set
  already persisted between sessions (shipped as v4.4) while the docstring
  still read 4.3.

- **`CLAUDE.md` had drifted from the repo it describes.** Builder Work Manager
  v1.0 -> v2.1, Place Link All Coords v3.2 -> v3.3, Standards Manager v2.2 ->
  v2.1 (the file was ahead of the code), RampBuilder -> v6.0, and Sheet Manager
  / Sheet Creator, whose layout tree and status table disagreed with each other.
  `model.panel`'s two buttons sit in a `col1.stack`, not directly in the panel.

- **The `bundle.yaml` `title:` rule was wrong as written.** It banned `\n`
  outright, but YAML expands escapes inside double quotes, so
  `title: "View\nManager"` is a real two-line label and four shipped buttons
  depend on it. The rule now bans the unquoted form, which is the one that
  leaks a literal backslash-n onto the ribbon. Matches the validator check
  added in 1.30.0.

### Added
- Versioning section in `CLAUDE.md`: a tool's version lives in `script.py`
  **and** `bundle.yaml`, and a release that changes the workflow has to rewrite
  the tooltip's How-To, not just its number.
- `Bash(git push origin --delete *)` to `.claude/settings.local.json` so pruning
  merged branches does not stop on a permission prompt.

---

## [1.30.0]
### Added
- **Repository-health workflow.** `dev-scripts/run_checks.py` runs the validator
  and Ramp Builder's two offline suites (`test_rb_geometry.py`,
  `test_ramp_standards.py`) in one deterministic, no-Revit gate. It uses only the
  standard library and exits non-zero if any check fails.
- **Wildcard-import check** in `dev-scripts/validate.py` — `from X import *` is
  already banned by CLAUDE.md; it is now enforced rather than trusted.
- **`docs/repository-health.md`** — what the offline gate does and does not
  prove, plus the manual Revit evidence a model-writing tool needs before release.
- **`docs/delivery-backlog.md`** — committed delivery status, priority and the
  limits of unattended release acceptance.
- **Panel Load Bridge manual verification matrix**
  (`.../Panel Load Bridge.pushbutton/TEST_CASES.md`) — 12 cases (PLB-01..PLB-12)
  covering level scoping, distribution-system matching, first-panel load
  verification, re-run idempotence, type-vs-instance isolation, worksets,
  cancellation, the REVIT-180706 guard, per-panel rollback, and Undo/sync
  evidence.

### Changed
- `docs/plugin-ideas.html` — Sheet Batch Creator marked Done (shipped as Sheet
  Creator). Saved status is now namespaced (`bec_plugin_ideas_v2`) so stale
  browser state can no longer mask corrected committed markup.

---

## [1.29.1]
### Added
- **Place Link All Coords v3.3 — every run prints which file Revit loaded it from.**
  Two lines, before anything else: the tool version, the extension version, and the
  absolute path of the `script.py` that is executing. Nothing else reported this. pyRevit
  can be pointed at more than one extension folder — a local clone, the office server copy
  on the office server — and the ribbon tooltip is a cached string that survives both a
  Reload and a full Revit restart, so it cannot tell you which code is loaded.

  That is not a cosmetic gap. It cost weeks once: a run believed to be patched was still
  v1.1 and wrote `PublishCoordinates` into a live apartment file, and the only reason it
  was caught was a log line containing a string that does not exist on `main`. It cost
  time again chasing a tooltip reading `3.1` after a correct pull. Both would have been
  one glance.

  The version is parsed out of the module's own `__doc__`, so the banner and the tooltip
  are literally the same string and cannot disagree. `VERSION.md` is read with the same
  four-level `__file__` walk `About Bainona` already uses. Every read falls back to
  `(unknown)` — a diagnostic must never be why a tool fails to start.

---

## [1.29.0]
### Fixed
- **Place Link All Coords v3.2 — re-runs no longer duplicate their own placements.**
  Revit appends ` : location <Site>` to a link instance's name only when that instance
  carries a shared-site association. The API cannot create that association, so nothing
  this tool places ever gets the suffix — and the suffix is what v3.1 matched on to
  detect an existing placement. A second run therefore placed every site a second time.
  Each placement now also carries `OA_LINK_SITE|<site>` in its **Comments**, and
  detection reads both. The reference placement used to pick the formula is now
  restricted to a UI placement, so the tool can never check its own output against
  itself.

### Added
- **Place Link All Coords — read-only shared-site probe.** Prints every parameter whose
  name mentions site / shared / location, for the reference instance and for each newly
  placed one, alongside the `ProjectLocation` ids of the host and the linked document.
  Nothing is written from it. It exists to settle with evidence — on the Revit version
  actually in use — whether `<Not Shared>` is a real API limit or something we can fix.
  Autodesk's API guide says a shared-coordinates relationship cannot be established with
  a link instance through the API; this checks that rather than assuming it.

---

## [1.28.0]
### Fixed
- **Link tools no longer rewrite shared coordinate sites inside linked files.**
  This is a data-corruption fix, not a feature release.

  Place Link All Coords (v1.1) and Sync Link Coords (v1.3) both called
  `doc.PublishCoordinates(LinkElementId(inst.Id, proj_loc.Id))` after
  positioning each instance, on the documented-in-house belief that it *bound*
  an instance to a named shared site so Properties would stop reading
  `<Not Shared>`.

  It does the opposite. `PublishCoordinates` is the API form of Revit's
  **Publish Coordinates** command: it takes wherever the instance currently
  sits in the host and **overwrites that named `ProjectLocation` inside the
  linked file**. Shared sites live in the linked file, so the rewrite reached
  every project linking it; Revit's undo stack is per-document, so the tools'
  `t2.RollBack()` reverted nothing and their "links are still placed
  correctly" message was wrong; and because each run re-read the sites the
  previous run had written, the error compounded every time.

  What made the rewrite *wrong* rather than merely redundant was a second bug
  in `_compute_transform`. Deriving the placement from `ProjectPosition.Angle`,
  it used `R(A_H - A_S)` for the rotation but `R(-A_H)` for the translation —
  mutually inconsistent sign conventions, so one had to be wrong regardless of
  Revit's own convention. Every site was placed out by `2·A_S`. Sites at 0° and
  180° came out right; sites at 90° and 270° landed 180° out, which on an
  asymmetric plan reads as a **mirrored** unit. That is why only some units
  looked wrong, and why it survived testing — every test model had Project
  North = True North and unrotated sites, where the error is invisible.

  Fixes, across both tools:

  - `PublishCoordinates` is **removed from the extension entirely**, along with
    the second transaction that ran it. Neither tool writes to a linked file.
    The rule is now recorded in `CLAUDE.md` and `LESSONS_LEARNED.md`.
  - Site transforms are derived by probing `GetProjectPosition` at four points
    and reading the basis vectors directly (`project_location_transform`), so
    there is no angle and no sign convention to get wrong.
  - Every placement is read back and compared against its target
    (`verify_placement`); a mismatch rolls the whole run back rather than
    committing a bad placement.
  - A reflected target now raises instead of silently producing an unmirrored
    placement. In Sync Link Coords, mirrored AR placements are skipped and
    listed by name — and surplus deletion is suppressed for that run, since
    deleting against an incomplete target list would remove MEP placements that
    are still wanted.
  - `_get_linked_doc`, which matched open documents by bidirectional title
    substring (`APT-A` matches `APT-A10`), is replaced by `link_doc_for_type` —
    `GetLinkDocument()` first, then an exact path match. The old lookup could
    hand `PublishCoordinates` an `ElementId` from the wrong document.
  - The failure preprocessors that called `DeleteWarning` on every warning and
    `ResolveFailure` on every error are replaced by
    `LoggingFailuresPreprocessor`, which logs and lets Revit decide. The old
    ones swallowed Revit's own "the coordinate system of the linked file will
    be changed" prompt, which is why nobody was warned.

  Trade-off, stated plainly: placements now show `<Not Shared>` as their Shared
  Site. There is no API to set it without writing to the linked file
  (`RevitLinkInstance` has no `LinkCoordinateSystemLocation`, and
  `Transaction(linked_doc, ...)` throws). The geometry is correct and other
  disciplines link the file by its own sites — which is exactly what must stay
  untouched.

  Already-damaged files cannot be repaired from the host. See
  `docs-site/tools/links/shared-coords-recovery.md`.

- **`transforms_are_distinct` (`lib/oa_utils.py`) compared every transform only
  against the first**, so a list where only element 0 differed passed the
  check. It now compares all pairs, and counts a rotation difference as well as
  an origin difference.

### Added
- **Site Audit** (Links panel) — read-only report of every `ProjectLocation` in
  the active document and in any loaded link: name, East/West, North/South,
  Elevation, Angle, Status. Prints to the output panel and exports CSV at six
  decimal places. Built for the before/after diff that proves whether a file's
  shared sites have changed — audit a restored backup, audit the current file,
  diff the CSVs.

  It sits directly in `Links.panel` rather than in `col1.stack`, which is full
  at pyRevit's three-button limit; the panel gains a `bundle.yaml` with an
  explicit `layout`.

- **Shared-coordinate helpers in `lib/bainona/links.py`**, shared by both link
  tools: `project_location_transform`, `site_transforms`, `link_doc_for_type`,
  `apply_transform`, `verify_placement`, `transform_angle_degrees`,
  `LoggingFailuresPreprocessor`. This also closes findings 1–4 of
  `audit/duplication.md` — four blocks that were duplicated verbatim between
  the two tools.

- **`docs-site/tools/links/shared-coords-recovery.md`** — recovery runbook for
  files already corrupted, plus `site-audit.md`, both added to the nav.

- **Panel Load Bridge v2.0 — nothing to build by hand.** The tool no longer
  needs a hand-built example panel to copy. It borrows every part it needs
  straight out of the linked model: the DP itself, plus one real device per
  load classification to act as a load carrier.

  This removes the blocker that stopped v1.0 dead. v1.0 required a stand-in DP
  with purpose-built "load carrier" families circuited into it — families that
  did not exist and would have had to be authored in the Family Editor first.
  Borrowing a real socket or light fitting out of the apartment model sidesteps
  that entirely, and does it *better*: a connector's **load classification is
  baked in at family-authoring time and cannot be set from a project
  document**, so a device that already serves that classification upstream
  already has it right. Its voltage and poles also already agree with the DP it
  was designed alongside — a hand-authored family would have had to guess, and
  a mismatch is exactly what makes Revit silently refuse to circuit something.

  **The first panel is verified before the rest are trusted.** A real device may
  have its load hard-coded rather than parameter-driven, in which case every
  write silently does nothing and the board reports a plausible but wrong
  total. After building panel one, the tool reads back what Revit actually
  computed — through the same code path used to read the link — and stops the
  run if it disagrees. The failure surfaces on panel 1, not panel 200.

  Where a device holds its load on the **type** rather than the instance, the
  carrier gets a private duplicated type, so writing one panel's load cannot
  change every other socket of that type in the model.

  Also fixed while reworking: a carrier with more than one connector used to
  get a circuit per connector, counting its classification once per connector;
  and on a re-run the private type collided with itself, silently stopping
  type-level loads from updating.

  Files: `script.py` · `plb_window.py` · `PanelBridgeSetupUI.xaml`, plus
  `electrical.representative_devices()` and
  `electrical.get_distribution_system_name()`.

- **Panel Load Bridge v1.0 — native SMDB panel schedules in a federated
  model.** New **Electrical** ribbon panel, first tool.

  **Workflow is SMDB-first and level-scoped.** You pick the board you want to
  fill; the tool reads the stand-in DP already circuited to it as the template,
  and offers only the linked DPs on that board's level. Working board-by-board
  rather than sweeping the whole project has three consequences: there is no
  template to pick (it is whatever is already on the board), there is no
  per-row target to get wrong, and the grid stays the size of one floor. New
  panels are created on a **workset you choose** — offering to create
  `OA_Panel Bridge` if it does not exist — so the whole set can be hidden in
  one click and kept out of schedules. The row for the flat your template
  already represents is **unticked automatically**, since building it would put
  that flat's load on the board twice.

  Electrical circuits cannot cross a link boundary: `ElectricalSystem.Create()`
  needs every element in one document, and Revit's electrical engine does not
  evaluate linked elements at all. So a DP inside a linked apartment model can
  never be circuited to a host SMDB, and any panel schedule you build in the
  federated model comes out empty. The only thing that works is a host-side
  stand-in DP per linked DP — which is exactly the manual workflow this
  automates, at 200+ panels.

  Point the tool at one stand-in DP you have already built by hand. It reads
  that DP's structure from its own circuits — which carrier holds which load
  classification, which parameter drives the load, its distribution system —
  and replicates it for every DP found in every loaded link. Each stand-in is
  auto-matched to the SMDB on its own level (overridable per row), named from a
  `{Panel}` / `{Link}` / `{Level}` / `{#}` token pattern with the grid itself as
  a live preview, and circuited up. Revit then does all the electrical maths.

  Correctness details that are easy to get wrong and are handled explicitly:
  - **Connected load is written, never post-diversity.** The SMDB applies its
    own diversity factors; pushing an already-diversified figure would apply
    diversity twice and produce plausible-looking wrong numbers.
  - **Loads stay in internal units end to end**, so the VA conversion factor
    (×10.7639) can neither be missed nor applied twice.
  - **`GetAssignedElectricalSystems()`**, not `GetElectricalSystems()` — the
    latter includes the panel's own feeder, which would inflate every total.
  - **Carriers are identified from their circuits**, not from family types, so
    two classifications sharing a type cannot silently drop a load.
  - **REVIT-180706** (Revit 2024.0/2024.1 creates 0 V circuits when Voltage and
    Poles are instance parameters) is detected on the first circuit and stops
    the run rather than building 200 broken ones.

  Copies the template with `ElementTransformUtils.CopyElements` and only falls
  back to building circuits from scratch if the copy does not preserve them.
  One transaction per panel inside a `TransactionGroup`, with a failure
  preprocessor so a 200-panel batch does not stall on modal warnings. Re-runs
  update in place via a `Comments = "OA_PANEL_BRIDGE|<link>|<dp>"` tag.

  Files: `Electrical.panel/Panel Load Bridge.pushbutton/` (`script.py` ·
  `plb_window.py` · `PanelBridgeSetupUI.xaml` · `PanelBridgeUI.xaml`) plus a
  new shared `lib/bainona/electrical.py` and
  `bainona.links.get_loaded_link_instances_by_type`.
- **Ramp Builder v6.0 — build a ramp from its outline, with more than one
  slope.** The tool now asks how you want to define the ramp before it picks
  anything. The original way is unchanged and is now called *Centreline +
  Width*. The new way, *Boundary + Slope Path*, covers the two shapes the old
  one could not:
  - **Irregular ramps whose width varies.** Pick the closed outline of the ramp
    — any shape, edges need not be parallel — instead of a centreline and a
    single width number. This also retires the long-standing "ramps from 2
    unparallel lines" to-do.
  - **Car ramps with a transition at each end.** Pick one line per slope
    segment, end to end, then type a slope per segment (`12%`, `1:8` or
    `0.125`). Mark one segment **solve** and the tool works out its slope so
    the ramp lands exactly on the top level — the way a car ramp is actually
    designed: "I need to get from −3.00 to 0.00, my transitions are 2 m at 6%,
    what does the main run have to be?"

  Elevation is a function of distance along the slope axis, so cross-sections
  stay horizontal however irregular the outline is. Point rows are forced onto
  every slope change so the creases come out sharp, and interior rows are laid
  across the ramp so wide or irregular ramps do not twist. The narrowest
  measured width is reported and fed to the compliance check.

  The dialog shows the resolved slope for every segment and, live, whether the
  ramp lands on the top level or misses it and by how much. Because which way
  the axis runs depends on how the lines were drawn and picked — something you
  cannot see — a **"Ramp runs the other way"** tick swaps which end sits at the
  base level; row 1 always means the segment at the base.

  Slope-axis segments must be in line with each other in this version. Build a
  turning ramp as two straight ramps meeting at a landing.

  V1 limits: straight slope axis only, boundary picked as model lines, no
  openings in the ramp.
- **Ramp Builder — a vehicular design standard.** The three standards that
  shipped are all pedestrian accessibility at 1:12, which fails every car ramp.
  `Vehicular_Generic.json` is a starting point to edit to whatever your project
  actually requires — it is explicitly not a code citation. Standards gained two
  optional keys, `max_run_length` and `max_transition_slope`; a standard that
  omits them simply skips those checks.
- **Ramp Builder — per-segment compliance checking.** A multi-slope ramp is now
  judged one segment at a time. Averaging slope over the whole ramp hides a
  steep middle behind shallow transitions: a 2 m / 12 m / 2 m ramp at 2% / 17% /
  2% averages 13.3% and passes a 15% limit, while its main run is over it.
- **Offline tests for the ramp geometry and compliance logic.** The pure maths
  keeps every Revit import inside a function, so `dev-scripts/test_rb_geometry.py`
  and `dev-scripts/test_ramp_standards.py` run in plain CPython — 145 checks
  covering slope parsing, the profile solver, station projection, rib clipping,
  crease insertion, axis reversal and the unit handling, with no Revit needed.

### Fixed
- **Ramp Builder — compliance limits were compared against the wrong units.**
  Standards are written in metres, but the measured values are in the
  document's display units. A millimetre model compared a 1200 mm width against
  a `min_width` of `0.9` and passed; so did an imperial model comparing feet.
  Limits are now converted into the document's unit before anything is
  compared. **This is stricter than before — ramps that previously passed a
  width or rise check may now correctly fail.**
- **Ramp Builder — rejected slab shape points were silent.** `_draw_point`
  swallowed every exception, so a ramp that came out flat gave no clue why. It
  now reports how many points Revit refused, and points at the curved-edge
  workaround.
- **Ramp Builder — dead module path.** `script.py` was appending
  `Bainona.tab/lib` to `sys.path`, a folder that has not existed since the
  `col1.stack` restructure. Removed; pyRevit already puts the real `lib/` on the
  path.

### Removed
- **Dead ramp modules in `lib/`.** `lib/ramp_logic.py` (an early implementation
  using the `ModifySubElement` approach that LESSONS_LEARNED records as warping
  the slab) and `lib/ramp_standards.py` + `lib/Standards/` were unreferenced.
  The latter also *shadowed* the Ramp Builder bundle's own `ramp_standards`
  module — `import ramp_standards` resolved to the bundle copy only by
  sys.path ordering, which is not something to leave sitting there.

### Fixed
- **Link Manager — workset changes reported success without changing
  anything.** `Parameter.Set()` signals a refused write by *returning False*
  rather than throwing, and the return value was discarded before an
  unconditional success count — so a rejection was reported as a success. The
  return value is now honoured, and every write is **verified after the
  commit**: an element counts as succeeded only once it has been re-read off
  the model sitting on the target workset. Links are also checked out first,
  and a pinned link is unpinned for the write and re-pinned straight after
  (Revit refuses to move a pinned element between worksets, and links are
  usually pinned) — all inside the one transaction, so a single Undo still
  reverts both the workset and the pin. Failures now name the likely cause,
  including the owning user. The same flaw was present in the v1.1 Set Workset
  path, which shares the rewritten writer.
- **Link Manager — the link type kept its old workset.** A Revit link is two
  elements — the `RevitLinkType` and its placed `RevitLinkInstance`s — each
  carrying its own workset. Only the instances were written (which is what the
  grid reads), so wherever Revit showed the *type* the workset still read as
  the old one and the change looked like it had not happened. Both are now
  moved together, matching what Revit itself does when a link is placed. A link
  with no placed instances still gets its type moved instead of being counted
  as a failure.
- **Tread Numbers — numbering was one short on every stair.** The tool counted
  treads (`ActualTreadsNumber`) while Revit's native stair annotation counts
  risers, and a run has one more riser than tread (the top "tread" is the floor
  slab). Every stair therefore came out one number short. It now counts risers
  and places each number on the riser line rather than at a tread centre, so the
  output matches Revit's native tool. The 'Aligned to run' slope calculation was
  corrected to keep dividing by the tread count (the going is per tread).
  **Existing sheets numbered with the old build must be re-run.**
- **Tread Numbers — numbers sat on the riser lines instead of between them.**
  Switching the count to risers also moved every number onto a riser line, so
  the circles straddled the tread edges. Each number is now centred on the tread
  it leads onto — between the riser lines. The top riser's number sits on the
  landing / upper floor the run arrives at, which needs a point half a tread
  past the end of the stairs path, so path evaluation now extrapolates beyond
  the run end rather than clamping to it (which would have piled that number
  onto the last riser line).
- **Ramp Builder (v5.1) — right-angle and other sharp corners.** A ramp
  drawn along two lines meeting at 90 degrees came out with a diagonal
  cut across the corner instead of a clean L, and on wider ramps the
  boundary crossed itself and floor creation failed outright. Corner
  points were being offset along the straight chord between their two
  neighbours using a plain unit normal — fine for a smoothly tessellated
  arc, wrong at a real vertex, where it both leaned the corner toward
  the longer leg and left the ramp pinched to 71% of its width through a
  right-angle turn. Corners between straight legs are now properly
  mitered, so the full width carries around the turn; very sharp
  hairpins are capped so the boundary cannot shoot off to infinity.
  Straight runs and curved paths are unchanged. Where a corner simply
  cannot be built — the ramp is wider than the corner has room to turn
  in, so the inside edge would fold back no matter what — the tool now
  says so up front, naming the corner and the run it needs, instead of
  letting Revit fail with an unhelpful error.

### Added
- **Link Manager (v1.4) — editable Workset column + Apply Worksets.** The
  Workset column was read-only; the only way to move links was the toolbar's
  Set Workset, which sends every ticked link to one target. Workset is now an
  editable dropdown on each row (same pattern as Level), and **Apply Worksets**
  writes every changed row in a single transaction — each link to its own
  workset, one Undo reverting the lot. No ticking needed: the edited cells are
  the selection. Hidden automatically on non-workshared models. The toolbar's
  Set Workset is unchanged.
- **Batch SP Import (v2.0) — configs, update mode, named groups, review
  step.** The wizard grows a 4th "Review & Run" step (full run summary
  before anything is touched) and mapping groups become named and
  unlimited (add/rename/remove replaces the fixed Group 1-5 roster).
  Targets now include .rte templates and the active document, processed
  in place and left open — the active file's own path is also
  auto-skipped from the batch list, fixing a latent v1 bug. A per-row
  Vary checkbox sets Allow-Vary-Between-Groups on Instance bindings,
  and an opt-in "Update existing parameters" mode ReInserts onto
  same-GUID parameters with union categories — the existing
  Instance/Type kind is always kept (never orphans values) and a name
  match with a different GUID is reported as a conflict, never rebound.
  Whole setups round-trip through JSON configs (Save/Load Config...):
  parameters match by GUID with name fallback, and when the original SP
  txt is gone the config's embedded definitions can regenerate a
  temporary SP file via the DefinitionFile API. Recently used SP files
  live in a combo next to Browse, and option checkboxes persist across
  sessions. Step 1 gains Size/Modified columns; Step 2 gains a Type
  column. New file: `bsi_config.py`.
- **Sheet Manager (v4.4) — remembered parameter columns.** The Columns...
  set now persists to %APPDATA%\Bainona\sheet_manager_columns.json and is
  restored on the next open (names that don't exist in the current project
  are skipped). The file is plain JSON, so a column profile can be shared
  between machines.
- **Sheet Manager (v4.3) — Placeholders tab.** List, create, edit, and delete
  placeholder sheets in the same staged workflow as the Sheets tab (tinted
  rows, one Apply, sheets + placeholders validated as one number namespace,
  deletes applied before renumbers so freed numbers are reusable in the same
  Apply). **Convert Ticked...** turns placeholders into real sheets: pick a
  title block (or none) and optionally populate content from a template
  sheet (duplicate views with detailing / keep legends / keep schedules).
  Conversion carries number, name, and parameter values over and deletes the
  placeholder — the same strategy SheetGen uses, since Revit has no direct
  conversion API. This whole tab is a paid feature in SheetGen; here it's
  free. The window is now two tabs: Sheets + Placeholders.
- **Sheet Creator (v2.4) — CSV rows as placeholders.** A "Create new rows as
  placeholder sheets" checkbox on the From CSV tab makes every NEW row a
  placeholder (no title block required, Views column skipped + reported,
  parameter columns still applied). Existing rows update normally.
- **Sheet Manager (v4.2) — Build Number / Build Name.** Stage numbers or
  names on the ticked sheets from a token pattern with live preview:
  `{#}` counter (start / step / zero-pad), `{Number}`, `{Name}`, and
  `{any parameter name}` (e.g. `A-{Drawn By}-{#}`). Results land as staged
  (tinted) edits through the v4.0 grid, so one Apply commits them; patterns
  that would produce duplicate numbers are blocked in the dialog.
- **Sheet Creator (v2.3) — auto-number bar.** Prefix + start + step fills
  every card's SheetNumber in card order; leading zeros on the start value
  set the padding (001 → three digits). Ends the blank-number / `*`-suffix
  workflow for batch creation.
- **Sheet Manager (v4.1) — sheet duplication.** Tick sheets → Duplicate... →
  N copies each, with options mirroring the best of SheetGen: duplicate views
  (with detailing, placed at the source positions), keep legends / schedules
  (the same elements re-placed; title-block revision schedules excluded),
  copy revisions, copy title block parameter values (Drawn By, dates...).
  Copies take the source number with a `*` suffix for renumbering in the
  grid. Engine: `duplicate_sheet` in `lib/bec_sheet_engine.py`.
- **Sheet Manager (v4.0) — editable grid with staged edits + CSV round-trip.**
  Sheet Number and Sheet Name are now edited directly in the grid; changed
  cells tint gold and only commit on Apply. "Columns..." adds any writable
  sheet parameter (Drawn By, Checked By, project params...) as an editable
  column. "Export CSV" writes the grid as displayed; "Import CSV" STAGES
  values back in (matched by Sheet Number, never creates sheets) so every
  bulk edit gets reviewed before it touches the model; "Clear Edits" discards
  the staging. Renumbering applies in two passes (temp numbers first) so
  swaps like A-101 ↔ A-102 can't collide, and duplicate/blank staged numbers
  are blocked before the window even closes. Cell edits, title blocks, and
  revisions each commit in their own transaction with per-sheet error
  capture. Title-block cascade + revision Add/Remove flows unchanged.
- **Sheet Creator (v2.2) — CSV round-trip with parameter columns and view
  placement.** The From CSV tab now exports too: "Export Sheets to CSV..."
  writes every existing sheet with the parameter columns you pick, ready to
  edit in Excel. On import, rows whose SheetNumber already exists UPDATE that
  sheet (rename, write parameter columns, add views) and unknown numbers
  CREATE sheets — so export → edit → import is a true round-trip. Extra CSV
  headers map to sheet parameters by exact Revit name ("Drawn By"), a Views
  column ("Plan L1|Section A") places views, empty cells never blank existing
  values, and unknown/read-only parameters or ambiguous view names are
  reported per sheet instead of failing the run. Preview grid now mirrors all
  CSV columns. Shared engine: new `lib/bec_sheet_csv.py` (also used by Sheet
  Manager in an upcoming phase). Old two-column CSVs still work unchanged.
- **Sheet Creator (v2.1) — template-based view placement.** New Layout bar on
  the From Views tab: keep the classic "Simple stack", or pick "Copy from
  template sheet" to drop each card's views onto an existing sheet's viewport
  positions (reading order — top row first, left to right; extra views
  continue in the stack). Optional "Keep legends" / "Keep schedules" re-place
  the template's legends and schedules at the same spots on every new sheet
  (title-block revision schedules excluded). A template is just any sheet
  with views placed — the combo lists them automatically. First piece of the
  SheetGen-parity roadmap.

### Fixed
- **Validator — clean trees no longer report 2 phantom errors.**
  `dev-scripts/validate.py` now skips any folder named `_template` (the
  WPF_Tool scaffold used by the /new-tool command contains deliberate
  placeholder syntax), so its 2 SyntaxErrors and missing icon.png no longer
  block every PR run. A clean tree now reports 0 errors again.
- **Sheet Layout (Position Crop + Match Title, v1.0.1) — Reference-match scope
  now actually filters.** The Reference-match radio behaved exactly like All
  sheets: every sheet was targeted and non-matching ones only showed up as
  skip-report noise. It now targets only sheets that host at least one
  viewport of the reference viewport's view type. Selected / All scopes are
  unchanged.
- **Tread Numbers — section circles now sit above the tread.** In section /
  elevation views the Offset field lifts each number/circle straight up (view
  Up direction) instead of nudging perpendicular to the slope, and sections
  start with a sensible default lift (scaled to the view) so the circles clear
  the nosing line out of the box. Positive = above, negative = below. Plan
  Offset is unchanged (nudges across the run).
- **Tread Numbers — section circles sat too far above the tread.** The default
  section lift was a magic 5 mm (paper), which left the circle floating a clear
  1.5 mm above the nosing. It is now derived from the circle radius, so the
  circle rests on the nosing line instead. Override it with Offset as before.

### Added
- **Tread Numbers (v2.1) — section / elevation support.** The tool now runs in
  section and elevation views, not only plans. In a section each tread climbs
  the run in the view plane (elevation = base + (i+1)×riser height), the point
  is projected onto the section plane, the circle is drawn in the view's
  Right/Up basis so it reads round (not edge-on), and **Aligned to run** follows
  the apparent slope (rotation about the view normal). Plan behaviour is
  unchanged.

### Changed
- **Tread Numbers (v2.1) — simplified placement controls.** Dropped Tag type
  (Tread/Riser), the Justify Back/Center/Front modes, and the second offset
  field; the Placement panel is now just **Orientation**, **Display rule**
  (All / Both ends / Every Nth) and a single **Offset** that nudges the numbers
  off the run line — closer to Revit's native tread numbering.
- **Tread Numbers (v2.0) — bundled family replaced with native text + detail
  circles.** The tool no longer places a `Bainona_TreadNumber` Generic
  Annotation instance per tread; each number is now a native **Text Note** and
  the circle is a pair of **detail-line arcs**. This gives full in-dialog control
  that the family never exposed: text **font / size / colour**, and circle
  **on/off / radius / line style**. Font/size/colour resolve to a `TextNoteType`
  that is **found-or-created** (re-running with the same settings reuses the type
  — no duplicate proliferation). Circle radius is **view-scale-aware** so it stays
  constant relative to the (paper-size) text. Each stair's numbers are collected
  into **one detail group**. The `families/` folder (the six `.rfa` variants +
  `FAMILY_SPEC.md`) and all family-loading/scale-variant machinery were removed.
  The geometry engine (stairs-path arc-length sampling, link-transform mapping,
  continuous cross-run numbering, display rules, justify/offsets) is unchanged.
- **Standards Manager (v2.2) — pulldown wrapper removed.** It only ever housed
  one tool, so `Standards Manager.pulldown/Update Standards.pushbutton` is now
  a plain `Standards Manager.pushbutton` directly on Template.panel/col1.stack.
  Button title, window title/header, log headers, and doc comments updated
  from "Update Standards" to "Standards Manager" to match. No functional
  change — same checklist, same engine.
- **Clash Openings renamed to Builder Work Manager** — same tool (Coordination.panel),
  no functional change. Folder renamed to `Builder Work Manager.pushbutton`, ribbon
  label, window titles, dialog/transaction text, and the report schedule name
  (`Bainona - Builder Work Manager`) updated to match. Internal file names
  (`co_window.py`), class names (`OA_ClashOpeningsWindow`, `ClashResult`), and
  persisted config keys (`co_*`) were left unchanged so existing saved settings
  still load.

### Fixed
- **Link Manager** — Reload, Unload, and Repath never worked (single *or*
  multi-select). Each was wrapped in a `Transaction`, but Revit's
  `RevitLinkType.Reload()` / `Unload()` / `LoadFrom()` drive their own internal
  transaction and throw `InvalidOperationException` ("Operation is not permitted
  when there is any open transaction phase started by API client") if an API
  transaction is already open — so every link was caught and reported as failed.
  These three calls now run with no open transaction, one link at a time inside
  a try/except so one failure doesn't abort the batch. The parameter/delete
  actions (Apply Levels, Remove, Set Workset, Pin/Unpin) correctly keep their
  transactions. Root cause verified live against a model via the Revit API.
- **View Manager (v1.4)** — audit pass. `write_detail_level`/`write_discipline`
  had no error handling (unlike every other `write_*` function in
  `vm_writers.py`), so editing *any* column on a Schedule/Sheet/Legend row
  and clicking Apply Changes would throw on the Detail Level or Discipline
  write and silently discard that row's entire pending edit — now caught
  like the rest. `OA_RenameDialog` now inherits `OABaseWindow` instead of
  `Window` directly, so `OAStyles.xaml` actually merges into its header
  (it previously referenced `DynamicResource` keys that never resolved).
  Doc/tooltip updated to list Annotation Crop and Scope Box, which were
  real editable columns missing from the description. `TEST_CASES.md`
  corrected — the "select multiple rows, edit one → all update" bulk-edit
  case it described was never implemented. Dropped load-time log noise.
- **Views From Levels (v1.2)** — audit pass. `Remove Row` matched rows by
  `Name + Suffix` string comparison, which deletes the wrong row when two
  discipline rows share the same name/suffix (e.g. two unrenamed "+Add Row"
  clicks, or a preset with a duplicate entry) — now removes the actual
  selected `DataRow` directly. Dropped a dead `MessageBox`/`MessageBoxButton`
  import and the load-time `[STEP 1]`/`[STEP 2] ... OK` print noise.
- **Family Reloader (v1.3)** — audit pass. `OverwriteFamily.OnFamilyFound` /
  `OnSharedFamilyFound` were reassigning the `.NET` `out` parameters
  (`overwriteParameterValues`, `source`) as plain Python locals instead of via
  `.Value`, so Revit never actually received "always overwrite" for a family
  already in use — reloading a family with placed instances could silently
  keep the old parameter values. Fixed to match the working pattern already
  used in Clash Openings' `_OverwriteLoadOptions`. Also dropped two unused
  imports, an unused `logger`, and the module-level `[STEP N] ... ready -- OK`
  log scaffolding; removed two stale TODOs (progress bar, open-doc support)
  that were already implemented; refreshed `bundle.yaml`'s How-To to mention
  the "Add Open" workflow; rewrote `TEST_CASES.md` to match the actual
  two-ListBox UI (it previously described a DataGrid with Select All/Deselect
  All that doesn't exist); and rewrote `README.md`, which was stale boilerplate
  referencing a different folder name and file set.
- **Link Manager (v1.3)** — audit pass, no user-facing action changed. Per-link
  output/error messages now resolve the real link name via
  `Element.Name.GetValue()` instead of the less-reliable `RevitLinkType.Name`
  (which fell back to "id 12345" when it threw). Consolidated the action
  dispatch in `main()` into a single chain (Apply Levels was handled in a
  split pre-block guarded by a load-bearing `elif ...: pass`). Dropped the
  load-time `[STEP 1]` print and the `\n` in `__title__`. TEST_CASES bumped to
  cover the v1.2 features (Pin/Unpin, Bulk Repath, Export, audit columns).
  Note: `_do_repath`'s `LoadFrom` write path is still flagged unverified
  against a live model.
- **Link to All Sites / Place Link All Coords (v1.1)** — cancelling the
  "Placing link instances" progress bar mid-run now rolls the placement
  transaction back instead of committing a partial set of instances, with a
  "No instances were placed" notice. Added a progress bar to the shared-site
  publish phase. Corrected the tool docs (`__doc__` + `bundle.yaml`): they
  claimed existing instances were "reconciled (moved/deleted)", but the tool
  only ever CREATES new instances and preserves existing ones — so a rerun
  makes duplicates (now documented). Aligned `__title__` and dialog titles
  with the ribbon name "Link to All Sites", and removed unused imports, a
  redundant local import, a dead `linked_doc` local, and load-time log noise.
- **Sync Link Coords (v1.3)** — cancelling the "Syncing link coordinates"
  progress bar mid-run no longer commits partial work. Previously a mid-run
  cancel still ran the surplus-instance deletion (treating not-yet-processed
  MEP instances as "surplus") and committed the transaction, deleting links
  that were simply never reached. `sync_instances` now reports whether the run
  completed; on cancel the surplus delete is skipped and the whole transaction
  is rolled back with a "No changes were made" notice. Also: added a progress
  bar to the shared-site publish phase, and removed two unused imports plus
  load-time log noise. Stale two-dialog How-To text in `script.py` and
  `bundle.yaml` replaced with the actual WPF-window steps.

### Added
- **Template panel — "Update Line Weights" → "Update Standards" (v2.1)**:
  generalized the single-purpose Line Weights batch tool into a multi-select
  **Update Standards** tool (Template panel → Standards Manager pulldown).
  Research confirmed nearly every "office standard" (Line Weights, Line
  Patterns, Line Styles, Fill Patterns, Filled Region Types, Materials, Object
  Styles, View Templates, Filters, Text/Dimension Styles, View Tags, Browser
  Organization) is a **Transfer Project Standards (TPS)** category, so instead
  of one button per standard, one window now lets you tick which standards to
  push — one Transfer pass per file handles all ticked standards together.
  New `standards_catalog.py` is the single source of truth mapping each
  checklist label to its exact TPS dialog row name(s), so a locale/version
  tweak is a one-file edit. `lw_automation.py`'s watcher now ticks a *list* of
  rows per file instead of a hard-coded "Line Weights", with the same
  fail-safe: it only clicks OK after verifying the checked set is **exactly**
  the requested rows — any mismatch cancels and falls back to manual, so the
  wrong (or partial) standards can never be transferred. The Run confirmation
  spells out exactly which standards will be pushed, since Transfer moves
  whole categories (e.g. ticking Materials replaces/adds *all* materials).
  Pushbutton folder renamed `Update Line Weights.pushbutton` →
  `Update Standards.pushbutton`. Shared Parameters is unaffected — it stays on
  the existing Batch SP Import tool (a different mechanism).
- **Sheets panel — "Sheet Creator" (v1.0) + Sheet Manager split (v3.0)**: the
  four-tab Sheet Manager was split into two focused buttons (fulfils the backlog
  "Sheet Batch Creator").
  - **Sheet Creator** (new) — *create* sheets. Two tabs: **From Views**
    (drag unplaced views onto sheet cards, "+ Add Card", drag chips between
    cards, "One sheet per ticked view" fast path) and **From CSV** (one blank
    sheet per `SheetNumber,SheetName` row). Files: `script.py` · `sc_window.py`
    (`OA_SheetCreatorWindow`) · `SheetCreatorUI.xaml`.
  - **Sheet Manager** (v3.0) — now *manages existing* sheets only, in one
    editable grid (no tabs): per-row **Target Title Block** (highlight-and-
    cascade) + **Revisions** (tick rows, pick a revision, Add/Remove to ticked;
    an "Assigned Revisions" column). **Apply Changes** commits both title-block
    and revision edits, each in its own transaction with per-sheet error
    capture. Row model merged into a single `SheetRow`; result dispatched on
    `result_action == 'apply'` with `result_tb_changes` + `result_rev_changes`.
  - No behaviour was rewritten — the drag-drop/CSV/creation code moved verbatim
    into Sheet Creator; the title-block + revision code stayed in Sheet Manager.
- **Template panel — "Standards Manager" pulldown → "Update Line Weights" (v2.0)**:
  batch-push one office-standard **Line Weights** table out to many project files
  at once. The global Line Weights table (16 pens × scale grid) has **no Revit
  API** (Autodesk change request CF-3772 — `Category.SetLineWeight` only assigns
  a pen *number*, never the mm widths), so this drives the only robust route:
  **Transfer Project Standards** (`PostableCommand.TransferProjectStandards`).
  **One window** (house-styled like Link/Sheet Manager): pick a **source** `.rvt`
  + add **target** files/folder, click **Run once**. The tool opens each target,
  then a **background UI-automation watcher** (`System.Windows.Automation`) drives
  the Transfer dialog hands-off — *Check None → tick only Line Weights → verify →
  OK* — and the tool saves/syncs/closes each file. **Fail-safe:** the watcher only
  clicks OK after confirming *exactly* Line Weights is checked; otherwise it
  cancels and the file drops to a **manual fallback** (finish that one dialog by
  hand → Continue), so wrong standards can never be pushed. New patterns for this
  codebase: **modeless window + `IExternalEventHandler`** (all Revit work in
  `Execute`) + `PostCommand` / `OpenAndActivateDocument` + a worker thread that
  re-raises the ExternalEvent. Workshared centrals open as a fresh local first
  (`WorksharingUtils.CreateNewLocal`); read-only / family / linked files skipped
  with a status note. Stacked under Template → `col1.stack` with Renamer + Legend
  Manager. Files: `script.py` · `lw_window.py` · `lw_handler.py` ·
  `lw_automation.py` · `LineWeightsUI.xaml`.
- **Tread Numbers — native-style placement controls (v1.2)**: the dialog's
  single "Offset from stair path" grew into a **Placement** section mirroring
  Revit's native Tread Number *Graphics*: **Tag type** (Tread / Riser),
  **Display rule** (All / Bottom / Top / Both ends / Every Nth), **Offset from
  reference** (slides numbers along the run), **Justify** (Back / Center / Front)
  + **Justify offset** (across the run width), and **Orientation** (Horizontal /
  Aligned to run, via `ElementTransformUtils.RotateElement`). `Number Size`
  stays family/scale-driven. `_tread_points` became `_placement_points`
  (returns `(items, full_count)` so the continuous counter stays correct when a
  Display Rule hides items — a filtered set keeps its true sequence, e.g.
  1, 3, 5). Riser positions come from `ActualRisersNumber`; Justify uses
  `ActualRunWidth`. Files: `script.py` · `tn_window.py` · `TreadNumberUI.xaml`.
- **model panel — "Tread Numbers" (v1.0)**: number stair treads with a
  fully-styled, optionally-circled annotation — the graphic control Revit's
  native Tread Number tool refuses to give (no font/colour/line control, no
  circle). Pick stair(s) in a plan view; the tool reads each run's
  `GetStairsPath()`, divides it into `StairsRun.ActualTreadsNumber` equal
  segments (verified against real stairs: path length = treads × tread depth),
  and places one instance of a bundled **Generic Annotation** family (`Number`
  label + toggleable `Show Circle`) at each tread midpoint, numbered
  **continuously up through every run** of the stair. **Host *and* linked stairs
  (auto-detected)**: if the open model owns stairs it numbers those; otherwise
  you pick stairs inside links (`ObjectType.LinkedElement`) and each point is
  mapped to the host view by the link transform — e.g. annotating structural-link
  stairs on an architectural plan. Font/size/colour come from the family's label
  text type; circle weight/colour/pattern from its "Circle" subcategory. The
  bundled `Bainona_TreadNumber.rfa` auto-loads from `families/` (Clash-Openings
  `IFamilyLoadOptions` pattern); any other numbered annotation family can be
  picked instead. Window stashes options only; all placement runs after
  `ShowDialog()` in one transaction with a cancellable progress bar. Files:
  `script.py` · `tn_window.py` · `TreadNumberUI.xaml` · `families/FAMILY_SPEC.md`.
  - **Per-scale families + auto-pick**: ships one family per documentation scale
    (`Bainona_TreadNumber_1-20/-25/-50/-100/-150`, circle/label sized so each
    mark reads as one tread at that scale). The tool loads every `.rfa` in
    `families/` and pre-selects the one whose `_1-<scale>` tag matches the active
    view scale (nearest otherwise), overridable in the dialog.
  - **Leading-zero numbering**: a "Digits" field zero-pads the number
    (e.g. 2 → 01, 02, …); the typed start width is honoured so a start of `01`
    is never truncated.
  - Added `*.[0-9][0-9][0-9][0-9].rfa` to `.gitignore` so Revit family backups
    aren't committed.
- **Sheet Manager — "Revisions" tab (v2.1)**: assign project revisions per
  sheet. Tick sheets, pick a revision from the dropdown, and **Add to ticked**
  / **Remove from ticked**; an "Assigned Revisions" column shows each sheet's
  current additional revisions. **Apply Revisions** writes the per-sheet set via
  `ViewSheet.SetAdditionalRevisionIds()` in one transaction with per-sheet error
  capture. Revisions and per-sheet additional-revision ids are collected up
  front (`Revision.GetAllRevisionIds` / `ViewSheet.GetAdditionalRevisionIds`)
  and passed into the window; the window only stashes
  `result_revisions = {sheet_id: [rev_ids]}` (no Revit writes in the window).
- **Sheets panel — "Sheet Manager" (was Title Block Manager) v2.0**: the
  single-purpose title-block tool grew into a 3-tab sheet manager.
  - **Title Blocks** tab — the original bulk swap/place tool, unchanged.
  - **From Views** tab — drag unplaced project views onto sheet cards (many
    views per sheet), "**+ Add Card**" for a new sheet, drag chips between
    cards, right-click a chip to remove it. Plus a "**One sheet per ticked
    view**" fast path that creates one pre-filled card per ticked view (e.g.
    every floor plan on its own sheet in two clicks). Pick one title block,
    **Generate Sheets** creates the sheets and places the viewports.
  - **From CSV** tab — browse to a CSV (`SheetNumber`, `SheetName` columns,
    header row), preview the rows, pick a title block, create one blank sheet
    per row.
  - All sheet/viewport creation runs after the window closes inside a single
    transaction with per-item error capture; existing sheet numbers are made
    unique automatically.
  - New shared helper `bainona.views.get_placeable_views(doc)` — non-template,
    non-`Undefined` views not already on a sheet (legends kept, since one legend
    can sit on many sheets).
- **Template panel — "Renamer" pulldown, one button per category**: a single
  **Renamer** dropdown with **16 buttons** grouped into 5 separator-divided
  sections (Parameters · Graphics · Views & Sheets · Model & Data · Levels).
  Each button runs Find & Replace / Add Prefix / Add Suffix scoped to one
  category, so users pick exactly what to rename from the ribbon (no tabs).
  Ordering and group separators are driven by the `layout:` key in the
  pulldown `bundle.yaml`. Buttons:
  - Parameters: **Shared Parameters**, **Project Parameters**
  - Graphics: **Line Patterns**, **Fill Patterns**, **Materials**,
    **Object Styles**, **Annotation Styles**
  - Views & Sheets: **Views**, **Sheets**, **View Templates**, **View Filters**
  - Model & Data: **Families**, **Family Types**, **Room Names**, **Worksets**
  - Levels: **Level Elevation**
- New EF-parity categories in the shared engine (`lib/bec_rename_engine.py`):
  **Family Types** (`FamilySymbol`, intra-family uniqueness banner),
  **Room Names** (via `ROOM_NAME` parameter; skips unplaced rooms),
  **View Filters** (`ParameterFilterElement`), and a **Views/Sheets split**
  (`ViewSheet` vs other views). **Level Elevation** is a standalone window
  (append/strip a level's elevation; separator + unit mm/cm/m + decimals;
  idempotent add).
- **Sheets panel — "Sheet Layout" pulldown (Phase A)**: new pulldown grouping
  three documentation tools.
  - **Align Grids** (working): snaps every straight grid's per-view 2D extents
    to the view's annotation crop. Run on the active view or a type-filterable
    list of selected views. Edits view-specific extents only (3D untouched);
    one transaction = one undo. Annotation-crop-off views and arc/curved grids
    are skipped and reported.
  - **Position Crop** and **Match Title**: inert "coming soon" placeholders
    (implemented in a later phase).
  - New shared engine `lib/bec_sheet_engine.py` (`align_grids_to_crop` plus
    fixed-mm↔feet unit helpers).
- **Align Grids — copy-from-reference mode (Phase B)**: new default mode copies
  a reference view's grid 2D extents onto eligible target views (same view type
  + orientation). Crop-mismatch targets are detected and reported; an optional
  per-target **reach-the-crop fallback** keeps grid heads on each target's own
  crop. Added a generic, reusable `pair_targets(reference, candidates, key_func)`
  helper in `bec_sheet_engine.py` (consumed by Position Crop / Match Title later).
- **Position Crop & Match Title (Phase C)** — the two placeholders are now fully
  implemented, sharing one dumb sheet-scoped window (`lib/bec_sheet_ui.py`).
  - **Position Crop** moves the viewport on a sheet: *copy from reference*
    (viewport position relative to its title block) or *center in title block*
    with an X/Y mm offset. Single-main-viewport only; no/multiple title blocks
    or multiple matching viewports → skipped + reported.
  - **Match Title** copies a reference viewport's `LabelOffset`/`LabelLineLength`
    onto all matching-type viewports per sheet, with horizontal length
    compensation (via `GetLabelOutline()`) so titles align regardless of
    view-name length.
  - Both reuse the Phase B `pair_targets` helper for view-type eligibility.
  - New engine ops: `center_in_titleblock`, `copy_crop_from_reference`,
    `match_titles_from_reference`.
- Root `README.md` with install, update, and developer pointers.
### Changed
- **Template panel layout**: the three legend generators are grouped under a
  single **Legend Manager** pulldown (mirrors the Renamer pulldown), and both
  the Renamer and Legend Manager pulldowns are stacked in one `col1.stack`
  column. Replaces the old `col2.stack` (now removed) and the panel-level
  Renamer button. The buttons are titled **List Annotations**, **List Model
  Type** and **List Symbols & Detail Catalog** (folder names unchanged). Button
  scripts, XAML and icons were moved unchanged via `git mv`; the deeper
  pulldown-in-stack nesting is already covered by the `bainona.wpf.OABaseWindow`
  9-level OAStyles walk.
- **Sheets panel layout**: Sheet Manager and the new Sheet Layout pulldown are
  grouped in a single `col1.stack` column (all Sheets-panel buttons stacked).
- `bainona.wpf.OABaseWindow` OAStyles walk depth raised (6 → 9 levels) to cover
  the deeper pulldown-in-stack nesting introduced by the Sheets panel.
- **Title Block Manager renamed to "Sheet Manager"** — the pushbutton folder
  (`Sheets.panel/col1.stack/Sheet Manager.pushbutton/`) and its files
  (`sm_window.py`, `SheetManagerUI.xaml`) were renamed; the old title-block
  workflow is now the first of three tabs. The window class is
  `OA_SheetManagerWindow`; the action result is dispatched on `result_action`
  (`apply_titleblocks` / `create_from_views` / `create_from_csv`).
- **Renamers restructured to one button per category** — the three bundled
  renamer buttons (Graphics · Model & Parameter · View) were retired in favor
  of 16 per-category buttons under one `Renamer.pulldown`. The shared engine and
  UI already supported single-category runs, so each button is a thin entry point.
- **Renamers moved from `col1.stack` to `Renamer.pulldown`** — the stack (capped
  at three buttons) became a pulldown. Script paths are unchanged (the pulldown
  sits at the same folder depth as the stack).
- Standardized all renamer `bundle.yaml` files to one key set and order.
- **User-facing dialogs rebranded** `OA-Tools` -> `BEC` in 16 TaskDialog /
  MessageBox titles and bodies (class names and undo labels left unchanged).
- **`sync-to-server.bat` hardened** — SOURCE self-locates via `%~dp0`, with
  guards that abort before `robocopy /MIR` on a missing/empty source, plus a
  robocopy exit-code check (success only when code < 8).
- **`.gitignore`** — replaced the blanket `*.txt` rule with named scratch
  patterns so future tracked `.txt` deliverables are not silently ignored.
- **Sheet Manager** — all four apply operations (Title Blocks, From Views,
  From CSV, Revisions) now show a cancellable progress bar (restores the bar
  lost in the Title Block Manager -> Sheet Manager rename).
- Routed `bec_rename_engine` and `lib/ramp_standards` diagnostics through a
  pyRevit logger instead of `print()`.
### Fixed
- **Renamer Review screen crashed** on SCAN — `lib/bec_rename_ui.py` referenced
  `DataGridHeadersVisibility` without importing it (NameError). Added the import.
- Removed leftover debug `TaskDialog` popup and `print` spam from the renamer
  run handler, and a stray debug `print` in View Renamer.
- Removed literal `\n` escapes that were showing in renamer button labels.
- **RampBuilder load-crash fix** — three RampBuilder files declared
  `# -*- coding: ascii -*-` while containing non-ASCII characters, which
  crashes IronPython 2.7 at load time. Declared `utf-8` and standardized the
  encoding header across all first-party source files.
### Removed
- Committed `_clash_backups/` snapshot (history remains in git; now gitignored).
- Third-party `lib/Samples/TemplatePyRevit.py` tutorial file (sat on `sys.path`).

---

## [1.27.0] - 2026-09-01
### Added
- **Panel Load Bridge v2.1 — verified in Revit, and now phase-accurate.**
  A federated SMDB panel schedule shows all five load classifications from DPs
  living inside links, totalled and diversified by Revit itself. Re-running
  after editing and reloading a link updates the stand-ins correctly.

  **Phase balance is reproduced, not just the total.** A borrowed device is
  single-pole, so one carrier per classification put that classification's
  whole load on ONE phase: a 20.5 kW apartment came out 5.1 / 14.1 / 1.3 where
  the real DP reads 7.2 / 5.7 / 7.6 across its forty-odd circuits. Totals,
  classification rows and diversity were all exact and the phase currents were
  fiction — 24 / 64 / 6 A against a true 32 / 25 / 34 — and that distortion
  propagates into the board. Each classification now gets three carriers, one
  per phase, split in the source panel's own ratio, so both margins come out
  exact. Revit decides which phase a circuit lands on, so the tool asks rather
  than guesses: every carrier gets a distinct power-of-two load and the panel
  is read once, and each phase total decomposes into exactly the carriers
  sitting on it. The self-check now judges phase balance alongside the totals.

### Fixed
- **A panel belongs to the level it stands on, not the nearest one.** Levels
  were matched by smallest absolute difference in elevation. A panel is
  mounted above its own floor — 1.8 m is typical — so on a 3.6 m floor-to-
  floor it sits exactly halfway between two levels and the answer came down to
  rounding; mount it higher and "nearest" confidently picks the floor above.
  A whole apartment link was being reported on the 3rd floor while sitting on
  the 2nd. Panels now take the highest level at or below them, host boards
  included. `oa_utils.nearest_level` is unchanged — for a void in a slab,
  nearest is the right question.
- **Every linked panel that is found but not offered now says why** — on
  another level (naming both, with the elevation), no circuited load, no
  location point, or no panels in the link at all. "My link is not in the
  list" was previously impossible to explain without reading the source.
- **A load write is never judged by reading the parameter back.** A connector
  load driven by a family parameter does not report its new value until the
  document regenerates, so a read-back immediately after writing returns the
  *previous* value. Writing 0 to a 1500 VA water heater read 1500 back, and
  the write after it read 0 — both reported as "value did not stick", skipping
  the one parameter that worked. The panel is the oracle, as everywhere else
  in this tool.
- **The distribution system is resolved by ElementId, never by name.**
  `DistributionSysType` names read back as empty strings through every
  `Element.Name` route, so a by-name search matched nothing while six systems
  sat in the link.
- **A family that hard-codes its connector load is repaired automatically** —
  opened, given an instance parameter driving the load, saved under a new name
  and reloaded — and only when no parameter can be shown to drive the panel,
  rather than whenever a panel fails to add up. Repair runs outside the
  transaction group, since `EditFamily` refuses to start while any transaction
  phase is open.
- Which parameter drives a device's load is measured, never inferred from its
  name: a device can carry a writable parameter called `Load` that its
  connector ignores completely.
- `_describe()` was called from both circuiting failure paths and never
  defined, so a wiring failure raised `NameError` instead of its diagnostic.
- Spare carries no load, so it is no longer reported as a missing carrier on
  every row.

---

## [1.12.1] - 2026-06-29
### Changed
- **View Manager**: after Apply, Reload, or Rename, the grid now re-applies the
  active view-type filter and name search, so the visible rows always match the
  highlighted filter pill instead of silently showing every view.
- **View Manager**: refreshed `TEST_CASES.md` to the v1.3 layout (removed the
  obsolete View Templates tab and Workset test rows; added a filter-persistence check).

### Fixed
- **View Manager**: button tooltip no longer advertises a "Workset" column that
  was removed in v1.3.

### Removed
- **View Manager**: deleted unused code surfaced by an audit — the dead
  `read_workset_name` / `read_author` / `read_edited_by` reader functions, the
  unused `VIEW_TYPE_FILTER_OPTIONS` and `NO_WORKSET_LABEL` constants, an unused
  `MessageBox` import, and the orphaned `GenerateViewsUI.xaml` file (never wired up).

---

## [1.4.0] - 2026-06-02
### Added
- **Annotation Legend — 3D model text output** (`feature/annotation-legend-3d-text`):
  - New `UI_chk_2d` / `UI_chk_3d` checkboxes in the LABEL section let users
    generate **2D TextNote samples**, **3D ModelText extrusions**, or **both** for
    every Text Style in one run.
  - New `UI_cmb_3d_type` ComboBox populated from all `ModelTextType` elements
    in the active document.
  - Fixed extrusion depth = **100 mm** (not view-scaled — ModelText is a true
    3D element); material uses the type default (Generic).
  - Shared spacing parameters (swatch width, row offset, label gap) drive both
    2D and 3D placement identically.
  - View-type guard: running 3D mode on a Drafting View or Legend shows a clear
    error instead of crashing (Revit API restriction).
  - Settings (mode checkboxes + 3D type selection) persist via pyRevit config.
  - Default state: 2D checked, 3D unchecked — zero behaviour change for
    existing users.
### Changed
- **Annotation Legend — INCLUDE section** rearranged from a vertical list to a
  **2 × 2 grid**: Text Styles / Line Styles on the left, Filled Regions /
  Dimension Styles on the right.
- **Annotation Legend — LABEL section** redesigned as a **2-column layout**
  (left = 2D text notes + font picker, right = 3D model text + type picker)
  with Bold headers spanning below both columns.
- **col3.stack UI refactor** — `AnnotationLegendUI.xaml`, `ModelTypeLegendUI.xaml`,
  and `SymbolCatalogUI.xaml` rebuilt to match the Clash Openings visual standard
  and `OAStyles.xaml` tokens: `AllowsTransparency` shell, navy `BrandNavy` border,
  BEC badge, 48 px header, navy section labels, `BgCard`/`TextPrimary`/`BorderLight`
  on all inputs, 60 px footer with top divider. Maximize button removed.
### Fixed

---

## [1.3.0] - 2026-06-02
### Added
- **Clash Openings v2.2** — clearer clearances + two coordination workflow tools:
  - **Merge nearby openings**: a bank of parallel pipes/conduits passing through
    one host now collapses into a **single bounding opening** instead of many
    tiny adjacent voids. Merging is per host element and per MEP kind, for
    openings within a configurable edge-to-edge **gap**, with a **max-size cap**
    so a cluster never balloons into an oversized opening. Merged rows are
    flagged in the preview and can be **un-merged** back to individual openings
    before placing. Auto re-run safe (existing-void skip happens after merging).
  - **Preview grouping + skip report**: the preview grid now **groups by
    category pair** (e.g. `Walls ↔ Pipe`) with a per-group master check/uncheck.
    After placement a **two-bucket skip report** lists openings you left
    unchecked and openings the tool could not place/cut, the latter with the
    clashing **element IDs and the reason** so you can resolve them by hand.
### Changed
- Clash Openings **clearance UI** reworked to a single **Default clearance**
  plus a collapsible **Advanced** panel holding the round OD bands and optional
  per-category rectangular overrides. The opaque "Rect duct / Other" pair is
  gone; "Other" is now an explicit **Cable tray** override, and rectangular
  overrides are blank by default (blank = use the Default). All new fields
  persist via the pyRevit config store.
- Existing-void de-duplication on re-run now runs **after** merging, so a merged
  opening is matched against the merged void placed on a previous run.
### Fixed
- **Button labels are now vertically centred on every button, in every tool.**
  The shared `BrandPrimaryButton` / `BrandSecondaryButton` / `BrandGoldButton`
  styles set vertical `Padding`, which fought a button's fixed `Height` and
  pushed the label off-centre. The styles now use horizontal padding only, with
  `MinHeight` + `VerticalContentAlignment=Center` handling vertical sizing and
  centring (`lib/OAStyles.xaml`).

---

## [1.2.0] - 2026-06-01
### Added
- **Clash Openings v2.1** — single-family rework + workflow features:
  - **Single `Bainona_Opening_Void` family** with a full shared-parameter
    contract (size + metadata + lintel). Ships with
    `Bainona_Openings_SharedParameters.txt` and a rewritten `FAMILY_SPEC.md`
    authoring walkthrough; the family auto-loads on launch.
  - **Tiered round clearance**: per-side clearance for round MEP is looked up by
    outer-diameter band (≤50 / 51–110 / 111–200 / 201–315 / >315 mm), each band
    configurable in the dialog. Rectangular duct/cable tray keep a flat clearance.
  - **Insulation handling**: pipe/duct insulation is added to the outer
    dimension (2× thickness) so openings clear insulated runs; internal duct
    lining is intentionally not added.
  - **Opening Mark numbering**: each void gets `{prefix}{NNN}` (3-digit), with
    a configurable prefix + start number that continues past existing marks on
    a re-run. `Opening Status = Pending` and Host/MEP/Linked metadata are stamped.
  - **Lintel flag (walls)**: wall openings at or above a threshold are flagged
    `Has Lintel = Yes` with `Lintel Width = opening + 300 mm` and a set
    `Lintel Height` (flag-and-size only — no beam modelled).
  - **Schedule** `Bainona - Clash Openings`: now lists all metadata fields,
    filtered to our openings (Opening Status not empty) and sorted by Host Name
    then Opening Mark; re-running updates it in place.
  - Settings now **persist** between runs via the pyRevit config store.
- `oa_utils.get_or_create_schedule` gained optional `filters` and `sort_fields`.

### Changed
- Clash Openings UI consolidated to a **single** void-family picker (the round
  family split is gone; round MEP is sized as a square box for v1) and rebuilt
  on the Corporate Light theme.
- Clash Openings now uses the shared `bainona.params.set_param` instead of a
  local copy.
- The bundled void family is now **force-reloaded from `families/` on every
  launch** (overwriting the in-project copy), so a re-authored `.rfa` takes
  effect on the next run with no manual Load Family. The family's placement type
  is logged on launch.

### Fixed
- Void size parameters are verified **after** `doc.Regenerate()`, not immediately
  after `Parameter.Set()`. Geometry-driving params return `Set()->True` but keep
  reporting the old value via `AsDouble()` until a regen, which previously made
  the tool wrongly delete every correctly-sized void as "did not stick".
- **Voids are now placed axis-aligned and never rotated.** Earlier versions
  tilted the void to follow sloped/vertical runs, but Revit refuses to tilt a
  family instance (*"Can't rotate element into this position"*) — and for this
  family rejected even in-plane rotation — so the whole batch was auto-deleted
  at commit. Each void is now sized to the **global bounding box** of the run's
  path through the host, which fully encloses horizontal, sloped and vertical
  runs with no `RotateElement` call. The family no longer needs to be Work
  Plane-Based.
- Fixed invalid XML comments (`<!-- ---- … ---- -->`) that stopped
  `ClashOpeningsUI.xaml` from loading ("An XML comment cannot contain '--'").

---

## [1.1.0] - 2026-05-31
### Added
- **Clash Openings v2.0** — major upgrade:
  - Pre-run **clash preview grid**: detection now runs first and lists every
    clash (MEP type, host element, opening size, depth, level) in a checkbox
    DataGrid so you choose which voids to place before any model change.
  - **Broader MEP coverage**: cable trays, conduits, and flex duct/pipe are now
    detected alongside ducts and pipes.
  - **Round void option**: an optional round void family is used for round MEP
    (pipes, conduits, round ducts); a single diameter parameter is set instead
    of width/height. Falls back to a square void when no round family is picked.
  - **Report schedule**: a re-usable "OA Clash Openings" schedule is created/
    refreshed after placement, listing every tagged void with family/type,
    level, size params, and count.
  - Third clearance field for "other" MEP (cable tray / conduit / flex) and an
    editable diameter parameter-name field.
  - **Auto-loaded void families**: bundled "BEC Opening Rect" / "BEC Opening
    Round" families load automatically (from the button's `families/` folder)
    and are pre-selected, so users no longer have to pre-load a void family.
    Falls back to manual family selection if the `.rfa` files are absent.
    See `families/FAMILY_SPEC.md` for the one-time authoring spec.
- `oa_utils.nearest_level(doc, z, levels=None)` — nearest level by Z elevation.
- `oa_utils.get_or_create_schedule(doc, name, category_bic, field_names)` —
  idempotent schedule creator with optional column list.
### Changed
- Clash Openings void size parameter contract is now `dx` / `dz` / `dy` (and
  `d` for round) consistently across the docstring, config, and UI.
### Fixed
- Clash Openings performance: each structural element's bounding box and solids
  are now extracted **once** into a cache instead of being recomputed for every
  MEP run tested against it.

---

## [1.0.0] - 2026-05-25
### Added
- `OABaseWindow` base class (`lib/bainona/wpf.py`) — all WPF windows now inherit
  shared chrome (drag, minimize, maximize, close), OAStyles injection, `_confirm`,
  `_alert`, and `_get_column` helpers
- `lib/bainona/errors.py` — centralised error logging to `%APPDATA%\Bainona-EG\errors.log`,
  `run_tool` crash wrapper, `report_error` step reporter, `safe_transaction` helper
- Help panel: **Report Bug** (GitHub Issues link + log snippet), **About** (version info)
- Dev panel: **View Logs** (opens log folder in Explorer)
- `VERSION.md` and `CHANGELOG.md` at extension root
- Views From Levels tool
- View Manager tool (v1.2)
- Link Manager tool (v1.1)
- Sync Link Coords tool
- Place Link All Coords tool
- Clash Openings tool
- Batch SP Import tool
- Family Reloader tool
- Ramp Builder tool
