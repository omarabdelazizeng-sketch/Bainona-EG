# Data Link visual mockups

Static WPF approval windows for the **What the user sees** section of
[`data-link-plan.md`](../../plans/data-link-plan.md). They follow the real Sheet
Studio window's 64 px branded header, sidebar, dense grid, 32 px toolbar controls,
and fixed Apply footer. Shared fonts, chamfered buttons and colours come from
`Bainona-EG.extension/lib/OAStyles.xaml` and its light/dark dictionaries.

These files are design examples only. Nothing here is registered with pyRevit;
there is no Revit access, workbook import/export, profile persistence, search,
filtering, staging or model action implementation. `UIe_*` attributes describe
future event hooks and are stripped by the renderer. Native controls can change
their visual selection, but the fixture data and summary labels do not recalculate.

## Windows and PNGs

| File / state | What it shows | Light | Dark |
|---|---|---|---|
| `DataLinkUI.xaml` / Elements | 1500 × 820; scope, Instances/Types, Model/Annotation category tree, profiles, Excel toolbar, five parameter columns, three individual staged cells, grey read-only Width cells, type-impact warning, model actions and Apply. | [PNG](renders/data-link-elements-light.png) | [PNG](renders/data-link-elements-dark.png) |
| `DataLinkUI.xaml` / Rooms & Spaces | Same window; Rooms/Spaces selector, placed/unplaced/redundant filters and pills, blank Level/Area for unplaced rooms, one staged Department cell, Excel room-creation guidance, same model action footer. | [PNG](renders/data-link-rooms-light.png) | [PNG](renders/data-link-rooms-dark.png) |
| `ImportPreviewUI.xaml` | 1100 × 680; six summary counts, blank-clearing option off, All/Changes/Conflicts/Problems chips, changes-only review, per-cell problem tooltips, both Keep Revit and Take file examples, Stage changes footer. Scroll to review the remaining change rows. | [PNG](renders/import-preview-light.png) | [PNG](renders/import-preview-dark.png) |
| `ColumnsUI.xaml` | 640 × 600; search, fixed-column reminder, five checked parameters, Instance/Type tags, mixed Select All state, Hide Unchecked, Fire Rating selected for Up/Down reordering, OK/Cancel. | [PNG](renders/columns-light.png) | [PNG](renders/columns-dark.png) |

## Re-render

From the repository root on Windows with Windows PowerShell and WPF:

```powershell
powershell -NoProfile -STA -ExecutionPolicy Bypass -File docs/mockups/data-link/render.ps1
```

The script starts a separate STA process for each state/theme, calls the existing
`dev-scripts/render_xaml.ps1`, fills the named controls from `sample-data.json`,
selects `UI_tabs` with `-Tab 0` / `-Tab 1`, and writes eight PNGs to `renders/`.
The final line should be `Summary: 8 rendered, 0 failed`. The real shared styles
and theme-specific logos are injected by the renderer as `OABaseWindow` does.
No shared source or existing mockup is copied over or changed.

To render one state directly:

```powershell
powershell -NoProfile -STA -ExecutionPolicy Bypass -File dev-scripts/render_xaml.ps1 -Xaml docs/mockups/data-link/DataLinkUI.xaml -Theme dark -Out docs/mockups/data-link/renders/data-link-rooms-dark.png -SampleData docs/mockups/data-link/sample-data.json -Tab 1
```

## Sample data and design assumptions

- All project names, element IDs and totals are fictional. `sample-data.json`
  contains 12 representative door/wall rows, 12 room rows, 14 import-review cells
  and eight parameter choices. The full-project counts illustrate a larger
  model: 184 doors + 1,056 walls = 1,240 elements; 78 placed + 6 unplaced + 2
  redundant = 86 rooms. IDs and room numbers are strings. Dimensions include
  `2100 mm`; an Arabic Comments cell demonstrates script shaping and fallback.
- The two main tabs and the preview show independent snapshots. Elements has
  three staged cells, Rooms has one, and the preview represents a new import.
  Export/import and profile loading are shown disabled while edits are staged;
  disabled-control tooltips explain the prerequisite. No Excel action is labelled
  as a live connection. Column header arrows indicate planned filters; native
  sorting is inherited from the shared DataGrid.
- Grey Width cells have per-row reasons: a door family formula or a wall type's
  layer structure. Fire Rating is labelled Type and its staged example explicitly
  affects 18 elements. Family/Type dropdown presentation is illustrative; valid
  choices must come from each element's allowed types in the implementation.
- Rooms is the rendered sample. Spaces uses the same intended column layout;
  the radio control does not load a separate fixture. The two ticked rooms are
  placed, so all four model actions are available in this snapshot. Type rows
  and rows without geometry will require capability-based action disabling.
- Existing room Level, Phase and Area are shown read-only. The import guidance
  requires Phase for a new unplaced room and leaves Level unset until placement.
  Editing existing room Phase is not settled explicitly by the plan.
- The preview assumes **valid cells can be staged while individual problem cells
  and missing rows are excluded**. Nine changes plus one Take file choice give
  ten staged cells; Keep Revit adds none. Three problem cells remain blocked.
  The missing element is reported in the summary tooltip rather than as a
  parameter-change row. Already-matching cells are omitted. These counts are
  illustrative; the mockup does not perform the three-way comparison.
- Schedules and Find & Replace are disabled and labelled **later**. Linked models
  remain outside this requested mockup. Modal/modeless lifetime and all Revit API
  behaviour remain implementation/P0 validation work.

## Visual review

All eight delivered PNGs were opened and visually reviewed. The final renders
show readable light/dark controls and complete visible grid rows.

Open every PNG at its native size after re-rendering. Check header/tab contrast,
Arabic text, units, staged-cell boundaries, read-only contrast, status pills,
conflict choices, and the fixed footer. Tooltips are present in XAML; they are not
captured in the static PNGs. This is offline WPF design validation, not live Revit
acceptance.

Validation on 2026-11-21: all eight renders succeeded; the three XAML files passed
XML/resource/button checks and post-write review. The full repository gate ended
`Summary: 34 passed, 1 failed`: the existing `test_autocad_post.py` live AutoCAD
check exited with a current-profile setup error. Its scratch drawings were copies;
no AutoCAD or shared-source fix is included in these mockups.
