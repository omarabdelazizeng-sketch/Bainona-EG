# -*- coding: utf-8 -*-
"""WPF Window controller for Family Library (Export and Load).

Modal window pattern: only collects user choices into self.result_action
and self.result_params. No Revit writes inside event handlers.
"""

import os
import sys

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Windows.Forms')

import wpf
from System.Windows import (
    MessageBox,
    MessageBoxButton,
    Thickness,
    VerticalAlignment,
    Visibility,
)
from System.Windows.Controls import (
    CheckBox,
    Orientation,
    StackPanel,
    TextBlock,
    TreeViewItem,
)
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import FontWeights
from System.Windows.Forms import FolderBrowserDialog, DialogResult

from bainona.wpf import OABaseWindow
from bainona.family_library_logic import (
    scan_library_folder,
    filter_library_items,
    load_settings,
    save_settings,
    POLICY_SKIP,
    POLICY_OVERWRITE,
    POLICY_SUFFIX,
)

try:
    from Autodesk.Revit.DB import FilteredElementCollector, Family
    from bainona.ids import id_int
except Exception:
    FilteredElementCollector = None
    Family = None

    def id_int(val):
        return int(val) if val is not None else 0

PATH_XAML = os.path.join(os.path.dirname(__file__), 'FamilyLibraryUI.xaml')


class LibraryRow(object):
    """View model row for the library browser DataGrid."""
    def __init__(self, item, is_selected=False):
        self.item = item
        self.IsSelected = is_selected
        self.FamilyName = item['family_name']
        self.Category = item['category']
        self.Size = item['size_str']
        self.Modified = item['modified_str']
        self.Loaded = item['is_loaded_str']
        self.Path = item['path']


