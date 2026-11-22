# -*- coding: utf-8 -*-
"""Parameter Link modal WPF window and UI handlers.

All Revit write transactions occur in script.py after ShowDialog() returns.
Reads during ShowDialog() are read-only closures for categories, parameters and preview.
"""
import copy
import os
import sys

from pyrevit import script as pyscript
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')
import wpf

from System.Windows import Visibility
from System.Windows.Media import SolidColorBrush, Color
from System.Collections.ObjectModel import ObservableCollection
from Microsoft.Win32 import OpenFileDialog, SaveFileDialog

from bainona.wpf import OABaseWindow
from bainona.ids import id_int
import bainona.data_link_collect as collect
import bainona.data_link_logic as dl_logic
import bainona.parameter_link_logic as pl_logic

PATH_XAML = os.path.join(os.path.dirname(__file__), 'ParameterLinkUI.xaml')


class RuleWrapper(object):
    def __init__(self, rule_dict):
        self.rule = rule_dict
        self.IsTicked = bool(rule_dict.get('enabled', True))
        self.Name = rule_dict.get('name', u'Rule')


class CategoryItem(object):
    def __init__(self, cat_dict, is_checked=False):
        self.id = cat_dict['id']
        self.Name = cat_dict['name']
        self.count = cat_dict.get('count', 0)
        self.CountText = u'({0:,})'.format(self.count)
        self.IsChecked = is_checked


class PartWrapper(object):
    def __init__(self, part_dict, label_lookup=None):
        self.part = part_dict
        self.kind = part_dict.get('kind', 'param')
        if self.kind == 'param':
            self.HeaderText = u'[Param]'
            self.TextVisibility = Visibility.Collapsed
            self.TextValue = u''
            cid = part_dict.get('column_id', u'')
            self.LabelText = label_lookup.get(cid, cid) if label_lookup else cid
        else:
            self.HeaderText = u'[Text]'
            self.TextVisibility = Visibility.Visible
            self.TextValue = part_dict.get('value', u'')
            self.LabelText = u''


class PreviewRow(object):
    def __init__(self, element_label, category, current, new, status, brush):
        self.ElementLabel = element_label
        self.Category = category
        self.Current = current
        self.New = new
        self.Status = status
        self.StatusBrush = brush


