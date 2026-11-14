# TEST_CASES — Standards Manager

Tool version under test: 1.2.0.0

## How-To cases (v1.2.0.0)

### Open and pick the source
1. Click Standards Manager, then choose one office-standards source file.
   Expected: the modeless window opens, the checklist shows all 12 standards, and Revit stays usable behind it.
2. Tick Line Weights, add one target project, and leave the rest unticked.
   Expected: the target appears in the list with its file name.

### Happy path
3. Click Run with one target.
   Expected: the target opens, the Transfer Project Standards dialog is driven automatically (Check None, then only Line Weights ticked, then OK), the file is saved or synced and closed, and the report says it succeeded.
4. Open the target afterwards and check Line Weights.
   Expected: the line weights match the source file.

### Several targets
5. Add two target projects with Object Styles ticked and click Run.
   Expected: both files are processed one after the other, each with its own success line.

### Cancel path
6. Click Run with two targets, then close the window while the first file is still processing.
   Expected: the current file finishes or is closed cleanly, and no second file is opened.

### Empty or failure path
7. Click Run with no standards ticked.
   Expected: nothing is opened and nothing is changed. The tool says no standards are selected.
8. Make the Transfer dialog differ from the ticked set (for example, a row the catalog does not know) so the watcher cannot verify it.
   Expected: the automation cancels the dialog instead of clicking OK, and the tool asks for a manual Transfer step for that file. No partial write.
9. Use a workshared target whose central file is unreachable.
   Expected: the tool opens a fresh local copy, and the sync falls back to a local save. The report says so.

### Theme
10. (See the Theme section below.)


## Theme — Field Atlas Blue (pending test, 14.11.2026)

1. Open the tool in Light (default). Header shows the Bainona logo and the title. Buttons are chamfered.
   Expected: grid rows, hover and selection are readable.
2. Dev panel → Theme → Dark, then reopen the tool.
   Expected: same layout as Light. No white boxes, dropdowns or scrollbars.
3. In both themes, open every dropdown and pick a value.
   Expected: the list opens readable and the selected value sticks.
4. In both themes, run the main action: Set Line Weights from the source on one test project and check the result.
   Expected: it does exactly what it did before the theme change. The theme must not change behaviour.


## Audit fixes (pending test, 14.11.2026)

### SM-1: Closing the window cancels the batch and stops watcher
1. Add 3 target files and pick a source standard file.
2. Click Run. While target 1 is being processed, close the window via the title-bar [X] button or Close button. Confirm cancellation.
   Reproduction of old bug: In v1.2.0.0, closing the window only called `Close()`. The handler and watcher thread continued running in the background due to `__persistentengine__ = True`, opening, transferring standards, and syncing targets 2 and 3 into Revit without an open window.
   Expected: Closed event sets `cancel_requested`, cancels the watcher thread, discards/abandons target 1 without saving, and stops the batch immediately. Targets 2 and 3 are never opened, transferred, or synced.

### SM-2: Target already open in Revit session is skipped
1. Open `TargetProject.rvt` in Revit and make some unsaved changes in a view.
2. Open Standards Manager, pick an office standard source file, add `TargetProject.rvt` as a target, and click Run.
   Reproduction of old bug: In v1.2.0.0, the handler never checked `app.Documents`. It reused the already-open document, pushed standards, and either saved/synced user's unsaved edits prematurely or discarded them if skipped/stopped, then closed the user's document.
   Expected: The handler checks `app.Documents` by full path before opening. `TargetProject.rvt` is skipped with row reading "Skipped -- already open in Revit; close it and run again". The document is never saved, never closed, and user edits remain intact.

