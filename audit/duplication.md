# Duplication Audit — 2026-05-24

## Summary
- Total files scanned: 30
- Total duplication blocks found: 15
- Estimated lines of duplicate code: ~460 (counting every copy)

---

## Findings

### 1. `apply_transform()` — link instance move + rotate

**What it does:** Moves a `RevitLinkInstance` to a target origin (translation) then rotates it to match a target basis vector (rotation around Z + optional slope).

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Sync Link Coords.pushbutton/script.py` | L95–L133 | Verbatim |
| `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Place Link All Coords.pushbutton/script.py` | L126–L164 | Verbatim (comment says "identical to Sync Link Coords") |

**Sample (first occurrence — slc/script.py L95–L133):**

```python
def apply_transform(link_inst, target_transform, position_index):
    # [2-A] Read current transform
    try:
        current = link_inst.GetTotalTransform()
    except Exception as ex:
        raise Exception('[2-A] GetTotalTransform failed at position {0}: {1}'.format(
            position_index, str(ex)))

    # [2-B] Translation
    try:
        translation = target_transform.Origin - current.Origin
        if translation.GetLength() > 1e-6:
            ElementTransformUtils.MoveElement(doc, link_inst.Id, translation)
            current = link_inst.GetTotalTransform()
    except Exception as ex:
        raise Exception('[2-B] MoveElement failed at position {0}: {1}'.format(
            position_index, str(ex)))

    # [2-C] Rotation
    try:
        if not current.BasisX.IsAlmostEqualTo(target_transform.BasisX, 1e-6):
            angle = current.BasisX.AngleTo(target_transform.BasisX)
            cross = current.BasisX.CrossProduct(target_transform.BasisX)
            if cross.Z < 0:
                angle = -angle
            if abs(angle) > 1e-6:
                pivot    = link_inst.GetTotalTransform().Origin
                rot_line = Line.CreateBound(pivot, pivot + XYZ.BasisZ)
                ElementTransformUtils.RotateElement(
                    doc, link_inst.Id, rot_line, angle
                )
    except Exception as ex:
        raise Exception('[2-C] RotateElement failed at position {0}: {1}'.format(
            position_index, str(ex)))
```

**Recommendation:** Extract to `lib/oa_link_utils.py` as `apply_link_transform(doc, link_inst, target_transform, position_index)`. Both callers already import from `oa_utils`; adding a second shared module follows the same pattern.

---

### 2. `_get_linked_doc()` — find in-memory Document for a RevitLinkType

**What it does:** Walks `app.Documents` matching the link type's name against open document titles; returns the `Document` or `None`.

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Sync Link Coords.pushbutton/script.py` | L162–L172 | Verbatim |
| `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Place Link All Coords.pushbutton/script.py` | L173–L186 | Verbatim (adds `from Autodesk.Revit.DB import Element` inside body) |
| `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Place Link All Coords.pushbutton/plac_window.py` | L84–L95 | Verbatim (uses `self.app` instead of module-level `app`) |

**Sample (slc/script.py L162–L172):**

```python
def _get_linked_doc(link_type):
    """Returns the in-memory Document for a RevitLinkType, or None."""
    link_name  = Element.Name.GetValue(link_type) or ''
    clean_name = link_name.replace('.rvt', '').lower()
    for d in app.Documents:
        if not d.IsLinked:
            continue
        doc_title = (d.Title or '').lower()
        if clean_name in doc_title or doc_title in clean_name:
            return d
    return None
```

**Recommendation:** Move to `lib/oa_link_utils.py` as `get_linked_doc(app, link_type)`. The `app` instance must be passed in because the window variant uses `self.app`.

---

### 3. `_find_project_location_by_name()` — look up a `ProjectLocation` by name

