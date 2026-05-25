# Changelog

All notable changes to Bainona-EG are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [Unreleased]
### Added
### Changed
### Fixed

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
