# Bainona Extension — Lessons Learned

A living document. Add entries here whenever you hit a non-obvious API behaviour,
a WPF quirk, or a workflow constraint that cost meaningful debugging time.

---

## Revit API — Links & Shared Coordinates

### `PublishCoordinates` OVERWRITES shared sites inside the linked file — do not call it
**Buttons:** Place Link All Coords, Sync Link Coords
**Revit version:** 2024/2025
**Status:** removed from both tools in v1.28.0. Still **banned in Link to All Sites**
(derived positions). **Restored in Sync Link Coords** (1.0.4.0, was v2.2) behind four
gates, because there it publishes a position COPIED from a human-placed AR instance;
see CLAUDE.md, Shared Coordinates. Do not add it anywhere else.

`Document.PublishCoordinates(LinkElementId(instanceId, projectLocationId))` is the
API form of Revit's **Publish Coordinates** command. It takes **wherever the link
instance currently sits in the host** and **overwrites that named `ProjectLocation`
inside the linked file** with it.

It does **not** read the site and snap the instance to it. There is no "bind"
operation. An earlier version of this document said there was, and both link tools
were written against that claim — so every run rewrote the shared sites of every
file it touched.

Why that is so damaging:

- **Shared sites live inside the linked file.** Rewriting them changes the file for
  **every other project that links it**, not just yours.
- **The host's undo stack does not cover another document.** Rolling back the host
  transaction does not revert the write. The linked document is already changed in
  memory and gets written on its next save or sync.
- **It compounds.** A tool that reads the sites, computes placements, then publishes
  those placements back re-reads its own output on the next run. Any error grows
  every time.

If a shared site genuinely needs to change, that is a deliberate act on one file:
do it through Revit's own **Publish Coordinates** command, with the resulting
save-the-linked-file prompt visible, not silently in a batch.

**Recovery**, if it has already happened: the sites cannot be reconstructed from the
host. Restore the linked file from backup (Collaborate → Manage Models → Restore
Backup for a workshared central; version history for ACC/BIM 360; the `.0001.rvt`
neighbours for a standalone file) and compare with the **Site Audit** tool.

---

### Placing a link at a named shared site — the read-only way
**Buttons:** Place Link All Coords, Sync Link Coords

A `ProjectLocation` in the linked document defines that site's position. To place
an instance there, derive the transform and move the instance. Never write back.

Do **not** reconstruct the transform from `ProjectPosition.Angle`. The sign
convention is easy to get backwards, and a version of `_compute_transform` that got
it backwards in its rotation but not its translation placed every rotated site out
by twice its own angle — a 90° site landed 180° out, which reads as a *mirrored*
apartment. It was invisible in testing because every test model had Project North =
True North and unrotated sites.

Instead, probe `GetProjectPosition` at four points and read the basis directly
(`lib/bainona/links.py`, `project_location_transform`):

```python
S0 = pos(b)              # Origin (after back-substituting b)
BasisX = pos(b + X) - S0
BasisY = pos(b + Y) - S0
BasisZ = pos(b + Z) - S0
```

No angle, no sign convention, nothing to guess. Then:

```python
M = host_location_transform.Inverse.Multiply(link_location_transform)
```

`Transform.Multiply` applies its right operand first, so `M` maps link-internal
coordinates to host-internal coordinates — exactly the link instance transform.

Link to All Sites does not trust any single formula: `choose_formula` computes four
candidates and keeps the one that reproduces a link already placed through the UI by
shared coordinates ("explicit R_host^T" won live; it is algebraically the same as
the line above). If none matches, nothing is placed.

Always read the placement back afterwards (`verify_placement`) and roll the
transaction back on a mismatch. The original bug was a wrong transform that nothing
ever checked.

---

### The cost: `Shared Site` reads `<Not Shared>`
**Buttons:** Place Link All Coords, Sync Link Coords

`RevitLinkInstance` has no `LinkCoordinateSystemLocation` property in Revit
2024/2025 — setting it raises
`'RevitLinkInstance' object has no attribute 'LinkCoordinateSystemLocation'`.
And you cannot open a `Transaction` on a linked document from the host:

```python
Transaction(linked_doc, 'name')  # throws:
# "Document is a linked file. Transactions can only be used in primary documents."
```

So there is no API route to bind an instance to a named site without writing to the
linked file. Instances placed by these tools therefore show `<Not Shared>`. (There IS a
non-API route that writes nothing -- answer Revit's own Location and Site dialog; see the
next entry. Link to All Sites uses it by default since 1.2.0.0.)

Autodesk's own Revit API Developers Guide says the same thing outright: a
shared-coordinates relationship **cannot be established with a link instance through
the API**, and the shared location of a link instance cannot be read from it either.
The property does exist as `BuiltInParameter.GEO_LOCATION`, but it is not writable —
`Place Link All Coords` 1.0.4.0 (was v3.2) prints it, read-only, for both a UI placement and its own,
so the claim is checked against the Revit actually in front of you rather than taken on
trust. The single API call that touches the relationship is `PublishCoordinates`, and
that is the one banned above.

**Accept it.** The geometry is positioned correctly, and other disciplines link the
file by its own sites — which is precisely what must not be touched. A cosmetic
property is not worth corrupting a file shared across the project.

**But it is not free — it broke re-runs.** Revit only appends ` : location <Site>` to
an instance's *name* when that instance carries the association. No association means
no suffix, and the suffix is what `sites_already_placed` matched on to spot an existing
placement. So the tool could not see its own output: a second run placed every site
again, on top of the first. Fixed in 1.0.4.0 (was v3.2) by stamping `OA_LINK_SITE|<site>` into each
placement's **Comments** and matching on both. The general lesson: when you give up a
piece of Revit's own bookkeeping, find everything that was reading it.

---

### A NAMED shared site without writing to the link: answer Revit's own Location and Site dialog
**Button:** Place Link All Coords (Link to All Sites) 1.2.0.0
**Revit version:** 2024.2 (confirmed)

The API cannot associate an instance with a site (previous entry), but Revit can, and
it does so without touching the linked file: `RevitLinkInstance.Create(doc, type_id,
ImportPlacement.Shared)` opens the same **Location and Site** dialog a person gets when
linking "Auto - By Shared Coordinates". Pick the site, press OK, and Revit places the
copy and names it ` : location <site>`. A background thread can do the picking
(`plac_site_dialog.py`). Confirmed from the button: 94 copies of one apartment (47
mirrored) in one run, all named and verified; through the agent runtime the whole AR
federated (264 copies) was rebuilt and matched the original to 1.7e-7 ft. The link's
sites were identical before/after and Save showed no "Location Position Changed".

Traps, each of which cost a run:

- **UI Automation `SelectionItemPattern.Select()` does not register.** It moves the
  highlight, the dialog's own handler never hears it, and Revit places the copy at the
  default site. Select like a click: `LB_SETCURSEL` then `WM_COMMAND` with
  `LBN_SELCHANGE` to the parent (`GetDlgCtrlID`, `GetParent`).
- **The dialog has two lists** (the site list and the East/West combo's list). Pick the
  one whose items are exactly the link's site names.
- **Used sites are listed as `<site> (in use)`**, so a literal compare fails after the
  first copy. Strip the suffix to match; refuse a target that is in use.
- **Window handles get reused.** Remembering handled HWNDs made the watcher skip a new
  dialog that reused an old handle; the agent runtime then closed it with the default
  site. Instead wait until the dialog you answered is destroyed before looking again.
- **The window exists before its controls are filled.** Wait for the label/list text.
- **A UI Automation search of Revit's tree slows down as the model grows** (it walks the
  Project Browser). Find the dialog with `FindWindowEx(title)` + process id instead.
  What still grows (~0.07 s per existing copy of that link) is Revit filling the dialog;
  nothing to do about it.
- **pyRevit's title-bar progress bar breaks** under ~100 modal dialogs: it froze at
  "0 of N", showed "Cancelling..." and never closed. Use `output.update_progress`.
