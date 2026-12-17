# Same results from any Claude account

The Claude account does not decide what gets built. Four things do, and only
the first two travel with the repo:

| What Claude works from | Where it lives | Same on every account? |
|---|---|---|
| The code it starts from | the commit the session is on | Only if every session starts from the same, freshly fetched `origin/main` |
| Project rules | `CLAUDE.md` (plus folder `CLAUDE.md` files), `.claude/commands/`, `.claude/skills/` (all tracked in git; `.claude/settings.local.json` is personal and not tracked) | Yes |
| Memory | `%USERPROFILE%\.claude\projects\<folder>\memory\` | Per **PC and folder**, not per account. Another PC starts with none of it |
| Personal setup | `%USERPROFILE%\.claude\CLAUDE.md`, `settings.json`, `agents\`, `skills\`, installed plugins, the model and effort picked in the app | Per account / PC |

## Why the Relinquish All Mine attempt could not merge

None of it was about the account:

1. The main folder had ~260 changed files that were never committed (changelog
   at 1.49.6, `VERSION.md` empty). Git refuses to merge into a folder like that.
2. The branch, committed `main` and the unsaved folder were three different
   states (1.37.0, 1.36.0, 1.49.6).
3. Every branch bumps `VERSION.md` and the top of `CHANGELOG.md`, so any two
   branches conflict there (another branch already claimed 1.38.0).
4. `/new-tool`'s template suggested `min_revit_ver` / `max_revit_ver`, which
   pyRevit ignores. Fixed in this branch.

## Checklist — do this on the new account

Once per PC / account:

- [ ] Pick the same model and effort in the app as the account you compare with.
- [ ] Copy the memory folder above from the old PC if you work on a new one, or
      move the rules that matter into `CLAUDE.md` (only `CLAUDE.md` is shared).
- [ ] Compare `%USERPROFILE%\.claude\CLAUDE.md`, `agents\` (`revit-explorer`,
      `revit-reviewer` live there on this PC, not in the repo) and installed
      plugins between the two accounts. Anything only one side has changes results.
- [ ] Git identity for commits in this repo: `git config user.name` and
      `git config user.email` (repo-level, so it does not touch other repos).
- [ ] `gh auth status`: the active account must be the repo owner, or PRs fail
      with "Could not resolve to a Repository".

For every new tool or fix:

- [ ] Start a NEW session in a worktree. Never build in the main folder.
- [ ] First thing: `git fetch origin`, and confirm `git log -1 origin/main`
      matches GitHub. Branch from `origin/main`. If it times out on the
      office network, see "Network note" in `docs/repo-audit-brief.md`.
- [ ] State the branch name and PR title before any code (CLAUDE.md rule).
- [ ] Before committing: `python dev-scripts/run_checks.py` must pass.
- [ ] Bump `VERSION.md` / the `CHANGELOG.md` heading **last**, right before
      merging, from the then-current `main`. Until then write the entry under
      `## [Unreleased]`.
- [ ] The tool version (`x.c.v.b`) moves only after you confirm in Revit.

## How to check two accounts give the same result

Do not compare the wording of the code. Compare behaviour:

1. Give both accounts the same prompt on the same commit.
2. Both results must pass `python dev-scripts/run_checks.py`.
3. Both must pass the tool's `TEST_CASES.md` in Revit.
4. The first line of each run prints the tool version and the path of the
   `script.py` that ran. If the path is not the folder you meant to test, you
   are testing other code.

If 2 and 3 pass, the account made no difference. If they do not, the cause is
one of the four rows in the table at the top.