**What it does:** Iterates `linked_doc.ProjectLocations` to find a location whose `.Name` matches.

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Sync Link Coords.pushbutton/script.py` | L175–L183 | Verbatim |
| `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Place Link All Coords.pushbutton/script.py` | L189–L199 | Verbatim |

**Sample:**

```python
def _find_project_location_by_name(linked_doc, site_name):
    try:
        for proj_loc in linked_doc.ProjectLocations:
            if proj_loc.Name == site_name:
                return proj_loc
    except Exception:
        pass
    return None
```

**Recommendation:** Extract to `lib/oa_link_utils.py` as `find_project_location_by_name(linked_doc, site_name)`.

---

### 4. Failure preprocessor — warn-and-continue pattern

**What it does:** `IFailuresPreprocessor` that deletes `Warning`-severity failures and attempts `ResolveFailure` on `Error`-severity ones, then returns `Continue`.

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Sync Link Coords.pushbutton/script.py` | L143–L155 | `_SyncFailuresPreprocessor` — handles both Warning + Error |
| `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Place Link All Coords.pushbutton/script.py` | L88–L116 | `_LinkCoordFailuresPreprocessor` — identical logic, 10 extra comment lines |

**Sample (slc/script.py L143–L155):**

```python
class _SyncFailuresPreprocessor(IFailuresPreprocessor):
    def PreprocessFailures(self, fa):
        for msg in list(fa.GetFailureMessages()):
            try:
                if msg.GetSeverity() == FailureSeverity.Warning:
                    fa.DeleteWarning(msg)
                else:
                    res_types = list(msg.GetApplicableResolutionTypes())
                    if res_types:
                        fa.ResolveFailure(msg)
            except Exception:
                pass
        return FailureProcessingResult.Continue
```

**Recommendation:** Extract to `lib/oa_link_utils.py` as a single class `OALinkCoordFailuresPreprocessor`. The `IFailuresPreprocessor` base class and `FailureSeverity` / `FailureProcessingResult` imports go into the shared module.

---

### 5. OAStyles.xaml injection — shared stylesheet loader

**What it does:** Builds an absolute path to `lib/OAStyles.xaml`, creates a `ResourceDictionary`, sets its `Source` to a `Uri`, and merges it into `self.Resources.MergedDictionaries`.

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `Views.panel/.../vm_window.py` | L91–L95 | 4 `'..'` segments (tools/panel/tab/extension depth) |
| `Views.panel/.../vfl_window.py` | L62–L66 | 4 `'..'` segments |
| `Families.panel/.../fr_window.py` | L44–L48 | 3 `'..'` segments (one less depth level) |
| `Links.panel/.../lm_window.py` | L63–L68 | 4 `'..'` segments |
| `Links.panel/.../plac_window.py` | L43–L49 | 4 `'..'` segments |
| `Links.panel/.../slc_window.py` | L29–L33 | 4 `'..'` segments |
| `model.panel/.../floor_window.py` | L82–L87 | 3 `'..'` segments |
| `model.panel/.../report_window.py` | L38–L43 | 3 `'..'` segments |
| `Coordination.panel/.../co_window.py` | L69–L74 | 3 `'..'` segments |
| `Parameters.panel/.../bsi_window.py` | L120–L125 | 3 `'..'` segments |
| `Parameters.panel/.../bsi_progress.py` | L36–L41 | 3 `'..'` segments |

**Sample (lm_window.py L63–L68):**

```python
style_path = os.path.abspath(os.path.join(
    os.path.dirname(__file__), '..', '..', '..', '..', 'lib', 'OAStyles.xaml'))
if os.path.exists(style_path):
    res_dict = ResourceDictionary()
    res_dict.Source = Uri(style_path, UriKind.Absolute)
    self.Resources.MergedDictionaries.Add(res_dict)
```

**Recommendation:** The path depth varies by tool, so a single module-level helper cannot construct it. The cleanest fix is a free function in a future `lib/oa_wpf.py`:

