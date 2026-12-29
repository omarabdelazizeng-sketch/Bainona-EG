# -*- coding: utf-8 -*-
"""Tick grids use native Shift/Ctrl range selection and Space to toggle the range.

Wire enable_range_tick after ItemsSource is set. Supply the tool's tick getter,
batch setter/refresh, and checkbox eligibility rule; selection survives refresh.
WPF is loaded only when wiring a grid, so the decision logic imports offline.

Pass tick_column to make the tick boxes themselves behave too. Without it a Shift-click
on a box changes only that box, and clicking a box while several rows are highlighted
changes one row and drops the highlight (proved with dev-scripts/wpf_clicks).
"""


def next_tick_state(states):
    """Tick a nonempty range if any state is falsy; otherwise untick it."""
    seen = False
    for state in states:
        seen = True
        if not state:
            return True
    return False if seen else None


def rows_for_click(visible, selected, clicked, anchor, shift):
    """(rows, value_from) for a click on a tick box; rows are in the order on screen.

    Shift: from the last clicked box to this one, all taking the state of that LAST box, so
    "untick one, Shift-click another" unticks the whole range. A highlighted row: every
    highlighted row. Otherwise only the clicked row. value_from is the row whose state is
    copied, or None for "the opposite of the clicked row". Rows are compared by identity.
    """
    def _index(item):
        for i, candidate in enumerate(visible):
            if candidate is item:
                return i
        return None

    here = _index(clicked)
    start = _index(anchor) if anchor is not None else None
    if shift and here is not None and start is not None:
        low, high = min(start, here), max(start, here)
        return list(visible[low:high + 1]), anchor
    if not shift and len(selected) > 1 and any(item is clicked for item in selected):
        return list(selected), None
    return [clicked], None


def enable_range_tick(grid, is_ticked, set_ticked, can_tick=None, after=None, tick_column=None):
    """Enable Extended selection and Space using the tool's own batch update.

    Cell selection units are preserved: distinct SelectedCells items form the
    range, and the original cells (including their columns) are restored too.
    set_ticked(items, value) must keep the row objects, even when rebuilding its
    collection. can_tick mirrors checkbox eligibility, not model editability.

    tick_column: the DataGridColumn holding the tick boxes (FullRow selection grids). Its
    whole cell then acts as the box, Shift-click ticks a range in the order on screen, and
    a click on a highlighted row changes every highlighted row and keeps the highlight.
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
    if tick_column is None:
        return

    from System.Windows.Input import Mouse, MouseButton, MouseButtonEventArgs

    last = {'item': None}

    def _tick_cell(source):
        for node in _ancestors(source):
            if isinstance(node, DataGridCell):
                return node if node.Column is tick_column else None
            if node is grid:
                return None
        return None

    def UIe_tick_mouse_down(sender, e):
        if e.Handled or not grid.IsEnabled:
            return
        try:
            cell = _tick_cell(e.OriginalSource)
            item = cell.DataContext if cell is not None else None
            if not _is_item(item):
                return
            shift = bool(Keyboard.Modifiers & ModifierKeys.Shift)
            selected = [row for row in grid.SelectedItems if _is_item(row)]
            visible = [row for row in grid.Items if _is_item(row)]
            rows, value_from = rows_for_click(visible, selected, item, last['item'], shift)
            rows = [row for row in rows if can_tick is None or can_tick(row)]
            if not rows:
                return                      # a row that cannot be ticked: only select it
            value = bool(is_ticked(value_from)) if value_from is not None else not is_ticked(item)
            # Own the click from here: the box must not also toggle by itself.
            e.Handled = True
            keep = selected
            if shift:
                grid.SelectedItem = item
                keep = [item]
            else:
                # The grid's own row click, sent to the cell so the box stays out of it:
                # a later Shift-click on a name then starts from this row.
                native = MouseButtonEventArgs(Mouse.PrimaryDevice, e.Timestamp, MouseButton.Left)
                native.RoutedEvent = Mouse.MouseDownEvent
                cell.RaiseEvent(native)
                if not (len(selected) > 1 and _contains(selected, item)):
                    keep = [item]
            current = DataGridCellInfo(item, tick_column)
            try:
                set_ticked(rows, value)
                if after is not None:
                    after()
                last['item'] = item
            finally:
                _restore(keep, [], current, True)
        except Exception as ex:
            report_error('Click on a tick box', ex, None, 'Tick grids')

    grid.PreviewMouseLeftButtonDown += UIe_tick_mouse_down
