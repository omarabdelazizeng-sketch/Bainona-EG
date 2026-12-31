# -*- coding: utf-8 -*-
"""Sheet Studio -- Revisions page.

A UserControl inside the Sheet Studio window. It never touches the Revit API. The table shows the
window's own SheetRow objects (same ticks, filters, search and sort), one column per revision,
keyed by revision id. A click STAGES the sheet's additional revisions on the window ('revisions'
field), so Discard, Preview and Apply are the Sheets page's own. Clouds come from the handler
read 'revision_clouds', asked once per snapshot while the page is shown.
"""
import json
import os

from pyrevit import script  # noqa: F401 -- must precede wpf
import wpf
import clr
clr.AddReference('PresentationFramework')
# ListSortDirection lives in System.ComponentModel.TypeConverter on .NET 8
# (Revit 2025+) and in System.dll on .NET Framework (Revit 2024).
for _asm in ('System.ComponentModel.TypeConverter', 'System'):
    try:
        clr.AddReference(_asm)
    except Exception:  # noqa: BLE001 -- absent on the other runtime, by design
        pass
from ssn_window import _ui_guard, CellView, SheetRow, WAIT_FOR_EDITS, XMLNS  # Loads the window's assemblies first.
from System import Action, Object
from System.Collections.ObjectModel import ObservableCollection
from System.ComponentModel import ListSortDirection
from System.Windows import (Visibility, HorizontalAlignment, RoutedEventHandler, TextTrimming,
                            FrameworkContentElement, LogicalTreeHelper)
from System.Windows.Controls import (CheckBox, DataGridCell, DataGridCellInfo, DataGridLength, DataGridTemplateColumn,
                                     ScrollViewer, TextBlock, UserControl)
from System.Windows.Controls.Primitives import PlacementMode, ToggleButton
from System.Windows.Input import Key, Keyboard, ModifierKeys
from System.Windows.Markup import XamlReader
from System.Windows.Media import Visual, VisualTreeHelper

from bainona.grid_ticks import enable_range_tick
from bainona.sheet_studio_logic import counted, visible_text
import ssn_revisions_plan as P

HERE = os.path.dirname(__file__)
# {0} is the cell key 'r<revision id>'.
REV_CELL = (u'<DataTemplate ' + XMLNS + u'><Border Style="{{DynamicResource SSN_Cell}}" Tag="{{Binding RevCells[{0}].State}}" '
            u'ToolTip="{{Binding RevCells[{0}].Tip}}"><TextBlock Text="{{Binding RevCells[{0}].Text}}" FontSize="13" '
            u'HorizontalAlignment="Center" VerticalAlignment="Center"/></Border></DataTemplate>')
NOT_READ = u'…'
SORTABLE = ('Number', 'Name', 'CurrentRevision')
TIPS = {'new': u'Add a revision to the model; it can go on the ticked sheets',
        'remove': u'Delete revision clouds and their tags, by revision and sheet',
        'put': u'Stage a revision on every ticked sheet', 'take': u'Stage taking a revision off every ticked sheet'}

try:
    text_type = unicode
except NameError:
    text_type = str


def _shown(flag):
    return Visibility.Visible if flag else Visibility.Collapsed


class RevisionItem(object):
    """One line of the list of the model's revisions."""

    def __init__(self, data, clouds_text):
        self.Id = data['id']
        self.Seq = text_type(data['sequence'])
        self.Number = data['number']
        self.Date, self.Description = data['date'], data['description']
        self.IssuedTo, self.IssuedBy = data['issued_to'], data['issued_by']
        self.Issued = u'Yes' if data['issued'] else u''
        self.Sheets = text_type(data['sheets'])
        self.Clouds = clouds_text if data['clouds'] is None else text_type(data['clouds'])


