---
name: bainona-docs
description: Design system, structure, and workflow for the Bainona Tools documentation site (MkDocs Material in docs-site/). Use whenever creating, editing, styling, or previewing pages on the docs site — it captures the locked brand palette, homepage/tool-page patterns, run commands, and Material gotchas so the design stays consistent and isn't re-derived.
---

# Bainona Tools — Documentation Site

The published docs live in **`docs-site/`** (kept separate from the internal `docs/` dev notes).
Built with **MkDocs + Material**. Audience: the internal Bainona team (assume Revit fluency,
practical tone, no marketing fluff).

## Run / preview

```bash
# from the repo (or worktree) root — needs CPython 3, NOT the plugin's IronPython 2.7
pip install -r requirements-docs.txt        # one-time: installs mkdocs-material
python -m mkdocs serve -a 127.0.0.1:8000     # live preview, auto-reloads on save
python -m mkdocs build --strict              # validate before committing
```

The workflow is **live-preview driven**: keep `mkdocs serve` running, the user watches
`http://127.0.0.1:8000/` and reacts; every saved file auto-refreshes the browser in ~1s.
Work **one page / one design aspect at a time** — never dump many finished pages at once.

## Brand palette (pixel-exact from docs/Assets/BEC Logo.png)

Defined as CSS variables in `docs-site/stylesheets/extra.css`:

| Token | Hex | Use |
|---|---|---|
| `--bec-primary` | `#2A588D` | Exact logo blue — header, hero, links, card accents |
| `--bec-primary-dark` | `#1A3A6B` | BrandNavy (matches the WPF tools) — hover, hero gradient end |
| `--bec-accent` | `#3E7CB1` | Links, active states, card hover border |
| `--bec-ink` | `#1C2530` | Body text |
| `--bec-surface-alt` | `#F5F7FA` | Code blocks, cards |

Material's named palettes can't hit these exactly, so `palette.primary/accent` is set to
`custom` and the real colors are applied by overriding `--md-primary-fg-color` etc. in
`extra.css`. **Never hardcode hex in pages — always use the `--bec-*` variables.**

## Typography (locked)

- **Headings + site title + nav tabs + hero**: `Chakra Petch` (squared/technical, echoes the
  logo). Loaded via `@import` at the top of `extra.css` and applied with a CSS font-family rule.
- **Body**: `IBM Plex Sans` (set as `theme.font.text` in `mkdocs.yml`).
- **Code**: `JetBrains Mono`.

## Logo handling

The source logo has a **solid white background**. For the navy header it must be knocked out:
- `assets/logo-white.png` — white strokes, transparent bg → used as the header `logo`
- `assets/logo-blue.png` — brand-blue strokes, transparent bg → used as the `favicon`
- Regenerate with: knock out white via `alpha = 255 - min(r,g,b)`, recolor strokes (see git history).

## Locked design system

**Homepage = Direction C "Tool Catalog"** (`docs-site/index.md`):
- Compact **navy gradient hero** (`.bec-hero`): title + one-line tagline + two `.md-button`s.
  Hides nav + toc via page front matter (`hide: [navigation, toc]`).
- **Grid of tool cards** (Material `.grid.cards`) with `:material-*:` icons; cards lift and
  show a brand-accent border on hover (styled in `extra.css`).
- A `!!! tip` callout flags tools not yet documented.

**Backlog (not yet built):**
- Direction B "Bold Hero" full landing page — bigger branded banner with logo, tagline,
  CTA buttons. Nice-to-have, deferred by the owner.
- Homepage **panel cards with hover-reveal**: each card = a ribbon panel/tab name; hovering
  reveals the tools inside it. **Design ONE card first, get owner approval, then replicate.**

### Layout & navigation (locked)

- **Top nav tabs** (`navigation.tabs`): Home · Getting Started · Tools · Changelog.
- **Repo link** top-right via `repo_url` / `repo_name` (omarabdelazizeng-sketch/Bainona-EG).
- The **Tools** tab mirrors the full Revit ribbon: one collapsible section per **panel**
  (Coordination, Links, Sheets, Template, Views, Model, Parameters, Families, Dev, Help),
  each containing its tool buttons as pages. Pulldowns (Sheet Layout, Renamer, Legends,
  Standards Manager) are nested sub-groups.
- Files live at `docs-site/tools/<panel>/<tool>.md` (pulldowns:
  `docs-site/tools/<panel>/<pulldown>/<tool>.md`). All 37 tool pages exist as drafts.
