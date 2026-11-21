# -*- coding: utf-8 -*-
"""Smart Filter modeless UI over detached dictionaries; no Revit API writes.

Handles rule building (rules and groups, and/or logic), categories tree,
results data grid, inline selection set naming, hide in views sub-dialog,
and rule-set profiles.
"""
from collections import defaultdict
import os

from pyrevit import script  # Must precede wpf.
from pyrevit.coreutils import envvars
import wpf
import clr
clr.AddReference('System.Data')
from System import AppDomain, Boolean, String, TimeSpan
from System.Collections.ObjectModel import ObservableCollection
from System.ComponentModel import ListSortDirection
from System.Data import DataTable
from System.Windows import Visibility, Thickness, RoutedEventHandler, TextTrimming
from System.Windows.Controls import (Border, Button, CheckBox, ComboBox, DockPanel,
                                    Grid, Orientation, RadioButton, ScrollViewer,
                                    StackPanel, TextBlock, TextBox, TreeViewItem,
                                    DataGridTextColumn, DataGridTemplateColumn)
from System.Windows.Controls.Primitives import ToggleButton
from System.Windows.Data import Binding
from System.Windows.Input import Key, Keyboard, ModifierKeys
from System.Windows.Markup import XamlReader
from System.Windows.Threading import DispatcherTimer

from bainona.wpf import OABaseWindow
from bainona import data_link_logic as dl_logic
from bainona import smart_filter_logic as sf_logic
import sf_session

try:
    unicode
except NameError:
    unicode = str


def _text(val):
    return u'' if val is None else unicode(val)


# =============================================================================
# HIDE IN VIEWS SUB-DIALOG
# =============================================================================

class ViewRowItem(object):
    def __init__(self, data):
        self.Id = data.get('id', '')
        self.Name = data.get('name', '')
        self.ViewType = data.get('view_type', '')
        self.HasTemplate = data.get('has_template', False)
        self.TemplateName = data.get('template_name', '')
        self.TemplateDisplay = self.TemplateName if self.HasTemplate else u'—'
        self.IsSameKind = data.get('is_same_kind', True)
        self.IsSelected = False


class HideInViewsWindow(OABaseWindow):
    def __init__(self, handler, unique_ids, views_data, active_type):
        self.handler = handler
        self.unique_ids = unique_ids
        self._all_views = [ViewRowItem(vd) for vd in views_data]
        self._visible_views = list(self._all_views)
        self._collection = ObservableCollection[ViewRowItem]()
        self._active_type = active_type
        wpf.LoadComponent(self, os.path.join(os.path.dirname(__file__), 'HideInViewsUI.xaml'))
        OABaseWindow.__init__(self)

        # Populate View Types filter
        types = sorted(list(set(v.ViewType for v in self._all_views if v.ViewType)))
        self.UI_view_type_filter.ItemsSource = [u'All View Types'] + types
        self.UI_view_type_filter.SelectedIndex = 0

        self.UI_views_grid.ItemsSource = self._collection
        self._rebuild_collection()

    def _rebuild_collection(self):
        query = _text(self.UI_view_search.Text).strip().lower()
        sel_type_idx = self.UI_view_type_filter.SelectedIndex
        sel_type = self.UI_view_type_filter.SelectedItem if sel_type_idx > 0 else None

        self._visible_views = []
        for v in self._all_views:
            if query and query not in v.Name.lower():
                continue
            if sel_type and v.ViewType != sel_type:
                continue
            self._visible_views.append(v)

        self._collection.Clear()
        for v in self._visible_views:
            self._collection.Add(v)

        selected_count = sum(1 for v in self._visible_views if v.IsSelected)
        self.UI_views_count.Text = u'{0} of {1} views selected'.format(selected_count, len(self._visible_views))

    def UIe_view_search_changed(self, sender, args):
        self.UI_view_search_hint.Visibility = Visibility.Collapsed if self.UI_view_search.Text else Visibility.Visible
        self._rebuild_collection()

    def UIe_view_type_changed(self, sender, args):
        self._rebuild_collection()

    def UIe_tick_all_views(self, sender, args):
        checked = bool(sender.IsChecked)
        for v in self._visible_views:
            v.IsSelected = checked
        self._rebuild_collection()

    def UIe_header_drag(self, sender, args):
        if args.LeftButton == 1:
            self.DragMove()

    def UIe_key(self, sender, args):
        if args.Key == Key.Escape:
            self.Close()

    def UIe_close(self, sender, args):
        self.Close()

    def UIe_hide_elements(self, sender, args):
        selected_ids = [v.Id for v in self._all_views if v.IsSelected]
        if not selected_ids:
            self.UI_hide_status.Text = u'Please tick at least one view'
            return
        self.handler.submit(('hide_in_views', self.unique_ids, selected_ids, 'hide'))
        self.Close()

    def UIe_unhide_elements(self, sender, args):
        selected_ids = [v.Id for v in self._all_views if v.IsSelected]
        if not selected_ids:
            self.UI_hide_status.Text = u'Please tick at least one view'
            return
        self.handler.submit(('hide_in_views', self.unique_ids, selected_ids, 'unhide'))
        self.Close()


