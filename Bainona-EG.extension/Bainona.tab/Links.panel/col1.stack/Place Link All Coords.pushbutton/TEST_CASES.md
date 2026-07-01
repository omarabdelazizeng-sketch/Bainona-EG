# TEST_CASES — Place Link All Coords

## v1.1 baseline

### Window and selection
- [ ] Window opens, link dropdown lists all loaded links
- [ ] Sites grid populates from the linked file's ProjectLocations
- [ ] All sites checked by default
- [ ] Cancel button → no instances created

### Cancellation / rollback (v1.1)
- [ ] Cancel the "Placing link instances" progress bar mid-run →
      NO instances are placed (transaction rolled back) and a
      "Cancelled. No instances were placed." dialog appears
- [ ] Progress bar also shown for the "Publishing shared sites" phase

### Placement
- [ ] "Place at All Sites" creates one instance per checked site
- [ ] Each instance placed at correct XY position
- [ ] Each instance pinned after placement
- [ ] Shared coordinate site name assigned (Properties panel shows site, not "Not Shared")

### Site selection
- [ ] Uncheck some sites → only checked sites get instances
- [ ] Uncheck all → button disabled or alert shown

### Edge cases
- [ ] Link has only 1 ProjectLocation (default "Project Internal") → places 1 instance
- [ ] Link is unloaded → error dialog, not crash
- [ ] Linked file not open in memory → PublishCoordinates WARN in output, placement still works
- [ ] Transaction failure (permissions) → rollback, error in output panel
- [ ] Sites with identical computed origins → tool warns before placing
- [ ] Existing instances already present → they are preserved (not modified)
