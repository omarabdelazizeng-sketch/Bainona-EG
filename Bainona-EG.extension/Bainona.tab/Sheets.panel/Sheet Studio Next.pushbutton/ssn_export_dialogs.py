# -*- coding: utf-8 -*-
"""Dialogs of the Export page: folders, and the elements that failed an IDS check.

They only collect choices. No Revit API and no writing to disk.
"""
import copy
import os

from pyrevit import script  # noqa: F401 -- must precede wpf
import wpf
import clr
clr.AddReference('PresentationFramework')
from System import TimeSpan
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import (DataObject, DragDrop, DragDropEffects, HorizontalAlignment, MessageBox, MessageBoxButton,
                            MessageBoxImage, MessageBoxResult, SystemParameters, TextTrimming, Thickness, Visibility,
                            VerticalAlignment)
from System.Windows.Controls import (CheckBox, ComboBox, DataGridRow, Dock, DockPanel, TextBlock, TreeViewItem)
from System.Windows.Input import MouseButtonState
from System.Windows.Media import Visual, VisualTreeHelper
from System.Windows.Threading import DispatcherTimer

from bainona.folder_tree import (edit_folder, folder_assignment, folder_paths, FolderTreeProfile,
                                 resolve_folder_for_source, validate_profile, VALID_EMPTY_RULES)
from bainona.grid_ticks import enable_range_tick
from bainona.sheet_studio_logic import counted
from bainona.wpf import OABaseWindow
from ssn_window import _ui_guard

try:
    text_type = unicode
except NameError:
    text_type = str

HERE = os.path.dirname(__file__)
DRAG_FORMAT = 'Bainona.SheetStudio.ExportFiles'
ROOT_NAME = u'(export folder)'


def _plain(value):
    """A TextBlock: a plain string would lose its first underscore (an access key)."""
    block = TextBlock()
    block.Text = text_type(value or u'')
    block.TextTrimming = TextTrimming.CharacterEllipsis
    block.ToolTip = block.Text
    return block


def _tick_header(action):
    box = CheckBox()
    box.HorizontalAlignment = HorizontalAlignment.Center
    box.ToolTip = 'Tick / untick everything shown'
    box.Click += action
    return box


def _tick_state(rows):
    ticked = sum(1 for row in rows if row.IsSelected)
    return False if not ticked else True if ticked == len(rows) else None


# ==================================================================== folders
class FolderNameDialog(OABaseWindow):
    """Asks for one folder name. ``check(name)`` returns the new tree or raises ValueError."""

    def __init__(self, title, name, check, owner):
        self.result = None
        self._check = check
        wpf.LoadComponent(self, os.path.join(HERE, 'ProfileNameUI.xaml'))
        OABaseWindow.__init__(self)
        self.Owner = owner
        self.Title = title
        self.UI_name_title.Text = title
        self.UI_name_label.Text = u'Folder name. A {value} such as {yyyy} is filled in for each file.'
        self.UI_btn_save.Content = u'OK'
        self.UI_profile_name.Text = name
        self._validate()
        self.Loaded += self.UIe_loaded

    def UIe_loaded(self, sender, args):
        self.UI_profile_name.Focus()
        self.UI_profile_name.SelectAll()

    def _validate(self):
        name, error = self.UI_profile_name.Text.strip(), u''
        self._value = None
        if name:
            try:
                self._value = self._check(name)
            except ValueError as ex:
                error = text_type(ex)
        self.UI_validation_error.Text = error
        self.UI_validation_error.Visibility = Visibility.Visible if error else Visibility.Collapsed
        self.UI_btn_save.IsEnabled = self._value is not None

    def UIe_name_changed(self, sender, args):
        self._validate()

    def UIe_replace_checked(self, sender, args):
        pass  # The replace box of the shared layout is never shown here.

    def UIe_btn_save(self, sender, args):
        if self._value is not None:
            self.result = self._value
            self.Close()

    def UIe_btn_cancel(self, sender, args):
        self.Close()


