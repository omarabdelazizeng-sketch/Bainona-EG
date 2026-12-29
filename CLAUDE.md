# Bainona-EG Extension — CLAUDE.md

Claude Code reads this file at the start of every session, so it holds only the rules and
patterns every change needs. Per-tool detail lives elsewhere and is read on demand:

| Need | Read |
|---|---|
| A tool's status, version and release history | `docs/tool-status.md` (its row) |
| Link placement / shared coordinates detail, Link Manager state | `Bainona-EG.extension/Bainona.tab/Links.panel/CLAUDE.md` |
| Ribbon panel visibility (Panels button) | `Bainona-EG.extension/Bainona.tab/Dev.panel/CLAUDE.md` |
| Docs site and tutorial videos | `docs/docs-site-notes.md` |
| Traps already paid for | `LESSONS_LEARNED.md` |
| Tooltip clips (`tooltip.mp4`): rules and how to make one | `docs/tooltip-clips.md` |
| Adding a tool | `docs/new-tool-checklist.md`, `/new-tool` |
| Contributor workflow, review, CodeRabbit | `CONTRIBUTING.md`, `.coderabbit.yaml` |

A folder's own `CLAUDE.md` loads when you work in that folder. Keep this file short: put new
per-tool notes in the tool's row of `docs/tool-status.md` or in a folder `CLAUDE.md`, not here.

---

## What This Project Is

A **pyRevit extension** for Autodesk Revit, written in IronPython 2.7, MIT-licensed.
Adds the "Bainona" ribbon tab with BIM workflow tools.
Stack: IronPython 2.7 · WPF (XAML) · Revit API (.NET, consumed from Python).

## Repo Layout

```
Bainona-EG.extension/
├── Bainona.tab/            ← one ribbon tab; bundle.yaml `layout:` lists the panels
│   ├── Coordination.panel/   Builder Work Manager · Relinquish All Mine · Workset Rules
│   ├── Dev.panel/            About Bainona · Theme · Panels
│   ├── Electrical.panel/     col1.stack: Panel Load Bridge (+ families/ carrier .rfa) · Panel Filling
│   ├── Families.panel/       Family Purge · Family Reloader
│   ├── Help.panel/           Report Bug · View Logs
│   ├── Links.panel/          Link Manager (Site Audit inside) · Sync Link Coords · Link to All Sites · DWG Layers
│   ├── model.panel/          RampBuilder · Tread Numbers · Renumber
│   ├── Parameters.panel/     Batch SP Import · Data Link · Project Parameters · Parameter Link · Parameter Extractor
│   ├── QA.panel/             Model Health
│   ├── Select.panel/         Smart Filter · 3D Ruler
│   ├── Sheets.panel/         Sheet Studio (rebuild) · Sheet Studio (old) · Sheet Layout pulldown · Excel Table
│   ├── Structure.panel/      Water-Proofing
│   ├── Template.panel/       Renamer pulldown (16) · Legends pulldown (3) · Standards Manager · Merge & Purge Styles · Model Cleanup
│   ├── Views.panel/          View Manager · Views From Levels · Room Views
│   ├── Worksets.panel/       Live Watcher · Manage · Review · Check · Settings (own lib/; ported, see its README)
│   └── _template/            Simple_Tool / WPF_Tool starting points (not a panel)
└── lib/                    ← on sys.path: `from oa_utils import ...` works anywhere
    ├── oa_utils.py           shared helpers (read before writing new ones)
    ├── bainona/              shared modules (wpf, transactions, links, grid_ticks, ...)
    └── OAStyles.xaml         shared WPF styles · themes/ colours · fonts/ · assets/ logos
dev-scripts/                ← validate.py, run_checks.py, revit_bench.py, render_xaml.ps1, tests
docs/                       ← dev notes, plans, tool-status.md, plugin-ideas.html backlog
docs-site/                  ← published mkdocs source (user docs)
archive/                    ← retired tools, not loaded by pyRevit
```

pyRevit discovers tools by folder suffix (`.tab`, `.panel`, `.stack`, `.pulldown`, `.pushbutton`, `.smartbutton`).
A `.stack` holds at most 3 buttons, and a one-item stack renders nothing.

---

## Tool Architecture

- **Simple tool** — `script.py` only. Collect → validate → transact → report.
- **WPF tool** — `script.py` (thin entry) + `<prefix>_window.py` (Window subclass, event
  handlers, NO Revit writes) + `<Name>UI.xaml`.