```python
def inject_styles(window_file, resources_merged_dicts, depth=4):
    parts = ['..'] * depth + ['lib', 'OAStyles.xaml']
    style_path = os.path.abspath(os.path.join(os.path.dirname(window_file), *parts))
    if os.path.exists(style_path):
        from System import Uri, UriKind
        from System.Windows import ResourceDictionary
        rd = ResourceDictionary()
        rd.Source = Uri(style_path, UriKind.Absolute)
        resources_merged_dicts.Add(rd)
```

Called as `inject_styles(__file__, self.Resources.MergedDictionaries, depth=4)` from `__init__`.

---

### 6. Window chrome — `UIe_header_drag`

**What it does:** Calls `self.DragMove()` when the left mouse button is pressed.

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `vm_window.py` | L592–L594 | Verbatim |
| `vfl_window.py` | L373–L375 | Verbatim |
| `fr_window.py` | L136–L138 | Verbatim |
| `lm_window.py` | L249–L251 | Verbatim |
| `plac_window.py` | L320–L322 | Verbatim |
| `slc_window.py` | L117–L119 | Verbatim |
| `floor_window.py` | L217–L219 | Verbatim |
| `report_window.py` | L58–L60 | Verbatim |
| `co_window.py` | L188–L190 | Verbatim |
| `bsi_window.py` | L642–L644 | Verbatim |
| `bsi_progress.py` | L94–L96 | Verbatim |

**Sample:**

```python
def UIe_header_drag(self, sender, e):
    if e.LeftButton == MouseButtonState.Pressed:
        self.DragMove()
```

**Recommendation:** Cannot be extracted to a mixin trivially in IronPython 2.7 (multiple inheritance on WPF `Window` is unreliable). Accept duplication here or add to a future `OABaseWindow` mixin that is not a `Window` subclass, just a helper class. Keep duplicated but document as intentional — 3 lines × 11 files = 33 lines.

---

### 7. Window chrome — `UIe_header_btn_close`

**What it does:** Calls `self.Close()` (some also set `result_action = None` first).

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `vm_window.py` | L596–L597 | `self.Close()` only |
| `vfl_window.py` | L392–L393 | `self.Close()` only |
| `fr_window.py` | L151–L152 | `self.Close()` only |
| `lm_window.py` | L264–L265 | `self.Close()` only |
| `plac_window.py` | L335–L336 | `self.Close()` only |
| `slc_window.py` | L132–L133 | `self.Close()` only |
| `floor_window.py` | L231–L232 | `self.Close()` only |
| `co_window.py` | L195–L197 | Sets `result_action = None` first |
| `bsi_window.py` | L657–L659 | Sets `result_action = None` first |

**Sample:**

```python
def UIe_header_btn_close(self, sender, e):
    self.Close()
```

**Recommendation:** Same as Finding 6 — accept duplication for IronPython WPF window subclassing reasons.

---

### 8. Window chrome — minimize + maximize toggle

**What it does:** `UIe_header_btn_minimize` sets `WindowState.Minimized`; `UIe_header_btn_maximize` toggles between `Maximized` / `Normal` and swaps the `□` / `❐` button icon.

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `vm_window.py` | L599–L608 | Uses unicode escape `□` / `❐` |
| `vfl_window.py` | L377–L387 | Same unicode escapes |
| `fr_window.py` | L140–L149 | Uses literal `□` / `❐` |
| `lm_window.py` | L253–L262 | Uses literal `□` / `❐` |
| `plac_window.py` | L324–L333 | Unicode escapes |
| `slc_window.py` | L121–L130 | Unicode escapes |
| `floor_window.py` | L221–L229 | Uses literal `□` / `❐` |
| `bsi_window.py` | L646–L655 | Uses literal `□` / `❐` |

**Sample (vfl_window.py L377–L387):**

```python
def UIe_header_btn_minimize(self, sender, e):
    self.WindowState = WindowState.Minimized

def UIe_header_btn_maximize(self, sender, e):
    if self.WindowState == WindowState.Maximized:
        self.WindowState = WindowState.Normal
        self.UI_btn_maximize.Content = u'□'   # □
    else:
        self.WindowState = WindowState.Maximized
        self.UI_btn_maximize.Content = u'❐'   # ❐
```

