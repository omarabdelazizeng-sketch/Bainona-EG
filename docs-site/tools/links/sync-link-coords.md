# Sync Link Coords

Copy the shared-coordinate placements of one reference link onto its counterpart
discipline link — so a link placed **once** ends up correctly placed at **every**
position of the reference link.

!!! info "At a glance"
    - **Ribbon:** Bainona → Links → Sync Link Coords
    - **Use it to:** propagate a discipline link (MEP / EL / ME / ST) to all the
      positions of the matching architectural (`-AR`) link
    - **Revit:** 2021 – 2026

## What it does

On large residential projects the **architectural** link for a flat type is loaded
once and then placed many times — once per unit — each with its own shared
coordinate site. The **discipline** links (electrical, mechanical, structural…) are
usually loaded just once and sit at the origin.

Sync Link Coords reads every placement of the reference (`-AR`) link and reproduces
them on the chosen discipline link:

- **Moves** existing discipline placements onto the reference positions
- **Creates** new placements where the reference has more copies than the discipline link
- **Deletes** any surplus discipline placements left over
- **Publishes** each placement to its named shared coordinate site

!!! example "Example"
    | | Link | Placed |
    |---|---|---|
    | Select | `2BT3-EL` (MEP) | once |
    | Match | `2BT3-AR` (Arch) | 10× |
    | Result | `2BT3-EL` | now placed at all 10 AR positions |

## When to use it

- After the architectural team has placed a flat type's `-AR` link across all its units
- When a discipline link needs to follow those exact positions and shared coordinates
- Whenever AR placements change and the discipline link must be re-synced to match

## Before you start

!!! warning "Save the federated model first"
    Always save (or synchronise) the federated model before running. The tool
    moves, creates, and deletes link placements inside two transactions.

!!! tip "Naming convention"
    Auto-matching relies on the office naming pattern `{FLAT-TYPE}-{DISCIPLINE}`,
    e.g. `2BT3-EL`, `2BT3-ME`, `2BT3-ST`, with the architectural file ending in `-AR`
    (`2BT3-AR`). Both links must already be loaded in the host model.

## Step by step

1. Load the discipline link you want to propagate into the host model — one placement
   is enough. Make sure its matching `-AR` link is loaded as well.
2. Run **Bainona → Links → Sync Link Coords**. The *Sync Link Coordinates* window opens.

    <figure markdown>
      ![The Sync Link Coordinates window](../../assets/tools/links/sync-link-coords/dialog.png){ loading=lazy }
      <figcaption>Pick the MEP link on the left, the Arch link on the right, tick the shared coordinates, then sync. Click to zoom.</figcaption>
    </figure>

3. Under **1 · Select MEP Link (To be copied)**, choose the discipline link to propagate.
4. Under **2 · Select Arch Link (Coordinate Source)**, choose the matching `-AR` link.
   Its placements load into the table below.
5. In **3 · Select Shared Coordinates to Acquire**, tick the **Sync** box for each
   placement you want. Each row shows its instance identifier / shared site and element
   ID — leave every row ticked to sync all units at once.
6. Click **Sync Coordinates**.
7. Review the result. A summary dialog reports how many placements were created,
   moved, and deleted:

    !!! success "Result"
        **MEP link:** `{FLAT-TYPE}-{DISCIPLINE}.rvt`

        | Action | Count |
        |:--|--:|
        | Created | 0 |
        | Moved | 18 |
        | Deleted | 0 |

    The pyRevit output panel logs every placement and shared-site assignment in detail.

## Notes & limits

!!! warning "Placements need real offsets"
    If several reference placements share the exact same origin, the Revit API can't
    tell them apart — the tool warns and stops. Make sure the `-AR` placements have
    real XY offsets.

!!! note "Shared sites are independent"
    Placement and shared-site publishing run in separate transactions. If shared-site
    publishing fails, the links are **still synced** correctly — only the named-site
    assignment is skipped, and the output panel shows which sites were affected.

- **Workshared links** are supported — coordinate warnings are dismissed automatically.
- **Not yet supported:** mirrored flat types, and batch mode across all disciplines in
  one run (both on the roadmap).
