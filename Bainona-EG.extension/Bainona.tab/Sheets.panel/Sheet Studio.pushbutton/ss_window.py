# -*- coding: utf-8 -*-
"""Sheet Studio P1a. WPF handlers operate ONLY on detached display data."""
import os
import io
import time
import traceback
from functools import wraps
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Windows.Forms')
# ListSortDirection: System.ComponentModel.TypeConverter on .NET 8 (Revit 2025+),
# System.dll on .NET Framework (Revit 2022-2024). Reference whichever exists.
# Graphics similarly lives in System.Drawing.Common on .NET 8.
for _asm in ('System.ComponentModel.TypeConverter', 'System', 'System.Drawing.Common', 'System.Drawing'):
    try:
        clr.AddReference(_asm)
    except Exception:  # noqa: BLE001 -- absent on the other runtime, by design
        pass

# pyRevit must be imported before 'import wpf': it sets up the paths that
# make IronPython's wpf module loadable in a ribbon-button run
# (RampBuilder / Link Manager precedent). Without it: 'No module named _wpf'.
from pyrevit import script as _pyrevit_paths  # noqa: F401
import wpf
from System import Action, Object, String, IntPtr
from System.Collections.Generic import Dictionary
from System.Collections.ObjectModel import ObservableCollection
from System.ComponentModel import ListSortDirection
from System.Windows import (Visibility, Thickness, HorizontalAlignment, VerticalAlignment,
                            FrameworkElementFactory, DataTemplate, WindowStartupLocation,
                            WindowState, SystemParameters, TextTrimming, RoutedEventHandler)
from System.Windows.Controls import (CheckBox, TextBlock, StackPanel, DockPanel, Dock,
                                    Orientation, DataGridTextColumn, DataGridTemplateColumn,
                                    DataGridLength, ScrollViewer)
from System.Windows.Controls.Primitives import ToggleButton, ButtonBase
from System.Windows.Data import Binding, BindingMode
from System.Windows.Input import Key, Keyboard, ModifierKeys
from System.Windows.Media import VisualTreeHelper
from System.Windows.Threading import DispatcherPriority
from System.Windows.Forms import Screen
from System.Windows.Interop import HwndSource, WindowInteropHelper
from System.Drawing import Graphics

from bainona.wpf import OABaseWindow
from bainona.sheet_studio_logic import (natural_sort_key, search_matches, filter_matches,
                                        normalise_state, save_json, preference_path,
                                        visible_text, hidden_characters, hidden_character_tip,
                                        fit_geometry, tick_range)

HERE = os.path.dirname(__file__)
GRID_NAMES = ('UI_sheets_grid', 'UI_placeholders_grid', 'UI_rev_matrix_grid')
DISPLAY_FIELDS = {'Number': 'number', 'Name': 'name', 'TitleBlock': 'title_block',
                  'CurrentRev': 'current_revision', 'RevDate': 'revision_date',
                  'DrawnBy': 'drawn_by', 'CheckedBy': 'checked_by', 'Views': 'views',
                  'InSheetList': 'in_sheet_list'}


def content_text(value):
    """TextBlock bypasses WPF AccessText underscore processing on all controls."""
    block = TextBlock()
    block.Text = unicode(value or '')
    block.TextTrimming = TextTrimming.CharacterEllipsis
    block.ToolTip = block.Text
    return block


def report_ui_error(window, handler):
    details = traceback.format_exc()
    path = os.path.join(os.environ.get('APPDATA', ''), 'Bainona', 'sheet_studio', 'errors.log')
    message = u'Something went wrong — details saved to errors.log'
    try:
        folder = os.path.dirname(path)
        if not os.path.isdir(folder):
            os.makedirs(folder)
        with io.open(path, 'a', encoding='utf-8') as stream:
            stream.write(u'\n{0} {1}\n{2}'.format(time.strftime('%Y-%m-%d %H:%M:%S'), handler, details))
    except Exception as ex:
        message = u'Something went wrong — errors.log could not be saved'
        details += u'\nLog failure: ' + unicode(ex)
    target = window if hasattr(window, 'UI_status') else window.Owner
    if target is not None:
        target._ui_error = message
        target.UI_status.Text = message
        target.UI_status.ToolTip = details
        target.UI_status.SetResourceReference(TextBlock.ForegroundProperty, 'BrandWarning')
    if hasattr(window, 'UI_error'):
        window.UI_error.Text = message
        window.UI_error.ToolTip = details


