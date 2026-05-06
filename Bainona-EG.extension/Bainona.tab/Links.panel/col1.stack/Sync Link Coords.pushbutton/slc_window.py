# -*- coding: utf-8 -*-
import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System import Uri, UriKind
from System.Windows import Window, WindowState, MessageBox, MessageBoxButton, MessageBoxResult, ResourceDictionary
from System.Windows.Input import MouseButtonState
from System.Collections.ObjectModel import ObservableCollection

from Autodesk.Revit.DB import FilteredElementCollector, RevitLinkType, RevitLinkInstance, Element

PATH_XAML = os.path.join(os.path.dirname(__file__), 'SyncLinkCoordsUI.xaml')

class LinkInstanceData(object):
    """Wrapper class for the DataGrid to track selection state."""
    def __init__(self, element_id, name):
        self.Id = element_id
        self.Name = name
        self.IsSelected = True

class OA_SyncLinkCoordsWindow(Window):
    def __init__(self, doc):
        wpf.LoadComponent(self, PATH_XAML)
        
        # Load shared styles programmatically to bypass pyRevit relative path parsing issues
        style_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'lib', 'OAStyles.xaml'))
        if os.path.exists(style_path):
            res_dict = ResourceDictionary()
            res_dict.Source = Uri(style_path, UriKind.Absolute)
            self.Resources.MergedDictionaries.Add(res_dict)
        self.doc = doc
        self.result_params = None
        self._instance_collection = ObservableCollection[LinkInstanceData]()
        self.UI_instances_grid.ItemsSource = self._instance_collection
        
        self._load_link_types()

    # =========================================================================
    # SETUP & LOAD
    # =========================================================================
    def _load_link_types(self):
        """Finds all loaded RevitLinkTypes to populate the comboboxes."""
        link_types = FilteredElementCollector(self.doc).OfClass(RevitLinkType).ToElements()
        valid_types = [lt for lt in link_types if not lt.IsNestedLink]
        
        # Sort alphabetically by name
        valid_types.sort(key=lambda x: Element.Name.GetValue(x) or '')

        self.UI_combo_mep.ItemsSource = valid_types
        self.UI_combo_arch.ItemsSource = valid_types

    def UIe_arch_link_changed(self, sender, e):
        """Triggers when the user selects a source Arch link. Loads its instances."""
        self._instance_collection.Clear()
        selected_type = self.UI_combo_arch.SelectedItem
        
        if not selected_type:
            self.UI_status_label.Text = "Waiting for link selection..."
            return

        # Find all instances belonging to the selected Link Type
        instances = FilteredElementCollector(self.doc).OfClass(RevitLinkInstance).ToElements()
        arch_instances = [inst for inst in instances if inst.GetTypeId() == selected_type.Id]

        for inst in arch_instances:
            # inst.Name usually contains the Shared Site name in Revit
            self._instance_collection.Add(LinkInstanceData(inst.Id.IntegerValue, Element.Name.GetValue(inst) or ''))

        self.UI_status_label.Text = "Found {} instance(s) with shared coordinates.".format(len(arch_instances))

    # =========================================================================
    # EXECUTION
    # =========================================================================
    def UIe_btn_sync(self, sender, e):
        mep_type = self.UI_combo_mep.SelectedItem
        arch_type = self.UI_combo_arch.SelectedItem

        if not mep_type or not arch_type:
            MessageBox.Show("Please select both an MEP Link and an Arch Link.", "OA-Tools", MessageBoxButton.OK)
            return

        selected_instances = [item for item in self._instance_collection if item.IsSelected]
        
        if not selected_instances:
            MessageBox.Show("Please select at least one shared coordinate instance to sync.", "OA-Tools", MessageBoxButton.OK)
            return

        # Pass the data back to script.py for the actual Revit API transaction
        self.result_params = {
            'mep_type_id': mep_type.Id,
            'arch_instance_ids': [item.Id for item in selected_instances]
        }
        self.Close()

    def UIe_inst_checkbox_click(self, sender, e):
        """Propagates check/uncheck to all currently highlighted rows."""
        item = sender.DataContext
        if not item:
            return
        selected_items = list(self.UI_instances_grid.SelectedItems)
        if item in selected_items and len(selected_items) > 1:
            new_state = sender.IsChecked
            for s_item in selected_items:
                if s_item != item:
                    s_item.IsSelected = new_state
            self.UI_instances_grid.Items.Refresh()
            for s_item in selected_items:
                if s_item not in self.UI_instances_grid.SelectedItems:
                    self.UI_instances_grid.SelectedItems.Add(s_item)

    # =========================================================================
    # WINDOW CONTROLS
    # =========================================================================
    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()

    def UIe_header_btn_minimize(self, sender, e):
        self.WindowState = WindowState.Minimized

    def UIe_header_btn_maximize(self, sender, e):
        if self.WindowState == WindowState.Maximized:
            self.WindowState = WindowState.Normal
            self.UI_btn_maximize.Content = u'\u25A1'
        else:
            self.WindowState = WindowState.Maximized
            self.UI_btn_maximize.Content = u'\u2750'

    def UIe_header_btn_close(self, sender, e):
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.Close()
