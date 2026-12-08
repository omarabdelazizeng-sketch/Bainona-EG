# Batch SP Import — live test run, 08.12.2026

Tool version under test: 1.0.0.0 + every `pending test` line (v2.0 features, audit fixes,
SP File Editor, Shift-click/Space). Revit 2023 (23.0.1.318), real ribbon button on the bench
(`main`, same tool code as `29ba889`).

## Dummy files (`D:\Dev\BSI_Test\`)

| File | Purpose |
|---|---|
| `sp\BSI_Test_SP.txt` | 10 params in 2 groups (Text, Integer, Yes/No, Length, Number, Area) |
| `sp\BSI_Conflict_SP.txt` | `BSI_Text_Inst` with a **different GUID** (conflict seed) |
| `sp\BSI_Empty_SP.txt` | valid header, 0 parameters |
| `sp\BSI_Invalid_SP.txt` | not an SP file |
| `models\BSI_A.rvt` | plain project |
| `models\BSI_B.rvt` | pre-seeded: `BSI_Text_Inst` (conflict GUID) on Walls |
| `models\BSI_C_Template.rte` | template target |
| `models\BSI_D_ReadOnly.rvt` | read-only attribute → must be skipped |
| `models\BSI_Corrupt.rvt` | not a Revit file → open fails, batch continues |
| `models\BSI_A.0001.rvt` | backup copy → Add Folder must skip it |
| `models\central\BSI_E_Central.rvt` | workshared central → must sync, not save |
| `models\BSI_Active.rvt` | the active document (processed in place, stays open) |

## Parameter plan (Run 1)

| Parameter | Binding | Mapping group → categories | Extra |
|---|---|---|---|
| BSI_Text_Inst | Instance | Arch → Walls, Doors | |
| BSI_Text_Type | Type | Arch | |
| BSI_Int_Inst | Instance | Arch | |
| BSI_YesNo_Inst | Instance | Arch | |
| BSI_Length_Inst | Instance | Arch | UI group Dimensions |
| BSI_Area_Type | Type | Arch | |
| BSI_Number_Vary | Instance | Arch | Vary ✔ |
| BSI_Type_Vary | Type | Arch | Vary ✔ → must warn |
| BSI_Rooms_Text | Instance | Rooms → Rooms | |
| BSI_Unused | — | — | unticked → must not appear |

## Required tests

### A. Launch and guards
- A1 Button opens the wizard with a project active; 4 step chips; Next on 1-3, Run on 4.
- A2 Family document active → "Open a project (not a family) first."
- A3 Cancel / header close → no output, user's SP file setting restored.

### B. Step 1 Projects
- B1 Add Files (.rvt + .rte) → Status Ready.
- B2 Add Folder → recursive, skips `.0001.rvt` backup.
- B3 Read-only file / corrupt file listed; handled at run time.
- B4 Include active document with 0 files → step valid.
- B5 Remove / Clear.

### C. Step 2 Parameters
- C1 Browse valid SP file → 10 rows; Recent combo gets the path.
- C2 Invalid SP file → "Could not open…" alert, no crash.
- C3 Empty SP file → empty grid, no crash.
- C4 Per-row Binding, UI Group, Mapping Group, Vary.
- C5 New mapping group from Step 2; Assign to checked rows.
- C6 Search filter; Select All/None act on filtered rows only.
- C7 Shift-click range + Space ticks/unticks.

### D. Step 3 Categories
- D1 Each group keeps its own categories when switching groups.
- D2 Rename group keeps categories + re-points params; Remove reassigns; last group can't be removed.

### E. Step 4 Review
- E1 Summary: files, (+ active document), SP file, options, per-group cats + params, `| Vary` only on Instance.
- E2 Toggling Update existing refreshes the summary.
- E3 Save Config → JSON; Load Config restores everything.

### F. Run 1 — fresh insert (update mode OFF)
- F1 BSI_A, BSI_C (.rte), BSI_E (central), active doc: 9 params added each with the right binding kind, categories, UI group.
- F2 BSI_B: `BSI_Text_Inst` → `[SKIP] already exists`, the other 8 added.
- F3 BSI_Number_Vary → Allow Vary Between Groups on; BSI_Type_Vary → `[WARN] vary-by-group ignored`.
- F4 BSI_Unused not imported anywhere.
- F5 Read-only → `[SKIP] File is read-only`; corrupt → `[SKIP] Open failed`; batch continues.
- F6 Saves: local files saved (modified time changes), central synced, active doc saved and still open.
- F7 SP-file setting restored to the user's value after the run.

### G. Run 2 — re-run, update mode OFF
- G1 Every param → `[SKIP] already exists`; `[WARN] No new parameters… Model not saved.`

