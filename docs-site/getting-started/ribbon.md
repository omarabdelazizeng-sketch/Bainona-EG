# The Bainona Ribbon

A comprehensive tour of the **Bainona** tab on the Autodesk Revit ribbon, its 13 panels, and all integrated BIM tools.

---

## Ribbon Layout Overview

The Bainona tab integrates automation tools across the entire project lifecycle—from link coordinate management and sheet production to model cleanup and family health auditing.

Panels are registered across the ribbon in the following sequence:

```
Dev ➔ Links ➔ Views ➔ Families ➔ Model ➔ Structure ➔ Parameters ➔ Select ➔ Template ➔ Coordination ➔ Electrical ➔ Sheets ➔ Help
```

---

## Panels & Tools Breakdown

### 1. Dev Panel
Controls developer diagnostics, UI themes, and extension preferences.

- **Stack:**
    - [About Bainona](../tools/dev/about-bainona.md): Extension version, build metadata, and diagnostic paths.
    - **Theme:** Toggles between Light and Dark (Field Atlas Blue) UI themes across all Bainona windows.
    - **Panels:** Customizes ribbon panel visibility preferences.

---

### 2. Links Panel
Audits, links, and coordinates external Revit and CAD files.

- **Stack (`col1.stack`):**
    - [Link Manager](../tools/links/link-manager.md): Central dashboard to pin, unpin, repath, reload, and audit linked RVT models.
    - [Link to All Sites](../tools/links/link-to-all-sites.md): Batch-place a link across all named shared sites in a master project.
    - [Sync Link Coords](../tools/links/sync-link-coords.md): Re-aligns drifting link instances back to their recorded shared site locations.
- **Pushbutton:**
    - [DWG Layers](../tools/links/dwg-layers.md): Manage CAD link and import layer visibility, color overrides, and line weights per view or across multiple views with JSON profiles.

---

### 3. Views Panel
Batch view creation, view template management, and property editing.

- **Stack (`Column2.stack`):**
    - [View Manager](../tools/views/view-manager.md): Spreadsheet-style bulk view editor, view template duplicate/delete, template settings transfer, and plan view range batch-editing.
    - [Views From Levels](../tools/views/views-from-levels.md): Generate floor plans, ceiling plans, and structural plans across selected levels in bulk.
    - [Room Views](../tools/views/room-views.md): Automatically generate plan callouts, four interior elevations, and cross-sections for placed rooms.

---

### 4. Families Panel
Multi-project family deployment, health auditing, and asset management.

- **Pushbutton:**
    - [Family Reloader](../tools/families/family-reloader.md): Reloads `.rfa` families across multiple closed or open projects. Includes integrated tabs:
        - **Batch Reload:** Reload families into multiple project files with worksharing sync.
        - **Family Library:** Export project families to categorized folder structures, or browse and load external library files.
        - **Family Health:** Read-only audit dashboard identifying unplaced families, unused types, in-place families, and name collisions with Excel export and canvas instance selection.
        - **Family Thumbnail:** Batch-generate standardized, centered 3D shaded preview thumbnails for family libraries.

---

### 5. Model Panel
Modeling automation, geometrical reordering, and annotation helpers.

- **Stack (`col1.stack`):**
    - [Ramp Builder](../tools/model/ramp-builder.md): Parametric modeling of ADA-compliant switchback and straight ramps with automatic landings.
    - [Tread Numbers](../tools/model/tread-numbers.md): Number stair risers and treads according to architectural code.
    - [Renumber](../tools/model/renumber.md): Renumber elements along a line, polyline path, interactive pick sequence, or multi-column sort with duplicate conflict detection.

---

### 6. Structure Panel
Dedicated structural engineering and detailing utilities.

- **Pushbutton:**
    - **Water-Proofing:** Specialized tool for applying and modeling structural foundation waterproofing membrane layers.

---

### 7. Parameters Panel
Bi-directional data exchange, parameter concatenation, and shared parameter management.

