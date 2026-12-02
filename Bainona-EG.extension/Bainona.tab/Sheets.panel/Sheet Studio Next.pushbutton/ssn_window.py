# -*- coding: utf-8 -*-
"""Sheet Studio -- Sheets page (step 1: shell).

Modeless window. It holds detached rows only and never touches the Revit API:
every read and write is a request queued to ssn_handler (one ExternalEvent).
Results arrive through receive() on the Dispatcher.
"""
import os
from functools import wraps

from pyrevit import script  # noqa: F401 -- must precede wpf
from pyrevit.coreutils import envvars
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
from System import AppDomain, Object, String, TimeSpan
from System.Collections.Generic import Dictionary
from System.Collections.ObjectModel import ObservableCollection
from System.ComponentModel import ListSortDirection
from System.Windows import (Visibility, Thickness, RoutedEventHandler, TextTrimming,
                            HorizontalAlignment, FrameworkContentElement, LogicalTreeHelper)
from System.Windows.Controls import (CheckBox, TextBlock, DockPanel, Dock, ContextMenu,
                                    MenuItem, Separator, DataGridTextColumn, DataGridLength)
from System.Windows.Controls.Primitives import ToggleButton, DataGridColumnHeader, PlacementMode
from System.Windows.Data import Binding, BindingMode
from System.Windows.Media import Visual, VisualTreeHelper
from System.Windows.Threading import DispatcherTimer

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.errors import report_error
from bainona.sheet_sets import validate_set_name
from bainona.sheet_studio_logic import (search_matches, filter_matches, hidden_characters,
                                        hidden_character_tip, visible_text, natural_sort_key,
                                        load_json, save_json, counted)
import ssn_session

HERE = os.path.dirname(__file__)
TOOL = 'Sheet Studio'

# Left-panel sections: (section suffix, filter group used by filter_matches).
# 'group' + group key 'collection' is how filter_matches filters Sheet Collection.
SECTIONS = (('sets', 'sets'), ('collection', 'group'), ('revision', 'revision'),
            ('title_block', 'title_block'), ('checks', 'checks'))
GROUP_KEY = 'collection'
# Fixed columns that can be hidden (Number and Name never can).
FIXED_HIDEABLE = (('TitleBlock', 'Title block'), ('CurrentRevision', 'Current revision'))
FIXED_KEYS = ('Number', 'Name', 'TitleBlock', 'CurrentRevision')

try:
    text_type = unicode
except NameError:
    text_type = str


def columns_path():
    root = os.environ.get('APPDATA')
    if not root:
        raise EnvironmentError('APPDATA is unavailable')
    return os.path.join(root, 'Bainona', 'sheet_studio_columns.json')


def read_column_prefs():
    """Saved column choice; anything unreadable or malformed means the defaults."""
    try:
        data = load_json(columns_path(), {})
    except EnvironmentError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    params = data.get('parameters')
    hidden = data.get('hidden')
    params = [text_type(k) for k in params if isinstance(k, (str, text_type))] if isinstance(params, list) else []
    hidden = [text_type(k) for k in hidden if k in dict(FIXED_HIDEABLE)] if isinstance(hidden, list) else []
    return params, hidden


def _ui_guard(label):
    """Event handlers never raise into WPF: report, show in the footer, carry on."""
    def wrap(method):
        @wraps(method)
        def guarded(self, *args):
            try:
                return method(self, *args)
            except Exception as ex:
                report_error(label, ex, self.handler.output if getattr(self, 'handler', None) else None, TOOL)
                try:
                    self._set_message(u'{0} failed: {1}'.format(label, ex))
                except Exception:
                    pass  # The footer itself is unavailable; the error is already reported.
        return guarded
    return wrap


