# Model Cleanup

Perform controlled, audited model hygiene by previewing and removing obsolete, unreferenced project elements—including unused view templates, unassigned view filters, views not placed on sheets, empty sheets, CAD imports, unplaced families/types, and unplaced spatial elements. Every item starts unticked, requiring deliberate selection and strict zero-cascade verification.

!!! info "At a glance"
    - **Ribbon:** Bainona → Template → Model Cleanup
    - **Use it to:** audit and delete unused templates, filters, unplaced views, empty sheets, CAD imports, unplaced families/types, and unplaced spatial elements
    - **Revit:** 2022 – 2026

!!! warning "Pending live Revit verification"
    This tool was implemented overnight (v1.0.0.0) and passed all offline unit test suites and XAML renders. Live verification in Autodesk Revit is pending. Always export an Excel/CSV audit first and test cleanup runs on a detached or disposable project copy.

## What it does

Revit's native "Purge Unused" command is a blunt instrument: it lumps hundreds of items together without showing where or why they are used, offers no way to clean up empty sheets or unplaced views, and can accidentally wipe shared parameters or family types needed later.

Model Cleanup provides an audited, surgical alternative:

- **Everything Starts Unticked:** Nothing is queued for deletion automatically. You explicitly review and tick candidate items.
- **Eight Distinct Cleanup Groups:**
    1. **View Templates:** Templates with zero assignments through `View.ViewTemplateId` AND zero references as a `ViewFamilyType.DefaultTemplateId`.
    2. **View Filters:** Parameter and selection filters referenced by zero views and zero templates.
    3. **Views Not on Sheets:** Printable views (floor plans, ceiling plans, elevations, sections, details, 3D views, schedules) that have no viewport on any valid sheet and no schedule instance on a sheet. (Excludes templates, browser system views, active/open views, and parent views with placed dependents).
    4. **Empty Sheets & Placeholders:** Sheets with no viewports and no placed schedule instances. (Active/open sheets are protected). Placeholders are separated into their own group.
    5. **CAD Imports:** View-specific and model-space CAD imports (`ImportInstance`). Links are protected; only imported CAD instances can be selected.
    6. **Families & Types:** Loadable families where all symbols have zero instances, or individual unused family types where other types remain placed. System families and in-place families are locked; families used via type parameters (e.g. heads, marks, profiles) are excluded.
    7. **Style Types & Patterns:** Text, dimension, and filled region types with zero users across all views; line and fill patterns with zero category or material reference slots.
    8. **Rooms, Spaces & Areas:** Unplaced elements (`Location is None`) and enclosed elements with zero area. (Positive-area elements are never offered).
- **Strict Zero-Cascade Deletion Guard:** When deleting an element, Model Cleanup pre-declares its exact ID and verifies that Revit's `Document.Delete` returns *only* that ID. If deleting a view would also delete view-specific dimensions, or deleting a sheet would delete annotations, the item is rolled back immediately with a warning: `"would also delete N elements"`.
- **Deliberate Confirmation String:** To prevent accidental clicks, the **Delete selected** button is disabled until you type the exact case-sensitive word `DELETE` into the confirmation box.
- **Audit Export:** Export complete candidate inventories—including usage counts, protection reasons, and element IDs—to CSV or Excel before deleting anything.

## When to use it

- Milestone cleanup before sharing models with clients, consultants, or facility managers.
- Removing CAD imports brought in for tracing during early schematic design.
- Purging unused view templates and filters that clutter the Project Browser and Visibility/Graphics dialogs.
- Identifying and removing unplaced views or draft elevations that were never placed onto drawing sheets.
- Deleting abandoned unplaced rooms or redundant room tags.

## Step by step

1. Open **Bainona → Template → Model Cleanup**.
2. Review candidate groups on the left:
    - *View Templates*, *View Filters*, *Views Not on Sheets*, *Empty Sheets*, *CAD Imports*, *Families & Types*, *Style Types*, and *Spatial Elements*.
    - Every group and item starts completely unticked.
3. Select and audit items:
    - Click any group to view its candidate elements in the grid.
    - Each row displays Element Name, Category/Type, Element ID, Usage Count, and Protection/Candidate Reason.
    - Use the search bar to filter items by name or ID.
4. Export audit inventory (recommended):
    - Click **Export Excel…** or **Export CSV…** to generate a complete report of all candidates, usage rules, and protected items for team review.
5. Select items to remove:
    - Tick individual items in the grid, or tick a group header checkbox to select all candidates in that group.
    - Review the status bar showing the total number of items selected for removal.
6. Confirm deletion:
    - In the confirmation text box in the footer, type the exact word:
      ```
      DELETE
      ```
    - The **Delete selected** button becomes enabled.
    - Click **Delete selected**.
7. Model Cleanup executes deletions item-by-item:
    - Each item is deleted in its own transaction within a parent transaction group.
    - If any item triggers an unauthorized cascade deletion (e.g. an unplaced view that has placed callouts or annotations), it is rolled back and reported.
    - The window reopens with a fresh model scan and a status summary confirming the deleted items.

## Options

| Group / Control | Description |
|:---|:---|
| **View Templates** | Identifies templates with zero view assignments and zero default type references. |
| **View Filters** | Identifies graphic filters unassigned across all views and view templates. |
| **Views Not on Sheets** | Identifies printable views and schedules with no placed viewport on any sheet. |
| **Empty Sheets** | Identifies sheets containing no placed views or schedules. Active sheets are protected. |
| **CAD Imports** | Identifies embedded DWG/DXF import instances. Linked CAD files are locked. |
| **Families & Types** | Identifies loadable families and types with zero placed instances. |
| **Spatial Elements** | Identifies unplaced rooms, spaces, and areas, as well as zero-area rooms. |
| **Export Excel / CSV** | Saves a full audit report of all candidates and protection reasons to a spreadsheet. |
| **DELETE Confirmation** | Safety input requiring the exact word `DELETE` before deletion can proceed. |
| **Delete selected** | Executes verified item-by-item deletions. |

## Safety & Undo

- **Everything Unticked by Default:** Model Cleanup never selects or purges items automatically; every deletion requires an explicit user checkbox.
- **Exact-ID Cascade Protection:** Unlike Revit's native delete command which silently cascades through dependent elements, Model Cleanup compares `Document.Delete` return IDs against the predeclared item ID. If any extra element would be destroyed, the transaction rolls back immediately and skips that item.
- **Single Undo Group:** All verified deletions execute inside a single `TransactionGroup` ("Model Cleanup"). Pressing <kbd>Ctrl</kbd>+<kbd>Z</kbd> in Revit restores every deleted element in a single Undo step.
- **Protected Elements:** Active views, open sheets, workshared elements owned by other team members, system families, in-place families, and families used through type parameters (such as level/grid heads or view titles) are strictly locked from deletion.

## Notes & limits

- **"Not on a Sheet" vs Disuse:** A view not placed on a sheet is not necessarily obsolete; it may be an active working view, 3D coordination view, or template setup. Always review ticked views before deleting.
- **Family Type References:** Families referenced through Type Parameters (profiles, section tags, callout heads, grid heads) are excluded from candidate lists to prevent Revit from resetting symbol references to defaults.
- **Workshared Models:** In workshared models, elements checked out by other users are skipped and reported in the completion log.