# =============================================================================
# RULE ROW AND GROUP CONTROLS (WPF DYNAMIC BUILDING)
# =============================================================================

class RuleRowControl(object):
    def __init__(self, window, parent_container, col_id=None, op=None, val=None):
        self.window = window
        self.parent_container = parent_container

        self.border = Border()
        self.border.Background = window.FindResource('BgCard')
        self.border.BorderBrush = window.FindResource('BorderLight')
        self.border.BorderThickness = Thickness(1)
        self.border.CornerRadius = System.Windows.CornerRadius(2)
        self.border.Margin = Thickness(0, 0, 0, 4)
        self.border.Padding = Thickness(6, 4, 6, 4)

        grid = Grid()
        grid.ColumnDefinitions.Add(System.Windows.Controls.ColumnDefinition())
        grid.ColumnDefinitions[0].Width = System.Windows.GridLength(260)

        grid.ColumnDefinitions.Add(System.Windows.Controls.ColumnDefinition())
        grid.ColumnDefinitions[1].Width = System.Windows.GridLength(150)

        grid.ColumnDefinitions.Add(System.Windows.Controls.ColumnDefinition())
        grid.ColumnDefinitions[2].Width = System.Windows.GridLength(1, System.Windows.GridUnitType.Star)

        grid.ColumnDefinitions.Add(System.Windows.Controls.ColumnDefinition())
        grid.ColumnDefinitions[3].Width = System.Windows.GridLength(34)

        # 1. Column ComboBox
        self.cb_column = ComboBox()
        self.cb_column.Height = 28
        self.cb_column.Margin = Thickness(0, 0, 6, 0)
        self.cb_column.ToolTip = u'Parameter or field'
        self.cb_column.SelectionChanged += self._on_column_changed
        Grid.SetColumn(self.cb_column, 0)
        grid.Children.Add(self.cb_column)

        # 2. Operator ComboBox
        self.cb_operator = ComboBox()
        self.cb_operator.Height = 28
        self.cb_operator.Margin = Thickness(0, 0, 6, 0)
        self.cb_operator.ToolTip = u'Comparison operator'
        self.cb_operator.SelectionChanged += self._on_operator_changed
        Grid.SetColumn(self.cb_operator, 1)
        grid.Children.Add(self.cb_operator)

        # 3. Value ComboBox (editable)
        self.cb_value = ComboBox()
        self.cb_value.Height = 28
        self.cb_value.IsEditable = True
        self.cb_value.Margin = Thickness(0, 0, 6, 0)
        self.cb_value.ToolTip = u'Filter value (type or select existing value)'
        Grid.SetColumn(self.cb_value, 2)
        grid.Children.Add(self.cb_value)

        # 4. Remove Button
        self.btn_remove = Button()
        self.btn_remove.Content = u'✕'
        self.btn_remove.Width = 26
        self.btn_remove.Height = 26
        self.btn_remove.Padding = Thickness(0)
        self.btn_remove.Style = window.FindResource('BrandSecondaryButton')
        self.btn_remove.ToolTip = u'Remove rule'
        self.btn_remove.Click += self._on_remove_clicked
        Grid.SetColumn(self.btn_remove, 3)
        grid.Children.Add(self.btn_remove)

        self.border.Child = grid
        self.element = self.border

        self._specs_map = {}
        self.populate_columns()

        if col_id:
            self.set_column(col_id)
        if op:
            self.cb_operator.SelectedItem = op
        if val is not None:
            self.cb_value.Text = _text(val)

    def populate_columns(self):
        current_col = self.get_column_id()
        items = []
        self._specs_map = {}

        # Fixed fields first
        for f in dl_logic.FIXED_FIELDS:
            label = f.replace('_', ' ').title()
            items.append((label, f, None))
            self._specs_map[f] = None

        # Discovered specs
        for spec in self.window._specs:
            cid = dl_logic.column_id(spec)
            label = dl_logic.spec_label(spec)
            items.append((label, cid, spec))
            self._specs_map[cid] = spec

        items.sort(key=lambda item: item[0].lower())
        self._items = items

        self.cb_column.ItemsSource = [item[0] for item in items]
        if current_col:
            self.set_column(current_col)
        elif items:
            self.cb_column.SelectedIndex = 0

    def set_column(self, col_id):
        for idx, item in enumerate(getattr(self, '_items', [])):
            if item[1] == col_id:
                self.cb_column.SelectedIndex = idx
                return

    def get_column_id(self):
        idx = self.cb_column.SelectedIndex
        if idx >= 0 and idx < len(getattr(self, '_items', [])):
            return self._items[idx][1]
        return None

    def get_spec(self):
        cid = self.get_column_id()
        return self._specs_map.get(cid)

    def _on_column_changed(self, sender, args):
        spec = self.get_spec()
        st = sf_logic.spec_storage_type(spec)
        ops = sf_logic.operators_for_storage(st)

        prev_op = self.cb_operator.SelectedItem
        self.cb_operator.ItemsSource = ops
        if prev_op in ops:
            self.cb_operator.SelectedItem = prev_op
        elif ops:
            self.cb_operator.SelectedIndex = 0

        self._update_values()

    def _on_operator_changed(self, sender, args):
        op = self.cb_operator.SelectedItem
        if op in sf_logic.NO_VALUE_OPERATORS:
            self.cb_value.IsEnabled = False
            self.cb_value.Text = u''
        else:
            self.cb_value.IsEnabled = True

    def _update_values(self):
        cid = self.get_column_id()
        if not cid:
            return
        distinct = self.window._distinct_values.get(cid, [])
        self.cb_value.ItemsSource = distinct

    def _on_remove_clicked(self, sender, args):
        self.parent_container.Children.Remove(self.border)
        self.window._on_rules_changed()

    def serialize(self):
        cid = self.get_column_id()
        op = self.cb_operator.SelectedItem
        val = self.cb_value.Text
        if not cid or not op:
            return None
        return {
            'column_id': cid,
            'operator': op,
            'value': val
        }


