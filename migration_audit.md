# Inline Metadata → bundle.yaml — Migration Audit (Phase 0)

**Date:** 2026-06-24
**Scope:** every component under `Bainona-EG.extension/` (excludes `lib/Samples/*` and
`_template/*`, which are not ribbon buttons — see end notes).
**Status:** AUDIT ONLY. No edits made.

---

## Headline findings (read first)

1. **DANGER LIST A (runtime `__doc__` reads) is EMPTY.** No code anywhere does
   `mod.__doc__`, `script.get_docstring()`, or `<obj>.__doc__`. Nothing reads a
   docstring at runtime → docstrings are safe to remove in Phase 5 (subject to the
   Notion-sync decision in Phase 4).
2. **DANGER LIST B (`__context__`) is EMPTY.** No tool sets `__context__`. There are
   **no availability rules to port** and no engine directives either
   (`*engine*`, `__persistentengine__`, etc. — none found). Phase 3's highest-risk
   item does not exist in this repo.
3. **Most title/tooltip migration is already done.** 30 of 36 pushbuttons already have
   a `bundle.yaml` carrying `title` + `tooltip`. The real Phase-2 work is **6 buttons
   that have NO bundle.yaml at all**, plus normalizing a few stragglers.
4. **The 16 Renamer buttons are inconsistent:** 15 already have ZERO inline dunders
   (fully bundle-driven). Only **`LevelElevationRenamer`** still carries inline
   `__title__`/`__doc__`/`__author__` — the odd one out.
5. **Several existing `bundle.yaml` titles DIVERGE from the inline `__title__`**
   (see "Title divergences" table). Because pyRevit's bundle.yaml metadata **overrides**
   the inline dunder, the ribbon today already shows the bundle.yaml value — the inline
   `__title__` on those buttons is already dead text. This must be confirmed visually at
   the Phase-1 gate, because it proves the precedence assumption the whole plan rests on.
6. **Inline-parsing opt-in flag: not present → inline parsing is currently ON by default.**
   See section 6.

---

## 1. Master table — every component

Legend: **B?** = bundle.yaml exists · **Title kind** = plain string vs locale dict
(no locale dicts found anywhere) · **two-line** = title renders on two ribbon lines via `\n`.

