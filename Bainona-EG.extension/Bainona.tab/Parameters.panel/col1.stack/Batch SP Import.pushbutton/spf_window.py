# -*- coding: utf-8 -*-
"""spf_window.py -- Shared Parameter File Editor Window.

Author: Omar Abdelaziz
Modal editor dialog for Autodesk Revit shared parameter .txt files.
Inherits from bainona.wpf.OABaseWindow (Field Atlas Blue theme).

CRITICAL ARCHITECTURE RULES:
1. Pure file editor: never writes to any Revit document or model element.
2. Never changes app.SharedParametersFilename -- read only if passed as default.
3. Safe save: atomic replace via temp file with session backup.
4. Inline unsaved-changes confirmation: never uses MessageBox.Show.
5. Save is disabled while validation errors exist.
"""

import os
import sys
import time

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Windows.Forms')

from pyrevit import script
import wpf

from System.Windows import (
    Visibility,
    Clipboard
)
from System.Windows.Media import SolidColorBrush, Color
from System.Collections.ObjectModel import ObservableCollection
from Microsoft.Win32 import OpenFileDialog, SaveFileDialog

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona import sp_file_logic

PATH_XAML = os.path.join(os.path.dirname(__file__), 'SPFileEditorUI.xaml')

try:
    text_type = unicode  # noqa: F821
except NameError:
    text_type = str


# =============================================================================
# DATA CLASSES
# =============================================================================

class SPGroupItem(object):
    """Represents a parameter group entry in the left-hand ListBox."""
    def __init__(self, group_id, name, count=0, is_all=False):
        self.Id = group_id
        self.Name = name
        self.ParamCount = count
        self.IsAll = is_all
        if is_all:
            self.CountLabel = u'({0})'.format(count)
        else:
            self.CountLabel = u'({0})'.format(count)

    def __repr__(self):
        return '<SPGroupItem {0}: {1} ({2})>'.format(self.Id, self.Name, self.ParamCount)


class SPParamRow(object):
    """Represents a single parameter row in the DataGrid."""
    def __init__(self, p_dict, group_map, available_group_names, is_new=False):
        self.Guid = text_type(p_dict.get('guid', ''))
        self.OriginalGuid = self.Guid

        self.Name = text_type(p_dict.get('name', ''))
        self.OriginalName = self.Name

        self.DataType = text_type(p_dict.get('datatype', 'TEXT'))
        self.OriginalDataType = self.DataType

        self.DataCategory = text_type(p_dict.get('datacategory', ''))

        self.GroupId = p_dict.get('group_id', 1)
        self.OriginalGroupId = self.GroupId

        self.GroupName = text_type(group_map.get(self.GroupId, ''))
        self.OriginalGroupName = self.GroupName

        self.Visible = bool(p_dict.get('visible', 1))
        self.OriginalVisible = self.Visible

        self.UserModifiable = bool(p_dict.get('usermodifiable', 1))
        self.OriginalUserModifiable = self.UserModifiable

        self.Description = text_type(p_dict.get('description', ''))
        self.OriginalDescription = self.Description

        self.HideWhenNoValue = p_dict.get('hidewhennovalue', 0)

        self.IsSelected = False
        self.IsNew = is_new

        self.ValidationIcon = ''
        self.ValidationTooltip = ''
        self.ValidationColorBrush = None
        self.HasError = False
        self.HasWarning = False

        self.AvailableDataTypes = list(sp_file_logic.COMMON_DATATYPES)
        self.AvailableGroupNames = list(available_group_names)

    @property
    def IsModified(self):
        if self.IsNew:
            return True
        return (self.Name != self.OriginalName or
                self.DataType != self.OriginalDataType or
                self.GroupId != self.OriginalGroupId or
                self.GroupName != self.OriginalGroupName or
                self.Visible != self.OriginalVisible or
                self.UserModifiable != self.OriginalUserModifiable or
                self.Description != self.OriginalDescription)

    def mark_clean(self):
        self.OriginalGuid = self.Guid
        self.OriginalName = self.Name
        self.OriginalDataType = self.DataType
        self.OriginalGroupId = self.GroupId
        self.OriginalGroupName = self.GroupName
        self.OriginalVisible = self.Visible
        self.OriginalUserModifiable = self.UserModifiable
        self.OriginalDescription = self.Description
        self.IsNew = False

    def to_dict(self):
        return {
            'guid': self.Guid,
            'name': self.Name,
            'datatype': self.DataType,
            'datacategory': self.DataCategory,
            'group_id': self.GroupId,
            'visible': 1 if self.Visible else 0,
            'description': self.Description,
            'usermodifiable': 1 if self.UserModifiable else 0,
            'hidewhennovalue': 1 if self.HideWhenNoValue else 0
        }


