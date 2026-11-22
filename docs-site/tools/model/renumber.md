# Renumber

Number any Revit model elements in a sequence you control using geometric lines, polyline paths, interactive canvas picks, or multi-column natural sorting. Configure custom numbering formats with prefixes, suffixes, token interpolation, and group restarts, with live duplicate conflict detection before committing.

!!! info "At a glance"
    - **Ribbon:** Bainona → Model → Renumber
    - **Use it to:** renumber doors, rooms, parking stalls, grids, equipment, or any model category along a line, path, pick sequence, or sort order
    - **Revit:** 2022 – 2026

!!! warning "Pending live Revit verification"
    This tool was implemented overnight (v1.0.0.0) and passed all offline test suites and XAML renders. Live verification in Autodesk Revit is pending. Always test renumbering rules on a detached or disposable project copy first.

## What it does

Renumber eliminates manual data entry of marks, numbers, and sequence codes. Operating via an interactive modal window with live before-and-after previews, it provides four distinct methods to establish numbering sequence across any Revit category.

- **Four Ordering Modes:**
    - **Along a line:** Pick two points in a 2D or 3D view; Renumber projects element insertion points onto the vector and orders them sequentially from start to end with lateral tolerance filtering.
    - **Along a path:** Pick a multi-point polyline to follow curved corridors, winding site layouts, or complex room suites.
    - **Pick order:** Interactively click elements directly in the Revit canvas in the exact order you want them numbered.
    - **Automatic sort:** Sort elements automatically using up to three parameter keys (e.g. Level, then coordinate X, then coordinate Y) with natural alphanumeric sorting.
- **Number Builder:** Construct numbering patterns with custom **Prefix**, **Start Number**, **Step**, zero-padding (e.g. `001`), **Suffix**, and dynamic parameter tokens (`{Level}`, `{Type Mark}`, etc.).
- **Group Restart:** Automatically restart numbering back to the start number whenever a specified grouping parameter (e.g. Level) changes value.
- **Conflict Engine:** Compares planned numbers against other elements in the category and flags internal duplicates or collisions with existing unrenumbered elements.
- **Live Preview:** Inspect old values, projected new values, and status badges (`OK`, `Duplicate`, `Read-only`, `Owned by other user`) before applying.

## When to use it

- Renumbering doors or windows sequentially along a corridor or floor level.
- Numbering parking spaces, foundation piles, or structural columns along a grid line or site drive aisle.
- Re-sequencing room numbers following architectural layout modifications.
- Generating asset or equipment tag numbers that incorporate level and department tokens.
- Resolving duplicate mark warnings across the project database.

## Step by step

1. Open **Bainona → Model → Renumber**.
2. Select collection **Scope**: *Whole model*, *Active view*, or *Current selection*.
3. Choose the target category (e.g. *Doors*, *Rooms*, *Parking*, *Structural Columns*).
4. Select the **Target parameter** (e.g. `Mark`, `Number`, `Comments`, or a custom shared parameter).
    - If a Type parameter is selected, an inline warning banner appears: *"⚠️ Type parameter selected: numbers every instance of this type the same"*.
5. Configure the number format:
    - Enter a **Prefix** and **Suffix** (or insert tokens such as `{Level}` or `{Type Mark}`).
    - Set the **Start** number (e.g. `101`), **Step** increment (e.g. `1`), and minimum digit **Padding** (e.g. `3` for `001`).
    - Optionally select a **Restart on parameter** (e.g. `Level`) to reset the counter to the start value for each floor.
6. Choose your **Ordering Mode**:
    - **Pick order:** Click **Pick elements…**. The window closes; click elements in Revit one by one in your desired order, then press <kbd>Esc</kbd> or click **Finish**. The window reopens with your pick sequence preserved.
    - **Along a line:** Click **Draw line…**. Click two points in the view to define the direction vector. Elements within the lateral tolerance are ordered along the line.
    - **Along a path:** Click **Draw path…**. Pick a sequence of points defining a path.
    - **Automatic sort:** Select sort columns and ascending/descending order.
7. Review the live preview:
    - The preview table lists each element's **Current Value**, projected **New Value**, and **Status**.
    - If duplicate numbers occur or collisions exist with unrenumbered elements, the rows highlight in red and the **Apply** button disables until resolved.
8. Click **Apply**:
    - Renumber executes the changes in batches of 100 elements within a single transaction group.
    - Revit's native duplicate mark warnings are handled silently by an internal failures preprocessor.
    - The window reopens with a completion summary report.

## Options

| Option / Setting | Location | Description |
|:---|:---|:---|
| **Scope** | Scope Panel | `Whole model`, `Active view`, or `Current selection`. Sets candidate elements. |
| **Category** | Scope Panel | Dropdown of model categories available in the active project. |
| **Target Parameter** | Target Panel | Destination parameter to receive the renumbered string or integer. |
| **Number Format** | Format Builder | Controls Prefix, Start Number, Step, Padding, and Suffix. |
| **Restart on** | Format Builder | Parameter that triggers a counter reset back to the start number (e.g. Level). |
| **Ordering Mode** | Mode Selector | `Pick order`, `Along a line`, `Along a path`, or `Automatic sort`. |
| **Lateral Tolerance** | Line / Path Mode | Maximum distance perpendicular to the line/path within which elements are captured. |
| **Apply** | Footer | Writes the staged numbering sequence to Revit elements. |

## Safety & Undo

- **Collision Protection:** Renumber evaluates all candidate numbers against the entire active document before committing. If duplicate values or collisions are detected, the tool prevents execution until numbering rules are adjusted.
- **Silent Failures Preprocessor:** Assigning temporary or final marks in Revit can trigger native "Elements have duplicate Mark values" dialogs. Renumber registers an internal `IFailuresPreprocessor` that absorbs these warnings cleanly during multi-pass renumbering.
- **Single Undo Transaction:** Renumber encapsulates its 100-element write batches inside a single parent `TransactionGroup` ("Renumber"). Pressing <kbd>Ctrl</kbd>+<kbd>Z</kbd> reverses the entire renumbering sequence in one step.
- **Worksharing Protection:** Elements checked out by another user in a workshared model are skipped and reported in the status log without halting the operation.

## Notes & limits

- **Type Parameter Warning:** Writing to a type parameter renumbers every placed instance of that type to the same value.
- **Tolerance Bounds:** In *Along a line* mode, elements whose insertion point falls outside the lateral tolerance boundary are omitted from the sequence.