**Critical WPF rule — no Revit writes inside `ShowDialog()`.** Transactions and
TransactionGroups silently fail from a modal WPF event handler. Handlers stash choices in
`self.result_*`, close the window, and `script.py` does the Revit work after `ShowDialog()`
returns. Modeless tools (Standards Manager, Data Link, Sheet Studio rebuild) instead do every
Revit read/write inside one `IExternalEventHandler.Execute`, never in a WPF handler.
This is the single most important architectural rule.

Naming: `UIe_` event handler (`UIe_btn_reload`) · `UI_` named XAML control (`UI_links_grid`) ·
`_` private helper (`_rebuild_collection`).

## bundle.yaml Rules

- A `\n` in `title:` works only inside double quotes (`title: "View\nManager"`); a bare
  `Sheet\nManager` shows the backslash on the button. Prefer a plain space.
- `layout:` (in a `.tab`, `.panel`, `.stack` or `.pulldown` bundle.yaml) orders children by
  bundle name (folder name without suffix). **Items not listed are NOT created.** `"---"`
  (quoted) draws a separator, `>>>` starts a slideout; no `layout:` = alphabetical.
  Example: `Template.panel/col1.stack/Renamer.pulldown/bundle.yaml`.
- **A new `.panel` folder appears only after its name is added to `Bainona.tab/bundle.yaml`
  `layout:`.** Optionally tag it in `panel_prefs.DISCIPLINES` (see Dev.panel/CLAUDE.md).

## Tooltip clip

A tool with a workflow gets a `tooltip.mp4` (pyRevit plays it on hover) once its first Revit test has passed, and a new
one in the same PR when its window or workflow changes. Make it with `dev-scripts/make_tooltip_clip.ps1`, made-up data
only; rules: `docs/tooltip-clips.md`. Existing buttons get theirs when the owner asks.

## DataGrid Pattern

Row class = plain Python object (IronPython INPC is unreliable), `IsSelected` bound TwoWay.
Keep `self._all_items`, show them through an `ObservableCollection`, and call
`_rebuild_collection()` (Clear + Add) after any Python-side change; user checkbox clicks need
no rebuild.

**Every tick grid gets Shift-click + Space** (Extended selection; Space ticks all selected
tickable rows if any is unticked, else unticks them; leave Space alone in editors and with
Ctrl/Alt; skip disabled rows). `tick_column` makes the boxes themselves follow Shift and
highlighted rows; without it a Shift-click changes one box only:

```python
from bainona.grid_ticks import enable_range_tick
self.UI_grid.ItemsSource = self._collection
enable_range_tick(self.UI_grid, is_ticked=lambda row: row.IsSelected,
                  set_ticked=self._set_ticks, can_tick=lambda row: row.CanSelect,
                  after=self._update_status,  # omit after if the setter updates status
                  tick_column=0)              # index, column, or a tuple of them
```

The box's own Click handler then does not run for these clicks, so the setter must do its work;
write no Shift/Ctrl rules in the tool. Add the grid to `dev-scripts/wpf_clicks/all_grids_specs.py`
and run it: `$env:ONLY='xx_window'; powershell -NoProfile -STA -File dev-scripts/wpf_clicks/run.ps1
-Test dev-scripts/wpf_clicks/all_grids.py`.

## Shared Style System — "Field Atlas Blue" (light + dark)

`OABaseWindow` (`lib/bainona/wpf.py`) merges `lib/OAStyles.xaml`, adds the dark colours when
the saved theme (`%APPDATA%\Bainona\theme.json`, Theme button) is dark, binds Foreground /
FontFamily, and fills `<Image x:Name="UI_brand_logo"/>`. Colours live in
`lib/themes/OAColors.Light.xaml` / `OAColors.Dark.xaml` (same keys); fonts: `FontHeading`
Oxanium, `FontBody` IBM Plex Sans, `FontMono` JetBrains Mono.

**Rules for tool XAML:**
- Every colour is `{DynamicResource Key}` — never a hex literal, never `White`/`Black`.
- Text on a filled brand/accent control uses `TextOnNavy` / `TextOnAccent`.
- Buttons use the shared styles only (`BrandPrimaryButton`, `BrandSecondaryButton`,
  `BrandAccentButton`, `BrandDangerButton`; header `HeaderButtonStyle` /
  `HeaderCloseButtonStyle`) — no local Button ControlTemplates.
- Header = `UI_brand_logo` + divider + title in `OAWindowTitle`. Text styles: `OAWindowTitle`,
  `OASectionHeading`, `OAMonoText`.
