# Renumber — Tool Architecture & Implementation Plan

**Bainona BIM Automation Extension — Model Panel**  
Author: Omar Abdelaziz  
Target: Revit 2022–2026 (Test Target: Revit 2025) · IronPython 2.7 · WPF XAML  

---

## 1. Executive Summary & Purpose

**Renumber** provides flexible, rule-based renumbering of any Revit model elements in an order controlled by the user. Serving as Bainona's native equivalent to tools like DiRoots ReOrdering, it eliminates manual typing of Marks, Numbers, and Codes while enforcing consistent numbering conventions across projects.

The tool combines geometric spatial ordering (along a user-drawn line or polyline path), interactive pick-order sequencing, and multi-column natural sorting with live conflict checking and a non-destructive WPF preview.

---

## 2. Architecture & Design Rules

### 2.1 WPF Modal Window & The Reopen Loop
Per Bainona architectural standards (`CLAUDE.md`), no Revit writes, transactions, or interactive picks may occur inside a WPF `ShowDialog()` event handler.
1. The user configures scope, categories, target parameter, and number format in `RenumberUI.xaml` (`rn_window.py`).
2. When the user requests an interactive action (`Pick…`, `Draw line…`, `Draw path…`, `Clear`, `Apply`), the window records the intent and closes.
3. `script.py` executes the interactive Revit API calls in the active model view, updates session state, and immediately reopens `RenumberWindow` with preserved selections and refreshed preview data.

### 2.2 Pure Logic Layer (`lib/bainona/renumber_logic.py`)
Decoupled pure Python module tested offline under standard CPython 3:
- **Number Builder**: Composes new values using prefix, start, step, zero-padding, suffix, and token interpolation (`{Level}`, `{Type Mark}`, etc.).
- **Group Restart**: Detects value transitions in a designated grouping column (e.g. Level) and resets the counter to `start`.
- **Geometric Ordering**:
  - `order_along_line(points, a, b, tolerance)`: Calculates vector projection along segment $A \rightarrow B$, filters points outside lateral tolerance, and orders by scalar distance from $A$.
  - `order_along_polyline(points, vertices, tolerance)`: Evaluates distance along piecewise segments of a path.
  - `order_automatic(rows, keys)`: Stable natural sort supporting up to 3 columns with blanks placed last.
  - `keep_pick_order(ids)`: Deduplicates interactive picks while maintaining first-seen order.
- **Conflict Engine**: Flags internal duplicate assignments and collisions with existing elements in the same category not being renumbered.

### 2.3 Safe Revit Execution (`script.py`)
- **Transaction Management**: Single `TransactionGroup` ("Renumber") assimilating sub-transactions batched at 100 elements.
- **Identity & Concurrency**: Elements re-resolved by `UniqueId`. Workshared checkout statuses are verified via `WorksharingUtils.GetCheckoutStatus`.
- **Failure Handling**: Subclass of `DB.IFailuresPreprocessor` captures Revit warnings silently without popping modal dialogs.
- **Verification**: Values are read back immediately after assignment to guarantee document persistence.

---

## 3. UI & Styling (Field Atlas Blue Theme)

- Window derives from `OABaseWindow` (`lib/bainona/wpf.py`) with theme-bound chrome, drag handle, and logo.
- Every color references a theme token (`{DynamicResource BrandNavy}`, `{DynamicResource BgCard}`, etc.).
- Live sample preview updates on keystrokes (`"D-L06-001, D-L06-002, …"`).
- Type parameter selection automatically exposes warning: *"⚠️ Numbers every instance of a type the same"*.
- Preview grid displays status badges (`OK`, `Duplicate`, `Read-only`, `Owned by other user`).
- Primary `Apply` button is disabled whenever any ticked row has an unresolved issue.

---

## 4. Phase 2 Roadmap: Colour Review & Legend

The next iteration of Renumber will introduce visual verification and documentation features:

1. **Colour Review (Temporary View Overrides)**:
   - Apply temporary color shading (via `OverrideGraphicSettings` and `View.SetElementOverrides`) to elements based on numbering sequence or duplicate status.
   - Distinct color gradients (e.g. blue to green) to visualize the flow direction along lines and paths directly in the 2D/3D model view.
   - One-click "Clear Overrides" toggle restoring original view template aesthetics.

2. **Renumbering Legend Generation**:
   - Automatically generate a drafting view legend or summary schedule table detailing renumbered ranges, category counts, prefixes, and applied naming rules.
   - Placement of color-coded swatch legends for coordination drawings and submittals.

3. **Visual Path Preview**:
   - Temporary transient graphics rendering the picked line or polyline directly on the Revit canvas during the pick loop.
