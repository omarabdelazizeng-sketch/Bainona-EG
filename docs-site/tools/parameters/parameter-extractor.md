# Parameter Extractor

Extract spatial and geometric element properties—including coordinates, bounding box extents, curve dimensions, orientation angles, and element IDs—directly into ordinary Revit parameters for use in native schedules, tags, and view filters.

!!! info "At a glance"
    - **Ribbon:** Bainona → Parameters → Parameter Extractor
    - **Use it to:** extract coordinates (X, Y, Z), bounding box dimensions, orientations, lengths, and IDs into instance parameters
    - **Revit:** 2022 – 2026
    - **Quick Run:** <kbd>Ctrl</kbd>+click the ribbon button to execute the last saved extraction profile immediately

!!! warning "Pending live Revit verification"
    This tool was implemented overnight (v1.0.0.0) and passed all offline test suites, XAML renders, and API preflights. Live verification in Autodesk Revit is pending. Always test property extractions on a detached or disposable project copy first.

## What it does

Revit exposes many essential physical and spatial attributes—such as insertion coordinates, bounding box dimensions, and rotation angles—only through its internal API. Normally, these values cannot be tagged on drawings or tabulated in Revit schedules without complex Dynamo scripts or third-party plugins.

Parameter Extractor inspects elements across selected categories, calculates their geometric properties in your chosen coordinate reference system, and writes the results into standard project or shared instance parameters in verified, safe batches.

- **Six Property Groups:**
    - **Location:** Point X, Y, Z coordinates for point-based instances.
    - **Curve:** Start and End X, Y, Z coordinates and total curve length for line-based elements.
    - **Bounding Box:** Min and Max X, Y, Z bounds, as well as calculated Width, Depth, and Height.
    - **Identity:** Element ID, Host Element ID, and Unique ID.
    - **Orientation:** Facing Direction (X, Y, Z), Hand Direction, and Plan Rotation Angle (in degrees).
    - **Relationships:** Associated Level Name and Host category information.
- **Coordinate System Awareness:** Spatial coordinates can be evaluated relative to **Internal Coordinates**, the **Project Base Point**, or **Shared Coordinates** (Survey Point).
- **Target Compatibility & Unit Formatting:** Writes raw numerical values to Double parameters (feet/radians) or formatted text to String parameters with user-defined units (mm, m, ft, fractional inches) and decimal precision (0–4 places).
- **Live 20-Element Preview:** Review live calculated values across the first 20 model elements before committing writes.
- **Profile Presets:** Save extraction configurations to JSON profiles for one-click re-runs or headless execution via <kbd>Ctrl</kbd>+click.

## When to use it

- Scheduling footing, pile, or column coordinates (Easting, Northing, Elevation) in structural foundation schedules.
- Populating length, width, and height parameters for casework, furniture, or equipment schedules.
- Extracting curve start and end coordinates for civil site alignments or piping tie-in points.
- Tagging wall or equipment plan rotation angles on coordination drawings.
- Writing host element IDs or Level names into MEP equipment parameters for clash resolution schedules.

## Step by step

1. Open **Bainona → Parameters → Parameter Extractor**.
2. Select your collection **Scope**:
    - **Whole model:** Evaluates all instances in the project.
    - **Active view:** Limits collection to elements visible in the active view.
    - **Current selection:** Operates only on elements currently selected in Revit.
3. Select target categories:
    - Search or browse the category list on the left.
    - Tick the categories you want to extract data from (e.g. *Structural Foundations*, *Windows*, *Structural Columns*). Use **All** or **None** to toggle selections.
4. Add property mappings:
    - In the **Extractable Properties** tree, expand any of the six property groups.
    - Double-click a property or select it and click **+ Add** to append a mapping row.
    - For spatial properties (coordinates and bounding box points), choose the **Coordinate System**:
        - **Internal:** Raw Revit internal Cartesian coordinates.
        - **Project Base Point:** Coordinates relative to the project origin along Project North.
        - **Shared Coordinates:** Real-world surveyed coordinates (Easting, Northing, Elevation) aligned with True North.
    - In the **Target Parameter** dropdown, select a writable instance parameter available on the chosen categories. (Type parameters and read-only parameters are excluded automatically).
5. Configure units and formatting:
    - When writing to a **String** parameter: select the output unit (e.g. `mm`, `m`, `ft`) and decimal places (0 to 4).
    - When writing to a **Double** parameter: Parameter Extractor writes raw internal units (decimal feet for lengths, radians for angles) so Revit handles unit conversion automatically in schedules.
6. Inspect the live preview:
    - Review the 20-row preview table. Check the **Extracted Value** column to verify coordinate math and formatting.
    - Inapplicable properties for an element (e.g. Curve Start on a point-hosted family) display `<N/A>` and will be skipped cleanly during execution.
7. Execute extraction:
    - Click **Extract**.
    - The window closes and transactions execute in batches of 100 elements.
    - pyRevit output prints an extraction summary table listing total elements, written values, unchanged values, and skipped items.
    - The window reopens with a status message summarizing the completed run.

## Options

| Option / Setting | Location | Description |
|:---|:---|:---|
| **Scope** | Header | `Whole model`, `Active view`, or `Current selection`. Sets candidate element boundary. |
| **Category List** | Left Panel | Filterable list of model categories. Only instances belonging to checked categories are evaluated. |
| **Property Catalogue** | Center Panel | Hierarchical list of 6 extractable property groups (Location, Curve, Bounding box, Identity, Orientation, Relationships). |
| **Coordinate System** | Mapping Row | `Internal`, `Project`, or `Shared`. Enabled only for spatial 3D points. |
| **Target Parameter** | Mapping Row | Dropdown of eligible writable instance parameters on selected categories. |
| **Format / Decimals** | Mapping Row | Units (mm, m, ft) and precision (0–4 decimals) applied when writing to String targets. |
| **Profiles** | Top Bar | Save, load, export, or delete JSON extraction profiles stored in `%APPDATA%\Bainona\param_extractor\`. |
| **Extract** | Footer | Begins the multi-batch transaction run to write parameters to Revit elements. |

## Safety & Undo

- **Verified Batch Transactions:** Extractions run in batches of 100 elements inside a single `TransactionGroup` ("Parameter Extractor"). If an error occurs on one element, its batch rolls back while other batches continue.
- **Single Undo Step:** The entire extraction assimilates into a single Undo action. Pressing <kbd>Ctrl</kbd>+<kbd>Z</kbd> reverses all parameter assignments across all batches at once.
- **Unchanged Values Skipped:** For Double values, values matching existing parameters within a tolerance of $1\times 10^{-6}$ are skipped. For strings, identical text is skipped. This prevents unnecessary document dirtiness.
- **Worksharing Protection:** Before writing, Parameter Extractor queries `WorksharingUtils.GetCheckoutStatus`. Elements checked out by other users are skipped safely and listed in the pyRevit report.
- **Read-Back Verification:** Values are read back from Revit elements immediately after writing to confirm that parameter definitions accepted the values.

## Notes & limits

- **Instance Parameters Only:** Parameter Extractor writes only to instance parameters. Type parameters are excluded from target selection because writing geometric attributes to a family type would overwrite all other instances of that type.
- **Linked Elements:** In v1, Parameter Extractor writes to elements in the host project only.
- **Nongraphic Elements:** Nongraphic elements or families without valid location geometry will report `<N/A>` for coordinate and curve properties.