- Main tokens: `BrandNavy`, `BrandNavyLight`, `BrandAccent`, `BrandAccentSoft` (staged cell),
  `BgPage` / `BgCard` / `BgAlt`, `BgHover` / `BgSelected`, `BorderLight` / `BorderMedium`,
  `TextPrimary` / `TextSecondary` / `TextMuted`, `BrandSuccess` / `BrandCaution` /
  `BrandWarning` (red). Legacy aliases (`CyberBlack`, `DeepSlate`, `TextLight`, `BrandGold`)
  still resolve. Values: the two OAColors files.
- Check a window without Revit:
  `powershell -STA -File dev-scripts/render_xaml.ps1 -Xaml <file> -Theme light|dark -Out x.png -SampleRows 5`.

## oa_utils.py — read before writing a new helper

Link names (`get_link_type_name_map`, `get_link_type_name`, `get_link_instances_by_name`),
views (`get_all_views`, `get_view_templates`, `make_unique_view_name`, `get_plan_view_types`),
`get_scope_boxes`, `get_user_worksets`, `get_all_levels`, `transforms_are_distinct`,
`pick_files`, save/sync (`get_save_method`, `do_save`, `do_sync`), families
(`get_family_owner`, `is_family_in_doc`). Add a helper there once two tools need it.

## IronPython 2.7 Rules

| Do NOT write | Write instead |
|---|---|
| `f'hello {x}'` | `'hello {0}'.format(x)` |
| `print(x)` | `output.print_md(...)` |
| `from X import *` | Explicit imports only |
| `except: pass` (bare) | Log it: `output.print_md(traceback.format_exc())` |
| `clr.AddReference` mid-file | All `clr.AddReference` at top of file |
| `revit.doc` (rpw shortcut) | `__revit__.ActiveUIDocument.Document` |

`__revit__` is injected by pyRevit — add `# noqa: F821`.

## Transaction Rules

- Finish with `bainona.transactions.commit()` / `assimilate()`, never a bare `.Commit()` /
  `.Assimilate()`; roll back with `safe_rollback()`:
  ```python
  from bainona.transactions import commit, safe_rollback
  t = Transaction(doc, 'Description for undo stack')
  try:
      t.Start()
      # work
      commit(t)
  except Exception as ex:
      safe_rollback(t)
      # log and surface
  ```
- **No transaction** around `RevitLinkType.Reload()` / `Unload()` / `LoadFrom()` — they run
  their own and throw if an API transaction is open. One link at a time, each in try/except.
- One bulk transaction for `doc.Delete()` and for cheap parameter writes.
- A `TransactionGroup` never wraps `ShowDialog()`.

## Shared Coordinates — the one hard rule

**Never call `Document.PublishCoordinates()` on a position your code COMPUTED.** It overwrites
the named `ProjectLocation` inside the LINKED file, reaches every project that links it, and
the host's undo does not revert it. Place Link All Coords v1.1 corrupted real files this way.

- Allowed only where the position is **copied** from a human-placed instance (Sync Link
  Coords), behind all four gates: verified placements only, non-mirrored only, site names that
  already exist in the target only, explicit confirmation naming the file. Nested sources never.
- Use `lib/bainona/links.py` (`project_location_transform`, `site_transforms`,
  `link_doc_for_type`, `apply_transform`, `verify_placement`, `LoggingFailuresPreprocessor`) —
  never rebuild a site transform from `ProjectPosition.Angle`, never match link documents by
  title, never bulk-delete warnings.
- Full detail, history and the non-writing named-site route: `Links.panel/CLAUDE.md`.

## How to Reload in Revit

- A tool's own files (`script.py`, `*_window.py`, its `.xaml`, and `OAStyles.xaml`) → pyRevit
  **Reload**.
- Anything under `lib/` → **close Revit completely and reopen**. IronPython caches shared
  modules for the session, so a Reload keeps the old code. Never conclude a lib change "didn't
  work" from a Reload-only test.
- The ribbon tooltip is cached across Reload and restart; only a tool that prints its own
  version and path at run time proves which code is loaded.

---

## Test BEFORE merge — the Revit bench (owner's rule, 2026-12-02)

**Every change is tried in Revit before it is merged, from any account and any chat.**
Never merge tool code so that it can be tested; merge it because it was tested.

pyRevit loads Bainona from this repo's **main checkout** (the first entry of
`git worktree list`). That folder is the **Revit bench**: whatever commit it has checked out
is what Revit runs. Work happens in worktrees.

**Run `revit_bench.py` from your worktree, never from the bench folder** — the bench may be on
an older branch without the script. The script finds the bench by itself.