| Tool (path) | Inline dunders found | Inline value(s) | B? | bundle title today | Title kind |
|---|---|---|---|---|---|
| Coordination/Clash Openings | `__title__ __author__ __doc__` | `Clash\nOpenings` · v2.1 | ✅ | `"Clash\nOpenings"` | plain, two-line |
| Dev/Column1/About Bainona | `__title__ __author__ __doc__` | `About` · v1.0 | ❌ **MISSING** | — | plain |
| Dev/Column1/View Logs | `__title__ __author__ __doc__` | `View Logs` · v1.0 | ❌ **MISSING** | — | plain |
| Families/Family Reloader | `__title__ __author__ __doc__` | `Family\nReloader` · v1.2 | ✅ | `"Family\nReloader"` | plain, two-line |
| Help/Report Bug | `__title__ __author__ __doc__` | `Report Bug` · v1.0 | ❌ **MISSING** | — | plain |
| Links/Link Manager | `__title__ __author__ __doc__` | `Link\nManager` · v1.1 | ✅ | `Link Manager` | plain (inline two-line) |
| Links/Place Link All Coords | `__title__ __author__ __doc__` | `Place Link\nAll Coords` · v1.0 | ✅ | `Link to All Sites` ⚠ | **DIVERGENT** |
| Links/Sync Link Coords | `__title__ __author__ __doc__` | `Sync Link Coords` · v1.2 | ✅ | `Sync Link Coords` | plain |
| model/RampBuilder | `__title__ __author__ __doc__` | `Ramp\nBuilder` · v5.0 | ❌ **MISSING** | — | plain |
| model/Tread Numbers | `__title__ __author__ __doc__` | `Tread Numbers` · v1.2 | ✅ | `Tread Numbers` | plain |
| Parameters/Batch SP Import | **docstring** `__title__ __author__` | `Batch SP\nImport` · docstring=tooltip | ❌ **MISSING** | — | plain |
| Sheets/Sheet Manager | `__title__ __author__ __doc__` | `Sheet Manager` · v2.0 | ✅ | `Sheet Manager` | plain |
| Sheets/Sheet Layout/Align Grids | `__title__ __author__ __doc__` | `Align\nGrids` · v1.0 | ✅ | `Align Grids` ⚠ | **DIVERGENT** (\n vs 1-line) |
| Sheets/Sheet Layout/Match Title | `__title__ __author__ __doc__` | `Match\nTitle` · v1.0 | ✅ | `Match Title` ⚠ | **DIVERGENT** |
| Sheets/Sheet Layout/Position Crop | `__title__ __author__ __doc__` | `Position\nCrop` · v1.0 | ✅ | `Position Crop` ⚠ | **DIVERGENT** |
| Template/Renamer/LevelElevation | `__title__ __author__ __doc__` | `Level Elevation` · v1.0 | ✅ | `Level Elevation` | plain (only Renamer w/ dunders) |
| Template/Renamer/SharedParams | — none — | (bundle-only) | ✅ | `Shared Parameters` | plain |
| Template/Renamer/ProjectParams | — none — | (bundle-only) | ✅ | `Project Parameters` | plain |
| Template/Renamer/LinePatterns | — none — | (bundle-only) | ✅ | `Line Patterns` | plain |
| Template/Renamer/FillPatterns | — none — | (bundle-only) | ✅ | `Fill Patterns` | plain |
| Template/Renamer/Materials | — none — | (bundle-only) | ✅ | `Materials` | plain |
| Template/Renamer/ObjectStyles | — none — | (bundle-only) | ✅ | `Object Styles` | plain |
| Template/Renamer/AnnotationStyles | — none — | (bundle-only) | ✅ | `Annotation Styles` | plain |
| Template/Renamer/Views | — none — | (bundle-only) | ✅ | `Views` | plain |
| Template/Renamer/Sheets | — none — | (bundle-only) | ✅ | `Sheets` | plain |
| Template/Renamer/ViewTemplates | — none — | (bundle-only) | ✅ | `View Templates` | plain |
| Template/Renamer/ViewFilters | — none — | (bundle-only) | ✅ | `View Filters` | plain |
| Template/Renamer/Families | — none — | (bundle-only) | ✅ | `Families` | plain |
| Template/Renamer/FamilyTypes | — none — | (bundle-only) | ✅ | `Family Types` | plain |
| Template/Renamer/RoomNames | — none — | (bundle-only) | ✅ | `Room Names` | plain |
| Template/Renamer/Worksets | — none — | (bundle-only) | ✅ | `Worksets` | plain |
| Template/Legends/Annotation Legend | `__title__ __author__ __doc__` | `Annotation\nLegend` · v1.0 | ✅ | `List Annotations` ⚠ | **DIVERGENT** |
| Template/Legends/Model Type Legend | `__title__ __author__ __doc__` | `Model Type\nLegend` · v1.0 | ✅ | `List Model Type` ⚠ | **DIVERGENT** |
| Template/Legends/Symbol & Detail Catalog | `__title__ __author__ __doc__` | `Symbol &\nDetail Catalog` · v1.0 | ✅ | `List Symbols & Detail Catalog` ⚠ | **DIVERGENT** |
| Views/Column2/View Manager | `__title__ __author__ __doc__` | `View\nManager` · v1.3 | ✅ | `"View\nManager"` + `highlight: new` | plain, two-line |
| Views/Column2/Views From Levels | `__title__ __author__ __doc__` | `Views From\nLevels` · v1.1 | ❌ **MISSING** | — | plain |

**Container bundles (not buttons, carry their own title/tooltip — out of dunder scope):**
`Bainona.tab` · `Template.panel/col1.stack` · `Renamer.pulldown` (title "Renamer") ·
`Legends.pulldown` (title "Legend Manager") · `Sheet Layout.pulldown` (title "Sheet Layout").

---

## 2. Per-panel counts

| Panel | Buttons | With inline dunders | bundle.yaml missing | Already bundle-only |
|---|---|---|---|---|
| Coordination | 1 | 1 | 0 | 0 |
| Dev (Column1) | 2 | 2 | **2** (About, View Logs) | 0 |
| Families | 1 | 1 | 0 | 0 |
| Help | 1 | 1 | **1** (Report Bug) | 0 |
| Links | 3 | 3 | 0 | 0 |
| model | 2 | 2 | **1** (RampBuilder) | 0 |
| Parameters | 1 | 1 | **1** (Batch SP Import) | 0 |
| Sheets | 4 | 4 | 0 | 0 |
| Template/Renamer | 16 | 1 (LevelElevation only) | 0 | 15 |
| Template/Legends | 3 | 3 | 0 | 0 |
| Views | 2 | 2 | **1** (Views From Levels) | 0 |
| **Total** | **36** | **21** | **6** | **15** |

---

## 3. DANGER LIST A — runtime `__doc__` reads

**EMPTY.** Searched all `*.py` for `.__doc__`, `__doc__)`, `get_docstring`,
`mod.__doc__`. **Zero matches.** No tool, library, or helper consumes a docstring at
runtime. → No docstring needs a `# keep-docstring` reservation on functional grounds.
(The only Phase-4 reason to keep any docstring is the Notion sync, decided in Phase 4.)

---

## 4. DANGER LIST B — `__context__` tools

