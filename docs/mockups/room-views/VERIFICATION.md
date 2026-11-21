# Room Views — development verification, 21 November 2026

Branch: `feature/room-views-v1`. No commit, branch switch, model save, sync or
live Revit write was performed.

| Check | Result |
|---|---|
| Full `python -u dev-scripts/run_checks.py` | **Summary: 41 passed, 1 failed** |
| Final targeted `test_room_views_logic.py` | **9 tests passed** |
| Final validator | All checks passed; 143 Python files / 43 pushbutton folders |
| Room Views WPF | All three expanders, disabled-room binding and normal/minimum widths passed in both themes |
| UI reference audit | All XAML event handlers and explicitly referenced controls resolve; no Revit writes in editor |
| Line endings | `run_checks.py` retains CRLF throughout (147 lines, zero lone LF) |
| Ribbon | Three pushbuttons in Column2.stack; no stack bundle.yaml existed to amend |
| Post-write XAML review | One new XAML reviewed; no findings |
| Live Revit 2022–2026 acceptance | **Not run**, pending owner testing using the bundle's TEST_CASES.md |

The full runner's only failure was the pre-existing AutoCAD integration test:
`test_autocad_post.py`, `test_real_run_clean_viewports_and_outside_entities`,
line 349 (`proc.returncode` was 1). AutoCAD 2027 **is installed**; its Core
Console failed immediately with:

```text
FATAL ERROR:  Problem with setting up current profile.
```

This is not the requested "AutoCAD not installed" exception. The gate is not
green. Neither AutoCAD settings nor the existing test/source were modified.

`acad.err` was removed. Automatic approval review rejected shell deletion of
the generated `Microsoft/Windows/PowerShell/ModuleAnalysisCache` file with
`blocked by policy`; that directory remains as an untracked test artifact.

## Render evidence

`render_xaml.ps1` generated `renders/RoomViewsUI-light.png` and
`renders/RoomViewsUI-dark.png` from the production XAML, using
`sample-data.json`. The WPF smoke test generated six additional populated
renders (`RoomViewsUI-{callout,elevation,section}-{light,dark}.png`). All eight
PNGs were visually inspected, including the expanded elevation/section controls.
No clipped controls were observed at the normal size; layout checks also passed
at the 1080-pixel minimum window width. All displayed rooms are offline samples.

## Evidence boundary

Geometry, naming, duplicate handling, room rollback, group rollback, Pending
handling and post-commit read-back mismatch reporting were tested with detached
data/fake transactions. Actual Revit view creation, template behavior, marker
rotation, worksharing and undo need live acceptance. The complete API inventory
and compatibility evidence are in the bundle's `API_MEMBERS.md`.