class SheetRow(object):
    """Detached row. Plain Python object; bindings are refreshed via Items.Refresh()."""

    def __init__(self, data, ticked=False):
        self.data = data
        self.Id = data['id']
        self.IsSelected = ticked
        number, name = data.get('number', u''), data.get('name', u'')
        self.Number = visible_text(number)
        self.Name = visible_text(name)
        self.NumberTip = hidden_character_tip(number)
        self.NameTip = hidden_character_tip(name)
        self.HasHidden = bool(hidden_characters(number + name))
        self.TitleBlock = data.get('title_block', u'')
        self.CurrentRevision = data.get('current_revision', u'')
        self.Params = Dictionary[String, Object]()
        for key, value in data.get('params', {}).items():
            self.Params[key] = value

    def sort_value(self, key):
        if key == 'Number':
            return self.data.get('number', u'')
        if key == 'Name':
            return self.data.get('name', u'')
        if key in ('TitleBlock', 'CurrentRevision'):
            return getattr(self, key)
        return self.data.get('params', {}).get(key, u'')


class SheetStudioWindow(OABaseWindow):
    def __init__(self, handler, generation):
        self._ready = False
        self.closed = False
        self.generation = generation
        self.handler = handler  # Roots the handler and its ExternalEvent with the window.
        self._busy = self._pending = False
        self._unresolved = False
        self._loaded_once = False
        self._allow_close = False
        self._rows, self._visible = [], []
        self._parameters, self._by_key = [], {}
        self._loaded_params = set()
        self._sets_list, self._set_members = [], {}
        self._has_collections = False
        self._filters = dict((group, set()) for unused, group in SECTIONS)
        self._sort_key, self._descending = 'Number', False
        self._saved_params, self._hidden_fixed = read_column_prefs()
        self._shown_params = list(self._saved_params)
        self._param_columns = []
        wpf.LoadComponent(self, os.path.join(HERE, 'SheetStudioNextUI.xaml'))
        OABaseWindow.__init__(self)
        self.UI_subtitle.Text = u'Sheets · {0}'.format(handler.title)

        grid = self.UI_sheets_grid
        self._fixed_columns = dict((col.SortMemberPath, col) for col in grid.Columns if col.SortMemberPath)
        self._header_tick = CheckBox()
        self._header_tick.ToolTip = 'Tick / untick all shown sheets'
        self._header_tick.HorizontalAlignment = HorizontalAlignment.Center
        self._header_tick.Click += self.UIe_tick_all
        grid.Columns[0].Header = self._header_tick
        self._collection = ObservableCollection[SheetRow]()
        grid.ItemsSource = self._collection
        self._tick_delegate = RoutedEventHandler(self.UIe_row_tick)
        grid.AddHandler(ToggleButton.ClickEvent, self._tick_delegate)
        # Right-click on a column header opens the column menu (wired here, not in XAML).
        grid.PreviewMouseRightButtonUp += self.UIe_grid_right_click
        enable_range_tick(grid, is_ticked=lambda row: row.IsSelected,
                          set_ticked=self._set_ticks, after=self._update_status)
        self._fixed_columns['Number'].SortDirection = ListSortDirection.Ascending
        self._apply_fixed_visibility()

        self._search_timer = DispatcherTimer()
        self._search_timer.Interval = TimeSpan.FromMilliseconds(220)
        self._search_timer.Tick += self.UIe_search_tick
        self._lifetime_timer = DispatcherTimer()
        self._lifetime_timer.Interval = TimeSpan.FromMilliseconds(500)
        self._lifetime_timer.Tick += self.UIe_lifetime_tick
        self.Closing += self.UIe_closing
        self.Closed += self.UIe_closed
        self._ready = True
        self._lifetime_timer.Start()
        self._update_controls()

    # ================================================================ requests
    def load(self):
        """Queue a fresh read of every sheet (first open, Refresh, new columns)."""
        self.UI_loading.Visibility = Visibility.Visible if not self._loaded_once else Visibility.Collapsed
        self.handler.submit(('load', tuple(self._shown_params)))

    def _submit_write(self, request):
        self.handler.submit(tuple(request) + (tuple(self._shown_params),))

    def receive(self, kind, data):
        if self.closed:
            return
        if kind == 'busy':
            self._busy, self._pending = data['busy'], data['pending']
            self._set_message(data['message'])
        elif kind == 'idle':
            self._busy, self._pending = False, data['pending']
            self._unresolved = data['unresolved']
        elif kind == 'load':
            self._apply_snapshot(data)
            self._set_message(data.get('message') or u'')
        elif kind == 'model_changed':
            if self._loaded_once:
                self.UI_changed_banner.Visibility = Visibility.Visible
        elif kind == 'error':
            self.UI_loading.Visibility = Visibility.Collapsed
            self._set_message(data['message'])
        self._update_controls()

    # ================================================================ snapshot
    def _apply_snapshot(self, data):
        ticked = set(row.Id for row in self._rows if row.IsSelected)
        # Placeholders belong to the Placeholders page, not this grid.
        self._rows = [SheetRow(r, r['id'] in ticked) for r in data['rows'] if not r.get('is_placeholder')]
        self._parameters = list(data.get('parameters', []))
        self._by_key = dict((p['key'], p) for p in self._parameters)
        self._loaded_params = set(data.get('loaded_parameters', []))
        self._shown_params = [k for k in self._shown_params if k in self._by_key]
        self._sets_list = list(data.get('sets_list', []))
        self._set_members = dict((name, set(ids)) for name, ids in data.get('sets', {}).items())
        self._has_collections = bool(data.get('has_collections'))
        self._loaded_once = True
        self.UI_loading.Visibility = Visibility.Collapsed
        self.UI_changed_banner.Visibility = Visibility.Collapsed
        self._build_param_columns()
        self._build_filters()
        self._refresh_rows()

    def _build_param_columns(self):
        grid = self.UI_sheets_grid
        for col in self._param_columns:
            grid.Columns.Remove(col)
        self._param_columns = []
        if self._sort_key not in FIXED_KEYS and self._sort_key not in self._shown_params:
            # The sorted column was hidden: fall back to Number, ascending.
            self._sort_key, self._descending = 'Number', False
            for col in grid.Columns:
                col.SortDirection = None
            self._fixed_columns['Number'].SortDirection = ListSortDirection.Ascending
        for key in self._shown_params:
            if key not in self._loaded_params:
                continue  # Arrives with the next load; never show a column of blanks.
            col = DataGridTextColumn()
            col.Header = self._by_key[key]['label']
            binding = Binding(u'Params[{0}]'.format(key))
            binding.Mode = BindingMode.OneWay
            col.Binding = binding
            col.SortMemberPath = key
            col.Width = DataGridLength(150)
            col.IsReadOnly = True
            col.ElementStyle = self.Resources['SSN_CellText']
            grid.Columns.Add(col)
            self._param_columns.append(col)
            if key == self._sort_key:
                col.SortDirection = ListSortDirection.Descending if self._descending else ListSortDirection.Ascending

    # ================================================================ filters
    def _option_values(self):
        counts = dict((group, {}) for unused, group in SECTIONS)
        for name, members in self._set_members.items():
            counts['sets'][name] = sum(1 for row in self._rows if row.Id in members)
        for row in self._rows:
            for group, value in (('group', row.data.get(GROUP_KEY) or u'(None)'),
                                 ('revision', row.CurrentRevision or u'(None)'),
                                 ('title_block', row.TitleBlock or u'(None)')):
                counts[group][value] = counts[group].get(value, 0) + 1
        hidden = sum(1 for row in self._rows if row.HasHidden)
        if hidden:
            counts['checks']['hidden'] = hidden
        return counts

    def _build_filters(self):
        counts = self._option_values()
        self.UI_section_collection.Visibility = Visibility.Visible if self._has_collections else Visibility.Collapsed
        if not self._has_collections:
            self._filters['group'].clear()
        for section, group in SECTIONS:
            panel = getattr(self, 'UI_filter_' + section)
            panel.Children.Clear()
            values = counts[group]
            # Prune values that vanished on refresh instead of trapping the user in an empty filter.
            self._filters[group].intersection_update(values.keys())
            if not values:
                panel.Children.Add(self._muted_text(u'None in this model'))
                continue
            for value in sorted(values, key=natural_sort_key):
                label = u'Hidden characters' if group == 'checks' else value
                panel.Children.Add(self._option(group, value, label, values[value]))
        self._update_badges()

    def _muted_text(self, text):
        block = TextBlock()
        block.Text = text
        block.Margin = Thickness(0, 2, 0, 6)
        block.SetResourceReference(TextBlock.ForegroundProperty, 'TextMuted')
        return block

    def _option(self, group, value, label, count):
        dock = DockPanel()
        dock.Margin = Thickness(0, 0, 0, 7)
        number = TextBlock()
        number.Text = str(count)
        number.Margin = Thickness(8, 0, 0, 0)
        number.SetResourceReference(TextBlock.ForegroundProperty, 'TextMuted')
        DockPanel.SetDock(number, Dock.Right)
        dock.Children.Add(number)
        box = CheckBox()
        text = TextBlock()
        text.Text = label
        text.TextTrimming = TextTrimming.CharacterEllipsis
        box.Content = text
        box.ToolTip = (u'Sheet or view names with an invisible character' if group == 'checks' else label)
        box.Tag = (group, value)
        box.IsChecked = value in self._filters[group]
        box.Click += self.UIe_filter_clicked
        dock.Children.Add(box)
        return dock

    def _filters_active(self):
        return any(self._filters.values()) or bool(self.UI_search.Text.strip())

    def _update_badges(self):
        for section, group in SECTIONS:
            count = len(self._filters[group])
            expander = getattr(self, 'UI_section_' + section)
            badge = getattr(self, 'UI_badge_' + section)
            getattr(self, 'UI_badge_{0}_text'.format(section)).Text = str(count)
            badge.Visibility = Visibility.Visible if count and not expander.IsExpanded else Visibility.Collapsed

    @_ui_guard('Filter')
    def UIe_filter_clicked(self, sender, args):
        group, value = sender.Tag
        if sender.IsChecked:
            self._filters[group].add(value)
        else:
            self._filters[group].discard(value)
        self._update_badges()
        self._refresh_rows()

    @_ui_guard('Filter section')
    def UIe_section_toggled(self, sender, args):
        if self._ready:
            self._update_badges()

    @_ui_guard('Clear filters')
    def UIe_clear_filters(self, sender, args):
        for values in self._filters.values():
            values.clear()
        self._search_timer.Stop()
        self.UI_search.Text = u''
        self._build_filters()
        self._refresh_rows()

    @_ui_guard('Search')
    def UIe_search_changed(self, sender, args):
        if not self._ready:
            return
        self.UI_search_hint.Visibility = Visibility.Collapsed if self.UI_search.Text else Visibility.Visible
        self._search_timer.Stop()
        self._search_timer.Start()

    @_ui_guard('Search')
    def UIe_search_tick(self, sender, args):
        self._search_timer.Stop()
        self._refresh_rows()

    # ================================================================ rows
    def _refresh_rows(self):
        query = self.UI_search.Text
        shown = [k for k in self._shown_params if k in self._loaded_params]
        visible = [row for row in self._rows
                   if search_matches(row.data, query, shown)
                   and filter_matches(row.data, self._filters, self._set_members, GROUP_KEY)]
        key = self._sort_key

        def order(row):
            return (natural_sort_key(row.sort_value(key)), natural_sort_key(row.data.get('number', u'')), row.Id)
        self._visible = sorted(visible, key=order, reverse=self._descending)
        self._collection.Clear()
        for row in self._visible:
            self._collection.Add(row)
        self._update_status()

    def _set_ticks(self, rows, value):
        for row in rows:
            row.IsSelected = bool(value)
        self.UI_sheets_grid.Items.Refresh()

    @_ui_guard('Tick')
    def UIe_row_tick(self, sender, args):
        source = args.OriginalSource
        if not isinstance(source, CheckBox) or Object.ReferenceEquals(source, self._header_tick):
            return
        # The TwoWay binding already wrote IsSelected; only counts need updating.
        self._update_status()

    @_ui_guard('Tick all')
    def UIe_tick_all(self, sender, args):
        value = not (self._visible and all(row.IsSelected for row in self._visible))
        self._set_ticks(self._visible, value)
        self._update_status()

    @_ui_guard('Sort')
    def UIe_sorting(self, sender, args):
        args.Handled = True
        key = args.Column.SortMemberPath
        if not key:
            return
        self._descending = (not self._descending) if key == self._sort_key else False
        self._sort_key = key
        for col in self.UI_sheets_grid.Columns:
            col.SortDirection = None
        args.Column.SortDirection = ListSortDirection.Descending if self._descending else ListSortDirection.Ascending
        self._refresh_rows()

    def _ticked(self):
        return [row for row in self._rows if row.IsSelected]

    def _update_status(self):
        total, shown = len(self._rows), len(self._visible)
        ticked = self._ticked()
        visible_ids = set(row.Id for row in self._visible)
        hidden_ticked = sum(1 for row in ticked if row.Id not in visible_ids)
        if self._filters_active():
            text = u'{0} of {1} shown'.format(shown, counted(total, 'sheet'))
        else:
            text = counted(total, 'sheet')
        text += u' · {0} ticked'.format(len(ticked))
        if hidden_ticked:
            text += u' ({0} hidden by filters)'.format(hidden_ticked)
        self.UI_status.Text = text
        active = self._filters_active()
        self.UI_filter_state.Visibility = Visibility.Visible if active else Visibility.Collapsed
        self.UI_filter_state_text.Text = u'Showing {0} of {1}  '.format(shown, total)
        loaded = self._loaded_once
        self.UI_empty_none.Visibility = Visibility.Visible if loaded and not total else Visibility.Collapsed
        self.UI_empty_nomatch.Visibility = Visibility.Visible if loaded and total and not shown else Visibility.Collapsed
        visible_ticked = sum(1 for row in self._visible if row.IsSelected)
        self._header_tick.IsChecked = (False if not visible_ticked else
                                       True if visible_ticked == shown else None)

    def _set_message(self, text):
        self.UI_message.Text = text or u''
        self.UI_message.ToolTip = text or None

    def _update_controls(self):
        idle = not (self._busy or self._pending or self._unresolved)
        self.UI_btn_sets.IsEnabled = idle and self._loaded_once
        # Stays usable while a refused request waits, so the user can retry it.
        self.UI_btn_refresh.IsEnabled = not (self._busy or self._unresolved)
        self.UI_btn_columns.IsEnabled = self._loaded_once
        if self._unresolved:
            self._set_message(u'Unresolved transaction. Close Sheet Studio and resolve Revit failures.')

    @_ui_guard('Refresh')
    def UIe_refresh(self, sender, args):
        if self._pending and not self._busy:
            self.handler.retry()  # Revit refused the last Raise; the request is still queued.
        else:
            self.load()

    # ================================================================ column menu
    def _new_menu(self):
        """A popup menu is outside the window tree: give it the window's resources."""
        menu = ContextMenu()
        try:
            # A ResourceDictionary may have several owners; theme colours then resolve in the popup.
            for dictionary in self.Resources.MergedDictionaries:
                menu.Resources.MergedDictionaries.Add(dictionary)
        except Exception:
            pass  # Menu still opens, with the default system colours.
        menu.Style = self.Resources['SSN_Menu']
        return menu

    def _menu_item(self, header, handler, tag=None, checkable=False, checked=False, enabled=True):
        item = MenuItem()
        item.Style = self.Resources['SSN_MenuItem']
        item.Header = header
        item.Tag = tag
        item.IsEnabled = enabled
        if checkable:
            item.IsCheckable = True
            item.IsChecked = checked
            item.StaysOpenOnClick = True
        item.Click += handler
        return item

    def _column_menu(self):
        menu = self._new_menu()
        for key, label in FIXED_HIDEABLE:
            menu.Items.Add(self._menu_item(label, self.UIe_column_toggled, ('fixed', key), True,
                                           key not in self._hidden_fixed))
        if self._parameters:
            menu.Items.Add(Separator())
        shown = set(self._shown_params)
        for spec in self._parameters:
            label = spec['label'] + (u'  (read-only)' if spec.get('readonly') else u'')
            menu.Items.Add(self._menu_item(label, self.UIe_column_toggled, ('param', spec['key']), True,
                                           spec['key'] in shown))
        menu.Items.Add(Separator())
        menu.Items.Add(self._menu_item(u'Show all', self.UIe_columns_show_all))
        menu.Items.Add(self._menu_item(u'Reset to default', self.UIe_columns_reset))
        return menu

    def _open_menu(self, menu, target, placement):
        menu.PlacementTarget = target
        menu.Placement = placement
        menu.IsOpen = True

    @_ui_guard('Columns')
    def UIe_columns_menu(self, sender, args):
        self._open_menu(self._column_menu(), self.UI_btn_columns, PlacementMode.Bottom)

    @_ui_guard('Columns')
    def UIe_grid_right_click(self, sender, args):
        node = args.OriginalSource
        while node is not None and not Object.ReferenceEquals(node, self.UI_sheets_grid):
            if isinstance(node, DataGridColumnHeader):
                args.Handled = True
                self._open_menu(self._column_menu(), self.UI_sheets_grid, PlacementMode.MousePoint)
                return
            if isinstance(node, Visual):
                node = VisualTreeHelper.GetParent(node)
            elif isinstance(node, FrameworkContentElement):
                node = node.Parent
            else:
                node = LogicalTreeHelper.GetParent(node)

    @_ui_guard('Columns')
    def UIe_column_toggled(self, sender, args):
        kind, key = sender.Tag
        if kind == 'fixed':
            if sender.IsChecked:
                self._hidden_fixed = [k for k in self._hidden_fixed if k != key]
            elif key not in self._hidden_fixed:
                self._hidden_fixed.append(key)
            self._apply_fixed_visibility()
        else:
            if sender.IsChecked and key not in self._shown_params:
                self._shown_params.append(key)
            elif not sender.IsChecked:
                self._shown_params = [k for k in self._shown_params if k != key]
            self._columns_changed()
        self._save_column_prefs()

    @_ui_guard('Columns')
    def UIe_columns_show_all(self, sender, args):
        self._hidden_fixed = []
        self._shown_params = [p['key'] for p in self._parameters]
        self._apply_fixed_visibility()
        self._columns_changed()
        self._save_column_prefs()

    @_ui_guard('Columns')
    def UIe_columns_reset(self, sender, args):
        self._hidden_fixed = []
        self._shown_params = []
        self._apply_fixed_visibility()
        self._columns_changed()
        self._save_column_prefs()

    def _columns_changed(self):
        if any(k not in self._loaded_params for k in self._shown_params):
            self.load()  # Values for a new column are read in Execute.
        else:
            self._build_param_columns()
            self._refresh_rows()

    def _apply_fixed_visibility(self):
        for key, unused in FIXED_HIDEABLE:
            self._fixed_columns[key].Visibility = (Visibility.Collapsed if key in self._hidden_fixed
                                                   else Visibility.Visible)

    def _save_column_prefs(self):
        # Keep keys that belong to other models (parameter ids differ per project).
        foreign = [k for k in self._saved_params if k not in self._by_key]
        self._saved_params = list(self._shown_params) + foreign
        try:
            error = save_json(columns_path(), {'version': 1, 'parameters': self._saved_params,
                                               'hidden': list(self._hidden_fixed)})
        except EnvironmentError as ex:
            error = text_type(ex)
        if error:
            self._set_message(u'Column choice not saved: {0}'.format(error))

    # ================================================================ sets
    @_ui_guard('Sets')
    def UIe_sets_menu(self, sender, args):
        ticked = len(self._ticked())
        has_sets = bool(self._sets_list)
        menu = self._new_menu()
        menu.Items.Add(self._menu_item(u'Create set from {0}…'.format(counted(ticked, 'ticked sheet')),
                                       self.UIe_set_create, enabled=ticked > 0))
        menu.Items.Add(self._menu_item(u'Add {0} to set…'.format(counted(ticked, 'ticked sheet')),
                                       self.UIe_set_add, enabled=ticked > 0 and has_sets))
        menu.Items.Add(self._menu_item(u'Remove {0} from set…'.format(counted(ticked, 'ticked sheet')),
                                       self.UIe_set_remove, enabled=ticked > 0 and has_sets))
        menu.Items.Add(Separator())
        menu.Items.Add(self._menu_item(u'Delete set…', self.UIe_set_delete, enabled=has_sets))
        self._open_menu(menu, self.UI_btn_sets, PlacementMode.Bottom)

    def _idle(self):
        return not (self._busy or self._pending or self._unresolved)

    @_ui_guard('Create set')
    def UIe_set_create(self, sender, args):
        ticked = self._ticked()
        if not ticked or not self._idle():
            return
        dialog = SaveSetDialog(len(ticked), [s['name'] for s in self._sets_list], self)
        dialog.ShowDialog()
        if dialog.result_name:
            self._submit_write(('set_create', dialog.result_name,
                                tuple(row.Id for row in ticked), dialog.result_overwrite))

    @_ui_guard('Add to set')
    def UIe_set_add(self, sender, args):
        self._pick_and_submit('add', 'set_add')

    @_ui_guard('Remove from set')
    def UIe_set_remove(self, sender, args):
        self._pick_and_submit('remove', 'set_remove')

    @_ui_guard('Delete set')
    def UIe_set_delete(self, sender, args):
        self._pick_and_submit('delete', 'set_delete')

    def _pick_and_submit(self, mode, action):
        ticked = self._ticked()
        if not self._idle() or (mode != 'delete' and not ticked):
            return
        dialog = PickSetDialog(self._sets_list, mode, [row.Id for row in ticked], self)
        dialog.ShowDialog()
        target = dialog.result_set
        if target is None:
            return
        if mode == 'delete':
            self._submit_write((action, target['id']))
        else:
            self._submit_write((action, target['id'], tuple(row.Id for row in ticked)))

    # ================================================================ lifetime
    def UIe_lifetime_tick(self, sender, args):
        generation = envvars.get_pyrevit_env_var(envvars.SESSIONUUID_ENVVAR)
        if generation != self.generation:
            self.close_for_context(u'pyRevit Reload — Sheet Studio closed')

    def close_for_context(self, message):
        self._set_message(message)
        self._allow_close = True  # Mandatory lifecycle close; never delay a document switch.
        self.Close()

    def UIe_closing(self, sender, args):
        if self._allow_close:
            return
        if self._busy or self._pending:
            args.Cancel = True
            self._set_message(u'Wait for the Revit operation to finish before closing.')

    def UIe_closed(self, sender, args):
        if self.closed:
            return
        self.closed = True
        self._search_timer.Stop()
        self._lifetime_timer.Stop()
        self._search_timer.Tick -= self.UIe_search_tick
        self._lifetime_timer.Tick -= self.UIe_lifetime_tick
        self.Closing -= self.UIe_closing
        self.Closed -= self.UIe_closed
        self.UI_sheets_grid.RemoveHandler(ToggleButton.ClickEvent, self._tick_delegate)
        self.UI_sheets_grid.PreviewMouseRightButtonUp -= self.UIe_grid_right_click
        self._header_tick.Click -= self.UIe_tick_all
        self.handler.dispose()
        ssn_session.release(AppDomain.CurrentDomain, self)
        self._rows, self._visible = [], []
        self.UI_sheets_grid.ItemsSource = None


