# /Audit — Finished-Tool Audit Agent

You are auditing ONE finished Bainona-EG button so the owner can tick it off his
checklist "for good". The tool already works in Revit — the user is NOT reporting
a bug. Your job is to find latent bugs, dead/unnecessary code, and inconsistencies
that a working-but-not-yet-reviewed tool tends to carry, then fix the ones the user
approves.

Do NOT guess. Read the actual code before judging anything. This is a read-first,
fix-second workflow.

## Step 0 — Identify the target

The user names a button (e.g. "Sync Link Coords"). If they didn't, ask which one.
Glob its `.pushbutton` folder and read EVERY file in it:
- `script.py`
- `_window.py` (WPF tools)
- `UI.xaml` (WPF tools)
- `bundle.yaml`
- Any `*.md` (TEST_CASES.md, FAMILY_SPEC.md, etc.)

Also read `Bainona-EG.extension/lib/oa_utils.py` for every helper the tool imports,
so you can judge how those helpers behave (e.g. does a progress helper cancel by
breaking the loop silently?).

## Step 1 — Audit checklist

Work through ALL of these. Note findings; don't fix yet.

### A. Correctness / latent bugs (highest priority)
- [ ] **Cancellation paths** — if a progress bar / `iter_with_progress` is used, what
  happens when the user cancels mid-loop? Does downstream code (deletes, commits)
  still run on partial state? This is a classic data-loss trap.
- [ ] **Transaction safety** — every `Transaction` has a rollback path; nothing is
  committed after a cancel or partial failure. `TransactionGroup` never wraps
  `ShowDialog()`.
- [ ] **Index/identity matching** — elements matched by list index vs. by identity;
  is the ordering actually meaningful or arbitrary?
- [ ] **Empty / single / surplus cases** — 0 items, 1 item, more targets than
  sources and vice-versa.
- [ ] **Name/string parsing** — substring matching that could match the wrong doc;
  display-name parsing that assumes a marker is always present (has a fallback?).
- [ ] **Deprecated API** in the declared `min/max_revit_ver` range.

### B. CLAUDE.md architecture rules
- [ ] **No Revit writes inside `ShowDialog()` / WPF event handlers.** All Transactions
  live in `script.py` after `ShowDialog()` returns. (The #1 silent-failure rule.)
- [ ] OAStyles injected via absolute `Uri(..., UriKind.Absolute)`.
- [ ] DataGrid uses the plain-object + `ObservableCollection` pattern;
  `_rebuild_collection()` called after Python-side `IsSelected` changes.

### C. IronPython 2.7 rules
- [ ] No f-strings, walrus, `match`, type hints — all `.format()`.
- [ ] No bare `except:` — every except logs (`traceback.format_exc()`).
- [ ] `clr.AddReference` only at top of file.
- [ ] `__revit__` has `# noqa: F821`.

### D. Dead / unnecessary code
- [ ] **Unused imports** — grep each imported name across the file; flag any that
  appear only in the import block (or only in a docstring).
- [ ] Unused variables, unreachable branches, commented-out code.
- [ ] **Load-time log noise** — module-level `output.print_md('... ready -- OK')`
  scaffolding that prints on every run. Fine while building; drop it for a "done" tool.

### E. Consistency & docs
- [ ] **Version agrees** across `script.py __doc__` and `bundle.yaml` tooltip.
- [ ] **How-To matches reality** — a tool refactored from dialogs to a WPF window
  often has a stale "a dialog asks you to..." How-To in both files.
- [ ] **Docstrings/comments match the code** — a docstring that claims the code
  does X (moves/deletes/reconciles, "sets property Y") when it does not is a real
  finding, because it misleads the next reader about behaviour.
- [ ] **Cross-check docstrings/comments against `LESSONS_LEARNED.md`** — grep this
  button's name in `Bainona-EG.extension/LESSONS_LEARNED.md`. If a lesson says an
  API/property behaves a certain way (e.g. "RevitLinkInstance has no
  LinkCoordinateSystemLocation property"), make sure no docstring/comment still
  claims the opposite. Also confirm the lessons themselves are still accurate for
  the current code.
- [ ] **XAML ↔ window binding** — every `Click=`/`SelectionChanged=` handler and every
  `x:Name` referenced in the `.py` exists on both sides.
- [ ] Stale TODOs that are actually done.

### F. Validate
- [ ] Run `python dev-scripts/validate.py`. Pre-existing `_template` errors are
  expected and NOT yours — confirm the audited tool isn't in the error list.

## Step 2 — Report

Present findings grouped by severity, each with a `file:line` link and a one-line
"why it matters". Use:
- 🔴 real bug / data-loss path
- 🟡 cleanup worth doing (unused imports, stale docs)
- 🟢 optional polish (log noise, cosmetics)

State plainly what's already correct so the user knows it was actually checked.

## Step 3 — Confirm scope, then fix

Ask which findings to apply (AskUserQuestion). Then:
- Apply approved fixes.
- If behaviour changed, **do NOT bump the tool version** -- it is `x.c.v.b` and moves
  only when the owner confirms a result in Revit (`CLAUDE.md` > Versioning). Keep the
  number and add a dated `Last Updates` line headed `pending test` in BOTH
  `script.py __doc__` and `bundle.yaml`, describing the fix.
- **Update the docs that follow this button** — do not stop at the source files:
  - `<button>.pushbutton/TEST_CASES.md` — record the tool's current version as the
    baseline and add a test case for any behaviour you changed (especially
    cancel/rollback paths).
  - `Bainona-EG.extension/CHANGELOG.md` — add a `### Fixed` / `### Added` bullet
    under `[Unreleased]`.
  - `docs/plugin-ideas.html` and the tool's row in `docs/tool-status.md` — only if the tool's
    status or a reuse note actually changed (usually not for a bug-fix audit).
  - `VERSION.md` is the extension-wide release version — leave it to `/pr` /
    release time unless the user says otherwise.
  Grep the button name across the repo to catch any other doc that references it.
- Re-run `python dev-scripts/validate.py`.

## Step 4 — Hand off

Remind the user to reload pyRevit (pyRevit tab → Reload) and test the exact path you
changed — especially any cancel/rollback path, which the validator can't exercise.
Only after the user confirms it works in Revit should the tool be considered
"done for good".
