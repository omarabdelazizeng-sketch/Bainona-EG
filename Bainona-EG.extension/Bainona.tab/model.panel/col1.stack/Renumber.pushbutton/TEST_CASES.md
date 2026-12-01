# TEST_CASES — Renumber

Version 1.0.0.0 — pending test, 21.11.2026.

These tests establish acceptance in Autodesk Revit (2022–2026, test target Revit 2025).
The tool operates via a modal WPF window that executes Revit actions after closing and reopens
via the reopen loop, preserving state between steps.

| ID | Category | Revit Test Steps | Expected Result |
|---|---|---|---|
| RN01 | Ribbon & Launch | Launch Revit; find `Bainona` tab &rarr; `model` panel &rarr; `col1` stack &rarr; `Renumber` (third and last button in stack). Check tooltip and icon. | Button appears with 32x32 Field Atlas Blue icon. Tooltip displays Version = 1.0.0.0, How-To steps, and Last Updates. |
| RN02 | Theme & Window | Open Renumber in Light and Dark themes. Inspect logo, headings, borders, inputs, buttons, and grid. | Header displays `UI_brand_logo`, divider, and `OAWindowTitle`. All colors resolve from `{DynamicResource}` tokens. Window drags via header and closes via `✕` or Close button. |
| RN03 | Scope Selection | Switch between `Whole model`, `Active view`, and `Current selection`. Pre-select 5 doors before launching and verify `Current selection`. | Scopes recalculate element counts dynamically. Selecting an empty selection shows 0 elements and disables Apply. |
| RN04 | Category Filter & Tree | Type in category search box (e.g. "door"). Toggle checkboxes on Doors and Windows. | Search filters the list in real time. Ticking categories recalculates candidate elements and populates the target parameter combo. Unticking clears the preview grid with empty hint. |
| RN05 | Target Parameter | Select an Instance parameter (e.g. `Mark`). Then select a Type parameter (e.g. `Type Mark`). | Combo lists only writable String and Integer parameters. Selecting a Type parameter displays the warning label: *"⚠️ Numbers every instance of a type the same"*. Selecting an Instance parameter collapses the warning. |
| RN06 | Number Formatting | Set Prefix=`D-`, Start=`1`, Step=`1`, Pad=`3`, Separator=`-`, Token Pattern=`{Level}`. | Live sample updates immediately to `D-L06-001, D-L06-002, …`. Preview grid `New Value` column updates for all rows. |
| RN07 | Negative Step | Set Start=`50`, Step=`-5`, Pad=`2`. Try setting Step=`0` or Start=`-1`. | Numbers count down (`50, 45, 40...`). Invalid inputs report validation errors in status bar and disable Apply. |
| RN08 | Group Restart | Set Group by = `Level` on a model with doors on multiple levels (L01, L02). | Counter resets to `Start` (e.g. `001`) whenever the Level value changes from L01 to L02. |
| RN09 | Pick Ordering | Choose `Pick in order` radio and click `Pick…`. Pick 4 doors in plan view in arbitrary order; pick one door twice; press Esc. | Window closes with status bar prompt *"Pick elements in order — Esc to finish"*. Window reopens with elements reordered exactly in pick order; the duplicate pick is ignored. |
| RN10 | Along a Line | Choose `Along a line` radio and click `Draw line…`. Click point A and point B along a corridor. | Window closes to allow 2 point clicks in active plan view. Elements are projected onto segment A&rarr;B and ordered by distance from A. Elements outside the tolerance band are excluded. Window reopens with ordered preview. |
| RN11 | Along a Path | Choose `Along a path` radio and click `Draw path…`. Click 3 or more points around an L-shaped corridor; press Esc. | Window closes to collect path vertices. Elements are ordered along the polyline segments by cumulative distance. Window reopens with preview in path sequence. |
| RN12 | Automatic Sort | Choose `Automatic sort`. Select Sort 1=`Level`, Sort 2=`Type`, Sort 3=`Element ID`. | Rows are naturally sorted by up to 3 columns. Natural sorting correctly handles numeric chunks ("Level 2" before "Level 10"). Blanks stay last. |
| RN13 | Conflict Detection | Intentionally produce duplicate new values (e.g. step=0 or overlapping formula), or match an existing element not in renumber set. | Conflicted rows display Status=`Duplicate` in bold red (`BrandWarning`). Apply button is disabled, and the status bar reports the count of duplicates. |
| RN14 | Read-Only & Checkout | Include a read-only element or an element owned by another user in a workshared model. | Row displays Status=`Read-only` or `Owned by other user`. Apply is disabled while any problematic row is ticked. Unticking the problematic row clears the error and re-enables Apply. |
| RN15 | Clear Values | Tick 3 elements, click `Clear values`. Verify inline confirmation banner appears. Click `Cancel`, then click `Clear values` &rarr; `Confirm Clear`. | Inline banner asks *"Are you sure you want to clear values on 3 elements?"*. Cancel stays in window. Confirm Clear executes in Revit, writes `""` (or `0` for integer), and displays the pyRevit report table with status `Cleared`. |
| RN16 | Apply Batch Execution | Tick 150 elements and click `Apply`. | Window closes. A single `TransactionGroup` ("Renumber") commits in batches of 100 elements. Elements are re-resolved by UniqueId. Values are set and read back. A formatted pyRevit output table reports each element ID, category, old value, new value, and status `Renumbered`. |
| RN17 | Unsupported Active View | Switch active view to a Sheet or Schedule and click `Pick…` or `Draw line…`. | Tool detects schedule/sheet view, displays a TaskDialog explaining that picking requires a model view, and does not enter a broken pick mode. |
| RN18 | Settings Persistence | Set custom prefix, pad, and sort options; close the window; restart Revit or reload pyRevit and reopen Renumber. | All settings are restored from `%APPDATA%\Bainona\renumber.json`. |

