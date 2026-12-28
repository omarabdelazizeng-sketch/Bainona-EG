# -*- coding: utf-8 -*-
"""Detached folder/profile dialogs. Configuration only; no Revit or disk writes."""
import copy
import os
from pyrevit import script as _pyrevit_paths  # noqa: F401 -- must precede wpf
import wpf
from System import Object, TimeSpan
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import (Visibility, Thickness, DragDrop, DataObject,
                            DragDropEffects, SystemParameters)
from System.Windows.Controls import (TreeViewItem, ComboBox, DockPanel, Dock,
                                    DataGridCell, DataGridRow, DataGridEditingUnit, CheckBox)
from System.Windows.Input import MouseButtonState
from System.Windows.Media import VisualTreeHelper, Visual
from System.Windows.Threading import DispatcherTimer
from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.folder_tree import (FolderTreeProfile, folder_paths, edit_folder,
                                 folder_assignment, resolve_folder_for_source,
                                 validate_profile, VALID_EMPTY_RULES)
from ss_window import guard_ui_handlers, content_text, initialise_dialog, show_sheet_dialog

HERE = os.path.dirname(__file__)
DRAG_FORMAT = 'Bainona.SheetStudio.FolderFiles'


@guard_ui_handlers
class OA_ExportProfileWindow(OABaseWindow):
    """Themed name prompt or confirmation; closing always means Cancel."""
    def __init__(self, owner, title, prompt, value='', validator=None,
                 ok='Save', choices=False):
        self.result = None
        self._validator = validator
        self._ready = False
        wpf.LoadComponent(self, os.path.join(HERE, 'ExportProfileUI.xaml'))
        super(OA_ExportProfileWindow, self).__init__()
        initialise_dialog(self, owner)
        self.UI_title.Text = title
        self.UI_prompt.Text = prompt
        self.UI_ok_text.Text = ok
        self.UI_name.Visibility = Visibility.Visible if validator else Visibility.Collapsed
        self.UI_discard.Visibility = Visibility.Visible if choices else Visibility.Collapsed
        self.UI_name.Text = value
        self._ready = True
        self._validate()
        self.Loaded += self.UIe_focus_name

    def UIe_focus_name(self, sender, e):
        if self._validator:
            self.UI_name.Focus()
            self.UI_name.SelectAll()

    def _validate(self):
        try:
            self._value = self._validator(self.UI_name.Text) if self._validator else 'save'
            self.UI_error.Text = ''
            self.UI_ok.IsEnabled = True
        except ValueError as ex:
            self.UI_error.Text = unicode(ex)
            self.UI_ok.IsEnabled = False

    def UIe_name_changed(self, sender, e):
        if self._ready:
            self._validate()

    def UIe_ok(self, sender, e):
        self._validate()
        if self.UI_ok.IsEnabled:
            self.result = self._value
            self.Close()

    def UIe_discard(self, sender, e):
        self.result = 'discard'
        self.Close()

    def UIe_cancel(self, sender, e):
        self.Close()


def confirm(owner, title, prompt, ok='Continue', choices=False):
    dialog = OA_ExportProfileWindow(owner, title, prompt, ok=ok, choices=choices)
    show_sheet_dialog(dialog)
    return dialog.result


class FolderFileRow(object):
    def __init__(self, data, sources):
        self.data = copy.deepcopy(data)
        self.sources = [copy.deepcopy(s) for s in sources if s['id'] in data['member_ids']]
        self.Key = data['key']
        self.IsSelected = False
        self.Number = data.get('number', '')
        self.Name = data.get('name', '')
        self.Format = data['format'].upper()
        self.FileName = data['filename']
        self.Folder = data['folder'] or '.'
        self.Rule = data.get('folder_rule', 'Root')
        self.templates = []


