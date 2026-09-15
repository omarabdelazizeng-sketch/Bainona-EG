# Link to All Sites

Place a loaded link at **every** shared coordinate site baked into it — one placement
per site, in a single operation.

!!! info "At a glance"
    - **Ribbon:** Bainona → Links → Link to All Sites
    - **Use it to:** drop a link onto all of its shared coordinate sites at once
    - **Revit:** 2021 – 2026

## What it does

Some linked models carry several **shared coordinate sites** (ProjectLocations) — for
example one architectural file that defines a position for every unit or building. Placing
the link at each site by hand is slow and error-prone.

Link to All Sites reads all the shared sites from the linked file and creates a
placement at each one you select, positioned and rotated to match.

It only **reads** the linked file. Nothing is written back to it.

!!! example "Example"
    | | |
    |---|---|
    | Link | `Building-AR.rvt` with 10 shared sites (B1 … B10) |
    | Result | `Building-AR` placed once at each of the 10 site positions |

## When to use it

- A linked file defines many shared coordinate sites and you need the link placed at all
  of them
- You're setting up a federated model where one link repeats across positions
- The linked file's sites changed and you want to place the link at the new set

## Before you start

!!! warning "The link must be loaded"
    The link has to be **loaded** (not unloaded) so the tool can read its shared
    coordinate sites. The linked `.rvt` must already have those sites baked in via
    *Acquire* / *Publish Coordinates*.

## Step by step

1. Open **Bainona → Links → Link to All Sites**.

    <figure markdown>
      ![The Link to All Sites window](../../assets/tools/links/link-to-all-sites/dialog.png){ loading=lazy }
      <figcaption>Pick a link, then tick the shared sites to place it at. Click to zoom.</figcaption>
    </figure>

2. Under **1 · Select Link to Place**, choose the loaded link. The tool reads its shared
   coordinate sites and lists them below. (If no link is loaded, the window says so —
   load one first via *Manage → Manage Links*.)
3. In **2 · Select Sites to Place**, tick the **Place** box for each site you want. Each
   row shows the shared site name, its X / Y / Z position and its **angle**. Use
   **Select All**, **Clear All**, **Check Selected**, or **Uncheck Selected** to speed up
   selection.
4. Click **Place at All Sites**.
5. Review the result: a summary dialog reports how many placements were created and
   verified, and the output panel logs each site's position and angle.

## Notes & limits

!!! warning "Sites need distinct positions"
    If several sites resolve to the exact same origin, the tool warns and stops — this
    usually points to a problem in the linked file's shared coordinate data. Make sure
    each site has a real XY offset.

!!! note "Shared Site reads `<Not Shared>` — that is expected"
    The placements are positioned correctly, but their **Shared Site** property shows
    `<Not Shared>`.

    Revit offers no API to bind a placement to a named site without **writing into the
    linked file**, and writing there changes that file for every project that links it.
    The label is cosmetic; the geometry is not. Other disciplines link the file by its own
    sites, which this tool leaves untouched.

!!! warning "Mirrored placements are refused, not approximated"
    A shared coordinate site cannot describe a mirror, and a placement cannot be mirrored
    by a move plus a rotation. If a target works out mirrored, the run stops rather than
    placing an unmirrored copy of a handed unit.

- Every placement is **read back and checked** against its target. If any one is off, the
  whole run is rolled back and nothing is placed.
- New placements are **pinned** after positioning.
- Existing placements of the link are **left in place** — the tool adds a placement for
  each selected site rather than reconciling what's already there. Running it twice
  therefore creates duplicates; delete the old placements first.

!!! danger "Versions before 2.0 corrupted linked files"
    Up to v1.1 this tool called `PublishCoordinates` after each placement, believing it
    *bound* a placement to a site. It does the opposite: it **overwrites the named site
    inside the linked file** with wherever the placement sits. Combined with a sign error
    in the angle maths, it rewrote shared sites with wrong rotations — damage that reaches
    every project linking that file and that the host's undo cannot revert.

    If you ran an older version, see
    [Recovering corrupted shared sites](shared-coords-recovery.md).
