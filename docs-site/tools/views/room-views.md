# Room Views

Batch-create plan callouts, four interior elevations, and orthogonal cross-sections for host-model rooms. Select view family types and view templates, configure crop boundaries, and define token-based naming patterns to produce complete room documentation sheets in a single operation.

!!! info "At a glance"
    - **Ribbon:** Bainona → Views → Room Views
    - **Use it to:** batch-create floor callouts, 4 interior elevations, and 2 orthogonal sections per room with automated naming, templates, and crop offsets
    - **Revit:** 2022 – 2026

!!! warning "Pending live Revit verification"
    This tool was implemented overnight (v1.0.0.0) and passed all offline unit test suites and XAML renders. Live verification in Autodesk Revit is pending. Always test batch view creation on a detached or disposable project copy first.

## What it does

Generating interior architectural drawing packages typically requires tedious manual creation of room callouts, placing four-way elevation markers inside each room, and drawing longitudinal and transverse section cuts. 

Room Views automates this workflow across any number of selected rooms:

- **Three Coordinated View Kinds:**
    - **Callouts:** Generates a detailed floor plan callout cropped to the room's boundary plus a user-defined clearance buffer.
    - **Interior Elevations:** Places an interior elevation marker at the room's geometric center and activates all four interior view orientations (North, South, East, West), adjusting elevation clip boundaries to the room extents.
    - **Orthogonal Sections:** Generates two cross-sections (one longitudinal along the major room axis, one transverse along the minor axis) centered within the room.
- **Phase & Room Filtering:** Filters rooms by project phase, level, and placement status, automatically excluding unplaced or zero-area rooms.
- **Host Plan Mapping:** Associates room callouts and elevation markers with the correct parent host floor plan on each level.
- **Independent Types & Templates:** Assign dedicated ViewFamilyTypes and View Templates to callouts, elevations, and sections independently.
- **Token-Based Naming:** Dynamically construct view names using tokens (`{Room Number}`, `{Room Name}`, `{Level}`, `{Kind}`, `{Direction}`) with live preview and clash warnings before creation.

## When to use it

- Generating comprehensive interior wet-area (bathrooms, kitchens, pantries) or typical room documentation packages.
- Setting up interior design elevation packages across hundreds of hotel guestrooms or residential apartments.
- Producing room data sheets (RDS) where each room requires an enlarged plan, four wall elevations, and cross-sections.
- Enforcing standardized view naming and template assignments across large teams.

## Step by step

1. Open **Bainona → Views → Room Views**.
2. Filter and select rooms:
    - Select the active **Phase** from the dropdown.
    - The room table populates with placed rooms that have non-zero area. (Unplaced and redundant rooms are excluded).
    - Filter by level or search by room number or name.
    - Tick the rooms you want to generate views for.
3. Configure host plan views:
    - In the **Host Plans** section, verify that each level has a parent floor plan view selected. Callouts and elevation markers will be hosted on these views.
4. Enable and configure view types:
    - **Callouts:** Tick to enable. Choose the ViewFamilyType (Floor Plan or Detail), View Template, Crop Offset (e.g. $150\text{ mm}$), and naming pattern (e.g. `{Room Number} - Callout`).
    - **Interior Elevations:** Tick to enable. Choose Elevation ViewFamilyType, View Template, crop offsets, and naming pattern (e.g. `{Room Number} - Elev {Direction}`).
    - **Sections:** Tick to enable. Choose Section ViewFamilyType, View Template, crop offsets, and naming pattern (e.g. `{Room Number} - Section {Index}`).
5. Check the live preview & clash detection:
    - Inspect the naming preview table.
    - If a planned view name conflicts with an existing view in the Project Browser, the row turns red and creation is blocked until the naming pattern is modified.
6. Click **Create**:
    - The tool generates all requested views within a single Revit transaction group.
    - Review the completion report in the pyRevit output window detailing each created view ID and its assigned template.

## Options

| Option / Setting | Location | Description |
|:---|:---|:---|
| **Phase** | Filter Bar | Project phase used to collect rooms and match host floor plans. |
| **Room Table** | Left Panel | Filterable list of candidate rooms showing Number, Name, Level, and Area. |
| **Host Plans** | Center Panel | Mapping of each project level to a parent floor plan view. |
| **Callout Options** | View Settings | Toggles callout generation; controls view type, template, crop offset, and naming pattern. |
| **Elevation Options** | View Settings | Toggles 4-way interior elevations; controls view type, template, crop offset, and naming pattern. |
| **Section Options** | View Settings | Toggles 2 orthogonal sections; controls view type, template, crop offset, and naming pattern. |
| **Naming Tokens** | Naming Builder | Token tags (`{Room Number}`, `{Room Name}`, `{Level}`, `{Kind}`, `{Direction}`, `{Index}`). |
| **Create** | Footer | Batch-creates all configured views and applies view templates. |

## Safety & Undo

- **Single Undo Group:** All callouts, elevation markers, sections, and view parameters are generated inside a single `TransactionGroup` ("Room Views"). Pressing <kbd>Ctrl</kbd>+<kbd>Z</kbd> rolls back every created view and marker in one step.
- **Duplicate Name Protection:** Room Views checks candidate view names against all existing views in the document before running. If any collision is detected, creation is stopped to prevent Revit naming error dialogs.
- **Template Compatibility:** If an assigned view template controls view scale, detail level, or crop visibility, Room Views applies the template and validates that Revit accepts the settings cleanly.
- **Geometric Sanity Check:** Rooms with missing boundary geometry or zero area are filtered out to prevent elevation markers from generating outside building bounds.

## Notes & limits

- **Host Models Only:** Operates strictly on rooms placed in the active host project. Linked model rooms are not supported in v1.
- **Elevation Clip Depths:** Interior elevations automatically set their far clip plane to the opposing room boundary, but irregular angled walls may require minor manual adjustment in complex spaces.
- **Host Floor Plans Required:** Each room level must have at least one valid, uncropped parent floor plan view available to host the callout heads and elevation symbols.
