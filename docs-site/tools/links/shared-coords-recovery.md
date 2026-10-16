# Recovering corrupted shared sites

What to do if an older version of [Link to All Sites](link-to-all-sites.md) or
[Sync Link Coords](sync-link-coords.md) rewrote the shared coordinate sites inside your
linked files.

!!! danger "Stop syncing the affected files first"
    Shared sites live **inside** the file they belong to. While a corrupted model is still
    open, every **Synchronize with Central** writes the bad sites to central permanently.
    Tell everyone working on the affected files to stop syncing before you do anything
    else.

## What went wrong

Up to **v1.1** of Link to All Sites and **v1.3** of Sync Link Coords, both tools called
`PublishCoordinates` after positioning each placement.

That call is the API form of Revit's **Publish Coordinates** command. It does not bind a
placement to a site — it takes **wherever the placement currently sits** and **overwrites
the named site inside the linked file** with it.

Two things made that destructive rather than merely redundant:

1. **The placement maths had a sign error.** The rotation used the opposite sign
   convention to the translation, so every site with a non-zero angle was placed out by
   twice its own angle. A site rotated 90° landed 180° out — which, on an asymmetric plan,
   reads as a **mirrored** unit. Sites at 0° and 180° came out correct, which is why only
   *some* units look wrong.
2. **Those wrong positions were then written into the file.** Once written, every project
   that links that file inherits them. Revit's undo stack is per-document, so rolling back
   in the host model does not revert the linked file.

It also **compounds**: each run read the sites the previous run had written, recomputed
from them, and wrote again.

## Recovery — workshared files on a server

1. **Stop all syncing** of the affected models, as above.
2. Work out **when the tool was first run** on each file. That date is the boundary: you
   need a version from before it.
3. In Revit: **Collaborate → Manage Models**, select the central file, then
   **Restore Backup**. Backups live in `<central folder>\<model name>_backup\`. Choose a
   version dated **before** that first run.
4. If a local file still holds pre-corruption state and has **not** been synced, do not
   sync it. Discard it and create a fresh local from the restored central.
5. Verify with [Site Audit](site-audit.md) — see below.
6. Only then run the current version of the tools again.

!!! warning "Restore Backup rolls back the whole model"
    It is not a coordinates-only rollback. Any legitimate design work done after the
    corruption is lost with it. Check the dates and the amount of work at stake before
    committing — this is a judgement call, not a mechanical step.

!!! note "Other file setups"
    - **ACC / BIM 360:** use the file's **Version History** and restore the version from
      before the first run.
    - **Standalone `.rvt`:** Revit's automatic backups (`<name>.0001.rvt`,
      `<name>.0002.rvt` …) sit next to the file. Pick one from before the first run.

## Verifying with Site Audit

[Site Audit](site-audit.md) is the read-only way to prove what changed:

1. Open the **restored backup**. In **Link Manager**, click **Site Audit → Audit sites**
   and save the CSV as `sites-before.csv`.
2. Open the **current (corrupted) file**. Click **Site Audit → Compare with a saved table**
   and pick `sites-before.csv`. Only the sites that differ are listed, with by how much each
   moved and through what angle.

Compare pairs documents by name, so the two files must carry the same title. If they do
not, audit both and diff the two CSVs in Excel instead.

You do not need to remember to save a baseline before publishing from
[Sync Link Coords](sync-link-coords.md): it saves one automatically, and **Compare** can
open it.

## If too much work would be lost

Restoring is not always worth it. The surgical alternative is to repair the affected sites
by hand, from a federated model you know is correct:

1. Use Site Audit to identify exactly **which** sites are wrong — usually only those whose
   angle is not 0° or 180°.
2. In a correct federated model, place the link at the intended position for one bad site.
3. Run Revit's own **Manage → Coordinates → Publish Coordinates**, pick that named site,
   and accept the prompt to save the linked file.
4. Repeat per affected site, then re-audit to confirm.

This is slow, and it only works if you have a reliable record of where each unit belongs.
Restoring from backup is the safer route wherever the lost work allows it.

## Is it safe now?

Yes, for the cause described here. From **v2.0** of both tools:

- `PublishCoordinates` is gone from the extension entirely. Neither tool writes to a
  linked file.
- Site transforms are derived by sampling the site at four points instead of
  reconstructing them from a stored angle, so there is no sign convention to get wrong.
- Every placement is read back and compared against its target; a mismatch rolls the whole
  run back rather than committing it.
- Revit's own coordinate warnings are logged to the output panel instead of being deleted
  silently.

The visible trade-off is that placements now show `<Not Shared>` as their Shared Site.
That is cosmetic — the geometry is correct, and the linked file is left alone.
