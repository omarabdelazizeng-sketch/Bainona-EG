# Sheet Studio P1b implementation handoff

Date: 2026-11-15. Branch: `feature/sheet-studio-p1b`, unchanged.
No commit, Revit execution, Save, Sync or coordinate operation was performed.
Tool version remains **1.0.0.0**; extension version is **1.43.0**.

## Scope delivered

| ID | Implementation | Main files |
|---|---|---|
| E1 | Detached inline staging by sheet id and built-in/GUID/document parameter key; per-cell tint; Apply/Clear and discard guard | `ss_window.py`, `SheetStudioUI.xaml` |
| E2 | Number/name input validation and final-number collisions across all sheets/placeholders, scoped by collection element id | `sheet_studio_logic.py`, `name_tokens.py` |
| E3 | Ownership/stale checks, atomic two-pass renumber, independent sheet subtransactions, verified commits/readback and result strip | `ss_actions.py`, `script.py` |
| E4 | Three-mode Modify Names dialog, literal tokens and counters, complete projected-document conflict preview | `ss_dialogs.py`, `ModifyNamesUI.xaml`, `name_tokens.py` |
| E5 | Scrollable deletion consequences, active-view switch outside transactions, ownership checks and cascade protection | `DeleteSheetsUI.xaml`, `ss_dialogs.py`, `ss_actions.py` |
| E6 | Loaded-type menu stages a type-id change; all title-block instances on a sheet change together | `sheet_data.py`, `ss_window.py`, `ss_actions.py` |
| E7 | 1–10 copies, three view modes, option flags and new-sheet ticks; unchanged engine reused through adapter | `DuplicateUI.xaml`, `ss_dialogs.py`, `ss_actions.py`, `script.py` |
| E8 | Ctrl+D, fill/clear/copy/paste menu, quoted Excel column parsing and all-or-nothing paste destination validation | `ss_window.py`, `sheet_studio_logic.py` |
| E9 | Read-only loader closure adds missing parameter values without closing the window | `script.py`, `sheet_data.py`, `ss_window.py` |
| E10 | Named constructor timers, deferred tabs, one initial population/layout pass and one validation per bulk edit | `ss_window.py` |
| E11 | Implemented toolbar actions enabled; New Sheets, Add to Set and Excel actions remain Coming soon | `SheetStudioUI.xaml` |

Bundle files are under `Bainona-EG.extension/Bainona.tab/Sheets.panel/Sheet Studio.pushbutton/`;
shared modules are under `Bainona-EG.extension/lib/bainona/`.
The detailed E1–E11 live matrix is in the bundle's `TEST_CASES.md`.

## Validation evidence

`python dev-scripts/run_checks.py`: **12 passed, 0 failed**, including repository
validation, all registered Python suites, shared button outlines and tool XAML rendering.

Sheet Studio suites: **109 cases** (32 display/collector/handler, 33 validation/clipboard,
27 token, 17 backend transaction tests). Backend tests use a fake Revit transaction
model; they verify control flow and failure isolation, not native Revit behavior.

The three new dialogs were also rendered in both light and dark themes. These
renders check WPF structure and layout; they do not execute IronPython handlers.
Post-write XAML review covers `SheetStudioUI.xaml`, `ModifyNamesUI.xaml`,
`DuplicateUI.xaml` and `DeleteSheetsUI.xaml` with no remaining findings.

The existing Sheet Manager, `bec_sheet_engine.py` and `bec_sheet_csv.py` are unchanged.

## Live testing order

Restart Revit completely because shared library imports are cached. The script
still invokes `main()` at top level, so Claude's ExternalEvent harness can drive it.
All native model changes run after `ShowDialog()` returns. Callback reads inside
Columns/Group by return plain values and never open transactions.

1. `ViewSheet.SheetNumber`: swap two numbers, force a final assignment failure,
   verify both revert and no `SS-TMP-` value survives. Repeat with placeholders
   and equal numbers in different `SheetCollectionId` scopes.
