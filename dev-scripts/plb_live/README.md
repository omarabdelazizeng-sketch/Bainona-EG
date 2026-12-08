# Panel Load Bridge live test kit

These scripts are ExternalEvent bodies for the Revit 2025 orchestrator. They
expect the harness globals `uiapp`, `doc`, `inputs`, and `out`. They do not
launch Revit or call the tool's windows. Run them in a real Revit API context.

## 1. Build the fixture (K1)

Use a new, disposable folder. The builder creates `_families/Panel.rfa` only
when the Autodesk library has no usable electrical panelboard family, plus
`APT_T01.rvt`, `PODIUM.rvt`, and `HOST_FED.rvt`. It saves and closes those
documents, then tries to activate `HOST_FED.rvt`. It logs every API step,
exception traceback, panel name/role/circuit/total, link, and attachment type.
If activation is unavailable in the ExternalEvent context, open the saved host
manually before K2.

Exact inputs dictionary (use the actual tool family folder from this checkout):

```python
{
    'root': r'D:\Dev\PLBTest',
    'families': r'D:\Dev\repos\Bainona-EG\.claude\worktrees\sweet-goldberg-d0999a\Bainona-EG.extension\Bainona.tab\Electrical.panel\Panel Load Bridge.pushbutton\families'
}
```

The files use a metric project template when found. Revit stores geometry in
internal feet, so P02 is created at 4 m and the second direct apartment link is
moved 60 m from the origin. The carrier values are set in their API internal
units after converting 1000/1500 VA and 230 V. Source `.rfa`, template and
sample paths are opened for reading only. All generated and overwritten files
are inside `root`.

Fixture contents:

- `APT_T01.rvt`: L01; DP-A01 with two LIGTHING circuits at 1000 VA and two
  SOCKET circuits at 1500 VA.
- `PODIUM.rvt`: SMDP-P01 has one direct 1500 VA SOCKET circuit and a feeder
  circuit from DP-POD01; DP-POD01 carries one 1000 VA LIGTHING circuit.
  SMDP-P02 at 4 m has no circuits. APT_T01 is attached at the origin.
- `HOST_FED.rvt`: MDP, un-fed SMDP-T01-L01, and SMDP-T01-L02 fed by MDP.
  PODIUM is attached at the origin. APT_T01 is also linked directly at 60 m.

## 2. Run the real tool headlessly (K2)

Use the active `HOST_FED.rvt`. Each call imports the current worktree's real
`script.py`, clears cached `bainona*` / `plb_window` modules, puts `lib` and
the bundle first on `sys.path`, substitutes only the two windows, TaskDialog,
and pyRevit output, then calls `main()`. It records the real tool rows before
the build, and reads back tagged host panels, feeder names, totals, carriers,
and recursively linked source panels afterward. It appends `SCENARIO ...`
with the number of explicit assertions passed and failed.

For Fill runs, the fake grid applies the real window's pure
`build_panel_names` helper with the XAML default `{Panel}-{#}` pattern and
then runs the real duplicate-name and target-board clash checks. This keeps
headless row names and duplicate diagnostics aligned with the visible Revit
window; it does not simulate WPF interaction.

Exact common inputs (set `scenario` to one of the values below):

```python
{
    'bundle': r'D:\Dev\repos\Bainona-EG\.claude\worktrees\sweet-goldberg-d0999a\Bainona-EG.extension\Bainona.tab\Electrical.panel\Panel Load Bridge.pushbutton',
    'lib': r'D:\Dev\repos\Bainona-EG\.claude\worktrees\sweet-goldberg-d0999a\Bainona-EG.extension\lib',
    'scenario': 'connect'
}
```

Run these scenarios as separate ExternalEvents in this order:

1. `connect` — connects selected host SMDPs to MDP and copies linked SMDPs.
2. `connect_rerun` — runs connect twice in the same call and checks idempotence
   on the second run. This assumes the first `connect` was run already.
3. `fill_copy` — selects the SMDP-P01 copy as the Fill target and runs the real
   DP scan/build path. It checks for a nested APT DP whose Source includes
   PODIUM and for the tool's `SMDP copy comparison` output line.
   It then runs a `capacity_probe` in the same call: the same target with the
   filter cleared and every row ticked, answering No to the capacity prompt
   (the third DP finds 3 free poles but none side by side), and checks that
   the warning names the SMDP-P01 copy and nothing is built.
4. `fill_tower` — selects SMDP-T01-L01 and records the default T01 filter and
   resulting row names/sources. The stand-in already on SMDP-P01 must be
   offered UNTICKED as a move and stay on SMDP-P01.
5. `fill_tower_move` — same target, ticks the move row; checks it is now fed
   by SMDP-T01-L01 and the log says "moved from SMDP-P01".

The fake grid keeps the tool's tick defaults and applies the real window's
`_visible_rows` filter; it only ticks more where a scenario above says so.
Every Fill scenario checks that each stand-in built or updated in the run is
fed by the target board.

For each call, the exact inputs dict is the common dict above with only
`'scenario'` changed to the literal scenario name. If a requested target is
absent, the driver logs a warning and selects the first available choice; the
scenario checks should then fail with the selected target recorded.

### What the PASS lines check

- **connect**: connect mode selected MDP; host SMDP-T01-L01/L02 rows appear;
  L02 is untickable; linked SMDP-P01/P02 rows appear; P01 status mentions the
  skipped DP feeder; host L01 is fed; tagged P01 and P02 stand-ins exist; P01
  carrier apparent load matches the real source row's direct load within 1%;
  P02 has no carriers.
- **connect_rerun**: the connect assertions run again; P01's row indicates an
  existing copy/update; the SMDP-tagged panel count is unchanged by pass two.
- **fill_copy**: selected target is the SMDP-P01 copy; a nested DP row sourced
  through PODIUM is present if Revit resolves it on the target level; the real
  tool prints its SMDP copy comparison line. The row inventory is always logged
  even if no nested DP passes the level filter.
- **fill_tower**: selected target is SMDP-T01-L01; the real setup choice's
  tower-derived filter is T01; retained rows are listed with their sources,
  and all are checked for T01. All names of tagged stand-ins are logged.

The script does not suppress production exceptions: each call logs the
traceback and final model readback. An assertion failure does not imply that
the corresponding Revit API call failed; inspect the adjacent tool output and
readback. Revit writes are real and remain in the disposable test folder/model.

## 3. Cleanup

Close `HOST_FED.rvt` and any linked or source documents Revit keeps open, then
delete the entire disposable root folder, for example `D:\Dev\PLBTest`.
Do not point `root` at a project or user data folder: K1 overwrites matching
fixture filenames inside it.

## Notes for the Revit runner

The fixture setup intentionally fails loudly when the installed panel family,
carrier connectors, electrical settings, or project template do not support the
requested network. Save the full `out` list for diagnosis; do not report
headless assertions as passed if the matching `SCENARIO` line reports failures.

## 4. Run the real tool windows on another model

`ee_launch.py` runs this checkout's real `script.py` (real WPF windows) inside an
ExternalEvent, without touching the installed pyRevit extension. Call it through
the pyRevit MCP `run_query` with script
`from System.IO import File
exec(compile(File.ReadAllText(inputs['harness']), inputs['harness'], 'exec'))`
and inputs `harness` (this file), `script` (the bundle's `script.py`), `bundle`,
`lib`, and `log`. The log gets `finished ok` or a traceback when the tool exits.
Use it only on a detached copy of a real model, and never save that model.