### H. Run 3 — update mode ON, Arch gains Floors
- H1 Same-GUID params → `[UPDATED cats +1]`, old categories kept (union).
- H2 BSI_B `BSI_Text_Inst` → `[CONFLICT]`, binding unchanged.
- H3 Type requested on an Instance param → `[WARN] … kept existing Instance`.
- H4 Rooms group unchanged → `[SKIP unchanged]`.

### I. Config edge cases
- I1 Load a non-config .json → readable error.
- I2 Config whose SP file is gone → regenerate-from-embedded prompt; GUIDs kept.

### J. Theme
- J1 Light and dark: readable grid, combos, no white boxes.

## Results (Claude, live in Revit 2023, real ribbon button, 10:37–11:01)

Every model result below was read back from the files with the API after the run
(binding kind, categories, UI group, GUID, vary flag), not only from the report.

| Test | Result | Evidence |
|---|---|---|
| A1 launch | ✅ | wizard opens, 4 chips, Next/Run per step |
| A2 family guard | ⏭ not run | |
| A3 cancel | ✅ | SP setting back to `''` even after a regenerated temp SP file was loaded |
| B1 add files | ✅ | 7 files; read-only flagged **Read-only** at pre-flight and excluded |
| B2 add folder | ⏭ not run | folder-tree dialog not driven |
| B3 read-only / corrupt | ✅ | read-only excluded; corrupt → `[SKIP] Open failed … 0x80004005`, batch went on |
| B4 active only | ✅ | "Active document only." with 0 files, Next enabled |
| C1 valid SP file | ✅ | 10 rows |
| **C2 invalid SP file** | ❌ **BUG 1** | see below |
| C3 empty SP file | ✅ | empty grid, Next disabled |
| C4 per-row edits | ✅ | binding, UI group, Vary, mapping group all honoured in the models |
| C5 + New group | ✅ | prompt, new group in Assign combo |
| C6 search + Select None | ✅ | only the 3 filtered rows unticked |
| C7 Shift-click + Space | ✅ | 5-row range unticked, then re-ticked (no visible row highlight in dark theme) |
| D1 per-group categories | ✅ | Arch 2, Rooms 1 |
| D2 rename / remove / last group | ✅ / ❌ **BUG 5** | rename keeps cats; remove confirm + reassign OK; last group blocked; but see BUG 5 |
| E1 review summary | ✅ | read-only excluded, `| Vary` only on Instance |
| E3 save / load config | ✅ | round trip restored every row; Save dialog opened in last config folder |
| F1 fresh insert | ✅ | A, B, .rte, central, active: right kind/cats/UI group |
| F2 name clash, update OFF | ✅ | BSI_B `[SKIP] BSI_Text_Inst already exists`, conflict param untouched |
| **F3 vary by group** | ❌ **BUG 3** | Type+Vary warns correctly; Instance+Vary fails for Number |
| F4 unticked param | ✅ | BSI_Unused nowhere |
| F5 skips | ✅ | |
| F6 saves | ✅ | 4 files saved, central synced (`[sync-3] Sync complete`), active saved + still open |
| F7 SP setting restored | ✅ | `''` after Run 2 and Run 3 (normal and run-phase error) |
| G1 re-run, update OFF | ✅ | all `[SKIP]`, "Model not saved", file times unchanged |
| H1 union categories | ✅ | Floors added, Doors+Walls kept, all 5 models |
| H2 conflict | ✅ | BSI_B `[CONFLICT]`, binding unchanged |
| H3 kind mismatch | ✅ | `[WARN] … kept existing Instance`; still Instance in the model |
| H4 unchanged | ✅ | Rooms `[SKIP unchanged]` |
| I1 non-config JSON | ✅ | "Not a Batch SP Import config file." |
| I2 embedded regeneration | ✅ | prompt → temp SP file with the 9 original GUIDs, groups, types |
| J1 theme | ½ | dark theme only, readable; light not checked |
| SP File Editor | ⏭ not run | |

### Bugs

1. **Invalid SP file kills the tool** (`bsi_window.py:680`). `OpenSharedParameterFile()`
   throws `Error in readParamDatabase` instead of returning None, so the friendly
   "Could not open…" alert never shows. The exception leaves `ShowDialog()`, `run_tool`
   shows "Unexpected error … tool was stopped", and the wizard stays on screen as a dead
   window (Run does nothing, the ribbon is live under it).
   Fix: wrap the call in try/except and show the alert; reset the SP setting to the old value.
