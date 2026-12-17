# /pr — Prepare a Pull Request

You are preparing a clean, professional pull request for the Bainona-EG extension.
Do not commit or push anything. Produce the text and file changes only.

## Step 1 — Understand What Changed

Ask the user: "What did you build or fix in this session?"
If they say "look at the diff", run:
```
git diff main --name-only
```
and read the changed files to understand the scope yourself.

## Step 2 — Run the Validator

```
python dev-scripts/validate.py
```

If it reports any errors, stop and tell the user to fix them before continuing.
Do not proceed with a PR that has known syntax or structural errors.

## Step 3 — Determine Version Bump

Read `VERSION.md` to get the current version.

Apply these rules:
- New tool added → Minor bump (e.g. 1.2.0 → 1.3.0)
- Bug fix only → Patch bump (e.g. 1.2.0 → 1.2.1)
- Breaking architectural change → Major bump (e.g. 1.2.0 → 2.0.0)
- Docs / icon change only → Patch bump

This is the EXTENSION version only. A tool's own version (`Version = x.c.v.b` in its
`script.py` and `bundle.yaml`) is NOT bumped here — it moves only when the owner
confirms a result in Revit (`CLAUDE.md` > Versioning). Leave it alone unless this PR
is that outcome PR.

## Step 4 — Update VERSION.md

Write the new version string to `VERSION.md`. One line only, e.g.:
```
1.3.0
```

## Step 5 — Update CHANGELOG.md

Prepend a new entry at the top of `CHANGELOG.md` in this format:

```markdown
## [1.3.0] — YYYY-MM-DD

### Added
- {Tool name}: {one-line description of what it does}

### Changed
- {Tool}: {what changed and why}

### Fixed
- {Tool}: {what was broken and how it was fixed}

### Removed
- {What was removed and why}
```

Only include sections that apply. Use plain language, not developer jargon.

## Step 6 — Generate the PR Description

Print the following, filled in:

---
**PR Title:** `{type}: {short description}` (e.g. `feat: Add Sheet Batch Creator`)

**Branch:** `{current branch}` → `main`

**Summary:**
{2-3 sentences describing what this PR does and why}

**Changes:**
{bullet list of files changed and what each change does}

**Testing:**
- [ ] Validated with `python dev-scripts/validate.py` — no errors
- [ ] Reloaded PyRevit and confirmed button appears in correct panel
- [ ] Tested happy path in Revit: {describe what was tested}
- [ ] Tested failure/empty case: {describe edge case tested}

**Notes for reviewer:**
{Anything non-obvious about this implementation, known limitations,
or follow-up items deferred to a future PR}

---

## Step 7 — Remind About Server Sync

Print this reminder after the PR description:

> Before merging: test it in Revit from the open PR (`py -3 dev-scripts/revit_bench.py <branch>`,
> run from your worktree; see `.claude/skills/test-in-revit`).
> After merging to main:
> 1. Put the bench back: `py -3 dev-scripts/revit_bench.py main` (from your worktree)
> 2. The owner runs `sync-to-server.bat` from the **main checkout** (the bench folder, now on `main`),
>    never from a worktree, after `git pull --ff-only` there and checking this PR's merge commit is in it:
>    `git merge-base --is-ancestor <merge-commit> HEAD` (exit code 0 = included)
> 3. Tell colleagues to reload pyRevit
