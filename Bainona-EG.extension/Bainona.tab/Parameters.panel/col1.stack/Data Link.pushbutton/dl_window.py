# -*- coding: utf-8 -*-
"""Modeless detached grid and staging; every Revit operation is queued."""
import os
import json
from pyrevit import script  # Must precede wpf.
from pyrevit.coreutils import envvars
import wpf
import clr
clr.AddReference('System.Data')
from System import AppDomain, Boolean, String, TimeSpan
from System.Data import DataTable
# ListSortDirection lives in System.ComponentModel.TypeConverter on .NET 8
# (Revit 2025+) and in System.dll on .NET Framework (Revit 2022-2024).
for _asm in ('System.ComponentModel.TypeConverter', 'System'):
    try:
        clr.AddReference(_asm)
    except Exception:  # noqa: BLE001 -- absent on the other runtime, by design
        pass
from System.ComponentModel import ListSortDirection
from System.Windows import Visibility, Thickness, RoutedEventHandler, TextTrimming, TextWrapping, Clipboard
from System.Windows.Controls import (DataGridLength, CheckBox, TextBlock, TreeViewItem,
                                    DataGridTextColumn, DataGridTemplateColumn,
                                    TextBox, ComboBox, ListBoxItem, DataGridEditAction, DataGridEditingUnit, ToolTipService)
from System.Windows.Controls.Primitives import ToggleButton
from System.Windows.Data import Binding
from System.Windows.Input import Key, Keyboard, ModifierKeys
from System.Windows.Markup import XamlReader
from System.Windows.Media import VisualTreeHelper
from System.Windows.Threading import DispatcherTimer

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona import data_link_logic as logic
from bainona import data_link_profiles as profiles
from bainona import data_link_values as values
from bainona import data_link_xlsx as excel
from bainona import data_link_rooms as rooms
from bainona import data_link_find as find
import dl_session
from dl_columns import ColumnsWindow


