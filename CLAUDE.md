# Bainona-EG Extension — CLAUDE.md

Project owner: Omar Abdelaziz (omarabdelazizeng@gmail.com)
Last updated: 2026-10-26

This file is read automatically by Claude Code at the start of every session.
It captures architecture, patterns, rules, and project state so work can
continue from any machine without re-explaining context.

---

## What This Project Is

A **PyRevit extension** for Autodesk Revit, written in IronPython 2.7.
Adds a custom "Bainona" ribbon tab to Revit with tools for BIM workflow automation.
Language stack: IronPython 2.7 · WPF (XAML) · Revit API (C# .NET, consumed from Python).

---

## Repo Layout

```
Bainona-EG.extension/
├── Bainona.tab/                     ← one ribbon tab
│   ├── Coordination.panel/   (bundle.yaml layout: col1)
│   │   └── col1.stack/       (full: max 3)
│   │       ├── Builder Work Manager.pushbutton/     ✅ DONE v1.2.0.0
│   │       ├── Relinquish All Mine.pushbutton/      🧪 1.0.0.0 pending test (zero-doc batch relinquish of central models)
│   │       └── Workset Rules.pushbutton/            🧪 1.0.0.0 pending test (assign elements to worksets by ordered rules)
│   ├── Dev.panel/
│   │   └── Column1.stack/            (full: a stack holds max 3; order set by its bundle.yaml layout)
│   │       ├── About Bainona.pushbutton/  ✅ DONE v1.0.0.0
│   │       ├── Theme.pushbutton/          🧪 1.0.0.0 pending test  (Light / Dark / Auto for every tool window)
│   │       └── Panels.pushbutton/         🧪 1.0.0.0 pending test  (Ribbon Panels visibility + groups)
│   ├── Electrical.panel/
│   │   └── Panel Load Bridge.pushbutton/    ✅ DONE v1.4.0.0  (host stand-in DPs; load carried by geometry-free carrier families; source diversity carried in their power factor)
│   ├── Families.panel/
│   │   └── Family Reloader.pushbutton/    ✅ DONE v1.0.1.0
│   ├── Help.panel/
│   │   └── col1.stack/
│   │       ├── Report Bug.pushbutton/     ✅ DONE v1.0.0.0
│   │       └── View Logs.pushbutton/      ✅ DONE v1.0.0.0
│   ├── Links.panel/          (bundle.yaml layout: col1)
│   │   └── col1.stack/       (a .stack holds max 3 buttons -- this one is full)
│   │       ├── Link Manager.pushbutton/         ✅ DONE v1.3.0.0  (Site Audit lives inside it: toolbar button + lm_audit.py)
│   │       ├── Sync Link Coords.pushbutton/      ✅ DONE v1.3.1.0
│   │       └── Place Link All Coords.pushbutton/ ✅ DONE v1.2.1.0
│   ├── model.panel/
│   │   └── col1.stack/
│   │       ├── RampBuilder.pushbutton/    ✅ DONE v1.2.2.0
│   │       └── Tread Numbers.pushbutton/  ✅ DONE v1.3.3.0  (native text + detail-line circle stair tread numbering; plan + section)
│   ├── Structure.panel/
│   │   └── Water-Proofing.pushbutton/     🧪 1.0.0.0 pending test  (foundation slab top + sides area → "Water-Proofing" param)
│   ├── Parameters.panel/     (bundle.yaml layout: col1, col2)
│   │   ├── col1.stack/       (full: max 3)
│   │   │   ├── Batch SP Import.pushbutton/    ✅ DONE v1.0.0.0  (v2.0 = pending test; SP File Editor inside)
│   │   │   ├── Data Link.pushbutton/          🧪 1.0.0.0 pending test  (Elements · Rooms & Spaces · Schedules · Find & Replace; Excel round trip; linked rows read-only)
│   │   │   └── Project Parameters.pushbutton/ 🧪 1.0.0.0 pending test
│   │   └── col2.stack/
│   │       ├── Parameter Link.pushbutton/     🧪 1.0.0.0 pending test
│   │       └── Parameter Extractor.pushbutton/ 🧪 1.0.0.0 pending test
│   ├── Select.panel/         (bundle.yaml layout: col1)
│   │   └── col1.stack/
│   │       ├── Smart Filter.pushbutton/       🧪 1.0.0.0 pending test
│   │       └── 3D Ruler.pushbutton/           🧪 1.0.0.0 pending test
│   ├── Sheets.panel/         (bundle.yaml layout: Sheet Studio Next, col1)
│   │   ├── Sheet Studio Next.pushbutton/  ✅ DONE v1.5.0.0  (ribbon title "Sheet Studio": the REBUILD, page by page; modeless + ExternalEvent; steps 1-3 = Sheets page, editing, toolbar)
│   │   └── col1.stack/   (full: Sheet Studio (old) + Sheet Layout + Excel Table; a one-item stack renders nothing)
│   │       ├── Sheet Studio.pushbutton/    ✅ DONE v1.4.1.0  (ribbon title "Sheet Studio (old)" since 1.54.0; frozen until every page is rebuilt)
│   │       ├── Sheet Layout.pulldown/          ✅ DONE  (Align Grids v1.0.0.0 · Position Crop v1.0.0.0 · Match Title v1.0.0.0 · Align Viewports 1.0.0.0 pending test)
│   │       └── Excel Table.pushbutton/     🧪 1.0.0.0 pending test
│   ├── Template.panel/
│   │   └── col1.stack/  (Renamer + Legends pulldowns, plus a plain pushbutton)
│   │       ├── Renamer.pulldown/                ✅ DONE
│   │       │   └── 16 per-category pushbuttons (one per category, ordered +
│   │       │       grouped via `layout:` in the pulldown bundle.yaml):
│   │       │       SharedParams · ProjectParams | LinePatterns · FillPatterns ·
│   │       │       Materials · ObjectStyles · AnnotationStyles | Views · Sheets ·
│   │       │       ViewTemplates · ViewFilters | Families · FamilyTypes ·
│   │       │       RoomNames · Worksets | LevelElevation
│   │       ├── Legends.pulldown/                ✅ DONE
│   │       │   └── Annotation Legend · Model Type Legend · Symbol & Detail Catalog (each v1.0.0.0)
│   │       └── Standards Manager.pushbutton/    ✅ DONE v1.2.0.0
│   │           (batch-push office standards -- Line Weights, Line Patterns,
│   │            Object Styles, View Templates, Filters, Materials, and more --
│   │            via Transfer Project Standards; multi-select checklist +
│   │            modeless window + ExternalEvent + PostCommand. Plain
│   │            pushbutton, not a pulldown -- it only ever houses this one
│   │            tool, so no pulldown wrapper. Files: `script.py` ·
│   │            `lw_window.py` · `lw_handler.py` · `lw_automation.py` ·
│   │            `standards_catalog.py`)
│   └── Views.panel/
│       └── Column2.stack/
│           ├── View Manager.pushbutton/       ✅ DONE v1.1.1.0
│           └── Views From Levels.pushbutton/  ✅ DONE v1.0.2.0
└── lib/
    ├── oa_utils.py       ← shared utility library (read before writing new helpers)
    ├── OAStyles.xaml     ← shared WPF styles (Field Atlas Blue theme)
    ├── themes/           ← OAColors.Light.xaml / OAColors.Dark.xaml (colour tokens)
    ├── fonts/            ← bundled OFL fonts (Oxanium, IBM Plex Sans, JetBrains Mono)
    └── assets/           ← header logos (blue / white)

docs/
├── plugin-ideas.html     ← interactive backlog (20 ideas, tracks Done/WIP/Todo)
└── new-tool-checklist.md ← step-by-step guide for adding a new tool
```

PyRevit discovers tools by folder-name suffix (`.pushbutton`, `.panel`, `.stack`, `.pulldown`).
`lib/` is auto-added to `sys.path` — `from oa_utils import ...` works anywhere in the extension.

---

## What's Built vs What's Next

See `docs/plugin-ideas.html` for the full interactive backlog (open in a browser).
Status as of 2026-09-21:

| # | Tool | Status | Notes |
|---|---|---|---|
| — | Panels | 🧪 1.0.0.0 pending test | Dev.panel/Column1.stack. Per-user ribbon visibility and custom groups; Dev/Help always on. No document writes. |
| — | Views From Levels | ✅ Done v1.0.2.0 | Was v1.2 (replayed 2026-10-14: v1.0 → 1.0.0.0, v1.1 → 1.0.1.0, v1.2 → 1.0.2.0) |
| — | View Manager | ✅ Done v1.1.1.0 | Most complex tool; modular vm_*.py files. Was v1.4 (replayed 2026-10-14: v1.0–v1.2 → 1.0.0.0, v1.3 → 1.1.0.0, v1.4 → 1.1.1.0) |
| — | Sync Link Coords | ✅ Done v1.3.1.0 | Links.panel/col1.stack. **Auto-snapshot before publish is `pending test` (2026-10-16, version stays 1.3.1.0; needs a FULL Revit restart, new `lib/bainona/site_snapshots.py`):** once the user confirms the publish, and before `publish_shared_sites` writes anything, the tool silently saves a read-only CSV snapshot of ALL shared sites in the MEP link file to `%APPDATA%\Bainona\site_snapshots` — and REFUSES to publish if that baseline cannot be saved. After publishing it re-reads the file, saves an "after" snapshot and prints a before/after comparison that flags any site this run was not expected to change (`_verify_publish`; `publish_shared_sites` now returns a 5-tuple that includes the report). The four publish gates are unchanged. Open a snapshot any time with Link Manager → Site Audit → Compare. **Versions below this sentence are the OLD vN.N labels; the button was replayed under x.c.v.b on 2026-10-14** (old → now): v1.0–v1.2 → 1.0.0.0, v1.3 → 1.0.1.0, v2.0 → 1.0.2.0, v2.1 → 1.0.3.0, v2.2 → 1.0.4.0, v2.3 → 1.1.0.0, v2.4 → 1.2.0.0, v2.5 and v2.6 = failed attempts (`b`), v2.7 → 1.2.1.0, v2.8 → 1.3.0.0, v2.9 → 1.3.1.0. **v2.9 lists a nested link ONCE per position when its parent link is placed more than once** (window code only, `slc_window.py`; a pyRevit Reload is enough; **verified in Revit**): the host holds one nested `RevitLinkInstance` per COPY of the parent, so a tower linked twice in the federated file (parents on the TWR-A and TWR-B sites) gave `4BR-ID-000002` 6 placements with identical Shared Site names. `_copy_key(p)` = `(last hop key, rounded frame of last hop's local transform)` — same parent link type + same position inside the parent file = one nested link seen through different parent copies (a placement with no identified parent is never a copy). `_duplicate_ids` keeps one per key (the one sitting on a saved site at host level, else the lowest element id) and hides the rest; the combo caption reads `(nested, N placements, M duplicates)`, the status line says how many are hidden, and the right-click menu item **Show duplicate placements** (session only, nested sources only) lists them as `<site>  [duplicate]`, UNTICKED, keeping the user's other ticks. Hidden rows are not in the grid, so a sync never places them. **v2.8 adds a right-click column show/hide menu on the grid** (window code only, `slc_window.py` + XAML header text; a pyRevit Reload is enough; **verified in Revit**): a `ContextMenu` on the DataGrid (opens from headers, rows and blank space) with one checkable item per column except `Sync`; Instance Identifier, E/W (ft) and N/S (ft) hidden by default; the choice persists in `%APPDATA%\Bainona\sync_link_coords_columns.json` (`{version, hidden:[headers]}`, Sheet Manager precedent, `except Exception: pass` restore). Columns are keyed by header text (`x:Name` on a `DataGridColumn` is unreliable under `wpf.LoadComponent`); Via (parent link) and Parent Site items are enabled only for a nested source and are collapsed for a top-level one whatever the menu says. Show all / Reset to default at the bottom. **v2.7 reads nested links from the host's OWN `RevitLinkInstance` elements** (display and scan only; `lib/bainona/links.py` changed, so a FULL Revit restart): the host document holds a real instance for every nested link (`RevitLinkType.IsNestedLink`), with `GetLinkDocument()` non-null and `GetTotalTransform()` already in HOST coordinates (verified live: 561 instances, 12 top-level + 549 nested). v2.6's chain walk went through the linked documents' own instances, which includes federated/cyclic routes Revit never loads — files showed 4-5x their real count (189 vs 42, 450 vs 100) and the same file appeared twice (resolved `W:` path vs raw UNC path as `group_key`). Now `_NestedReader` lists the host's nested instances, groups by `'file:' + type name`, and finds each one's parent geometrically: `CT.GetParentId()` gives the parent type, and exactly one parent instance P satisfies `P.total⁻¹ · N.total == ` one of the parent file's own link instances of that type (549/549 matched, 0 ambiguous). `NestedPlacement.hops` is now a tuple of `NestedHop(label, local, owner_doc, child_doc, key)` carrying the real Documents, so the window no longer looks documents up by path (`_open_linked_doc_by_path` is gone) and a placement's `doc` is the nested file's open Document. **Verified in Revit.** Earlier history: **v2.6 reads the coordinates from the links themselves** (display only; `lib/bainona/links.py` changed, so a FULL Revit restart): v2.5 compared the COMPOSED nested placement with the sites as seen from the host, which only matches when every parent is placed by shared coordinates too (24 of 33 live rows stayed `<Not Shared>`). `NestedPlacement.hops` recorded `(label, owner_key, child_key, local_transform)` per link on the way down (v2.7: `NestedHop` objects), and the window compares each hop's own transform with `site_transforms(owner, child)` — independent of how the hops above are placed. "Shared Site" = the nested file's saved site; new "Parent Site" column = the sites the parents sit on; new E/W · N/S · Elev columns = the link origin in the host's shared coordinates (`project_location_transform(host).OfPoint(origin)`), shown for every row. The v2.5 composed-vs-host match stays as the fallback. **UNVERIFIED in Revit.** **v2.4 grid shows Z (ft) and a separate "Shared Site" column** (parsed from the instance's ` : location <Site>` name suffix) — display only, window code only (`slc_window.py` + XAML), Reload is enough. **v2.5 fills that column for placements Revit reports as `<Not Shared>`** (nested sources and Link to All Sites placements read that however they were placed): when the name has no site, the placement's transform is compared with `site_transforms(host, ar_doc)` of the AR file (origin 0.01 ft, axes 1e-4, handedness must agree) and the matching site name is shown; no match stays `<Not Shared>`. Status line counts the matches; its hover lists the file's saved sites. Display only — the sync and publish gates still use the instance name. (v2.5-v2.6 found the nested source's AR document by exact path via `_open_linked_doc_by_path`; v2.7 uses `NestedPlacement.doc`.) **UNVERIFIED in Revit** (written with the Revit MCP offline). Copies every placement of a reference `-AR` link onto a discipline link (move / create / delete surplus). **It COPIES `GetTotalTransform()` off a human-placed AR instance — it derives nothing**, which is why publishing is allowed here and banned in Link to All Sites (see the Shared Coordinates section). **v2.1 reproduces MIRRORED placements** instead of skipping them (v2.0) or silently placing an unmirrored copy (v1.3): mirror once about a vertical plane through the instance origin, then align — with both frames keeping `BasisZ = +Z`, handedness fixes `BasisY`, so matching `BasisX` matches the whole frame. `verify_placement` now compares handedness too. **v2.2 restored `PublishCoordinates`** behind four gates: verified placements only, non-mirrored only, existing site names only, explicit confirmation naming the file. Mirrored placements can never be published — a `ProjectLocation` is rigid and cannot express a reflection. Surplus deletion is suppressed only when an AR instance could not be read. **v2.3 adds an opt-in "Show nested links (inside linked projects)" checkbox** (off = v2.2 behaviour) for an AR link attached INSIDE a linked project, which the host collector never returns and the window used to filter out. **Source only, Arch combo only** — a nested link can never be a target (Revit will not move/create instances of a link inside another link), so the MEP combo stays top-level. `links.collect_nested_placements(host_doc)` was a read-only chain walk (host instance → `GetLinkDocument()` → collector on the parent doc → recurse, depth cap 4, cycle guard) composing `parent_total.Multiply(child_total)` — **replaced in v2.7** by reading the host's own nested instances (see above); rows are now one per real nested instance, with a Via column and X/Y/Angle columns. **Nested sources never publish** (fifth restriction beside the four gates): the composed position is only as good as the parent's placement here. Unloaded/overlay/unreadable nested links are noted and suppress surplus deletion. (v2.3's open question — whether a nested instance's `GetTotalTransform()` is relative to its owning project — is moot: the host's own nested instances are already in host coordinates; the run prints the first row's position to check.) **v2.3 fix (same version) for the first build listing nothing on a real model**: a nested instance whose document did not resolve via `GetLinkDocument()` was skipped silently. The scan now also finds the document by exact path among open linked documents, LISTS a nested placement even when its document can't be opened (with a note, children not followed), reports overlays, falls back to the Revit Links category, shows `N found` on the checkbox, and pops a diagnostic of what it read when the first scan finds zero. Also fixed `link_doc_for_type`'s dead path fallback (`ModelPathToUserVisiblePath` doesn't exist → `ConvertModelPathToUserVisiblePath`). Shares `lib/bainona/links.py` |
| — | Place Link All Coords | ✅ Done v1.2.1.0 | Links.panel/col1.stack; ribbon title **Link to All Sites**. Places a loaded link once at each of its shared coordinate sites. **1.2.0.0 (2026-11-27, confirmed in Revit 2024.2 from the button: 94 copies of one apartment, 47 mirrored, placed + named + verified in one run; bundle files only, a pyRevit Reload is enough): NEW default method "Revit site dialog"** (`plac_site_dialog.py`) — each copy is created with `ImportPlacement.Shared` and the tool answers Revit's "Location and Site" dialog (checks title / file label / Site tab / list == the link's site names / site not "(in use)", selects by `LB_SETCURSEL`+`LBN_SELCHANGE`, presses OK, waits for the window to die); Revit places AND NAMES the copy, mirrored sites included, nothing written to the link. Every copy still checked: Revit's ` : location <site>` suffix + `verify_placement` vs `site_transforms`; link sites snapshotted before/after; any failure rolls the run back. English Revit only (else it refuses and points to the fallback). ~1-4 s per copy (Revit fills the dialog slower as copies of that link accumulate; the tool's own part ~0.5 s). Proven via the agent runtime by rebuilding the AR federated into an empty file: 264/264 copies matched the original (1.7e-7 ft, 0°), ~16 min. Progress goes to the output window (`output.update_progress`): pyRevit's title-bar bar froze at "0 of N"/"Cancelling..." under the modal dialogs (fixed in 1.2.1.0). **The computed method stays as "Computed (fallback)"** and since 1.2.1.0 passes `allow_mirror=True` (mirror, then align) instead of failing the whole run on a mirrored site; `choose_formula` also requires matching handedness. **1.2.1.0** (2026-11-27) confirms both fixes by agent-runtime tests of the button code, accepted by the owner: site dialog 10/10 with output-window progress; fallback 7/7 with a normal reference and 7/7 with a mirrored reference, mirrors reproduced. **The vN.N labels below are the OLD ones; the button was replayed under x.c.v.b on 2026-10-14** (old → now): v1.0 → 1.0.0.0, v1.1 → 1.0.1.0, v2.0 → 1.0.2.0, v3.0 = failed attempt (`b`), v3.1 → 1.0.3.0, v3.2 → 1.0.4.0, v3.3 → 1.1.0.0. **v2.0 is a correctness fix, not a feature release.** v1.1 called `doc.PublishCoordinates(LinkElementId(inst.Id, proj_loc.Id))` believing it *bound* an instance to a named site; it is the API form of Publish Coordinates and **overwrites that ProjectLocation inside the linked file** with wherever the instance sits — not covered by the host's undo stack, and inherited by every project linking that file. Compounded by a sign error in `_compute_transform` (rotation used `A_H - A_S`, translation used `R(-A_H)` — mutually inconsistent, so every rotated site was out by `2·A_S`; 90°/270° sites landed 180° out, reading as mirrored), it rewrote apartment files with wrong angles. Now: **no write path at all**, site transforms derived by probing `GetProjectPosition` at four points (no angle, no sign convention), per-placement read-back verification that rolls the whole run back on mismatch, reflected-target guard, Angle column in the grid, and warnings logged instead of deleted. Instances show `<Not Shared>` — accepted; there is no API to bind without writing to the link. **v3.0** tried `ImportPlacement.Shared` after pointing the linked doc at the wanted site: Revit refuses (`ActiveProjectLocation` on a linked document needs a transaction, and a linked document cannot have one), so there is no API route to a *named* site and the transform must be computed. **v3.1** stopped guessing which formula: four candidates are computed and the one that reproduces a link already placed through the UI by shared coordinates wins; if none does, nothing is placed and every candidate's error is printed. Confirmed in Revit — `explicit R_host^T` wins, placement verified to 0.0000 ft / 0.0000 deg. **v3.2** fixes the fallout of `<Not Shared>`: no association means Revit never appends ` : location <Site>` to the instance name, which is what detection matched on, so a re-run duplicated every placement — each placement now also carries `OA_LINK_SITE|<site>` in Comments and detection reads both; the reference instance is restricted to a UI placement so the tool cannot check its own output against itself; plus a read-only probe printing every site/shared/location parameter and both documents' `ProjectLocation` ids. **v3.3** prints, as the first line of every run, the tool version, the extension version and the absolute path of the `script.py` executing — pyRevit can be pointed at more than one extension folder, and the ribbon tooltip is a cached string that survives both a Reload and a full restart, so nothing else could tell you which code was loaded. Files: `script.py` · `plac_window.py` · `PlaceLinkAllCoordsUI.xaml` + shared `lib/bainona/links.py` |
| — | Site Audit | ✅ Moved into Link Manager (2026-10-16) | **No longer a ribbon button** — the `SiteAudit.pushbutton` folder is gone and `Links.panel/bundle.yaml` lists only `col1`. It is the **Site Audit** toolbar button in Link Manager (`result_action == 'site_audit'`, run by `script.py` after `ShowDialog()` returns; code in `lm_audit.py`). Two modes: **Audit sites** (read-only report of every `ProjectLocation` in the active doc and/or any loaded link — name, E/W, N/S, Elevation, Angle, Status — plus CSV export) and **Compare with a saved table** (loads a CSV or a Sync Link Coords snapshot and prints only the changed / added / removed sites against the models as they are now; reads only the documents the CSV names, matched by label). Positions come from `project_location_transform`, the same 4-point derivation the placement tools use. Reading, CSV and diff code is the shared `lib/bainona/site_snapshots.py`. **Known limit:** Link Manager stops before its window on a model with 0 RVT links, so Site Audit is not reachable there. `pending test` — it shares Link Manager's version (1.3.0.0) until the owner confirms it in Revit. Old standalone v1.0.0.0 was the last version of the separate button |
| — | Family Reloader | ✅ Done v1.0.1.0 | Was v1.3 (replayed 2026-10-14: v1.0–v1.2 → 1.0.0.0, v1.3 → 1.0.1.0) |
| — | RampBuilder | ✅ Done v1.2.2.0 | model.panel/col1.stack; centreline+width or boundary+slope-path modes. **Old → now (replayed 2026-10-14):** v1.0 → 1.0.0.0, v4.0 → 1.1.0.0, v5.0 → 1.2.0.0 and 1.2.1.0, v5.1 → 1.2.2.0. **v6.0 (boundary + slope-path mode, PR #103) is `pending test`** — unverified in Revit, so the version stays 1.2.2.0 until the owner confirms it |
| — | Tread Numbers | ✅ Done v1.3.3.0 | model.panel; native stair tread numbering (no family). **Old → now (replayed 2026-10-14):** v1.0 → 1.0.0.0, v1.2 → 1.1.0.0, v2.0 → 1.2.0.0, v2.1 PR #83 → 1.3.0.0, PR #84 → 1.3.1.0, PR #99 → 1.3.2.0, PR #100 → 1.3.3.0 (so "v2.1" below = 1.3.x). Works in **plan AND section/elevation** views. Pick **host or linked** stairs → places one **Text Note** per **riser** from `GetStairsPath()` (count = `StairsRun.ActualRisersNumber` = treads + 1, matching Revit's native tool — counting treads numbered every stair one short), each **centred on the tread it leads onto** at `(i+0.5)/tread_count` along the path; the top riser's number sits past the run end on the landing, so path evaluation extrapolates rather than clamps. Continuous across runs, linked stairs mapped by the link transform. In sections each tread rises by (i+1)×riser height, points project onto the section plane, and **Aligned to run** follows the apparent slope (rotate about `view.ViewDirection`; plans rotate about Z). Full in-dialog control: text **font/size/colour** (found-or-created `TextNoteType`), circle **on/off/radius/line style** drawn as two **detail-line arcs** in the view Right/Up basis, and **one detail group per stair**. Simplified Placement (v2.1): Orientation · Display rule (All/Both ends/Every Nth) · single Offset. Text size is paper-size; circle radius is view-scale-aware. Files: `script.py` · `tn_window.py` · `TreadNumberUI.xaml`. (v1.0 used a bundled Generic Annotation + `families/`; removed in v2.0.) |
| — | Water-Proofing | 🧪 1.0.0.0 `pending test` | **Structure.panel** (new panel, registered in the tab `layout:`). Simple tool, `script.py` only. Writes the waterproofing area of foundation slabs (`Floor` in `OST_StructuralFoundation`; `FamilyInstance` footings never touched) to the instance parameter "Water-Proofing": sum of `Face.Area` over every solid face except a `PlanarFace` with `FaceNormal.Z < -0.99` (bottom), matching the footing family formula L*W + 2*(L+W)*T. Scope = pre-selection, else every slab in the active doc; links ignored. First run creates the shared project parameter with a **fixed GUID** (`aad10571-8e67-4296-8c25-b7abc0b7f532`, in `script.py`) through a temporary SP file, restoring the user's SP file setting, in its own transaction "Create Water-Proofing parameter", and sets it to vary by group instance; an existing compatible "Water-Proofing" (Area, Instance, on Structural Foundations) is reused, an incompatible one stops the run. Reads/writes via `get_Parameter(definition)`, never by name, because footings then show two "Water-Proofing" entries. Skips: owned by others / workset owned by others / not current with central / read-only / group the parameter cannot vary in / no solid. Check value = Area + Perimeter × Thickness, flagged at > 5%. Writes in one `pyrevit.revit.Transaction` "Update Water-Proofing", only when a value changed; values are read back afterwards because that context manager only logs a failed commit. Test slab F33: expect ≈ 39.845 m² |
| — | Batch SP Import | ✅ Done v1.0.0.0 | Parameters.panel. **Old → now (replayed 2026-10-26; this tool had no version before):** v1.0 (the May 2026 build-up: WPF window, 3-step wizard, per-parameter overrides, mapping groups, progress bar) → 1.0.0.0. **v2.0 (PRs #96 and #97, 2026-07-17) is `pending test`** — the window opens (PR #97 fixed a launch crash in the Vary column) but no import run has been confirmed in Revit, so the version stays 1.0.0.0 until the owner confirms it. 4-step wizard (Projects · Parameters · Categories · Review & Run) batch-importing shared parameters into many .rvt/.rte files and/or the active document in place. Named unlimited mapping groups (add/rename/remove), per-row Type column + vary-by-group, opt-in update-existing mode (GUID-matched ReInsert, union categories, keeps existing binding kind, `[CONFLICT]` on GUID mismatch), JSON config save/load (GUID-first param matching, embedded-definition SP-file regeneration when the original txt is gone), recent-SP-files combo + persisted checkbox state. Files: `script.py` · `bsi_window.py` · `bsi_config.py` · `BatchSPImportUI.xaml` |
| — | Data Link | 🧪 1.0.0.0 `pending test` | **Parameters.panel/Data Link.pushbutton**; v1 merges backlog **#2 Batch Parameter Editor + #4 Room/Space Data Manager**. **P1 — Elements:** modeless scope/category/Instances-or-Types grid, Columns, profiles, search/filter/sort, Select/Show/Isolate/Section Box, staged cell edits and column paste; Apply uses one undo group, ~100-element chunks, rollback + halving retry and raw read-back verification. **P2 — Excel:** streaming per-category export of visible filtered rows, dropdowns and grey read-only cells; Import Preview validates element `UniqueId` + model `CreationGUID` and central/saved path or cloud identity, keyed parameters and hash-checked `_orig`; original/file/current three-way check at import and again at Apply, explicit conflict choices, blank-clears opt-in, Stage before Apply. **P3 — Family : Type:** per-element valid-type selector and validated Excel labels; type changes run first in separate single-element transactions, replacements are re-resolved before parameter writes, conflicting destination-type values are blocked; type edits affect all instances, including outside the loaded scope. **P4 — Rooms & Spaces:** shared grid/Excel/Apply, status/level/phase filters, model-gated Spaces; Excel rows with BOTH IDs blank create unplaced rooms/spaces from exact Phase + Number + Name, with duplicate guards at preview and Apply; Level is informational until placed, creation is verified before reporting ids. **P5 — Schedules:** regular-schedule element view, direct instance/type fields editable, other fields read-only, hidden fields retained and single-sheet Excel with fresh field-mapping validation; schedule grouping/sorting/totals are not reproduced. **P6 — Links:** opt-in top-level placements in Elements, whole linked-document rows with Source and composite placement/element UniqueIds; every linked cell is read-only, Excel import ignores/counts linked rows, staging/writer guards refuse them and model actions require host-only ticks. **P7 — Find & Replace:** literal Unicode text preview across loaded source rows (including filter-hidden rows), optional ticked-only/multiple columns, Replace/Prefix/Suffix/Clear/Set to; Stage shares the grid baseline/type-conflict checks and unchanged Apply writer. **Safety:** all Revit access through one ExternalEvent; fresh identity/ownership/editability checks, no save/sync; `Pending` stops all further API work, retains handles and reports unresolved outcomes, never a successful rollback. **P1–P7 live-tested in Revit 2025 on a test copy, 2026-11-22** (including Arabic Elements edits, schedule type edit, Find & Replace and linked read-only rows); owner acceptance remains `pending test`, version stays **1.0.0.0**. Files: `script.py` · `dl_window.py` · `dl_handler.py` · `dl_columns.py` · `dl_import.py` · `dl_session.py` · `DataLinkUI.xaml` · `ColumnsUI.xaml` · `ImportPreviewUI.xaml` · `bundle.yaml`; shared `lib/bainona/data_link_{collect,values,logic,xlsx,profiles,write,rooms,schedules,links,find}.py`; plan `docs/plans/data-link-plan.md`, button `TEST_CASES.md`, `dev-scripts/test_data_link_*.py` + WPF checks. |
| — | Relinquish All Mine | 🧪 1.0.0.0 `pending test` | Coordination.panel. `context: zero-doc` (works from the start screen, takes `__revit__.Application`, never `ActiveUIDocument`). Opens each ticked central with all worksets closed (`DoNotDetach`), `SynchronizeWithCentral` with all five relinquish flags (SaveLocalBefore/After off, Compact optional, default off), `Close(False)` — the same sequence as the third-party RelinquishAllMineTool add-in, written from scratch. **No `min/max_revit_version` keys** (runs in every Revit pyRevit runs in); instead a central saved in another Revit version is never opened (`BasicFileInfo` version gate), because syncing it would upgrade it. A picked LOCAL copy lists its central, unticked, with a status that names the local. Paths are compared by `file_keys` (mapped drive → UNC from `HKCU\Network`, plus name/size/creation/modified identity for unrecorded mappings), so a model open through a different spelling is still caught. `relinquish_one` never closes a document that was open before its `OpenDocumentFile` call. Remembered list (`%APPDATA%\Bainona\relinquish_all_mine.json`) is restored unread and unticked; Re-check reads it. Files: `script.py` · `ram_window.py` · `ram_files.py` · `RelinquishAllMineUI.xaml` |
| — | Builder Work Manager | ✅ Done v1.2.0.0 | Coordination.panel. (Was v2.1.) Renamed from Clash Openings — the `ClashOpeningsUI.xaml` / `ClashResultsUI.xaml` filenames still carry the old name |
| — | Panel Load Bridge | ✅ Done v1.4.0.0 | **Electrical.panel** (new panel). **The vN.N labels below are the OLD ones; replayed under x.c.v.b on 2026-10-14** (old → now): v1.0 → 1.0.0.0, v2.0 → 1.1.0.0, 1.1.1.0, 1.1.2.0, v2.1 → 1.2.0.0, 1.2.1.0, v2.2 (PR #131) → 1.3.0.0, the mixed-circuit fix (PR #132) → 1.3.1.0, v2.3 (PR #133) → 1.4.0.0. Builds host stand-in DP panels from DP panels inside ANY link, circuits them to a board, and writes their per-classification **connected** load — so the board's own **native** panel schedule totals and diversifies them. Exists because circuits cannot cross a link boundary (`ElectricalSystem.Create()` needs one document; Revit's electrical engine ignores linked elements; a panel's load is computed purely from what is circuited downstream and its load params are read-only) — so a pasted DP reports **zero** and a host-side stand-in is the only route to a federated panel schedule. **SMDB-first, level-scoped, nothing hand-built.** **v2.2 copies ONLY the DP out of the link**; the load is carried by **geometry-free carrier families** that ship in `families/` (`PLB_Load_<CLASSIFICATION>.rfa`: LIGTHING [sic], SOCKET, SOCKET-1, HVAC, WH, Motor, Spare), placed fresh with `NewFamilyInstance` — non-hosted, one Power-Balanced 1-pole connector, instance params `BEC Bridge Load` (apparent power), `BEC Bridge Voltage` and (v2.3) `BEC Bridge PF`. v2.0 borrowed ~3 real devices per classification per DP, which made the federated model heavy and failed on face-hosted / Copy-Monitor devices. **One family per classification because load classification is baked in at family-authoring time and cannot be set from a project document**; a classification with no family is reported on that panel and its load left out (`families/FAMILY_SPEC.md` says how to add one). A mixed-classification circuit that cannot be split per connector is attributed whole to the first of its classifications that HAS a family (1.34.1), not blindly the first. Three carriers per classification with a power-of-two phase probe reproduce the source panel's phase split. Distribution system copied across from the link and set **before** any circuiting, or `SelectPanel` throws. **The first panel is verified** against what Revit computes (`verify_panel` / `build_pilot`, committed outside the TransactionGroup so a failed pilot stays in the model); each family's load parameter is proven once by a delta test. **v2.3 carries the source DP's overall diversity** (`panel_diversity` = Total Estimated Demand / Total Connected) as every carrier's **power factor** (`BEC Bridge PF`) so the board's native schedule — whose template reads True Load per phase and the feeder circuit's PF as "Overall Diversity" — shows the source's Load After Diversity without touching the template; connected/apparent load and every demand total are unchanged (verified live: PF moves true load only). Families loaded by v2.2 lack the parameter and are reloaded once, lazily, with `doc.LoadFamily(path, _OverwriteFamily())` (circuits and loads survive); `verify_panel` also checks the feeder circuit's PF. **Limits:** PF is no longer a real power factor; element/circuit count per DP is not reduced. New panels land on a **chosen workset** (offers `OA_Panel Bridge`). `{Panel}`/`{Link}`/`{Level}`/`{#}` naming with the grid as live preview. Keeps loads in **internal units end to end**; uses `GetAssignedElectricalSystems()`. Detects **REVIT-180706** (0 V circuits on 2024.0/2024.1) and stops. One transaction per panel in a `TransactionGroup` + failure preprocessor. Re-runs update in place via `Comments = "OA_PANEL_BRIDGE\|<link>\|<dp>"`. **Verified live in Revit** (carrier families, the diversity-in-PF carriers, and all 9 stand-in DPs against their real source DPs). **Open, separate efforts:** DP copy failing when the DP itself is face-hosted / Copy-Monitor (next step would be a geometry-free DP family) and the picker UX (type-to-filter, Level dropdown with counts). Files: `script.py` · `plb_window.py` · `PanelBridgeSetupUI.xaml` · `PanelBridgeUI.xaml` · `families/` + shared `lib/bainona/electrical.py` (`representative_devices` now unused) |
| — | Panel Phase Balancer | 🗄 Archived 2026-11-16 | Removed from the ribbon; code kept unchanged in `archive/phase-balancer/` (outside the extension, so pyRevit does not load it; its README says how to restore). Was 1.0.0.0 `pending test` and never run in Revit. The idea came from an Antigravity brainstorm list, not from a request. Do not rebuild unless the owner asks. |
| — | View Logs | ✅ Done v1.0.0.0 | Help.panel/col1.stack (moved from Dev, 1.40.2) |
| — | About Bainona | ✅ Done v1.0.0.0 | Dev.panel/Column1.stack |
| — | Report Bug | ✅ Done v1.0.0.0 | Help.panel/col1.stack (with View Logs) |
| 3 | Link Manager | ✅ Done v1.3.0.0 | **Old → now (replayed 2026-10-14):** v1.0 → 1.0.0.0, v1.1 → 1.1.0.0, v1.2–v1.3 → 1.2.0.0, v1.4 → 1.3.0.0. Reload/Unload/Remove/Set Workset/Reload All/Apply Levels/**Apply Worksets**/Pin·Unpin/Repath/Export; Attachment·Pinned·Size·Modified columns; Level **and Workset** editable per row. **Site Audit (audit + compare, moved in from the old standalone button) is `pending test`, version stays 1.3.0.0** |
| — | Annotation Legend | ✅ Done v1.0.0.0 | Template.panel/col1.stack/Legends.pulldown; Text/Line/Filled/Dimension styles |
| — | Symbol & Detail Catalog | ✅ Done v1.0.0.0 | Template.panel/col1.stack/Legends.pulldown; tags/symbols/detail items by cat→fam→type |
| — | Model Type Legend | ✅ Done v1.0.0.0 | Template.panel/col1.stack/Legends.pulldown; Walls/Floors/Ceilings/Roofs + build-up |
| — | Legends (pulldown) | ✅ Done | Template.panel/col1.stack/Legends.pulldown; groups the 3 legend generators above; stacked with Renamer in `col1.stack` |
| — | Sheet Studio (rebuild) | ✅ Done v1.5.0.0 | **Sheets.panel/Sheet Studio Next.pushbutton**, ribbon title **Sheet Studio**. Rebuild from scratch, one page at a time, after Omar found the old tool too complex (decisions 02.12.2026: plan in the PR that added it). Modeless window + ONE ExternalEvent (Data Link pattern, `__persistentengine__` + bundle `engine: persistent: true`, session singleton closed on pyRevit Reload); every Revit read/write in `ssn_handler.Execute`. **Step 1 (1.54.0):** search, collapsible filter sections with count badges, right-click header + corner icon column menu (`%APPDATA%\Bainona\sheet_studio_columns.json`), View/Sheet Sets, Shift-click + Space ticks, "Model changed" banner; **Steps 2 + 3 (same PR):** editable cells (text, Yes/No, Title block dropdown, Revisions on sheet tick list), multi-row edit + Ctrl+D, Preview changes → Apply in one TransactionGroup (`ssn_apply.py`, read-back, borrowed elements refused), toolbar New sheet / Duplicate / Rename selected / Delete (`ssn_actions.py` dialogs, `ssn_writes.py` writes). Next steps: 4 Excel link saved in the model (DataStorage; logic in `lib/bainona/sheet_studio_sync.py`), 5 Export into Omar's formatted xlsx template. **Steps 1-3 confirmed in Revit by Omar 02.12.2026 → 1.5.0.0** (one confirmed release; the dark-mode title block dropdown was fixed before confirmation). Each later confirmed step bumps `c`. Old tool = **Sheet Studio (old)**, frozen at 1.4.1.0. Files: `script.py` · `ssn_window.py` · `ssn_handler.py` · `ssn_session.py` · `ssn_apply.py` · `ssn_preview.py` · `ssn_actions.py` · `ssn_writes.py` · `SheetStudioNextUI.xaml` · `PreviewChangesUI.xaml` · `NewSheetsNextUI.xaml` · `DuplicateNextUI.xaml` · `RenameNextUI.xaml` · `DeleteNextUI.xaml` · `SaveSetUI.xaml` · `PickSetUI.xaml` |
| — | Sheet Studio | ✅ Done v1.4.1.0 | Sheets.panel/col1.stack/Sheet Studio.pushbutton. **1.1.0.0–1.4.1.0 (2026-11-30, confirmed in Revit 2024.2 from the button, full Revit restart needed):** PDF Processing Vector / Raster (`AlwaysUseRaster`; affects views only, text and title block lines stay vector), Shift+click ranges in the Export list and view list, a fresh launch starts with a clean selection (`clear_selection_state`, called once at the start of `main()`), one settings card per format shown only while ticked, and only folders that receive a file are created (empty ones from the run and `~stg-` are removed). The single Sheets tool (replaced Sheet Creator + Sheet Manager in 1.49.0). Tabs: **Sheets** (staged grid edits, Columns…, Modify Names…, Title Block, Duplicate, Delete, Excel round trip, View/Sheet Sets, New Sheets… from Template / Views / Excel / Placeholders), **Placeholders** (add, duplicate, convert), **Revisions** (New Revision…, sheet × revision grid), **Export** (PDF, DWG + AutoCAD clean-up, DGN, DWF, images, NWC, IFC + optional IDS check, Schedules → Excel; naming tokens, Folder Tree, profiles, issue record + Issue Register). Plan: `docs/plans/sheet-studio-plan.md`; traps: `docs/plans/sheet-studio-traps.md`. IDS check needs the isolated runtime in `%LOCALAPPDATA%\Bainona\ifc-runtime\venv` (ifcopenshell + ifctester) |
| — | Sheet Manager | 🗄️ Retired 2026-11-16 (1.49.0) | Replaced by **Sheet Studio**. Last version v1.2.0.0; the folder is removed (see git history before 1.49.0 to restore). Shared libs `bec_sheet_engine.py` / `bec_sheet_csv.py` stay — Sheet Studio uses them |
| 1 | Sheet Creator | 🗄️ Retired 2026-11-16 (1.49.0) | Replaced by **Sheet Studio** (New Sheets dialog). Last version v1.0.0.0; the folder is removed (see git history before 1.49.0 to restore) |
| — | Sheet Layout (pulldown) | ✅ Done | Sheets.panel/col1.stack/Sheet Layout.pulldown; Align Grids v1.0.0.0 (was v1.0–v1.1), Position Crop v1.0.0.0 and Match Title v1.0.0.0 (each v1.0.1 = `pending test`); **Align Grids** (snap grid 2D extents to a view's annotation crop; WPF, `ag_window.py`), **Position Crop** (centre / copy viewport crop on sheets), **Match Title** (match viewport title offsets across sheets) |
| — | Renamer (pulldown) | ✅ Done | Template.panel/col1.stack/Renamer.pulldown; **16 per-category buttons** (one per category, grouped via `layout:`) all sharing `bec_rename_engine`/`bec_rename_ui`, run single-category. Covers params, graphics, views/sheets, filters, families, family types, rooms, worksets, level elevation |
| — | Standards Manager | ✅ Done v1.2.0.0 | **Old → now (replayed 2026-10-14):** v1.0 → 1.0.0.0, v2.0 → 1.1.0.0, v2.1 and v2.2 → 1.2.0.0. Template.panel/col1.stack/**Standards Manager.pushbutton** (plain pushbutton, not a pulldown — collapsed from the earlier Update Line Weights (v1.0.0.0) inside a pulldown once it became clear one tool would live there). Multi-select checklist (Line Weights, Line Patterns, Line Styles, Fill Patterns, Filled Region Types, Materials, Object Styles, View Templates, Filters, Text/Dimension Styles, View Tags, Browser Organization) batch-pushed via **Transfer Project Standards** (`PostableCommand.TransferProjectStandards`) — most of these have no direct Revit API (Line Weights: CF-3772). **First codebase use of modeless window + `IExternalEventHandler` + `PostCommand`/`OpenAndActivateDocument`** — all Revit writes in `lw_handler.Execute`, never in WPF handlers. `standards_catalog.py` maps each checklist label to its exact TPS dialog row name(s) (edit it for a locale/version tweak of the ROW names -- the dialog's own control names `Copy from:`, `Check None`, `OK`, `Cancel` are still hard-coded in `lw_automation.py`, so a non-English Revit falls back to the manual step); `lw_automation.py`'s watcher only clicks OK after verifying the checked set is *exactly* the requested rows, else cancels and falls back to a manual per-file step. Workshared centrals opened as fresh local (`WorksharingUtils.CreateNewLocal`), sync falls back to local save if central is unreachable. Files: `script.py` · `lw_window.py` · `lw_handler.py` · `lw_automation.py` · `standards_catalog.py` · `LineWeightsUI.xaml` |
| 1 | Sheet Batch Creator | ✅ Done | Shipped as Sheet Creator, now part of **Sheet Studio** |
| 2 | Batch Parameter Editor | 📋 Todo | High priority |
| 4 | Room/Space Data Manager | 📋 Todo | |
| 5 | View Filter Manager | 📋 Todo | View *filter renaming* now ships in View Renamer; full manager still todo |
| 12 | AR Room → MEP Space Bridge | 📋 Todo | Niche, high value |
| … | (14 more) | 📋 Todo | See plugin-ideas.html |

---

## Tool Architecture

Every tool is one of two types:

### Simple tool
One file: `script.py` only. Linear flow — collect → validate → transact → report.

### WPF tool (used for all table-editing / multi-step tools)
Three files:
- `script.py` — thin entry point, imports window, calls `ShowDialog()`, then dispatches actions
- `_window.py` — `Window` subclass with all event handlers; NO Revit writes here
- `UI.xaml` — XAML layout

**Critical WPF rule — no Revit writes inside ShowDialog():**
Transactions and TransactionGroups silently fail when called from inside a WPF
`ShowDialog()` event handler. The pattern is:
1. Window handlers stash choices into `self.result_action`, `self.result_ids`, etc.
2. Window closes (`self.Close()`).
3. `script.py` reads `window.result_*` after `ShowDialog()` returns and does all Revit work there.

This is the single most important architectural rule. Do NOT break it.

---

## Naming Conventions (WPF tools)

| Prefix | Meaning | Example |
|---|---|---|
| `UIe_` | Event handler (Click, TextChanged, etc.) | `UIe_btn_reload` |
| `UI_` | Named XAML control (`x:Name="..."`) | `UI_links_grid` |
| `_` | Private helper method | `_rebuild_collection` |

---

## bundle.yaml Rules

A `\n` in `title:` is only safe **inside double quotes**. Quoting is what
decides this, not pyRevit — YAML itself only expands escape sequences in a
double-quoted scalar.

```yaml
# ✅ CORRECT — one line
title: Sheet Manager

# ✅ CORRECT — two lines; YAML turns the quoted \n into a real newline
title: "View\nManager"

# ❌ WRONG — unquoted, so the backslash-n survives verbatim onto the button
title: Sheet\nManager
```

Four buttons rely on the quoted form today (`RampBuilder`, `Family Reloader`,
`Views From Levels`, `View Manager`) and render correctly. Prefer a plain
space; reach for the quoted `\n` only when a label genuinely needs two lines,
and never write a bare `\n` without the quotes.

### Pulldown ordering — `layout:` key

A `.pulldown` (or `.stack`/`.panel`) controls child order and separators via a
`layout:` list in its own `bundle.yaml`. List each child by its **bundle name**
(folder name without `.pushbutton`). Confirmed pyRevit rules:

```yaml
layout:
  - SharedParamsRenamer
  - ProjectParamsRenamer
  - "---"            # SEPARATOR_IDENTIFIER — draws a divider line
  - LinePatternsRenamer
```

- **Items not listed are NOT created** — list every child you want shown.
- `"---"` (quote it so YAML doesn't read it as a doc marker) inserts a separator;
  repeat it to make multiple groups. A trailing separator is ignored.
- `>>>` starts a slideout. PyRevit does not render text section headers — only
  divider lines.
- Default order (no `layout:`) is alphabetical by bundle name.

See `Template.panel/col1.stack/Renamer.pulldown/bundle.yaml` for a 16-button, 5-group example.

**The TAB has one too.** `Bainona.tab/bundle.yaml` carries a `layout:` list of
panel names, and the same "items not listed are NOT created" rule applies.
**Adding a new `.panel` folder is not enough — it will silently not appear in
the ribbon until you also add its name to that list.** Panel folders themselves
need no `bundle.yaml`; the folder plus the tab-level `layout:` entry is the
whole registration.

---


## DataGrid Pattern (ObservableCollection)

Used in all WPF tools with a list view. Data class is a plain Python object
(no `INotifyPropertyChanged`) because IronPython's INPC is unreliable.

```python
class MyData(object):
    def __init__(self, ...):
        self.IsSelected = False   # TwoWay binding in DataGrid

# Window:
self._all_items = list(data)
self._collection = ObservableCollection[MyData]()
self._rebuild_collection()
self.UI_my_grid.ItemsSource = self._collection

def _rebuild_collection(self):
    # Called after any Python-side IsSelected change (toolbar buttons)
    # NOT needed for user checkbox clicks — TwoWay binding handles those
    self._collection.Clear()
    for item in self._all_items:
        self._collection.Add(item)
```

### Tick grids: Shift-click + Space

- Use native Extended selection: Shift-click selects a range; Ctrl-click adds/removes a row.
- Space ticks all selected tickable rows if any is unticked; otherwise unticks all, keeping selection.
- Leave Space alone in TextBox/ComboBox editors, during cell editing, and with Ctrl/Alt held.
- Skip placeholders and every row whose checkbox is disabled or protected; use the existing tick/count/refresh path.

Wire `bainona.grid_ticks.enable_range_tick` in the window's `__init__` after ItemsSource is set.

```python
from bainona.grid_ticks import enable_range_tick
self.UI_grid.ItemsSource = self._collection
enable_range_tick(self.UI_grid,
                  is_ticked=lambda row: row.IsSelected,
                  set_ticked=self._set_ticks, can_tick=lambda row: row.CanSelect,
                  after=self._update_status)  # Omit after if the setter updates status.
```

---

## Shared Style System — "Field Atlas Blue" theme (light + dark)

Since 1.38.0 (`pending test`). Proposal: `docs/theme-options/field-atlas-blue.html`.

- `lib/OAStyles.xaml` — styles only (buttons, text styles, implicit control
  styles for TextBox / ComboBox / CheckBox / RadioButton / DataGrid / TabItem /
  ListBox / ScrollBar / ToolTip …). It merges `themes/OAColors.Light.xaml`.
- `lib/themes/OAColors.Light.xaml` / `OAColors.Dark.xaml` — the colours. Both
  define the SAME keys; the dark one is merged AFTER OAStyles, so it wins.
- `lib/fonts/` — bundled OFL fonts, referenced as `./fonts/#Family` from
  OAStyles (relative to that file, so nothing is installed):
  `FontHeading` = Oxanium, `FontBody` = IBM Plex Sans, `FontMono` = JetBrains Mono.
- `lib/assets/logo-blue.png` / `logo-white.png` — header logo.

`OABaseWindow` (`lib/bainona/wpf.py`) does all of it: merges OAStyles, adds the
dark colours when the saved theme is dark (`apply_theme()`, safe to call on an
open window), binds the window Foreground to `TextPrimary` and FontFamily to
`FontBody`, and fills an `<Image x:Name="UI_brand_logo"/>` in the header with the
logo for the theme. The user's choice (`light` default / `dark` / `auto` = follow
Revit 2024+) is in `%APPDATA%\Bainona\theme.json`, set by the **Theme** button
(Dev panel); helpers `get_theme_setting` / `set_theme_setting` / `resolve_theme`.
Renamer and Sheet Creator also use `OABaseWindow` for both themes.

**Rules for tool XAML:**
- Every colour is `{DynamicResource Key}` — never a hex literal, never `White`/`Black`
  (a literal does not switch with the theme). Exception: none.
- Text on a filled brand/accent control uses `TextOnNavy` / `TextOnAccent`.
- Action buttons use shared `Brand*Button` styles only, with no local Button ControlTemplates in tool XAML; keep the chamfer label outside the shape grid so auto-width labels cannot stretch the corner columns and leave outline gaps.
- Header = `UI_brand_logo` image + divider + title in `OAWindowTitle` style.
- Check a window without Revit: `powershell -STA -File dev-scripts/render_xaml.ps1
  -Xaml <file> -Theme light|dark -Out x.png -SampleRows 5`.

Key colour tokens (light / dark). Legacy names are kept so no XAML breaks:

| Token | Light | Dark | Use |
|---|---|---|---|
| `BrandNavy` | #28588C | #3D72B0 | Primary fills (white text on it) |
| `BrandNavyLight` | #1D63B8 | #7FAEE0 | Links, icons, secondary-button text |
| `BrandAccent` (= `BrandGold`) | #1D63B8 | #A9C8FF | Accent fill — **gold is gone** |
| `BrandAccentSoft` | #DCE8F8 | #1F3654 | Staged / edited cell |
| `BgPage` / `BgCard` / `BgAlt` | #EEF2F7 / #FCFDFE / #E2E9F2 | #0E1620 / #16212E / #1E2C3C | Surfaces |
| `CyberBlack` (legacy) | #FCFDFE | #16212E | Window / grid background |
| `DeepSlate` (legacy) | #E2E9F2 | #1E2C3C | Header / footer bars |
| `BgHover` / `BgSelected` | #E8EEF6 / #D3E1F2 | #22324A / #23395A | Rows |
| `BorderLight` / `BorderMedium` | #C9D5E3 / #A8B8CB | #2E4258 / #3A5068 | Lines |
| `TextPrimary` (= legacy `TextLight`) | #182433 | #EAF0F7 | Main text |
| `TextSecondary` / `TextMuted` | #46566B / #55657A | #AEBDCF / #93A4B9 | Labels / hints |
| `BrandSuccess` / `BrandCaution` | #1F6B4A / #8A421C | #86CFA8 / #F0B07E | Status |
| `BrandWarning` (= `BrandDanger`) | #B0303A | #FF9FA8 | **Red** errors (legacy name) |

Button styles (chamfered, 6px cut top-left + bottom-right): `BrandPrimaryButton`,
`BrandSecondaryButton`, `BrandAccentButton` (`BrandGoldButton` = alias),
`BrandDangerButton`; header: `HeaderButtonStyle`, `HeaderCloseButtonStyle`.
Text styles: `OAWindowTitle`, `OASectionHeading`, `OAMonoText`.

---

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

---

## oa_utils.py — Functions Available (read before writing new helpers)

| Function | Returns | Notes |
|---|---|---|
| `get_link_type_name_map(doc, output)` | `{int → str}` | ElementId.IntegerValue → name |
| `get_link_type_name(name_map, inst, output)` | `str` | Single lookup |
| `get_link_instances_by_name(doc, name_map, name, output)` | `[RevitLinkInstance]` | Case-insensitive |
| `get_all_views(doc)` | `[View]` | Non-template, non-Undefined |
| `get_view_templates(doc)` | `{name → ElementId}` | |
| `get_scope_boxes(doc, output)` | `{name → ElementId}` | OST_VolumeOfInterest |
| `get_user_worksets(doc, output)` | `{name → WorksetId}` | Workshared only |
| `make_unique_view_name(doc, name)` | `str` | Appends (2), (3)… |
| `get_all_levels(doc)` | `[Level]` | Sorted by elevation |
| `get_plan_view_types(doc)` | `{ViewFamily → ViewFamilyType}` | Floor/Ceiling/Structural |
| `transforms_are_distinct(transforms)` | `bool` | All pairs; origin diff > 0.01 ft **or** rotation diff > 1e-4 rad |
| `pick_files(title, file_filter)` | `[str]` | Windows multi-select dialog |
| `get_save_method(doc)` | `'save'`/`'sync'` | Detects workshared vs local |
| `do_save(doc)` | — | Plain local save |
| `do_sync(doc, output)` | — | Sync to central |
| `get_family_owner(doc, name, output)` | `str`/`None` | Workset checkout owner |
| `is_family_in_doc(doc, name)` | `bool` | |

Add new helpers to `oa_utils.py` when used by more than one tool.

---

## IronPython 2.7 Rules

| Do NOT write | Write instead |
|---|---|
| `f'hello {x}'` | `'hello {0}'.format(x)` |
| `print(x)` | `output.print_md(...)` |
| `from X import *` | Explicit imports only |
| `except: pass` (bare) | Always log: `output.print_md(traceback.format_exc())` |
| `clr.AddReference` mid-file | All `clr.AddReference` at top of file |
| `revit.doc` (rpw shortcut) | `__revit__.ActiveUIDocument.Document` |

`__revit__` is injected by PyRevit at runtime — add `# noqa: F821` to silence IDE warnings.

---

## Transaction Rules

- Always finish with `bainona.transactions.commit()` / `assimilate()`, never a
  bare `.Commit()` / `.Assimilate()`. Roll back with `safe_rollback()`.

- **NO transaction** for `RevitLinkType.Reload()` / `Unload()` / `LoadFrom()` —
  these drive their own internal transaction and throw
  `InvalidOperationException` ("Operation is not permitted when there is any
  open transaction phase started by API client") if an API transaction is open.
  Call them one link at a time inside a try/except (so one failure doesn't abort
  the batch), but never wrap them in a `Transaction`.
- **Single bulk transaction** for Remove — `doc.Delete()` is atomic.
- **Single bulk transaction** for Set Workset — parameter writes are cheap.
- Always wrap in try/except with a rollback path:
  ```python
  from bainona.transactions import commit, safe_rollback

  t = Transaction(doc, 'Description for undo stack')
  try:
      t.Start()
      # work
      commit(t)
  except Exception as ex:
      safe_rollback(t)
      # log and surface
  ```
- `TransactionGroup` must NEVER wrap WPF `ShowDialog()` — see Critical WPF rule above.

---

## Shared Coordinates — the one hard rule

**Never call `Document.PublishCoordinates()` on a position your code COMPUTED.**

It is the API form of Revit's Publish Coordinates command: it takes wherever a link
instance currently sits in the host and **overwrites the named `ProjectLocation` inside
the linked file** with it. It is not a "bind". Consequences:

- Shared sites live inside the linked file, so the change reaches **every project that
  links it**, not just yours.
- Revit's undo stack is **per-document** — rolling back the host transaction does not
  revert the linked file.
- Tools that read sites, compute placements, then publish them back **re-read their own
  output** on the next run, so any error compounds.

This cost real damage: Place Link All Coords v1.1 rewrote the shared sites of every file
it touched, because it derived placements from `ProjectPosition.Angle` with a sign error
and then published the derived result as truth. See `LESSONS_LEARNED.md` and
`docs-site/tools/links/shared-coords-recovery.md`.

### The line is "derived" vs "copied" — not the API call

| Tool | Where the position comes from | Publish? |
|---|---|---|
| **Link to All Sites** | **Revit** (default "site dialog" method, 1.2.0.0) — Revit places the copy from its own Location and Site dialog; **or Derived** (computed fallback) — from site transforms by formula | ❌ **Banned.** A formula bug rewrites real files. The site dialog method gets NAMED sites without publishing; the computed fallback reads `<Not Shared>`; accepted. |
| **Sync Link Coords** | **Copied** — `GetTotalTransform()` off an AR instance a human placed through the UI | ✅ **Allowed, gated** (v2.2). What it publishes is the architect's own coordinate, and AR is the authority for it. |

v2.0 removed publishing from **both** tools after the corruption. That over-corrected:
Sync Link Coords never had the arithmetic bug (`_compute_transform` lived only in
`Place Link All Coords/plac_window.py`). What actually made *its* publish unsafe was
three separate defects, all now fixed:

1. **Mirrored AR placements produced unmirrored instances**, whose wrong position was
   published as the site definition. Fixed in v2.1 — mirrors are reproduced, and
   `verify_placement` compares handedness.
2. **`_get_linked_doc` matched documents by bidirectional title substring**, so
   `…-EL-000002` matched `…-EL-0000021` and `PublishCoordinates` got a `ProjectLocation`
   from the wrong document. Use `link_doc_for_type` — never title matching.
3. **The failure preprocessor called `DeleteWarning` on everything**, eating Revit's own
   "the coordinate system of the linked file will be changed" prompt. Use
   `LoggingFailuresPreprocessor` — never bulk-resolve.

**If you restore or extend publishing anywhere, keep all four gates** (see
`publish_shared_sites` in Sync Link Coords): verified placements only, non-mirrored only,
site names that already exist in the target file only, and an explicit confirmation
naming the file being written.

**Mirrored placements and shared sites — the old rule here is contradicted (observed
2026-11-27, `pending test`).** This section used to say a `ProjectLocation` is rigid and
cannot express a reflection, so a mirrored placement can never carry a shared site. On
the live AR federated file (Revit 2024.2), **92 of 268** link copies are MIRRORED and
still carry a named site (typically the B unit = the A unit mirrored), and placing those
sites through Revit's own Location and Site dialog reproduces the mirror; the 4-point
`project_location_transform` of those sites is reflected too. So a site CAN carry a
reflection. Until someone confirms how such a site was created, keep Sync Link Coords'
"non-mirrored only" publish gate — this observation does not license publishing a
mirrored placement.

Where publishing is declined or unavailable, the only API placement reads
**`<Not Shared>`** (`RevitLinkInstance` has no `LinkCoordinateSystemLocation`, and
`Transaction(linked_doc, ...)` throws). **But there is a non-writing route to a NAMED
site** (Link to All Sites 1.2.0.0, see `plac_site_dialog.py`; traps in `LESSONS_LEARNED.md`):
`RevitLinkInstance.Create(doc, type_id, ImportPlacement.Shared)` opens Revit's
"Location and Site" dialog, exactly as linking "Auto - By Shared Coordinates" by hand
does; a background thread picks the site (`LB_SETCURSEL` + `WM_COMMAND/LBN_SELCHANGE`
— UI Automation's `Select()` does NOT register) and presses OK. Revit places and names
the copy; nothing is written to the linked file (sites identical before/after, Save
shows no "Location Position Changed"). Never automate that dialog's Duplicate / Rename /
Delete, nor the Properties Shared Site dialog's Publish / Record / Acquire.

### Use `lib/bainona/links.py` — never hand-roll this again

| Function | Returns | Notes |
|---|---|---|
| `project_location_transform(proj_loc)` | `Transform` | project → shared. Probes `GetProjectPosition` at 4 points; **never** reconstruct it from `ProjectPosition.Angle` — the sign convention is a trap that cost a live corruption |
| `site_transforms(host_doc, linked_doc)` | `([(name, Transform)], [(name, err)])` | one link-internal → host-internal transform per site |
| `link_doc_for_type(doc, link_type_id)` | `Document`/`None` | via `GetLinkDocument()`, then by PATH. Never by title substring — `APT-A` matches `APT-A10` |
| `apply_transform(doc, inst, target, label, allow_mirror=False)` | — | move + rotate about Z. **Raises** on a reflected target unless `allow_mirror=True`, which mirrors first and then aligns |
| `mirror_instance(doc, inst, label)` | — | mirror in place about a vertical plane through the instance's own origin; raises if `CanMirrorElements` says no |
| `is_reflected(transform)` | `bool` | `HasReflection`, falling back to `Determinant < 0` |
| `verify_placement(inst, target)` | `(ok, d_origin, d_angle)` | read back and compare; **compares handedness too** — without it a mirrored and an unmirrored placement match whenever their `BasisX` lines up. Roll back on `not ok` |
| `transform_angle_degrees(transform)` | `float` | rotation about Z, degrees |
| `LoggingFailuresPreprocessor(output)` | class | logs failures; **never** `DeleteWarning`/`ResolveFailure` in bulk — that is what hid Revit's own guard-rail |

### `lib/bainona/site_snapshots.py` — read, save and diff shared sites (`pending test`)

Read-only. Opens no Transaction and writes nothing to any Revit document; the only files
it writes are CSVs. Shared by Site Audit (`lm_audit.py`) and Sync Link Coords' auto-snapshot.
New module, so a **full Revit restart** is needed. Never add a Revit write path here.

| Function | Returns | Notes |
|---|---|---|
| `collect_targets(host_doc)` | `[AuditTarget]` | "This model" first, then every loaded non-nested link; `.name` is the Document label, `.resolve()` the Document |
| `read_site_rows(label, doc)` | `[row]` | one row per `ProjectLocation`, positions from `project_location_transform`; an unreadable site becomes a row with its error in Status |
| `write_csv(path, rows)` / `read_csv(path)` | — / `[row]` | UTF-8; `read_csv` raises `ValueError` on a wrong header or a non-numeric value in an OK row |
| `snapshot_dir()` / `save_snapshot(rows, name_hint, tag)` | path | `%APPDATA%\Bainona\site_snapshots`; Sync Link Coords calls it before and after a publish |
| `diff_rows(before, after, expected=None)` | `SiteDiff` | changed / added / removed / unreadable; `expected` names the sites a run was allowed to change |
| `print_diff(output, diff, before_name, after_name)` | — | prints only what differs, cells as `before -> after  (+delta)` |

---

## Link Manager — Current State (v1.3.0.0, was v1.4)

Files: `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Link Manager.pushbutton/`

- `script.py` — data collection, action dispatch (`_do_reload`, `_do_unload`, `_do_remove`, `_do_change_workset`, `_do_change_worksets`, `_do_change_levels`, `_do_set_pinned`, `_do_repath`, `_export_report`); both workset paths share the one-transaction writer `_write_worksets`
- `lm_window.py` — `LinkData` (Id, Name, Status, PathStatus, Path, InstanceCount, Level, OriginalLevel, Workset, OriginalWorkset, Attachment, Pinned, SourceSize, SourceModified, AvailableLevels, AvailableWorksets) + `OA_LinkManagerWindow`
- `rp_window.py` — `RepathRow` + `OA_RepathWindow` (Bulk Repath sub-dialog; pure-Python find/replace preview, no Revit writes)
- `lm_audit.py` — `run_site_audit(doc, output)`: the Site Audit entry point (Audit sites / Compare with a saved table). Read-only; it runs from `script.py` AFTER the window closes, and the dispatch branch returns early like `export`. Needs the shared `lib/bainona/site_snapshots.py`
- `LinkManagerUI.xaml` — 1500×640 window · `RepathUI.xaml` — repath sub-dialog

DataGrid columns: Select · Link Name · Status · Attachment · Path Status · Instances · Level (editable ComboBox) · Workset (editable ComboBox) · Pinned · Source Size · Source Modified · Path

Actions: Reload (selected) · Reload All · Unload · Remove (with confirm) · Set Workset (toolbar ComboBox — one target for all ticked links) · Apply Worksets (per-row grid edits, each link to its own workset, one transaction, no confirm) · Apply Levels (with confirm) · Pin All · Unpin All · Repath (dry-run preview then per-link `LoadFrom`) · **Site Audit** (read-only; ignores ticks; `result_action == 'site_audit'`) · Export (CSV / branded HTML)

Level is read via `FAMILY_LEVEL_PARAM` first, then falls back to nearest level by Z elevation.
Workset is read from, and written to, the link INSTANCES (`ELEM_PARTITION_PARAM`); the
`RevitLinkType` element keeps its own workset. Worksets are collected before the rows are
built so each row's dropdown carries the full user-workset list.
Workset picker and the Apply Worksets button are hidden automatically on non-workshared documents.
Repath skips cloud / RSN / BIM 360 links and only writes paths that resolve on disk.

Backlog (in `script.py` TODO):
- Add CAD / IFC / PDF / Image links
- Path Type column (Absolute / Relative / Server)

---

## Docs site (mkdocs, `docs-site/`)

Styled in the same Field Atlas Blue theme as the tool windows (`docs-site/stylesheets/extra.css`
maps the OAColors tokens onto Material's variables; light + slate). Build locally with the venv in
`%LOCALAPPDATA%\Bainona\docs-venv` (`mkdocs build` / `mkdocs serve`). GitHub Pages is off for this
private repo, so the site is only viewed locally for now.

**Tutorial videos are NOT in git.** pyRevit clones the whole repository (every branch, gh-pages
included) on each install and update, so committed video would land on every office PC. They live
in the release `docs-media` of the PRIVATE repo
[`omarabdelazizeng-sketch/Bainona-EG-media`](https://github.com/omarabdelazizeng-sketch/Bainona-EG-media)
(moved there 2026-12-02 so they stay private when this repo is public) as `<tool>--<file>.mp4`;
`python dev-scripts/fetch_docs_media.py` downloads them (needs `gh` access to that repo) into the
git-ignored `docs-site/assets/videos/<tool>/`. That repo is also the team **video studio**: videos are
MADE there, from its house template and its `bainona-video` Claude skill (Field Atlas Blue intro,
section cards, English captions, real Revit footage on a test copy, one clip per section + full
video). Make or edit tutorial videos in a clone of it, not here.
**Before this repo is made public**, the old `docs-media` release of THIS repo (same 8 Sheet Studio
clips, kept only until PR #208 merged) must be deleted by Omar or with his OK:
`gh release delete docs-media --repo omarabdelazizeng-sketch/Bainona-EG --yes`. Making the repo public
with that release still there publishes the videos.
Posters (`.jpg`) are committed. Embed with raw `<video src="@site/assets/videos/...">` — the hook
`docs-hooks/site_paths.py` makes `@site/` relative per page (the Arabic copy is one folder deeper).
To add a button's videos: upload them to the media repo's `docs-media` release with that naming
(`gh release upload docs-media <files> --repo omarabdelazizeng-sketch/Bainona-EG-media`), then embed. If the site
goes online, deploy with `actions/deploy-pages` (no gh-pages branch) and fetch the videos in CI.

---

## How to Reload the Extension in Revit

**pyRevit tab → Reload** (or Ctrl+F5 if the keyboard shortcut is configured).

- **A tool's own bundle files** — `script.py`, `*_window.py`, and the bundle's
  `.xaml` — take effect immediately after a Reload. `OAStyles.xaml` too (it's
  re-read from disk each run).
- **Shared `lib/` modules** — `lib/bainona/wpf.py` (`OABaseWindow`),
  `lib/oa_utils.py`, `lib/bainona/errors.py`, etc. — do **NOT** refresh on a
  Reload. IronPython imports them once and caches them in `sys.modules` for the
  whole Revit session, so a Reload keeps running the OLD code. After editing
  anything under `lib/`, do a **full Revit restart** (close Revit completely,
  reopen) before verifying. Never conclude a shared-lib change "didn't work"
  from a Reload-only test.

---

## Test BEFORE merge — the Revit bench (owner's rule, 2026-12-02)

**Every change is tried in Revit before it is merged, from any account and any chat.**
Never merge tool code so that it can be tested; merge it because it was tested.

pyRevit loads Bainona from this repo's **main checkout** (`D:\Dev\repos\Bainona-EG` on
Omar's PC — the first entry of `git worktree list`). That folder is the **Revit bench**:
whatever commit it has checked out is what Revit runs. Work happens in worktrees.

**Run `revit_bench.py` from your worktree, never from the bench folder.** The bench may be
on an older branch that does not have the script yet, so `py -3 dev-scripts/revit_bench.py`
typed inside `D:\Dev\repos\Bainona-EG` can fail with "file not found". The script finds the
bench by itself from any worktree of the repo.

1. Build in a worktree, **commit**, push, open the PR. CI `checks` + CodeRabbit run.
2. Put it on the bench, from your worktree: `py -3 dev-scripts/revit_bench.py <branch>` (detached checkout of
   the branch's commit; refuses if the bench has tracked edits; says Reload vs full restart).
3. Omar (or Claude, live — see `bainona-live-test`) tests in Revit on a copy of a model.
4. **Works →** in the SAME PR bump the tool version (`pending test` → confirmed `c`/`v`,
   both files), then merge, then (still from the worktree) `py -3 dev-scripts/revit_bench.py main`.
   **Fails →** fix in the worktree, commit, push, run step 2 again (the next attempt's
   commit bumps `b`). Nothing broken reaches `main`.

- Changes with nothing to test in Revit (docs, CI, dev-scripts) merge on green checks.
- Put the bench back on `main` when testing is done: Revit runs the bench branch for
  every model opened, real projects included.
- Colleagues whose pyRevit uses a pyRevit-installed clone use `test-branch.bat <branch>` /
  `test-branch.bat main` instead (same idea, that clone is their bench).
- The step-by-step for agents is the repo skill `.claude/skills/test-in-revit/SKILL.md`.

---

## Agent Commands (Claude Code Slash Commands)

Slash commands live in `.claude/commands/`. Invoke them by typing `/command-name`
in the Claude Code prompt bar.

| Command | Purpose |
|---|---|
| `/new-tool` | Scaffold all files for a new pushbutton from a description |
| `/plan` | Planning agent — challenges an idea before you write code |
| `/debug` | Systematic IronPython/WPF debug workflow |
| `/pr` | Prepare commit message, CHANGELOG entry, and PR description |

---

## Versioning

There are TWO unrelated version numbers. Do not mix them up.

### Extension version (whole repo) — `VERSION.md`

`VERSION.md` holds the current extension version string (e.g. `1.35.0`).
`CHANGELOG.md` holds the running release log.

Increment rules (semver, extension-wide only):
- Patch (x.x.1) — bug fixes, icon swaps, text changes
- Minor (x.1.0) — new tool added, existing tool with new features
- Major (1.0.0) — breaking architectural change, full refactor

Update both files as part of every PR via the `/pr` command. `/pr` never
touches a tool's own version (next section).

### Tool version — `x.c.v.b` (each tool has its own)

Owner's rule, set 2026-10-14 after every tweak was bumping `.1`. A tool's version
records what has been **proven in Revit**, not how many times the code was edited.

| Part | Meaning | Bumps when | Resets |
|---|---|---|---|
| `x` | Main version | a very major redesign only | `c`, `v`, `b` to 0 |
| `c` | Feature | a NEW feature has been tested and works in Revit | `v`, `b` to 0 |
| `v` | Fix | a fix to an existing feature is confirmed working (debugging succeeded) | `b` to 0 |
| `b` | Failed attempt | an attempt at a fix/feature did not work, as reported by the owner | nothing |

How it runs in practice:

- **The version only moves on an outcome.** Shipping untested code never bumps it.
- **A code PR leaves the number as it is** and adds a Last Updates line headed
  `pending test` instead of a version, in BOTH `bundle.yaml` and `script.py`'s
  `__doc__`, so the tooltip still identifies the code that is loaded.
- **The outcome bumps it, in the same PR.** Code is tested on the Revit bench
  before merge (see "Test BEFORE merge"), so once the owner confirms, that same
  PR (with the `LESSONS_LEARNED.md` entry) raises `c` for a new feature or `v`
  for a fix, zeroes the lower parts, and turns the `pending test` line into the
  new version's line — then it merges. (Before 2026-12-02 this was a follow-up PR.)
- **A failure bumps `b`**, in the PR of the next attempt, together with its new
  code (that PR's line is `pending test` again). `b` counts failures since the
  last confirmed version. The confirmed fix after two failures: `1.3.1.2` is
  pending, the owner confirms, it becomes `1.3.2.0`.
- **Always write four parts** in both files, identical strings (`validate.py`
  compares them exactly).
- **An old two-part version is never padded with zeros** (`2.9` is NOT `2.9.0.0`).
  A tool that still carries one is re-versioned by REPLAYING its Last Updates
  log under this rule: each confirmed feature = `c`, each confirmed fix = `v`,
  each failed attempt = `b`, the first release = `1.0.0.0`; refactors and
  same-day build-up move nothing. The result can be lower than the old number,
  and that is correct. Every versioned tool was replayed on 2026-10-14 (Sync
  Link Coords' old v2.9 = `1.3.1.0`; the others are in the status table above,
  each row with its old → now mapping); a tool's log keeps the old label as
  "(was vN.N)" because CHANGELOG, the PRs and TEST_CASES.md still use it. A
  release the repo or memory marks as never confirmed in Revit (RampBuilder
  v6.0, Batch SP Import v2.0, the July 2026 Sheet Creator / Sheet Manager /
  Position Crop / Match Title batch) is replayed as a `pending test` line and
  does NOT move the version, which stays at the last confirmed release. Batch
  SP Import was versioned late, on 2026-10-26 (1.0.0.0). The 15 Renamers carry
  no version and stay that way until one is added deliberately.
- **A new tool starts at `1.0.0.0`**, `pending test` until its first Revit run
  passes.

### A tool's own version lives in TWO places — bump both

`script.py`'s `__doc__` header **and** the bundle's `bundle.yaml` tooltip each
carry `Version = x.c.v.b`. The tooltip is the only one the user ever reads, and it
is the one that gets forgotten.

An audit on 2026-09-21 found four tooltips behind their code: Sheet Manager
(3.0 vs 4.4), Sheet Creator (1.0 vs 2.4), Link to All Sites (3.1 vs 3.3) and
Panel Load Bridge (1.0 vs 2.0). The Panel Load Bridge one was the real damage —
its How-To still told the user to hand-build a template DP, which v2.0 had
removed, so anyone following the tooltip was doing work the tool no longer read.

Two rules follow:

- Bumping a version means editing `script.py` **and** `bundle.yaml`.
- When a release changes the **workflow**, rewrite the tooltip's How-To, not
  just its version number.

Note also that the ribbon tooltip is a **cached string** — it survives a pyRevit
Reload and a full Revit restart, so it can never prove which code is loaded.
Only a tool that prints its own version and file path at run time can (see
Link to All Sites v3.3).

---

## Branch & PR Naming

Always branch from `main`; merge back via PR only; never commit directly to
`main`. **One branch per cohesive effort** — a multi-phase feature stays on a
single branch (e.g. Link Manager v1.2 was one branch across Phases 0–D).

### Branch name: `<type>/<scope>-<short-description>`

- **`<type>`** — `feature` (new tool / feature), `fix` (bug fix), `refactor`
  (internal restructure, no behavior change), `docs` (documentation only).
- **`<scope>`** — the tool's kebab name, or the shared module when the change is
  cross-cutting. **Name by where the change LIVES, not where the symptom
  appeared.** Example: the maximise bug was reported on View Manager but fixed
  in the shared base window, so it is `fix/wpf-maximize-workarea`, *not*
  `fix/view-manager-…`.
- **`<short-description>`** — 2–4 kebab words. For a `feature` that targets a
  version, put the version here (`feature/link-manager-v1.2`).

Examples:
```
feature/link-manager-v1.2      → feature effort (include target version)
fix/link-manager-repath-crash  → bug inside one tool
fix/wpf-maximize-workarea      → cross-cutting fix in shared code
docs/link-manager-v1.1-tooltip → docs only
```

### Scope vocabulary

- **Tools** → the kebab form of the tool folder name: `link-manager`,
  `view-manager`, `sheet-manager`, `sheet-layout`, `clash-openings`,
  `family-reloader`, `tread-numbers`, `renamer`, `legends`,
  `standards-manager`, `sync-link-coords`, `views-from-levels`, etc.
- **Shared modules** (for cross-cutting changes) → `wpf` (`lib/bainona/wpf.py`,
  `OABaseWindow`), `oa-utils` (`lib/oa_utils.py`), `oastyles`
  (`lib/OAStyles.xaml`), `errors` (`lib/bainona/errors.py`).

### PR & commit titles — same scope, conventional-commit form

`<type>(<scope>): <what changed>` — e.g. `fix(wpf): taskbar-aware maximise`,
`feat(link-manager): bulk repath with dry-run preview`. Branch scope == commit
scope == PR scope, so the branch list and the PR list read the same way.

### Announce the name first

When starting a fix or feature, state the proposed branch name and PR title
**before** writing code, so it can be renamed before anything lands.

---

## Automated Validation (pre-Revit)

Run before committing to catch crashes-before-load without opening Revit:

```
python dev-scripts/run_checks.py     # full gate: validator + Ramp Builder suites
python dev-scripts/validate.py       # validator only
```

The validator checks: Python 2.7 syntax, f-strings, bare `except` (warning),
`rpw` imports, wildcard imports, missing `icon.png` per pushbutton, an
unquoted `\n` in a `title:`, and **a tooltip-vs-script version cross-check**.

That last one exists because of the audit above: when a tool carries a version
in both `script.py` and `bundle.yaml`, the two must agree, or the gate fails.
Versioning stays opt-in — 15 of 40 pushbuttons carry no version at all and are
skipped — but a tool versioned in only one of the two files raises a warning,
because nothing can be cross-checked against it.

**CI runs the same gate on every PR to `main`** (`.github/workflows/checks.yml`, job `checks`,
on `windows-latest` so the WPF render checks run too). A new test file must be added to `CHECKS`
in `run_checks.py` or CI never runs it. Contributor workflow, CodeRabbit review and code-owner
approval are described in `CONTRIBUTING.md`; CodeRabbit's rules live in `.coderabbit.yaml`.

Neither script starts Revit. Passing the gate says nothing about Revit API,
WPF, transaction or model-writing behaviour; see `docs/repository-health.md`
for what a model-writing change still owes.
