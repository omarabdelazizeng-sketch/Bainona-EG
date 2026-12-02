# TEST_CASES — Sync Link Coords

> Tool version under test: **1.3.1.0** (`script.py` and `bundle.yaml`). Older `vN.N` labels below are kept for history.

## Automatic site snapshot around Publish Shared Sites (`pending test`)

> `lib/bainona/site_snapshots.py` is new, so verify after a **full Revit restart**, not a
> pyRevit Reload. UNVERIFIED in Revit. Use a MEP file whose shared sites you can afford to
> have rewritten (a copy), since a real publish cannot be undone.

### Happy path
- [ ] Sync a top-level source, answer **Yes** to Publish: the output panel prints
      `Baseline saved (N site row(s))` with a `.csv` path **before** `Publishing ...`
- [ ] The file exists in `%APPDATA%\Bainona\site_snapshots`, is named
      `<timestamp>_<mep name>_before-publish.csv`, is **read-only** in Explorer, and
      holds one row per shared site in the MEP file (not just the published ones)
- [ ] After `Published N of M` a `Before / after comparison` section appears with an
      `after-publish` CSV beside the first one
- [ ] Each site that really moved shows `CHANGED`, flag `expected`, and cells like
      `old -> new  (+delta)`; the closing line reads `Every change is one of the sites
      this run published`
- [ ] The final dialog says every change is a site this run published and names the
      snapshot folder
- [ ] A site that already matched the AR placement is `unchanged` (it is counted, not listed)
- [ ] Sites in the MEP file that were not published are unchanged

### Safety refusals
- [ ] Make the snapshot folder unwritable (e.g. set `APPDATA` to a read-only location, or
      put a **file** named `Bainona` where the folder should be): after Yes the output
      shows `[STOP] Nothing was published`, **no** `PublishCoordinates` call is made, the
      MEP file's sites are unchanged (check with Link Manager > Site Audit), placements
      are still committed, and the final dialog shows the `[STOP]` line
- [ ] Answer **No** to the Publish prompt: no snapshot file is created at all
- [ ] Nested source: no snapshot, no publish, same message as before
- [ ] Every placement mirrored: `Nothing to publish`, no snapshot

### Flagging
- [ ] If publishing one site also changes another site in the file (or a site appears or
      disappears), that row is flagged `UNEXPECTED`, the output ends with
      `[WARN] N UNEXPECTED change(s)` and the dialog carries a `[WARN]` line
- [ ] Publishing succeeds but nothing differs: the `[NOTE] ... no site differs` line
      appears instead of a silent pass

### Robustness
- [ ] Run twice within the same second: the second snapshot gets a `_2` suffix and does
      not overwrite the first
- [ ] A MEP link name with spaces, slashes or non-ASCII characters yields a valid filename
- [ ] A site name containing a comma or a double quote survives the CSV round trip
      (open the snapshot in Link Manager > Site Audit > Compare and it loads)
- [ ] Open a snapshot in Excel, change nothing, close: it is not modified
- [ ] The comparison failing (e.g. the link unloaded mid-run) prints a warning and does
      not hide the publish result

## v2.9 — a nested link is listed once when its parent link is placed twice

> Window code only (`slc_window.py`) — a pyRevit **Reload** is enough. UNVERIFIED in
> Revit. Test model: the federated model where the tower file is linked twice (parents on
> the TWR-A and TWR-B sites). `PROJ-A`, `TWR-A` and `TWR-B` are placeholders for a client
> model that is not in this repository; ask Omar for the real file and site names. v2.8 listed `PROJ-A-4BR-XXX-MOD-ID-000002.rvt` with
> 6 placements: 3 through the TWR-A tower, 3 through the TWR-B tower, all with the same
> Shared Site names.

- [ ] Tick **Show nested links**: the `4BR-ID-000002` entry reads
      `(nested, 3 placements, 3 duplicates)`, not `6 placements`
- [ ] Select it: 3 rows (25th / 26th / 27th Floor), all ticked; the status line says
      `3 duplicate(s) hidden`
- [ ] The 3 rows kept are the ones that sit on the apartment file's saved sites (the TWR-A
      tower's), not the TWR-B copy's; hover the status line to read the explanation
- [ ] Right-click the grid > **Show duplicate placements** (ticked): 6 rows; the 3 extra
      read `<site>  [duplicate]` and are **unticked**; status says `3 duplicate(s) shown, unticked`
- [ ] With duplicates shown, untick one kept row, then untick the menu item: that row is
      still unticked (ticks survive the toggle)
