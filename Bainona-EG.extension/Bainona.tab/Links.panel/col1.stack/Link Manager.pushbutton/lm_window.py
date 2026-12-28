# -*- coding: utf-8 -*-
# Link Manager -- WPF window class (data collection only, no Revit writes).
# Author: Omar Abdelaziz

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Windows import MessageBox, MessageBoxButton, Visibility
from System.Collections.ObjectModel import ObservableCollection
from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick

PATH_XAML = os.path.join(os.path.dirname(__file__), 'LinkManagerUI.xaml')


# =============================================================================
# DATA CLASS
# =============================================================================
# Plain object with public attributes. The DataGrid reads IsSelected TwoWay.
# Toolbar buttons (Select All / None / Only Missing) change IsSelected from
# Python, then _rebuild_collection() is called to force the DataGrid to
# re-render with the new values.

class LinkData(object):
    def __init__(self, link_type_id, name, status, path_status, path,
                 instance_count, level, workset, attachment, pinned,
                 source_size, source_modified, available_levels,
                 available_worksets):
        self.Id              = link_type_id
        self.Name            = name
        self.Status          = status
        self.PathStatus      = path_status
        self.Path            = path
        self.InstanceCount   = instance_count
        self.Level           = level    # str: level name, "Multiple", or "—"
        self.OriginalLevel   = level
        self.Workset         = workset  # str: workset name, "Multiple", or "—"
        self.OriginalWorkset = workset
        self.Attachment      = attachment       # str: "Attach" / "Overlay" / "—"
        self.Pinned          = pinned           # str: "Y" / "N" / "Multiple" / "—"
        self.SourceSize      = source_size      # str: human-readable size or "—"
        self.SourceModified  = source_modified  # str: "YYYY-MM-DD HH:MM" or "—"
        self.IsSelected        = False
        self.AvailableLevels   = available_levels
        self.AvailableWorksets = available_worksets


# =============================================================================
# WINDOW CLASS
# =============================================================================

