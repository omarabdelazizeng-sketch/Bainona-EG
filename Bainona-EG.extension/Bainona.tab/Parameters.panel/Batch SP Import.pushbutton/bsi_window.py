# -*- coding: utf-8 -*-
# Batch SP Import -- WPF window class (data collection only, no Revit writes).
# Author: Omar Abdelaziz

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System import Uri, UriKind
from System.Windows import Window, WindowState, MessageBox, MessageBoxButton, ResourceDictionary
from System.Windows.Input import MouseButtonState
from System.Collections.ObjectModel import ObservableCollection
from Microsoft.Win32 import OpenFileDialog

PATH_XAML = os.path.join(os.path.dirname(__file__), 'BatchSPImportUI.xaml')


# =============================================================================
# DATA CLASSES
# =============================================================================

class ProjectItem(object):
    def __init__(self, path):
        self.Path = path
        self.Name = os.path.basename(path)


class ParameterItem(object):
    def __init__(self, definition):
        self.Definition  = definition
        self.GroupName   = definition.OwnerGroup.Name
        self.Name        = definition.Name
        self.DisplayName = '[{0}] {1}'.format(definition.OwnerGroup.Name, definition.Name)
        self.IsSelected  = True


class CategoryItem(object):
    def __init__(self, category):
        self.Category   = category
        self.Name       = category.Name
        self.IsSelected = False


# =============================================================================
# WINDOW CLASS
# =============================================================================

