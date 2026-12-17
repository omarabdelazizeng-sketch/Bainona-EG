# Links panel — shared coordinates detail and Link Manager state

Claude Code loads this file when it works in this folder. The hard rule itself is in the
root `CLAUDE.md` ("Shared Coordinates"); read this file too before touching
`lib/bainona/links.py`, `lib/bainona/site_snapshots.py` or any link placement code.

## The line is "derived" vs "copied" — not the API call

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
