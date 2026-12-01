# TEST_CASES — Place Link All Coords

> Tool version under test: **1.2.1.0** (`script.py` and `bundle.yaml`). Older `vN.N` labels below are kept for history.

## 1.2.1.0 confirmation (27.11.2026, agent-runtime tests of the button code, owner accepted)
- [x] Site dialog: 10/10 copies (5 mirrored) named, pinned, verified; `output.update_progress` 0..10
- [x] Computed fallback, normal reference: 7/7 placed, 4 mirrored, all verified, `OA_LINK_SITE|` in Comments
- [x] Computed fallback, MIRRORED reference: formula still found (0.0000 ft), 7/7 placed, 3 mirrored, verified
- [ ] Still worth a glance on the next real run: the output-window bar fills, nothing left in Revit's title bar

## Progress bar (27.11.2026 -- logic confirmed in 1.2.1.0, see above)
- [ ] Site dialog run: the output window shows a progress bar that fills to N of N
- [ ] Nothing is left in Revit's title bar after the run (no "Placing link instances ... Cancelling...")

## Revit site dialog method + mirrored fallback (site dialog CONFIRMED 27.11.2026 -> 1.2.0.0)

First button run (Revit 2024.2): 94 copies of `1BR-XXX-MOD-ID-000002`, 47 mirrored, all
placed, named and verified. A run on a host WITHOUT shared coordinates stopped cleanly
("The host model and the link do not share the same coordinate system"), nothing placed.

Bundle files only (`plac_site_dialog.py`, `script.py`, `plac_window.py`, XAML): a pyRevit
**Reload** is enough. Work on COPIES of the link files (a local folder), never the server.

### Site dialog method (default)
- [ ] The first output line shows the tool running from the expected checkout
- [ ] Window shows "3. Placement Method" with **Revit site dialog (recommended)** selected
- [ ] Empty host: link the coordinate file Origin-to-Origin, Manage > Coordinates > Acquire from it
- [ ] Link an apartment copy once (any method), open the tool, pick it, tick 3 sites, Place
- [ ] The Location and Site dialog flashes once per site and closes by itself
- [ ] Each new copy shows its site under **Shared Site** in Properties (not `<Not Shared>`), and is pinned
- [ ] Output summary: N placed and verified, seconds per copy
- [ ] A site that is mirrored in the federated model comes out mirrored (output says "(mirrored)")
- [ ] Save the host: **no** "Location Position Changed" prompt (if it appears: Do not save, and report)
- [ ] Link Manager > Site Audit before/after on the apartment: no differences
- [ ] Re-run with the same sites ticked -> all SKIPPED, nothing duplicated
- [ ] Touch the dialog by hand while it flashes (or click Cancel) -> run rolls back, nothing placed, reason printed
- [ ] Revit in another language (if available) -> refuses with a message pointing to "Computed (fallback)"
- [ ] Large link (25-44 sites): completes; note the seconds per copy in the summary

### Computed (fallback)
- [ ] Choose **Computed (fallback)** -> runs the old flow (needs one copy linked by shared coordinates)
- [ ] Tick sites that are mirrored (B units) -> copies are placed MIRRORED and verified (before: the whole run failed)
- [ ] Copies read `<Not Shared>` and carry `OA_LINK_SITE|<site>` in Comments, as before

## 1.1.0.0 baseline (was v2.0)

> `lib/bainona/links.py` changed, so verify after a **full Revit restart**,
> not a pyRevit Reload — shared lib modules stay cached in `sys.modules` for
> the whole session.

### Non-destructiveness — the point of v2.0
- [ ] In a host model that links the apartment file, run **Link Manager > Site Audit
      > Audit sites**, tick the apartment link, save `before.csv`
      (Link Manager needs at least one RVT link, so audit the apartment as a link)
- [ ] Run Link to All Sites over every site
- [ ] Run **Link Manager > Site Audit > Compare with a saved table**, pick `before.csv`
- [ ] Compare reports **no differences** (or audit again, save `after.csv`, and the
      two CSVs are **identical**)
- [ ] Revit never prompts to save the linked file during or after the run
- [ ] `grep -rn "PublishCoordinates" Bainona-EG.extension/` returns comments
      and changelog text only — no call site

### Rotation correctness — the bug that caused the corruption
- [ ] Host with Project North ≠ True North, link with sites at 0°/90°/180°/270°
- [ ] Every placement lands on the existing manually placed instance
- [ ] Grid **Angle** column matches each site's real angle (not its negative)
- [ ] Same test with Project North = True North still correct

### Window and selection
- [ ] Window opens, link dropdown lists all loaded links
- [ ] Sites grid populates from the linked file's ProjectLocations
- [ ] Grid shows Name / X / Y / Z / **Angle**
- [ ] Info bar says the numbers are Revit's stored site values and the linked file is only read
- [ ] All sites checked by default
- [ ] Cancel button → no instances created

### Cancellation / rollback
- [ ] Cancel the "Placing link instances" progress bar mid-run →
      NO instances are placed (transaction rolled back) and a
      "Cancelled. Nothing was placed." dialog appears

### Placement
- [ ] "Place at All Sites" creates one instance per checked site
- [ ] Each instance placed at the correct XY position and angle
- [ ] Each instance pinned after placement
- [ ] Output logs each placement as "verified"
- [ ] Properties shows `<Not Shared>` — expected, geometry still correct

### Verification guard
- [ ] Temporarily perturb a target transform in code → the run rolls back,
      names the offending site and its deltas, and places nothing

### Site selection
- [ ] Uncheck some sites → only checked sites get instances
- [ ] Uncheck all → alert shown, nothing placed

### Edge cases
- [ ] Link has only 1 ProjectLocation (default "Project Internal") and the required UI reference sits on it → "Nothing to place" (the reference site is always skipped)
- [ ] Link is unloaded → clear message, not a crash
- [ ] Linked document not reachable → clear message, nothing placed
- [ ] Two links named `APT-A` and `APT-A10` both loaded → each resolves its own
      document (the old title-substring lookup got this wrong)
- [ ] Transaction failure (permissions) → rollback, error in output panel
- [ ] All ticked sites unreadable → "Nothing to place -- none of the selected sites could be read: ..." (not "already placed")
- [ ] No UI-placed reference instance of the link → tool refuses with "No reference placement", nothing placed
- [ ] Re-run after a successful run → every site is SKIPPED (Comments tag `OA_LINK_SITE|<site>` detected), no duplicates
- [ ] Final dialog advice says "Move instance to <site>" and warns never to use "Record current position as"
- [ ] Existing instances already present → they are preserved (not modified)
- [ ] Revit warnings appear in the output panel prefixed `[REVIT]`, not swallowed

## Theme — Field Atlas Blue (pending test, 14.11.2026)

1. Open the tool with the theme in **Light** (default). Header shows the Bainona logo and the title "Link to All Sites".
2. Check the buttons have chamfered corners and readable text; the sites grid rows, hover and selection are readable.
3. Open the Theme button on the Dev panel, switch to **Dark**, reopen the tool.
4. Repeat steps 1-2 in Dark: no white boxes, dropdowns or scrollbars.
5. Open the link dropdown and select a link; the sites grid refreshes.
6. Click Cancel and Place at All Sites (on a scratch model). Cancel places nothing; Place works as before.
