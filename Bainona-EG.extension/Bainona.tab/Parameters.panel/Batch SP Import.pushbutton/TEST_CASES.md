# TEST_CASES — Batch SP Import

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