2. **SP setting not restored after a wizard crash** (`script.py:413-428`). The restore
   lives in the run-phase `finally` and the cancel branch only; an exception inside the
   wizard loop skips it, leaving Revit on the wizard's SP file (`BSI_Test_SP.txt` instead of `''`).
   Fix: put the wizard loop inside the same try/finally.
3. **Vary by group fails for non-text parameters.** `SetAllowVaryBetweenGroups(doc, True)`
   throws "does not support the specified value" for Number, Integer, Length and Yes/No;
   only Text accepted it (probe on the same doc and binding). The parameter is still
   created, a `[WARN]` is printed per file. Needs a decision: find the Revit rule, then
   either fix the call or disable Vary for those types in the grid.
4. **Invalid binding key crashes the scan** (`script.py:137`, `_scan_existing_bindings`).
   `d.Name` threw "referenced object is not valid". **Caused by my own rolled-back probe**
   on that document (only the probed parameter was invalid; fixed by reopening the file),
   but an Undo could leave the same state. Cheap guard: skip keys whose `Name` throws, with a `[WARN]`.
5. **Mapping-group categories lost** (`bsi_window.py:396`, `_rebuild_mapping_groups`).
   Entering Step 3 keeps only groups used by ticked rows; a group with no ticked rows at
   that moment loses its categories (Rooms had `Rooms`, came back with 0 after its rows
   were unticked and re-used). Save Config then writes it empty too.
   Fix: keep every roster group's `MappingGroupItem`, show only the in-use ones.

### Small UI notes
- Default UI group is "Adaptive Component" (first alphabetically); "Identity Data" or "Data" would suit most users.
- Parameter Name column is too narrow (names cut off); "Rename" button text cut off.
- Review lists `BSI_Active.rvt` as a target file and also "(+ active document)".
- The read-only file is not mentioned in the run report (only on Step 1).
- Ticked categories are not sorted to the top in Step 3 (long scroll to check them).
- Selected rows are not highlighted in the dark theme, so Space's target rows are invisible.
- Revit's save of `BSI_A.rvt` made `BSI_A.0002.rvt` next to the dummy `.0001` backup (Revit behaviour).

### Not caused by the tool
- The error box and name prompt appeared "behind" the wizard only because the test
  scripts set the wizard topmost.
- The ribbon PostCommand at 10:18 launched an instance while Revit was minimised.

## Re-test of the fix branch (`fix/batch-sp-import-wizard-errors`, 11:55-12:03)

Worktree code run in a real ExternalEvent (bainona-live-test `ee_launch.py`), active document
`BSI_Active.rvt` holding one deliberately broken binding (`BSI_Text_Inst`).

| Bug | Result | Evidence |
|---|---|---|
| 1 invalid SP file | ✅ fixed | alert "Could not open the selected Shared Parameter file: …BSI_Invalid_SP.txt / Error in readParamDatabase"; wizard stayed on Step 2 and then loaded `run1.json` normally |
| 2 SP setting restored | ✅ fixed (run exit) | `SharedParametersFilename` = `''` after the run; one `finally` now covers wizard, editor loop and run |
| 4 broken binding | ✅ fixed | `[WARN] Skipped 1 unreadable parameter binding(s)…`; other 8 `[SKIP] already exists`; `BSI_Text_Inst` `[ERROR] Failed to add`; not saved |
| 5 group categories | ✅ fixed | Rooms row unticked → Step 3 → back → re-ticked → Step 3: `Arch: 2 · Rooms: 1`, Review lists Rooms → Rooms |
| 3 vary by group | open | needs a decision (not in this branch) |

**Review follow-up (CodeRabbit, PR #215):** a config whose SP file fails now changes nothing.
The SP file is resolved and checked before options, projects, groups and categories are applied.
Live (12:23): after `run1.json`, loading a config with the invalid SP file, update ON and Arch=Floors
showed one alert and no projects prompt. Update stayed off, Arch kept Doors+Walls, 9/10 rows stayed ticked,
and the SP setting was `''` after Cancel.

**Second review follow-up:** loading a config now forgets groups its roster drops, so a later
group with the same name starts empty. Live (12:41): run1.json, then a Rooms-only config, then + New "Arch"
with all rows assigned -> Step 3 `Arch: 0`; SP setting `''` after Cancel.
Third follow-up: after a config load the selected group is always one the list shows. Live (13:00): the same
configs loaded while on Step 3 with Arch selected -> list showed Rooms selected with its 1 category, a tick went
into Rooms (`Rooms: 2`), and a new Arch still started at 0.

Not re-checked: the SP File Editor exit after the change,
Save Config / Rename / Remove with an unticked group. `BSI_Active.rvt` was reopened afterwards
(no save) to drop the broken binding.
