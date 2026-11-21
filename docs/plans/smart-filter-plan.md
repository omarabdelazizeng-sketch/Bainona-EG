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

## 2. Later Phases

### Phase 2: Visualize (Colour by Parameter + Legend)
- **Temporary View Overrides:** Color-code elements in the active view based on discrete parameter values or numeric ranges (e.g., fire ratings, acoustic ratings, department allocations, installation phases).
- **Auto Palette Generator:** Distinct color assignment using Bainona's Field Atlas palette tokens and customizable color gradients.
- **Legend Creation:** Generate a temporary or permanent Graphic Legend on drafting or sheet views listing each color and its matching parameter value.
- **Reset State:** One-click clear of temporary graphic overrides.

### Phase 3: Contains (Spatial & Bounding Containment)
- **Room & Space Containment:** Filter elements that physically reside inside specific Rooms, MEP Spaces, or MEP Zones.
- **Area & Level Containment:** Filter elements within Gross Building / Gross Internal Areas or bounding level limits.
- **Scope Box & Bounding Box Filter:** Match elements geometrically intersected by chosen Scope Boxes (`OST_VolumeOfInterest`) or user-picked bounding volumes.
- **Linked Elements Support:** Read and evaluate elements inside linked RVT models for spatial clashes or containment checks.
