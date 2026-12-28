# -*- coding: utf-8 -*-
"""Modal detached editor. All Revit/app setting writes belong to script.py."""
import copy
import os

from pyrevit import script  # Must precede wpf under IronPython.
import wpf
from System import TimeSpan
from System.Collections.ObjectModel import ObservableCollection
from System.Windows.Threading import DispatcherTimer
from Microsoft.Win32 import OpenFileDialog, SaveFileDialog

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona import project_params_logic as logic


class ParameterItem(object):
    def __init__(self, value, checked=False):
        self.value = value
        self.Checked = checked
        self.Name = value['name']
        self.Kind = 'shared' if value['is_shared'] else 'project'
        self.DataType = value['data_type']
        self.Group = value['group']
        self.Binding = value['binding']
        self.Vary = 'yes' if value['vary_by_group'] else 'no'
        self.Categories = u'; '.join(value['categories'])
        self.Staged = bool(value.get('staged'))


class CategoryItem(object):
    def __init__(self, category, locked=False, checked=False):
        self.Id = category['id']
        self.Label = category['name']
        self.Checked = locked or checked
        self.CanEdit = not locked and category['allows']
        self.Hint = ('Already bound. Removing a category can delete stored values; v1 locks it.'
                     if locked else 'Add this category; existing bindings will be preserved.')


class DefinitionItem(object):
    def __init__(self, value, reserved):
        self.value = value
        self.Name = value['name']
        self.DataType = value['data_type']
        self.Checked = False
        self.CanEdit = not any(r.get('guid') == value['guid'] or r['name'].lower() == value['name'].lower()
                               for r in reserved)
        self.Hint = 'Already loaded or a name collision' if not self.CanEdit else value['guid']


def _items(values):
    result = ObservableCollection[object]()
    for value in values:
        result.Add(value)
    return result