**Recommendation:** Same mixin caveat as Findings 6–7. Consolidate the unicode vs literal inconsistency at minimum — all files should use the same character representation.

---

### 9. Summary markdown table — `## Summary` block

**What it does:** Prints a two-column markdown table with `| Result | Count |` rows to the pyRevit output panel, then shows a `TaskDialog` with the same totals.

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `Family Reloader.pushbutton/script.py` | L371–L413 | Larger table (7 row-types), uses `## Summary` |
| `Link Manager.pushbutton/script.py` | L605–L616 | 3 rows, `## Summary -- {action}` |
| `Place Link All Coords.pushbutton/script.py` | L447–L459 | 1 row |
| `Sync Link Coords.pushbutton/script.py` | L464–L481 | 3 rows (Created/Moved/Deleted) |
| `Clash Openings.pushbutton/script.py` | L912–L934 | 3 rows, also TaskDialog |
| `View Manager.pushbutton/vm_window.py` | L675–L681 | `## Apply Summary` |
| `View Manager.pushbutton/vm_window.py` | L735–L741 | `## Template Summary` |

**Sample (lm/script.py L605–L623):**

```python
output.print_md(
    '## Summary -- {0}\n'
    '| Result | Count |\n'
    '|---|---|\n'
    '| [OK] Succeeded | {1} |\n'
    '| [ERROR] Failed | {2} |'.format(action.capitalize(), ok, fail)
)
# ...
TaskDialog.Show(
    'Link Manager -- Done',
    '{0} complete.\n\n'
    '[OK]    Succeeded : {1}\n'
    '[FAIL]  Failed    : {2}'.format(action.capitalize(), ok, fail)
)
```

**Recommendation:** Extract to `lib/oa_utils.py` as:

```python
def print_summary(output, title, rows):
    """
    rows: list of (label_str, count_int)
    Prints a markdown table then shows a TaskDialog.
    """
```

---

### 10. Transaction boilerplate — try/start/commit/except/rollback

**What it does:** `t = Transaction(doc, ...)`, `t.Start()`, body, `t.Commit()`, with `except` block that checks `t.HasStarted()`, calls `t.RollBack()`, logs, and surfaces the error.

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `Link Manager.pushbutton/script.py` | L278–L310, L336–L348, L393–L408, L430–L455, L487–L512 | Five separate functions; rollback checks `t.HasStarted()` |
| `Views From Levels.pushbutton/script.py` | L93–L118 | Per-view transaction; rollback without `HasStarted()` |
| `View Manager.pushbutton/vm_window.py` | L635–L671, L700–L731 | Two bulk transactions; rollback without `HasStarted()` |
| `View Manager.pushbutton/vm_window.py` | L430–L444 | Rename transaction |
| `Batch SP Import.pushbutton/script.py` | L105–L155 | Transaction per file; rollback without `HasStarted()` |
| `model.panel/RampBuilder.pushbutton/script.py` | L321–L370 | Single floor transaction |

**Sample (lm/script.py pattern in `_do_reload`):**

```python
t = Transaction(doc, 'Link Manager -- Reload {0}'.format(name))
try:
    t.Start()
    result = lt.Reload()
    t.Commit()
except Exception as ex:
    if t.HasStarted():
        try: t.RollBack()
        except Exception: pass
    fail += 1
    errors.append(...)
```

**Recommendation:** The individual-item variant (one transaction per loop iteration) is hard to extract because loop state is interleaved. For the bulk variants (vm_window.py), consider a context-manager helper:

```python
class OATransaction(object):
    def __init__(self, doc, name): ...
    def __enter__(self): t.Start(); return t
    def __exit__(self, exc_type, exc, tb):
        if exc_type: t.RollBack()
        else: t.Commit()
```

