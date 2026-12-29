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
    """(rows, from_anchor) for a click on a tick box; rows are in the order on screen.

    Shift: from the last clicked box to this one. A highlighted row: every highlighted row.
    Otherwise only the clicked row. Rows are compared by identity.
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
        return list(visible[low:high + 1]), True
    if not shift and len(selected) > 1 and any(item is clicked for item in selected):
        return list(selected), False
    return [clicked], False


def click_value(states, clicked_state, anchor_state=None):
    """The state a click gives its rows. Without a range: the opposite of the clicked row.

    A Shift range copies the last clicked box, so "untick one, Shift-click another" unticks
    the range. When that would change nothing (after Untick all, say), it does the opposite:
    a click always does something.
    """
    if anchor_state is None:
        return not clicked_state
    value = bool(anchor_state)
    return value if any(bool(state) != value for state in states) else not value


def enable_range_tick(grid, is_ticked, set_ticked, can_tick=None, after=None,
                      tick_column=None, key=None, skip_in_range=None):
    """Enable Extended selection and Space using the tool's own batch update.

    Cell selection units are preserved: distinct SelectedCells items form the
    range, and the original cells (including their columns) are restored too.
    set_ticked(items, value) must keep the row objects, even when rebuilding its
    collection. can_tick mirrors checkbox eligibility, not model editability.

    tick_column: the column holding the tick boxes, as an index in grid.Columns or a
    DataGridColumn; a tuple when several columns hold ticks (is_ticked / set_ticked then
    read grid.CurrentCell.Column). The whole cell acts as the box, Shift-click ticks a range
    in the order on screen, and a click on a highlighted row changes every highlighted row
    and keeps the highlight. The tool's own Click handler does not run for these clicks:
    set_ticked or after must do what it did.

    key: item -> stable value, for grids whose row objects are replaced on a refresh.
    skip_in_range: item -> True for a row that only its own box, or Space on it alone, may change.
    """
    from System import Action, Object
    from System.Windows.Threading import DispatcherPriority
    from System.Windows import (ContentElement, ContentOperations,
                                LogicalTreeHelper)
    from System.Windows.Controls import (ComboBox, DataGridCell,
                                        DataGridCellInfo, DataGridEditingUnit,
                                        DataGridSelectionMode,
                                        DataGridSelectionUnit, ScrollViewer)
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

    def _ids(items):
        # Identity as a set: a long grid with many highlighted rows stays quick.
        return set(id(item) for item in items)

    def _finish_edit():
        # Items.Refresh() throws while a row is still being edited.
        return bool(grid.CommitEdit(DataGridEditingUnit.Cell, True)
                    and grid.CommitEdit(DataGridEditingUnit.Row, True))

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

    def _scroll_place():
        """A refill (Clear + Add) can send the list back to the top: keep the user's place."""
        pending = [grid]
        while pending:
            node = pending.pop(0)
            if isinstance(node, ScrollViewer):
                place = node.VerticalOffset
                return lambda: node.ScrollToVerticalOffset(place)
            for index in range(VisualTreeHelper.GetChildrenCount(node)):
                pending.append(VisualTreeHelper.GetChild(node, index))
        return lambda: None

    def _restore(rows, cells, current, had_focus):
        available = [item for item in grid.Items if _is_item(item)]
        available_ids = _ids(available)
        columns = _ids(grid.Columns)
        if grid.SelectionUnit != DataGridSelectionUnit.Cell:
            if (len(rows) == len(available) and grid.SelectionUnit == DataGridSelectionUnit.FullRow
                    and all(id(item) in available_ids for item in rows)):
                grid.SelectAll()        # one by one, 3,000 rows take seconds
            selected = _ids(grid.SelectedItems)
            for item in rows:
                if id(item) in available_ids and id(item) not in selected:
                    grid.SelectedItems.Add(item)
                    selected.add(id(item))
        if grid.SelectionUnit != DataGridSelectionUnit.FullRow:
            selected = set((id(cell.Item), id(cell.Column)) for cell in grid.SelectedCells)
            for item, column in cells:
                pair = (id(item), id(column))
                if id(item) not in available_ids or id(column) not in columns or pair in selected:
                    continue
                grid.SelectedCells.Add(DataGridCellInfo(item, column))
                selected.add(pair)
        if (current.IsValid and id(current.Item) in available_ids
                and id(current.Column) in columns):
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

    def _selection():
        """(items, whole rows, cells): distinct highlighted items, and how to restore them."""
        rows = [item for item in grid.SelectedItems if _is_item(item)]
        if grid.SelectionUnit == DataGridSelectionUnit.FullRow:
            return list(rows), rows, []
        cells = [(cell.Item, cell.Column) for cell in grid.SelectedCells
                 if cell.IsValid and _is_item(cell.Item)]
        items, seen = list(rows), _ids(rows)
        for item, column in cells:
            if id(item) not in seen:
                seen.add(id(item))
                items.append(item)
        return items, rows, cells

    def UIe_range_tick_key_down(sender, e):
        if e.Handled or e.Key != Key.Space or not grid.IsEnabled:
            return
        if Keyboard.Modifiers & (ModifierKeys.Control | ModifierKeys.Alt):
            return
        try:
            if (_typing(e.OriginalSource) or _typing(Keyboard.FocusedElement)
                    or _has_cell_editor()):
                return
            selected, rows, cells = _selection()
            tickable = [item for item in selected if (can_tick is None or can_tick(item))
                        and (len(selected) == 1 or skip_in_range is None or not skip_in_range(item))]
            value = next_tick_state(is_ticked(item) for item in tickable)
            if value is None:
                # Every highlighted row is skipped: the focused box must not toggle on its own.
                e.Handled = len(selected) > 1
                return
            if not _finish_edit():
                return
            current = grid.CurrentCell
            had_focus = grid.IsKeyboardFocusWithin
            # Own this key once an update starts, including a partially failed
            # update: the focused checkbox must not then toggle a second time.
            e.Handled = True
            keep_place = _scroll_place()
            try:
                set_ticked(tickable, value)
                if after is not None:
                    after()
            finally:
                _restore(rows, cells, current, had_focus)
                keep_place()
        except Exception as ex:
            report_error('Space on selected grid rows', ex, None, 'Tick grids')

    grid.PreviewKeyDown += UIe_range_tick_key_down
    if tick_column is None:
        return

    from System.Windows.Input import Mouse, MouseButton, MouseButtonEventArgs

    wanted = tick_column if isinstance(tick_column, (tuple, list)) else (tick_column,)
    last = {}           # column id -> the item (or its key) whose box was clicked last

    def _is_tick_column(column):
        # Read now: some tools rebuild their columns after this wiring.
        for entry in wanted:
            if isinstance(entry, int):
                if entry < grid.Columns.Count and grid.Columns[entry] is column:
                    return True
            elif entry is column:
                return True
        return False

    def _tick_cell(source):
        for node in _ancestors(source):
            if isinstance(node, DataGridCell):
                return node if _is_tick_column(node.Column) else None
            if node is grid:
                return None
        return None

    def _anchor(column, visible):
        old = last.get(id(column))
        if old is None or key is None:
            return old
        for item in visible:
            if key(item) == old:
                return item
        return None

    def _select_like_the_grid(cell, e):
        """The grid's own row click, sent to the cell so the box stays out of it: a later
        Shift-click on another cell then starts from this row."""
        native = MouseButtonEventArgs(Mouse.PrimaryDevice, e.Timestamp, MouseButton.Left)
        native.RoutedEvent = Mouse.MouseDownEvent
        native.Handled = True       # select and focus only: a second click must not start an edit
        cell.RaiseEvent(native)
        if grid.IsMouseCaptured:
            grid.ReleaseMouseCapture()      # a tick is not the start of a drag selection

    def UIe_tick_mouse_down(sender, e):
        if e.Handled or not grid.IsEnabled:
            return
        try:
            cell = _tick_cell(e.OriginalSource)
            item = cell.DataContext if cell is not None else None
            if not _is_item(item) or (can_tick is not None and not can_tick(item)):
                return
            column = cell.Column
            if not _finish_edit():
                return
            shift = bool(Keyboard.Modifiers & ModifierKeys.Shift)
            selected, keep_rows, keep_cells = _selection()
            visible = [row for row in grid.Items if _is_item(row)]
            anchor = _anchor(column, visible)
            rows, from_anchor = rows_for_click(visible, selected, item, anchor, shift)
            rows = [row for row in rows if row is item or (
                (can_tick is None or can_tick(row))
                and (skip_in_range is None or not skip_in_range(row)))]
            current = DataGridCellInfo(item, column)
            grid.CurrentCell = current      # is_ticked may ask which column is meant
            value = click_value([is_ticked(row) for row in rows], is_ticked(item),
                                is_ticked(anchor) if from_anchor else None)
            # Own the click from here: the box must not also toggle by itself.
            e.Handled = True
            inside = not shift and len(selected) > 1 and _contains(selected, item)
            if not shift:
                _select_like_the_grid(cell, e)
            elif grid.SelectionUnit == DataGridSelectionUnit.FullRow:
                grid.SelectedItem = item
            else:
                grid.UnselectAllCells()
                grid.SelectedCells.Add(current)
            if not inside:
                _items, keep_rows, keep_cells = _selection()
            keep_place = _scroll_place()
            try:
                set_ticked(rows, value)
                if after is not None:
                    after()
                last[id(column)] = item if key is None else key(item)
            finally:
                _restore(keep_rows, keep_cells, current, True)
                keep_place()
        except Exception as ex:
            report_error('Click on a tick box', ex, None, 'Tick grids')

    grid.PreviewMouseLeftButtonDown += UIe_tick_mouse_down