- **The host must already share coordinates with the link** (Acquire from the site /
  coordinates file first). Otherwise `Create(..., Shared)` throws "The host model and
  the link do not share the same coordinate system."

Never automate the dialog's **Duplicate / Rename / Delete**, nor the Properties Shared
Site dialog's **Publish / Record current position / Acquire**: those write.

**Mirrored copies DO carry named sites.** On the live federated file 92 of 268 copies
are mirrored and named (B unit = A unit mirrored), and placing those sites through the
dialog reproduces the mirror. The older belief that a `ProjectLocation` cannot express a
reflection is wrong for these files.

The computed fallback can reproduce them too: `apply_transform(..., allow_mirror=True)`
mirrors the new copy about a vertical plane through its origin, then aligns it. With a
mirrored reference, `choose_formula` still finds the formula once it also compares
handedness (`explicit R_host^T`, 0.0000 ft). Confirmed in 1.2.1.0: 7/7 copies with a
normal reference and 7/7 with a mirrored one.

---

### Never blanket-delete warnings in a failure preprocessor
**Buttons:** Place Link All Coords, Sync Link Coords

Both tools shipped a preprocessor that called `fa.DeleteWarning(msg)` on every
warning and `fa.ResolveFailure(msg)` on every error with any available resolution.
That swallowed Revit's own *"the coordinate system of the linked file will be
changed"* guard-rail, which is why nobody was warned that linked files were being
rewritten.

Use `LoggingFailuresPreprocessor` in `lib/bainona/links.py`: it records every
failure, logs it to the output panel, and returns `Continue` without deleting or
auto-resolving anything.

---

### Reading `ProjectLocations` from a linked document
**Button:** Place Link All Coords

Get the in-memory `Document` for a loaded link with `link_doc_for_type` from
`lib/bainona/links.py` (`GetLinkDocument()` first, then an exact normalised path).
**Never match by title substring**: `APT-A` matches `APT-A10`, which once sent
`PublishCoordinates` a `ProjectLocation` from the wrong document.

```python
from bainona.links import link_doc_for_type
linked_doc = link_doc_for_type(doc, link_type_id)

# Read all named coordinate sites
for proj_loc in linked_doc.ProjectLocations:
    position = proj_loc.GetProjectPosition(XYZ.Zero)
```

`GetProjectPosition` on a workshared linked file may throw for `XYZ.Zero`—
try a few reference points before giving up.

---

### Revit link instance display name format
**Button:** Sync Link Coords

When a link instance is placed by shared coordinates, `Element.Name.GetValue(inst)`
returns the **full display string**, not just the site name:

```
'<file.rvt> : <ElementId> : location <SiteName>'

# Example:
'PROJ-B-SD.rvt : APT-7th-292 : location Podium - 1st Floor - a'
```

To extract just the site name for `ProjectLocation` matching:

```python
def _extract_site_name(full_instance_name):
    marker = ' : location '
    if marker in full_instance_name:
        return full_instance_name.split(marker)[-1].strip()
    return full_instance_name  # fallback for unshared instances
```

If the instance is **not** shared (placed origin-to-origin), the name has no
`: location ` marker — the fallback returns the full name, which won't match
any `ProjectLocation` but won't crash.

---

### Nested links: read the host's OWN `RevitLinkInstance`s — never walk the linked documents
**Button:** Sync Link Coords (now 1.1.0.0 → 1.2.1.0; was v2.3 → v2.7)
**Revit version:** 2024/2025
**Status:** verified in Revit (1.2.1.0, was v2.7).

A link attached inside a linked project (a "nested" link) still gets **its own real
`RevitLinkInstance` in the host document**, flagged by `RevitLinkType.IsNestedLink`.
That instance has a non-null `GetLinkDocument()` and a `GetTotalTransform()` that is
**already in host coordinates** — no composing needed. Live count on the federated
model: 561 instances = 12 top-level + 549 nested.

v2.3–v2.6 did it the other way: host instance → `GetLinkDocument()` → collector on the
parent document → recurse, multiplying `parent_total.Multiply(child_total)`. A linked
document's own instance list also holds routes Revit **never loads** (federated and
cyclic links: every apartment file links its neighbours). Symptoms:

- a file showed 4–5× its real count (189 vs 42, 450 vs 100);
- the same file appeared twice, once under the resolved `W:` path and once under the
  raw UNC path, because the path was used as the grouping key.

```python
# Group by TYPE name, not by path, and take only what the host really holds:
for inst in FilteredElementCollector(host).OfClass(RevitLinkInstance):
    ctype = host.GetElement(inst.GetTypeId())
    if ctype.IsNestedLink:
        ...          # inst.GetLinkDocument() is the nested file, already open
```

**There is no API from a nested instance to its parent instance.** Find it
geometrically: `ctype.GetParentId()` gives the parent link *type*; exactly one parent
instance `P` satisfies `P.total⁻¹ · N.total == ` the local transform of one of the
parent file's own link instances of that type. 549 of 549 matched, 0 ambiguous.

A change under `lib/` — a full Revit restart is needed, a Reload keeps the old scan.

---

### Name a nested link's site from each hop's own transform, not from the composed one
**Button:** Sync Link Coords (two failed attempts, was v2.5 → v2.6; fixed in 1.2.1.0)
**Status:** verified in Revit (1.2.1.0, was v2.7).

Matching the **composed** host-level transform of a nested link against the nested
file's saved sites only works when every parent is *itself* placed by shared
coordinates. On the live model 24 of 33 rows stayed `<Not Shared>`.

Compare each hop instead: the nested link's transform **inside its parent file** (the
instance's own `GetTotalTransform()` read in the parent document) against
`site_transforms(parent_doc, child_doc)`. That is independent of how the parents
above it are placed, so a nested file sitting on one of its saved sites reads that
name even when its tower sits on a different site.

Equality used (all three must hold): origin within 0.01 ft, axes within 1e-4,
handedness equal.

---

### A parent link placed twice doubles every nested link — dedupe by position INSIDE the parent
**Button:** Sync Link Coords (now 1.3.1.0; was v2.9)
**Revit version:** 2024/2025
**Status:** verified in Revit (1.3.1.0, was v2.9).

The tower file was linked twice in the federated model (TWR-A and TWR-B). Revit then holds
**one nested instance of every apartment per tower copy**, so each apartment listed
twice. The tell in the grid: two parents, **identical** Shared Site names and
identical Elev on the duplicated rows.

They are identical on purpose. The hop-based reading above is independent of where the
parent sits, and both copies of a nested link have the **same local frame inside the
tower file**. So the host-level transform is the only thing that differs, and it cannot
tell you which copy is "real".

```python
def _copy_key(p):
    last = p.hops[-1]                       # NestedHop: the nested link itself
    return (last.key, frame_signature(last.local))
    # last.key = (parent link type id, nested link type id)
    # frame_signature = the 12 numbers of last.local, rounded to 1e-5
```

Same key = the same nested link seen through different copies of its parent. Keep one
per key — the member whose host transform sits on a saved site of the nested file, else
the lowest element id — and hide the rest. Show them on demand, **unticked**, so a sync
can never place a copy by accident.

Traps:

- Do **not** key on the nested file name alone: a tower holds 40 different apartments
  of the same file at different positions inside it.
- A placement with no identified parent (old lib after a Reload, unmatched parent)
  gets a key of its own and is never called a copy. Wrongly hiding a real placement is
  worse than showing one duplicate.
- A link nested only one level deep with a single parent copy has no duplicates;
  nothing changes for it.

---

## Revit API — Transactions

### Revit's OWN transactions show warnings your preprocessor never sees
**Button:** Family Purge
**Revit version:** 2024/2025

`doc.EditFamily()` and `app.OpenDocumentFile()` run Revit's own transactions ("Edit Family", "Reload Linked
Instances"). A mere warning in one of them (a family with odd constraints, a model whose links are missing) opens a
window that waits for a click, so a long unattended run stops there. `IFailuresPreprocessor` belongs to your own
`Transaction` and is not asked.

