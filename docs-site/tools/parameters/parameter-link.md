# Parameter Link

Copy or concatenate parameter values from one or more source parameters into a target parameter using saved, reusable rules. Build composite naming strings, combine metadata with custom separators, and verify live preview results before committing changes.

!!! info "At a glance"
    - **Ribbon:** Bainona → Parameters → Parameter Link
    - **Use it to:** compose multi-part parameter strings (e.g. `{Level} - {Category} - {Mark}`), transfer values between parameters, and batch-populate shared parameters
    - **Revit:** 2022 – 2026

!!! warning "Pending live Revit verification"
    This tool was implemented overnight (v1.0.0.0) and passed all offline unit test suites and UI rendering checks. Live verification in Autodesk Revit is pending. Always test rule sets on a detached or disposable project copy first.

## What it does

Parameter Link automates metadata formatting across your Revit model. Instead of manually copying values between parameters or relying on complex Dynamo scripts, Parameter Link evaluates user-defined rules that combine parameter values, fixed text, and delimiters into a designated target parameter.

- **Rule-based Combiner:** Construct rules that assemble any number of parameter parts and text snippets in a chosen order.
- **Smart Delimiters:** Specify an optional separator (e.g. `_` or ` - `) and enable automatic cleanup to drop separators when intermediate parameters are blank.
- **Flexible Targets:** Write to writable **String** or **Integer** parameters. For integer targets, composed text containing digits (including Arabic-Indic numerals `٠-٩`) is automatically parsed into integers.
- **Scope & Mode Awareness:** Evaluate rules across instances or family types, scoped to the whole model, active view, or current Revit selection.
- **Live 20-Row Preview:** Review immediate before-and-after evaluations in the preview table with color-coded status badges (`OK`, `Unchanged`, `Problem`).
- **Rule Set Persistence:** Save, load, export, and import complete rule libraries as JSON files to establish office-wide naming standards.

## When to use it

- Generating composite asset codes, equipment tags, or door/window marks (e.g. combining Building, Level, Room Number, and Sequence).
- Copying built-in parameters (e.g. Level, Comments, Phase) into shared parameters required for IFC export or client COBie schedules.
- Standardizing sheet or view titles by combining discipline codes and sheet numbers.
- Populating integer parameters from numeric text strings.
- Enforcing consistent naming conventions across large multi-disciplinary models.

## Step by step

1. Open **Bainona → Parameters → Parameter Link**.
2. Manage rules in the left-hand panel:
    - Click **+ New Rule** or **Duplicate** to create a rule. Click a rule name to edit it inline.
    - Set the row mode to **Instances** or **Types**.
    - Choose the target **Scope**: *Whole model*, *Active view*, or *Current selection*.
3. Select target categories:
    - In the categories list, tick the categories to which this rule applies (e.g. Doors, Rooms, Mechanical Equipment).
4. Build composite parts:
    - Click **+ Param** to insert a source parameter, or **+ Text** to insert static text.
    - Select each item in the parts list to configure its parameter name or literal string.
    - Use the **Up** and **Down** buttons to rearrange the sequence of parts.
    - Under **Separator**, enter a delimiter (e.g. ` - ` or `.`).
    - Tick **Drop empty parts and their separator** to prevent stray punctuation if a source parameter has no value.
5. Choose a target parameter:
    - In the **Target parameter** dropdown, choose a writable parameter belonging to the selected categories.
    - If targeting an **Integer** parameter, ensure the composed value evaluates to a whole number.
    - If targeting a **Type** parameter, note the inline warning banner: *"⚠️ Type target: every instance of this type gets the same value"*.
6. Review the live preview:
    - The preview table displays the first 20 matching elements with their **Current Value**, calculated **New Value**, and evaluation **Status**.
    - `OK` (green): value will be updated.
    - `Unchanged` (muted): current value matches the calculated result; no write needed.
    - `Problem` (red): target is read-only, integer parsing failed, or target parameter is absent.
7. Execute rules:
    - Tick one or more rules in the left-hand list.
    - Click **Run ticked rules**. The window closes while transactions execute safely in Revit.
    - Review the markdown execution report in the pyRevit output window.
    - The window reopens automatically with a summary status line reporting written, unchanged, skipped, and problem counts.

## Options

| Option / Control | Panel Location | Description |
|:---|:---|:---|
| **Mode** | Rule Settings | `Instances` (evaluates placed elements) or `Types` (evaluates family type parameters). |
| **Scope** | Rule Settings | `Whole model`, `Active view`, or `Current selection`. Limits which elements are evaluated. |
| **Parts List** | Rule Builder | Ordered list of parameter references (`[Param]`) and literal strings (`[Text]`). |
| **Separator** | Rule Builder | String placed between consecutive parts (e.g. `-`, `/`, `_`). |
| **Drop empty parts** | Rule Builder | Omit separator and part when a parameter evaluates to empty or whitespace. |
| **Target Parameter** | Target Panel | Destination writable String or Integer parameter. |
| **Rule Sets** | Header Bar | Dropdown to switch, save, export, or import JSON rule sets from `%APPDATA%\Bainona\parameter_link\rules\`. |
| **Run ticked rules** | Footer | Executes all checked rules sequentially across target elements. |

## Safety & Undo

- **No Fuzzy Lookups:** Parameter Link resolves parameters strictly by built-in parameter ID, shared parameter GUID, or internal ParameterElement definition. It never relies on ambiguous name-based lookups (`LookupParameter`).
- **Read-Back Verification:** Every value written to Revit is read back immediately after assignment to confirm document persistence before counting it as a successful write.
- **Unchanged Cells Ignored:** Elements whose target parameter already matches the evaluated value are skipped without dirtying the model or creating unnecessary transaction overhead.
- **Worksharing Protection:** Before writing, Parameter Link queries `WorksharingUtils.GetCheckoutStatus`. Elements owned by another user are skipped and listed in the pyRevit output report under "Skipped Elements".
- **Transactional Chunks & Single Undo:** The execution run is enclosed in a single parent `TransactionGroup` ("Parameter Link") with sub-transactions batched every 100 elements. Pressing <kbd>Ctrl</kbd>+<kbd>Z</kbd> reverts all rule changes in a single Undo step.

## Notes & limits

- **Target Types:** Supported targets are String (Text) and Integer parameters. Double (Length, Area, Volume, Angle) target parameters are not supported in v1; to record geometric values into text or double parameters, use [Parameter Extractor](parameter-extractor.md).
- **Linked Models:** Parameter Link evaluates elements in the active host project only.
- **Formula-Driven Parameters:** Parameters controlled by Revit family formulas or global parameter bindings cannot be written to and will be flagged as problems in the preview.
