# -*- coding: utf-8 -*-
"""Offline decision and input/selection contract checks; no installed WPF needed."""
import builtins
import importlib.util
import os
import sys
import types
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
sys.path.insert(0, LIB)
from bainona.grid_ticks import enable_range_tick, next_tick_state, rows_for_click, click_value


class TickStateTests(unittest.TestCase):
    def test_mixed(self):
        self.assertIs(next_tick_state([True, False, True]), True)

    def test_all_ticked(self):
        self.assertIs(next_tick_state([True, True]), False)

    def test_none_ticked(self):
        self.assertIs(next_tick_state([False, None, 0, '']), True)

    def test_empty(self):
        self.assertIsNone(next_tick_state([]))
        self.assertIsNone(next_tick_state(iter([])))

    def test_generator(self):
        self.assertIs(next_tick_state(s for s in [True, 0]), True)

    def test_import_without_wpf(self):
        original = builtins.__import__

        def no_wpf(name, *args, **kwargs):
            if name.split('.')[0] in ('System', 'clr', 'wpf', 'pyrevit'):
                raise ImportError('WPF deliberately unavailable: ' + name)
            return original(name, *args, **kwargs)

        spec = importlib.util.spec_from_file_location(
            'grid_ticks_without_wpf', os.path.join(LIB, 'bainona', 'grid_ticks.py'))
        module = importlib.util.module_from_spec(spec)
        with patch('builtins.__import__', side_effect=no_wpf):
            spec.loader.exec_module(module)
            self.assertIs(module.next_tick_state([False]), True)


class RowsForClickTests(unittest.TestCase):
    rows = ['a', 'b', 'c', 'd', 'e']

    def test_plain_click(self):
        self.assertEqual(rows_for_click(self.rows, ['a'], 'c', 'a', False), (['c'], False))

    def test_shift_both_directions(self):
        self.assertEqual(rows_for_click(self.rows, [], 'd', 'b', True), (['b', 'c', 'd'], True))
        self.assertEqual(rows_for_click(self.rows, [], 'b', 'd', True), (['b', 'c', 'd'], True))

    def test_shift_without_a_usable_start(self):
        self.assertEqual(rows_for_click(self.rows, ['a', 'c'], 'c', None, True), (['c'], False))
        self.assertEqual(rows_for_click(self.rows, [], 'c', 'gone', True), (['c'], False))

    def test_highlighted_rows(self):
        self.assertEqual(rows_for_click(self.rows, ['a', 'c'], 'c', 'e', False), (['a', 'c'], False))
        self.assertEqual(rows_for_click(self.rows, ['a', 'c'], 'd', 'e', False), (['d'], False))


class ClickValueTests(unittest.TestCase):
    def test_no_range_flips_the_clicked_row(self):
        self.assertIs(click_value([True, False], True), False)
        self.assertIs(click_value([True, False], False), True)

    def test_range_copies_the_last_box(self):
        self.assertIs(click_value([True, False, False], False, True), True)
        self.assertIs(click_value([False, True, True], True, False), False)
        self.assertIs(click_value([True, False, True], True, True), True)

    def test_range_that_would_change_nothing_does_the_opposite(self):
        self.assertIs(click_value([False, False], False, False), True)   # after Untick all
        self.assertIs(click_value([True, True], True, True), False)


class Visual(object):
    def __init__(self, parent=None):
        self.parent = parent
        self.children = []
        if parent is not None:
            parent.children.append(self)


class ContentElement(object):
    def __init__(self, parent):
        self.Parent = parent


class TextBoxBase(Visual):
    pass


class ComboBox(Visual):
    pass


class DataGridCell(Visual):
    def __init__(self, parent=None, editing=False):
        super(DataGridCell, self).__init__(parent)
        self.IsEditing = editing


class ScrollViewer(Visual):
    def __init__(self, offset):
        super(ScrollViewer, self).__init__()
        self.VerticalOffset = offset

    def ScrollToVerticalOffset(self, offset):
        self.VerticalOffset = offset


class CellInfo(object):
    def __init__(self, item=None, column=None):
        self.Item = item
        self.Column = column
        self.IsValid = item is not None and column is not None


class NetList(list):
    def Add(self, item):
        self.append(item)


class Event(object):
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self


class Grid(Visual):
    def __init__(self, items, unit='FullRow'):
        super(Grid, self).__init__()
        self.Items = NetList(items)
        self.Columns = NetList([object(), object()])
        self.SelectedItems = NetList(items)
        self.SelectedCells = NetList()
        self.SelectionMode = 'Single'
        self.SelectionUnit = unit
        self.CurrentCell = CellInfo(items[0], self.Columns[0]) if items else CellInfo()
        self.IsKeyboardFocusWithin = True
        self.IsEnabled = True
        self.IsVisible = True
        self.can_commit = True
        self.PreviewKeyDown = Event()
        self.deferred = []
        self.Dispatcher = types.SimpleNamespace(
            BeginInvoke=lambda priority, action: self.deferred.append((priority, action)))

    def run_deferred(self):
        pending, self.deferred = self.deferred, []
        for _priority, action in pending:
            action()

    def Focus(self):
        self.IsKeyboardFocusWithin = True

    def SelectAll(self):
        self.SelectedItems = NetList(self.Items)

    def CommitEdit(self, unit, exit_edit):
        return self.can_commit

    def refresh(self):
        self.SelectedItems[:] = []
        self.SelectedCells[:] = []
        self.CurrentCell = CellInfo()
        self.IsKeyboardFocusWithin = False