class FolderFileRow(object):
    def __init__(self, data, sources):
        self.data = data
        self.sources = [sources[mid] for mid in data['member_ids'] if mid in sources]
        self.Key = data['key']
        self.IsSelected = False
        self.Number = data.get('number') or u''
        self.Name = data.get('name') or u''
        self.Format = data['extension'][1:].upper()
        self.FileName = data['filename']
        self.Folder = self.Rule = u''
        self.templates = []


class FolderDialog(OABaseWindow):
    """Folder names, the folder of each format, and files put in a folder of their own.

    ``sources`` hold every {value} already filled in (ssn_export_plan.folder_sources).
    ``result_tree``: the edited tree, or None when cancelled.
    """

    def __init__(self, owner, tree, rows, sources, root, context, subfolders):
        self.handler = None  # For _ui_guard.
        self._ready = False
        self.result_tree = None
        self._tree = FolderTreeProfile.from_dict(copy.deepcopy(tree))
        by_id = dict((source['id'], source) for source in sources)
        self._files = [FolderFileRow(row, by_id) for row in rows]
        self._visible = []
        self._root, self._context, self._subfolders = root, dict(context), subfolders
        self._selected, self._drag_start, self._drag_keys = u'', None, []
        wpf.LoadComponent(self, os.path.join(HERE, 'FolderTreeNextUI.xaml'))
        OABaseWindow.__init__(self)
        self.Owner = owner
        self.UI_root_label.Text = self.UI_root_label.ToolTip = root
        self.UI_empty_rule.ItemsSource = [u'Leave that folder out', u'Use this text instead', u'Stop and report it']
        self.UI_empty_rule.SelectedIndex = VALID_EMPTY_RULES.index(self._tree.empty_value_rule)
        self.UI_empty_fallback.Text = self._tree.empty_token_fallback
        self._collection = ObservableCollection[FolderFileRow]()
        self.UI_folder_files_grid.ItemsSource = self._collection
        self._header_tick = _tick_header(self.UIe_tick_all)
        self.UI_folder_files_grid.Columns[0].Header = self._header_tick
        enable_range_tick(self.UI_folder_files_grid, is_ticked=lambda row: row.IsSelected, set_ticked=self._set_ticks,
                          tick_column=self.UI_folder_files_grid.Columns[0])
        self._timer = DispatcherTimer()
        self._timer.Interval = TimeSpan.FromMilliseconds(250)
        self._timer.Tick += self.UIe_fallback_tick
        self.Closed += self.UIe_closed
        self.UI_show_all.IsChecked = True  # Every file at first: most live in one folder per format.
        self._refresh_tree()

    def _set_message(self, text):
        self.UI_error.Text = text

    # ---------------------------------------------------------------- tree
    def _refresh_tree(self):
        self._ready = False
        paths = folder_paths(self._tree)
        self.UI_folder_tree.Items.Clear()
        nodes = {}
        for path in [u''] + paths:
            node = TreeViewItem()
            node.Tag = path
            node.Header = _plain(path.rsplit('/', 1)[-1] if path else ROOT_NAME)
            node.IsExpanded = True
            nodes[path] = node
            parent = path.rsplit('/', 1)[0] if '/' in path else u''
            (nodes[parent].Items if path else self.UI_folder_tree.Items).Add(node)
        if self._selected not in nodes:
            self._selected = u''
        nodes[self._selected].IsSelected = True
        self.UI_format_defaults.Children.Clear()
        for fmt in sorted(set(self._tree.format_defaults) | set(row.data['format'] for row in self._files)):
            self.UI_format_defaults.Children.Add(self._format_line(fmt, paths))
        self._ready = True
        self._refresh_files()

    def _format_line(self, fmt, paths):
        panel = DockPanel()
        panel.Margin = Thickness(0, 0, 0, 5)
        label = _plain({'schedules': u'Excel', 'image': u'Images'}.get(fmt, fmt.upper()))
        label.Width = 56
        label.VerticalAlignment = VerticalAlignment.Center
        DockPanel.SetDock(label, Dock.Left)
        panel.Children.Add(label)
        combo = ComboBox()
        combo.Height = 28
        combo.Tag = fmt
        for path in [u''] + paths:
            item = _plain(path or ROOT_NAME)
            item.Tag = path
            combo.Items.Add(item)
            if path == self._tree.format_defaults.get(fmt, u''):
                combo.SelectedItem = item
        combo.IsEnabled = self._subfolders
        combo.ToolTip = (None if self._subfolders
                         else u"Used when 'Separate folder for each format' is ticked on the Export page")
        combo.SelectionChanged += self.UIe_default_folder
        panel.Children.Add(combo)
        return panel

    def _refresh_files(self):
        self._visible = []
        for row in self._files:
            row.templates, folders, rules = [], [], []
            for source in row.sources:
                template, rule = folder_assignment(self._tree, source, row.data['format'], self._subfolders)
                row.templates.append(template)
                rules.append(rule)
                try:
                    folders.append(resolve_folder_for_source(self._tree, source, row.data['format'], self._context,
                                                             self._subfolders))
                except ValueError as ex:
                    folders.append(u'Problem: ' + text_type(ex))
            row.Folder = u', '.join(sorted(set(folders))) or ROOT_NAME
            row.Rule = u', '.join(sorted(set(rules)))
            if self.UI_show_all.IsChecked or self._selected in row.templates:
                self._visible.append(row)
        self._collection.Clear()
        for row in self._visible:
            self._collection.Add(row)
        self.UI_folder_scope.Text = u'{0} · chosen folder: {1}'.format(
            counted(len(self._visible), 'file'), self._selected or ROOT_NAME)
        self.UI_rename_folder.IsEnabled = self.UI_delete_folder.IsEnabled = bool(self._selected)
        self.UI_empty_fallback.IsEnabled = self._tree.empty_value_rule == 'fallback'
        self._show_ticks()

    @_ui_guard('Folder')
    def UIe_tree_selected(self, sender, args):
        if self._ready and isinstance(args.NewValue, TreeViewItem):
            self._selected = text_type(args.NewValue.Tag)
            self._refresh_files()

    def _edit(self, action, title, name):
        path = self._selected
        dialog = FolderNameDialog(title, name, lambda text: edit_folder(self._tree, path, text, action), self)
        dialog.ShowDialog()
        if dialog.result is not None:
            self._tree = dialog.result
            self._refresh_tree()

    @_ui_guard('New folder')
    def UIe_btn_add_folder(self, sender, args):
        self._edit('add', u'New folder', u'')

    @_ui_guard('Rename folder')
    def UIe_btn_rename_folder(self, sender, args):
        self._edit('rename', u'Rename folder', self._selected.rsplit('/', 1)[-1])

    @_ui_guard('Delete folder')
    def UIe_btn_delete_folder(self, sender, args):
        text = (u"Remove '{0}' and the folders inside it from this list?\n\nFiles that used them go to the export "
                u"folder. Folders on the disk are not touched.".format(self._selected))
        if self._selected and MessageBox.Show(self, text, 'Sheet Studio', MessageBoxButton.YesNo,
                                              MessageBoxImage.Question) == MessageBoxResult.Yes:
            self._tree = edit_folder(self._tree, self._selected, action='delete')
            self._selected = u''
            self._refresh_tree()

    @_ui_guard('Folder of a format')
    def UIe_default_folder(self, sender, args):
        if self._ready and sender.SelectedItem is not None:
            self._tree.format_defaults[text_type(sender.Tag)] = text_type(sender.SelectedItem.Tag)
            self._refresh_files()

    @_ui_guard('Empty values')
    def UIe_empty_rule(self, sender, args):
        if self._ready:
            self._tree.empty_value_rule = VALID_EMPTY_RULES[max(0, sender.SelectedIndex)]
            self._refresh_files()

    @_ui_guard('Empty values')
    def UIe_empty_fallback(self, sender, args):
        if self._ready:
            self._tree.empty_token_fallback = sender.Text.strip() or u'Unassigned'
            self._timer.Stop()
            self._timer.Start()

    @_ui_guard('Empty values')
    def UIe_fallback_tick(self, sender, args):
        self._timer.Stop()
        if self._ready:
            self._refresh_files()

    def UIe_closed(self, sender, args):
        self._ready = False
        self._timer.Stop()

    # ---------------------------------------------------------------- files
    @_ui_guard('Files')
    def UIe_show_all(self, sender, args):
        self._refresh_files()

    def _show_ticks(self):
        self._header_tick.IsChecked = _tick_state(self._visible)
        self.UI_put_here.IsEnabled = any(row.IsSelected for row in self._files)

    def _set_ticks(self, rows, value):
        for row in rows:
            row.IsSelected = bool(value)
        self.UI_folder_files_grid.Items.Refresh()
        self._show_ticks()

    @_ui_guard('Tick all files')
    def UIe_tick_all(self, sender, args):
        self._set_ticks(self._visible, not all(row.IsSelected for row in self._visible))

    def _assign(self, keys, path):
        for row in self._files:
            if row.Key in keys:
                fmt = row.data['format']
                usual = self._tree.format_defaults.get(fmt, u'') if self._subfolders else u''
                for source in row.sources:
                    key = source['unique_id'] + '|' + fmt
                    if path == usual:  # Back to where its format goes: nothing special to remember.
                        self._tree.source_overrides.pop(key, None)
                        self._tree.source_overrides.pop(source['unique_id'], None)
                    else:
                        self._tree.source_overrides[key] = path
        self._set_message(u'')
        self._refresh_files()

    @_ui_guard('Put files')
    def UIe_btn_put_selected_here(self, sender, args):
        self._assign(set(row.Key for row in self._files if row.IsSelected), self._selected)

    @_ui_guard('Drag files')
    def UIe_files_mouse_down(self, sender, args):
        self._drag_start = None
        node = args.OriginalSource
        while isinstance(node, Visual) and node is not sender:
            if isinstance(node, CheckBox):
                return
            if isinstance(node, DataGridRow):
                self._drag_start = args.GetPosition(sender)
                return
            node = VisualTreeHelper.GetParent(node)

    @_ui_guard('Drag files')
    def UIe_files_mouse_move(self, sender, args):
        if self._drag_start is None or args.LeftButton != MouseButtonState.Pressed:
            return
        point = args.GetPosition(sender)
        if (abs(point.X - self._drag_start.X) < SystemParameters.MinimumHorizontalDragDistance and
                abs(point.Y - self._drag_start.Y) < SystemParameters.MinimumVerticalDragDistance):
            return
        self._drag_start = None
        self._drag_keys = set(row.Key for row in sender.SelectedItems)
        if self._drag_keys:
            try:
                DragDrop.DoDragDrop(sender, DataObject(DRAG_FORMAT, text_type(id(self))), DragDropEffects.Move)
            finally:
                self._drag_keys = []

    def _drop_node(self, args):
        if not self._drag_keys or not args.Data.GetDataPresent(DRAG_FORMAT):
            return None
        node = args.OriginalSource
        while isinstance(node, Visual):
            if isinstance(node, TreeViewItem):
                return node
            node = VisualTreeHelper.GetParent(node)
        return None

    @_ui_guard('Drag files')
    def UIe_tree_drag_over(self, sender, args):
        args.Effects = DragDropEffects.Move if self._drop_node(args) is not None else getattr(DragDropEffects, 'None')
        args.Handled = True

    @_ui_guard('Drop files')
    def UIe_tree_drop(self, sender, args):
        node = self._drop_node(args)
        if node is not None:
            self._assign(self._drag_keys, text_type(node.Tag))
            node.IsSelected = True
        args.Handled = True

    # ---------------------------------------------------------------- close
    @_ui_guard('Folders')
    def UIe_btn_save_tree(self, sender, args):
        problems = validate_profile(self._tree)
        if problems:
            self._set_message(u'\n'.join(problems))
            return
        self.result_tree = self._tree.to_dict()
        self.Close()

    def UIe_btn_cancel(self, sender, args):
        self.Close()


