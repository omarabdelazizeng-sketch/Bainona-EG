# -*- coding: utf-8 -*-
# Views From Levels -- main window class (UI only, no Revit writes)
# Author: Omar Abdelaziz

import os
import json
import traceback

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Data')
clr.AddReference('System.Windows.Forms')

import wpf
from System import Action
from System.Windows import Thickness
from System.Windows.Controls import CheckBox, Control
from System.Data import DataTable, DataColumn
from System.Windows.Forms import (
    OpenFileDialog,
    SaveFileDialog,
    DialogResult as WinDialogResult,
)
from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick

from Autodesk.Revit.DB import ElementId, ViewFamily
from pyrevit import script as pyscript

from bainona.ids import id_int, make_id
from oa_utils import get_all_levels

output    = pyscript.get_output()
uidoc     = __revit__.ActiveUIDocument   # noqa: F821
doc       = uidoc.Document
PATH_XAML = os.path.join(os.path.dirname(__file__), 'ViewsFromLevelsUI.xaml')

NO_TEMPLATE_LABEL = '<None>'

# (DataColumn key, ViewFamily, short label) -- order controls column order
PLAN_TYPE_KEYS = [
    ('FloorPlan',   ViewFamily.FloorPlan,   'Floor Plan'),
    ('CeilingPlan', ViewFamily.CeilingPlan, 'Ceiling Plan'),
]


