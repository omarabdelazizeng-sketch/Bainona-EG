# Merge & Purge Styles renders

Real WPF renders of the production XAML, using the repository's
`dev-scripts/render_xaml.ps1` loader and shared Field Atlas Blue resources.
Fixtures are illustrative; they are not model data or evidence of Revit binding.

- `renders/light.png`, `renders/dark.png`: normal layout, 1180 x 840 window.
- `renders/light-confirm.png`, `renders/dark-confirm.png`: staged line-pattern
  warning and armed destructive action at the minimum 1060 x 780 window size.

`render.ps1` reproduces all four. It fills detached sample state, writes temporary
snapshot XAML/JSON, invokes the shared renderer, and removes the temporary files.
It does not change the production markup or execution policy. Its AST invocation
matches the WPF checks in `run_checks.py` for machines that block `-File`.

Inspect the PNGs for full headers, action labels, plan columns and wrapped
warning/confirmation text in both themes. Live IronPython handlers and bindings
still need the button's `TEST_CASES.md` acceptance run.
