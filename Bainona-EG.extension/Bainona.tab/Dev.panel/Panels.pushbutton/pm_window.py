# -*- coding: utf-8 -*-
"""Ribbon Panels editor: detached Python data only, no ribbon/Revit API calls."""

import os
import wpf

from System.Collections.ObjectModel import ObservableCollection
from System.Windows import (DataObject, DragDrop, DragDropEffects,
                            LogicalTreeHelper, RoutedEventHandler,
                            SystemParameters)
from System.Windows.Controls import Button, ContextMenu, MenuItem
from System.Windows.Controls.Primitives import ButtonBase
from System.Windows.Input import MouseButtonState
from System.Windows.Media import VisualTreeHelper
from pyrevit import forms

from bainona import panel_prefs as prefs_model
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'PanelManagerUI.xaml')
_DRAG_FORMAT = 'Bainona.RibbonPanel.FolderName'


class PanelRow(object):
    def __init__(self, record, group, hidden):
        self.Name = record['name']
        self.Title = record['title']
        self.GroupName = group
        self.Buttons = u' \u00b7 '.join(record['buttons'])
        self.ButtonHint = u'{0} pushbuttons: {1}'.format(record['count'], self.Buttons)
        self.Tags = ObservableCollection[object]()
        if not record['locked']:
            for tag in record['tags']:
                self.Tags.Add(tag)
        self.IsShown = self.Name not in hidden
        self.CanEdit = not record['locked']
        self.MoveVisibility = 'Visible' if self.CanEdit else 'Collapsed'
        self.HandleVisibility = 'Visible' if self.CanEdit else 'Hidden'


class GroupRow(object):
    def __init__(self, group, prefs, records):
        self.Name = group['name']
        self.IsLocked = self.Name == prefs_model.ALWAYS_ON
        self.CanToggle = bool(group['panels']) and not self.IsLocked
        self.State = prefs_model.group_state(prefs, self.Name)
        self.CustomVisibility = ('Visible' if prefs_model.is_custom(self.Name)
                                 else 'Collapsed')
        self.LockVisibility = 'Visible' if self.IsLocked else 'Collapsed'
        self.Rows = ObservableCollection[object]()
        for name in group['panels']:
            self.Rows.Add(PanelRow(records[name], self.Name, prefs['hidden']))
        shown = sum(1 for row in self.Rows if row.IsShown)
        self.CountLabel = u'   {0} panels \u00b7 {1} shown'.format(len(self.Rows), shown)