1. Build in a worktree, **commit**, have the second Claude account review the diff (read-only) and fix
   what is real, then push and open the PR. CI `checks` + CodeRabbit run.
2. Put it on the bench: `py -3 dev-scripts/revit_bench.py <branch>` (detached checkout;
   refuses if the bench has tracked edits; says Reload vs full restart).
3. The owner (or Claude, live — see `bainona-live-test`) tests in Revit on a copy of a model.
4. **Works →** in the SAME PR bump the tool version (`pending test` → confirmed `c`/`v`, both
   files), merge, then `py -3 dev-scripts/revit_bench.py main`.
   **Fails →** fix in the worktree, commit, push, step 2 again (that attempt bumps `b`).

- Changes with nothing to test in Revit (docs, CI, dev-scripts) merge on green checks.
- Put the bench back on `main` when testing is done — Revit runs it for real projects too.
- Colleagues on a pyRevit-installed clone use `test-branch.bat <branch>` / `test-branch.bat main`.
- Step-by-step for agents: `.claude/skills/test-in-revit/SKILL.md`.

## Versioning

Two unrelated numbers:

- **Extension** — `VERSION.md` + `CHANGELOG.md`, semver, bumped in every PR (`/pr`):
  patch = fixes/text/icons, minor = new tool or feature, major = breaking refactor.
- **Tool** — `x.c.v.b`, one per tool, recording what is **proven in Revit**:

| Part | Bumps when | Resets |
|---|---|---|
| `x` | very major redesign only | `c`, `v`, `b` |
| `c` | a new feature tested and working in Revit | `v`, `b` |
| `v` | a fix confirmed working | `b` |
| `b` | an attempt reported as not working | nothing |

- The version moves only on an outcome. A code PR adds a Last Updates line headed
  `pending test` (no new number) in BOTH `bundle.yaml` and `script.py`'s `__doc__`.
- Confirmed → the same PR raises `c`/`v`, zeroes lower parts, turns `pending test` into that
  version's line (plus a `LESSONS_LEARNED.md` entry if something non-obvious was learned).
- A failure bumps `b` in the next attempt's PR. After two failures, `1.3.1.2` confirmed → `1.3.2.0`.
- Always four parts, identical strings in both files (`validate.py` compares them). A new tool
  starts at `1.0.0.0` `pending test`. A rebuilt tool continues its number step by step (owner's
  rule); do not plan a jump to `2.0.0.0`. Never pad an old two-part version (`2.9` ≠ `2.9.0.0`); history:
  `docs/tool-status.md`.
- When a release changes the workflow, rewrite the tooltip's How-To, not just the number.

## Branch & PR Naming

Branch from `main`, merge by PR only, one branch per cohesive effort.
State the branch name and PR title **before** writing code.

- Branch: `<type>/<scope>-<short-description>` — type `feature` · `fix` · `refactor` · `docs`;
  scope = the tool's kebab folder name (`link-manager`, `sheet-studio`, ...) or the shared module
  (`wpf`, `oa-utils`, `oastyles`, `errors`, `repo`). **Name by where the change LIVES**, not where
  the symptom appeared (`fix/wpf-maximize-workarea`, not `fix/view-manager-…`).
- PR / commit title: `<type>(<scope>): <what changed>`, same scope as the branch.

## Automated Validation (pre-Revit)

```
python dev-scripts/run_checks.py     # full gate (CI runs this on every PR, job `checks`)
python dev-scripts/validate.py       # validator only
```

The validator checks Python 2.7 syntax, f-strings, bare `except`, `rpw` and wildcard imports,
missing `icon.png`, unquoted `\n` in `title:`, and that a tool's version matches in
`script.py` and `bundle.yaml`. A new test file must be added to `CHECKS` in `run_checks.py` or
CI never runs it. Passing says nothing about Revit API, WPF or model-writing behaviour; see
`docs/repository-health.md`.

## Agent Commands

`.claude/commands/`: `/new-tool` (scaffold a pushbutton) · `/plan` (challenge an idea first) ·
`/debug` (IronPython/WPF debug workflow) · `/pr` (commit message, CHANGELOG, PR text) ·
`/Audit` (audit a finished tool). Repo skills: `.claude/skills/`.

## Agent skills

### Issue tracker

Planning tickets (`/wayfinder`, `/to-spec`, `/to-tickets`) are local markdown files in the main
checkout's `.scratch/`, never GitHub Issues (the repo is public). See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root, created only when needed.
See `docs/agents/domain.md`.