# ==================================================================== dialogs
# Detached modal dialogs: no Revit access. Their results become queued requests.

class SaveSetDialog(OABaseWindow):
    def __init__(self, ticked_count, existing_names, owner):
        self._existing = [text_type(n).strip().lower() for n in existing_names]
        self.result_name = None
        self.result_overwrite = False
        wpf.LoadComponent(self, os.path.join(HERE, 'SaveSetUI.xaml'))
        OABaseWindow.__init__(self)
        self.Owner = owner
        self.UI_scope.Text = u'Save {0} as a new View/Sheet Set'.format(counted(ticked_count, 'ticked sheet'))
        self._validate()
        self.Loaded += self.UIe_loaded

    def UIe_loaded(self, sender, args):
        self.UI_set_name.Focus()

    def _validate(self):
        name = self.UI_set_name.Text.strip()
        error = validate_set_name(name) if name else u''
        duplicate = bool(name) and not error and name.lower() in self._existing
        replace = bool(self.UI_replace_existing.IsChecked)
        self.UI_replace_existing.Visibility = Visibility.Visible if duplicate else Visibility.Collapsed
        if duplicate:
            error = (u'A set named "{0}" exists; its sheets will be replaced.'.format(name) if replace
                     else u'A set named "{0}" already exists. Tick below to replace it.'.format(name))
        self.UI_validation_error.Text = error
        self.UI_validation_error.Visibility = Visibility.Visible if error else Visibility.Collapsed
        self.UI_btn_save.IsEnabled = bool(name) and not validate_set_name(name) and (not duplicate or replace)

    def UIe_set_name_changed(self, sender, args):
        self._validate()

    def UIe_replace_checked(self, sender, args):
        self._validate()

    def UIe_btn_save(self, sender, args):
        if self.UI_btn_save.IsEnabled:
            self.result_name = self.UI_set_name.Text.strip()
            self.result_overwrite = bool(self.UI_replace_existing.IsChecked)
            self.Close()

    def UIe_btn_cancel(self, sender, args):
        self.Close()