- [ ] **Sync Coordinates** with the default view creates/moves the MEP link at 3 positions only
- [ ] A top-level source: the menu item is greyed out and nothing changes
- [ ] A nested file whose parent is linked once: no `duplicate` text, nothing hidden
- [ ] Per-file counts of v2.7 that have no copies are unchanged (`1BR-ID-000001` = 42, ...);
      a file carried by a copied tower now shows its distinct count plus its duplicates
- [ ] Distinct + duplicate counts still add up to the 549 nested instances in the host
- [ ] A placement whose parent could not be identified is never called a duplicate

## v2.8 — right-click column show/hide menu

> Window code only (`slc_window.py` + XAML) — a pyRevit **Reload** is enough.
> UNVERIFIED in Revit. The choice is stored in
> `%APPDATA%\Bainona\sync_link_coords_columns.json`.

- [ ] First open (delete the json first): the grid shows Sync · Shared Site · X · Y · Z ·
      Angle · Elev · Element ID; **Instance Identifier, E/W, N/S are hidden**
- [ ] Right-click a column header, a row, and the blank space under the rows: the same
      menu opens each time
- [ ] The menu lists every column with a tick on the visible ones; unticking one hides
      it at once and the menu stays open so several can be toggled in one go
- [ ] Ticking Instance Identifier shows it again and it fills the free width
- [ ] **Sync** is not in the menu (the column carrying the checkbox cannot be hidden)
- [ ] Top-level source: Via (parent link) and Parent Site are greyed out in the menu
- [ ] Nested source: Via and Parent Site become tickable; both are visible by default
- [ ] Hide Parent Site with a nested source, switch to a top-level source and back: it
      stays hidden (the choice is not lost on switching)
- [ ] **Show all columns** shows every column that applies to the current source
- [ ] **Reset to default** hides Instance Identifier, E/W, N/S again and shows the rest
- [ ] Close and reopen the window: the same columns are hidden
- [ ] Delete or corrupt the json: the window still opens, with the default columns
- [ ] Sorting, the Sync checkbox and the Sync Coordinates button behave as in v2.7
- [ ] Window is not clipped at the default size with the default columns

## v2.7 — nested links read from the host's own instances

> `lib/bainona/links.py` changed (nested scan rewritten) — **full Revit restart**
> required. UNVERIFIED in Revit. Test model: the federated model with 549 nested link
> instances (12 top-level). v2.6 listed the same file twice with 189/42, 100/450,
> 225/50, 243/54 placements, and `ST-000004` resolved only 10 of 32 rows.

- [ ] Tick **Show nested links**: the Arch dropdown lists each nested file **once**
- [ ] Counts equal the real per-type counts: `1BR-ID-000001` = 42, `1BR-ID-000002` = 100,
      `1BR-ID-000003` = 50, `2BR-ID-000001` = 54, `4BR-ID-000002` = 6, `ST-000004` = 1
- [ ] All counts together add up to 549 (the number of nested instances in the host)
- [ ] The status line / caption does not report an absurd note count (v2.6 showed 121)
- [ ] `ST-000004`: its single row names its Shared Site (v2.6 left 22 of 32 `<Not Shared>`)
- [ ] `4BR-ID-000002`: every row still names its site (v2.6 matched 33 of 33)
- [ ] Rows that sit on no saved site stay `<Not Shared>`; the rest all show a site name
- [ ] Via names the parent link of each row; rows under the same tower group together
      when sorted by Parent Site
