# Align Viewports

Align plan, ceiling plan, area plan, and structural plan viewports across multiple drawing sheets so the exact same model point sits at the identical sheet position as on a reference sheet. Includes options to match crop regions, propagate scope boxes, and synchronize view title positions.

!!! info "At a glance"
    - **Ribbon:** Bainona → Sheets → Sheet Layout → Align Viewports
    - **Use it to:** align plan viewports across sheets by model coordinates, synchronize crop boxes or scope boxes, and match title positions
    - **Revit:** 2021 – 2026

!!! warning "Pending live Revit verification"
    This tool was implemented overnight (v1.0.0.0) and passed all offline unit test suites and verification checks. Live verification in Autodesk Revit is pending. Always test sheet alignments on a detached or disposable project copy first.

## What it does

When flipping through printed drawing sets or multi-page PDFs, floor plans across different levels should register in the exact same sheet position so columns, walls, and grid lines do not jump between pages. In native Revit, aligning viewports manually requires drawing temporary reference lines on title blocks or guessing viewport centerlines—which fails whenever crop boundaries vary between floors.

Align Viewports aligns viewports by **shared model coordinates**:

- **Model Coordinate Registration:** It maps the reference view's world coordinate origin to the sheet space and calculates the exact sheet transformation required for each target viewport so the exact same model coordinate point lands in the exact same position on the target sheets.
- **Compatible View Types:** Supports Floor Plans, Ceiling Plans, Area Plans, and Engineering/Structural Plans sharing the same scale and view orientation (`RightDirection`).
- **Optional Crop Handling:**
    - **None:** Keeps existing crop shapes on target views and moves only the viewport position on the sheet.
    - **Scope box:** Assigns the reference view's assigned Scope Box to all target views.
    - **Crop region shape:** Copies the reference view's exact rectangular crop boundary to target views.
- **Match Title Position:** Optionally moves viewport title labels so they sit at the identical relative position across all aligned sheets.
- **Post-Alignment Verification:** Calculates and reports post-alignment position deviation; any discrepancy greater than $0.1\text{ mm}$ is flagged immediately.

## When to use it

- Setting up multi-level architectural, structural, or MEP drawing packages where floor plans must overlay consistently on sheets.
- Correcting drifting viewports across dozens of existing sheets before issuing milestone PDF submittals.
- Propagating a standardized scope box or crop box size from a reference plan to all other levels in a tower project.
- Aligning view title positions across sheets to enforce uniform graphical standards.

## Step by step

1. Open **Bainona → Sheets → Sheet Layout → Align Viewports**.
2. Under **1 · Reference Viewport**:
    - Select your **Reference Sheet** from the dropdown.
    - Choose the source **Viewport** on that sheet whose position and coordinates will act as the master reference.
3. Under **2 · Alignment Options**:
    - **Crop Action:**
        - **None:** Move viewport sheet positions only; do not alter view crop shapes.
        - **Scope box:** Apply the reference view's Scope Box to target views.
        - **Crop region shape:** Duplicate the reference view's exact rectangular crop boundaries onto target views.
    - Tick **Also match title position** if you want view titles moved to the identical relative position as the reference viewport.
4. Under **3 · Target Sheets**:
    - Review the candidate sheets in the list.
    - Align Viewports filters candidates to sheets that host viewports of the same view type, view scale, and orientation.
    - Tick the sheets you want to align. The preview indicates the target view name and calculated movement distance.
5. Click **Align**:
    - The alignment executes in a single Revit transaction.
    - A summary report displays the movement vector for each viewport, crop update results, and verification status.

## Options

| Option / Setting | Panel | Description |
|:---|:---|:---|
| **Reference Sheet** | Reference | The source drawing sheet hosting the master viewport layout. |
| **Reference Viewport** | Reference | Dropdown of eligible plan viewports placed on the reference sheet. |
| **Crop Action: None** | Options | Moves viewport positions on sheets without altering view crop boundaries. |
| **Crop Action: Scope Box** | Options | Assigns the reference view's Scope Box to target views. |
| **Crop Action: Crop Shape** | Options | Copies rectangular crop extents from the reference view to target views. |
| **Also match title position** | Options | Synchronizes the viewport title label position to match the reference. |
| **Target Sheet List** | Target | Checkable list of candidate sheets showing viewport names and move deltas. |
| **Align** | Footer | Executes viewport alignment and optional crop/title updates. |

## Safety & Undo

- **Single Undo Step:** All viewport movements, crop region adjustments, scope box assignments, and title repositioning execute within a single transaction named `"Align Viewports"`. Pressing <kbd>Ctrl</kbd>+<kbd>Z</kbd> reverses the entire alignment batch immediately.
- **View Template Locks Respected:** If a target view has a View Template assigned that controls Crop View or Scope Box, Align Viewports respects the lock: it skips the crop modification with an informative log note while still proceeding with the safe viewport movement on the sheet.
- **Scale and Orientation Preflight:** Views with different scales (e.g. 1:100 vs 1:50) or different orientations (Project North vs True North) cannot be aligned by model coordinates and are excluded from the target list to prevent misalignment errors.
- **Position Verification:** Immediately after moving each viewport, Align Viewports reads back its new position and compares it against expected coordinates; deviations over $0.1\text{ mm}$ are highlighted in the report.

## Notes & limits

- **Supported Views:** Operates on Floor Plans, Reflected Ceiling Plans, Area Plans, and Structural/Engineering Plans. Drafting views, 3D views, sections, elevations, and schedules cannot be aligned by model coordinates.
- **Non-Rectangular Crop Regions:** Irregular, non-rectangular sketched crop boundaries are not supported for shape copying; use the Scope Box option or None instead.
