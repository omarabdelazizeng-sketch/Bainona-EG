# TEST_CASES — DWG Layers

Tool version under test: 1.0.0.0 (pending test)

## 1. Window Launch & Data Collection
- [ ] Tool launches without errors when active document contains CAD links or imported DWGs.
- [ ] If no CAD links or imports exist, outputs informative message in pyRevit output window and exits gracefully.
- [ ] Window header displays Field Atlas Blue theme, brand logo, divider, and "DWG Layers" title.
- [ ] Left panel lists all DWG files/links in the document:
  - [ ] Name reflects CAD link or imported file name
  - [ ] Kind badge correctly shows "Link" vs "Import"
  - [ ] Scope text correctly indicates "Model (N instances)" vs "View: <Owner View> (N)"
  - [ ] `<All DWG Files>` entry appears at top of the list
- [ ] Right panel layer grid correctly lists all subcategory layers:
  - [ ] DWG File name column
  - [ ] Layer name column
  - [ ] Visible checkbox reflecting current active view state
  - [ ] Colour swatch showing current override colour or "By layer"
  - [ ] Line weight dropdown showing current override (1-16) or "By layer"
- [ ] Status bar displays layer count, ticked count, DWG filter, and target view count.

## 2. Search, Filter & Selection
- [ ] Literal case-insensitive search in `Search:` box filters layers by layer name or DWG name.
- [ ] Search text with Arabic characters or numbers matches correctly.
- [ ] `Show:` visibility filter toggles between "All Layers", "Visible only", and "Hidden only".
- [ ] Selecting a specific DWG from left panel filters the layer grid to that DWG's layers only.
- [ ] Selecting `<All DWG Files>` shows layers from all DWGs.
- [ ] "Select All" ticks all visible (filtered) layers in the grid.
- [ ] "Select None" unticks all layers.
- [ ] "Show ticked" enables visibility checkbox for all ticked layers.
- [ ] "Hide ticked" disables visibility checkbox for all ticked layers.
- [ ] "Isolate ticked" keeps ticked layers visible and hides all other layers of the affected DWG(s).

## 3. Graphic Overrides (Colour & Line Weight)
- [ ] Clicking any preset CAD colour swatch (Red, Yellow, Green, Cyan, Blue, Magenta, White, Gray, Orange) applies that colour to all ticked layers.
- [ ] Swatch rectangle in grid updates immediately with the chosen colour.
- [ ] Entering valid hex code (e.g. `#FF8000` or `#F80`) in Hex box and clicking "Set Hex" updates all ticked layers.
- [ ] Entering invalid hex code displays an inline error message without crashing.
- [ ] Clicking "Clear Colour" resets colour to "By layer" for all ticked layers.
- [ ] Selecting a line weight from the batch combo (1-16) and clicking "Set Weight" updates all ticked layers.
- [ ] Changing line weight directly in a row's dropdown updates that layer's line weight.
- [ ] Selecting "By layer" in line weight resets weight override to None.

## 4. Multi-View Targeting & View Templates
- [ ] By default, target view is the active view (`Target: Active View: <View Name>`).
- [ ] Clicking "Apply to views..." opens the "Select Target Views" dialog.
- [ ] View picker search box filters views by name.
- [ ] View picker type dropdown filters by view type (Floor Plan, 3D, Elevation, etc.).
- [ ] Views whose View Template controls "V/G Overrides Imported" are disabled (checkbox non-interactive).
- [ ] Hovering over disabled view displays tooltip: "Controlled by <Template Name>".
- [ ] Clicking "Select All" in view picker selects all editable (non-template-controlled) views.
- [ ] Clicking OK updates the target views count and summary in the main window.

## 5. Profiles (Save & Apply)
- [ ] Clicking "Save Profile" opens the profile dialog with the current DWG name as default.
- [ ] Saving profile creates a JSON file in `%APPDATA%\Bainona\dwg_layers`.
- [ ] Profile contains schema version 1, source DWG name, and layer visibility/colour/weight dict.
- [ ] Clicking "Apply Profile" opens the list of saved profiles.
- [ ] Applying profile to another DWG matches layers by name (case-insensitive).
- [ ] Matched layers receive visibility, colour, and line weight settings from profile.
- [ ] Status message reports count of matched layers and names of unmatched layers.

## 6. Revit Transaction Execution & Reporting
- [ ] Clicking "Apply" with no staged changes displays inline message "No layer changes staged to apply." and does not write to Revit.
- [ ] Clicking "Apply" with changes executes:
  - [ ] One `TransactionGroup` ("DWG Layers")
  - [ ] One `Transaction` per target view
  - [ ] Skips any template-controlled view and reports it
  - [ ] Sets layer visibility via `view.SetCategoryHidden`
  - [ ] Sets layer colour and weight via `view.SetCategoryOverrides`
  - [ ] Group assimilates into a single undo step in Revit
- [ ] Clicking "Reset overrides" clears graphic overrides (`OverrideGraphicSettings()`) for ticked layers in target views.
- [ ] Read-back verification checks each modified layer's visibility in Revit. Any mismatch is flagged in the report table.
- [ ] pyRevit output window displays a structured report table with View, DWG, Layer, Change, and Status.
- [ ] Window reopens automatically after Apply/Reset with updated model data so user can continue working.
- [ ] Clicking "Close" closes the window and exits the reopen loop cleanly.
- [ ] Single undo ("Undo DWG Layers") in Revit cleanly reverts all changes across all target views.