class PanelManagerWindow(OABaseWindow):
    def __init__(self, prefs, discovered):
        wpf.LoadComponent(self, PATH_XAML)
        super(PanelManagerWindow, self).__init__()
        self.result_prefs = None
        self._discovered = discovered
        self._records = dict((p['name'], p) for p in discovered)
        self._prefs = prefs_model.merge(prefs, discovered)
        self._groups = ObservableCollection[object]()
        self.UI_groups.ItemsSource = self._groups
        self._drag_start = None
        self._drag_row = None
        # DataTemplates are instantiated after LoadComponent. Route template
        # clicks to one real control instead of relying on XAML code-behind
        # event handlers inside deferred templates (fragile under IronPython).
        self.UI_groups.AddHandler(ButtonBase.ClickEvent,
                                  RoutedEventHandler(self.UIe_item_click))
        self._presets = [self.UI_preset_all, self.UI_preset_structural,
                         self.UI_preset_mechanical, self.UI_preset_electrical,
                         self.UI_preset_plumbing, self.UI_preset_architecture]
        self._refresh()

    def _refresh(self):
        self._groups.Clear()
        for group in self._prefs['groups']:
            self._groups.Add(GroupRow(group, self._prefs, self._records))
        hidden = set(self._prefs['hidden'])
        all_names = set(self._records)
        for button, name in zip(self._presets, prefs_model.PRESETS):
            matches = all_names - hidden == set(
                prefs_model.preset_panels(self._discovered, name))
            button.SetResourceReference(Button.StyleProperty,
                                        'BrandPrimaryButton' if matches
                                        else 'BrandSecondaryButton')
        custom = sum(1 for g in self._prefs['groups']
                     if prefs_model.is_custom(g['name']))
        self.UI_footer.Text = (
            u'{0} of {1} panels shown \u00b7 {2} custom group{3} \u00b7 '
            u'drag a panel by its handle, or use Move to').format(
                len(all_names - hidden), len(all_names), custom,
                u'' if custom == 1 else u's')

    @staticmethod
    def _parent(element):
        try:
            parent = VisualTreeHelper.GetParent(element)
            return parent if parent is not None else LogicalTreeHelper.GetParent(element)
        except Exception:
            return LogicalTreeHelper.GetParent(element)

    def _ancestor(self, source, predicate):
        while source is not None and source is not self.UI_groups:
            if predicate(source):
                return source
            source = self._parent(source)
        return None

    def UIe_item_click(self, sender, event):
        control = self._ancestor(event.OriginalSource,
                                 lambda x: isinstance(x, ButtonBase))
        if control is None:
            return
        action, data = control.Tag, control.DataContext
        if action == 'panel-toggle' and data.CanEdit:
            prefs_model.set_panel_visible(self._prefs, data.Name,
                                          bool(control.IsChecked))
        elif action == 'group-toggle' and data.CanToggle:
            # Partial -> all shown; all shown -> none shown. WPF supplies
            # the visual indeterminate state, never a third user intention.
            prefs_model.set_group_visible(self._prefs, data.Name,
                                          data.State is not True)
        elif action == 'rename':
            name = forms.ask_for_string(default=data.Name,
                                        prompt='Group name:', title='Rename group')
            if name is not None:
                try:
                    prefs_model.rename_group(self._prefs, data.Name, name)
                except ValueError as ex:
                    self._alert(str(ex))
        elif action == 'delete':
            if self._confirm('Delete "{0}"? Its panels will move to Ungrouped.'.format(data.Name)):
                prefs_model.delete_group(self._prefs, data.Name)
        elif action == 'move':
            self._show_move_menu(control, data)
            event.Handled = True
            return
        else:
            return
        event.Handled = True
        self._refresh()

    def UIe_preset(self, sender, event):
        prefs_model.apply_preset(self._prefs, self._discovered, str(sender.Content))
        self._refresh()

    def UIe_new_group(self, sender, event):
        name = forms.ask_for_string(prompt='Group name:', title='New group')
        if name is not None:
            try:
                prefs_model.create_group(self._prefs, name)
                self._refresh()
            except ValueError as ex:
                self._alert(str(ex))

    def _show_move_menu(self, button, row):
        menu = ContextMenu()
        # A ContextMenu is a separate popup tree: copy theme dictionaries so
        # both the popup and its MenuItems resolve the current window theme.
        for dictionary in self.Resources.MergedDictionaries:
            menu.Resources.MergedDictionaries.Add(dictionary)
        targets = [g['name'] for g in self._prefs['groups']
                   if g['name'] not in (prefs_model.ALWAYS_ON, row.GroupName)]
        if prefs_model.UNGROUPED not in targets and row.GroupName != prefs_model.UNGROUPED:
            targets.append(prefs_model.UNGROUPED)
        for name in targets:
            item = MenuItem()
            item.Header = name
            item.Tag = (row.Name, name)
            item.Click += self.UIe_move_choice
            menu.Items.Add(item)
        button.ContextMenu = menu
        menu.PlacementTarget = button
        menu.IsOpen = True

    def UIe_move_choice(self, sender, event):
        panel, target = sender.Tag
        prefs_model.move_panel(self._prefs, panel, target)
        self._refresh()

    def UIe_drag_start(self, sender, event):
        self._drag_start, self._drag_row = None, None
        handle = self._ancestor(event.OriginalSource,
                                lambda x: getattr(x, 'Tag', None) == 'drag-handle')
        if handle is not None and handle.DataContext.CanEdit:
            self._drag_row = handle.DataContext
            self._drag_start = event.GetPosition(self.UI_groups)
            event.Handled = True

    def UIe_drag_move(self, sender, event):
        if event.LeftButton != MouseButtonState.Pressed:
            self._drag_start, self._drag_row = None, None
            return
        if self._drag_start is None or self._drag_row is None:
            return
        point = event.GetPosition(self.UI_groups)
        if (abs(point.X - self._drag_start.X) < SystemParameters.MinimumHorizontalDragDistance
                and abs(point.Y - self._drag_start.Y) < SystemParameters.MinimumVerticalDragDistance):
            return
        row = self._drag_row
        self._drag_start, self._drag_row = None, None
        data = DataObject()
        data.SetData(_DRAG_FORMAT, row.Name)
        DragDrop.DoDragDrop(self.UI_groups, data, DragDropEffects.Move)

    def _drop_target(self, event):
        if not event.Data.GetDataPresent(_DRAG_FORMAT):
            return None
        element = self._ancestor(event.OriginalSource,
                                 lambda x: isinstance(getattr(x, 'DataContext', None),
                                                      (GroupRow, PanelRow)))
        if element is None:
            return None
        model = element.DataContext
        target = model.GroupName if isinstance(model, PanelRow) else model.Name
        panel = event.Data.GetData(_DRAG_FORMAT)
        if target == prefs_model.ALWAYS_ON or prefs_model.is_locked(panel):
            return None
        if panel not in self._records:
            return None
        source = next(g['name'] for g in self._prefs['groups'] if panel in g['panels'])
        return (panel, target) if source != target else None

    def UIe_drag_over(self, sender, event):
        event.Effects = (DragDropEffects.Move if self._drop_target(event)
                         else getattr(DragDropEffects, 'None'))
        event.Handled = True

    def UIe_drop(self, sender, event):
        target = self._drop_target(event)
        if target:
            prefs_model.move_panel(self._prefs, target[0], target[1])
            self._refresh()
        event.Handled = True

    def UIe_show_all(self, sender, event):
        prefs_model.apply_preset(self._prefs, self._discovered, 'All')
        self._refresh()

    def UIe_apply(self, sender, event):
        self.result_prefs = prefs_model.merge(self._prefs, self._discovered)
        self.Close()

    def UIe_cancel(self, sender, event):
        self.Close()