class ParameterLinkWindow(OABaseWindow):
    def __init__(self, doc, uidoc, initial_rule_set=None, summary_message=None):
        wpf.LoadComponent(self, PATH_XAML)
        super(ParameterLinkWindow, self).__init__()

        self.doc = doc
        self.uidoc = uidoc
        self.result_action = None
        self.result_payload = None

        self._scope = 'model'
        self._rules = []
        self._rules_collection = ObservableCollection[RuleWrapper]()
        self.UI_rules_list.ItemsSource = self._rules_collection

        self._all_categories = []
        self._cat_collection = ObservableCollection[CategoryItem]()
        self.UI_cat_list.ItemsSource = self._cat_collection

        self._parts_collection = ObservableCollection[PartWrapper]()
        self.UI_parts_list.ItemsSource = self._parts_collection

        self._preview_collection = ObservableCollection[PreviewRow]()
        self.UI_preview_grid.ItemsSource = self._preview_collection

        self._available_specs = []
        self._spec_lookup = {}
        self._loading_rule = False
        self._updating_preview = False

        self._init_rulesets(initial_rule_set)
        self._refresh_scope_data()

        if summary_message:
            self._show_message(summary_message)
        else:
            self._show_message(u'Ready. Tick rules and click Run ticked rules.')

    # -------------------------------------------------------------------------
    # RULE SETS
    # -------------------------------------------------------------------------
    def _init_rulesets(self, initial_rule_set=None):
        self._rules_folder = pl_logic.rules_dir()
        sets = pl_logic.list_rule_sets(self._rules_folder)

        last_path = pl_logic.get_last_ruleset_path()
        selected_set = None

        if initial_rule_set:
            selected_set = initial_rule_set
        elif last_path and os.path.isfile(last_path):
            try:
                selected_set, _ = pl_logic.load_rule_set(last_path)
            except Exception:
                selected_set = None

        if not selected_set and sets:
            try:
                selected_set, _ = pl_logic.load_rule_set(sets[0][1])
            except Exception:
                selected_set = None

        if not selected_set:
            selected_set = {
                'version': 1,
                'name': u'Default Rules',
                'rules': [
                    {
                        'name': u'Rule 1',
                        'rows_mode': 'instances',
                        'category_ids': [],
                        'parts': [],
                        'separator': u' - ',
                        'skip_if_empty': True,
                        'target': u'',
                        'enabled': True,
                    }
                ]
            }

        self._current_rule_set = selected_set
        self._refresh_rulesets_combo()
        self._load_rule_set(selected_set)

    def _refresh_rulesets_combo(self):
        self.UI_rulesets_combo.Items.Clear()
        sets = pl_logic.list_rule_sets(self._rules_folder)
        active_name = self._current_rule_set.get('name', u'Default Rules')
        active_index = -1

        for idx, (name, path) in enumerate(sets):
            self.UI_rulesets_combo.Items.Add(name)
            if name == active_name:
                active_index = idx

        if active_index >= 0:
            self.UI_rulesets_combo.SelectedIndex = active_index
        elif self.UI_rulesets_combo.Items.Count > 0:
            self.UI_rulesets_combo.SelectedIndex = 0
        else:
            self.UI_rulesets_combo.Items.Add(active_name)
            self.UI_rulesets_combo.SelectedIndex = 0

    def _load_rule_set(self, rule_set):
        norm, _ = pl_logic.normalise_rule_set(rule_set)
        self._current_rule_set = norm
        self._rules = [RuleWrapper(r) for r in norm['rules']]
        if not self._rules:
            new_r = pl_logic.normalise_rule({'name': u'Rule 1'})[0]
            self._rules = [RuleWrapper(new_r)]
            self._current_rule_set['rules'] = [new_r]

        self._rebuild_rules_list()
        if self._rules:
            self.UI_rules_list.SelectedIndex = 0

    def _rebuild_rules_list(self):
        self._rules_collection.Clear()
        for r in self._rules:
            self._rules_collection.Add(r)
        self.UI_rules_count.Text = u'{0} rules'.format(len(self._rules))

    def _get_selected_rule(self):
        idx = self.UI_rules_list.SelectedIndex
        if 0 <= idx < len(self._rules):
            return self._rules[idx].rule
        return None

    # -------------------------------------------------------------------------
    # SCOPE & CATEGORIES & PARAMETERS
    # -------------------------------------------------------------------------
    def _refresh_scope_data(self):
        current_rule = self._get_selected_rule()
        rows_mode = current_rule.get('rows_mode', 'instances') if current_rule else 'instances'
        try:
            element_ids = collect.scope_element_ids(self.doc, self.uidoc, self._scope)
            self._all_categories = collect.collect_categories(self.doc, element_ids, rows_mode)
        except Exception:
            self._all_categories = []

        self._filter_categories()
        self._refresh_parameters()

    def _filter_categories(self):
        current_rule = self._get_selected_rule()
        checked_ids = set(current_rule.get('category_ids', [])) if current_rule else set()
        query = (self.UI_cat_search.Text or u'').strip().lower()

        self._cat_collection.Clear()
        checked_count = 0
        for cat in self._all_categories:
            is_checked = cat['id'] in checked_ids
            if is_checked:
                checked_count += 1
            if query and query not in cat['name'].lower():
                continue
            self._cat_collection.Add(CategoryItem(cat, is_checked=is_checked))

        self.UI_cat_count.Text = u'{0} checked'.format(checked_count)

    def _refresh_parameters(self):
        current_rule = self._get_selected_rule()
        if not current_rule:
            self._available_specs = []
            self._spec_lookup = {}
            self._rebuild_combos()
            return

        cat_ids = current_rule.get('category_ids', [])
        rows_mode = current_rule.get('rows_mode', 'instances')

        if not cat_ids:
            self._available_specs = []
            self._spec_lookup = {}
            self._rebuild_combos()
            self._update_preview()
            return

        try:
            if rows_mode == 'types':
                sample_ids = collect.collect_type_ids(self.doc, cat_ids)[:200]
            else:
                scope_ids = collect.scope_element_ids(self.doc, self.uidoc, self._scope)
                wanted = set(cat_ids)
                sample_ids = [eid for eid in scope_ids
                              if str(id_int(self.doc.GetElement(eid).Category.Id)) in wanted][:200]

            self._available_specs = collect.discover_parameters(self.doc, sample_ids, rows_mode)
        except Exception:
            self._available_specs = []

        self._spec_lookup = {}
        for s in self._available_specs:
            cid = dl_logic.column_id(s)
            label = dl_logic.spec_label(s)
            self._spec_lookup[cid] = label

        self._rebuild_combos()
        self._update_preview()

    def _rebuild_combos(self):
        self._loading_rule = True
        try:
            # Add param combo
            self.UI_add_param_combo.Items.Clear()
            for s in self._available_specs:
                cid = dl_logic.column_id(s)
                label = dl_logic.spec_label(s)
                self.UI_add_param_combo.Items.Add(u'{0} [{1}]'.format(label, s.get('storage', '')))
            if self.UI_add_param_combo.Items.Count > 0:
                self.UI_add_param_combo.SelectedIndex = 0

            # Target combo: only writable String or Integer parameters
            self.UI_target_combo.Items.Clear()
            current_rule = self._get_selected_rule()
            target_cid = current_rule.get('target', u'') if current_rule else u''
            target_index = -1

            writable_specs = [s for s in self._available_specs if s.get('storage') in ('String', 'Integer')]
            for idx, s in enumerate(writable_specs):
                cid = dl_logic.column_id(s)
                label = u'{0} ({1})'.format(s.get('name', ''), 'Type' if s.get('owner') == 'type' else 'Instance')
                self.UI_target_combo.Items.Add(label)
                if cid == target_cid:
                    target_index = idx

            if target_index >= 0:
                self.UI_target_combo.SelectedIndex = target_index
            elif self.UI_target_combo.Items.Count > 0:
                self.UI_target_combo.SelectedIndex = -1

            self._update_type_warning()
        finally:
            self._loading_rule = False

    def _update_type_warning(self):
        current_rule = self._get_selected_rule()
        if not current_rule:
            self.UI_type_warning.Visibility = Visibility.Collapsed
            return
        target_cid = current_rule.get('target', u'')
        _, owner = pl_logic.parse_column_id(target_cid)
        if owner == 'type':
            self.UI_type_warning.Visibility = Visibility.Visible
        else:
            self.UI_type_warning.Visibility = Visibility.Collapsed

    # -------------------------------------------------------------------------
    # RULE SELECTION & FORM EDITING
    # -------------------------------------------------------------------------
    def _display_current_rule(self):
        current_rule = self._get_selected_rule()
        if not current_rule:
            return

        self._loading_rule = True
        try:
            # Rows mode
            is_types = current_rule.get('rows_mode') == 'types'
            self.UI_mode_types.IsChecked = is_types
            self.UI_mode_instances.IsChecked = not is_types

            # Separator & skip empty
            self.UI_separator_box.Text = current_rule.get('separator', u'')
            self.UI_skip_empty_check.IsChecked = bool(current_rule.get('skip_if_empty', False))

            # Parts list
            self._rebuild_parts_list()
        finally:
            self._loading_rule = False

        self._filter_categories()
        self._refresh_parameters()

    def _rebuild_parts_list(self):
        current_rule = self._get_selected_rule()
        self._parts_collection.Clear()
        if not current_rule:
            return
        for p in current_rule.get('parts', []):
            self._parts_collection.Add(PartWrapper(p, self._spec_lookup))

    # -------------------------------------------------------------------------
    # LIVE PREVIEW
    # -------------------------------------------------------------------------
    def _update_preview(self):
        if self._updating_preview:
            return
        self._updating_preview = True
        try:
            self._preview_collection.Clear()
            current_rule = self._get_selected_rule()
            if not current_rule:
                self.UI_preview_count.Text = u'0 rows'
                return

            cat_ids = current_rule.get('category_ids', [])
            target = current_rule.get('target', u'')
            if not cat_ids or not target:
                self.UI_preview_count.Text = u'0 rows'
                return

            rows_mode = current_rule.get('rows_mode', 'instances')

            # Identify sample elements
            if rows_mode == 'types':
                sample_ids = collect.collect_type_ids(self.doc, cat_ids)[:20]
            else:
                scope_ids = collect.scope_element_ids(self.doc, self.uidoc, self._scope)
                wanted = set(cat_ids)
                sample_ids = [eid for eid in scope_ids
                              if str(id_int(self.doc.GetElement(eid).Category.Id)) in wanted][:20]

            if not sample_ids:
                self.UI_preview_count.Text = u'0 rows'
                return

            # Needed specs
            needed_cids = set()
            needed_cids.add(target)
            for p in current_rule.get('parts', []):
                if p.get('kind') == 'param':
                    needed_cids.add(p.get('column_id', u''))

            needed_specs = []
            for s in self._available_specs:
                if dl_logic.column_id(s) in needed_cids:
                    needed_specs.append(s)

            rows = collect.read_rows(self.doc, sample_ids, needed_specs, rows_mode)
            preview_results = pl_logic.preview(rows, current_rule)

            green_brush = self._brush_from_resource('BrandSuccess', Color.FromRgb(31, 107, 74))
            red_brush = self._brush_from_resource('BrandWarning', Color.FromRgb(176, 48, 58))
            muted_brush = self._brush_from_resource('TextMuted', Color.FromRgb(85, 101, 122))

            for row_dict, (uid, current, new, status) in zip(rows, preview_results):
                elem_label = row_dict.get('type') or row_dict.get('element_id', u'')
                cat_name = row_dict.get('category', u'')
                if status == 'OK':
                    b = green_brush
                elif status == 'Problem':
                    b = red_brush
                else:
                    b = muted_brush

                self._preview_collection.Add(PreviewRow(elem_label, cat_name, current, new, status, b))

            self.UI_preview_count.Text = u'{0} rows'.format(len(preview_results))
        finally:
            self._updating_preview = False

    def _brush_from_resource(self, key, fallback_color):
        try:
            res = self.FindResource(key)
            if isinstance(res, SolidColorBrush):
                return res
        except Exception:
            pass
        return SolidColorBrush(fallback_color)

    def _show_message(self, message, warning=False):
        self.UI_status_message.Text = message
        if warning:
            self.UI_status_message.Foreground = self._brush_from_resource('BrandWarning', Color.FromRgb(176, 48, 58))
        else:
            self.UI_status_message.Foreground = self._brush_from_resource('TextPrimary', Color.FromRgb(24, 36, 51))

    # -------------------------------------------------------------------------
    # UI EVENT HANDLERS - RULES
    # -------------------------------------------------------------------------
    def UIe_rule_selected(self, sender, e):
        if self._loading_rule:
            return
        self._display_current_rule()

    def UIe_rule_tick(self, sender, e):
        # TwoWay binding updates wrapper.IsTicked
        for item in self._rules:
            item.rule['enabled'] = item.IsTicked

    def UIe_rule_renamed(self, sender, e):
        for item in self._rules:
            item.rule['name'] = item.Name

    def UIe_rule_add(self, sender, e):
        new_name = u'Rule {0}'.format(len(self._rules) + 1)
        new_rule = pl_logic.normalise_rule({
            'name': new_name,
            'rows_mode': 'instances',
            'category_ids': [],
            'parts': [],
            'separator': u' - ',
            'skip_if_empty': True,
            'target': u'',
            'enabled': True,
        })[0]
        wrapper = RuleWrapper(new_rule)
        self._rules.append(wrapper)
        self._current_rule_set['rules'].append(new_rule)
        self._rebuild_rules_list()
        self.UI_rules_list.SelectedIndex = len(self._rules) - 1
        self._show_message(u'Added {0}'.format(new_name))

    def UIe_rule_duplicate(self, sender, e):
        current_rule = self._get_selected_rule()
        if not current_rule:
            return
        dup_dict = copy.deepcopy(current_rule)
        dup_dict['name'] = dup_dict['name'] + u' (Copy)'
        wrapper = RuleWrapper(dup_dict)
        self._rules.append(wrapper)
        self._current_rule_set['rules'].append(dup_dict)
        self._rebuild_rules_list()
        self.UI_rules_list.SelectedIndex = len(self._rules) - 1
        self._show_message(u'Duplicated rule')

    def UIe_rule_delete(self, sender, e):
        idx = self.UI_rules_list.SelectedIndex
        if 0 <= idx < len(self._rules):
            del self._rules[idx]
            del self._current_rule_set['rules'][idx]
            if not self._rules:
                new_rule = pl_logic.normalise_rule({'name': u'Rule 1'})[0]
                self._rules.append(RuleWrapper(new_rule))
                self._current_rule_set['rules'].append(new_rule)
            self._rebuild_rules_list()
            self.UI_rules_list.SelectedIndex = max(0, idx - 1)
            self._show_message(u'Deleted rule')

    # -------------------------------------------------------------------------
    # UI EVENT HANDLERS - RULE SETS
    # -------------------------------------------------------------------------
    def UIe_ruleset_selected(self, sender, e):
        if self._loading_rule:
            return
        selected_name = self.UI_rulesets_combo.SelectedItem
        if not selected_name:
            return
        for name, path in pl_logic.list_rule_sets(self._rules_folder):
            if name == selected_name:
                try:
                    loaded, _ = pl_logic.load_rule_set(path)
                    pl_logic.save_last_ruleset_path(path)
                    self._load_rule_set(loaded)
                    self._show_message(u'Loaded rule set: {0}'.format(name))
                except Exception as ex:
                    self._show_message(u'Could not load rule set: {0}'.format(ex), warning=True)
                break

    def UIe_ruleset_new(self, sender, e):
        count = len(pl_logic.list_rule_sets(self._rules_folder)) + 1
        new_set = {
            'version': 1,
            'name': u'RuleSet {0}'.format(count),
            'rules': [pl_logic.normalise_rule({'name': u'Rule 1'})[0]],
        }
        filename = pl_logic.safe_ruleset_filename(new_set['name']) + '.json'
        path = os.path.join(self._rules_folder, filename)
        pl_logic.save_rule_set(new_set, path)
        pl_logic.save_last_ruleset_path(path)
        self._load_rule_set(new_set)
        self._refresh_rulesets_combo()
        self._show_message(u'Created {0}'.format(new_set['name']))

    def UIe_ruleset_save(self, sender, e):
        name = self._current_rule_set.get('name', u'Default Rules')
        filename = pl_logic.safe_ruleset_filename(name) + '.json'
        path = os.path.join(self._rules_folder, filename)
        try:
            pl_logic.save_rule_set(self._current_rule_set, path)
            pl_logic.save_last_ruleset_path(path)
            self._refresh_rulesets_combo()
            self._show_message(u'Saved rule set: {0}'.format(name))
        except Exception as ex:
            self._show_message(u'Failed to save: {0}'.format(ex), warning=True)

    def UIe_ruleset_import(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Filter = u'Parameter Link Rule Sets (*.json)|*.json|All Files (*.*)|*.*'
        dlg.Title = u'Import Parameter Link Rules'
        if dlg.ShowDialog():
            try:
                # Append by default
                updated = pl_logic.import_rule_set(dlg.FileName, self._current_rule_set, mode='append')
                self._load_rule_set(updated)
                self._show_message(u'Imported rules from {0}'.format(os.path.basename(dlg.FileName)))
            except Exception as ex:
                self._show_message(u'Import failed: {0}'.format(ex), warning=True)

    def UIe_ruleset_export(self, sender, e):
        dlg = SaveFileDialog()
        dlg.Filter = u'Parameter Link Rule Sets (*.json)|*.json'
        dlg.Title = u'Export Parameter Link Rules'
        name = self._current_rule_set.get('name', u'Rules')
        dlg.FileName = pl_logic.safe_ruleset_filename(name) + '.json'
        if dlg.ShowDialog():
            try:
                pl_logic.export_rule_set(self._current_rule_set, dlg.FileName)
                self._show_message(u'Exported to {0}'.format(os.path.basename(dlg.FileName)))
            except Exception as ex:
                self._show_message(u'Export failed: {0}'.format(ex), warning=True)

    def UIe_ruleset_delete(self, sender, e):
        selected_name = self.UI_rulesets_combo.SelectedItem
        if not selected_name:
            return
        for name, path in pl_logic.list_rule_sets(self._rules_folder):
            if name == selected_name:
                try:
                    pl_logic.delete_rule_set(path)
                    self._show_message(u'Deleted rule set: {0}'.format(name))
                    self._init_rulesets()
                except Exception as ex:
                    self._show_message(u'Delete failed: {0}'.format(ex), warning=True)
                break

    # -------------------------------------------------------------------------
    # UI EVENT HANDLERS - RULE EDITOR
    # -------------------------------------------------------------------------
    def UIe_mode_changed(self, sender, e):
        if self._loading_rule:
            return
        current_rule = self._get_selected_rule()
        if not current_rule:
            return
        new_mode = 'types' if self.UI_mode_types.IsChecked else 'instances'
        if current_rule.get('rows_mode') != new_mode:
            current_rule['rows_mode'] = new_mode
            current_rule['category_ids'] = []
            current_rule['target'] = u''
            current_rule['parts'] = []
            self._refresh_scope_data()
            self._rebuild_parts_list()

    def UIe_cat_search(self, sender, e):
        self._filter_categories()

    def UIe_cat_ticked(self, sender, e):
        current_rule = self._get_selected_rule()
        if not current_rule:
            return
        checked = [item.id for item in self._cat_collection if item.IsChecked]
        current_rule['category_ids'] = checked
        self.UI_cat_count.Text = u'{0} checked'.format(len(checked))
        self._refresh_parameters()

    def UIe_target_changed(self, sender, e):
        if self._loading_rule:
            return
        current_rule = self._get_selected_rule()
        if not current_rule:
            return
        idx = self.UI_target_combo.SelectedIndex
        writable_specs = [s for s in self._available_specs if s.get('storage') in ('String', 'Integer')]
        if 0 <= idx < len(writable_specs):
            target_spec = writable_specs[idx]
            current_rule['target'] = dl_logic.column_id(target_spec)
        else:
            current_rule['target'] = u''

        self._update_type_warning()
        self._update_preview()

    def UIe_part_add_param(self, sender, e):
        current_rule = self._get_selected_rule()
        if not current_rule:
            return
        idx = self.UI_add_param_combo.SelectedIndex
        if 0 <= idx < len(self._available_specs):
            spec = self._available_specs[idx]
            cid = dl_logic.column_id(spec)
            current_rule.setdefault('parts', []).append({'kind': 'param', 'column_id': cid})
            self._rebuild_parts_list()
            self._update_preview()

    def UIe_part_add_text(self, sender, e):
        current_rule = self._get_selected_rule()
        if not current_rule:
            return
        current_rule.setdefault('parts', []).append({'kind': 'text', 'value': u''})
        self._rebuild_parts_list()
        self._update_preview()

    def UIe_part_up(self, sender, e):
        idx = self.UI_parts_list.SelectedIndex
        current_rule = self._get_selected_rule()
        if current_rule and 1 <= idx < len(current_rule.get('parts', [])):
            parts = current_rule['parts']
            parts[idx - 1], parts[idx] = parts[idx], parts[idx - 1]
            self._rebuild_parts_list()
            self.UI_parts_list.SelectedIndex = idx - 1
            self._update_preview()

    def UIe_part_down(self, sender, e):
        idx = self.UI_parts_list.SelectedIndex
        current_rule = self._get_selected_rule()
        if current_rule and 0 <= idx < len(current_rule.get('parts', [])) - 1:
            parts = current_rule['parts']
            parts[idx + 1], parts[idx] = parts[idx], parts[idx + 1]
            self._rebuild_parts_list()
            self.UI_parts_list.SelectedIndex = idx + 1
            self._update_preview()

    def UIe_part_remove(self, sender, e):
        idx = self.UI_parts_list.SelectedIndex
        current_rule = self._get_selected_rule()
        if current_rule and 0 <= idx < len(current_rule.get('parts', [])):
            del current_rule['parts'][idx]
            self._rebuild_parts_list()
            self.UI_parts_list.SelectedIndex = max(0, idx - 1)
            self._update_preview()

    def UIe_part_text_changed(self, sender, e):
        idx = self.UI_parts_list.SelectedIndex
        current_rule = self._get_selected_rule()
        if current_rule and 0 <= idx < len(current_rule.get('parts', [])):
            wrapper = self._parts_collection[idx]
            current_rule['parts'][idx]['value'] = wrapper.TextValue
            self._update_preview()

    def UIe_separator_changed(self, sender, e):
        if self._loading_rule:
            return
        current_rule = self._get_selected_rule()
        if current_rule:
            current_rule['separator'] = self.UI_separator_box.Text
            self._update_preview()

    def UIe_skip_empty_clicked(self, sender, e):
        if self._loading_rule:
            return
        current_rule = self._get_selected_rule()
        if current_rule:
            current_rule['skip_if_empty'] = bool(self.UI_skip_empty_check.IsChecked)
            self._update_preview()

    # -------------------------------------------------------------------------
    # UI EVENT HANDLERS - BOTTOM BAR
    # -------------------------------------------------------------------------
    def UIe_scope_changed(self, sender, e):
        if self.UI_scope_view.IsChecked:
            new_scope = 'view'
        elif self.UI_scope_selection.IsChecked:
            new_scope = 'selection'
        else:
            new_scope = 'model'

        if self._scope != new_scope:
            self._scope = new_scope
            self._refresh_scope_data()

    def UIe_btn_run(self, sender, e):
        ticked = [item.rule for item in self._rules if item.IsTicked]
        if not ticked:
            self._show_message(u'Please tick at least one rule to run.', warning=True)
            return

        for r in ticked:
            if not r.get('category_ids'):
                self._show_message(u'Rule "{0}" has no categories selected.'.format(r['name']), warning=True)
                return
            if not r.get('target'):
                self._show_message(u'Rule "{0}" has no target parameter selected.'.format(r['name']), warning=True)
                return

        # Save active ruleset
        try:
            name = self._current_rule_set.get('name', u'Default Rules')
            filename = pl_logic.safe_ruleset_filename(name) + '.json'
            path = os.path.join(self._rules_folder, filename)
            pl_logic.save_rule_set(self._current_rule_set, path)
            pl_logic.save_last_ruleset_path(path)
        except Exception:
            pass

        self.result_action = 'run'
        self.result_payload = {
            'scope': self._scope,
            'rules': ticked,
            'rule_set': self._current_rule_set,
        }
        self.Close()

    def UIe_btn_close(self, sender, e):
        self.result_action = 'close'
        self.Close()

    def UIe_header_btn_close(self, sender, e):
        self.result_action = 'close'
        self.Close()
