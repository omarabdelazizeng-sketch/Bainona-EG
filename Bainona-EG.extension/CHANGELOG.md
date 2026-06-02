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
### Fixed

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