Subscribe to `Application.FailuresProcessing` only while the work runs, record the text, then call
`DeleteAllWarnings()`: see `QuietWarnings` in Family Purge's `fp_family.py`. This skips the window only. Revit still
stores the warning (`GetWarnings()` went from 211 to 212). List what was skipped for the user, leave errors alone, and
do not use it around shared-coordinates work (see "Never blanket-delete warnings" above).

### `Delete(ids)` refuses the whole batch for one undeletable element
**Button:** Family Purge

`GetUnusedElements` also returns a few elements Revit will not delete. Filter with
`DocumentValidation.CanDeleteElement(doc, id)` first.

### Comparing a model before and after: volumes are measured again
**Button:** Family Purge

`HOST_VOLUME_COMPUTED` changed in the 7th digit at a plain family load. Compare measured volume and area with a
relative tolerance, and everything else exactly.

### Two-transaction pattern for operations that touch separate documents
When an operation touches both the host document and a linked document, split into
**two sequential transactions** on the host document:

```
Transaction 1 (host): structural changes (create, move, pin elements)
                       → Commit
Transaction 2 (host): post-commit operations
                       → Commit
```

Combining both in one transaction can cause silent failures because some operations
require the prior changes to be fully committed first.

**Caveat learned the hard way:** the second transaction rolling back does **not**
undo anything the operation wrote into the *other* document. Revit's undo stack is
per-document. Both link tools used this pattern for `PublishCoordinates` and logged
"links are still placed correctly" on rollback, while the linked file stayed
corrupted. If step two writes outside the host, rollback is not a safety net — see
the `PublishCoordinates` entry above.

---

### Writing shared coordinates into a workshared link needs its **Project Info** workset
**Historical — the extension no longer writes to linked files.**

Kept because it explains a failure you will still see if you run Revit's own
**Publish Coordinates** command by hand.

Publishing coordinates writes into the **linked file**. If that file is workshared,
Revit must make the **Project Info** workset editable to complete the write. If the
workset is owned by another user, or the local file belongs to a different user
name, Revit shows:

> *"Unable to make the necessary Workset (Project Info) editable in the Linked
> File in order to change the Shared Coordinates."*

| Linked file type | Result |
|---|---|
| **Detached** (no worksets) | Always succeeds — no ownership constraints |
| **Workshared** (central/local) | Fails if Project Info workset is not editable |

**Fix:** open the link's local file → Collaborate → Worksets → make **Project Info**
editable → Synchronize. Or create a fresh local from central under the correct user
name to resolve a user mismatch.

Note that this failure was a **feature**: on workshared links it was the one thing
stopping the old batch publish from rewriting shared sites. The detached-file row is
the dangerous one — there, it always succeeded, silently.

---

## WPF / XAML — DataGrid

### Multi-row checkbox toggling requires a `DataGridTemplateColumn`, not `DataGridCheckBoxColumn`
**Button:** Place Link All Coords

`DataGridCheckBoxColumn` handles clicks internally and does not fire routed
events to the window. To intercept a click and apply the check state to all
currently selected rows, use a `DataGridTemplateColumn` with an explicit
`Click` handler on the `CheckBox`:

```xml
<DataGridTemplateColumn Header="Place" Width="55">
    <DataGridTemplateColumn.CellTemplate>
        <DataTemplate>
            <CheckBox IsChecked="{Binding IsSelected, UpdateSourceTrigger=PropertyChanged}"
                      HorizontalAlignment="Center" VerticalAlignment="Center"
                      Click="UIe_site_checkbox_click"/>
        </DataTemplate>
    </DataGridTemplateColumn.CellTemplate>
</DataGridTemplateColumn>
```

In the handler, propagate the new state to all currently selected rows:

```python
def UIe_site_checkbox_click(self, sender, e):
    item = sender.DataContext
    selected_items = list(self.UI_sites_grid.SelectedItems)
    if item in selected_items and len(selected_items) > 1:
        new_state = sender.IsChecked
        for s_item in selected_items:
            if s_item != item:
                s_item.IsSelected = new_state
        self.UI_sites_grid.Items.Refresh()
```

---

### Use `Items.Refresh()` instead of rebuilding `ObservableCollection` to preserve row selection
**Button:** Place Link All Coords

Calling `collection.Clear()` + re-adding all items (to force a UI refresh)
**destroys the DataGrid's row selection state**. Use:

```python
self.UI_sites_grid.Items.Refresh()
```

This re-evaluates bindings in place without clearing the selection. If you
must rebuild the collection, re-apply `SelectedItems` manually afterwards.

---

### Right-click column show/hide on a DataGrid: key columns by HEADER, not by `x:Name`
**Button:** Sync Link Coords (now 1.3.0.0; was v2.8)
**Status:** verified in Revit (1.3.0.0, was v2.8).

DiRoots-style "right-click the grid, tick the columns you want". Four things decide
whether it works under `wpf.LoadComponent`:

- **Key columns by their header text.** `x:Name` on a `DataGridColumn` is unreliable
  there (a column is not in the visual tree, so it is not a normal named element).
  Read `col.Header` once at start-up and build the menu from that.
- **One `ContextMenu` on the `DataGrid`** opens from the column headers, the rows and
  the blank space below them. Per-row or per-header menus leave dead zones.
- **Checkable items toggle `IsChecked` BEFORE `Click` fires**, so the handler reads the
  new state — do not invert it. Set `StaysOpenOnClick = True` so several columns can be
  ticked in one visit.
- **Persist the hidden headers**, not the visible ones: a column added later then shows
  by default instead of being hidden forever. Plain JSON in `%APPDATA%\Bainona\`
  (`{version, hidden: [headers]}`), restore wrapped in `except Exception` — a corrupt
  file must never stop the window opening.

```python
for col in grid.Columns:
    key = str(col.Header)               # not col.Name
    item = MenuItem(); item.Header = key
    item.IsCheckable = True; item.IsChecked = key not in hidden
    item.StaysOpenOnClick = True
    item.Click += self._on_column_toggled
    ...
col.Visibility = Visibility.Visible if item.IsChecked else Visibility.Collapsed
```

A column that only makes sense in some modes (Sync Link Coords: Via, Parent Site, only
for a nested source) is **forced collapsed by the mode**, whatever the menu says; its
item is disabled while the mode does not apply, and the user's tick is remembered.

---

### A DataGrid's visible order is `grid.Items`, not `ItemsSource`
**Buttons:** Sheet Studio (1.2.0.0)

Header sorting on a grid without a `Sorting` handler reorders the grid's own view, so a Shift+click range taken from
`ItemsSource` ticks the wrong rows. Use `grid.Items`. Commit the cell and the row before `Items.Refresh()`: it throws
while a row is being edited. `SelectionUnit="CellOrRowHeader"` does NOT swallow Shift+click on a template CheckBox.

### Testing a WPF tool window without the mouse
**Buttons:** Sheet Studio (1.4.1.0)

Window messages are ignored when the real cursor is not over the window. Feed `InputManager.ProcessInput` with a
`RawMouseInputReport` (reflection) and set the Shift / left-button state with `SetKeyboardState` on the UI thread. It
drives the real window, also inside Revit from a `DispatcherTimer` while `ShowDialog()` is open. UI Automation cannot
reach Revit while an export blocks its thread. Keep such scripts in small functions: IronPython 2.7 fails to compile a
large generator ("Unable to cast FieldExpression to BlockExpression").

## WPF / XAML — Window Chrome & Resizing

### Custom `WindowStyle="None"` windows require `WindowChrome` for edge-resizing
**Buttons:** Place Link All Coords, View Manager

A window with `WindowStyle="None"` has no OS chrome, so the user cannot
resize it by dragging edges. Add `WindowChrome` to restore this behaviour
without re-enabling the native title bar:

```xml
<Window xmlns:shell="clr-namespace:System.Windows.Shell;assembly=PresentationFramework"
        WindowStyle="None"
        AllowsTransparency="False"
        ResizeMode="CanResize">

    <shell:WindowChrome.WindowChrome>
        <shell:WindowChrome ResizeBorderThickness="6"
                            CaptionHeight="0"
                            GlassFrameThickness="0"
                            CornerRadius="0"/>
    </shell:WindowChrome.WindowChrome>
    ...
