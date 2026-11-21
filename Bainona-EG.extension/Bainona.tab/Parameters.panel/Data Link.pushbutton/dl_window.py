# -*- coding: utf-8 -*-
"""Modeless P1a UI over detached dictionaries; no Revit imports or API reads."""
import os
from pyrevit import script  # Must precede wpf.
from pyrevit.coreutils import envvars
import wpf
import clr
clr.AddReference('System.Data')
from System import AppDomain, Boolean, String, TimeSpan
from System.Data import DataTable
from System.ComponentModel import ListSortDirection
from System.Windows import Visibility, Thickness, RoutedEventHandler, TextTrimming
from System.Windows.Controls import (CheckBox, TextBlock, TreeViewItem,
                                    DataGridTextColumn, DataGridTemplateColumn)
from System.Windows.Controls.Primitives import ToggleButton
from System.Windows.Data import Binding
from System.Windows.Input import Key, Keyboard, ModifierKeys
from System.Windows.Markup import XamlReader
from System.Windows.Threading import DispatcherTimer

from bainona.wpf import OABaseWindow
from bainona import data_link_logic as logic
from bainona import data_link_profiles as profiles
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
        self._categories, self._rows, self._specs = [], [], []
        self._checked, self._ticked = set(), set()
        self._columns, self._visible = [], []
        self._filters, self._view, self._row_by_id = {}, {}, {}
        self._table, self._display = None, {}
        self._anchor, self._sort = None, None
        self._descending = False
        self._busy = self._pending = self._unresolved = False
        self._message = u''
        self._selection_empty = False
        self._profile_pending = None
        self._profile_warnings = []
        self._profile_result_message = None
        self._columns_requested = False
        self._refresh_after_idle = False
        self._prompt_action, self._prompt_path = None, None
        self._profiles = []
        self._syncing = False
        wpf.LoadComponent(self, os.path.join(os.path.dirname(__file__), 'DataLinkUI.xaml'))
        OABaseWindow.__init__(self)
        self.UI_project.Text = u'Project: {0} · Read-only'.format(handler.title)
        self.UI_scope_selection.IsChecked = self._scope == 'selection'
        self.UI_scope_model.IsChecked = self._scope == 'model'
        self._search_timer = DispatcherTimer()
        self._search_timer.Interval = TimeSpan.FromMilliseconds(250)
        self._search_timer.Tick += self.UIe_search_tick
        self._lifetime_timer = DispatcherTimer()
        self._lifetime_timer.Interval = TimeSpan.FromMilliseconds(500)
        self._lifetime_timer.Tick += self.UIe_lifetime_tick
        self.Closed += self.UIe_closed
        self._ready = True
        self._lifetime_timer.Start()
        self._profile_list()
        self._build_columns()
        self._update_controls()

    def _request(self, action, categories=None):
        self.handler.submit((action, self._scope, self._mode,
                             tuple(sorted(self._checked) if categories is None else categories),
                             tuple(self._columns)))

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
            if self._refresh_after_idle and not self._pending and not self._unresolved:
                self._refresh_after_idle = False
                self._request('load')
                return
        elif kind == 'view_changed':
            # The event handler only signals. All refresh reads go to Execute.
            if self._busy or self._pending:
                self._refresh_after_idle = True
            else:
                self._request('load')
            return
        elif kind in ('load', 'discover'):
            self._categories = data['categories']
            self._view = data['view']
            self._selection_empty = data['selection_empty']
            self._checked.intersection_update(item['id'] for item in self._categories)
            if not data['counts_only']:
                self._specs = data['specs']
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
                self._set_rows(data['rows'], resolve_columns=not data['counts_only'])
                errors = sum(1 for row in self._rows if row.get('error'))
                self._message = self._profile_result_message or (u'{0} unreadable rows'.format(errors) if errors else u'')
                self._profile_result_message = None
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
        tick.Width = 34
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
        self._fields = list(logic.FIXED_FIELDS) + self._columns
        labels = ['Element ID', 'Category', 'Family', 'Type']
        labels += [logic.spec_label(spec) for spec in logic.order_specs(self._specs, self._columns)]
        # Unknown profile columns are removed before reaching this point.
        for index, key in enumerate(self._fields):
            if index < 4:
                col = DataGridTextColumn()
                col.Binding = Binding('C{0}'.format(index))
                col.ElementStyle = self.FindResource('MonoCell' if index == 0 else 'CellText')
            else:
                col = DataGridTemplateColumn()
                col.CellTemplate = XamlReader.Parse('''<DataTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"><Border Padding="6,0" Margin="-6,-2" Height="36" ToolTip="{Binding R%d}"><Border.Style><Style TargetType="Border"><Setter Property="TextElement.Foreground" Value="{DynamicResource TextPrimary}"/><Style.Triggers><DataTrigger Binding="{Binding S%d}" Value="readonly"><Setter Property="Background" Value="{DynamicResource BgAlt}"/><Setter Property="TextElement.Foreground" Value="{DynamicResource TextMuted}"/></DataTrigger><DataTrigger Binding="{Binding S%d}" Value="absent"><Setter Property="TextElement.Foreground" Value="{DynamicResource TextMuted}"/></DataTrigger></Style.Triggers></Style></Border.Style><TextBlock Text="{Binding C%d}" VerticalAlignment="Center" TextTrimming="CharacterEllipsis"/></Border></DataTemplate>''' % (index, index, index, index))
            col.Header = labels[index] if index < len(labels) else key
            col.SortMemberPath = key
            col.IsReadOnly = True
            col.Width = 100 if index == 0 else 170
            self._grid_keys[col] = key
            grid.Columns.Add(col)
        self._syncing = True
        self.UI_filter_column.ItemsSource = labels
        self.UI_filter_column.SelectedIndex = -1
        self.UI_filter_value.ItemsSource = []
        self._syncing = False

    def _set_rows(self, rows, resolve_columns=False):
        self._rows = rows
        self._row_by_id = dict((row['unique_id'], row) for row in rows if row['unique_id'])
        self._ticked.intersection_update(self._row_by_id)
        available = set(logic.column_id(spec) for spec in self._specs)
        if resolve_columns:
            self._columns = [key for key in self._columns if key in available]
        self._filters = dict((key, value) for key, value in self._filters.items()
                             if key in logic.FIXED_FIELDS or key in self._columns)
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
            key = row['unique_id'] or 'error:{0}'.format(ordinal)
            row['_ui_key'] = key
            values = [key, key in self._ticked, bool(row['unique_id']) and not row.get('error')]
            for column in self._fields:
                state = logic.cell_state(row, column)
                cell = row.get('cells', {}).get(column, {})
                reason = (u'Not on this element' if state == 'absent' else
                          cell.get('reason') or u'Editing arrives in the next update')
                values.extend([u'—' if state == 'absent' else logic.cell_text(row, column), state, reason])
            table.Rows.Add(*values)
        table.EndLoadData()
        self._table = table
        self._display = dict((item['Key'], item) for item in table.DefaultView)
        self._refresh_grid()

    def _refresh_grid(self):
        self._visible = logic.search_rows(self._rows, self.UI_elements_search.Text, self._columns)
        self._visible = logic.filter_rows(self._visible, self._filters)
        if self._sort:
            self._visible = logic.sort_rows(self._visible, self._sort, self._descending)
        self.UI_elements_grid.ItemsSource = [self._display[row['_ui_key']] for row in self._visible]
        self.UI_empty.Visibility = Visibility.Collapsed if self._visible else Visibility.Visible
        self.UI_empty.Text = (u'Nothing is selected in Revit' if self._selection_empty else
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

    def _update_controls(self):
        if not self._ready or self.closed:
            return
        locked = self._busy or self._pending or self._unresolved
        for control in (self.UI_scope_panel, self.UI_toolbar, self.UI_elements_grid):
            control.IsEnabled = not locked
        self.UI_columns.IsEnabled = bool(self._checked) and not locked
        self.UI_retry.Visibility = Visibility.Visible if self._pending and not self._busy else Visibility.Collapsed
        selected = [self._row_by_id[uid] for uid in self._ticked if uid in self._row_by_id]
        caps = logic.capabilities(selected, self._view)
        for action in ('select', 'show', 'isolate', 'section_box'):
            button = getattr(self, 'UI_' + action)
            enabled, reason = caps[action]
            button.IsEnabled = enabled and not locked
            button.ToolTip = u'Working…' if locked else reason or action.replace('_', ' ').title() + ' ticked elements'
        visible = [row['unique_id'] for row in self._visible if row['unique_id'] and not row.get('error')]
        ticked = sum(1 for uid in visible if uid in self._ticked)
        self._header_tick.IsChecked = None if 0 < ticked < len(visible) else bool(visible) and ticked == len(visible)
        counts = logic.status_text(len(self._rows), len(self._visible), len(self._ticked))
        self.UI_status.Text = counts + (u' · {0}'.format(self._message) if self._message else u'')

    def UIe_scope(self, sender, args):
        if not self._ready or self._syncing:
            return
        self._scope = 'selection' if self.UI_scope_selection.IsChecked else 'view' if self.UI_scope_view.IsChecked else 'model'
        self._mode = 'types' if self.UI_rows_types.IsChecked else 'instances'
        self._ticked.clear()
        self._filters.clear()
        self._set_rows([])
        self.load_counts()

    def UIe_category_tick(self, sender, args):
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
        self._columns_requested = True
        self._request('discover')

    def _open_columns(self):
        if self.closed:
            return
        picker = ColumnsWindow(self._specs, self._columns)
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
        ids = [row['unique_id'] for row in self._visible if row['unique_id'] and not row.get('error')]
        targets = logic.tick_range(ids, self._anchor, uid) if use_range else [uid]
        self._tick(targets, uid not in self._ticked)
        self._anchor = uid
        args.Handled = True

    def _tick(self, ids, checked):
        for uid in ids:
            if checked:
                self._ticked.add(uid)
            else:
                self._ticked.discard(uid)
            if uid in self._display:
                self._display[uid]['Ticked'] = checked
        self._update_controls()

    def UIe_tick_all(self, sender, args):
        self._tick([row['unique_id'] for row in self._visible
                    if row['unique_id'] and not row.get('error')], bool(sender.IsChecked))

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
        self._refresh_grid()

    def _action(self, action):
        self.handler.submit((action, tuple(sorted(self._ticked))))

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
        try:
            profile, warnings = profiles.load_profile(self._profiles[sender.SelectedIndex][1])
            self._profile_pending = profile
            self._profile_warnings = warnings
            self._syncing = True
            self._scope, self._mode = profile['scope'], profile['rows_mode']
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
        self._prompt_action, self._prompt_path = 'save', None
        self.UI_prompt_label.Text = 'Profile name'
        self.UI_profile_name.IsEnabled = True
        self.UI_profile_name.Text = ''
        self.UI_prompt_confirm.Content = 'Save profile'
        self.UI_profile_prompt.Visibility = Visibility.Visible
        self.UI_profile_name.Focus()

    def UIe_profile_delete(self, sender, args):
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
                           'category_ids': sorted(self._checked), 'column_ids': list(self._columns)}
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

    def UIe_key(self, sender, args):
        if args.Key == Key.Escape:
            args.Handled = True

    def UIe_lifetime_tick(self, sender, args):
        generation = envvars.get_pyrevit_env_var(envvars.SESSIONUUID_ENVVAR)
        if generation != self.generation:
            self.close_for_context(u'pyRevit Reload — Data Link closed')

    def close_for_context(self, message):
        self._message = message
        self._update_controls()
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
        if self._tick_wired:
            self.UI_elements_grid.RemoveHandler(ToggleButton.ClickEvent, self._tick_delegate)
        self._header_tick.Click -= self.UIe_tick_all
        self.handler.dispose()
        dl_session.release(AppDomain.CurrentDomain, self)
        self._rows, self._specs, self._categories = [], [], []
        self.UI_elements_grid.ItemsSource = None
