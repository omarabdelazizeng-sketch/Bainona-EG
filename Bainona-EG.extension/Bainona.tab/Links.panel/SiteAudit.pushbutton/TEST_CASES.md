# TEST_CASES — Site Audit

## v1.0 baseline

### Targets
- [ ] Picker lists "This model" first, then every loaded non-nested link
- [ ] Cancel → nothing printed, no changes
- [ ] Pick this model only → its own ProjectLocations are listed
- [ ] Pick one link → that link's sites are listed
- [ ] Pick several → all appear, grouped by the Document column

### Table
- [ ] One row per ProjectLocation
- [ ] Columns: Document / Site Name / East-West / North-South / Elevation / Angle / Status
- [ ] Values shown to 6 decimal places
- [ ] A model with only "Project Internal" produces exactly one row
- [ ] Angle matches the angle shown by Link to All Sites for the same site

### CSV
- [ ] Answering Yes offers a save dialog; the file is written
- [ ] Header row matches the printed columns
- [ ] Non-ASCII (Arabic) site names round-trip correctly — file is UTF-8
- [ ] Site names containing a comma or quote are quoted correctly
- [ ] Answering No → no file written, no error

### Read-only guarantee
- [ ] Run on a model with links, then close Revit → **no** save prompt for any link
- [ ] Audit a link, run Link to All Sites, audit again → rows unchanged
- [ ] No Transaction is opened anywhere in the tool

### Edge cases
- [ ] Unloaded link → does not appear in the picker
- [ ] Link loaded but document unreachable → row with status `Unreachable`
- [ ] A ProjectLocation that throws on GetProjectPosition → row with the error
      in Status, other rows still printed
- [ ] Model with no links → picker still offers "This model"