class ProjectParamsWindow(OABaseWindow):
    def __init__(self, rows, categories, groups, document_key, reserved, session):
        self._ready = False
        self.result_action, self.result_payload = None, None
        self.session = copy.deepcopy(session)
        self._rows, self._categories, self._reserved = rows, categories, reserved
        self._allowed = set(c['id'] for c in categories if c['allows'])
        self._document_key = document_key
        self._targets, self._category_items, self._parameters = [], [], []
        self._timer = DispatcherTimer()
        self._timer.Interval = TimeSpan.FromMilliseconds(250)
        self._timer.Tick += self.UIe_debounce
        wpf.LoadComponent(self, os.path.join(os.path.dirname(__file__), 'ProjectParamsUI.xaml'))
        OABaseWindow.__init__(self)
        self.Closed += self.UIe_closed
        filters = self.session.get('filters', {})
        for control, values, key in [(self.UI_kind, ['All kinds', 'shared', 'project'], 'kind'),
                                     (self.UI_binding, ['All bindings', 'instance', 'type'], 'binding'),
                                     (self.UI_group, ['All groups'] + sorted(set(r['group'] for r in rows)), 'group'),
                                     (self.UI_category, ['All categories'] + sorted(set(c for r in rows for c in r['categories'])), 'category')]:
            control.ItemsSource = values
            control.SelectedItem = filters.get(key) if filters.get(key) in values else values[0]
        self.UI_search.Text = filters.get('search', '')
        self.UI_sp_file.Text = self.session['sp_file']
        self.UI_sp_file.ToolTip = self.session['sp_file'] or 'No shared parameter file selected'
        self.UI_new_binding.ItemsSource = ['instance', 'type']
        self.UI_new_binding.SelectedItem = self.session.get('new_binding', 'instance')
        self.UI_new_group.ItemsSource = groups
        self.UI_new_group.SelectedItem = self.session.get('new_group')
        if self.UI_new_group.SelectedIndex < 0 and groups:
            self.UI_new_group.SelectedIndex = 0
        self.UI_vary.IsChecked = self.session.get('new_vary', False)
        self._new_categories = [CategoryItem(c, checked=c['id'] in self.session.get('new_categories', []))
                                for c in categories if c['allows']]
        self.UI_new_categories.ItemsSource = _items(self._new_categories)
        self._definitions = [DefinitionItem(d, reserved + self.session['staged']) for d in self.session['catalog']
                             if d['sp_file'] == self.session['sp_file']]
        self.UI_sp_group.ItemsSource = ['All source groups'] + sorted(set(d.value['sp_group'] for d in self._definitions))
        self.UI_sp_group.SelectedIndex = 0
        self.UI_tabs.SelectedIndex = self.session.get('tab', 0)
        self._ready = True
        self._refresh()
        self.UIe_sp_filter(None, None)
        enable_range_tick(self.UI_grid, lambda item: item.Checked,
                          self._set_parameter_ticks, tick_column=0)
        enable_range_tick(self.UI_definitions, lambda item: item.Checked,
                          self._set_definition_ticks, can_tick=lambda item: item.CanEdit, tick_column=0)
        self.UIe_new_binding(None, None)
        self._preview()
        self._message(self.session['status'])

    def _message(self, value):
        self.UI_status.Text = value
        self.UI_status.ToolTip = value
        self.session['status'] = value

    def _save(self):
        self.session['filters'] = dict(search=self.UI_search.Text,
            kind=self.UI_kind.SelectedItem, binding=self.UI_binding.SelectedItem,
            group=self.UI_group.SelectedItem, category=self.UI_category.SelectedItem)
        self.session['checked'] = [p.value['key'] for p in self._parameters if p.Checked]
        self.session['tab'] = self.UI_tabs.SelectedIndex
        self.session['new_binding'] = self.UI_new_binding.SelectedItem
        self.session['new_group'] = self.UI_new_group.SelectedItem
        self.session['new_vary'] = bool(self.UI_vary.IsChecked)
        self.session['new_categories'] = [c.Id for c in self._new_categories if c.Checked]

    def _dispatch(self, action, payload=None):
        self._save()
        self.result_action, self.result_payload = action, payload
        self.Close()

    def _refresh(self):
        selected = self.UI_grid.SelectedItem
        selected_key = selected.value['key'] if selected else None
        checked = set(p.value['key'] for p in self._parameters if p.Checked) if self._parameters else set(self.session.get('checked', []))
        projected = logic.projected_rows(self._rows, self.session['staged'], self._categories)
        self._parameters = [ParameterItem(r, r['key'] in checked) for r in projected]
        self._filter()
        match = next((p for p in self._visible if p.value['key'] == selected_key), None)
        self.UI_grid.SelectedItem = match
        self.UI_apply.IsEnabled = bool(self.session['staged'])

    def _filter(self):
        if not self._ready:
            return
        query = logic.text(self.UI_search.Text).lower()
        kind, binding = self.UI_kind.SelectedItem, self.UI_binding.SelectedItem
        group, category = self.UI_group.SelectedItem, self.UI_category.SelectedItem
        self._visible = [p for p in self._parameters
            if (not query or query in (p.Name + ' ' + p.value['key']).lower())
            and (kind == 'All kinds' or kind == p.Kind)
            and (binding == 'All bindings' or binding == p.Binding)
            and (group == 'All groups' or group == p.Group)
            and (category == 'All categories' or category in p.value['categories'])]
        self.UI_grid.ItemsSource = _items(self._visible)
        self.UI_counts.Text = '{0} visible / {1} parameters | {2} staged'.format(
            len(self._visible), len(self._parameters), len(self.session['staged']))

    def _stage(self, changes):
        result = logic.plan_changes(self._rows, self.session['staged'] + changes,
            self._categories, self._allowed, self.session['catalog'], self._reserved)
        if result['errors']:
            self._message(u'; '.join(result['errors']))
            return False
        self.session['staged'] = result['changes']
        self._refresh()
        self._message('{0} parameter changes staged. Apply writes to Revit.'.format(len(result['changes'])))
        return True

    def _show_categories(self, targets):
        self._targets = targets
        committed = dict((r['key'], r) for r in self._rows)
        original = [set(committed[p.value['key']]['category_ids']) for p in targets]
        locked = set.intersection(*original) if original else set()
        staged = [set(p.value['category_ids']) for p in targets]
        common = set.intersection(*staged) if staged else set()
        self._category_items = [CategoryItem(c, c['id'] in locked, c['id'] in common)
                                for c in self._categories if c['allows'] or c['id'] in locked]
        self.UI_categories.ItemsSource = _items(self._category_items)
        self.UI_detail.Text = targets[0].Name if len(targets) == 1 else 'Add categories to {0} ticked parameters'.format(len(targets))
        self.UI_identity.Text = targets[0].value['key'] if len(targets) == 1 else 'Each target keeps all existing categories, binding kind and group.'

    def _preview(self):
        preview = self.session.get('preview')
        if not preview:
            return
        lines = list(preview['errors'])
        cats = dict((c['id'], c['name']) for c in self._categories)
        current = dict((r['key'], r) for r in self._rows)
        for change in preview['changes']:
            metadata = change if change['action'] == 'create' else current[change['key']]
            label = 'Create shared parameter' if change['action'] == 'create' else 'Add categories'
            description = '{0}: {1}\n{2}\nCategories to add: {3}\nBinding: {4} | Group: {5} | Vary: {6}'.format(
                label, change['name'], change['key'],
                u'; '.join(cats.get(c, str(c)) for c in change['category_ids']),
                metadata['binding'], metadata['group'], 'yes' if metadata['vary_by_group'] else 'no')
            if change['action'] == 'create':
                description += '\nShared file: ' + change['sp_file']
            lines.append(description)
        self.UI_preview.Text = u'\n\n'.join(lines) or 'No additive changes found.'
        self.UI_stage_preview.IsEnabled = bool(preview['changes']) and not preview['errors']

    def UIe_filter(self, sender, event):
        if self._ready:
            self._timer.Stop()
            self._timer.Start()

    def UIe_debounce(self, sender, event):
        self._timer.Stop()
        self._filter()

    def UIe_closed(self, sender, event):
        self._timer.Stop()
        self._timer.Tick -= self.UIe_debounce

    def UIe_selection(self, sender, event):
        if not self._ready:
            return
        selected = self.UI_grid.SelectedItem
        if selected and selected.value['key'] in set(r['key'] for r in self._rows):
            self._show_categories([selected])
        else:
            self._targets = []
            self.UI_categories.ItemsSource = None
            self.UI_detail.Text = 'Select an existing parameter'
            self.UI_identity.Text = 'New definitions can be removed from staging with Clear.'

    def UIe_bulk(self, sender, event):
        targets = [p for p in self._parameters if p.Checked and p.value['key'] in set(r['key'] for r in self._rows)]
        if not targets:
            self._message('Tick existing parameters in the grid first.')
            return
        self.UI_tabs.SelectedIndex = 0
        self._show_categories(targets)

    def UIe_stage_categories(self, sender, event):
        ids = [c.Id for c in self._category_items if c.Checked]
        if not self._targets:
            self._message('Select a parameter, or tick parameters and use Add categories.')
            return
        targets = list(self._targets)
        self._stage([dict(action='add_categories', key=p.value['key'], category_ids=ids) for p in targets])

    def _set_parameter_ticks(self, items, value):
        for item in items:
            item.Checked = value
        # Tick-only refresh must keep row identity and the category detail target.
        self.UI_grid.Items.Refresh()

    def _set_definition_ticks(self, items, value):
        for item in items:
            if item.CanEdit:
                item.Checked = value
        self.UI_definitions.Items.Refresh()

    def UIe_tick_all(self, sender, event):
        self._set_parameter_ticks(self._visible, True)

    def UIe_untick(self, sender, event):
        self._set_parameter_ticks(self._parameters, False)

    def UIe_new(self, sender, event):
        self.UI_tabs.SelectedIndex = 1
        if not self._definitions:
            if self.session['sp_file']:
                self._dispatch('load_sp', self.session['sp_file'])
            else:
                self.UIe_browse(sender, event)

    def UIe_browse(self, sender, event):
        picker = OpenFileDialog()
        picker.Title, picker.Filter = 'Read shared parameter file', 'Shared parameter files (*.txt)|*.txt'
        if self.session['sp_file']:
            picker.FileName = self.session['sp_file']
        if picker.ShowDialog(self) == True:
            self._dispatch('load_sp', picker.FileName)

    def UIe_sp_filter(self, sender, event):
        if self._ready:
            selected = self.UI_sp_group.SelectedItem
            self.UI_definitions.ItemsSource = _items([d for d in self._definitions
                if selected == 'All source groups' or d.value['sp_group'] == selected])

    def UIe_new_binding(self, sender, event):
        if self._ready:
            self.UI_vary.IsEnabled = self.UI_new_binding.SelectedItem == 'instance'
            if not self.UI_vary.IsEnabled:
                self.UI_vary.IsChecked = False

    def UIe_stage_new(self, sender, event):
        definitions = [d for d in self._definitions if d.Checked and d.CanEdit]
        if not definitions:
            self._message('Tick shared definitions first.')
            return
        requests = []
        for item in definitions:
            value = dict(item.value)
            value.update(action='create', binding=self.UI_new_binding.SelectedItem,
                         group=self.UI_new_group.SelectedItem, vary_by_group=bool(self.UI_vary.IsChecked),
                         category_ids=[c.Id for c in self._new_categories if c.Checked])
            requests.append(value)
        if self._stage(requests):
            for item in definitions:
                item.Checked, item.CanEdit, item.Hint = False, False, 'Already staged'
            self.UI_definitions.Items.Refresh()

    def UIe_export(self, sender, event):
        picker = SaveFileDialog()
        picker.Title, picker.Filter, picker.FileName = 'Export committed project parameter list', 'Excel workbook (*.xlsx)|*.xlsx', 'Project Parameters.xlsx'
        if picker.ShowDialog(self) == True:
            try:
                logic.export_excel(picker.FileName, self._rows, self._document_key)
                self._message('Exported committed parameter list: ' + picker.FileName)
            except Exception as ex:
                self._message('Export failed: ' + logic.text(ex))

    def UIe_import(self, sender, event):
        picker = OpenFileDialog()
        picker.Title, picker.Filter = 'Preview Project Parameters workbook', 'Excel workbook (*.xlsx)|*.xlsx'
        if picker.ShowDialog(self) == True:
            self._dispatch('import', picker.FileName)

    def UIe_stage_preview(self, sender, event):
        preview = self.session.get('preview')
        if preview and not preview['errors'] and self._stage(preview['changes']):
            self.session['preview'] = None
            self.UI_preview.Text = 'Preview staged. Review the tinted rows, then Apply.'
            self.UI_stage_preview.IsEnabled = False

    def UIe_apply(self, sender, event):
        if self.session['staged']:
            self._dispatch('apply')

    def UIe_clear(self, sender, event):
        self.session['staged'], self.session['preview'] = [], None
        for item in self._definitions:
            fresh = DefinitionItem(item.value, self._reserved)
            item.Checked, item.CanEdit, item.Hint = False, fresh.CanEdit, fresh.Hint
        self.UI_definitions.Items.Refresh()
        self.UI_stage_preview.IsEnabled = False
        self.UI_preview.Text = 'Staged changes and import preview cleared.'
        self._refresh()
        self._message('All staged changes cleared.')

    def UIe_close(self, sender, event):
        self.result_action = None
        self.Close()
