# Smart Filter

Version 1.0.0.0 — pending test, 21.11.2026.

Offline checks do not establish Revit acceptance. Run the following in a test
copy of a project (Revit 2022–2026, test target Revit 2025).

| ID | Revit steps | Expected result |
|---|---|---|
| SF01 | In Revit, find Select panel → Smart Filter. Click with no pre-selection. | Version output prints version and script path. Window opens in Whole model scope. Modeless singleton active. Title displays project name. |
| SF02 | Select elements in the view and reopen/switch to Current selection. Switch to Active view, then Whole model. | Current selection reflects pre-selected elements count. Category tree counts update for the active scope. Empty selection warns without widening scope. |
| SF03 | In category tree, search categories (e.g. "Doors"); use Hide Unchecked. Tick Doors and Windows. | Tree filters dynamically. Checked categories update parameter discovery. Category count displays "2 checked". |
| SF04 | Add rule: choose a text parameter (e.g. Comments), operator "contains", type a value. Change column to a number parameter (e.g. Height). | Operator dropdown changes automatically to numeric operators (=, ≠, >, ≥, <, ≤, is empty, has value). Value box populates with distinct values. |
| SF05 | Click "+ Add group". Toggle group match between ALL (AND) and ANY (OR). Add rules within the group. | Group renders in a distinct card with its own logic toggle, rules, and remove button. Max 2 levels of nesting enforced. |
| SF06 | Enter a number with units (e.g. "2100 mm" or "7'") in a numeric rule. Try an invalid string (e.g. "abc"). Click Run filter. | Valid unit strings are parsed by `UnitFormatUtils.TryParse` into internal units. Invalid number strings block Run and display a descriptive problem in the status bar. |
| SF07 | Save rule set with an Arabic name (e.g. "أبواب الهروب"). Clear rules, then select and load the saved rule set. Test deleting the rule set. | Rule set persists atomically in `%APPDATA%\Bainona\smart_filter\rules`. Loading restores scope, categories, and full nested rule tree. Missing columns in another model are reported. |
| SF08 | Click "Run filter" with valid rules. Inspect results grid. | Header displays e.g. "312 of 4,180 elements match". Grid shows Element ID, Category, Family, Type, and columns for all parameters used in rules. |
| SF09 | Type in search box. Shift-click to tick a range. Use header tick to select all visible rows. | Search filters visible rows instantly. Range ticking with Shift works seamlessly. Header tick affects visible rows only. |
| SF10 | With 0 rows ticked, hover over Select / Show buttons, then click. Repeat with 3 rows ticked. | Tooltip says "Select all 312 matched elements" when none ticked, or "Select 3 ticked elements" when ticked. Elements are selected/zoomed in Revit. |
| SF11 | Click Isolate in a 2D or 3D view. Reset temporary isolate in Revit. | Transaction "Smart Filter: Isolate" runs. Filtered elements are isolated temporarily. Disabled if view template forbids temporary visibility. |
| SF12 | Click Section Box from any 2D plan or section view. | Isometric 3D view named "Smart Filter" is created/reused. Section box bounds union of element bounding boxes + 1 ft padding. View activates automatically. |
| SF13 | Click "Hide in views…". Search views, filter by View Type, tick views, click "Hide elements". Reopen and click "Unhide elements". | Dialog lists project views with type filter. Transaction "Smart Filter: Hide in views" executes. Views controlled by a View Template are skipped and reported. |
| SF14 | Click "Save selection set…". Enter a name. Click "Save set". Repeat with the same name. | Inline prompt asks for name. Transaction "Smart Filter: Save selection set" creates `SelectionFilterElement`. Existing name prompts inline for overwrite confirmation. |
| SF15 | Press Esc in the Smart Filter window. Click the ribbon button while window is open. Minimize and click ribbon button. | Esc does not close the window. Re-clicking ribbon button focuses and restores the existing window. Close button closes without asking. |
| SF16 | With window open, Reload pyRevit (or switch/close project document). | Window closes cleanly on document close or session UUID change. External event and subscriptions are disposed. |

## Phase 2: Visualize & Contains

| ID | Revit steps | Expected result |
|---|---|---|
| SF17 | Switch between Filter, Visualize, and Contains tabs without running a filter. | Tab headers show e.g. "Visualize (Whole model)" and "Contains (Whole model)". Sub-headers state "Scope: whole scope (Whole model: N elements) — no filter run". Bottom action bar switches buttons to match the active tab. |
| SF18 | Run filter in Filter tab (e.g. 150 doors matched). Switch to Visualize and Contains tabs. | Tab headers dynamically display "Visualize (150 results)" and "Contains (150 results)". Sub-headers indicate "Scope: current filter results (150 elements)". |
| SF19 | In Visualize tab, select a parameter column (e.g. "Comments" or "Fire Rating"). Toggle scheme between Random, Gradient, and Custom. | Distinct values grid populates with (blank) first, sorted naturally with counts and colour swatches. Random assigns stable reproducible colors. Gradient shows two-color range (sorted by raw value for numbers). |
| SF20 | With Custom scheme selected, click a colour swatch. Pick a color from the 24-preset grid or enter a hex string (e.g. "#28588C") and click Apply. | Inline colour picker opens. Swatch and hex box update immediately. |
| SF21 | Click "Apply colours" with Active view selected, solid fill on, and "Also colour projection lines" checked. | Transaction "Smart Filter: Visualize" runs. Elements in active view display solid surface and cut overrides matching their parameter values. Overridden element IDs persist in `%APPDATA%\Bainona\smart_filter\visualize.json`. |
| SF22 | Switch to "Chosen views…", pick multiple views, and click "Apply colours". Test with a view controlled by a View Template locking V/G. | Overrides apply to all non-template views. Views with locked V/G are skipped and reported in the status bar. |
| SF23 | Click "Clear colours". Verify active and chosen views. | Transaction "Smart Filter: Clear colours" resets element overrides with a fresh `OverrideGraphicSettings()`. Overrides tracking file is cleared. |
| SF24 | Click "Create legend". | Drafting view "Smart Filter Legend - <column>" is created with one rectangular filled region and text note per value. Types named "SF <hex>" are created/reused. View opens and activates automatically. Tooltip confirms drafting view creation. |
| SF25 | In Contains tab, switch container kind between Rooms, Spaces, Areas, and Scope boxes. Search containers and tick/untick. | Containers list updates with number, name, and element count. Elements grid maps each target element to its container or "(none)" via LocationPoint, LocationCurve midpoint, or BoundingBox centre. |
| SF26 | Click "Select elements in ticked containers". Then configure "Write to parameter" with target parameter (e.g. Comments) and pattern "{Number} {Name}", click "Write to parameter". | Elements inside ticked containers are selected in Revit. Parameter write executes in TransactionGroup with transactions of 100, skips read-only/owned parameters, and verifies read-back. |

