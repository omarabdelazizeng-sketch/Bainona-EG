# Verification — 22 November 2026

Implementation remains uncommitted on `feature/merge-purge-styles-v1`.
Tool version: 1.0.0.0, pending live Revit acceptance.

| Check | Observed outcome |
|---|---|
| `python dev-scripts/test_merge_purge.py` | 28 tests passed: pure decisions, stateful fake Revit actions, detached confirmation handlers. |
| `python dev-scripts/run_checks.py` | **Summary: 35 passed, 1 failed**. All checks except the existing real AutoCAD console integration test passed. |
| New-tool validator / panel count | Passed through the full gate. Template count increases only from 20 to 21. |
| Shared WPF suites | `test_chamfer_buttons.ps1`, `test_render_all_xaml.ps1`, `test_sheet_studio_wpf.ps1` all passed. |
| New window renders | Inspected light/dark normal state and light/dark warning/confirmation state at minimum size. No clipped static labels or warning text observed. |
| Metadata / icon | Matching How-To and Last Updates in tooltip and script docstring; version 1.0.0.0 in both. PNG dimensions verified as 32 x 32. |
| Live Revit | Not run. Use the button's 13-case `TEST_CASES.md` on a disposable project copy. |

The full gate is **not green**. The failure is
`TestRealAutoCADExecution.test_real_run_clean_viewports_and_outside_entities`
at `dev-scripts/test_autocad_post.py:349`: the existing AutoCAD 2027 preparatory
process exits with code 1 before its test script executes. A separate startup
probe, also on a temporary DWG copy, returned:

```text
FATAL ERROR:  Problem with setting up current profile.
```

A process-local APPDATA/LOCALAPPDATA probe gave the same error. A temporary
`/isolate` profile probe timed out after 35 seconds. No source DWGs, AutoCAD
security settings, or unrelated tools/tests were changed. This external startup
failure must be resolved before the normal full gate can report zero failures.

The generated workspace `acad.err` and `Microsoft/Windows/PowerShell/ModuleAnalysisCache`
were removed; the empty Microsoft directory chain was removed without a recursive
delete. These artifacts are not delivered.

The new stack intentionally lists the separately developed Model Cleanup button.
Until that branch is merged, the single-child stack does not render a ribbon
button. This is expected and is not a tested live ribbon result.
