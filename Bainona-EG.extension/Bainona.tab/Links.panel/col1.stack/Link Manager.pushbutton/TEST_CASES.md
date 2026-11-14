# TEST_CASES — Link Manager

Tool version under test: 1.3.0.0

## v1.4 baseline

### Window launch
- [ ] Window opens, grid populated with all loaded Revit links
- [ ] Status column reflects each link's actual state (Loaded / Unloaded / etc.)
- [ ] Path Status column correct (OK / Missing / Unknown)
- [ ] Instance count matches number of instances in model
- [ ] Level column shows host level or nearest level by Z
- [ ] Workset column visible and correct (workshared model)
- [ ] Workset column hidden (non-workshared model)
- [ ] Attachment column shows Attach / Overlay
- [ ] Pinned column shows Y / N / Multiple / —
- [ ] Size + Modified columns populate for on-disk links; show — for cloud/missing

### Audit columns / logging (v1.3)
- [ ] Per-link output messages show the real link name (never "id 12345")
      even for links whose .Name property is awkward

### Reload
- [ ] Reload selected — reloads only checked links
- [ ] Reload All — reloads all links regardless of selection
- [ ] Previously unloaded link — reloads correctly
- [ ] Link with broken path — shows error in output panel, does not crash

### Unload
- [ ] Unload selected — link unloads, status changes to Unloaded
- [ ] Attempting to unload an already-unloaded link — graceful skip

### Remove
- [ ] Remove shows confirmation dialog before deleting
- [ ] Cancelling confirmation — nothing deleted
- [ ] Confirmed remove — link removed from model and grid
- [ ] Removing a link with multiple instances — all instances removed

### Set Workset
- [ ] Workset picker lists all user worksets
- [ ] Assign workset — link type moves to selected workset
- [ ] Assign to current workset (no-op) — no crash

### Apply Worksets (v1.4)
- [ ] Workset cell is a dropdown listing every user workset (workshared model)
- [ ] Change one row's Workset → Apply Worksets moves that link's instances only
- [ ] Change several rows to DIFFERENT worksets → all applied in one click,
      one Undo reverts every one of them
- [ ] Rows left untouched are not written (check output log line count)
- [ ] No workset changed → "No workset changes detected" message, no transaction
- [ ] Set a row back to its original workset → treated as no change
- [ ] Row reading "Multiple" → picking a real workset unifies all its instances
- [ ] Link with 0 placed instances → logged as "No instances placed", no crash
- [ ] Non-workshared model → Workset dropdown has nothing to pick and the
      Apply Worksets button is hidden
- [ ] Search filter active → edits made on filtered-out rows still apply
- [ ] **PINNED link → workset actually changes, and the link is still pinned
      afterwards** (Revit refuses workset moves on pinned elements; the tool
      unpins, writes, re-pins inside the one transaction)
- [ ] Undo after applying → workset AND pin state both revert in one step
- [ ] Link owned by another user → reported as a failure naming the owner,
      never as a success
- [ ] Reported "Succeeded" count matches what Revit's Properties palette shows
      for every link (writes are re-read after commit, so a refused write can
      never be counted as OK)

### Apply Levels
- [ ] Change a link's Level in the grid → Apply Levels shows a confirm dialog
- [ ] Cancelling the confirm — nothing changed
- [ ] Confirmed — selected links' instances re-host to the chosen level
- [ ] No level changed → "No level changes detected" message, no transaction

### Pin All / Unpin All (v1.2)
- [ ] Pin All — every instance of ticked links becomes pinned; Pinned column → Y
- [ ] Unpin All — every instance unpinned; Pinned column → N
- [ ] No links ticked → "Tick at least one link first" message

### Bulk Repath (v1.2)
- [ ] Repath opens the sub-dialog seeded with the ticked links
- [ ] Preview shows New Path + Resolves (Yes/No/No match/Skipped cloud)
- [ ] Apply before Preview → blocked with a prompt
- [ ] Only rows whose new path resolves on disk are written (WillApply)
- [ ] Cloud / BIM 360 / RSN links are skipped, never repathed
- [ ] Cancel — no paths changed
- [ ] ⚠ Verify LoadFrom write against a live model (flagged unverified in code)

### Export (v1.2)
- [ ] Export prints the full audit table to the output panel
- [ ] Save as .csv → opens cleanly in Excel (unicode/em dash intact)
- [ ] Save as .html → branded report, missing links flagged red
- [ ] Cancel the save dialog → summary still printed, no file written

### Site Audit (`pending test`)
Moved here from the old standalone Site Audit button (v1.0.0.0), plus the new
Compare mode. Needs a FULL Revit restart first (`lib/bainona/site_snapshots.py`).

