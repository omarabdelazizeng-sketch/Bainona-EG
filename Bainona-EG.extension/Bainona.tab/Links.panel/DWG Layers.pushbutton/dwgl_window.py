# -*- coding: utf-8 -*-
"""DWG Layers WPF windows: main management window, view picker, and profile dialog.

Data collection only -- all Revit API writes occur in script.py after ShowDialog() returns.
"""

from __future__ import print_function

import os
import sys

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

from pyrevit import script  # Required before importing wpf
import wpf

from System.Collections.ObjectModel import ObservableCollection
from System.Windows import Visibility
from System.Windows.Media import SolidColorBrush, Color as WpfColor, Colors
from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.dwg_layers_logic import (
    DwgLayerRow,
    apply_profile,
    compute_diff,
    create_profile,
    filter_layers,
    format_colour_hex,
    list_profiles,
    load_profile,
    natural_sort_key,
    parse_colour,
    parse_weight,
    save_profile,
    scope_changes_to_dwgs,
    scope_rows_to_dwgs,
    sort_layers,
)

PATH_DIR = os.path.dirname(__file__)
PATH_MAIN_XAML = os.path.join(PATH_DIR, 'DwgLayersUI.xaml')
PATH_PICKER_XAML = os.path.join(PATH_DIR, 'ViewPickerUI.xaml')
PATH_PROFILE_XAML = os.path.join(PATH_DIR, 'ProfileDialogUI.xaml')

WEIGHT_OPTIONS = ['By layer'] + [str(i) for i in range(1, 17)]


# =============================================================================
# DATA DISPLAY MODELS (ObservableCollection items)
# =============================================================================

class DwgDisplayItem(object):
    """Represents a DWG file/link entry in the left panel list."""

    def __init__(self, dwg_type_id, name, kind, view_specific, owner_view_name, instance_count):
        self.dwg_type_id = dwg_type_id
        self.name = name or 'Unnamed DWG'
        self.kind = kind  # 'Link' or 'Import'
        self.view_specific = bool(view_specific)
        self.owner_view_name = owner_view_name or ''
        self.instance_count = int(instance_count or 1)

    @property
    def Name(self):
        return self.name

    @property
    def Kind(self):
        return self.kind

    @property
    def ScopeInfo(self):
        if self.view_specific:
            owner = self.owner_view_name if self.owner_view_name else 'Current View'
            return 'View: {0} ({1})'.format(owner, self.instance_count)
        return 'Model ({0} instances)'.format(self.instance_count)


class LayerDisplayItem(object):
    """Wrapper around DwgLayerRow for TwoWay DataGrid binding."""

    def __init__(self, row):
        self.row = row
        self._update_display_properties()

    def _update_display_properties(self):
        # Colour brush & text
        if self.row.colour:
            r, g, b = self.row.colour
            self.ColourBrush = SolidColorBrush(WpfColor.FromRgb(r, g, b))
            self.ColourDisplay = format_colour_hex(self.row.colour)
        else:
            self.ColourBrush = SolidColorBrush(Colors.Transparent)
            self.ColourDisplay = 'By layer'

        # Weight text
        if self.row.weight is not None:
            self.WeightDisplay = str(self.row.weight)
        else:
            self.WeightDisplay = 'By layer'

    @property
    def IsSelected(self):
        return self.row.is_selected

    @IsSelected.setter
    def IsSelected(self, val):
        self.row.is_selected = bool(val)

    @property
    def DwgName(self):
        return self.row.dwg_name

    @property
    def LayerName(self):
        return self.row.layer_name

    @property
    def Visible(self):
        return self.row.visible

    @Visible.setter
    def Visible(self, val):
        self.row.visible = bool(val)

    @property
    def AvailableWeights(self):
        return WEIGHT_OPTIONS

    def set_colour(self, colour_tuple_or_none):
        self.row.colour = colour_tuple_or_none
        self._update_display_properties()

    def set_weight(self, weight_int_or_none):
        self.row.weight = weight_int_or_none
        self._update_display_properties()


