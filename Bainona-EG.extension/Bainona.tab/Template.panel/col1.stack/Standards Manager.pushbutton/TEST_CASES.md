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