Note: IronPython 2.7 supports `with` statements, but the context manager cannot log to `output` without an injected reference. Borderline — review needed.

---

### 11. Error reporting — traceback + TaskDialog

**What it does:** `output.print_md('**[ERROR] ...**')`, followed by `` output.print_md('```\n{0}\n```'.format(traceback.format_exc())) ``, then `TaskDialog.Show(...)`.

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `Views From Levels.pushbutton/script.py` | L143–L145, L153–L155, L172–L175 | Three instances, per-step labels |
| `View Manager.pushbutton/script.py` | L84–L87 | One instance |
| `View Manager.pushbutton/vm_window.py` | L665–L671, L723–L731 | Two instances |
| `Link Manager.pushbutton/script.py` | L526–L529, L553–L555 | Two instances |
| `Place Link All Coords.pushbutton/script.py` | L418–L422 | One instance |
| `Sync Link Coords.pushbutton/script.py` | L437–L440 | One instance |
| `Clash Openings.pushbutton/script.py` | L811–L815, L849–L851 | Two instances |

**Sample (vfl/script.py L143–L145):**

```python
output.print_md('**[ERROR] [3-A] Failed to load model data:**')
output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
TaskDialog.Show('OA-Tools Error [3-A]', str(ex))
```

**Recommendation:** Extract to `lib/oa_utils.py` as:

```python
def report_error(output, label, ex):
    import traceback as _tb
    output.print_md('**[ERROR] {0}:**'.format(label))
    output.print_md('```\n{0}\n```'.format(_tb.format_exc()))
    from Autodesk.Revit.UI import TaskDialog
    TaskDialog.Show('OA-Tools Error', str(ex))
```

---

### 12. `_confirm()` + `_alert()` message box helpers

**What it does:** `_confirm` wraps `MessageBox.Show(..., YesNo)`, returns `True` if `Yes`. `_alert` wraps `MessageBox.Show(..., OK)`.

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `vm_window.py` | L234–L245 | Both methods, title `'OA-Tools \| View Manager'` |
| `vfl_window.py` | L167–L172 | Both methods, title `'OA-Tools \| Views From Levels'` |

**Sample (vm_window.py L234–L245):**

```python
def _confirm(self, message):
    result = MessageBox.Show(
        message,
        'OA-Tools | View Manager',
        MessageBoxButton.YesNo
    )
    return result == MessageBoxResult.Yes

def _alert(self, message):
    MessageBox.Show(message, 'OA-Tools | View Manager', MessageBoxButton.OK)
```

**Recommendation:** Borderline — the only difference is the window title string, which must match the window. A future `OABaseWindow` mixin (not a `Window` subclass) could supply `_confirm(self, msg)` and `_alert(self, msg)` using `self.Title` as the dialog title.

---

### 13. `_get_column()` DataGrid helper

**What it does:** Iterates `datagrid.Columns` and returns the column whose `Header` text matches.

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `vm_window.py` | L227–L232 | Verbatim |
| `vfl_window.py` | L161–L165 | Verbatim (no docstring) |

**Sample:**

```python
def _get_column(self, datagrid, header_text):
    """Returns the DataGridColumn whose Header matches header_text, or None."""
    for col in datagrid.Columns:
        if str(col.Header) == header_text:
            return col
    return None
```

**Recommendation:** If a `OABaseWindow` mixin is introduced (see Finding 12), move this there. Otherwise extract to `lib/oa_wpf.py` as a free function `get_datagrid_column(datagrid, header_text)`.

---

### 14. `_rebuild_collection()` — ObservableCollection clear-and-refill

**What it does:** Clears an `ObservableCollection` then re-adds all items from a backing list (sometimes with an optional search/needle filter).

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `lm_window.py` | L113–L131 | Includes needle search filter |
| `plac_window.py` | L65–L68 | No filter — plain rebuild |
| `bsi_window.py — `_rebuild_projects_collection`` | L314–L320 | No filter |
| `bsi_window.py — `_rebuild_params_collection`` | L322–L330 | Needle filter |
| `bsi_window.py — `_rebuild_cats_collection`` | L332–L340 | Needle filter |
| `bsi_window.py — `_rebuild_groups_collection`` | L237–L240 | No filter, one-liner |

