# Site Audit

List every shared coordinate site in this model and in any loaded link, with its exact
position and angle — and save the table as CSV.

!!! info "At a glance"
    - **Ribbon:** Bainona → Links → Site Audit
    - **Use it to:** see what a file's shared coordinate sites actually say, and prove
      whether they have changed
    - **Revit:** 2021 – 2026

## What it does

A model's shared coordinate sites (ProjectLocations) are stored **inside the file they
belong to**. Revit's UI shows you one at a time, buried in *Manage → Coordinates*, which
makes it hard to see the whole set and impossible to compare two versions of a file.

Site Audit reads them all and prints one row per site: the name, the East/West,
North/South and Elevation of the model origin at that site, and the rotation angle. It can
audit **this model** as well as any loaded link, so it works whether the file is open
directly or linked in.

It is **read-only**. Nothing in any document is modified.

## When to use it

- Before and after any operation that might touch shared coordinates, to prove nothing
  moved
- To compare a restored backup against a current file and find which sites drifted — see
  [Recovering corrupted shared sites](shared-coords-recovery.md)
- To check that a file's sites are what everyone believes they are before a discipline
  links it

## Step by step

1. Open **Bainona → Links → Site Audit**.
2. Tick **This model** and/or any of the loaded links you want to audit, then click
   **Audit**.
3. Read the table in the output panel. Each row is one shared coordinate site.
4. When prompted, choose **Yes** to save the table as CSV.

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
    Unloaded links can't be read. Reload via *Manage → Manage Links* first. Links whose
    document cannot be reached appear in the table with a status of `Unreachable`.

- Nested links are not listed separately — audit the parent, or open the nested file
  directly.
- Values are in **feet** (Revit internal units), not project units, so they are exact and
  comparable between files.
