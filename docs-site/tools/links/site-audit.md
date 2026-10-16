# Site Audit

List every shared coordinate site in this model and in any loaded link, with its exact
position and angle — save the table as CSV — or **compare** the sites as they are now with
a table you saved earlier and see only what changed.

!!! info "At a glance"
    - **Where:** Bainona → Links → **Link Manager** → **Site Audit** (toolbar, next to Export)
    - **Use it to:** see what a file's shared coordinate sites actually say, and prove
      whether they have changed
    - **Revit:** 2021 – 2026

!!! note "It used to be its own button"
    Site Audit was a separate ribbon button. It now lives inside Link Manager, since that
    is where you are already looking at your links.

## What it does

A model's shared coordinate sites (ProjectLocations) are stored **inside the file they
belong to**. Revit's UI shows you one at a time, buried in *Manage → Coordinates*, which
makes it hard to see the whole set and impossible to compare two versions of a file.

Site Audit reads them all and prints one row per site: the name, the East/West,
North/South and Elevation of the model origin at that site, and the rotation angle. It can
audit **this model** as well as any loaded link, so it works whether the file is open
directly or linked in.

It is **read-only**. Nothing in any document is modified. The only file it can write is a
CSV you choose.

Click **Site Audit** and pick a mode:

| Mode | What it does |
|---|---|
| **Audit sites** | Lists the sites of the documents you pick. Offers to save the table as CSV. |
| **Compare with a saved table** | Opens a CSV you saved earlier and shows only the sites that **changed**, were **added** or were **removed** since. |

## When to use it

- Before and after any operation that might touch shared coordinates, to prove nothing
  moved
- To compare a restored backup against a current file and find which sites drifted — see
  [Recovering corrupted shared sites](shared-coords-recovery.md)
- To check that a file's sites are what everyone believes they are before a discipline
  links it
- To review what [Sync Link Coords](sync-link-coords.md) did to a file when it published
  shared sites

## Step by step — audit

1. Open **Bainona → Links → Link Manager**, then click **Site Audit**.
2. Choose **Audit sites**.
3. Tick **This model** and/or any of the loaded links you want to audit, then click
   **Audit**.
4. Read the table in the output panel. Each row is one shared coordinate site.
5. When prompted, choose **Yes** to save the table as CSV.

## Step by step — compare

1. Open **Link Manager**, click **Site Audit**, and choose **Compare with a saved table**.
2. Pick the CSV to compare against. The file dialog opens in the folder where Sync Link
   Coords keeps its automatic snapshots, but any Site Audit CSV works.
3. Site Audit reads the **current** sites of the documents that CSV names — you are not
   asked to pick them again — and prints only the differences.

Each changed cell reads `before -> after  (+delta)`, so a drift of a few thousandths of a
foot, or a rotation of a fraction of a degree, is visible at a glance. Sites that are
identical are not printed; they are only counted.

| Change | Meaning |
|---|---|
| **Changed** | The site exists in both, but its position or angle differs beyond a tiny tolerance |
| **Added** | The site exists now but was not in the saved table |
| **Removed** | The site was in the saved table but is gone now |
| **Unreadable** | The site was readable in the saved table but cannot be read now |
| **Now readable** | The site could not be read in the saved table but can be now |

A document named in the CSV that is not open or loaded now is **named and skipped** — its
sites are never reported as "removed", because they were simply not read.

## Reading the table

| Column | Meaning |
|---|---|
| **Document** | Which model the site belongs to — this model, or a named link |
| **Site Name** | The shared site's name, as it appears in *Manage → Coordinates* |
| **East/West**, **North/South**, **Elevation** | Where the model's internal origin sits in shared coordinates, in feet |
| **Angle** | Rotation of the model at this site, in degrees |
| **Status** | `OK`, or why that site could not be read |

Values are printed to six decimal places precisely so a small drift is visible in a diff.

## Notes & limits

!!! note "Angles come from the geometry, not from the stored angle value"
    The position and angle are derived by sampling the site's transform at four points
    rather than by reading `ProjectPosition.Angle`. That is the same derivation
    [Link to All Sites](link-to-all-sites.md) uses to place links, so the numbers here are
    the ones the placement tools actually act on.

!!! warning "A link must be loaded to be audited"
    Unloaded links can't be read. Reload them in Link Manager first. Links whose
    document cannot be reached appear in an audit table with a status of `Unreachable`;
    in a comparison they are named in a warning and left out.

!!! note "Documents are matched by name"
    A comparison pairs the documents in the CSV with the open ones by the name printed in
    the **Document** column (`This model -- <title>` or `Link -- <name>`). If a file was
    renamed or saved under another title since the CSV was made, it will not pair up; Site
    Audit tells you which names it could not match.

- Link Manager needs at least one RVT link in the model to open, so Site Audit is
  reached only on models that have one.
- Nested links are not listed separately — audit the parent, or open the nested file
  directly.
- Values are in **feet** (Revit internal units), not project units, so they are exact and
  comparable between files.

!!! note "Needs a full Revit restart"
    Site Audit's reading, comparing and snapshot code lives in a shared helper in `lib/`,
    so a pyRevit Reload is not enough — close and reopen Revit once after updating.
