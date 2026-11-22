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
import System  # System.Windows.CornerRadius / Media brushes used by rule rows
clr.AddReference('PresentationCore')
from System import AppDomain, Boolean, String, TimeSpan
from System.Collections.ObjectModel import ObservableCollection
# ListSortDirection lives in System.ComponentModel.TypeConverter on .NET 8
# (Revit 2025+) and in System.dll on .NET Framework (Revit 2022-2024).
for _asm in ('System.ComponentModel.TypeConverter', 'System'):
    try:
        clr.AddReference(_asm)
    except Exception:  # noqa: BLE001 -- absent on the other runtime, by design
        pass
from System.ComponentModel import ListSortDirection
from System.Data import DataTable
from System.Windows import Visibility, Thickness, RoutedEventHandler, TextTrimming
from System.Windows.Controls import (DataGridLength, Border, Button, CheckBox, ComboBox, ComboBoxItem, DockPanel,
                                    Grid, Orientation, RadioButton, ScrollViewer,
                                    StackPanel, TextBlock, TextBox, TreeViewItem,
                                    DataGridTextColumn, DataGridTemplateColumn)
from System.Windows.Controls.Primitives import ToggleButton
from System.Windows.Data import Binding
from System.Windows.Input import Key, Keyboard, ModifierKeys
from System.Windows.Markup import XamlReader
from System.Windows.Media import SolidColorBrush, Color
from System.Windows.Threading import DispatcherTimer

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona import data_link_logic as dl_logic
from bainona import smart_filter_logic as sf_logic
from bainona import smart_filter_visualize as sf_vis
from bainona import smart_filter_contains as sf_cont
import sf_session

try:
    unicode
except NameError:
    unicode = str


def _text(val):
    return u'' if val is None else unicode(val)


# =============================================================================
# ROW DATA CLASSES FOR VISUALIZE & CONTAINS
# =============================================================================

class VisValueRow(object):
    def __init__(self, value, count, color_hex, raw=None):
        self.Value = _text(value)
        self.Count = count
        self.ColorHex = sf_vis.normalize_hex(color_hex)
        self.Raw = raw
        self.SwatchBrush = None
        self._update_brush()

    def _update_brush(self):
        try:
            r, g, b = sf_vis.hex_to_rgb(self.ColorHex)
            self.SwatchBrush = SolidColorBrush(Color.FromRgb(r, g, b))
        except Exception:
            pass

    def set_color(self, hex_code):
        self.ColorHex = sf_vis.normalize_hex(hex_code)
        self._update_brush()


class ContainerRow(object):
    def __init__(self, cid, number, name, count=0):
        self.Id = unicode(cid)
        self.Number = _text(number)
        self.Name = _text(name)
        self.Count = count
        self.IsTicked = True