---

## Revit API Inventory — script.py

Every Revit API member invoked by `script.py`:

### Classes and Interfaces
- `Autodesk.Revit.DB.Document`
- `Autodesk.Revit.DB.Element`
- `Autodesk.Revit.DB.ElementId`
- `Autodesk.Revit.DB.FilteredElementCollector`
- `Autodesk.Revit.DB.TransactionGroup`
- `Autodesk.Revit.DB.Transaction`
- `Autodesk.Revit.DB.IFailuresPreprocessor`
- `Autodesk.Revit.DB.WorksharingUtils`
- `Autodesk.Revit.DB.Location`
- `Autodesk.Revit.DB.LocationPoint`
- `Autodesk.Revit.DB.LocationCurve`
- `Autodesk.Revit.DB.BoundingBoxXYZ`
- `Autodesk.Revit.DB.XYZ`
- `Autodesk.Revit.UI.Selection.ISelectionFilter`
- `Autodesk.Revit.UI.Selection.ObjectType`
- `Autodesk.Revit.UI.TaskDialog`
- `Autodesk.Revit.Exceptions.OperationCanceledException`

### Enumerations
- `Autodesk.Revit.DB.BuiltInParameter`
- `Autodesk.Revit.DB.CheckoutStatus` (`OwnedByOtherUser`)
- `Autodesk.Revit.DB.FailureSeverity` (`Error`)
- `Autodesk.Revit.DB.FailureProcessingResult` (`ProceedWithRollBack`, `Continue`)
- `Autodesk.Revit.DB.ViewType` (`Schedule`, `DrawingSheet`, `Report`, `SystemBrowser`)
- `Autodesk.Revit.UI.Selection.ObjectType` (`Element`)

### Methods and Properties
- `doc.GetElement(ElementId / UniqueId)`
- `elem.UniqueId`
- `elem.Id`
- `elem.Category`
- `elem.GetTypeId()`
- `elem.Location`
- `elem.get_BoundingBox(View)`
- `elem.get_Parameter(BuiltInParameter / Guid / Definition)`
- `elem.LookupParameter(String)`
- `curve.Evaluate(Double, Boolean)`
- `param.AsString()` / `param.AsInteger()`
- `param.Set(String)` / `param.Set(Int32)`
- `param.IsReadOnly`
- `uidoc.Selection.PickObject(ObjectType, ISelectionFilter, String)`
- `uidoc.Selection.PickPoint(String)`
- `uidoc.ActiveView`
- `tx.Start()` / `tx.Commit()` / `tx.GetFailureHandlingOptions()` / `tx.SetFailureHandlingOptions()`
- `tg.Start()` / `tg.Assimilate()` / `tg.RollBack()`
- `WorksharingUtils.GetCheckoutStatus(doc, ElementId)`
