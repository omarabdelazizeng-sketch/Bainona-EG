# -*- coding: utf-8 -*-
import math
import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System')

from pyrevit import script  # Must precede wpf.
import wpf
from System.Windows import MessageBox, MessageBoxButton
from System.Collections.ObjectModel import ObservableCollection
from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.links import link_doc_for_type
from Autodesk.Revit.DB import (
    FilteredElementCollector,
    RevitLinkType,
    LinkedFileStatus,
    Element,
    XYZ,
)

PATH_XAML = os.path.join(os.path.dirname(__file__), 'PlaceLinkAllCoordsUI.xaml')


# Probe points tried in order -- GetProjectPosition can throw at the origin on
# some detached workshared files.
_PROBES = (XYZ(0.0, 0.0, 0.0), XYZ(1.0, 0.0, 0.0), XYZ(0.0, 1.0, 0.0))


def read_site_position(proj_loc):
    """Raw ProjectPosition for a site, or None. Read-only, nothing derived.

    Shown as-is on purpose: these are the numbers Revit itself stores. Earlier
    versions displayed a transform computed from them, which is precisely where
    the placement bug lived -- a wrong number is worse than no number.
    """
    for probe in _PROBES:
        try:
            return proj_loc.GetProjectPosition(probe)
        except Exception:
            continue
    return None


class SiteLocationData(object):
    """One shared coordinate site, as Revit reports it."""
    def __init__(self, name, position):
        self.Name       = name
        self.IsSelected = True
        if position is None:
            self.X = self.Y = self.Z = self.Angle = '(unreadable)'
        else:
            self.X = '{0:.3f}'.format(position.EastWest)
            self.Y = '{0:.3f}'.format(position.NorthSouth)
            self.Z = '{0:.3f}'.format(position.Elevation)
            self.Angle = '{0:.3f}'.format(math.degrees(position.Angle))


class OA_PlaceLinkAllCoordsWindow(OABaseWindow):

    def __init__(self, doc):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_PlaceLinkAllCoordsWindow, self).__init__()   # injects OAStyles

        self.doc            = doc
        self.result_params  = None

        self._all_sites       = []
        self._site_collection = ObservableCollection[SiteLocationData]()
        self.UI_sites_grid.ItemsSource = self._site_collection
        enable_range_tick(self.UI_sites_grid, lambda item: item.IsSelected,
                          self._set_site_ticks, tick_column=0)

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

    # =========================================================================
    # EVENTS
    # =========================================================================

    def UIe_link_changed(self, sender, e):
        """Fires when the user picks a different link type. Read-only."""
        self._all_sites = []
        self._site_collection.Clear()
        selected_type = self.UI_combo_link.SelectedItem

        if not selected_type:
            self.UI_info_label.Text   = 'Select a loaded link above to detect its shared coordinate sites.'
            self.UI_status_label.Text = 'Ready'
            return

        linked_doc = link_doc_for_type(self.doc, selected_type.Id)
        if linked_doc is None:
            self.UI_info_label.Text = (
                'Could not reach this link\u2019s document. Either it is unloaded, or it '
                'is not open in this Revit session. Go to Manage \u2192 Manage Links, '
                'reload it, then try again.'
            )
            self.UI_status_label.Text = 'Link document unavailable.'
            return

        try:
            locations = list(linked_doc.ProjectLocations)
        except Exception as ex:
            self.UI_info_label.Text   = 'Could not read shared sites: {0}'.format(str(ex))
            self.UI_status_label.Text = 'Error.'
            return

        if not locations:
            self.UI_info_label.Text   = 'No shared coordinate sites found in this link.'
            self.UI_status_label.Text = '0 sites.'
            return

        unreadable = 0
        for proj_loc in locations:
            try:
                name = proj_loc.Name or '(unnamed)'
            except Exception:
                name = '(unnamed)'
            position = read_site_position(proj_loc)
            if position is None:
                unreadable += 1
            self._all_sites.append(SiteLocationData(name, position))

        self._rebuild_collection()

        msg = ('Found {0} shared coordinate site(s). The numbers below are Revit\'s own stored '
               'site values. Every placement is checked against them; the linked file is '
               'only read.'.format(len(locations)))
        if unreadable:
            msg += '  ({0} could not be read.)'.format(unreadable)

        self.UI_info_label.Text   = msg
        self.UI_status_label.Text = '{0} site(s) detected.'.format(len(self._site_collection))

    def UIe_btn_place(self, sender, e):
        selected_type = self.UI_combo_link.SelectedItem
        if not selected_type:
            MessageBox.Show('Please select a link.', 'BEC', MessageBoxButton.OK)
            return

        selected_sites = [item for item in self._all_sites if item.IsSelected]
        if not selected_sites:
            MessageBox.Show(
                'Please select at least one site to place.',
                'BEC', MessageBoxButton.OK
            )
            return

        self.result_params = {
            'link_type_id': selected_type.Id,
            'site_names'  : [item.Name for item in selected_sites],
            'method'      : 'dialog' if self.UI_rb_site_dialog.IsChecked else 'computed',
        }
        self.Close()

    def _set_site_ticks(self, items, value):
        items = list(items)
        for item in items:
            item.IsSelected = value
        self.UI_sites_grid.Items.Refresh()
        self.UI_status_label.Text = '{0} {1} site(s).'.format(
            'Checked' if value else 'Unchecked', len(items))

    def UIe_btn_select_all(self, sender, e):
        self._set_site_ticks(self._all_sites, True)
        self.UI_status_label.Text = 'Selected all {0} sites.'.format(len(self._all_sites))

    def UIe_btn_clear_all(self, sender, e):
        self._set_site_ticks(self._all_sites, False)
        self.UI_status_label.Text = 'Cleared all selections.'

    def UIe_btn_check_selected(self, sender, e):
        grid_selected = list(self.UI_sites_grid.SelectedItems)
        self._set_site_ticks(grid_selected, True)
        
        # Restore selections after refresh just in case
        for item in grid_selected:
            if item not in self.UI_sites_grid.SelectedItems:
                self.UI_sites_grid.SelectedItems.Add(item)
                
        self.UI_status_label.Text = 'Checked {0} site(s).'.format(len(grid_selected))

    def UIe_btn_uncheck_selected(self, sender, e):
        grid_selected = list(self.UI_sites_grid.SelectedItems)
        self._set_site_ticks(grid_selected, False)
        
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
            self._set_site_ticks(selected_items, bool(sender.IsChecked))
            
            # Restore visual selection context
            for s_item in selected_items:
                if s_item not in self.UI_sites_grid.SelectedItems:
                    self.UI_sites_grid.SelectedItems.Add(s_item)

    # =========================================================================
    # WINDOW CONTROLS
    # =========================================================================
    # UIe_header_drag, UIe_header_btn_close, UIe_header_btn_minimize,
    # and UIe_header_btn_maximize are inherited from OABaseWindow.

    def UIe_btn_cancel(self, sender, e):
        self.Close()
