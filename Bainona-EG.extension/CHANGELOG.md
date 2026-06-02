# Changelog

All notable changes to Bainona-EG are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [Unreleased]
### Added
- **Template legend tools** — new `Template.panel/col3.stack` column with three
  WPF tools that auto-build template/standards legends (ported from the
  pyChilizer "Template" panel, rebuilt on the Bainona stack — no rpw/pychilizer):
  - **Annotation Legend** — sample + label for every Text Style, Line Style,
    Filled Region and **Dimension Style** (sample dimension with kept tick
    lines). Controls include/columns/title header/used-only, a user **label gap**
    and a label **text style (font)** picker.
  - **Symbol & Detail Catalog** — places one instance of every chosen annotation
    symbol / tag / detail component, grouped category → family → type. Category
    multi-select, group-by toggle, columns, label gap, optional auto-created
    Drafting view. (Merges pyChilizer List Project Symbols + List Detail Items.)
  - **Model Type Legend** — Walls **+ Floors, Ceilings, Roofs** as legend
    components (Legend view) or sample walls (Floor Plan), with optional layer
    build-up text, compact/spaced spacing, columns and used-only filter.
    (Generalises pyChilizer List Walls.)
- `bainona/legend.py` — shared helpers for the legend builders: mm→internal /
  length-display conversion, text-style lookup, view-scale factor, point pick
  with friendly alert, `place_label` (gap + bold + all-caps), and a
  `LayoutCursor` for vertical cascade with multi-column wrapping.
### Changed
- **Template panel renamers consolidated** — Model Renamer and Parameter Renamer
  merged into a single **Model & Parameter Renamer** (Shared/Project Params +
  Families + Worksets). The three renamers (Graphics · Model & Parameter · View)
  now share one `col1.stack` column. The legacy **Batch Renamer** moved to the
  panel root and is retained temporarily until the split buttons are verified.
- Standardized all renamer `bundle.yaml` files to one key set and order.
### Fixed
- **Renamer Review screen crashed** on SCAN — `lib/bec_rename_ui.py` referenced
  `DataGridHeadersVisibility` without importing it (NameError). Added the import.
- Removed leftover debug `TaskDialog` popup and `print` spam from the renamer
  run handler, and a stray debug `print` in View Renamer.
- Removed literal `\n` escapes that were showing in renamer button labels.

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
