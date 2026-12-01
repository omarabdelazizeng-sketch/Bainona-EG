# Project Parameters v1 — 1.0.0.0, pending test

One modal workspace in Parameters, after Data Link. Browse project bindings by
name, kind, data type, parameter group, instance/type, vary flag and categories.
Search and four filters reduce the grid. Tick rows for bulk category additions;
select a row for its category checklist. Blue tint identifies staged changes.
Committed categories are locked because removing bindings can delete values.

**Write scope.** Add categories by union only. Preserve the original definition,
parameter group, binding kind and vary flag. Create shared project parameters
from existing definitions in a read-only SP file, identified by GUID. New
definitions can choose group, instance/type, categories and instance vary flag.
Unsupported vary settings fail that parameter transaction rather than silently
downgrading the request. No existing parameter metadata is editable in v1.

**Architecture.** `project_params_logic.py` owns detached rows, validation,
plans and `xlsx_core` round trips. `project_params.py` contains the minimal
Batch SP Import scan and SP-file restore approach; importing the existing tool
would load its entry-point dependencies. No dependency on `sp_file_logic`.
`pp_window.py`/`ProjectParamsUI.xaml` use OABaseWindow and Field Atlas Blue.
Window handlers stage detached data and close; `script.py` performs every
document write and SP-setting switch after ShowDialog returns, then reopens.

**Apply.** Revalidate against current bindings, all loaded ParameterElements,
allowed category ids and re-read SP definitions. Refuse duplicate GUIDs, name
collisions, incompatible metadata and non-bindable categories. Check document
and parameter worksharing state; Revit's transaction remains the final authority
on ownership. One TransactionGroup named Project Parameters, one Transaction
per parameter; independent failures continue. Verify within each transaction,
after its checked commit and after checked group assimilation. Mismatch after a
row commit rolls back the whole group. Pending stops immediately, retains the
unresolved transaction references and makes no further API calls or UI reopen.
Count only final verified changes. No automatic save, sync or relinquish.

**Excel.** Export committed project rows, with a project identity in hidden
metadata. `Categories` accepts semicolon-separated exact Revit category names.
Existing columns are immutable. Omitted rows/categories mean no removal. New
shared rows must provide `guid:<GUID>`, matching Name/GUID/Data Type, group,
binding, vary, categories and SP File; source group is informational. The SP
file must remain available on import and Apply. Reject a foreign project's
workbook or duplicate/ambiguous identities. Import only previews; Stage preview
and Apply are separate explicit actions. Workbook styles are guidance rather
than Excel protection; import validates the actual values.

**Verification.** Offline tests cover Arabic names, leading zeros, blanks,
identity, union-only behavior, invalid categories, source changes, failed and
Pending commits and setting restoration. Render main/creation/preview states in
both themes; inspect the PNGs. Live acceptance remains required in Revit 2025,
with group-overload smoke tests in 2022/23 and 2026. See the tool's TEST_CASES.md.

**Later:** remove parameter; remove categories; instance ↔ type conversion;
rename project parameters. These require separate design for stored-value
preservation and owner review. Shared parameter renaming stays governed by the
authoritative shared definition file.
