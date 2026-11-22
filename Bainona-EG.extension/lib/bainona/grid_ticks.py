# -*- coding: utf-8 -*-
"""Tick grids use native Shift/Ctrl range selection and Space to toggle the range.

Wire enable_range_tick after ItemsSource is set. Supply the tool's tick getter,
batch setter/refresh, and checkbox eligibility rule; selection survives refresh.
WPF is loaded only when wiring a grid, so the decision logic imports offline.
"""


def next_tick_state(states):
    """Tick a nonempty range if any state is falsy; otherwise untick it."""
    seen = False
    for state in states:
        seen = True
        if not state:
            return True
    return False if seen else None


def enable_range_tick(grid, is_ticked, set_ticked, can_tick=None, after=None):
    """Enable Extended selection and Space using the tool's own batch update.

    Cell selection units are preserved: distinct SelectedCells items form the
    range, and the original cells (including their columns) are restored too.
    set_ticked(items, value) must keep the row objects, even when rebuilding its
    collection. can_tick mirrors checkbox eligibility, not model editability.
    """
    from System import Action, Object
    from System.Windows.Threading import DispatcherPriority
    from System.Windows import (ContentElement, ContentOperations,
                                LogicalTreeHelper)
    from System.Windows.Controls import (ComboBox, DataGridCell,
                                        DataGridCellInfo, DataGridSelectionMode,
                                        DataGridSelectionUnit)
    from System.Windows.Controls.Primitives import TextBoxBase
    from System.Windows.Data import CollectionView
    from System.Windows.Input import Key, Keyboard, ModifierKeys
    from System.Windows.Media import Visual, VisualTreeHelper
    from System.Windows.Media.Media3D import Visual3D
    from bainona.errors import report_error

    grid.SelectionMode = DataGridSelectionMode.Extended
    placeholder = CollectionView.NewItemPlaceholder

    def _is_item(item):
        return item is not None and not Object.ReferenceEquals(item, placeholder)

    def _contains(items, item):
        return any(candidate is item for candidate in items)

    def _ancestors(node):
        while node is not None:
            yield node
            if isinstance(node, (Visual, Visual3D)):
                node = VisualTreeHelper.GetParent(node)
            elif isinstance(node, ContentElement):
                node = ContentOperations.GetParent(node) or getattr(node, 'Parent', None)
            else:
                node = LogicalTreeHelper.GetParent(node)

    def _typing(source):
        for node in _ancestors(source):
            if isinstance(node, (TextBoxBase, ComboBox)):
                return True
            if isinstance(node, DataGridCell) and node.IsEditing:
                return True
        return False

    def _has_cell_editor():
        # Check all realised cells, including an editor that no longer has focus.
        pending = [grid]
        while pending:
            node = pending.pop()
            if isinstance(node, DataGridCell) and node.IsEditing:
                return True
            if isinstance(node, (Visual, Visual3D)):
                for index in range(VisualTreeHelper.GetChildrenCount(node)):
                    pending.append(VisualTreeHelper.GetChild(node, index))
        return False

    def _restore(rows, cells, current, had_focus):
        available = [item for item in grid.Items if _is_item(item)]
        selected = list(grid.SelectedItems)
        if grid.SelectionUnit != DataGridSelectionUnit.Cell:
            for item in rows:
                if _contains(available, item) and not _contains(selected, item):
                    grid.SelectedItems.Add(item)
                    selected.append(item)
        if grid.SelectionUnit != DataGridSelectionUnit.FullRow:
            selected_cells = list(grid.SelectedCells)
            for item, column in cells:
                if not _contains(available, item) or not _contains(grid.Columns, column):
                    continue
                if not any(cell.Item is item and cell.Column is column
                           for cell in selected_cells):
                    cell = DataGridCellInfo(item, column)
                    grid.SelectedCells.Add(cell)
                    selected_cells.append(cell)
        if (current.IsValid and _contains(available, current.Item)
                and _contains(grid.Columns, current.Column)):
            grid.CurrentCell = current
        # A Clear/Add refresh may detach the focused checkbox/cell altogether,
        # and the row containers are regenerated only on the next layout pass,
        # which can drop keyboard focus to nothing AFTER this point (live,
        # Revit 2025: the second Space left focus on no element, so the third
        # never reached the grid). Restore now and again once layout is done.
        if had_focus:
            _refocus()
            grid.Dispatcher.BeginInvoke(DispatcherPriority.ContextIdle, Action(_refocus))

    def _refocus():
        if grid.IsVisible and grid.IsEnabled and not grid.IsKeyboardFocusWithin:
            Keyboard.Focus(grid)

    def UIe_range_tick_key_down(sender, e):
        if e.Handled or e.Key != Key.Space or not grid.IsEnabled:
            return
        if Keyboard.Modifiers & (ModifierKeys.Control | ModifierKeys.Alt):
            return
        try:
            if (_typing(e.OriginalSource) or _typing(Keyboard.FocusedElement)
                    or _has_cell_editor()):
                return
            rows = [item for item in grid.SelectedItems if _is_item(item)]
            cells = [(cell.Item, cell.Column) for cell in grid.SelectedCells
                     if cell.IsValid and _is_item(cell.Item)]
            selected = list(rows)
            if grid.SelectionUnit != DataGridSelectionUnit.FullRow:
                for item, column in cells:
                    if not _contains(selected, item):
                        selected.append(item)
            tickable = [item for item in selected if can_tick is None or can_tick(item)]
            value = next_tick_state(is_ticked(item) for item in tickable)
            if value is None:
                return
            current = grid.CurrentCell
            had_focus = grid.IsKeyboardFocusWithin
            # Own this key once an update starts, including a partially failed
            # update: the focused checkbox must not then toggle a second time.
            e.Handled = True
            try:
                set_ticked(tickable, value)
                if after is not None:
                    after()
            finally:
                _restore(rows, cells, current, had_focus)
        except Exception as ex:
            report_error('Space on selected grid rows', ex, None, 'Tick grids')

    grid.PreviewKeyDown += UIe_range_tick_key_down
