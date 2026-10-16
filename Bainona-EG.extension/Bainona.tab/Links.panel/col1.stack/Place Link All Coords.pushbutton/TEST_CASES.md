# TEST_CASES — Place Link All Coords

## v2.0 baseline

> `lib/bainona/links.py` changed, so verify after a **full Revit restart**,
> not a pyRevit Reload — shared lib modules stay cached in `sys.modules` for
> the whole session.

### Non-destructiveness — the point of v2.0
- [ ] In a host model that links the apartment file, run **Link Manager > Site Audit
      > Audit sites**, tick the apartment link, save `before.csv`
      (Link Manager needs at least one RVT link, so audit the apartment as a link)
- [ ] Run Link to All Sites over every site
- [ ] Run **Link Manager > Site Audit > Compare with a saved table**, pick `before.csv`
- [ ] Compare reports **no differences** (or audit again, save `after.csv`, and the
      two CSVs are **identical**)
- [ ] Revit never prompts to save the linked file during or after the run
- [ ] `grep -rn "PublishCoordinates" Bainona-EG.extension/` returns comments
      and changelog text only — no call site

### Rotation correctness — the bug that caused the corruption
- [ ] Host with Project North ≠ True North, link with sites at 0°/90°/180°/270°
- [ ] Every placement lands on the existing manually placed instance
- [ ] Grid **Angle** column matches each site's real angle (not its negative)
- [ ] Same test with Project North = True North still correct

### Window and selection
- [ ] Window opens, link dropdown lists all loaded links
- [ ] Sites grid populates from the linked file's ProjectLocations
- [ ] Grid shows Name / X / Y / Z / **Angle**
- [ ] Info bar says the linked file is read, not modified
- [ ] All sites checked by default
- [ ] Cancel button → no instances created

### Cancellation / rollback
- [ ] Cancel the "Placing link instances" progress bar mid-run →
      NO instances are placed (transaction rolled back) and a
      "Cancelled. No instances were placed." dialog appears

### Placement
- [ ] "Place at All Sites" creates one instance per checked site
- [ ] Each instance placed at the correct XY position and angle
- [ ] Each instance pinned after placement
- [ ] Output logs each placement as "verified"
- [ ] Properties shows `<Not Shared>` — expected, geometry still correct

### Verification guard
- [ ] Temporarily perturb a target transform in code → the run rolls back,
      names the offending site and its deltas, and places nothing

### Site selection
- [ ] Uncheck some sites → only checked sites get instances
- [ ] Uncheck all → alert shown, nothing placed

### Edge cases
- [ ] Link has only 1 ProjectLocation (default "Project Internal") → places 1 instance
- [ ] Link is unloaded → clear message, not a crash
- [ ] Linked document not reachable → clear message, nothing placed
- [ ] Two links named `APT-A` and `APT-A10` both loaded → each resolves its own
      document (the old title-substring lookup got this wrong)
- [ ] Transaction failure (permissions) → rollback, error in output panel
- [ ] Sites with identical computed origins AND angles → tool warns before placing
- [ ] Existing instances already present → they are preserved (not modified)
- [ ] Revit warnings appear in the output panel prefixed `[REVIT]`, not swallowed