**Sample (lm_window.py L113–L131):**

```python
def _rebuild_collection(self):
    try:
        needle = (self.UI_txt_search.Text or '').strip().lower()
    except Exception:
        needle = ''

    self._collection.Clear()
    for item in self._all_links:
        if needle:
            hay_name = (item.Name or '').lower()
            hay_path = (item.Path or '').lower()
            if needle not in hay_name and needle not in hay_path:
                continue
        self._collection.Add(item)
```

**Recommendation:** The filter predicates differ per collection, so a fully generic helper is impractical. Borderline — review needed. The 4-line no-filter variant (Clear + loop + Add) could be a utility:

```python
def refill_collection(collection, items):
    collection.Clear()
    for item in items:
        collection.Add(item)
```

---

### 15. Unit conversion constant `MM_TO_FT`

**What it does:** Defines the millimetres-to-feet conversion factor as `1.0 / 304.8`.

**Appears in:**
| File | Lines | Variant |
|---|---|---|
| `Clash Openings.pushbutton/script.py` | L135 | `MM_TO_FT = 1.0 / 304.8` |
| `model.panel/RampBuilder.pushbutton/floor_window.py` | L25–L31 | Full dict `_TO_FEET = {'mm': 1.0 / 304.8, 'cm': 1.0 / 30.48, ...}` |
| `model.panel/RampBuilder.pushbutton/script.py` | L29 | `_CURVE_SAMPLE_SPACING = 0.200 / 0.3048` (same divisor, inline) |

**Sample:**

```python
# clash/script.py L135
MM_TO_FT = 1.0 / 304.8

# floor_window.py L25–L31
_TO_FEET = {
    'mm': 1.0 / 304.8,
    'cm': 1.0 / 30.48,
    'm':  1.0 / 0.3048,
    'ft': 1.0,
    'in': 1.0 / 12.0,
}
```

**Recommendation:** Add the full `_TO_FEET` dict to `lib/oa_utils.py` (or a new `lib/oa_units.py`) as `UNIT_TO_FT`. Replace the inline constant in `co/script.py` and the private dict in `floor_window.py` with imports.

---

