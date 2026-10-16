# Link Manager

Manage every Revit link in the project from one panel — reload, unload, remove, repath,
reassign worksets, set levels, pin/unpin, and export an audit — without stepping through
Revit's click-per-link *Manage Links* dialog.

!!! info "At a glance"
    - **Ribbon:** Bainona → Links → Link Manager
    - **Use it to:** batch-manage RVT links and export a link audit
    - **Revit:** 2021 – 2026

## What it does

Link Manager lists every Revit (`.rvt`) link type in the model with its load status,
attachment type, source path, placement count, level, workset, pinned state, and the source
file's size and last-modified date. Rows whose source file is missing are highlighted in red
and sorted to the top. From there you act on any selection in one pass:

- **Reload** / **Reload All** — pull the latest saved version of each link
- **Unload** — drop the link from the session but keep it in the model
- **Remove** — delete the link type and all its placements
- **Repath** — bulk find-and-replace the source path of relocated links, with a preview
- **Set Workset** — move a link's placements onto a chosen workset
- **Apply Levels** — reassign the hosting level of a link's placements
- **Pin All** / **Unpin All** — pin or unpin the selected links' placements
- **Export** — save the whole table as a CSV or a branded HTML audit report
- **Site Audit** — list the shared coordinate sites of this model and its links, or compare
  them with a saved table to see only what changed (see [Site Audit](site-audit.md))

Every action reports a per-link result in the pyRevit output panel.

## When to use it

- A link's source file moved and its row shows **Missing** — repath or reload it
- You need to reload several links at once after a coordination update
- Links landed on the wrong workset or level, or need pinning, in bulk
- You want a **link audit** (CSV/HTML) of every link's path, size, and date to share
- You're cleaning unused links out of a model before issuing it

## The window

<figure markdown>
  ![The Link Manager window](../../assets/tools/links/link-manager/dialog.png){ loading=lazy }
  <figcaption>Every RVT link with its status, attachment, level, workset, pinned state, size and date. Missing links are flagged in red. Click to zoom.</figcaption>
</figure>

- **Columns:** Select · Link Name · Status · Path Status · Instances · Level · Workset ·
  Attachment · Pinned · Size · Modified · Path
- **Toolbar:** Select All · Select None · Only Missing · Reload All · Pin All · Unpin All · **Site Audit** · **Export**
- **Action bar:** Unload · Remove · Repath… · Apply Levels · **Reload**
- **Search box** filters by link name or path; the **Workset** picker and **Set Workset**
  appear only on workshared models
- **Level** is editable inline per row

## Step by step

1. Open **Bainona → Links → Link Manager**.
2. Tick the links you want to act on — or use **Only Missing** for just the broken ones,
   or **Reload All** to reload everything without selecting.
3. Run the action you need:

    | Action | What happens |
    |:--|:--|
    | **Reload** / **Reload All** | Reloads each link (one transaction per link) |
    | **Unload** | Unloads each link, keeping it in the model |
    | **Remove** | Deletes the selected link types and their placements (asks to confirm) |
    | **Repath…** | Opens a preview dialog to find-and-replace paths; only paths that resolve on disk are applied |
    | **Set Workset** | Pick a workset in the toolbar dropdown, then apply it to the selection |
    | **Apply Levels** | Change a link's **Level** in the grid, then apply (asks to confirm — it moves geometry) |
    | **Pin All** / **Unpin All** | Pins or unpins the selected links' placements |
    | **Site Audit** | Read-only. Lists the shared sites of this model and its links, or compares them with a saved CSV. Needs no ticking |
    | **Export** | Saves the full table as CSV or a branded HTML audit report |

4. Review the per-link report in the output panel and the **Succeeded / Failed** summary.

## Notes & limits

!!! warning "Remove is destructive"
    **Remove** deletes the link type and every placed instance. If you might want the link
    back later, use **Unload** instead. Remove always asks you to confirm first.

!!! note "Transactions"
    Reload, Unload, and Repath run one transaction per link, so a single failing link never
    aborts the rest. Remove, Set Workset, Apply Levels, and Pin/Unpin each run as one bulk
    transaction. Apply Levels asks to confirm and is undone by a single Undo.

- **RVT links only** for now — CAD / IFC / PDF / Image links are on the roadmap.
- Cloud-hosted links (BIM 360 / Autodesk Docs) show a **path status of Unknown**; their
  **Size** and **Modified** columns stay blank (only on-disk paths are read), and **Repath**
  skips them.
- The **Workset** column and **Set Workset** action are hidden on non-workshared models.
- **Export** also prints the full audit table to the output panel, so you always get a
  record even if you cancel the save dialog.
