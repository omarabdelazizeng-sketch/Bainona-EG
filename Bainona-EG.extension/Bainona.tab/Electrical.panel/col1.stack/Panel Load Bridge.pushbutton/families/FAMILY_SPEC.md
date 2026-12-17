# Panel Load Bridge — carrier families

Seven small families, one per load classification. Each is a "shell": no 3D geometry, no
symbols, just an electrical connector and a load value. The tool places them fresh in the host
model instead of copying real devices out of the links, so nothing heavy comes across.

| File | Load classification |
|---|---|
| `PLB_Load_LIGTHING.rfa` | `LIGTHING` (spelled like this in the project) |
| `PLB_Load_SOCKET.rfa` | `SOCKET` |
| `PLB_Load_SOCKET-1.rfa` | `SOCKET-1` |
| `PLB_Load_HVAC.rfa` | `HVAC` |
| `PLB_Load_WH.rfa` | `WH` |
| `PLB_Load_Motor.rfa` | `Motor` |
| `PLB_Load_Spare.rfa` | `Spare` |

The classification name in each family must match the project's classification **letter for
letter**. If it does, Revit reuses the project's own classification. If it does not, Revit adds
a new one and the schedule gets a stray row.

## What is inside every family

| Item | Value |
|---|---|
| Template | `Electrical Fixture.rft` (non-hosted, so it never needs a wall or face) |
| Geometry | None |
| Connector | 1 electrical connector, Power - Balanced, 1 pole, power factor driven by `BEC Bridge PF` |
| Classification | The one in the file name, set on the connector |
| Instance parameter `BEC Bridge Load` | Apparent Power, drives the connector's Apparent Load. Default 100 VA |
| Instance parameter `BEC Bridge Voltage` | Electrical Potential, drives the connector's Voltage. Default 230 V |
| Instance parameter `BEC Bridge PF` | Number, drives the connector's Power Factor. Default 1.0. The tool sets it to the source DP's overall diversity (see below) |
| Types | One, called `Default` |

The tool already looks for `BEC Bridge Load` first, so the load-writing code is unchanged.

## Verified (Revit 2024.2, rolled back afterwards)

Each family was loaded, placed next to SMDB-F2, circuited to it, and given 1000 VA. Each one
gave a circuit of exactly 1000 VA, the right classification name, 230 V, 1 pole, and no extra
classification added to the project. The test instance and family were rolled back every time.

## Limits to know about

- No graphics, so an instance is invisible. Find it through its Comments, its workset, or a schedule.
- 1 pole only. A real 3-phase circuit is approximated by single-pole carriers.
- Power factor is not a real power factor. The tool uses it to carry the source DP's overall
  diversity, so the board's schedule shows Load After Diversity in its True Load columns. A
  carrier left at the default 1.0 shows true load = connected load.
- The element and circuit count per DP does not drop. The saving is geometry and family weight.
- Each file is about 436 KB. That is template overhead, not geometry.

## Adding a new classification

1. Copy the build recipe: new family from `Electrical Fixture.rft`, add an electrical connector
   on the centre reference plane, set the classification (create it by name if the template does
   not have it), add the two parameters above and associate them, save as `PLB_Load_<NAME>.rfa`.
2. Repeat the test above before shipping it.
