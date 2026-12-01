# View Manager tabs — verification evidence

The implementation stays on `feature/view-manager-tabs`, tool version
`1.1.1.0`, with a matching pending-test entry and How-To in the tooltip and
script. No commit, branch switch, production Revit run, save, or sync was made.

## Verification status

- Dedicated `dev-scripts/test_view_manager_tabs.py`: **27 tests passed**.
- Repository validator: passed, including IronPython syntax and version checks.
- All four tabs rendered at 1200 × 700 in both themes and were visually inspected.
- Full repository gate: **Summary: 35 passed, 1 failed**; see
  [run-checks.log](run-checks.log).
- The sole failure is the existing real AutoCAD integration case in
  `test_autocad_post.py:349`. AutoCAD 2027 Core Console exits 1 before its
  preparation script. Its `acad.err` says `FATAL ERROR: Problem with setting up
  current profile.` No AutoCAD/Sheet Studio code or test was changed or bypassed.
  The full zero-failure gate still needs a working AutoCAD profile in the test
  environment. The generated root `acad.err` and `Microsoft/` artifacts are
  removed after verification; the diagnostic is retained here.
- Revit acceptance remains pending: native setters, worksharing, template
  copy/delete dependencies, custom link display and undo must be exercised in
  a disposable project copy using the tool's TEST_CASES.md.

## Renders

These use the actual `ViewManagerUI.xaml` and the repository's
`dev-scripts/render_xaml.ps1`, with the illustrative rows in
[sample-data.json](sample-data.json). They are offline layout evidence, not a
capture of live Revit or executed transfers. The renderer strips Python event
handlers; model-dependent source/level lists, active-tab Apply labels and status
counts are populated at runtime and may be blank/default in these PNGs.
The range grid uses horizontal scrolling for its eight plane fields.

| Tab | Light | Dark |
|---|---|---|
| Views | [PNG](renders/views-light.png) | [PNG](renders/views-dark.png) |
| View Templates | [PNG](renders/view-templates-light.png) | [PNG](renders/view-templates-dark.png) |
| Template Transfer | [PNG](renders/template-transfer-light.png) | [PNG](renders/template-transfer-dark.png) |
| View Range | [PNG](renders/view-range-light.png) | [PNG](renders/view-range-dark.png) |

Example from the repository root (repeat `-Tab 0` through `3` and both themes):

```powershell
powershell -NoProfile -STA -File dev-scripts/render_xaml.ps1 `
  -Xaml "Bainona-EG.extension/Bainona.tab/Views.panel/Column2.stack/View Manager.pushbutton/ViewManagerUI.xaml" `
  -Theme dark -Tab 3 `
  -SampleData docs/mockups/view-manager-tabs/sample-data.json `
  -Out docs/mockups/view-manager-tabs/renders/view-range-dark.png
```

No PowerShell execution-policy or security setting was changed during rendering.
