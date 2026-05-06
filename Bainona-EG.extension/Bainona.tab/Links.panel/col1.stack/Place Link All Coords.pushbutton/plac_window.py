# -*- coding: utf-8 -*-
import os
import math
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System')

import wpf
from System import Uri, UriKind
from System.Windows import Window, WindowState, MessageBox, MessageBoxButton, ResourceDictionary
from System.Windows.Input import MouseButtonState
from System.Collections.ObjectModel import ObservableCollection
from Autodesk.Revit.DB import (
    FilteredElementCollector,
    RevitLinkType,
    LinkedFileStatus,
    Element,
    Transform,
    XYZ,
)

PATH_XAML = os.path.join(os.path.dirname(__file__), 'PlaceLinkAllCoordsUI.xaml')


class SiteLocationData(object):
    """Wrapper for one shared coordinate site to display in the DataGrid."""
    def __init__(self, name, transform, x, y, z):
        self.Name       = name
        self.Transform  = transform
        self.IsSelected = True
        self.X = '{0:.3f}'.format(x)
        self.Y = '{0:.3f}'.format(y)
        self.Z = '{0:.3f}'.format(z)


class OA_PlaceLinkAllCoordsWindow(Window):

    def __init__(self, doc):
        wpf.LoadComponent(self, PATH_XAML)

        # Load shared styles
        style_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'lib', 'OAStyles.xaml')
        )
        if os.path.exists(style_path):
            res_dict = ResourceDictionary()
            res_dict.Source = Uri(style_path, UriKind.Absolute)
            self.Resources.MergedDictionaries.Add(res_dict)

        self.doc            = doc
        self.app            = doc.Application
        self.result_params  = None

        self._all_sites       = []
        self._site_collection = ObservableCollection[SiteLocationData]()
        self.UI_sites_grid.ItemsSource = self._site_collection

        self._load_link_types()

    # =========================================================================
    # SETUP
    # =========================================================================

    def _rebuild_collection(self):
        self._site_collection.Clear()
        for item in self._all_sites:
            self._site_collection.Add(item)

    def _load_link_types(self):
        """Populate the link-type combo with LOADED, non-nested link types only."""
        link_types = FilteredElementCollector(self.doc).OfClass(RevitLinkType).ToElements()
        valid = [
            lt for lt in link_types
            if not lt.IsNestedLink
            and lt.GetLinkedFileStatus() == LinkedFileStatus.Loaded
        ]
        valid.sort(key=lambda x: Element.Name.GetValue(x) or '')
        self.UI_combo_link.ItemsSource = valid

        if not valid:
            self.UI_info_label.Text = 'No loaded links found. Load a link first via Manage → Manage Links.'

    def _get_linked_doc(self, link_type):
        """Find the in-memory Document for a given RevitLinkType, or None if unloaded."""
        link_name  = Element.Name.GetValue(link_type) or ''
        clean_name = link_name.replace('.rvt', '').lower()
        for d in self.app.Documents:
            if not d.IsLinked:
                continue
            doc_title = (d.Title or '').lower()
            if clean_name in doc_title or doc_title in clean_name:
                return d
        return None

    def _compute_transform(self, host_pp, site_pp):
        """
        Compute the Revit placement Transform so that the linked model's
        shared coordinate site aligns with the host model's shared coordinates.

        Both host_pp and site_pp are ProjectPosition objects from
        ProjectLocation.GetProjectPosition(XYZ.Zero).

        Formula derivation:
          - EW/NS/Elevation are geographic offsets of each model's internal
            origin (in feet, Revit internal units).
          - Angle is the rotation of Project North from True North (radians, CCW).
          - We rotate the geographic delta into host project space, then apply
            the relative angle as the link's orientation.
        """
        dE = site_pp.EastWest   - host_pp.EastWest
        dN = site_pp.NorthSouth - host_pp.NorthSouth
        dZ = site_pp.Elevation  - host_pp.Elevation

        # Rotate geographic (True-East, True-North) delta into host project-coords.
        # True_East in project coords = (cos A_H, -sin A_H, 0)
        # True_North in project coords = (sin A_H,  cos A_H, 0)
        # Solving the linear system gives:
        #   tx =  cos(A_H)*dE + sin(A_H)*dN
        #   ty = -sin(A_H)*dE + cos(A_H)*dN
        A_H   = host_pp.Angle
        cos_H = math.cos(A_H)
        sin_H = math.sin(A_H)
        tx =  cos_H * dE + sin_H * dN
        ty = -sin_H * dE + cos_H * dN
        tz = dZ

        origin = XYZ(tx, ty, tz)

        # Rotation: link X-axis expressed in host project-coords = R(A_H - A_S)
        delta = host_pp.Angle - site_pp.Angle
        cos_d = math.cos(delta)
        sin_d = math.sin(delta)

        t        = Transform.Identity
        t.Origin = origin
        t.BasisX = XYZ( cos_d, sin_d, 0)
        t.BasisY = XYZ(-sin_d, cos_d, 0)
        t.BasisZ = XYZ.BasisZ
        return t

    # =========================================================================
    # EVENTS
    # =========================================================================

    def UIe_link_changed(self, sender, e):
        """Fires when the user picks a different link type."""
        self._all_sites = []
        self._site_collection.Clear()
        selected_type = self.UI_combo_link.SelectedItem

        if not selected_type:
            self.UI_info_label.Text   = 'Select a loaded link above to detect its shared coordinate sites.'
            self.UI_status_label.Text = 'Ready'
            return

        # Try to find the linked document
        linked_doc = self._get_linked_doc(selected_type)
        if linked_doc is None:
            self.UI_info_label.Text = (
                'This link appears to be UNLOADED. '
                'Go to Manage \u2192 Manage Links, reload it, then try again.'
            )
            self.UI_status_label.Text = 'Link unloaded.'
            return

        # Read the host model's active project location
        try:
            host_pp = self.doc.ActiveProjectLocation.GetProjectPosition(XYZ.Zero)
        except Exception as ex:
            self.UI_info_label.Text   = 'Could not read host project location: {}'.format(str(ex))
            self.UI_status_label.Text = 'Error.'
            return

        # Read all ProjectLocations from the linked document
        try:
            sites = list(linked_doc.ProjectLocations)
        except Exception as ex:
            self.UI_info_label.Text   = 'Could not read sites from linked file: {}'.format(str(ex))
            self.UI_status_label.Text = 'Error.'
            return

        if not sites:
            self.UI_info_label.Text   = 'No shared coordinate sites found in this link.'
            self.UI_status_label.Text = '0 sites.'
            return

        # Populate the grid
        errors      = 0
        error_msgs  = []
        for site in sites:
            try:
                site_name = site.Name or '(unnamed)'
                site_pp   = None
                last_ex   = None

                # Some linked docs (detached workshared files) throw on XYZ.Zero —
                # try a few reference points before giving up.
                for ref_pt in (XYZ(0.0, 0.0, 0.0), XYZ(1.0, 0.0, 0.0), XYZ(0.0, 1.0, 0.0)):
                    try:
                        site_pp = site.GetProjectPosition(ref_pt)
                        break
                    except Exception as _ex:
                        last_ex = _ex

                if site_pp is None:
                    raise Exception(
                        'GetProjectPosition failed for "{0}" (tried 3 reference points). '
                        'Last error: {1}'.format(site_name, str(last_ex))
                    )

                t = self._compute_transform(host_pp, site_pp)
                self._all_sites.append(SiteLocationData(
                    name      = site_name,
                    transform = t,
                    x         = t.Origin.X,
                    y         = t.Origin.Y,
                    z         = t.Origin.Z,
                ))
            except Exception as ex:
                errors += 1
                error_msgs.append(str(ex))

        self._rebuild_collection()

        msg = 'Found {0} shared coordinate site(s) in the linked file.'.format(len(sites))
        if errors:
            msg += '  ({0} site(s) could not be read.)'.format(errors)
            if error_msgs:
                msg += '  Error: ' + error_msgs[0]

        self.UI_info_label.Text   = msg
        self.UI_status_label.Text = '{0} site(s) detected.'.format(len(self._site_collection))

    def UIe_btn_place(self, sender, e):
        selected_type = self.UI_combo_link.SelectedItem
        if not selected_type:
            MessageBox.Show('Please select a link.', 'OA-Tools', MessageBoxButton.OK)
            return

        selected_sites = [item for item in self._all_sites if item.IsSelected]
        if not selected_sites:
            MessageBox.Show(
                'Please select at least one site to place.',
                'OA-Tools', MessageBoxButton.OK
            )
            return

        self.result_params = {
            'link_type_id'   : selected_type.Id,
            'site_transforms': [item.Transform for item in selected_sites],
            'site_names'     : [item.Name      for item in selected_sites],
        }
        self.Close()

    def UIe_btn_select_all(self, sender, e):
        for item in self._all_sites:
            item.IsSelected = True
        self.UI_sites_grid.Items.Refresh()
        self.UI_status_label.Text = 'Selected all {0} sites.'.format(len(self._all_sites))

    def UIe_btn_clear_all(self, sender, e):
        for item in self._all_sites:
            item.IsSelected = False
        self.UI_sites_grid.Items.Refresh()
        self.UI_status_label.Text = 'Cleared all selections.'

    def UIe_btn_check_selected(self, sender, e):
        grid_selected = list(self.UI_sites_grid.SelectedItems)
        for item in grid_selected:
            item.IsSelected = True
        self.UI_sites_grid.Items.Refresh()
        
        # Restore selections after refresh just in case
        for item in grid_selected:
            if item not in self.UI_sites_grid.SelectedItems:
                self.UI_sites_grid.SelectedItems.Add(item)
                
        self.UI_status_label.Text = 'Checked {0} site(s).'.format(len(grid_selected))

    def UIe_btn_uncheck_selected(self, sender, e):
        grid_selected = list(self.UI_sites_grid.SelectedItems)
        for item in grid_selected:
            item.IsSelected = False
        self.UI_sites_grid.Items.Refresh()
        
        # Restore selections after refresh just in case
        for item in grid_selected:
            if item not in self.UI_sites_grid.SelectedItems:
                self.UI_sites_grid.SelectedItems.Add(item)
                
        self.UI_status_label.Text = 'Unchecked {0} site(s).'.format(len(grid_selected))

    def UIe_site_checkbox_click(self, sender, e):
        # Clicked directly on the checkbox inside the DataGrid
        item = sender.DataContext
        if not item: return

        selected_items = list(self.UI_sites_grid.SelectedItems)
        
        # If the clicked row is part of a multiple selection, toggle all of them
        if item in selected_items and len(selected_items) > 1:
            new_state = sender.IsChecked
            for s_item in selected_items:
                if s_item != item:
                    s_item.IsSelected = new_state
            
            # Refresh to update the visuals
            self.UI_sites_grid.Items.Refresh()
            
            # Restore visual selection context
            for s_item in selected_items:
                if s_item not in self.UI_sites_grid.SelectedItems:
                    self.UI_sites_grid.SelectedItems.Add(s_item)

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
