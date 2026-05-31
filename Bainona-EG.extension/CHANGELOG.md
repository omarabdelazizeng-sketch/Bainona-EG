# Changelog

All notable changes to Bainona-EG are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [Unreleased]
### Added
### Changed
### Fixed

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