@guard_ui_handlers
class OA_FolderTreeWindow(OABaseWindow):
    def __init__(self, owner, tree, rows, sources, root, context, subfolders=True):
        self._ready = False
        self.result_tree = None
        self._tree = FolderTreeProfile.from_dict(copy.deepcopy(tree))
        self._files = [FolderFileRow(row, sources) for row in rows]
        self._root = root
        self._context = dict(context)
        self._subfolders = subfolders
        self._selected = ''
        self._drag_start = None
        self._drag_keys = []
        wpf.LoadComponent(self, os.path.join(HERE, 'FolderTreeUI.xaml'))
        # The shared error guard can also report from the name prompt owned by
        # this dialog; expose its expected status target here.
        self.UI_status = self.UI_error
        super(OA_FolderTreeWindow, self).__init__()
        initialise_dialog(self, owner)
        self._fallback_timer = DispatcherTimer()
        self._fallback_timer.Interval = TimeSpan.FromMilliseconds(250)
        self._fallback_timer.Tick += self.UIe_fallback_tick
        self.Closed += self.UIe_closed
        self.UI_root_label.Text = 'Issue root: ' + root
        self.UI_root_label.ToolTip = root
        self.UI_empty_rule.ItemsSource = ['Omit empty segment', 'Use fallback', 'Report an error']
        self.UI_empty_rule.SelectedIndex = VALID_EMPTY_RULES.index(self._tree.empty_value_rule)
        self.UI_empty_fallback.Text = self._tree.empty_token_fallback
        self._ready = True
        self._refresh_tree()
        enable_range_tick(self.UI_folder_files_grid, lambda row: row.IsSelected,
                          self._set_folder_file_ticks, tick_column=0)

    def _refresh_tree(self):
        self._ready = False
        self.UI_folder_tree.Items.Clear()
        paths = folder_paths(self._tree)
        nodes = {}
        for path in [''] + paths:
            node = TreeViewItem()
            node.Tag = path
            node.Header = content_text(path.rsplit('/', 1)[-1] if path else self._root)
            node.ToolTip = path or self._root
            node.IsExpanded = True
            nodes[path] = node
            parent = path.rsplit('/', 1)[0] if '/' in path else ''
            (nodes[parent].Items if path else self.UI_folder_tree.Items).Add(node)
        if self._selected not in nodes:
            self._selected = ''
        nodes[self._selected].IsSelected = True
        self.UI_format_defaults.Children.Clear()
        for fmt in sorted(set(self._tree.format_defaults) | set(r.data['format'] for r in self._files)):
            panel = DockPanel()
            panel.Margin = Thickness(0, 0, 0, 5)
            label = content_text(fmt.upper() + u' →')
            label.Width = 56
            DockPanel.SetDock(label, Dock.Left)
            panel.Children.Add(label)
            combo = ComboBox()
            combo.Height = 28
            combo.Tag = fmt
            # TextBlocks preserve underscores; Tag carries the raw path.
            for path in [''] + paths:
                item = content_text(path or '(Issue root)')
                item.Tag = path
                combo.Items.Add(item)
                if path == self._tree.format_defaults.get(fmt, ''):
                    combo.SelectedItem = item
            combo.SelectionChanged += self.UIe_default_folder
            panel.Children.Add(combo)
            self.UI_format_defaults.Children.Add(panel)
        self._ready = True
        self._refresh_files()

    def _refresh_files(self):
        visible = ObservableCollection[Object]()
        for row in self._files:
            row.templates = []
            folders, rules = [], []
            for source in row.sources:
                template, rule = folder_assignment(self._tree, source, row.data['format'], self._subfolders)
                row.templates.append(template)
                rules.append(rule)
                try:
                    folders.append(resolve_folder_for_source(self._tree, source, row.data['format'],
                                                              self._context, self._subfolders))
                except ValueError as ex:
                    folders.append('ERROR: ' + unicode(ex))
            row.Folder = ', '.join(sorted(set(folders))) or '.'
            row.Rule = ', '.join(sorted(set(rules)))
            if self.UI_show_all.IsChecked or self._selected in row.templates:
                visible.Add(row)
        self.UI_folder_files_grid.ItemsSource = visible
        self.UI_folder_scope.Text = u'{0} files · {1}'.format(len(visible), self._selected or 'Issue root')
        self.UI_rename_folder.IsEnabled = bool(self._selected)
        self.UI_delete_folder.IsEnabled = bool(self._selected)
        self.UI_empty_fallback.IsEnabled = self._tree.empty_value_rule == 'fallback'

    def UIe_tree_selected(self, sender, e):
        if self._ready and isinstance(e.NewValue, TreeViewItem):
            self._selected = unicode(e.NewValue.Tag)
            self._refresh_files()

    def _edit(self, action):
        path = self._selected
        validator = lambda name: edit_folder(self._tree, path, name, action)
        dialog = OA_ExportProfileWindow(self, 'New folder' if action == 'add' else 'Rename folder',
                                        'Folder name (tokens are allowed)',
                                        path.rsplit('/', 1)[-1] if action == 'rename' else '',
                                        validator=validator, ok='OK')
        show_sheet_dialog(dialog)
        if dialog.result is not None:
            self._tree = dialog.result
            self._refresh_tree()

    def UIe_btn_add_folder(self, sender, e):
        self._edit('add')

    def UIe_btn_rename_folder(self, sender, e):
        self._edit('rename')

    def UIe_btn_delete_folder(self, sender, e):
        if self._selected and confirm(self, 'Delete folder',
                'Remove this folder and its children from the tree? Affected assignments go to the issue root. Existing disk folders stay in place.', ok='Delete'):
            self._tree = edit_folder(self._tree, self._selected, action='delete')
            self._selected = ''
            self._refresh_tree()

    def UIe_default_folder(self, sender, e):
        if self._ready and sender.SelectedItem is not None:
            self._tree.format_defaults[unicode(sender.Tag)] = unicode(sender.SelectedItem.Tag)
            self._refresh_files()

    def UIe_empty_rule(self, sender, e):
        if self._ready:
            self._tree.empty_value_rule = VALID_EMPTY_RULES[max(0, sender.SelectedIndex)]
            self._refresh_files()

    def UIe_empty_fallback(self, sender, e):
        if self._ready:
            self._tree.empty_token_fallback = sender.Text.strip() or 'Unassigned'
            self._fallback_timer.Stop()
            self._fallback_timer.Start()

    def UIe_fallback_tick(self, sender, e):
        self._fallback_timer.Stop()
        if self._ready:
            self._refresh_files()

    def UIe_closed(self, sender, e):
        self._ready = False
        self._fallback_timer.Stop()

    def UIe_show_all(self, sender, e):
        self._refresh_files()

    def UIe_row_check_clicked(self, sender, e):
        sender.DataContext.IsSelected = bool(sender.IsChecked)

    def _set_folder_file_ticks(self, items, value):
        for row in items:
            row.IsSelected = value
        self.UI_folder_files_grid.Items.Refresh()

    def UIe_check_all(self, sender, e):
        self._set_folder_file_ticks(list(self.UI_folder_files_grid.Items), bool(sender.IsChecked))

    def _assign(self, keys, path):
        for row in self._files:
            if row.Key in keys:
                for source in row.sources:
                    uid = source.get('unique_id')
                    if not uid:
                        raise ValueError('This source has no UniqueId; its assignment cannot be saved.')
                    self._tree.source_overrides[uid + '|' + row.data['format']] = path
        self.UI_error.Text = ''
        self._refresh_files()

    def UIe_btn_put_selected_here(self, sender, e):
        self.UI_folder_files_grid.CommitEdit(DataGridEditingUnit.Cell, True)
        self._assign([r.Key for r in self._files if r.IsSelected], self._selected)

    def UIe_files_mouse_down(self, sender, e):
        self._drag_start = None
        node = e.OriginalSource
        while isinstance(node, Visual) and node is not sender:
            if isinstance(node, CheckBox) or (isinstance(node, DataGridCell)
                                              and node.Column is sender.Columns[0]):
                return      # a tick, not the start of a drag
            if isinstance(node, DataGridRow):
                self._drag_start = e.GetPosition(sender)
                return
            node = VisualTreeHelper.GetParent(node)

    def UIe_files_mouse_move(self, sender, e):
        if self._drag_start is None or e.LeftButton != MouseButtonState.Pressed:
            return
        point = e.GetPosition(sender)
        if (abs(point.X - self._drag_start.X) < SystemParameters.MinimumHorizontalDragDistance and
                abs(point.Y - self._drag_start.Y) < SystemParameters.MinimumVerticalDragDistance):
            return
        self._drag_start = None
        self._drag_keys = [r.Key for r in sender.SelectedItems]
        if self._drag_keys:
            try:
                DragDrop.DoDragDrop(sender, DataObject(DRAG_FORMAT, unicode(id(self))), DragDropEffects.Move)
            finally:
                self._drag_keys = []

    def _drop_node(self, e):
        if (not self._drag_keys or not e.Data.GetDataPresent(DRAG_FORMAT) or
                e.Data.GetData(DRAG_FORMAT) != unicode(id(self))):
            return None
        node = e.OriginalSource
        while isinstance(node, Visual):
            if isinstance(node, TreeViewItem):
                return node
            node = VisualTreeHelper.GetParent(node)
        return None

    def UIe_tree_drag_over(self, sender, e):
        e.Effects = DragDropEffects.Move if self._drop_node(e) is not None else getattr(DragDropEffects, 'None')
        e.Handled = True

    def UIe_tree_drop(self, sender, e):
        node = self._drop_node(e)
        if node is not None:
            self._assign(self._drag_keys, unicode(node.Tag))
            node.IsSelected = True
        e.Handled = True

    def UIe_btn_save_tree(self, sender, e):
        problems = validate_profile(self._tree)
        if problems:
            self.UI_error.Text = '\n'.join(problems)
            return
        self.result_tree = self._tree.to_dict()
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.Close()
