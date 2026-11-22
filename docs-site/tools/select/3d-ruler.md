# 3D Ruler

Measure true 3D spatial distances between any two picked points on host or linked elements in 3D views, plan views, and sections. Inspect delta coordinates (dX, dY, dZ), horizontal distance, slope percentage, and pitch angles, with options to copy measurement summaries or draw a 3D model curve line in the model.

!!! info "At a glance"
    - **Ribbon:** Bainona → Select → 3D Ruler
    - **Use it to:** measure true 3D distance and coordinate deltas across host and linked geometry, calculate slopes, and draw 3D model lines
    - **Revit:** 2022 – 2026

!!! warning "Pending live Revit verification"
    This tool was implemented overnight (v1.0.0.0) and passed all offline unit test suites and XAML renders. Live verification in Autodesk Revit is pending. Always test line generation on a detached or disposable project copy first.

## What it does

Revit's native Measure tool is constrained to a 2D work plane and cannot measure true slant distances or vertical clearance between non-coplanar points in 3D views. 

3D Ruler solves this by allowing you to pick any two points on host or linked elements in any view—including perspective and isometric 3D views—without needing an active work plane. It immediately calculates the true 3D distance, 2D horizontal run, vertical height difference, slope, and exact point coordinates.

- **Any View, Host or Linked:** Pick points on element vertices, faces, or edges across host model elements or linked Revit models (`LinkedElement`).
- **Comprehensive Spatial Metrics:**
    - **Total 3D Distance:** Direct slant distance between points ($L = \sqrt{\Delta X^2 + \Delta Y^2 + \Delta Z^2}$).
    - **Horizontal Distance:** 2D horizontal plan run ($H = \sqrt{\Delta X^2 + \Delta Y^2}$).
    - **Deltas ($\Delta X, \Delta Y, \Delta Z$):** Signed dimensional offset along each coordinate axis.
    - **Slope % and Angle:** Calculated grade percentage ($\frac{|\Delta Z|}{H} \times 100\%$) and slope pitch in degrees.
- **Multiple Coordinate Systems:** View Point 1 and Point 2 coordinates in **Internal Coordinates**, **Project Base Point** (project coordinates), or **Shared Coordinates** (survey coordinates).
- **Flexible Units:** Display measurements in `mm`, `cm`, `m`, `ft`, or fractional `ft-in` (with sixteenth-inch fractional rounding).
- **Session History:** Keeps a running log of measurements during your session, displaying individual readings and an accumulated 3D distance **Sum**.
- **Model Curve Generation:** Click **Draw line** to construct a real 3D `ModelCurve` in Revit connecting the two picked points on an automatically calculated 3D sketch plane.

## When to use it

- Measuring true clear height between a slab or beam and MEP ductwork/pipework in a 3D coordination view.
- Checking ramp, road, or pipe slopes directly without creating section views.
- Measuring clearances between host building elements and linked architectural or structural models.
- Auditing real-world survey coordinates of point locations across a site plan.
- Drawing temporary 3D construction or clearance reference lines between complex spatial geometries.

## Step by step

1. Open **Bainona → Select → 3D Ruler**. (The tool opens centered over your Revit session).
2. Choose pick target mode:
    - **Host elements (default):** Snaps to geometry in the active project document.
    - **Linked elements:** Snaps directly to geometry inside linked RVT models without transform error.
3. Click **Measure**:
    - The window temporarily hides.
    - In Revit, click your first point on an element face, edge, or vertex.
    - Click your second point.
    - Press <kbd>Esc</kbd> at any point to cancel picking; 3D Ruler reopens cleanly with previous data preserved.
4. Inspect measurement results:
    - Review **Total 3D Distance**, **Horizontal**, **dZ**, **dX**, **dY**, **Slope**, and **Slope Angle**.
    - For vertical elements (e.g. top and bottom of a column), Horizontal displays `0.00`, Slope displays `N/A`, and Angle displays `90.00°`.
    - For horizontal elements, `dZ` displays `0.00` and Horizontal equals Total Distance.
5. Adjust display units & coordinate systems:
    - Switch **Unit** between `mm`, `cm`, `m`, `ft`, and `ft-in`. Displayed values and history update instantly.
    - Switch **Decimals** (0 to 4) to adjust precision.
    - Switch **Coordinate System** between `Internal`, `Project Base Point`, and `Shared Coordinates` to inspect exact surveyed coordinates of Point 1 and Point 2.
6. Export or draw:
    - Click **Copy** to copy a formatted, tab-delimited summary table of the measurement to your Windows clipboard.
    - Click **Draw line** to create a 3D model curve in Revit connecting the two points.
7. Track cumulative distance:
    - Review the **Session History** list at the bottom of the window.
    - Check the **Sum** line to see total accumulated length across multiple sequential measurements.
    - Click **Clear** to reset the history log.

## Options

| Option / Control | Location | Description |
|:---|:---|:---|
| **Host / Linked** | Pick Mode | Toggles point-picking between active host geometry and linked model elements. |
| **Measure** | Primary Action | Hides the window and prompts for two consecutive points in the active Revit view. |
| **Unit** | Display Settings | Dropdown to choose display unit (`mm`, `cm`, `m`, `ft`, `ft-in`). |
| **Decimals** | Display Settings | Precision selector (0 to 4 decimal places). Ignored when unit is `ft-in`. |
| **Coordinate System** | Display Settings | `Internal`, `Project Base Point`, or `Shared Coordinates`. Formats point readouts. |
| **Copy** | Action Bar | Copies all measurement properties and coordinates to the clipboard. |
| **Draw line** | Action Bar | Creates a native 3D `ModelCurve` between the points in the active Revit model. |
| **Session History** | Lower Panel | Table of recent measurements showing Total, Horizontal, dZ, Slope, and cumulative Sum. |

## Safety & Undo

- **Non-Destructive Measuring:** Measuring points and inspecting deltas performs zero writes to the Revit document. No transactions are opened during point collection or history reviews.
- **Single Line Transaction:** Clicking **Draw line** runs inside a single, dedicated transaction named `"3D Ruler: draw line"`. Pressing <kbd>Ctrl</kbd>+<kbd>Z</kbd> immediately deletes the created model line.
- **Short Curve Tolerance Guard:** If two picked points are closer than Revit's internal curve tolerance (`doc.Application.ShortCurveTolerance`, approximately 1/16"), line creation is safely aborted with an explanatory status message to prevent Revit geometry errors.
- **Persistent Preferences:** User settings (Unit, Decimals, Coordinate System, Pick Mode) are saved locally to `%APPDATA%\Bainona\ruler.json` and automatically restored when the tool is reopened.

## Notes & limits

- **2D Views:** While designed for 3D views, 3D Ruler also operates smoothly in 2D Floor Plans, Ceiling Plans, Elevations, and Sections.
- **Pick Cancellation:** Pressing <kbd>Esc</kbd> during point picking cancels the measurement loop quietly without displaying error alerts or crashing the tool.
- **Linked Model Coordinates:** When picking points on linked elements, 3D Ruler automatically factors in the link instance's coordinate transformation matrix, presenting coordinates relative to the host project's coordinate systems.