- **Pushbuttons:**
    - [Batch SP Import](../tools/parameters/batch-sp-import.md): 4-step wizard to bind shared parameters across multiple `.rvt` and `.rte` files. Includes the in-place **Shared Parameter File Editor** for safe text file management.
    - [Data Link](../tools/parameters/data-link.md): High-performance modeless workspace to audit and batch-edit instance/type parameters, change family types, manage rooms/spaces, and round-trip data with Excel via a 3-way conflict preview.
    - [Parameter Link](../tools/parameters/parameter-link.md): Compose multi-part parameter values (e.g. `{Level} - {Category} - {Mark}`) into target String or Integer parameters using reusable rule sets.
    - [Parameter Extractor](../tools/parameters/parameter-extractor.md): Extract element coordinates (X, Y, Z), bounding box dimensions, curve lengths, angles, and IDs into instance parameters for schedules and tags.

---

### 8. Select Panel
Advanced spatial filtering, rule queries, and true 3D geometric measurement.

- **Pushbuttons:**
    - [Smart Filter](../tools/select/smart-filter.md): Query elements using nested AND/OR parameter logic; apply canvas actions (Select, Show, Isolate, Section Box, Hide); visualize by parameter with drafting legends; filter by room containment.
    - [3D Ruler](../tools/select/3d-ruler.md): Measure true 3D spatial distances, delta coordinates (dX, dY, dZ), horizontal run, slope percentage, and pitch angles between any two points in any view on host or linked elements.

---

### 9. Template Panel
Project standard enforcement, style consolidation, and model hygiene.

- **Stack 1 (`col1.stack`):**
    - **Renamer (Pulldown):** 16 dedicated category renamers (Views, Sheets, Families, Types, Levels, Object Styles, Line Patterns, Fill Patterns, Materials, Worksets, etc.).
    - **Legends (Pulldown):** Annotation Legend, Model Type Legend, and Symbol & Detail Catalog generators.
    - [Standards Manager](../tools/template/standards-manager/update-line-weights.md): Update line weight scales across project templates.
- **Stack 2 (`col2.stack`):**
    - [Merge & Purge Styles](../tools/template/merge-purge-styles.md): Consolidate duplicate graphic and annotation styles (text, dimensions, regions, line styles, patterns) and purge zero-use styles with verified reassignments.
    - [Model Cleanup](../tools/template/model-cleanup.md): Audited model hygiene dashboard to delete unused templates, filters, unplaced views, empty sheets, CAD imports, and unplaced spatial elements with zero-cascade protection.

---

### 10. Coordination Panel
Multidisciplinary coordination, builder work management, and workset enforcement.

- **Pushbuttons:**
    - [Builder Work Manager](../tools/coordination/builder-work-manager.md): Track and manage MEP builder work openings and wall/slab penetrations.
    - [Workset Rules](../tools/coordination/workset-rules.md): Assign model elements to user worksets automatically by category, family/type wildcards, levels, and parameter conditions with live preview.

---

### 11. Electrical Panel
Electrical engineering workflows and calculation links.

- **Pushbutton:**
    - **Panel Load Bridge:** Synchronize electrical panel schedule loads and calculation data with engineering spreadsheets.

---

### 12. Sheets Panel
Drawing publication, sheet metadata management, and external table placement.

- **Stack (`col1.stack`):**
    - [Sheet Studio](../tools/sheets/sheet-studio.md): Complete sheet environment for editing numbers and parameters, managing placeholders, matrix revision scheduling, cloud removal, and multi-format publishing (PDF, DWG, DGN, DWF, NWC, IFC + IDS check, schedules to Excel) with issue tracking.
    - **Sheet Layout (Pulldown):**
        - [Align Grids](../tools/sheets/sheet-layout/align-grids.md): Synchronize grid extents across views.
        - [Align Viewports](../tools/sheets/sheet-layout/align-viewports.md): Align plan viewports across sheets by model coordinates with optional crop/title matching.
        - [Position Crop](../tools/sheets/sheet-layout/position-crop.md): Position and size crop boundaries across views.
        - [Match Title](../tools/sheets/sheet-layout/match-title.md): Replicate viewport title position and line length.
- **Pushbutton:**
    - [Excel Table](../tools/sheets/excel-table.md): Place Excel spreadsheets into native Revit drafting views as vector Text Notes and Detail Curves with live re-sync.

---

### 13. Help Panel
Bug reporting and diagnostic logs.

- **Stack (`col1.stack`):**
    - [Report Bug](../tools/help/report-bug.md): Submit diagnostic error reports and screenshots directly to the Bainona development team.
    - [View Logs](../tools/dev/view-logs.md): Open pyRevit session logs and trace error logs.
