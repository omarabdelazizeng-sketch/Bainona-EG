<!-- Antigravity read-only UX review, 2026-11-15. Source of the UX amendments in sheet-studio-plan.md. -->
# Sheet Studio — Senior UX Review

**Reviewer:** Senior BIM UX / Revit Add-in Architect  
**Scope:** `docs/plans/sheet-studio-plan.md`, `SheetStudioUI.xaml`, `NewSheetsUI.xaml`, and render mockups (`renders/*.png`).

---

## 1. TOP 15 Concrete UX Changes (Ranked by Impact for First-Time Users)

| # | What | Where | Why | Effort |
|---|------|-------|-----|:------:|
| **1** | **Decouple "Apply" from "Export" in Footer**<br>Contextualize the footer buttons per tab. On the `Export` tab, replace `[Clear Edits] [Apply] [Close]` with `[Close]` and promote `[Export N Files]` to the primary bottom-right action. If staged edits exist, show an inline amber bar: *"Unsaved sheet edits exist. [Save to Project] or [Discard]"* rather than hard-blocking export with an ambiguous error. | Main Footer / Export Tab | First-time users see `Export 24 sheets` stacked directly above `Apply` and `Clear Edits`. They do not know which button triggers the export, and Contract 4 silently blocks Export while edits are staged. | **M** |
| **2** | **Add Live Export Progress Overlay with Cancel & Time Estimates**<br>Replace the export button during runs with an interactive progress panel: overall progress bar, file counter (*"Exporting 4 of 24: A-102.pdf"*), elapsed/estimated remaining time, and a responsive `[Cancel after current sheet]` button. | Export Tab | Exporting an A0 PDF can take up to 90 seconds (median 4 s). Without visible progress and time estimates, users assume Revit has hung, click repeatedly, or kill `revit.exe` in Task Manager. | **M** |
| **3** | **Unify "Rename…", "Build Number…", and "Build Name…" into One Dialog**<br>Replace the three separate string-tool buttons with a single `Modify Names…` button containing two tabs: *Find & Replace / Prefix & Suffix* and *Token Builder*. | Sheets & Placeholders Toolbars | Three adjacent modal buttons with near-identical names create instant decision paralysis for new users trying to do simple batch renaming. | **M** |
| **4** | **Shift+Click Multi-Row Checkbox Ticking & Select All/None**<br>Support standard Windows range selection: click row 5, hold `Shift`, click row 25 to check 20 checkboxes. Add `Select: [All] [None] [Invert]` links in the grid header. | All Grids (Sheets, Placeholders, Export, Matrix) | Currently, selecting 20 sheets requires 20 individual mouse clicks on 16×16 px checkboxes. This makes bulk management feel immediately tedious. | **S** |
| **5** | **Disambiguate Highlighted Row vs. Ticked Checkbox**<br>Clarify interaction scope: make toolbar actions operate on *ticked* rows if any are checked; if none are checked, operate on the single *highlighted* row. Show active count dynamically: `Delete (3 sheets)` or `Rename (Selected)`. | Sheets & Placeholders Tabs | In WPF DataGrids, users constantly confuse blue row selection with the checkbox column. They highlight a row, hit Delete, and delete a different checked sheet. | **S** |
| **6** | **Global "Reset Filters" Button in Sidebar**<br>Add a visible indicator at the top of the left filter pane: `Filters Active (2) · [Reset All]`. | Sheets Tab (Left Sidebar) | After checking a View/Sheet Set and a Sheet Group, users forget what they checked, see "12 of 128 sheets", and cannot find their missing sheets without scrolling through four accordion groups. | **S** |
| **7** | **Mirror the Filter Sidebar into the Export Tab**<br>Bring the View/Sheet Sets and Sheet Group filter tree into the Export tab (or share the sidebar layout). | Export Tab | To export a specific sheet set (e.g. "Tender Package A"), users currently have to filter in the Sheets tab, tick them, switch to the Export tab, and hope the selection carried over. | **M** |
| **8** | **Make "One Sheet per View" Default in "New Sheets"**<br>On the *From Views* tab, default to a 1:1 view-to-sheet generator. Move the 3-card drag-and-drop panel to an "Advanced Multi-View Layout" toggle. | New Sheets Dialog (`From Views`) | 95% of new sheet creation from views is 1 view per sheet (e.g. 15 floor plans $\rightarrow$ 15 sheets). Forcing users to drag views onto tiny cards one-by-one is unscalable. | **M** |
| **9** | **Split "Excel ▾" into Explicit "Export to Excel" and "Import from Excel"**<br>Replace the vague dropdown button with two distinct icon buttons: `Export Excel` and `Import Excel`. | Sheets Tab Toolbar | A single `Excel ▾` button hides whether clicking it will overwrite Revit data or dump a file. Users hesitate to click ambiguous dropdowns. | **S** |
| **10** | **Clickable Error Badges in Export Queue with Immediate Fix Action**<br>Instead of a detached error banner at the bottom (`1 failed · E-101`), highlight the failed row in soft red with an inline `[In Use - Retry]` or `[Fix Name]` chip that focuses the offending file directly. | Export Queue Grid | When exporting 50 sheets, finding the one file that failed and understanding how to fix it requires manual scanning through the entire grid. | **S** |
| **11** | **Multi-Cell Fill Down (`Ctrl+D`) in DataGrids**<br>Allow selecting a range of cells in columns like *Drawn By*, *Checked By*, or *Sheet Group* and pressing `Ctrl+D` (or right-click `Fill Down`) to copy the top value. | Sheets & Placeholders Grids | pyRevit tools must match Excel's speed. Manually typing or picking "OA" 30 times in a row makes users revert to DiRoots SheetGen or raw CSV export. | **M** |
| **12** | **Arabic & Bilingual BiDi Text Handling in Grids and Filenames**<br>Explicitly set `TextAlignment="Left"` and enforce LTR wrapping for mixed-language strings (e.g. `مخطط الدور الأرضي - Ground Floor Plan`). Prevent character clipping on Arabic glyphs. | All DataGrids & Token Previews | Middle Eastern projects (Bainona's core market) mix Arabic and English. WPF's default `CharacterEllipsis` frequently garbles reversed punctuation and clips Arabic diacritics. | **M** |
| **13** | **Interactive Token Chip Removal and Live Reorder**<br>Add an `×` delete icon to token chips in the File Naming builder and allow dragging them to reorder. | Export Tab (File Naming) | In the mockup, chips like `[{Project Number}]` appear as static badges. Users cannot tell how to delete, reorder, or edit custom text between tokens. | **S** |
| **14** | **Informative Empty States on Search / Filter Zero-Hits**<br>When search or filters return 0 sheets, display a clean centered message: *"No sheets match your filter. [Clear Search]"* instead of an empty white table. | All Tabs & Lists | A blank DataGrid makes the add-in look frozen or broken, especially on large models taking 2–3 seconds to query parameters. | **S** |
| **15** | **Keyboard-First Navigation (`Space` Toggle, `F2` Edit, `Enter` Commit)**<br>Support standard keyboard patterns: `Space` toggles checkbox on focused row, `F2` enters in-place cell editing, `Esc` cancels, `Ctrl+F` jumps to search. | Global Window | BIM coordinators managing hundreds of sheets work faster with keyboard shortcuts than clicking small targets. | **S** |

---

## 2. Confusing Elements in the Mockups

### A. The "Apply" vs. "Export" Dual Action (Export Tab)
* **The Issue:** The Export tab features a large primary blue button `[Export 24 sheets]` on the right panel, and directly beneath it in the bottom window footer sits another primary blue button: `[Apply]`.
* **User Confusion:** Users do not know whether "Apply" is required before "Export", or if "Apply" saves the export settings, or if "Export" also commits sheet edits. Furthermore, per Contract 4, having staged edits on the Sheets tab silently disables or aborts Export, leaving users trapped.

### B. Conflicting Selection Counts in Status Bar vs. Queue Header
* **The Issue:** In `sheet-studio-export-light.png`, the section header states: `EXPORT QUEUE (24 ticked · PDF + DWG)`, while the bottom status bar simultaneously reads: `3 staged edits · 2 sheets ticked`.
* **User Confusion:** The status bar reflects the selection state from the *Sheets* tab, while the queue reflects the *Export* tab selection. Displaying two different "ticked" counts on the same screen destroys trust in what is about to be processed.

### C. The Triple Renaming Cluster (`Rename…`, `Build Number…`, `Build Name…`)
* **The Issue:** Three buttons sit side by side on the Sheets toolbar with identical secondary styling.
* **User Confusion:** Does `Rename…` change numbers or names? Can `Build Name…` do find-and-replace? Why are numbering and naming treated as two separate tools when Revit sheets are identified by Number + Name pairs?

### D. Redundant Revision Assignment Controls
* **The Issue:** In the Revisions tab (`sheet-studio-revisions-light.png`), the matrix displays checkboxes for each revision (`Rev C01`, `Rev C02`, `Rev P03`). Yet above the table sits a redundant toolbar: `Tick selected for: [C02 ▾] [Add] [Remove]`.
* **User Confusion:** Users are unsure whether they should click the checkboxes directly in the table or select rows and click `Add`. Having both mechanisms on one screen without clear hierarchy causes hesitation.

### E. Missing Multi-Format Visibility in the Export Queue
* **The Issue:** The right pane allows ticking `[x] PDF` and `[x] DWG`. However, the Export Queue grid only has one `File Name` column displaying `.pdf` (e.g. `P2401-A-101-Ground Floor Plan_C02.pdf`).
* **User Confusion:** Users cannot see what the DWG file will be named, whether xref companions will be generated, or whether both formats will export. The UI claims to export PDF + DWG, but the preview only confirms PDF.

---

## 3. "First 60 Seconds" Walkthrough & Friction Audit

### Scenario A: Rename 20 Sheets (Add "TENDER-" prefix or change "Level" to "Floor")
1. User clicks **Sheet Studio** button on the Revit ribbon $\rightarrow$ Main window opens (*1 click*).
2. User filters by discipline by clicking `A - Architecture` in the left sidebar (*1 click*).
3. Grid filters to 54 sheets. User needs to select 20 floor plans:
   * *Friction:* No Shift+Click range selection. User must individually click 20 small checkboxes (*20 clicks*).
4. User scans the toolbar to rename: sees `Rename…`, `Build Number…`, `Build Name…`.
   * *Friction:* Decision paralysis. User guesses and clicks `Build Name…` (*1 click*).
5. Modal dialog opens. User configures prefix/replacement and clicks OK (*2 clicks*).
6. Rows in the grid turn gold-tinted ("Staged edits").
7. User clicks `Apply` at bottom right (*1 click*).
8. Modal reopen cycle triggers: window vanishes, Revit updates document, window reopens.
* **Total Clicks:** **26 clicks.**
* **Major Friction:** Lack of Shift+Click range ticking; ambiguity between the 3 renaming buttons; window disappearance during the modal reopen cycle.

### Scenario B: Create 10 Sheets from a Template
1. User opens Sheet Studio and clicks `New Sheets…` (*1 click*).
2. Dialog opens on *From Template Sheet*. User selects `A-101 - Ground Floor Plan` from the template list (*1 click*).
3. User selects the `Count` box, replaces "5" with "10" (*2 clicks + typing*).
4. User reviews Numbering: Prefix `A-`, Start `201`, Step `1`, Padding `3`.
5. User reviews Name Pattern: `Level {#} Plan`.
   * *Friction:* Real architectural levels are not sequential integers (e.g. Basement, Ground, Mezzanine, Roof). The `{ # }` counter produces `Level 1` through `Level 10`. The user cannot customize individual names in this dialog.
6. Preview shows 10 generated sheets with generic names.
7. User clicks `Create 10 Sheets` (*1 click*).
8. Dialog closes, sheets are generated in Revit, main window updates.
* **Total Clicks:** **5 clicks.**
* **Major Friction:** Inability to map real Revit Levels or edit names in the preview table before creation, forcing a secondary batch-rename operation immediately afterward.

### Scenario C: Export a PDF Set with Good Names
1. User clicks the `Export` tab (*1 click*).
2. User needs to select the "Tender Package A" set (24 sheets):
   * *Friction:* The left filter sidebar with View/Sheet Sets is absent on the Export tab.
   * User must click back to the `Sheets` tab (*1 click*), check `Tender Package A` (*1 click*), check the header checkbox to tick all (*1 click*), and click back to the `Export` tab (*1 click*).
3. In the right panel, user checks File Naming:
   * Current formula: `{Project Number} - {Sheet Number} - {Sheet Name}_{Current Revision}`.
   * User wants to remove `{Project Number}`:
     * *Friction:* Token chips have no `×` delete icon. Clicking or right-clicking is ambiguous.
4. User selects destination folder (*2 clicks*).
5. User clicks `Export 24 sheets` (*1 click*).
   * *Friction:* If any cells were edited on the Sheets tab, export is blocked: *"Apply or clear edits first"*. User must cancel, click Apply, wait for reopen, and restart export.
   * If export proceeds: window freezes on Sheet 1 (A0 cover taking 60–90 seconds). No progress bar, no time estimate, no cancel button.
* **Total Clicks:** **9–12 clicks.**
* **Major Friction:** Missing filter sidebar on Export tab; no intuitive way to delete token chips; frozen window during slow exports.

---

## 4. Speed Perception: Engineering the "Instant" Feel

Revit API operations are inherently single-threaded and often slow. The user's *perception* of speed depends on UI responsiveness and transparent progress.

```
Instant (<50ms)           Debounced (150ms)         Lazy / On-Demand         Background / Paged
├── Tab Switching         ├── Text Search Filter    ├── View Thumbnails       ├── AutoCAD Probing
├── Spacebar Tick         └── Token Preview         ├── Revision Matrix Data ├── PDF Paper Resolving
└── Cell Edit Commit                                └── Full Sheet Parameters └── Issue Register Sync
```

### A. What Must Feel Instant (< 50 ms)
1. **Tab Switching:** Pre-instantiate all 4 tabs in WPF visual memory. Switching between `Sheets`, `Placeholders`, `Revisions`, and `Export` must be instantaneous with zero layout re-measuring.
2. **Search and Filtering:** Execute filtering entirely in memory against an observable collection (`ICollectionView.Filter`). Never query the Revit database during keystrokes. Debounce text input by 150 ms.
3. **Checkbox Toggling & Cell Navigation:** Spacebar toggling and Enter/Tab cell navigation must respond immediately without redrawing unaffected rows.
4. **Token Name Previews:** Updating prefix, suffix, or token formulas must recalculate the sample preview string in real time on the UI thread.

### B. What to Load Lazily (On-Demand)
1. **Views List in "New Sheets":** Do not collect thousands of project views when opening Sheet Studio. Query and sort `FilteredElementCollector(doc).OfClass(View)` only when the user clicks the *From Views* tab.
2. **Title Block Dimensions & Paper Sizes:** Calculating sheet extents and matching title block types to standard papers (A0, A1, A3) is expensive. Calculate these only when the user navigates to the *Export* tab.
3. **AutoCAD & IfcOpenShell Environment Checks:** Probe registry keys (`HKLM\SOFTWARE\Autodesk\AutoCAD`) and external Python runtimes asynchronously on a background thread on startup. Never let disk/registry probes delay the window launch.

### C. Where and How to Show Progress (The 90-Second A0 Reality)
1. **In-Place Export Dashboard:**
   * Never freeze the WPF window. pyRevit runs on the main thread; between individual sheet exports, call `Dispatcher.Invoke(DispatcherPriority.Background, ...)` to allow the UI to repaint and process user clicks.
   * Display a clean progress HUD in place of the Export button:
     * **Step Counter:** *"Exporting sheet 4 of 24 (A-102 - First Floor Plan)"*
     * **Dual Progress:** Overall batch percentage bar + current file pulse indicator.
     * **Time Estimate:** Display rolling estimated time remaining (e.g. *"\~1 min 45 sec remaining"*).
     * **Responsive Abort:** `[Cancel After Current Sheet]`. Sets a cancellation token; Revit finishes writing the current PDF cleanly, writes the manifest for sheets completed so far, and exits without leaving corrupted files.
2. **Modal Reopen Perception:**
   * When `Apply` closes and reopens the window, eliminate visual flicker:
     * Record exact screen position (`Left`, `Top`, `Width`, `Height`), active tab index, scroll offset (`FirstVisibleIndex`), and selected row ID.
     * Launch the reloaded window in the exact same coordinates and restore the scroll anchor before rendering to make the reload feel like an in-place refresh.

---

## 5. Competitor Advantages Worth Adding (Max 5)

| Competitor Feature | Competitor Source | Why It Matters for Sheet Studio | Recommended Implementation |
|---|---|---|---|
| **1. In-Grid Drag-to-Fill & Range Copy** | *DiRoots SheetGen* | Users editing 50 sheets need to copy metadata (Drawn By, Checked By, Sheet Group) down multiple rows instantly without round-tripping to Excel. | Enable standard Excel-like drag-fill handle or multi-cell selection + `Ctrl+D` in `UI_sheets_grid`. |
| **2. Persistent Discipline / Set Filter Tree across ALL Tabs** | *DiRoots ProSheets / Xrev Transmit* | The left-hand View/Sheet Set and Group tree is standard across all tabs. Forcing users to leave the Export tab to adjust sheet selection breaks flow. | Make the left-hand filter sidebar persistent across both the `Sheets` and `Export` tabs. |
| **3. Per-Row Format Toggle & Expandable Companion Tree** | *Silfer Tools Smart Exporter* | The agreed plan requires multi-format jobs (PDF, DWG, IFC). Silfer lets users toggle formats per sheet (e.g. A0s get DWG + PDF, A3s get PDF only) and expand DWGs to see xrefs. | In the Export Queue, add interactive format chips (`[PDF]` `[DWG]`) per row and an expander arrow showing DWG xref companions. |
| **4. Level-Aware Bulk Sheet Generator** | *Ideate SheetManager / Glyph* | When creating floor plans from templates, users need sheets mapped to actual Revit Levels (Basement, Ground, Level 1), not arbitrary numbers (`Level 1..N`). | In *New Sheets $\rightarrow$ From Template Sheet*, add a multi-select "Select Levels" list that auto-populates sheet numbers and names directly from model levels. |
| **5. Pre-Flight File Collision Shield with Auto-Versioning** | *Silfer Tools / Xrev Transmit* | If an exported PDF is currently locked open in Adobe Acrobat or Bluebeam, Revit's export crashes the batch halfway through. | Before starting export, test write-access on all target paths. Flag locked files in the UI with one-click resolution: `[Overwrite]` `[Skip]` or `[Auto-Suffix _v1]`. |
