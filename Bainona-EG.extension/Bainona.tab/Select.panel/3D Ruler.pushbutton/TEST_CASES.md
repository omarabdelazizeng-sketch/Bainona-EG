# 3D Ruler

Version 1.0.0.0 — pending test, 22.11.2026.

Offline checks do not establish Revit acceptance. Run the following test cases in a test project (Revit 2022–2026, test target Revit 2025).

| ID | Revit steps | Expected result |
|---|---|---|
| RL01 | In Revit, open any 3D view. Find Select panel → 3D Ruler. Click button. | Ribbon tooltip shows Version = 1.0.0.0. Window opens centered, displaying Field Atlas Blue theme. Title is "3D Ruler". Initial state shows "—" for all metrics, Copy and Draw line buttons are disabled. Ready status displayed. |
| RL02 | Click "Measure". Active view prompts for the first point. Hover over host model elements (walls, floors, beams, roofs, furniture). Click point 1, then point 2. | PointOnElement snaps to element faces, edges, vertices in 3D without requiring an active work plane. Dialog reopens immediately with true 3D distance, dX, dY, dZ, Horizontal distance, Slope %, and Slope Angle in degrees. |
| RL03 | In dialog, change Unit dropdown between `mm`, `cm`, `m`, `ft`, and `ft-in`. | All displayed values (Total, dX, dY, dZ, Horizontal, Point coordinates, History sum) update instantly without requiring re-measurement. Fractional feet-inches format to 1/16" precision (e.g. `1'-2 3/8"`). |
| RL04 | Test ft-in rounding edge case: pick two points spaced ~11.97" apart. | Distance formats as `1'-0"` rather than `0'-12"`, correctly carrying rounded sixteenths into feet. |
| RL05 | Change Decimals dropdown between `0`, `1`, `2`, `3`, `4`. | Numeric formatting updates instantly to the chosen decimal precision. (Ignored when unit is `ft-in`). |
| RL06 | Switch Coordinate System dropdown between `Internal`, `Project Base Point`, and `Shared Coordinates`. | P1 and P2 readouts update instantly: `Internal` shows raw Revit coordinates; `Project Base Point` subtracts Project Base Point translation; `Shared Coordinates` applies the active project location transform. |
| RL07 | Switch RadioButton to "Linked" elements. Click "Measure". Pick two points on geometry inside a linked RVT file. | ObjectType.LinkedElement allows picking on linked elements. Points are captured in host coordinates without double-transform error. Distance and deltas display correctly. |
| RL08 | Click "Measure". When prompted for point 1, press `Esc`. Then click "Measure" again, pick point 1, and press `Esc` on point 2. | `OperationCanceledException` is caught quietly. Dialog reopens cleanly with previous measurement and history intact. No error popups or exceptions. |
| RL09 | Measure a vertical element (e.g. top and bottom of a vertical column or wall edge). | Horizontal distance displays `0.00` (or `0'-0"`). Slope displays `N/A`. Slope Angle displays `90.00°` (regardless of whether measured up or down). |
| RL10 | Measure a horizontal element (e.g. slab edge). | dZ displays `0.00`. Horizontal distance equals Total distance. Slope displays `0.00 %`. Slope Angle displays `0.00°`. |
| RL11 | Measure from a point with higher coordinates to one with lower coordinates. | Negative deltas display cleanly with minus signs (e.g. `dX: -1500.00 mm`, `dZ: -3200.00 mm`). Total distance and Horizontal distance remain positive. |
| RL12 | Inspect the "Session History" list after taking multiple measurements. | Each measurement appears as a numbered row with Total, Horiz, dZ, and Slope. Header indicates total count. "Sum" line shows accurate cumulative 3D distance of all measurements in current unit. |
| RL13 | Click "Clear" button in Session History. | History table clears, count resets to 0, and Sum resets to 0. Status shows "Session history cleared." |
| RL14 | With an active measurement, click "Copy". Open Notepad or Excel and paste (`Ctrl+V`). | Tab-separated block is pasted with one row per metric (Property, Total Distance, dX, dY, dZ, Horizontal, Slope, Angle, Coordinate System, Point 1, Point 2). Status shows "Measurement copied to clipboard." |
| RL15 | Click "Draw line" on an active measurement. | Window closes. Single transaction "3D Ruler: draw line" runs. A 3D Model Curve is created on an automatically constructed SketchPlane between the two points. Window reopens and status reports "Created Model Curve (Element ID: <id>)". |
| RL16 | Pick two identical points (or a distance shorter than `doc.Application.ShortCurveTolerance`, ~1/16"). Click "Draw line". | Transaction does NOT start. Status reports "Line length is below Revit tolerance. Skipped." |
| RL17 | Close the 3D Ruler dialog, switch view to a Floor Plan or Section view, and click 3D Ruler on ribbon. | Window opens and restores last used Unit, Decimals, Coordinate System, and Pick Mode from `%APPDATA%\Bainona\ruler.json`. Measuring in 2D views works as expected. |
| RL18 | In Revit Dev panel → Theme, switch between Light and Dark themes. Reopen 3D Ruler. | Window renders flawlessly in both themes using Field Atlas Blue color tokens and chamfered button styles. No clipped button labels. |

## Revit API Inventory — script.py

- `Autodesk.Revit.DB.BuiltInCategory.OST_ProjectBasePoint`
- `Autodesk.Revit.DB.FilteredElementCollector`
- `Autodesk.Revit.DB.Line.CreateBound`
- `Autodesk.Revit.DB.Plane.CreateByThreePoints`
- `Autodesk.Revit.DB.SketchPlane.Create`
- `Autodesk.Revit.DB.Transaction`
- `Autodesk.Revit.DB.XYZ` (`X`, `Y`, `Z`, `BasisX`, `BasisZ`, `DistanceTo`)
- `Autodesk.Revit.UI.Selection.ObjectType.PointOnElement`
- `Autodesk.Revit.UI.Selection.ObjectType.LinkedElement`
- `Autodesk.Revit.Exceptions.OperationCanceledException`
- `Document.Application.ShortCurveTolerance`
- `Document.Create.NewModelCurve`
- `Document.ActiveProjectLocation`
- `UIDocument.Selection.PickObject`
