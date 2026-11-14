# TEST_CASES — Ramp Builder v6.0 (Boundary + Slope Path)

`TEST_CASES.md` covers the v5 centreline mode. This file covers the new mode
and the regressions v6 could cause in the old one.

## Run first — no Revit needed

```bash
python dev-scripts/test_rb_geometry.py
```

```bash
python dev-scripts/test_ramp_standards.py
```

```bash
python dev-scripts/validate.py
```

145 checks across the two suites cover slope parsing, the profile solver,
station projection, rib clipping, crease insertion, axis reversal, and the
unit conversions. They will not catch anything about how Revit reacts —
that is what the rest of this file is for.

---

## Mode switch

- [ ] Click the tool → a chooser appears with **Centreline + Width** and
      **Boundary + Slope Path**, before anything is picked
- [ ] Escape / close the chooser → nothing happens, no error
- [ ] **Centreline + Width** → behaves exactly as v5.1 did

## Path-mode regression (v6 refactor moved shared helpers into `rb_geometry`)

- [ ] Straight two-line path, 1500 wide → same floor as before the refactor
- [ ] Arc path → still smoothly tessellated, cross-sections level
- [ ] Right-angle corner at full width → still mitered, not cut diagonally
- [ ] Ramp too wide for a corner → still the "too wide for the corner" dialog

## Boundary picking

- [ ] Pick 4 lines forming a rectangle → accepted
- [ ] Pick a trapezoid (two unparallel long edges) → accepted
- [ ] Deliberately leave one corner open by ~50 mm → clear message naming the
      gap size and its x/y, in document units, and **no floor is created**
- [ ] Leave a corner open by ~0.5 mm → snapped silently, floor created
- [ ] Boundary drawn as two arcs meeting end to end → accepted (no minimum
      element count)
- [ ] Escape the boundary pick → exits quietly
- [ ] Self-crossing outline → plain-language "outline appears to cross itself"
      rather than a raw Revit stack trace

## Slope axis

- [ ] One axis line → grid shows a single row, hint says so
- [ ] Three collinear lines end to end → grid shows three rows in order from
      the base end
- [ ] Two axis lines at 90° → rejected, naming the segment and the angle
- [ ] An arc as an axis line → rejected, suggesting two ramps and a landing
- [ ] Axis drawn well short of the outline → Yes/No warning stating how far
      the ramp runs past it; **No** cancels without creating anything

## Profile and the solver

- [ ] Type `12%`, `1:8` and `0.125` in three rows → all parse, Resolved column
      shows both forms
- [ ] Type nonsense in a row that is not solved → Create is blocked with a
      readable message
- [ ] Set **Solve slope for** to the main run, base −3.00 → top 0.00,
      transitions 2 m at 6% → solved slope is arithmetically correct and the
      status says "lands exactly on the top level"
- [ ] Set **Solve** to *Nothing* with slopes that do not reach the top level →
      status says how far off it will end, and by how much, but Create still
      works
- [ ] Solved slope comes out over 50% → status flags it as a probable mistake
- [ ] Swap levels button → base/top and both offsets swap, status recomputes
- [ ] Change a level or an offset → status recomputes live

## The built geometry — the part that matters

- [ ] Rectangle + one axis line → matches an equivalent centreline-mode ramp
- [ ] Trapezoid → width varies, and a section cut across the ramp at several
      points shows a **level** cross-section every time (no twist)
- [ ] Three-segment car ramp → section along the ramp shows **two sharp
      creases** at exactly the segment boundaries, not rounded transitions
- [ ] L-shaped outline (with a straight axis) → builds; the arms fan correctly
- [ ] Boundary with an arc edge, **Replace curved boundary edges** unticked →
      does it slope correctly? *(This is the one open API question — Revit was
      not available to probe `DrawPoint` on curved floor edges. If the ramp
      comes out flat or distorted, tick the box.)*
- [ ] Same boundary with the box ticked → slopes correctly, faceted sketch
- [ ] "Ramp runs the other way" → the ramp climbs from the opposite end; row 1
      still means the segment at the base level, and typed slopes stay put
- [ ] **Keep the ramp flat past the ends** ticked, axis shorter than the ramp →
      the overhang is level
- [ ] Same unticked → the overhang keeps climbing at the end slope
- [ ] Undo once → the whole ramp disappears (single transaction)

## Compliance report

- [ ] Vehicular Generic on a 15% car ramp → passes, one row per segment
- [ ] Same ramp against ADA → fails, and names the segment that is too steep
- [ ] Report scrolls when there are more rows than fit
- [ ] Narrowest measured width is reported and looks right on a trapezoid
- [ ] Millimetre model, 800 mm wide, ADA → **fails** on width (minimum 900 mm)
      *(before v6 this passed — 800 was compared against 0.9)*
- [ ] Imperial model → limits are shown in feet, not metres

## Edge cases

- [ ] Floor type with no SlabShapeEditor → flat floor + graceful message
- [ ] Base level = top level → flat ramp, no error
- [ ] Very large outline (> 4000 shape points) → Yes/No warning first
- [ ] Some shape points rejected by Revit → the "N of M points refused" message
      appears, pointing at the curved-edge workaround
- [ ] Cancel the settings window → nothing created
