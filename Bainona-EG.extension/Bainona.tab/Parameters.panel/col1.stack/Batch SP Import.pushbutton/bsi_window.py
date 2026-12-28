# -*- coding: utf-8 -*-
# Batch SP Import -- WPF wizard window (data collection only, no Revit writes).
# Author: Omar Abdelaziz

import os
import re
import time
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

from pyrevit import script as pyscript
import wpf
from datetime import datetime
from pyrevit import forms
from Autodesk.Revit.DB import LabelUtils
from System.Windows import (MessageBox, MessageBoxButton, Visibility)
from System.Collections.ObjectModel import ObservableCollection
from bainona.ids import id_int
from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from Microsoft.Win32 import OpenFileDialog, SaveFileDialog
from System.Windows.Forms import FolderBrowserDialog, DialogResult

import bsi_config

PATH_XAML = os.path.join(os.path.dirname(__file__), 'BatchSPImportUI.xaml')

BINDING_OPTIONS = ['Instance', 'Type']

# Default mapping group seeded on a fresh window. The roster is otherwise
# unlimited -- named/added/renamed/removed by the user on Step 2 / Step 3.
DEFAULT_MAPPING_GROUP = 'Group 1'

# Cap on the recently-used SP files remembered in the pyrevit config.
MAX_RECENT_SP = 8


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
        self.SizeLabel     = ''
        self.ModifiedLabel = ''

    def evaluate(self):
        """Pre-flight check: read-only / unsupported / missing. Pure path
        inspection so no Revit open happens here."""
        if not os.path.isfile(self.Path):
            self.Status, self.IsReady = 'Missing', False
            return

        try:
            self.SizeLabel = '{0:.1f} MB'.format(
                os.path.getsize(self.Path) / (1024.0 * 1024.0))
        except Exception:
            self.SizeLabel = ''
        try:
            self.ModifiedLabel = time.strftime(
                '%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(self.Path)))
        except Exception:
            self.ModifiedLabel = ''

        ext = os.path.splitext(self.Path)[1].lower()
        if ext not in ('.rvt', '.rte'):
            self.Status, self.IsReady = 'Unsupported ({0})'.format(ext), False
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
    def __init__(self, definition, available_ui_groups, group_names):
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
        self.AvailableMappingGroups = list(group_names)
        self.MappingGroup      = group_names[0]
        # Data type label for the Step 2 "Type" column. GetDataType() throws
        # for some legacy specs / older Revit versions -- degrade to blank.
        try:
            self.DataTypeLabel = LabelUtils.GetLabelForSpec(definition.GetDataType())
        except Exception:
            self.DataTypeLabel = ''
        # Allow the value to vary between model groups -- Instance bindings
        # only; a Type-binding row that has this set is warned + ignored.
        self.VaryByGroup = False


class MappingGroupItem(object):
    """A bucket of categories. Each selected parameter in Step 2 names one of
    these; Step 3 lets the user pick categories per bucket.

    SelectedCategoryIds is a set of Revit Category id int so the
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

class OA_BatchSPImportWindow(OABaseWindow):
    """
    Four-step wizard. No Revit writes happen here -- button handlers stash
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
        super(OA_BatchSPImportWindow, self).__init__()   # injects OAStyles

        # 4-step wizard -- panels/chips indexed 0..3 for steps 1..4.
        self._step_panels = [self.UI_panel_step1, self.UI_panel_step2,
                             self.UI_panel_step3, self.UI_panel_step4]
        self._step_chips  = [(self.UI_step1_chip, self.UI_step1_text),
                             (self.UI_step2_chip, self.UI_step2_text),
                             (self.UI_step3_chip, self.UI_step3_text),
                             (self.UI_step4_chip, self.UI_step4_text)]
        self.MAX_STEP = 4

        # ----- results consumed by script.py after ShowDialog() returns -----
        # result_action         : 'run' | None
        # result_rvt_files      : list[str] paths (only Ready + Selected files)
        # result_sp_file        : str path
        # result_include_active  : bool -- also process the active document in place
        # result_update_existing : bool -- ReInsert onto existing same-GUID params
        # result_param_specs     : list[dict] {definition, ui_group_id,
        #                          ui_group_name, binding_type, mapping_group,
        #                          vary_by_group, categories: list[Category]}
        self.result_action          = None
        self.result_rvt_files       = []
        self.result_sp_file         = None
        self.result_include_active  = False
        self.result_update_existing = False
        self.result_param_specs     = []

        # ----- state -----
        self._app             = app
        self._group_options   = group_options                   # {label: ForgeTypeId}
        self._group_labels    = sorted(group_options.keys())    # list[str]
        self._group_names     = [DEFAULT_MAPPING_GROUP]          # ordered mapping-group roster
        self._projects        = []                              # list[ProjectItem]
        self._all_params      = []                              # list[ParameterItem]
        self._all_cats        = [CategoryItem(c) for c in all_categories]
        self._mapping_groups  = []                              # list[MappingGroupItem], built on entering Step 3
        self._group_items     = {}                              # name -> MappingGroupItem for every group ever used (keeps categories)
        self._active_group    = None                            # MappingGroupItem currently driving the cats grid
        self._current_step    = 1
        self._sp_path         = None

        # Per-tool pyrevit config: recent SP files + restored checkbox state.
        self.config        = pyscript.get_config()
        self._recent_sp    = []       # list[str], most recent first
        self._recent_guard = False    # suppresses UIe_recent_sp_selected during refills

        # ObservableCollections drive the DataGrids / ListBox
        self._project_collection = ObservableCollection[ProjectItem]()
        self._param_collection   = ObservableCollection[ParameterItem]()
        self._cat_collection     = ObservableCollection[CategoryItem]()
        self._groups_collection  = ObservableCollection[MappingGroupItem]()

        self.UI_projects_grid.ItemsSource = self._project_collection
        self.UI_params_grid.ItemsSource   = self._param_collection
        self.UI_cats_grid.ItemsSource     = self._cat_collection
        self.UI_groups_list.ItemsSource   = self._groups_collection
        enable_range_tick(self.UI_projects_grid, lambda item: item.IsSelected,
                          self._set_project_ticks, tick_column=0)
        enable_range_tick(self.UI_params_grid,
                          lambda item: getattr(item, self._param_tick_property()),
                          self._set_param_ticks,
                          tick_column=tuple(c for c in self.UI_params_grid.Columns
                                            if c.Header in ('Select', 'Vary')))
        enable_range_tick(self.UI_cats_grid, lambda item: item.IsSelected,
                          self._set_category_ticks, tick_column=0)

        self._populate_group_combo()
        self._rebuild_cats_collection()
        self._refresh_all_labels()
        self._update_action_bar()
        self._load_settings()

    # =========================================================================
    # SETUP
    # =========================================================================

    def _populate_group_combo(self):
        for label in self._group_labels:
            self.UI_combo_group.Items.Add(label)
        if self.UI_combo_group.Items.Count > 0:
            self.UI_combo_group.SelectedIndex = 0

        # Step 2 "Assign to group" picker -- dynamic roster, kept in sync via
        # _refresh_assign_combo() whenever a group is added/renamed/removed.
        self._refresh_assign_combo()

    def _refresh_assign_combo(self):
        self.UI_combo_assign_group.Items.Clear()
        for name in self._group_names:
            self.UI_combo_assign_group.Items.Add(name)
        if self.UI_combo_assign_group.Items.Count > 0:
            self.UI_combo_assign_group.SelectedIndex = 0

    def _refresh_group_roster_ui(self):
        """Push a roster change (add/rename/remove) out to every dependent
        control: the Step 2 assign combo, every row's per-item combo list,
        and (if we're on/after Step 3) the mapping-groups list."""
        self._refresh_assign_combo()
        for item in self._all_params:
            item.AvailableMappingGroups = list(self._group_names)
        self._rebuild_params_collection()
        if self._current_step >= 3:
            self._rebuild_mapping_groups()

    def _prompt_group_name(self, default_text, allow_name=None):
        """Ask for a mapping-group name; reject empty / case-insensitive dupe.
        `allow_name` exempts one existing name from the dupe check (the row's
        own current name during a rename). Returns the trimmed name, or None
        if cancelled/invalid."""
        name = forms.ask_for_string(
            default=default_text, prompt='Mapping group name:',
            title='Batch SP Import')
        if name is None:
            return None
        name = name.strip()
        if not name:
            self._alert('Group name cannot be empty.')
            return None
        existing_lower = set(n.lower() for n in self._group_names)
        if allow_name:
            existing_lower.discard(allow_name.lower())
        if name.lower() in existing_lower:
            self._alert('A mapping group named "{0}" already exists.'.format(name))
            return None
        return name

    # =========================================================================
    # SETTINGS (pyrevit per-tool config -- recents + checkbox restore)
    # =========================================================================

    def _cfg_get(self, key, default):
        try:
            val = getattr(self.config, key)
            return default if val is None else val
        except Exception:
            return default

    def _load_settings(self):
        recents = self._cfg_get('bsi_recent_sp', [])
        # pyrevit's ini round-trip hands a 1-item list back as a plain str.
        if isinstance(recents, str):
            recents = [recents]
        self._recent_sp = [p for p in recents if os.path.isfile(p)]
        self._refresh_recent_combo()

        self.UI_chk_update_existing.IsChecked = bool(self._cfg_get('bsi_update_existing', False))
        self.UI_chk_include_active.IsChecked  = bool(self._cfg_get('bsi_include_active', False))
        # Deliberately NOT auto-loading bsi_last_config / the last SP file --
        # big SP files are slow to open uninvited.

        # Programmatic IsChecked writes don't fire Click, so re-gate Step 1
        # (a restored include-active makes an active-doc-only run legal).
        self._update_action_bar()
        self._refresh_status()

    def _save_settings(self):
        try:
            self.config.bsi_recent_sp       = list(self._recent_sp)
            self.config.bsi_update_existing = bool(self.UI_chk_update_existing.IsChecked)
            self.config.bsi_include_active  = bool(self.UI_chk_include_active.IsChecked)
            pyscript.save_config()
        except Exception:
            pass

    def _push_recent_sp(self, path):
        # Regenerated embedded temp files aren't real user SP files -- keep
        # them out of the recents list (they live in %TEMP% and get purged).
        if os.path.basename(path).lower().startswith('bsi_embedded_'):
            return
        lowered = path.lower()
        self._recent_sp = [p for p in self._recent_sp if p.lower() != lowered]
        self._recent_sp.insert(0, path)
        self._recent_sp = self._recent_sp[:MAX_RECENT_SP]
        self._refresh_recent_combo()
        self._save_settings()

    def _refresh_recent_combo(self):
        self._recent_guard = True
        try:
            self.UI_combo_recent_sp.Items.Clear()
            for p in self._recent_sp:
                self.UI_combo_recent_sp.Items.Add(p)
            self.UI_combo_recent_sp.SelectedIndex = -1
        finally:
            self._recent_guard = False

    def UIe_recent_sp_selected(self, sender, e):
        if self._recent_guard:
            return
        sel = self.UI_combo_recent_sp.SelectedItem
        if sel is None:
            return
        path = str(sel)
        try:
            if not os.path.isfile(path):
                self._alert('File no longer exists:\n{0}'.format(path))
                self._recent_sp = [p for p in self._recent_sp
                                   if p.lower() != path.lower()]
                self._refresh_recent_combo()
                self._save_settings()
                return
            self._load_sp_file(path)
        finally:
            # Reset so the combo acts as a pick-list, not a state display.
            self._recent_guard = True
            try:
                self.UI_combo_recent_sp.SelectedIndex = -1
            finally:
                self._recent_guard = False

    # =========================================================================
    # STEP NAVIGATION
    # =========================================================================

    def _go_to_step(self, step):
        # Refresh mapping-group roster before showing Step 3 so the left list
        # reflects whatever the user did on Step 2 (toggling rows, reassigning).
        if step == 3:
            self._rebuild_mapping_groups()
        if step == 4:
            self._refresh_review()
        self._current_step = step
        for idx, panel in enumerate(self._step_panels, 1):
            panel.Visibility = Visibility.Visible if idx == step else Visibility.Collapsed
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

        # Preserve roster order (self._group_names); fall back to insertion
        # order for any stray name that slips in (e.g. loaded from a config
        # whose roster hasn't been merged in yet).
        ordered = [n for n in self._group_names if n in in_use]
        for n in in_use:
            if n not in ordered:
                ordered.append(n)

        # self._group_items outlives this list, so a group whose rows are all
        # unticked right now keeps its categories for when it is used again.
        self._mapping_groups = [self._group_items.get(n) or existing.get(n)
                                or MappingGroupItem(n) for n in ordered]
        for g in self._mapping_groups:
            self._group_items[g.Name] = g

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
            c.IsSelected = id_int(c.Category.Id) in ids

    def _save_cats_to_active_group(self):
        """Snapshot current _all_cats.IsSelected into _active_group's set."""
        if self._active_group is None:
            return
        self._group_items[self._active_group.Name] = self._active_group
        self._active_group.SelectedCategoryIds = set(
            id_int(c.Category.Id) for c in self._all_cats if c.IsSelected)

    def _refresh_step_chips(self):
        # Active chip is solid emerald with white text; inactive chips are outlined.
        active_bg   = self.FindResource('BrandNavy')
        muted_brush = self.FindResource('TextMuted')
        white_brush = self.FindResource('TextOnNavy')
        border_med  = self.FindResource('BorderMedium')

        for idx, (chip_border, chip_text) in enumerate(self._step_chips, 1):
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
        # Back visible on steps 2-4.
        self.UI_btn_back.Visibility = (Visibility.Visible if self._current_step > 1
                                       else Visibility.Collapsed)
        # Run Import only lives on the last step (Review); Next everywhere else.
        if self._current_step == self.MAX_STEP:
            self.UI_btn_next.Visibility = Visibility.Collapsed
            self.UI_btn_run.Visibility  = Visibility.Visible
            self.UI_btn_run.IsEnabled   = self._is_step_valid(self.MAX_STEP)
        else:
            self.UI_btn_run.Visibility  = Visibility.Collapsed
            self.UI_btn_next.Visibility = Visibility.Visible
            self.UI_btn_next.IsEnabled  = self._is_step_valid(self._current_step)

    def _is_step_valid(self, step):
        if step == 1:
            # An active-doc-only run is legal -- no target files required.
            return (any(p.IsSelected and p.IsReady for p in self._projects)
                    or bool(self.UI_chk_include_active.IsChecked))
        if step == 2:
            if not self._sp_path:
                return False
            return any(p.IsSelected for p in self._all_params)
        if step == 3:
            # Every in-use mapping group must have at least one category.
            if not self._mapping_groups:
                return False
            return all(g.SelectedCategoryIds for g in self._mapping_groups)
        if step == 4:
            # Review has no controls of its own -- it inherits Step 3's gate.
            return self._is_step_valid(3)
        return False

    # =========================================================================
    # REBUILD HELPERS (ObservableCollection -- needed only after Python-side
    # IsSelected toggles, not after user clicks since binding is TwoWay)
    # =========================================================================

    def _set_project_ticks(self, items, value):
        # Readiness gates execution, not the existing project checkbox.
        for item in items:
            item.IsSelected = value
        self._rebuild_projects_collection()

    def _param_tick_property(self):
        column = self.UI_params_grid.CurrentCell.Column
        return 'VaryByGroup' if column is not None and column.Header == 'Vary' else 'IsSelected'

    def _set_param_ticks(self, items, value, field=None):
        field = field or self._param_tick_property()
        for item in items:
            setattr(item, field, value)
        self._rebuild_params_collection()

    def _set_category_ticks(self, items, value):
        for item in items:
            item.IsSelected = value
        self._save_cats_to_active_group()
        self._rebuild_cats_collection()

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
                if self.UI_chk_include_active.IsChecked:
                    self.UI_status_label.Text = 'Active document only.'
                else:
                    self.UI_status_label.Text = 'Add at least one writable .rvt/.rte file.'
            else:
                self.UI_status_label.Text = '{0} project(s) ready.'.format(ready)
        elif self._current_step == 2:
            if not self._sp_path:
                self.UI_status_label.Text = 'Browse for a Shared Parameter file.'
                return
            n_sel = sum(1 for p in self._all_params if p.IsSelected)
            self.UI_status_label.Text = '{0} parameter(s) selected.'.format(n_sel)
        elif self._current_step == 3:
            if not self._mapping_groups:
                self.UI_status_label.Text = 'No mapping groups in use. Go back and select parameters.'
                return
            parts = ['{0}: {1}'.format(g.Name, len(g.SelectedCategoryIds))
                     for g in self._mapping_groups]
            self.UI_status_label.Text = u' \xb7 '.join(parts)
        else:
            self.UI_status_label.Text = 'Review the summary, then Run Import.'

    # =========================================================================
    # STEP 1 HANDLERS
    # =========================================================================

    def UIe_btn_add_files(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title       = 'Select Target Revit Models'
        dlg.Filter      = ('Revit Models & Templates (*.rvt;*.rte)|*.rvt;*.rte|'
                           'Revit Models (*.rvt)|*.rvt|'
                           'Revit Templates (*.rte)|*.rte')
        dlg.Multiselect = True
        if dlg.ShowDialog() != True:
            return
        self._add_paths(dlg.FileNames)

    def UIe_btn_add_folder(self, sender, e):
        dlg = FolderBrowserDialog()
        dlg.Description = 'Select a folder -- all .rvt/.rte files inside will be added (recursive).'
        if dlg.ShowDialog() != DialogResult.OK:
            return
        found = []
        for root, _, files in os.walk(dlg.SelectedPath):
            for f in files:
                if re.search(r'\.\d{4}\.(rvt|rte)$', f, re.I):
                    continue    # Revit backup, e.g. Model.0001.rvt
                if f.lower().endswith(('.rvt', '.rte')):
                    found.append(os.path.join(root, f))
        if not found:
            MessageBox.Show('No .rvt/.rte files found under:\n{0}'.format(dlg.SelectedPath),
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

    def UIe_include_active_changed(self, sender, e):
        self._update_action_bar()
        self._refresh_status()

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

    def UIe_btn_edit_sp_file(self, sender, e):
        """Close wizard with result_action 'edit_sp_file' to launch SP File Editor."""
        self.result_action = 'edit_sp_file'
        self.Close()

    def _sp_file_error(self, sp_path):
        """Return None when Revit can open sp_path as a shared-parameter
        file, else the reason. The app's SP-file setting is left as it was.
        """
        previous_path = self._app.SharedParametersFilename
        reason = None
        try:
            self._app.SharedParametersFilename = sp_path
            if not self._app.OpenSharedParameterFile():
                reason = 'Revit returned no file.'
        except Exception as ex:
            reason = '{0}'.format(ex)
        finally:
            try:
                self._app.SharedParametersFilename = previous_path
            except Exception:
                pass
        return reason

    def _load_sp_file(self, sp_path):
        """Set the application SP file and populate parameter rows.

        Returns True when the file loaded, False (after an alert) when Revit
        could not open it -- the previous SP-file setting and grid are kept.
        """
        previous_path = self._app.SharedParametersFilename
        self._app.SharedParametersFilename = sp_path
        sp_file = None
        reason  = 'Revit returned no file.'
        try:
            sp_file = self._app.OpenSharedParameterFile()
        except Exception as ex:
            # Revit throws (e.g. "Error in readParamDatabase") for a .txt
            # that is not a shared-parameter file.
            sp_file = None
            reason  = '{0}'.format(ex)
        if not sp_file:
            try:
                self._app.SharedParametersFilename = previous_path
            except Exception:
                pass
            MessageBox.Show('Could not open the selected Shared Parameter file:\n{0}\n\n{1}'.format(
                                sp_path, reason),
                            'Batch SP Import', MessageBoxButton.OK)
            return False

        # Seed defaults from Step 3 controls
        default_group   = self._current_default_group_label()
        default_binding = self._current_default_binding()

        self._all_params = []
        for group in sp_file.Groups:
            for defn in group.Definitions:
                item = ParameterItem(defn, self._group_labels, self._group_names)
                item.UIGroupLabel = default_group
                item.BindingType  = default_binding
                self._all_params.append(item)
        self._all_params.sort(key=lambda x: x.DisplayName)

        self._sp_path = sp_path
        self._push_recent_sp(sp_path)
        self.UI_txt_sp_path.Text = sp_path
        try:
            self.UI_txt_sp_path.Foreground = self.FindResource('TextLight')
        except Exception:
            pass

        self._rebuild_params_collection()
        self._save_settings()
        return True

    def UIe_btn_params_all(self, sender, e):
        self._set_param_ticks(list(self._param_collection), True, field='IsSelected')

    def UIe_btn_params_none(self, sender, e):
        self._set_param_ticks(list(self._param_collection), False, field='IsSelected')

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
        self._set_category_ticks(list(self._cat_collection), True)

    def UIe_btn_cats_none(self, sender, e):
        self._set_category_ticks(list(self._cat_collection), False)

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

    # =========================================================================
    # MAPPING GROUP ROSTER (Add / Rename / Remove -- Step 2 toolbar + Step 3)
    # =========================================================================

    def UIe_btn_new_group(self, sender, e):
        # Suggest the first "Group N" not already taken -- len+1 alone can
        # collide after a removal (e.g. roster ['Group 1', 'Group 3']).
        existing_lower = set(n.lower() for n in self._group_names)
        n = len(self._group_names) + 1
        while 'group {0}'.format(n) in existing_lower:
            n += 1
        suggested = 'Group {0}'.format(n)
        name = self._prompt_group_name(suggested)
        if not name:
            return
        self._group_names.append(name)
        self._refresh_group_roster_ui()
        # Select the freshly-created group in the Step 2 assign combo.
        for i, item in enumerate(self.UI_combo_assign_group.Items):
            if str(item) == name:
                self.UI_combo_assign_group.SelectedIndex = i
                break

    def UIe_btn_rename_group(self, sender, e):
        g = self.UI_groups_list.SelectedItem
        if g is None:
            self._alert('Select a mapping group to rename.')
            return
        new_name = self._prompt_group_name(g.Name, allow_name=g.Name)
        if not new_name or new_name == g.Name:
            return
        old_name = g.Name
        # Mutate in place so SelectedCategoryIds survives the rename.
        g.Name = new_name
        self._group_items.pop(old_name, None)
        self._group_items[new_name] = g
        for i, n in enumerate(self._group_names):
            if n == old_name:
                self._group_names[i] = new_name
                break
        for p in self._all_params:
            if p.MappingGroup == old_name:
                p.MappingGroup = new_name
        self._refresh_group_roster_ui()
        self._rebuild_groups_collection()
        self.UI_groups_list.SelectedItem = g

    def UIe_btn_remove_group(self, sender, e):
        if len(self._group_names) <= 1:
            self._alert('At least one mapping group must remain.')
            return
        g = self.UI_groups_list.SelectedItem
        if g is None:
            self._alert('Select a mapping group to remove.')
            return
        affected = sum(1 for p in self._all_params
                       if p.IsSelected and p.MappingGroup == g.Name)
        if not self._confirm(
                'Remove mapping group "{0}"?\n\n{1} checked parameter(s) will '
                'be reassigned to the first remaining group.'.format(g.Name, affected)):
            return
        self._group_names.remove(g.Name)
        fallback = self._group_names[0]
        for p in self._all_params:
            if p.MappingGroup == g.Name:
                p.MappingGroup = fallback
        if g in self._mapping_groups:
            self._mapping_groups.remove(g)
        self._group_items.pop(g.Name, None)
        self._refresh_group_roster_ui()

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
    # STEP 4 -- REVIEW (read-only summary, no Revit calls)
    # =========================================================================

    def _refresh_review(self):
        """Build the Step 4 summary text from current window state only --
        no Revit calls. Both option checkboxes now exist unconditionally
        (Phases 3-4), so they're read directly.
        """
        lines = [u'TARGET FILES']
        ready_projects = [p for p in self._projects if p.IsSelected and p.IsReady]
        if not ready_projects:
            lines.append(u'  (none)')
        else:
            for p in ready_projects:
                lines.append(u'  {0}'.format(p.Path))
        include_active = bool(self.UI_chk_include_active.IsChecked)
        if include_active:
            lines.append(u'  (+ active document)')

        lines.append(u'')
        lines.append(u'SP FILE')
        lines.append(u'  {0}'.format(self._sp_path or '(none)'))

        lines.append(u'')
        lines.append(u'OPTIONS')
        update_existing = bool(self.UI_chk_update_existing.IsChecked)
        lines.append(u'  Update existing parameters: {0}'.format(
            'Yes' if update_existing else 'No'))

        cat_names = {id_int(c.Category.Id): c.Name for c in self._all_cats}
        for g in self._mapping_groups:
            lines.append(u'')
            lines.append(u'GROUP: {0}'.format(g.Name))
            names = sorted(cat_names[i] for i in g.SelectedCategoryIds if i in cat_names)
            lines.append(u'  Categories: {0}'.format(', '.join(names) if names else '(none)'))
            for p in self._all_params:
                if p.IsSelected and p.MappingGroup == g.Name:
                    vary_tag = '  | Vary' if (p.BindingType == 'Instance' and p.VaryByGroup) else ''
                    lines.append(u'  {0}  |  {1}  |  {2}{3}'.format(
                        p.Name, p.BindingType, p.UIGroupLabel, vary_tag))

        self.UI_txt_review.Text = u'\n'.join(lines)

    def UIe_update_existing_changed(self, sender, e):
        self._refresh_review()

    # =========================================================================
    # CONFIG SAVE / LOAD (JSON round-trip -- file I/O only, no Revit calls)
    # =========================================================================

    def _collect_config_state(self):
        """Snapshot current window state into the bsi_config schema dict."""
        # Flush whatever the user has on-screen for the active group before
        # reading _mapping_groups, so a save mid-Step-3-edit isn't stale.
        self._save_cats_to_active_group()

        cat_names = {id_int(c.Category.Id): c.Name for c in self._all_cats}
        by_name   = {g.Name: g for g in self._mapping_groups}

        mapping_groups = []
        for name in self._group_names:
            g   = self._group_items.get(name) or by_name.get(name)
            ids = g.SelectedCategoryIds if g is not None else set()
            mapping_groups.append({
                'name': name,
                'categories': [{'id': i, 'name': cat_names.get(i, '')} for i in sorted(ids)],
            })

        parameters = []
        for p in self._all_params:
            if not p.IsSelected:
                continue
            try:
                datatype = p.Definition.GetDataType().TypeId
            except Exception:
                datatype = ''
            forge_id = self._group_options.get(p.UIGroupLabel)
            ui_group_typeid = forge_id.TypeId if forge_id is not None else ''
            try:
                visible = bool(p.Definition.Visible)
            except Exception:
                visible = True
            try:
                description = p.Definition.Description or ''
            except Exception:
                description = ''
            parameters.append({
                'guid'           : str(p.Definition.GUID),
                'name'           : p.Name,
                'sp_group'       : p.GroupName,
                'datatype'       : datatype,
                'binding_type'   : p.BindingType,
                'ui_group_label' : p.UIGroupLabel,
                'ui_group_typeid': ui_group_typeid,
                'mapping_group'  : p.MappingGroup,
                'vary_by_group'  : bool(p.VaryByGroup),
                'visible'        : visible,
                'description'    : description,
            })

        return {
            'schema' : bsi_config.SCHEMA_ID,
            'version': bsi_config.CONFIG_VERSION,
            'saved'  : datetime.now().isoformat(),
            'sp_file': self._sp_path or '',
            'options': {
                'update_existing'   : bool(self.UI_chk_update_existing.IsChecked),
                'include_active_doc': bool(self.UI_chk_include_active.IsChecked),
            },
            'projects'      : [p.Path for p in self._projects],
            'group_names'   : list(self._group_names),
            'mapping_groups': mapping_groups,
            'parameters'    : parameters,
        }

    def _seed_config_dialog_dir(self, dlg):
        """Point a config Open/Save dialog at the last-used config's folder."""
        last = self._cfg_get('bsi_last_config', None)
        if last:
            try:
                folder = os.path.dirname(last)
                if os.path.isdir(folder):
                    dlg.InitialDirectory = folder
            except Exception:
                pass

    def _remember_last_config(self, path):
        try:
            self.config.bsi_last_config = path
            pyscript.save_config()
        except Exception:
            pass

    def UIe_btn_save_config(self, sender, e):
        if not self._sp_path:
            self._alert('Load a Shared Parameter file before saving a config.')
            return
        dlg            = SaveFileDialog()
        dlg.Title      = 'Save Batch SP Import Config'
        dlg.Filter     = 'Batch SP Import Config (*.json)|*.json'
        dlg.DefaultExt = 'json'
        dlg.FileName   = 'batch_sp_import_config'
        self._seed_config_dialog_dir(dlg)
        if dlg.ShowDialog() != True:
            return
        try:
            bsi_config.save_config_file(dlg.FileName, self._collect_config_state())
        except Exception as ex:
            self._alert('Could not save config:\n{0}'.format(ex))
            return
        self._remember_last_config(dlg.FileName)
        self.UI_status_label.Text = 'Config saved: {0}'.format(dlg.FileName)

    def UIe_btn_load_config(self, sender, e):
        dlg             = OpenFileDialog()
        dlg.Title       = 'Load Batch SP Import Config'
        dlg.Filter      = 'Batch SP Import Config (*.json)|*.json'
        dlg.Multiselect = False
        self._seed_config_dialog_dir(dlg)
        if dlg.ShowDialog() != True:
            return
        try:
            data = bsi_config.load_config_file(dlg.FileName)
        except Exception as ex:
            self._alert(str(ex))
            return
        self._remember_last_config(dlg.FileName)
        self._apply_config_state(data)

    def _apply_config_state(self, data):
        """Apply a loaded config dict onto the window, in dependency order:
        options -> projects -> group roster -> mapping-group categories ->
        SP file -> parameters. The SP file is resolved and checked FIRST
        (step 0): a config whose SP file is missing or unreadable changes
        nothing, so old parameter rows never run with the new config's
        options and categories.
        """
        unmatched_params      = []
        unresolved_cat_count  = 0
        embedded_skipped      = []

        # [0] SP file -- resolve and check it before touching any state.
        # When the original file is gone but the config carries embedded
        # datatypes, offer to regenerate a temporary SP txt via the
        # app-level DefinitionFile API (bsi_config.write_embedded_sp_file).
        sp_file = data.get('sp_file') or ''
        if sp_file and os.path.isfile(sp_file):
            sp_path = sp_file
        else:
            has_embedded = any((p.get('datatype') or '')
                               for p in (data.get('parameters') or []))
            if has_embedded and self._confirm(
                    'Original SP file not found. Regenerate a temporary SP '
                    'file from the definitions embedded in the config?'):
                temp_path = bsi_config.embedded_temp_path(data)
                try:
                    created, embedded_skipped = bsi_config.write_embedded_sp_file(
                        self._app, data, temp_path)
                except Exception as ex:
                    self._alert('Could not regenerate the SP file:\n{0}'.format(ex))
                    return
                if created == 0:
                    self._alert(
                        'No definitions could be regenerated from the config.\n\n'
                        + '\n'.join('{0}: {1}'.format(n, r)
                                    for n, r in embedded_skipped[:15]))
                    return
                sp_path = temp_path
            else:
                self._alert(
                    'SP file not found: {0}\n\nBrowse for the file, then load '
                    'the config again.'.format(sp_file))
                return
        reason = self._sp_file_error(sp_path)
        if reason:
            MessageBox.Show('Could not open the selected Shared Parameter file:\n{0}\n\n{1}'.format(
                                sp_path, reason),
                            'Batch SP Import', MessageBoxButton.OK)
            return

        # [1] Options
        options = data.get('options') or {}
        self.UI_chk_update_existing.IsChecked = bool(options.get('update_existing', False))
        self.UI_chk_include_active.IsChecked  = bool(options.get('include_active_doc', False))

        # [2] Projects -- opt-in, so loading a config never silently
        # replaces whatever the user already staged on Step 1.
        projects = data.get('projects') or []
        if projects and self._confirm(
                'Config contains {0} project path(s). Add them to Step 1?'.format(len(projects))):
            self._add_paths(projects)

        # [3] Mapping-group roster -- config roster plus any stray param
        # mapping_group name that isn't already listed, order preserved.
        cfg_group_names = list(data.get('group_names') or [])
        for cfg_p in data.get('parameters') or []:
            gname = cfg_p.get('mapping_group')
            if gname and gname not in cfg_group_names:
                cfg_group_names.append(gname)
        seen = set()
        ordered_names = []
        for n in cfg_group_names:
            if n not in seen:
                seen.add(n)
                ordered_names.append(n)
        self._group_names = ordered_names or [DEFAULT_MAPPING_GROUP]
        # Forget groups this config drops, so a group made later with the
        # same name starts empty instead of reviving the old categories.
        roster = set(self._group_names)
        self._group_items = dict((n, g) for n, g in self._group_items.items()
                                 if n in roster)
        self._mapping_groups = [g for g in self._mapping_groups if g.Name in roster]
        if self._active_group is not None and self._active_group.Name not in roster:
            self._active_group = None
        self._rebuild_groups_collection()
        self._refresh_group_roster_ui()

        # [4] Mapping-group categories -- pre-seed self._mapping_groups so
        # SelectedCategoryIds survives even before the user visits Step 3;
        # _rebuild_mapping_groups() reuses these by name once they do.
        by_id       = {id_int(c.Category.Id): c for c in self._all_cats}
        by_name     = {c.Name: c for c in self._all_cats}
        existing_mg = {g.Name: g for g in self._mapping_groups}
        new_mapping_groups = []
        for mg in data.get('mapping_groups') or []:
            name = mg.get('name')
            if not name:
                continue
            item = existing_mg.get(name) or MappingGroupItem(name)
            ids = set()
            for cat_entry in (mg.get('categories') or []):
                cid   = cat_entry.get('id')
                cname = cat_entry.get('name')
                if cid in by_id:
                    ids.add(cid)
                elif cname in by_name:
                    ids.add(id_int(by_name[cname].Category.Id))
                else:
                    unresolved_cat_count += 1
            item.SelectedCategoryIds = ids
            self._group_items[name] = item
            new_mapping_groups.append(item)
        if new_mapping_groups:
            self._mapping_groups = new_mapping_groups
            self._rebuild_groups_collection()
        # The active group must be one the list shows, else a later category
        # tick (config loaded while on Step 3) saves into a dropped group.
        if self._active_group not in self._mapping_groups:
            self._active_group = (self._mapping_groups[0]
                                  if self._mapping_groups else None)
        if self._active_group is not None:
            self.UI_groups_list.SelectedItem = self._active_group
            self._apply_active_group_to_cats()
        else:
            for c in self._all_cats:
                c.IsSelected = False
        self._rebuild_cats_collection()

        # [5] SP file (checked in step 0) -> parameter rows. If Revit still
        # refuses it here, untick every row so Run cannot send the old rows
        # with the categories this config just applied.
        if not self._load_sp_file(sp_path):
            for p in self._all_params:
                p.IsSelected = False
            self._rebuild_params_collection()
            self._refresh_all_labels()
            self._update_action_bar()
            return

        # [6] Parameters -- match by GUID first, name as a fallback (a file
        # re-saved elsewhere keeps its GUIDs but names can drift).
        by_guid   = {}
        by_name_p = {}
        for p in self._all_params:
            try:
                by_guid[str(p.Definition.GUID).lower()] = p
            except Exception:
                pass
            by_name_p[p.Name] = p

        ui_group_by_typeid = {}
        for label, fid in self._group_options.items():
            try:
                ui_group_by_typeid[fid.TypeId] = label
            except Exception:
                pass

        for p in self._all_params:
            p.IsSelected = False

        for cfg_p in (data.get('parameters') or []):
            guid = (cfg_p.get('guid') or '').lower()
            name = cfg_p.get('name')
            row  = by_guid.get(guid) or by_name_p.get(name)
            if row is None:
                unmatched_params.append(name or guid)
                continue

            row.IsSelected = True

            binding_type = cfg_p.get('binding_type')
            if binding_type in BINDING_OPTIONS:
                row.BindingType = binding_type

            mapping_group = cfg_p.get('mapping_group')
            if mapping_group in self._group_names:
                row.MappingGroup = mapping_group

            row.VaryByGroup = bool(cfg_p.get('vary_by_group', False))

            # Prefer the stored ForgeTypeId (version-stable); fall back to
            # the stored label text if this Revit version doesn't know it.
            ui_group_label = ui_group_by_typeid.get(cfg_p.get('ui_group_typeid'))
            if not ui_group_label:
                stored_label = cfg_p.get('ui_group_label')
                if stored_label in self._group_labels:
                    ui_group_label = stored_label
            if ui_group_label:
                row.UIGroupLabel = ui_group_label

        # [7] Push everything out to the UI + report anything that didn't match.
        self._rebuild_params_collection()
        self._refresh_all_labels()
        self._update_action_bar()

        report = []
        if unmatched_params:
            shown = unmatched_params[:15]
            extra = ' ...' if len(unmatched_params) > 15 else ''
            report.append(
                '{0} parameter(s) from the config were not found in this SP file:\n{1}{2}'.format(
                    len(unmatched_params), ', '.join(shown), extra))
        if unresolved_cat_count:
            report.append('{0} category reference(s) in the config could not be resolved.'.format(
                unresolved_cat_count))
        if embedded_skipped:
            shown = ['{0}: {1}'.format(n, r) for n, r in embedded_skipped[:15]]
            extra = ' ...' if len(embedded_skipped) > 15 else ''
            report.append(
                '{0} embedded definition(s) could not be regenerated:\n{1}{2}'.format(
                    len(embedded_skipped), '\n'.join(shown), extra))
        if report:
            self._alert('\n\n'.join(report))

    # =========================================================================
    # ACTION BAR
    # =========================================================================

    def UIe_btn_back(self, sender, e):
        if self._current_step > 1:
            self._go_to_step(self._current_step - 1)

    def UIe_btn_next(self, sender, e):
        if self._current_step < self.MAX_STEP and self._is_step_valid(self._current_step):
            self._go_to_step(self._current_step + 1)

    def UIe_btn_run(self, sender, e):
        if not self._is_step_valid(self.MAX_STEP):
            return

        # Build a per-group {name -> [Category]} lookup so each spec can carry
        # its own category list. Source data lives in MappingGroupItem and
        # CategoryItem -- no Revit calls here, this is still WPF-safe.
        cat_by_id = {id_int(c.Category.Id): c.Category for c in self._all_cats}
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
                'vary_by_group': bool(p.VaryByGroup),
                'categories'   : list(cats_per_group.get(p.MappingGroup, [])),
            })

        if not param_specs:
            MessageBox.Show('No parameters with a valid UI Group are selected.',
                            'Batch SP Import', MessageBoxButton.OK)
            return

        self.result_action          = 'run'
        self.result_rvt_files       = [p.Path for p in self._projects if p.IsSelected and p.IsReady]
        self.result_sp_file         = self._sp_path
        self.result_include_active  = bool(self.UI_chk_include_active.IsChecked)
        self.result_update_existing = bool(self.UI_chk_update_existing.IsChecked)
        self.result_param_specs     = param_specs
        self._save_settings()
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.Close()

    # =========================================================================
    # WINDOW CHROME
    # =========================================================================
    # UIe_header_drag, UIe_header_btn_minimize, and UIe_header_btn_maximize
    # are inherited from OABaseWindow.

    def UIe_header_btn_close(self, sender, e):
        """Override: reset result_action before closing."""
        self.result_action = None
        self.Close()