def guard_ui_handlers(cls):
    """Wrap local AND inherited chrome handlers before LoadComponent wires them."""
    def guarded(method):
        @wraps(method)
        def invoke(self, *args):
            try:
                return method(self, *args)
            except Exception:
                report_ui_error(self, method.__name__)
        return invoke
    for name in dir(cls):
        method = getattr(cls, name)
        if name.startswith('UIe_') and callable(method):
            setattr(cls, name, guarded(method))
    return cls


class SheetRow(object):
    def __init__(self, data, revisions, ticked=False):
        self.data = data
        self.Id = data['id']
        self.UniqueId = data['unique_id']
        self.IsSelected = ticked
        self.IsStaged = False
        self.State = 'Placeholder' if data['is_placeholder'] else 'Sheet'
        self.SheetGroup = ''
        self.Params = Dictionary[String, Object]()
        for key, value in data['params'].items():
            self.Params[key] = value
        for prop, key in DISPLAY_FIELDS.items():
            setattr(self, prop, visible_text(data[key]) if prop in ('Number', 'Name') else data[key])
            # Display aliases also let pure search inspect every shown column.
            data['params'][prop] = data[key]
        self.HasHidden = bool(hidden_characters(data['number'] + data['name']))
        self.NumberTip = hidden_character_tip(data['number'])
        self.NameTip = hidden_character_tip(data['name'])
        self.Warning = u'⚠' if self.HasHidden else ''
        self.HiddenTip = hidden_character_tip(data['number'] + data['name'])

    def build_membership(self, revisions):
        data = self.data
        self.Membership = Dictionary[String, Object]()
        self.Locks = Dictionary[String, Object]()
        self.RevisionTips = Dictionary[String, Object]()
        for rev in revisions:
            key = str(rev['id'])
            present = rev['id'] in data['all_revisions']
            cloud = rev['id'] in data['cloud_revisions']
            self.Membership[key] = present
            self.Locks[key] = u'\U0001f512' if cloud else ''
            self.RevisionTips[key] = ('Cloud-driven (inferred): in all revisions, absent from additional revisions.'
                                      if cloud else 'Additional revision (may also have clouds).' if present
                                      else 'Not on this sheet.')


class RevisionRow(object):
    def __init__(self, data):
        for prop, key in (('Seq', 'sequence'), ('Rev', 'number'), ('Date', 'date'),
                          ('Description', 'description'), ('Issued', 'issued')):
            setattr(self, prop, data[key])


@guard_ui_handlers
class OA_ColumnsWindow(OABaseWindow):
    def __init__(self, specs, selected, owner):
        self._ready = False
        self._specs = specs
        self.selected = set(selected)
        self.result_columns = None
        wpf.LoadComponent(self, os.path.join(HERE, 'ColumnsUI.xaml'))
        super(OA_ColumnsWindow, self).__init__()
        self.Owner = owner
        self.Height = min(self.Height, owner.Height-24)
        self._ready = True
        self._populate()

    def _populate(self):
        self.UI_choices.Children.Clear()
        query = self.UI_search.Text.lower()
        previous = None
        ordered = sorted(self._specs, key=lambda p: (p['group'], p['key'] not in self.selected,
                                                    natural_sort_key(p['label'])))
        for spec in ordered:
            if query not in spec['label'].lower():
                continue
            heading = spec['group']
            if heading != previous:
                title = content_text(heading)
                title.Margin = Thickness(0, 8, 0, 12)
                title.SetResourceReference(TextBlock.ForegroundProperty, 'TextSecondary')
                self.UI_choices.Children.Add(title)
                previous = heading
            box = CheckBox()
            panel = DockPanel()
            if spec['readonly']:
                tag = content_text('read-only')
                tag.FontSize = 10
                tag.Margin = Thickness(10, 0, 0, 0)
                tag.SetResourceReference(TextBlock.ForegroundProperty, 'TextMuted')
                DockPanel.SetDock(tag, Dock.Right)
                panel.Children.Add(tag)
            panel.Children.Add(content_text(spec['label']))
            box.Content = panel
            box.Tag = spec['key']
            box.IsChecked = spec['key'] in self.selected
            box.ToolTip = 'Read-only parameter' if spec['readonly'] else 'Writable parameter (read-only in this phase)'
            box.Margin = Thickness(0, 0, 0, 10)
            box.Click += self.UIe_choice_clicked
            self.UI_choices.Children.Add(box)

    def UIe_choice_clicked(self, sender, e):
        if sender.IsChecked:
            self.selected.add(sender.Tag)
        else:
            self.selected.discard(sender.Tag)

    def UIe_search_changed(self, sender, e):
        if self._ready:
            self._populate()

    def UIe_use(self, sender, e):
        self.result_columns = [p['key'] for p in self._specs if p['key'] in self.selected]
        self.Close()

    def UIe_cancel(self, sender, e):
        self.Close()