class Row(object):
    def __init__(self, ticked=False, eligible=True):
        self.ticked = ticked
        self.eligible = eligible


class RangeTickTests(unittest.TestCase):
    def setUp(self):
        self.keyboard = types.SimpleNamespace(
            Modifiers=0, FocusedElement=None,
            Focus=lambda element: setattr(element, 'IsKeyboardFocusWithin', True))
        self.placeholder = object()
        self.errors = []
        parent = lambda node: getattr(node, 'parent', None)
        modules = {
            'System': {'Object': types.SimpleNamespace(ReferenceEquals=lambda a, b: a is b),
                       'Action': lambda fn: fn},
            'System.Windows.Threading': {
                'DispatcherPriority': types.SimpleNamespace(ContextIdle='ContextIdle')},
            'System.Windows': {
                'ContentElement': ContentElement,
                'ContentOperations': types.SimpleNamespace(GetParent=lambda node: node.Parent),
                'LogicalTreeHelper': types.SimpleNamespace(GetParent=parent)},
            'System.Windows.Controls': {
                'ComboBox': ComboBox, 'DataGridCell': DataGridCell,
                'DataGridCellInfo': CellInfo,
                'ScrollViewer': ScrollViewer,
                'DataGridEditingUnit': types.SimpleNamespace(Cell='Cell', Row='Row'),
                'DataGridSelectionMode': types.SimpleNamespace(Extended='Extended'),
                'DataGridSelectionUnit': types.SimpleNamespace(
                    Cell='Cell', FullRow='FullRow', CellOrRowHeader='CellOrRowHeader')},
            'System.Windows.Controls.Primitives': {'TextBoxBase': TextBoxBase},
            'System.Windows.Data': {
                'CollectionView': types.SimpleNamespace(NewItemPlaceholder=self.placeholder)},
            'System.Windows.Input': {
                'Keyboard': self.keyboard, 'Key': types.SimpleNamespace(Space='Space'),
                'ModifierKeys': types.SimpleNamespace(Control=1, Alt=2, Shift=4)},
            'System.Windows.Media': {
                'Visual': Visual, 'VisualTreeHelper': types.SimpleNamespace(
                    GetParent=parent, GetChildrenCount=lambda node: len(node.children),
                    GetChild=lambda node, index: node.children[index])},
            'System.Windows.Media.Media3D': {'Visual3D': Visual},
            'bainona.errors': {'report_error': lambda *args: self.errors.append(args)},
        }
        fake = {}
        for name, values in modules.items():
            fake[name] = types.ModuleType(name)
            fake[name].__dict__.update(values)
        self.patcher = patch.dict(sys.modules, fake)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.calls = []
        self.after_calls = []

    def wire(self, grid, refresh=True, setter=None):
        def update(items, value):
            self.calls.append((list(items), value))
            for row in items:
                row.ticked = value
            if refresh:
                grid.refresh()
        enable_range_tick(grid, lambda row: row.ticked, setter or update,
                          can_tick=lambda row: row.eligible,
                          after=lambda: self.after_calls.append(True))

    def press(self, grid, source=None, key='Space', handled=False):
        event = types.SimpleNamespace(Key=key, OriginalSource=source or grid,
                                      Handled=handled)
        for handler in grid.PreviewKeyDown.handlers:
            handler(grid, event)
        return event

    def test_batch_refresh_counts_and_repeat_preserve_selection(self):
        rows = [Row(True), Row(False), Row(False, eligible=False)]
        grid = Grid(rows)
        current = grid.CurrentCell
        self.wire(grid)
        self.assertEqual(grid.SelectionMode, 'Extended')
        self.assertTrue(self.press(grid).Handled)
        self.assertEqual(self.calls, [(rows[:2], True)])
        self.assertEqual(grid.SelectedItems, rows)
        self.assertIs(grid.CurrentCell, current)
        self.assertTrue(grid.IsKeyboardFocusWithin)
        self.assertTrue(self.press(grid).Handled)
        self.assertEqual(self.calls[-1], (rows[:2], False))
        self.assertEqual(self.after_calls, [True, True])
        self.assertFalse(rows[2].ticked)

    def test_focus_restored_after_layout_drops_it(self):
        # Live Revit 2025: the row rebuild finished on the next layout pass and
        # left keyboard focus on no element, so the next Space was lost.
        rows = [Row(False), Row(False)]
        grid = Grid(rows)
        self.wire(grid)
        self.assertTrue(self.press(grid).Handled)
        self.assertEqual([p for p, _a in grid.deferred], ['ContextIdle'])
        grid.IsKeyboardFocusWithin = False   # layout pass detaches the focused cell
        grid.run_deferred()
        self.assertTrue(grid.IsKeyboardFocusWithin)
        self.assertTrue(self.press(grid).Handled)
        self.assertEqual([r.ticked for r in rows], [False, False])

    def test_no_refocus_when_grid_did_not_have_focus(self):
        rows = [Row(False)]
        grid = Grid(rows)
        grid.IsKeyboardFocusWithin = False
        self.wire(grid, refresh=False)
        self.press(grid)
        self.assertEqual(grid.deferred, [])
        self.assertFalse(grid.IsKeyboardFocusWithin)

    def test_cells_deduplicated_and_exact_columns_restored(self):
        for unit in ('Cell', 'CellOrRowHeader'):
            with self.subTest(unit=unit):
                rows = [Row(), Row(True)]
                grid = Grid(rows, unit)
                grid.SelectedItems[:] = []
                grid.SelectedCells[:] = [CellInfo(rows[0], grid.Columns[0]),
                                         CellInfo(rows[0], grid.Columns[1]),
                                         CellInfo(rows[1], grid.Columns[1])]
                self.wire(grid)
                self.assertTrue(self.press(grid).Handled)
                self.assertEqual(self.calls[-1], (rows, True))
                self.assertEqual(grid.SelectionUnit, unit)
                self.assertEqual([(c.Item, c.Column) for c in grid.SelectedCells],
                                 [(rows[0], grid.Columns[0]), (rows[0], grid.Columns[1]),
                                  (rows[1], grid.Columns[1])])
                self.assertTrue(self.press(grid).Handled)
                self.assertEqual(self.calls[-1], (rows, False))

    def test_placeholders_and_untickable_only_are_not_handled(self):
        for rows in ([], [self.placeholder], [Row(False, eligible=False)]):
            grid = Grid(rows)
            self.wire(grid)
            self.assertFalse(self.press(grid).Handled)
        self.assertFalse(self.calls)

    def test_mixed_placeholder_is_skipped(self):
        row = Row()
        grid = Grid([row, self.placeholder])
        self.wire(grid)
        self.assertTrue(self.press(grid).Handled)
        self.assertEqual(self.calls, [([row], True)])

    def test_typing_and_active_edit_are_left_alone(self):
        grid = Grid([Row()])
        self.wire(grid)
        textbox = TextBoxBase(grid)
        combo = ComboBox(grid)
        for source in (textbox, combo, Visual(combo), ContentElement(textbox),
                       DataGridCell(grid, editing=True)):
            self.assertFalse(self.press(grid, source).Handled)
        self.assertFalse(self.calls)

    def test_editor_elsewhere_in_grid_and_keyboard_focus_are_guarded(self):
        grid = Grid([Row()])
        self.wire(grid)
        editor = DataGridCell(grid, editing=True)
        self.assertFalse(self.press(grid).Handled)
        editor.IsEditing = False
        self.keyboard.FocusedElement = TextBoxBase()
        self.assertFalse(self.press(grid).Handled)
        self.assertFalse(self.calls)

    def test_modifiers_handled_keys_and_disabled_grid(self):
        grid = Grid([Row()])
        self.wire(grid)
        for modifiers in (1, 2, 3, 5, 6):
            self.keyboard.Modifiers = modifiers
            self.assertFalse(self.press(grid).Handled)
        self.keyboard.Modifiers = 0
        self.assertTrue(self.press(grid, handled=True).Handled)
        self.assertFalse(self.press(grid, key='Enter').Handled)
        grid.IsEnabled = False
        self.assertFalse(self.press(grid).Handled)
        self.assertFalse(self.calls)
        grid.IsEnabled = True
        self.keyboard.Modifiers = 4
        self.assertTrue(self.press(grid).Handled)

    def test_refill_keeps_the_scroll_place(self):
        grid = Grid([Row()])
        viewer = ScrollViewer(25)
        grid.children.append(viewer)

        def refill(items, value):
            viewer.VerticalOffset = 0       # what Clear + Add can do
            for row in items:
                row.ticked = value
        self.wire(grid, setter=refill)
        self.press(grid)
        self.assertEqual(viewer.VerticalOffset, 25)

    def test_edit_that_cannot_be_committed_is_left_alone(self):
        grid = Grid([Row()])
        grid.can_commit = False
        self.wire(grid)
        self.assertFalse(self.press(grid).Handled)
        self.assertFalse(self.calls)

    def test_failure_logged_and_selection_restored(self):
        rows = [Row()]
        grid = Grid(rows)

        def fail(items, value):
            grid.refresh()
            raise ValueError('refresh failed')

        self.wire(grid, setter=fail)
        self.assertTrue(self.press(grid).Handled)
        self.assertEqual(grid.SelectedItems, rows)
        self.assertEqual(len(self.errors), 1)
        self.assertIsInstance(self.errors[0][1], ValueError)
        self.assertFalse(self.after_calls)


if __name__ == '__main__':
    unittest.main()