class RevisionsPage(UserControl):
    def __init__(self, window):
        self.window = window
        self.handler = window.handler
        self._generation = 0  # Snapshots seen; cloud data of an older one is never shown.
        self._clouds, self._clouds_failed, self._exact = None, False, {}
        self._asked = None  # The generation clouds were asked for: never ask twice.
        self._remove_waiting = False
        self._new_wait = None  # {'known': revision ids before New revision, 'ticked': sheet ids}
        self._columns, self._column_rids, self._columns_key = [], {}, None
        self._templates = {}
        self._shown_revisions = []
        self._painted = {}  # sheet id -> what its cells were painted from
        self._shown_key = None
        self._filling = False  # Re-selecting after a refill must not scroll the table.
        wpf.LoadComponent(self, os.path.join(HERE, 'RevisionsPageUI.xaml'))

        grid = self.UI_table
        self._header_tick = CheckBox()
        self._header_tick.ToolTip = 'Tick / untick all shown sheets'
        self._header_tick.HorizontalAlignment = HorizontalAlignment.Center
        self._header_tick.Click += self.UIe_tick_all
        grid.Columns[0].Header = self._header_tick
        self._collection = ObservableCollection[SheetRow]()
        grid.ItemsSource = self._collection
        self._tick_delegate = RoutedEventHandler(self.UIe_row_tick)
        grid.AddHandler(ToggleButton.ClickEvent, self._tick_delegate)
        grid.PreviewMouseLeftButtonDown += self.UIe_table_mouse
        grid.PreviewKeyDown += self.UIe_table_key
        enable_range_tick(self.UI_table, is_ticked=lambda row: row.IsSelected, set_ticked=self._set_ticks,
                          after=window._update_status, tick_column=grid.Columns[0])
        self._list = ObservableCollection[RevisionItem]()
        self.UI_revisions.ItemsSource = self._list
        self._build_columns()
        self._fill_list()

    # ================================================================ called by the window
    def _is_open(self):
        return self.window.page() == 'revisions'

    def _set_message(self, text):
        self.window._set_message(text)  # _ui_guard reports errors here.

    def on_shown(self):
        self.UI_table.Items.Refresh()  # Ticks may have changed on another page.
        self._rebuild_rows()
        self._show_sort()
        self._ask_clouds()
        self.update_controls()

    def on_snapshot(self):
        """New sheets and revisions: cloud data read before it is dropped, and read again."""
        self._generation += 1
        self._clouds, self._clouds_failed, self._exact = None, False, {}
        self._painted = {}
        self._build_columns()
        self._fill_list()
        self._rebuild_rows(force=True)
        self._check_new()
        if self._is_open():
            self._ask_clouds()

    def on_clouds(self, data):
        purpose, unused, generation = (data.get('token') or u'').partition(u':')
        if generation != text_type(self._generation):
            if purpose == 'remove' and self._remove_waiting:
                self._ask_clouds('remove')  # Read before the latest snapshot: read again for the dialog.
            return
        self._clouds, self._clouds_failed = list(data.get('clouds') or ()), False
        self._exact = P.exact_clouds(self._clouds)
        self._fill_list()
        self._repaint()
        problems = data.get('problems') or ()
        if problems:
            more = u' (and {0} more)'.format(len(problems) - 1) if len(problems) > 1 else u''
            self.window._set_message(u'Revision clouds: {0}{1}'.format(problems[0], more))
        if purpose == 'remove' and self._remove_waiting:
            self._remove_waiting = False
            clouds = self._clouds
            # Revit is still waiting for this call to return: open the dialog afterwards.
            self.Dispatcher.BeginInvoke(Action(lambda: self._open_remove(clouds)))

    def on_error(self):
        if self._clouds is None and self._asked == self._generation:
            self._clouds_failed = True  # The page stays usable; the Clouds column says '?'.
        self._remove_waiting = False
        self._new_wait = None
        self._fill_list()

    def on_staged(self):
        self._repaint()

    def on_sheets_changed(self):
        self._rebuild_rows()
        self._show_header_tick()  # Of the rows shown now.

    def update_controls(self):
        window = self.window
        self.UI_changed_banner.Visibility = window.UI_changed_banner.Visibility
        self.UI_btn_refresh.IsEnabled = window.UI_btn_refresh.IsEnabled
        loaded, staged = window._loaded_once, bool(window._staged)
        idle = window._idle() and loaded and not window._sent
        ticked = len(window._ticked_sheets())
        choices = bool(P.menu_revisions(window._revisions))
        for button, label, key in ((self.UI_btn_put_on, u'Put on ticked', 'put'),
                                   (self.UI_btn_take_off, u'Take off ticked', 'take')):
            button.Content = u'{0} ({1}) ▾'.format(label, ticked) if ticked else u'{0} ▾'.format(label)
            button.IsEnabled = loaded and not window._sent and ticked > 0 and choices
            button.ToolTip = (TIPS[key] if choices else u'Every revision is issued') if ticked else u'Tick sheets first'
        for button, key in ((self.UI_btn_new_revision, 'new'), (self.UI_btn_remove_clouds, 'remove')):
            button.IsEnabled = idle and not staged
            button.ToolTip = WAIT_FOR_EDITS if staged else TIPS[key]
        self._show_header_tick()

    def _show_header_tick(self):
        rows = list(self._collection)
        count = len([row for row in rows if row.IsSelected])
        self._header_tick.IsChecked = False if not count else True if count == len(rows) else None

    def dispose(self):
        grid = self.UI_table
        grid.RemoveHandler(ToggleButton.ClickEvent, self._tick_delegate)
        grid.PreviewMouseLeftButtonDown -= self.UIe_table_mouse
        grid.PreviewKeyDown -= self.UIe_table_key
        self._header_tick.Click -= self.UIe_tick_all
        grid.ItemsSource = None
        self.UI_revisions.ItemsSource = None

    # ================================================================ clouds
    def _ask_clouds(self, purpose='page'):
        """Once per snapshot for the page; every time for the Remove clouds dialog (it needs fresh data)."""
        if purpose == 'page' and (self._asked == self._generation or not self.window._loaded_once):
            return
        self._asked = self._generation
        self.window.submit_read('revision_clouds', u'{0}:{1}'.format(purpose, self._generation))

    def _cloud_ids(self, row):
        """Revisions on this sheet because of a cloud: the snapshot's guess plus what the clouds say exactly."""
        return set(row.data.get('cloud_revisions') or ()) | self._exact.get(row.Id, set())

    # ================================================================ revisions list and columns
    def _fill_list(self):
        window = self.window
        selected = getattr(self.UI_revisions.SelectedItem, 'Id', None)
        text = u'?' if self._clouds_failed else NOT_READ
        data = P.revision_rows(window._revisions, [row.data for row in window._sheet_rows()], self._clouds)
        self._filling = True
        try:
            self._list.Clear()
            for item in data:
                self._list.Add(RevisionItem(item, text))
            again = next((item for item in self._list if item.Id == selected), None)
            if again is not None:
                self.UI_revisions.SelectedItem = again
        finally:
            self._filling = False
        self.UI_no_revisions.Visibility = _shown(window._loaded_once and not window._revisions)

    def _build_columns(self):
        """One narrow column per revision, keyed by its id; rebuilt only when the revisions change."""
        show_issued = bool(self.UI_show_issued.IsChecked)
        revisions = [rev for rev in self.window._revisions if show_issued or not rev.get('issued')]
        key = tuple((rev['id'], P.revision_number(rev), P.column_tip(rev)) for rev in revisions)
        if key == self._columns_key:
            return
        self._columns_key, self._shown_revisions, self._painted = key, revisions, {}
        grid = self.UI_table
        for col in self._columns:
            grid.Columns.Remove(col)
        self._columns, self._column_rids = [], {}
        for rev in revisions:
            slot = u'r{0}'.format(rev['id'])
            if slot not in self._templates:
                self._templates[slot] = XamlReader.Parse(REV_CELL.format(slot))
            header = TextBlock()
            header.Text = P.revision_number(rev)
            header.ToolTip = P.column_tip(rev)
            header.TextTrimming = TextTrimming.CharacterEllipsis
            col = DataGridTemplateColumn()
            col.Header = header
            col.SortMemberPath = u'rev:{0}'.format(rev['id'])
            col.CanUserSort = False
            col.CanUserReorder = False
            col.IsReadOnly = True
            col.Width = DataGridLength(54)
            col.MinWidth = 36
            col.CellTemplate = self._templates[slot]
            grid.Columns.Add(col)
            self._columns.append(col)
            self._column_rids[col.SortMemberPath] = rev['id']

    # ================================================================ rows and painting
    def _rebuild_rows(self, force=False):
        rows = [row for row in self.window._visible if not row.IsPlaceholder]
        key = tuple(id(row) for row in rows)
        if force or key != self._shown_key:
            self._shown_key = key
            self._collection.Clear()
            for row in rows:
                self._collection.Add(row)
        self._repaint()
        self._show_state()

    def _signature(self, row):
        window = self.window
        field = (row.Id, 'revisions')
        return (id(row.data), window._staged.get(field), window._failed.get(field),
                tuple(sorted(self._exact.get(row.Id, ()))), self._columns_key)

    def _repaint(self):
        """Repaint only the rows whose data, staging or clouds changed since they were painted."""
        changed = False
        for row in self._collection:
            signature = self._signature(row)
            if self._painted.get(row.Id) != signature:
                self._paint_row(row)
                self._painted[row.Id] = signature
                changed = True
        if changed:
            self.UI_table.Items.Refresh()

    def _paint_row(self, row):
        window = self.window
        field = (row.Id, 'revisions')
        original = set(row.data.get('additional_revisions') or ())
        now = set(window._value(row, 'revisions'))
        cloud = self._cloud_ids(row)
        failed = window._failed.get(field, u'')
        cells = row.RevCells
        cells.Clear()
        for rev in self._shown_revisions:
            rid = rev['id']
            staged = (rid in now) != (rid in original)
            text, state, tip = P.cell(rid in now, rid in cloud, bool(rev.get('issued')), staged, failed if staged else u'')
            cells[u'r{0}'.format(rid)] = CellView(text, state, tip)
        row.RevCurrent, row.RevCurrentState = row.CurrentRevision, u''
        row.RevCurrentTip = u'Read from Revit: the latest revision on this sheet'
        if field in window._staged:
            by_id = window._rev_by_id
            before, after = P.staged_sets(row.data.get('all_revisions') or (), original, now, cloud)
            old, new = P.highest(before, by_id), P.highest(after, by_id)
            if (old or {}).get('id') != (new or {}).get('id'):
                row.RevCurrent = P.current_label(after, by_id) or u'—'
                row.RevCurrentState = u'staged'
                row.RevCurrentTip = u'Staged. Now in Revit: {0}'.format(row.CurrentRevision or u'—')

    def _show_state(self):
        window = self.window
        loaded, total, shown = window._loaded_once, len(window._sheet_rows()), self._collection.Count
        self.UI_loading.Visibility = _shown(not loaded)
        self.UI_empty_none.Visibility = _shown(loaded and not total)
        self.UI_empty_nomatch.Visibility = _shown(loaded and total and not shown)
        self.UI_empty_columns.Visibility = _shown(loaded and shown and window._revisions and not self._shown_revisions)

    def _show_sort(self):
        """The window's sort order, marked on both tables."""
        window = self.window
        direction = ListSortDirection.Descending if window._descending else ListSortDirection.Ascending
        for grid in (self.UI_table, window.UI_sheets_grid):
            for col in grid.Columns:
                col.SortDirection = direction if col.SortMemberPath == window._sort_key else None

    # ================================================================ staging
    def _facts(self, row, rid):
        """(additional, on a cloud) for one cell, with what is staged."""
        return rid in set(self.window._value(row, 'revisions')), rid in self._cloud_ids(row)

    def _toggle(self, row, rid, targets):
        """Every target row gets the opposite of the clicked cell. Locked cells say why and change nothing."""
        window = self.window
        if window._sent:
            window._set_message(u'Wait until Apply has finished')
            return
        rev = window._rev_by_id.get(rid)
        if rev is None:
            return
        issued = bool(rev.get('issued'))
        on_additional, on_cloud = self._facts(row, rid)
        reason = P.locked_reason(on_cloud, issued)
        if reason:
            window._set_message(u'{0} on {1}: {2}'.format(P.revision_number(rev), visible_text(row.data.get('number', u'')),
                                                          reason))
            return
        cells = []
        for target in targets:
            additional, cloud = self._facts(target, rid)
            cells.append((target, additional or cloud, P.locked_reason(cloud, issued)))
        plan = P.toggle_plan(on_additional, cells)
        add, remove = ([rid], []) if plan['value'] else ([], [rid])
        pairs = [(target, window._revisions_after(target, add, remove)) for target in plan['change']]
        note = (u' · {0} unchanged: {1}'.format(counted(len(plan['locked']), 'sheet'), plan['locked'][0][1])
                if plan['locked'] else u'')
        window._stage_pairs('revisions', pairs, note)

    def _stage_ticked(self, rid, put):
        window = self.window
        if window._sent:
            window._set_message(u'Wait until Apply has finished')
            return
        pairs, kept = [], 0
        for row in window._ticked_in_order():
            if row.IsPlaceholder:
                continue
            if rid in self._cloud_ids(row):
                kept += 0 if put else 1  # Already on through a cloud; a cloud cannot be taken off here.
                continue
            pairs.append((row, window._revisions_after(row, [rid], []) if put else window._revisions_after(row, [], [rid])))
        note = u' · {0} kept: shown by a revision cloud'.format(counted(kept, 'sheet')) if kept else u''
        window._stage_pairs('revisions', pairs, note)

    def _targets(self, row):
        """The selected rows when the clicked row is one of them, else that row alone (and it gets selected)."""
        grid = self.UI_table
        selected = [item for item in grid.SelectedItems if isinstance(item, SheetRow)]
        if any(item is row for item in selected):
            return selected
        grid.SelectedItem = row
        return [row]

    def _keep_place(self, rows, row, column):
        """After a repaint: the same rows selected and the same current cell, for the next click or Enter."""
        grid = self.UI_table
        for item in rows:
            if not any(other is item for other in grid.SelectedItems) and self._collection.Contains(item):
                grid.SelectedItems.Add(item)
        if self._collection.Contains(row) and any(col is column for col in grid.Columns):
            grid.CurrentCell = DataGridCellInfo(row, column)

    def _cell_at(self, node):
        while node is not None and not Object.ReferenceEquals(node, self.UI_table):
            if isinstance(node, DataGridCell):
                return node
            if isinstance(node, Visual):
                node = VisualTreeHelper.GetParent(node)
            elif isinstance(node, FrameworkContentElement):
                node = node.Parent
            else:
                node = LogicalTreeHelper.GetParent(node)
        return None

    @_ui_guard('Revision cell')
    def UIe_table_mouse(self, sender, args):
        if Keyboard.Modifiers & (ModifierKeys.Control | ModifierKeys.Shift):
            return  # The grid's own selection.
        cell = self._cell_at(args.OriginalSource)
        if cell is None or cell.Column is None:
            return
        rid = self._column_rids.get(cell.Column.SortMemberPath)
        row = cell.DataContext
        if rid is None or not isinstance(row, SheetRow):
            return
        args.Handled = True  # The selection must not collapse to this row.
        column = cell.Column
        targets = self._targets(row)
        self.UI_table.CurrentCell = DataGridCellInfo(row, column)
        cell.Focus()
        self._toggle(row, rid, targets)
        self._keep_place(targets, row, column)

    @_ui_guard('Revision cell')
    def UIe_table_key(self, sender, args):
        if args.Key != Key.Enter or Keyboard.Modifiers != getattr(ModifierKeys, 'None'):
            return
        current = self.UI_table.CurrentCell
        column, row = current.Column, current.Item
        rid = self._column_rids.get(column.SortMemberPath) if column is not None else None
        if rid is None or not isinstance(row, SheetRow):
            return
        args.Handled = True
        targets = self._targets(row)
        self._toggle(row, rid, targets)
        self._keep_place(targets, row, column)

    # ================================================================ ticks and sort
    def _set_ticks(self, rows, value):
        for row in rows:
            row.IsSelected = bool(value)
        self.UI_table.Items.Refresh()

    @_ui_guard('Tick')
    def UIe_row_tick(self, sender, args):
        source = args.OriginalSource
        if isinstance(source, CheckBox) and not Object.ReferenceEquals(source, self._header_tick):
            self.window._update_status()  # The TwoWay binding already wrote IsSelected.

    @_ui_guard('Tick all')
    def UIe_tick_all(self, sender, args):
        rows = list(self._collection)
        self._set_ticks(rows, not (rows and all(row.IsSelected for row in rows)))
        self.window._update_status()

    @_ui_guard('Sort')
    def UIe_sorting(self, sender, args):
        args.Handled = True
        if args.Column.SortMemberPath in SORTABLE:
            self.window.UIe_sorting(sender, args)  # One order for both pages.
            self._show_sort()

    # ================================================================ toolbar
    @_ui_guard('Refresh')
    def UIe_refresh(self, sender, args):
        self.window.UIe_refresh(sender, args)

    @_ui_guard('Clear filters')
    def UIe_clear_filters(self, sender, args):
        self.window.UIe_clear_filters(sender, args)

    @_ui_guard('Show issued revisions')
    def UIe_show_issued(self, sender, args):
        self._build_columns()
        self._repaint()
        self._show_state()

    @_ui_guard('Revisions')
    def UIe_revision_selected(self, sender, args):
        if self._filling:
            return  # Re-selected after a snapshot, clouds read or error: the table stays where it is.
        item = self.UI_revisions.SelectedItem
        column = next((col for col in self._columns if self._column_rids.get(col.SortMemberPath) == getattr(item, 'Id', None)),
                      None)
        row = self._row_on_screen() if column is not None else None
        if row is not None:
            self.UI_table.ScrollIntoView(row, column)  # A row already on screen: only a sideways scroll.

    def _scroller(self):
        todo = [self.UI_table]
        while todo:
            node = todo.pop(0)
            if isinstance(node, ScrollViewer):
                return node
            for index in range(VisualTreeHelper.GetChildrenCount(node)):
                todo.append(VisualTreeHelper.GetChild(node, index))
        return None

    def _row_on_screen(self):
        """The current cell's row when it is on screen, otherwise the first row on screen (None: no rows)."""
        count = self._collection.Count
        if not count:
            return None
        scroller = self._scroller()
        first, shown = 0, count
        if scroller is not None:
            # Rows scroll by item (CanContentScroll); otherwise offsets are pixels of RowHeight.
            unit = 1.0 if scroller.CanContentScroll else max(self.UI_table.RowHeight, 1.0)
            first = min(int(scroller.VerticalOffset / unit), count - 1)
            shown = max(int(scroller.ViewportHeight / unit), 1)
        current = self.UI_table.CurrentCell.Item
        if isinstance(current, SheetRow) and self._collection.Contains(current):
            index = self._collection.IndexOf(current)
            if first <= index < first + shown:
                return current
        return self._collection[first]

    def _menu(self, button, handler):
        window = self.window
        menu = window._new_menu()
        choices = P.menu_revisions(window._revisions)
        for rev in choices:
            menu.Items.Add(window._menu_item(P.revision_label(rev), handler, tag=rev['id']))
        if not choices:
            menu.Items.Add(window._menu_item(u'Every revision is issued', None, enabled=False))
        window._open_menu(menu, button, PlacementMode.Bottom)

    @_ui_guard('Put on ticked')
    def UIe_put_on_menu(self, sender, args):
        self._menu(self.UI_btn_put_on, self.UIe_put_on_chosen)

    @_ui_guard('Take off ticked')
    def UIe_take_off_menu(self, sender, args):
        self._menu(self.UI_btn_take_off, self.UIe_take_off_chosen)

    @_ui_guard('Put on ticked')
    def UIe_put_on_chosen(self, sender, args):
        self._stage_ticked(sender.Tag, True)

    @_ui_guard('Take off ticked')
    def UIe_take_off_chosen(self, sender, args):
        self._stage_ticked(sender.Tag, False)

    @_ui_guard('New revision')
    def UIe_new_revision(self, sender, args):
        window = self.window
        if not window._can_write():
            return
        ticked = [row.Id for row in window._ticked_in_order() if not row.IsPlaceholder]
        import ssn_revisions_dialogs
        result = ssn_revisions_dialogs.ask_new_revision(window, len(ticked))
        if not result or not window._can_write():
            return
        put_on = result.pop('put_on')
        self._new_wait = {'known': set(rev['id'] for rev in window._revisions), 'ticked': ticked if put_on else []}
        window._submit_write(('revision_new', json.dumps(result, ensure_ascii=False)))

    def _check_new(self):
        """After New revision: find it by its id, then (outside receive) show it and stage it."""
        wait = self._new_wait
        if wait is None:
            return
        fresh = [rev for rev in self.window._revisions if rev['id'] not in wait['known']]
        if not fresh:
            return  # A read queued before the write; the write's own snapshot follows.
        self._new_wait = None
        rid = max(fresh, key=lambda rev: rev.get('sequence', 0))['id']
        ticked = list(wait['ticked'])
        self.Dispatcher.BeginInvoke(Action(lambda: self._after_new(rid, ticked)))

    @_ui_guard('New revision')
    def _after_new(self, rid, ticked):
        window = self.window
        if window.closed:
            return
        item = next((entry for entry in self._list if entry.Id == rid), None)
        if item is not None:
            self.UI_revisions.SelectedItem = item  # Scrolls its column into view (UIe_revision_selected).
            self.UI_revisions.ScrollIntoView(item)
        rows = [window._row_by_id[sid] for sid in ticked if sid in window._row_by_id]
        if rows:
            window._stage_pairs('revisions', [(row, window._revisions_after(row, [rid], [])) for row in rows],
                                u' · the new revision waits for Apply')
            window._settled = window.UI_message.Text  # The cloud read that follows shows this again.

    @_ui_guard('Remove clouds')
    def UIe_remove_clouds(self, sender, args):
        if self.window._can_write():
            self._remove_waiting = True  # The dialog opens with clouds read now (on_clouds).
            self._ask_clouds('remove')

    @_ui_guard('Remove clouds')
    def _open_remove(self, clouds):
        window = self.window
        if window.closed or not window._can_write():
            return
        if not clouds:
            window._set_message(u'No revision clouds in this model')
            return
        import ssn_revisions_dialogs
        numbers = dict((row.Id, row.data.get('number', u'')) for row in window._rows)
        ticked = [row.Id for row in window._ticked_sheets()]
        result = ssn_revisions_dialogs.ask_remove_clouds(window, window._revisions, clouds, ticked, numbers)
        if result and window._can_write():
            window._submit_write(('clouds_remove', json.dumps(result)))
