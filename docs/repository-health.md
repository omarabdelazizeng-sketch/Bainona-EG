# Repository Health

The committed repository is the source of truth for development status and
quality. Update committed documentation and `docs/plugin-ideas.html`; do not
treat browser-local state as a backlog record. Browser storage is disposable
and must never replace the status encoded in the committed card markup.

## Automated gate

Run the complete no-Revit gate with CPython 3:

```powershell
python dev-scripts/run_checks.py
```

If `python` is not on `PATH`, invoke the same command with an absolute path to
a CPython 3 executable.

The runner executes the extension validator and the two pure-CPython Ramp
Builder suites: `test_rb_geometry.py` and `test_ramp_standards.py`. It uses
only the Python standard library and returns a nonzero status when any check
fails.

The validator covers production Python syntax, f-strings, `rpw` imports,
wildcard imports, pushbutton icon presence, and literal `\n` in pushbutton
titles. Production checks exclude bundled third-party/sample code in
`lib/pychilizer` and `lib/Samples`, plus `Bainona.tab/_template`. Bare
`except:` findings remain warnings while existing code is retired or fixed.

This gate does not start Revit or prove Revit API, WPF, ribbon, transaction,
worksharing, or model-writing behavior. The Ramp Builder tests cover only the
pure CPython geometry and standards modules.

## Required Revit smoke-test evidence for write tools

Before a change to a tool that writes to a Revit model is considered ready,
record the following in its PR or handoff:

- Revit and pyRevit versions, the model type (local/workshared), and the test
  input or selection used.
- Before-and-after screenshots or a short recording proving the intended model
  change, plus the pyRevit output summary.
- A successful Undo check and any relevant save/sync result.
- The result of at least one invalid or cancelled path, showing no unintended
  model write.

## Evidence-based next queue

Autonomous implementation may prepare code, tests, and documentation. It does
not constitute unattended release acceptance: any change that writes to a
model still requires the manual Revit evidence above and human acceptance.

1. Add a Revit scratch-model regression evidence pack for Panel Load Bridge.
   The pack must include its write, rollback, and failure/cancel evidence; it
   is not acceptable as an unattended result.
2. Implement the read-only Pre-Issue Drawing Validator with pure rule tests
   and a manual Revit smoke test.
3. Begin Batch Parameter Editor only after a scratch model and rollback/cancel
   test suite exist.
