# -*- coding: utf-8 -*-
"""Parameter Extractor WPF window (modal, inherits OABaseWindow).

All Revit writes happen in script.py after ShowDialog() returns.
"""
import copy
import os
import traceback

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')
clr.AddReference('System')

from System.Collections.ObjectModel import ObservableCollection
from Microsoft.Win32 import OpenFileDialog, SaveFileDialog
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript
import wpf

from bainona.wpf import OABaseWindow
from bainona.data_link_collect import scope_element_ids, collect_categories, discover_parameters
from bainona import param_extractor_logic as logic

PATH_XAML = os.path.join(os.path.dirname(__file__), 'ParamExtractorUI.xaml')


class CategoryItem(object):
    """View model for a category with checkbox selection."""
    def __init__(self, cat_dict, is_selected=True):
        self.Id = str(cat_dict.get('id', ''))
        self.Name = str(cat_dict.get('name', ''))
        self.Count = int(cat_dict.get('count', 0))
        self.IsSelected = bool(is_selected)
        self.DisplayText = u'{0}  ({1})'.format(self.Name, self.Count)


class PropertyItem(object):
    """View model for a property in the property browser."""
    def __init__(self, prop_dict):
        self.Id = prop_dict['id']
        self.Label = prop_dict['label']
        self.Group = prop_dict['group']
        self.UnitKind = prop_dict['unit_kind']
        self.ValueType = prop_dict['value_type']
        self.CoordSystem = prop_dict['coord_system']


class TargetParamOption(object):
    """Dropdown option for target parameters."""
    def __init__(self, key, display_name, storage):
        self.Key = key
        self.DisplayName = display_name
        self.Storage = storage

    def __repr__(self):
        return self.DisplayName


class MappingRow(object):
    """View model for an extraction mapping in the grid."""
    def __init__(self, prop_def, available_params, target_key='', coord_system='internal', decimals=2, unit=''):
        self.prop_def = prop_def
        self.PropertyId = prop_def['id']
        self.PropertyLabel = prop_def['label']
        self.PropertyGroup = prop_def['group']

        # Coordinates
        self.SupportsCoordSystem = bool(prop_def['coord_system'])
        if self.SupportsCoordSystem:
            self.AvailableCoordSystems = ObservableCollection[str](['internal', 'project', 'shared'])
            self.CoordinateSystem = coord_system if coord_system in ('internal', 'project', 'shared') else 'internal'
        else:
            self.AvailableCoordSystems = ObservableCollection[str](['-'])
            self.CoordinateSystem = '-'

        # Units
        self.SupportsUnits = prop_def['unit_kind'] in ('length', 'angle')
        if prop_def['unit_kind'] == 'length':
            self.AvailableUnits = ObservableCollection[str](['mm', 'm', 'ft'])
            self.Unit = unit if unit in ('mm', 'm', 'ft') else 'mm'
        elif prop_def['unit_kind'] == 'angle':
            self.AvailableUnits = ObservableCollection[str](['deg'])
            self.Unit = 'deg'
        else:
            self.AvailableUnits = ObservableCollection[str](['-'])
            self.Unit = '-'

        # Decimals
        self.SupportsDecimals = prop_def['unit_kind'] in ('length', 'angle')
        self.AvailableDecimals = ObservableCollection[int]([0, 1, 2, 3, 4])
        self.Decimals = int(decimals) if self.SupportsDecimals else 0

        # Target parameters
        self.AvailableTargetParams = ObservableCollection[TargetParamOption]()
        self.TargetKey = ''
        self.update_target_params(available_params, target_key)

    def update_target_params(self, available_params, keep_target=None):
        target_to_keep = keep_target if keep_target is not None else self.TargetKey
        self.AvailableTargetParams.Clear()
        found_target = False

        for p in available_params:
            if logic.is_target_compatible(self.prop_def, p):
                col_key = u'{0}|instance'.format(p['key'])
                disp = u'{0}  [{1}]'.format(p['name'], p['storage'])
                opt = TargetParamOption(col_key, disp, p['storage'])
                self.AvailableTargetParams.Add(opt)
                if col_key == target_to_keep:
                    found_target = True

        self.TargetKey = target_to_keep if found_target else (
            self.AvailableTargetParams[0].Key if len(self.AvailableTargetParams) > 0 else ''
        )

    def to_dict(self):
        return {
            'property_id': self.PropertyId,
            'coordinate_system': self.CoordinateSystem if self.SupportsCoordSystem else 'internal',
            'target': self.TargetKey,
            'decimals': self.Decimals if self.SupportsDecimals else 0,
            'unit': self.Unit if self.SupportsUnits else '',
        }


