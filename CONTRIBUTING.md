# Contributing to Bainona-EG

Thanks for helping. This page explains how work gets from your PC into `main` without breaking
anyone's Revit. Read it once; after that the routine is short.

## The rules in one minute

1. **Nobody pushes to `main`.** Every change goes on its own branch and arrives through a Pull Request (PR).
2. **Every PR runs the automatic checks** (GitHub Actions → `checks`). A red check blocks the merge.
3. **CodeRabbit (an AI reviewer) comments on every PR.** Fix what is right, reply to what is wrong.
4. **The maintainer (Omar) approves and merges.** A new push after approval needs a fresh approval.
5. **Revit testing is still done by hand.** The checks prove the code loads and the logic tests pass;
   they cannot prove the tool behaves correctly in a real model.

## One-time setup

1. Install [Git](https://git-scm.com/), [Python 3](https://www.python.org/downloads/) (for the offline
   checks), [pyRevit](https://github.com/pyrevitlabs/pyRevit/releases) and, if you like it, GitHub Desktop.
2. Accept the collaborator invite Omar sends you on GitHub.
3. Clone the repo:
   ```powershell
   git clone https://github.com/omarabdelazizeng-sketch/Bainona-EG.git
   ```
4. Point pyRevit at your clone: run `install-extension.bat` from the repo, then restart Revit.
5. If you use Claude Code, open it in the repo folder. `CLAUDE.md` and `.claude/` give it the project
   rules and slash commands (`/new-tool`, `/debug`, `/pr`) automatically.

## Everyday routine

```powershell
git switch main
git pull
git switch -c fix/link-manager-repath-crash     # your branch, see naming below
# ...edit, test in Revit...
python dev-scripts/run_checks.py                # the same gate CI runs (~3 min)
git add <files>
git commit -m "fix(link-manager): repath no longer crashes on cloud links"
git push -u origin fix/link-manager-repath-crash
```

Then open a PR on GitHub (it fills in the template). After that:

1. Wait for **checks** to go green. If red, open the failed run, read the `FAIL` line, fix, push again.
2. Read **CodeRabbit's** comments. Fix real problems and push; for a wrong comment, reply and say why
   (it learns from replies). `@coderabbitai review` re-runs it; `@coderabbitai resolve` closes its threads.
3. **Test it in Revit from the open PR** (see "Testing in Revit" below) and write what you saw.
4. Resolve every conversation, then ask Omar for review. He approves and merges (squash merge).
5. Delete nothing by hand: the branch is deleted on merge.

Keep PRs **small and about one thing**. One button or one fix per PR reviews fast; a PR touching
ten tools sits for days.

## Naming

Branch: `<type>/<scope>-<short-description>`; PR title and commit: `<type>(<scope>): <what changed>`.

- `type`: `feature`, `fix`, `refactor`, `docs` (commits use `feat`, `fix`, `refactor`, `docs`).
- `scope`: the tool's kebab name (`link-manager`, `sheet-studio`, …) or the shared module
  (`wpf`, `oa-utils`, `oastyles`, `errors`). Name it after where the change *lives*.

Examples: `feature/data-link-v1.1`, `fix/wpf-maximize-workarea`, `docs/link-manager-tooltip`.

## Code rules that the checks and reviewers enforce

The full guide is [`CLAUDE.md`](CLAUDE.md). The ones that bite most:

- **IronPython 2.7**: no f-strings, no `print()` for output (use `output.print_md`), no type hints,
  no bare `except:` without logging, all `clr.AddReference` at the top of the file.
- **No Revit writes inside a WPF window.** Handlers store choices on `self.result_*`; `script.py`
  does the Transaction after `ShowDialog()` returns.
- **Transactions** finish with `bainona.transactions.commit()` and roll back with `safe_rollback()`.
- **Never call `Document.PublishCoordinates()` on a position your code computed.** See the Shared
  Coordinates section of `CLAUDE.md` — this once rewrote real project files.
- **XAML colours** are always `{DynamicResource ...}` so light and dark themes both work.
- Reuse helpers from `lib/oa_utils.py` and `lib/bainona/` before writing new ones.
- Changes under `Bainona-EG.extension/lib/` need a **full Revit restart** to test, not just a Reload.

New tool? Follow [`docs/new-tool-checklist.md`](docs/new-tool-checklist.md) (or `/new-tool` in Claude Code).

## Versions

- **Tool version** (`x.c.v.b`, in both `script.py` `__doc__` and `bundle.yaml`, identical strings)
  moves only when a result is confirmed in Revit. A code PR keeps the number and adds a
  `pending test` line. Details: the Versioning section of `CLAUDE.md`.
- **Extension version** (`Bainona-EG.extension/VERSION.md` + `CHANGELOG.md`) is bumped by the PR
  that ships the change: patch for fixes and text, minor for a new tool or feature.

## Testing in Revit — before the merge, never after

A change is tested in Revit **while its PR is still open**; it merges only once it works.
Revit runs whatever branch the folder pyRevit loads has checked out (your "bench"):

- **pyRevit installed with `install-extension.bat`** (a pyRevit-managed clone):
  `test-branch.bat <your-branch>` → pyRevit Reload → test → `test-branch.bat main` when done.
- **pyRevit pointed at your own clone** (the maintainer's setup, worktrees in use):
  `py -3 dev-scripts/revit_bench.py <your-branch>` → Reload → test →
  `py -3 dev-scripts/revit_bench.py main`. Run both from your worktree, not from the bench
  folder: the bench may be on an older branch that does not have the script.

Only committed work reaches the bench. If `Bainona-EG.extension/lib/` changed, close Revit
completely instead of Reloading. Put the bench back on `main` before real project work.

Test on a **copy** of a model, never a live project. In the PR's Testing section write what you ran
and what you saw (Revit version, model type, happy path, one failure case). A screenshot or short clip
of the result helps the review a lot.

## Reporting bugs and ideas

Use **Issues → New issue** and pick *Bug report* or *Tool idea*. For a security problem, see
[`SECURITY.md`](SECURITY.md) — do not open a public issue.
