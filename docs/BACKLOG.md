# Bainona-EG — Per-Tool Backlog

Feature ideas pulled out of the tool tooltips (`script.py` docstrings) so the
button hover-text stays user-facing (Description + How-to only). Work these here
or convert them to GitHub Issues (`gh issue create` once `gh auth login` is set).

Last consolidated: 2026-06-02.

---

## Clash Openings
- True circular (cylindrical) void family for round MEP, instead of the square box.
- Model an actual lintel beam (currently flag-and-size only).
- IFC-linked MEP support.
- CAD / PDF link clash sources.

## Views From Levels
- Discipline column to set view discipline per row.
- Support Area Plans & Structural Plans.

## View Manager
- Sun Path, Far Clipping, Orientation columns.
- Project-info read-only columns (Author, Edited By, etc.).
- Per-row modified indicator (dot) via INotifyPropertyChanged.
- Full dark ComboBox ControlTemplate.
- `ResizeMode=CanResize` with a custom grip.
- Export / Import CSV.
- Save / Load V/S Sets.

## Sync Link Coords
- Batch mode for all disciplines in one run.
- Support mirrored flat types.

## Link Manager
- Add CAD / IFC / PDF / Image links.
- "Reload from…" with a file picker (LoadFrom).
- Bulk path find-and-replace for relocated servers.

## Family Reloader
- Progress bar / live per-project status during processing.
- Dry-run mode — report what would change without saving.

## Ramp Builder
- Draw ramps from two non-parallel lines.
