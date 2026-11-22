# Smart Filter

Filter Revit model elements using advanced multi-parameter rules and spatial containment logic. Apply immediate canvas actions (Select, Show, Isolate, Section Box, Hide in Views), save persistent selection sets, and visualize model data with color overrides and drafting view legends.

!!! info "At a glance"
    - **Ribbon:** Bainona → Select → Smart Filter
    - **Use it to:** build complex nested element queries, isolate elements, create 3D section boxes, color-code views, and filter by room or scope box containment
    - **Revit:** 2022 – 2026

!!! warning "Pending live Revit verification"
    This tool was implemented overnight (v1.0.0.0) and passed all offline unit test suites, WPF rendering checks, and API preflights. Live verification in Autodesk Revit is pending. Always test complex view overrides on a detached or disposable project copy first.

## What it does

Smart Filter provides an advanced querying and visualization engine that goes far beyond Revit's native View Filters and Selection Filters. Operating in a modeless window, it allows you to query elements across multiple categories using nested AND/OR logic, inspect physical containment, and instantly manipulate views or save selection sets.

- **Rule-based Filter:** Filter across any combination of categories using parameters, mathematical comparisons, and nested boolean groups.
- **Model Actions:** Instantly interact with query results:
    - **Select:** Adds matching elements to Revit's active selection.
    - **Show:** Zooms to and centers matching elements on screen.
    - **Isolate:** Applies temporary view isolation to matching elements.
    - **Section Box:** Constructs or updates a dedicated non-template 3D view named `Smart Filter` cropped to the bounding box of the matching elements.
    - **Hide in Views:** Permanently hides matching elements across chosen views.
    - **Save Selection Set:** Creates a native Revit `SelectionSet` containing the matching elements for future recall.
- **Visualize by Parameter:** Color-code elements in the active view based on parameter values (e.g. Phase, Fire Rating, Finish, System Type) with custom color palettes, and automatically generate a corresponding 2D legend in a drafting view.
- **Contains (Spatial Boundary):** Filter elements geometrically contained within Rooms, Spaces, Gross Areas, or Scope Boxes.

## When to use it

- Finding all doors of a specific fire rating and acoustic rating on Level 02 without creating temporary schedules.
- Isolating non-compliant elements or elements missing required parameters during model audits.
- Color-coding floor plans by room department, wall type, or equipment phase for client presentations, and generating an instant drafting legend.
- Selecting all MEP equipment physically located inside an electrical room or shaft riser.
- Generating Revit selection sets for coordination meetings or Navisworks export preparation.

## Step by step

### Building Rules & Model Actions

1. Open **Bainona → Select → Smart Filter**. The window opens modelessly, letting you keep it open alongside Revit.
2. Select collection **Scope**: *Whole model*, *Active view*, or *Current selection*.
3. In the categories list on the left, tick the categories you want to query.
4. Construct query rules:
    - Click **+ Condition** to add a rule row.
    - Select a parameter column, an operator (*equals*, *does not equal*, *contains*, *starts with*, *ends with*, *greater than*, *less than*, *has value*, *is empty*), and a comparison value.
    - Click **+ Group** to add a nested sub-group with its own **AND** or **OR** logic.
5. Click **Run** to evaluate the query:
    - The matching element count displays in the footer.
6. Execute a model action:
    - Click **Select** to pass the matching elements into Revit's active selection.
    - Click **Show** to zoom to the elements.
    - Click **Isolate** to isolate them temporarily in the active view.
    - Click **Section Box** to generate a focused 3D view (`Smart Filter`) cropped to the elements.
    - Click **Save selection set** and enter a set name to store them as a native Revit `SelectionSet`.

---

### Visualize & Legend Generation

1. In Smart Filter, switch to the **Visualize** tab.
2. Select a category and the parameter you want to color-code by (e.g. *Wall Type*, *Fire Rating*, *Phase Created*).
3. Click **Scan Values**: Smart Filter collects all unique values present in the view and assigns distinct color swatches.
4. Customize swatch colors if desired.
5. Click **Apply Color Overrides** to shade elements in the active view using temporary view graphic overrides.
6. Click **Generate Legend**:
    - Smart Filter creates a native Revit Drafting View containing colored swatches and text labels for each parameter value.
    - The drafting view can be placed directly onto presentation sheets.

---

### Spatial Containment (Contains Tab)

1. Switch to the **Contains** tab.
2. Select a container type: **Room**, **Space**, **Area**, or **Scope Box**.
3. Pick a specific container instance from the dropdown (or tick multiple containers).
4. Select the target element categories to collect (e.g. *Furniture*, *Lighting Fixtures*, *Air Terminals*).
5. Click **Filter Contained Elements**: Smart Filter tests geometric 3D bounds and room containment points, returning only elements located inside the chosen containers.

## Options

| Option / Action | Location | Description |
|:---|:---|:---|
| **Scope** | Top Bar | `Whole model`, `Active view`, or `Current selection`. Sets the boundary for element collection. |
| **Category List** | Left Panel | Filterable tree of model categories with instance counts. |
| **Logic Grouping** | Rule Builder | `AND` (all conditions must match) or `OR` (any condition can match). Nested groups supported. |
| **Select / Show** | Action Bar | Highlights or zooms to matching elements in the active Revit canvas. |
| **Isolate** | Action Bar | Applies temporary view isolation to query matches. |
| **Section Box** | Action Bar | Generates or updates a dedicated 3D view cropped tightly to matching geometry. |
| **Hide in Views** | Action Bar | Permanently hides matching elements in selected views via `View.HideElements`. |
| **Save selection set** | Action Bar | Saves matching elements as a named Revit `SelectionSet`. |
| **Visualize** | Sub-Tab | Shaded graphic overrides by parameter with automatic drafting view legend generation. |
| **Contains** | Sub-Tab | Geometric containment filtering by Room, Space, Area, or Scope Box. |

## Safety & Undo

- **Modeless Singleton Behavior:** Only one instance of Smart Filter can run at once. Re-clicking the ribbon button brings the open window to the front. When Revit closes or reloads, Smart Filter closes cleanly and unsubscribes from all event delegates.
- **Safe View Isolation:** Isolate uses temporary view isolation (`IsolateElementsTemporary`), which does not alter view templates or permanent view properties and can be reset at any time with Revit's sunglasses icon.
- **Dedicated 3D Section Box View:** Section Box creates or updates a dedicated non-template 3D view named `Smart Filter` rather than modifying your active modeling or coordination views.
- **Undo Integration:** Color overrides, section box generation, and selection set creation run inside safe, checked Revit transactions. Every action is immediately undoable with <kbd>Ctrl</kbd>+<kbd>Z</kbd>.

## Notes & limits

- **Modeless External Events:** Smart Filter actions run via Revit `ExternalEvent` delegates. If Revit is currently executing another command, Smart Filter waits until Revit enters an idle state.
- **Complex Geometries in Contains:** The Contains tab uses 3D element bounding boxes and point-in-polygon containment; complex non-convex rooms with intricate alcoves may occasionally include elements on boundary thresholds.
