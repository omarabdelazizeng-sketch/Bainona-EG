# TEST_CASES — Clash Openings

## v1.0 baseline

### Window and selection
- [ ] Window opens; link dropdowns list loaded Revit links
- [ ] MEP link selection lists ducts and pipes
- [ ] Structural link selection lists structural elements
- [ ] Void family picker shows loaded generic model families
- [ ] Cancel → no openings placed

### Clash detection
- [ ] Duct clashing with structural beam → clash detected
- [ ] Pipe clashing with structural slab → clash detected
- [ ] MEP element fully inside structural element → detected
- [ ] MEP element skimming structural element (< tolerance) → NOT detected (no false positive)
- [ ] No clashes in model → summary shows 0 placed, no crash

### Void placement
- [ ] Void placed at midpoint of each clash
- [ ] Void Width = duct/pipe width + offset
- [ ] Void Height = duct/pipe height + offset
- [ ] Void Depth = structural element thickness + offset
- [ ] Void rotated to match MEP direction
- [ ] Void cut applied to host structural element

### Sizing parameters
- [ ] Width parameter set correctly (set_param returns OK)
- [ ] Height parameter set correctly
- [ ] Depth parameter set correctly
- [ ] Read-only parameter → WARN in output, void still placed unsized

### Edge cases
- [ ] Round duct → treated as W = H = diameter
- [ ] Sloped MEP element → void gets 3D rotation
- [ ] MEP in group → InstanceVoidCutUtils.AddInstanceVoidCut may refuse — error in output, not crash
- [ ] In-place structural family → AddInstanceVoidCut may refuse — error in output, not crash
- [ ] Foundation → may refuse — error in output, not crash
- [ ] Transaction failure → rollback, error in output
- [ ] 0 clashes → "No clashes found" TaskDialog, not an error