# ==================================================================== IDS check
class FailureRow(object):
    def __init__(self, data):
        self.Specification = data.get('specification') or u''
        self.Facet = data.get('facet') or u''
        self.Expected = data.get('expected') or u''
        self.Actual = data.get('actual') or u''
        self.GlobalId = data.get('global_id') or u''
        self.EntityType = data.get('entity_type') or u''
        self.ElementId = data.get('element_id')
        self.IsFound = self.IsSelected = self.ElementId is not None
        self.ElementDisplay = text_type(self.ElementId) if self.IsFound else u'Not found'


class IdsFailuresDialog(OABaseWindow):
    """``result_action``: 'ids_select', 'ids_isolate' or None; ``result_ids``: Revit element ids."""

    def __init__(self, failures, owner):
        self.handler = None  # For _ui_guard.
        self.result_action, self.result_ids = None, ()
        self._ready = False
        self._rows = [FailureRow(data) for data in failures]
        self._visible = []
        wpf.LoadComponent(self, os.path.join(HERE, 'IdsFailuresNextUI.xaml'))
        OABaseWindow.__init__(self)
        self.Owner = owner
        self._collection = ObservableCollection[FailureRow]()
        self.UI_failures_grid.ItemsSource = self._collection
        self._header_tick = _tick_header(self.UIe_tick_all)
        self.UI_failures_grid.Columns[0].Header = self._header_tick
        enable_range_tick(self.UI_failures_grid, is_ticked=lambda row: row.IsSelected, set_ticked=self._set_ticks,
                          can_tick=lambda row: row.IsFound, tick_column=self.UI_failures_grid.Columns[0])
        self._specs = sorted(set(row.Specification for row in self._rows))
        self.UI_spec_filter.ItemsSource = [u'All specifications'] + self._specs
        self.UI_spec_filter.SelectedIndex = 0
        self._ready = True
        self._refresh()

    def _set_message(self, text):
        self.UI_summary_text.Text = text

    def _refresh(self):
        index = self.UI_spec_filter.SelectedIndex
        self._visible = [row for row in self._rows if index < 1 or row.Specification == self._specs[index - 1]]
        self._collection.Clear()
        for row in self._visible:
            self._collection.Add(row)
        missing = sum(1 for row in self._rows if not row.IsFound)
        text = counted(len(self._rows), 'failure')
        if missing:
            text += (u'. {0} not found in this model: types, levels, sites and parts made by the IFC exporter '
                     u'have no element of their own.'.format(missing))
        self._set_message(text)
        self._show_ticks()

    def _ticked_ids(self):
        return sorted(set(row.ElementId for row in self._rows if row.IsSelected and row.IsFound))

    def _show_ticks(self):
        count = len(self._ticked_ids())
        self._header_tick.IsChecked = _tick_state([row for row in self._visible if row.IsFound])
        self.UI_selection_count.Text = u'{0} ticked'.format(counted(count, 'element'))
        self.UI_btn_select.IsEnabled = self.UI_btn_isolate.IsEnabled = bool(count)

    def _set_ticks(self, rows, value):
        for row in rows:
            row.IsSelected = bool(value) and row.IsFound
        self.UI_failures_grid.Items.Refresh()
        self._show_ticks()

    @_ui_guard('Tick all elements')
    def UIe_tick_all(self, sender, args):
        rows = [row for row in self._visible if row.IsFound]
        self._set_ticks(rows, not all(row.IsSelected for row in rows))

    @_ui_guard('Specification')
    def UIe_spec_filter_changed(self, sender, args):
        if self._ready:
            self._refresh()

    def _finish(self, action):
        self.result_action, self.result_ids = action, tuple(self._ticked_ids())
        self.Close()

    def UIe_btn_select(self, sender, args):
        self._finish('ids_select')

    def UIe_btn_isolate(self, sender, args):
        self._finish('ids_isolate')

    def UIe_btn_close(self, sender, args):
        self.Close()
