# TEST_CASES — Batch SP Import

Tool version under test: 1.0.0.0

## v1.0 baseline

### File selection
- [ ] File picker opens for shared parameter file (.txt)
- [ ] Valid .txt file → parameter groups and names populate
- [ ] Invalid file → error dialog, not crash
- [ ] Cancel at file picker → tool exits cleanly

### Parameter table
- [ ] All parameters in file listed in grid
- [ ] Enable/disable individual parameters
- [ ] Select category for each parameter
- [ ] Select binding type (instance / type)

### Import — single project
- [ ] Import selected parameters to current project
- [ ] Output panel shows success/skip/fail per parameter
- [ ] Already-existing parameter → skipped, not duplicated
- [ ] Parameter with same name but different GUID → reported as conflict

### Import — batch (multiple projects)
- [ ] Select multiple .rvt files via file picker
- [ ] Parameters imported to each file in sequence
- [ ] Output reports per-file results
- [ ] One file fails to open → error logged, remaining files still processed
- [ ] Workshared file → SynchronizeWithCentral after import
- [ ] Non-workshared file → plain Save after import

### Progress bar
- [ ] Progress bar advances as each file/parameter is processed
- [ ] Cancel button stops processing after current file

### Edge cases
- [ ] Shared parameter file with 0 parameters → empty grid, no crash
- [ ] 0 projects selected for batch → alert, not crash
- [ ] Family document active → alert asking to open a project
- [ ] Read-only parameter (already type-bound) → graceful skip, not crash

## v2.0

### Named mapping groups
- [ ] "+ New" (Step 2) / "Add" (Step 3) prompts for a name, rejects empty and case-insensitive duplicates
- [ ] New group appears in the Step 2 assign combo, every row's Mapping Group combo, and the Step 3 list
- [ ] Rename keeps the group's selected categories and re-points every assigned parameter row
- [ ] Remove asks to confirm, reassigns affected params to the first remaining group
- [ ] Removing the last remaining group is blocked ("At least one mapping group must remain.")

### Review step (Step 4)
- [ ] 4 chips in the step bar; Run Import only appears on step 4, Next on steps 1-3
- [ ] Summary lists target files, (+ active document) when ticked, SP file, options, and per-group categories + params
- [ ] Instance params with Vary ticked show `| Vary`; Type params never do
- [ ] Toggling "Update existing parameters" refreshes the summary immediately

### .rte support
- [ ] Add Files filter offers .rvt+.rte combined, .rvt only, .rte only
- [ ] Add Folder picks up .rte files recursively
- [ ] .rte passes pre-flight (Ready) and imports + saves like a .rvt
- [ ] Other extensions show Status "Unsupported (.ext)" and are excluded from the run

### Active document
- [ ] "Include active document" with 0 files makes step 1 valid ("Active document only.")
- [ ] Active doc's own path in the file list is skipped with an explanatory line (both checkbox states)
- [ ] Active doc is processed in place, saved/synced, and REMAINS OPEN afterwards
- [ ] Workshared active doc syncs; non-workshared saves

### Vary by group
- [ ] Instance binding + Vary → parameter created with Allow Vary Between Groups on
- [ ] Type binding + Vary → `[WARN] vary-by-group ignored (Type binding)` and no crash

### Update-existing mode
- [ ] Mode OFF: existing name → `[SKIP] already exists.` (v1 behavior)
- [ ] Mode ON + same GUID + new categories → `[UPDATED cats +N]`, existing categories kept (union)
- [ ] Mode ON + same GUID + no new categories → `[SKIP unchanged]`
- [ ] Mode ON + different GUID or project parameter → `[CONFLICT]`, nothing rebound
- [ ] Requested binding kind differs from existing → `[WARN] ... kept existing <kind>`, values not orphaned

### Config save/load
- [ ] Save Config writes a .json capturing files, SP file, options, roster, categories, checked params
- [ ] Load Config restores everything; parameters matched by GUID first, name fallback
- [ ] Params in config but not in SP file → one alert listing them (first 15)
- [ ] SP file missing (no embedded datatypes) → alert to browse + re-load; categories still applied
- [ ] Category resolved by name when its id differs between documents
- [ ] Loading a non-config .json → readable error, not a crash

