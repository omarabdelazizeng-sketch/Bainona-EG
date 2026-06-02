# Template Legend Tools — Implementation Plan

Status: **IMPLEMENTED v1.0 (2026-06-02)** — 3 tools live in
`Bainona.tab/Template.panel/col3.stack/`, shared helpers in `lib/bainona/legend.py`.
Pending: real-Revit smoke test + final icons. (Helpers landed in the modular
`bainona` package, not `oa_utils.py`, to match the current architecture.)
Author: planning pass, 2026-06-02
Source: `Template.panel.rar` (pyChilizer "Template" panel — 6 buttons)

This plan consolidates the **6 pyChilizer buttons → 3 Bainona WPF tools**, rebuilt fully
in the Bainona stack (no `rpw`, no `pychilizer`), following CLAUDE.md rules.

---

## 1. Source analysis (what we are copying)

All six originals share one algorithm:

> Pick a point in the active view → collect every element of one kind → sort →
> for each, draw a **graphic sample + a text label**, cascading down by a
> view-scale-aware offset → all inside one transaction.

| Original button | Places | Grouping | Config | Notes / bugs |
|---|---|---|---|---|
| List Detail Items | One instance of each Detail Component family/type (view-based + curve-based) | family → type, bold family header | none | **Bug:** `cb_sym_placer` references `new_vb_sym` instead of `new_cb_sym` |
| List Filled Regions | Rectangle filled with each `FilledRegionType` | flat, sorted | FlexForm: text style, box W/H, offset | scales by `view.Scale/100` |
| List Line Styles | Short detail line per line subcategory | flat, sorted | FlexForm: text style, vertical offset | uses `cat.SubCategories` of `OST_Lines` |
| List Text Styles | Text note rendered in each `TextNoteType` | flat, sorted | none | spacing derived from each style's `TEXT_SIZE` |
| List Project Symbols | One instance of each annotation symbol/tag | category → family → type | category multi-select (remembered) | **Legend view only** |
| List Walls | Wall (floor plan) or legend component (legend) per **basic** WallType | flat, sorted | remembered: compact/spaced, text style, bold, include buildup | only `Kind == Basic` |

### Dependencies that must be removed
- `rpw.ui.forms.*` (FlexForm/ComboBox/CheckBox) → replace with Bainona WPF three-file pattern.
- `from pychilizer import units, database` → port the two helpers we actually use:
  - `units.convert_length_to_display_string(width, doc)` — used by walls buildup text.
  - `database.get_name(element)` — element name lookup.
- The inline `convert_length_to_internal(d_units)` helper is **duplicated in 3 scripts** → move once into `oa_utils`.

### CLAUDE.md violations to fix while porting
- `revit.doc` / `revit.uidoc` shortcuts → `__revit__.ActiveUIDocument.Document` / `.ActiveUIDocument`.
- `print(...)` → `output.print_md(...)`.
- bare/loose `except` → log via `traceback.format_exc()`.
- Fix the `new_vb_sym` typo bug noted above.

---

## 2. Target structure

A new **`Template.panel`** in the Bainona tab, with the 3 consolidated buttons in a
**new column (stack)** — leaving room to add the original buttons in their own columns later:

```
Bainona.tab/
└── Template.panel/
    └── col1.stack/                            ← the new column
        ├── Annotation Legend.pushbutton/      ← Tool ①
        ├── Symbol & Detail Catalog.pushbutton/← Tool ②
        └── Model Type Legend.pushbutton/      ← Tool ③
```

Panel name mirrors the source (`Template.panel`). The 3 buttons sit in one new stack
column; additional columns can be added to the same panel later.

Each pushbutton = standard Bainona **WPF three-file tool**:
- `script.py` — thin entry; builds settings/dialog, calls `ShowDialog()`, then does **all** Revit writes after it returns.
- `_window.py` — `Window` subclass, event handlers only, **no Revit writes**.
- `UI.xaml` — layout, injects `OAStyles.xaml` via the absolute-path pattern.
- `bundle.yaml`, `icon.png`, `icon.dark.png`.

**Critical WPF rule** (CLAUDE.md): handlers stash choices into `window.result_*`; the
transaction runs in `script.py` after `ShowDialog()`. The "pick point" call also happens
in `script.py` *after* the dialog closes (it needs the active UI doc, not the WPF thread).

---

## 3. Shared helpers to add to `oa_utils.py`

These are used by 2+ of the new tools, so they belong in the shared lib:

