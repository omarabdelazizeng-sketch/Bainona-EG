# Panel Filling — Revit test cases

Tool version under test: **1.0.0.0 pending test** (`script.py` and `bundle.yaml`).
Run on a disposable copy of the model, Revit 2024.2 unless stated. Record the
pyRevit output and a screenshot of the panel schedule for each case.

| # | Case | Steps | Expected | Result |
|---|---|---|---|---|
| 1 | DB-B1 matches the colleague's sample | Open DB-B1 panel schedule, run, Write all | Load Name, Location, Number/Type/Power-T 1-4 identical to the BEC button's result of 14.12.2026 | |
| 2 | Start from panel schedule view | Active view = a panel schedule, run | Combo pre-selected to that panel, grid filled | |
| 3 | Start from selection | Select exactly one panel in a plan, run | Combo pre-selected to it | |
| 4 | Start with nothing | No schedule, no selection, run; pick a panel in the combo | Grid empty until a panel is picked, then filled; switching panel refills | |
| 5 | Missing BEC parameters | Pick a panel whose circuits lack e.g. Power-T3 | Red banner lists the missing names; Write disabled | |
| 6 | Spare / Space skipped | Panel with spare and space slots | They do not appear in the grid and are not written | |
| 7 | Linear light metres | Circuit with linear lights (instance Length + POWER) | Type "<mark>/m", Number = total metres (2 dp), Power-T = kW per metre | |
| 8 | Manual Location kept | Type a Location by hand on a circuit whose computed Location contains "-", run | Note "kept manual Location ..." and the typed text stays | |
| 9 | Power-T unit | After Write, read Power-T1 in the schedule for a known 0.05 kVA light | Schedule shows 0.05 in the parameter's unit (kVA / kW / number), not a scaled value | |
| 10 | Untick a row | Untick one circuit (also try Shift-click range + Space) and Write | Unticked circuits unchanged | |
| 11 | Undo is one step | Write, then Ctrl+Z once | Every written value reverts; undo list shows "Panel Filling - <panel>" | |
| 12 | Revit 2026 | Run on Revit 2026 | Window opens, preview and Write work, no IntegerValue error | |
| 13 | Theme | Switch Theme to dark, run | Window readable, no hard-coded colours | |
| 14 | Re-run after a type is removed | On a written circuit with 2 types, delete every device of type 2, run again | Shared parameters hidden when empty: slot 2 blanked. Any other binding: Notes says "slot 2 left as it is ... clear it by hand", slot 2 unchanged (not half-blanked), output lists no exception | |
| 15 | Wall-mounted light | Light fixture on a wall at ~0.8 m, room below has another name | Location is the fixture's own room; if it shows the room below, report it (lights are dropped 1 m before the room search) | |
