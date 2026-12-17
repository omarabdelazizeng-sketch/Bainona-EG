# Goal Description

The user wants to keep the 3-step wizard workflow but add the ability to assign different shared parameters to different categories. The proposed solution is to introduce "Mapping Groups" (e.g., Group 1, Group 2, Group 3). 
In Step 2, you assign parameters to a specific Mapping Group. 
In Step 3, you select a Mapping Group and choose which categories apply to it.

## Workflow Overview

- **Step 2**: A new column "Mapping Group" is added. You can select multiple parameters and assign them to "Group 1", "Group 2", etc.
- **Step 3**: The left panel will now list the Mapping Groups you used. When you click on "Group 1", the right panel shows the Categories list, allowing you to check the categories for Group 1.

## Proposed Changes

### 1. UI Changes (BatchSPImportUI.xaml)
- **Step 2**:
  - Add a "Mapping Group" column to `UI_params_grid`.
  - Add controls in the Step 2 toolbar to quickly assign a Mapping Group (e.g., "Group 1" - "Group 5") to all checked parameters.
- **Step 3**:
  - Redesign `UI_panel_step3` to have two main sections:
    - Left: A list of `Mapping Groups` (populated dynamically based on Step 2).
    - Right: The existing `Categories` DataGrid.
  - The "Defaults" card currently in Step 3 will be moved to Step 2, as it makes more sense to set Default Bindings and UI Groups while working with the parameters grid.

### 2. UI Logic (bsi_window.py)
- **Data Models**:
  - Add `MappingGroup` property to `ParameterItem` (defaulting to "Group 1").
  - Create a new `MappingGroupItem` class to track `Name` and `SelectedCategoryIds`.
- **Step Navigation**:
  - When transitioning from Step 2 to Step 3, scan the selected parameters to determine which Mapping Groups are in use.
  - Populate the Mapping Groups list in Step 3.
- **Step 3 Events**:
  - When the user selects a Mapping Group in the left list, update the checkboxes in the Categories list to reflect that group's selected categories.
  - When a category is checked/unchecked, update the currently active Mapping Group.
- **Export Data**:
  - Update `result_param_specs` to include a `categories` list for each parameter based on its assigned Mapping Group.

### 3. Revit Processing (script.py)
- Modify `_process_file` to read the per-parameter category list instead of a global category set.
- Create target category sets per Mapping Group to avoid redundant lookups.

## Verification Plan

### Manual Verification
1. Open the tool and select a project.
2. In Step 2, select an SP file. Check 2 parameters and assign them to "Group 1". Check 2 other parameters and assign them to "Group 2".
3. Move to Step 3. Select "Group 1" and check "Walls" and "Doors". Select "Group 2" and check "Floors".
4. Run the import.
5. Verify in Revit that the "Group 1" parameters were added to Walls and Doors, and "Group 2" parameters were added to Floors.