| New helper | Signature | Purpose |
|---|---|---|
| `convert_length_to_internal(doc, value)` | `float` | display units → internal feet (replaces the 3 inline copies; version-guards `SpecTypeId.Length` vs pre-2021 `UnitType.UT_Length`) |
| `convert_length_to_display_string(doc, internal_value)` | `str` | internal → formatted display string (replaces `pychilizer.units`) |
| `get_text_note_types(doc)` | `{name → TextNoteType}` | text style picker source (used by all 3) |
| `get_default_text_type_id(doc)` | `ElementId` | fallback label style |
| `get_active_view_scale_factor(view)` | `float` | `view.Scale/100.0`, guarded for non-scaled views |
| `place_label(doc, view_id, point, text, type_id, bold=False)` | `TextNote` | unified label placer + optional bold (replaces 3 copies of `label_placer`/`set_bold`) |
| `ensure_pickable_view_or_alert(uidoc)` | `View` | wraps `PickPoint` with the friendly drafting-view alert from List Detail Items |

Keep their `output`-logging convention consistent with the existing link helpers.

---

## 4. Tool ① — Annotation Legend  (merges Line Styles + Filled Regions + Text Styles + Dimension Styles)

**Why merged:** all four "draw a swatch + label" and share the offset/scale machinery.

### Dialog (`_window.py` / `UI.xaml`)
- Checkboxes — *Include:* ☐ Text Styles ☐ Line Styles ☐ Filled Regions ☐ **Dimension Styles** (default all on).
- ComboBox — **Label text style** (this is the *font control* — see §7; the font/size/bold of the
  labels is governed by the chosen `TextNoteType`).