## Files Scanned
- `Bainona-EG.extension/lib/oa_utils.py` — 386 lines
- `Bainona-EG.extension/Bainona.tab/Dev.panel/Place Wall Types.pushbutton/script.py` — 59 lines
- `Bainona-EG.extension/Bainona.tab/Views.panel/Column2.stack/View Manager.pushbutton/script.py` — 97 lines
- `Bainona-EG.extension/Bainona.tab/Views.panel/Column2.stack/View Manager.pushbutton/vm_window.py` — 742 lines
- `Bainona-EG.extension/Bainona.tab/Views.panel/Column2.stack/View Manager.pushbutton/vm_constants.py` — 96 lines
- `Bainona-EG.extension/Bainona.tab/Views.panel/Column2.stack/View Manager.pushbutton/vm_dialogs.py` — 101 lines
- `Bainona-EG.extension/Bainona.tab/Views.panel/Column2.stack/View Manager.pushbutton/vm_operations.py` — 33 lines
- `Bainona-EG.extension/Bainona.tab/Views.panel/Column2.stack/View Manager.pushbutton/vm_readers.py` — 209 lines
- `Bainona-EG.extension/Bainona.tab/Views.panel/Column2.stack/View Manager.pushbutton/vm_tables.py` — 152 lines
- `Bainona-EG.extension/Bainona.tab/Views.panel/Column2.stack/View Manager.pushbutton/vm_writers.py` — 178 lines
- `Bainona-EG.extension/Bainona.tab/Views.panel/Column2.stack/Views From Levels.pushbutton/script.py` — 195 lines
- `Bainona-EG.extension/Bainona.tab/Views.panel/Column2.stack/Views From Levels.pushbutton/vfl_window.py` — 417 lines
- `Bainona-EG.extension/Bainona.tab/Families.panel/Family Reloader.pushbutton/script.py` — 419 lines
- `Bainona-EG.extension/Bainona.tab/Families.panel/Family Reloader.pushbutton/fr_window.py` — 153 lines
- `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Link Manager.pushbutton/script.py` — 628 lines
- `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Link Manager.pushbutton/lm_window.py` — 266 lines
- `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Place Link All Coords.pushbutton/script.py` — 464 lines
- `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Place Link All Coords.pushbutton/plac_window.py` — 340 lines
- `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Sync Link Coords.pushbutton/script.py` — 485 lines
- `Bainona-EG.extension/Bainona.tab/Links.panel/col1.stack/Sync Link Coords.pushbutton/slc_window.py` — 137 lines
- `Bainona-EG.extension/Bainona.tab/model.panel/RampBuilder.pushbutton/script.py` — 378 lines
- `Bainona-EG.extension/Bainona.tab/model.panel/RampBuilder.pushbutton/floor_window.py` — 319 lines
- `Bainona-EG.extension/Bainona.tab/model.panel/RampBuilder.pushbutton/report_window.py` — 64 lines
- `Bainona-EG.extension/Bainona.tab/model.panel/RampBuilder.pushbutton/ramp_standards.py` — 142 lines
- `Bainona-EG.extension/Bainona.tab/Coordination.panel/Clash Openings.pushbutton/script.py` — 939 lines
- `Bainona-EG.extension/Bainona.tab/Coordination.panel/Clash Openings.pushbutton/co_window.py` — 198 lines
- `Bainona-EG.extension/Bainona.tab/Parameters.panel/Batch SP Import.pushbutton/script.py` — 264 lines
- `Bainona-EG.extension/Bainona.tab/Parameters.panel/Batch SP Import.pushbutton/bsi_window.py` — 660 lines
- `Bainona-EG.extension/Bainona.tab/Parameters.panel/Batch SP Import.pushbutton/bsi_progress.py` — 97 lines

---

## Notes & Anomalies

- **`slc_window.py` no `bsi_progress.py` style path** — `bsi_progress.py` correctly uses 3 `'..'` segments to reach `lib/` from `Parameters.panel/<tool>/`. Confirmed OK.
- **`fr_window.py` uses `Microsoft.Win32.OpenFileDialog`** but `oa_utils.py` already provides `pick_files()` wrapping `System.Windows.Forms.OpenFileDialog`. These are two different dialog APIs doing the same job. The family reloader could reuse `pick_files()`.
- **`plac_window.py` duplicates `_get_linked_doc`** as an instance method (`self.app`) while both script.py files have it as a module-level function (`app`). All three are structurally identical.
- **`Place Wall Types.pushbutton/script.py`** uses `from Autodesk.Revit.DB import *` (wildcard import), which violates the project coding standard stated in `CLAUDE.md`. No duplication, but flagged as an anomaly.
- **`Clash Openings.pushbutton/co_window.py`** sets `result_action = None` inside `UIe_header_btn_close`, whereas most other windows just call `self.Close()`. This is intentional and correct, but inconsistent.
- **`set_param()` helper** in `Clash Openings.pushbutton/script.py` (L248–L279) is a well-designed local helper with a deliberate "value did not stick" re-read check. No other tool currently needs parameter writes in this style, but it is a good candidate for `oa_utils.py` when the next tool that writes instance parameters is built.
- **`_get_unit_label()` duplication** — a near-identical function appears in both `RampBuilder.pushbutton/script.py` (L63–L75) and `RampBuilder.pushbutton/floor_window.py` (L48–L75). Both handle the `SpecTypeId` / `UnitType` version split. They should be merged into one shared function within the `RampBuilder` folder or moved to `oa_utils.py`.
- **`vm_window.py` has two Summary table emissions** (L675–L681 and L735–L741) that differ only in the heading text. These are internal to one file and are low-priority, but they are the same structure as the script-level summaries in Finding 9.
- **Dead TODO comment** — `Family Reloader.pushbutton/script.py` has a "STEP 3" label missing from the file (steps jump from 2 to 4 at L118). The `STEP 3` heading appears to have been deleted. Not a duplication issue, but a structural anomaly.

