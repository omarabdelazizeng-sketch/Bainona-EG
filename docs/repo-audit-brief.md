# Repo audit brief (for Codex, Antigravity or any coding agent)

Paste this whole file as the task. It is self-contained.

## Context

Bainona-EG is a pyRevit extension for Autodesk Revit: IronPython 2.7, WPF
(XAML), Revit API. Read `CLAUDE.md` at the repo root first. It is the project's
rulebook, and every rule in it applies to you.

Nothing here can be run in Revit by you. The only automated gate is
`python dev-scripts/run_checks.py` (CPython 3, no Revit).

## Network note (office PC)

The office network blocks GitHub's own addresses (140.82.x) but not its Azure
servers. If `git fetch` / `git push` time out on github.com:443, add
`-c http.curloptResolve=github.com:443:20.27.177.113` to the git command (no
config change), and put the account in the URL
(`https://omarabdelazizeng-sketch@github.com/...`) so the credential manager
does not stop to ask which of the two stored accounts to use.

## Where to work

1. `git fetch origin`, then create a NEW git worktree on a new branch
   `fix/repo-audit-<YYYY-MM-DD>` from `origin/main`.
2. Never work in, commit to, or switch branches in the owner's main folder. It
   holds uncommitted work (a snapshot is on branch
   `feature/main-folder-backup-2026-11-18`). That work is out of scope.
3. Never commit to `main`. Do not push or open a PR unless the owner asks.

## Phase 1 — read-only audit

Write `audit/REPO_AUDIT_<YYYY-MM-DD>.md`. One row per finding, most severe
first: file:line, what is wrong, a concrete failure scenario (inputs → wrong
result), and whether only a Revit run can confirm it. Look for:

- Python that breaks on IronPython 2.7: f-strings, `print()` misuse, Python 3
  only syntax or stdlib, names used but never defined (run an AST/pyflakes
  check: `validate.py` does not catch undefined names).
- Revit writes (Transaction, `doc.Delete`, `SynchronizeWithCentral`,
  parameter `Set`) inside a WPF event handler that runs during `ShowDialog()`.
  CLAUDE.md: all Revit writes happen after the window closes.
- Transactions without a rollback path; `RevitLinkType.Reload/Unload/LoadFrom`
  inside a Transaction.
- Bare `except:` / `except Exception: pass` that hides a failure the user
  needs to see.
- `bundle.yaml`: `min_revit_ver` / `max_revit_ver` (pyRevit only reads
  `min_revit_version` / `max_revit_version`; 35 bundles use the wrong
  spelling, so their ranges never applied); an unquoted `\n` in `title:`;
  tooltip version different from `script.py`'s `__doc__` version.
- Imports of shared `lib/` helpers that do not exist; XAML `x:Name` or
  `Click=` handlers with no matching Python attribute or method.
- Docs and slash commands that point at files or paths that do not exist.

## Phase 2 — fix only what is safe without Revit

Fix, one commit per class of problem, and run `python dev-scripts/run_checks.py`
after each:

- Syntax / undefined-name / import errors that would crash before the tool loads.
- Wrong `bundle.yaml` version keys: DELETE them. Do not rename them to the
  correct spelling — that would switch the ranges on and hide every tool whose
  max is 2026 in Revit 2027.
- Broken paths in docs and slash commands.

Do NOT change, only report:

- Any Revit API behaviour, transaction structure, placement or coordinate math.
- Anything around `PublishCoordinates`, shared sites or
  `LoggingFailuresPreprocessor` (CLAUDE.md "Shared Coordinates — the one hard
  rule").
- Tool version numbers (`x.c.v.b` moves only after the owner confirms in Revit),
  `VERSION.md`, released `CHANGELOG.md` sections. Add your changes under
  `## [Unreleased]` only.
- Shared `lib/` modules, unless the fix is a crash-on-import. Say in the report
  that a `lib/` change needs a FULL Revit restart to test.

## Deliverable

- The report file, with a short "Needs a Revit test" list at the top: every
  committed change that touches a tool, and how to check it.
- The branch, with one commit per fix class and every commit passing
  `run_checks.py`.
- A final message: number of findings by severity, what was fixed, what was
  only reported and why.
