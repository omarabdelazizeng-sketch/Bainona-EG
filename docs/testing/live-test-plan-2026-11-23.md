# Live-Test Plan: 20 Overnight Bainona Tools & Features

**Date for testing:** Monday, 2026-11-23  
**Target environment:** Autodesk Revit 2025 on a local, detached copy of a real project  
**Base git branch:** `integration/diroots-2026-11-22` / `docs/diroots-tools`  
**Total estimated testing time:** 154 minutes (~2.5 hours)

---

## 1. Before You Start

Follow these five rules before running any test cases in Revit:

1. **Perform a full Revit restart after checkout:**  
   Switching to the integration branch introduces new and updated shared Python modules under `lib/bainona/` (including `data_link_write.py`, `room_views_logic.py`, `xlsx_core.py`, and `ids.py`). PyRevit's **Reload** button does **not** purge cached `sys.modules` from Revit's active AppDomain. Close Autodesk Revit completely and relaunch it after checking out the branch.
2. **Work strictly on a detached copy of a real project:**  
   Open a representative production model with **Detach from Central** and **Preserve worksets** selected. Save it locally as a disposable test file (e.g. `Test_LiveProject_20261123.rvt`). Do **not** save back to or synchronize with the central model during testing.
3. **Prepare a small family folder copy:**  
   Copy 4–6 representative `.rfa` family files (doors, windows, casework, furniture) into a dedicated local scratch folder (e.g. `C:\Temp\Bainona_FamTest\`). This folder will be used for testing Family Library exports, loads, and Family Thumbnail generation without touching office library assets.
4. **Prepare an Excel workbook copy:**  
   Keep a standard `.xlsx` workbook ready with 2–3 sheets of basic text/numbers and column headers for testing Data Link round-trips and Excel Table vector imports.
5. **Keep the pyRevit output window visible:**  
   All Bainona tools log diagnostic preflights, version tags, execution chunk counters, worksharing skip notices, and transaction status reports directly to the pyRevit output window. Leave this window docked or accessible alongside the Revit canvas.

---

## 2. Testing Sequence & Tool Directory

Tools are ordered intentionally into three safety tiers:
- **Tier 1: Read-Only Tools (Nothing Written):** Tools that inspect, audit, query, or select geometry without altering Revit elements or saving files to disk.
- **Tier 2: Model Writer Tools:** Tools that write to Revit parameters, create views, or adjust viewport placement. These modifications are enclosed in transactional blocks and can be undone with <kbd>Ctrl</kbd>+<kbd>Z</kbd>.
- **Tier 3: Disk Writers & Destructive Purge/Cleanup Tools:** Tools that modify files on disk or permanently delete model elements and styles.

| # | Tool / Feature | Ribbon Location | Writes | Est. Time |
|---|---|---|---|:---:|
| 1 | **Family Health** | `Families` → `Family Reloader` → `Library…` → `Health` tab | **Nothing** (Read-only audit; optional Excel export) | 6 min |
| 2 | **Smart Filter** | `Select` → `Smart Filter` | **Nothing** (Query/selection/isolate; optional view/legend creation) | 8 min |
| 3 | **3D Ruler** | `Select` → `3D Ruler` | **Nothing** (Measure/clipboard; optional model line writes to model) | 6 min |
| 4 | **IDS Select Failing Elements** | `Sheets` → `col1.stack` → `Sheet Studio` → `Export` tab → `Failing elements…` | **Nothing** (Element selection; optional 3D isolate view) | 7 min |
| 5 | **Parameter Extractor** | `Parameters` → `Parameter Extractor` | **Model** (Instance parameters) & **Disk** (JSON profile) | 8 min |
| 6 | **Parameter Link** | `Parameters` → `Parameter Link` | **Model** (String & integer parameters) | 8 min |
| 7 | **Data Link** | `Parameters` → `Data Link` | **Model** (Parameters, type swaps, rooms) & **Disk** (Excel) | 10 min |
| 8 | **Renumber** | `model` → `col1.stack` → `Renumber` | **Model** (Sequence marks & numbers) | 8 min |
| 9 | **Workset Rules** | `Coordination` → `Workset Rules` | **Model** (Worksets; creates missing user worksets) | 7 min |
| 10 | **DWG Layers** | `Links` → `DWG Layers` | **Model** (View CAD visibility & overrides) & **Disk** (Profile) | 7 min |
| 11 | **Align Viewports** | `Sheets` → `col1.stack` → `Sheet Layout` ▾ → `Align Viewports` | **Model** (Viewport coordinates, crop boxes, titles) | 7 min |
| 12 | **Room Views** | `Views` → `Column2.stack` → `Room Views` | **Model** (Callouts, elevations, markers, sections) | 8 min |
| 13 | **View Manager Tabs** | `Views` → `Column2.stack` → `View Manager` | **Model** (Templates, V/G transfers, view ranges) | 9 min |
| 14 | **Excel Table** | `Sheets` → `Excel Table` | **Model** (Drafting views, TextNotes, DetailCurves) & **Disk** | 8 min |
| 15 | **Family Library** | `Families` → `Family Reloader` → `Library…` | **Disk** (Export `.rfa`) & **Model** (Load from Library) | 8 min |
| 16 | **SP File Editor** | `Parameters` → `Batch SP Import` → Step 2: `Edit SP file…` | **Disk** (Shared parameter `.txt` and `.bak` files) | 8 min |
| 17 | **Family Thumbnail** | `Families` → `Family Reloader` → `Library…` → `Thumbnails` tab | **Disk** (External `.rfa` files on disk; keeps backup) | 8 min |
| 18 | **Revision Remover** | `Sheets` → `col1.stack` → `Sheet Studio` → `Revisions` tab → `Remove Clouds…` | **Model** (Deletes revision clouds and hosted tags) | 7 min |
| 19 | **Merge & Purge Styles** | `Template` → `col2.stack` → `Merge & Purge Styles` | **Model** (Reassigns elements and deletes unused styles) | 8 min |
| 20 | **Model Cleanup** | `Template` → `col2.stack` → `Model Cleanup` | **Model** (Deletes unplaced views, empty sheets, unused items) | 10 min |

---

## 3. Tool Checklists

### Tier 1: Read-Only Tools

---

#### 1. Family Health (inside Family Reloader)
- **Ribbon location:** `Bainona` tab → `Families` panel → `Family Reloader` pushbutton → click `Library…` → switch to `Health` tab.
- **Writes:** **Nothing** to model or disk (audits memory data; optional Excel export writes to user-selected path).
- **Estimated time:** 6 minutes.

**Checklist:**
- [ ] **Launch & Metric Strip:** Open Family Reloader, click `Library…`, switch to `Health` tab. Verify the summary metric strip displays counts for: *All*, *Issues*, *No Instances*, *Unused Types*, *In-Place*, *Many Types*, *Duplicates*, *Invalid Chars*, and *Name = Type*. No Revit transaction is started.
- [ ] **Metric Filter:** Click `No Instances` or `Unused Types`. The family DataGrid immediately filters to display only families matching that check. Clicking `All` restores the full list.
- [ ] **Search & Category Filtering:** Enter a search substring (e.g. `Door` or Arabic text `باب`) and pick a category from the dropdown. The grid filters dynamically and updates the selected count indicator.
- [ ] **Canvas Instance Selection:** Tick one or more families with placed instances and click **Select Instances** (in footer). The window closes, Revit's canvas selection highlights all placed instances of those families via `uidoc.Selection.SetElementIds`, and the window reopens with a confirmation status line.
- [ ] **Excel Audit Export:** Click **Export to Excel…** and save `<model> Family Health <date>.xlsx`. Verify the workbook contains two sheets: `Summary` (metadata and category counts) and `Families` (full family rows with finding descriptions).
- [ ] **Edge Case Checks:** Locate an in-place family (flags `[WARN] In-place family (degrades model performance)`) and a family with >50 types (flags `[WARN] Family has many types`). Verify that zero-instance families flag `[WARN] No instances placed in project (purge candidate)`.

**What to send back if it fails:**
- Screenshot of the pyRevit output window showing error trace.
- Failing step number, family name, and category.

---

#### 2. Smart Filter
- **Ribbon location:** `Bainona` tab → `Select` panel → `Smart Filter` pushbutton.
- **Writes:** **Nothing** during query/filtering/isolation. (Creates a dedicated 3D view on Section Box; creates selection sets on save).
- **Estimated time:** 8 minutes.

**Checklist:**
- [ ] **Launch & Modeless Singleton:** Click `Smart Filter` with nothing selected. Modeless window opens centered in `Whole model` scope. pyRevit output logs script path and version. Re-clicking the ribbon button brings the open window to the front without opening duplicate instances.
- [ ] **Scope & Rules Builder:** Switch scope to `Active view`. Tick `Doors` and `Windows`. Click `+ Add Condition`: select `Comments` `contains` `Fire`. Add numeric condition: `Height` `>` `2000 mm`. Click `Run filter`. Header reports `N of M elements match`.
- [ ] **Selection & Temporary Isolation:** With query results displayed, click **Select** (elements highlight in Revit selection). Click **Isolate**. Filtered elements are temporarily isolated in the active view using Revit's temporary hide/isolate mode. Reset via Revit's sunglasses icon.
- [ ] **3D Section Box:** From a 2D floor plan view, click **Section Box**. A dedicated isometric 3D view named `Smart Filter` is created/reused, fitted tightly to the bounding box of the matching elements plus 1 ft clearance, and activated.
- [ ] **Undo Check:** Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit. Created `Smart Filter` 3D view reverts in a single undo step.
- [ ] **Spatial Containment (Contains Tab):** Switch to `Contains` tab. Container type = `Rooms`. Select a room and target category = `Furniture`. Click `Filter Contained Elements`. Verify only furniture instances physically located within the room boundary are returned.
- [ ] **Edge Case (Unit Validation):** In the rule value box, enter an invalid unit string (e.g. `2000 xyz` or `abc`). Click `Run filter`. The invalid input is flagged with a red border and descriptive status bar error; Revit does not throw an exception.

**What to send back if it fails:**
- Screenshot of the pyRevit output window and rule configuration.
- Failing step number and active view type.

---

#### 3. 3D Ruler
- **Ribbon location:** `Bainona` tab → `Select` panel → `3D Ruler` pushbutton.
- **Writes:** **Nothing** during measurement or clipboard copy. (Writes a single 3D ModelCurve only if clicking "Draw line").
- **Estimated time:** 6 minutes.

**Checklist:**
- [ ] **Launch & Default State:** Open any 3D view. Click `3D Ruler`. Modal window opens in Field Atlas Blue theme. Total distance, dX, dY, dZ, Horizontal, and Slope display `—`. Copy and Draw line buttons are disabled.
- [ ] **3D Measurement (Host Elements):** Click **Measure**. Hover over host elements (walls, floors, beams, columns) in 3D without setting a work plane. Click Point 1, then Point 2. Dialog reopens immediately with true 3D distance, dX, dY, dZ, Horizontal distance, Slope %, and Slope Angle in degrees.
- [ ] **Dynamic Units & Coordinates:** Change Unit dropdown between `mm`, `m`, `ft`, and `ft-in`. All values update instantly. Verify `ft-in` formats to 1/16" precision (e.g. `1'-2 3/8"`). Change Coordinate System between `Internal`, `Project Base Point`, and `Shared Coordinates`; Point 1 and Point 2 coordinate readouts update dynamically.
- [ ] **Cancellation Guard (Esc):** Click **Measure**, click Point 1, then press <kbd>Esc</kbd>. The cancellation is caught silently, and the dialog reopens with previous measurements and history preserved.
- [ ] **Linked Element Measurement:** Switch radio to `Linked`. Click **Measure**. Pick two points on linked RVT geometry. Verify true 3D distance and delta values display accurately without coordinate double-transformation errors.
- [ ] **Draw Model Line & Undo:** Click **Draw line**. Dialog closes, creates a 3D `ModelCurve` between the points in transaction `"3D Ruler: draw line"`, and reopens with the created Element ID. Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit: the line is deleted in a single undo step.
- [ ] **Edge Case (Vertical & Tolerance):** Measure the top and bottom of a vertical column. Horizontal distance displays `0.00`, Slope displays `N/A`, and Angle displays `90.00°`. Pick two identical points and click Draw Line: line creation is skipped cleanly (`Line length is below Revit tolerance`).

**What to send back if it fails:**
- Screenshot of the pyRevit output window and 3D view canvas.
- Failing step number, pick mode (Host vs Linked), and unit selected.

---

#### 4. IDS Select Failing Elements (inside Sheet Studio)
- **Ribbon location:** `Bainona` tab → `Sheets` panel → `col1.stack` → `Sheet Studio` pushbutton → switch to `Export` tab → check `IFC` + `Check against IDS` → run export → click `Failing elements…`.
- **Writes:** **Nothing** during inspection or element selection. (Creates a dedicated 3D view only if clicking "Isolate in new 3D view").
- **Estimated time:** 7 minutes.

**Checklist:**
- [ ] **IDS Preflight Export:** In Sheet Studio -> `Export` tab, enable `IFC` format. Tick `Check against IDS` and browse to a test `.ids` file. Select a 3D view and click **Export**. Export completes, IFC and companion Excel IDS report generate, status displays e.g. `IDS: N passed, M failed`, and the **Failing elements…** button enables.
- [ ] **Dialog Launch & Table Population:** Click **Failing elements…**. Modal dialog (`IdsFailuresUI.xaml`) opens. DataGrid lists failing entities showing Specification, Facet, Expected, Actual, GlobalId, Entity Type, and Revit Element status (`Yes (Id: <id>)` in green bold for found elements, `No (not found)` for unmapped entities).
- [ ] **Specification Filter:** Filter the table using the Specification dropdown. The grid isolates entities belonging to that specification and updates failure counts.
- [ ] **Selection in Revit:** Tick one or more failing elements with status `Yes (Id: <id>)`. Click **Select in Revit**. Dialog and Sheet Studio close with zero model transactions. In Revit, the failing elements are highlighted in active selection (`uidoc.Selection.SetElementIds`). Sheet Studio reopens with selection confirmation.
- [ ] **Isolate in New 3D View:** Click **Failing elements…** again. Tick a failing element and click **Isolate in new 3D view**. Transaction `"Sheet Studio: IDS failures 3D view"` creates an isometric view named `IDS failures <timestamp>`, activates it, and temporarily isolates the failing element. Sheet Studio reopens on the Export tab.
- [ ] **Undo Check:** Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit. Created 3D view is deleted in a single undo step.
- [ ] **Edge Case (Unmapped Entity Reporting):** If an IFC entity cannot be mapped back to a Revit element (e.g. an IFC spatial container or type entity), verify it displays `No (not found)` in muted text and is logged in the pyRevit output window without throwing exceptions.

**What to send back if it fails:**
- Screenshot of the pyRevit output window and `IdsFailuresUI` dialog.
- Failing step number, IDS rule file name, and failing GlobalId.

---

### Tier 2: Model Writer Tools

---

#### 5. Parameter Extractor
- **Ribbon location:** `Bainona` tab → `Parameters` panel → `Parameter Extractor` pushbutton.
- **Writes:** **Model** (Writes extracted spatial properties into element instance parameters) & **Disk** (Saves profile JSON to `%APPDATA%\Bainona\param_extractor\`).
- **Estimated time:** 8 minutes.

**Checklist:**
- [ ] **Launch & Category Filter:** Open Parameter Extractor. Scope defaults to `Whole model`. Left panel lists categories with counts. In search box, type `Column`. Tick `Structural Columns`.
- [ ] **Property Mapping:** In the Extractable Properties tree, expand `Location`. Double-click `Point X` to add a mapping row. Select Coordinate System = `Shared Coordinates`. In Target Parameter dropdown, pick a writable instance parameter (e.g. `Comments`). Format = `mm`, Decimals = `2`.
- [ ] **Second Mapping (Bounding Box):** Expand `Bounding box`. Double-click `Height`. Target Parameter = custom instance parameter or text parameter.
- [ ] **Live Preview Verification:** Inspect the 20-row preview grid. Confirm Element ID, Category, Property, Target Parameter, and live calculated **Extracted Value** display accurately. Inapplicable properties show `<N/A>`.
- [ ] **Batch Execution:** Click **Extract**. Window closes. TransactionGroup `"Parameter Extractor"` executes in 100-element chunks. Elements are re-resolved by UniqueId and values are read back for verification. pyRevit output prints markdown summary table (Written, Unchanged, Skipped). Window reopens with completion status.
- [ ] **Undo Check:** Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit. Verify the single undo entry named `"Parameter Extractor"` restores all elements' previous parameter values across all batches in one step.
- [ ] **Profile Save/Export & Edge Case:** Save current configuration as profile `Site Column Coords`. Click **Export** to save JSON. Verify read-only parameters or elements checked out by other users are skipped gracefully with reasons in the report.

**What to send back if it fails:**
- Screenshot of pyRevit output window with error traceback.
- Failing step number, mapped property, and target parameter name.

---

#### 6. Parameter Link
- **Ribbon location:** `Bainona` tab → `Parameters` panel → `Parameter Link` pushbutton.
- **Writes:** **Model** (Writes evaluated parameter strings/integers into target parameters).
- **Estimated time:** 8 minutes.

**Checklist:**
- [ ] **Launch & Rules List:** Open Parameter Link. Window opens in Field Atlas Blue styling. Output prints version 1.0.0.0 and script path. Left panel lists rules.
- [ ] **Rule Construction:** Click `+ New Rule`. Mode = `Instances`, Scope = `Active view`. Tick `Doors`. In Parts list: click `+ Param` and choose `Level`; click `+ Text` and enter ` - `; click `+ Param` and choose `Mark`. Separator = `_`. Tick `Drop empty parts and their separator`. Target parameter = `Comments`.
- [ ] **Live Preview Inspection:** Review the 20-row preview table. Confirm Current Value, calculated New Value (e.g. `Level 1 - 101`), and Status display (`OK` in green if modified, `Unchanged` if matching).
- [ ] **Type Target Warning (Edge Case):** Select a Type parameter as target (e.g. `Type Comments`). Verify the amber warning banner appears: *"⚠️ Type target: every instance of this type gets the same value."* Switch back to an Instance parameter.
- [ ] **Batch Execution:** Tick the rule in the left list. Click **Run ticked rules**. Window closes. TransactionGroup `"Parameter Link"` executes in 100-element chunks. Target parameters resolve strictly by key (no `LookupParameter`). pyRevit output prints markdown execution table. Window reopens with summary line.
- [ ] **Undo Check:** In Revit, press <kbd>Ctrl</kbd>+<kbd>Z</kbd>. All written parameter values revert in a single undo step named `"Parameter Link"`.
- [ ] **Integer Target Edge Case:** Configure a rule targeting an Integer parameter (e.g. a numeric shared parameter). Feed a text part containing non-digits (e.g. `ABC`). Preview status displays `Problem` in red and disables execution. Feed digits (e.g. `105` or Arabic `١٠٥`); preview status displays `OK`.

**What to send back if it fails:**
- Screenshot of pyRevit output window and rule configuration.
- Failing step number and target parameter name.

---

#### 7. Data Link
- **Ribbon location:** `Bainona` tab → `Parameters` panel → `Data Link` pushbutton.
- **Writes:** **Model** (Writes parameter edits, type swaps, and unplaced rooms) & **Disk** (Exports `.xlsx` workbooks).
- **Estimated time:** 10 minutes.

**Checklist:**
- [ ] **Launch & Modeless Singleton:** Launch Data Link with no selection. Modeless window opens; output logs version and path. Scope = `Whole model`. Elements tab active. Re-clicking ribbon restores focus.
- [ ] **Category & Column Configuration:** Scope = `Active view`. Tick `Doors` and `Walls`. Click **Load rows**. Click **Columns…**, tick `Comments` and `Mark`, arrange order, click OK. Grid reloads with pinned identity columns (Element ID, Category, Family, Type) and custom columns.
- [ ] **Inline Staging & Type Swap:** Double-click a writable `Comments` cell, enter `Staged Test`, press Enter. Staged cell tints with `BrandAccentSoft`. In the `Type` column, select a different valid family type from the dropdown. Footer tracks staged count.
- [ ] **Canvas Navigation (Select / Show / Isolate / Section Box):** Tick 2 rows. Click **Select** (elements highlight in Revit). Click **Show** (zooms to elements). Click **Isolate** (temporary isolate). Click **Section Box** (creates/updates 3D view `Data Link` cropped + 1 ft buffer).
- [ ] **Apply & Undo:** Click **Apply**. TransactionGroup `"Data Link"` commits in 100-element chunks. Status bar confirms commit. In Revit, press <kbd>Ctrl</kbd>+<kbd>Z</kbd>: single undo step rolls back all parameter edits and type swaps.
- [ ] **Excel Round-Trip & Import Preview:** Filter grid to Doors. Click **Export Excel…**; save `.xlsx`. Open workbook in Excel, edit a Comments cell, save and close. In Data Link, click **Import Excel…**. The **Import Preview** dialog opens showing summary banner (Matched, Modified, Conflicting, Problems). Click **Stage changes** -> staged into grid -> click **Apply**.
- [ ] **Rooms & Spaces Tab (Edge Case):** Switch to `Rooms & Spaces` tab. Inspect room list. Test creating a new unplaced room via Excel import: export rooms to Excel, add a row leaving Element ID blank while filling Room Name, Number, and Phase, and import with 3-way preview.

**What to send back if it fails:**
- Screenshot of pyRevit output window and Data Link grid.
- Failing step number, category, and column name.

---

#### 8. Renumber
- **Ribbon location:** `Bainona` tab → `model` panel → `col1.stack` → `Renumber` (third button in stack).
- **Writes:** **Model** (Writes renumbered sequence strings/numbers into target parameters).
- **Estimated time:** 8 minutes.

**Checklist:**
- [ ] **Launch & Scope:** Click `Renumber` on ribbon. Modal window opens with 32x32 Field Atlas Blue icon. Output confirms v1.0.0.0. Scope = `Active view`. Category = `Doors`. Target parameter = `Mark`.
- [ ] **Format Builder:** Set Prefix = `D-`, Start = `101`, Step = `1`, Pad = `3`, Separator = `-`, Token = `{Level}`. Live sample updates to `D-Level 1-101, D-Level 1-102...`. Preview grid `New Value` column updates for all rows.
- [ ] **Ordering Mode — Pick Order:** Select `Pick in order` radio. Click **Pick…**. Window closes with prompt: *"Pick elements in order — Esc to finish"*. Pick 3 doors in canvas, pick one door twice, press <kbd>Esc</kbd>. Window reopens with doors ordered in exact pick sequence; duplicate pick is ignored.
- [ ] **Ordering Mode — Along a Line:** Select `Along a line` radio. Click **Draw line…**. Click 2 points along a corridor in plan view. Elements project onto line segment and sort by distance. Window reopens with re-ordered preview.
- [ ] **Conflict Detection (Edge Case):** Set Step = `0` or construct an overlapping formula. Rows with duplicate planned numbers display Status = `Duplicate` in bold red (`BrandWarning`), and the **Apply** button is disabled until fixed.
- [ ] **Execution & Failures Preprocessor:** Set Step back to `1`. Click **Apply**. TransactionGroup `"Renumber"` commits in 100-element chunks. Native Revit duplicate mark warnings are absorbed silently by the internal `IFailuresPreprocessor`. Output window prints table with old and new values.
- [ ] **Undo Check:** Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit. Single undo step named `"Renumber"` reverts all element marks back to their original values.

**What to send back if it fails:**
- Screenshot of pyRevit output window and Renumber window.
- Failing step number and ordering mode used.

---

#### 9. Workset Rules
- **Ribbon location:** `Bainona` tab → `Coordination` panel → `Workset Rules` pushbutton.
- **Writes:** **Model** (Reassigns element worksets; creates missing user worksets if configured).
- **Estimated time:** 7 minutes.

**Checklist:**
- [ ] **Workshared Model Preflight:** Open a workshared project. Click `Workset Rules`. Modal window opens. (Verify: clicking on a non-workshared model halts immediately with friendly message: *"Workset Rules requires a workshared project"*).
- [ ] **Rule Hierarchy (First Match Wins):** Click `+ Add Rule`. Rule 1: Category = `Doors`, Target Workset = `AR-Doors`. Rule 2: Category = `Doors`, Family Pattern = `*Double*`, Target Workset = `AR-DoubleDoors`.
- [ ] **Create Missing Workset:** In Rule 1, type a new workset name `AR-Doors-New` and tick **Create missing target workset**.
- [ ] **Run Preview:** Click **Preview**. Preview table populates with candidate elements, Current Workset, Target Workset, and Matching Rule. All doors match Rule 1 (confirming *first match wins*). Elements already on target workset are excluded. Apply button enables.
- [ ] **Group & Ownership Protections (Edge Cases):** Place a Model Group with doors. In Preview/Apply, verify elements inside the group are skipped and logged with reason: `Element is in a Model Group (GroupId: ...)`. Verify hosted doors with read-only partition parameters are skipped safely.
- [ ] **Execution:** Click **Apply**. In its own transaction, `Workset.Create` generates `AR-Doors-New`. Then elements reassign in 500-element chunks inside TransactionGroup `"Workset Rules"`. Output window logs full report.
- [ ] **Undo Check:** Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit. Single undo step named `"Workset Rules"` reverts all elements back to their original worksets in one step.

**What to send back if it fails:**
- Screenshot of pyRevit output window and rule configuration.
- Failing step number and target workset name.

---

#### 10. DWG Layers
- **Ribbon location:** `Bainona` tab → `Links` panel → `DWG Layers` pushbutton.
- **Writes:** **Model** (Modifies view-specific DWG layer visibility and graphic overrides) & **Disk** (Saves JSON profiles).
- **Estimated time:** 7 minutes.

**Checklist:**
- [ ] **Launch & Link Inspection:** Open a floor plan view with a linked or imported CAD file. Click `DWG Layers`. Left panel lists CAD files with Kind badge ("Link" vs "Import") and scope ("Model" vs "View"). Right panel lists all subcategory layers with Visible checkbox, Color swatch, and Line Weight.
- [ ] **Layer Search & Visibility Toggles:** In search box, type a layer name (e.g. `WALL` or Arabic text). Select 2 layers, click **Hide all**; click **Isolate ticked** (only ticked layers stay visible, remaining layers hide).
- [ ] **Graphic Overrides (Color & Weight):** Select ticked layers. Click preset color swatch (e.g. Red `#FF0000`) or enter hex code `#FF8000`. Set Line Weight dropdown to `4` (or `By layer`). Grid swatches update immediately.
- [ ] **Target Views & View Template Check (Edge Case):** Click **Apply to views…**. In dialog, views governed by a View Template controlling imported categories are disabled with tooltip: `"Controlled by <Template>"`. Select 2 eligible non-template views. Click OK.
- [ ] **Execution & Read-back:** Click **Apply**. TransactionGroup `"DWG Layers"` commits per-view changes via `view.SetCategoryHidden` and `view.SetCategoryOverrides`. Output report lists View, DWG, Layer, Change, and Status. Window reopens.
- [ ] **Undo Check:** Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit. Single undo step named `"DWG Layers"` reverts all visibility, color, and line weight overrides across all target views.
- [ ] **Profile Save & Apply:** Click **Profiles…** -> `Save Profile` (saves JSON to `%APPDATA%\Bainona\dwg_layers\`). Click `Apply Profile` on another view or DWG to verify stored layer settings restore cleanly.

**What to send back if it fails:**
- Screenshot of pyRevit output window and main DWG Layers window.
- Failing step number, CAD file name, and layer name.

---

#### 11. Align Viewports
- **Ribbon location:** `Bainona` tab → `Sheets` panel → `col1.stack` → `Sheet Layout` ▾ pulldown → `Align Viewports`.
- **Writes:** **Model** (Modifies Viewport placement coordinates on sheets, crop boxes, and title offsets).
- **Estimated time:** 7 minutes.

**Checklist:**
- [ ] **Launch & Reference Selection:** Open a project with at least 2 floor plan sheets (e.g. `A101` Level 1 plan, `A102` Level 2 plan). Click `Align Viewports`. Modal window opens. Under Reference Viewport, select `A101` and its plan viewport.
- [ ] **Target Sheet List & Delta:** Target sheets populate in lower grid. For sheet `A102`, verify Move distance (mm) displays with Status `Ready`.
- [ ] **Eligibility Preflights (Edge Cases):** Include a target sheet hosting a plan with a different scale (e.g. 1:50 vs 1:100) or rotated True North orientation. Verify preview status displays `scale differs` or `rotated differently` and row is unticked by default.
- [ ] **Alignment Execution (None Crop):** Select `A102` as target sheet. Crop Action = `None`. Tick **Also match title position**. Click **Align**. Single transaction `"Align Viewports"` executes. Viewport on `A102` moves to match model coordinates of `A101`. Report confirms `Moved (mm)` and `Result: Aligned`.
- [ ] **Coordinate Precision Verification:** Place a temporary detail line on sheet `A101` at grid intersection A-1. Switch to `A102`: grid intersection A-1 lands at the exact same physical position on the sheet. Reported post-alignment deviation is $< 0.1\text{ mm}$.
- [ ] **Crop Copy Options:** Test aligning a sheet with Crop Action = `Scope box` or `Crop region shape`. Target view receives the reference scope box or rectangular crop extents before moving.
- [ ] **Undo Check:** Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit. Single undo step named `"Align Viewports"` reverts target viewport position, crop box, and title offset in one step.

**What to send back if it fails:**
- Screenshot of pyRevit output window and sheet layout.
- Failing step number, reference sheet, and target sheet numbers.

---

#### 12. Room Views
- **Ribbon location:** `Bainona` tab → `Views` panel → `Column2.stack` → `Room Views` (third button in stack).
- **Writes:** **Model** (Creates plan callouts, 4-way interior elevations, elevation markers, and orthogonal sections).
- **Estimated time:** 8 minutes.

**Checklist:**
- [ ] **Launch & Room Preflight:** Open Room Views on a model containing placed rooms on Level 1. Output prints version 1.0.0.0 and path. Room table populates with placed rooms. (Unplaced/zero-area rooms listed but disabled with tooltip `Room is not placed`).
- [ ] **View Selection:** Select active Phase. Tick 2 placed rooms on Level 1. In View Kinds, enable:
  - **Callouts:** Floor Plan type, crop offset = `150 mm`.
  - **Interior Elevations:** All 4 directions (N, S, E, W), crop offsets = `150 mm`.
  - **Sections:** 2 orthogonal sections, crop offset = `200 mm`.
  - Summary indicates `"14 views for 2 rooms"` (7 views per room).
- [ ] **Host Plans & Naming:** In Host Plans section, verify Level 1 has a parent floor plan assigned. Pattern = `{Room Number} - {Kind} {Direction}`. Check preview table: names generate without collisions.
- [ ] **Duplicate Name Collision Guard (Edge Case):** Type a naming pattern that collides with an existing view in the Project Browser. The conflicting row turns red, a clash warning appears, and the `Create` button disables until resolved.
- [ ] **Execution:** Click **Create**. TransactionGroup `"Room Views"` executes. Output window lists created view IDs and marker IDs. Project Browser contains 2 callouts, 2 markers hosting 8 elevation views, and 4 sections.
- [ ] **Undo Check:** Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit. Single undo step named `"Room Views"` cleanly removes all 14 views and both elevation markers from the project.

**What to send back if it fails:**
- Screenshot of pyRevit output window and Project Browser.
- Failing step number, room number, and level name.

---

#### 13. View Manager Tabs (View Templates, Template Transfer, View Range)
- **Ribbon location:** `Bainona` tab → `Views` panel → `Column2.stack` → `View Manager`.
- **Writes:** **Model** (Modifies view templates, transfers V/G settings, and batch-updates view ranges).
- **Estimated time:** 9 minutes.

**Checklist:**
- [ ] **Launch & Tab Rendering:** Open View Manager. Switch through all four tabs: `Views`, `View Templates`, `Template Transfer`, `View Range`. All tabs render cleanly in theme without exceptions.
- [ ] **View Templates Tab (Duplicate & Edit):** Switch to `View Templates`. Tick an existing floor plan template, click **Duplicate**. Edit template Name, Scale (change to `1:50`), and Detail Level inline. Click **Apply Changes**. Template duplicate commits to Revit.
- [ ] **Template Deletion Guard (Edge Case):** Tick a template currently assigned to views, click **Delete**. An inline warning prompt appears: *"Also remove from N views"*. Attempting to delete without checking this box is blocked. Check box, stage deletion, then click Cancel: no changes committed.
- [ ] **Template Transfer Tab:** Switch to `Template Transfer`. Source Template = `Architectural Plan`. In target list, tick 2 compatible templates. Under Settings, tick `Model Categories` and `View Filters`. Filter Mode = `Merge`. Inspect before-and-after preview. Click **Transfer Settings**. Settings propagate to target templates.
- [ ] **View Range Tab:** Switch to `View Range`. Display = `Plan Views`. Inspect Top, Cut, Bottom, and View Depth offsets in mm. Select 3 views, batch-set Cut Plane to `1200 mm` and Bottom to `0 mm`. Click **Apply Changes**. Range planes update in Revit.
- [ ] **View Range Geometric Sanity (Edge Case):** In a view range row, enter Cut Plane (`1500 mm`) higher than Top Plane (`1200 mm`). The row immediately turns red with an explanatory tooltip and blocks Apply.
- [ ] **Undo Check:** Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit. Modifications from the active tab revert in a single undo step.

**What to send back if it fails:**
- Screenshot of pyRevit output window and View Manager tab.
- Failing step number, active tab, and template/view name.

---

#### 14. Excel Table
- **Ribbon location:** `Bainona` tab → `Sheets` panel → `Excel Table` pushbutton.
- **Writes:** **Model** (Creates/updates native `ViewDrafting` with TextNotes and DetailCurves) & **Disk** (Maintains link registry in `%APPDATA%\Bainona\excel_table\links.json`).
- **Estimated time:** 8 minutes.

**Checklist:**
- [ ] **Launch & File Selection:** Click `Excel Table` on ribbon. Centered modal window opens. Click **Browse…**, pick a valid `.xlsx` workbook. (Test: picking `.xls` displays inline error: *"Please save as .xlsx first"*). Worksheets combo populates; 30-row live preview displays cell data.
- [ ] **Range & Formatting Setup:** Range = `Whole sheet` (or `A1:F20`). Text Note Type = `Arial 2.5mm`. Grid Line Style = `Thin Lines`, Border = `Medium Lines`. Scale = `2.5 mm/char`. Tick `Header row bold`. Destination = `Create new drafting view` named `General Notes Table`.
- [ ] **View Name Collision Guard (Edge Case):** Type the name of an existing drafting view in the model. Verify inline warning: *"A view named '<Name>' already exists in this model"* and Create button disables until unique.
- [ ] **Table Creation:** Click **Create table**. Transaction `"Excel Table: create"` runs. Drafting view is generated at 1:1 scale ($1\text{ paper mm} = 1\text{ model mm}$) with crisp native TextNotes and DetailCurves. Window reopens with status: *"Created table in drafting view 'General Notes Table' (N cells, M lines)"*. Drag drafting view onto a sheet.
- [ ] **Linked Tables & Re-Sync:** In Excel Table, switch to `Linked Tables` tab. Record lists status `Up to date`. Open external Excel workbook, change text in a cell, save and close. Return to tool: status updates to `Source changed`. Click **Update selected (re-sync)**. Drafting view updates in place; viewport placed on sheet remains positioned without disruption.
- [ ] **Undo Check:** Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit. Created drafting view and its contents are rolled back in a single undo step.

**What to send back if it fails:**
- Screenshot of pyRevit output window and drafting view canvas.
- Failing step number, workbook file name, and worksheet name.

---

#### 15. Family Library (inside Family Reloader)
- **Ribbon location:** `Bainona` tab → `Families` panel → `Family Reloader` pushbutton → click `Library…`.
- **Writes:** **Disk** (Export writes `.rfa` files to target folder) & **Model** (Load from Library loads/updates families in active project).
- **Estimated time:** 8 minutes.

**Checklist:**
- [ ] **Launch & Export Tab:** Open Family Reloader, click `Library…`. Modal dialog opens with `Export to Library` and `Load from Library` tabs. In Export tab, project loadable families are grouped by category with instance counts.
- [ ] **Export Selection & Options:** Tick 2 categories (e.g. Doors, Casework). Click **Browse…** and select scratch folder `C:\Temp\Bainona_FamTest\`. Tick `Category subfolders`. Existing-file policy = `Skip`.
- [ ] **Export Execution:** Click **Export Families**. Families export via `doc.EditFamily` + `SaveAs` + `Close(False)`. Active project document is strictly unmodified. Files land under `C:\Temp\Bainona_FamTest\<Category>\<Family>.rfa`. Output panel reports status table.
- [ ] **Naming Edge Case:** Export a family containing Arabic characters (e.g. `باب داخلي`) or special symbols. Filename is preserved cleanly or sanitized safely without crashes.
- [ ] **Load from Library:** Switch to `Load from Library` tab. Browse to scratch folder. Tool scans `.rfa` files recursively (ignoring `.0001.rfa` backup files). Grid lists Family, Category, Size, Modified, and Loaded status.
- [ ] **Load Execution & Undo:** Tick an unplaced family, click **Load Selected**. Family loads in transaction `"Family Reloader: load from library"`. Summary reports `[LOADED] Loaded fresh`. Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit: loaded family is unloaded/undone.

**What to send back if it fails:**
- Screenshot of pyRevit output window and target library folder.
- Failing step number, family name, and category.

---

### Tier 3: Disk Writers & Destructive Purge/Cleanup Tools

---

#### 16. SP File Editor (inside Batch SP Import)
- **Ribbon location:** `Bainona` tab → `Parameters` panel → `Batch SP Import` pushbutton → advance to Step 2: click `Edit SP file…`.
- **Writes:** **Disk** (Modifies shared parameter `.txt` file; creates `.bak-<timestamp>.txt` backup on disk; **no model writes**).
- **Estimated time:** 8 minutes.

**Checklist:**
- [ ] **Launch & Active File Detection:** In Batch SP Import wizard, advance to Step 2 (Parameters). Click **Edit SP file…**. Wizard closes; Shared Parameter File Editor opens. Active SP file path loads with encoding badge (UTF-16 LE BOM / UTF-8) and parameter count.
- [ ] **Group Management:** Click `+ Group`, enter name `Test_Bainona_Group`. Group is assigned the next numeric ID. Click `Rename` to rename it. Try deleting a group containing parameters: blocked with alert *"Move or delete parameters first"*.
- [ ] **Parameter Creation & Duplication:** Click `+ Add Param`. New parameter generates with fresh UUID4 GUID. Edit Name and Description inline. Click `Duplicate`: clones row with incremented name (`copy`) and fresh unique GUID.
- [ ] **Find & Replace:** Click `Find / Replace…`. Enter search text and replacement prefix. Click `Preview` to review candidate renames and validation. Click `Apply Replace`: parameter names update in grid with `BrandAccentSoft` tint.
- [ ] **Validation Guard (Edge Case):** In a parameter name, enter an invalid character (`\ : { } [ ] | ; < > ?`) or create duplicate names in the same group. Row displays red exclamation icon (`!`) with tooltip, and the **Save** button is disabled until corrected.
- [ ] **Atomic Save & Backup Verification:** Click **Save**. Verify the editor creates a timestamped backup file `<filename>.bak-<timestamp>.txt` in the same directory before saving updated file atomically.
- [ ] **Reopen Loop & Native Revit Check:** Click **Close**. Editor closes and Batch SP Import wizard reopens on Step 2 with refreshed parameter list. In Revit native menu, open **Manage → Shared Parameters**: verify the saved `.txt` file opens cleanly without syntax or encoding errors.

**What to send back if it fails:**
- Screenshot of pyRevit output window and SP File Editor dialog.
- Failing step number, SP file path, and parameter name.

---

#### 17. Family Thumbnail (inside Family Reloader)
- **Ribbon location:** `Bainona` tab → `Families` panel → `Family Reloader` pushbutton → click `Library…` → switch to `Thumbnails` tab.
- **Writes:** **Disk** (Opens external `.rfa` files, modifies 3D thumbnail preview settings, saves/overwrites on disk; **no project model writes**).
- **Estimated time:** 8 minutes.

**Checklist:**
- [ ] **Launch & Source Setup:** In Family Library, switch to `Thumbnails` tab. Footer button updates to `Set Thumbnails`. Source folder = `C:\Temp\Bainona_FamTest\`. Families populate in grid with Category and Size.
- [ ] **Execution Mode (Save Copies):** Mode = `Save copies to output folder`. Browse to destination `C:\Temp\Bainona_FamThumbs\`.
- [ ] **Graphic Configuration:** Visual style = `Shaded`, Detail level = `Fine`. Tick **Fit view to the family**. Tick **Hide annotations & ref planes**. Preferred view name = `Thumbnail` (fallback `{3D}`).
- [ ] **Thumbnail Generation:** Tick 2 families, click **Set Thumbnails**. Background worker opens each `.rfa`, configures 3D orientation, hides reference planes/dimensions, saves copies, and cleans up temporary `.0001.rfa` files. Status reports completion.
- [ ] **Destructive Overwrite & Backup (Edge Case):** Switch mode to `Overwrite originals — keeps a backup of each`. Process 1 test family. Tool creates backup in `_thumbnail_backup_<timestamp>/` before overwriting original file. Verify backup exists and byte size matches original.
- [ ] **Explorer Verification:** In Windows Explorer, navigate to output folder and switch view to **Extra Large Icons**. Verify family preview icons appear clean, shaded, centered, and free of green dashed reference planes or dimensions.

**What to send back if it fails:**
- Screenshot of pyRevit output window and Windows Explorer thumbnail view.
- Failing step number, family file name, and output folder path.

---

#### 18. Revision Remover (inside Sheet Studio)
- **Ribbon location:** `Bainona` tab → `Sheets` panel → `col1.stack` → `Sheet Studio` pushbutton → switch to `Revisions` tab → click `Remove Clouds…`.
- **Writes:** **Model** (Permanently deletes revision clouds and hosted tags from views and sheets).
- **Estimated time:** 7 minutes.

**Checklist:**
- [ ] **Setup & Cloud Detection:** In test model, draw a revision cloud for Rev 1 on a sheet and on a placed view, and tag them. Open Sheet Studio, switch to `Revisions` tab. In the matrix, sheets with clouds display the locked `●` symbol. Click **Remove Clouds…** on toolbar.
- [ ] **Filter Scope:** Modal dialog (`RemoveCloudsUI.xaml`) opens. Select target Revision. Where = `All`. Tick **Also delete revision tags attached to these clouds**. Live counter displays e.g. `"2 clouds (2 tags) will be deleted"`.
- [ ] **Dynamic Counter (Edge Case):** Uncheck the revision sequence. Counter drops to `"0 clouds (0 tags)"` and `Delete Clouds` button disables. Re-check the revision sequence to re-enable.
- [ ] **Two-Click Safe Confirmation:** Click **Delete Clouds** once. The button changes style to `BrandDangerButton` and label changes to **Delete 2 clouds** with inline confirmation (no disruptive modal popups). (Clicking Cancel or changing a checkbox immediately disarms the button back to secondary).
- [ ] **Execution:** Click the red **Delete 2 clouds** button. Dialog closes, transaction `"Sheet Studio: remove revision clouds"` executes. Clouds and tags are deleted; revision definitions are preserved.
- [ ] **Matrix Reopening & Unlock:** Sheet Studio reopens on the Revisions tab. In the matrix, the `●` cloud icons are removed, unlocking the revision cells so they can now be unassigned if desired.
- [ ] **Undo Check:** Press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit. Single undo step restores all deleted revision clouds and tags; matrix cells show `●` again.

**What to send back if it fails:**
- Screenshot of pyRevit output window and Revisions matrix.
- Failing step number, revision sequence, and sheet number.

---

#### 19. Merge & Purge Styles
- **Ribbon location:** `Bainona` tab → `Template` panel → `col2.stack` → `Merge & Purge Styles` pushbutton.
- **Writes:** **Model** (Reassigns model elements to replacement styles and permanently deletes zero-use styles/patterns).
- **Estimated time:** 8 minutes.

**Checklist:**
- [ ] **Launch & Style Kind:** Open Merge & Purge Styles. Top selector = `Text Note Types`. Grid displays text types, user counts, and duplicate group clusters. Built-in types are protected from deletion.
- [ ] **Merge Configuration:** On an obsolete text type (e.g. `Arial 2.5mm_1`), open the `Replace with` dropdown and select master style `Arial 2.5mm`. Staged plan in lower panel updates: `"1 source style to replace, N elements to reassign"`.
- [ ] **Purge Configuration:** Toggle filter to `Unused only`. Tick the `Purge` checkbox on a custom unused text type (user count = 0).
- [ ] **Merge Rules Enforcement (Edge Case):** Switch Style Kind to `Dimension Types`. Verify Linear dimension types can only merge into Linear types (Angular dimension types are excluded from replacement dropdown). Verify self-merges (`A -> A`) or cyclic merges (`A -> B, B -> A`) are blocked.
- [ ] **Two-Click Safe Confirmation:** Click **Apply Actions** once. The button switches to `BrandDangerButton` and asks for confirmation. Click a second time to execute.
- [ ] **Execution & Zero-Use Verification:** TransactionGroup `"Merge & Purge Styles"` reassigns elements, regenerates document, verifies source has exactly 0 remaining users, and deletes source style. Output window reports IDs, moved count, and `Merged`/`Deleted` status. Placed TextNotes now use `Arial 2.5mm`.
- [ ] **Undo Check:** Close window, press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit. Single undo entry restores deleted styles and reverts all element reassignments back to their original types.

**What to send back if it fails:**
- Screenshot of pyRevit output window and Merge & Purge window.
- Failing step number, style kind, and source/target style names.

---

#### 20. Model Cleanup
- **Ribbon location:** `Bainona` tab → `Template` panel → `col2.stack` → `Model Cleanup` pushbutton.
- **Writes:** **Model** (Permanently deletes selected unused templates, filters, unplaced views, empty sheets, CAD imports, and spatial elements).
- **Estimated time:** 10 minutes.

**Checklist:**
- [ ] **Launch & Default Unticked State:** Open Model Cleanup. Left panel lists 8 cleanup groups. **Every single item and group checkbox starts completely unticked**. Delete button is disabled. No model transaction is started.
- [ ] **Audit Inventory Export:** Click **Export Excel…** (or **Export CSV…**). Save `<model> Model Cleanup Audit <date>.xlsx`. Verify workbook details all candidate elements across all 8 groups, usage counts, and protection reasons without touching Revit database.
- [ ] **Protected Elements Verification:** Inspect groups:
  - *View Templates:* Assigned templates and default view type templates are locked with usage counts; only unassigned templates selectable.
  - *CAD Imports:* Linked CAD files locked; only imported DWG instances selectable.
  - *Views Not on Sheets:* Placed views, active views, and templates excluded; only unplaced candidate views selectable.
  - *Empty Sheets:* Populated sheets excluded; bare sheets selectable.
  - *Spatial Elements:* Positive-area rooms excluded; unplaced/zero-area rooms selectable.
- [ ] **Zero-Cascade Rollback Guard (Edge Case):** Tick an unplaced drafting view that contains detail lines or text annotations. When deletion is attempted, Model Cleanup detects unauthorized dependent elements (`would also delete N elements`), rolls back that item immediately, and reports skip reason. The view remains intact.
- [ ] **DELETE Typing Confirmation Gate:** Tick 1 unused view template and 1 unplaced zero-area room. `Delete selected` button remains disabled. In the confirmation text box, type lowercase `delete`: button remains disabled. Type exact uppercase `DELETE`: button enables.
- [ ] **Execution:** Click **Delete selected**. TransactionGroup `"Model Cleanup"` executes item-by-item deletions with exact-ID verification. Window reopens with a refreshed model scan and completion summary.
- [ ] **Undo Check:** Close window, press <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit. Single undo step named `"Model Cleanup"` completely restores all deleted elements, templates, and views with their original IDs and properties.

**What to send back if it fails:**
- Screenshot of pyRevit output window and Model Cleanup dialog.
- Failing step number, group name, and element ID.

---

## 4. Live Test Results Table

Fill in this table during testing on Monday, 2026-11-23.

| Tool | Pass / Fail / Not Run | Notes |
|:---|:---:|:---|
| **Family Health** | | |
| **Smart Filter** | | |
| **3D Ruler** | | |
| **IDS Select Failing Elements** | | |
| **Parameter Extractor** | | |
| **Parameter Link** | | |
| **Data Link** | | |
| **Renumber** | | |
| **Workset Rules** | | |
| **DWG Layers** | | |
| **Align Viewports** | | |
| **Room Views** | | |
| **View Manager Tabs** | | |
| **Excel Table** | | |
| **Family Library** | | |
| **SP File Editor** | | |
| **Family Thumbnail** | | |
| **Revision Remover** | | |
| **Merge & Purge Styles** | | |
| **Model Cleanup** | | |
