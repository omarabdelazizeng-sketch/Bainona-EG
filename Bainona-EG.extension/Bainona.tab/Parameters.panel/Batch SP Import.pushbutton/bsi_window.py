# -*- coding: utf-8 -*-
# Batch SP Import -- WPF wizard window (data collection only, no Revit writes).
# Author: Omar Abdelaziz

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

import wpf
from System import Uri, UriKind
from System.Windows import (Window, WindowState, MessageBox, MessageBoxButton,
                            ResourceDictionary, Visibility)
from System.Windows.Input import MouseButtonState
from System.Collections.ObjectModel import ObservableCollection
from System.Collections.Generic import List as NetList
from Microsoft.Win32 import OpenFileDialog
from System.Windows.Forms import FolderBrowserDialog, DialogResult

PATH_XAML = os.path.join(os.path.dirname(__file__), 'BatchSPImportUI.xaml')

BINDING_OPTIONS = ['Instance', 'Type']

# Fixed roster of mapping groups exposed in Step 2. A parameter belongs to
# exactly one of these; Step 3 then assigns categories per group.
AVAILABLE_MAPPING_GROUPS = ['Group 1', 'Group 2', 'Group 3', 'Group 4', 'Group 5']
DEFAULT_MAPPING_GROUP    = AVAILABLE_MAPPING_GROUPS[0]


# =============================================================================
# DATA CLASSES (plain Python objects -- IronPython INPC is unreliable)
# =============================================================================

class ProjectItem(object):
    def __init__(self, path):
        self.Path       = path
        self.Name       = os.path.basename(path)
        self.IsSelected = True
        # Status string + IsReady flag drive row colouring + Next-button gate.
        self.Status     = 'Ready'
        self.IsReady    = True

    def evaluate(self):
        """Pre-flight check: read-only / family / missing. Pure path inspection
        so no Revit open happens here."""
        if not os.path.isfile(self.Path):
            self.Status, self.IsReady = 'Missing', False
            return
        ext = os.path.splitext(self.Path)[1].lower()
        if ext == '.rfa':
            self.Status, self.IsReady = 'Family doc', False
            return
        if not os.access(self.Path, os.W_OK):
            self.Status, self.IsReady = 'Read-only', False
            return
        self.Status, self.IsReady = 'Ready', True


class ParameterItem(object):
    """One row in the Step 2 parameter grid.

    AvailableUIGroups / AvailableBindings are exposed as plain Python lists --
    WPF accepts those as ItemsSource via the IronPython interop layer.
    """
    def __init__(self, definition, available_ui_groups):
        self.Definition        = definition
        self.GroupName         = definition.OwnerGroup.Name
        self.Name              = definition.Name
        self.DisplayName       = '[{0}] {1}'.format(self.GroupName, self.Name)
        self.IsSelected        = True
        # Per-row overrides (will be seeded with Step 3 defaults later)
        self.AvailableUIGroups = available_ui_groups   # list[str]
        self.AvailableBindings = list(BINDING_OPTIONS)
        self.UIGroupLabel      = available_ui_groups[0] if available_ui_groups else None
        self.BindingType       = BINDING_OPTIONS[0]
        self.MappingGroup      = DEFAULT_MAPPING_GROUP
        self.AvailableMappingGroups = list(AVAILABLE_MAPPING_GROUPS)


class MappingGroupItem(object):
    """A bucket of categories. Each selected parameter in Step 2 names one of
    these; Step 3 lets the user pick categories per bucket.

    SelectedCategoryIds is a set of Revit Category.Id.IntegerValue so the
    membership test is cheap regardless of how categories get re-collected.
    """
    def __init__(self, name):
        self.Name                = name
        self.SelectedCategoryIds = set()


class CategoryItem(object):
    def __init__(self, category):
        self.Category   = category
        self.Name       = category.Name
        self.IsSelected = False


# =============================================================================
# WINDOW
# =============================================================================