</Window>
```

> **Important:** `AllowsTransparency` must be `False` when using `WindowChrome`.
> The two properties are mutually exclusive — `AllowsTransparency="True"` will
> silently break resize behaviour.

---

## pyRevit — General

### Import `Transaction` from `Autodesk.Revit.DB`, not from pyRevit wrappers
When writing low-level Revit API code (not using pyRevit's `forms` or `script`
helpers), always import directly:

```python
from Autodesk.Revit.DB import Transaction, SubTransaction
```

pyRevit's `revit.Transaction` context manager swallows exceptions differently
and may hide failure details during debugging.

---

---

## WPF / XAML — PyRevit `import wpf` Initialization Order

### `import wpf` fails with `No module named _wpf` if PyRevit is not initialized first
**Button:** Ramp Builder

PyRevit's `wpf` module depends on `_wpf`, a compiled IronPython extension that
is only findable after PyRevit has set up its internal module paths. If `import wpf`
is called before any `from pyrevit import ...` statement has run in the current
script execution, the import fails:

> `ImportError: No module named _wpf`

**Rule:** always import something from `pyrevit` before `import wpf` in any file
that uses WPF loading:

```python
from pyrevit import script as pyscript   # initialises PyRevit paths first
import wpf                               # now safe
```

This applies even if `pyscript` is not used elsewhere in the file. The import
is purely for its initialization side-effect.

**What triggered it:** removing `from pyrevit import script as pyscript` from
`script.py` meant no pyrevit import ran before `floor_window.py` (imported at
module level) tried to `import wpf`. Moving the pyrevit import to the top of
`floor_window.py` — before `import wpf` — fixed it.

---

## WPF / XAML — Sloped Floor (Ramp) via SlabShapeEditor

### Use `DrawPoint` with three points per row to avoid cross-slope warping
**Button:** Ramp Builder

When applying a longitudinal slope to a floor via `SlabShapeEditor`, adding
control points with `ModifySubElement` on existing vertices only moves the
corner vertices. For curved or wide ramps this causes the slab to warp
(twist across its width) because Revit interpolates diagonally between corners.

**Fix:** after `Enable()`, call `DrawPoint(XYZ)` with **three points per
cross-section row** (left edge, centre-line, right edge) all at the same Z.
This forces each cross-section to be perfectly horizontal:

```python
slab.Enable()
doc.Regenerate()
for path_pt, left_pt, right_pt, cum_d in zip(...):
    ratio = cum_d / total_len
    Z     = base_elev + ratio * (top_elev - base_elev)
    slab.DrawPoint(XYZ(path_pt.X, path_pt.Y, Z))
    slab.DrawPoint(XYZ(left_pt.X,  left_pt.Y,  Z))
    slab.DrawPoint(XYZ(right_pt.X, right_pt.Y, Z))
```

`DrawPoint` is available in Revit 2020+. Fall back to `AddPoint` for older versions.

---

### Sampling curved paths with `curve.Evaluate(t, True)` for smooth boundaries
**Button:** Ramp Builder

Revit's default `curve.Tessellate()` returns very few points on arcs and
splines. This produces jagged floor boundaries and coarse slope control.

Use `curve.Evaluate(t, True)` (normalized parameter 0–1) to sample at a fixed
spacing (e.g. 200 mm):

```python
arc_len = sum(dist(pts[i], pts[i-1]) for i in range(1, len(default_pts)))
n = max(4, int(math.ceil(arc_len / spacing)))
pts = [curve.Evaluate(float(i) / n, True) for i in range(n + 1)]
```

Straight `Line` objects should be detected and given only 2 points (start/end)
to avoid unnecessary overhead. Fall back to `Tessellate()` if `Evaluate` raises.

---

## WPF / XAML — Binding Visibility from Python Objects

### Use `Visibility` enum properties to colour-code DataTemplate rows without a converter
**Button:** Ramp Builder (compliance report window)

WPF binding to a Python object property that returns a `System.Windows.Visibility`
enum value works reliably in IronPython without a value converter. This is the
simplest way to show/hide elements per-row in an `ItemsControl` DataTemplate:

```python
from System.Windows import Visibility

class CheckItem(object):
    def __init__(self, passed):
        self.PassedVisibility = Visibility.Visible   if passed else Visibility.Collapsed
        self.FailedVisibility = Visibility.Collapsed if passed else Visibility.Visible
```

```xml
<TextBlock Text="✓" Foreground="#22C55E" Visibility="{Binding PassedVisibility}"/>
<TextBlock Text="✗" Foreground="#EF4444" Visibility="{Binding FailedVisibility}"/>
```

Avoid binding directly to a `SolidColorBrush` property from a Python object —
the type resolution is unreliable across IronPython versions. The two-TextBlock
visibility pattern is safer and equally readable.

---

---

## WPF — Folder Browser Dialog (WPF has no built-in one)

### Use `System.Windows.Forms.FolderBrowserDialog` for folder picking
**Button:** Batch SP Import

WPF has no native folder-browser dialog. The correct IronPython approach is to
use the WinForms one — it does **not** require an explicit `clr.AddReference`
because `System.Windows.Forms` is already loaded by pyRevit:

```python
from System.Windows.Forms import FolderBrowserDialog, DialogResult

dlg = FolderBrowserDialog()
dlg.Description = 'Select a folder'
if dlg.ShowDialog() == DialogResult.OK:
    folder = dlg.SelectedPath
```

Note: compare the result to `DialogResult.OK`, not to `True` as you would for
WPF dialogs (`OpenFileDialog().ShowDialog() != True`).

---

## WPF — Modeless Progress Window Pump Pattern

### `Dispatcher.Invoke(Background, Action(lambda: None))` keeps a modeless window alive
**Button:** Batch SP Import

When a modeless WPF window is shown (`window.Show()`) while the main Python
thread is blocking on long Revit API calls (opening files, running transactions),
the UI freezes. WPF's `Dispatcher` must be pumped manually between calls.

The IronPython-safe equivalent of `Application.DoEvents()`:

```python
from System import Action
from System.Windows.Threading import DispatcherPriority

def pump(window):
    """Flush queued WPF layout/render work so the modeless window repaints."""
    try:
        window.Dispatcher.Invoke(DispatcherPriority.Background, Action(lambda: None))
    except Exception:
        pass
```

Call `pump()` after every `set_file()` / `set_param()` update and after each
transaction commits. Without pumping, the progress bars and labels do not update
until Python returns control to the WPF message loop, which never happens during
a long-running import.

**Why not `Application.Current.Dispatcher.PumpWaiting()`?** That method is not
exposed in IronPython 2.7. The `Invoke(Background, Action)` pattern is the most
reliable cross-version alternative.

---

## Revit API — `app.OpenDocumentFile` Silent Linked-Doc Return

### Opening a file already loaded as a Revit Link returns the in-memory linked doc
**Button:** Batch SP Import

When a target `.rvt` is already open as a **Revit Link** in another project,
`app.OpenDocumentFile()` does **not** throw an exception. It silently returns
the in-memory `Document` object that belongs to the host project's link cache.

Transactions called on that object will throw:
> `"Document is a linked file. Transactions can only be used in primary documents."`

**Always check `IsLinked` before starting any transaction:**

```python
target_doc = app.OpenDocumentFile(model_path, open_options)
if target_doc.IsLinked:
    # Do NOT call target_doc.Close() -- you don't own this object
    output.print_md('[SKIP] File is loaded as a Revit Link. Close the host first.')
    continue          # target_doc = None pattern: skip and move on
