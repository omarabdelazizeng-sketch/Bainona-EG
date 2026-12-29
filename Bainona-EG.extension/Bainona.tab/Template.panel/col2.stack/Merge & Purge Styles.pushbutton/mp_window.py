# -*- coding: utf-8 -*-
"""Modal, detached staging only. No Revit imports or model writes."""
import os
from pyrevit import script as pyscript  # Must precede import wpf in IronPython.
import wpf
from System import TimeSpan
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import Visibility
from System.Windows.Controls import ComboBox, ScrollViewer
from System.Windows.Media import VisualTreeHelper
from System.Windows.Threading import DispatcherTimer
from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.merge_purge_logic import (
    KINDS, LABELS, SCAN_SCOPE, PATTERN_WARNING, duplicate_groups,
    purge_candidates, valid_targets, validate_plan, text_type)


class Choice(object):
    def __init__(self, eid, label):
        self.Id, self.Label = eid, label


class GridRow(object):
    def __init__(self, row, group, targets, target, purge, can_purge):
        self.Id = row['id']
        self.Name = '{0}  [{1}]'.format(row['name'], row['id'])
        self.Uses = row['usage_count'] if row['usage_count'] is not None else '?'
        self.Group = group
        self.Builtin = 'Yes' if row['is_builtin'] else ''
        self.Targets = targets
        self.TargetId = target
        self.CanMerge = len(targets) > 1
        self.Purge, self.CanPurge = purge, can_purge


class PlanRow(object):
    def __init__(self, source, target):
        self.Id = source['id']
        self.Kind = LABELS[KINDS.index(source['kind'])]
        self.Source = '{0} [{1}]'.format(source['name'], source['id'])
        self.Target = ('{0} [{1}]'.format(target['name'], target['id'])
                       if target else 'Delete unused')
        self.Uses = source['usage_count'] if target else 0


def _collection(items, cls):
    collection = ObservableCollection[cls]()
    for item in items:
        collection.Add(item)
    return collection