class PickSetDialog(OABaseWindow):
    TEXT = {
        'add': ('Add to View/Sheet Set', u'Add {0} to a set', 'Add to set',
                u'{0} of the ticked sheets are already in this set.'),
        'remove': ('Remove from View/Sheet Set', u'Remove {0} from a set', 'Remove from set',
                   u'{0} of the ticked sheets are in this set and will be removed.'),
        'delete': ('Delete View/Sheet Set', u'Choose the set to delete', 'Delete set',
                   u'Deletes the set only. Its sheets and views stay in the model.'),
    }

    def __init__(self, sets_list, mode, ticked_ids, owner):
        self._sets = list(sets_list)
        self._mode = mode
        self._ticked = set(ticked_ids)
        self.result_set = None
        wpf.LoadComponent(self, os.path.join(HERE, 'PickSetUI.xaml'))
        OABaseWindow.__init__(self)
        self.Owner = owner
        title, scope, action, unused = self.TEXT[mode]
        self.UI_title.Text = title
        self.UI_scope.Text = scope.format(counted(len(self._ticked), 'ticked sheet'))
        self.UI_btn_action.Content = action
        if mode == 'delete':
            self.UI_btn_action.SetResourceReference(self.UI_btn_action.StyleProperty, 'BrandDangerButton')
        for item in self._sets:
            self.UI_set_choice.Items.Add(u'{0}  ({1})'.format(item['name'], counted(len(item['member_ids']), 'member')))
        self.UI_btn_action.IsEnabled = bool(self._sets)
        if self._sets:
            self.UI_set_choice.SelectedIndex = 0
        else:
            self.UI_confirm_message.Text = u'No View/Sheet Sets in this model.'

    def UIe_set_selected(self, sender, args):
        index = self.UI_set_choice.SelectedIndex
        if index < 0:
            return
        template = self.TEXT[self._mode][3]
        if self._mode == 'delete':
            self.UI_confirm_message.Text = template
        else:
            inside = len(self._ticked & set(self._sets[index]['member_ids']))
            self.UI_confirm_message.Text = template.format(inside)

    def UIe_btn_action(self, sender, args):
        index = self.UI_set_choice.SelectedIndex
        if 0 <= index < len(self._sets):
            self.result_set = self._sets[index]
            self.Close()

    def UIe_btn_cancel(self, sender, args):
        self.Close()
