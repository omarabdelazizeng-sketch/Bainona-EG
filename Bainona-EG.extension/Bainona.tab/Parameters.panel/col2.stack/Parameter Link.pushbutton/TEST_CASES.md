# Parameter Link

Version 1.0.0.0 — pending test, 21.11.2026.

Offline checks do not establish Revit acceptance. Run the following test cases in a test copy of a workshared model, preferably Revit 2025, then verify in Revit 2022–2026.

| ID | Revit steps | Expected result |
|---|---|---|
| PL01 | Reload pyRevit; find Parameters panel → Parameter Link beside Data Link. Click the button. | Tool opens modal window. Version (1.0.0.0), date, and path are printed to pyRevit output. Header displays Field Atlas Blue styling with logo, title and close button. |
| PL02 | Create, duplicate, and delete rules in the left list. Rename a rule inline. | Rules list updates immediately. Duplicated rule appends "(Copy)". Renamed rule preserves its new name across selection changes. Delete removes the rule and selects the previous one. |
| PL03 | Switch rows mode between Instances and Types. | Categories list updates with counts for the chosen mode. Parameters combo updates accordingly. Changing modes resets incompatible parts. |
| PL04 | Select multiple categories (e.g. Doors, Rooms). Add parameter parts and text parts to the rule. Set a separator (e.g. " - ") and toggle "Drop empty parts and their separator". | Parts list displays items in order with [Param] and [Text] tags. Up/Down buttons reorder parts. Live preview updates immediately showing composed string for the first 20 rows. Empty parts are dropped when checkbox is ticked. |
| PL05 | Choose a String target parameter (e.g. Comments). Review Live Preview. | Target combo lists only writable String or Integer parameters. Live preview displays Current Value, New Value, and Status (OK if different, Unchanged if identical). Status is green for OK and muted for Unchanged. |
| PL06 | Choose an Integer target parameter (e.g. Mark or a numeric shared parameter). Feed text vs whole number parts. | If composed value is a whole number (e.g. "42", Arabic "٤٢"), preview status shows OK. If composed text contains non-integer characters or decimals ("12.5", "ABC"), preview status shows Problem with a red warning. |
| PL07 | Select a Type parameter as target (e.g. Type Comments). | Inline warning banner appears: "⚠ Type target: every instance of this type gets the same value." |
| PL08 | Change Scope: Whole model, Active view, Current selection. | Category counts and preview rows refresh based on the active scope. Active view uses elements visible in view. Current selection uses selected elements in Revit. |
| PL09 | Save rule set. Create a New rule set, save under a different name. Switch between rule sets using the dropdown. | Rule sets are saved to `%APPDATA%\Bainona\parameter_link\rules\`. Switching rule sets loads all rules and configuration. Last used rule set is remembered across sessions. |
| PL10 | Export rule set to JSON. Delete the rule set. Import from the exported JSON (append mode and replace mode). | Export saves valid UTF-8 JSON. Import restores rules cleanly, avoiding duplicate names by appending incrementing numbers. |
| PL11 | Tick two rules with String targets. Click "Run ticked rules". | Window closes. script.py opens a single TransactionGroup "Parameter Link" with 100-element transactions. Target parameters are resolved strictly by key (no LookupParameter). Values are Set, committed, read back and verified. PyRevit output prints markdown table with Written, Unchanged, Skipped, and Problems count. |
| PL12 | Verify modal reopen loop: review the summary in pyRevit output and the reopened window. | Window reopens automatically after the run displaying summary: "Run finished: N written, N unchanged, N skipped, N problems." |
| PL13 | Test elements owned by another user in a workshared model. | Worksharing checkout status is checked (`WorksharingUtils.GetCheckoutStatus`). Elements owned by others are skipped without crashing; report lists them under Skipped with reason "Owned by other user". |
| PL14 | Test read-only parameters or unsupported targets. | Read-only parameters are detected and skipped; Double targets produce problem "use a text target". All skipped items and problems are reported in the output table. |
| PL15 | Dev panel → Theme → Dark, then reopen Parameter Link. | Window opens in dark theme. Field Atlas Blue dark colors apply across all surfaces, buttons, text blocks and preview grid. Text is crisp and readable; no white boxes or outline glitches. |

## Offline Evidence

- `test_parameter_link_logic.py`: Validates rule schema normalisation, CPython/IronPython compatibility, compose() with String, Integer, Double, Arabic/Unicode digits, read-only and missing parameters, preview() statuses, and atomic rule set persistence (save, load, list, import, export, delete).
- `render_xaml.ps1`: Verified `ParameterLinkUI.xaml` renders cleanly in both light and dark themes (1240x760) into `docs/mockups/parameter-link/renders/`.
- `test_chamfer_buttons.ps1` and `test_render_all_xaml.ps1`: Automated tests pass cleanly.