class MergePurgeWindow(OABaseWindow):
    def __init__(self, rows, state=None, status='', errors=None):
        self._busy = True
        self.result_action, self.result_payload = None, []
        self.session_state = {}
        self._rows = list(rows)
        self._index = dict((r['id'], r) for r in rows)
        self._plan, self._purge = [], set()
        self._armed = None
        state = state or {}
        for item in state.get('plan', []):
            try:
                validate_plan(rows, self._plan + [item])
                self._plan.append(dict(item))
            except ValueError:
                continue
        candidates = set(r['id'] for r in purge_candidates(rows))
        self._purge = set(state.get('purge', [])).intersection(candidates)
        self._purge.difference_update(p['source'] for p in self._plan)
        self._purge.difference_update(p['target'] for p in self._plan)
        self._groups = {}
        for i, group in enumerate(duplicate_groups(rows)):
            for sid in group:
                self._groups[sid] = 'G{0:02d}'.format(i + 1)
        wpf.LoadComponent(self, os.path.join(os.path.dirname(__file__), 'MergePurgeUI.xaml'))
        super(MergePurgeWindow, self).__init__()
        self.UI_kind.ItemsSource = list(LABELS)
        self.UI_kind.SelectedIndex = max(0, min(len(KINDS) - 1, state.get('kind', 0)))
        self.UI_search.Text = state.get('search', '')
        self.UI_duplicates.IsChecked = state.get('duplicates', False)
        self.UI_unused.IsChecked = state.get('unused', False)
        self.UI_status.Text = status
        self.UI_error.Text = ('Scan incomplete; these kinds are disabled: ' + '; '.join(errors)) if errors else ''
        self.UI_warning.Text = PATTERN_WARNING
        self._timer = DispatcherTimer()
        self._timer.Interval = TimeSpan.FromMilliseconds(250)
        self._timer.Tick += self.UIe_search_tick
        self._busy = False
        self._refresh()
        enable_range_tick(self.UI_styles, lambda row: row.Purge,
                          self._set_purge_ticks, can_tick=lambda row: row.CanPurge,
                          tick_column=5)

    def _reset_confirm(self):
        self._armed = None
        self.UI_confirm.Text = ''
        self.UI_merge.Content = 'Apply merges'
        self.UI_delete.Content = 'Delete unused (ticked)'
        self.UI_merge.Style = self.FindResource('BrandPrimaryButton')
        self.UI_delete.Style = self.FindResource('BrandSecondaryButton')

    def _save_state(self):
        self.session_state = dict(plan=[dict(p) for p in self._plan], purge=sorted(self._purge),
                                  kind=self.UI_kind.SelectedIndex, search=self.UI_search.Text,
                                  duplicates=bool(self.UI_duplicates.IsChecked),
                                  unused=bool(self.UI_unused.IsChecked))

    def _refresh(self, keep_rows=False):
        self._busy = True
        try:
            self._reset_confirm()
            kind = KINDS[max(0, self.UI_kind.SelectedIndex)]
            self.UI_scope.Text = SCAN_SCOPE[kind]
            text = text_type(self.UI_search.Text or '').strip().lower()
            staged = dict((p['source'], p['target']) for p in self._plan)
            protected = set(staged).union(staged.values())
            candidates = set(r['id'] for r in purge_candidates(self._rows)).difference(protected)
            existing = dict((row.Id, row) for row in self.UI_styles.ItemsSource) if keep_rows else {}
            visible = []
            for row in sorted(self._rows, key=lambda r: (r['name'].lower(), r['id'])):
                sid = row['id']
                if row['kind'] != kind:
                    continue
                if text and text not in row['name'].lower() and text not in text_type(sid):
                    continue
                if self.UI_duplicates.IsChecked and sid not in self._groups:
                    continue
                if self.UI_unused.IsChecked and row['usage_count'] != 0:
                    continue
                choices = [Choice(None, 'Replace with...')]
                choices.extend(Choice(t['id'], '{0} [{1}]'.format(t['name'], t['id']))
                               for t in valid_targets(row, self._rows, self._plan)
                               if t['id'] not in self._purge)
                if sid in self._purge:
                    choices = choices[:1]
                updated = GridRow(row, self._groups.get(sid, ''), choices,
                                  staged.get(sid), sid in self._purge, sid in candidates)
                current = existing.get(sid)
                if current is not None:
                    current.__dict__.update(updated.__dict__)
                    updated = current
                visible.append(updated)
            self.UI_styles.ItemsSource = _collection(visible, GridRow)
            plan_rows = [PlanRow(self._index[p['source']], self._index[p['target']]) for p in self._plan]
            plan_rows.extend(PlanRow(self._index[sid], None) for sid in sorted(self._purge))
            self.UI_plan.ItemsSource = _collection(plan_rows, PlanRow)
            self.UI_plan_title.Text = 'STAGED PLAN  /  {0} styles'.format(len(plan_rows))
            self.UI_count.Text = '{0} styles visible'.format(len(visible))
            self.UI_merge.IsEnabled = bool(self._plan)
            self.UI_delete.IsEnabled = bool(self._purge)
            warning = any(self._index[r.Id]['kind'] in ('line_pattern', 'fill_pattern') for r in plan_rows)
            self.UI_warning_box.Visibility = Visibility.Visible if warning else Visibility.Collapsed
            self._save_state()
        finally:
            self._busy = False

    def UIe_target(self, sender, args):
        if self._busy or not isinstance(sender, ComboBox) or sender.DataContext is None:
            return
        if not sender.IsKeyboardFocusWithin and not sender.IsDropDownOpen:
            return  # Ignore initial/deferred WPF binding notifications.
        row, target = sender.DataContext, sender.SelectedValue
        old = next((p['target'] for p in self._plan if p['source'] == row.Id), None)
        if old == target:
            return
        self._plan = [p for p in self._plan if p['source'] != row.Id]
        if target is not None:
            item = dict(source=row.Id, target=int(target))
            try:
                validate_plan(self._rows, self._plan + [item])
                self._plan.append(item)
            except ValueError as ex:
                self.UI_status.Text = text_type(ex)
        self._refresh()

    def _set_purge_ticks(self, items, value):
        if self._busy:
            return
        for row in items:
            if row.CanPurge:
                if value:
                    self._purge.add(row.Id)
                else:
                    self._purge.discard(row.Id)
        self._refresh(keep_rows=True)

    def UIe_purge_tick(self, sender, args):
        if self._busy or sender.DataContext is None or not sender.DataContext.CanPurge:
            return
        row = sender.DataContext
        if bool(sender.IsChecked) == (row.Id in self._purge):
            return
        self._set_purge_ticks([row], bool(sender.IsChecked))

    def UIe_filter(self, sender, args):
        if not self._busy:
            self._refresh()

    def UIe_search(self, sender, args):
        if self._busy:
            return
        self._reset_confirm()
        self._timer.Stop()
        self._timer.Start()

    def UIe_search_tick(self, sender, args):
        self._timer.Stop()
        self._refresh()

    def UIe_remove(self, sender, args):
        item = self.UI_plan.SelectedItem
        if item is not None:
            self._plan = [p for p in self._plan if p['source'] != item.Id]
            self._purge.discard(item.Id)
            self._refresh()

    def _confirm_action(self, action):
        payload = ([dict(p) for p in self._plan] if action == 'merge' else sorted(self._purge))
        if not payload:
            return
        if action == 'merge':
            validate_plan(self._rows, payload)
        key = (action, tuple((p['source'], p['target']) for p in payload)
               if action == 'merge' else tuple(payload))
        if self._armed != key:
            self._reset_confirm()
            self._armed = key
            button = self.UI_merge if action == 'merge' else self.UI_delete
            button.Content = 'Delete {0} styles'.format(len(payload))
            button.Style = self.FindResource('BrandDangerButton')
            uses = sum(self._index[p['source']]['usage_count'] for p in payload) if action == 'merge' else 0
            self.UI_confirm.Text = ('Confirm deletion of {0} source styles; {1} users/slots will move. '
                                    'Click the red button again. Close cancels.').format(len(payload), uses)
            return
        self.result_action, self.result_payload = action, payload
        self._save_state()
        self.Close()

    def UIe_merge(self, sender, args):
        self._confirm_action('merge')

    def UIe_delete(self, sender, args):
        self._confirm_action('purge')

    def UIe_close(self, sender, args):
        self.Close()

    def UIe_closing(self, sender, args):
        if hasattr(self, '_timer'):
            self._timer.Stop()
        if not self._busy:
            self._save_state()

    def UIe_grid_input(self, sender, args):
        sender.BeginEdit(args)

    def UIe_combo_wheel(self, sender, args):
        # Scroll the grid instead of silently changing a destructive replacement.
        args.Handled = True
        self._scroll_grid(args.Delta)

    def _scroll_grid(self, delta):
        def find(node):
            if isinstance(node, ScrollViewer):
                return node
            for i in range(VisualTreeHelper.GetChildrenCount(node)):
                result = find(VisualTreeHelper.GetChild(node, i))
                if result is not None:
                    return result
            return None
        scroll = find(self.UI_styles)
        if scroll is not None:
            scroll.ScrollToVerticalOffset(scroll.VerticalOffset - delta / 40.0)

    def UIe_grid_wheel(self, sender, args):
        args.Handled = True
        self._scroll_grid(args.Delta)