class DataLinkWindow(OABaseWindow):
    def __init__(self, handler, generation):
        self._ready = False
        self.closed = False
        self.generation = generation
        self.handler = handler  # Roots handler and ExternalEvent with the window.
        self._scope = handler.initial_scope
        self._mode = 'instances'
        self._spatial_mode = ''
        self._schedule_mode, self._schedule_uid, self._schedule_info = False, '', None
        self._schedules, self._schedule_items = [], []
        self._room_columns = {'rooms': [], 'spaces': []}
        self._element_state = None
        self._categories, self._rows, self._specs = [], [], []
        self._links, self._link_checked = [], set()
        self._include_links = False
        self._checked, self._ticked = set(), set()
        self._columns, self._visible = [], []
        self._filters, self._view, self._row_by_id = {}, {}, {}
        self._table, self._display = None, {}
        self._anchor, self._sort = None, None
        self._descending = False
        self._busy = self._pending = False
        self._unresolved = handler.unresolved
        self._message = (u'Previous Apply is unresolved. Resolve failures and restart Revit.'
                         if self._unresolved else u'')
        self._selection_empty = False
        self._profile_pending = None
        self._profile_warnings = []
        self._profile_result_message = None
        self._columns_requested = False
        self._refresh_after_idle = False
        self._prompt_action, self._prompt_path = None, None
        self._profiles = []
        self._syncing = False
        self._staged = values.StagedEdits([], [])
        self._choices, self._dropdowns = {}, []
        self._editor = None
        self._committing = False
        self._allow_close = False
        self._reviewing = False
        self._import_preview = None
        self._find_active = False
        self._find_result = None
        self._find_columns = []
        wpf.LoadComponent(self, os.path.join(os.path.dirname(__file__), 'DataLinkUI.xaml'))
        OABaseWindow.__init__(self)
        # The shared dictionaries load after XAML parsing. Derive the detached
        # column container style before any items are generated/seal it.
        self.UI_find_columns.ItemContainerStyle.BasedOn = self.FindResource(clr.GetClrType(ListBoxItem))
        self.UI_project.Text = u'Project: {0} · Stage edits, then Apply'.format(handler.title)
        self.UI_scope_selection.IsChecked = self._scope == 'selection'
        self.UI_scope_model.IsChecked = self._scope == 'model'
        self._search_timer = DispatcherTimer()
        self._search_timer.Interval = TimeSpan.FromMilliseconds(250)
        self._search_timer.Tick += self.UIe_search_tick
        self._lifetime_timer = DispatcherTimer()
        self._lifetime_timer.Interval = TimeSpan.FromMilliseconds(500)
        self._lifetime_timer.Tick += self.UIe_lifetime_tick
        self.Closed += self.UIe_closed
        self.Closing += self.UIe_closing
        self._ready = True
        self._lifetime_timer.Start()
        self._profile_list()
        self._build_columns()
        self._update_controls()

    def _request(self, action, categories=None):
        if not self._guard_staged():
            return
        request = (action, self._scope, self._mode,
                   tuple(sorted(self._checked) if categories is None else categories), tuple(self._columns))
        if getattr(self, '_schedule_mode', False):
            request += ('', self._schedule_uid)
        elif getattr(self, '_spatial_mode', ''):
            request += (self._spatial_mode,)
        elif getattr(self, '_include_links', False):
            request += ('', None, tuple(sorted(self._link_checked)))
        self.handler.submit(request)

    def load_counts(self):
        self._request('load', ())

    def receive(self, kind, data):
        if self.closed:
            return
        if kind == 'busy':
            self._busy, self._pending = data['busy'], data['pending']
            self._message = data['message']
        elif kind == 'idle':
            self._busy, self._pending = False, data['pending']
            self._unresolved = data['unresolved']
            self._update_controls()
            if self._refresh_after_idle and not self._reviewing and not self._pending and not self._unresolved and not self._staged.edits:
                self._refresh_after_idle = False
                self._request('load')
                return
        elif kind == 'view_changed':
            # The event handler only signals. All refresh reads go to Execute.
            self._commit_active()
            if self._reviewing:
                self._refresh_after_idle = True
                return
            if self._staged.edits:
                self._refresh_after_idle = True
                self._message = u'View changed. Apply or clear staged edits before refreshing.'
                self._update_controls()
            elif self._busy or self._pending:
                self._refresh_after_idle = True
            else:
                self._request('load')
            return
        elif kind in ('load', 'discover'):
            if 'links' in data:
                self._links = data['links']
                missing_links = self._link_checked - set(r['unique_id'] for r in self._links if r['enabled'])
                if self._profile_pending is not None and self._include_links and missing_links:
                    self._profile_warnings.append(u'Unavailable link instances: ' + u', '.join(sorted(missing_links)))
                self._link_checked.intersection_update(r['unique_id'] for r in self._links if r['enabled'])
                self._render_links()
            if 'schedules' in data:
                self._schedules = data['schedules']
                self._schedule_info = data['schedule']
                self._columns = [logic.column_id(s) for s in data['specs'] if logic.column_id(s) != logic.TYPE_COLUMN]
                self._render_schedules()
                self._schedule_summary(len(data['rows']))
            self.UI_rooms_spaces.IsEnabled = data.get('has_spaces', False)
            self._categories = data['categories']
            self._view = data['view']
            self._selection_empty = data['selection_empty']
            self._checked.intersection_update(item['id'] for item in self._categories)
            if not data['counts_only']:
                self._specs = data['specs']
                self._categories = data['categories']
                self._selection_empty = False
            self._render_tree()
            if self._profile_pending is not None:
                self._apply_profile_result(kind)
                return
            if kind == 'discover' and self._columns_requested:
                self._columns_requested = False
                # Opening a detached modal picker here is safe: no Revit access.
                # Defer until Execute returns, so its result is not nested in it.
                from System import Action
                self.Dispatcher.BeginInvoke(Action(self._open_columns))
            elif kind == 'load':
                self._choices, self._dropdowns = data.get('choices', {}), data.get('dropdowns', [])
                self._staged = values.StagedEdits(data['rows'], self._specs, self._choices)
                self._set_rows(data['rows'], resolve_columns=not data['counts_only'])
                errors = sum(1 for row in self._rows if row.get('error'))
                self._message = self._profile_result_message or data.get('message') or (u'{0} unreadable rows'.format(errors) if errors else u'')
                self._profile_result_message = None
                if self._spatial_mode:
                    self._room_filter_lists()
        elif kind == 'apply':
            self._receive_apply(data)
        elif kind == 'import':
            from System import Action
            self._reviewing = True
            self.Dispatcher.BeginInvoke(Action(lambda: self._open_import(data)))
        elif kind == 'error':
            self._columns_requested = False
            self._profile_pending = None
            self._message = data['message']
        else:
            self._message = data.get('message', u'')
        self._update_controls()

    def _build_columns(self):
        grid = self.UI_elements_grid
        grid.Columns.Clear()
        if hasattr(self, '_header_tick'):
            self._header_tick.Click -= self.UIe_tick_all
        tick = DataGridTemplateColumn()
        tick.Width = DataGridLength(34)
        tick.IsReadOnly = True
        self._header_tick = CheckBox()
        self._header_tick.IsThreeState = True
        self._header_tick.Click += self.UIe_tick_all
        tick.Header = self._header_tick
        tick.CanUserSort = False
        tick.CellTemplate = XamlReader.Parse('''<DataTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"><CheckBox IsChecked="{Binding Ticked, Mode=OneWay}" IsEnabled="{Binding CanTick}" HorizontalAlignment="Center" VerticalAlignment="Center"/></DataTemplate>''')
        grid.Columns.Add(tick)
        # Handle routed checkbox clicks once; virtualized rows recycle freely.
        if not getattr(self, '_tick_wired', False):
            self._tick_delegate = RoutedEventHandler(self.UIe_tick)
            grid.AddHandler(ToggleButton.ClickEvent, self._tick_delegate)
            self._tick_wired = True
        self._grid_keys = {}
        if self._spatial_mode:
            fixed = rooms.fixed_specs(self._spatial_mode)
            self._fields = ['element_id', 'source', 'status'] + [logic.column_id(s) for s in fixed] + self._columns
            labels = ['Element ID', 'Source', 'Status'] + [s['name'] for s in fixed]
        elif self._schedule_mode:
            self._fields = ['element_id', 'source', 'family', 'type', logic.TYPE_COLUMN] + self._columns
            labels = ['Element ID', 'Source', 'Family', 'Type', 'Family : Type']
        else:
            self._fields = ['element_id', 'source'] + list(logic.FIXED_FIELDS[1:]) + [logic.TYPE_COLUMN] + self._columns
            labels = ['Element ID', 'Source', 'Category', 'Family', 'Type', 'Family : Type']
        labels += [logic.spec_label(spec) for spec in logic.order_specs(self._specs, self._columns)]
        # Unknown profile columns are removed before reaching this point.
        for index, key in enumerate(self._fields):
            fixed_field = key in logic.FIXED_FIELDS or key in ('source', 'status')
            col = DataGridTemplateColumn()
            col.CellTemplate = XamlReader.Parse('''<DataTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"><Border Padding="6,0" Margin="-6,-2" Height="36" ToolTip="{Binding R%d}"><Border.Style><Style TargetType="Border"><Setter Property="TextElement.Foreground" Value="{DynamicResource TextPrimary}"/><Style.Triggers><DataTrigger Binding="{Binding S%d}" Value="readonly"><Setter Property="Background" Value="{DynamicResource BgAlt}"/><Setter Property="TextElement.Foreground" Value="{DynamicResource TextMuted}"/></DataTrigger><DataTrigger Binding="{Binding S%d}" Value="absent"><Setter Property="TextElement.Foreground" Value="{DynamicResource TextMuted}"/></DataTrigger><DataTrigger Binding="{Binding S%d}" Value="staged"><Setter Property="Background" Value="{DynamicResource BrandAccentSoft}"/></DataTrigger><DataTrigger Binding="{Binding S%d}" Value="problem"><Setter Property="Background" Value="{DynamicResource BrandAccentSoft}"/><Setter Property="BorderBrush" Value="{DynamicResource BrandDanger}"/><Setter Property="BorderThickness" Value="2"/></DataTrigger></Style.Triggers></Style></Border.Style><TextBlock Text="{Binding C%d}" VerticalAlignment="Center" TextTrimming="CharacterEllipsis"/></Border></DataTemplate>''' % (index, index, index, index, index, index))
            tag = 'ComboBox' if key == logic.TYPE_COLUMN or key in self._dropdowns else 'TextBox'
            extra = ' IsEditable="True" IsTextSearchEnabled="False"' if tag == 'ComboBox' else ''
            if key == logic.TYPE_COLUMN:
                extra = ' IsEditable="False" IsTextSearchEnabled="True"'
            editor_markup = '<DataTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"><{0} Text="{{Binding C{1}, Mode=OneWay}}" Height="32" VerticalContentAlignment="Center"{2}/></DataTemplate>'.format(tag, index, extra)
            col.CellEditingTemplate = XamlReader.Parse(editor_markup)
            col.Header = labels[index] if index < len(labels) else key
            col.SortMemberPath = key
            col.IsReadOnly = bool(fixed_field or (self._spatial_mode and key in rooms.READ_ONLY))
            col.Width = DataGridLength(100 if index == 0 else 135 if self._spatial_mode and key != rooms.NAME else 170)
            self._grid_keys[col] = key
            grid.Columns.Add(col)
        self._syncing = True
        self.UI_filter_column.ItemsSource = labels
        self.UI_filter_column.SelectedIndex = -1
        self.UI_filter_value.ItemsSource = []
        self._syncing = False

    def _set_rows(self, rows, resolve_columns=False):
        self._invalidate_find()
        self._rows = rows
        self._row_by_id = dict((logic.row_key(row), row) for row in rows if logic.row_key(row))
        self._ticked.intersection_update(self._row_by_id)
        available = set(logic.column_id(spec) for spec in self._specs)
        if resolve_columns:
            self._columns = [key for key in self._columns if key in available]
        self._columns = [key for key in self._columns if key != logic.TYPE_COLUMN]
        spatial_fixed = set(logic.column_id(s) for s in rooms.fixed_specs(self._spatial_mode)) if self._spatial_mode else set()
        self._columns = [key for key in self._columns if key not in spatial_fixed]
        self._filters = dict((key, value) for key, value in self._filters.items()
                             if key in logic.FIXED_FIELDS or key == logic.TYPE_COLUMN or key in ('source', 'status')
                             or key in spatial_fixed or key in self._columns)
        self._build_columns()
        table = DataTable()
        table.Columns.Add('Key', String)
        table.Columns.Add('Ticked', Boolean)
        table.Columns.Add('CanTick', Boolean)
        for index in range(len(self._fields)):
            for prefix in ('C', 'S', 'R'):
                table.Columns.Add(prefix + str(index), String)
        table.BeginLoadData()
        for ordinal, row in enumerate(rows):
            key = logic.row_key(row) or 'error:{0}'.format(ordinal)
            row['_ui_key'] = key
            values = [key, key in self._ticked, bool(logic.row_key(row)) and not row.get('error')]
            for column in self._fields:
                state = logic.cell_state(row, column)
                cell = row.get('cells', {}).get(column, {})
                reason = (u'Linked element' if logic.is_linked(row) else u'Not on this element' if state == 'absent' else
                          cell.get('reason') or self._staged.tooltip(logic.row_key(row), column))
                values.extend([u'—' if state == 'absent' else logic.cell_text(row, column), state, reason])
            table.Rows.Add(*values)
        table.EndLoadData()
        self._table = table
        self._display = dict((item['Key'], item) for item in table.DefaultView)
        self._paint_edits()
        self._refresh_grid()
        if getattr(self, '_find_active', False):
            self._render_find_columns()

    def _refresh_grid(self):
        self._commit_active()
        self._visible = logic.search_rows(self._rows, self.UI_elements_search.Text, self._fields)
        self._visible = logic.filter_rows(self._visible, self._filters)
        if self._sort:
            self._visible = logic.sort_rows(self._visible, self._sort, self._descending)
        self.UI_elements_grid.ItemsSource = [self._display[row['_ui_key']] for row in self._visible]
        if not getattr(self, '_range_tick_wired', False):
            enable_range_tick(self.UI_elements_grid, lambda item: bool(item['Ticked']),
                              self._set_element_ticks, can_tick=lambda item: bool(item['CanTick']))
            self._range_tick_wired = True
        self.UI_empty.Visibility = Visibility.Collapsed if self._visible else Visibility.Visible
        self.UI_empty.Text = (u'Choose a regular schedule on the left, then Load rows.' if self._schedule_mode else
                              u'No rooms/spaces to show. Adjust filters, or export a template to add unplaced rows.' if self._spatial_mode else
                              u'Nothing is selected in Revit' if self._selection_empty else
                              u'Tick categories on the left, then Load rows' if not self._checked else
                              u'No rows to show. Load rows or adjust the search and filters.')
        self._update_controls()

    def _render_tree(self):
        self.UI_categories_tree.Items.Clear()
        groups = logic.category_tree(self._categories, self.UI_category_search.Text,
                                     bool(self.UI_hide_unchecked.IsChecked), self._checked)
        for group in groups:
            parent = TreeViewItem()
            parent.Header = group['label']
            parent.IsExpanded = True
            for category in group['items']:
                box = CheckBox()
                text = TextBlock()
                text.Text = u'{0}  ({1:,})'.format(category['name'], category['count'])
                text.TextTrimming = TextTrimming.CharacterEllipsis
                box.Content = text
                box.Tag = category['id']
                box.IsChecked = category['id'] in self._checked
                box.Margin = Thickness(0, 5, 0, 5)
                box.Click += self.UIe_category_tick
                child = TreeViewItem()
                child.Header = box
                parent.Items.Add(child)
            self.UI_categories_tree.Items.Add(parent)
        self.UI_category_count.Text = '{0} checked'.format(len(self._checked))
        self.UI_scope_summary.Text = u'{0:,} {1} in scope'.format(sum(item['count'] for item in self._categories), self._mode)

    def _render_links(self):
        self.UI_link_list.Items.Clear()
        for record in self._links:
            box = CheckBox()
            text = TextBlock()
            text.Text = u'{0}\nInstances: {1} · {2}{3}'.format(record['name'], record['instance_count'],
                record['status'], u' · ' + record['reason'] if record['reason'] else u'')
            text.TextWrapping = TextWrapping.Wrap
            box.Content, box.Tag = text, record['unique_id']
            box.IsChecked = record['unique_id'] in self._link_checked
            box.IsEnabled = record['enabled']
            box.ToolTip = record['reason'] or u'Linked rows are read-only'
            ToolTipService.SetShowOnDisabled(box, True)
            box.Margin = Thickness(0, 5, 0, 5)
            box.Click += self.UIe_link_tick
            self.UI_link_list.Items.Add(box)
        self.UI_link_list.Visibility = Visibility.Visible if self._include_links else Visibility.Collapsed

    def UIe_include_links(self, sender, args):
        if not self._ready or self._syncing:
            return
        if not self._guard_staged():
            sender.IsChecked = self._include_links
            return
        self._include_links = bool(sender.IsChecked)
        self._linked_scope_changed()

    def UIe_link_tick(self, sender, args):
        if not self._ready or self._syncing:
            return
        if not self._guard_staged():
            sender.IsChecked = sender.Tag in self._link_checked
            return
        if sender.IsChecked:
            self._link_checked.add(sender.Tag)
        else:
            self._link_checked.discard(sender.Tag)
        self._linked_scope_changed()

    def _linked_scope_changed(self):
        self._ticked.clear()
        self._filters.clear()
        self._set_rows([])
        self._render_links()
        self.load_counts()

    def _update_controls(self):
        if not self._ready or self.closed:
            return
        locked = self._busy or self._pending or self._unresolved or self._reviewing
        staged = bool(self._staged.edits)
        for control in (self.UI_scope_panel, self.UI_elements_grid):
            control.IsEnabled = not locked
        self.UI_toolbar.IsEnabled = not (self._busy or self._pending)
        self.UI_columns.IsEnabled = bool(self._checked or self._spatial_mode) and not self._schedule_mode and not locked and not staged
        self.UI_columns.ToolTip = (u'All schedule fields are shown in definition order, including hidden fields.'
                                   if self._schedule_mode else u'Choose parameter columns')
        self.UI_export.IsEnabled = bool(self._visible or self._spatial_mode or (self._schedule_mode and self._schedule_info)) and not locked and not staged
        self.UI_import.IsEnabled = not locked and not staged
        for control in (self.UI_scope_model, self.UI_scope_view, self.UI_scope_selection,
                        self.UI_rows_instances, self.UI_rows_types, self.UI_categories_tree,
                        self.UI_load, self.UI_profiles, self.UI_include_links, self.UI_link_list):
            control.IsEnabled = not locked and not staged
        self.UI_clear.IsEnabled = staged and not locked
        self.UI_tabs.IsEnabled = not locked
        source_tab = 2 if self._schedule_mode else 1 if self._spatial_mode else 0
        for index in range(3):
            self.UI_tabs.Items[index].IsEnabled = not staged or index == source_tab
        self.UI_room_sidebar.IsEnabled = not locked and not staged
        self.UI_schedule_sidebar.IsEnabled = not locked and not staged
        self.UI_schedule_load.IsEnabled = bool(self._schedule_uid) and not locked and not staged
        self.UI_apply.IsEnabled = staged and not self._staged.problems and not locked
        self.UI_apply.ToolTip = u'Resolve problem cells first' if self._staged.problems else u'Apply staged values to Revit'
        self.UI_retry.Visibility = Visibility.Visible if self._pending and not self._busy else Visibility.Collapsed
        selected = [self._row_by_id[uid] for uid in self._ticked if uid in self._row_by_id]
        caps = logic.capabilities(selected, self._view)
        for action in ('select', 'show', 'isolate', 'section_box'):
            button = getattr(self, 'UI_' + action)
            enabled, reason = caps[action]
            button.IsEnabled = enabled and not locked
            button.ToolTip = u'Working…' if locked else reason or action.replace('_', ' ').title() + ' ticked elements'
        visible = [logic.row_key(row) for row in self._visible if logic.row_key(row) and not row.get('error')]
        ticked = sum(1 for uid in visible if uid in self._ticked)
        self._header_tick.IsChecked = None if 0 < ticked < len(visible) else bool(visible) and ticked == len(visible)
        new_count = sum(1 for uid, col in self._staged.edits if col == rooms.CREATE_COLUMN)
        counts = logic.status_text(len(self._rows), len(self._visible), len(self._ticked), len(self._staged.edits) - new_count)
        if new_count:
            counts += u' · {0} new unplaced rows staged'.format(new_count)
        self.UI_status.Text = counts + (u' · {0}'.format(self._message) if self._message else u'')
        if getattr(self, '_find_active', False):
            self._update_find_controls(locked)

    def UIe_scope(self, sender, args):
        if not self._ready or self._syncing:
            return
        if not self._guard_staged():
            self._syncing = True
            for value in ('model', 'view', 'selection'):
                getattr(self, 'UI_scope_' + value).IsChecked = value == self._scope
            self.UI_rows_instances.IsChecked = self._mode == 'instances'
            self.UI_rows_types.IsChecked = self._mode == 'types'
            self._syncing = False
            return
        self._scope = 'selection' if self.UI_scope_selection.IsChecked else 'view' if self.UI_scope_view.IsChecked else 'model'
        self._mode = 'types' if self.UI_rows_types.IsChecked else 'instances'
        self._ticked.clear()
        self._filters.clear()
        self._set_rows([])
        self.load_counts()

    def UIe_category_tick(self, sender, args):
        if not self._guard_staged():
            sender.IsChecked = sender.Tag in self._checked
            return
        if sender.IsChecked:
            self._checked.add(sender.Tag)
        else:
            self._checked.discard(sender.Tag)
        self._ticked.clear()
        self._set_rows([])
        self._render_tree()
        self._message = u'Category choice changed. Click Load rows.'
        self._update_controls()

    def UIe_category_filter(self, sender, args):
        self._render_tree()

    def UIe_load(self, sender, args):
        self._request('load')

    def UIe_columns(self, sender, args):
        if not self._guard_staged():
            return
        self._columns_requested = True
        self._request('discover')

    def _open_columns(self):
        if self.closed:
            return
        fixed = set(logic.column_id(s) for s in rooms.fixed_specs(self._spatial_mode)) if self._spatial_mode else set()
        picker = ColumnsWindow([s for s in self._specs if logic.column_id(s) not in fixed], self._columns)
        picker.Owner = self
        picker.ShowDialog()
        if picker.result is not None:
            self._columns = picker.result
            self._request('load')

    def UIe_search(self, sender, args):
        if self._ready:
            self.UI_category_hint.Visibility = Visibility.Collapsed if self.UI_category_search.Text else Visibility.Visible
            self.UI_elements_hint.Visibility = Visibility.Collapsed if self.UI_elements_search.Text else Visibility.Visible
            self._search_timer.Stop()
            self._search_timer.Start()

    def UIe_search_tick(self, sender, args):
        self._search_timer.Stop()
        self._render_tree()
        self._render_schedules()
        self._refresh_grid()

    def UIe_sort(self, sender, args):
        args.Handled = True
        key = self._grid_keys.get(args.Column)
        if key:
            self._descending = not self._descending if self._sort == key else False
            self._sort = key
            for col in self._grid_keys:
                col.SortDirection = None
            args.Column.SortDirection = ListSortDirection.Descending if self._descending else ListSortDirection.Ascending
            self._refresh_grid()

    def UIe_tick(self, sender, args):
        box = args.OriginalSource
        if not isinstance(box, CheckBox) or box.DataContext is None:
            return
        uid = box.DataContext['Key']
        if uid not in self._row_by_id or self._row_by_id[uid].get('error'):
            return
        modifiers = Keyboard.Modifiers
        use_range = bool(modifiers & (ModifierKeys.Shift | ModifierKeys.Control))
        ids = [logic.row_key(row) for row in self._visible if logic.row_key(row) and not row.get('error')]
        targets = logic.tick_range(ids, self._anchor, uid) if use_range else [uid]
        self._tick(targets, uid not in self._ticked)
        self._anchor = uid
        args.Handled = True

    def _set_element_ticks(self, items, value):
        self._tick([item['Key'] for item in items if item['CanTick']], value)

    def _tick(self, ids, checked):
        for uid in ids:
            if checked:
                self._ticked.add(uid)
            else:
                self._ticked.discard(uid)
            if uid in self._display:
                self._display[uid]['Ticked'] = checked
        self._invalidate_find()
        self._update_controls()

    def UIe_tick_all(self, sender, args):
        self._tick([logic.row_key(row) for row in self._visible
                    if logic.row_key(row) and not row.get('error')], bool(sender.IsChecked))

    def UIe_filter_column(self, sender, args):
        if self._syncing or sender.SelectedIndex < 0:
            return
        self._syncing = True
        key = self._fields[sender.SelectedIndex]
        self.UI_filter_value.ItemsSource = [u'All values'] + logic.distinct_values(self._rows, key)
        self.UI_filter_value.SelectedIndex = 0
        self._syncing = False

    def UIe_filter_value(self, sender, args):
        if self._syncing or self.UI_filter_column.SelectedIndex < 0 or sender.SelectedIndex < 0:
            return
        key = self._fields[self.UI_filter_column.SelectedIndex]
        if sender.SelectedIndex == 0:
            self._filters.pop(key, None)
        else:
            self._filters[key] = set([sender.SelectedItem])
        self._refresh_grid()

    def UIe_filter_clear(self, sender, args):
        self._filters.clear()
        self.UI_filter_value.SelectedIndex = 0
        if self._spatial_mode:
            self._room_filter_lists()
        self._refresh_grid()

    def _spatial_layout(self):
        spatial = bool(self._spatial_mode)
        schedule = self._schedule_mode
        self.UI_element_sidebar.Visibility = Visibility.Collapsed if spatial or schedule else Visibility.Visible
        self.UI_room_sidebar.Visibility = Visibility.Visible if spatial else Visibility.Collapsed
        self.UI_schedule_sidebar.Visibility = Visibility.Visible if schedule else Visibility.Collapsed
        self.UI_profiles_panel.Visibility = Visibility.Collapsed if spatial or schedule else Visibility.Visible
        self.UI_data_heading.Text = 'SCHEDULE ELEMENTS' if schedule else self._spatial_mode.upper() if spatial else 'ELEMENT DATA'
        self.UI_grid_hint.Text = (u'Element view · Grouping, sorting and totals are not reproduced · Hidden fields included · Type edits affect all instances' if schedule else
                                  u'Edit Number / Name and added parameters · Phase, Level and Area are read-only · New rows are reviewed before Apply'
                                  if spatial else u'Linked rows are read-only · Model actions require host rows only · Type edits affect all host instances')

    def UIe_tab(self, sender, args):
        if not self._ready or self._syncing or args.OriginalSource != self.UI_tabs:
            return
        source_tab = 2 if self._schedule_mode else 1 if self._spatial_mode else 0
        if self.UI_tabs.SelectedIndex == 3:
            self._commit_active()
            self._find_active = True
            self.UI_data_workspace.Visibility = Visibility.Collapsed
            self.UI_find_workspace.Visibility = Visibility.Visible
            self.UI_profile_prompt.Visibility = Visibility.Collapsed
            self._render_find_columns()
            self._invalidate_find()
            self._update_controls()
            return
        if getattr(self, '_find_active', False) and self.UI_tabs.SelectedIndex == source_tab:
            self._commit_active()
            # Returning from Find is navigation within the same detached data.
            # Keep the rows, tick set, columns, filters and StagedEdits instance.
            self._find_active = False
            self.UI_find_workspace.Visibility = Visibility.Collapsed
            self.UI_data_workspace.Visibility = Visibility.Visible
            self._update_controls()
            return
        if not self._guard_staged():
            self._syncing = True
            self.UI_tabs.SelectedIndex = 3 if getattr(self, '_find_active', False) else source_tab
            self._syncing = False
            return
        if getattr(self, '_find_active', False):
            self._find_active = False
            self.UI_find_workspace.Visibility = Visibility.Collapsed
            self.UI_data_workspace.Visibility = Visibility.Visible
        if self._spatial_mode:
            self._room_columns[self._spatial_mode] = list(self._columns)
        elif not self._schedule_mode:
            self._element_state = (self._scope, self._mode, set(self._checked), list(self._columns))
        self._schedule_mode = self.UI_tabs.SelectedIndex == 2
        if self.UI_tabs.SelectedIndex == 1:
            self._spatial_mode = 'spaces' if self.UI_room_mode.SelectedIndex == 1 else 'rooms'
            self._scope, self._mode, self._checked = 'model', 'instances', set()
            self._columns = list(self._room_columns[self._spatial_mode])
        elif self._schedule_mode:
            self._spatial_mode = ''
            self._scope, self._mode, self._checked, self._columns = 'model', 'instances', set(), []
        else:
            self._spatial_mode = ''
            self._scope, self._mode, self._checked, self._columns = self._element_state or ('model', 'instances', set(), [])
        self._spatial_layout()
        self._filters.clear()
        self._sort, self._anchor = None, None
        self._ticked.clear()
        self._specs = []
        self._set_rows([])
        self._request('load')

    def _render_find_columns(self):
        chosen = set(item['Id'] for item in self.UI_find_columns.SelectedItems)
        # Match the parameter columns present in the source grid, including the
        # fixed spatial columns. Numeric/reference columns remain visibly excluded.
        self._find_columns = find.column_options(self._specs, self._fields)
        table = DataTable()
        for name in ('Id', 'Label', 'Reason'):
            table.Columns.Add(name, String)
        table.Columns.Add('Eligible', Boolean)
        for item in self._find_columns:
            table.Rows.Add(item['id'], item['label'], item['reason'], item['eligible'])
        self._syncing = True
        try:
            self.UI_find_columns.ItemsSource = table.DefaultView
            for item in table.DefaultView:
                if item['Eligible'] and item['Id'] in chosen:
                    self.UI_find_columns.SelectedItems.Add(item)
        finally:
            self._syncing = False

    def _invalidate_find(self):
        self._find_result = None
        if not getattr(self, '_find_active', False):
            return
        self.UI_find_preview.ItemsSource = None
        self.UI_find_stage.IsEnabled = False
        self.UI_find_counts.Text = u'Preview to see matched, changed and skipped cells.'
        self.UI_find_empty.Visibility = Visibility.Visible
        self.UI_find_empty.Text = u'Choose columns and a rule, then Preview.'

    def _update_find_controls(self, locked):
        label = (u'Schedules · ' + values.text((self._schedule_info or {}).get('name')) if self._schedule_mode else
                 u'Rooms & Spaces · ' + self._spatial_mode.title() if self._spatial_mode else u'Elements')
        ticked = sum(1 for row in self._rows if logic.row_key(row) in self._ticked)
        self.UI_find_source.Text = u'{0}\n{1:,} loaded rows · {2:,} ticked'.format(label, len(self._rows), ticked)
        self.UI_find_workspace.IsEnabled = not locked
        self.UI_find_options.IsEnabled = not locked
        match = max(0, self.UI_find_match.SelectedIndex)
        action = max(0, self.UI_find_action.SelectedIndex)
        self.UI_find_text.IsEnabled = match < 4
        self.UI_find_value.IsEnabled = action != 3
        selected = bool(self.UI_find_columns.SelectedItems.Count)
        self.UI_find_run.IsEnabled = selected and bool(self._rows) and not locked
        self.UI_find_stage.IsEnabled = bool(self._find_result and self._find_result['counts']['will_change']) and not locked

    def UIe_find_changed(self, sender, args):
        # SelectedIndex/Text changes fire during wpf.LoadComponent as well.
        if not self._ready or self._syncing:
            return
        self._invalidate_find()
        self._update_controls()

    def UIe_find_preview(self, sender, args):
        if not self._ready or not self._find_active or self._busy or self._pending or self._unresolved or self._reviewing:
            return
        self._commit_active()
        self._invalidate_find()
        try:
            result = find.preview(self._staged, self._rows,
                [item['Id'] for item in self.UI_find_columns.SelectedItems],
                find.MATCHES[self.UI_find_match.SelectedIndex], self.UI_find_text.Text,
                find.ACTIONS[self.UI_find_action.SelectedIndex], self.UI_find_value.Text,
                bool(self.UI_find_case.IsChecked), bool(self.UI_find_ticked.IsChecked), self._ticked)
            table = DataTable()
            for name in ('Element', 'Column', 'Current', 'New', 'Status', 'Reason'):
                table.Columns.Add(name, String)
            labels = {'change': u'Will change', 'readonly': u'Skipped read-only',
                      'cannot_clear': u'Cannot clear', 'unchanged': u'Unchanged'}
            for record in result['cells']:
                table.Rows.Add(record['element'], record['column'], record['current'], record['new'],
                               labels[record['status']], record['reason'])
            self._find_result = result
            self.UI_find_preview.ItemsSource = table.DefaultView
            self.UI_find_counts.Text = (u'{scoped_rows:,} rows · {matched:,} matched · {will_change:,} will change · '
                u'{readonly:,} skipped read-only · {unchanged:,} unchanged\n'
                u'{cannot_clear:,} cannot clear · {missing:,} missing cells · {excluded_cells:,} non-text cells skipped').format(**result['counts'])
            self.UI_find_empty.Visibility = Visibility.Collapsed if result['cells'] else Visibility.Visible
            self.UI_find_empty.Text = u'No matching cells in this scope.'
        except ValueError as ex:
            self.UI_find_counts.Text = values.text(ex)
        self._update_controls()

    def UIe_find_stage(self, sender, args):
        if not self._ready or not self._find_active or self._busy or self._pending or self._unresolved or self._reviewing:
            return
        self._commit_active()
        if self._find_result is None:
            return
        try:
            count = find.stage_preview(self._find_result, self._staged)
            self._paint_edits()
            self._message = u'Find & Replace: {0:,} cells staged. Return to the source tab to review, then Apply.'.format(count)
            if self._staged.problems:
                self._message += u' Resolve {0:,} problem cells before Apply.'.format(len(self._staged.problems))
        except ValueError as ex:
            self._message = values.text(ex)
            self._invalidate_find()
        self._update_controls()

    def _render_schedules(self):
        self._syncing = True
        try:
            query = logic._fold(self.UI_schedule_search.Text).strip()
            self._schedule_items = [s for s in self._schedules if query in logic._fold(s['name'] + ' ' + s['category'])]
            self.UI_schedule_list.ItemsSource = [s['name'] for s in self._schedule_items]
            self.UI_schedule_list.SelectedIndex = next((i for i, s in enumerate(self._schedule_items)
                                                       if s['unique_id'] == self._schedule_uid), -1)
            self.UI_schedule_count.Text = u'{0} regular schedules'.format(len(self._schedule_items))
        finally:
            self._syncing = False

    def _schedule_summary(self, count=None):
        info = self._schedule_info
        self.UI_schedule_summary.Text = (u'{0}\n{1:,} element rows loaded'.format(info['category'], count if count is not None else len(self._rows))
                                         if info else u'Choose a schedule to load its elements.')

    def UIe_schedule_search(self, sender, args):
        if self._ready:
            self._search_timer.Stop()
            self._search_timer.Start()

    def UIe_schedule(self, sender, args):
        if not self._ready or self._syncing or sender.SelectedIndex < 0:
            return
        if not self._guard_staged():
            self._render_schedules()
            return
        self._schedule_uid = self._schedule_items[sender.SelectedIndex]['unique_id']
        self._schedule_info = None
        self._specs, self._columns = [], []
        self._filters.clear()
        self._sort, self._anchor = None, None
        self._ticked.clear()
        self._set_rows([])
        self._schedule_summary()
        self._message = u'Schedule changed. Click Load rows.'
        self._update_controls()

    def UIe_room_mode(self, sender, args):
        if not self._ready or self._syncing or not self._spatial_mode:
            return
        if not self._guard_staged():
            self._syncing = True
            sender.SelectedIndex = 1 if self._spatial_mode == 'spaces' else 0
            self._syncing = False
            return
        self._room_columns[self._spatial_mode] = list(self._columns)
        self._spatial_mode = 'spaces' if sender.SelectedIndex == 1 else 'rooms'
        self._columns = list(self._room_columns[self._spatial_mode])
        self._filters.clear()
        self._sort = None
        self._ticked.clear()
        self._spatial_layout()
        self._set_rows([])
        self._request('load')

    def _room_filter_lists(self):
        self._syncing = True
        removed = False
        try:
            for control, col, label in ((self.UI_room_status, 'status', 'All statuses'),
                                        (self.UI_room_level, rooms.LEVEL, 'All levels'),
                                        (self.UI_room_phase, rooms.PHASE, 'All phases')):
                items = [label] + logic.distinct_values(self._rows, col)
                control.ItemsSource = items
                selected = next(iter(self._filters.get(col, ())), label)
                control.SelectedIndex = items.index(selected) if selected in items else 0
                if selected not in items:
                    self._filters.pop(col, None)
                    removed = True
        finally:
            self._syncing = False
        if removed:
            self._refresh_grid()

    def UIe_room_filter(self, sender, args):
        if not self._ready or self._syncing or sender.SelectedIndex < 0:
            return
        col = 'status' if sender == self.UI_room_status else rooms.LEVEL if sender == self.UI_room_level else rooms.PHASE
        if sender.SelectedIndex == 0:
            self._filters.pop(col, None)
        else:
            self._filters[col] = set([sender.SelectedItem])
        self._refresh_grid()

    def _action(self, action):
        self._commit_active()
        self.handler.submit((action, tuple(sorted(uid for uid in self._ticked
                             if not self._row_by_id.get(uid, {}).get('is_new')))))

    def UIe_select(self, sender, args):
        self._action('select')

    def UIe_show(self, sender, args):
        self._action('show')

    def UIe_isolate(self, sender, args):
        self._action('isolate')

    def UIe_section_box(self, sender, args):
        self._action('section_box')

    def UIe_retry(self, sender, args):
        self.handler.retry()

    def UIe_export(self, sender, args):
        if not self._guard_staged() or self._busy or self._pending or self._unresolved:
            return
        # Commit pending debounced search/filter changes before choosing rows.
        self._search_timer.Stop()
        self._refresh_grid()
        if not self._visible and not self._spatial_mode and not (getattr(self, '_schedule_mode', False) and self._schedule_info):
            return
        from Microsoft.Win32 import SaveFileDialog
        dialog = SaveFileDialog()
        dialog.Filter = 'Excel workbook (*.xlsx)|*.xlsx'
        dialog.DefaultExt = '.xlsx'
        dialog.AddExtension = True
        dialog.OverwritePrompt = True
        dialog.FileName = 'Data Link.xlsx'
        dialog.Title = 'Export visible rows after search and column filters (all ticks)'
        if dialog.ShowDialog(self):
            self.handler.submit(('export', dialog.FileName,
                                 tuple(logic.row_key(row) for row in self._visible), self._scope, self._mode))

    def UIe_import(self, sender, args):
        if not self._guard_staged() or self._busy or self._pending or self._unresolved:
            return
        from Microsoft.Win32 import OpenFileDialog
        dialog = OpenFileDialog()
        dialog.Filter = 'Excel workbook (*.xlsx)|*.xlsx'
        dialog.Title = 'Import Data Link workbook -- preview, then stage changes'
        dialog.CheckFileExists = True
        if dialog.ShowDialog(self):
            self.handler.submit(('import', dialog.FileName))

    def _open_import(self, data):
        if self.closed:
            return
        from dl_import import ImportPreviewWindow
        try:
            picker = ImportPreviewWindow(data['path'], data['previews'])
            self._import_preview = picker
            picker.Owner = self
            picker.ShowDialog()
            if picker.result is not None and not self.closed:
                # Import rows are resolved by UniqueId, even if they were not
                # loaded in the previous scope. Adopt only on Stage, never Cancel.
                self._specs = data['specs']
                self._spatial_mode = data['workbook']['meta'].get('spatial_mode', '')
                self._schedule_info = excel.schedule_context(data['workbook']['meta'])
                self._schedule_mode = bool(self._schedule_info)
                self._find_active = False
                self.UI_find_workspace.Visibility = Visibility.Collapsed
                self.UI_data_workspace.Visibility = Visibility.Visible
                if self._schedule_info:
                    self._schedule_uid = self._schedule_info['unique_id']
                self._syncing = True
                self.UI_tabs.SelectedIndex = 2 if self._schedule_mode else 1 if self._spatial_mode else 0
                self.UI_room_mode.SelectedIndex = 1 if self._spatial_mode == 'spaces' else 0
                self._syncing = False
                self._spatial_layout()
                imported_rows = data['rows'] + [rooms.staged_row(r, self._specs) for r in picker.result.get('creations', ())]
                self._columns = [logic.column_id(spec) for spec in self._specs if logic.column_id(spec) != logic.TYPE_COLUMN]
                self._choices, self._dropdowns = data['choices'], data['dropdowns']
                self._staged = values.StagedEdits(imported_rows, self._specs, self._choices)
                excel.stage_preview(picker.result, self._staged)
                self.handler.adopt_import(imported_rows,
                    [dict(spec, choices=self._choices.get(logic.column_id(spec), ())) for spec in self._specs],
                    data['workbook']['meta']['rows_mode'], self._spatial_mode, self._schedule_info)
                self._scope, self._mode = data['workbook']['meta']['scope'], data['workbook']['meta']['rows_mode']
                self._checked = set(row['category_id'] for row in data['rows'])
                self._syncing = True
                for value in ('model', 'view', 'selection'):
                    getattr(self, 'UI_scope_' + value).IsChecked = value == self._scope
                self.UI_rows_instances.IsChecked = self._mode == 'instances'
                self.UI_rows_types.IsChecked = self._mode == 'types'
                self._syncing = False
                self._filters.clear()
                self.UI_elements_search.Text = ''
                self._ticked.clear()
                self._set_rows(imported_rows)
                if self._spatial_mode:
                    self._room_filter_lists()
                if self._schedule_mode:
                    self._schedules = data.get('schedules', self._schedules)
                    self._render_schedules()
                    self._schedule_summary()
                self._render_tree()
                new_count = len(picker.result.get('creations', ()))
                self._message = u'Import: {0} cells / {1} new unplaced rows staged. Review, then press Apply.'.format(
                    len(self._staged.edits) - new_count, new_count)
                self._message += u' · {0} linked rows ignored (read-only)'.format(picker.result['counts'].get('linked_ignored', 0))
            else:
                self._message = u'Import cancelled; no edits staged'
        except Exception as ex:
            self._message = u'Import preview: {0}'.format(ex)
            self.handler._log()
        finally:
            self._reviewing = False
            self._import_preview = None
            self._update_controls()
            if self._refresh_after_idle and not self._staged.edits and not self.closed:
                self._refresh_after_idle = False
                self._request('load')

    def _profile_list(self):
        self._syncing = True
        try:
            self._profiles = profiles.list_profiles()
            self.UI_profiles.ItemsSource = [name for name, path in self._profiles]
            self.UI_profiles.SelectedIndex = -1
        except Exception as ex:
            self._message = u'Profiles: {0}'.format(ex)
        finally:
            self._syncing = False

    def UIe_profile_load(self, sender, args):
        if not self._ready or self._syncing or sender.SelectedIndex < 0:
            return
        if not self._guard_staged():
            self._syncing = True
            sender.SelectedIndex = -1
            self._syncing = False
            return
        try:
            profile, warnings = profiles.load_profile(self._profiles[sender.SelectedIndex][1])
            self._profile_pending = profile
            self._profile_warnings = warnings
            self._syncing = True
            self._scope, self._mode = profile['scope'], profile['rows_mode']
            self._include_links = profile.get('include_links', False)
            self._link_checked = set(profile.get('link_unique_ids', ()))
            self.UI_include_links.IsChecked = self._include_links
            for value in ('model', 'view', 'selection'):
                getattr(self, 'UI_scope_' + value).IsChecked = value == self._scope
            self.UI_rows_instances.IsChecked = self._mode == 'instances'
            self.UI_rows_types.IsChecked = self._mode == 'types'
            self._syncing = False
            self._checked = set(profile['category_ids'])
            self._columns = []
            self._filters.clear()
            self._ticked.clear()
            self._set_rows([])
            self.load_counts()
        except Exception as ex:
            self._syncing = False
            self._profile_pending = None
            self._message = u'Profile load failed: {0}'.format(ex)
            self._update_controls()

    def _apply_profile_result(self, kind):
        profile = self._profile_pending
        if kind == 'load' and self._checked:
            # Counts first, discovery second, then the final rows/value load.
            self._request('discover')
            return
        cats, columns, missing = profiles.apply_profile(profile, self._categories,
                                                        self._specs if kind == 'discover' else [])
        self._checked, self._columns = set(cats), columns
        self._profile_pending = None
        omissions = []
        for field in ('category_ids', 'column_ids'):
            if missing[field]:
                omissions.append(u'Missing {0}: {1}'.format(field.replace('_', ' '), u', '.join(missing[field])))
        self._profile_result_message = u' · '.join(self._profile_warnings + omissions) or u'Profile loaded'
        self._render_tree()
        self._request('load')

    def UIe_profile_save(self, sender, args):
        self._commit_active()
        self.UI_profile_name.Visibility = Visibility.Visible
        self._prompt_action, self._prompt_path = 'save', None
        self.UI_prompt_label.Text = 'Profile name'
        self.UI_profile_name.IsEnabled = True
        self.UI_profile_name.Text = ''
        self.UI_prompt_confirm.Content = 'Save profile'
        self.UI_profile_prompt.Visibility = Visibility.Visible
        self.UI_profile_name.Focus()

    def UIe_profile_delete(self, sender, args):
        self._commit_active()
        self.UI_profile_name.Visibility = Visibility.Visible
        index = self.UI_profiles.SelectedIndex
        if index < 0:
            self._message = u'Choose a profile to delete'
            self._update_controls()
            return
        self._prompt_action = 'delete'
        self._prompt_path = self._profiles[index][1]
        self.UI_profile_name.Text = self._profiles[index][0]
        self.UI_profile_name.IsEnabled = False
        self.UI_prompt_label.Text = 'Delete this profile?'
        self.UI_prompt_confirm.Content = 'Confirm delete'
        self.UI_profile_prompt.Visibility = Visibility.Visible

    def UIe_prompt_confirm(self, sender, args):
        self._commit_active()
        if self._prompt_action in ('clear', 'close'):
            closing = self._prompt_action == 'close'
            self._staged.clear()
            if any(row.get('is_new') for row in self._rows):
                self._set_rows([row for row in self._rows if not row.get('is_new')])
                self.handler.adopt_import(self._rows, self.handler._loaded_specs, self._mode,
                                          getattr(self, '_spatial_mode', ''))
            self._paint_edits()
            self.UI_profile_prompt.Visibility = Visibility.Collapsed
            self._prompt_action = None
            self._update_controls()
            if closing:
                self._allow_close = True
                self.Close()
            elif self._refresh_after_idle and not self._unresolved:
                self._refresh_after_idle = False
                self._request('load')
            return
        try:
            if self._prompt_action == 'delete':
                profiles.delete_profile(self._prompt_path)
                self._message = u'Profile deleted'
            else:
                name = self.UI_profile_name.Text.strip()
                if not name:
                    raise ValueError('Enter a profile name')
                path = os.path.join(profiles.profiles_dir(), profiles.safe_profile_filename(name) + '.json')
                if os.path.exists(path) and (self._prompt_action != 'overwrite' or self._prompt_path != path):
                    self._prompt_action, self._prompt_path = 'overwrite', path
                    self.UI_prompt_label.Text = 'Overwrite existing profile?'
                    self.UI_prompt_confirm.Content = 'Confirm overwrite'
                    return
                profile = {'version': 1, 'name': name, 'scope': self._scope, 'rows_mode': self._mode,
                           'category_ids': sorted(self._checked), 'column_ids': list(self._columns),
                           'include_links': getattr(self, '_include_links', False),
                           'link_unique_ids': sorted(getattr(self, '_link_checked', ()))}
                profiles.save_profile(profile, path)
                self._message = u'Profile saved'
            self.UI_profile_prompt.Visibility = Visibility.Collapsed
            self._profile_list()
        except Exception as ex:
            self._message = u'Profile: {0}'.format(ex)
        self._update_controls()

    def UIe_prompt_cancel(self, sender, args):
        self.UI_profile_prompt.Visibility = Visibility.Collapsed
        self._prompt_action, self._prompt_path = None, None

    def _guard_staged(self):
        self._commit_active()
        if self._staged.edits:
            self._message = u'Apply or clear staged edits before changing loaded data.'
            self._update_controls()
            return False
        return True

    def _commit_active(self):
        if self._editor is not None and not self._committing:
            self._committing = True
            try:
                grid = self.UI_elements_grid
                grid.CommitEdit(DataGridEditingUnit.Cell, True)
                grid.CommitEdit(DataGridEditingUnit.Row, True)
            finally:
                self._committing = False

    def _paint_edits(self):
        self._invalidate_find()
        for row in self._rows:
            uid = logic.row_key(row)
            item = self._display.get(row.get('_ui_key', uid))
            if item is None:
                continue
            for index, col in enumerate(self._fields):
                if col in logic.FIXED_FIELDS or col in ('source', 'status'):
                    continue
                key = (uid, col)
                edit = self._staged.edits.get(key)
                state = logic.cell_state(row, col)
                item['C' + str(index)] = (edit['text'] if edit else
                                          u'—' if state == 'absent' else logic.cell_text(row, col))
                item['S' + str(index)] = ('problem' if key in self._staged.problems else
                                          'staged' if edit or row.get('is_new') else state)
                cell = row.get('cells', {}).get(col, {})
                item['R' + str(index)] = (u'Linked element' if logic.is_linked(row) else self._staged.tooltip(uid, col) or cell.get('reason') or
                                          (u'Not on this element' if state == 'absent' else u''))

    def UIe_begin_edit(self, sender, args):
        uid = args.Row.Item['Key']
        col = self._grid_keys.get(args.Column)
        cell = self._row_by_id.get(uid, {}).get('cells', {}).get(col)
        args.Cancel = logic.is_linked(self._row_by_id.get(uid, {})) or not bool(cell and cell.get('editable'))

    def _find_editor(self, root):
        if isinstance(root, (TextBox, ComboBox)):
            return root
        for index in range(VisualTreeHelper.GetChildrenCount(root)):
            found = self._find_editor(VisualTreeHelper.GetChild(root, index))
            if found is not None:
                return found
        return None

    def UIe_prepare_edit(self, sender, args):
        editor = self._find_editor(args.EditingElement)
        if editor is None:
            return
        uid, col = args.Row.Item['Key'], self._grid_keys[args.Column]
        if isinstance(editor, ComboBox):
            # ItemsSource can reset Text; restore staged/display text afterwards.
            typed = editor.Text
            choices = (self._row_by_id[uid]['cells'][col].get('choices', ()) if col == logic.TYPE_COLUMN
                       else self._choices.get(col, ()))
            editor.ItemsSource = [name for name, cid in choices]
            editor.Text = typed
        self._editor = (uid, col, editor)
        editor.Focus()
        if isinstance(editor, TextBox):
            editor.SelectAll()

    def UIe_end_edit(self, sender, args):
        current = self._editor
        self._editor = None
        if current is not None and args.EditAction == DataGridEditAction.Commit:
            uid, col, editor = current
            self._staged.stage(uid, col, editor.Text)
            self._paint_edits()
            self._update_controls()

    def UIe_grid_focus_lost(self, sender, args):
        if self._editor is not None:
            editor = self._editor[2]
            if isinstance(editor, ComboBox) and editor.IsDropDownOpen:
                return
        if self._ready and not sender.IsKeyboardFocusWithin:
            self._commit_active()

    def UIe_grid_text(self, sender, args):
        # Template columns do not start editing on typing without this hook.
        sender.BeginEdit(args)

    def UIe_grid_key(self, sender, args):
        if args.Key != Key.V or not (Keyboard.Modifiers & ModifierKeys.Control):
            return
        args.Handled = True
        current = sender.CurrentCell
        col = self._grid_keys.get(current.Column)
        if (col not in self._fields or col in logic.FIXED_FIELDS or col in ('source', 'status')) or current.Item is None:
            return
        uid = current.Item['Key']
        self._commit_active()
        try:
            clipboard = Clipboard.GetText()
            if '\t' in clipboard:
                self._message = u'Paste one column at a time.'
            elif clipboard:
                lines = clipboard.replace('\r\n', '\n').replace('\r', '\n').split('\n')
                self._message = self._staged.paste_column(self._visible, uid, col, lines)
                self._paint_edits()
        except Exception as ex:
            self._message = u'Clipboard: {0}'.format(ex)
        self._update_controls()

    def UIe_clear(self, sender, args):
        self._commit_active()
        if self._staged.edits:
            self._discard_prompt('clear')

    def _discard_prompt(self, action):
        if getattr(self, '_find_active', False):
            # The existing discard prompt lives above the source grid.
            self.UI_tabs.SelectedIndex = 2 if self._schedule_mode else 1 if self._spatial_mode else 0
        self._prompt_action = action
        self.UI_prompt_label.Text = u'Discard {0} staged cells{1}?'.format(
            len(self._staged.edits), u' and close' if action == 'close' else u'')
        self.UI_profile_name.Visibility = Visibility.Collapsed
        self.UI_prompt_confirm.Content = 'Discard and close' if action == 'close' else 'Clear edits'
        self.UI_profile_prompt.Visibility = Visibility.Visible

    def UIe_closing(self, sender, args):
        if self._allow_close:
            return
        self._commit_active()
        if self._busy or self._pending:
            args.Cancel = True
            self._message = u'Wait for the queued Revit operation before closing.'
            self._update_controls()
        elif self._staged.edits:
            args.Cancel = True
            self._discard_prompt('close')

    def UIe_apply(self, sender, args):
        self._commit_active()
        if self._staged.edits and not self._staged.problems and not (self._busy or self._pending or self._unresolved):
            self.UI_profile_prompt.Visibility = Visibility.Collapsed
            self.handler.submit(('apply', self._staged.payload()))

    def _receive_apply(self, data):
        self._message = data['message']
        if data['report']['unresolved'] or data.get('refresh_failed'):
            self._unresolved = True
            return
        previous = dict(self._staged.edits)
        fresh = dict((row.get('previous_unique_id', logic.row_key(row)), row) for row in data['rows'])
        rows = [fresh.get(logic.row_key(row), row) for row in self._rows]
        replacements = data['report'].get('replacements', {})
        if replacements:
            self._ticked = set(replacements.get(uid, uid) for uid in self._ticked)
        self._choices, self._dropdowns = data['choices'], data['dropdowns']
        self._staged = values.StagedEdits(rows, self._specs, self._choices)
        for cell in data['report']['cells']:
            key = (cell['unique_id'], cell['column_id'])
            if cell['status'] == 'committed' or cell['reason'] == 'Already matches':
                continue
            if key in previous:
                if key[1] == 'create|instance':
                    self._staged.stage_new(json.loads(previous[key]['text']))
                    self._staged.external_problems[key] = cell['reason']
                    continue
                target_key = (replacements.get(key[0], key[0]), key[1])
                self._staged.stage(target_key[0], target_key[1], previous[key]['text'])
                if target_key in self._staged.edits:
                    self._staged.external_problems[target_key] = cell['reason']
        self._staged.validate()
        self._set_rows(rows)
        if getattr(self, '_spatial_mode', ''):
            self._room_filter_lists()

    def UIe_key(self, sender, args):
        if args.Key == Key.Escape:
            self.UI_elements_grid.CancelEdit(DataGridEditingUnit.Cell)
            self._editor = None
            args.Handled = True

    def UIe_lifetime_tick(self, sender, args):
        generation = envvars.get_pyrevit_env_var(envvars.SESSIONUUID_ENVVAR)
        if generation != self.generation:
            self.close_for_context(u'pyRevit Reload — Data Link closed')

    def close_for_context(self, message):
        self._message = message
        self._allow_close = True  # Mandatory lifecycle close; never delay a document switch.
        self._update_controls()
        if self._import_preview is not None:
            self._import_preview.Close()
        self.Close()

    def UIe_closed(self, sender, args):
        if self.closed:
            return
        self.closed = True
        self._search_timer.Stop()
        self._lifetime_timer.Stop()
        self._search_timer.Tick -= self.UIe_search_tick
        self._lifetime_timer.Tick -= self.UIe_lifetime_tick
        self.Closed -= self.UIe_closed
        self.Closing -= self.UIe_closing
        if self._tick_wired:
            self.UI_elements_grid.RemoveHandler(ToggleButton.ClickEvent, self._tick_delegate)
        self._header_tick.Click -= self.UIe_tick_all
        self.handler.dispose()
        dl_session.release(AppDomain.CurrentDomain, self)
        self._rows, self._specs, self._categories = [], [], []
        self.UI_elements_grid.ItemsSource = None
