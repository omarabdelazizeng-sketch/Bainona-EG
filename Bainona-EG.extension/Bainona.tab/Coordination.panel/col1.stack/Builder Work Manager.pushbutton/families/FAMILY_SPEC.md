# Bainona Opening Void — Authoring Walkthrough

The Builder Work Manager tool **auto-loads** one void family from this `families/` folder if it
isn't already in the project, so end users never pre-load anything. You author this single
`.rfa` file **once** in the Revit family editor and drop it here.

> Graceful fallback: if the `.rfa` is missing, the tool just lets the user pick their own
> loaded Generic Model family in the dialog and override the parameter names — nothing breaks.
> But the metadata columns (Mark, Status, Host, MEP, Lintel) only populate if the family
> carries the shared parameters below.

Budget ~20 minutes. The steps name the standard menus; exact labels vary slightly by Revit
version, but the **constraints** (instance, shared, centered, axis mapping) are what matter and
must match exactly.

---

## The contract the tool depends on

The tool finds the family **by name**, writes **by parameter name**, and places it
**axis-aligned** (it is never rotated or tilted): the void is sized to the global bounding box of
the MEP run's path through the host, so local **X = global X**, **Y = global Y**, **Z = global Z**.
So all of this must be true:

| File (exact) | Family name (exact) | Used for |
|---|---|---|
| `Bainona_Opening_Void.rfa` | `Bainona_Opening_Void` | every MEP clash (rect duct, cable tray, pipe, conduit, round duct, flex). Round MEP is sized as a square box `W = H = OD + clearance` for v1. |

### Geometry parameters (drive the void box)

| Param | Drives | Axis | Type | Binding | Shared? |
|---|---|---|---|---|---|
| `Opening Width`  | width  | local **X** | Length | **Instance** | **Yes** |
| `Opening Height` | height | local **Z** | Length | **Instance** | **Yes** |
| `Opening Depth`  | depth  | local **Y** (through the host) | Length | **Instance** | **Yes** |

### Metadata + lintel parameters (stamped by the tool, shown in the schedule)

| Param | Type | Binding | Shared? | Set by the tool to |
|---|---|---|---|---|
| `Opening Mark`   | Text   | Instance | Yes | `"{prefix}{NNN}"`, e.g. `OPN-001` |
| `Opening Status` | Text   | Instance | Yes | `Pending` on placement |
| `Host Category`  | Text   | Instance | Yes | category of the cut element (e.g. `Walls`) |
| `Host Name`      | Text   | Instance | Yes | type/name of the cut element |
| `MEP Category`   | Text   | Instance | Yes | `Duct` / `Pipe` / `Cable Tray` / … |
| `MEP Size`       | Text   | Instance | Yes | `200 x 100 mm` or `Ø 50 mm` |
| `Linked File`    | Text   | Instance | Yes | MEP link instance name |
| `Has Lintel`     | Yes/No | Instance | Yes | `Yes` for wall openings ≥ threshold |
| `Lintel Width`   | Length | Instance | Yes | opening width + 300 mm (bearing) |
| `Lintel Height`  | Length | Instance | Yes | the Lintel Height setting (default 200 mm) |

Three non-negotiables:
1. **Instance**, not Type, for the geometry params (a Type param makes every void resize together —
   the tool detects this and logs *"value did not stick … likely a TYPE parameter"*).
2. **Shared**, or the size/metadata columns stay blank in the report schedule.
3. **Centered on the origin in all three axes** — the tool places the family at the clash
   midpoint, so the void must straddle the host symmetrically.

> **No rotation, by design.** Earlier versions tried to tilt the void to follow sloped/vertical
> runs, but Revit refuses to tilt a family instance (*"Can't rotate element into this position"*)
> and deleted the void at commit. The tool now places every void **axis-aligned** and sizes it to
> the run's **global bounding box** through the host, so it fully encloses horizontal, sloped and
> vertical runs without any rotation. The family therefore does **not** need to be Work Plane-Based;
> a plain non-hosted Generic Model is fine (a Work Plane-Based one also works — placement type is
> irrelevant now).

The metadata params have no geometric effect; they only need to be **Instance + Shared** so the
tool can write them and the schedule can read them.

---

## Step 0 — Load the shared parameters (once)

