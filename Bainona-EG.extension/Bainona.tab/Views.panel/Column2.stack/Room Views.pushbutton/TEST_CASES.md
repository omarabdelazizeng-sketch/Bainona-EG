# Room Views 1.0.0.0 — pending test

No live Revit model was changed during development. Offline checks cover naming,
geometry, room-level transaction orchestration and WPF layout; they do not prove
that view creation, marker rotation or template interactions work in Revit.

## Start

1. Use a **test copy**, in each supported Revit release (2022–2026). Fully restart
   Revit after installing the new `lib/bainona/room_views_logic.py`; Reload alone
   does not refresh shared Python modules.
2. Prepare two rectangular rooms on Level 01, one room rotated 30 degrees on
   Level 02, one L-shaped room, one room with an island/curved boundary, an
   unplaced room and a placed zero-area room. Include Arabic names and number
   `001`. Create floor plans in two phases; include two plans on Level 01.
3. Open Views → Room Views. Check the output source path is THIS worktree and
   the version is `1.0.0.0`. This is the third button in Column2.stack.

## Selection, validation and settings

| Test | Expected |
|---|---|
| Open / Cancel / native X / Esc | No model changes; Cancel does not save settings. |
| Search, level filter, change phase | Only host rooms in chosen phase shown. Ticked rooms hidden by search still count; another phase never counts. |
| Unplaced / zero-area room | Listed, tick disabled; tooltip exactly `Room is not placed`. |
| Tick visible / Clear phase | Changes only eligible displayed rows / all ticks in current phase. |
| Ctrl-select rows then Ctrl-click tick | All selected eligible rows acquire clicked tick value. |
| Tick first row, Shift-click fifth tick | Display-order range acquires clicked value; disabled rows stay unticked. Repeat after sorting. |
| No room / no kind / no elevation direction | Create disabled with a clear reason. |
| Room level has no floor plan in phase | Create disabled for callouts/elevations; sections alone still work. |
| Choose second host plan, change options | Host selection survives; callout and marker appear in that plan. |
| Offset blank / `abc` / `-1` / `NaN` / `Inf` | Create disabled for enabled kind. Zero is valid. Rotation accepts finite positive/negative degrees. |
| Unknown/malformed naming token, blank name | Create disabled with naming error. |
| Pattern `{Number}-{Name}-{Level}-{Dir}-{#}` | Preview retains Arabic and `001`; counter runs through room/kind/direction order. |
| Existing view/template with same name, different case | Preview and created names add `(2)`, `(3)` without collisions. |
| Click Create, reopen | Options and types/templates/phase/host plans restored from `%APPDATA%\Bainona\room_views.json`; ticks are session-only. |
| Change search/pattern rapidly, close | Text remains intact; debounce stops when window closes. |
| Light/dark, resize to minimum, expand all, scroll | Text and buttons readable; all controls reachable. |

## Creation and numerical checks

1. Tick two valid rooms, enable all kinds, four elevation directions, templates
   `<None>`, scale 50. Summary must show **14 views for 2 rooms** (1 + 4 + 2 each).
   Create. There must be two callouts, two markers hosting eight elevation views,
   and four sections. Inspect output: each view exists with its reported name,
   no template, and the chosen phase. Existing rooms/walls are unchanged.
2. Callouts only, rectangle offset 300 mm: measure every side in host plan axes.
   Repeat with a rotated crop/rotated host plan. The room must remain inside.
3. L-shaped room, room-boundary crop, offset 300 mm: crop follows the outer loop
   outward (not inward). Try 0 mm, a curved boundary and a large offset that
   cannot be trimmed. Unsupported/invalid shape must keep the rectangle and
   report the reason. Multiple loops must report use of the largest outer loop.
   Curves are tessellated into straight crop segments, explicitly reported.
4. Elevations: origin equals `Room.Location.Point` (the room location, which a
   user may have moved; it is not recomputed as a polygon centroid). In Project
   north mode N looks toward model +Y, E +X. Check the wall seen in each named
   view, including in a plan rotated on screen. True north is not used.
5. Longest-edge alignment on the 30-degree room: E/B/2 runs along the longest
   boundary chord; N/A/1 is its CCW perpendicular. Add +15 degrees rotation and
   check the marker. Letters/numbers relabel the same axes. Untick E and W:
   final model must contain one marker with N/S views only and no orphan views.
   Internally four marker views are created to read their real directions, then
   unticked views are removed in the same room transaction before read-back.
6. Elevation side=150, top=200, bottom=100 mm: width covers the room boundary
   projection plus 150 mm each side; top is 200 mm above the room bounding-box
   top; bottom is 100 mm below level elevation. Check far clip sees room walls.
7. Sections: two perpendicular cuts pass through the room location, aligned to
   longest boundary chord, at scale 50. Width/height cover the projected room
   plus the section offset. Far depth equals **full projected perpendicular
   room extent + offset**, even though the cut passes through the location.
8. Compatible templates: reported template id matches Properties. A template
   controlling scale/detail must report its effective override. Test incompatible
   templates and templates controlling phase/crop/far clip: room must fail
   cleanly or report the effective override; no silent partial room.

## Failure handling and undo

1. Include one room for which the elevation type cannot host four elevations
   (e.g. an exterior marker type) or choose an incompatible template. Other valid
   rooms in the batch must commit; the failed room must leave no views/marker.
2. On a workshared test copy, have another user own the selected host plan. That
   room must report ownership and skip; do not borrow or alter the room itself.
3. Cancel Revit's failure dialog during a room commit: no rolled-back views
   counted as created. If Revit reports `Pending`, batch stops as unresolved;
   later rooms are not run. Do not claim pending work rolled back.
4. Undo **Room Views** once: all views and markers from successful rooms removed.
   Verify no automatic save/sync occurred.

## Offline commands and evidence

```text
python dev-scripts/test_room_views_logic.py
python dev-scripts/run_checks.py
powershell -STA -File dev-scripts/test_room_views_wpf.ps1 -PreviewDir docs/mockups/room-views/renders
powershell -STA -File dev-scripts/render_xaml.ps1 -Xaml "Bainona-EG.extension/Bainona.tab/Views.panel/Column2.stack/Room Views.pushbutton/RoomViewsUI.xaml" -Theme light -Out docs/mockups/room-views/renders/RoomViewsUI-light.png -SampleData docs/mockups/room-views/sample-data.json
```

Repeat the renderer with `-Theme dark` and `RoomViewsUI-dark.png`. Where `-File`
is disabled by local policy, use the existing ParseFile/GetScriptBlock method in
`run_checks.py`; do not change execution policy. All supplied screenshots use
offline sample data. See `API_MEMBERS.md` for the API review inventory.