2. `Transaction.Commit`, `SubTransaction.Commit`, `TransactionGroup.Assimilate`
   through the shared checked helpers; force native rollback and Pending.
   Pending/unconfirmed rollback stops the loop without opening another dialog.
3. `WorksharingUtils.GetCheckoutStatus`, `GetWorksharingTooltipInfo`,
   `GetModelUpdatesStatus`, `Workset.Owner`: verify an Ahmed-owned sheet or title
   block is skipped while independent rows commit. Ownership reads use Revit's
   local cache; native write failure remains the final guard.
4. `Parameter.SetValueString`, `Parameter.ClearValue`, `UnitFormatUtils.TryParse`:
   test project units, localized values, equivalent numeric text, actual yes/no
   specs and unsupported blanks. SetValueString handles user-entered doubles.
   Exact double-to-double title-block cloning transfers the known internal value
   with `Set(AsDouble())` and verifies it; it never reinterprets that number as user text.
5. `Element.ChangeTypeId`: zero/one/several title-block instances, replacement-id
   return value, invalid type and owned instance, with post-commit verification.
6. `UIDocument.ActiveView`, `Document.Delete`: active target sheet, no safe view,
   owned dependent elements/saved sets, and preservation of placed view/schedule
   definitions. No transaction is open during the active-view switch.
7. `View.CanViewBeDuplicated`, `View.Duplicate`, `Viewport.Create`,
   `ScheduleSheetInstance.Create`, `ViewSheet.SetAdditionalRevisionIds`,
   `ViewSheet.SheetCollectionId` setter: exercise each duplicate option and Undo.
8. WPF `DataGridTemplateColumn` first-character/F2/double-click behavior,
   `CellEditEnding`/`CommitEdit`/`CancelEdit` ordering, cell selection after repaint,
   and modal callback reads. Esc must cancel an editor before it can close the window.

The number authoring rule follows the existing Sheet Manager precedent and
[Autodesk's SheetNumber API contract](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/5f9129ba-b323-c55d-e27e-46d88bec503b.htm).
Edited numbers reject control characters; existing legacy U+001F values remain
raw and visibly flagged until explicitly edited. Staged number finals are trimmed
consistently in preview validation and the two-pass writer.

## Profiling and limits

With `BAINONA_SHEET_STUDIO_DEBUG=1`, record these constructor timings in milliseconds:
`row_objects_ms`, `xaml_load_ms`, `theme_merge_ms`, `grid_columns_ms`, `geometry_ms`,
`filter_build_ms`, `row_filter_sort_ms`, `layout_restore_ms`, `total_ms`.
Snapshot timings are printed separately. No numerical Revit speedup was measured.

| Step | Work removed or deferred |
|---|---|
| Saved Placeholders/Revisions reopening | Initial sort/populate and layout passes: 2 → 1 each |
| Nonvisible Placeholders/Revisions/Export | Initial dynamic build: 0 until visited; built content reused |
| Row projection | Iterate loaded parameter keys instead of every chooser definition |
| Bulk fill/paste/name changes | Full validation/repaint: once per action instead of once per row |
| Adding an unloaded column | Full window reconstruction: 1 → 0; only missing values load |
| XAML load / theme merge / initial filter build | One each; no measured millisecond reduction claimed |

Conditional limits are surfaced in the result details:

- Revit can represent an unset numeric value only for suitable parameters.
  Unsupported numeric clears fail the sheet row and stay staged; they never become zero.
- The unchanged duplicate engine creates the first source title-block type.
  Multiple-title-block sources with value copying enabled are skipped explicitly;
  with that option disabled the result notes that only the first type was copied.
- A failed duplication rolls back that copy, including newly created views.
  Unsupported view modes do not silently fall back to another mode.
- A changed model baseline leaves retried cells red and Apply disabled until the
  user explicitly reviews/re-edits or clears them. Staged values are never persisted to disk.
