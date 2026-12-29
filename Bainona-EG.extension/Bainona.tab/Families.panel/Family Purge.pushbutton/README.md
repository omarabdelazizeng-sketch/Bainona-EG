# Family Purge

Lists every family of open models, closed models or family files with its real size, then
cleans the ticked families inside or deletes the unused ones.

## Files

| File | Holds |
|---|---|
| `script.py` | The loop: window, then Revit work, then window. No Revit work inside `ShowDialog()` |
| `fp_window.py`, `FamilyPurgeUI.xaml` | Three pages: files, results, confirm |
| `fp_progress.py`, `FamilyPurgeProgressUI.xaml` | Progress and Stop |
| `fp_scan.py` | Reads: sources, placements, sizes. Never saves a model |
| `fp_purge.py` | Writes: clean, delete, backup, save, sync, relinquish |
| `fp_family.py` | Clean one family document; compare a model before and after the load |
| `lib/bainona/family_purge_logic.py` | Rows, statuses, filters, totals, size memory. No Revit |
| `lib/bainona/model_files.py` | File identity and version checks, shared with Relinquish All Mine |

Tests: `dev-scripts/test_family_purge.py` (logic, in CI) and
`dev-scripts/wpf_clicks/run.ps1 -Test dev-scripts/wpf_clicks/family_purge.py` (real clicks on the
real window, outside Revit; run it by hand after changing a grid).

## Facts proved in Revit 2024.2, do not "simplify" them away

- `LoadFamily` gives the family a **new id and UniqueId**; its types and instances keep theirs. The new
  family is found by name and category.
- The load works inside a `TransactionGroup`, and rolling the group back brings the old family back.
  `EditFamily` must be called before the group starts.
- A family document that was saved under another name loads back under that name, so the backup copy and
  the copy that is loaded are two separate `EditFamily` calls.
- One pass of "unused" is not enough: removing one item can make another one unused.
- An empty family is still about 45 KB, so a saving under 100 KB is shown as "Already clean".
- In a workshared model the checkout itself changes "Edited by", and a loaded family gets a new
  family workset. "Edited by" is left out of the comparison and worksets are compared by name.
- `RelinquishOwnership` throws in a local that has changes which were never synced. After a failed sync the
  elements are released through a second, fresh local, where the family still has its OLD id.
- Relinquishing, at a sync or alone, releases **everything** the user holds in that central, also what
  was borrowed in another Revit session. A local never sees those other elements, not even after
  Reload Latest; only a newly opened local does. So a fresh local is opened right before the sync.
- `EditFamily` hands back the user's own document when that family is open in the Family Editor.
- `LoadFamily` refuses a **rebar shape** family ("This method can only be used with family documents"), and
  deleting one also deletes its rebar shape. No other category in the structural sample refuses the load.
  In a rebar shape `.rfa`, Revit lists the shape itself as unused; deleting it takes the whole family along
  and Revit then **hangs** at the commit, and also at a plain rollback. So these rows show the size only, and
  `roll_back_on_error` (clean and delete) rolls back on any error with `SetClearAfterRollback(True)` and
  `SetForcedModalHandling(False)`.
- Cleaning a **baluster** makes the railing rebuild its balusters with new ids, so the comparison fails and
  the clean is rolled back. The row is still offered as "Can be cleaned".
- `EditFamily` and opening a model run Revit's **own** transactions. A warning in them (a family with odd
  constraints, a model whose links are missing) opens a window that waits for a click, and no preprocessor of
  ours is asked. `QuietWarnings` skips the window through `Application.FailuresProcessing`; Revit still stores
  the warning in the model, so the "no new warnings" check keeps working (211 stored, a new one made it 212).
- Revit lists a few unused elements it refuses to delete, and one of them makes `Delete()` refuse the whole
  batch. `DocumentValidation.CanDeleteElement` filters them out.
- Volume and area are measured again at every load, also without cleaning, and differ in the 7th digit.
  They are compared with a relative tolerance (seen in Revit 2025.4); every other value must be the same.
- Every load of a family adds one more "Dash Dot" line pattern to the project. A plain Edit Family and Load
  does the same.
- Rolling a load back does not give back what Revit borrowed for it.

## Safety rules

- Every family is saved to `Documents\Bainona Family Backups\<time>` before it is changed or deleted.
  Closed files that are saved in place are copied there first.
- A cleaned family stays only when types, type values, placements, dimensions, tags and warnings are the
  same as before. Otherwise the load is rolled back.
- Delete: only what Revit itself lists as unused, checked again at the moment of deleting, and never while
  a workset is closed.
- Open models are changed, never saved. Closed central: fresh local, sync, relinquish.
- A central in which you already hold elements is skipped: the sync would release them. It is checked
  at the start and again right before the sync.
- Delete is refused in an open local that is behind central, and a closed central is not synced when a
  deleted family came into use meanwhile.

## Limits

Revit 2024 or newer. No cloud models. Nested families are removed when unused, but not cleaned inside.
Files from another Revit version are listed by size only, because saving would upgrade them. Rebar shapes are
listed by size only too.