@guard_ui_handlers
class OA_SheetStudioWindow(OABaseWindow):
    def __init__(self, snapshot, session_state=None, owner_handle=None):
        self._ready = False
        self.result_action = 'close'
        self.result_payload = {}
        self.session_state = normalise_state(session_state)
        if self.session_state['document_key'] != snapshot['document_key']:
            self.session_state['anchors'] = {}
            self.session_state['scroll'] = {}
        self._snapshot = snapshot
        self._specs = snapshot['parameters']
        self._by_key = dict((p['key'], p) for p in self._specs)
        self._filters = self.session_state['filters']
        self._sort = self.session_state['sort']
        self._pref_error = ''
        self._ui_error = ''
        self._owner_handle = owner_handle
        self._last_tick = {}
        self._built_grids = set([GRID_NAMES[0]])
        self._restored_grids = set()
        ticks = self.session_state['ticks'] if self.session_state['document_key'] == snapshot['document_key'] else {}
        self._rows = [SheetRow(r, snapshot['revisions'], ticks.get(str(r['id'])) == r['unique_id']) for r in snapshot['rows']]
        self._ticked_ids = set(r.Id for r in self._rows if r.IsSelected)
        self._sheets = [r for r in self._rows if not r.data['is_placeholder']]
        self._placeholders = [r for r in self._rows if r.data['is_placeholder']]
        wpf.LoadComponent(self, os.path.join(HERE, 'SheetStudioUI.xaml'))
        super(OA_SheetStudioWindow, self).__init__()
        # Column headers have their own name scope under wpf.LoadComponent.
        self.UI_tick_all = self.UI_sheets_grid.Columns[0].Header
        self.UI_subtitle.Text = u'{0} · {1} sheets'.format(snapshot['title'], len(self._sheets))
        self.UI_subtitle.ToolTip = 'Read-only · {0} placeholders'.format(len(self._placeholders))
        self._collections = {}
        for name in GRID_NAMES:
            collection = ObservableCollection[SheetRow]()
            self._collections[name] = collection
            getattr(self, name).ItemsSource = collection
        self._group_options = [(p['key'], p['label']) for p in self._specs]
        if snapshot['has_collections']:
            self._group_options.insert(0, ('collection', 'Sheet Collection'))
        self._group_options.append(('title_block', 'Title Block'))
        default = 'title_block'
        for name in ('Sheet Group', 'Discipline', 'Sheet Collection'):
            match = [p['key'] for p in self._specs if p['name'] == name]
            if name == 'Sheet Collection' and snapshot['has_collections']:
                match = ['collection']
            if match:
                default = match[0]
                break
        keys = [key for key, label in self._group_options]
        saved = self.session_state['group_by']
        self._group_key = snapshot.get('group_by', saved if saved in keys else default)
        self.UI_group_by.ItemsSource = [label for key, label in self._group_options]
        self.UI_group_by.SelectedIndex = keys.index(self._group_key)
        self.UI_sheets_search.Text = self.session_state['search']
        self._selected_columns = snapshot.get('selected_columns', [])
        self._extra_columns = {}
        self._apply_columns()
        self._assign_sort_keys()
        self._restore_geometry()
        self.UI_tabs.SelectedIndex = self.session_state['tab']
        self._ready = True
        self._build_filters()
        self._refresh_rows()
        self._restore_layout()
        self._ensure_tab()
        self.Loaded += self.UIe_loaded
        self.UI_tabs.SelectionChanged += self.UIe_tab_changed
        self.Closing += self.UIe_closing

    def _group_value(self, row):
        return row.data['params'].get(self._group_key, row.data.get(self._group_key, '')) or u'(None)'

    def _build_filters(self):
        self._ready = False
        for row in self._rows:
            row.SheetGroup = self._group_value(row)
            row.data['params']['SheetGroup'] = row.SheetGroup
        for grid in (self.UI_sheets_grid, self.UI_placeholders_grid):
            for col in grid.Columns:
                if isinstance(col, DataGridTextColumn) and col.Binding.Path.Path == 'SheetGroup':
                    col.Header = dict(self._group_options)[self._group_key]
        counts = {'sets': dict((name, sum(r.Id in ids for r in self._sheets)) for name, ids in self._snapshot['sets'].items()),
                  'group': {}, 'revision': {}, 'title_block': {},
                  'checks': {'hidden': sum(r.HasHidden for r in self._sheets)}}
        for row in self._sheets:
            for group, value in (('group', self._group_value(row)),
                                  ('revision', row.CurrentRev or u'(None)'), ('title_block', row.TitleBlock)):
                counts[group][value] = counts[group].get(value, 0) + 1
        for group, values in counts.items():
            panel = getattr(self, 'UI_filter_' + group)
            panel.Children.Clear()
            # Prune removed sets / values on refresh instead of trapping users in an empty filter.
            self._filters[group] = [v for v in self._filters[group] if v in values]
            if not values:
                text = TextBlock()
                text.Text = 'None available'
                text.SetResourceReference(TextBlock.ForegroundProperty, 'TextMuted')
                panel.Children.Add(text)
            for value in sorted(values, key=natural_sort_key):
                dock = DockPanel()
                dock.Margin = Thickness(0, 0, 0, 8)
                count = TextBlock()
                count.Text = str(values[value])
                count.SetResourceReference(TextBlock.ForegroundProperty, 'TextMuted')
                DockPanel.SetDock(count, Dock.Right)
                dock.Children.Add(count)
                box = CheckBox()
                box.Content = content_text('Hidden characters ({0})'.format(values[value]) if group == 'checks' else value)
                box.ToolTip = value
                box.Tag = (group, value)
                box.IsChecked = value in self._filters[group]
                box.Click += self.UIe_filter_clicked
                dock.Children.Add(box)
                panel.Children.Add(dock)
        self._ready = True

    def _ensure_tab(self):
        index = self.UI_tabs.SelectedIndex
        if index == 3:
            self.UI_export_preview.ContentTemplate = self.Resources['ExportPreview']
            return
        if index not in (1, 2):
            return
        name = GRID_NAMES[index]
        if name in self._built_grids:
            return
        self._built_grids.add(name)
        if index == 1:
            self._build_placeholder_grid()
            self._apply_columns(('UI_placeholders_grid',))
        else:
            for row in self._sheets:
                row.build_membership(self._snapshot['revisions'])
            revisions = ObservableCollection[RevisionRow]()
            for data in self._snapshot['revisions']:
                revisions.Add(RevisionRow(data))
            self.UI_revisions_grid.ItemsSource = revisions
            self.UI_revisions_grid_empty.Visibility = Visibility.Collapsed if revisions.Count else Visibility.Visible
            self._build_matrix()
        self._assign_sort_keys()
        self._refresh_rows()
        self._restore_layout(names=(name,))

    def _build_placeholder_grid(self):
        grid = self.UI_placeholders_grid
        col = DataGridTemplateColumn()
        col.Width = DataGridLength(42)
        col.CanUserSort = False
        root = FrameworkElementFactory(CheckBox)
        binding = Binding('IsSelected')
        binding.Mode = BindingMode.TwoWay
        root.SetBinding(ToggleButton.IsCheckedProperty, binding)
        root.SetValue(CheckBox.HorizontalAlignmentProperty, HorizontalAlignment.Center)
        root.SetValue(CheckBox.VerticalAlignmentProperty, VerticalAlignment.Center)
        # Routed Click is attached once to the grid; avoid FEF delegate overloads.
        template = DataTemplate()
        template.VisualTree = root
        col.CellTemplate = template
        grid.Columns.Add(col)
        grid.AddHandler(ButtonBase.ClickEvent, RoutedEventHandler(self.UIe_row_check_clicked))
        for header, path, width, style in (('⚠', 'Warning', 28, 'WarningCell'),
                ('Number', 'Number', 120, 'NumberCell'), ('Name', 'Name', 260, 'NameCell'),
                ('Sheet Group', 'SheetGroup', 230, 'CellText'), ('State', 'State', 140, 'CellText')):
            col = DataGridTextColumn()
            col.Header = dict(self._group_options)[self._group_key] if path == 'SheetGroup' else header
            col.Binding = Binding(path)
            col.Width = DataGridLength(width)
            col.MinWidth = 140 if path == 'Name' else 24
            col.ElementStyle = self.Resources[style]
            grid.Columns.Add(col)

    def _apply_columns(self, names=('UI_sheets_grid', 'UI_placeholders_grid')):
        for grid_name in names:
            if grid_name not in self._built_grids:
                continue
            grid = getattr(self, grid_name)
            for col in self._extra_columns.get(grid_name, []):
                grid.Columns.Remove(col)
            cols = []
            for key in self._selected_columns:
                col = DataGridTextColumn()
                col.Header = self._by_key[key]['label']
                col.Binding = Binding('Params[{0}]'.format(key))
                col.Binding.Mode = BindingMode.OneWay
                col.SortMemberPath = key
                col.Width = DataGridLength(150)
                col.IsReadOnly = True
                col.ElementStyle = self.Resources['CellText']
                after_name = next(i+1 for i, c in enumerate(grid.Columns)
                                  if isinstance(c, DataGridTextColumn) and c.Binding.Path.Path == 'Name')
                grid.Columns.Insert(after_name+len(cols), col)
                cols.append(col)
            self._extra_columns[grid_name] = cols

    def _build_matrix(self):
        grid = self.UI_rev_matrix_grid
        grid.Sorting += self.UIe_grid_sorting
        for rev in self._snapshot['revisions']:
            key = str(rev['id'])
            col = DataGridTemplateColumn()
            col.Header = content_text(rev['number'])
            col.Header.ToolTip = u'Seq {0} · {1} · {2} · {3}'.format(
                rev['sequence'], rev['number'], rev['date'], rev['description'])
            col.Width = DataGridLength(100)
            col.IsReadOnly = True
            col.CanUserSort = False
            root = FrameworkElementFactory(StackPanel)
            root.SetValue(StackPanel.OrientationProperty, Orientation.Horizontal)
            root.SetValue(StackPanel.HorizontalAlignmentProperty, HorizontalAlignment.Center)
            root.SetValue(StackPanel.VerticalAlignmentProperty, VerticalAlignment.Center)
            root.SetBinding(StackPanel.ToolTipProperty, Binding('RevisionTips[{0}]'.format(key)))
            check = FrameworkElementFactory(CheckBox)
            binding = Binding('Membership[{0}]'.format(key))
            binding.Mode = BindingMode.OneWay
            check.SetBinding(ToggleButton.IsCheckedProperty, binding)
            check.SetValue(CheckBox.IsHitTestVisibleProperty, False)
            check.SetValue(CheckBox.FocusableProperty, False)
            root.AppendChild(check)
            lock = FrameworkElementFactory(TextBlock)
            lock.SetBinding(TextBlock.TextProperty, Binding('Locks[{0}]'.format(key)))
            lock.SetValue(TextBlock.MarginProperty, Thickness(4, 0, 0, 0))
            root.AppendChild(lock)
            template = DataTemplate()
            template.VisualTree = root
            col.CellTemplate = template
            grid.Columns.Insert(grid.Columns.Count-1, col)

    def _assign_sort_keys(self):
        for name in GRID_NAMES:
            for col in getattr(self, name).Columns:
                if isinstance(col, DataGridTextColumn) and not col.SortMemberPath:
                    col.SortMemberPath = col.Binding.Path.Path

    def _value(self, row, key):
        return row.data['params'].get(key, getattr(row, key, ''))

    def _refresh_rows(self):
        shown = [c.SortMemberPath for c in self.UI_sheets_grid.Columns if c.SortMemberPath]
        visible = [r for r in self._sheets if search_matches(r.data, self.UI_sheets_search.Text, shown)
                   and filter_matches(r.data, self._filters, self._snapshot['sets'], self._group_key)]
        self._visible = visible
        for name, rows in ((GRID_NAMES[0], visible), (GRID_NAMES[1], self._placeholders), (GRID_NAMES[2], self._sheets)):
            if name not in self._built_grids:
                continue
            key = self._sort.get(name + ':key', 'Number')
            reverse = self._sort.get(name + ':direction') == 'desc'
            ordered = sorted(rows, key=lambda r: (natural_sort_key(self._value(r, key)), r.Id), reverse=reverse)
            collection = self._collections[name]
            collection.Clear()
            for row in ordered:
                collection.Add(row)
            grid = getattr(self, name)
            for col in grid.Columns:
                col.SortDirection = (ListSortDirection.Descending if reverse else ListSortDirection.Ascending) if col.SortMemberPath == key else None
            empty = getattr(self, name + '_empty')
            empty.Visibility = Visibility.Collapsed if ordered else Visibility.Visible
        self.UI_filter_count.Text = '{0} of {1} sheets'.format(len(visible), len(self._sheets))
        active = sum(len(v) for v in self._filters.values()) + bool(self.UI_sheets_search.Text.strip())
        self.UI_filters_active.Visibility = Visibility.Visible if active else Visibility.Collapsed
        self.UI_filters_active_text.Text = u'Filters active ({0}) · '.format(active)
        self._update_status()

    def _update_status(self):
        ticked = len(self._ticked_ids)
        self.UI_ticked.Text = '{0} ticked'.format(ticked)
        self.UI_placeholder_status.Text = u'{0} placeholders · {1} ticked'.format(len(self._placeholders), ticked)
        self.UI_status.Text = u'Showing {0} of {1} sheets · {2} ticked'.format(len(self._visible), len(self._sheets), ticked)
        if self._pref_error:
            self.UI_status.Text += ' · Preferences could not be saved'
            self.UI_status.ToolTip = self._pref_error
        if self._ui_error:
            self.UI_status.Text = self._ui_error
            self.UI_status.SetResourceReference(TextBlock.ForegroundProperty, 'BrandWarning')
        count = sum(r.IsSelected for r in self._visible)
        self.UI_tick_all.IsChecked = True if self._visible and count == len(self._visible) else None if count else False

    def UIe_filter_clicked(self, sender, e):
        group, value = sender.Tag
        selected = self._filters[group]
        if sender.IsChecked and value not in selected:
            selected.append(value)
        elif not sender.IsChecked and value in selected:
            selected.remove(value)
        self._refresh_rows()

    def UIe_group_changed(self, sender, e):
        if self._ready and self.UI_group_by.SelectedIndex >= 0:
            self._group_key = self._group_options[self.UI_group_by.SelectedIndex][0]
            self._filters['group'] = []
            if self._group_key in self._by_key and self._group_key not in self._snapshot.get('loaded_parameters', []):
                self._request_refresh('group')
                return
            self._build_filters()
            self._refresh_rows()

    def UIe_sheets_search_changed(self, sender, e):
        if self._ready:
            self._refresh_rows()

    def UIe_clear_filters(self, sender, e):
        for group in self._filters:
            self._filters[group] = []
        self.UI_sheets_search.Text = ''
        self._build_filters()
        self._refresh_rows()

    def UIe_grid_sorting(self, sender, e):
        e.Handled = True
        key = e.Column.SortMemberPath
        if not key:
            return
        name = sender.Name
        self._sort[name + ':direction'] = ('desc' if self._sort.get(name + ':key') == key and self._sort.get(name + ':direction') != 'desc' else 'asc')
        self._sort[name + ':key'] = key
        self._refresh_rows()

    def UIe_row_check_clicked(self, sender, e):
        # Direct assignment avoids reliance on the order of TwoWay source updates.
        if not isinstance(sender, CheckBox):
            sender = e.OriginalSource
        if isinstance(sender, CheckBox) and isinstance(sender.DataContext, SheetRow) and sender.IsHitTestVisible:
            grid = next((g for g in self._ancestors(sender) if getattr(g, 'Name', '') in GRID_NAMES), None)
            row = sender.DataContext
            ids = [r.Id for r in self._collections[grid.Name]] if grid else [row.Id]
            chosen = tick_range(ids, self._last_tick.get(grid.Name), row.Id) if grid and Keyboard.Modifiers & ModifierKeys.Shift else [row.Id]
            for item in self._rows:
                if item.Id in chosen:
                    self._set_tick(item, bool(sender.IsChecked))
            if grid:
                self._last_tick[grid.Name] = row.Id
            self._refresh_ticks()
        self._update_status()

    def _set_tick(self, row, value):
        row.IsSelected = value
        if value:
            self._ticked_ids.add(row.Id)
        else:
            self._ticked_ids.discard(row.Id)

    def _refresh_ticks(self):
        for name in self._built_grids:
            getattr(self, name).Items.Refresh()
        self._update_status()

    def _ancestors(self, node):
        while node is not None:
            yield node
            node = VisualTreeHelper.GetParent(node)

    def UIe_select_visible(self, sender, e):
        for row in self._visible:
            self._set_tick(row, not row.IsSelected if sender.Tag == 'invert' else sender.Tag == 'all')
        self._refresh_ticks()

    def UIe_grid_key_down(self, sender, e):
        if e.Key == Key.Space:
            rows = list(sender.SelectedItems)
            value = not all(r.Id in self._ticked_ids for r in rows)
            for row in rows:
                self._set_tick(row, value)
            self._refresh_ticks()
            e.Handled = True

    def UIe_tick_all(self, sender, e):
        # A mixed header click always selects the visible rows.
        value = sender.IsChecked is not False
        for row in self._visible:
            self._set_tick(row, value)
        self._refresh_ticks()

    def UIe_btn_columns(self, sender, e):
        layout = self._capture_layout()
        dialog = OA_ColumnsWindow(self._specs, self._selected_columns, self)
        dialog.ShowDialog()
        if dialog.result_columns is not None:
            added = [key for key in dialog.result_columns if key not in self._selected_columns]
            self._selected_columns = dialog.result_columns
            self._apply_columns()
            self._assign_sort_keys()
            self._restore_layout(layout)
            try:
                self._pref_error = save_json(preference_path('columns'), {'version': 1, 'selected': self._selected_columns})
            except EnvironmentError as ex:
                self._pref_error = str(ex)
            if any(key not in self._snapshot.get('loaded_parameters', []) for key in added):
                self.session_state['focus_column'] = added[0]
                self._request_refresh('columns')
                return
            self._refresh_rows()
            if added:
                self.session_state['focus_column'] = added[0]
                self.Dispatcher.BeginInvoke(Action(self.UIe_restore_scroll), DispatcherPriority.Background)

    def _request_refresh(self, reason):
        self.result_action = 'refresh'
        self.result_payload = {'reason': reason, 'selected_columns': self._selected_columns}
        self.Close()

    def UIe_btn_refresh(self, sender, e):
        self.result_action = 'refresh'
        self.result_payload = {'reason': 'user'}
        self.Close()

    def UIe_btn_close(self, sender, e):
        self.Close()

    def UIe_key_down(self, sender, e):
        if e.Key == Key.Escape:
            self.Close()
            e.Handled = True
        elif e.Key == Key.F and (Keyboard.Modifiers & ModifierKeys.Control):
            self.UI_tabs.SelectedIndex = 0
            self.UI_sheets_search.Focus()
            self.UI_sheets_search.SelectAll()
            e.Handled = True

    def _column_key(self, col):
        return col.SortMemberPath or 'header:' + unicode(col.Header)

    def _capture_layout(self):
        layouts = dict(self.session_state['columns'])
        for name in self._built_grids:
            layouts[name] = dict((self._column_key(c), {
                'order': c.DisplayIndex,
                'width': c.ActualWidth if c.ActualWidth >= 24 else c.Width.Value if c.Width.IsAbsolute else 150})
                for c in getattr(self, name).Columns)
        return layouts

    def _restore_layout(self, layouts=None, names=GRID_NAMES):
        layouts = self.session_state['columns'] if layouts is None else layouts
        for name in names:
            grid = getattr(self, name)
            saved = layouts.get(name, {})
            for col in sorted(list(grid.Columns), key=lambda c: saved.get(self._column_key(c), {}).get('order', c.DisplayIndex)):
                item = saved.get(self._column_key(col))
                if item:
                    col.Width = DataGridLength(item['width'])
                    col.DisplayIndex = min(int(item['order']), grid.Columns.Count-1)
            # New definitions have no saved order. Insert them immediately after Name,
            # even when existing columns have a persisted custom order.
            name_col = next((c for c in grid.Columns if isinstance(c, DataGridTextColumn)
                             and c.Binding.Path.Path == 'Name'), None)
            if name_col:
                added = [c for c in self._extra_columns.get(name, []) if self._column_key(c) not in saved]
                for offset, col in enumerate(added):
                    col.DisplayIndex = min(name_col.DisplayIndex+1+offset, grid.Columns.Count-1)

    def _restore_geometry(self):
        g = self.session_state['geometry']
        area = SystemParameters.WorkArea
        bounds = (area.Left, area.Top, area.Right, area.Bottom)
        if self._owner_handle:
            handle = self._owner_handle if isinstance(self._owner_handle, IntPtr) else IntPtr(self._owner_handle)
            WindowInteropHelper(self).Owner = handle
            screen = Screen.FromHandle(handle)
            # HwndSource supplies the target window's monitor-specific DPI transform.
            source = HwndSource.FromHwnd(handle)
            matrix = source.CompositionTarget.TransformFromDevice if source and source.CompositionTarget else None
            if matrix:
                sx, sy = matrix.M11, matrix.M22
            else:
                # Revit's main HWND can be native rather than an HwndSource.
                graphics = Graphics.FromHwnd(handle)
                try:
                    sx, sy = 96.0/graphics.DpiX, 96.0/graphics.DpiY
                finally:
                    graphics.Dispose()
            a = screen.WorkingArea
            bounds = (a.Left*sx, a.Top*sy, a.Right*sx, a.Bottom*sy)
        fitted = fit_geometry(g, bounds, self.session_state['positioned'])
        self.MinWidth = min(self.MinWidth, fitted['width'])
        self.MinHeight = min(self.MinHeight, fitted['height'])
        self.Width, self.Height = fitted['width'], fitted['height']
        self.WindowStartupLocation = WindowStartupLocation.Manual
        self.Left, self.Top = fitted['left'], fitted['top']

    def _descendants(self, node):
        for index in range(VisualTreeHelper.GetChildrenCount(node)):
            child = VisualTreeHelper.GetChild(node, index)
            yield child
            for nested in self._descendants(child):
                yield nested

    def _scroll_viewer(self, grid):
        return next((v for v in self._descendants(grid) if isinstance(v, ScrollViewer)), None)

    def UIe_loaded(self, sender, e):
        # Restore before the first interactive frame, after containers exist.
        self.Dispatcher.BeginInvoke(Action(self.UIe_restore_scroll), DispatcherPriority.Background)

    def UIe_tab_changed(self, sender, e):
        if self._ready and e.Source == self.UI_tabs:
            self._ensure_tab()
            self._update_status()
            self.Dispatcher.BeginInvoke(Action(self.UIe_restore_scroll), DispatcherPriority.Background)

    def UIe_restore_scroll(self):
        index = self.UI_tabs.SelectedIndex
        names = (GRID_NAMES[index],) if index in (0, 1, 2) else ()
        for name in names:
            if name in self._restored_grids:
                continue
            grid = getattr(self, name)
            grid.UpdateLayout()
            anchor = self.session_state['anchors'].get(name)
            rows = list(self._collections[name])
            row = next((r for r in rows if r.Id == anchor), None)
            viewer = self._scroll_viewer(grid)
            if row is not None and viewer is not None:
                # Item-scrolling offset puts the anchor at the TOP, unlike ScrollIntoView.
                viewer.ScrollToVerticalOffset(rows.index(row))
            if viewer is not None:
                viewer.ScrollToHorizontalOffset(self.session_state['scroll'].get(name, 0))
                self._restored_grids.add(name)
        key = self.session_state.get('focus_column')
        if key:
            grid = self.UI_sheets_grid
            col = next((c for c in grid.Columns if c.SortMemberPath == key), None)
            if col and grid.Items.Count:
                grid.ScrollIntoView(grid.Items[0], col)
                self.session_state['focus_column'] = ''

    def UIe_closing(self, sender, e):
        state = self.session_state
        state.update({'document_key': self._snapshot['document_key'], 'tab': self.UI_tabs.SelectedIndex,
                      'search': self.UI_sheets_search.Text, 'group_by': self._group_key,
                      'filters': self._filters, 'sort': self._sort, 'columns': self._capture_layout(),
                      'ticks': dict((str(r.Id), r.UniqueId) for r in self._rows if r.Id in self._ticked_ids),
                      'positioned': True})
        rect = self.RestoreBounds
        state['geometry'] = ({'left': rect.Left, 'top': rect.Top, 'width': rect.Width, 'height': rect.Height}
                             if self.WindowState != WindowState.Normal else
                             {'left': self.Left, 'top': self.Top, 'width': self.Width, 'height': self.Height})
        for name in self._built_grids:
            grid = getattr(self, name)
            viewer = self._scroll_viewer(grid)
            if viewer is not None:
                rows = list(self._collections[name])
                index = min(int(viewer.VerticalOffset), len(rows)-1)
                if index >= 0:
                    state['anchors'][name] = rows[index].Id
                state['scroll'][name] = viewer.HorizontalOffset
        self.session_state = normalise_state(state)
        try:
            self._pref_error = save_json(preference_path('state'), self.session_state)
        except EnvironmentError as ex:
            self._pref_error = str(ex)
        if self._pref_error:
            self._alert('Could not save Sheet Studio preferences.\n' + self._pref_error)
