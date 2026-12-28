# -*- coding: utf-8 -*-
"""WPF Window for Bainona Renumber.

CRITICAL WPF RULE: Modal window, NO Revit writes or picks inside ShowDialog.
The window records the user's intent in self.result_action and self.result_payload,
then closes. script.py performs the Revit actions and reopens the window.
"""
import json
import os
import sys

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Data')

import wpf
from System.Data import DataTable
from System.Windows import Visibility
from System.Windows.Controls import CheckBox

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.ids import id_int, make_id


def _element_level(doc, elem):
    """The element's level: Element.LevelId, else the family / schedule level parameter.
    (Was a get_Parameter call with the ElementId -1007400 where a BuiltInParameter is
    needed, and -1007400 is SHEET_NAME: the preview crashed and {Level} never resolved.)"""
    from Autodesk.Revit import DB
    lid = getattr(elem, 'LevelId', None)
    if lid is not None and id_int(lid) not in (None, -1):
        return doc.GetElement(lid)
    for name in ('FAMILY_LEVEL_PARAM', 'SCHEDULE_LEVEL_PARAM', 'INSTANCE_REFERENCE_LEVEL_PARAM'):
        bip = getattr(DB.BuiltInParameter, name, None)
        param = elem.get_Parameter(bip) if bip is not None else None
        if param is not None and param.HasValue:
            level = doc.GetElement(param.AsElementId())
            if level is not None:
                return level
    return None
from bainona.renumber_logic import (
    validate_format_options,
    format_number,
    generate_sample,
    render,
    order_automatic,
    keep_pick_order,
    check_conflicts,
    compute_row_status,
)
from bainona.data_link_collect import (
    scope_element_ids,
    collect_categories,
    discover_parameters,
    read_rows,
)

PATH_XAML = os.path.join(os.path.dirname(__file__), 'RenumberUI.xaml')


def _settings_file():
    appdata = os.environ.get('APPDATA') or os.path.expanduser('~')
    folder = os.path.join(appdata, 'Bainona')
    if not os.path.isdir(folder):
        try:
            os.makedirs(folder)
        except Exception:
            pass
    return os.path.join(folder, 'renumber.json')


def load_settings():
    path = _settings_file()
    if os.path.isfile(path):
        try:
            with open(path, 'r') as fh:
                return json.load(fh)
        except Exception:
            pass
    return {}


def save_settings(data):
    path = _settings_file()
    try:
        with open(path, 'w') as fh:
            json.dump(data, fh, indent=2)
    except Exception:
        pass


class CategoryViewModel(object):
    """View model for category tree item."""
    def __init__(self, cat_id, name, count, is_checked=False):
        self.id = cat_id
        self.name = name
        self.count = count
        self.is_checked = is_checked