class GroupControl(object):
    def __init__(self, window, parent_container, join='and'):
        self.window = window
        self.parent_container = parent_container

        self.border = Border()
        self.border.Background = window.FindResource('BgAlt')
        self.border.BorderBrush = window.FindResource('BorderMedium')
        self.border.BorderThickness = Thickness(1)
        self.border.CornerRadius = System.Windows.CornerRadius(3)
        self.border.Margin = Thickness(0, 0, 0, 8)
        self.border.Padding = Thickness(8, 6, 8, 6)

        root = StackPanel()

        # Group Header
        header = DockPanel()
        header.Margin = Thickness(0, 0, 0, 6)

        right_stack = StackPanel()
        right_stack.Orientation = Orientation.Horizontal
        DockPanel.SetDock(right_stack, System.Windows.Controls.Dock.Right)

        self.btn_add_rule = Button()
        self.btn_add_rule.Content = u'+ Add rule'
        self.btn_add_rule.Height = 24
        self.btn_add_rule.Padding = Thickness(8, 0, 8, 0)
        self.btn_add_rule.Margin = Thickness(0, 0, 6, 0)
        self.btn_add_rule.Style = window.FindResource('BrandSecondaryButton')
        self.btn_add_rule.Click += self._on_add_rule_clicked
        right_stack.Children.Add(self.btn_add_rule)

        self.btn_remove = Button()
        self.btn_remove.Content = u'✕'
        self.btn_remove.Width = 24
        self.btn_remove.Height = 24
        self.btn_remove.Padding = Thickness(0)
        self.btn_remove.Style = window.FindResource('BrandSecondaryButton')
        self.btn_remove.ToolTip = u'Remove group'
        self.btn_remove.Click += self._on_remove_group_clicked
        right_stack.Children.Add(self.btn_remove)

        header.Children.Add(right_stack)

        left_stack = StackPanel()
        left_stack.Orientation = Orientation.Horizontal
        left_stack.VerticalAlignment = System.Windows.VerticalAlignment.Center

        lbl = TextBlock()
        lbl.Text = u'GROUP MATCH:'
        lbl.Style = window.FindResource('OASectionHeading')
        lbl.VerticalAlignment = System.Windows.VerticalAlignment.Center
        lbl.Margin = Thickness(0, 0, 8, 0)
        left_stack.Children.Add(lbl)

        self.rb_and = RadioButton()
        self.rb_and.Content = u'ALL (AND)'
        self.rb_and.GroupName = 'GrpJoin_' + str(id(self))
        self.rb_and.IsChecked = join != 'or'
        self.rb_and.Margin = Thickness(0, 0, 8, 0)
        self.rb_and.VerticalAlignment = System.Windows.VerticalAlignment.Center
        left_stack.Children.Add(self.rb_and)

        self.rb_or = RadioButton()
        self.rb_or.Content = u'ANY (OR)'
        self.rb_or.GroupName = self.rb_and.GroupName
        self.rb_or.IsChecked = join == 'or'
        self.rb_or.VerticalAlignment = System.Windows.VerticalAlignment.Center
        left_stack.Children.Add(self.rb_or)

        header.Children.Add(left_stack)
        root.Children.Add(header)

        # Rules container inside group
        self.items_panel = StackPanel()
        root.Children.Add(self.items_panel)

        self.border.Child = root
        self.element = self.border
        self.rules = []

    def _on_add_rule_clicked(self, sender, args):
        self.add_rule()

    def add_rule(self, col_id=None, op=None, val=None):
        rule = RuleRowControl(self.window, self.items_panel, col_id, op, val)
        self.rules.append(rule)
        self.items_panel.Children.Add(rule.element)
        self.window._on_rules_changed()
        return rule

    def _on_remove_group_clicked(self, sender, args):
        self.parent_container.Children.Remove(self.border)
        self.window._on_rules_changed()

    def populate_columns(self):
        for child in list(self.items_panel.Children):
            # Find matching RuleRowControl
            for r in self.rules:
                if r.border is child:
                    r.populate_columns()

    def serialize(self):
        join_str = 'or' if self.rb_or.IsChecked else 'and'
        items = []
        for child in self.items_panel.Children:
            for r in self.rules:
                if r.border is child:
                    s = r.serialize()
                    if s:
                        items.append(s)
                    break
        if not items:
            return None
        return {'join': join_str, 'items': items}