```

Also note: calling `.Close(False)` on a linked doc **owned by a host project**
will throw. Guard the close call with `if target_doc is not None and not target_doc.IsLinked`.

---

## WPF — Per-Row ComboBox Defaults in DataGrid

### Expose available options as a list on the data item itself, not as a window-level resource
**Button:** Batch SP Import

When a `DataGrid` column uses a `ComboBox` with `ItemsSource` bound to a list of
choices (e.g. a list of UI Group labels), and each row should be pre-populated with
a default value, the cleanest pattern is to put **both** `AvailableXxx` and the
selected `Xxx` as properties directly on the data object:

```python
class ParameterItem(object):
    def __init__(self, definition, available_ui_groups):
        self.AvailableUIGroups = available_ui_groups  # list[str] -- shared ref
        self.UIGroupLabel      = available_ui_groups[0]  # per-row default
        self.AvailableBindings = ['Instance', 'Type']
        self.BindingType       = 'Instance'
```

```xml
<DataGridTemplateColumn Header="UI Group" Width="200">
    <DataGridTemplateColumn.CellTemplate>
        <DataTemplate>
            <ComboBox ItemsSource="{Binding AvailableUIGroups}"
                      SelectedItem="{Binding UIGroupLabel, Mode=TwoWay,
                                    UpdateSourceTrigger=PropertyChanged}"/>
        </DataTemplate>
    </DataGridTemplateColumn.CellTemplate>
</DataGridTemplateColumn>
```

**Why not bind `ItemsSource` to a window-level property?** The `DataContext` of a
`DataGridTemplateColumn` cell is the row data object, not the window. A
`RelativeSource` binding to the window is verbose and unreliable in IronPython.
Passing the shared list as a constructor argument (same object reference for every
row) has negligible memory cost and avoids the binding complexity entirely.

---

## Revit API — Void Family Parameter Name Mismatch

### Never hardcode void family parameter names — expose them in the UI
**Button:** Clash Openings

When placing a void family instance and sizing it with `set_param(inst, 'Width', value)`,
the call will silently fail if the family's actual parameter name is different
(e.g. `dx` instead of `Width`). `LookupParameter` returns `None`, `set_param`
logs a "not found" result, and the void keeps its **default type dimensions** —
producing grossly oversized openings with no obvious error to the user.

**Root cause:** different void families use different parameter names for width,
height, and depth. Hardcoding `Width` / `Height` / `Depth` only works for families
that follow that exact convention.

**Fix:** add editable text fields to the UI so the user can type the correct
parameter names for their specific void family:

```python
# In the window class:
self.result_param_w = (self.UI_txt_param_w.Text or '').strip() or 'dx'
self.result_param_h = (self.UI_txt_param_h.Text or '').strip() or 'dz'
self.result_param_d = (self.UI_txt_param_d.Text or '').strip() or 'dy'

# In the clash detection function:
set_param(void_inst, param_w, opening_w)
set_param(void_inst, param_h, opening_h)
set_param(void_inst, param_d, depth_ft)
```

**Also:** call `doc.Regenerate()` after `NewFamilyInstance` and before `set_param`
to ensure the newly placed instance's parameters are initialized and writable.

---

### Void family axis mapping: height ≠ Y, depth ≠ Z
**Button:** Clash Openings

A common void family convention uses `dx` / `dy` / `dz` where the axes map to:

| Family param | Geometric meaning | Script value |
|---|---|---|
| `dx` | Opening width (perpendicular to MEP run, horizontal) | `opening_w` |
| `dy` | Depth along the MEP run (extrusion direction) | `depth_ft` |
| `dz` | Opening height (perpendicular to MEP run, vertical) | `opening_h` |

This is **not** the intuitive mapping — `dy` sounds like "height" but is actually
the depth along the pipe/duct axis. Swapping `dy` ↔ `dz` produces voids with
the wrong proportions (short and wide instead of tall and narrow, or vice versa).

**Rule:** always verify which family parameter controls which physical dimension
by manually editing one instance in the Revit UI before writing the mapping in code.

---

## Revit API — Pipe Diameter Retrieval from Linked Models

### `Pipe.Diameter` property often fails — use a multi-fallback chain
**Button:** Clash Openings

`Pipe.Diameter` as a direct .NET property is unreliable across Revit versions and
linked documents. A bare `float(mep_elem.Diameter)` wrapped in a single `except`
silently returns `None`, causing all pipes to be skipped with no voids placed.

**Fix:** use a cascading fallback chain, ordered from most to least reliable:

```python
# 1. Direct .Diameter property
# 2. BuiltInParameter.RBS_PIPE_DIAMETER_PARAM
# 3. BuiltInParameter.RBS_PIPE_OUTER_DIAMETER
# 4. BuiltInParameter.RBS_PIPE_INNER_DIAM_PARAM
# 5. BuiltInParameter.RBS_CURVE_DIAMETER_PARAM
# 6. ConnectorManager — read connector.Radius * 2
# 7. Name-based search — iterate all parameters, check for "diameter" / "radius"
# 8. Log a warning with the Pipe's ElementId so the user can diagnose
```

The **ConnectorManager** approach is the most universally reliable because every
MEP element with connectors exposes a `Radius` property on each connector:

```python
def _connector_diameter(mep_elem):
    mgr = mep_elem.ConnectorManager
    if mgr is None:
        return None
    for conn in mgr.Connectors:
        r = conn.Radius
        if r > 1e-9:
            return 2.0 * r
    return None
```

The **name-based search** catches non-standard families where parameters are named
things like `Pipe Radius` or `Nominal Diameter` — multiply radius values by 2:

```python
for p in mep_elem.Parameters:
    pname = p.Definition.Name.lower()
    v = p.AsDouble()
    if 'diameter' in pname:
        return (v, v)
    if 'radius' in pname:
        return (2.0 * v, 2.0 * v)
```

**Always log skipped pipes** so the user can see which elements failed and
investigate their parameter names in the Revit UI.

---

### Geometry-driving instance params: verify the value AFTER `doc.Regenerate()`, never right after `Set()`
**Button:** Clash Openings
**Revit version:** 2025

Setting a parameter that drives family geometry (e.g. `Opening Width` on a void)
returns `True` from `Parameter.Set(value)`, but **`Parameter.AsDouble()` keeps
reporting the OLD value until the document is regenerated.** A read-back check
placed immediately after `Set()` therefore sees the stale value and wrongly
concludes the write failed.

This burned a whole batch: the tool sized 373 voids correctly, read back the
stale pre-regen value, decided every one "did not stick … likely a TYPE
parameter", and **deleted all of them** — reporting `Created: 0, Failed: 373`.
A diagnostic confirmed `Set(0.2461) -> True, after = 2.9528` (old value) before
regen, then the correct value after.

**Rule:** set all geometry params first, call `doc.Regenerate()` **once**, and
only THEN read back to verify:

```python
for nm, val in targets:
    p = void_inst.LookupParameter(nm)
    p.Set(float(val))          # returns True, but AsDouble() still stale
doc.Regenerate()              # values commit to geometry here
for nm, val in targets:
    actual = void_inst.LookupParameter(nm).AsDouble()
    if abs(actual - float(val)) > 1e-3:
        fails.append(...)      # only NOW is a mismatch real
```

A `Set()->True` with a wrong post-regen read-back is the genuine TYPE-parameter
signature; a wrong read-back *before* regen means nothing.

---

### Revit refuses to tilt a family instance — place voids axis-aligned, sized to the global bounding box
**Button:** Clash Openings
**Revit version:** 2025

`ElementTransformUtils.RotateElement` raises **"Can't rotate element into this
position"** when trying to tilt a family instance out of plan (to follow a sloped
or vertical MEP run), and for the void family used here Revit rejected even
**in-plane** (vertical-axis) rotation. The rotation is rejected at commit, so the
void is auto-deleted — the same `Created: N, Failed: 0` optimistic count appears
in the log *before* Revit's failure handler removes them, which is misleading.

Authoring the family as **Work Plane-Based did NOT help** — the placement type is
irrelevant; Revit still refused the rotation.

**Fix that worked: don't rotate at all.** Place every void axis-aligned (local
X/Y/Z = global X/Y/Z) and size it to the **global axis-aligned bounding box** of
the run's path through the host. The box then fully encloses horizontal, sloped
and vertical runs without any `RotateElement` call:

```python
# midpoint placement, no rotation:
inst = doc.Create.NewFamilyInstance(midpoint, void_symbol, StructuralType.NonStructural)

