# Repository Health

The committed repository is the source of truth for development status and
quality. Update committed documentation and `docs/plugin-ideas.html`; do not
treat browser-local state as a backlog record. Browser storage is disposable
and must never replace the status encoded in the committed card markup.

`plugin-ideas.html` still remembers status locally so it stays usable as a
board, but under a namespaced key (`bec_plugin_ideas_v2`). The previous key was
indexed by card position, so stale browser state silently overrode corrected
markup. If committed card markup and a browser's saved state disagree, the
markup wins — clear site data for the page.

## Automated gate

Run the complete no-Revit gate with CPython 3:

```powershell
python dev-scripts/run_checks.py
```

If `python` is not on `PATH`, invoke the same command with an absolute path to
a CPython 3 executable.

The runner executes the extension validator, the two pure-CPython Ramp
Builder suites (`test_rb_geometry.py` and `test_ramp_standards.py`), and the
shared-coordinate suite `test_link_coords.py`, which runs the real
`lib/bainona/links.py` against the Revit fakes in `dev-scripts/revit_stubs.py`
(placement maths, mirrored placements, `verify_placement`). It uses only the
Python standard library and returns a nonzero status when any check fails.

CI runs the same command: `.github/workflows/checks.yml` executes
`python dev-scripts/run_checks.py` on ubuntu-latest for every push and pull
request, so every check must also work on Linux (no Windows-only paths, no
case-insensitive file names, explicit UTF-8 when reading files).

The validator covers production Python syntax, f-strings, `rpw` imports,
wildcard imports, pushbutton icon presence, unquoted `\n` in pushbutton titles,
and a tooltip-vs-script version cross-check (a tool that versions itself in
both `script.py` and `bundle.yaml` must give the same number in each;
versioning itself stays opt-in). Production checks exclude bundled third-party/sample code in
`lib/pychilizer` and `lib/Samples`, plus `Bainona.tab/_template`. Bare
`except:` findings remain warnings while existing code is retired or fixed.

This gate does not start Revit or prove Revit API, WPF, ribbon, transaction,
worksharing, or model-writing behavior. The Ramp Builder tests cover only the
pure CPython geometry and standards modules, and the link-coords suite covers
the shared-coordinate maths against fakes — it does not prove how Revit itself
mirrors, moves, or publishes a link instance.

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

## Delivery status and priority

The committed [delivery backlog](delivery-backlog.md) is the single
human-readable source for delivery status, priority, dependencies, acceptance
criteria, and unattended-delivery limits. Do not duplicate a separate queue
here or rely on browser-local state.
