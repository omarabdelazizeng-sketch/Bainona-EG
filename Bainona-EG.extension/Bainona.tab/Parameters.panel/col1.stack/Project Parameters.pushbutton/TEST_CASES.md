# Project Parameters — live acceptance (pending test)

Restart Revit completely after installing the new shared modules. Use a saved
test copy, with a shared instance parameter and a non-shared project type
parameter, both holding known values. Record their identities, parameter groups,
binding kinds, vary flags, original categories and sample values before testing.
Do not use the production model for first acceptance.

| ID | Action | Expected evidence |
|---|---|---|
| PP-L01 | Open Parameters → Project Parameters. Search an Arabic/leading-zero name; exercise kind, binding, group and bound-category filters. | Grid matches Revit Project Parameters; kind, data type, group, binding, vary and categories correct. All text and tooltips readable in both themes at minimum window size. |
| PP-L02 | Select the shared parameter, tick one unbound category, Stage category additions → Apply. | Existing categories locked with explanation. Blue row before Apply; after Apply report says Applied. Original GUID, categories, group, binding, vary flag and known values retained; new category bound. Window reopens with status. |
| PP-L03 | Repeat for a non-shared project parameter; also tick both rows and use Add categories. | Stable parameter identity and same kind/group; union on each target; known values retained on both. No instance/type conversion or rename controls. |
| PP-L04 | Record Manage → Shared Parameters file path (also test an empty setting). New from shared parameter file → Browse a different file → choose source group and definitions, instance binding, parameter group, categories, vary → Stage → Apply. | New shared GUID matches the file, requested group/categories/kind/vary verified. Existing user's file setting restored after browse and Apply, including failed reads, failed Insert and cancel/close. SP file bytes unchanged. |
| PP-L05 | Try a duplicate GUID/name; request vary on an unsupported data type, and type binding. | Duplicate refused inline. Vary disabled for type. Unsupported instance vary rolls back only that new parameter; no false success. |
| PP-L06 | Export to Excel. Add `; Floors` to an existing row's Categories. Import → review Excel preview → Stage preview → Apply. | Preview names only added categories, with no model change before Apply. Existing metadata unchanged. Read back category union and original sample values. |
| PP-L07 | Delete a category name or a whole row in Excel; alter Name/Binding/Group/Vary/GUID; import a different project's workbook. | Omissions produce no removals. Metadata changes and foreign workbook refused; no partial staging when any row is invalid. |
| PP-L08 | Add a new Excel row with a new source-file GUID/key, exact Name/Data Type, group/binding/vary/categories and SP File; import and preview. | Source GUID validated; create plan only. File setting restored before window reopens. Stage then Apply creates and verifies the binding. |
| PP-L09 | Add a non-bindable category name to Categories in Excel. | Import refuses it; picker never offers it as a new binding. No transaction starts for the invalid plan. |
| PP-L10 | Induce a normal transaction failure / ownership conflict on one of two requested rows. | Failed row clearly reported; independent writable row applied and counted only after group completion. No automatic save/sync. |
| PP-L11 | Exercise transaction failure processing on a disposable model; use instrumented test if Pending cannot be induced manually. | Pending reports Unresolved, stops the entire batch, no rollback/dispose/read-back/SP switch/next transaction/window reopen after Pending. Resolve Revit failure UI before reopening. Offline fakes cover this branch; not a substitute for live testing. |
| PP-L12 | Apply category additions on 2022/23 and 2026, then undo once. | Legacy enum / modern ForgeTypeId group overload preserves group. One Undo restores the entire successful batch. |

Offline gate and WPF renders do not establish Revit API, data-value retention,
worksharing or failure-processing acceptance. Save/sync stays under user control.