# size to the global AABB of the entry->exit segment through the host:
seg  = exit_pt - entry_pt
half = 0.5 * cross_section + clearance + poke_through
opening_w = abs(seg.X) + 2.0 * half   # local X == global X
opening_d = abs(seg.Y) + 2.0 * half   # local Y == global Y
opening_h = abs(seg.Z) + 2.0 * half   # local Z == global Z
```

For round MEP an axis-aligned box is a perfectly good opening; for the rare
diagonal rectangular run it's acceptably generous. Trade-off accepted in exchange
for placement that never fails. (Confirmed working in Revit 2025.)

> Supersedes the older "void family axis mapping (dy vs dz)" note above: with
> axis-aligned placement the family's local axes simply map to global axes, so
> there is no run-relative mapping to get wrong.

---

---

## Revit API — Collectors & Performance

### Never call the view-scoped `FilteredElementCollector(doc, viewId)` once per view in a loop
**Button:** Title Block Manager
**Revit version:** 2025

To read the title block on each sheet, the first version did this per sheet:

```python
for sheet in all_sheets:
    instances = FilteredElementCollector(doc, sheet.Id) \
        .OfCategory(BuiltInCategory.OST_TitleBlocks) \
        .WhereElementIsNotElementType()
```

On a 111-sheet project the window took **10+ minutes** to open. The view-scoped
collector constructor `FilteredElementCollector(doc, viewId)` does not just
filter — it asks Revit *"what is visible in this view?"*, which forces Revit to
**regenerate that view**. Calling it once per sheet regenerates every sheet in
the project, sequentially. It is an O(N-views) regeneration loop disguised as a
cheap query.

**Fix:** one document-wide collector, grouped in Python by each element's
`OwnerViewId` (the view it belongs to). Milliseconds instead of minutes.

```python
def get_title_blocks_by_sheet(doc):
    result = {}
    for tb in (FilteredElementCollector(doc)
               .OfCategory(BuiltInCategory.OST_TitleBlocks)
               .WhereElementIsNotElementType()
               .ToElements()):
        owner = tb.OwnerViewId.IntegerValue      # the sheet it sits on
        result.setdefault(owner, []).append(tb)
    return result
```

**Rule:** view-specific elements (title blocks, tags, detail items, dimensions)
carry `OwnerViewId`. To bucket them per view, collect once document-wide and
group by `OwnerViewId` — never construct a view-scoped collector inside a loop.

---

## WPF / XAML — DataGrid Multi-Edit Cascade

### Snapshot the row selection on `PreviewMouseLeftButtonDown`, not in the Click/SelectionChanged handler
**Button:** Title Block Manager

Goal: highlight a range of rows, then **one** checkbox click (or **one** Target
combo change) applies to **every** highlighted row. The naive approach — read
`grid.SelectedItems` inside the `Click` / `SelectionChanged` handler — only ever
sees a **single** row, because a plain left-click on a cell collapses the
multi-selection to that one row *before* the handler runs.

**Fix:** capture the highlighted set on `PreviewMouseLeftButtonDown` (a tunnelling
event that fires *before* the grid changes selection), then cascade the edit
across that snapshot in the Click/SelectionChanged handler:

```xml
<CheckBox ... PreviewMouseLeftButtonDown="UIe_snapshot_selection" Click="UIe_row_check_clicked"/>
<ComboBox ... PreviewMouseLeftButtonDown="UIe_snapshot_selection" SelectionChanged="UIe_target_changed"/>
```

```python
def UIe_snapshot_selection(self, sender, e):
    # Combo: only snapshot on the click that OPENS it. Clicking an item inside
    # the already-open dropdown would re-fire this and overwrite the good
    # snapshot with the collapsed single-row selection.
    if getattr(sender, 'IsDropDownOpen', False):
        return
    self._snapshot = list(self.UI_sheets_grid.SelectedItems)
```

**Gotchas:**
- The combo's dropdown items re-fire `PreviewMouseLeftButtonDown` — guard with
  `IsDropDownOpen` so only the opening click snapshots.
- After cascading values onto the plain (non-INPC) data objects, call
  `grid.Items.Refresh()` to repaint in place (preserves scroll), and wrap it in
  a `self._suppress` flag cleared at `DispatcherPriority.Background` so the
  `SelectionChanged` events fired by combo regeneration don't recurse.
- Only refresh when the edit actually cascaded (`len(rows) > 1`); a single-row
  edit already shows via its own TwoWay binding.

This supersedes the older "multi-row checkbox toggling" note (Place Link All
Coords) for the case where the selection must survive the very click that edits
a cell.

---

### A keyed style without `BasedOn` drops the theme (white dropdown in dark mode)
**Buttons:** Sheet Studio (rebuild) 1.5.0.0
**Revit version:** 2024/2025

A cell editor written as `<ComboBox Style="{StaticResource SSN_CellPicker}"/>`, where the keyed style only
set Height/Margin, replaces the implicit Field Atlas `ComboBox` style from `OAStyles.xaml` with the plain
Windows template. Its popup is white, but the text still inherits the window's `TextPrimary`, which is
near-white in dark mode, so the list is unreadable. Light mode looks fine, so it hides until someone
switches theme. `BasedOn="{StaticResource {x:Type ComboBox}}"` does not help either: `OABaseWindow`
merges `OAStyles.xaml` AFTER `wpf.LoadComponent`, so at parse time that lookup finds only the system style.

**Fix:** give in-grid editors (`CellEditingTemplate` TextBox / ComboBox) no keyed style; set Height,
Margin and alignment inline. The implicit theme style then applies when the template is built, after
the merge. Check a new dropdown in DARK mode with its list open; `render_xaml.ps1` cannot open a popup.

## Deployment — Server Sync & Shell Scripts

### Windows `.bat` files must be saved with CRLF line endings
**Script:** `sync-to-server.bat`

A batch file with LF-only (Unix) line endings makes `cmd.exe` mis-parse it: the
window opens and **closes instantly with no error message**, doing nothing. This
is easy to introduce when a tool/editor writes the file with `\n` endings.

- Fix: save shell scripts as **CRLF**.
- Guard permanently via `.gitattributes` at the repo root:

```gitattributes
*.bat text eol=crlf
*.cmd text eol=crlf
*.ps1 text eol=crlf
```

This forces CRLF on checkout regardless of the committer's platform or
`core.autocrlf`, so the script can never silently revert to LF.

---

### No parentheses in `echo` text inside `if (...)` blocks
**Script:** `sync-to-server.bat`

Inside a parenthesised block, an unescaped `)` ends the block early:

```bat
if %RC% GEQ 8 (
    echo  Sync FAILED  (robocopy code %RC%)   ::  <-- the ) closes the if-block
    echo  locked a family .rfa file            ::      -> ": was unexpected at this time"
)
```

The error is `": was unexpected at this time"`. Two safe options: escape the
parens (`^(` `^)`), or — cleaner — **avoid parenthesised `if` blocks entirely and
use `goto` labels**:

```bat
if %RC% GEQ 8 goto :failed
... success ...
goto :end
:failed
echo  Sync FAILED.  robocopy code %RC%
goto :end
:end
```

The `goto` form sidesteps the whole class of paren/quote-in-block traps.

---

### Always sync with `robocopy /MIR`, never a manual copy
**Script:** `sync-to-server.bat`  ·  **Symptom button:** any stacked panel (e.g. `model.panel`)

A manual copy only **adds** files; it never removes ones you deleted/moved. So
after a restructure (e.g. moving `RampBuilder.pushbutton` into a `.stack`), a
hand copy leaves the **old** `model.panel\RampBuilder.pushbutton` next to the new
`col1.stack\RampBuilder.pushbutton`. On the next pyRevit reload the button name
exists twice and the stack build throws:

> `Autodesk.Revit.Exceptions.ArgumentException: The name already exists:RampBuilder`
> `… at RibbonPanel.AddStackedItems(...)`

`robocopy "%SOURCE%" "%TARGET%" /MIR` mirrors (adds *and* purges), so old
locations are removed automatically and the duplicate can't occur. Other notes:

- Target the **UNC path** (`\\server\share\...`), not a mapped drive letter — a
  freshly launched `cmd` window often reports a mapped drive as "disconnected"
  and the reachability guard false-fails with "cannot reach the server".
- **Close Revit before syncing** — it can lock the bundled `.rfa` families, which
  makes robocopy fail mid-sync (exit code ≥ 8).

---

### A `.stack` that renders side-by-side is usually a stale pyRevit build
**Symptom button:** `model.panel` (RampBuilder + Tread Numbers)

`model.panel\col1.stack` with 2 pushbuttons should render as a small vertical
stack, not two large side-by-side buttons. If the folder structure is correct
(2–3 bundles, no stray files, matches a working stack like `Sheets.panel`) and
the pyRevit log shows `UI created for extension: Bainona-EG` with no error, the
side-by-side rendering is a **cached/stale UI**, not a config bug — moving bundles
into a `.stack` often needs a full cache rebuild, not a soft Reload. Close **all**
Revit instances, open one, Reload; if it persists, clear the pyRevit cache.

---

## Revit API — Stairs: risers vs treads

### Stair numbering counts RISERS; a run has one more riser than tread
**Button:** Tread Numbers
**Verified:** 2026-07-20, in Revit, against the native tool

```
run.ActualRisersNumber == run.ActualTreadsNumber + 1
```

The top "tread" of a run is the landing / floor slab it arrives at, so Revit
doesn't count it as a tread. Revit's **native** stair annotation numbers
**risers**, so anything counting `ActualTreadsNumber` comes out **one short on
every stair** — not an edge case, and it looks plausible enough to ship
unnoticed. This escaped to a colleague's sheets before anyone caught it.

Count and position are two separate decisions, and it's easy to fix one and
silently break the other:

```python
n        = max(1, int(run.ActualRisersNumber))    # how many numbers
n_treads = max(1, int(run.ActualTreadsNumber))    # what they're spaced by