# =============================================================================
# SMART FILTER MAIN WINDOW
# =============================================================================

class SmartFilterWindow(OABaseWindow):
    def __init__(self, handler, generation):
        self._ready = False
        self.closed = False
        self.generation = generation
        self.handler = handler
        self._scope = handler.initial_scope
        self._categories, self._rows, self._specs = [], [], []
        self._specs_by_col = {}
        self._checked_categories = set()
        self._ticked = set()
        self._row_by_id = {}
        self._distinct_values = defaultdict(list)
        self._used_columns = []
        self._table = None
        self._display = {}
        self._anchor, self._sort = None, None
        self._descending = False
        self._busy = self._pending = self._unresolved = False
        self._message = u''
        self._syncing = False
        self._search_query = u''
        self._rule_controls = []
        self._ruleset_pending = None
        self._rulesets = []

        wpf.LoadComponent(self, os.path.join(os.path.dirname(__file__), 'SmartFilterUI.xaml'))
        OABaseWindow.__init__(self)

        self.UI_project.Text = u'Project: {0} · Modeless rule-based filter'.format(handler.title)
        self.UI_scope_selection.IsChecked = self._scope == 'selection'
        self.UI_scope_view.IsChecked = self._scope == 'view'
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

        self._init_rules_container()
        self._list_saved_rulesets()
        self._build_results_grid()
        self._update_controls()

    def _init_rules_container(self):
        # Start with one default empty rule
        self.add_rule()

    def load_counts(self):
        self.handler.submit(('load_counts', self._scope))

    def _request_discover(self):
        if self._checked_categories:
            self.handler.submit(('discover', self._scope, tuple(sorted(self._checked_categories))))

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
        elif kind == 'view_changed':
            self.load_counts()
            return
        elif kind == 'load_counts':
            self._categories = data['categories']
            self._checked_categories.intersection_update(item['id'] for item in self._categories)
            self._render_tree()
            self._request_discover()
        elif kind == 'discover':
            self._specs = data.get('specs', [])
            self._specs_by_col = dict((dl_logic.column_id(s), s) for s in self._specs)
            self._populate_all_rule_columns()
            self._update_controls()
            if self._ruleset_pending:
                self._apply_loaded_ruleset(self._ruleset_pending)
                self._ruleset_pending = None
        elif kind == 'run':
            problems = data.get('problems', [])
            if problems:
                self._message = u'Problems: ' + u'; '.join(problems)
            else:
                self._rows = data.get('rows', [])
                self._used_columns = data.get('used_columns', [])
                self._specs = data.get('specs', self._specs)
                self._specs_by_col = dict((dl_logic.column_id(s), s) for s in self._specs)
                self._row_by_id = dict((r['unique_id'], r) for r in self._rows if r.get('unique_id'))
                self._ticked.clear()

                # Calculate distinct values
                self._cache_distinct_values()
                self._build_results_grid()
                self._load_table_data()

                matched = data.get('matched_count', len(self._rows))
                total = data.get('total_count', len(self._rows))
                self.UI_match_count.Text = u'{0:,} of {1:,} elements match'.format(matched, total)
                self._message = u'Filter complete: {0:,} matching elements'.format(matched)
        elif kind in ('select', 'show', 'isolate', 'section_box'):
            self._message = data.get('message', u'')
        elif kind == 'hide_in_views':
            self._message = data.get('message', u'')
        elif kind == 'save_selection_set':
            if data.get('exists'):
                self._show_selection_set_overwrite_prompt(data.get('name'))
            else:
                self.UI_selection_set_prompt.Visibility = Visibility.Collapsed
                self._message = data.get('message', u'')
        elif kind == 'get_views_for_hide':
            dialog = HideInViewsWindow(self.handler, data.get('_unique_ids', []),
                                       data.get('views', []), data.get('active_type', ''))
            dialog.Owner = self
            dialog.ShowDialog()
        elif kind == 'error':
            self._message = data.get('message', u'')
        else:
            self._message = data.get('message', u'')

        self._update_controls()

    def _render_tree(self):
        query = _text(self.UI_category_search.Text).strip().lower()
        hide_unchecked = bool(self.UI_hide_unchecked.IsChecked)
        tree = dl_logic.category_tree(self._categories, query, hide_unchecked, self._checked_categories)

        self.UI_categories_tree.Items.Clear()
        for group in tree:
            parent = TreeViewItem()
            parent.Header = u'{0} ({1})'.format(group['label'], len(group['items']))
            parent.IsExpanded = True
            for item in group['items']:
                child = TreeViewItem()
                box = CheckBox()
                box.Content = u'{0} ({1:,})'.format(item['name'], item['count'])
                box.Tag = item['id']
                box.IsChecked = item['id'] in self._checked_categories
                box.Click += self.UIe_category_tick
                child.Header = box
                parent.Items.Add(child)
            self.UI_categories_tree.Items.Add(parent)

        self.UI_category_count.Text = u'{0} checked'.format(len(self._checked_categories))
        total_scope_count = sum(item['count'] for item in self._categories)
        self.UI_scope_summary.Text = u'{0:,} elements in scope'.format(total_scope_count)

    def _populate_all_rule_columns(self):
        for ctrl in self._rule_controls:
            ctrl.populate_columns()

    def _cache_distinct_values(self):
        self._distinct_values.clear()
        for row in self._rows:
            for f in dl_logic.FIXED_FIELDS:
                v = dl_logic.cell_text(row, f)
                if v and v not in self._distinct_values[f]:
                    self._distinct_values[f].append(v)
            for cid in self._used_columns:
                v = dl_logic.cell_text(row, cid)
                if v and v not in self._distinct_values[cid]:
                    self._distinct_values[cid].append(v)

        for k in self._distinct_values:
            self._distinct_values[k].sort(key=lambda s: (s.lower(), s))

    def _build_results_grid(self):
        grid = self.UI_elements_grid
        grid.Columns.Clear()

        # Checkbox column
        tick = DataGridTemplateColumn()
        tick.Width = 34
        self.UI_header_tick = CheckBox()
        self.UI_header_tick.IsThreeState = True
        self.UI_header_tick.Click += self.UIe_header_tick_clicked
        tick.Header = self.UI_header_tick
        tick.CanUserSort = False
        tick.CellTemplate = XamlReader.Parse(
            '''<DataTemplate xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation">
                <CheckBox IsChecked="{Binding Ticked, Mode=OneWay}" IsEnabled="{Binding CanTick}" HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </DataTemplate>''')
        grid.Columns.Add(tick)

        if not getattr(self, '_tick_wired', False):
            self._tick_delegate = RoutedEventHandler(self.UIe_row_tick)
            grid.AddHandler(ToggleButton.ClickEvent, self._tick_delegate)
            self._tick_wired = True

        self._grid_keys = {}
        self._fields = list(dl_logic.FIXED_FIELDS) + list(self._used_columns)

        labels = ['Element ID', 'Category', 'Family', 'Type']
        for cid in self._used_columns:
            spec = self._specs_by_col.get(cid)
            labels.append(dl_logic.spec_label(spec) if spec else cid)

        for index, key in enumerate(self._fields):
            col = DataGridTextColumn()
            col.Binding = Binding('C{0}'.format(index))
            col.ElementStyle = self.FindResource('MonoCell' if index == 0 else 'CellText')
            col.Header = labels[index] if index < len(labels) else key
            col.SortMemberPath = key
            col.IsReadOnly = True
            col.Width = 100 if index == 0 else 160
            self._grid_keys[col] = key
            grid.Columns.Add(col)

    def _load_table_data(self):
        self._table = DataTable()
        self._table.Columns.Add('Key', String)
        self._table.Columns.Add('Ticked', Boolean)
        self._table.Columns.Add('CanTick', Boolean)

        for index in range(len(self._fields)):
            self._table.Columns.Add('C' + str(index), String)

        self._display = {}
        self._table.BeginLoadData()

        query = self._search_query.lower()
        visible_rows = []

        for row in self._rows:
            key = row.get('unique_id', '')
            if not key:
                continue

            # Check query filter
            if query:
                match_query = False
                for col in self._fields:
                    txt = dl_logic.cell_text(row, col).lower()
                    if query in txt:
                        match_query = True
                        break
                if not match_query:
                    continue

            visible_rows.append(row)
            values = [key, key in self._ticked, True]
            for col in self._fields:
                values.append(dl_logic.cell_text(row, col))

            data_row = self._table.Rows.Add(values)
            self._display[key] = data_row

        self._table.EndLoadData()
        self._visible_rows = visible_rows

        self.UI_elements_grid.ItemsSource = self._table.DefaultView
        self.UI_empty.Visibility = Visibility.Collapsed if visible_rows else Visibility.Visible

        self._update_controls()

    def _update_controls(self):
        if not self._ready or self.closed:
            return

        locked = self._busy or self._pending or self._unresolved
        self.UI_scope_panel.IsEnabled = not locked
        self.UI_elements_grid.IsEnabled = not locked
        self.UI_btn_run.IsEnabled = bool(self._checked_categories) and not locked

        ticked_count = len(self._ticked)
        total_matched = len(self._rows)
        target_count = ticked_count if ticked_count > 0 else total_matched
        target_noun = u'{0} ticked'.format(ticked_count) if ticked_count > 0 else u'all {0} matched'.format(total_matched)

        # Dynamic Action tooltips per prompt
        actions = [
            ('select', u'Select'),
            ('show', u'Show'),
            ('isolate', u'Isolate'),
            ('section_box', u'Section Box'),
            ('hide_views', u'Hide in Views'),
            ('selection_set', u'Save Selection Set')
        ]
        has_targets = target_count > 0

        for attr, label in actions:
            btn = getattr(self, 'UI_btn_' + attr)
            btn.IsEnabled = has_targets and not locked
            if not has_targets:
                btn.ToolTip = u'Filter elements first'
            else:
                btn.ToolTip = u'{0} {1} element(s)'.format(label, target_noun)

        # Header tick update
        visible_uids = [r['unique_id'] for r in getattr(self, '_visible_rows', []) if r.get('unique_id')]
        ticked_in_visible = sum(1 for uid in visible_uids if uid in self._ticked)

        if visible_uids and ticked_in_visible == len(visible_uids):
            self.UI_header_tick.IsChecked = True
        elif ticked_in_visible > 0:
            self.UI_header_tick.IsChecked = None
        else:
            self.UI_header_tick.IsChecked = False

        status_msg = u'{0:,} elements matched'.format(total_matched)
        if ticked_count > 0:
            status_msg += u' · {0:,} ticked'.format(ticked_count)
        if self._message:
            status_msg += u' · ' + self._message

        self.UI_status.Text = status_msg

    # =========================================================================
    # RULE BUILDER OPERATIONS
    # =========================================================================

    def add_rule(self, col_id=None, op=None, val=None):
        rule = RuleRowControl(self, self.UI_rules_container, col_id, op, val)
        self._rule_controls.append(rule)
        self.UI_rules_container.Children.Add(rule.element)
        self._on_rules_changed()
        return rule

    def add_group(self, join='and'):
        group = GroupControl(self, self.UI_rules_container, join)
        group.add_rule()
        self._rule_controls.append(group)
        self.UI_rules_container.Children.Add(group.element)
        self._on_rules_changed()
        return group

    def _on_rules_changed(self):
        pass

    def UIe_add_rule_clicked(self, sender, args):
        self.add_rule()

    def UIe_add_group_clicked(self, sender, args):
        self.add_group()

    def UIe_top_join_changed(self, sender, args):
        self._on_rules_changed()

    def _serialize_rules(self):
        top_join = 'or' if self.UI_join_or.IsChecked else 'and'
        items = []

        for child in self.UI_rules_container.Children:
            for ctrl in self._rule_controls:
                if ctrl.element is child:
                    s = ctrl.serialize()
                    if s:
                        items.append(s)
                    break

        return {'join': top_join, 'items': items}

    def _deserialize_rules(self, rule_set):
        self.UI_rules_container.Children.Clear()
        self._rule_controls = []

        top_join = rule_set.get('join', 'and').lower()
        self.UI_join_and.IsChecked = top_join != 'or'
        self.UI_join_or.IsChecked = top_join == 'or'

        for item in rule_set.get('items', []):
            if 'items' in item:
                # Group
                grp = GroupControl(self, self.UI_rules_container, item.get('join', 'and'))
                for rule in item.get('items', []):
                    grp.add_rule(rule.get('column_id'), rule.get('operator'), rule.get('value'))
                self._rule_controls.append(grp)
                self.UI_rules_container.Children.Add(grp.element)
            else:
                rule = RuleRowControl(self, self.UI_rules_container,
                                      item.get('column_id'), item.get('operator'), item.get('value'))
                self._rule_controls.append(rule)
                self.UI_rules_container.Children.Add(rule.element)

        if not self._rule_controls:
            self.add_rule()

    # =========================================================================
    # RULE SETS (SAVE / LOAD / DELETE)
    # =========================================================================

    def _list_saved_rulesets(self):
        self._syncing = True
        try:
            self._rulesets = sf_logic.list_rule_sets()
            self.UI_rulesets.ItemsSource = [name for name, path in self._rulesets]
            self.UI_rulesets.SelectedIndex = -1
        except Exception as ex:
            self._message = u'Rule sets: {0}'.format(ex)
        finally:
            self._syncing = False

    def UIe_ruleset_selected(self, sender, args):
        if not self._ready or self._syncing or sender.SelectedIndex < 0:
            return
        try:
            name, path = self._rulesets[sender.SelectedIndex]
            data, warnings = sf_logic.load_rule_set(path)
            self._ruleset_pending = data

            # Apply scope and categories
            scope = data.get('scope', 'model')
            for val in ('model', 'view', 'selection'):
                getattr(self, 'UI_scope_' + val).IsChecked = val == scope
            self._scope = scope

            self._checked_categories = set(data.get('category_ids', []))
            self.load_counts()
        except Exception as ex:
            self._ruleset_pending = None
            self._message = u'Failed to load rule set: {0}'.format(ex)
            self._update_controls()

    def _apply_loaded_ruleset(self, data):
        clean, missing_cols = sf_logic.apply_rule_set(data, self._specs)
        self._deserialize_rules(clean.get('rule_set', {}))

        msg = u"Loaded rule set '{0}'".format(clean.get('name', u''))
        if missing_cols:
            msg += u'. Note: missing columns in this model: ' + u', '.join(missing_cols)
        self._message = msg
        self._update_controls()

    def UIe_ruleset_save_clicked(self, sender, args):
        self.UI_ruleset_prompt.Visibility = Visibility.Visible
        self.UI_ruleset_name.Text = u''
        self.UI_ruleset_name.Focus()

    def UIe_ruleset_confirm_clicked(self, sender, args):
        name = _text(self.UI_ruleset_name.Text).strip()
        if not name:
            self._message = u'Please enter a name for the rule set'
            self._update_controls()
            return

        rule_set = self._serialize_rules()
        data = {
            'version': 1,
            'name': name,
            'scope': self._scope,
            'category_ids': list(self._checked_categories),
            'rule_set': rule_set
        }

        filename = sf_logic.safe_ruleset_filename(name) + '.json'
        filepath = os.path.join(sf_logic.rules_dir(), filename)

        try:
            sf_logic.save_rule_set(data, filepath)
            self.UI_ruleset_prompt.Visibility = Visibility.Collapsed
            self._message = u"Rule set '{0}' saved".format(name)
            self._list_saved_rulesets()
        except Exception as ex:
            self._message = u"Save failed: {0}".format(ex)
        self._update_controls()

    def UIe_ruleset_cancel_clicked(self, sender, args):
        self.UI_ruleset_prompt.Visibility = Visibility.Collapsed

    def UIe_ruleset_delete_clicked(self, sender, args):
        idx = self.UI_rulesets.SelectedIndex
        if idx < 0 or idx >= len(self._rulesets):
            self._message = u'Choose a rule set to delete'
            self._update_controls()
            return
        name, path = self._rulesets[idx]
        try:
            sf_logic.delete_rule_set(path)
            self._message = u"Rule set '{0}' deleted".format(name)
            self._list_saved_rulesets()
        except Exception as ex:
            self._message = u"Delete failed: {0}".format(ex)
        self._update_controls()

    # =========================================================================
    # SCOPE, CATEGORIES AND RUN
    # =========================================================================

    def UIe_scope(self, sender, args):
        if not self._ready or self._syncing:
            return
        self._scope = 'selection' if self.UI_scope_selection.IsChecked else 'view' if self.UI_scope_view.IsChecked else 'model'
        self._checked_categories.clear()
        self._rows = []
        self._ticked.clear()
        self._load_table_data()
        self.load_counts()

    def UIe_category_tick(self, sender, args):
        if sender.IsChecked:
            self._checked_categories.add(sender.Tag)
        else:
            self._checked_categories.discard(sender.Tag)
        self._render_tree()
        self._request_discover()
        self._message = u'Categories updated'
        self._update_controls()

    def UIe_category_search_changed(self, sender, args):
        self.UI_category_hint.Visibility = Visibility.Collapsed if self.UI_category_search.Text else Visibility.Visible
        self._render_tree()

    def UIe_hide_unchecked_clicked(self, sender, args):
        self._render_tree()

    def UIe_run_clicked(self, sender, args):
        if not self._checked_categories:
            self._message = u'Please tick at least one category'
            self._update_controls()
            return

        rule_set = self._serialize_rules()
        used_cols = sf_logic.rule_set_columns(rule_set)
        self.handler.submit(('run', self._scope, tuple(sorted(self._checked_categories)),
                             rule_set, tuple(used_cols)))

    # =========================================================================
    # SEARCH, SORT AND TICKING
    # =========================================================================

    def UIe_elements_search_changed(self, sender, args):
        self.UI_elements_hint.Visibility = Visibility.Collapsed if self.UI_elements_search.Text else Visibility.Visible
        self._search_timer.Stop()
        self._search_timer.Start()

    def UIe_search_tick(self, sender, args):
        self._search_timer.Stop()
        self._search_query = _text(self.UI_elements_search.Text).strip()
        self._load_table_data()

    def UIe_sort(self, sender, args):
        args.Handled = True
        key = self._grid_keys.get(args.Column)
        if key:
            self._descending = not self._descending if self._sort == key else False
            self._sort = key
            for col in self._grid_keys:
                col.SortDirection = None
            args.Column.SortDirection = ListSortDirection.Descending if self._descending else ListSortDirection.Ascending
            self._rows = dl_logic.sort_rows(self._rows, key, self._descending)
            self._load_table_data()

    def UIe_row_tick(self, sender, args):
        box = args.OriginalSource
        if not isinstance(box, CheckBox) or box.DataContext is None:
            return
        uid = box.DataContext['Key']
        if uid not in self._row_by_id:
            return

        modifiers = Keyboard.Modifiers
        use_range = bool(modifiers & (ModifierKeys.Shift | ModifierKeys.Control))
        visible_uids = [r['unique_id'] for r in getattr(self, '_visible_rows', []) if r.get('unique_id')]
        targets = dl_logic.tick_range(visible_uids, self._anchor, uid) if use_range else [uid]

        is_ticking = uid not in self._ticked
        for target in targets:
            if is_ticking:
                self._ticked.add(target)
            else:
                self._ticked.discard(target)
            if target in self._display:
                self._display[target]['Ticked'] = is_ticking

        self._anchor = uid
        self._update_controls()
        args.Handled = True

    def UIe_header_tick_clicked(self, sender, args):
        checked = bool(sender.IsChecked)
        for r in getattr(self, '_visible_rows', []):
            uid = r.get('unique_id')
            if not uid:
                continue
            if checked:
                self._ticked.add(uid)
            else:
                self._ticked.discard(uid)
            if uid in self._display:
                self._display[uid]['Ticked'] = checked
        self._update_controls()

    # =========================================================================
    # ACTIONS: SELECT, SHOW, ISOLATE, SECTION BOX, HIDE IN VIEWS, SELECTION SET
    # =========================================================================

    def _get_target_ids(self):
        if self._ticked:
            return tuple(sorted(self._ticked))
        return tuple(sorted(r['unique_id'] for r in self._rows if r.get('unique_id')))

    def UIe_btn_select_clicked(self, sender, args):
        self.handler.submit(('select', self._get_target_ids()))

    def UIe_btn_show_clicked(self, sender, args):
        self.handler.submit(('show', self._get_target_ids()))

    def UIe_btn_isolate_clicked(self, sender, args):
        self.handler.submit(('isolate', self._get_target_ids()))

    def UIe_btn_section_box_clicked(self, sender, args):
        self.handler.submit(('section_box', self._get_target_ids()))

    def UIe_btn_hide_views_clicked(self, sender, args):
        targets = self._get_target_ids()
        if not targets:
            self._message = u'No elements to hide'
            self._update_controls()
            return
        # Ask handler for views
        self.handler.submit(('get_views_for_hide', targets))

    def UIe_btn_selection_set_clicked(self, sender, args):
        targets = self._get_target_ids()
        if not targets:
            self._message = u'No elements to save'
            self._update_controls()
            return
        self.UI_selection_set_prompt.Visibility = Visibility.Visible
        self.UI_selection_set_label.Text = u'Set name:'
        self.UI_selection_set_name.Text = u'Smart Filter Selection'
        self.UI_selection_set_confirm.Content = u'Save set'
        self._pending_selection_set = None
        self.UI_selection_set_name.Focus()

    def UIe_selection_set_confirm_clicked(self, sender, args):
        targets = self._get_target_ids()
        name = _text(self.UI_selection_set_name.Text).strip()
        if not name:
            self._message = u'Please enter a name for the selection set'
            self._update_controls()
            return

        overwrite = False
        if getattr(self, '_pending_selection_set', None) and self._pending_selection_set[0] == name:
            overwrite = True

        self.handler.submit(('save_selection_set', targets, name, overwrite))

    def _show_selection_set_overwrite_prompt(self, name):
        self.UI_selection_set_prompt.Visibility = Visibility.Visible
        self.UI_selection_set_label.Text = u"Set '{0}' exists. Overwrite?".format(name)
        self.UI_selection_set_confirm.Content = u'Overwrite'
        self._pending_selection_set = (name, True)

    def UIe_selection_set_cancel_clicked(self, sender, args):
        self.UI_selection_set_prompt.Visibility = Visibility.Collapsed
        self._pending_selection_set = None

    def UIe_retry_clicked(self, sender, args):
        self.handler.retry()

    # =========================================================================
    # LIFETIME & WINDOW CHROME
    # =========================================================================

    def UIe_lifetime_tick(self, sender, args):
        domain = AppDomain.CurrentDomain
        generation = envvars.get_pyrevit_env_var(envvars.SESSIONUUID_ENVVAR)
        if generation != self.generation:
            self.close_for_context('Smart Filter closed after pyRevit Reload')

    def UIe_key(self, sender, args):
        if args.Key == Key.Escape:
            # Esc does not close the window per specification
            args.Handled = True

    def UIe_header_drag(self, sender, args):
        if args.LeftButton == 1:
            self.DragMove()

    def UIe_header_btn_minimize(self, sender, args):
        from System.Windows import WindowState
        self.WindowState = WindowState.Minimized

    def UIe_header_btn_maximize(self, sender, args):
        from System.Windows import WindowState
        if self.WindowState == WindowState.Maximized:
            self.WindowState = WindowState.Normal
            self.UI_btn_maximize.Content = u'□'
        else:
            self.WindowState = WindowState.Maximized
            self.UI_btn_maximize.Content = u'❐'

    def UIe_header_btn_close(self, sender, args):
        self.Close()

    def close_for_context(self, message):
        self._message = message
        self.Close()

    def UIe_closed(self, sender, args):
        self.closed = True
        self._lifetime_timer.Stop()
        self._search_timer.Stop()
        sf_session.release(AppDomain.CurrentDomain, self)
        if self.handler is not None:
            self.handler.dispose()
