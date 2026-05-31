# Bundled Opening Families — Authoring Walkthrough

The Clash Openings tool **auto-loads** two void families from this `families/`
folder if they aren't already in the project, so end users never pre-load
anything. You author these two `.rfa` files **once** in the Revit family editor
and drop them here.

> Graceful fallback: if a `.rfa` is missing, the tool just lets the user pick
> their own loaded Generic Model family in the dialog — nothing breaks.

Budget ~10–15 minutes. The steps below name the standard menus; exact labels
vary slightly by Revit version, but the **constraints** (instance, shared,
centered, axis mapping) are what matter and must match exactly.

---

## The contract the tool depends on

The tool finds families **by name** and writes **by parameter name**, and its
placement math (`place_and_orient_void`) aligns the family's **local Y** with
the MEP run. So all of this must be true:

| File (exact) | Family name (exact) | Used for |
|---|---|---|
| `BEC Opening Rect.rfa`  | `BEC Opening Rect`  | rect MEP (rect duct, cable tray) + square fallback for round MEP |
| `BEC Opening Round.rfa` | `BEC Opening Round` | round MEP (pipe, conduit, round duct, flex) |

| Param | Drives | Axis | Type | Binding | Shared? |
|---|---|---|---|---|---|
| `dx` | width    | local **X** | Length | **Instance** | **Yes** |
| `dz` | height   | local **Z** | Length | **Instance** | **Yes** |
| `dy` | depth    | local **Y** (through the host) | Length | **Instance** | **Yes** |
| `d`  | diameter | round only  | Length | **Instance** | **Yes** |

Three non-negotiables:
1. **Instance**, not Type (a Type param makes every void resize together — the
   tool detects this and logs *"value did not stick … likely a TYPE parameter"*).
2. **Shared**, or the size columns stay blank in the report schedule.
3. **Centered on the origin in all three axes** — the tool places the family at
   the clash midpoint, so the void must straddle the host symmetrically.

---

## Step 0 — Shared parameter file (once)

1. **Manage → Shared Parameters**.
2. **Create…** a new `.txt` shared param file (or open your office one).
3. **New** group, e.g. `BEC Openings`.
4. Add four parameters, **Discipline = Common, Type = Length**:
   `dx`, `dz`, `dy`, `d`.
5. OK. (Keep this `.txt` somewhere stable — you only need it while authoring.)

---

## Step 1 — `BEC Opening Rect.rfa`

### Create + category
1. **File → New → Family → "Metric Generic Model.rft"** (non-hosted).
2. **Create → Family Category and Parameters** → confirm *Generic Model* and
   tick **"Cut with Voids When Loaded"**. OK.

### Width (dx) along X — in a plan view (Ref. Level)
3. Draw **two reference planes** parallel to the **Center (Left/Right)** plane,
   one each side of center.
4. Select all three (left RP, center plane, right RP) with an **aligned
   dimension**, then click the **EQ** toggle so the two outer planes stay
   symmetric about center.
5. Add a second **aligned dimension** spanning just the two outer planes →
   **Label → Add parameter…** → **Shared**, pick `dx`, **Instance**. This is the
   overall width.

### Height (dz) along Z — in a front elevation view
6. Repeat steps 3–5 with two **horizontal** reference planes above/below the
   **Ref. Level**, EQ-centered, the overall dimension labeled `dz` (Shared,
   Instance).
   *(Tip: many authors center height on the Ref. Level; if you center on a
   different plane, just make sure the void is symmetric about the origin.)*

### The void box (depth dy along Y)
7. **Create → Void Forms → Void Extrusion**. Set the work plane to the
   **Center (Front/Back)** reference plane.
8. Sketch a rectangle and **lock its 4 edges** to the `dx` and `dz` reference
   planes (padlocks closed) so the profile is fully driven by the params.
9. Finish the sketch. In Properties set the extrusion to be **symmetric about
   the work plane**: **Extrusion End = `dy`/2** and **Extrusion Start =
   `-dy`/2`** — or associate End/Start to a formula. Easiest robust route:
   set **Extrusion Start** and **Extrusion End** to `=dy/2` and `=-dy/2` via the
   **Associate Family Parameter** / formula so the box is centered on Y.
   *(If your version won't take a negative start, offset the work plane by
   `-dy/2` and extrude `dy` — same result: centered on the origin.)*
10. Make sure the void **Cuts** the (empty) solid context — for a pure void
    family there's no solid to cut here; the cut happens in the project via the
    tool. Just confirm the form is a **Void**.

### Finish
11. **Flex test** (critical): Family Types → change `dx`, `dz`, `dy` to a few
    values → the box should resize **symmetrically about the origin** every time.
12. Save as **`BEC Opening Rect.rfa`** in this `families/` folder.

---

## Step 2 — `BEC Opening Round.rfa`

1. New family → **Metric Generic Model.rft**, tick **"Cut with Voids When
   Loaded"**.
2. **Void Extrusion** on the **Center (Front/Back)** plane: sketch a **circle**
   centered on the origin.
3. Dimension the **diameter** (or radius) and **Label → Shared `d`, Instance**.
   If you label a radius, give it value `d/2` via formula.
4. Center the extrusion on Y exactly as in Step 1.9 and label its length `dy`
   (Shared, Instance).
5. Flex `d` and `dy` → cylinder resizes symmetrically about the origin.
6. Save as **`BEC Opening Round.rfa`** here.

---

## Step 3 — Verify against the tool

- [ ] Both files named **exactly** `BEC Opening Rect.rfa` / `BEC Opening Round.rfa`
- [ ] Family names inside match (Revit uses the filename, but confirm)
- [ ] `dx` `dz` `dy` `d` are **Instance** + **Shared** + **Length**
- [ ] Flexing keeps the void **centered on the origin** (all 3 axes)
- [ ] **"Cut with Voids When Loaded"** is ticked on both
- [ ] Drop both into this folder → run Clash Openings → both appear
      **pre-selected** in the dialog with no manual loading

---

## Troubleshooting — tool message → cause

| Tool log / behavior | Likely cause | Fix |
|---|---|---|
| `PARAM FAIL … dx=not found` | param name mismatch or not in this family | rename to `dx`/`dz`/`dy`/`d`, or change the names in the dialog |
| `… value did not stick … likely a TYPE parameter` | param is **Type**, not Instance | recreate the size params as **Instance** |
| Schedule size columns blank | params are **family**, not **shared** | recreate `dx/dz/dy/d` as **Shared** |
| Void sits off to one side of the wall | not centered on origin (esp. along Y) | apply EQ on width/height; make the extrusion symmetric about Y |
| `WARN: struct … cannot be cut with void` | host category can't host an instance void cut | expected for some in-place / foundation cases; cut manually |
| Family doesn't pre-select | filename/family-name mismatch | match the exact names in the table above |