class OA_ViewsFromLevelsWindow(OABaseWindow):
    """
    OA-Tools Views From Levels -- UI only.

    Collects level selection and discipline configuration from the user.
    When Generate is clicked: validates, stores the task list in
    self.result_params, and closes. The caller (script.py main()) reads
    result_params and runs all Revit transactions in the proper API context.

    self.result_params is None if the user cancelled.
    """

    def __init__(self, plan_types, template_dict):
        wpf.LoadComponent(self, PATH_XAML)

        super(OA_ViewsFromLevelsWindow, self).__init__()   # injects OAStyles

        self._template_dict  = template_dict   # { name: ElementId }
        self._plan_types     = plan_types       # { ViewFamily: ViewFamilyType }
        self._dt_disciplines = None
        self.result_params   = None             # set on Generate, None if cancelled

        self._load_levels()
        self._build_discipline_table()
        self._update_status()

    # =========================================================================
    # [A] SETUP
    # =========================================================================

    def _load_levels(self):
        """Populates the left panel with one CheckBox per level, sorted by elevation."""
        self.UI_levels_panel.Children.Clear()
        levels = get_all_levels(doc)
        for level in levels:
            cb            = CheckBox()
            cb.Content    = level.Name
            cb.Tag        = id_int(level.Id)
            cb.IsChecked  = True
            cb.SetResourceReference(Control.ForegroundProperty, 'TextPrimary')
            cb.Margin     = Thickness(0, 3, 0, 3)
            cb.Checked   += self._on_level_toggled
            cb.Unchecked += self._on_level_toggled
            self.UI_levels_panel.Children.Add(cb)
        output.print_md('&nbsp;&nbsp;&nbsp;[OK] Loaded {0} levels'.format(len(levels)))

    def _build_discipline_table(self):
        """Creates the DataTable that backs the disciplines DataGrid."""
        dt = DataTable('Disciplines')
        dt.Columns.Add(DataColumn('Enabled',        bool))
        dt.Columns.Add(DataColumn('Name',           str))
        dt.Columns.Add(DataColumn('Prefix',         str))
        dt.Columns.Add(DataColumn('Suffix',         str))
        dt.Columns.Add(DataColumn('FloorPlan',      bool))
        dt.Columns.Add(DataColumn('CeilingPlan',    bool))
        dt.Columns.Add(DataColumn('FPTemplateName', str))
        dt.Columns.Add(DataColumn('CPTemplateName', str))

        self._dt_disciplines = dt
        self.UI_disciplines_grid.ItemsSource = dt.DefaultView
        enable_range_tick(self.UI_disciplines_grid, lambda row: bool(row[self._discipline_tick_key()]),
                          self._set_discipline_ticks,
                          tick_column=tuple(self._DT_KEYS.index(k) for k in
                                            ('Enabled', 'FloorPlan', 'CeilingPlan')))

        template_names = [NO_TEMPLATE_LABEL] + sorted(self._template_dict.keys())
        col_fp = self._get_column(self.UI_disciplines_grid, 'FP Template')
        col_cp = self._get_column(self.UI_disciplines_grid, 'CP Template')
        if col_fp: col_fp.ItemsSource = template_names
        if col_cp: col_cp.ItemsSource = template_names

        self._add_row(True, 'HVAC',          '', '_HVAC', True,  False, NO_TEMPLATE_LABEL, NO_TEMPLATE_LABEL)
        self._add_row(True, 'Plumbing',      '', '_PLB',  True,  False, NO_TEMPLATE_LABEL, NO_TEMPLATE_LABEL)
        self._add_row(True, 'Electrical',    '', '_EL',   True,  False, NO_TEMPLATE_LABEL, NO_TEMPLATE_LABEL)
        self._add_row(True, 'Fire Fighting', '', '_FF',   True,  False, NO_TEMPLATE_LABEL, NO_TEMPLATE_LABEL)

    def _add_row(self, enabled, name, prefix, suffix, fp, cp, fp_template, cp_template):
        """Appends one discipline row to the DataTable."""
        row = self._dt_disciplines.NewRow()
        row['Enabled']        = enabled
        row['Name']           = name
        row['Prefix']         = prefix
        row['Suffix']         = suffix
        row['FloorPlan']      = fp
        row['CeilingPlan']    = cp
        row['FPTemplateName'] = fp_template
        row['CPTemplateName'] = cp_template
        self._dt_disciplines.Rows.Add(row)

    # =========================================================================
    # [B] STATUS BAR
    # =========================================================================

    def _update_status(self):
        """Recalculates and displays the view count summary in the status bar."""
        try:
            levels_sel  = len(self._get_selected_levels())
            disciplines = self._get_enabled_disciplines()
            total_views = 0
            for d in disciplines:
                types = sum(1 for col_key, family, _ in PLAN_TYPE_KEYS
                            if d[col_key] and family in self._plan_types)
                total_views += levels_sel * types
            self.UI_status_label.Text = (
                '{0} levels  --  {1} disciplines enabled  --  '
                'Will create: {2} views'.format(levels_sel, len(disciplines), total_views)
            )
        except Exception:
            output.print_md('**[WARN] Could not update view count:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))

    # =========================================================================
    # [C] UTILITY HELPERS
    # =========================================================================

    # _get_column, _confirm, and _alert are inherited from OABaseWindow.

    def _get_selected_levels(self):
        """Returns Level elements for all checked level checkboxes."""
        result = []
        for cb in self.UI_levels_panel.Children:
            if cb.IsChecked:
                level = doc.GetElement(make_id(int(cb.Tag)))
                if level:
                    result.append(level)
        return result

    def _get_enabled_disciplines(self):
        """Returns a list of dicts for all enabled discipline rows."""
        result = []
        for dr in self._dt_disciplines.Rows:
            if bool(dr['Enabled']):
                result.append({
                    'Name':           str(dr['Name']),
                    'Prefix':         str(dr['Prefix']),
                    'Suffix':         str(dr['Suffix']),
                    'FloorPlan':      bool(dr['FloorPlan']),
                    'CeilingPlan':    bool(dr['CeilingPlan']),
                    'FPTemplateName': str(dr['FPTemplateName']),
                    'CPTemplateName': str(dr['CPTemplateName']),
                })
        return result

    def _configuration_warnings(self, enabled_only=False):
        warnings = []
        for dr in self._dt_disciplines.Rows:
            if enabled_only and not bool(dr['Enabled']):
                continue
            for col_key, family, label in PLAN_TYPE_KEYS:
                if not bool(dr[col_key]):
                    continue
                if family not in self._plan_types:
                    warnings.append('{0}: {1} plan type is missing; views will be skipped'.format(
                        dr['Name'], label))
                key = 'FPTemplateName' if col_key == 'FloorPlan' else 'CPTemplateName'
                name = str(dr[key])
                if name and name != NO_TEMPLATE_LABEL and name not in self._template_dict:
                    warnings.append('{0}: {1} template "{2}" is missing; no template will be applied'.format(
                        dr['Name'], label, name))
        return warnings

    def _get_all_rows_for_preset(self):
        """Returns ALL rows (enabled or not) serialised for JSON preset save."""
        result = []
        for dr in self._dt_disciplines.Rows:
            result.append({
                'enabled':      bool(dr['Enabled']),
                'name':         str(dr['Name']),
                'prefix':       str(dr['Prefix']),
                'suffix':       str(dr['Suffix']),
                'floor_plan':   bool(dr['FloorPlan']),
                'ceiling_plan': bool(dr['CeilingPlan']),
                'fp_template':  str(dr['FPTemplateName']),
                'cp_template':  str(dr['CPTemplateName']),
            })
        return result

    # =========================================================================
    # [D] LEVEL EVENTS
    # =========================================================================

    def _on_level_toggled(self, sender, e):
        self._update_status()

    def UIe_select_all_levels(self, sender, e):
        for cb in self.UI_levels_panel.Children:
            cb.IsChecked = True
        self._update_status()

    def UIe_deselect_all_levels(self, sender, e):
        for cb in self.UI_levels_panel.Children:
            cb.IsChecked = False
        self._update_status()

    # =========================================================================
    # [E] DISCIPLINE GRID EVENTS
    # =========================================================================

    # DataTable column key in the same order as XAML columns
    _DT_KEYS = ['Enabled', 'Name', 'Prefix', 'Suffix',
                'FloorPlan', 'CeilingPlan', 'FPTemplateName', 'CPTemplateName']

    def _discipline_tick_key(self):
        column = self.UI_disciplines_grid.CurrentCell.Column
        for index, candidate in enumerate(self.UI_disciplines_grid.Columns):
            if candidate is column and index < len(self._DT_KEYS):
                key = self._DT_KEYS[index]
                if key in ('Enabled', 'FloorPlan', 'CeilingPlan'):
                    return key
        return 'Enabled'

    def _set_discipline_ticks(self, items, value):
        key = self._discipline_tick_key()
        for row in items:
            row[key] = value
        self.UI_disciplines_grid.Items.Refresh()
        self._update_status()

    def UIe_disciplines_cell_edit_ending(self, sender, e):
        if str(e.EditAction) != 'Commit':
            return

        # Identify which DataTable column was edited by XAML column index
        col_idx = -1
        for i, col in enumerate(self.UI_disciplines_grid.Columns):
            if col is e.Column:
                col_idx = i
                break

        edited_row    = e.Row.Item
        selected_rows = list(self.UI_disciplines_grid.SelectedItems)

        def _apply():
            self._update_status()
            if len(selected_rows) <= 1 or col_idx < 0 or col_idx >= len(self._DT_KEYS):
                return
            key = self._DT_KEYS[col_idx]
            try:
                value = edited_row[key]
                for row in selected_rows:
                    if row is not edited_row:
                        try:
                            row[key] = value
                        except Exception:
                            pass
            except Exception:
                pass

        self.Dispatcher.BeginInvoke(Action(_apply))

    def UIe_btn_add_discipline(self, sender, e):
        self._add_row(True, 'New Discipline', '', '_NEW', True, False, NO_TEMPLATE_LABEL, NO_TEMPLATE_LABEL)
        self._update_status()

    def UIe_btn_remove_discipline(self, sender, e):
        selected = self.UI_disciplines_grid.SelectedItem
        if selected is None:
            self._alert('Select a row to remove.')
            return
        try:
            self._dt_disciplines.Rows.Remove(selected.Row)
        except Exception as ex:
            output.print_md('**[WARN] Could not remove row: {0}**'.format(str(ex)))
        self._update_status()

    # =========================================================================
    # [F] PRESET LOAD / SAVE  (file I/O only -- no Revit API)
    # =========================================================================

    def UIe_btn_load_preset(self, sender, e):
        try:
            dlg        = OpenFileDialog()
            dlg.Filter = 'JSON Preset (*.json)|*.json'
            dlg.Title  = 'Load Discipline Preset'
            if dlg.ShowDialog() != WinDialogResult.OK:
                return
            with open(dlg.FileName, 'r') as f:
                data = json.load(f)
            if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
                raise ValueError('Preset must be a list of objects.')
            for item in data:
                for key in ('enabled', 'floor_plan', 'ceiling_plan'):
                    if key in item and not isinstance(item[key], bool):
                        raise ValueError('Preset {0} must be true or false.'.format(key))
                for key in ('name', 'prefix', 'suffix', 'fp_template', 'cp_template'):
                    if key in item and not isinstance(item[key], basestring):  # noqa: F821
                        raise ValueError('Preset {0} must be text.'.format(key))
            self._dt_disciplines.Rows.Clear()
            for item in data:
                self._add_row(
                    item.get('enabled',      True),
                    item.get('name',         ''),
                    item.get('prefix',       ''),
                    item.get('suffix',       ''),
                    item.get('floor_plan',   True),
                    item.get('ceiling_plan', False),
                    item.get('fp_template',  NO_TEMPLATE_LABEL),
                    item.get('cp_template',  NO_TEMPLATE_LABEL),
                )
            self._update_status()
            output.print_md('**[OK] Preset loaded: {0}**'.format(dlg.FileName))
            warnings = self._configuration_warnings()
            if warnings:
                for warning in warnings:
                    output.print_md('**[WARN] {0}**'.format(warning))
                self._alert('Preset loaded with warnings:\n' + '\n'.join(warnings))
        except Exception as ex:
            output.print_md('**[ERROR] Load preset: {0}**'.format(str(ex)))
            self._alert('Could not load preset:\n{0}'.format(str(ex)))

    def UIe_btn_save_preset(self, sender, e):
        _save_preset_to_file(self._get_all_rows_for_preset())

    # =========================================================================
    # [G] GENERATE -- validate, store task list, close
    #     All Revit writes happen in script.py main() after ShowDialog() returns
    # =========================================================================

    def UIe_btn_generate(self, sender, e):
        selected_levels = self._get_selected_levels()
        if not selected_levels:
            self._alert('Select at least one level.')
            return

        disciplines = self._get_enabled_disciplines()
        if not disciplines:
            self._alert('Enable at least one discipline row.')
            return

        tasks = []
        for level in selected_levels:
            for disc in disciplines:
                for col_key, family, label in PLAN_TYPE_KEYS:
                    if disc[col_key] and family in self._plan_types:
                        tasks.append((level, disc, family, label))

        warnings = self._configuration_warnings(enabled_only=True)
        if not tasks:
            self._alert(
                'No valid combinations found.\n'
                'Check that at least one plan type (FP / CP) is ticked\n'
                'for each enabled discipline.'
                + ('\n\n' + '\n'.join(warnings) if warnings else ''))
            return

        message = ('This will create {0} view(s) across {1} level(s) '
                   'and {2} discipline(s).'.format(
                       len(tasks), len(selected_levels), len(disciplines)))
        if warnings:
            message += '\n\nWarnings:\n' + '\n'.join(warnings)
            for warning in warnings:
                output.print_md('**[WARN] {0}**'.format(warning))
        if not self._confirm(message + '\n\nContinue?'):
            return

        self.result_params = {
            'tasks':            tasks,
            'disciplines_data': self._get_all_rows_for_preset(),
        }
        self.Close()

    # =========================================================================
    # [H] HEADER + FOOTER
    # =========================================================================

    # UIe_header_drag, UIe_header_btn_minimize, and UIe_header_btn_maximize
    # are inherited from OABaseWindow.

    def UIe_resize_drag(self, sender, e):
        self.Width  = max(780, self.Width  + e.HorizontalChange)
        self.Height = max(460, self.Height + e.VerticalChange)

    # UIe_header_btn_close is inherited from OABaseWindow.

    def UIe_btn_cancel(self, sender, e):
        self.Close()


# =============================================================================
# MODULE-LEVEL HELPER  (used by both the Save button and script.py)
# =============================================================================

def _save_preset_to_file(disciplines_data):
    """Saves a discipline list to a user-chosen JSON file."""
    try:
        dlg            = SaveFileDialog()
        dlg.Filter     = 'JSON Preset (*.json)|*.json'
        dlg.Title      = 'Save Discipline Preset'
        dlg.DefaultExt = 'json'
        if dlg.ShowDialog() != WinDialogResult.OK:
            return
        with open(dlg.FileName, 'w') as f:
            json.dump(disciplines_data, f, indent=2)
        output.print_md('**[OK] Preset saved: {0}**'.format(dlg.FileName))
    except Exception as ex:
        output.print_md('**[ERROR] Save preset: {0}**'.format(str(ex)))