- Numeric — swatch width, box height, vertical (row) offset (mm).
- **New:** Numeric — **label gap** = horizontal space between the graphic and its text (mm). *(Was
  hardcoded in pyChilizer; now user-controlled — addresses request #4.)*
- **New:** Numeric — number of **columns** (wrap), default 1.
- **New:** Checkbox — "Add title header + date stamp".
- **New:** Checkbox — "Used in project only" (filter to types actually placed/used).
- Buttons: Generate / Cancel. Remember settings via `script.get_config()`.

### `script.py` flow (after dialog)
1. Read `window.result_*` (incl. `label_gap`, `label_text_type_id`).
2. `oa_utils.ensure_pickable_view_or_alert(uidoc)` + `PickPoint`.
3. One `Transaction("Annotation Legend")`:
   - If Text Styles: per `TextNoteType`, place note sized by its `TEXT_SIZE`.
   - If Line Styles: per `OST_Lines` subcategory, `NewDetailCurve` + assign `GraphicsStyle`, label at `gap`.
   - If Filled Regions: per `FilledRegionType`, build `CurveLoop` rectangle → `FilledRegion.Create`, label at `gap`.
   - If **Dimension Styles**: per `DimensionType` — draw a sample dimension and label it (details below).
   - Column wrapping: when running offset exceeds a height budget, reset Y and shift X by `column_offset`.

### Dimension Styles — implementation note (request #3)
There is no "swatch" for a dimension; we must **draw a real sample dimension** that uses the style:
1. Draw two short detail lines (a left and right tick) a fixed span apart via `NewDetailCurve`.
2. Collect their geometry **references** into a `ReferenceArray`.
3. `doc.Create.NewDimension(view, dimLine, refArray, dimensionType)` to create the dimension with
   the chosen `DimensionType`.
4. Place the style-name label at `label_gap` to the right.
This is more involved than the other three (it needs reference geometry, not just a curve), so it's
called out as the one piece carrying extra risk. **Decision: keep the helper tick lines** — they
stay in the view so each sample reads as a real, dimensioned element (not deleted after creation).

### Features added over originals
- Single point pick instead of separate runs; **dimension styles** added.
- User-controlled **label gap** and **label font** (text style); multi-column wrapping; title/date header; used-in-project filter.

---

## 5. Tool ② — Symbol & Detail Catalog  (merges Project Symbols + Detail Items)

**Why merged:** both place **family instances** grouped by family/type and label them.

### Dialog
- Category multi-select tree (port of `listsymbolsconfig` category list + the Detail Component
  category). Default set = the original tag/symbol list **plus** `OST_DetailComponents`.
- Checkbox — group by category (on) / flat.
- ComboBox — **Label text style** (font control, see §7).
- Numeric — columns, row offset, **label gap** (graphic→text horizontal space, mm).
- **New:** "Auto-create Legend view if none active" (Detail Items also allow drafting views).
- Remember chosen categories via `script.get_config()`.

### `script.py` flow
1. Resolve active view; if not legend/drafting and symbols require legend → offer to create one.
2. `PickPoint`.
3. One `Transaction("Symbol & Detail Catalog")`:
   - `ElementMulticategoryFilter` over chosen categories, `WhereElementIsElementType()`.
   - Build `category → family → type` ordered dict.
   - Per type: `Activate()` if needed, `NewFamilyInstance(point, sym, view)`, `Regenerate()`,
     read bounding box for row height, place type label; bold family/category headers.
   - Handle both view-based and curve-based detail components (fix the `new_cb_sym` bug).

### Features added
- One catalog covering tags **and** detail components.
- Auto-view creation; column wrapping; persistent category selection.

---

## 6. Tool ③ — Model Type Legend  (Walls, extended)

**Why extended:** the wall buildup/legend-component pattern generalizes to other
compound-structure system types via the same `GetCompoundStructure()` API.

### Dialog
- Checkboxes — *Include categories:* ☐ Walls ☐ Floors ☐ Ceilings ☐ Roofs (Walls default on).
- ComboBox — Vertical offset: Compact / Spaced.
- ComboBox — **Label text style** (font control, see §7).
- Checkbox — Bold headers.
- Checkbox — Include buildup (layers / thickness / material).
- **New:** Numeric — **label gap** = space between the wall/swatch and its text (mm). *(pyChilizer
  hardcoded this as `TEXT_OFFSET = 8.5`; now user-controlled — request #4.)*
- **New:** Checkbox — "Used in project only".
- **New:** Numeric — columns.
- Remember all via `script.get_config()`.

### `script.py` flow
1. `PickPoint`. Detect view type.
2. One `Transaction("Model Type Legend")`:
   - For each chosen category, collect element types, keep only valid `Basic`/compound kinds.
   - **Legend view:** copy a source `LegendComponent` per type, set `LEGEND_COMPONENT*` params
     (requires one seed legend component — keep the original's `alert_ifnot` guard).
   - **Floor plan view:** place actual model element (wall via `Wall.Create`, etc.) on the
     view's level (`get_level_from_view`).
   - Buildup text via `oa_utils.convert_length_to_display_string`; offset grows with layer count.
   - Bold header optional; column wrapping.

### Features added
- Floors/ceilings/roofs beyond walls.
- Used-in-project filter; column wrapping.

---

## 7. Cross-cutting upgrades (all three tools)

- **Bainona WPF + OAStyles** styling instead of rpw FlexForms.
- **Logging** through the `output`/`oa_utils` convention so runs appear in **View Logs**.
- **Remembered settings** per tool (`script.get_config`).
- **Multi-column wrapping** so long lists fit a sheet.
- **Title + date header** option.
- **"Used in project only"** filter.
- **Auto-create view** when the required view type isn't active.

### Label gap + font control (requests #4) — applies to all three tools
- **Label gap** — a numeric input (mm) in every tool sets the horizontal distance between the
  graphic and its label. pyChilizer hardcoded this (`TEXT_OFFSET`, `label_offset`); we expose it and
  remember it. Feeds the `point.Add(XYZ(gap, 0, 0))` in `oa_utils.place_label`.
- **Font / text type** — in Revit the **font face, size, and bold are properties of a
  `TextNoteType`**, not freely set per note. So "the type of font used" = the **Label text style**
  picker present in all three tools; choosing a style picks its font. Mechanics:
  - Picker is sourced from `oa_utils.get_text_note_types(doc)`.
  - If a desired font isn't available, the user duplicates a `TextNoteType` in Revit (Manage → Text)
    and it appears in the picker. We will **not** programmatically create fonts.
  - The existing **Bold** toggle still applies on top via `SetBoldStatus`.
  - *(Optional later)* a "Duplicate text style with font X" shortcut button — flagged as a stretch,
    not in initial scope.

---

## 8. Build order / milestones

1. `oa_utils` helpers (Section 3) + unit tests via `dev-scripts/validate.py`.
2. Tool ① Annotation Legend (simplest geometry, exercises the shared helpers).
3. Tool ③ Model Type Legend (reuses helpers, adds legend-component path).
4. Tool ② Symbol & Detail Catalog (most collection logic, category picker).
5. `docs/plugin-ideas.html` + CLAUDE.md status table updates; `VERSION.md` / `CHANGELOG.md` (minor bump — new tools).
6. Icons (`icon.png` / `icon.dark.png`) per button.

## 9. Risks / open questions

- **Dimension Styles (Tool ①)** — the only piece needing **reference geometry** (helper detail
  lines → `ReferenceArray` → `NewDimension`). Carries the most API risk; if a `DimensionType`
  can't be applied to a linear sample, that style is skipped + logged. **Resolved:** helper tick
  lines are kept in the view (not deleted) so each dimension sample stays a real dimensioned element.
- **Legend component seeding** — Tool ③ legend path needs one existing legend component;
  decide whether to auto-create or keep the original's "place one first" alert.
- **`Used in project only`** for annotation symbols means scanning instances per category —
  may be slow on large models; consider making it opt-in (it is, via checkbox).
- **Icons** — need 3 new icon sets matching Bainona style.
- **Panel** — confirmed: new `Template.panel`, 3 buttons in a new `col1.stack` column.