- `navigation.sections` is intentionally OFF (the Tools tree is large — keep it collapsible).

### Tool page template

Every tool page under `docs-site/tools/` follows one structure:

```
# <Tool name>
## What it does          ← one paragraph, plain language
## When to use it        ← the trigger / scenario
## Step by step          ← numbered, screenshots inline
## Notes & limits        ← admonitions for gotchas
```

Use Material admonitions (`!!! note`, `!!! warning`, `!!! tip`) for callouts.
The first written tool page — `tools/links/sync-link-coords.md` — is the reference
implementation of this template; copy its shape for new pages.

### Images / screenshots

- Click-to-zoom is on via the **glightbox** plugin (`mkdocs-glightbox`, pinned in
  `requirements-docs.txt`, listed under `plugins:` alongside `search`).
- Store images at `docs-site/assets/tools/<panel>/<tool>/<name>.png`.
- Embed with a captioned figure (needs `md_in_html`, indent it inside list steps):

  ```html
  <figure markdown>
    ![Alt text](../../assets/tools/<panel>/<tool>/<name>.png){ loading=lazy }
    <figcaption>Caption — click to zoom.</figcaption>
  </figure>
  ```
  Path is relative: from `tools/<panel>/<tool>.md` the assets root is `../../assets/`.
- Until real screenshots exist, branded **placeholder PNGs** stand in (generated with
  PIL — navy header + "Replace this file" hint). Swapping in a real PNG at the same
  path just works. Figures get a rounded border via `extra.css`.
- **Keep screenshots generic — no client data.** Real project file names (e.g.
  `2109-BEC-1BT1-SD-R24.rvt`) must not appear. For plain text-result dialogs, render a
  generic block in the page instead of a screenshot (use `{FLAT-TYPE}-{DISCIPLINE}`
  placeholders). For UI screenshots that carry identifying text, shoot on a sample file
  or redact. The user drops new screenshots in `Desktop/Bainona docs/<Tool>/`; copy them
  into the assets path from there.

## Bilingual EN / AR (structure live, content pending)

- Plugin: **mkdocs-static-i18n** (`docs_structure: suffix`, `fallback_to_default: true`).
  English = `page.md`, Arabic = `page.ar.md`. Untranslated pages fall back to English.
- A **language switcher** (English / العربية) sits in the header automatically.
- **RTL + Arabic fonts**: `extra.css` swaps to `IBM Plex Sans Arabic` (body) and `Cairo`
  (headings) under `[dir="rtl"]`; code blocks are forced back to LTR. Material applies
  `dir="rtl"` on Arabic pages automatically.
- `navigation.instant` is **removed** — it's incompatible with the i18n switcher (the
  build warns, and `--strict` fails on it).
- Only `index.ar.md` exists so far (demo homepage). **Translate pages later, once the
  English content is stable** — owner's explicit choice to avoid re-translation churn.

## Read tool source from the MAIN repo, not the worktree

The docs live in a git **worktree** whose branch lags the user's active plugin development
in the **main repo**. Always read a tool's `script.py` / `*_window.py` / `*.xaml` from the
main working copy (`…/Bainona-EG/Bainona-EG.extension/…`), NOT the worktree copy, or the
page will miss finished features. Example: Link Manager v1.3 in main added Pin All / Unpin
All / Export / Repath + Attachment/Pinned/Size/Modified columns that the worktree copy
lacked. The user drops screenshots in `Desktop/Bainona docs/<Tool>/`.

## Material setup notes / gotchas

- After `pip install`-ing a new plugin, **restart `mkdocs serve`** — a running server
  can't load plugins added after it started (config-reload errors with "not installed").

- Icons in cards/content use `:material-...:` — requires the `pymdownx.emoji` extension
  configured with `material.extensions.emoji.twemoji` / `to_svg` (already in `mkdocs.yml`).
- `attr_list` + `md_in_html` are required for `.grid.cards` and `{ .md-button }` — keep them on.
- The `site/` build output is git-ignored.
- The big "MkDocs 2.0" warning on every build is just an informational notice — not an error.

## Hosting plan

One `mkdocs build` → deploy the same `site/` to **two** homes:
1. **GitHub Pages** (auto-deploy workflow — to be added).
2. **Internal company server** (copy/sync `site/`).

## Git / safety

All docs work happens on the worktree branch, merged to `main` via PR only — never commit
docs to `main` directly. `main` stays untouched until the owner approves.