class OA_BatchSPImportWindow(Window):
    """
    Three-step wizard. No Revit writes happen here -- button handlers stash
    choices into self.result_* and close. script.py does all Revit work after
    ShowDialog() returns.
    """

    def __init__(self, app, all_categories, group_options):
        """
        app             : __revit__.Application
        all_categories  : sorted list of Category objects from the active doc
        group_options   : {label_str: ForgeTypeId}
        """
        wpf.LoadComponent(self, PATH_XAML)

        # Merge shared style dictionary (lib/OAStyles.xaml)
        style_path = os.path.abspath(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'lib', 'OAStyles.xaml'))
        if os.path.exists(style_path):
            res_dict = ResourceDictionary()
            res_dict.Source = Uri(style_path, UriKind.Absolute)
            self.Resources.MergedDictionaries.Add(res_dict)

        # ----- results consumed by script.py after ShowDialog() returns -----
        # result_action       : 'run' | None
        # result_rvt_files    : list[str] paths (only Ready + Selected files)
        # result_sp_file      : str path
        # result_param_specs  : list[dict] {definition, ui_group_id,
        #                       ui_group_name, binding_type, mapping_group,
        #                       categories: list[Category]}
        self.result_action      = None
        self.result_rvt_files   = []
        self.result_sp_file     = None
        self.result_param_specs = []

        # ----- state -----
        self._app             = app
        self._group_options   = group_options                   # {label: ForgeTypeId}
        self._group_labels    = sorted(group_options.keys())    # list[str]
        self._projects        = []                              # list[ProjectItem]
        self._all_params      = []                              # list[ParameterItem]
        self._all_cats        = [CategoryItem(c) for c in all_categories]
        self._mapping_groups  = []                              # list[MappingGroupItem], built on entering Step 3
        self._active_group    = None                            # MappingGroupItem currently driving the cats grid
        self._current_step    = 1
        self._sp_path         = None

        # ObservableCollections drive the DataGrids / ListBox
        self._project_collection = ObservableCollection[ProjectItem]()
        self._param_collection   = ObservableCollection[ParameterItem]()
        self._cat_collection     = ObservableCollection[CategoryItem]()
        self._groups_collection  = ObservableCollection[MappingGroupItem]()

        self.UI_projects_grid.ItemsSource = self._project_collection
        self.UI_params_grid.ItemsSource   = self._param_collection
        self.UI_cats_grid.ItemsSource     = self._cat_collection
        self.UI_groups_list.ItemsSource   = self._groups_collection

        self._populate_group_combo()
        self._rebuild_cats_collection()
        self._refresh_all_labels()
        self._update_action_bar()

    # =========================================================================
    # SETUP
    # =========================================================================

    def _populate_group_combo(self):
        for label in self._group_labels:
            self.UI_combo_group.Items.Add(label)
        if self.UI_combo_group.Items.Count > 0:
            self.UI_combo_group.SelectedIndex = 0

        # Step 2 "Assign to group" picker -- static roster
        for name in AVAILABLE_MAPPING_GROUPS:
            self.UI_combo_assign_group.Items.Add(name)
        self.UI_combo_assign_group.SelectedIndex = 0

    # =========================================================================
    # STEP NAVIGATION
    # =========================================================================

    def _go_to_step(self, step):
        # Refresh mapping-group roster before showing Step 3 so the left list
        # reflects whatever the user did on Step 2 (toggling rows, reassigning).
        if step == 3:
            self._rebuild_mapping_groups()
        self._current_step = step
        self.UI_panel_step1.Visibility = Visibility.Visible if step == 1 else Visibility.Collapsed
        self.UI_panel_step2.Visibility = Visibility.Visible if step == 2 else Visibility.Collapsed
        self.UI_panel_step3.Visibility = Visibility.Visible if step == 3 else Visibility.Collapsed
        self._refresh_step_chips()
        self._update_action_bar()
        self._refresh_status()

    def _rebuild_mapping_groups(self):
        """Scan checked params, build _mapping_groups in canonical order.

        Existing MappingGroupItem instances are reused when their name still
        appears -- this preserves SelectedCategoryIds when the user toggles
        params on Step 2 and re-enters Step 3.
        """
        existing = {g.Name: g for g in self._mapping_groups}
        in_use   = set()
        for p in self._all_params:
            if p.IsSelected and p.MappingGroup:
                in_use.add(p.MappingGroup)

        # Preserve canonical order from AVAILABLE_MAPPING_GROUPS; fall back to
        # insertion order for any custom names that slip in later.
        ordered = [n for n in AVAILABLE_MAPPING_GROUPS if n in in_use]
        for n in in_use:
            if n not in ordered:
                ordered.append(n)

        self._mapping_groups = [existing.get(n) or MappingGroupItem(n) for n in ordered]

        # Keep _active_group pointing at something live, else default to first.
        if self._active_group not in self._mapping_groups:
            self._active_group = self._mapping_groups[0] if self._mapping_groups else None

        self._rebuild_groups_collection()

        # Push selection into the ListBox -- this fires SelectionChanged, which
        # re-applies the active group's category set onto _all_cats.
        if self._active_group is not None:
            self.UI_groups_list.SelectedItem = self._active_group
        else:
            # No groups (no params checked): blank the cats grid.
            for c in self._all_cats:
                c.IsSelected = False
            self._rebuild_cats_collection()

    def _rebuild_groups_collection(self):
        self._groups_collection.Clear()
        for g in self._mapping_groups:
            self._groups_collection.Add(g)

    def _apply_active_group_to_cats(self):
        """Rewrite _all_cats.IsSelected from _active_group.SelectedCategoryIds."""
        if self._active_group is None:
            return
        ids = self._active_group.SelectedCategoryIds
        for c in self._all_cats:
            c.IsSelected = c.Category.Id.IntegerValue in ids

    def _save_cats_to_active_group(self):
        """Snapshot current _all_cats.IsSelected into _active_group's set."""
        if self._active_group is None:
            return
        self._active_group.SelectedCategoryIds = set(
            c.Category.Id.IntegerValue for c in self._all_cats if c.IsSelected)

    def _refresh_step_chips(self):
        # Active chip is solid emerald with white text; inactive chips are outlined.
        active_bg   = self.FindResource('BrandEmerald')
        muted_brush = self.FindResource('TextMuted')
        white_brush = self.FindResource('TextOnNavy')
        border_med  = self.FindResource('BorderMedium')

        chips = [
            (self.UI_step1_chip, self.UI_step1_text, 1),
            (self.UI_step2_chip, self.UI_step2_text, 2),
            (self.UI_step3_chip, self.UI_step3_text, 3),
        ]
        for chip_border, chip_text, idx in chips:
            num_block = chip_border.Child.Children[0]  # number TextBlock
            if idx == self._current_step:
                chip_border.Background      = active_bg
                chip_border.BorderThickness = chip_border.BorderThickness  # keep
                chip_text.Foreground        = white_brush
                num_block.Foreground        = white_brush
            else:
                chip_border.Background      = self.FindResource('BgCard') if idx < self._current_step else None
                chip_text.Foreground        = muted_brush
                num_block.Foreground        = muted_brush

    def _update_action_bar(self):
        # Back visible on step 2 + 3.
        self.UI_btn_back.Visibility = (Visibility.Visible if self._current_step > 1
                                       else Visibility.Collapsed)
        # On step 3 the primary action is Run Import; otherwise Next.
        if self._current_step == 3:
            self.UI_btn_next.Visibility = Visibility.Collapsed
            self.UI_btn_run.Visibility  = Visibility.Visible
            self.UI_btn_run.IsEnabled   = self._is_step_valid(3)
        else:
            self.UI_btn_run.Visibility  = Visibility.Collapsed
            self.UI_btn_next.Visibility = Visibility.Visible
            self.UI_btn_next.IsEnabled  = self._is_step_valid(self._current_step)

    def _is_step_valid(self, step):
        if step == 1:
            return any(p.IsSelected and p.IsReady for p in self._projects)
        if step == 2:
            if not self._sp_path:
                return False
            return any(p.IsSelected for p in self._all_params)
        if step == 3:
            # Every in-use mapping group must have at least one category.
            if not self._mapping_groups:
                return False
            return all(g.SelectedCategoryIds for g in self._mapping_groups)
        return False

    # =========================================================================
    # REBUILD HELPERS (ObservableCollection -- needed only after Python-side
    # IsSelected toggles, not after user clicks since binding is TwoWay)
    # =========================================================================

    def _rebuild_projects_collection(self):
        self._project_collection.Clear()
        for item in self._projects:
            self._project_collection.Add(item)
        self._update_projects_label()
        self._refresh_status()
        self._update_action_bar()

    def _rebuild_params_collection(self):
        needle = (self.UI_txt_param_search.Text or '').strip().lower()
        self._param_collection.Clear()
        for item in self._all_params:
            if needle and needle not in item.DisplayName.lower():
                continue
            self._param_collection.Add(item)
        self._update_params_label()
        self._refresh_status()
        self._update_action_bar()

    def _rebuild_cats_collection(self):
        needle = (self.UI_txt_cat_search.Text or '').strip().lower()
        self._cat_collection.Clear()
        for item in self._all_cats:
            if needle and needle not in item.Name.lower():
                continue
            self._cat_collection.Add(item)
        self._update_cats_label()
        self._refresh_status()
        self._update_action_bar()

    # =========================================================================
    # LABEL UPDATES
    # =========================================================================

    def _update_projects_label(self):
        total = len(self._projects)
        ready = sum(1 for p in self._projects if p.IsSelected and p.IsReady)
        self.UI_lbl_projects.Text = '{0} file(s) added, {1} ready'.format(total, ready)

    def _update_params_label(self):
        total    = len(self._all_params)
        selected = sum(1 for p in self._all_params if p.IsSelected)
        self.UI_lbl_params.Text = '{0} / {1} parameters selected'.format(selected, total)

    def _update_cats_label(self):
        total    = len(self._all_cats)
        selected = sum(1 for c in self._all_cats if c.IsSelected)
        self.UI_lbl_cats.Text = '{0} / {1} categories selected'.format(selected, total)

    def _refresh_all_labels(self):
        self._update_projects_label()
        self._update_params_label()
        self._update_cats_label()
        self._refresh_status()

    def _refresh_status(self):
        if self._current_step == 1:
            ready = sum(1 for p in self._projects if p.IsSelected and p.IsReady)
            if ready == 0:
                self.UI_status_label.Text = 'Add at least one writable .rvt file.'
            else:
                self.UI_status_label.Text = '{0} project(s) ready.'.format(ready)
        elif self._current_step == 2:
            if not self._sp_path:
                self.UI_status_label.Text = 'Browse for a Shared Parameter file.'
                return
            n_sel = sum(1 for p in self._all_params if p.IsSelected)
            self.UI_status_label.Text = '{0} parameter(s) selected.'.format(n_sel)
        else:
            if not self._mapping_groups:
                self.UI_status_label.Text = 'No mapping groups in use. Go back and select parameters.'
                return
            parts = ['{0}: {1}'.format(g.Name, len(g.SelectedCategoryIds))
                     for g in self._mapping_groups]
            self.UI_status_label.Text = u' \xb7 '.join(parts)

    # =========================================================================
    # STEP 1 HANDLERS
    # =========================================================================

    def UIe_btn_add_files(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title       = 'Select Target Revit Models'
        dlg.Filter      = 'Revit Models (*.rvt)|*.rvt'
        dlg.Multiselect = True
        if dlg.ShowDialog() != True:
            return
        self._add_paths(dlg.FileNames)

    def UIe_btn_add_folder(self, sender, e):
        dlg = FolderBrowserDialog()
        dlg.Description = 'Select a folder -- all .rvt files inside will be added (recursive).'
        if dlg.ShowDialog() != DialogResult.OK:
            return
        found = []
        for root, _, files in os.walk(dlg.SelectedPath):
            for f in files:
                if f.lower().endswith('.rvt'):
                    found.append(os.path.join(root, f))
        if not found:
            MessageBox.Show('No .rvt files found under:\n{0}'.format(dlg.SelectedPath),
                            'Batch SP Import', MessageBoxButton.OK)
            return
        self._add_paths(found)

    def _add_paths(self, paths):
        existing = set(p.Path for p in self._projects)
        for path in paths:
            if path in existing:
                continue
            item = ProjectItem(path)
            item.evaluate()
            self._projects.append(item)
            existing.add(path)
        self._rebuild_projects_collection()

    def UIe_btn_remove_files(self, sender, e):
        to_remove = [p for p in self._projects if p.IsSelected]
        if not to_remove:
            return
        for item in to_remove:
            self._projects.remove(item)
        self._rebuild_projects_collection()

    def UIe_btn_clear_files(self, sender, e):
        self._projects = []
        self._rebuild_projects_collection()

    def UIe_project_check_clicked(self, sender, e):
        self._update_projects_label()
        self._refresh_status()
        self._update_action_bar()

    # =========================================================================
    # STEP 2 HANDLERS
    # =========================================================================

    def UIe_btn_browse_sp(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title       = 'Select Shared Parameter File (.txt)'
        dlg.Filter      = 'Text Files (*.txt)|*.txt'
        dlg.Multiselect = False
        if dlg.ShowDialog() != True:
            return
        self._load_sp_file(dlg.FileName)

    def _load_sp_file(self, sp_path):
        """Set the application SP file and populate parameter rows."""
        self._app.SharedParametersFilename = sp_path
        sp_file = self._app.OpenSharedParameterFile()
        if not sp_file:
            MessageBox.Show('Could not open the selected Shared Parameter file.',
                            'Batch SP Import', MessageBoxButton.OK)
            return

        # Seed defaults from Step 3 controls
        default_group   = self._current_default_group_label()
        default_binding = self._current_default_binding()

        self._all_params = []
        for group in sp_file.Groups:
            for defn in group.Definitions:
                item = ParameterItem(defn, self._group_labels)
                item.UIGroupLabel = default_group
                item.BindingType  = default_binding
                self._all_params.append(item)
        self._all_params.sort(key=lambda x: x.DisplayName)

        self._sp_path = sp_path
        self.UI_txt_sp_path.Text = sp_path
        try:
            self.UI_txt_sp_path.Foreground = self.FindResource('TextLight')
        except Exception:
            pass

        self._rebuild_params_collection()

    def UIe_btn_params_all(self, sender, e):
        for item in self._all_params:
            item.IsSelected = True
        self._rebuild_params_collection()

    def UIe_btn_params_none(self, sender, e):
        for item in self._all_params:
            item.IsSelected = False
        self._rebuild_params_collection()

    def UIe_btn_params_apply_defaults(self, sender, e):
        default_group   = self._current_default_group_label()
        default_binding = self._current_default_binding()
        for item in self._all_params:
            item.UIGroupLabel = default_group
            item.BindingType  = default_binding
        self._rebuild_params_collection()

    def UIe_btn_assign_group(self, sender, e):
        sel = self.UI_combo_assign_group.SelectedItem
        if sel is None:
            return
        target = str(sel)
        # Rebuild needed because MappingGroup is a plain attribute -- no INPC,
        # so the visible ComboBox in each row won't refresh without it.
        for item in self._all_params:
            if item.IsSelected:
                item.MappingGroup = target
        self._rebuild_params_collection()

    def UIe_txt_param_search_changed(self, sender, e):
        self._rebuild_params_collection()

    def UIe_param_check_clicked(self, sender, e):
        self._update_params_label()
        self._refresh_status()
        self._update_action_bar()

    # =========================================================================
    # STEP 3 HANDLERS
    # =========================================================================

    def UIe_btn_cats_all(self, sender, e):
        for item in self._all_cats:
            item.IsSelected = True
        self._save_cats_to_active_group()
        self._rebuild_cats_collection()

    def UIe_btn_cats_none(self, sender, e):
        for item in self._all_cats:
            item.IsSelected = False
        self._save_cats_to_active_group()
        self._rebuild_cats_collection()

    def UIe_txt_cat_search_changed(self, sender, e):
        self._rebuild_cats_collection()

    def UIe_cat_check_clicked(self, sender, e):
        # TwoWay binding has already written into the CategoryItem; persist
        # the snapshot into the active mapping group.
        self._save_cats_to_active_group()
        self._update_cats_label()
        self._refresh_status()
        self._update_action_bar()

    def UIe_groups_selection_changed(self, sender, e):
        item = sender.SelectedItem
        if item is None:
            return
        self._active_group = item
        self._apply_active_group_to_cats()
        self._rebuild_cats_collection()

    def UIe_default_binding_changed(self, sender, e):
        # Defaults changes do NOT auto-overwrite per-row overrides. The user
        # must press "Apply Defaults" on Step 2 to push the new defaults out.
        pass

    def UIe_default_group_changed(self, sender, e):
        pass

    def _current_default_binding(self):
        return 'Instance' if self.UI_radio_instance.IsChecked else 'Type'

    def _current_default_group_label(self):
        sel = self.UI_combo_group.SelectedItem
        if sel is None and self._group_labels:
            return self._group_labels[0]
        return str(sel) if sel is not None else None

    # =========================================================================
    # ACTION BAR
    # =========================================================================

    def UIe_btn_back(self, sender, e):
        if self._current_step > 1:
            self._go_to_step(self._current_step - 1)

    def UIe_btn_next(self, sender, e):
        if self._current_step < 3 and self._is_step_valid(self._current_step):
            self._go_to_step(self._current_step + 1)

    def UIe_btn_run(self, sender, e):
        if not self._is_step_valid(3):
            return

        # Build a per-group {name -> [Category]} lookup so each spec can carry
        # its own category list. Source data lives in MappingGroupItem and
        # CategoryItem -- no Revit calls here, this is still WPF-safe.
        cat_by_id = {c.Category.Id.IntegerValue: c.Category for c in self._all_cats}
        cats_per_group = {}
        for g in self._mapping_groups:
            cats_per_group[g.Name] = [cat_by_id[i] for i in g.SelectedCategoryIds
                                      if i in cat_by_id]

        # Build the per-parameter spec list -- the contract with script.py.
        param_specs = []
        for p in self._all_params:
            if not p.IsSelected:
                continue
            group_id = self._group_options.get(p.UIGroupLabel)
            if group_id is None:
                continue
            param_specs.append({
                'definition'   : p.Definition,
                'ui_group_id'  : group_id,
                'ui_group_name': p.UIGroupLabel,
                'binding_type' : p.BindingType,
                'mapping_group': p.MappingGroup,
                'categories'   : list(cats_per_group.get(p.MappingGroup, [])),
            })

        if not param_specs:
            MessageBox.Show('No parameters with a valid UI Group are selected.',
                            'Batch SP Import', MessageBoxButton.OK)
            return

        self.result_action      = 'run'
        self.result_rvt_files   = [p.Path for p in self._projects if p.IsSelected and p.IsReady]
        self.result_sp_file     = self._sp_path
        self.result_param_specs = param_specs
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
        self.result_action = None
        self.Close()
