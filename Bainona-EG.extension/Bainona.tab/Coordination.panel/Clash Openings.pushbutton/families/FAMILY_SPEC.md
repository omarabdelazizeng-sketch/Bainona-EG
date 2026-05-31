# Bundled Opening Families — Authoring Spec

The Clash Openings tool **auto-loads** two void families from this `families/`
folder if they aren't already in the project, so end users never have to
pre-load anything. You author these two `.rfa` files **once** in the Revit
family editor and drop them here. After that the tool ships them with the
extension and loads them on demand.

> The tool degrades gracefully: if a `.rfa` is missing, it falls back to
> letting the user pick their own loaded Generic Model family in the dialog.

---

## Why these exact names / parameters

The tool looks up families **by name** and writes **by parameter name**:

| File (must match exactly) | Family name | Used for |
|---|---|---|
| `BEC Opening Rect.rfa`  | `BEC Opening Rect`  | rectangular MEP (rect duct, cable tray) and the square fallback for round MEP |
| `BEC Opening Round.rfa` | `BEC Opening Round` | round MEP (pipe, conduit, round duct, flex) |

If you rename anything, update `BUNDLED_FAMILIES` in `script.py` and/or the
parameter-name defaults in the dialog.

---

## Shared parameters (required for the schedule)

Create these in a **shared parameter file** (Manage → Shared Parameters), group
"Dimensions", type **Length**, then add them to the families as **Instance**
parameters. They MUST be shared or the size columns stay blank in the
"OA Clash Openings" schedule.

| Param | Drives | In family |
|---|---|---|
| `dx` | opening width  | local **X** (rect family) |
| `dz` | opening height | local **Z** (rect family) |
| `dy` | opening depth  | local **Y** — along the MEP run (both families) |
| `d`  | opening diameter | round family |

---

## BEC Opening Rect.rfa

1. New family → **Metric Generic Model** template (non-hosted).
2. Family category settings: tick **"Cut with Voids When Loaded"**.
3. Create a **void extrusion** (a void box) centred on the family origin
   (origin at the CENTER of the box, not a corner).
4. Label the box dimensions to the shared instance params:
   - width  → `dx`  (along X)
   - height → `dz`  (along Z)
   - depth  → `dy`  (along Y / the extrusion direction)
5. Flex the params to confirm the void resizes symmetrically about the origin.
6. Save as `BEC Opening Rect.rfa` in this folder.

## BEC Opening Round.rfa

1. New family → **Metric Generic Model** template (non-hosted).
2. Tick **"Cut with Voids When Loaded"**.
3. Create a **void extrusion of a circle** (a void cylinder) centred on the
   origin, extruded along **Y**.
4. Label:
   - circle diameter   → `d`  (radius = `d` / 2)
   - extrusion length  → `dy`
5. Flex to confirm symmetric resize about the origin.
6. Save as `BEC Opening Round.rfa` in this folder.

---

## Orientation contract (must match the tool's placement math)

`place_and_orient_void()` rotates the instance so the family's **local Y**
aligns with the MEP run direction. So author both families with:

- **Y** = the depth axis (the direction the void is extruded through the host)
- **X** = width, **Z** = height (rect)
- origin at the void's geometric center

Get this right once and every placed opening lines up with its MEP run and
pokes cleanly through both faces of the structural element.
