# -*- coding: utf-8 -*-
"""Modal detached preview. No Revit imports and no model writes."""
import os
from pyrevit import script as pyscript  # Must precede wpf on IronPython.
import wpf
from System import TimeSpan
from System.Collections.ObjectModel import ObservableCollection
from System.Windows.Controls import TreeViewItem
from System.Windows.Threading import DispatcherTimer
from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.model_cleanup_logic import (
    GROUP_KEYS, LABELS, RULES, HELP, summaries, confirmation_ok, delete_plan)
from bainona.merge_purge_logic import text_type


class GridRow(object):
    def __init__(self, row, selected):
        self.Id, self.Name = row['id'], '{0}  [{1}]'.format(row['name'], row['id'])
        self.Detail, self.Reason = row['detail'], row['protected_reason']
        self.Uses = '?' if row['used_by_count'] is None else row['used_by_count']
        self.Ticked, self.CanTick = selected, not row['protected']


class ModelCleanupWindow(OABaseWindow):
    def __init__(self, rows, state=None, status='', errors=None):
        self._busy = True
        self._rows = list(rows)
        self._index = dict((r['id'], r) for r in rows)
        self.result_action, self.result_payload, self.confirmation = None, [], ''
        self.session_state = {}
        state = state or {}
        previous = set(state.get('selected', []))
        self._selected = set(r['id'] for r in rows if r['unique_id'] in previous and not r['protected'])
        self._group = state.get('group', GROUP_KEYS[0])
        if self._group not in GROUP_KEYS:
            self._group = GROUP_KEYS[0]
        self._nodes = {}
        wpf.LoadComponent(self, os.path.join(os.path.dirname(__file__), 'ModelCleanupUI.xaml'))
        super(ModelCleanupWindow, self).__init__()
        self.UI_help.Text = HELP
        self.UI_status.Text = status
        self.UI_errors.Text = ('Groups omitted because their scan failed: ' + '; '.join(errors)) if errors else ''
        self.UI_search.Text = state.get('search', '')
        root = TreeViewItem()
        root.Header, root.IsExpanded = 'PROJECT CLEANUP', True
        self.UI_groups.Items.Add(root)
        for key in GROUP_KEYS:
            node = TreeViewItem()
            node.Tag = key
            node.ToolTip = RULES[key]
            root.Items.Add(node)
            self._nodes[key] = node
        self._nodes[self._group].IsSelected = True
        self._timer = DispatcherTimer()
        self._timer.Interval = TimeSpan.FromMilliseconds(250)
        self._timer.Tick += self.UIe_search_tick
        self._busy = False
        self._refresh_grid()
        enable_range_tick(self.UI_items, lambda row: row.Ticked,
                          self._set_item_ticks, can_tick=lambda row: row.CanTick, tick_column=0)

    def _save_state(self):
        self.session_state = dict(group=self._group, search=text_type(self.UI_search.Text),
                                  selected=[self._index[i]['unique_id'] for i in sorted(self._selected)])

    def _counts(self):
        for group in summaries(self._rows, self._selected):
            self._nodes[group['group']].Header = '{0}  ({1} / {2})'.format(
                group['label'], group['ticked'], group['total'])
        self.UI_summary.Text = '{0} items will be deleted'.format(len(self._selected))
        self.UI_delete.IsEnabled = bool(self._selected) and confirmation_ok(self.UI_confirm.Text)
        self._save_state()

    def _disarm(self):
        self.UI_confirm.Text = ''
        self.UI_delete.IsEnabled = False

    def _refresh_grid(self):
        self._busy = True
        try:
            self._disarm()
            self.UI_group_title.Text = LABELS[self._group]
            self.UI_rule.Text = RULES[self._group]
            # Off-sheet views must be deliberately selected PER VIEW.
            self.UI_select_all.IsEnabled = self._group != 'views'
            search = text_type(self.UI_search.Text or '').strip().lower()
            visible = ObservableCollection[GridRow]()
            for row in sorted(self._rows, key=lambda r: (r['name'].lower(), r['id'])):
                if row['group'] != self._group:
                    continue
                haystack = u' '.join([row['name'], row['detail'], row['protected_reason'], text_type(row['id'])]).lower()
                if not search or search in haystack:
                    visible.Add(GridRow(row, row['id'] in self._selected))
            self.UI_items.ItemsSource = visible
            self.UI_visible.Text = '{0} visible | selection includes other groups and hidden rows'.format(len(visible))
            self._counts()
        finally:
            self._busy = False

    def _set_item_ticks(self, items, value, refresh=True):
        if self._busy:
            return
        self._busy = True
        try:
            for row in items:
                if not self._index[row.Id]['protected']:
                    if value:
                        self._selected.add(row.Id)
                    else:
                        self._selected.discard(row.Id)
                    row.Ticked = value
            self._disarm()
            if refresh:
                self.UI_items.Items.Refresh()
            self._counts()
        finally:
            self._busy = False

    def UIe_tick(self, sender, args):
        if self._busy or sender.DataContext is None:
            return
        row = sender.DataContext
        if bool(sender.IsChecked) == (row.Id in self._selected):
            return  # Deferred initial binding notification.
        # Avoid recreating the clicked checkbox during Checked/Unchecked.
        self._set_item_ticks([row], bool(sender.IsChecked), refresh=False)

    def UIe_group(self, sender, args):
        if self._busy:
            return
        node = self.UI_groups.SelectedItem
        key = node.Tag if node is not None else None
        if key in GROUP_KEYS:
            self._group = key
            self._refresh_grid()

    def UIe_search(self, sender, args):
        if not self._busy:
            self._disarm()
            self._timer.Stop()
            self._timer.Start()

    def UIe_search_tick(self, sender, args):
        self._timer.Stop()
        self._refresh_grid()

    def UIe_select_all(self, sender, args):
        if self._group == 'views':
            return
        self._selected.update(r['id'] for r in self._rows if r['group'] == self._group and not r['protected'])
        self._refresh_grid()

    def UIe_none(self, sender, args):
        self._selected.difference_update(r['id'] for r in self._rows if r['group'] == self._group)
        self._refresh_grid()

    def UIe_confirm(self, sender, args):
        if not self._busy:
            self._counts()

    def UIe_delete(self, sender, args):
        if not confirmation_ok(self.UI_confirm.Text) or not self._selected:
            return
        try:
            delete_plan(self._rows, sorted(self._selected), self.UI_confirm.Text)
        except ValueError as ex:
            self.UI_status.Text = text_type(ex)
            self._disarm()
            return
        self.confirmation = text_type(self.UI_confirm.Text)
        self._finish('delete')

    def _finish(self, action):
        self._save_state()
        self.result_action, self.result_payload = action, sorted(self._selected)
        self.Close()

    def UIe_csv(self, sender, args):
        self._finish('csv')

    def UIe_xlsx(self, sender, args):
        self._finish('xlsx')

    def UIe_close(self, sender, args):
        self.Close()

    def UIe_closing(self, sender, args):
        if hasattr(self, '_timer'):
            self._timer.Stop()
        if not self._busy:
            self._save_state()