**EMPTY.** No `__context__` assignment in any component. No availability rules exist to
port to a `context:` key. Phase 3's selection/zero-doc/category gate testing has **no
subjects** in this repo — there is nothing to actively trigger.

Also confirmed absent (nothing to port in Phase 3): `*engine*` directives,
`__persistentengine__`, `__cleanengine__`, `__fullframeengine__`, `__min_revit_ver__`,
`__max_revit_ver__`, `__beta__`, `__helpurl__`, `__highlight__` (the one `highlight: new`
lives only in `View Manager`'s bundle.yaml, not inline). No `.smartbutton` components
exist either — all are `.pushbutton`.

---

## 5. Pushbuttons MISSING title or tooltip

All 6 are buttons with **no `bundle.yaml` at all** (so both keys are absent). Every
existing pushbutton `bundle.yaml` already has BOTH `title` and `tooltip` — none are
half-populated.

| Button | Needs (from current inline source) |
|---|---|
| Dev/Column1/**About Bainona** | title `About`, tooltip from `__doc__` v1.0 |
| Dev/Column1/**View Logs** | title `View Logs`, tooltip from `__doc__` v1.0 |
| Help/**Report Bug** | title `Report Bug`, tooltip from `__doc__` v1.0 |
| model/**RampBuilder** | title `Ramp\nBuilder`, tooltip from `__doc__` v5.0 |
| Parameters/**Batch SP Import** | title `Batch SP\nImport`, tooltip from module **docstring** (not a `__doc__=` assignment) |
| Views/Column2/**Views From Levels** | title `Views From\nLevels`, tooltip from `__doc__` v1.1 |

> Note on **Batch SP Import**: its tooltip source is a top-of-file triple-quoted
> docstring, which Python exposes as `__doc__`. When migrating, copy that docstring
> verbatim into a `tooltip: |` block scalar.

---

## 6. Inline-parsing opt-in flag — state

**Flag is NOT present → inline parsing is currently ON (default behavior).**

- Read `%APPDATA%\pyRevit\pyRevit_config.ini`. There is **no `[bundleparser]` section
  and no inline-metadata / opt-in key** of any kind. Engine: `cpyengine = 3123`
  (CPython), `rocketmode = true`, `bincache = true`.
- This installation predates the pyRevit 6.5 opt-in switch, so inline dunder parsing is
  the **default and only** behavior right now — which is exactly why every current button
  renders from its inline `__title__`/`__doc__` (except the 15 bundle-only Renamers,
  which prove bundle.yaml is also honored and takes precedence).
- **Caveat / to confirm before Phase 5:** the exact 6.5 config key name that turns inline
  parsing on/off is not yet knowable from this pre-6.5 environment. Per session rule,
  before writing any engine/flag directive I will read the loader's `BundleParser` source
  (or current pyRevit docs) to confirm the literal key name — I will not guess it. Phase 5
  ("turn the opt-in OFF") only applies *if* the environment is upgraded to 6.5 and that
  flag is then switched ON as a stopgap; today there is nothing to turn off.

---

## End notes — out of scope (no action)

- `lib/Samples/*.py` (CreateElements, TranslateCSharp, Transactions, TemplatePyRevitMin):
  these carry `__title__`/`__doc__` but live in `lib/`, are **not** `.pushbutton` bundles,
  and are never rendered on the ribbon. Excluded.
- `lib/pychilizer/__init__.py` `__author__ = 'Archilizer'`: third-party vendored library,
  not ours. Excluded.
- `_template/Simple_Tool.pushbutton` & `_template/WPF_Tool.pushbutton`: scaffolding
  templates with placeholder `<TOOL_NAME>`; not loaded as live buttons. Will be addressed
  in Phase 4/5 (update the templates so new tools default to bundle.yaml metadata), **not**
  in the Phase-2 button migration.

---

## Recommended sequencing (for your approval, not yet acted on)

- **Phase 1 pilot candidate:** `Help/Report Bug` — simplest possible case
  (`__title__` + `__doc__` only, no two-line title, no bundle.yaml yet, no `__context__`,
  no engine, single-file simple tool). Creating its bundle.yaml and confirming the label +
  tooltip render identically cleanly validates the whole approach and the bundle-overrides-
  inline precedence assumption.
- **Phase 2 real work** reduces to: create 6 missing bundle.yaml files, normalize
  `LevelElevationRenamer` to match its 15 siblings, and decide the divergent titles
  (section 1 ⚠ rows) — your call whether the ribbon's *current* (bundle.yaml) wording is
  the keeper. Suggested panel order, simplest first:
  **Help → Dev → Parameters → model → Views**, then revisit the already-bundled panels
  (Links, Sheets, Legends, Renamer, Coordination, Families) only to add `author`/version
  and remove dual-source in Phase 5.
