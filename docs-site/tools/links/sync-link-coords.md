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

It only **reads** the reference placements. The one thing it can write to the discipline
file — the shared sites — is a separate step that always asks first.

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
   Its placements load into the table below. If the `-AR` link is attached **inside**
   another linked project, first tick **Show nested links (inside linked projects)** —
   see [Nested links](#nested-links).
5. In **3 · Select Shared Coordinates to Acquire**, tick the **Sync** box for each
   placement you want. Each row shows its instance identifier / shared site, its
   X / Y position, angle and element ID — leave every row ticked to sync all units at once.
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

## Nested links

A common federated setup: a project (say `Tower-A.rvt`) is linked into the federated
model, and the `-AR` links are attached **inside** `Tower-A.rvt`. Revit does not list
those inner instances in the federated model, so by default the tool cannot see them.

Tick **Show nested links (inside linked projects)** above the Arch box to include them.
The checkbox is **off by default**; with it off the tool behaves exactly as before.

- **Source only.** It affects the Arch box. The MEP link must still be linked **directly**
  in the federated model — Revit cannot move or create instances of a link that lives
  inside another linked file.
- **Positions are composed.** A nested placement is read through its parent link and
  combined with the parent's own placement, so the copy lands where the nested `-AR`
  link actually sits in your model.
- **One row per parent placement × nested placement.** A project placed 3 times that
  contains an `-AR` link placed 10 times gives 30 rows. The **Via (parent link)** column
  says which parent placement each row came through. Entries show as
  `2BT3-AR  (nested, 30 placements)`; a file nested in several projects appears once.
- **Check the position first.** The grid shows X, Y and Angle for every row. Compare one
  row with the same unit in the parent project before syncing a large batch.
- **Shared sites are never published for a nested source.** A nested position depends on
  how the parent project is placed in your model; publishing it would write a possibly
  wrong site into a file other projects link. You are not asked. Geometry is still placed
  and verified; the instances read `<Not Shared>`.
- **Attachments only.** Overlay links are not carried through a parent link, and an
  unloaded nested link has no model to read. Both are reported in the status line and the
  output panel, and **surplus deletion is skipped** for that run because the list may be
  incomplete.

- **See what was found.** The checkbox caption shows `N found` once ticked. If the first
  scan finds nothing, a popup lists what was read in each project (link instances seen,
  documents opened, found by path, not open, overlay) so the cause is visible. A nested
  link whose own document cannot be opened is still listed; links inside *it* are not
  followed.

!!! note "Needs a full Revit restart"
    Nested-link support lives in a shared helper in `lib/`, so a pyRevit Reload is not
    enough — close and reopen Revit once after updating.

## Notes & limits

!!! warning "Placements need real offsets"
    If several reference placements share the exact same origin, the Revit API can't
    tell them apart — the tool warns and stops. Make sure the `-AR` placements have
    real XY offsets.

!!! success "Mirrored reference placements are copied, mirrored to match"
    Handed flat types are placed mirrored by the architect, and the discipline link has to
    follow. Each mirrored `-AR` placement gets a **mirrored** discipline placement, and the
    hand is **read back and verified** like the position and angle.

    Earlier versions got this wrong in two different ways: v1.3 placed an *unmirrored*
    copy at the mirrored position — right spot, wrong hand, invisible until site — and
    v2.0 skipped them entirely, which on a 50/50 handed project meant half the units were
    never synced.

!!! note "Publishing shared sites — the tool asks before writing"
    After placing, the tool **offers** to publish the shared sites into the discipline
    file, so **Shared Site** shows the site name instead of `<Not Shared>`.

    This is a change to the **linked file**: it reaches every project that links it, and
    Undo in your model will not reverse it. So it always asks first, naming the file, and
    it only ever overwrites site names that **already exist** in that file — it never
    creates new ones.

    Say **No** and nothing is written. The placements stay geometrically correct and read
    `<Not Shared>`.

    **Automatic safety net.** Once you answer Yes, and before anything is written, the tool
    saves a **read-only CSV snapshot of every shared site in the discipline file** to
    `%APPDATA%\Bainona\site_snapshots`. If that snapshot cannot be saved, nothing is
    published. After the write it re-reads the file, saves an "after" snapshot, and prints a
    before/after table that flags any site this run did not publish. Open an older snapshot
    any time with **Link Manager → Site Audit → Compare** (see [Site Audit](site-audit.md)).

!!! warning "Mirrored placements can never show a Shared Site"
    A Revit shared site is a **rigid** transform — a rotation about Z plus a translation.
    It has no way to express a reflection, so a mirrored placement cannot be published no
    matter what. Those placements stay `<Not Shared>`: geometry correct, label impossible.

- Every placement is **read back and checked** against its target — position, angle **and
  hand**. If any one is off, the whole run is rolled back and nothing is changed.
- Publishing runs **only after** that check has passed, so nothing is ever written to the
  discipline file that was not first verified.
- **Workshared links** are supported. Revit's warnings are logged to the output panel
  rather than dismissed silently.
- If a reference placement can't be read, **surplus deletion is skipped** for that run —
  the target list is incomplete, so deleting against it could remove discipline placements
  that are still wanted.
- **Not yet supported:** batch mode across all disciplines in one run.

!!! danger "Versions before 2.0 corrupted linked files"
    Up to v1.3 this tool called `PublishCoordinates` after each sync, believing it *bound*
    a placement to a site. It does the opposite: it **overwrites the named site inside the
    linked file** with wherever the placement sits.

    Two things made that dangerous rather than merely redundant, and **both are fixed**:
    mirrored placements were published at the wrong hand, and the linked document was
    matched by **title substring**, so `…-EL-000002` matched `…-EL-0000021` and the wrong
    file could be written. A third defect hid it — the tool deleted Revit's own *"the
    coordinate system of the linked file will be changed"* warning before you saw it.

    Publishing is back in v2.2 with those fixed and four gates in front of it: verified
    placements only, non-mirrored only, existing site names only, and an explicit
    confirmation naming the file.

    If you ran v1.3 or earlier, see
    [Recovering corrupted shared sites](shared-coords-recovery.md).
