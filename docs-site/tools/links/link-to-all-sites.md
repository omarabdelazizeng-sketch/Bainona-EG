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

Place Link All Coords reads all the shared sites from the linked file and creates a
placement at each one you select, positioned and rotated to match, then binds each
placement to its named site so the **Shared Site** field reads correctly.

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
   row shows the shared site name and its X / Y / Z position. Use **Select All**,
   **Clear All**, **Check Selected**, or **Uncheck Selected** to speed up selection.
4. Click **Place at All Sites**.
5. Review the result: a summary dialog reports how many placements were created, and the
   output panel logs each site position and shared-site assignment.

## Notes & limits

!!! warning "Sites need distinct positions"
    If several sites resolve to the exact same origin, the tool warns and stops — this
    usually points to a problem in the linked file's shared coordinate data. Make sure
    each site has a real XY offset.

!!! note "Shared-site binding is independent"
    Placement and shared-site publishing run in separate transactions. If publishing a
    site fails (for example, the linked file's *Project Info* workset is checked out by
    someone else), the link is **still placed** correctly — only the named-site binding is
    skipped, and the output panel shows which sites were affected.

- New placements are **pinned** after positioning.
- Existing placements of the link are **left in place** — the tool adds a placement for
  each selected site rather than reconciling what's already there.