class ViewDisplayItem(object):
    """Represents a view in the target view picker."""

    def __init__(self, view_id, name, view_type, template_name, controls_vg, is_selected=False):
        self.view_id = view_id
        self.name = name or 'Unnamed View'
        self.view_type = view_type or 'View'
        self.template_name = template_name
        self.controls_vg = bool(controls_vg)
        self.is_selected = bool(is_selected)

    @property
    def Name(self):
        return self.name

    @property
    def ViewType(self):
        return self.view_type

    @property
    def CanSelect(self):
        return not self.controls_vg

    @property
    def DisabledReason(self):
        if self.controls_vg:
            tmpl = self.template_name if self.template_name else 'Template'
            return 'Controlled by {0}'.format(tmpl)
        return ''

    @property
    def TemplateDisplay(self):
        if self.template_name:
            if self.controls_vg:
                return 'Controlled: {0}'.format(self.template_name)
            return 'Assigned: {0}'.format(self.template_name)
        return 'None'

    @property
    def IsSelected(self):
        return self.is_selected

    @IsSelected.setter
    def IsSelected(self, val):
        if self.CanSelect:
            self.is_selected = bool(val)
        else:
            self.is_selected = False


# =============================================================================
# PROFILE DIALOG
# =============================================================================

class OA_ProfileDialog(OABaseWindow):
    """Sub-dialog to enter profile name for save or select profile to apply."""

    def __init__(self, mode='save', default_name='', existing_profiles=None):
        wpf.LoadComponent(self, PATH_PROFILE_XAML)
        super(OA_ProfileDialog, self).__init__()

        self.mode = mode
        self.result_profile_name = None
        profiles = existing_profiles or []

        if mode == 'save':
            self.UI_txt_title.Text = 'Save DWG Layer Profile'
            self.UI_lbl_prompt.Text = 'Profile Name:'
            self.UI_btn_action.Content = 'Save'
            self.UI_txt_profile_name.Text = default_name or ''
            self.UI_lbl_existing.Text = 'Or overwrite existing profile:'
        else:
            self.UI_txt_title.Text = 'Apply DWG Layer Profile'
            self.UI_lbl_prompt.Text = 'Selected Profile:'
            self.UI_btn_action.Content = 'Apply'
            self.UI_txt_profile_name.Text = ''
            self.UI_lbl_existing.Text = 'Choose a profile to apply:'

        self.UI_lst_existing_profiles.ItemsSource = profiles
        if profiles:
            self.UI_lst_existing_profiles.SelectedIndex = 0

    def UIe_existing_selection_changed(self, sender, e):
        sel = self.UI_lst_existing_profiles.SelectedItem
        if sel:
            self.UI_txt_profile_name.Text = str(sel)

    def UIe_btn_action(self, sender, e):
        name = self.UI_txt_profile_name.Text.strip()
        if not name:
            return
        self.result_profile_name = name
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_profile_name = None
        self.Close()


# =============================================================================
# TARGET VIEW PICKER DIALOG
# =============================================================================