class OA_BatchSPImportWindow(Window):
    """
    Data-collection window. No Revit writes happen here -- button handlers
    stash choices into self.result_* and close. script.py does all Revit work
    after ShowDialog() returns.
    """

    def __init__(self, app, all_categories, group_options):
        """
        app             : __revit__.Application
        all_categories  : sorted list of Category objects from the active doc
        group_options   : {label_str: ForgeTypeId}
        """
        wpf.LoadComponent(self, PATH_XAML)

        style_path = os.path.abspath(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'lib', 'OAStyles.xaml'))
        if os.path.exists(style_path):
            res_dict = ResourceDictionary()
            res_dict.Source = Uri(style_path, UriKind.Absolute)
            self.Resources.MergedDictionaries.Add(res_dict)

        # result_action       : 'run' | None (cancelled)
        # result_rvt_files    : list[str] paths
        # result_sp_file      : str path (SP .txt)
        # result_parameters   : list[ExternalDefinition]
        # result_categories   : list[Category]
        # result_binding_type : 'Instance' | 'Type'
        # result_group_id     : ForgeTypeId
        self.result_action       = None
        self.result_rvt_files    = []
        self.result_sp_file      = None
        self.result_parameters   = []
        self.result_categories   = []
        self.result_binding_type = 'Instance'
        self.result_group_id     = None

        self._app           = app
        self._group_options = group_options          # {label: ForgeTypeId}
        self._projects      = []                     # list[ProjectItem]
        self._all_params    = []                     # list[ParameterItem]
        self._all_cats      = [CategoryItem(c) for c in all_categories]

        self._param_collection = ObservableCollection[ParameterItem]()
        self._cat_collection   = ObservableCollection[CategoryItem]()

        self.UI_list_params.ItemsSource = self._param_collection
        self.UI_list_cats.ItemsSource   = self._cat_collection

        self._rebuild_cats_collection()
        self._populate_group_combo()
        self._refresh_status_label()

    # =========================================================================
    # SETUP
    # =========================================================================

    def _populate_group_combo(self):
        for label in sorted(self._group_options.keys()):
            self.UI_combo_group.Items.Add(label)
        if self.UI_combo_group.Items.Count > 0:
            self.UI_combo_group.SelectedIndex = 0

    # =========================================================================
    # HELPERS
    # =========================================================================

    def _rebuild_params_collection(self):
        needle = (self.UI_txt_param_search.Text or '').strip().lower()
        self._param_collection.Clear()
        for item in self._all_params:
            if needle and needle not in item.DisplayName.lower():
                continue
            self._param_collection.Add(item)
        self._update_params_label()

    def _rebuild_cats_collection(self):
        needle = (self.UI_txt_cat_search.Text or '').strip().lower()
        self._cat_collection.Clear()
        for item in self._all_cats:
            if needle and needle not in item.Name.lower():
                continue
            self._cat_collection.Add(item)
        self._update_cats_label()

    def _update_params_label(self):
        total    = len(self._all_params)
        selected = sum(1 for p in self._all_params if p.IsSelected)
        self.UI_lbl_params.Text = '{0} / {1} selected'.format(selected, total)

    def _update_cats_label(self):
        total    = len(self._all_cats)
        selected = sum(1 for c in self._all_cats if c.IsSelected)
        self.UI_lbl_cats.Text = '{0} / {1} selected'.format(selected, total)

    def _update_projects_label(self):
        self.UI_lbl_projects.Text = '{0} file(s) added'.format(len(self._projects))

    def _refresh_status_label(self):
        n_proj   = len(self._projects)
        n_params = sum(1 for p in self._all_params if p.IsSelected)
        n_cats   = sum(1 for c in self._all_cats if c.IsSelected)
        self.UI_status_label.Text = (
            '{0} project(s)  \xb7  {1} param(s)  \xb7  {2} categor(ies) selected'
            .format(n_proj, n_params, n_cats))

    def _load_sp_file(self, sp_path):
        """Set the application SP file and populate the parameters list."""
        self._app.SharedParametersFilename = sp_path
        sp_file = self._app.OpenSharedParameterFile()
        if not sp_file:
            MessageBox.Show(
                'Could not open the selected Shared Parameter file.',
                'Batch SP Import', MessageBoxButton.OK)
            return

        self._all_params = []
        for group in sp_file.Groups:
            for defn in group.Definitions:
                self._all_params.append(ParameterItem(defn))
        self._all_params.sort(key=lambda x: x.DisplayName)

        self.UI_txt_sp_path.Text = sp_path
        try:
            self.UI_txt_sp_path.Foreground = self.FindResource('TextLight')
        except Exception:
            pass
        self._rebuild_params_collection()
        self._refresh_status_label()

    # =========================================================================
    # PROJECT HANDLERS
    # =========================================================================

    def UIe_btn_add_files(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title = 'Select Target Revit Models'
        dlg.Filter = 'Revit Models (*.rvt)|*.rvt'
        dlg.Multiselect = True
        if dlg.ShowDialog() != True:
            return
        existing_paths = set(p.Path for p in self._projects)
        for path in dlg.FileNames:
            if path not in existing_paths:
                item = ProjectItem(path)
                self._projects.append(item)
                self.UI_list_projects.Items.Add(item)
                existing_paths.add(path)
        self._update_projects_label()
        self._refresh_status_label()

    def UIe_btn_remove_files(self, sender, e):
        selected = list(self.UI_list_projects.SelectedItems)
        for item in selected:
            if item in self._projects:
                self._projects.remove(item)
            self.UI_list_projects.Items.Remove(item)
        self._update_projects_label()
        self._refresh_status_label()

    def UIe_btn_clear_files(self, sender, e):
        self._projects = []
        self.UI_list_projects.Items.Clear()
        self._update_projects_label()
        self._refresh_status_label()

    # =========================================================================
    # SP FILE / PARAM HANDLERS
    # =========================================================================

    def UIe_btn_browse_sp(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title = 'Select Shared Parameter File (.txt)'
        dlg.Filter = 'Text Files (*.txt)|*.txt'
        dlg.Multiselect = False
        if dlg.ShowDialog() != True:
            return
        self._load_sp_file(dlg.FileName)

    def UIe_btn_params_all(self, sender, e):
        for item in self._all_params:
            item.IsSelected = True
        self._rebuild_params_collection()
        self._refresh_status_label()

    def UIe_btn_params_none(self, sender, e):
        for item in self._all_params:
            item.IsSelected = False
        self._rebuild_params_collection()
        self._refresh_status_label()

    def UIe_txt_param_search_changed(self, sender, e):
        self._rebuild_params_collection()

    def UIe_param_check_clicked(self, sender, e):
        self._update_params_label()
        self._refresh_status_label()

    # =========================================================================
    # CATEGORY HANDLERS
    # =========================================================================

    def UIe_btn_cats_all(self, sender, e):
        for item in self._all_cats:
            item.IsSelected = True
        self._rebuild_cats_collection()
        self._refresh_status_label()

    def UIe_btn_cats_none(self, sender, e):
        for item in self._all_cats:
            item.IsSelected = False
        self._rebuild_cats_collection()
        self._refresh_status_label()

    def UIe_txt_cat_search_changed(self, sender, e):
        self._rebuild_cats_collection()

    def UIe_cat_check_clicked(self, sender, e):
        self._update_cats_label()
        self._refresh_status_label()

    # =========================================================================
    # ACTION BUTTONS
    # =========================================================================

    def UIe_btn_run(self, sender, e):
        if not self._projects:
            MessageBox.Show('Add at least one target .rvt file.',
                            'Batch SP Import', MessageBoxButton.OK)
            return

        sp_path = self.UI_txt_sp_path.Text
        if not sp_path or sp_path == 'No SP file selected':
            MessageBox.Show('Browse for a Shared Parameter file first.',
                            'Batch SP Import', MessageBoxButton.OK)
            return

        selected_params = [p.Definition for p in self._all_params if p.IsSelected]
        if not selected_params:
            MessageBox.Show('Select at least one parameter to import.',
                            'Batch SP Import', MessageBoxButton.OK)
            return

        selected_cats = [c.Category for c in self._all_cats if c.IsSelected]
        if not selected_cats:
            MessageBox.Show('Select at least one category.',
                            'Batch SP Import', MessageBoxButton.OK)
            return

        if self.UI_combo_group.SelectedItem is None:
            MessageBox.Show('Select a UI Group.',
                            'Batch SP Import', MessageBoxButton.OK)
            return

        self.result_action       = 'run'
        self.result_rvt_files    = [p.Path for p in self._projects]
        self.result_sp_file      = sp_path
        self.result_parameters   = selected_params
        self.result_categories   = selected_cats
        self.result_binding_type = 'Instance' if self.UI_radio_instance.IsChecked else 'Type'
        self.result_group_id     = self._group_options[str(self.UI_combo_group.SelectedItem)]
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.Close()

    # =========================================================================
    # WINDOW CHROME
    # =========================================================================

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()

    def UIe_header_btn_minimize(self, sender, e):
        self.WindowState = WindowState.Minimized

    def UIe_header_btn_maximize(self, sender, e):
        if self.WindowState == WindowState.Maximized:
            self.WindowState = WindowState.Normal
            self.UI_btn_maximize.Content = u'□'
        else:
            self.WindowState = WindowState.Maximized
            self.UI_btn_maximize.Content = u'❐'

    def UIe_header_btn_close(self, sender, e):
        self.Close()
