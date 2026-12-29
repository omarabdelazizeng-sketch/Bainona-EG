# -*- coding: utf-8 -*-
"""wr_window.py -- WPF Window for Workset Rules.

Audited and styled for Field Atlas Blue theme. Inherits from OABaseWindow.
Never performs Revit transactions inside this window.
All Revit writes occur in script.py after ShowDialog() returns.
"""

from __future__ import absolute_import

import copy
import os
import sys

from pyrevit import script
import wpf

from System.Collections.ObjectModel import ObservableCollection
from System.Windows import Visibility, MessageBox, MessageBoxButton, MessageBoxResult
from System.Windows.Controls import CheckBox
from Microsoft.Win32 import OpenFileDialog, SaveFileDialog

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona import workset_rules_logic as W

PATH_XAML = os.path.join(os.path.dirname(__file__), 'WorksetRulesUI.xaml')


class RuleRow(object):
    """View model for a single rule row in UI_rules_grid."""

    def __init__(self, rule_dict=None, available_worksets=None):
        rule = rule_dict or W.default_rule()
        self.IsEnabled = bool(rule.get('enabled', True))
        self.RuleNumber = 1
        self.Name = W.to_unicode(rule.get('name', u'New Rule'))

        self.CategoryIds = list(rule.get('category_ids') or [])
        self.CategoryDisplay = u''

        self.FamilyPattern = W.to_unicode(rule.get('family_pattern', u''))
        self.TypePattern = W.to_unicode(rule.get('type_pattern', u''))

        self.LevelNames = list(rule.get('level_names') or [])
        self.LevelDisplay = u''

        param_dict = rule.get('parameter') or {}
        self.Parameter = {
            'key': W.to_unicode(param_dict.get('key', u'')),
            'name': W.to_unicode(param_dict.get('name', u'')),
            'op': W.to_unicode(param_dict.get('op', u'equals')),
            'value': W.to_unicode(param_dict.get('value', u'')),
        }
        self.ParamDisplay = u''

        self.TargetWorkset = W.to_unicode(rule.get('target_workset_name', u''))
        self.AvailableWorksets = available_worksets or ObservableCollection[str]()

        self.update_displays()

    def update_displays(self, category_name_map=None):
        # Category display
        if not self.CategoryIds:
            self.CategoryDisplay = u'All (Any)'
        elif category_name_map:
            names = [category_name_map.get(cid, str(cid)) for cid in self.CategoryIds]
            if len(names) <= 2:
                self.CategoryDisplay = u', '.join(names)
            else:
                self.CategoryDisplay = u'{0}, {1} (+{2})'.format(names[0], names[1], len(names) - 2)
        else:
            self.CategoryDisplay = u'{0} categories selected'.format(len(self.CategoryIds))

        # Level display
        if not self.LevelNames:
            self.LevelDisplay = u'All (Any)'
        elif len(self.LevelNames) <= 2:
            self.LevelDisplay = u', '.join(self.LevelNames)
        else:
            self.LevelDisplay = u'{0}, {1} (+{2})'.format(self.LevelNames[0], self.LevelNames[1], len(self.LevelNames) - 2)

        # Parameter display
        p_key = self.Parameter.get('key')
        p_name = self.Parameter.get('name') or p_key
        if not p_key:
            self.ParamDisplay = u'(None)'
        else:
            op = self.Parameter.get('op', 'equals')
            val = self.Parameter.get('value', u'')
            if op in ('empty', 'not empty'):
                self.ParamDisplay = u'{0} is {1}'.format(p_name, op)
            else:
                self.ParamDisplay = u'{0} {1} "{2}"'.format(p_name, op, val)

    def to_dict(self):
        return {
            'enabled': self.IsEnabled,
            'name': self.Name,
            'category_ids': list(self.CategoryIds),
            'family_pattern': self.FamilyPattern,
            'type_pattern': self.TypePattern,
            'level_names': list(self.LevelNames),
            'parameter': copy.deepcopy(self.Parameter),
            'target_workset_name': self.TargetWorkset,
        }