class OA_ViewPickerWindow(OABaseWindow):
    """Sub-dialog to select multiple target views."""

    def __init__(self, view_items, selected_view_ids):
        wpf.LoadComponent(self, PATH_PICKER_XAML)
        super(OA_ViewPickerWindow, self).__init__()

        self._all_views = []
        sel_set = set(selected_view_ids or [])
        for v in view_items:
            item = ViewDisplayItem(
                view_id=v['id'],
                name=v['name'],
                view_type=v['type'],
                template_name=v.get('template_name'),
                controls_vg=v.get('controls_vg', False),
                is_selected=(v['id'] in sel_set and not v.get('controls_vg', False)),
            )
            self._all_views.append(item)

        self._views_collection = ObservableCollection[ViewDisplayItem]()
        self.UI_views_grid.ItemsSource = self._views_collection
        enable_range_tick(self.UI_views_grid, lambda item: item.IsSelected,
                          self._set_view_ticks, can_tick=lambda item: item.CanSelect, tick_column=0)

        # Populate view types combo
        types = sorted(list(set(v.view_type for v in self._all_views)))
        self.UI_cmb_view_type.Items.Add('All Types')
        for t in types:
            self.UI_cmb_view_type.Items.Add(t)
        self.UI_cmb_view_type.SelectedIndex = 0

        self.result_selected_ids = list(selected_view_ids or [])
        self._rebuild_collection()

    def _rebuild_collection(self):
        self._views_collection.Clear()
        search = self.UI_txt_search.Text.strip().lower() if hasattr(self, 'UI_txt_search') else ''
        sel_type = str(self.UI_cmb_view_type.SelectedItem) if hasattr(self, 'UI_cmb_view_type') and self.UI_cmb_view_type.SelectedItem else 'All Types'

        for v in self._all_views:
            if sel_type != 'All Types' and v.view_type != sel_type:
                continue
            if search and search not in v.name.lower():
                continue
            self._views_collection.Add(v)

        # Update status
        sel_count = sum(1 for v in self._all_views if v.is_selected)
        tot_count = len(self._all_views)
        self.UI_views_status.Text = '{0} of {1} views selected'.format(sel_count, tot_count)

    def UIe_search_changed(self, sender, e):
        self._rebuild_collection()

    def UIe_filter_type_changed(self, sender, e):
        self._rebuild_collection()

    def _set_view_ticks(self, items, value):
        for item in items:
            item.IsSelected = value
        self._rebuild_collection()

    def UIe_btn_select_all(self, sender, e):
        self._set_view_ticks(list(self._views_collection), True)

    def UIe_btn_select_none(self, sender, e):
        self._set_view_ticks(list(self._views_collection), False)

    def UIe_btn_ok(self, sender, e):
        self.result_selected_ids = [v.view_id for v in self._all_views if v.is_selected]
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.Close()


# =============================================================================
# MAIN DWG LAYERS WINDOW
# =============================================================================

