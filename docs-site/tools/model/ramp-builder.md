# Ramp Builder

## What it does

Builds a ramp as a single Revit floor, warped into shape with the slab shape
editor. There is no ramp family and nothing to load — you get an ordinary floor
of whatever type you choose, so it schedules, tags and cuts like the rest of the
model.

There are two ways to define one, and the tool asks which before it picks
anything:

**Centreline + Width** — draw the path the ramp follows, give it one width and
one slope. The outline is offset either side of your line and mitered at
corners, so a right-angle turn keeps its full width through the bend.

**Boundary + Slope Path** — draw the outline of the ramp itself, then draw the
line it falls along. The outline can be any shape and the width does not have to
be constant. The fall line is drawn as one line per slope, so a ramp can change
gradient part way along.

In both modes the elevation of any point depends only on how far along the ramp
it sits, so cross-sections come out level however irregular the outline is.

## When to use it

Reach for **Centreline + Width** for the ordinary case: a constant-width
pedestrian ramp between two levels, straight or curved.

Reach for **Boundary + Slope Path** when either of these is true:

- **The width varies.** A ramp that fans out at the bottom, squeezes past a
  column, or is bounded by two walls that are not parallel. There is no
  centreline that would produce that outline.
- **There is more than one slope.** A car ramp is the usual case: a shallow
  transition at the bottom so a long vehicle does not ground out, a steep main
  run, and another shallow transition at the top. Building that as three
  separate floors and stitching them together by hand is the thing this
  replaces.

## Step by step

### Centreline + Width

1. Draw the path of the ramp with model lines or arcs, joined end to end.
2. Run **Ramp Builder** and choose **Centreline + Width**.
3. Pick the path lines, then press **Finish**.
4. Set the floor type, width, which side of your line the ramp sits on, and the
   base and top levels.
5. **Create**.

### Boundary + Slope Path

1. Draw the **outline** of the ramp as a closed loop of model lines and arcs.
   It does not have to be a neat rectangle — draw the shape you actually want.
2. Draw the **slope axis**: one line per slope, joined end to end, running the
   length of the ramp. For a car ramp that is three lines — bottom transition,
   main run, top transition. For a single-slope ramp it is one line.
3. Run **Ramp Builder** and choose **Boundary + Slope Path**.
4. Pick the outline, press **Finish**. Pick the axis lines, press **Finish**.
5. In the dialog:
    - Set the floor type and the base and top levels.
    - The table has one row per axis line. **Row 1 is the segment at the base
      level.** Type a slope for each: `12%`, `1:8` and `0.125` all work.
    - Under **Solve slope for**, pick the segment you want the tool to work out.
      Type the slopes you actually care about — the transitions — and let it
      solve the main run so the ramp lands exactly on the top level.
    - Check the status panel. It tells you the resolved slope of every segment
      and whether the ramp lands on the top level or misses it, and by how much.
6. **Create**.

!!! tip "If the ramp climbs from the wrong end"
    Which way the axis runs depends on how the lines were drawn and which order
    you picked them — none of which you can see on screen. Tick **Ramp runs the
    other way** and the profile flips. Row 1 still means the segment at the base
    level, and the slopes you typed stay where you put them.

### Working out a car ramp

The common question is "I need to get from −3.00 to 0.00, my transitions are 2 m
at 6% — what does the main run have to be?" That is exactly what **Solve slope
for** answers. Set base and top levels, type `6%` in the first and last rows,
set **Solve slope for** to the main run, and read the answer off the Resolved
column. If it comes back steeper than you can accept, lengthen the main run and
watch the number drop.

## Notes & limits

!!! warning "The slope axis has to be straight in this version"
    Every axis line must be in line with the others — they mark where one slope
    ends and the next begins, not a change of direction. Build a turning ramp as
    two straight ramps meeting at a landing. A curved axis is rejected with a
    message saying so.

!!! note "The outline must close"
    Gaps under about 10 mm are closed for you. Anything wider is reported with
    its size and location and nothing is created — fix the linework and pick
    again. An outline that crosses itself is rejected by Revit; the tool
    translates that into plain language rather than showing a stack trace.

!!! warning "Curved boundary edges"
    Whether Revit's slab shape editor behaves on a floor with arc edges has not
    been confirmed in a live model yet. If a ramp with curved edges comes out
    flat or distorted, tick **Replace curved boundary edges with straight
    segments** and build it again — that trades a slightly faceted sketch for
    reliable results. The tool also tells you if Revit refused any shape points.

!!! note "Past the ends of the axis"
    If the outline runs past where you drew the axis, the tool warns you and
    asks before building. By default the overhang keeps climbing at the end
    slope; tick **Keep the ramp flat past the ends of the slope axis** to get a
    level landing there instead.

### Compliance checking

Tick **Design Standard** to check the ramp after it is built. In boundary mode
every segment is judged on its own, which matters more than it sounds: a ramp of
2 m at 2%, 12 m at 17% and 2 m at 2% averages 13.3% and would pass a 15% limit
on the whole-ramp figure, while its main run is well over it.

The report also gives the **narrowest measured width**, which is the useful
number on a ramp whose width varies. Width is sampled across the ramp about
every metre, so a very short pinch can be missed.

!!! warning "The bundled standards are a starting point"
    `ECP 201`, `ADA` and `BS 8300` are pedestrian accessibility standards at
    about 1:12 — they will fail every car ramp you build. `Vehicular Generic` is
    supplied for those, but it is **not a code citation**: edit it to whatever
    your project or client actually requires. Standards are plain JSON in the
    tool's `standards/` folder, in metres, and **Upload** adds your own.

    Standards support two optional keys beyond the originals —
    `max_run_length` (metres of continuous slope before a level landing is
    required) and `max_transition_slope` — and skip those checks when the keys
    are absent.

!!! note "Compliance checks got stricter"
    Limits used to be compared against raw display units, so a 1200 mm width was
    compared against a `min_width` of `0.9` and passed. Limits are now converted
    into the document's units first. Ramps that previously passed a width or
    rise check may now correctly fail.