## Revit API Inventory — sf_handler.py

- `Autodesk.Revit.DB.Document` (`Title`, `GetElement`, `GetHashCode`, `GetUnits`, `GetDefaultElementTypeId`, `IsWorkshared`, `Phases`, `GetRoomAtPoint`, `GetSpaceAtPoint`)
- `Autodesk.Revit.DB.UIDocument` (`Document`, `ActiveView`, `Selection.GetElementIds`, `Selection.SetElementIds`, `ShowElements`, `RequestViewChange`)
- `Autodesk.Revit.DB.Element` (`Id`, `UniqueId`, `Name`, `Category`, `CanBeHidden`, `get_BoundingBox`, `Location`, `Parameters`, `LookupParameter`, `GetTypeId`)
- `Autodesk.Revit.DB.ElementId` (`InvalidElementId`)
- `Autodesk.Revit.DB.FilteredElementCollector` (`OfClass`, `OfCategory`, `WhereElementIsNotElementType`, `FirstElement`)
- `Autodesk.Revit.DB.Transaction` (`Start`, `Commit`, `RollBack`)
- `Autodesk.Revit.DB.TransactionGroup` (`Start`, `Assimilate`, `RollBack`)
- `Autodesk.Revit.DB.View` (`Id`, `Name`, `ViewType`, `IsTemplate`, `ViewTemplateId`, `CanUseTemporaryVisibilityModes`, `IsolateElementsTemporary`, `HideElements`, `UnhideElements`, `SetElementOverrides`, `GetElementOverrides`)
- `Autodesk.Revit.DB.View3D` (`CreateIsometric`, `SetSectionBox`, `IsSectionBoxActive`)
- `Autodesk.Revit.DB.ViewDrafting` (`Create`)
- `Autodesk.Revit.DB.ViewFamilyType` (`ViewFamily`)
- `Autodesk.Revit.DB.BoundingBoxXYZ` (`Min`, `Max`, `Transform`)
- `Autodesk.Revit.DB.Transform` (`Origin`, `BasisX`, `BasisY`, `BasisZ`, `Inverse`, `OfPoint`)
- `Autodesk.Revit.DB.XYZ`
- `Autodesk.Revit.DB.Color`
- `Autodesk.Revit.DB.OverrideGraphicSettings` (`SetSurfaceForegroundPatternId`, `SetSurfaceForegroundPatternColor`, `SetCutForegroundPatternId`, `SetCutForegroundPatternColor`, `SetProjectionFillPatternId`, `SetProjectionFillColor`, `SetCutFillPatternId`, `SetCutFillColor`, `SetProjectionLineColor`, `SetHalftone`)
- `Autodesk.Revit.DB.FillPatternElement` (`GetFillPatternElementByName`, `GetFillPattern`)
- `Autodesk.Revit.DB.FillPatternTarget` (`Drafting`)
- `Autodesk.Revit.DB.FillPattern` (`IsSolidFill`)
- `Autodesk.Revit.DB.FilledRegionType` (`Duplicate`, `ForegroundPatternColor`, `ForegroundPatternId`, `Color`, `FillPatternId`)
- `Autodesk.Revit.DB.FilledRegion` (`Create`)
- `Autodesk.Revit.DB.CurveLoop` (`Append`)
- `Autodesk.Revit.DB.Line` (`CreateBound`)
- `Autodesk.Revit.DB.TextNote` (`Create`)
- `Autodesk.Revit.DB.ElementTypeGroup` (`TextNoteType`)
- `Autodesk.Revit.DB.SpatialElementBoundaryOptions`
- `Autodesk.Revit.DB.Area` (`GetBoundarySegments`, `Area`, `LevelId`)
- `Autodesk.Revit.DB.BoundarySegment` (`GetCurve`)
- `Autodesk.Revit.DB.Curve` (`Tessellate`, `GetEndPoint`)
- `Autodesk.Revit.DB.LocationPoint` (`Point`)
- `Autodesk.Revit.DB.LocationCurve` (`Curve`)
- `Autodesk.Revit.DB.ForgeTypeId`
- `Autodesk.Revit.DB.UnitFormatUtils` (`TryParse`)
- `Autodesk.Revit.DB.SelectionFilterElement` (`Create`, `SetElementIds`)
- `Autodesk.Revit.DB.WorksharingUtils` (`GetCheckoutStatus`)
- `Autodesk.Revit.UI.IExternalEventHandler` (`Execute`, `GetName`)
- `Autodesk.Revit.UI.ExternalEvent` (`Create`, `Raise`)
- `Autodesk.Revit.UI.ExternalEventRequest` (`Accepted`, `Denied`, `TimedOut`)