class OA_LinkManagerWindow(OABaseWindow):
    """
    Data-collection window. No Revit writes happen here -- the button handlers
    only stash the user's choice into self.result_* and close the window.
    script.py does all actual Revit API calls after ShowDialog() returns.
    """

    def __init__(self, link_data_list, workset_dict):
        """
        link_data_list : list of LinkData
        workset_dict   : {name: WorksetId} from get_user_worksets(), or {} if
                         the document is not workshared
        """
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_LinkManagerWindow, self).__init__()   # injects OAStyles

        # result_action : 'reload' / 'unload' / 'remove' / 'set_workset' /
        #                 'reload_all' / 'apply_levels' / 'apply_worksets' /
        #                 'pin' / 'unpin' / 'repath' / 'export' / 'site_audit' /
        #                 None (cancelled)
        # result_ids    : list of int id of RevitLinkType
        # result_workset_name : str key into workset_dict (set_workset only)
        # result_level_changes : {link_type_id: new_level_name}
        # result_workset_changes : {link_type_id: new_workset_name}
        #                          (apply_worksets -- per-row grid edits)
        self.result_action       = None
        self.result_ids          = []
        self.result_workset_name = None
        self.result_level_changes = {}
        self.result_workset_changes = {}

        # Keep the full, unfiltered list for search + select-all helpers
        self._all_links    = list(link_data_list)
        self._workset_dict = workset_dict  # {name: WorksetId}

        # ObservableCollection is what the DataGrid binds to
        self._collection = ObservableCollection[LinkData]()
        self._rebuild_collection()
        self.UI_links_grid.ItemsSource = self._collection
        enable_range_tick(self.UI_links_grid, lambda item: item.IsSelected,
                          self._set_link_ticks, tick_column=0)

        self._refresh_status_label()
        self._setup_workset_combo()

    # =========================================================================
    # SETUP
    # =========================================================================
    def _setup_workset_combo(self):
        if not self._workset_dict:
            # Not workshared -- hide the toolbar workset panel and the
            # Apply Worksets action (the per-row combos have nothing to offer)
            self.UI_workset_panel.Visibility     = Visibility.Collapsed
            self.UI_btn_apply_worksets.Visibility = Visibility.Collapsed
            return
        for name in sorted(self._workset_dict.keys()):
            self.UI_workset_combo.Items.Add(name)
        if self.UI_workset_combo.Items.Count > 0:
            self.UI_workset_combo.SelectedIndex = 0

    # =========================================================================
    # HELPERS
    # =========================================================================
    def _refresh_status_label(self):
        total    = len(self._all_links)
        selected = sum(1 for item in self._all_links if item.IsSelected)
        self.UI_status_label.Text = '{0} link(s) - {1} selected'.format(total, selected)

    def _rebuild_collection(self):
        """
        Refills the ObservableCollection from self._all_links, honoring the
        current search filter. Call this after any change to IsSelected made
        from code (toolbar buttons) so the DataGrid re-renders the checkboxes.
        """
        try:
            needle = (self.UI_txt_search.Text or '').strip().lower()
        except Exception:
            needle = ''

        self._collection.Clear()
        for item in self._all_links:
            if needle:
                hay_name = (item.Name or '').lower()
                hay_path = (item.Path or '').lower()
                if needle not in hay_name and needle not in hay_path:
                    continue
            self._collection.Add(item)

    def _selected_ids(self):
        return [item.Id for item in self._all_links if item.IsSelected]

    def _all_ids(self):
        return [item.Id for item in self._all_links]

    # =========================================================================
    # TOOLBAR HANDLERS
    # =========================================================================
    def _set_link_ticks(self, items, value):
        for item in items:
            item.IsSelected = value
        self._rebuild_collection()
        self._refresh_status_label()

    def UIe_btn_select_all(self, sender, e):
        self._set_link_ticks(list(self._collection), True)

    def UIe_btn_select_none(self, sender, e):
        self._set_link_ticks(list(self._collection), False)

    def UIe_btn_select_missing(self, sender, e):
        for item in list(self._collection):
            item.IsSelected = (item.PathStatus == 'Missing')
        self._rebuild_collection()
        self._refresh_status_label()

    def UIe_btn_reload_all(self, sender, e):
        """Reload every link without requiring any selections."""
        self.result_action = 'reload_all'
        self.result_ids    = self._all_ids()
        self.Close()

    def UIe_btn_export(self, sender, e):
        """Export the full audit table (read-only; script.py writes the file)."""
        self.result_action = 'export'
        self.result_ids    = self._all_ids()
        self.Close()

    def UIe_btn_site_audit(self, sender, e):
        """Site Audit (read-only; script.py runs it once this window is closed)."""
        self.result_action = 'site_audit'
        self.result_ids    = self._all_ids()
        self.Close()

    def UIe_btn_pin_all(self, sender, e):
        """Pin every instance of the selected links (script.py does the write)."""
        self._commit_action('pin')

    def UIe_btn_unpin_all(self, sender, e):
        """Unpin every instance of the selected links (script.py does the write)."""
        self._commit_action('unpin')

    def UIe_search_changed(self, sender, e):
        self._rebuild_collection()

    def UIe_row_check_clicked(self, sender, e):
        """Fired by the CheckBox Click event inside each DataGrid row.
        Keeps the status-bar 'X selected' count in sync when the user manually
        ticks/unticks individual rows instead of using the toolbar buttons."""
        self._refresh_status_label()

    # =========================================================================
    # WORKSET HANDLER
    # =========================================================================
    def UIe_btn_set_workset(self, sender, e):
        ids = self._selected_ids()
        if not ids:
            MessageBox.Show(
                'Tick at least one link first.', 'Link Manager', MessageBoxButton.OK
            )
            return
        selected_name = self.UI_workset_combo.SelectedItem
        if selected_name is None:
            MessageBox.Show(
                'Pick a workset from the dropdown first.', 'Link Manager', MessageBoxButton.OK
            )
            return
        self.result_action       = 'set_workset'
        self.result_ids          = ids
        self.result_workset_name = str(selected_name)
        self.Close()

    # =========================================================================
    # ACTION BUTTONS
    # =========================================================================
    def _commit_action(self, action):
        ids = self._selected_ids()
        if not ids:
            MessageBox.Show(
                'Tick at least one link first.', 'Link Manager', MessageBoxButton.OK
            )
            return
        self.result_action = action
        self.result_ids    = ids
        self.Close()

    def UIe_btn_reload(self, sender, e):
        self._commit_action('reload')

    def UIe_btn_unload(self, sender, e):
        self._commit_action('unload')

    def UIe_btn_remove(self, sender, e):
        self._commit_action('remove')

    def UIe_btn_repath(self, sender, e):
        """Open the Bulk Repath sub-dialog for the ticked links (script.py drives it)."""
        self._commit_action('repath')

    def UIe_btn_apply_levels(self, sender, e):
        """Identifies any rows where Level has been changed and packs them for script.py."""
        changes = {}
        for item in self._all_links:
            if item.Level != item.OriginalLevel:
                # Skip placeholder names
                if item.Level in (u'\u2014', 'Multiple'):
                    continue
                changes[item.Id] = item.Level

        if not changes:
            MessageBox.Show(
                'No level changes detected. Change at least one link level in the table first.',
                'Link Manager',
                MessageBoxButton.OK
            )
            return

        self.result_action        = 'apply_levels'
        self.result_level_changes = changes
        self.Close()

    def UIe_btn_apply_worksets(self, sender, e):
        """Identifies any rows where Workset has been changed in the grid and
        packs them for script.py. Mirrors Apply Levels -- no selection needed,
        the edited cells ARE the selection."""
        changes = {}
        for item in self._all_links:
            if item.Workset != item.OriginalWorkset:
                # Skip placeholder names, and the null a ComboBox writes back
                # if a row's current workset is not in its item list
                if not item.Workset or item.Workset in (u'—', 'Multiple'):
                    continue
                changes[item.Id] = item.Workset

        if not changes:
            MessageBox.Show(
                'No workset changes detected. Change at least one link workset '
                'in the table first.',
                'Link Manager',
                MessageBoxButton.OK
            )
            return

        self.result_action          = 'apply_worksets'
        self.result_workset_changes = changes
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.result_ids    = []
        self.Close()

    # =========================================================================
    # WINDOW CHROME
    # =========================================================================
    # UIe_header_drag, UIe_header_btn_close, UIe_header_btn_minimize,
    # and UIe_header_btn_maximize are inherited from OABaseWindow.
