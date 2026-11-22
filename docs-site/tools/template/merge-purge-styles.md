# Merge & Purge Styles

Merge duplicate graphic and annotation styles and purge unreferenced styles across text, dimensions, filled regions, line styles, line patterns, and fill patterns. Consolidate divergent styles into chosen office standards with verified user reassignments and strict deletion protection.

!!! info "At a glance"
    - **Ribbon:** Bainona → Template → Merge & Purge Styles
    - **Use it to:** merge duplicate styles, reassign elements to replacement styles, and delete unused text, dimension, filled region, line, and pattern styles
    - **Revit:** 2022 – 2026

!!! warning "Pending live Revit verification"
    This tool was implemented overnight (v1.0.0.0) and passed all offline unit test suites and XAML renders. Live verification in Autodesk Revit is pending. Always test style merging and purging on a detached or disposable project copy first.

## What it does

Over the course of a project—especially when copying details between models or importing CAD drawings—dozens of redundant or slightly mismatched styles accumulate (e.g. `Arial 2.5mm`, `Arial 2.5 mm`, `Arial 2.5mm_1`). Manually finding every element using an obsolete style to change it before deleting the style in Revit is tedious and risky.

Merge & Purge Styles automates style consolidation across six distinct style kinds:

- **Six Supported Style Kinds:**
    - **Text Note Types:** Scans all project `TextNote` instances and swaps their type safely.
    - **Dimension Types:** Scans all project `Dimension` instances and swaps to matching dimension styles (enforcing identical `StyleType`, e.g. Linear, Angular, Radial).
    - **Filled Region Types:** Scans all project `FilledRegion` instances and replaces their type.
    - **Line Styles:** Scans all model and detail curves across all views. Built-in and bracketed system line styles (`<Beyond>`, `<Centerline>`) are protected; user-created subcategories under `OST_Lines` can be merged and purged.
    - **Line Patterns:** Scans category and subcategory Projection and Cut slots. Unscanned view filter or family-internal uses safely fall back to Solid linework on deletion.
    - **Fill Patterns:** Scans filled region foreground/background slots and material surface/cut pattern slots. Enforces separation between Drafting and Model patterns.
- **Suggested Duplicate Groups:** Clusters styles by normalized names or identical graphic definitions into suggested duplicate groups. Groups are recommendations only; Merge & Purge never performs automatic merges without explicit user direction.
- **Two-Pass Safe Reassignment:** Reassigns all model elements to the selected replacement style, regenerates the document, verifies that the source style has zero remaining users, and only then deletes the obsolete source style.
- **Two-Click Inline Confirmation:** Requires two explicit clicks to execute destructive merges and purges, avoiding accidental button clicks.

## When to use it

- Cleaning up project templates or archiving milestone models to remove bloated, duplicate styles.
- Standardizing font styles across a model (e.g. merging stray `Times New Roman` or `Calibri` text types into standard `Arial 2.5mm`).
- Eliminating duplicate dimension styles with slightly differing tick marks or text sizes.
- Purging unused line patterns and fill patterns imported from consultant CAD backgrounds.

## Step by step

1. Open **Bainona → Template → Merge & Purge Styles**.
2. Select the **Style Kind** from the top selector:
    - *Text Note Types*, *Dimension Types*, *Filled Region Types*, *Line Styles*, *Line Patterns*, or *Fill Patterns*.
3. Inspect the style table:
    - Styles are listed with their Name, User Count, and detected Duplicate Group.
    - Filter by name or toggle **Duplicates only** or **Unused only**.
4. Configure style merges:
    - For any style you want to eliminate, open the **Replace with** dropdown on its row and select the master style that should replace it.
    - All elements currently referencing the source style will be migrated to the replacement style.
5. Configure style purges:
    - For styles with **0 users**, tick the **Purge** checkbox to queue them for direct deletion.
6. Review the staged plan:
    - The lower panel displays a summary of planned actions: number of elements to reassign and number of styles to delete.
    - If staging line pattern deletions, an inline warning notes that unscanned view filter overrides will fall back to Solid lines.
7. Execute:
    - Click **Apply Actions** once: the button switches to `BrandDangerButton` styling and asks for confirmation.
    - Click a second time to confirm.
    - Merge & Purge executes each source reassignment and deletion in sequence.
    - Review the per-source completion report in the pyRevit output window.

## Options

| Option / Control | Panel | Description |
|:---|:---|:---|
| **Style Kind** | Top Selector | `Text Note Types`, `Dimension Types`, `Filled Region Types`, `Line Styles`, `Line Patterns`, or `Fill Patterns`. |
| **Search / Filters** | Filter Bar | Search by name; toggle `Duplicates only` or `Unused only`. |
| **Replace with** | Style Row | Dropdown to choose the destination replacement style for a source style. |
| **Purge Checkbox** | Style Row | Queues zero-use styles for deletion. |
| **Staged Plan** | Lower Panel | Summary of pending style reassignments and deletions. |
| **Apply Actions** | Footer | Two-click button to confirm and execute style merging and purging. |

## Safety & Undo

- **Zero-Use Verification Before Deletion:** A source style is deleted only after all its elements have been reassigned, the document has regenerated, and a fresh recount confirms that the source style has exactly zero users.
- **Rollback on Unexpected Dependents:** If Revit's `Document.Delete` attempts to cascade-delete unpredicted dependent elements, that specific source deletion is rolled back immediately without affecting other independent style operations.
- **Single Undo Step:** All merges and deletions execute inside a single parent `TransactionGroup` ("Merge & Purge Styles") with one sub-transaction per source. Pressing <kbd>Ctrl</kbd>+<kbd>Z</kbd> reverses the entire consolidation run in one step.
- **Built-in Style Protection:** Negative Element IDs, bracketed built-in styles (`<Thin Lines>`, `<Wide Lines>`), and system default types cannot be deleted or selected as source purge targets.
- **Worksharing Protection:** Before modifying elements or deleting styles, the tool checks worksharing checkout status. If an element or style is owned by another user, that source is skipped and reported cleanly.

## Notes & limits

- **Dimension Style Types:** Dimension styles can only be merged with replacement styles of the same geometric type (e.g. Linear Dimension types can only merge into Linear Dimension types; Angular into Angular).
- **Pattern Scoping:** Reference counts for Line Patterns and Fill Patterns count category, subcategory, material, and filled region definition slots. Direct view filter overrides and pattern references embedded inside family definitions are not scanned.
