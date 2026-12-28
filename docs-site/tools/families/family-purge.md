# Family Purge

See which families make a model heavy, then clean them inside or delete the unused ones.

!!! info "At a glance"
    - **Ribbon:** Bainona → Families → Family Purge
    - **Use it to:** find heavy families and make models and family files smaller
    - **Revit:** 2024 and newer

## What it does

Family Purge measures every family in the models or files you pick and lists them, largest first.
Then you tick families and choose one of two actions:

- **Clean inside** removes unused content inside each family, such as materials, nested families and
  line patterns, and loads the family back. Placed families and project values stay as they are.
- **Delete unused** removes families that Revit lists as unused in the model.

<figure markdown>
  ![The Family Purge results page](../../assets/tools/families/family-purge/results.png){ loading=lazy }
  <figcaption>The size of every family, and how much cleaning would save. Click to zoom.</figcaption>
</figure>

## Before you start

!!! warning "Closed files are saved"
    - Models **open in Revit** are changed but not saved. Check them, then save yourself.
    - **Closed** models and family files are saved in place, after a backup copy.
    - **Workshared** central files are synced.

    The original of every changed or deleted family is kept in `Documents\Bainona Family Backups`.

## Step by step

1. Open **Bainona → Families → Family Purge**. Open models are listed, the active one ticked.
2. To include closed files, click **Add files...** or **Add folder...**.
3. Click **Scan**. Revit is busy during the scan; **Stop after this family** keeps what was measured.
4. Tick families. Shift-click a tick box to tick a range, or highlight rows and click one of their
   tick boxes.
5. Click **Clean inside** or **Delete unused**, read the list, and confirm.
6. The results show the size before and after. **Open backup folder** shows the originals.

A second scan is faster, because sizes of unchanged families are remembered. **Rescan all** measures
everything again.

## What the status means

| Status | Meaning |
|:--|:--|
| **Can be cleaned** | Cleaning would save at least 100 KB |
| **Already clean** | Nothing worth removing inside |
| **Unused in model** | Revit lists the family as unused |
| **Rebar shape: size only** | Revit does not allow cleaning or safely deleting a rebar shape inside a model |
| **Cannot be opened** | Revit does not allow editing this family |
| **Not measured** | The scan was stopped, or the size could not be read |

## Notes & limits

- Families locked by someone else, or open in the Family Editor, are skipped with the reason.
- Delete unused needs all worksets open. In your own local, use Reload Latest first when central has newer
  changes.
- A central file in which you already hold elements is skipped. Sync and relinquish there first. Do not work
  in that model from another Revit while the tool runs.
- Cloud models are not supported. Files from another Revit version are listed by size only.
