# Model Cleanup preview renders

Generated from the production `ModelCleanupUI.xaml` by `dev-scripts/render_model_cleanup.ps1`, which calls the existing `render_xaml.ps1`. Sample templates/counts are synthetic, not a live model. The renderer replaces only preview content and confirmation state; event logic is covered separately with detached handler tests.

| State | Light | Dark |
|---|---|---|
| Unticked, disabled Delete | [light-normal.png](renders/light-normal.png) | [dark-normal.png](renders/dark-normal.png) |
| One selection, exact DELETE | [light-delete-typed.png](renders/light-delete-typed.png) | [dark-delete-typed.png](renders/dark-delete-typed.png) |

All four images were opened for visual review. Full shared-renderer parsing also runs in the repository gate. WPF rendering does not establish IronPython binding, actual Revit model usage or deletion behaviour; see the live acceptance cases.

Verification on 2026-11-22: [Model Cleanup tests](model_cleanup_tests.log) — 34 passed. [Repository gate](run_checks.log) — `Summary: 36 passed, 1 failed`. The sole failure is the existing live AutoCAD test, with [captured sandbox error](autocad-sandbox-error.txt): `Problem with setting up current profile.` This is the exception permitted by the task; no checks were disabled or changed for it. Unchanged Merge & Purge tests and all three WPF suites passed. Generated root `acad.err` and `Microsoft/` were removed after capturing the evidence.