# Number i labels the step you arrive at after climbing riser i ->
# centre it on that tread, BETWEEN the riser lines, not on them.
params = [(i + 0.5) / n_treads for i in range(n)]
```

Dividing by the riser count here instead would skew the spacing (and, in
sections, the apparent slope) — **the going is measured per tread.**

### `GetStairsPath()` evaluation must extrapolate past the run end

Because there are `n_treads + 1` numbers spaced every `1 / n_treads`, the top
riser's number lands at param **> 1.0** — half a tread past the end of the
stairs path, on the landing the run arrives at. A typical arc-length evaluator
clamps:

```python
t = min(1.0, max(0.0, t))    # <- silently piles the top number on the last riser line
```

That produces one wrong number with no error — easy to miss on a busy plan.
Extrapolate along the end tangent instead when `dist > total`
(`_eval_along` in the Tread Numbers `script.py`). Caveat: this follows the
**last curve's** tangent, so it's exact for a straight final leg but drifts if a
run ends mid-curve (winders).

**Wider lesson:** when simplifying a tool's UI, check whether an option being
dropped is *cosmetic* or *semantic*. The Tread/Riser toggle looked like a
placement option and was removed with the justify/offset controls during the
1.3.0.0 (was v2.1) UI cleanup — but it governed **counting**, and hardcoding one branch shipped the
off-by-one.

---

*Last updated: 2026-07-20 — Stairs: native numbering counts risers (treads + 1); centre numbers on treads, not riser lines; path evaluation must extrapolate past the run end for the top riser*

---

## Revit API — Electrical (Panel Load Bridge)

*All of the below verified in Revit 2024.2 on 2026-09-01, when a federated
SMDB panel schedule first showed all five load classifications from DPs
living inside links.*

### A device's connector load is usually NOT settable from a project
**Button:** Panel Load Bridge

An electrical connector's apparent load is fixed inside the family. A device
family will often *also* carry writable parameters with promising names —
`ApparentLoadPhase1`, `Apparent Load PH.A` — that are the author's own
scheduling fields, **associated to nothing**. Writing them succeeds, reading
them back agrees, and the panel goes on reporting the family's own figure.

**Never trust a load parameter because its name looks right.** Write it, then
re-read the *panel*, and put the value back if the panel did not move. The
panel is the only oracle.

### `IsReadOnly` is not the same question as "can be associated"
**Button:** Panel Load Bridge

A connector's `Apparent Load` reports read-only **inside the family document
too** — nothing can type a value into it — yet it is exactly the parameter
Revit expects a family parameter to drive. Filtering candidates on
`IsReadOnly` skips the only parameter that matters.

Ask `FamilyManager.CanElementParameterBeAssociated(param)` instead.

### An unbalanced connector has no "Apparent Load" at all
**Button:** Panel Load Bridge

With `System Type = Power - Unbalanced` the connector exposes
`Apparent Load Phase 1/2/3` and **no** plain `Apparent Load`. At 1 pole,
phases 2 and 3 are greyed at 0.00 VA and only phase 1 is live. Any code
looking for a parameter literally named "Apparent Load" finds nothing.
Prefer the phase parameter that already carries a non-zero value.

### `Document.EditFamily` refuses to run inside a `TransactionGroup`
**Button:** Panel Load Bridge

It drives its own transaction, so it throws while **any** API transaction
phase is open — and an open `TransactionGroup` counts as one. Same rule as
`RevitLinkType.Reload()`. Family editing needs its own phase, before the
group opens.

### Unlock a device family in the LINK, never in the federated model
**Button:** Panel Load Bridge

Editing the host's copy makes it differ from the version inside the link. The
next `ElementTransformUtils.CopyElements` then brings the link's original in
*alongside* it under a `<name>1` name, and wires that one up instead — so the
fix appears to do nothing. `UseDestinationTypes` answers the duplicate-*type
name* prompt; it does not make Revit reuse a host family whose content has
diverged.

### Load a prepared family from the open document, not from its file
**Button:** Panel Load Bridge

`doc.LoadFamily(path, ...)` returns a bare `False` — no reason, no exception —
when Revit has already loaded a family from that path earlier in the session.
`familyDoc.LoadFamily(doc, options)` loads the still-open document and returns
the `Family` object directly, which also removes the need to find the result
by name afterwards. Save the family first only to *rename* it.

### IronPython `out` parameters on Revit interfaces take `.Value`
**Button:** Panel Load Bridge

```python
def OnFamilyFound(self, familyInUse, overwriteParameterValues):
    overwriteParameterValues.Value = True   # NOT: return (True, True)
    return True
