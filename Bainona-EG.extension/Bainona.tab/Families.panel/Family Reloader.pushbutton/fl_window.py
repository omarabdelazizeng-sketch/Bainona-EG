# -*- coding: utf-8 -*-
"""WPF Window controller for Family Library (Export and Load).

Modal window pattern: only collects user choices into self.result_action
and self.result_params. No Revit writes inside event handlers.
"""

import os
import re
import sys

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Windows.Forms')

import wpf
from System.Windows import (
    MessageBox,
    MessageBoxButton,
    MessageBoxResult,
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
from bainona.grid_ticks import enable_range_tick
from bainona.family_library_logic import (
    scan_library_folder,
    filter_library_items,
    load_settings,
    save_settings,
    POLICY_SKIP,
    POLICY_OVERWRITE,
    POLICY_SUFFIX,
)
from bainona.family_health_logic import (
    evaluate_families_health,
    filter_health_families,
    export_health_report_to_excel,
)
from bainona.family_thumbnail_logic import (
    MODE_COPY,
    MODE_OVERWRITE,
    DEFAULT_PREFERRED_VIEW,
    STYLE_SHADED,
    STYLE_REALISTIC,
    STYLE_HIDDEN_LINE,
    STYLE_CONSISTENT_COLORS,
    DETAIL_FINE,
    DETAIL_MEDIUM,
    DETAIL_COARSE,
    scan_thumbnail_folder,
    filter_thumbnail_items,
    load_settings as load_thumb_settings,
    save_settings as save_thumb_settings,
)
from bainona.family_health_collector import (
    collect_project_families_health,
)

try:
    from Microsoft.Win32 import SaveFileDialog
except Exception:
    SaveFileDialog = None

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


class HealthRow(object):
    """View model row for the Health DataGrid."""
    def __init__(self, item, is_selected=False):
        self.item = item
        self.IsSelected = is_selected
        self.Id = item.get('id', 0)
        self.FamilyName = item.get('name', u'')
        self.Category = item.get('category', u'')
        self.TypeCount = item.get('type_count', 0)
        self.UnusedTypeCount = item.get('unused_type_count', 0)
        self.InstanceCount = item.get('instance_count', 0)
        self.InPlaceStr = "Yes" if item.get('is_in_place', False) else "No"
        self.SharedStr = "Yes" if item.get('is_shared', False) else "No"
        self.HostKind = item.get('host_kind', 'none')
        self.FindingsText = item.get('findings_text', u'')
        self.HasProblems = item.get('has_problems', False)


class ThumbnailRow(object):
    """View model row for the thumbnails browser DataGrid."""
    def __init__(self, item, is_selected=True):
        self.item = item
        self.IsSelected = is_selected
        self.FamilyName = item['family_name']
        self.RelPath = item.get('rel_path', item['family_name'] + '.rfa')
        self.Size = item.get('size_str', '0 B')
        self.Modified = item.get('modified_str', '')
        self.Status = item.get('status_str', 'Ready')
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
        enable_range_tick(self.UI_grid_library, lambda row: row.IsSelected,
                          self._set_library_ticks, tick_column=0)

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

        # Health state
        self._health_families = []
        self._health_summary = {}
        self._active_health_check = None
        self._health_rows = ObservableCollection[HealthRow]()
        self.UI_grid_health.ItemsSource = self._health_rows
        enable_range_tick(self.UI_grid_health, lambda row: row.IsSelected,
                          self._set_health_ticks, tick_column=0)

        # Collect and evaluate health families
        self._init_health_data()

        # Thumbnail state & settings
        self._thumb_settings = load_thumb_settings()
        self._scanned_thumb_items = []
        self._thumbnail_rows = ObservableCollection[ThumbnailRow]()
        self.UI_grid_thumb.ItemsSource = self._thumbnail_rows
        enable_range_tick(self.UI_grid_thumb, lambda row: row.IsSelected,
                          self._set_thumbnail_ticks, tick_column=0)

        thumb_src = self._thumb_settings.get('source_folder', '')
        if thumb_src:
            self.UI_txt_thumb_source.Text = thumb_src

        thumb_sub = self._thumb_settings.get('include_subfolders', True)
        self.UI_chk_thumb_subfolders.IsChecked = bool(thumb_sub)

        thumb_mode = self._thumb_settings.get('mode', MODE_COPY)
        if thumb_mode == MODE_OVERWRITE:
            self.UI_rad_thumb_overwrite.IsChecked = True
            self.UI_rad_thumb_copy.IsChecked = False
            self.UI_pnl_thumb_output.Visibility = Visibility.Collapsed
        else:
            self.UI_rad_thumb_copy.IsChecked = True
            self.UI_rad_thumb_overwrite.IsChecked = False
            self.UI_pnl_thumb_output.Visibility = Visibility.Visible

        thumb_out = self._thumb_settings.get('output_folder', '')
        if thumb_out:
            self.UI_txt_thumb_output.Text = thumb_out

        thumb_view = self._thumb_settings.get('preferred_view_name', DEFAULT_PREFERRED_VIEW)
        self.UI_txt_thumb_view_name.Text = thumb_view

        thumb_style = self._thumb_settings.get('visual_style', STYLE_SHADED)
        style_map = {STYLE_SHADED: 0, STYLE_REALISTIC: 1, STYLE_HIDDEN_LINE: 2, STYLE_CONSISTENT_COLORS: 3}
        self.UI_cmb_thumb_visual_style.SelectedIndex = style_map.get(thumb_style, 0)

        thumb_lvl = self._thumb_settings.get('detail_level', DETAIL_FINE)
        lvl_map = {DETAIL_FINE: 0, DETAIL_MEDIUM: 1, DETAIL_COARSE: 2}
        self.UI_cmb_thumb_detail_level.SelectedIndex = lvl_map.get(thumb_lvl, 0)

        self.UI_chk_thumb_fit_view.IsChecked = bool(self._thumb_settings.get('fit_view', True))
        self.UI_chk_thumb_hide_annotations.IsChecked = bool(self._thumb_settings.get('hide_annotations_and_ref_planes', True))

        if thumb_src and os.path.isdir(thumb_src):
            self._do_scan_thumbnails(thumb_src)

        # Tab selection
        try:
            self.UI_tabs.SelectedIndex = initial_tab
        except Exception:
            pass
        self._update_action_button()

        if self._health_error:
            self.UI_status_label.Text = self._health_error
        elif status_message:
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

    def _set_library_ticks(self, items, value):
        for row in items:
            row.IsSelected = value
        self.UI_grid_library.Items.Refresh()
        self._update_library_count()

    def UIe_btn_lib_sel_all(self, sender, e):
        self._set_library_ticks(list(self._library_rows), True)

    def UIe_btn_lib_sel_none(self, sender, e):
        self._set_library_ticks(list(self._library_rows), False)

    # =========================================================================
    # FAMILY HEALTH
    # =========================================================================

    def _init_health_data(self):
        """Collect all families for health inspection and run checks.

        A collection failure must not produce a report (0 instances would mark
        every family as a purge candidate) and must not break the other tabs:
        show the error and leave the Health tab empty."""
        try:
            families = collect_project_families_health(self.doc)
        except Exception as ex:
            self._health_error = u'Family Health could not read the model: {0}'.format(ex)
            families = []
        else:
            self._health_error = None
        self._health_families, self._health_summary = evaluate_families_health(families)
        self._populate_health_ui()
        if self._health_error:
            self.UI_status_label.Text = self._health_error

    def _populate_health_ui(self):
        """Populate health summary strip and categories."""
        by_chk = self._health_summary.get('by_check', {})
        total = self._health_summary.get('total_families', 0)
        probs = self._health_summary.get('families_with_problems', 0)

        self.UI_btn_health_stat_all.Content = u"All ({0})".format(total)
        self.UI_btn_health_stat_problems.Content = u"Issues ({0})".format(probs)

        self.UI_btn_health_stat_no_inst.ToolTip = (
            u'Families with no placed instances; purge candidates require Revit unused-element confirmation.')
        self.UI_btn_health_stat_no_inst.Content = u"No Instances ({0})".format(by_chk.get('no_instances', 0))
        self.UI_btn_health_stat_unused_types.Content = u"Unused Types ({0})".format(by_chk.get('unused_types', 0))
        self.UI_btn_health_stat_in_place.Content = u"In-Place ({0})".format(by_chk.get('in_place', 0))
        self.UI_btn_health_stat_many_types.Content = u"Many Types ({0})".format(by_chk.get('many_types', 0))
        self.UI_btn_health_stat_dup_names.Content = u"Duplicates ({0})".format(by_chk.get('duplicate_name', 0))
        self.UI_btn_health_stat_invalid_chars.Content = u"Invalid Chars ({0})".format(by_chk.get('name_characters', 0))
        self.UI_btn_health_stat_name_type.Content = u"Name = Type ({0})".format(by_chk.get('name_matches_type', 0))

        # Categories
        self.UI_cmb_health_cat.Items.Clear()
        self.UI_cmb_health_cat.Items.Add(u'(All)')
        cats = sorted(set(f.get('category', u'') for f in self._health_families))
        for c in cats:
            self.UI_cmb_health_cat.Items.Add(c)
        self.UI_cmb_health_cat.SelectedIndex = 0

        self._apply_health_filter()

    def _apply_health_filter(self):
        """Filter health families by category, search text, problems toggle, and active check."""
        cat = None
        if self.UI_cmb_health_cat.SelectedItem:
            cat = str(self.UI_cmb_health_cat.SelectedItem)

        query = self.UI_txt_health_search.Text.strip()
        prob_only = bool(self.UI_chk_health_problems.IsChecked)

        filtered = filter_health_families(
            self._health_families,
            query=query,
            category=cat,
            problems_only=prob_only,
            active_check=self._active_health_check
        )

        self._health_rows.Clear()
        for fam in filtered:
            self._health_rows.Add(HealthRow(fam, is_selected=False))

        self._update_health_count()

    def _update_health_count(self):
        total = len(self._health_families)
        showing = len(self._health_rows)
        selected = sum(1 for r in self._health_rows if r.IsSelected)
        self.UI_lbl_health_count.Text = u"{0} / {1} families selected".format(selected, total)

    def UIe_health_stat_click(self, sender, e):
        """Filter grid by clicking a summary metric badge."""
        tag = sender.Tag
        if tag == 'all':
            self._active_health_check = None
            self.UI_chk_health_problems.IsChecked = False
        elif tag == 'problems':
            self._active_health_check = None
            self.UI_chk_health_problems.IsChecked = True
        else:
            # Toggle check filter
            if self._active_health_check == tag:
                self._active_health_check = None
            else:
                self._active_health_check = tag

        self._apply_health_filter()

    def UIe_health_cat_changed(self, sender, e):
        self._apply_health_filter()

    def UIe_health_search_changed(self, sender, e):
        self._apply_health_filter()

    def UIe_health_problems_clicked(self, sender, e):
        self._apply_health_filter()

    def UIe_health_row_check_clicked(self, sender, e):
        self._update_health_count()

    def _set_health_ticks(self, items, value):
        for row in items:
            row.IsSelected = value
        self.UI_grid_health.Items.Refresh()
        self._update_health_count()

    def UIe_btn_health_sel_all(self, sender, e):
        self._set_health_ticks(list(self._health_rows), True)

    def UIe_btn_health_sel_none(self, sender, e):
        self._set_health_ticks(list(self._health_rows), False)

    def UIe_btn_health_export_excel(self, sender, e):
        """Export family health report to Excel via SaveFileDialog."""
        from Microsoft.Win32 import SaveFileDialog
        import datetime

        dlg = SaveFileDialog()
        dlg.Title = 'Export Family Health Report'
        dlg.Filter = 'Excel Workbook (*.xlsx)|*.xlsx'
        date_str = datetime.date.today().strftime('%Y-%m-%d')
        proj_name = 'Active Project'
        try:
            if self.doc:
                proj_name = self.doc.Title
        except Exception:
            pass
        clean_name = re.sub(r'[\/:*?"<>|]', '_', proj_name)
        dlg.FileName = u"{0} Family Health {1}.xlsx".format(clean_name, date_str)

        if dlg.ShowDialog():
            export_health_report_to_excel(
                dlg.FileName,
                self._health_families,
                self._health_summary,
                project_name=proj_name
            )
            self.UI_status_label.Text = u"Exported health report: {0}".format(os.path.basename(dlg.FileName))
            MessageBox.Show(
                u"Family Health report exported successfully to:\n{0}".format(dlg.FileName),
                "Bainona",
                MessageBoxButton.OK
            )

    def UIe_btn_health_select_instances(self, sender, e):
        """Select instances of ticked families in the project."""
        self._trigger_select_instances()

    def _trigger_select_instances(self):
        checked_rows = [r for r in self._health_rows if r.IsSelected]
        if not checked_rows:
            MessageBox.Show(
                "Please select at least one family in the list to select its instances.",
                "Bainona",
                MessageBoxButton.OK
            )
            return

        self.result_action = 'select_instances'
        self.result_params = {
            'family_ids': [r.Id for r in checked_rows]
        }
        self.Close()

    # =========================================================================
    # TAB & ACTION DISPATCH
    # =========================================================================

    def _update_action_button(self):
        if self.UI_tabs.SelectedIndex == 0:
            self.UI_btn_action.Content = "Export Families"
        elif self.UI_tabs.SelectedIndex == 1:
            self.UI_btn_action.Content = "Load Selected"
        elif self.UI_tabs.SelectedIndex == 2:
            self.UI_btn_action.Content = "Select Instances"
        elif self.UI_tabs.SelectedIndex == 3:
            self.UI_btn_action.Content = "Set Thumbnails"

    def UIe_tab_changed(self, sender, e):
        # Inner ComboBox SelectionChanged events bubble up to the TabControl, and
        # XAML SelectedIndex fires them inside LoadComponent before UI_tabs exists.
        if not hasattr(self, 'UI_tabs') or not hasattr(self, 'UI_btn_action'):
            return
        if e is not None and getattr(e, 'OriginalSource', None) is not self.UI_tabs:
            return
        self._update_action_button()

    # =========================================================================
    # THUMBNAIL TAB LOGIC & EVENT HANDLERS
    # =========================================================================

    def _do_scan_thumbnails(self, folder_path):
        """Scan source folder for .rfa families and populate thumbnails grid."""
        include_subs = bool(self.UI_chk_thumb_subfolders.IsChecked)
        self._scanned_thumb_items = scan_thumbnail_folder(folder_path, include_subfolders=include_subs)
        self._rebuild_thumbnail_collection()

    def _rebuild_thumbnail_collection(self):
        """Filter scanned items and repopulate the thumbnail ObservableCollection."""
        query = self.UI_txt_thumb_search.Text.strip() if hasattr(self, 'UI_txt_thumb_search') else ''
        filtered = filter_thumbnail_items(self._scanned_thumb_items, query=query)

        self._thumbnail_rows.Clear()
        for item in filtered:
            self._thumbnail_rows.Add(ThumbnailRow(item, is_selected=True))

        self._update_thumbnail_count()

    def _update_thumbnail_count(self):
        """Update the count label for selected thumbnail families."""
        total = self._thumbnail_rows.Count
        checked = sum(1 for r in self._thumbnail_rows if r.IsSelected)
        self.UI_lbl_thumb_count.Text = u"{0} / {1} families selected".format(checked, total)

    def UIe_btn_browse_thumb_source(self, sender, e):
        """Browse for a source folder containing family files."""
        dlg = FolderBrowserDialog()
        dlg.Description = "Select Source Folder for Families"
        cur = self.UI_txt_thumb_source.Text.strip()
        if cur and os.path.isdir(cur):
            dlg.SelectedPath = cur
        if dlg.ShowDialog() == DialogResult.OK:
            chosen = dlg.SelectedPath
            self.UI_txt_thumb_source.Text = chosen
            self._thumb_settings['source_folder'] = chosen
            save_thumb_settings(self._thumb_settings)
            self._do_scan_thumbnails(chosen)

    def UIe_btn_scan_thumb_source(self, sender, e):
        """Rescan the current source folder."""
        folder = self.UI_txt_thumb_source.Text.strip()
        if folder and os.path.isdir(folder):
            self._do_scan_thumbnails(folder)
        else:
            MessageBox.Show("Please enter or browse to a valid source folder.", "Bainona", MessageBoxButton.OK)

    def UIe_thumb_subfolders_clicked(self, sender, e):
        """Toggle subfolder scanning and rescan."""
        folder = self.UI_txt_thumb_source.Text.strip()
        if folder and os.path.isdir(folder):
            self._do_scan_thumbnails(folder)

    def UIe_thumb_search_changed(self, sender, e):
        """Filter thumbnail grid in real-time."""
        self._rebuild_thumbnail_collection()

    def _set_thumbnail_ticks(self, items, value):
        for row in items:
            row.IsSelected = value
        self._rebuild_thumbnail_rows_selection()

    def UIe_btn_thumb_sel_all(self, sender, e):
        self._set_thumbnail_ticks(list(self._thumbnail_rows), True)

    def UIe_btn_thumb_sel_none(self, sender, e):
        self._set_thumbnail_ticks(list(self._thumbnail_rows), False)

    def _rebuild_thumbnail_rows_selection(self):
        items = list(self._thumbnail_rows)
        self._thumbnail_rows.Clear()
        for item in items:
            self._thumbnail_rows.Add(item)
        self._update_thumbnail_count()

    def UIe_thumb_row_check_clicked(self, sender, e):
        """Checkbox in row clicked."""
        self._update_thumbnail_count()

    def UIe_rad_thumb_mode_changed(self, sender, e):
        """Switch between Copy mode and Overwrite mode."""
        is_copy = bool(self.UI_rad_thumb_copy.IsChecked)
        self.UI_pnl_thumb_output.Visibility = Visibility.Visible if is_copy else Visibility.Collapsed

    def UIe_btn_browse_thumb_output(self, sender, e):
        """Browse for an output folder in Copy mode."""
        dlg = FolderBrowserDialog()
        dlg.Description = "Select Output Folder for Thumbnails"
        cur = self.UI_txt_thumb_output.Text.strip()
        if cur and os.path.isdir(cur):
            dlg.SelectedPath = cur
        if dlg.ShowDialog() == DialogResult.OK:
            chosen = dlg.SelectedPath
            self.UI_txt_thumb_output.Text = chosen
            self._thumb_settings['output_folder'] = chosen
            save_thumb_settings(self._thumb_settings)

    def UIe_btn_action(self, sender, e):
        """Handle primary action depending on active tab."""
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

        elif self.UI_tabs.SelectedIndex == 1:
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

        elif self.UI_tabs.SelectedIndex == 2:
            # Health tab
            self._trigger_select_instances()

        elif self.UI_tabs.SelectedIndex == 3:
            # Thumbnails tab
            source_folder = self.UI_txt_thumb_source.Text.strip()
            if not source_folder or not os.path.isdir(source_folder):
                MessageBox.Show("Please select a valid source folder containing family files (.rfa).", "Bainona", MessageBoxButton.OK)
                return

            checked_rows = [r for r in self._thumbnail_rows if r.IsSelected]
            if not checked_rows:
                MessageBox.Show("Please select at least one family file to set thumbnails.", "Bainona", MessageBoxButton.OK)
                return

            is_overwrite = bool(self.UI_rad_thumb_overwrite.IsChecked)
            mode = MODE_OVERWRITE if is_overwrite else MODE_COPY

            output_folder = self.UI_txt_thumb_output.Text.strip() if not is_overwrite else ''
            if mode == MODE_COPY:
                if not output_folder:
                    MessageBox.Show("Please select an output folder for saving thumbnail copies.", "Bainona", MessageBoxButton.OK)
                    return
            else:
                msg = (
                    "You have selected 'Overwrite originals'.\n\n"
                    "Each original family file will be backed up to a timestamped backup folder before being modified.\n\n"
                    "Do you want to proceed with overwriting?"
                )
                res = MessageBox.Show(msg, "Bainona -- Overwrite Confirmation", MessageBoxButton.YesNo)
                if res != MessageBoxResult.Yes:
                    return

            view_name = self.UI_txt_thumb_view_name.Text.strip() or DEFAULT_PREFERRED_VIEW
            style_idx = self.UI_cmb_thumb_visual_style.SelectedIndex
            styles = [STYLE_SHADED, STYLE_REALISTIC, STYLE_HIDDEN_LINE, STYLE_CONSISTENT_COLORS]
            visual_style = styles[style_idx] if 0 <= style_idx < len(styles) else STYLE_SHADED

            lvl_idx = self.UI_cmb_thumb_detail_level.SelectedIndex
            levels = [DETAIL_FINE, DETAIL_MEDIUM, DETAIL_COARSE]
            detail_level = levels[lvl_idx] if 0 <= lvl_idx < len(levels) else DETAIL_FINE

            fit_view = bool(self.UI_chk_thumb_fit_view.IsChecked)
            hide_ann = bool(self.UI_chk_thumb_hide_annotations.IsChecked)
            include_subs = bool(self.UI_chk_thumb_subfolders.IsChecked)

            # Persist choices
            self._thumb_settings['source_folder'] = source_folder
            self._thumb_settings['include_subfolders'] = include_subs
            self._thumb_settings['mode'] = mode
            self._thumb_settings['output_folder'] = output_folder
            self._thumb_settings['preferred_view_name'] = view_name
            self._thumb_settings['visual_style'] = visual_style
            self._thumb_settings['detail_level'] = detail_level
            self._thumb_settings['fit_view'] = fit_view
            self._thumb_settings['hide_annotations_and_ref_planes'] = hide_ann
            save_thumb_settings(self._thumb_settings)

            self.result_action = 'thumbnails'
            self.result_params = {
                'source_folder': source_folder,
                'rfa_paths': [r.Path for r in checked_rows],
                'mode': mode,
                'output_folder': output_folder,
                'preferred_view_name': view_name,
                'visual_style': visual_style,
                'detail_level': detail_level,
                'fit_view': fit_view,
                'hide_annotations_and_ref_planes': hide_ann,
                'include_subfolders': include_subs,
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