class OA_RenumberWindow(OABaseWindow):
    """Modal dialog for numbering elements."""

    def __init__(self, doc, uidoc, session_state=None):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_RenumberWindow, self).__init__()

        self.doc = doc
        self.uidoc = uidoc

        # Result communication for script.py
        self.result_action = None
        self.result_payload = {}

        # Merge saved settings with active session state
        saved = load_settings()
        self.state = dict(saved)
        if session_state:
            self.state.update(session_state)

        self._loading = True
        self._categories = []
        self._param_specs = []
        self._scoped_element_ids = []
        self._cached_rows = []
        self._table = None
        self._existing_rows = []

        try:
            self._init_controls_from_state()
            self._refresh_scope()
        finally:
            self._loading = False

        self._refresh_preview()

    # =========================================================================
    # STATE SERIALIZATION
    # =========================================================================

    def get_session_state(self):
        """Serialize current choices for reopening or saving."""
        state = dict(self.state)
        state['scope'] = self._get_active_scope()
        state['ticked_category_ids'] = self._get_ticked_category_ids()

        sel_spec = self._get_selected_param_spec()
        if sel_spec:
            state['target_param_key'] = sel_spec.get('key')
            state['target_param_owner'] = sel_spec.get('owner')

        state['prefix'] = self.UI_prefix.Text
        state['start'] = self.UI_start.Text
        state['step'] = self.UI_step.Text
        state['pad'] = self.UI_pad.Text
        state['suffix'] = self.UI_suffix.Text
        state['separator'] = self.UI_separator.Text
        state['token_pattern'] = self.UI_token_pattern.Text

        group_item = self.UI_group_restart.SelectedItem
        state['group_by'] = str(group_item) if group_item else 'None'

        state['ordering_mode'] = self._get_active_order_mode()
        state['sort_1'] = str(self.UI_sort_col1.SelectedItem or '')
        state['sort_2'] = str(self.UI_sort_col2.SelectedItem or '')
        state['sort_3'] = str(self.UI_sort_col3.SelectedItem or '')
        return state

    def _persist_settings(self):
        state = self.get_session_state()
        save_settings(state)

    def _init_controls_from_state(self):
        # Scope
        scope = self.state.get('scope', 'model')
        if scope == 'view':
            self.UI_scope_view.IsChecked = True
        elif scope == 'selection':
            self.UI_scope_selection.IsChecked = True
        else:
            self.UI_scope_model.IsChecked = True

        # Number format fields
        self.UI_prefix.Text = str(self.state.get('prefix', 'D'))
        self.UI_start.Text = str(self.state.get('start', '1'))
        self.UI_step.Text = str(self.state.get('step', '1'))
        self.UI_pad.Text = str(self.state.get('pad', '3'))
        self.UI_suffix.Text = str(self.state.get('suffix', ''))
        self.UI_separator.Text = str(self.state.get('separator', '-'))
        self.UI_token_pattern.Text = str(self.state.get('token_pattern', '{Level}'))

        # Ordering mode
        order_mode = self.state.get('ordering_mode', 'auto')
        if order_mode == 'pick':
            self.UI_order_pick.IsChecked = True
        elif order_mode == 'line':
            self.UI_order_line.IsChecked = True
        elif order_mode == 'path':
            self.UI_order_path.IsChecked = True
        else:
            self.UI_order_auto.IsChecked = True

        self._update_order_mode_controls(order_mode)

    def _get_active_scope(self):
        if self.UI_scope_view.IsChecked:
            return 'view'
        if self.UI_scope_selection.IsChecked:
            return 'selection'
        return 'model'

    def _get_active_order_mode(self):
        if self.UI_order_pick.IsChecked:
            return 'pick'
        if self.UI_order_line.IsChecked:
            return 'line'
        if self.UI_order_path.IsChecked:
            return 'path'
        return 'auto'

    def _update_order_mode_controls(self, mode):
        # Show/hide automatic sort dropdowns
        if hasattr(self, 'UI_sort_panel'):
            self.UI_sort_panel.Visibility = Visibility.Visible if mode == 'auto' else Visibility.Collapsed

    # =========================================================================
    # SCOPE, CATEGORIES & PARAMETERS
    # =========================================================================

    def _refresh_scope(self):
        scope = self._get_active_scope()
        try:
            self._scoped_element_ids = scope_element_ids(self.doc, self.uidoc, scope)
        except Exception:
            self._scoped_element_ids = []

        raw_categories = collect_categories(self.doc, self._scoped_element_ids, 'instances')

        ticked_ids = set(self.state.get('ticked_category_ids', []))

        # Build view models
        self._categories = []
        for c in raw_categories:
            cid = str(c['id'])
            vm = CategoryViewModel(cid, c['name'], c['count'], is_checked=(cid in ticked_ids))
            self._categories.append(vm)

        self._filter_categories_list()
        self._refresh_parameters()

    def _filter_categories_list(self):
        query = (self.UI_cat_search.Text or '').strip().lower()
        filtered = [c for c in self._categories if not query or query in c.name.lower()]
        self.UI_categories_list.ItemsSource = filtered

        selected_count = sum(1 for c in self._categories if c.is_checked)
        self.UI_cat_count.Text = '{0} selected'.format(selected_count)

    def _get_ticked_category_ids(self):
        return [c.id for c in self._categories if c.is_checked]

    def _refresh_parameters(self):
        ticked_cat_ids = set(self._get_ticked_category_ids())
        if not ticked_cat_ids or not self._scoped_element_ids:
            self._param_specs = []
            self.UI_target_param.Items.Clear()
            self._update_group_restart_options()
            return

        # Filter scoped element ids to only ticked categories
        cat_element_ids = []
        for eid in self._scoped_element_ids:
            elem = self.doc.GetElement(eid)
            if elem and elem.Category and str(id_int(elem.Category.Id)) in ticked_cat_ids:
                cat_element_ids.append(eid)

        all_specs = discover_parameters(self.doc, cat_element_ids, 'instances')

        # Keep writable String and Integer parameters only
        writable_specs = []
        for sp in all_specs:
            if sp.get('storage') in ('String', 'Integer'):
                # Check writable if possible
                writable_specs.append(sp)

        self._param_specs = writable_specs

        # Populate UI_target_param
        self.UI_target_param.Items.Clear()
        target_saved_key = self.state.get('target_param_key')
        target_saved_owner = self.state.get('target_param_owner')
        selected_index = 0

        for idx, sp in enumerate(self._param_specs):
            owner_label = 'Instance' if sp['owner'] == 'instance' else 'Type'
            display_text = '{0} ({1})'.format(sp['name'], owner_label)
            self.UI_target_param.Items.Add(display_text)

            if target_saved_key and sp['key'] == target_saved_key and sp['owner'] == target_saved_owner:
                selected_index = idx
            elif not target_saved_key and sp['name'] in ('Mark', 'Comments') and sp['owner'] == 'instance':
                selected_index = idx

        if self.UI_target_param.Items.Count > 0:
            self.UI_target_param.SelectedIndex = selected_index

        self._update_type_warning()
        self._update_group_restart_options()
        self._update_sort_options()

    def _get_selected_param_spec(self):
        idx = self.UI_target_param.SelectedIndex
        if 0 <= idx < len(self._param_specs):
            return self._param_specs[idx]
        return None

    def _update_type_warning(self):
        spec = self._get_selected_param_spec()
        if spec and spec.get('owner') == 'type':
            self.UI_type_warning.Visibility = Visibility.Visible
        else:
            self.UI_type_warning.Visibility = Visibility.Collapsed

    def _update_group_restart_options(self):
        curr = str(self.UI_group_restart.SelectedItem or self.state.get('group_by', 'None'))
        self.UI_group_restart.Items.Clear()
        self.UI_group_restart.Items.Add('None')
        self.UI_group_restart.Items.Add('Level')
        self.UI_group_restart.Items.Add('Category')
        self.UI_group_restart.Items.Add('Family')
        self.UI_group_restart.Items.Add('Type')

        # Add discovered parameter names
        names = sorted(set(sp['name'] for sp in self._param_specs))
        for n in names:
            if n not in ('Level', 'Category', 'Family', 'Type'):
                self.UI_group_restart.Items.Add(n)

        # Reselect
        matched = False
        for idx in range(self.UI_group_restart.Items.Count):
            if str(self.UI_group_restart.Items[idx]) == curr:
                self.UI_group_restart.SelectedIndex = idx
                matched = True
                break
        if not matched:
            self.UI_group_restart.SelectedIndex = 0

    def _update_sort_options(self):
        cols = ['Category', 'Family', 'Type', 'Level', 'Element ID']
        for sp in self._param_specs:
            if sp['name'] not in cols:
                cols.append(sp['name'])

        for cb, saved_k in [(self.UI_sort_col1, self.state.get('sort_1', 'Category')),
                            (self.UI_sort_col2, self.state.get('sort_2', 'Level')),
                            (self.UI_sort_col3, self.state.get('sort_3', 'Element ID'))]:
            curr = str(cb.SelectedItem or saved_k)
            cb.Items.Clear()
            cb.Items.Add('None')
            sel_idx = 0
            for idx, c in enumerate(cols):
                cb.Items.Add(c)
                if c == curr:
                    sel_idx = idx + 1
            cb.SelectedIndex = sel_idx

    # =========================================================================
    # PREVIEW & DATA BINDING
    # =========================================================================

    def _get_format_options(self):
        spec = self._get_selected_param_spec()
        target_type = spec.get('storage', 'String') if spec else 'String'
        group_item = self.UI_group_restart.SelectedItem
        group_by = str(group_item) if group_item else 'None'

        opts = {
            'prefix': self.UI_prefix.Text or u'',
            'start': self.UI_start.Text or '1',
            'step': self.UI_step.Text or '1',
            'pad': self.UI_pad.Text or '0',
            'suffix': self.UI_suffix.Text or u'',
            'separator': self.UI_separator.Text or u'',
            'token_pattern': self.UI_token_pattern.Text or u'',
            'group_by': group_by,
            'target_type': target_type,
        }
        return opts

    def _update_live_sample(self):
        try:
            opts = self._get_format_options()
            sample = generate_sample(opts)
            self.UI_sample_text.Text = sample
        except Exception:
            self.UI_sample_text.Text = u'Invalid format'

    def _refresh_preview(self):
        self._update_live_sample()

        ticked_cat_ids = set(self._get_ticked_category_ids())
        spec = self._get_selected_param_spec()

        if not ticked_cat_ids or not spec:
            self.UI_preview_grid.ItemsSource = None
            self.UI_empty_msg.Visibility = Visibility.Visible
            self.UI_btn_apply.IsEnabled = False
            self.UI_status.Text = 'Tick categories and select a target parameter'
            return

        # Collect rows
        matching_eids = []
        for eid in self._scoped_element_ids:
            elem = self.doc.GetElement(eid)
            if elem and elem.Category and str(id_int(elem.Category.Id)) in ticked_cat_ids:
                matching_eids.append(eid)

        if not matching_eids:
            self.UI_preview_grid.ItemsSource = None
            self.UI_empty_msg.Visibility = Visibility.Visible
            self.UI_btn_apply.IsEnabled = False
            self.UI_status.Text = 'No elements found in selected scope/categories'
            return

        self.UI_empty_msg.Visibility = Visibility.Collapsed

        # Read rows with target spec and Level parameter for token resolution
        read_specs = [spec]
        rows = read_rows(self.doc, matching_eids, read_specs, 'instances')

        # Populate cell current values and Level token
        param_cell_key = u'{0}|{1}'.format(spec['key'], spec['owner'])
        for r in rows:
            cells = r.get('cells', {})
            target_cell = cells.get(param_cell_key, {})
            r['current_value'] = target_cell.get('display', u'')
            r['is_readonly'] = not target_cell.get('editable', True)

            # Ensure Level is available in token_values
            elem = self.doc.GetElement(r['unique_id'])
            if elem:
                lvl_elem = _element_level(self.doc, elem)
                if lvl_elem is not None:
                    r.setdefault('token_values', {})['Level'] = lvl_elem.Name

        # Order rows
        mode = self._get_active_order_mode()
        ordered_rows = self._order_rows(rows, mode)

        # Render new values
        try:
            opts = self._get_format_options()
            rendered = render(ordered_rows, opts)
            new_val_map = dict(rendered)
        except Exception as ex:
            new_val_map = {}
            self.UI_status.Text = 'Format error: ' + str(ex)

        # Check conflicts
        renumber_items = []
        for r in ordered_rows:
            new_v = new_val_map.get(r['unique_id'], u'')
            r['new_value'] = new_v
            renumber_items.append({
                'unique_id': r['unique_id'],
                'category_id': r.get('category_id', u''),
                'new_value': new_v,
            })

        conflicts = check_conflicts(renumber_items, self._existing_rows)

        # Build DataTable for WPF DataGrid
        dt = DataTable()
        dt.Columns.Add('is_ticked', clr.GetClrType(bool))
        dt.Columns.Add('element_id', clr.GetClrType(str))
        dt.Columns.Add('category', clr.GetClrType(str))
        dt.Columns.Add('type', clr.GetClrType(str))
        dt.Columns.Add('current_value', clr.GetClrType(str))
        dt.Columns.Add('new_value', clr.GetClrType(str))
        dt.Columns.Add('status', clr.GetClrType(str))
        dt.Columns.Add('unique_id', clr.GetClrType(str))
        dt.Columns.Add('is_readonly', clr.GetClrType(bool))

        ticked_count = 0
        problems_count = 0
        dup_count = 0
        ro_count = 0
        owned_count = 0

        for r in ordered_rows:
            uid = r['unique_id']
            cat_id = r.get('category_id', u'')
            new_v = r.get('new_value', u'')
            is_ro = r.get('is_readonly', False)
            checkout = None

            status = compute_row_status(uid, cat_id, new_v, is_readonly=is_ro,
                                        checkout_status=checkout, conflicts=conflicts)
            r['status'] = status

            # By default all rows are ticked
            is_ticked = True
            if is_ticked:
                ticked_count += 1
                if status == 'Duplicate':
                    problems_count += 1
                    dup_count += 1
                elif status == 'Read-only':
                    problems_count += 1
                    ro_count += 1
                elif status == 'Owned by other user':
                    problems_count += 1
                    owned_count += 1

            row = dt.NewRow()
            row['is_ticked'] = is_ticked
            row['element_id'] = str(r.get('element_id', ''))
            row['category'] = str(r.get('category', ''))
            row['type'] = str(r.get('type', ''))
            row['current_value'] = str(r.get('current_value', ''))
            row['new_value'] = str(new_v)
            row['status'] = status
            row['unique_id'] = uid
            row['is_readonly'] = is_ro
            dt.Rows.Add(row)

        self._table = dt
        self._cached_rows = ordered_rows
        self.UI_preview_grid.ItemsSource = dt.DefaultView
        if not getattr(self, '_preview_ticks_wired', False):
            enable_range_tick(self.UI_preview_grid, lambda row: bool(row['is_ticked']),
                              self._set_preview_ticks, tick_column=0)
            self._preview_ticks_wired = True

        if hasattr(self, 'UI_check_all'):
            self.UI_check_all.IsChecked = True

        # Update problem reporting and Apply button state
        self._update_problems_and_apply(ticked_count, problems_count, dup_count, ro_count, owned_count)

    def _order_rows(self, rows, mode):
        if mode == 'pick':
            picked_ids = self.state.get('picked_ids', [])
            if picked_ids:
                row_map = dict((r['unique_id'], r) for r in rows)
                ordered = [row_map[uid] for uid in picked_ids if uid in row_map]
                remaining = [r for r in rows if r['unique_id'] not in picked_ids]
                return ordered + remaining
        elif mode == 'line':
            line_ids = self.state.get('line_ordered_ids', [])
            if line_ids:
                row_map = dict((r['unique_id'], r) for r in rows)
                ordered = [row_map[uid] for uid in line_ids if uid in row_map]
                remaining = [r for r in rows if r['unique_id'] not in line_ids]
                return ordered + remaining
        elif mode == 'path':
            path_ids = self.state.get('path_ordered_ids', [])
            if path_ids:
                row_map = dict((r['unique_id'], r) for r in rows)
                ordered = [row_map[uid] for uid in path_ids if uid in row_map]
                remaining = [r for r in rows if r['unique_id'] not in path_ids]
                return ordered + remaining
        elif mode == 'auto':
            sort_keys = []
            for cb in (self.UI_sort_col1, self.UI_sort_col2, self.UI_sort_col3):
                val = str(cb.SelectedItem or 'None')
                if val and val != 'None':
                    sort_keys.append(val)
            if sort_keys:
                return order_automatic(rows, sort_keys)
        return list(rows)

    def _update_problems_and_apply(self, ticked_count, problems_count, dup_count, ro_count, owned_count):
        if ticked_count == 0:
            self.UI_btn_apply.IsEnabled = False
            self.UI_status.Text = 'No elements ticked'
            return

        if problems_count > 0:
            self.UI_btn_apply.IsEnabled = False
            reasons = []
            if dup_count > 0:
                reasons.append('{0} duplicate(s)'.format(dup_count))
            if ro_count > 0:
                reasons.append('{0} read-only element(s)'.format(ro_count))
            if owned_count > 0:
                reasons.append('{0} owned by other user(s)'.format(owned_count))
            self.UI_status.Text = 'Cannot apply: ' + ', '.join(reasons)
        else:
            self.UI_btn_apply.IsEnabled = True
            self.UI_status.Text = '{0} elements ready to renumber · 0 problems'.format(ticked_count)

    # =========================================================================
    # EVENT HANDLERS
    # =========================================================================

    def UIe_scope_changed(self, sender, e):
        if self._loading:
            return
        self._refresh_scope()
        self._refresh_preview()

    def UIe_cat_search_changed(self, sender, e):
        self._filter_categories_list()

    def UIe_cat_check_changed(self, sender, e):
        if self._loading:
            return
        self.state['ticked_category_ids'] = self._get_ticked_category_ids()
        self._refresh_parameters()
        self._refresh_preview()

    def UIe_target_changed(self, sender, e):
        if self._loading:
            return
        self._update_type_warning()
        self._refresh_preview()

    def UIe_format_changed(self, sender, e):
        if self._loading:
            return
        self._refresh_preview()

    def UIe_order_mode_changed(self, sender, e):
        if self._loading:
            return
        mode = self._get_active_order_mode()
        self._update_order_mode_controls(mode)
        self._refresh_preview()

    def UIe_sort_changed(self, sender, e):
        if self._loading:
            return
        self._refresh_preview()

    def _set_preview_ticks(self, items, value):
        for row in items:
            row['is_ticked'] = value
        self._recount_ticks_and_status()

    def UIe_check_all_clicked(self, sender, e):
        if not self._table:
            return
        self._set_preview_ticks(list(self._table.Rows), bool(self.UI_check_all.IsChecked))

    def UIe_row_tick_clicked(self, sender, e):
        self._recount_ticks_and_status()

    def _recount_ticks_and_status(self):
        if not self._table:
            return
        ticked = 0
        problems = 0
        dups = 0
        ro = 0
        owned = 0
        for row in self._table.Rows:
            if bool(row['is_ticked']):
                ticked += 1
                status = str(row['status'])
                if status == 'Duplicate':
                    problems += 1
                    dups += 1
                elif status == 'Read-only':
                    problems += 1
                    ro += 1
                elif status == 'Owned by other user':
                    problems += 1
                    owned += 1
        self._update_problems_and_apply(ticked, problems, dups, ro, owned)

    # Actions: Pick, Line, Path
    def UIe_action_pick(self, sender, e):
        self.result_action = 'pick'
        self._persist_settings()
        self.Close()

    def UIe_action_line(self, sender, e):
        self.result_action = 'line'
        self._persist_settings()
        self.Close()

    def UIe_action_path(self, sender, e):
        self.result_action = 'path'
        self._persist_settings()
        self.Close()

    # Clear inline confirmation
    def UIe_clear_clicked(self, sender, e):
        if not self._table:
            return
        ticked = sum(1 for row in self._table.Rows if bool(row['is_ticked']))
        if ticked == 0:
            self.UI_status.Text = 'No elements ticked to clear'
            return
        self.UI_clear_prompt.Text = 'Are you sure you want to clear values on {0} elements?'.format(ticked)
        self.UI_clear_banner.Visibility = Visibility.Visible

    def UIe_clear_confirmed(self, sender, e):
        self.UI_clear_banner.Visibility = Visibility.Collapsed
        self.result_action = 'clear'
        spec = self._get_selected_param_spec()
        ticked_items = []
        for row in self._table.Rows:
            if bool(row['is_ticked']):
                ticked_items.append({
                    'unique_id': str(row['unique_id']),
                    'element_id': str(row['element_id']),
                    'category': str(row['category']),
                    'current_value': str(row['current_value']),
                    'new_value': u'' if spec.get('storage') == 'String' else 0,
                })
        self.result_payload = {
            'items': ticked_items,
            'target_spec': spec,
        }
        self._persist_settings()
        self.Close()

    def UIe_clear_cancelled(self, sender, e):
        self.UI_clear_banner.Visibility = Visibility.Collapsed

    # Apply
    def UIe_apply_clicked(self, sender, e):
        if not self._table:
            return
        spec = self._get_selected_param_spec()
        ticked_items = []
        for row in self._table.Rows:
            if bool(row['is_ticked']):
                ticked_items.append({
                    'unique_id': str(row['unique_id']),
                    'element_id': str(row['element_id']),
                    'category': str(row['category']),
                    'current_value': str(row['current_value']),
                    'new_value': str(row['new_value']),
                })

        self.result_action = 'apply'
        self.result_payload = {
            'items': ticked_items,
            'target_spec': spec,
        }
        self._persist_settings()
        self.Close()

    def UIe_close_clicked(self, sender, e):
        self.result_action = None
        self._persist_settings()
        self.Close()
