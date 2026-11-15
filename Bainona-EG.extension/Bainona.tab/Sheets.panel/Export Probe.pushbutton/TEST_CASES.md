# Export Probe (temporary Sheet Studio P0)

1. Reload pyRevit on the checkout containing this button. Open a real project in
   Revit 2023 with at least 20 real sheets, at least two title-block paper sizes,
   a floor plan, an orthographic 3D view and a regular schedule. A perspective
   view is optional. Save any work yourself before starting if desired.
2. Click **Bainona > Sheets > Export Probe** once. No source selection or export
   confirmation is required. Leave Revit alone until the final summary appears;
   the timing tests export up to 200 sheets twice and may take several minutes.
3. Explorer opens `%USERPROFILE%\Desktop\SheetStudio_P0\yyyyMMdd-HHmmss\`.
   Send that run folder's **report.md** back; retain **report.json** and the test
   subfolders for checking actual files, companions and PDF page dimensions.
4. Check the first output lines identify version `1.0.0.0 (pending test)` and the
   absolute script path. Missing sources/exporters must be reported as skipped.
   X1 normally reports an expected no-transaction exception; F1 records the
   observed DWF behavior without opening a transaction.
5. For each X2 test, inspect `rollback_return`, `transaction_status`, and
   `doc_is_modified_before` / `doc_is_modified_after`: both transaction statuses
   must be `RolledBack`, with the modified flag unchanged. Any unresolved state
   must be prominent and stop later exports. No model save or sync is performed.

PDF sizes are raw `/MediaBox` occurrences in byte order, not a full PDF page-tree
interpretation. Missing, inherited, compressed or indirect boxes and page rotation
require checking the retained PDF manually. Perspective views are inventoried;
the requested export tests use the sheet, floor plan, orthographic 3D and schedule.

Offline gate: `python dev-scripts/validate.py`. Revit export behavior remains
**pending test** until the owner runs this button. Remove the bundle after P0.