- [ ] E/W · N/S · Elev, X · Y · Z and Angle are the same as v2.6 for rows that existed
      there (the position is the host instance's own total transform)
- [ ] Output panel, first nested sync: `Position check, first row` prints the position
      used (plus the parent and own transforms when the parent was identified)
- [ ] Hover the status line with a nested file selected: `561 link instance(s) in this
      model: 12 top-level, 549 nested` and `nested placements: 549 matched to a parent
      instance, 0 ambiguous, 0 unmatched`
- [ ] Reload-only (no restart): status says to restart Revit fully
- [ ] Sync is unchanged: counts, verification, no publish prompt for a nested source
- [ ] Top-level source and the checkbox OFF behave exactly as in v2.6

## v2.6 — coordinates read from the links themselves

> `lib/bainona/links.py` changed (`NestedPlacement.hops`) — **full Revit restart**
> required. UNVERIFIED in Revit. Test model: the federated model whose nested
> `PROJ-A-4BR-XXX-MOD-ID-000002.rvt` showed 24 of 33 rows as `<Not Shared>` in v2.5.

- [ ] Grid columns read: Sync · Via · Parent Site · Shared Site · Instance Identifier ·
      X · Y · Z · Angle · E/W · N/S · Elev · Element ID; Via and Parent Site only for a
      nested source
- [ ] Nested ID-000002: every row now shows a Shared Site (`TWR-A - Floor 25/26/27
      Floor- A`), none left `<Not Shared>`; the status line count matches
- [ ] Parent Site shows the site the parent link sits on (`TWR-A`, `TWR-B`, ...); rows under
      the same tower group together when the column is sorted
- [ ] E/W · N/S · Elev of a row on the TWR-A tower equal that site's saved coordinates in
      the status hover (780655.419 · 8900544.799 · 348.425 / 360.236 / 372.047)
- [ ] Rows on the TWR-B tower differ from those by (+209.25, −221.19, 0)
- [ ] Hover lists each saved site with its shared E/W, N/S, Elev and its X / Y / Z / Angle
- [ ] Top-level source: E/W · N/S · Elev appear too; Via and Parent Site stay hidden;
      Shared Site behaves as in v2.5
- [ ] Reload-only (no restart): status says to restart Revit and rows fall back to v2.5
- [ ] Window is not clipped at the default size
- [ ] Sync is unchanged: counts, verification and the publish prompt behave as in v2.5

## v2.5 — Shared Site inferred from the placement

> Window code only (`slc_window.py`) — a pyRevit **Reload** is enough. UNVERIFIED
> in Revit: written without a live model (the Revit MCP was not connected).

- [ ] Status line reads `Found N ... , M on a saved site` and M matches the count of
      rows whose Shared Site is not `<Not Shared>`
- [ ] Hover the status line: the file's saved sites are listed first, each with
      X / Y / Z / Angle in the same units as the grid
- [ ] A row whose X / Y / Z / Angle equals a listed site's shows that site's name
- [ ] Place the AR link with **Link to All Sites** (instances read `<Not Shared>` in
      Properties) → every one of those rows now shows its site name
- [ ] A top-level AR instance placed through the UI by shared coordinates still shows
      the site name from its ` : location <Site>` suffix (unchanged)
- [ ] A placement that sits on no saved site stays `<Not Shared>`; a mirrored one too
- [ ] Nested source: rows show a site name when the composed placement equals a saved
      site of the nested AR file; if none do, M is 0 and the hover still lists the sites
- [ ] If the AR file's sites cannot be read, the hover says why and nothing else changes
- [ ] Sync is unchanged: counts, verification and the publish prompt behave as in v2.4

## v2.4 — Z column and Shared Site column

> Window code only (`slc_window.py` + XAML) — a pyRevit **Reload** is enough.

- [ ] Grid columns read: Sync · Shared Site · Instance Identifier · X (ft) · Y (ft) · Z (ft) · Angle · Element ID
- [ ] Top-level AR source placed through the UI by shared coordinates: **Shared Site**
      shows the saved site name (e.g. `New Site`) and matches the `location <Site>`
      suffix in Instance Identifier
- [ ] **Z (ft)** matches the Z printed in the output panel (`[+] ... Z=`) after a sync
- [ ] A placement at a non-zero elevation shows a non-zero Z; one on the origin shows 0.000
- [ ] An instance not associated with a site shows `<Not Shared>` in Shared Site
- [ ] Nested source: Via column still appears (now between Sync and Shared Site) and
      Shared Site / Z are filled for each row
- [ ] Window is not clipped at the default size, Via column visible or not

## v2.3 (fix) — nested links must actually appear

> `lib/bainona/links.py` changed again — **full Revit restart** required.
> The first v2.3 build listed nothing on a real model. Re-run the whole v2.3
> section below, plus:

- [ ] Ticking **Show nested links** adds `N found` to the checkbox caption
- [ ] With a project that nests ~30 AR/ID links: the Arch dropdown lists them
      (open the dropdown — the list changes even when a source is already selected)
- [ ] A nested file whose document cannot be opened is still listed; selecting it
      shows rows, and the status explains the links inside it were not read
- [ ] If the first tick finds **zero**, a popup shows what was read per project
      (link instances seen / documents opened / by path / not open / overlay) —
      screenshot it if it happens, it names the failure point
- [ ] Unticking restores the original checkbox caption
- [ ] Link to All Sites still places correctly (`link_doc_for_type` path fallback
      now uses `ConvertModelPathToUserVisiblePath`)

## v2.3 — nested link sources (optional checkbox)

> `lib/bainona/links.py` changed (`collect_nested_placements`), so verify after a
> **full Revit restart**, not a pyRevit Reload.
>
> Test model: a federated model that links a project (`Tower-A.rvt`) with the
> `-AR` link attached INSIDE it, plus the MEP/EL link linked directly in the
> federated model.

### Regression — checkbox OFF (default)
- [ ] Window opens with **Show nested links** unticked
- [ ] Arch combo lists only top-level links, exactly as v2.2
- [ ] **Via** column is hidden; X / Y / Angle columns show values for a top-level source
- [ ] A normal top-level sync behaves as in v2.2 (counts, verification, publish prompt)

### Checkbox ON — listing
- [ ] Ticking it shows a short wait cursor on the first tick only, then the nested
      `-AR` entries appear in the Arch combo as `NAME  (nested, N placements)`
- [ ] The **MEP combo is unchanged** (top-level links only)
- [ ] Unticking restores the top-level-only list; a still-valid selection is kept
- [ ] With nothing selected, the status line reports the nested placement / file count
- [ ] A nested `-AR` file nested in two different projects appears **once**, with
      both projects' placements merged

### Rows and positions
- [ ] Selecting a nested source shows the **Via (parent link)** column
- [ ] Parent project placed 3 times, AR placed 10 times in it → **30 rows**, each
      labelled with the parent placement it came through
- [ ] Two levels of nesting (project → project → AR) → rows appear, Via shows the chain
- [ ] **Ground truth for the composed transform** (the one thing the tool cannot
      check itself): for one row, compare X / Y / Angle with the same unit in the
      parent project, or temporarily link that `-AR` file top-level at the same
      site and compare. They must agree.
- [ ] First nested run prints the tool version, `script.py` path, and for the first
      row the parent / local / composed transforms in the output panel

### Sync from a nested source
- [ ] Sync completes; MEP copies overlay the nested AR in a plan view
- [ ] Every placement logged `verified`; log lines carry `via <parent>`
- [ ] Output prints the nested-source banner
- [ ] **No** "Publish Shared Sites?" prompt; output shows `[SKIP]` for step 7 with
      the reason; instances read `<Not Shared>`
- [ ] Summary dialog notes that the source was nested
- [ ] Mirrored nested placement → mirrored MEP copy, verified, `<Not Shared>`
- [ ] Cancel the progress bar mid-run → model unchanged, same as v2.0 cancel test

### Unreadable nested links
- [ ] Unload a nested link (or use an overlay) → it is **not listed**, the status
      line / tooltip names it, and the note count is shown
- [ ] While any note exists, **surplus MEP deletion is skipped** and the output
      says the list may be incomplete
- [ ] A parent link that is itself unloaded is noted, not a crash

### Limits
- [ ] The nested MEP link cannot be chosen as a target (not in the MEP combo)
- [ ] Unticking the box with a nested source selected clears the grid cleanly

## v2.0 baseline

> `lib/bainona/links.py` changed, so verify after a **full Revit restart**,
> not a pyRevit Reload.

### Non-destructiveness — the point of v2.0
- [ ] Run **Link Manager > Site Audit** on the MEP link, save `before.csv`
- [ ] Run a full sync
- [ ] Re-run Site Audit on the MEP link, save `after.csv`
- [ ] `before.csv` and `after.csv` are **identical**
- [ ] Revit never prompts to save the MEP file

### Mirrored placements
- [ ] Mirror one AR instance, run a sync → it is **skipped**, named in the
      output panel and in the summary dialog
- [ ] On that run, surplus deletion is **skipped** and no MEP instance is deleted
- [ ] All AR instances mirrored → run stops with a clear message, nothing changed
- [ ] No mirrored instances → surplus deletion behaves as before

### Window and selection
- [ ] Window opens with link dropdowns populated
- [ ] MEP link and Arch link dropdowns show all loaded links
- [ ] Cancel button → window closes, no changes made

### Cancellation / rollback
- [ ] Cancel the "Syncing link coordinates" progress bar mid-run →
      model is UNCHANGED (nothing moved, created, or deleted) and a
      "Cancelled. No changes were made." dialog appears
- [ ] After a mid-run cancel, no surplus MEP instances are deleted

### Sync — standard case
- [ ] MEP link has 1 instance, Arch has 10 → 9 new MEP instances created + 1 moved
- [ ] All placed instances are pinned after sync
- [ ] Output panel reports Created / Moved / Deleted / Mirrored-skipped counts
- [ ] Summary TaskDialog shows correct counts
- [ ] Output logs each placement as "verified"

### Transform matching
- [ ] MEP instances moved to exact XY position of Arch instances
- [ ] Rotation applied correctly when Arch has rotated placements
- [ ] Sloped Arch placements (Z differs) — MEP follows Z correctly

### Verification guard
- [ ] Temporarily perturb a target transform in code → the run rolls back,
      names the offending site and its deltas, and changes nothing

### Edge cases
- [ ] Arch has 0 usable instances → clear message, nothing changed
- [ ] MEP already matches Arch (idempotent) → 0 Created, N Moved, 0 Deleted
- [ ] Arch instances with identical origins AND angles → tool warns and aborts
- [ ] Transaction failure (locked element) → rollback, error in output, no crash
- [ ] Non-workshared model — runs without worksharing errors
- [ ] Revit warnings appear in the output panel prefixed `[REVIT]`, not swallowed
- [ ] Properties shows `<Not Shared>` — expected, geometry still correct

## Empty selection (1.3.1.0)

- [ ] Window open, no AR row ticked, click Sync Coordinates → dialog "No usable AR placements were selected. Nothing was changed.", no MEP instance created, moved or deleted, no publish prompt

## Theme — Field Atlas Blue (pending test, 14.11.2026)

1. Open the tool with the theme in **Light** (default). Header shows the Bainona logo and the title "Sync Link Coords".
2. Check the buttons have chamfered corners and readable text; grid headers, rows, hover and selection are readable.
3. Open the Theme button on the Dev panel, switch to **Dark**, reopen the tool.
4. Repeat steps 1-2 in Dark: no white boxes, dropdowns or scrollbars.
5. Open both link dropdowns and the right-click column menu; each opens and selecting an item works.
6. Run a normal sync (Sync Coordinates, then Cancel the publish prompt). Results and counts are the same as before the theme change.

## Safety wave 1 (pending test, 14.11.2026)

Use disposable host and linked files. These cases are not Revit verification.

### SLC-1 - rollback must stop publishing (already guarded by the shared commit check)

1. Select a top-level AR source and a different MEP target with matching saved site names; tick at least one non-mirrored AR placement.
2. In a scratch test harness, wrap the placement Transaction so Commit rolls back the underlying transaction and returns TransactionStatus.RolledBack without throwing; run main through Sync.
3. Expect a failed-sync report, unchanged host placements, no Publish Shared Sites prompt, and zero calls to PublishCoordinates. The old unchecked Commit path continued into publishing despite the rollback; the current shared commit helper must prevent this.
4. Repeat with a successful placement commit and that wrapper on the publish transaction only. Confirm publishing for the disposable target file. Expect a failed-publish report, no Published/Done success summary, and the before/after site comparison still attempted. Host rollback cannot undo a linked-file publish.

### SLC-2 - preserve site identity, nearest remaining origins, and handedness

1. Place AR instances at Site A then Site B. Create the MEP instances in the opposite order: Site B first, Site A second. Record each MEP ElementId and its current site.
2. Sync both sites and decline publishing. Expect each existing MEP ElementId to remain paired with its own site; the report names its ElementId, target site and matching reason. The old index pairing swapped their site identities.
3. Repeat with an unlabelled target first and Site B second, with the Site B MEP instance closest to the first target. Expect Site B to be reserved before any nearest-origin assignment can consume it.
4. Remove site associations from two MEP instances and place them near opposite targets from their creation order. Sync again; expect remaining instances to match by nearest origin, without reuse. Equal distances choose the lowest ElementId.
5. On an unassociated MEP instance set Comments to OA_LINK_SITE|Site A; place it nearer Site B. Sync A and B: the tagged instance is reserved for A. With an actual Site B suffix and a conflicting Site A tag, the actual suffix wins.
6. Keep only an unmirrored MEP instance and select a mirrored AR target. Sync and decline publishing: a new mirrored instance is created; the old opposite-hand instance is surplus and deleted only when the existing deletion gates permit. Repeat with allow_delete=False in the scratch harness: the old instance remains. The old index pairing reused and mirrored the existing instance instead.
7. Cancel mid-sync: all placements roll back and no publish prompt appears; surplus-deletion rules stay unchanged.

### SLC-3 - reject the same source and target link type

1. Pick the same top-level link in both the MEP and Arch dropdowns, tick a row, and click Sync Coordinates.
2. Expect a message in the window saying the link types must differ; the window stays open, result_params stays unset, and no transaction starts. Previously the tool closed the window and could move/delete its own source instances.
3. Choose a different Arch link and confirm that Sync can proceed normally.
