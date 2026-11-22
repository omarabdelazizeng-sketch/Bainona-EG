# Workset Rules

Assign Revit model elements to user worksets automatically based on ordered, rule-based criteria—including category, family and type wildcard patterns, level, and parameter conditions. Preview every reassignment before writing, with automatic safeguards that protect elements in groups or owned by other users.

!!! info "At a glance"
    - **Ribbon:** Bainona → Coordination → Workset Rules
    - **Use it to:** automatically assign elements to user worksets by category, name patterns, level, and parameters with live preview
    - **Revit:** 2021 – 2026

!!! warning "Pending live Revit verification"
    This tool was implemented overnight (v1.0.0.0) and passed all offline unit test suites and XAML renders. Live verification in Autodesk Revit is pending. Always run a Preview first and test on a detached or test copy of your workshared model.

## What it does

In large multidisciplinary Revit projects, keeping model elements on their correct user worksets is critical for team coordination, file open speeds, and view visibility. Manual workset reassignment is tedious and error-prone, resulting in architectural walls ending up on MEP worksets or newly modeled equipment staying on default `Workset1`.

Workset Rules provides an automated, rule-based workset organizer:

- **Ordered Rule Evaluation:** Rules are evaluated from top to bottom; the **first matching enabled rule wins**.
- **Multi-Factor Criteria:** Match elements by:
    - **Category:** Specific Revit model categories (e.g. *Doors*, *Walls*, *Structural Framing*).
    - **Family Name Pattern:** Wildcard matching using `*` (any characters) and `?` (single character) (e.g. `*Double*`, `*Glazed*`).
    - **Type Name Pattern:** Wildcard matching against family type names.
    - **Level:** Filter elements placed on or associated with specific levels.
    - **Parameter Conditions:** Match elements where a parameter *equals*, *contains*, *starts with*, or *ends with* a specific value.
- **Smart Candidate Detection:** Elements that already reside on their target workset are excluded from processing, preventing unnecessary model dirtiness.
- **Preview Before Writing:** Review every candidate element, its current workset, target workset, and matching rule name before any changes are committed.
- **Automated Workset Creation:** Optionally create missing target user worksets automatically if they do not yet exist in the model.
- **JSON Rule Sets:** Save and share rule sets (e.g. "Architectural Standards", "Structural Worksets", "MEP Disciplines") across your office via JSON files stored in `%APPDATA%\Bainona\workset_rules\`.

## When to use it

- Running weekly or pre-milestone model maintenance audits to ensure all elements reside on standardized worksets.
- Reassigning elements after importing or copying components from another Revit project.
- Moving all elements of a specific category (e.g. all Doors and Windows) to dedicated worksets.
- Sorting elements into phase-specific or building-specific worksets based on parameter conditions.
- Enforcing corporate BIM Execution Plan (BEP) workset allocation guidelines.

## Step by step

1. Open a workshared Revit model and navigate to **Bainona → Coordination → Workset Rules**. (If the model is not workshared, the tool reports that worksets are not enabled and exits cleanly).
2. Configure your rule hierarchy:
    - Click **+ Add Rule** or **Duplicate** to create a rule. Click to rename it.
    - Arrange rule priority using the **Move Up** and **Move Down** buttons. Remember: *first matching rule wins*.
3. Define rule criteria:
    - **Category:** Choose a target category from the dropdown, or leave blank to match any category.
    - **Family Pattern:** Enter a wildcard pattern (e.g. `*Curtain*` or `Door_Internal_*`).
    - **Type Pattern:** Enter a type pattern (e.g. `09?? x *`).
    - **Level:** Restrict to specific levels, or leave as `(All Levels)`.
    - **Parameter Condition:** Optionally specify a parameter name, comparison operator (*equals*, *contains*), and target value.
    - **Target Workset:** Choose an existing user workset from the dropdown, or type a new workset name.
    - If typing a new workset name, tick **Create missing target workset** to have the tool create it automatically during execution.
4. Set execution scope:
    - Select **Whole Model**, **Active View**, or **Selection**.
5. Run Preview:
    - Click **Preview**. Workset Rules scans the model against the ordered rules and populates the preview table.
    - Review the candidate elements, their current workset, proposed new workset, and the rule that triggered the match. Elements already on the correct workset are automatically excluded.
    - If you modify any rule criteria after previewing, the **Apply** button disables until **Preview** is re-run.
6. Click **Apply**:
    - Workset Rules creates any missing worksets, then moves elements to their target worksets in verified 500-element chunks.
    - Review the execution summary report in the pyRevit output window.

## Options

| Option / Setting | Panel | Description |
|:---|:---|:---|
| **Rule List** | Left Panel | Ordered hierarchy of rules. First matching enabled rule wins. |
| **Category** | Criteria | Revit model category filter. |
| **Family / Type Pattern** | Criteria | Wildcard filter (`*` for multi-character, `?` for single-character). |
| **Level** | Criteria | Associated level filter. |
| **Parameter Condition** | Criteria | Condition filter testing element parameter values. |
| **Target Workset** | Target | Destination user workset for matching elements. |
| **Create missing target** | Target | Automatically creates the target user workset if it does not exist in the model. |
| **Scope** | Footer Bar | `Whole Model`, `Active View`, or `Selection`. |
| **Preview** | Action Bar | Evaluates rules and displays candidate elements without modifying the model. |
| **Apply** | Action Bar | Commits workset assignments to the model in 500-element batches. |

## Safety & Undo

- **Non-Workshared Guard:** Workset Rules immediately detects whether the active model is workshared. In a standalone model, it halts immediately without opening windows or starting transactions.
- **Grouped Elements Protected:** Model elements inside a Model Group (`GroupId != InvalidElementId`) cannot have their worksets changed independently without corrupting the group. Workset Rules automatically detects grouped elements, skips them, and logs their Group ID in the report.
- **Worksharing Ownership Guard:** Elements checked out by another team member (`CheckoutStatus == OwnedByOtherUser`) are skipped safely without halting the batch run.
- **Host-Controlled Elements:** Hosted elements whose workset is locked by their host element (e.g. subcomponents or doors/windows whose workset parameter is read-only) are detected and skipped with an informative log message.
- **Chunked Transactions & Single Undo:** Reassignments execute in 500-element transaction chunks inside a single parent `TransactionGroup` ("Workset Rules"). Pressing <kbd>Ctrl</kbd>+<kbd>Z</kbd> reverses all reassignments across the entire project in one step.
- **Rule Set Persistence:** Rule sets are stored in `%APPDATA%\Bainona\workset_rules\<name>.json` with full support for Arabic and special characters.

## Notes & limits

- **First Match Wins:** Always position specific rules (e.g. double doors with specific parameters) above general rules (e.g. all doors) in the list.
- **Missing Workset Policy:** If a target workset name does not exist and "Create missing target workset" is unticked, matching elements are skipped and reported in the completion log.
- **System Worksets:** Workset Rules assigns elements to user-created worksets only; it does not assign elements to system worksets (Family Worksets, View Worksets, Project Standards).
