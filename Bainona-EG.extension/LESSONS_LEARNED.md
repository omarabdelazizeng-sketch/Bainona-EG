# Bainona Extension — Lessons Learned

A living document. Add entries here whenever you hit a non-obvious API behaviour,
a WPF quirk, or a workflow constraint that cost meaningful debugging time.

---

## Revit API — Links & Shared Coordinates

### `PublishCoordinates` requires a specific `LinkElementId` overload
**Button:** Place Link All Coords  
**Revit version:** 2024/2025

`doc.PublishCoordinates()` does NOT accept a plain `ElementId` or a single-argument
`LinkElementId`. The correct call is:

```python
from Autodesk.Revit.DB import LinkElementId

# proj_loc  = ProjectLocation from the LINKED document
# inst.Id   = ElementId of the RevitLinkInstance in the HOST document
target_id = LinkElementId(inst.Id, proj_loc.Id)
doc.PublishCoordinates(target_id)
```

- **First argument** → `ElementId` of the `RevitLinkInstance` (host doc)  
- **Second argument** → `ElementId` of the target `ProjectLocation` (linked doc)  

This binds the specific instance to the specific named site, making the
**Shared Site** field in Properties show the correct name instead of `<Not Shared>`.

---

### `PublishCoordinates` must run inside an open host transaction
**Button:** Place Link All Coords

Despite writing data into the linked file, `PublishCoordinates` also modifies
the host document. Calling it outside any open `Transaction` throws:

> `Modifying is forbidden because the document has no open transaction.`

**Pattern:** run it in a **second** transaction, separate from the placement
transaction, so the link instances are fully committed before publishing:

```python
# Transaction 1 — create and position instances → Commit
# Transaction 2 — PublishCoordinates for each instance → Commit
```

---

### You cannot open a `Transaction` on a linked document from the host
**Button:** Place Link All Coords

```python
Transaction(linked_doc, 'name')  # ❌ throws:
# "Document is a linked file. Transactions can only be used in primary documents."
```

Any attempt to modify a linked document's data (e.g. `ActiveProjectLocation`)
via a host-side `Transaction` will fail. The linked document is read-only from
the host's perspective through the normal transaction API.

---

### `RevitLinkInstance` does NOT have a `LinkCoordinateSystemLocation` property (Revit 2024)
**Button:** Place Link All Coords

This property does not exist on `RevitLinkInstance` in Revit 2024/2025.
Attempts to set it raise:

> `'RevitLinkInstance' object has no attribute 'LinkCoordinateSystemLocation'`

Use `PublishCoordinates` with the two-argument `LinkElementId` instead (see above).

---

### Reading `ProjectLocations` from a linked document
**Button:** Place Link All Coords

The in-memory `Document` for a loaded link can be retrieved by matching names:

```python
for d in app.Documents:
    if d.IsLinked and link_name in (d.Title or ''):
        linked_doc = d
        break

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
'2109-BEC-SD.rvt : 2BT7-7th-292 : location Podium - 1st Floor - a'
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

## Revit API — Transactions

### Two-transaction pattern for operations that touch separate documents
When an operation touches both the host document and a linked document
(e.g., place instances + publish coordinates), split into **two sequential
transactions** on the host document:

```
Transaction 1 (host): structural changes (create, move, pin elements)
                       → Commit
Transaction 2 (host): post-commit operations (PublishCoordinates, etc.)
                       → Commit
```

Combining both in one transaction can cause silent failures because some
operations require the prior changes to be fully committed first.

---

### `PublishCoordinates` requires the linked file's **Project Info** workset to be editable
**Button:** Sync Link Coords

`PublishCoordinates` writes coordinate data into the **linked file**. If that file
is workshared, Revit must make the **Project Info** workset editable to complete
the write. If the workset is owned by another user or the local file belongs to
a different user name, Revit shows:

> *"Unable to make the necessary Workset (Project Info) editable in the Linked
> File in order to change the Shared Coordinates."*

**Key distinction:**

| Linked file type | `PublishCoordinates` result |
|---|---|
| **Detached** (no worksets) | Always succeeds — no ownership constraints |
| **Workshared** (central/local) | Fails if Project Info workset is not editable |

**User-facing fix:** Before running the script, open the MEP link's local file
→ Collaborate → Worksets → make **Project Info** editable → Synchronize.
Then re-run the button. Alternatively, create a fresh local file from central
under the correct user name to resolve any user mismatch.

```python
class _LinkCoordFailuresPreprocessor(IFailuresPreprocessor):
    def PreprocessFailures(self, fa):
        for msg in list(fa.GetFailureMessages()):
            sev = msg.GetSeverity()
            if sev == FailureSeverity.Warning:
                fa.DeleteWarning(msg)
            elif sev == FailureSeverity.Error:
                res_types = list(msg.GetApplicableResolutionTypes())
                if res_types:
                    fa.ResolveFailure(msg)
        return FailureProcessingResult.Continue
```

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

*Last updated: 2026-05-06 — added link instance name parsing and PublishCoordinates worksharing constraint*
