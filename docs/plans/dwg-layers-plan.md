# DWG Layers — Build Plan & Architecture

Date: 2026-11-21 · Scope: Bainona.tab / Links.panel · Tool: `DWG Layers.pushbutton` · Version: `1.0.0.0 pending test`

## 1. Why & Inspiration
Revit's native Visibility/Graphic Overrides (V/G > Imported Categories) dialog is tedious for multi-CAD workflows:
each CAD file must be expanded manually, layer colours and line weights require multiple nested clicks, and there is no quick multi-view propagation, layer isolation, or layer profile save/load.
Inspired by DiStem CAD Manager's "Manage Layers", **DWG Layers** provides a streamlined, searchable, single-grid control centre for all imported and linked CAD layers in the active document.

## 2. Architecture & File Structure
```
Bainona-EG.extension/
├── lib/bainona/
│   └── dwg_layers_logic.py          ← Pure Python 2.7 + 3 logic (model, diff, profiles, atomic save)
└── Bainona.tab/Links.panel/
    ├── bundle.yaml                  ← layout: [col1, DWG Layers]
    └── DWG Layers.pushbutton/
        ├── bundle.yaml              ← Tool registration, tooltip, Version = 1.0.0.0
        ├── icon.png                 ← 32x32 CAD layered linework icon
        ├── icon.dark.png            ← Dark theme variant
        ├── DwgLayersUI.xaml         ← Main WPF layout (Field Atlas Blue theme)
        ├── ViewPickerUI.xaml        ← Multi-view selection subdialog
        ├── ProfileDialogUI.xaml     ← Profile save/apply subdialog
        ├── dwgl_window.py           ← OABaseWindow subclasses (data collection only, NO Revit writes)
        ├── script.py                ← Read model, ShowDialog(), TransactionGroup write, reopen loop
        └── TEST_CASES.md            ← Verification matrix
```

## 3. Data Flow & Transaction Guarantees
1. **Extraction (Read-Only)**:
   - Collects `ImportInstance` elements (`GetTypeId` -> CAD link/import type name, instance count, view-specific state).
   - Collects layers as `Category.SubCategories` (reads active view `GetCategoryHidden` and `GetCategoryOverrides`).
   - Collects views: checks `BuiltInParameter.VIS_GRAPHICS_OVERRIDES_IMPORT` against `template.GetNonControlledTemplateParameterIds()`; template-controlled views are disabled with explanatory tooltips.
2. **Interactive Staging (WPF)**:
   - TwoWay ObservableCollection bindings in DataGrid.
   - Inline colour swatch palette (CAD presets + hex input), line weights (1-16, By layer).
   - Quick filters: literal search, DWG file filter, visibility filter, Isolate ticked.
   - Profile JSON v1: saves layer state by name, applies across DWGs/views, reports unmatched layers.
3. **Execution (`script.py`)**:
   - Executes strictly AFTER `ShowDialog()` returns.
   - Wraps entire run in one `TransactionGroup("DWG Layers")`.
   - Iterates target views with one `Transaction` per view; skips template-controlled views.
   - Writes visibility (`view.SetCategoryHidden`) and overrides (`view.SetCategoryOverrides`).
   - Uses `bainona.transactions.commit()` / `assimilate()` / `safe_rollback()`. A `Pending` commit halts the run.
   - Read-back verification: probes `view.GetCategoryHidden()` on changed layers to guarantee Revit accepted the changes.
   - Prints markdown report table to pyRevit output window.
   - Reopen loop: re-reads document state and reopens the dialog so the user can continue working seamlessly.

## 4. Future Extensions (Roadmap)
- **CAD Tracing to Revit Elements**:
  - Automatically trace CAD geometry on selected layers to native Revit elements (e.g. wall centreline/finish faces to `Wall.Create`, columns/grids to `Grid.Create` / `FamilyInstance`).
  - Layer-to-Category mapping wizard with layer geometry type inspection (Lines, PolyLines, Arcs).
- **Move DWG to UCS / Coordinate Alignment**:
  - Align linked/imported DWGs to Revit Survey Point, Project Base Point, or user-selected grid intersection.
  - Transform DWG instance location matching DWG User Coordinate System (UCS) origin to host coordinates.
