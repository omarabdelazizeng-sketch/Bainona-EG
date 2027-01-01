---
name: test-in-revit
description: Test a Bainona-EG change in Revit BEFORE it is merged — commit and push the worktree branch, open the PR, put the branch on the "Revit bench" (the main checkout pyRevit loads) with dev-scripts/revit_bench.py, have it tested, then bump the tool version and merge only if it works, and put the bench back on main. Use whenever work in Bainona-EG is ready to try in Revit, or the user says "test it", "I want to try this in Revit", "ship it", "ready to test", "merge it so I can test", "commit to main so I can test" — merging untested tool code is no longer the way to test. Not for changes with nothing to run in Revit (docs, CI, dev-scripts): those merge on green checks.
---

# Test in Revit before merge

Owner's rule (2026-12-02): **test first, merge after.** Applies in every chat and every
account. Background and rules: the "Test BEFORE merge" section of `CLAUDE.md`.

## 0. Review first (owner's rule, 2026-12-25)

Before the Revit test and before anything is published, a reviewer that did not write the code reads
the diff: the **second Claude account**, read-only. A finding fixed now costs minutes; the same finding
from CodeRabbit costs another round of checks and another Revit test.

- Commit on the branch, then run the `orchestrator` skill's `claude2_run.sh --mode ro` with a brief that
  says what the change must do and what to look for: errors that stop the bookkeeping around them, files not
  put back, IronPython 2.7 and WPF rules, untested paths. That mode reads files but cannot run git, so save
  the diff first: `mkdir -p .scratch && git diff origin/main...HEAD > .scratch/review.diff` (ignored by git).
- Check each finding against the code. Fix the real ones, say why the others are not, then go on.
- Second account signed out or out of usage: say so and use Codex read-only instead. Do not skip silently.

## 1. Commit, push, PR

- Stage only this work's files by name (`git add -- <files>`), never `-A`; conventional
  commit; never on `main`.
- Tool versions do NOT move yet: a changed versioned tool gets a `pending test` Last
  Updates line in both `bundle.yaml` and `script.py` `__doc__`. Extension `VERSION.md` +
  `CHANGELOG.md` per `.claude/commands/pr.md`.
- `python dev-scripts/run_checks.py` (or `py -3 …`) must pass.
- **Office PC (GitHub blocked):** the Sync Bainona app in the Remote Desktop window pushes, opens the PR and
  merges, so for tool code do steps 2 and 3 FIRST (the bench takes the local branch) and publish after the
  Revit test worked. "Add it when the checks pass" is only for work that is tested, or has nothing to test
  in Revit. The app merges, so before opening it:
  - commit the version bump of step 4 (no `pending test` line left for what was tested);
  - `git diff --stat <tested sha> HEAD` lists only the version and notes files; anything else is tested again.
  The app sends the local branch as it is and never merges by itself while this PC has a newer commit ("The
  fix is ready on the office PC"), so this replaces the `gh pr view` check of step 4. Elsewhere:
- Push, `gh pr create` (Revit test boxes unchecked, "pending test in Revit"), bind it in
  the desktop app (ccd_pr `get_status` / `bind_pr`). CI `checks` and CodeRabbit run on it.

## 2. Put it on the bench

Run every `revit_bench.py` command (here, in step 4 and in the Don'ts) **from your
worktree**, never from the bench folder: the bench may be on an older branch without the
script. The script finds the bench itself.

```bash
py -3 dev-scripts/revit_bench.py <branch>     # or: python dev-scripts/revit_bench.py <branch>
```

It finds the main checkout, refuses if that folder has tracked edits (show them to the
user; never stash, reset or discard them), checks out the branch's commit detached, warns
about uncommitted worktree edits and about pyRevit not loading that folder, and prints
**Reload** or **close Revit completely** (when `Bainona-EG.extension/lib/` changed).

Only committed work is on the bench. Re-run it after every new commit.

**A PC that cannot reach GitHub:** first have the repository synced (another machine fetches
into this folder), then run the same commands. A branch synced in the last 12 hours is trusted
and the script prints its age; an older copy is refused. The local branch still wins, so to
test what is on GitHub (a PR's later review fixes) use `revit_bench.py origin/<branch>`.

## 3. Test

Tell the user, short and visual:

```
🧪 On the Revit bench: <branch> @ <sha>   (PR #<n>, checks: <state>)
▶ pyRevit tab → Reload        ← or "close Revit completely and reopen" if lib/ changed
🔎 Try: <tool> — <steps, from the tool's TEST_CASES.md if it has one>, on a COPY of a model
```

Or test it yourself live with the `bainona-live-test` skill when the user allows it (a
passing live test by Claude counts as confirmation, per the owner).

## 4. Outcome

- **Before counting it as confirmed:** the tested commit (the sha the script printed) must
  be the PR head — `gh pr view <n> --json headRefOid`. If the PR moved on, re-bench and
  re-test the new head.
- **Works:** in the same PR, bump the tool version (`c` for a feature, `v` for a fix, lower
  parts zeroed, identical string in `bundle.yaml` and `script.py`), turn the `pending test`
  line into that version's line, add the `LESSONS_LEARNED.md` entry if something non-obvious
  was learned, push, wait for green checks, then merge (`gh pr merge <n> --squash`) with the
  user's go. Then:
  ```bash
  py -3 dev-scripts/revit_bench.py main
  ```
  and tell them to Reload (or restart if `lib/` changed).
- **Fails:** get the symptom, fix in the worktree, commit (this attempt bumps `b` in both
  files, line stays `pending test`), push, back to step 2. Never merge a failing change.
- **Interrupted / not tested yet:** leave the PR open, and say the bench is still on the
  branch — ask whether to put it back on `main` before real project work.

## Don'ts

- Don't merge tool code "so it can be tested".
- Don't run `sync-to-server.bat`; that ships to colleagues after the merge, on the owner's say.
- Don't switch the bench while another session's branch is on it without asking: run
  `py -3 dev-scripts/revit_bench.py status` first and tell the user what is there.
