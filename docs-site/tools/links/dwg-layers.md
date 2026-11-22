# DWG Layers

Manage the visibility, graphic color overrides, and line weights of imported and linked AutoCAD DWG layers across any or all views in the model from a single searchable interface. Show, hide, or isolate layers, apply AutoCAD palette colors, and save reusable layer profiles as JSON.

!!! info "At a glance"
    - **Ribbon:** Bainona → Links → DWG Layers
    - **Use it to:** show, hide, recolour, and override line weights of linked/imported DWG layers across single or multiple views using JSON profiles
    - **Revit:** 2021 – 2026

!!! warning "Pending live Revit verification"
    This tool was implemented overnight (v1.0.0.0) and passed all offline unit test suites and XAML renders. Live verification in Autodesk Revit is pending. Always test DWG layer overrides on a detached or disposable project copy first.

## What it does

Revit's native Visibility/Graphic Overrides dialog (*V/G → Imported Categories*) makes managing CAD linework painful: every DWG must be expanded individually, layer colors and line weights require navigating deep modal dialogs, and there is no direct way to isolate layers, copy overrides across multiple views, or save layer configurations for future use.

DWG Layers replaces this with a dedicated control center for all CAD geometry:

- **Unified Layer Grid:** Lists all imported and linked DWGs with instance counts, view-specific indicators, and member layers in a single searchable table.
- **Instant Layer Visibility:** Show, hide, or isolate ticked layers with one click.
- **Graphic Overrides:** Recolor layers using standard AutoCAD indexed color presets (Red, Yellow, Green, Cyan, Blue, Magenta, White/Black, Grayscale) or custom RGB hex codes. Override line weights from 1 to 16 or reset to *By layer*.
- **Multi-View Propagation:** Apply layer visibility and graphic overrides to the active view or propagate them across multiple selected views (e.g. all Level 01 floor plans, ceiling plans, and sections).
- **Template Lock Awareness:** Detects views where imported categories are controlled by a View Template (`VIS_GRAPHICS_OVERRIDES_IMPORT`), automatically disabling them in multi-view targeting with clear tooltips.
- **Layer Profiles:** Save complete layer configurations (visibility, colors, weights) to JSON profiles to restore standard CAD presentation across projects or consultants.
- **Reset Overrides:** Clear custom colors and line weights for ticked layers in one click, restoring default CAD properties.

## When to use it

- Hiding distracting CAD text, dimensions, hatch patterns, or defpoints across linked site or floor plans.
- Highlighting specific CAD layers (e.g. surveyed boundaries, underground utilities, equipment footprints) in bold colors.
- Isolating a single CAD layer (e.g. structural grid lines) during coordination.
- Standardizing CAD linework colors across multiple drawing sheets before PDF export.
- Saving reusable layer profiles for consultant CAD backgrounds (e.g. "Architectural Background", "Structural MEP Screened").

## Step by step

1. Open **Bainona → Links → DWG Layers**.
2. Filter CAD files and layers:
    - Select a specific DWG file in the left panel, or select **All CAD Files** to view layers across all links.
    - Use the search bar to filter layer names with literal, case-insensitive matching.
    - Filter by layer status using the **All**, **Visible**, or **Hidden** pills.
3. Select and manipulate layers:
    - Tick the layers you want to adjust (or click **Select All** / **Select None**).
    - Click **Show** to make ticked layers visible, **Hide** to turn them off, or **Isolate** to hide all unticked layers in that DWG.
4. Set graphic color overrides and line weights:
    - To recolor layers, select ticked rows and choose a preset CAD color swatch from the toolbar, or enter a custom hex color code (e.g. `#808080` for screened gray).
    - To change line weight, pick a pen number from `1` to `16`, or choose `By layer` to use standard imported weights.
    - Click **Reset overrides** to clear custom colors and line weights back to default.
5. Select target views:
    - By default, overrides apply to the **Active View**.
    - To update multiple views, click **Apply to views…**: a sub-dialog allows you to search and tick target views. (Views controlled by a View Template are greyed out with an explanatory tooltip).
6. Save or load layer profiles:
    - Click **Profiles…** to open the profile manager.
    - Click **Save Profile** to export your layer visibility, color, and weight settings to a JSON file.
    - Click **Apply Profile** on another DWG or view to restore the saved layer configuration.
7. Click **Apply**:
    - DWG Layers commits all visibility and graphic overrides in a single Revit transaction group.
    - The window reopens with a summary report confirming applied changes.

## Options

| Option / Control | Panel | Description |
|:---|:---|:---|
| **CAD Links List** | Left Panel | Filterable list of all linked and imported CAD instances in the project. |
| **Search Box** | Filter Bar | Instant literal search across all layer names. |
| **Visibility Pills** | Filter Bar | Filters layer table to `All`, `Visible`, or `Hidden` layers. |
| **Show / Hide / Isolate** | Toolbar | Adjusts visibility flags for ticked layers. Isolate hides all unticked layers. |
| **Color Presets** | Toolbar | Palette of standard CAD colors plus custom hex input for graphic overrides. |
| **Line Weight** | Toolbar | Dropdown of Revit pen weights (1–16 or By layer). |
| **Reset Overrides** | Toolbar | Clears custom color and line weight overrides on ticked layers. |
| **Apply to views…** | Target Panel | Opens the multi-view selection dialog to apply overrides across several views. |
| **Profiles…** | Toolbar | Opens the JSON Layer Profile save/load dialog. |
| **Apply** | Footer | Commits visibility and graphic overrides to the document. |

## Safety & Undo

- **Single Undo Step:** All layer visibility changes, color overrides, and line weight assignments execute inside a single `TransactionGroup` ("DWG Layers") with sub-transactions per view. Pressing <kbd>Ctrl</kbd>+<kbd>Z</kbd> reverts all view overrides in one step.
- **View Template Protection:** Views where imported categories are governed by a View Template cannot accept direct category overrides. DWG Layers automatically detects `VIS_GRAPHICS_OVERRIDES_IMPORT` locks, disables those views in multi-view pickers, and alerts the user rather than failing mid-run.
- **Read-Back Verification:** Immediately after writing overrides, DWG Layers reads back `view.GetCategoryHidden` and `view.GetCategoryOverrides` to confirm that Revit accepted the graphic overrides before reporting success.
- **Original CAD Integrity:** DWG Layers alters only Revit view-specific graphic overrides (`OverrideGraphicSettings`); it never alters or overwrites external `.dwg` files on disk.

## Notes & limits

- **View Template Controlled Views:** To alter DWG layer settings on a view controlled by a View Template, update the View Template itself or use [View Manager](../views/view-manager.md).
- **Imported vs Linked CAD:** Both imported (embedded) and linked CAD files are supported; however, CAD blocks exploded into raw lines become native Revit detail lines and cannot be controlled via DWG Layers.
