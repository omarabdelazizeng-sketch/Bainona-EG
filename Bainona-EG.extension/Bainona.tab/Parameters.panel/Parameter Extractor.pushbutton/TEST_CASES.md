# TEST_CASES — Parameter Extractor

Tool version under test: 1.0.0.0 (`pending test`)

## Scope & Category Selection
- [ ] Whole model scope collects all eligible instances across all model categories.
- [ ] Active view scope restricts collection to elements visible in the active view.
- [ ] Current selection scope operates only on pre-selected elements; empty selection displays 0 elements and alerts.
- [ ] Category search box filters categories live by substring.
- [ ] "All" button selects all categories; "None" unchecks all categories.
- [ ] Category counts update dynamically with scope changes.

## Extractable Properties Catalogue
- [ ] Property tree displays all 6 groups: Location, Curve, Bounding box, Identity, Orientation, Relationships.
- [ ] Search box filters properties by label, id, or group.
- [ ] Clicking "+ Add" or double-clicking a property appends a new mapping row.
- [ ] Coordinate system dropdown is enabled only for spatial properties (Location point X/Y/Z, Curve start/end X/Y/Z, Bounding box min/max X/Y/Z).
- [ ] Coordinate system offers Internal, Project, and Shared options.
- [ ] Non-spatial properties (lengths, dimensions, angle, ids, flags, text) display "-" and disable coordinate selection.

## Target Parameter Compatibility
- [ ] Target parameter dropdown offers only writable instance parameters of the currently ticked categories.
- [ ] Type parameters are never offered.
- [ ] Read-only parameters are never offered.
- [ ] Double target parameters are offered only for length and angle properties.
- [ ] Integer target parameters are offered only for ID and flag properties.
- [ ] String target parameters are offered for all properties.
- [ ] Changing ticked categories refreshes eligible target parameters in existing mapping rows.

## Formatting & Units
- [ ] Length to Double writes raw internal feet.
- [ ] Length to String formats in chosen unit (mm, m, ft) with chosen decimal places (0..4).
- [ ] Angle to Double writes raw internal radians.
- [ ] Angle to String formats in degrees with chosen decimal places.
- [ ] Flag to Integer writes 1 (True) or 0 (False).
- [ ] Flag to String writes "Yes" (True) or "No" (False).
- [ ] Element ID and Host ID format cleanly to String or Integer.
- [ ] Level Name and UniqueId format to String.

## Live Preview
- [ ] Preview table displays up to 20 elements matching current scope and ticked categories.
- [ ] Shows Element ID, Category, Element Name, Property, Target Parameter, and live Extracted Value.
- [ ] "Refresh Preview" updates immediately when mappings or units change.
- [ ] Unmapped or inapplicable properties display "<N/A>" without crashing.

## Profile Management (JSON v1)
- [ ] "Save" saves current scope, ticked categories, and mappings to `%APPDATA%\Bainona\param_extractor\<name>.json`.
- [ ] Saved profile appears in the profile dropdown.
- [ ] Selecting a profile from the dropdown restores scope, category selections, and mappings.
- [ ] "Delete" removes the selected profile and refreshes the dropdown.
- [ ] "Export" allows saving profile JSON to a user-chosen file path.
- [ ] "Import" loads external JSON into profiles (append mode renames if conflict exists).
- [ ] Invalid or future version profile JSON raises a clean error dialog without crashing.

## Extraction Execution & Transactions
- [ ] "Extract" button starts the TransactionGroup "Parameter Extractor".
- [ ] Transactions run in batches of 100 elements.
- [ ] Elements re-resolve across transaction boundaries by UniqueId.
- [ ] Workshared model: elements checked out by other users are skipped gracefully.
- [ ] Read-only parameters are skipped gracefully.
- [ ] Unchanged values are detected and skipped without dirtying the model (tolerance 1e-6 for Double).
- [ ] Value write is read back and verified; mismatches logged as warnings.
- [ ] Updates are counted only after a transaction successfully commits.
- [ ] TransactionStatus.Pending stops the batch run cleanly.
- [ ] TransactionGroup assimilates into a single undo step in Revit.
- [ ] pyRevit output prints a clean summary table of elements, writes, unchanged, and skips.
- [ ] Window reopens automatically after extraction with the summary status line.

## Shortcuts & Ribbon Integration
- [ ] Ctrl+Click on ribbon button runs the last saved profile directly without opening the modal window.
- [ ] Normal click opens the modal window.
- [ ] Ribbon panel visibility integration in `Parameters.panel` functions correctly.