**Entry point**
- [ ] The Links panel has NO separate Site Audit button any more
- [ ] The toolbar shows **Site Audit** between Unpin All and Export
- [ ] Clicking it closes the window, then asks "Audit sites" / "Compare with a
      saved table"; the output panel header reads "Shared Coordinate Site Audit"
- [ ] Closing the mode picker without choosing → "[SKIP] User cancelled", nothing else
- [ ] Works with no links ticked (it ignores the ticks)
- [ ] The output panel shows no ok/fail summary and no "Done" dialog afterwards
- [ ] Known limit: with 0 RVT links Link Manager stops before the window, so
      Site Audit is not reachable on such a model

**Audit sites — Targets**
- [ ] Picker lists "This model" first, then every loaded non-nested link
- [ ] Cancel → nothing printed, no changes
- [ ] Pick this model only → its own ProjectLocations are listed
- [ ] Pick one link → that link's sites are listed
- [ ] Pick several → all appear, grouped by the Document column

**Audit sites — Table**
- [ ] One row per ProjectLocation
- [ ] Columns: Document / Site Name / East-West / North-South / Elevation / Angle / Status
- [ ] Values shown to 6 decimal places
- [ ] A model with only "Project Internal" produces exactly one row
- [ ] Angle matches the angle shown by Link to All Sites for the same site

**Audit sites — CSV**
- [ ] Answering Yes offers a save dialog; the file is written
- [ ] Header row matches the printed columns
- [ ] Non-ASCII (Arabic) site names round-trip correctly — file is UTF-8
- [ ] Site names containing a comma or quote are quoted correctly
- [ ] Answering No → no file written, no error

**Compare with a saved table**
- [ ] The file dialog opens in `%APPDATA%\Bainona\site_snapshots`
- [ ] Cancel the file dialog → "[SKIP] User cancelled", nothing else
- [ ] Pick a CSV saved by Audit sites, nothing changed since → "no differences"
      style result, no rows flagged
- [ ] Pick a snapshot, edit one site's position (or angle) in Revit, compare →
      only that site is listed, as `<before> -> <after>  (+delta)`
- [ ] A site that exists now but not in the CSV → listed as Added
- [ ] A site that is in the CSV but gone now → listed as Removed
- [ ] A site that could not be read now → listed separately, NOT as Removed
- [ ] Sites whose rows are identical are not printed at all
- [ ] A document named in the CSV that is not open / loaded here → named in
      the output, not compared, never reported as "all sites removed"
- [ ] A CSV that names no open document → "[STOP]" with both lists and an alert
- [ ] Compare reads only the documents the CSV names; no second picker appears
- [ ] An unreachable linked document in the comparison → a warning, and no
      placeholder row that would read as a changed site
- [ ] Pick a file that is not a Site Audit table (wrong header) → clear error
      message in the output and in an alert, no traceback dialog
- [ ] Pick a CSV with a non-numeric value in an OK row → clear error, no crash
- [ ] A CSV edited in Excel (extra blank lines, BOM) still loads
- [ ] A snapshot written by Sync Link Coords opens and compares correctly

**Read-only guarantee**
- [ ] Run Audit and Compare on a model with links, then close Revit → **no** save
      prompt for any link
- [ ] Audit a link, run Link to All Sites, audit again → rows unchanged
- [ ] No Transaction is opened by lm_audit.py or site_snapshots.py (only CSV
      files are written, and only ones the user chose; snapshots are written by
      Sync Link Coords, never by Site Audit)

**Edge cases**
- [ ] Link loaded but document unreachable → row with status `Unreachable` (Audit)
- [ ] A ProjectLocation that throws on GetProjectPosition → row with the error
      in Status, other rows still printed
- [ ] Unloaded link → does not appear in the picker

### Edge cases
- [ ] Model with 0 RVT links — tool stops before the window with a "No RVT links" message, no crash
- [ ] Non-workshared model — Set Workset button hidden or disabled
- [ ] Link file on disconnected server — error logged, other links unaffected
- [ ] CAD / PDF links — currently out of scope (gracefully omitted from grid)

## Theme — Field Atlas Blue (pending test, 14.11.2026)

1. Open the tool in Light (default). Header shows the Bainona logo and the title. Buttons are chamfered.
   Expected: grid rows, hover and selection are readable.
2. Dev panel → Theme → Dark, then reopen the tool.
   Expected: same layout as Light. No white boxes, dropdowns or scrollbars.
3. In both themes, open every dropdown and pick a value.
   Expected: the list opens readable and the selected value sticks.
4. In both themes, run the main action: Reload the ticked links and check the output panel.
   Expected: it does exactly what it did before the theme change. The theme must not change behaviour.