### Recents / session persistence
- [ ] Loading an SP file adds it to the Recent combo (most recent first, max 8, dedup)
- [ ] Picking a recent loads it and the combo resets to empty
- [ ] Recent entry whose file was deleted → alert + pruned from the list
- [ ] Update-existing / include-active checkbox states persist across sessions
- [ ] Config Open/Save dialogs start in the last-used config folder

### Embedded definitions (config without SP file)
- [ ] SP file missing + config has datatypes → confirm prompt; Yes regenerates temp SP file and loads it
- [ ] Regenerated params keep GUID, group, visibility, description
- [ ] Definitions the Revit version can't create are skipped and listed in the summary alert
- [ ] Declining the prompt falls back to the browse + re-load alert

## Theme — Field Atlas Blue (pending test, 14.11.2026)

1. Open the tool in Light (default). Header shows the Bainona logo and the title. Buttons are chamfered.
   Expected: grid rows, hover and selection are readable.
2. Dev panel → Theme → Dark, then reopen the tool.
   Expected: same layout as Light. No white boxes, dropdowns or scrollbars.
3. In both themes, open every dropdown and pick a value.
   Expected: the list opens readable and the selected value sticks.
4. In both themes, run the main action: Walk the wizard to Review & Run and start an import on one test project.
   Expected: it does exactly what it did before the theme change. The theme must not change behaviour.

## Shared Parameter File Editor (pending test, 22.11.2026)

### Launch & Navigation
- [ ] From Batch SP Import wizard (Step 2: Parameters), click "Edit SP file…"
      Expected: wizard closes, Shared Parameter File Editor modal opens with Field Atlas Blue theme.
- [ ] Close the editor without changes
      Expected: returns to Batch SP Import wizard (reopen loop).

### File Opening & Display
- [ ] Default file path on launch matches Revit's active Shared Parameters file (`app.SharedParametersFilename`).
- [ ] Open... file picker opens for .txt files; picking an SP file populates groups on the left and parameters on the right.
- [ ] Format badge in header indicates encoding (UTF-16 LE BOM / UTF-8), column count, and parameter count.
- [ ] All parameter columns display correctly: Name, Data Type, Group, Visible, Modifiable, Description, GUID.
- [ ] Copy button on a parameter row copies its GUID to the Windows clipboard.

### Group Management
- [ ] "+ Group" button prompts for a new group name, rejects empty and duplicate names, and assigns the next numeric ID.
- [ ] "Rename" button renames the selected group and updates all parameter rows belonging to it.
- [ ] "Delete" button is blocked on non-empty groups ("Cannot delete group... Move or delete parameters first").
- [ ] Deleting an empty group removes it from the list.

### Parameter Editing & Grid Actions
- [ ] Parameter Name and Description are editable inline.
- [ ] Data Type is editable via combo (common types + custom ForgeTypeId strings kept verbatim).
- [ ] Changing Group reassigns the parameter and updates group counts.
- [ ] "+ Add Param" generates a new parameter with a unique UUID4 GUID and default values.
- [ ] "Duplicate" generates a unique parameter with a fresh GUID and appends " copy" (or " copy 2") to the name.
- [ ] "Move to Group..." dialog moves all checked parameters to the chosen target group.
- [ ] "Delete" removes checked parameters from the file (prompt warns that existing Revit models retain their GUIDs).
- [ ] Search box filters parameters in real time by name, description, or GUID.
- [ ] Staged-change tint (`BrandAccentSoft`) highlights newly added and edited rows.

### Find & Replace
- [ ] "Find / Replace..." opens overlay dialog.
- [ ] Preview button displays candidate renames and validation status (e.g. invalid characters flagged).
- [ ] "Apply Replace" updates parameter names in the grid and marks them as staged changes.