class PreviewRow(object):
    """View model for a planned workset reassignment row in UI_preview_grid."""

    def __init__(self, plan_item):
        self.ElementId = plan_item.get('element_id')
        self.UniqueId = plan_item.get('unique_id', u'')
        self.CategoryName = plan_item.get('category_name', u'')
        fam = plan_item.get('family', u'')
        typ = plan_item.get('type', u'')
        self.FamilyAndType = u'{0} : {1}'.format(fam, typ) if fam and typ else (fam or typ or u'')
        self.Level = plan_item.get('level', u'')
        self.FromWorkset = plan_item.get('from', u'')
        self.ToWorkset = plan_item.get('to', u'')
        self.RuleDisplay = u'#{0}'.format(plan_item.get('rule_number', 1))


class CheckItem(object):
    """View model for checkboxes in category/level selector overlays."""

    def __init__(self, item_id, name, is_checked=False):
        self.Id = item_id
        self.Name = W.to_unicode(name)
        self.IsChecked = bool(is_checked)


class OA_WorksetRulesWindow(OABaseWindow):
    """Main window for Workset Rules."""

    def __init__(self, facts_loader, all_categories, all_levels, user_worksets, parameter_descriptors=None):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_WorksetRulesWindow, self).__init__()

        self._facts_loader = facts_loader
        self._all_categories = sorted(all_categories or [], key=lambda c: c[1].lower())  # [(cat_id, cat_name), ...]
        self._cat_name_map = dict(self._all_categories)
        self._all_levels = sorted(all_levels or [], key=lambda l: l.lower())  # [name, ...]
        self._user_worksets = sorted(user_worksets or [], key=lambda w: w.lower())
        self._param_descriptors = parameter_descriptors or []  # [{'key': ..., 'name': ...}, ...]

        self._workset_collection = ObservableCollection[str]()
        for ws in self._user_worksets:
            self._workset_collection.Add(ws)

        # Output payload for script.py
        self.result_action = None
        self.result_plan = []
        self.result_create_missing = False
        self.result_scope = 'whole_model'
        self.result_rules = []

        # Internal collections
        self._rules = ObservableCollection[RuleRow]()
        self.UI_rules_grid.ItemsSource = self._rules
        enable_range_tick(self.UI_rules_grid, lambda item: item.IsEnabled,
                          self._set_rule_ticks, tick_column=0)

        self._preview_items = ObservableCollection[PreviewRow]()
        self.UI_preview_grid.ItemsSource = self._preview_items

        self._current_plan = []
        self._editing_rule_row = None
        self._active_overlay_mode = None

        # Scope options
        self.UI_combo_scope.ItemsSource = ['Whole Model', 'Active View', 'Selection']
        self.UI_combo_scope.SelectedIndex = 0

        # Operators in Parameter Picker
        self.UI_combo_param_op.ItemsSource = ['equals', 'contains', 'empty', 'not empty']
        self.UI_combo_param_op.SelectedIndex = 0

        # Setup parameter dropdown
        param_labels = []
        for p in self._param_descriptors:
            param_labels.append(u'{0} [{1}]'.format(p.get('name', ''), p.get('key', '')))
        self.UI_combo_params.ItemsSource = param_labels

        # Load saved rule sets into dropdown
        self._refresh_rulesets_dropdown()

        # Add initial rule if none exists
        if len(self._rules) == 0:
            initial = RuleRow(W.default_rule(u'Rule 1'), self._workset_collection)
            if self._user_worksets:
                initial.TargetWorkset = self._user_worksets[0]
            initial.update_displays(self._cat_name_map)
            self._rules.Add(initial)
            self._renumber_rules()

    # =========================================================================
    # SCOPE & INVALIDATION
    # =========================================================================

    def _get_selected_scope(self):
        idx = self.UI_combo_scope.SelectedIndex
        if idx == 1:
            return 'active_view'
        if idx == 2:
            return 'selection'
        return 'whole_model'

    def _invalidate_preview(self):
        """Invalidate current preview whenever rules or scope change."""
        self._current_plan = []
        self._preview_items.Clear()
        self.UI_btn_apply.IsEnabled = False
        self.UI_summary_text.Text = u"Rules or scope modified. Click 'Preview' to evaluate the reassignment plan."
        self.UI_status_label.Text = u"Preview needed."

    def UIe_scope_changed(self, sender, e):
        self._invalidate_preview()

    # =========================================================================
    # RULE SETS MANAGEMENT
    # =========================================================================

    def _refresh_rulesets_dropdown(self, select_name=None):
        try:
            names = W.list_rule_sets()
            self.UI_combo_rulesets.ItemsSource = names
            if select_name and select_name in names:
                self.UI_combo_rulesets.SelectedItem = select_name
            elif names and self.UI_combo_rulesets.SelectedIndex == -1:
                self.UI_combo_rulesets.SelectedIndex = 0
        except Exception:
            pass

    def UIe_ruleset_selected(self, sender, e):
        name = self.UI_combo_rulesets.Text
        if not name:
            name = self.UI_combo_rulesets.SelectedItem
        if not name:
            return
        try:
            data = W.load_rule_set(name)
            rules_data = data.get('rules', [])
            self._rules.Clear()
            for r in rules_data:
                row = RuleRow(r, self._workset_collection)
                row.update_displays(self._cat_name_map)
                self._rules.Add(row)
            self._renumber_rules()
            self._invalidate_preview()
            self.UI_status_label.Text = u'Loaded rule set "{0}".'.format(name)
        except Exception as ex:
            self._alert(u'Could not load rule set: {0}'.format(ex))

    def UIe_btn_save_ruleset(self, sender, e):
        name = W.to_unicode(self.UI_combo_rulesets.Text).strip()
        if not name:
            self._alert(u'Please enter or select a rule set name to save.')
            return
        try:
            rules_data = [r.to_dict() for r in self._rules]
            W.save_rule_set(name, rules_data)
            self._refresh_rulesets_dropdown(select_name=name)
            self.UI_status_label.Text = u'Rule set "{0}" saved.'.format(name)
        except Exception as ex:
            self._alert(u'Failed to save rule set: {0}'.format(ex))

    def UIe_btn_delete_ruleset(self, sender, e):
        name = W.to_unicode(self.UI_combo_rulesets.Text).strip()
        if not name:
            return
        if not self._confirm(u'Delete rule set "{0}"?'.format(name)):
            return
        try:
            W.delete_rule_set(name)
            self._refresh_rulesets_dropdown()
            self.UI_status_label.Text = u'Deleted rule set "{0}".'.format(name)
        except Exception as ex:
            self._alert(u'Failed to delete rule set: {0}'.format(ex))

    def UIe_btn_import_ruleset(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title = u'Import Workset Rules'
        dlg.Filter = u'JSON Files (*.json)|*.json|All Files (*.*)|*.*'
        if dlg.ShowDialog():
            try:
                data = W.import_rule_set(dlg.FileName)
                rules_data = data.get('rules', [])
                self._rules.Clear()
                for r in rules_data:
                    row = RuleRow(r, self._workset_collection)
                    row.update_displays(self._cat_name_map)
                    self._rules.Add(row)
                self._renumber_rules()
                self._invalidate_preview()
                name = data.get('name', os.path.splitext(os.path.basename(dlg.FileName))[0])
                self.UI_combo_rulesets.Text = name
                self.UI_status_label.Text = u'Imported rules from "{0}".'.format(os.path.basename(dlg.FileName))
            except Exception as ex:
                self._alert(u'Could not import rule set: {0}'.format(ex))

    def UIe_btn_export_ruleset(self, sender, e):
        dlg = SaveFileDialog()
        dlg.Title = u'Export Workset Rules'
        dlg.Filter = u'JSON Files (*.json)|*.json'
        suggested = W.sanitize_filename(self.UI_combo_rulesets.Text) or u'workset_rules'
        dlg.FileName = suggested + u'.json'
        if dlg.ShowDialog():
            try:
                rules_data = [r.to_dict() for r in self._rules]
                W.export_rule_set(dlg.FileName, rules_data, name=suggested)
                self.UI_status_label.Text = u'Exported rules to "{0}".'.format(os.path.basename(dlg.FileName))
            except Exception as ex:
                self._alert(u'Could not export rule set: {0}'.format(ex))

    # =========================================================================
    # RULE GRID ROW ACTIONS
    # =========================================================================

    def _set_rule_ticks(self, items, value):
        for item in items:
            item.IsEnabled = value
        self.UI_rules_grid.Items.Refresh()
        self._invalidate_preview()

    def _renumber_rules(self):
        for idx, row in enumerate(self._rules):
            row.RuleNumber = idx + 1
        # Refresh DataGrid binding view
        self.UI_rules_grid.Items.Refresh()

    def UIe_btn_add_rule(self, sender, e):
        new_row = RuleRow(None, self._workset_collection)
        if self._user_worksets:
            new_row.TargetWorkset = self._user_worksets[0]
        new_row.update_displays(self._cat_name_map)
        self._rules.Add(new_row)
        self._renumber_rules()
        self.UI_rules_grid.SelectedItem = new_row
        self._invalidate_preview()

    def UIe_btn_dup_rule(self, sender, e):
        selected = self.UI_rules_grid.SelectedItem
        if not selected:
            return
        idx = self._rules.IndexOf(selected)
        copy_dict = selected.to_dict()
        copy_dict['name'] = selected.Name + u' (Copy)'
        new_row = RuleRow(copy_dict, self._workset_collection)
        new_row.update_displays(self._cat_name_map)
        self._rules.Insert(idx + 1, new_row)
        self._renumber_rules()
        self.UI_rules_grid.SelectedItem = new_row
        self._invalidate_preview()

    def UIe_btn_del_rule(self, sender, e):
        selected = self.UI_rules_grid.SelectedItem
        if not selected:
            return
        if len(self._rules) <= 1:
            self._alert(u'At least one rule must remain.')
            return
        self._rules.Remove(selected)
        self._renumber_rules()
        self._invalidate_preview()

    def UIe_btn_move_up(self, sender, e):
        selected = self.UI_rules_grid.SelectedItem
        if not selected:
            return
        idx = self._rules.IndexOf(selected)
        if idx > 0:
            self._rules.Move(idx, idx - 1)
            self._renumber_rules()
            self.UI_rules_grid.SelectedItem = selected
            self._invalidate_preview()

    def UIe_btn_move_down(self, sender, e):
        selected = self.UI_rules_grid.SelectedItem
        if not selected:
            return
        idx = self._rules.IndexOf(selected)
        if idx < len(self._rules) - 1:
            self._rules.Move(idx, idx + 1)
            self._renumber_rules()
            self.UI_rules_grid.SelectedItem = selected
            self._invalidate_preview()

    # =========================================================================
    # IN-WINDOW OVERLAYS (PICKERS)
    # =========================================================================

    def _open_overlay(self, title, mode):
        self._active_overlay_mode = mode
        self.UI_overlay_title.Text = title
        self.UI_panel_category_picker.Visibility = Visibility.Visible if mode == 'category' else Visibility.Collapsed
        self.UI_panel_level_picker.Visibility = Visibility.Visible if mode == 'level' else Visibility.Collapsed
        self.UI_panel_param_picker.Visibility = Visibility.Visible if mode == 'param' else Visibility.Collapsed
        self.UI_overlay_container.Visibility = Visibility.Visible

    def _close_overlay(self):
        self.UI_overlay_container.Visibility = Visibility.Collapsed
        self._active_overlay_mode = None
        self._editing_rule_row = None

    def UIe_overlay_backdrop_click(self, sender, e):
        self._close_overlay()

    def UIe_btn_overlay_cancel(self, sender, e):
        self._close_overlay()

    # Category Picker
    def UIe_btn_row_categories(self, sender, e):
        row = sender.DataContext
        if not row:
            return
        self._editing_rule_row = row
        current_ids = set(row.CategoryIds)
        self._cat_check_items = [CheckItem(cid, name, cid in current_ids) for cid, name in self._all_categories]
        self._apply_cat_filter(u'')
        self.UI_txt_cat_search.Text = u''
        self._open_overlay(u'Select Categories (Empty = Any)', 'category')

    def _apply_cat_filter(self, query):
        q = query.strip().lower()
        filtered = [item for item in self._cat_check_items if not q or q in item.Name.lower()]
        self.UI_list_categories.ItemsSource = filtered

    def UIe_cat_search_changed(self, sender, e):
        self._apply_cat_filter(self.UI_txt_cat_search.Text)

    def UIe_btn_cat_select_all(self, sender, e):
        for item in self.UI_list_categories.ItemsSource or []:
            item.IsChecked = True
        self.UI_list_categories.Items.Refresh()

    def UIe_btn_cat_select_none(self, sender, e):
        for item in self.UI_list_categories.ItemsSource or []:
            item.IsChecked = False
        self.UI_list_categories.Items.Refresh()

    # Level Picker
    def UIe_btn_row_levels(self, sender, e):
        row = sender.DataContext
        if not row:
            return
        self._editing_rule_row = row
        current_levels = set(row.LevelNames)
        self._lvl_check_items = [CheckItem(lvl, lvl, lvl in current_levels) for lvl in self._all_levels]
        self._apply_lvl_filter(u'')
        self.UI_txt_lvl_search.Text = u''
        self._open_overlay(u'Select Levels (Empty = Any)', 'level')

    def _apply_lvl_filter(self, query):
        q = query.strip().lower()
        filtered = [item for item in self._lvl_check_items if not q or q in item.Name.lower()]
        self.UI_list_levels.ItemsSource = filtered

    def UIe_lvl_search_changed(self, sender, e):
        self._apply_lvl_filter(self.UI_txt_lvl_search.Text)

    def UIe_btn_lvl_select_all(self, sender, e):
        for item in self.UI_list_levels.ItemsSource or []:
            item.IsChecked = True
        self.UI_list_levels.Items.Refresh()

    def UIe_btn_lvl_select_none(self, sender, e):
        for item in self.UI_list_levels.ItemsSource or []:
            item.IsChecked = False
        self.UI_list_levels.Items.Refresh()

    # Parameter Picker
    def UIe_btn_row_param(self, sender, e):
        row = sender.DataContext
        if not row:
            return
        self._editing_rule_row = row
        p = row.Parameter or {}
        p_key = p.get('key', u'')
        p_name = p.get('name', u'')
        op = p.get('op', 'equals')
        val = p.get('value', u'')

        # Find matching item in dropdown or use raw text
        target_text = u'{0} [{1}]'.format(p_name, p_key) if p_key and p_name else (p_key or p_name)
        self.UI_combo_params.Text = target_text
        self.UI_combo_param_op.SelectedItem = op if op in ('equals', 'contains', 'empty', 'not empty') else 'equals'
        self.UI_txt_param_val.Text = val
        self._open_overlay(u'Parameter Filter', 'param')

    def UIe_btn_clear_param_filter(self, sender, e):
        self.UI_combo_params.Text = u''
        self.UI_txt_param_val.Text = u''
        self.UI_combo_param_op.SelectedIndex = 0

    # OK Button in Overlay
    def UIe_btn_overlay_ok(self, sender, e):
        if not self._editing_rule_row:
            self._close_overlay()
            return

        mode = self._active_overlay_mode
        if mode == 'category':
            selected_cids = [item.Id for item in self._cat_check_items if item.IsChecked]
            self._editing_rule_row.CategoryIds = selected_cids
            self._editing_rule_row.update_displays(self._cat_name_map)
        elif mode == 'level':
            selected_levels = [item.Name for item in self._lvl_check_items if item.IsChecked]
            self._editing_rule_row.LevelNames = selected_levels
            self._editing_rule_row.update_displays(self._cat_name_map)
        elif mode == 'param':
            text = W.to_unicode(self.UI_combo_params.Text).strip()
            # Extract key if formatted like "Name [key]"
            key, name = text, text
            if u'[' in text and text.endswith(u']'):
                name = text[:text.rfind(u'[')].strip()
                key = text[text.rfind(u'[') + 1:-1].strip()

            op = W.to_unicode(self.UI_combo_param_op.SelectedItem or 'equals')
            val = W.to_unicode(self.UI_txt_param_val.Text).strip()

            if not key:
                self._editing_rule_row.Parameter = {'key': u'', 'name': u'', 'op': 'equals', 'value': u''}
            else:
                self._editing_rule_row.Parameter = {'key': key, 'name': name, 'op': op, 'value': val}
            self._editing_rule_row.update_displays(self._cat_name_map)

        self._renumber_rules()
        self._invalidate_preview()
        self._close_overlay()

    # =========================================================================
    # PREVIEW & APPLY
    # =========================================================================

    def UIe_btn_preview(self, sender, e):
        """Evaluate rules against model element facts and populate preview grid."""
        scope = self._get_selected_scope()
        self.UI_status_label.Text = u'Collecting element facts in scope ({0})...'.format(scope)

        try:
            facts = self._facts_loader(scope)
        except Exception as ex:
            self._alert(u'Error collecting element facts: {0}'.format(ex))
            self.UI_status_label.Text = u'Fact collection failed.'
            return

        rules_data = [r.to_dict() for r in self._rules]
        plan, summary = W.evaluate_rules(facts, rules_data)
        self._current_plan = plan

        self._preview_items.Clear()
        for item in plan:
            self._preview_items.Add(PreviewRow(item))

        # Format summary line
        target_counts = summary.get('per_target', {})
        total_to_move = summary.get('total', 0)
        total_eval = len(facts)

        if total_to_move > 0:
            parts = [u'{0}: {1}'.format(t, c) for t, c in sorted(target_counts.items())]
            breakdown = u' | '.join(parts)
            self.UI_summary_text.Text = (
                u'Plan: {0} elements to reassign across {1} target workset(s) '
                u'({2} elements evaluated in scope).\nBreakdown: {3}'
            ).format(total_to_move, len(target_counts), total_eval, breakdown)
            self.UI_btn_apply.IsEnabled = True
            self.UI_status_label.Text = u'Preview complete: {0} reassignments ready.'.format(total_to_move)
        else:
            self.UI_summary_text.Text = (
                u'No workset changes needed ({0} elements evaluated in scope). '
                u'All matching elements are already on their target worksets, or no elements match the active rules.'
            ).format(total_eval)
            self.UI_btn_apply.IsEnabled = False
            self.UI_status_label.Text = u'Preview complete: 0 reassignments.'

    def UIe_btn_apply(self, sender, e):
        """Confirm and package plan for script.py."""
        if not self._current_plan:
            self._alert(u'No workset reassignments to apply. Please run Preview first.')
            return

        self.result_action = 'apply'
        self.result_plan = list(self._current_plan)
        self.result_create_missing = bool(self.UI_chk_create_missing.IsChecked)
        self.result_scope = self._get_selected_scope()
        self.result_rules = [r.to_dict() for r in self._rules]

        self.Close()

    def UIe_btn_close(self, sender, e):
        self.result_action = None
        self.Close()