1. **Manage → Shared Parameters**.
2. **Browse…** and select `Bainona_Openings_SharedParameters.txt` from this `families/` folder
   (it ships beside this spec — do **not** recreate the GUIDs by hand, or the schedule fields
   won't line up across projects).
3. You'll see the group **`Bainona Openings`** with all 13 parameters. Leave the file selected.

---

## Step 1 — `Bainona_Opening_Void.rfa`

### Create + category
1. **File → New → Family → "Metric Generic Model.rft"** (non-hosted).
2. **Create → Family Category and Parameters** → confirm *Generic Model* and tick
   **"Cut with Voids When Loaded"**. OK. (Work Plane-Based is **not** required — the tool never
   rotates the void — but leaving it on does no harm.)

### Width (Opening Width) along X — in a plan view (Ref. Level)
3. Draw **two reference planes** parallel to the **Center (Left/Right)** plane, one each side of
   center.
4. Select all three (left RP, center plane, right RP) with an **aligned dimension**, then click
   the **EQ** toggle so the two outer planes stay symmetric about center.
5. Add a second **aligned dimension** spanning just the two outer planes → **Label → Add
   parameter…** → **Shared**, pick `Opening Width`, **Instance**. This is the overall width.

### Height (Opening Height) along Z — in a front elevation view
6. Repeat steps 3–5 with two **horizontal** reference planes above/below the **Ref. Level**,
   EQ-centered, the overall dimension labeled `Opening Height` (Shared, Instance).

### The void box (depth Opening Depth along Y)
7. **Create → Void Forms → Void Extrusion**. Set the work plane to the **Center (Front/Back)**
   reference plane.
8. Sketch a rectangle and **lock its 4 edges** to the `Opening Width` and `Opening Height`
   reference planes (padlocks closed) so the profile is fully driven by the params.
9. Finish the sketch. Make the extrusion **symmetric about the work plane** so the box is
   centered on Y: set **Extrusion End = `Opening Depth / 2`** and **Extrusion Start =
   `-Opening Depth / 2`** (via formula / Associate Family Parameter). If your version won't take
   a negative start, offset the work plane by `-Opening Depth/2` and extrude `Opening Depth` —
   same result.
10. Confirm the form is a **Void** (the cut happens in the project via the tool).

### Add the metadata + lintel parameters
11. **Create → Family Types → New Parameter → Shared**, and add each of the remaining 9
    parameters from the `Bainona Openings` group as **Instance**:
    `Opening Mark`, `Opening Status`, `Host Category`, `Host Name`, `MEP Category`, `MEP Size`,
    `Linked File`, `Has Lintel`, `Lintel Width`, `Lintel Height`.
    These drive no geometry — they just need to exist as Instance + Shared so the tool can stamp
    them and the schedule can list them.

### Finish
12. **Flex test** (critical): Family Types → change `Opening Width`, `Opening Height`,
    `Opening Depth` to a few values → the box should resize **symmetrically about the origin**
    every time.
13. Save as **`Bainona_Opening_Void.rfa`** in this `families/` folder.

---

## Step 2 — Verify against the tool

- [ ] File named **exactly** `Bainona_Opening_Void.rfa`; family name inside matches.
- [ ] `Opening Width` / `Opening Height` / `Opening Depth` are **Instance** + **Shared** +
      **Length**, and flexing keeps the void **centered on the origin** (all 3 axes).
- [ ] All 9 metadata/lintel params exist as **Instance** + **Shared**.
- [ ] **"Cut with Voids When Loaded"** is ticked.
- [ ] Drop the `.rfa` into this folder → run Builder Work Manager → it appears **pre-selected** in the
      dialog with no manual loading.

---

## Troubleshooting — tool message → cause

| Tool log / behavior | Likely cause | Fix |
|---|---|---|
| `PARAM FAIL … Opening Width=not found` | param name mismatch or not in this family | rename to the contract names, or change the names in the dialog |
| `… value did not stick … likely a TYPE parameter` | a geometry param is **Type**, not Instance | recreate the size params as **Instance** |
| Revit error `Can't rotate element into this position` → Delete Instance(s) | you're running an **old script** that still tilts the void | **pyRevit → Reload**; the current tool places voids axis-aligned and never rotates them |
| Schedule size/metadata columns blank | params are **family**, not **shared** | reload from `Bainona_Openings_SharedParameters.txt` as **Shared** |
| Void sits off to one side of the wall | not centered on origin (esp. along Y) | apply EQ on width/height; make the extrusion symmetric about Y |
| **All openings sit a constant distance _above_ (or below) the pipes** | the family is **not centered on the origin in Z** — `Opening Height` grows from the Ref. Level upward instead of symmetrically | in a front elevation, EQ-center the two height reference planes about the **Ref. Level**, so flexing `Opening Height` grows the box equally up and down |
| **Voids are the wrong depth (e.g. always 500 mm through the wall)** | in the plan view **both** horizontal dimensions were labelled `Opening Width`, so `Opening Depth` drives no geometry | re-label the dimension on the **through-host (local Y)** axis to `Opening Depth`; in plan, Width must be on X and Depth on Y |
| `WARN: struct … cannot be cut with void` | host category can't host an instance void cut | expected for some in-place / foundation cases; cut manually |
| Family doesn't pre-select | filename/family-name mismatch | match `Bainona_Opening_Void` exactly |

---

## v2 (documented, not built)

- A true **round** void family (cylinder) for round MEP, instead of the v1 square box.
- Modelled lintel beam instead of the flag-and-size `Has Lintel` / `Lintel Width/Height`.