```

Returning a tuple leaves the out parameter unset, and `LoadFamily` then
returns False the moment the family already exists — so it works on the first
run and fails on the second. Reference implementations live in
`pyrevitlib/pyrevit/revit/db/create.py` (`FamilyLoaderOptionsHandler`,
`CopyUseDestination`); check them rather than recalling the convention.

### Name lookups are not identity — three failures in one tool
**Button:** Panel Load Bridge

`DistributionSysType` names read back as **empty strings** through every
`Element.Name` route, so a by-name search matched nothing while six systems
sat in the document. The same mistake then cost a round finding a
freshly-loaded family. Ask the object that already points at the thing —
`ElementId`, or the `Family` returned by `LoadFamily` — and match on that.

### A panel belongs to the level it stands on, not the nearest level
**Button:** Panel Load Bridge

`nearest_level()` is `min(|elevation - z|)`. Equipment is mounted **above**
its own floor — 1.8 m is typical — so on a 3.6 m floor-to-floor it sits
exactly halfway between two levels and the answer comes down to rounding.
Mount it any higher and "nearest" confidently returns the floor above. Two
links agreeing and a third disagreeing is what that looks like from outside.

For anything wall-mounted, take the **highest level at or below** the point,
with a small tolerance for something modelled slightly under its own floor.
Nearest is still right for a void in a slab.

### A connector load reports its old value until the document regenerates
**Button:** Panel Load Bridge

`bainona.params.set_param` verifies by reading the parameter straight back
after writing it. For a connector load driven by a family parameter that read
returns the **previous** value: writing 0 to a 1500 VA water heater read 1500
back, and the write after it read 0. Both looked like "value did not stick".

Never verify a load write against the parameter. Write, regenerate, and ask
the **panel** what changed.

### A single-pole dummy puts a whole classification on one phase
**Button:** Panel Load Bridge

One borrowed device per classification reproduces a panel's total exactly and
its phase balance not at all — 5.1 / 14.1 / 1.3 against a real 7.2 / 5.7 /
7.6, with phase currents to match, and the distortion carries up into the
board. Three carriers per classification, split in the source panel's ratio,
make both margins exact.

Revit assigns the phase when it circuits them, so do not try to control it:
give every carrier a distinct power-of-two load and read the panel **once** —
each phase total decomposes into exactly the carriers sitting on it, which
identifies all of them in one regeneration.

### A copy can only match its source's estimated demand if both files use the same demand factors
**Button:** Panel Load Bridge (1.5.0.0, confirmed 2026-12-09)

A copy's connected load and phase loads come from its carriers, so they match
the source exactly. Its **estimated demand** is computed by the HOST, with the
host's demand factor for each load classification. On the FDM model,
DB-2B-T11-04 read 13.598 kW against 14.010 kW in its source: the apartment
file `2BR-XXX-MOD-EL-000011` sets Lighting to 100 % while the host sets 75 %,
and 1.65 kW of lighting x 25 % is exactly the 0.41 kW gap. The tool is right
to report it as a difference. Compare the two files' demand factor
definitions (`ElectricalLoadClassification.DemandFactorId`, then
`GetValues()[i].Factor`) before suspecting the carriers.

### Connect needs the MDP to have a distribution system
**Button:** Panel Load Bridge (1.5.0.0, confirmed 2026-12-09)

`SelectPanel` refuses a feeder ("The panel and circuit do not match") when the
board has no distribution system, so every row fails. The four MDPs in the
FDM model had none; MDB-01 needed 230/400V-3PH set before Connect. The setup
window already says "NOT SET -- connecting will fail"; take it literally.

### A panel can sit on a circuit that has no panel, next to its real feeder
**Button:** Panel Load Bridge (fix confirmed in 1.5.1.0)

`MEPModel.GetElectricalSystems()` also returns power circuits whose
`BaseEquipment` is None (made without picking a panel; the FDM model has 123).
SMDB-RF sat on one of those AND on its new feeder from MDB-01, and
`feeder_circuit()` returned whichever came first, so the run reported "feeder
on selected MDP: no" for a board that was connected, and a re-run would have
offered it as unfed again. When looking for a feeder, prefer the leftover
circuit that HAS a `BaseEquipment`; on 637 boards that changed only SMDB-RF.

### A type's "Voltage" parameter may be text: read the connector's voltage
**Button:** Panel Load Bridge (confirmed in 1.5.2.0)

Swapping a copied board onto the model's own type of the same family and type name
looked safe when the type parameters matched. In the FDM model "06 WAY SMDB" is
415 V and the podium link's is 400 V, but the family's "Voltage" parameter is a
String, so a numeric comparison never saw the difference and every feeder failed
("The panel and circuit do not match"). Read the real voltage from the electrical
connector: `conn.GetMEPConnectorInfo().GetConnectorParameterValue(
ElementId(BuiltInParameter.RBS_ELEC_VOLTAGE))` (internal units, 1 V =
10.7639 internal), compare before and after `ChangeTypeId`, and switch back if it
moved. `CopyPasteOptions` with UseDestinationTypes does not help: a family edited in
the link comes in renamed (IBA_DB1, ...BOARD1), so it is never "the same type".

### Copying a panel out of a link also copies its distribution system, renamed
**Button:** Panel Load Bridge (fixed in 1.6.1.0)

`CopyElements` of a DP brings the DistributionSysType it points at, and the
UseDestinationTypes handler does not stop Revit from renaming it
("230/400V-3PH 37"): every stand-in got a private copy, 242 in the FDM model,
all with identical phase, wires and voltages. Re-point the boards at the
original and delete the copies afterwards, matching on the name without the
number AND the electrical values. Never match on values alone: 220/400V-3PH
and 230/400V-3PH have the same numbers (400 V / 230 V) and are different
design choices. Swapping a board to an equal system keeps its circuits.

### Act as another Revit user: change Revit.ini, start a NEW Revit
**Button:** Relinquish All Mine (For another user, 1.1.0.0)

`Application.Username` is read-only and a sync only releases what the current
name owns. A Revit started after the `Username=` line of
`%APPDATA%\Autodesk\Revit\Autodesk Revit <year>\Revit.ini` is changed runs under
that name; running Revits keep theirs. The file is UTF-16 LE with a BOM, and
Revit rewrites other keys on exit (not Username), so only ever swap that one
line back, never a whole saved copy. Put it back as soon as the new Revit has
started (it has read the name by then), or the next Revit you open is someone
else.

The line is often missing, and so can be its `[Partitions]` section: Revit then
uses a default name (the Windows login name on the PC checked). Adding
`[Partitions]` + `Username=<name>` works in Revit 2024 (1.1.2.0); remove it
afterwards instead of writing a name the user never set. The first release
demanded the line and failed on a colleague's PC, because it had only been
tested on a PC that had it.

### Automated Revit tests that must save: use `pyrevit run`, not the MCP
**Button:** Relinquish All Mine (test of 1.1.0.0)

MCP runs block Save/SaveAs, so they cannot build a test central.
`pyrevit run <script.py> --revit=2024` starts its own Revit, runs the script
with no guard (create, SaveAs central, borrow, close) and exits; write results
to a JSON file, the script has no other output. Three runs (setup, borrow as a
test user, run the tool) took about 6 minutes in total.

### The first open in a freshly started Revit can crash: open a local copy, retry once
**Button:** Relinquish All Mine (For another user, 1.1.1.0)

In a second Revit started from code, the FIRST `Application.OpenDocumentFile` on a
workshared model sometimes fails with "A managed exception was thrown by Revit or by
one of its external applications". The journal shows "catch SelectedPartitionsForEdit
and do decommitDocument" and a captured crash; the Steel Connections add-in error that
follows is only a side effect. It hit local copies and centrals alike, never in
headless `pyrevit run`, and the next open of the same file always worked. Open a fresh
local copy (`WorksharingUtils.CreateNewLocal` into a temp folder), retry once with a
second fresh copy, then fall back to the central. Read the inner exception
(`ex.InnerException`, or `ex.clsException.InnerException` in IronPython): the outer
message says nothing.

When checking who owns what afterwards, open with `OpenAllWorksets`: with
`CloseAllWorksets` the elements on closed worksets are not loaded and a
`FilteredElementCollector` reports nothing. Also give `pyrevit run` an absolute
Windows path to the script: a relative one silently runs nothing.

### Copying a sheet's views: line up the drawing, not the viewport box
**Button:** Sheet Studio (Duplicate, 1.6.0.0)

Giving the new viewport the same `GetBoxCenter()` puts a dependent or undetailed copy
up to about 2 ft off, because its box has a different size (annotations missing, crop
changed). Shift the centre so that the same model point lands on the same sheet point,
and check with `GetProjectionToSheetTransform`.

### Split schedules: copy the instances as elements
**Button:** Sheet Studio (Duplicate, 1.6.0.0)

`ScheduleSheetInstance.Create` with a segment index can refuse a split schedule
("segmentIndex is not a valid segment index"). Copying the existing instances from sheet
to sheet with `ElementTransformUtils.CopyElements` keeps every segment and its place.

### An empty selection must never mean "all" in a delete
**Buttons:** Sheet Studio, Sheet Studio (old) (Remove Clouds, 1.6.0.0)

Remove Clouds treated an empty revision list like "no filter" and deleted every cloud.
Keep the two apart: `None` = no filter, `[]` = nothing chosen = do nothing. Test both.