class ContainsElementRow(object):
    def __init__(self, data):
        self.UniqueId = data.get('unique_id', u'')
        self.ElementId = data.get('element_id', u'')
        self.Category = data.get('category', u'')
        self.Family = data.get('family', u'')
        self.Type = data.get('type', u'')
        self.ContainerId = data.get('container_id', u'')
        self.ContainerNumber = data.get('container_number', u'')
        self.ContainerName = data.get('container_name', u'')
        self.Ticked = False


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
    def __init__(self, handler, unique_ids, views_data, active_type, on_selected=None):
        self.handler = handler
        self.unique_ids = unique_ids
        self.on_selected = on_selected
        self._all_views = [ViewRowItem(vd) for vd in views_data]
        self._visible_views = list(self._all_views)
        self._collection = ObservableCollection[ViewRowItem]()
        self._active_type = active_type
        wpf.LoadComponent(self, os.path.join(os.path.dirname(__file__), 'HideInViewsUI.xaml'))
        OABaseWindow.__init__(self)

        if on_selected is not None:
            self.UI_btn_unhide.Visibility = Visibility.Collapsed
            self.UI_btn_hide.Content = u"Select views"

        # Populate View Types filter
        types = sorted(list(set(v.ViewType for v in self._all_views if v.ViewType)))
        self.UI_view_type_filter.ItemsSource = [u'All View Types'] + types
        self.UI_view_type_filter.SelectedIndex = 0

        self.UI_views_grid.ItemsSource = self._collection
        enable_range_tick(self.UI_views_grid, lambda item: item.IsSelected,
                          self._set_view_ticks)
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

    def _set_view_ticks(self, items, value):
        for item in items:
            item.IsSelected = value
        self._rebuild_collection()

    def UIe_tick_all_views(self, sender, args):
        self._set_view_ticks(self._visible_views, bool(sender.IsChecked))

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
        if self.on_selected is not None:
            self.on_selected(selected_ids)
            self.Close()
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
        self._failed_count = 0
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

        # Visualize state
        self._vis_column = None
        self._vis_scheme = 'random'
        self._vis_distinct_items = []
        self._vis_values_all = []
        self._vis_values_collection = ObservableCollection[VisValueRow]()
        self._vis_custom_colors = {}
        self._vis_grad_start = '#1D63B8'
        self._vis_grad_end = '#FFB300'
        self._vis_chosen_views = []
        self._vis_picking_target = None
        self.UI_vis_values_grid.ItemsSource = self._vis_values_collection

        # Contains state
        self._contains_kind = 'rooms'
        self._containers_all = []
        self._containers_visible = []
        self._containers_collection = ObservableCollection[ContainerRow]()
        self._contains_elements_all = []
        self._contains_elements_visible = []
        self._contains_elements_collection = ObservableCollection[ContainsElementRow]()
        self.UI_containers_grid.ItemsSource = self._containers_collection
        self.UI_contains_elements_grid.ItemsSource = self._contains_elements_collection
        enable_range_tick(self.UI_containers_grid, lambda item: item.IsTicked,
                          self._set_container_ticks)
        enable_range_tick(self.UI_contains_elements_grid, lambda item: item.Ticked,
                          self._set_contains_element_ticks)

        self._init_rules_container()
        self._list_saved_rulesets()
        self._build_results_grid()
        self._update_tab_headers()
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
            self._update_tab_headers()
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
                self._failed_count = data.get('failed_count', 0)
                if self._failed_count > 0:
                    self.UI_match_count.Text = u'{0:,} of {1:,} elements match · {2:,} elements could not be evaluated (see output)'.format(
                        matched, total, self._failed_count)
                    self._message = u'Filter complete: {0:,} matching elements · {1:,} elements could not be evaluated (see output)'.format(
                        matched, self._failed_count)
                else:
                    self.UI_match_count.Text = u'{0:,} of {1:,} elements match'.format(matched, total)
                    self._message = u'Filter complete: {0:,} matching elements'.format(matched)
                self._update_tab_headers()

                # Refresh active tab if on Visualize or Contains
                if self.UI_tabs.SelectedIndex == 1:
                    self._request_vis_load()
                elif self.UI_tabs.SelectedIndex == 2:
                    self._request_contains_load()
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
        elif kind == 'get_views_for_vis':
            def on_vis_views_picked(vids):
                self._vis_chosen_views = list(vids)
                self.UI_vis_views_summary.Text = u'{0} views chosen'.format(len(self._vis_chosen_views))
            dialog = HideInViewsWindow(self.handler, [], data.get('views', []),
                                       data.get('active_type', ''), on_selected=on_vis_views_picked)
            dialog.Owner = self
            dialog.ShowDialog()
        elif kind == 'visualize_load':
            self._vis_distinct_items = data.get('distinct_items', [])
            self._vis_column = data.get('column_id')
            self._reapply_vis_scheme()
            failed = data.get('failed_count', 0)
            if failed > 0:
                self.UI_vis_values_count.Text = u'{0:,} distinct values · {1:,} elements could not be evaluated (see output)'.format(
                    len(self._vis_distinct_items), failed)
            else:
                self.UI_vis_values_count.Text = u'{0:,} distinct values'.format(len(self._vis_distinct_items))
        elif kind == 'visualize_apply':
            msg = data.get('message', u'')
            failed = data.get('failed_count', 0)
            if failed > 0:
                msg += u' · {0:,} elements could not be evaluated (see output)'.format(failed)
            self._message = msg
        elif kind == 'visualize_clear':
            self._message = data.get('message', u'')
        elif kind == 'visualize_legend':
            self._message = data.get('message', u'')
        elif kind == 'contains_load':
            containers_data = data.get('containers', [])
            element_rows = data.get('element_rows', [])
            writable_params = data.get('writable_params', [])
            target_count = data.get('target_count', len(element_rows))

            self._containers_all = [ContainerRow(c['id'], c.get('number', ''), c.get('name', ''), c.get('count', 0))
                                    for c in containers_data]
            self._contains_elements_all = [ContainsElementRow(r) for r in element_rows]

            self.UI_contains_target_param.ItemsSource = writable_params
            if writable_params:
                def_idx = 0
                for idx, p in enumerate(writable_params):
                    if p.lower() in ('comments', 'mark'):
                        def_idx = idx
                        break
                self.UI_contains_target_param.SelectedIndex = def_idx

            self._rebuild_containers_collection()
            self._rebuild_contains_elements_collection()

            in_containers = sum(1 for r in self._contains_elements_all if r.ContainerName != sf_cont.NONE_CONTAINER)
            none_containers = len(self._contains_elements_all) - in_containers
            self.UI_contains_match_summary.Text = u'{0:,} elements ({1:,} in containers, {2:,} (none))'.format(
                len(self._contains_elements_all), in_containers, none_containers)
            failed = data.get('failed_count', 0)
            if failed > 0:
                self._message = u'Loaded containment for {0:,} elements · {1:,} elements could not be evaluated (see output)'.format(
                    len(self._contains_elements_all), failed)
            else:
                self._message = u'Loaded containment for {0:,} elements'.format(len(self._contains_elements_all))
        elif kind == 'contains_write_parameter':
            self._message = data.get('message', u'')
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
        tick.Width = DataGridLength(34)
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
        # A rule on a fixed field (family, type...) must not add a second copy of it.
        extra = [c for c in self._used_columns if c not in dl_logic.FIXED_FIELDS]
        self._fields = list(dl_logic.FIXED_FIELDS) + extra

        labels = ['Element ID', 'Category', 'Family', 'Type']
        for cid in extra:
            spec = self._specs_by_col.get(cid)
            labels.append(dl_logic.spec_label(spec) if spec else cid)

        for index, key in enumerate(self._fields):
            col = DataGridTextColumn()
            col.Binding = Binding('C{0}'.format(index))
            col.ElementStyle = self.FindResource('MonoCell' if index == 0 else 'CellText')
            col.Header = labels[index] if index < len(labels) else key
            col.SortMemberPath = key
            col.IsReadOnly = True
            col.Width = DataGridLength(100 if index == 0 else 160)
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

            data_row = self._table.Rows.Add(*values)
            self._display[key] = data_row

        self._table.EndLoadData()
        self._visible_rows = visible_rows

        self.UI_elements_grid.ItemsSource = self._table.DefaultView
        if not getattr(self, '_range_tick_wired', False):
            enable_range_tick(self.UI_elements_grid, lambda item: bool(item['Ticked']),
                              self._set_element_ticks, can_tick=lambda item: bool(item['CanTick']))
            self._range_tick_wired = True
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
        if getattr(self, '_failed_count', 0) > 0 and u'could not be evaluated' not in self._message:
            status_msg += u' · {0:,} elements could not be evaluated (see output)'.format(self._failed_count)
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
        self._update_controls()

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

        self._tick(targets, uid not in self._ticked)
        self._anchor = uid
        args.Handled = True

    def UIe_header_tick_clicked(self, sender, args):
        self._tick([r['unique_id'] for r in getattr(self, '_visible_rows', [])
                    if r.get('unique_id')], bool(sender.IsChecked))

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
    # PHASE 2: TABS, VISUALIZE & CONTAINS
    # =========================================================================

    def _update_tab_headers(self):
        if self._rows:
            count = len(self._rows)
            self.UI_tab_visualize.Header = u'Visualize ({0:,} results)'.format(count)
            self.UI_tab_contains.Header = u'Contains ({0:,} results)'.format(count)
            desc = u'Scope: current filter results ({0:,} elements)'.format(count)
        else:
            total = sum(item.get('count', 0) for item in self._categories) if self._categories else 0
            scope_name = 'Whole model' if self._scope == 'model' else ('Active view' if self._scope == 'view' else 'Current selection')
            self.UI_tab_visualize.Header = u'Visualize ({0})'.format(scope_name)
            self.UI_tab_contains.Header = u'Contains ({0})'.format(scope_name)
            desc = u'Scope: whole scope ({0}: {1:,} elements) — no filter run'.format(scope_name, total)

        self.UI_vis_scope_label.Text = desc
        self.UI_contains_scope_label.Text = desc

    def UIe_tab_changed(self, sender, args):
        if not self._ready or self.closed:
            return
        idx = self.UI_tabs.SelectedIndex
        self.UI_filter_actions.Visibility = Visibility.Visible if idx == 0 else Visibility.Collapsed
        self.UI_visualize_actions.Visibility = Visibility.Visible if idx == 1 else Visibility.Collapsed
        self.UI_contains_actions.Visibility = Visibility.Visible if idx == 2 else Visibility.Collapsed

        self._update_tab_headers()

        if idx == 1:
            self._on_activate_visualize()
        elif idx == 2:
            self._on_activate_contains()

    # --- Visualize Methods ---

    def _on_activate_visualize(self):
        current_col = getattr(self, '_vis_column', None)
        items = [
            (u'Category', 'category'),
            (u'Family', 'family'),
            (u'Type', 'type'),
        ]
        seen_ids = set(['category', 'family', 'type', 'element_id'])
        for spec in self._specs:
            cid = dl_logic.column_id(spec)
            if cid not in seen_ids:
                seen_ids.add(cid)
                items.append((dl_logic.spec_label(spec), cid))

        fixed = items[:3]
        params = sorted(items[3:], key=lambda it: it[0].lower())
        all_cols = fixed + params

        self.UI_vis_column.Items.Clear()
        sel_idx = 0
        for idx, (label, cid) in enumerate(all_cols):
            cbi = ComboBoxItem()
            cbi.Content = label
            cbi.Tag = cid
            self.UI_vis_column.Items.Add(cbi)
            if cid == current_col:
                sel_idx = idx

        self.UI_vis_column.SelectedIndex = sel_idx
        if not self._vis_values_all:
            self._request_vis_load()

    def UIe_vis_column_changed(self, sender, args):
        if not self._ready:
            return
        cbi = self.UI_vis_column.SelectedItem
        if cbi is None:
            return
        cid = getattr(cbi, 'Tag', None) or _text(cbi)
        self._vis_column = cid
        self._request_vis_load()

    def _request_vis_load(self):
        if not self._vis_column:
            return
        unique_ids = [r['unique_id'] for r in self._rows if r.get('unique_id')] if self._rows else None
        self.handler.submit((
            'visualize_load',
            self._scope,
            tuple(sorted(self._checked_categories)),
            unique_ids,
            self._vis_column
        ))

    def _reapply_vis_scheme(self):
        if not self._vis_distinct_items:
            self._vis_values_all = []
            self._rebuild_vis_collection()
            return

        scheme = 'random'
        if self.UI_vis_scheme_gradient.IsChecked:
            scheme = 'gradient'
        elif self.UI_vis_scheme_custom.IsChecked:
            scheme = 'custom'
        self._vis_scheme = scheme

        assigned = sf_vis.assign_colors(
            self._vis_distinct_items,
            scheme=scheme,
            start_hex=self._vis_grad_start,
            end_hex=self._vis_grad_end,
            custom_map=self._vis_custom_colors
        )

        self._vis_values_all = [
            VisValueRow(it['value'], it['count'], it['color'], it.get('raw'))
            for it in assigned
        ]
        self._rebuild_vis_collection()

    def _rebuild_vis_collection(self):
        self._vis_values_collection.Clear()
        for row in self._vis_values_all:
            self._vis_values_collection.Add(row)

    def UIe_vis_scheme_changed(self, sender, args):
        is_grad = bool(self.UI_vis_scheme_gradient.IsChecked)
        self.UI_vis_gradient_panel.Visibility = Visibility.Visible if is_grad else Visibility.Collapsed
        self._reapply_vis_scheme()

    def _populate_preset_colors(self):
        if self.UI_vis_preset_grid.Children.Count > 0:
            return
        for hex_code in sf_vis.PRESET_COLORS:
            r, g, b = sf_vis.hex_to_rgb(hex_code)
            btn = Button()
            btn.Width = 24
            btn.Height = 20
            btn.Margin = Thickness(2)
            btn.Background = SolidColorBrush(Color.FromRgb(r, g, b))
            btn.Tag = hex_code
            btn.ToolTip = hex_code
            btn.Click += self._on_preset_click
            self.UI_vis_preset_grid.Children.Add(btn)

    def _on_preset_click(self, sender, args):
        hex_code = getattr(sender, 'Tag', None)
        if hex_code:
            self.UI_vis_picker_hex.Text = hex_code

    def UIe_vis_swatch_clicked(self, sender, args):
        val = getattr(sender, 'Tag', None)
        if val is None:
            return
        item = next((it for it in self._vis_values_all if it.Value == val), None)
        if item is None:
            return
        self._vis_picking_target = item
        self._populate_preset_colors()
        self.UI_vis_picker_target_label.Text = u"Pick colour for: {0}".format(item.Value)
        self.UI_vis_picker_hex.Text = item.ColorHex
        self.UI_vis_picker_card.Visibility = Visibility.Visible

    def UIe_vis_grad_start_clicked(self, sender, args):
        self._vis_picking_target = 'start'
        self._populate_preset_colors()
        self.UI_vis_picker_target_label.Text = u"Pick gradient start colour"
        self.UI_vis_picker_hex.Text = self._vis_grad_start
        self.UI_vis_picker_card.Visibility = Visibility.Visible

    def UIe_vis_grad_end_clicked(self, sender, args):
        self._vis_picking_target = 'end'
        self._populate_preset_colors()
        self.UI_vis_picker_target_label.Text = u"Pick gradient end colour"
        self.UI_vis_picker_hex.Text = self._vis_grad_end
        self.UI_vis_picker_card.Visibility = Visibility.Visible

    def UIe_vis_picker_close(self, sender, args):
        self.UI_vis_picker_card.Visibility = Visibility.Collapsed
        self._vis_picking_target = None

    def UIe_vis_picker_apply(self, sender, args):
        hex_code = sf_vis.normalize_hex(self.UI_vis_picker_hex.Text)
        if self._vis_picking_target == 'start':
            self._vis_grad_start = hex_code
            self.UI_vis_grad_start_hex.Text = hex_code
            r, g, b = sf_vis.hex_to_rgb(hex_code)
            self.UI_vis_grad_start_btn.Background = SolidColorBrush(Color.FromRgb(r, g, b))
            self._reapply_vis_scheme()
        elif self._vis_picking_target == 'end':
            self._vis_grad_end = hex_code
            self.UI_vis_grad_end_hex.Text = hex_code
            r, g, b = sf_vis.hex_to_rgb(hex_code)
            self.UI_vis_grad_end_btn.Background = SolidColorBrush(Color.FromRgb(r, g, b))
            self._reapply_vis_scheme()
        elif isinstance(self._vis_picking_target, VisValueRow):
            self._vis_picking_target.set_color(hex_code)
            self._vis_custom_colors[self._vis_picking_target.Value] = hex_code
            if not self.UI_vis_scheme_custom.IsChecked:
                self.UI_vis_scheme_custom.IsChecked = True
            self._rebuild_vis_collection()
        self.UI_vis_picker_card.Visibility = Visibility.Collapsed
        self._vis_picking_target = None

    def UIe_vis_grad_hex_changed(self, sender, args):
        if not self._ready:
            return
        s_hex = sf_vis.normalize_hex(self.UI_vis_grad_start_hex.Text)
        e_hex = sf_vis.normalize_hex(self.UI_vis_grad_end_hex.Text)
        self._vis_grad_start = s_hex
        self._vis_grad_end = e_hex
        r, g, b = sf_vis.hex_to_rgb(s_hex)
        self.UI_vis_grad_start_btn.Background = SolidColorBrush(Color.FromRgb(r, g, b))
        r, g, b = sf_vis.hex_to_rgb(e_hex)
        self.UI_vis_grad_end_btn.Background = SolidColorBrush(Color.FromRgb(r, g, b))
        if self.UI_vis_scheme_gradient.IsChecked:
            self._reapply_vis_scheme()

    def UIe_vis_target_view_changed(self, sender, args):
        is_chosen = bool(self.UI_vis_target_chosen.IsChecked)
        self.UI_vis_btn_pick_views.Visibility = Visibility.Visible if is_chosen else Visibility.Collapsed
        if is_chosen:
            self.UI_vis_views_summary.Text = u'{0} views chosen'.format(len(self._vis_chosen_views))
        else:
            self.UI_vis_views_summary.Text = u'Active view only'

    def UIe_vis_pick_views_clicked(self, sender, args):
        self.handler.submit(('get_views_for_vis',))

    def UIe_vis_apply_clicked(self, sender, args):
        if not self._vis_values_all:
            self._message = u"No values to colour"
            self._update_controls()
            return
        val_color_map = dict((item.Value, item.ColorHex) for item in self._vis_values_all)
        target_views = self._vis_chosen_views if self.UI_vis_target_chosen.IsChecked else ['active']
        color_lines = bool(self.UI_vis_color_lines.IsChecked)
        halftone_others = bool(self.UI_vis_halftone_others.IsChecked)
        unique_ids = [r['unique_id'] for r in self._rows if r.get('unique_id')] if self._rows else None

        self.handler.submit((
            'visualize_apply',
            target_views,
            val_color_map,
            self._vis_column,
            unique_ids,
            self._scope,
            tuple(sorted(self._checked_categories)),
            color_lines,
            halftone_others
        ))

    def UIe_vis_clear_clicked(self, sender, args):
        target_views = self._vis_chosen_views if self.UI_vis_target_chosen.IsChecked else ['active']
        self.handler.submit(('visualize_clear', target_views))

    def UIe_vis_legend_clicked(self, sender, args):
        if not self._vis_values_all:
            self._message = u"No values to create legend for"
            self._update_controls()
            return
        color_items = [{'value': it.Value, 'color': it.ColorHex, 'count': it.Count} for it in self._vis_values_all]
        col_item = self.UI_vis_column.SelectedItem
        col_name = getattr(col_item, 'Content', None) or _text(col_item) or 'Parameter'
        self.handler.submit(('visualize_legend', col_name, color_items))

    # --- Contains Methods ---

    def _on_activate_contains(self):
        if not self._containers_all:
            self._request_contains_load()

    def _request_contains_load(self):
        unique_ids = [r['unique_id'] for r in self._rows if r.get('unique_id')] if self._rows else None
        self.handler.submit((
            'contains_load',
            self._contains_kind,
            self._scope,
            tuple(sorted(self._checked_categories)),
            unique_ids
        ))

    def UIe_contains_kind_changed(self, sender, args):
        if not self._ready:
            return
        item = self.UI_contains_kind.SelectedItem
        content = getattr(item, 'Content', None) or _text(item)
        kind_map = {
            'Rooms': 'rooms',
            'Spaces': 'spaces',
            'Areas': 'areas',
            'Scope boxes': 'scope_boxes'
        }
        self._contains_kind = kind_map.get(content, 'rooms')
        self._request_contains_load()

    def UIe_contains_search_changed(self, sender, args):
        self.UI_contains_search_hint.Visibility = Visibility.Collapsed if self.UI_contains_search.Text else Visibility.Visible
        self._rebuild_containers_collection()

    def _rebuild_containers_collection(self):
        query = _text(self.UI_contains_search.Text).strip().lower()
        self._containers_visible = []
        for c in self._containers_all:
            if query and query not in c.Number.lower() and query not in c.Name.lower():
                continue
            self._containers_visible.append(c)

        self._containers_collection.Clear()
        for c in self._containers_visible:
            self._containers_collection.Add(c)

        self.UI_containers_count.Text = u'{0} containers'.format(len(self._containers_visible))
        self._update_containers_footer()

    def _update_containers_footer(self):
        ticked_cnt = sum(1 for c in self._containers_visible if c.IsTicked)
        self.UI_containers_footer.Text = u'{0} ticked of {1}'.format(ticked_cnt, len(self._containers_visible))

    def _set_container_ticks(self, items, value):
        for item in items:
            item.IsTicked = value
        self._rebuild_containers_collection()

    def _set_contains_element_ticks(self, items, value):
        for item in items:
            item.Ticked = value
        self._rebuild_contains_elements_collection()

    def UIe_contains_tick_all(self, sender, args):
        self._set_container_ticks(self._containers_visible, True)

    def UIe_contains_tick_none(self, sender, args):
        self._set_container_ticks(self._containers_visible, False)

    def UIe_container_row_ticked(self, sender, args):
        self._update_containers_footer()

    def UIe_contains_element_search_changed(self, sender, args):
        self.UI_contains_element_hint.Visibility = Visibility.Collapsed if self.UI_contains_element_search.Text else Visibility.Visible
        self._rebuild_contains_elements_collection()

    def _rebuild_contains_elements_collection(self):
        query = _text(self.UI_contains_element_search.Text).strip().lower()
        self._contains_elements_visible = []
        for el in self._contains_elements_all:
            if query:
                txt = u'{0} {1} {2} {3} {4} {5}'.format(
                    el.ElementId, el.Category, el.Family, el.Type, el.ContainerNumber, el.ContainerName).lower()
                if query not in txt:
                    continue
            self._contains_elements_visible.append(el)

        self._contains_elements_collection.Clear()
        for el in self._contains_elements_visible:
            self._contains_elements_collection.Add(el)

        self._update_contains_header_tick()

    def _update_contains_header_tick(self):
        visible = getattr(self, '_contains_elements_visible', [])
        if not visible:
            self.UI_contains_header_tick.IsChecked = False
            return
        ticked_cnt = sum(1 for el in visible if el.Ticked)
        if ticked_cnt == len(visible):
            self.UI_contains_header_tick.IsChecked = True
        elif ticked_cnt > 0:
            self.UI_contains_header_tick.IsChecked = None
        else:
            self.UI_contains_header_tick.IsChecked = False

    def UIe_contains_header_tick_clicked(self, sender, args):
        self._set_contains_element_ticks(self._contains_elements_visible,
                                         bool(self.UI_contains_header_tick.IsChecked))

    def UIe_contains_row_ticked(self, sender, args):
        self._update_contains_header_tick()

    def UIe_contains_select_clicked(self, sender, args):
        ticked_cids = set(c.Id for c in self._containers_all if c.IsTicked)
        if not ticked_cids:
            self._message = u"Please tick at least one container"
            self._update_controls()
            return
        matched_uids = [el.UniqueId for el in self._contains_elements_all if el.ContainerId in ticked_cids]
        if not matched_uids:
            self._message = u"No elements found inside ticked containers"
            self._update_controls()
            return
        self.handler.submit(('select', matched_uids))

    def UIe_contains_write_clicked(self, sender, args):
        param_name = self.UI_contains_target_param.SelectedItem
        if not param_name:
            self._message = u"Please select a target parameter"
            self._update_controls()
            return
        pattern = self.UI_contains_pattern.Text or u"{Number} {Name}"
        ticked_rows = [el for el in self._contains_elements_all if el.Ticked]
        target_rows = ticked_rows if ticked_rows else self._contains_elements_all
        if not target_rows:
            self._message = u"No elements to write parameter to"
            self._update_controls()
            return

        target_uids = [el.UniqueId for el in target_rows]
        matches_by_uid = dict((el.UniqueId, {'number': el.ContainerNumber, 'name': el.ContainerName})
                              for el in target_rows)
        self.handler.submit(('contains_write_parameter', target_uids, matches_by_uid, param_name, pattern))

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