### Validation & Safe Save
- [ ] Inline validation icon (!) and tooltip highlight rows with errors (empty names, invalid chars `\ : { } [ ] | ; < > ? ` ~` or tabs/newlines, duplicate GUIDs).
- [ ] Duplicate parameter names across groups produce a warning (yellow icon).
- [ ] Status bar shows total errors/warnings; Save button is disabled while validation errors exist.
- [ ] Save writes atomically to the file and creates a `<name>.bak-<yyyymmdd-HHMMSS>.txt` backup in the same directory on the first save of the session.
- [ ] Subsequent saves in the same session do not create redundant backup files.
- [ ] Save As... prompts for a target path and saves cleanly.
- [ ] Close with unsaved changes shows the inline confirmation overlay (no `MessageBox.Show`), offering "Save & Close", "Discard", and "Keep Editing".

### Revit Verification (live)
- [ ] Open Revit's active shared parameter file in the editor, add/edit parameters, and save.
- [ ] Confirm the `.bak-<timestamp>.txt` file is present in the folder.
- [ ] Open Revit's native **Manage > Shared Parameters** dialog pointing to the saved file:
      Expected: Revit reads the edited file cleanly without errors or corruption prompts, displaying all groups and parameters.

## Fixes (1.0.1.0, 08.12.2026 -- Claude, live in Revit 2023)

- [x] **Invalid SP file.** Load a valid SP file, then Browse (or pick from Recent) a `.txt` that is not a shared-parameter file.
      Expected: a "Could not open the selected Shared Parameter file:" alert naming the path and Revit's reason; the wizard stays usable; the grid and path box still show the previously loaded file; the bad file is not added to Recents.
      Live: alert showed `Error in readParamDatabase`, wizard stayed usable, then a config loaded fine. Not checked: keeping a previously loaded file, Recents.
- [x] **Invalid SP file from a config.** Load a config whose `sp_file` points at a non-SP `.txt`.
      Expected: one "Could not open" alert only, BEFORE anything is applied: options, projects prompt, groups, categories and rows stay exactly as they were (PR #215 review).
      Live: after `run1.json`, a config with the invalid SP file, update ON and Arch=Floors gave one alert and no projects prompt; update stayed off, Arch kept Doors+Walls, 9/10 rows ticked.
- [ ] **SP-file setting restored on every exit.** Note Revit's shared-parameter file (Manage > Shared Parameters), open the tool, load another SP file, then close the wizard (Cancel / X), and separately run an import, and separately open "Edit SP file…" then cancel.
      Expected: after each exit, Revit's shared-parameter file is the one noted before (empty stays empty).
      Live: run-import exit and Cancel exit -> `''` kept. Editor exit not re-checked (same single `finally`).
- [x] **Unreadable parameter binding.** Run on a document that holds a binding left invalid by a rolled-back change.
      Expected: `[WARN] Skipped N unreadable parameter binding(s) in this document. If this repeats, close and reopen the file.` in the report; the import continues for that document.
      Live: `[WARN] Skipped 1 ...`, the other 8 `[SKIP] already exists`, the broken one `[ERROR] Failed to add`, not saved.
- [x] **Mapping-group categories survive.** Give a group categories on Step 3 (or load a config that does), go back to Step 2, untick every row of that group, visit Step 3, return to Step 2 and re-tick or reassign rows to the group, visit Step 3 again.
      Expected: the group's categories are still ticked. Save Config while its rows are unticked writes the group with its categories. Rename keeps them under the new name; Remove drops them.
      Live: config gave Rooms 1 category; untick -> Step 3 -> re-tick -> Step 3 showed `Arch: 2 - Rooms: 1`. Not checked: Save Config while unticked, Rename, Remove.
- [x] **A config drops old groups.** Have group Arch with categories, load a config whose roster has no Arch, then make a new group named Arch and assign rows to it.
      Expected: the new Arch starts with 0 categories (the dropped group's categories are not revived). (PR #215 review)
      Live: run1.json (Arch = Doors, Walls) then a Rooms-only config, + New "Arch", Apply to Checked -> Step 3 `Arch: 0`, 0/146.
      Also loaded while ON Step 3 with Arch selected: the list switches to Rooms and the grid shows its 1 category; a tick goes into Rooms (`Rooms: 2`); a new Arch still starts at 0.