---

## Update — 2026-05-25 (post Phase B + Phase 2 refactoring)

The following findings from the 2026-05-24 audit have been resolved. Remaining open items follow.

### RESOLVED

| Finding | Resolution |
|---|---|
| **#5** OAStyles.xaml injection (11 files) | `OABaseWindow.__init__()` auto-injects styles. All WPF windows now inherit `OABaseWindow`. Zero manual injections remain. |
| **#6** `UIe_header_drag` (11 files) | Moved to `OABaseWindow`. Removed from all 11 window files. |
| **#7** `UIe_header_btn_close` (9 files) | Moved to `OABaseWindow`. All windows inherit it; overrides only where `result_action = None` is needed. |
| **#8** Minimize/maximize toggle (8 files) | Moved to `OABaseWindow`. Unicode inconsistency eliminated — base class uses a single canonical form. |
| **#11** Error reporting — traceback + TaskDialog (9 occurrences) | `bainona.errors.report_error(step, ex, output, tool_name)` extracted. Most callers updated to use it. |
| **#12** `_confirm()` + `_alert()` helpers (2 files) | Moved to `OABaseWindow` using `self.Title` as the dialog title. |
| **#13** `_get_column()` DataGrid helper (2 files) | Moved to `OABaseWindow`. |
| **set_param() note** | `bainona.params.set_param(elem, name, value)` extracted with IsReadOnly check + readback verify. `co/script.py` updated to import from `bainona.params`. |
| **oa_utils.py** | Converted to a backwards-compat shim. All original functions moved to focused `bainona.*` sub-modules (`links`, `views`, `worksets`, `families`, `files`, `geometry`, `params`). |
| `run_tool` entry point | `bainona.errors.run_tool(main, __title__)` wired into all 9 applicable script.py files. |

### STILL OPEN

| # | Finding | Effort | Notes |
|---|---|---|---|
| 1 | `apply_transform()` — Sync + Place Link (2 files) | Low | Extract to `bainona.links` or a new `bainona.link_coords.py` |
| 2 | `_get_linked_doc()` — 3 occurrences | Low | Extract to `bainona.links` as `get_linked_doc(app, link_type)` |
| 3 | `_find_project_location_by_name()` — 2 files | Low | Extract to `bainona.links` |
| 4 | Failure preprocessor — 2 files | Low | Extract to `bainona.links` as `OALinkCoordFailuresPreprocessor` |
| 9 | Summary markdown table — 7 occurrences | Medium | Consider `bainona.errors.print_summary(output, title, rows)` |
| 10 | Transaction boilerplate — 6+ occurrences | Medium | `safe_transaction()` exists; update remaining callers |
| 14 | `_rebuild_collection()` — 6 occurrences | Low-Medium | `refill_collection(collection, items)` helper in `bainona.views` or new `bainona.wpf_helpers` |
| 15 | `MM_TO_FT` / unit conversion constants — 3 occurrences | Low | Add `UNIT_TO_FT` dict to `bainona.geometry` or new `bainona.units` |
| anomaly | `fr_window.py` uses `Microsoft.Win32.OpenFileDialog` | Low | Replace with `bainona.files.pick_files()` |
| anomaly | Dead STEP 3 comment in `fr_window.py` | Trivial | Delete the orphaned step label |

### Updated counts (2026-05-25)
- **Resolved:** 10 blocks, ~350 lines eliminated across ~40 occurrences
- **Still open:** 10 items, ~110 lines across ~25 occurrences