# =============================================================================
# WINDOW IMPLEMENTATION
# =============================================================================

class OA_SPFileEditorWindow(OABaseWindow):
    """Shared Parameter File Editor modal window."""

    def __init__(self, app, initial_file=None):
        wpf.LoadComponent(self, PATH_XAML)
        OABaseWindow.__init__(self)

        self._app = app
        self._initial_file = initial_file
        self._file_path = None
        self._model = None
        self._all_params = []
        self._session_state = set()
        self._force_close = False
        self._selected_group_id = None  # None == All Groups
        self._search_text = ''
        self._group_action_mode = None  # 'add' or 'rename'
        self.result_action = None

        # Data collections for WPF binding
        self._group_collection = ObservableCollection[SPGroupItem]()
        self._param_collection = ObservableCollection[SPParamRow]()
        self.UI_groups_list.ItemsSource = self._group_collection
        self.UI_params_grid.ItemsSource = self._param_collection
        enable_range_tick(self.UI_params_grid,
                          lambda item: getattr(item, self._param_tick_property()),
                          self._set_param_ticks,
                          tick_column=(0,) + tuple(c for c in self.UI_params_grid.Columns
                                                   if c.Header in ('Visible', 'Modifiable')))

        # Pre-populate initial file or app shared parameter file
        target_file = None
        if initial_file and os.path.isfile(initial_file):
            target_file = initial_file
        elif (app and hasattr(app, 'SharedParametersFilename') and
              app.SharedParametersFilename and os.path.isfile(app.SharedParametersFilename)):
            target_file = app.SharedParametersFilename

        if target_file:
            self._load_file(target_file)
        else:
            self._init_blank_model()

    # =========================================================================
    # MODEL INITIALIZATION & LOADING
    # =========================================================================

    def _init_blank_model(self):
        """Initialize an empty in-memory shared parameter file model."""
        self._file_path = None
        self._model = {
            'meta': {'version': 2, 'minversion': 1},
            'meta_columns': ['VERSION', 'MINVERSION'],
            'groups': [{'id': 1, 'name': 'General'}],
            'group_columns': ['ID', 'NAME'],
            'columns': [
                'GUID', 'NAME', 'DATATYPE', 'DATACATEGORY', 'GROUP',
                'VISIBLE', 'DESCRIPTION', 'USERMODIFIABLE', 'HIDEWHENNOVALUE'
            ],
            'params': [],
            'unknown_lines': [],
            'header_lines': [
                u'# This is a Revit shared parameter file.',
                u'# Do not edit manually.'
            ],
            'line_ending': u'\r\n',
            'trailing_newline': True,
            'encoding': 'utf-16-le',
            'has_bom': True
        }
        self.UI_txt_file_path.Text = '(Unsaved file)'
        self.UI_lbl_format_info.Text = 'New file (UTF-16 LE BOM)'
        self._rebuild_rows_from_model()

    def _load_file(self, file_path):
        """Read and parse a shared parameter file from disk."""
        try:
            self._model = sp_file_logic.read_sp_file(file_path)
            self._file_path = os.path.abspath(file_path)
            self.UI_txt_file_path.Text = self._file_path

            # Format info badge
            enc = self._model.get('encoding', 'utf-8').upper()
            bom_str = ' (BOM)' if self._model.get('has_bom') else ''
            cols_count = len(self._model.get('columns', []))
            params_count = len(self._model.get('params', []))
            self.UI_lbl_format_info.Text = '{0}{1} \xb7 {2} cols \xb7 {3} params'.format(
                enc, bom_str, cols_count, params_count)

            self._rebuild_rows_from_model()
            self._set_status_message('Loaded file successfully.')
        except Exception as ex:
            self._alert('Could not open Shared Parameter file:\n{0}'.format(ex))

    def _rebuild_rows_from_model(self):
        """Reconstruct parameter and group item models from self._model."""
        group_map = {g['id']: g['name'] for g in self._model.get('groups', [])}
        available_group_names = [g['name'] for g in self._model.get('groups', [])]

        self._all_params = []
        for p in self._model.get('params', []):
            row = SPParamRow(p, group_map, available_group_names, is_new=False)
            self._all_params.append(row)

        self._rebuild_groups_collection()
        self._rebuild_params_collection()
        self._validate_and_refresh()

    def _sync_rows_to_model(self):
        """Sync DataGrid rows back into self._model['params']."""
        if not self._model:
            return
        # Maintain existing columns
        self._model['params'] = [r.to_dict() for r in self._all_params]

    # =========================================================================
    # REBUILD COLLECTIONS (WPF ITEMS)
    # =========================================================================

    def _rebuild_groups_collection(self):
        """Rebuild the Groups ListBox items with live parameter counts."""
        self._group_collection.Clear()
        total_count = len(self._all_params)

        # 1. <All Groups>
        all_item = SPGroupItem(None, '<All Groups>', total_count, is_all=True)
        self._group_collection.Add(all_item)

        # 2. Individual groups
        for g in self._model.get('groups', []):
            gid = g['id']
            gname = g['name']
            count = sum(1 for p in self._all_params if p.GroupId == gid)
            item = SPGroupItem(gid, gname, count, is_all=False)
            self._group_collection.Add(item)

        # Preserve selection if possible
        selected_index = 0
        if self._selected_group_id is not None:
            for idx, item in enumerate(self._group_collection):
                if item.Id == self._selected_group_id:
                    selected_index = idx
                    break
        self.UI_groups_list.SelectedIndex = selected_index
        self.UI_lbl_groups_count.Text = '{0} groups'.format(len(self._model.get('groups', [])))

    def _param_tick_property(self):
        column = self.UI_params_grid.CurrentCell.Column
        fields = {'Visible': 'Visible', 'Modifiable': 'UserModifiable'}
        return fields.get(column.Header, 'IsSelected') if column is not None else 'IsSelected'

    def _set_param_ticks(self, items, value):
        field = self._param_tick_property()
        for item in items:
            setattr(item, field, value)
        self._rebuild_params_collection()
        if field != 'IsSelected':
            self.UIe_row_field_clicked(None, None)

    def _rebuild_params_collection(self):
        """Filter self._all_params into self._param_collection."""
        self._param_collection.Clear()
        search_low = self._search_text.strip().lower()

        group_map = {g['id']: g['name'] for g in self._model.get('groups', [])}
        available_group_names = [g['name'] for g in self._model.get('groups', [])]

        for p in self._all_params:
            # Sync group name if needed
            p.GroupName = group_map.get(p.GroupId, p.GroupName)
            p.AvailableGroupNames = list(available_group_names)

            # Group filter
            if self._selected_group_id is not None and p.GroupId != self._selected_group_id:
                continue

            # Search filter (name, description, or GUID)
            if search_low:
                in_name = search_low in p.Name.lower()
                in_desc = search_low in p.Description.lower()
                in_guid = search_low in p.Guid.lower()
                if not (in_name or in_desc or in_guid):
                    continue

            self._param_collection.Add(p)

        self._refresh_counts_label()

    def _refresh_counts_label(self):
        """Update parameter counts in status and section header."""
        total = len(self._all_params)
        visible = len(self._param_collection)
        selected = sum(1 for p in self._all_params if p.IsSelected)

        group_label = 'All Groups'
        if self._selected_group_id is not None:
            for g in self._model.get('groups', []):
                if g['id'] == self._selected_group_id:
                    group_label = g['name']
                    break

        self.UI_lbl_filter_label.Text = ' ({0})'.format(group_label)
        self.UI_lbl_params_count.Text = '{0} parameters'.format(total)
        self.UI_lbl_status_counts.Text = '{0} parameter(s) total \xb7 {1} visible \xb7 {2} selected'.format(
            total, visible, selected)

        # Staged changes badge
        staged_count = sum(1 for p in self._all_params if p.IsModified)
        if staged_count > 0:
            self.UI_lbl_status_message.Text = u'\u270E {0} staged change(s)'.format(staged_count)
        else:
            self.UI_lbl_status_message.Text = u'Clean (no unsaved edits)'

    def _set_status_message(self, msg):
        self.UI_lbl_status_message.Text = msg

    # =========================================================================
    # VALIDATION & REFRESH
    # =========================================================================

    def _validate_and_refresh(self):
        """Run validation on current model state and update UI indicators."""
        self._sync_rows_to_model()
        result = sp_file_logic.validate(self._model)

        error_brush = None
        warn_brush = None
        try:
            error_brush = self.FindResource('BrandWarning')
        except Exception:
            error_brush = SolidColorBrush(Color.FromRgb(176, 48, 58))
        try:
            warn_brush = self.FindResource('BrandCaution')
        except Exception:
            warn_brush = SolidColorBrush(Color.FromRgb(138, 66, 28))
        ok_brush = None
        try:
            ok_brush = self.FindResource('BrandSuccess')
        except Exception:
            ok_brush = SolidColorBrush(Color.FromRgb(31, 107, 74))

        # Update per-row validation state
        for row in self._all_params:
            row_errors = result.errors_for_guid(row.Guid)
            row_warnings = result.warnings_for_guid(row.Guid)
            if row_errors:
                row.HasError = True
                row.HasWarning = False
                row.ValidationIcon = u'!'
                row.ValidationColorBrush = error_brush
                row.ValidationTooltip = u'\n'.join([e.message for e in row_errors])
            elif row_warnings:
                row.HasError = False
                row.HasWarning = True
                row.ValidationIcon = u'\u26A0'
                row.ValidationColorBrush = warn_brush
                row.ValidationTooltip = u'\n'.join([w.message for w in row_warnings])
            else:
                row.HasError = False
                row.HasWarning = False
                row.ValidationIcon = ''
                row.ValidationColorBrush = None
                row.ValidationTooltip = ''

        # Status bar and Save button state
        num_errors = len(result.errors)
        num_warnings = len(result.warnings)

        if num_errors > 0:
            first_err = result.errors[0].message
            self.UI_lbl_status_validation.Text = u'\u2716 {0} error(s): {1}'.format(num_errors, first_err)
            self.UI_lbl_status_validation.Foreground = error_brush
            self.UI_btn_save.IsEnabled = False
            self.UI_btn_save.ToolTip = 'Save disabled while validation errors exist.'
        elif num_warnings > 0:
            first_warn = result.warnings[0].message
            self.UI_lbl_status_validation.Text = u'\u26A0 {0} warning(s): {1}'.format(num_warnings, first_warn)
            self.UI_lbl_status_validation.Foreground = warn_brush
            self.UI_btn_save.IsEnabled = True
            self.UI_btn_save.ToolTip = 'Save changes to file.'
        else:
            self.UI_lbl_status_validation.Text = u'\u2714 Valid'
            self.UI_lbl_status_validation.Foreground = ok_brush
            self.UI_btn_save.IsEnabled = True
            self.UI_btn_save.ToolTip = 'Save changes to file.'

    # =========================================================================
    # EVENT HANDLERS: FILE I/O (OPEN / SAVE / SAVE AS)
    # =========================================================================

    def UIe_btn_open(self, sender, e):
        """Open a shared parameter file."""
        if self._has_unsaved_changes():
            self._prompt_unsaved_overlay(callback=self._execute_open)
            return
        self._execute_open()

    def _execute_open(self):
        dlg = OpenFileDialog()
        dlg.Title = 'Select Shared Parameter File (.txt)'
        dlg.Filter = 'Text Files (*.txt)|*.txt|All Files (*.*)|*.*'
        dlg.Multiselect = False
        if dlg.ShowDialog() == True:
            self._load_file(dlg.FileName)

    def UIe_btn_save(self, sender, e):
        """Save file with atomic replace and automatic session backup."""
        self._save()

    def UIe_btn_save_as(self, sender, e):
        """Save file to a new path."""
        self._save_as()

    def _save(self):
        if not self._file_path:
            return self._save_as()

        self._sync_rows_to_model()
        validation = sp_file_logic.validate(self._model)
        if not validation.is_valid:
            self._set_status_message('Cannot save: resolve validation errors first.')
            return False

        try:
            res = sp_file_logic.save_sp_file(
                self._file_path, self._model, session_state=self._session_state
            )
            for r in self._all_params:
                r.mark_clean()

            msg = 'Saved to {0}'.format(os.path.basename(self._file_path))
            if res.get('backup_path'):
                bak_name = os.path.basename(res['backup_path'])
                msg += ' (backup: {0})'.format(bak_name)
            self._set_status_message(msg)
            self._refresh_counts_label()
            return True
        except Exception as ex:
            self._alert('Save failed:\n{0}'.format(ex))
            return False

    def _save_as(self):
        dlg = SaveFileDialog()
        dlg.Title = 'Save Shared Parameter File As'
        dlg.Filter = 'Text Files (*.txt)|*.txt'
        dlg.DefaultExt = 'txt'
        if self._file_path:
            dlg.FileName = os.path.basename(self._file_path)
            dlg.InitialDirectory = os.path.dirname(self._file_path)

        if dlg.ShowDialog() == True:
            self._file_path = dlg.FileName
            self.UI_txt_file_path.Text = self._file_path
            return self._save()
        return False

    # =========================================================================
    # EVENT HANDLERS: GROUPS LIST & FILTER
    # =========================================================================

    def UIe_group_selected(self, sender, e):
        """Filter parameters by selected group in the left ListBox."""
        sel = self.UI_groups_list.SelectedItem
        if sel is None:
            return
        self._selected_group_id = sel.Id
        self._rebuild_params_collection()
        self._refresh_counts_label()

    def UIe_btn_add_group(self, sender, e):
        """Prompt for a new group name and add it."""
        self._group_action_mode = 'add'
        self.UI_lbl_group_prompt_title.Text = 'Add Parameter Group'
        self.UI_txt_group_name.Text = ''
        self.UI_panel_group_name.Visibility = Visibility.Visible
        self.UI_txt_group_name.Focus()

    def UIe_btn_rename_group(self, sender, e):
        """Prompt to rename the currently selected group."""
        sel = self.UI_groups_list.SelectedItem
        if not sel or sel.IsAll:
            self._set_status_message('Select a specific group to rename.')
            return

        self._group_action_mode = 'rename'
        self.UI_lbl_group_prompt_title.Text = 'Rename Parameter Group'
        self.UI_txt_group_name.Text = sel.Name
        self.UI_panel_group_name.Visibility = Visibility.Visible
        self.UI_txt_group_name.Focus()

    def UIe_btn_delete_group(self, sender, e):
        """Delete selected group if empty."""
        sel = self.UI_groups_list.SelectedItem
        if not sel or sel.IsAll:
            self._set_status_message('Select a specific group to delete.')
            return

        gid = sel.Id
        try:
            sp_file_logic.delete_group(self._model, gid)
            self._selected_group_id = None
            self._rebuild_groups_collection()
            self._rebuild_params_collection()
            self._validate_and_refresh()
            self._set_status_message('Deleted group "{0}".'.format(sel.Name))
        except ValueError as ex:
            self._set_status_message(str(ex))

    def UIe_btn_group_prompt_ok(self, sender, e):
        """Handle OK in Add / Rename group overlay."""
        name = self.UI_txt_group_name.Text.strip()
        self.UI_panel_group_name.Visibility = Visibility.Collapsed
        if not name:
            return

        try:
            if self._group_action_mode == 'add':
                new_g = sp_file_logic.add_group(self._model, name)
                self._selected_group_id = new_g['id']
                self._set_status_message('Created group "{0}".'.format(name))
            elif self._group_action_mode == 'rename':
                sel = self.UI_groups_list.SelectedItem
                if sel and not sel.IsAll:
                    sp_file_logic.rename_group(self._model, sel.Id, name)
                    self._set_status_message('Renamed group to "{0}".'.format(name))

            self._rebuild_groups_collection()
            self._rebuild_params_collection()
            self._validate_and_refresh()
        except Exception as ex:
            self._set_status_message(str(ex))

    def UIe_btn_group_prompt_cancel(self, sender, e):
        self.UI_panel_group_name.Visibility = Visibility.Collapsed

    # =========================================================================
    # EVENT HANDLERS: PARAMETERS ACTIONS
    # =========================================================================

    def UIe_btn_add_param(self, sender, e):
        """Add a new parameter with a fresh UUID4."""
        target_group_id = self._selected_group_id
        if target_group_id is None:
            groups = self._model.get('groups', [])
            target_group_id = groups[0]['id'] if groups else 1

        existing_names = set(p.Name.lower() for p in self._all_params)
        base = u'New Parameter'
        name = base
        c = 1
        while name.lower() in existing_names:
            c += 1
            name = u'{0} {1}'.format(base, c)

        new_dict = sp_file_logic.add_parameter(
            self._model, name, datatype='TEXT', group_id=target_group_id
        )

        group_map = {g['id']: g['name'] for g in self._model.get('groups', [])}
        available_group_names = [g['name'] for g in self._model.get('groups', [])]
        row = SPParamRow(new_dict, group_map, available_group_names, is_new=True)

        self._all_params.append(row)
        self._rebuild_groups_collection()
        self._rebuild_params_collection()
        self._validate_and_refresh()

        self.UI_params_grid.SelectedItem = row
        self.UI_params_grid.ScrollIntoView(row)
        self._set_status_message('Added parameter "{0}".'.format(name))

    def UIe_btn_duplicate_param(self, sender, e):
        """Duplicate selected parameter."""
        target = self.UI_params_grid.SelectedItem
        if not target:
            # Try first checked item
            checked = [p for p in self._all_params if p.IsSelected]
            if checked:
                target = checked[0]

        if not target:
            self._set_status_message('Select a parameter to duplicate.')
            return

        try:
            self._sync_rows_to_model()
            dup_dict = sp_file_logic.duplicate_parameter(self._model, target.Guid)
            group_map = {g['id']: g['name'] for g in self._model.get('groups', [])}
            available_group_names = [g['name'] for g in self._model.get('groups', [])]
            dup_row = SPParamRow(dup_dict, group_map, available_group_names, is_new=True)

            self._all_params.append(dup_row)
            self._rebuild_groups_collection()
            self._rebuild_params_collection()
            self._validate_and_refresh()

            self.UI_params_grid.SelectedItem = dup_row
            self.UI_params_grid.ScrollIntoView(dup_row)
            self._set_status_message('Duplicated parameter to "{0}".'.format(dup_row.Name))
        except Exception as ex:
            self._set_status_message(str(ex))

    def UIe_btn_delete_param(self, sender, e):
        """Delete checked (or currently selected) parameter(s)."""
        to_delete = [p for p in self._all_params if p.IsSelected]
        if not to_delete and self.UI_params_grid.SelectedItem:
            to_delete = [self.UI_params_grid.SelectedItem]

        if not to_delete:
            self._set_status_message('Select or check at least one parameter to delete.')
            return

        del_count = 0
        for item in to_delete:
            if item in self._all_params:
                self._all_params.remove(item)
                del_count += 1

        self._rebuild_groups_collection()
        self._rebuild_params_collection()
        self._validate_and_refresh()
        self._set_status_message(
            'Deleted {0} parameter(s) from file (existing project models retain it).'.format(del_count))

    def UIe_btn_move_group(self, sender, e):
        """Open Move to Group overlay for checked parameters."""
        checked = [p for p in self._all_params if p.IsSelected]
        if not checked and self.UI_params_grid.SelectedItem:
            checked = [self.UI_params_grid.SelectedItem]

        if not checked:
            self._set_status_message('Select or check at least one parameter to move.')
            return

        self.UI_combo_target_group.Items.Clear()
        for g in self._model.get('groups', []):
            self.UI_combo_target_group.Items.Add(g['name'])
        if self.UI_combo_target_group.Items.Count > 0:
            self.UI_combo_target_group.SelectedIndex = 0

        self.UI_lbl_move_prompt.Text = 'Move {0} parameter(s) to group:'.format(len(checked))
        self.UI_panel_move_group.Visibility = Visibility.Visible

    def UIe_btn_move_apply(self, sender, e):
        """Apply group move."""
        sel_name = self.UI_combo_target_group.SelectedItem
        self.UI_panel_move_group.Visibility = Visibility.Collapsed
        if not sel_name:
            return

        target_gid = None
        for g in self._model.get('groups', []):
            if g['name'] == sel_name:
                target_gid = g['id']
                break

        if target_gid is None:
            return

        checked = [p for p in self._all_params if p.IsSelected]
        if not checked and self.UI_params_grid.SelectedItem:
            checked = [self.UI_params_grid.SelectedItem]

        for p in checked:
            p.GroupId = target_gid
            p.GroupName = sel_name

        self._rebuild_groups_collection()
        self._rebuild_params_collection()
        self._validate_and_refresh()
        self._set_status_message('Moved {0} parameter(s) to "{1}".'.format(len(checked), sel_name))

    def UIe_btn_move_cancel(self, sender, e):
        self.UI_panel_move_group.Visibility = Visibility.Collapsed

    def UIe_btn_copy_guid(self, sender, e):
        """Copy parameter GUID to Windows clipboard."""
        try:
            # sender is Button inside row DataTemplate
            row = sender.DataContext
            if row and hasattr(row, 'Guid'):
                Clipboard.SetText(row.Guid)
                self._set_status_message('Copied GUID to clipboard: {0}'.format(row.Guid))
        except Exception as ex:
            self._set_status_message('Clipboard copy failed: {0}'.format(ex))

    # =========================================================================
    # EVENT HANDLERS: FIND & REPLACE OVERLAY
    # =========================================================================

    def UIe_btn_find_replace(self, sender, e):
        """Open the Find & Replace overlay."""
        self.UI_txt_find.Text = ''
        self.UI_txt_replace.Text = ''
        self.UI_chk_match_case.IsChecked = False
        self.UI_grid_fr_preview.ItemsSource = []
        self.UI_panel_find_replace.Visibility = Visibility.Visible
        self.UI_txt_find.Focus()

    def UIe_btn_fr_preview(self, sender, e):
        """Run preview for Find & Replace."""
        find_txt = self.UI_txt_find.Text
        replace_txt = self.UI_txt_replace.Text
        match_case = bool(self.UI_chk_match_case.IsChecked)

        self._sync_rows_to_model()
        preview = sp_file_logic.find_replace_names(
            self._model, find_txt, replace_txt, match_case=match_case, preview_only=True
        )

        display_preview = []
        for item in preview:
            valid, err = sp_file_logic.validate_parameter_name(item['new_name'])
            status = 'OK' if valid else err
            display_preview.append({
                'old_name': item['old_name'],
                'new_name': item['new_name'],
                'status': status
            })

        self.UI_grid_fr_preview.ItemsSource = display_preview
        if not display_preview:
            self._set_status_message('Find & Replace: no matching parameter names found.')

    def UIe_btn_fr_apply(self, sender, e):
        """Apply Find & Replace to all matching parameters."""
        find_txt = self.UI_txt_find.Text
        replace_txt = self.UI_txt_replace.Text
        match_case = bool(self.UI_chk_match_case.IsChecked)

        self._sync_rows_to_model()
        applied = sp_file_logic.find_replace_names(
            self._model, find_txt, replace_txt, match_case=match_case, preview_only=False
        )

        self.UI_panel_find_replace.Visibility = Visibility.Collapsed
        self._rebuild_rows_from_model()
        self._set_status_message('Find & Replace applied to {0} parameter(s).'.format(len(applied)))

    def UIe_btn_fr_cancel(self, sender, e):
        self.UI_panel_find_replace.Visibility = Visibility.Collapsed

    # =========================================================================
    # EVENT HANDLERS: GRID ROW EDITS & SEARCH
    # =========================================================================

    def UIe_row_field_changed(self, sender, e):
        self._refresh_counts_label()
        self._validate_and_refresh()

    def UIe_row_field_clicked(self, sender, e):
        self._refresh_counts_label()
        self._validate_and_refresh()

    def UIe_row_datatype_changed(self, sender, e):
        self._refresh_counts_label()
        self._validate_and_refresh()

    def UIe_row_group_changed(self, sender, e):
        combo = sender
        if combo and combo.DataContext:
            row = combo.DataContext
            # Sync GroupId from chosen GroupName
            for g in self._model.get('groups', []):
                if g['name'] == row.GroupName:
                    row.GroupId = g['id']
                    break
        self._rebuild_groups_collection()
        self._refresh_counts_label()
        self._validate_and_refresh()

    def UIe_param_check_clicked(self, sender, e):
        self._refresh_counts_label()

    def UIe_txt_search_changed(self, sender, e):
        self._search_text = self.UI_txt_search.Text
        self._rebuild_params_collection()

    def UIe_btn_clear_search(self, sender, e):
        self.UI_txt_search.Text = ''
        self._search_text = ''
        self._rebuild_params_collection()

    # =========================================================================
    # CLOSE & INLINE UNSAVED CHANGES CONFIRMATION
    # =========================================================================

    def _has_unsaved_changes(self):
        """Check whether there are modified, added, or deleted items."""
        return any(p.IsModified for p in self._all_params)

    def UIe_header_btn_close(self, sender, e):
        """Handle header X close button with inline unsaved confirm."""
        if self._force_close:
            self.Close()
            return

        if self._has_unsaved_changes():
            self.UI_panel_unsaved_confirm.Visibility = Visibility.Visible
            return

        self.Close()

    def _prompt_unsaved_overlay(self, callback=None):
        self._unsaved_callback = callback
        self.UI_panel_unsaved_confirm.Visibility = Visibility.Visible

    def UIe_btn_unsaved_save(self, sender, e):
        """User chose 'Save & Close' in the inline confirmation."""
        self.UI_panel_unsaved_confirm.Visibility = Visibility.Collapsed
        if self._save():
            self._force_close = True
            if getattr(self, '_unsaved_callback', None):
                cb = self._unsaved_callback
                self._unsaved_callback = None
                cb()
            else:
                self.Close()

    def UIe_btn_unsaved_discard(self, sender, e):
        """User chose 'Discard' in the inline confirmation."""
        self.UI_panel_unsaved_confirm.Visibility = Visibility.Collapsed
        self._force_close = True
        if getattr(self, '_unsaved_callback', None):
            cb = self._unsaved_callback
            self._unsaved_callback = None
            cb()
        else:
            self.Close()

    def UIe_btn_unsaved_keep_editing(self, sender, e):
        """User cancelled close to keep editing."""
        self.UI_panel_unsaved_confirm.Visibility = Visibility.Collapsed
        self._unsaved_callback = None