### SM-3: Source document can never be a target
1. Add `ProjectA.rvt` and `ProjectB.rvt` as target projects.
2. Click Browse Source and choose `ProjectA.rvt`.
   Reproduction of old bug: In v1.2.0.0, source filtering was only performed when adding targets, not when setting or changing the source. If targets were added first, `ProjectA.rvt` remained in the target list. When Run was clicked, the tool could open the source as a target and overwrite it.
   Expected: Browsing to `ProjectA.rvt` immediately removes it from the targets list. Validation at Run and handler Start also strips any target matching the source path. Furthermore, the automation Copy-from picker strictly requires an exact name match even when the dropdown has only 1 item.

### SM-4: Copy-from exact match and read-back verification
1. Open `Office_Standards.rvt` and `Office_Standards_Backup.rvt` in Revit. Set `Office_Standards.rvt` as the source standard.
2. Run Standards Manager on a target project.
   Reproduction of old bug: In v1.2.0.0, `lw_automation.py` performed a substring search (`self._source_noext in _name(it).lower()`) and picked the first match, which could select `Office_Standards_Backup.rvt`. Additionally, after invoking `Select()`, it never verified the selection state or read back the selected name.
   Expected: Automation matches the source by exact name (`Office_Standards.rvt` or `Office_Standards`), rejects substring mismatches, reads back the selection from the ComboBox or SelectionItem, and verifies it matches the source before continuing. If verification fails, it cancels the dialog and drops into manual mode.

### SM-5: Duplicate Types prompt handled via Overwrite
1. Pick a source standard containing types (e.g. Wall Types or Materials) that already exist in the target project.
2. Click Run. When Revit displays the "Duplicate Types" prompt:
   Reproduction of old bug: In v1.2.0.0, the watcher looked for an "OK" button on desktop-level windows. Revit's Duplicate Types dialog does not have an OK button (it has "Overwrite", "New Only", and "Cancel"). The prompt remained unhandled on screen, and if closed manually by the user or if the TPS dialog closed, the row was prematurely marked "Done".
   Expected: The watcher searches for the Duplicate Types prompt among child windows of the TPS dialog and process windows, finds the real "Overwrite" button, and invokes it. A row reads "Done" only after the TPS dialog has closed AND the Duplicate Types prompt was answered. If the prompt cannot be answered, the row is marked as an error.

### SM-6: Stop button finishes current file normally and does not share slot with watcher
1. Add 3 target files and click Run.
2. While target 1 is actively transferring, click Stop.
   Reproduction of old bug: In v1.2.0.0, Stop wrote `'stop'` to the shared `handler.pending_action` slot, racing the watcher's `'transfer_done'`. When Stop executed, `_on_stop` called `_discard_current()`, discarding a successfully transferred file despite the user prompt promising to finish the current file.
   Expected: Stop sets `handler.stop_requested = True` in its own flag without touching the watcher's action slot. Target 1 finishes its transfer and save/sync normally, its row is marked Done, and remaining targets are left untouched.

### SM-7: Watcher only drives dialogs owned by this Revit process
1. Launch two separate Revit instances (Process A and Process B). Open the Transfer Project Standards dialog manually in Process B.
2. In Process A, run Standards Manager on a target file.
   Reproduction of old bug: In v1.2.0.0, `_find_dialog` searched `AutomationElement.RootElement` across the entire Windows desktop without checking process ownership. Process A's watcher could locate and manipulate Process B's Transfer dialog.
   Expected: The watcher checks `ProcessId == my_pid` (matching `Process.GetCurrentProcess().Id`) for all dialog and control lookups. It ignores any dialog belonging to Process B.

### SM-8: CreateNewLocal failure skips with error row and protects central
1. Add a workshared project as a target, but make the local creation path fail (e.g. simulate by pointing to an inaccessible directory or failing `WorksharingUtils.CreateNewLocal`).
   Reproduction of old bug: In v1.2.0.0, when `CreateNewLocal` failed, the handler caught the exception and fell back to `open_path = path`. It opened the central model directly, and subsequently attempted to synchronize into it.
   Expected: When `CreateNewLocal` fails, the tool catches the error, marks the row with State='error' and Status='Skipped -- could not create local copy: ...', increments errors count, and does NOT open or sync the central model directly.