class OA_FamilyLibraryWindow(OABaseWindow):
    """Window controller for exporting and loading loadable families."""

    def __init__(self, doc=None, status_message=None, initial_tab=0):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_FamilyLibraryWindow, self).__init__()

        self.doc = doc
        self.result_action = None
        self.result_params = None

        self._settings = load_settings()
        self._project_families = []
        self._scanned_library_items = []
        self._library_rows = ObservableCollection[LibraryRow]()
        self.UI_grid_library.ItemsSource = self._library_rows

        # Populate settings into controls
        last_export = self._settings.get('last_export_folder', '')
        if last_export:
            self.UI_txt_export_folder.Text = last_export

        subfolders = self._settings.get('category_subfolders', True)
        self.UI_chk_subfolders.IsChecked = bool(subfolders)

        pol = self._settings.get('existing_file_policy', POLICY_SKIP)
        if pol == POLICY_OVERWRITE:
            self.UI_cmb_export_policy.SelectedIndex = 1
        elif pol == POLICY_SUFFIX:
            self.UI_cmb_export_policy.SelectedIndex = 2
        else:
            self.UI_cmb_export_policy.SelectedIndex = 0

        last_lib = self._settings.get('last_library_folder', '')
        if last_lib:
            self.UI_txt_library_folder.Text = last_lib

        # Collect project families and populate export tree
        self._collect_project_families()
        self._populate_export_tree()

        # If library folder exists, scan it immediately
        if last_lib and os.path.isdir(last_lib):
            self._do_scan_library(last_lib)

        # Tab selection
        try:
            self.UI_tabs.SelectedIndex = initial_tab
        except Exception:
            pass
        self._update_action_button()

        if status_message:
            self.UI_status_label.Text = status_message
        else:
            self.UI_status_label.Text = "Ready."

    # =========================================================================
    # PROJECT FAMILIES & EXPORT TREE
    # =========================================================================

    def _collect_project_families(self):
        """Collect all loadable, non-in-place families from the active document."""
        self._project_families = []
        if not self.doc or not FilteredElementCollector or not Family:
            return

        try:
            collector = FilteredElementCollector(self.doc).OfClass(Family)
            for fam in collector:
                try:
                    if fam.IsEditable and not fam.IsInPlace:
                        cat_name = fam.FamilyCategory.Name if fam.FamilyCategory else u'(root)'
                        self._project_families.append({
                            'id': id_int(fam.Id),
                            'name': fam.Name,
                            'category': cat_name,
                        })
                except Exception:
                    pass
        except Exception:
            pass

        self._project_families.sort(key=lambda x: (x['category'].lower(), x['name'].lower()))

    def _populate_export_tree(self):
        """Build the TreeView with categories as root nodes and families as children."""
        self.UI_tree_export.Items.Clear()
        if not self._project_families:
            self.UI_lbl_export_count.Text = "0 / 0 families selected"
            return

        # Group by category
        by_cat = {}
        for fam in self._project_families:
            cat = fam['category']
            if cat not in by_cat:
                by_cat[cat] = []
            by_cat[cat].append(fam)

        for cat_name in sorted(by_cat.keys()):
            fams = by_cat[cat_name]

            cat_item = TreeViewItem()
            cat_sp = StackPanel()
            cat_sp.Orientation = Orientation.Horizontal

            cat_cb = CheckBox()
            cat_cb.VerticalAlignment = VerticalAlignment.Center
            cat_cb.Margin = Thickness(0, 0, 8, 0)
            cat_cb.IsThreeState = True
            cat_cb.IsChecked = True
            cat_cb.Tag = ('cat', cat_name, cat_item)
            cat_cb.Click += self._on_cat_check_clicked

            cat_tb = TextBlock()
            cat_tb.VerticalAlignment = VerticalAlignment.Center
            cat_tb.Text = u"{0} ({1})".format(cat_name, len(fams))
            cat_tb.SetResourceReference(TextBlock.ForegroundProperty, 'TextPrimary')
            cat_tb.FontWeight = FontWeights.Bold

            cat_sp.Children.Add(cat_cb)
            cat_sp.Children.Add(cat_tb)
            cat_item.Header = cat_sp

            for fam in fams:
                fam_item = TreeViewItem()
                fam_sp = StackPanel()
                fam_sp.Orientation = Orientation.Horizontal

                fam_cb = CheckBox()
                fam_cb.VerticalAlignment = VerticalAlignment.Center
                fam_cb.Margin = Thickness(0, 0, 8, 0)
                fam_cb.IsChecked = True
                fam_cb.Tag = ('fam', fam, cat_item)
                fam_cb.Click += self._on_fam_check_clicked

                fam_tb = TextBlock()
                fam_tb.VerticalAlignment = VerticalAlignment.Center
                fam_tb.Text = fam['name']
                fam_tb.SetResourceReference(TextBlock.ForegroundProperty, 'TextPrimary')

                fam_sp.Children.Add(fam_cb)
                fam_sp.Children.Add(fam_tb)
                fam_item.Header = fam_sp
                cat_item.Items.Add(fam_item)

            cat_item.IsExpanded = False
            self.UI_tree_export.Items.Add(cat_item)

        self._update_export_count()

    def _on_cat_check_clicked(self, sender, e):
        """When category checkbox is clicked, set all its child family checkboxes."""
        new_val = sender.IsChecked
        if new_val is None:
            new_val = False
            sender.IsChecked = False

        _, _, cat_item = sender.Tag
        for idx in range(cat_item.Items.Count):
            child_item = cat_item.Items[idx]
            child_cb = child_item.Header.Children[0]
            child_cb.IsChecked = new_val

        self._update_export_count()

    def _on_fam_check_clicked(self, sender, e):
        """When family checkbox is clicked, update parent category tri-state."""
        _, _, cat_item = sender.Tag
        cat_cb = cat_item.Header.Children[0]

        total = cat_item.Items.Count
        checked_count = 0
        for idx in range(total):
            child_item = cat_item.Items[idx]
            child_cb = child_item.Header.Children[0]
            if child_cb.IsChecked:
                checked_count += 1

        if checked_count == 0:
            cat_cb.IsChecked = False
        elif checked_count == total:
            cat_cb.IsChecked = True
        else:
            cat_cb.IsChecked = None

        self._update_export_count()

    def _update_export_count(self):
        """Update export selection label: N / M families selected."""
        total = len(self._project_families)
        selected = len(self._get_checked_export_families())
        self.UI_lbl_export_count.Text = u"{0} / {1} families selected".format(selected, total)

    def _get_checked_export_families(self):
        """Return list of checked family dicts from the tree."""
        result = []
        for c_idx in range(self.UI_tree_export.Items.Count):
            cat_item = self.UI_tree_export.Items[c_idx]
            for f_idx in range(cat_item.Items.Count):
                fam_item = cat_item.Items[f_idx]
                fam_cb = fam_item.Header.Children[0]
                if fam_cb.IsChecked:
                    fam_data = fam_cb.Tag[1]
                    result.append(fam_data)
        return result

    def UIe_export_search_changed(self, sender, e):
        """Filter the Export TreeView by search query."""
        query = self.UI_txt_export_search.Text.strip().lower()

        for c_idx in range(self.UI_tree_export.Items.Count):
            cat_item = self.UI_tree_export.Items[c_idx]
            cat_name = cat_item.Header.Children[0].Tag[1]
            cat_match = bool(query and query in cat_name.lower())

            any_child_visible = False
            for f_idx in range(cat_item.Items.Count):
                fam_item = cat_item.Items[f_idx]
                fam_data = fam_item.Header.Children[0].Tag[1]
                fam_name = fam_data['name'].lower()

                if not query or cat_match or (query in fam_name):
                    fam_item.Visibility = Visibility.Visible
                    any_child_visible = True
                else:
                    fam_item.Visibility = Visibility.Collapsed

            if not query:
                cat_item.Visibility = Visibility.Visible
                cat_item.IsExpanded = False
            elif any_child_visible:
                cat_item.Visibility = Visibility.Visible
                cat_item.IsExpanded = True
            else:
                cat_item.Visibility = Visibility.Collapsed

    def UIe_btn_export_sel_all(self, sender, e):
        """Check all families in the Export TreeView."""
        for c_idx in range(self.UI_tree_export.Items.Count):
            cat_item = self.UI_tree_export.Items[c_idx]
            cat_cb = cat_item.Header.Children[0]
            cat_cb.IsChecked = True
            for f_idx in range(cat_item.Items.Count):
                fam_item = cat_item.Items[f_idx]
                fam_cb = fam_item.Header.Children[0]
                fam_cb.IsChecked = True
        self._update_export_count()

    def UIe_btn_export_sel_none(self, sender, e):
        """Uncheck all families in the Export TreeView."""
        for c_idx in range(self.UI_tree_export.Items.Count):
            cat_item = self.UI_tree_export.Items[c_idx]
            cat_cb = cat_item.Header.Children[0]
            cat_cb.IsChecked = False
            for f_idx in range(cat_item.Items.Count):
                fam_item = cat_item.Items[f_idx]
                fam_cb = fam_item.Header.Children[0]
                fam_cb.IsChecked = False
        self._update_export_count()

    def UIe_btn_browse_export(self, sender, e):
        """Open FolderBrowserDialog for the target export folder."""
        dlg = FolderBrowserDialog()
        dlg.Description = 'Select target folder for family export'
        current = self.UI_txt_export_folder.Text.strip()
        if current and os.path.isdir(current):
            dlg.SelectedPath = current

        if dlg.ShowDialog() == DialogResult.OK:
            self.UI_txt_export_folder.Text = dlg.SelectedPath
            self._settings['last_export_folder'] = dlg.SelectedPath
            save_settings(self._settings)

    # =========================================================================
    # LIBRARY BROWSER (LOAD)
    # =========================================================================

    def UIe_btn_browse_library(self, sender, e):
        """Open FolderBrowserDialog for library folder and scan."""
        dlg = FolderBrowserDialog()
        dlg.Description = 'Select library folder to browse'
        current = self.UI_txt_library_folder.Text.strip()
        if current and os.path.isdir(current):
            dlg.SelectedPath = current

        if dlg.ShowDialog() == DialogResult.OK:
            self.UI_txt_library_folder.Text = dlg.SelectedPath
            self._settings['last_library_folder'] = dlg.SelectedPath
            save_settings(self._settings)
            self._do_scan_library(dlg.SelectedPath)

    def UIe_btn_scan_library(self, sender, e):
        """Rescan the library folder in UI_txt_library_folder."""
        path = self.UI_txt_library_folder.Text.strip()
        if not path or not os.path.isdir(path):
            MessageBox.Show("Please select a valid existing folder to scan.", "Bainona", MessageBoxButton.OK)
            return
        self._do_scan_library(path)

    def _do_scan_library(self, folder_path):
        """Scan library folder and populate categories combo and grid."""
        loaded_names = [f['name'] for f in self._project_families]
        self._scanned_library_items = scan_library_folder(folder_path, loaded_family_names=loaded_names)

        # Populate Category ComboBox
        self.UI_cmb_library_cat.Items.Clear()
        self.UI_cmb_library_cat.Items.Add(u'(All)')

        cats = sorted(set(it['category'] for it in self._scanned_library_items))
        for c in cats:
            self.UI_cmb_library_cat.Items.Add(c)
        self.UI_cmb_library_cat.SelectedIndex = 0

        self._apply_library_filter()

    def _apply_library_filter(self):
        """Filter scanned library items by category and search text."""
        cat = None
        if self.UI_cmb_library_cat.SelectedItem:
            cat = str(self.UI_cmb_library_cat.SelectedItem)

        query = self.UI_txt_library_search.Text.strip()
        filtered = filter_library_items(self._scanned_library_items, query=query, category=cat)

        self._library_rows.Clear()
        for item in filtered:
            self._library_rows.Add(LibraryRow(item, is_selected=False))

        self._update_library_count()

    def UIe_library_cat_changed(self, sender, e):
        self._apply_library_filter()

    def UIe_library_search_changed(self, sender, e):
        self._apply_library_filter()

    def UIe_lib_row_check_clicked(self, sender, e):
        self._update_library_count()

    def _update_library_count(self):
        total = len(self._library_rows)
        selected = sum(1 for r in self._library_rows if r.IsSelected)
        self.UI_lbl_library_count.Text = u"{0} / {1} families selected".format(selected, total)

    def UIe_btn_lib_sel_all(self, sender, e):
        for r in self._library_rows:
            r.IsSelected = True
        self.UI_grid_library.Items.Refresh()
        self._update_library_count()

    def UIe_btn_lib_sel_none(self, sender, e):
        for r in self._library_rows:
            r.IsSelected = False
        self.UI_grid_library.Items.Refresh()
        self._update_library_count()

    # =========================================================================
    # TAB & ACTION DISPATCH
    # =========================================================================

    def _update_action_button(self):
        if self.UI_tabs.SelectedIndex == 0:
            self.UI_btn_action.Content = "Export Families"
        else:
            self.UI_btn_action.Content = "Load Selected"

    def UIe_tab_changed(self, sender, e):
        # Inner ComboBox SelectionChanged events bubble up to the TabControl, and
        # XAML SelectedIndex fires them inside LoadComponent before UI_tabs exists.
        if not hasattr(self, 'UI_tabs') or not hasattr(self, 'UI_btn_action'):
            return
        if e is not None and getattr(e, 'OriginalSource', None) is not self.UI_tabs:
            return
        self._update_action_button()

    def UIe_btn_action(self, sender, e):
        """Handle primary action (Export or Load) depending on active tab."""
        if self.UI_tabs.SelectedIndex == 0:
            # Export tab
            folder = self.UI_txt_export_folder.Text.strip()
            if not folder:
                MessageBox.Show("Please select a target export folder.", "Bainona", MessageBoxButton.OK)
                return

            checked_fams = self._get_checked_export_families()
            if not checked_fams:
                MessageBox.Show("Please select at least one family to export.", "Bainona", MessageBoxButton.OK)
                return

            subfolders = bool(self.UI_chk_subfolders.IsChecked)
            policy_idx = self.UI_cmb_export_policy.SelectedIndex
            if policy_idx == 1:
                policy = POLICY_OVERWRITE
            elif policy_idx == 2:
                policy = POLICY_SUFFIX
            else:
                policy = POLICY_SKIP

            # Persist choices
            self._settings['last_export_folder'] = folder
            self._settings['category_subfolders'] = subfolders
            self._settings['existing_file_policy'] = policy
            save_settings(self._settings)

            self.result_action = 'export'
            self.result_params = {
                'target_folder': folder,
                'use_subfolders': subfolders,
                'policy': policy,
                'family_ids': [f['id'] for f in checked_fams],
            }
            self.Close()

        else:
            # Load tab
            checked_rows = [r for r in self._library_rows if r.IsSelected]
            if not checked_rows:
                MessageBox.Show("Please select at least one family from the library to load.", "Bainona", MessageBoxButton.OK)
                return

            self.result_action = 'load'
            self.result_params = {
                'rfa_paths': [r.Path for r in checked_rows]
            }
            self.Close()

    def UIe_btn_back_reloader(self, sender, e):
        """Switch back to the main Family Reloader window."""
        self.result_action = 'back_to_reloader'
        self.result_params = None
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.result_params = None
        self.Close()
