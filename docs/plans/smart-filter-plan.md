# Smart Filter — Build Plan

Date: 2026-11-21 · Placement: `Bainona.tab/Select.panel/` · Type: Modeless WPF tool (IronPython 2.7 + Revit API)
Inspired by DiRoots OneFilter + SectionBoxer + Hide in Views, rebuilt cleanly with native Bainona architecture.

---

## 1. What It Does (v1.0.0.0)

Smart Filter is Bainona's tool for rule-based model inspection, element filtering, and bulk view actions. It gives BIM managers and modelers a modeless workspace to query elements by parameter criteria and immediately take action in Revit.

### Key Capabilities
- **Three Scopes:** Whole model, Active view, or Current selection. Pre-selection opens on Current selection.
- **Category Tree:** Live instance counts for Model and Annotation categories, search filter, and "Hide Unchecked" toggle.
- **Nested Rule Builder:**
  - Multi-level Boolean logic (nesting up to 2 levels) with top-level `Match ALL (AND)` / `Match ANY (OR)` and per-group logic toggles.
  - Storage-aware operators:
    - **Text:** `equals`, `not equals`, `contains`, `does not contain`, `begins with`, `ends with`, `is empty`, `is not empty` (case-insensitive, literal, Arabic-safe).
    - **Number:** `=`, `≠`, `>`, `≥`, `<`, `≤`, `is empty`, `has value` (compares raw internal numbers; input strings parsed using Revit's `UnitFormatUtils.TryParse` against `doc.GetUnits()`).
    - **Yes/No:** `is Yes`, `is No`.
    - **ElementId:** `equals`, `not equals` by display name.
  - Dropdown of existing distinct parameter values for rapid rule entry.
  - Absent parameter handling: absent parameters match only `is empty`.
- **Results Grid:**
  - Displays Element ID, Category, Family, Type, and all columns referenced in the active rules.
  - Summary match count: e.g. `"312 of 4,180 elements match"`.
  - In-grid text search across all visible columns, sortable headers, and range ticking with Shift/Ctrl.
- **Model Actions (Ticked Rows or All Results):**
  - **Select:** Updates Revit's active selection.
  - **Show:** Zooms Revit's view directly to the elements.
  - **Isolate:** Temporarily isolates elements in the active view (`Transaction: "Smart Filter: Isolate"`).
  - **Section Box:** Creates or updates a dedicated 3D isometric view named `"Smart Filter"` with a 1-foot-padded bounding box (`Transaction: "Smart Filter: Section Box"`).
  - **Hide in Views:** Opens a sub-dialog to bulk hide or unhide filtered elements across floor plans, ceiling plans, sections, or 3D views in a single transaction (`Transaction: "Smart Filter: Hide in views"`), reporting views skipped due to View Template control.
  - **Save as Selection Set:** Creates a native Revit `SelectionFilterElement` with inline name entry and overwrite protection (`Transaction: "Smart Filter: Save selection set"`).
- **Rule Sets:** Atomic JSON save, load, and delete in `%APPDATA%\Bainona\smart_filter\rules`, reporting columns that the active model lacks.

---

## 2. Phase 2: Visualize & Contains (v1.0.0.0 Phase 2)

Smart Filter now includes three tabs: **Filter**, **Visualize**, and **Contains**, which act on the current filter results (or the whole scope if no filter was run).

### Visualize (Colour by Parameter + Legend)
- **Column Picker:** Result columns plus all discovered parameter specs of the ticked categories.
- **Distinct Values Grid:** Natural sort via `data_link_logic`, `(blank)` first, with counts and colour swatches per value.
- **Colour Schemes:**
  - **Random:** Stable, seed-based high-contrast palette generation.
  - **Gradient:** Two-colour gradient; numeric columns sorted by raw value.
  - **Custom:** Interactive swatch click opening an inline 24-preset palette grid plus hex box (pure WPF, no WinForms dialog).
- **Graphic Options:** Solid surface and cut pattern fill overrides (`<Solid fill>` with `IsSolidFill` fallback), optional projection line colouring, and optional halftone for other view elements.
- **Target Views:** Apply to the active view or chosen views via the project view picker. Views controlled by a View Template locking V/G overrides are skipped and reported.
- **Clear Colours:** One-click reset of overrides using a fresh `OverrideGraphicSettings`, tracked persistently in `%APPDATA%\Bainona\smart_filter\visualize.json`.
- **Drafting Legend:** Generates a new drafting view `"Smart Filter Legend - <column>"` with rectangular filled regions (types created/reused named `"SF <hex>"`) and text notes per value.

### Contains (Spatial & Bounding Containment)
- **Container Kinds:** Rooms, Spaces, Areas, and Scope Boxes.
- **Container List:** Searchable checklist with instance counts and tick/untick actions.
- **Representative Test Point:** Derived from `LocationPoint`, `LocationCurve` midpoint, or BoundingBox centre.
- **Spatial Evaluation:**
  - Rooms & Spaces: via `doc.GetRoomAtPoint` and `doc.GetSpaceAtPoint` using active view phase or last document phase.
  - Areas: via 2D point-in-polygon ray casting over area boundary loops (including inner holes) on the level elevation plane.
  - Scope Boxes: via transformed bounding box evaluation (`Transform.Inverse.OfPoint`).
- **Contains Grid:** Displays Element ID, Category, Family, Type, Container Number, and Container Name (or `(none)`).
- **Actions:**
  - **Select Elements:** Selects elements residing inside currently ticked containers.
  - **Write to Parameter:** Batch-writes container values into a chosen writable text instance parameter using tokens (e.g. `"{Number} {Name}"` via `name_tokens.render_tokens`) in a `TransactionGroup` with sub-transactions of 100 elements, skipping owned/read-only parameters, with read-back verification.

---

## 3. Future Enhancements

### Phase 3: Advanced Linked Spatial Queries
- **Linked Elements Support:** Read and evaluate elements inside linked RVT models for spatial clashes or containment checks.
- **Level & Elevation Bounding:** Filter elements within explicit 3D level slice limits.