class PreviewRow(object):
    """View model for the preview table."""
    def __init__(self, elem_id, cat_name, elem_name, prop_label, target_name, value_str):
        self.ElementId = str(elem_id)
        self.Category = str(cat_name)
        self.ElementName = str(elem_name)
        self.Property = str(prop_label)
        self.Target = str(target_name)
        self.Value = str(value_str)


class ParameterExtractorWindow(OABaseWindow):
    def __init__(self, doc, uidoc, initial_scope='model', last_summary=None, preview_sampler=None,
                 initial_state=None):
        if initial_state is not None:
            initial_scope = initial_state.get('scope', initial_scope)
        wpf.LoadComponent(self, PATH_XAML)
        super(ParameterExtractorWindow, self).__init__()

        self.doc = doc
        self.uidoc = uidoc
        self.current_scope = initial_scope
        self.preview_sampler = preview_sampler

        self.result_action = None
        self.result_payload = None

        self._all_categories = []
        self._categories_collection = ObservableCollection[CategoryItem]()
        self.UI_categories_list.ItemsSource = self._categories_collection

        self._all_properties = [PropertyItem(p) for p in logic.CATALOGUE]
        self._properties_collection = ObservableCollection[PropertyItem]()
        self.UI_properties_list.ItemsSource = self._properties_collection

        self._mapping_rows = ObservableCollection[MappingRow]()
        self.UI_mappings_grid.ItemsSource = self._mapping_rows

        self._preview_rows = ObservableCollection[PreviewRow]()
        self.UI_preview_grid.ItemsSource = self._preview_rows

        self._available_params = []
        self._profile_records = []

        # Scope radio button initialization
        if initial_scope == 'view':
            self.UI_rb_view.IsChecked = True
        elif initial_scope == 'selection':
            self.UI_rb_selection.IsChecked = True
        else:
            self.UI_rb_model.IsChecked = True

        self._refresh_scope_data()
        self._rebuild_properties_list()
        self._load_profiles_list()

        notices = self._restore_state(initial_state) if initial_state is not None else []
        if last_summary or notices:
            messages = ([logic.text_type(last_summary)] if last_summary else []) + notices
            self.UI_status_text.Text = u'  |  '.join(messages)
            self.UI_status_text.ToolTip = u'\n'.join(messages)

    # =========================================================================
    # DATA LOADING & SCOPE
    # =========================================================================

    def _restore_state(self, state):
        selected = set(logic.text_type(cid) for cid in state.get('category_ids', []))
        for category in self._all_categories:
            category.IsSelected = category.Id in selected
        self._filter_categories()
        self._refresh_available_parameters()
        restored, notices = logic.restore_state(
            state, [{'id': c.Id} for c in self._all_categories], self._available_params)
        for mapping in restored['mappings']:
            self._mapping_rows.Add(MappingRow(
                logic.get_property(mapping['property_id']), self._available_params,
                target_key=mapping['target'],
                coord_system=mapping.get('coordinate_system', 'internal'),
                decimals=mapping.get('decimals', 2), unit=mapping.get('unit', '')))
        self._update_mappings_count()
        self._refresh_preview()
        return notices

    def _selected_category_ids(self):
        return [c.Id for c in self._all_categories if c.IsSelected]

    def _refresh_scope_data(self):
        """Re-collect elements in scope, categories, and discover parameters."""
        try:
            elem_ids = scope_element_ids(self.doc, self.uidoc, self.current_scope)
            cat_dicts = collect_categories(self.doc, elem_ids, 'instances')

            # Retain existing selections if possible
            existing_selected = set(c.Id for c in self._all_categories if c.IsSelected)
            first_time = len(self._all_categories) == 0

            self._all_categories = []
            for d in cat_dicts:
                is_sel = (d['id'] in existing_selected) if not first_time else True
                self._all_categories.append(CategoryItem(d, is_selected=is_sel))

            self._filter_categories()
            self._refresh_available_parameters()
            self._refresh_preview()
        except Exception as ex:
            self.UI_status_text.Text = u'Error loading scope: {0}'.format(ex)

    def _filter_categories(self):
        query = (self.UI_cat_search.Text or u'').strip().lower()
        self._categories_collection.Clear()
        for item in self._all_categories:
            if not query or query in item.Name.lower():
                self._categories_collection.Add(item)
        self._update_category_count()

    def _update_category_count(self):
        selected_count = len([c for c in self._all_categories if c.IsSelected])
        self.UI_categories_count.Text = u' ({0}/{1})'.format(
            selected_count, len(self._all_categories))

    def _refresh_available_parameters(self):
        """Discover writable instance parameters for currently ticked categories."""
        try:
            sel_cat_ids = set(self._selected_category_ids())
            if not sel_cat_ids:
                self._available_params = []
            else:
                elem_ids = scope_element_ids(self.doc, self.uidoc, self.current_scope)
                specs = discover_parameters(self.doc, elem_ids, 'instances')
                # Keep only instance parameters that are writable
                self._available_params = [
                    p for p in specs
                    if p.get('owner') == 'instance' and not p.get('readonly', False)
                ]

            # Update mapping rows dropdowns
            for m in self._mapping_rows:
                m.update_target_params(self._available_params)
        except Exception as ex:
            self.UI_status_text.Text = u'Error discovering parameters: {0}'.format(ex)

    def _rebuild_properties_list(self):
        query = (self.UI_prop_search.Text or u'').strip().lower()
        self._properties_collection.Clear()
        for p in self._all_properties:
            if not query or query in p.Label.lower() or query in p.Group.lower() or query in p.Id.lower():
                self._properties_collection.Add(p)

    def _refresh_preview(self):
        """Generate live preview for the first 20 elements."""
        self._preview_rows.Clear()
        if not self.preview_sampler or len(self._mapping_rows) == 0:
            return

        try:
            sel_cat_ids = set(self._selected_category_ids())
            if not sel_cat_ids:
                return

            mappings = [m.to_dict() for m in self._mapping_rows if m.TargetKey]
            if not mappings:
                return

            samples = self.preview_sampler(self.current_scope, sel_cat_ids, mappings, max_elements=20)
            for row in samples:
                self._preview_rows.Add(PreviewRow(
                    elem_id=row.get('element_id', ''),
                    cat_name=row.get('category', ''),
                    elem_name=row.get('element_name', ''),
                    prop_label=row.get('property_label', ''),
                    target_name=row.get('target_name', ''),
                    value_str=row.get('value', ''),
                ))
        except Exception as ex:
            self.UI_status_text.Text = u'Preview error: {0}'.format(ex)

    # =========================================================================
    # EVENT HANDLERS — SCOPE & CATEGORIES
    # =========================================================================

    def UIe_scope_changed(self, sender, e):
        if self.UI_rb_view.IsChecked:
            self.current_scope = 'view'
        elif self.UI_rb_selection.IsChecked:
            self.current_scope = 'selection'
        else:
            self.current_scope = 'model'
        self._refresh_scope_data()

    def UIe_cat_search_changed(self, sender, e):
        self._filter_categories()

    def UIe_category_toggled(self, sender, e):
        # Wired to Click, not Checked/Unchecked: a rebuilt list's checkboxes
        # raise Checked when their binding loads, which re-entered this handler
        # and multiplied the list (one click on 20 categories gave 400 rows).
        # The TwoWay binding has already updated IsSelected, so the list is
        # not rebuilt here.
        self._update_category_count()
        self._refresh_available_parameters()
        self._refresh_preview()

    def UIe_cat_select_all(self, sender, e):
        for c in self._all_categories:
            c.IsSelected = True
        self._filter_categories()
        self._refresh_available_parameters()
        self._refresh_preview()

    def UIe_cat_select_none(self, sender, e):
        for c in self._all_categories:
            c.IsSelected = False
        self._filter_categories()
        self._refresh_available_parameters()
        self._refresh_preview()

    # =========================================================================
    # EVENT HANDLERS — PROPERTIES & MAPPINGS
    # =========================================================================

    def UIe_prop_search_changed(self, sender, e):
        self._rebuild_properties_list()

    def UIe_prop_double_click(self, sender, e):
        selected = self.UI_properties_list.SelectedItem
        if selected:
            self._add_property_mapping(selected.Id)

    def UIe_add_property_clicked(self, sender, e):
        prop_id = sender.Tag
        if prop_id:
            self._add_property_mapping(str(prop_id))

    def _add_property_mapping(self, prop_id):
        prop_def = logic.get_property(prop_id)
        if not prop_def:
            return

        row = MappingRow(prop_def, self._available_params)
        self._mapping_rows.Add(row)
        self._update_mappings_count()
        self._refresh_preview()

    def UIe_remove_mapping_clicked(self, sender, e):
        tag_id = sender.Tag
        row_to_remove = None
        for m in self._mapping_rows:
            if m.PropertyId == tag_id:
                row_to_remove = m
                break
        if row_to_remove:
            self._mapping_rows.Remove(row_to_remove)
            self._update_mappings_count()
            self._refresh_preview()

    def UIe_clear_mappings_clicked(self, sender, e):
        self._mapping_rows.Clear()
        self._update_mappings_count()
        self._refresh_preview()

    def UIe_mapping_target_changed(self, sender, e):
        self._refresh_preview()

    def UIe_mapping_value_changed(self, sender, e):
        self._refresh_preview()

    def UIe_btn_refresh_preview(self, sender, e):
        self._refresh_preview()

    def _update_mappings_count(self):
        count = len(self._mapping_rows)
        self.UI_mappings_count.Text = u' ({0} mapping{1})'.format(
            count, '' if count == 1 else 's')

    # =========================================================================
    # EVENT HANDLERS — PROFILES
    # =========================================================================

    def _load_profiles_list(self):
        self._profile_records = logic.list_profiles()
        self.UI_profiles_combo.Items.Clear()
        for name, path in self._profile_records:
            self.UI_profiles_combo.Items.Add(name)

    def UIe_profile_selected(self, sender, e):
        idx = self.UI_profiles_combo.SelectedIndex
        if idx < 0 or idx >= len(self._profile_records):
            return
        _name, path = self._profile_records[idx]
        try:
            profile, warns = logic.load_profile(path)
            self._apply_profile(profile)
            self.UI_status_text.Text = u'Loaded profile "{0}"'.format(profile.get('name'))
        except Exception as ex:
            TaskDialog.Show('Parameter Extractor', 'Failed to load profile:\n' + str(ex))

    def _apply_profile(self, profile):
        # Scope
        scope = profile.get('scope', 'model')
        self.current_scope = scope
        if scope == 'view':
            self.UI_rb_view.IsChecked = True
        elif scope == 'selection':
            self.UI_rb_selection.IsChecked = True
        else:
            self.UI_rb_model.IsChecked = True

        self._refresh_scope_data()

        # Categories
        cat_ids = set(profile.get('category_ids', []))
        for c in self._all_categories:
            c.IsSelected = (c.Id in cat_ids)
        self._filter_categories()
        self._refresh_available_parameters()

        # Mappings
        self._mapping_rows.Clear()
        for m in profile.get('mappings', []):
            prop_def = logic.get_property(m.get('property_id'))
            if prop_def:
                row = MappingRow(
                    prop_def=prop_def,
                    available_params=self._available_params,
                    target_key=m.get('target', ''),
                    coord_system=m.get('coordinate_system', 'internal'),
                    decimals=m.get('decimals', 2),
                    unit=m.get('unit', ''),
                )
                self._mapping_rows.Add(row)

        self._update_mappings_count()
        self._refresh_preview()

    def UIe_btn_save_profile(self, sender, e):
        name = ''
        if self.UI_profiles_combo.SelectedItem:
            name = str(self.UI_profiles_combo.SelectedItem)
        elif self.UI_profiles_combo.Text:
            name = str(self.UI_profiles_combo.Text).strip()

        if not name:
            name = 'Default Profile'

        profile = {
            'version': 1,
            'name': name,
            'scope': self.current_scope,
            'category_ids': self._selected_category_ids(),
            'mappings': [m.to_dict() for m in self._mapping_rows],
        }

        folder = logic.profiles_dir()
        filename = logic.safe_profile_filename(name) + '.json'
        path = os.path.join(folder, filename)

        try:
            logic.save_profile(profile, path)
            self._load_profiles_list()
            # Select saved profile in combo
            for i, (p_name, _p_path) in enumerate(self._profile_records):
                if p_name == name:
                    self.UI_profiles_combo.SelectedIndex = i
                    break
            self.UI_status_text.Text = u'Profile "{0}" saved.'.format(name)
        except Exception as ex:
            TaskDialog.Show('Parameter Extractor', 'Failed to save profile:\n' + str(ex))

    def UIe_btn_delete_profile(self, sender, e):
        idx = self.UI_profiles_combo.SelectedIndex
        if idx < 0 or idx >= len(self._profile_records):
            TaskDialog.Show('Parameter Extractor', 'Select a profile to delete.')
            return

        name, path = self._profile_records[idx]
        try:
            logic.delete_profile(path)
            self._load_profiles_list()
            self.UI_status_text.Text = u'Profile "{0}" deleted.'.format(name)
        except Exception as ex:
            TaskDialog.Show('Parameter Extractor', 'Failed to delete profile:\n' + str(ex))

    def UIe_btn_import_profile(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Filter = 'JSON Files (*.json)|*.json|All Files (*.*)|*.*'
        dlg.Title = 'Import Parameter Extractor Profile'
        if dlg.ShowDialog() is True:
            try:
                dest_path, profile = logic.import_profile(dlg.FileName, mode='append')
                self._load_profiles_list()
                self._apply_profile(profile)
                self.UI_status_text.Text = u'Imported profile "{0}".'.format(profile.get('name'))
            except Exception as ex:
                TaskDialog.Show('Parameter Extractor', 'Failed to import profile:\n' + str(ex))

    def UIe_btn_export_profile(self, sender, e):
        if len(self._mapping_rows) == 0:
            TaskDialog.Show('Parameter Extractor', 'No mappings configured to export.')
            return

        dlg = SaveFileDialog()
        dlg.Filter = 'JSON Files (*.json)|*.json'
        dlg.FileName = 'Parameter_Extractor_Profile.json'
        dlg.Title = 'Export Parameter Extractor Profile'
        if dlg.ShowDialog() is True:
            profile = {
                'version': 1,
                'name': os.path.splitext(os.path.basename(dlg.FileName))[0],
                'scope': self.current_scope,
                'category_ids': self._selected_category_ids(),
                'mappings': [m.to_dict() for m in self._mapping_rows],
            }
            try:
                logic.export_profile(profile, dlg.FileName)
                self.UI_status_text.Text = u'Profile exported to {0}'.format(dlg.FileName)
            except Exception as ex:
                TaskDialog.Show('Parameter Extractor', 'Failed to export profile:\n' + str(ex))

    # =========================================================================
    # EVENT HANDLERS — ACTIONS
    # =========================================================================

    def UIe_btn_extract(self, sender, e):
        selected_cats = self._selected_category_ids()
        if not selected_cats:
            TaskDialog.Show('Parameter Extractor', 'Select at least one category.')
            return

        valid_mappings = [m.to_dict() for m in self._mapping_rows if m.TargetKey]
        if not valid_mappings:
            TaskDialog.Show('Parameter Extractor', 'Configure at least one mapping with a target parameter.')
            return

        self.result_action = 'extract'
        self.result_payload = {
            'scope': self.current_scope,
            'category_ids': selected_cats,
            'mappings': valid_mappings,
        }
        self.Close()

    def UIe_btn_close(self, sender, e):
        self.result_action = None
        self.result_payload = None
        self.Close()
