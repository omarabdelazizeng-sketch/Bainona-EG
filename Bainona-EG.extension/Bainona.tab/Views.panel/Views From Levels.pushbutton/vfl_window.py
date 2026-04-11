# -*- coding: ascii -*-
# Views From Levels -- main window class
# Author: Omar Abdelaziz

import os
import sys
import json
import traceback

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Data')
clr.AddReference('System.Windows.Forms')

import wpf
from System import Action
from System.Windows import Window, MessageBox, MessageBoxButton, MessageBoxResult
from System.Windows.Controls import CheckBox
from System.Windows.Input import MouseButtonState
from System.Windows.Threading import DispatcherPriority
from System.Data import DataTable, DataColumn
from System.Windows.Forms import (
    OpenFileDialog,
    SaveFileDialog,
    DialogResult as WinDialogResult,
)

from Autodesk.Revit.DB import (
    ElementId,
    Transaction,
    TransactionGroup,
    ViewFamily,
    ViewPlan,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from oa_utils import (
    get_view_templates,
    get_all_levels,
    get_plan_view_types,
    make_unique_view_name,
)

output    = pyscript.get_output()
uidoc     = __revit__.ActiveUIDocument   # noqa: F821
doc       = uidoc.Document
PATH_XAML = os.path.join(os.path.dirname(__file__), 'ViewsFromLevelsUI.xaml')

NO_TEMPLATE_LABEL = '<None>'

# (DataColumn key, ViewFamily, short label) -- order controls column order
PLAN_TYPE_KEYS = [
    ('FloorPlan',      ViewFamily.FloorPlan,      'Floor Plan'),
    ('CeilingPlan',    ViewFamily.CeilingPlan,    'Ceiling Plan'),
    ('StructuralPlan', ViewFamily.StructuralPlan, 'Structural Plan'),
]


class OA_ViewsFromLevelsWindow(Window):
    """
    OA-Tools Views From Levels window.

    Lets the user pick levels and configure a discipline table (name,
    prefix, suffix, plan types, view template). Clicking Generate creates
    one ViewPlan per level x discipline x plan-type combination inside a
    TransactionGroup (single undo action). A progress bar tracks completion
    in real-time. After generation the user is asked whether to save the
    discipline table as a reusable preset.
    """

    def __init__(self):
        wpf.LoadComponent(self, PATH_XAML)

        self._template_dict  = {}   # { name: ElementId }
        self._plan_types     = {}   # { ViewFamily: ViewFamilyType }
        self._dt_disciplines = None

        self._load_supporting_data()
        self._load_levels()
        self._build_discipline_table()
        self._update_status()

    # =========================================================================
    # [A] SETUP
    # =========================================================================

    def _load_supporting_data(self):
        """Reads view templates and available plan view types from the model."""
        self._template_dict = get_view_templates(doc)
        self._plan_types    = get_plan_view_types(doc)
        output.print_md('&nbsp;&nbsp;&nbsp;[OK] Templates: {0} | Plan types available: {1}'.format(
            len(self._template_dict), len(self._plan_types)))

    def _load_levels(self):
        """Populates the left panel with one CheckBox per level, sorted by elevation."""
        self.UI_levels_panel.Children.Clear()
        levels = get_all_levels(doc)
        for level in levels:
            cb           = CheckBox()
            cb.Content   = level.Name
            cb.Tag       = level.Id.IntegerValue
            cb.IsChecked = True
            cb.Foreground = self.Resources['white']
            cb.Margin    = System.Windows.Thickness(0, 3, 0, 3)
            cb.Checked   += self._on_level_toggled
            cb.Unchecked += self._on_level_toggled
            self.UI_levels_panel.Children.Add(cb)
        output.print_md('&nbsp;&nbsp;&nbsp;[OK] Loaded {0} levels'.format(len(levels)))

    def _build_discipline_table(self):
        """Creates the DataTable that backs the disciplines DataGrid."""
        dt = DataTable('Disciplines')
        dt.Columns.Add(DataColumn('Enabled',          bool))
        dt.Columns.Add(DataColumn('Name',             str))
        dt.Columns.Add(DataColumn('Prefix',           str))
        dt.Columns.Add(DataColumn('Suffix',           str))
        dt.Columns.Add(DataColumn('FloorPlan',        bool))
        dt.Columns.Add(DataColumn('CeilingPlan',      bool))
        dt.Columns.Add(DataColumn('StructuralPlan',   bool))
        dt.Columns.Add(DataColumn('ViewTemplateName', str))

        self._dt_disciplines = dt
        self.UI_disciplines_grid.ItemsSource = dt.DefaultView

        # Populate template combo column
        template_names = [NO_TEMPLATE_LABEL] + sorted(self._template_dict.keys())
        col = self._get_column(self.UI_disciplines_grid, 'View Template')
        if col:
            col.ItemsSource = template_names

        # Seed with common MEP disciplines as a starting point
        self._add_row(True, 'HVAC',          '', '_HVAC', True,  False, False, NO_TEMPLATE_LABEL)
        self._add_row(True, 'Plumbing',      '', '_PLB',  True,  False, False, NO_TEMPLATE_LABEL)
        self._add_row(True, 'Electrical',    '', '_EL',   True,  False, False, NO_TEMPLATE_LABEL)
        self._add_row(True, 'Fire Fighting', '', '_FF',   True,  False, False, NO_TEMPLATE_LABEL)

    def _add_row(self, enabled, name, prefix, suffix, fp, cp, sp, template):
        """Appends one discipline row to the DataTable."""
        row = self._dt_disciplines.NewRow()
        row['Enabled']          = enabled
        row['Name']             = name
        row['Prefix']           = prefix
        row['Suffix']           = suffix
        row['FloorPlan']        = fp
        row['CeilingPlan']      = cp
        row['StructuralPlan']   = sp
        row['ViewTemplateName'] = template
        self._dt_disciplines.Rows.Add(row)

    # =========================================================================
    # [B] STATUS BAR
    # =========================================================================

    def _update_status(self):
        """Recalculates and displays the view count summary in the status bar."""
        try:
            levels_sel  = sum(1 for cb in self.UI_levels_panel.Children if cb.IsChecked)
            disciplines = self._get_enabled_disciplines()
            total_views = 0
            for d in disciplines:
                types = sum(1 for col_key, _, _ in PLAN_TYPE_KEYS if d[col_key])
                total_views += levels_sel * types
            self.UI_status_label.Text = (
                '{0} levels  --  {1} disciplines enabled  --  '
                'Will create: {2} views'.format(levels_sel, len(disciplines), total_views)
            )
        except Exception:
            pass

    # =========================================================================
    # [C] UTILITY HELPERS
    # =========================================================================

    def _get_column(self, datagrid, header_text):
        """Returns the DataGridColumn whose Header matches header_text, or None."""
        for col in datagrid.Columns:
            if str(col.Header) == header_text:
                return col
        return None

    def _confirm(self, message):
        """Shows a Yes/No MessageBox. Returns True if user clicks Yes."""
        result = MessageBox.Show(message, 'OA-Tools | Views From Levels', MessageBoxButton.YesNo)
        return result == MessageBoxResult.Yes

    def _alert(self, message):
        """Shows an OK MessageBox."""
        MessageBox.Show(message, 'OA-Tools | Views From Levels', MessageBoxButton.OK)

    def _noop(self):
        """No-op used as dispatcher flush target."""
        pass

    def _get_selected_levels(self):
        """Returns Level elements for all checked level checkboxes."""
        result = []
        for cb in self.UI_levels_panel.Children:
            if cb.IsChecked:
                level = doc.GetElement(ElementId(int(cb.Tag)))
                if level:
                    result.append(level)
        return result

    def _get_enabled_disciplines(self):
        """Returns a list of dicts for all enabled discipline rows."""
        result = []
        for dr in self._dt_disciplines.Rows:
            if bool(dr['Enabled']):
                result.append({
                    'Name':             str(dr['Name']),
                    'Prefix':           str(dr['Prefix']),
                    'Suffix':           str(dr['Suffix']),
                    'FloorPlan':        bool(dr['FloorPlan']),
                    'CeilingPlan':      bool(dr['CeilingPlan']),
                    'StructuralPlan':   bool(dr['StructuralPlan']),
                    'ViewTemplateName': str(dr['ViewTemplateName']),
                })
        return result

    def _set_ui_busy(self, busy):
        """Disables / re-enables all controls during generation."""
        self.UI_btn_generate.IsEnabled          = not busy
        self.UI_btn_load_preset.IsEnabled       = not busy
        self.UI_btn_save_preset.IsEnabled       = not busy
        self.UI_btn_add_discipline.IsEnabled    = not busy
        self.UI_btn_remove_discipline.IsEnabled = not busy
        self.UI_disciplines_grid.IsEnabled      = not busy
        self.UI_levels_panel.IsEnabled          = not busy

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

    def UIe_disciplines_cell_edit_ending(self, sender, e):
        if str(e.EditAction) == 'Commit':
            self.Dispatcher.BeginInvoke(Action(self._update_status))

    def UIe_btn_add_discipline(self, sender, e):
        self._add_row(True, 'New Discipline', '', '_NEW', True, False, False, NO_TEMPLATE_LABEL)
        self._update_status()

    def UIe_btn_remove_discipline(self, sender, e):
        selected = self.UI_disciplines_grid.SelectedItem
        if selected is None:
            self._alert('Select a row to remove.')
            return
        try:
            # Match by Name + Suffix to find the underlying DataRow
            target_name   = str(selected['Name'])
            target_suffix = str(selected['Suffix'])
            for dr in list(self._dt_disciplines.Rows):
                if str(dr['Name']) == target_name and str(dr['Suffix']) == target_suffix:
                    self._dt_disciplines.Rows.Remove(dr)
                    break
        except Exception as ex:
            output.print_md('**[WARN] Could not remove row: {0}**'.format(str(ex)))
        self._update_status()

    # =========================================================================
    # [F] PRESET LOAD / SAVE
    # =========================================================================

    def UIe_btn_load_preset(self, sender, e):
        """Loads a previously saved JSON preset into the discipline table."""
        try:
            dlg        = OpenFileDialog()
            dlg.Filter = 'JSON Preset (*.json)|*.json'
            dlg.Title  = 'Load Discipline Preset'
            if dlg.ShowDialog() != WinDialogResult.OK:
                return
            with open(dlg.FileName, 'r') as f:
                data = json.load(f)
            self._dt_disciplines.Rows.Clear()
            for item in data:
                self._add_row(
                    item.get('enabled',         True),
                    item.get('name',            ''),
                    item.get('prefix',          ''),
                    item.get('suffix',          ''),
                    item.get('floor_plan',      True),
                    item.get('ceiling_plan',    False),
                    item.get('structural_plan', False),
                    item.get('template',        NO_TEMPLATE_LABEL),
                )
            self._update_status()
            output.print_md('**[OK] Preset loaded: {0}**'.format(dlg.FileName))
        except Exception as ex:
            output.print_md('**[ERROR] Load preset: {0}**'.format(str(ex)))
            self._alert('Could not load preset:\n{0}'.format(str(ex)))

    def UIe_btn_save_preset(self, sender, e):
        self._save_preset()

    def _save_preset(self):
        """Saves the current discipline table to a JSON file."""
        try:
            dlg            = SaveFileDialog()
            dlg.Filter     = 'JSON Preset (*.json)|*.json'
            dlg.Title      = 'Save Discipline Preset'
            dlg.DefaultExt = 'json'
            if dlg.ShowDialog() != WinDialogResult.OK:
                return
            data = []
            for dr in self._dt_disciplines.Rows:
                data.append({
                    'enabled':         bool(dr['Enabled']),
                    'name':            str(dr['Name']),
                    'prefix':          str(dr['Prefix']),
                    'suffix':          str(dr['Suffix']),
                    'floor_plan':      bool(dr['FloorPlan']),
                    'ceiling_plan':    bool(dr['CeilingPlan']),
                    'structural_plan': bool(dr['StructuralPlan']),
                    'template':        str(dr['ViewTemplateName']),
                })
            with open(dlg.FileName, 'w') as f:
                json.dump(data, f, indent=2)
            output.print_md('**[OK] Preset saved: {0}**'.format(dlg.FileName))
        except Exception as ex:
            output.print_md('**[ERROR] Save preset: {0}**'.format(str(ex)))
            self._alert('Could not save preset:\n{0}'.format(str(ex)))

    # =========================================================================
    # [G] GENERATE
    # =========================================================================

    def UIe_btn_generate(self, sender, e):
        """Validates inputs, confirms, runs generation, then offers preset save."""

        # --- Validate ---
        selected_levels = self._get_selected_levels()
        if not selected_levels:
            self._alert('Select at least one level.')
            return

        disciplines = self._get_enabled_disciplines()
        if not disciplines:
            self._alert('Enable at least one discipline row.')
            return

        # Build full task list (level x discipline x plan-type)
        tasks = []
        for level in selected_levels:
            for disc in disciplines:
                for col_key, family, label in PLAN_TYPE_KEYS:
                    if disc[col_key] and family in self._plan_types:
                        tasks.append((level, disc, family, label))

        if not tasks:
            self._alert(
                'No valid combinations found.\n'
                'Check that at least one plan type (FP / CP / SP) is ticked\n'
                'for each enabled discipline.')
            return

        # --- Confirm ---
        if not self._confirm(
            'This will create {0} view(s) across {1} level(s) '
            'and {2} discipline(s).\n\nContinue?'.format(
                len(tasks), len(selected_levels), len(disciplines))):
            return

        # --- Run ---
        output.print_md('**[G] Generating {0} views...**'.format(len(tasks)))
        self._set_ui_busy(True)
        self.UI_progress_bar.Value  = 0
        self.UI_progress_label.Text = '0%'

        try:
            created, errors = self._run_generation(tasks)
        except Exception as ex:
            output.print_md('**[ERROR] [G] Generation failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('OA-Tools Error [Views From Levels]', str(ex))
            self._set_ui_busy(False)
            return

        self._set_ui_busy(False)

        # --- Summary ---
        output.print_md('---')
        output.print_md(
            '## Generation Summary\n| | |\n|---|---|\n'
            '| Created | {0} |\n| Errors  | {1} |'.format(created, errors))

        # --- Offer preset save ---
        if self._confirm(
            '{0} view(s) created{1}.\n\n'
            'Would you like to save the current discipline setup as a preset\n'
            'so you can reuse it on future projects?'.format(
                created,
                ' ({0} errors -- see output panel)'.format(errors) if errors else '')):
            self._save_preset()

    def _run_generation(self, tasks):
        """
        Creates one ViewPlan per task inside individual Transactions wrapped
        in a single TransactionGroup (appears as one entry on the undo stack).
        Updates the progress bar after each view.
        Returns (created_count, error_count).
        """
        total   = len(tasks)
        created = 0
        errors  = 0

        tg = TransactionGroup(doc, 'OA-Tools: Views From Levels')
        tg.Start()

        for i, (level, disc, family, type_label) in enumerate(tasks):
            vft          = self._plan_types[family]
            desired_name = '{0}{1}{2}'.format(disc['Prefix'], level.Name, disc['Suffix'])

            t = Transaction(doc, 'Create: {0}'.format(desired_name))
            try:
                t.Start()

                new_view      = ViewPlan.Create(doc, vft.Id, level.Id)
                new_view.Name = make_unique_view_name(doc, desired_name)

                tmpl_name = disc['ViewTemplateName']
                if tmpl_name and tmpl_name != NO_TEMPLATE_LABEL and tmpl_name in self._template_dict:
                    new_view.ViewTemplateId = self._template_dict[tmpl_name]

                t.Commit()
                created += 1
                output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0}  ({1})'.format(
                    new_view.Name, type_label))

            except Exception as ex:
                try:
                    t.RollBack()
                except Exception:
                    pass
                errors += 1
                output.print_md('&nbsp;&nbsp;&nbsp;[ERROR] {0} ({1}): {2}'.format(
                    desired_name, type_label, str(ex)))

            # --- Update progress bar ---
            pct = int((i + 1) * 100.0 / total)
            self.UI_progress_bar.Value  = pct
            self.UI_progress_label.Text = '{0}%'.format(pct)
            # Flush render queue so the bar visually updates between views
            self.Dispatcher.Invoke(DispatcherPriority.Render, Action(self._noop))

        tg.Assimilate()
        return created, errors

    # =========================================================================
    # [H] HEADER + FOOTER
    # =========================================================================

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()

    def UIe_header_btn_close(self, sender, e):
        self.Close()
        sys.exit()

    def UIe_btn_cancel(self, sender, e):
        self.Close()