class OA_DwgLayersWindow(OABaseWindow):
    """Main window for DWG Layers management."""

    def __init__(self, dwg_info_list, layer_rows, view_info_list, active_view_id,
                 dwg_ids_in_views=None):
        wpf.LoadComponent(self, PATH_MAIN_XAML)
        super(OA_DwgLayersWindow, self).__init__()

        # Result storage for script.py
        self.result_action = None           # 'apply', 'reset', or None
        self.result_changes = []            # list of diff change dicts
        self.result_target_view_ids = [active_view_id] if active_view_id else []
        self.result_reset_layers = []       # list of DwgLayerRow to reset

        # Store baseline original rows for staged diffing
        self._original_rows = [r.clone() for r in layer_rows]
        self._all_layer_items = [LayerDisplayItem(r.clone()) for r in layer_rows]
        self._all_views = list(view_info_list)
        self._active_view_id = active_view_id
        # dwg_ids_in_views(view_ids) -> set of DWG type ids with an instance in
        # those views (a Revit read supplied by script.py). None = no scoping.
        self._dwg_ids_in_views = dwg_ids_in_views
        self._all_dwg_infos = list(dwg_info_list)
        self._scope_dwg_ids = None

        # Setup Batch Weight combo
        self.UI_cmb_batch_weight.ItemsSource = WEIGHT_OPTIONS
        self.UI_cmb_batch_weight.SelectedIndex = 0

        # Setup Layer Grid ObservableCollection
        self._layer_collection = ObservableCollection[LayerDisplayItem]()
        self.UI_layers_grid.ItemsSource = self._layer_collection
        enable_range_tick(self.UI_layers_grid, lambda item: item.IsSelected,
                          self._set_layer_ticks, tick_column=0)

        # Scope DWG list + grid to the target views, then build both
        self._update_target_views_summary()
        self._refresh_scope()

    # =========================================================================
    # SETUP HELPERS
    # =========================================================================

    def _refresh_scope(self):
        """Limit the DWG list and layer grid to DWGs visible in the target views.

        Rows of DWGs that drop out are unticked so nothing acts on them; their
        staged edits are kept but never applied while they are out of scope.
        """
        if self._dwg_ids_in_views is not None:
            self._scope_dwg_ids = set(self._dwg_ids_in_views(self.result_target_view_ids))
        else:
            self._scope_dwg_ids = None
        in_scope = set(id(r) for r in self._scoped_rows())
        for item in self._all_layer_items:
            if id(item.row) not in in_scope:
                item.IsSelected = False
        infos = [d for d in self._all_dwg_infos
                 if self._scope_dwg_ids is None or d.get('id') in self._scope_dwg_ids]
        self._setup_dwg_list(infos)
        self._rebuild_layers_grid()

    def _scoped_rows(self):
        return scope_rows_to_dwgs([item.row for item in self._all_layer_items], self._scope_dwg_ids)

    def _scoped_items(self):
        if self._scope_dwg_ids is None:
            return list(self._all_layer_items)
        return [item for item in self._all_layer_items if item.row.dwg_type_id in self._scope_dwg_ids]

    def _setup_dwg_list(self, dwg_info_list):
        previous = self.UI_dwg_list.SelectedItem
        previous_id = previous.dwg_type_id if previous is not None else None
        items = []
        # First entry: All DWGs
        total_instances = sum(item.get('instance_count', 1) for item in dwg_info_list)
        all_item = DwgDisplayItem(
            dwg_type_id=None,
            name='<All DWG Files>',
            kind='All',
            view_specific=False,
            owner_view_name='',
            instance_count=total_instances,
        )
        items.append(all_item)

        for d in dwg_info_list:
            items.append(DwgDisplayItem(
                dwg_type_id=d.get('id'),
                name=d.get('name'),
                kind=d.get('kind', 'Link'),
                view_specific=d.get('view_specific', False),
                owner_view_name=d.get('owner_view_name', ''),
                instance_count=d.get('instance_count', 1),
            ))

        self.UI_dwg_list.ItemsSource = items
        # Keep the selected DWG when it is still in scope, else <All DWG Files>
        keep = next((i for i, it in enumerate(items)
                     if previous_id is not None and it.dwg_type_id == previous_id), 0)
        self.UI_dwg_list.SelectedIndex = keep

    def _update_target_views_summary(self):
        count = len(self.result_target_view_ids)
        if count == 1 and self._active_view_id in self.result_target_view_ids:
            active_info = next((v for v in self._all_views if v['id'] == self._active_view_id), None)
            name = active_info['name'] if active_info else 'Active View'
            self.UI_target_views_summary.Text = 'Active View: {0}'.format(name)
        elif count == 1:
            v_info = next((v for v in self._all_views if v['id'] == self.result_target_view_ids[0]), None)
            name = v_info['name'] if v_info else '1 view'
            self.UI_target_views_summary.Text = 'Target: {0}'.format(name)
        else:
            self.UI_target_views_summary.Text = 'Target: {0} selected views'.format(count)

    def _get_current_dwg_filter(self):
        sel = self.UI_dwg_list.SelectedItem
        if sel and sel.dwg_type_id is not None:
            return sel.name
        return None

    def _get_current_visibility_filter(self):
        sel = self.UI_cmb_visibility.SelectedItem
        if sel:
            txt = getattr(sel, 'Content', str(sel))
            if 'Visible' in txt:
                return 'visible'
            elif 'Hidden' in txt:
                return 'hidden'
        return 'all'

    def _rebuild_layers_grid(self):
        # Selection handlers fire while the window is still being built (XAML
        # IsSelected, _setup_dwg_list's SelectedIndex): the grid does not exist yet.
        if not hasattr(self, '_layer_collection'):
            return
        dwg_filter = self._get_current_dwg_filter()
        vis_filter = self._get_current_visibility_filter()
        search_txt = self.UI_txt_search.Text.strip() if hasattr(self, 'UI_txt_search') else ''

        # Filter the underlying rows (only DWGs in the target views)
        matching_rows = filter_layers(
            self._scoped_rows(),
            search_text=search_txt,
            dwg_filter=dwg_filter,
            visibility_filter=vis_filter,
        )

        matching_rows_sorted = sort_layers(matching_rows)
        row_id_set = set(r.subcategory_id for r in matching_rows_sorted)

        # Build map for fast item retrieval
        item_map = dict((item.row.subcategory_id, item) for item in self._all_layer_items)

        self._layer_collection.Clear()
        for r in matching_rows_sorted:
            item = item_map.get(r.subcategory_id)
            if item:
                self._layer_collection.Add(item)

        self._update_status_bar()

    def _update_status_bar(self):
        if self._scope_dwg_ids is not None and not self._scope_dwg_ids:
            self.UI_status_label.Text = (
                'No DWG is visible in the {0} target view(s). '
                "Pick other views with 'Apply to views...' or open a view that shows a DWG."
            ).format(len(self.result_target_view_ids))
            return
        total_layers = len(self._scoped_rows())
        showing_layers = len(self._layer_collection)
        ticked_layers = sum(1 for item in self._layer_collection if item.IsSelected)
        dwg_filter = self._get_current_dwg_filter() or 'All'

        self.UI_status_label.Text = (
            'Showing {0} of {1} layers ({2} ticked) | DWG: {3} | Targets: {4} view(s)'
        ).format(showing_layers, total_layers, ticked_layers, dwg_filter, len(self.result_target_view_ids))

    def _show_message(self, text, is_error=False):
        """Display an inline message banner."""
        self.UI_lbl_message.Text = text
        self.UI_border_message.Visibility = Visibility.Visible

    def _hide_message(self):
        self.UI_border_message.Visibility = Visibility.Collapsed
        self.UI_lbl_message.Text = ''

    # =========================================================================
    # EVENT HANDLERS: SEARCH, FILTER & LIST
    # =========================================================================

    def UIe_dwg_selection_changed(self, sender, e):
        self._hide_message()
        self._rebuild_layers_grid()

    def UIe_search_changed(self, sender, e):
        self._rebuild_layers_grid()

    def UIe_filter_visibility_changed(self, sender, e):
        self._rebuild_layers_grid()

    def UIe_row_check_clicked(self, sender, e):
        self._update_status_bar()

    def UIe_row_visible_clicked(self, sender, e):
        self._hide_message()
        self._update_status_bar()

    def UIe_row_weight_changed(self, sender, e):
        # Update row model weight when per-row combo changes
        try:
            combo = sender
            val = combo.SelectedItem
            row_item = combo.DataContext
            if row_item:
                parsed_w = parse_weight(val)
                row_item.set_weight(parsed_w)
                self._hide_message()
        except Exception:
            pass

    # =========================================================================
    # SELECTION & VISIBILITY ACTIONS
    # =========================================================================

    def _set_layer_ticks(self, items, value):
        for item in items:
            item.IsSelected = value
        self._rebuild_layers_grid()

    def UIe_btn_select_all(self, sender, e):
        self._set_layer_ticks(list(self._layer_collection), True)

    def UIe_btn_select_none(self, sender, e):
        self._set_layer_ticks(list(self._layer_collection), False)

    def UIe_btn_show_ticked(self, sender, e):
        ticked = [item for item in self._layer_collection if item.IsSelected]
        if not ticked:
            self._show_message('Please tick at least one layer to show.')
            return
        for item in ticked:
            item.Visible = True
        self._rebuild_layers_grid()
        self._show_message('Showed {0} ticked layer(s).'.format(len(ticked)))

    def UIe_btn_hide_ticked(self, sender, e):
        ticked = [item for item in self._layer_collection if item.IsSelected]
        if not ticked:
            self._show_message('Please tick at least one layer to hide.')
            return
        for item in ticked:
            item.Visible = False
        self._rebuild_layers_grid()
        self._show_message('Hid {0} ticked layer(s).'.format(len(ticked)))

    def UIe_btn_isolate_ticked(self, sender, e):
        """Isolate ticked layers: show ticked, hide all other layers of that DWG."""
        ticked = [item for item in self._layer_collection if item.IsSelected]
        if not ticked:
            self._show_message('Please tick at least one layer to isolate.')
            return

        affected_dwgs = set(item.DwgName for item in ticked)
        ticked_ids = set(item.row.subcategory_id for item in ticked)

        # For every layer of the affected DWGs: visible if in ticked_ids else hidden
        isolated_count = 0
        hidden_count = 0
        for item in self._scoped_items():
            if item.DwgName in affected_dwgs:
                if item.row.subcategory_id in ticked_ids:
                    item.Visible = True
                    isolated_count += 1
                else:
                    item.Visible = False
                    hidden_count += 1

        self._rebuild_layers_grid()
        self._show_message(
            'Isolated {0} layer(s) ({1} other layer(s) hid across {2} DWG(s)).'.format(
                isolated_count, hidden_count, len(affected_dwgs)
            )
        )

    # =========================================================================
    # COLOUR & WEIGHT OVERRIDES
    # =========================================================================

    def UIe_btn_preset_colour(self, sender, e):
        colour_tag = getattr(sender, 'Tag', None)
        if not colour_tag:
            return
        ticked = [item for item in self._layer_collection if item.IsSelected]
        if not ticked:
            self._show_message('Please tick at least one layer to recolour.')
            return
        c = parse_colour(colour_tag)
        for item in ticked:
            item.set_colour(c)
        self._rebuild_layers_grid()
        self._show_message('Applied colour {0} to {1} ticked layer(s).'.format(colour_tag, len(ticked)))

    def UIe_btn_set_hex(self, sender, e):
        hex_text = self.UI_txt_hex.Text.strip()
        ticked = [item for item in self._layer_collection if item.IsSelected]
        if not ticked:
            self._show_message('Please tick at least one layer to recolour.')
            return
        try:
            c = parse_colour(hex_text)
            for item in ticked:
                item.set_colour(c)
            self._rebuild_layers_grid()
            self._show_message('Applied colour {0} to {1} ticked layer(s).'.format(hex_text, len(ticked)))
        except ValueError as ex:
            self._show_message('Invalid hex colour: {0}'.format(ex), is_error=True)

    def UIe_btn_clear_colour(self, sender, e):
        ticked = [item for item in self._layer_collection if item.IsSelected]
        if not ticked:
            self._show_message('Please tick at least one layer to clear colour.')
            return
        for item in ticked:
            item.set_colour(None)
        self._rebuild_layers_grid()
        self._show_message('Cleared colour override for {0} ticked layer(s) (By layer).'.format(len(ticked)))

    def UIe_btn_set_weight(self, sender, e):
        sel_val = self.UI_cmb_batch_weight.SelectedItem
        ticked = [item for item in self._layer_collection if item.IsSelected]
        if not ticked:
            self._show_message('Please tick at least one layer to set line weight.')
            return
        w = parse_weight(sel_val)
        for item in ticked:
            item.set_weight(w)
        self._rebuild_layers_grid()
        display_w = str(w) if w is not None else 'By layer'
        self._show_message('Set line weight to {0} for {1} ticked layer(s).'.format(display_w, len(ticked)))

    # =========================================================================
    # PROFILES
    # =========================================================================

    def UIe_btn_save_profile(self, sender, e):
        dwg_filter = self._get_current_dwg_filter()
        if not dwg_filter:
            # If "All DWGs" is selected, choose the first DWG or prompt
            first_dwg = next((item.DwgName for item in self._scoped_items() if item.DwgName), None)
            if not first_dwg:
                self._show_message('No DWG layers found to save.')
                return
            dwg_filter = first_dwg

        existing = list_profiles()
        dialog = OA_ProfileDialog(mode='save', default_name=dwg_filter, existing_profiles=existing)
        dialog.Owner = self
        dialog.ShowDialog()

        if dialog.result_profile_name:
            profile_name = dialog.result_profile_name
            profile_data = create_profile(dwg_filter, self._scoped_rows())
            try:
                save_profile(profile_name, profile_data)
                self._show_message("Profile '{0}' saved successfully.".format(profile_name))
            except Exception as ex:
                self._show_message("Failed to save profile: {0}".format(ex), is_error=True)

    def UIe_btn_apply_profile(self, sender, e):
        existing = list_profiles()
        if not existing:
            self._show_message('No saved profiles found.')
            return

        dialog = OA_ProfileDialog(mode='apply', existing_profiles=existing)
        dialog.Owner = self
        dialog.ShowDialog()

        if dialog.result_profile_name:
            profile_name = dialog.result_profile_name
            try:
                profile_data = load_profile(profile_name)
                # Apply to currently filtered layers (or all layers if All selected)
                dwg_filter = self._get_current_dwg_filter()
                target_items = [
                    item for item in self._scoped_items()
                    if (not dwg_filter or item.DwgName == dwg_filter)
                ]

                target_rows = [item.row for item in target_items]
                updated_rows, matched, unmatched = apply_profile(profile_data, target_rows)

                # Update the display items with updated rows
                for item, updated in zip(target_items, updated_rows):
                    item.Visible = updated.visible
                    item.set_colour(updated.colour)
                    item.set_weight(updated.weight)

                self._rebuild_layers_grid()
                msg = "Applied profile '{0}': {1} layer(s) matched".format(profile_name, len(matched))
                if unmatched:
                    msg += ", {0} unmatched ({1})".format(len(unmatched), ', '.join(unmatched[:3]))
                self._show_message(msg)
            except Exception as ex:
                self._show_message("Failed to apply profile: {0}".format(ex), is_error=True)

    # =========================================================================
    # TARGET VIEWS PICKER
    # =========================================================================

    def UIe_btn_pick_views(self, sender, e):
        picker = OA_ViewPickerWindow(self._all_views, self.result_target_view_ids)
        picker.Owner = self
        picker.ShowDialog()

        if picker.result_selected_ids:
            self.result_target_view_ids = picker.result_selected_ids
        elif not self.result_target_view_ids and self._active_view_id:
            # Ensure at least active view is selected if user cleared all
            self.result_target_view_ids = [self._active_view_id]

        self._update_target_views_summary()
        self._refresh_scope()

    # =========================================================================
    # ACTION BAR: APPLY, RESET, CLOSE
    # =========================================================================

    def UIe_btn_apply(self, sender, e):
        current_rows = [item.row for item in self._all_layer_items]
        all_changes = compute_diff(self._original_rows, current_rows)
        # Never write layers of DWGs that are not visible in the target views.
        changes = scope_changes_to_dwgs(all_changes, self._scope_dwg_ids)

        if not changes:
            if all_changes:
                self._show_message('Staged changes are only on DWGs not visible in the target views; nothing to apply.')
            else:
                self._show_message('No layer changes staged to apply.')
            return

        if not self.result_target_view_ids:
            self._show_message('Please select at least one target view.', is_error=True)
            return

        self.result_action = 'apply'
        self.result_changes = changes
        self.Close()

    def UIe_btn_reset(self, sender, e):
        ticked = [item for item in self._layer_collection if item.IsSelected]
        if not ticked:
            self._show_message('Please tick at least one layer to reset graphic overrides.')
            return

        if not self.result_target_view_ids:
            self._show_message('Please select at least one target view.', is_error=True)
            return

        self.result_action = 'reset'
        self.result_reset_layers = [item.row for item in ticked]
        self.Close()

    def UIe_btn_close(self, sender, e):
        self.result_action = None
        self.Close()
