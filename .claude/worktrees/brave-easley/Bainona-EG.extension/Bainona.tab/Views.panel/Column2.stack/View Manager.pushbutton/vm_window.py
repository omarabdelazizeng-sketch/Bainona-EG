# -*- coding: ascii -*-
# View Manager -- main window class
# Author: Omar Abdelaziz

import os
import traceback

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Windows.Forms')

import wpf
from System import Action
from System.Windows import Window, MessageBox, MessageBoxButton, MessageBoxResult, WindowState
from System.Windows.Input import MouseButtonState

from Autodesk.Revit.DB import ElementId, Transaction
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from oa_utils import (
    get_all_views,
    get_view_templates,
    get_scope_boxes,
    get_user_worksets,
)
from vm_constants import (
    NO_TEMPLATE_LABEL,
    NO_WORKSET_LABEL,
    NO_SCOPE_BOX_LABEL,
    VIEW_SCALES,
    YES_NO,
)
from vm_writers import apply_row_to_view, write_view_template
from vm_operations import rename_views
from vm_tables import build_views_datatable, build_templates_datatable
from vm_dialogs import OA_RenameDialog

output    = pyscript.get_output()
uidoc     = __revit__.ActiveUIDocument   # noqa: F821
doc       = uidoc.Document
PATH_XAML = os.path.join(os.path.dirname(__file__), 'ViewManagerUI.xaml')


class OA_ViewManagerWindow(Window):
    """
    OA-Tools View Manager main window.

    Architecture:
      - ItemsSource for both grids is a DataTable.DefaultView (DataView).
        WPF binds DataRowView properties natively.
      - Dirty tracking: UIe_views_cell_edit_ending captures the ElementId from
        e.Row.Item on every Commit action and adds it to _dirty_ids.
        DataTable.RowChanged is NOT subscribed -- it fires synchronously during
        WPF edit operations and touching the visual tree from inside it causes
        re-entrancy that crashes Revit.
      - Status updates are always deferred via Dispatcher.BeginInvoke so they
        never run mid-event.
      - Apply: one bulk Transaction over all dirty rows, then grid rebuild.
      - Template apply: a separate Transaction (does not go through the dirty set).
    """

    def __init__(self):
        wpf.LoadComponent(self, PATH_XAML)

        self._dirty_ids          = set()   # int ElementIds with pending changes
        self._is_loading         = False   # True while populating DataTable (suppresses events)
        self._template_dict      = {}      # { name: ElementId }  -- loaded once
        self._workset_dict       = {}      # { name: WorksetId }  -- loaded once
        self._scope_box_dict     = {}      # { name: ElementId }  -- loaded once
        self._all_views          = []      # cached view list -- shared between both grids
        self._dt_views           = None    # DataTable for Views tab
        self._dt_templates       = None    # DataTable for Templates tab
        self._active_type_filter = ''      # '' = All; otherwise a ViewTypeName string
        self._search_text        = ''      # current search box text

        self._initial_load()

    # =========================================================================
    # [A] SETUP -- initial data load
    # =========================================================================

    def _initial_load(self):
        """Entry point: loads all model data and populates both grids."""
        output.print_md('**[6-A] View Manager -- loading...**')
        try:
            self._load_supporting_data()
        except Exception:
            output.print_md('**[ERROR] [6-A] Supporting data load failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        try:
            self._load_views_grid()
        except Exception:
            output.print_md('**[ERROR] [6-A] Views grid load failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        try:
            self._load_templates_grid()
        except Exception:
            output.print_md('**[ERROR] [6-A] Templates grid load failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        self._update_status()
        output.print_md('**[6-A] View Manager -- ready.**')

    def _load_supporting_data(self):
        """
        Reads templates, worksets, scope boxes.
        Sets ItemsSource on all dynamic combo columns in the views grid.
        """
        self._template_dict  = get_view_templates(doc)
        self._workset_dict   = get_user_worksets(doc, output)
        self._scope_box_dict = get_scope_boxes(doc, output)

        template_names  = [NO_TEMPLATE_LABEL] + sorted(self._template_dict.keys())
        workset_names   = sorted(self._workset_dict.keys()) if self._workset_dict else [NO_WORKSET_LABEL]
        scope_box_names = [NO_SCOPE_BOX_LABEL] + sorted(self._scope_box_dict.keys())

        # Dynamic combo columns -- accessed by Header string.
        # (x:Name on DataGridColumn is unreliable in IronPython; use _get_column instead)
        col_scale        = self._get_column(self.UI_views_grid, 'View Scale')
        col_template     = self._get_column(self.UI_views_grid, 'View Template')
        col_workset      = self._get_column(self.UI_views_grid, 'Workset')
        col_scope_box    = self._get_column(self.UI_views_grid, 'Scope Box')
        col_annot_crop   = self._get_column(self.UI_views_grid, 'Annotation Crop')
        col_crop_view    = self._get_column(self.UI_views_grid, 'Crop View')
        col_crop_visible = self._get_column(self.UI_views_grid, 'Crop Region Visible')
        col_section_box  = self._get_column(self.UI_views_grid, 'Section Box')
        col_far_clipping = self._get_column(self.UI_views_grid, 'Far Clipping')

        if col_scale:        col_scale.ItemsSource        = VIEW_SCALES
        if col_template:     col_template.ItemsSource     = template_names
        if col_workset:      col_workset.ItemsSource      = workset_names
        if col_scope_box:    col_scope_box.ItemsSource    = scope_box_names
        if col_annot_crop:   col_annot_crop.ItemsSource   = YES_NO
        if col_crop_view:    col_crop_view.ItemsSource    = YES_NO
        if col_crop_visible: col_crop_visible.ItemsSource = YES_NO
        if col_section_box:  col_section_box.ItemsSource  = YES_NO
        if col_far_clipping: col_far_clipping.ItemsSource = YES_NO

        output.print_md('&nbsp;&nbsp;&nbsp;[OK] Templates: {0} | Worksets: {1} | Scope Boxes: {2}'.format(
            len(self._template_dict), len(self._workset_dict), len(self._scope_box_dict)))

    def _load_views_grid(self):
        """
        Builds and binds the views DataTable. Caches view list in self._all_views
        so _load_templates_grid can reuse it without a second collector sweep.
        """
        self._is_loading = True
        try:
            self._all_views = get_all_views(doc)
            self._dt_views  = build_views_datatable(self._all_views)
            self.UI_views_grid.ItemsSource = self._dt_views.DefaultView
            output.print_md('&nbsp;&nbsp;&nbsp;[OK] Loaded {0} views'.format(len(self._all_views)))
        finally:
            self._is_loading = False

    def _load_templates_grid(self):
        """Builds and binds the templates DataTable. Reuses cached self._all_views."""
        self._dt_templates = build_templates_datatable(doc, self._template_dict, self._all_views)
        self.UI_templates_grid.ItemsSource = self._dt_templates.DefaultView
        output.print_md('&nbsp;&nbsp;&nbsp;[OK] Loaded {0} templates'.format(
            self._dt_templates.Rows.Count))

    def _rebuild_views_grid(self):
        """
        Rebuilds both DataTables from the current model state.
        Called after any transaction that modifies views.
        Resets dirty tracking.
        """
        self._dirty_ids.clear()
        self._load_views_grid()
        self._load_templates_grid()
        self._update_status()

    # =========================================================================
    # [B] STATUS BAR
    # =========================================================================

    def _update_status(self):
        """Refreshes all four Run elements in the status bar."""
        try:
            total   = self._dt_views.Rows.Count if self._dt_views else 0
            sel     = self.UI_views_grid.SelectedItems.Count
            dirty   = len(self._dirty_ids)
            self.UI_lbl_sel_count.Text     = str(sel)
            self.UI_lbl_total_count.Text   = str(total)
            self.UI_lbl_mod_count.Text     = str(dirty)
            self.UI_lbl_pending_count.Text = str(dirty)
        except Exception:
            pass  # never interrupt the UI for a status update failure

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
        result = MessageBox.Show(
            message,
            'OA-Tools | View Manager',
            MessageBoxButton.YesNo
        )
        return result == MessageBoxResult.Yes

    def _alert(self, message):
        """Shows an OK MessageBox."""
        MessageBox.Show(message, 'OA-Tools | View Manager', MessageBoxButton.OK)

    # =========================================================================
    # [D] GRID EVENTS
    # =========================================================================

    def UIe_views_selection_changed(self, sender, e):
        self._update_status()

    def UIe_views_cell_edit_ending(self, sender, e):
        """
        Tracks dirty rows and defers the status bar update.

        CRITICAL RULES -- both prevent Revit crashes:
        1. Never call CommitEdit() here. CellEditEnding is itself called BY
           CommitEdit internally; calling it again creates infinite recursion
           that overflows the stack and crashes Revit.
        2. Never modify WPF elements synchronously here. The DataGrid is in the
           middle of an edit operation; touching the visual tree re-entrantly
           can corrupt WPF state and crash Revit. Use Dispatcher.BeginInvoke
           to defer any UI update until after the current event chain finishes.
        """
        if self._is_loading:
            return
        if str(e.EditAction) == 'Commit':
            try:
                row_view = e.Row.Item
                eid = int(row_view['ElementId'])
                self._dirty_ids.add(eid)
                try:
                    row_view['_IsDirty'] = True
                except Exception:
                    pass
                self.Dispatcher.BeginInvoke(Action(self._update_status))
            except Exception:
                pass

    def UIe_tab_changed(self, sender, e):
        self._update_status()

    # =========================================================================
    # [E] TOOLBAR -- Views tab
    # =========================================================================

    def UIe_btn_reload_click(self, sender, e):
        """Reloads all data from model, discarding pending changes."""
        if self._dirty_ids:
            if not self._confirm(
                'You have {0} unsaved change(s).\nReload and discard them?'.format(
                    len(self._dirty_ids))):
                return
        output.print_md('**[6-E] Reload requested.**')
        self._rebuild_views_grid()
        self._load_supporting_data()

    def UIe_btn_select_all_click(self, sender, e):
        self.UI_views_grid.SelectAll()
        self._update_status()

    def UIe_btn_deselect_click(self, sender, e):
        self.UI_views_grid.UnselectAll()
        self._update_status()

    def UIe_views_search_changed(self, sender, e):
        """Filters the views grid by view name."""
        try:
            self._search_text = self.UI_views_search.Text.strip()
            self._apply_grid_filter()
        except Exception as ex:
            output.print_md('**[WARN] Search filter error: {0}**'.format(str(ex)))

    def UIe_type_filter_click(self, sender, e):
        """
        Handles clicks on the type-filter toggle buttons.
        Each button carries its filter value in the Tag property.
        Highlights the active button, clears the rest, applies the filter.
        """
        try:
            tag = str(sender.Tag) if sender.Tag is not None else ''
            self._active_type_filter = tag
            for child in self.UI_type_filter_bar.Children:
                is_active = (str(child.Tag) if child.Tag is not None else '') == tag
                child.Background = self.Resources['accent'] if is_active else self.Resources['bg2']
            self._apply_grid_filter()
        except Exception as ex:
            output.print_md('**[WARN] Type filter error: {0}**'.format(str(ex)))

    def _apply_grid_filter(self):
        """
        Combines _active_type_filter and _search_text into a single DataView.RowFilter.
        Uses AND when both are active.
        """
        if self._dt_views is None:
            return
        parts = []
        if self._active_type_filter:
            parts.append("ViewTypeName = '{0}'".format(self._active_type_filter))
        if self._search_text:
            safe = self._search_text.replace("'", "''")
            parts.append("ViewName LIKE '%{0}%'".format(safe))
        self._dt_views.DefaultView.RowFilter = ' AND '.join(parts)

    # =========================================================================
    # [F] TOOLBAR -- View Templates tab
    # =========================================================================

    def UIe_template_search_changed(self, sender, e):
        """Filters the templates grid by template name."""
        try:
            text = self.UI_template_search.Text.strip().replace("'", "''")
            if text:
                self._dt_templates.DefaultView.RowFilter = "TemplateName LIKE '%{0}%'".format(text)
            else:
                self._dt_templates.DefaultView.RowFilter = ''
        except Exception as ex:
            output.print_md('**[WARN] Template search error: {0}**'.format(str(ex)))

    def UIe_btn_apply_template_click(self, sender, e):
        """Applies the highlighted template to every selected row in the Views tab."""
        selected_template_row = self.UI_templates_grid.SelectedItem
        if selected_template_row is None:
            self._alert('Select a template in the list first.')
            return
        selected_view_rows = list(self.UI_views_grid.SelectedItems)
        if not selected_view_rows:
            self._alert('Select one or more views in the Views tab first.')
            return
        template_name = str(selected_template_row['TemplateName'])
        if self._dirty_ids:
            if not self._confirm(
                'Applying a template will refresh the grid and discard '
                '{0} pending change(s).\nContinue?'.format(len(self._dirty_ids))):
                return
        self._apply_template_to_selected(template_name, selected_view_rows)

    def UIe_btn_clear_template_click(self, sender, e):
        """Removes the view template from every selected view."""
        selected_view_rows = list(self.UI_views_grid.SelectedItems)
        if not selected_view_rows:
            self._alert('Select one or more views in the Views tab first.')
            return
        if self._dirty_ids:
            if not self._confirm(
                'Clearing templates will refresh the grid and discard '
                '{0} pending change(s).\nContinue?'.format(len(self._dirty_ids))):
                return
        self._apply_template_to_selected(NO_TEMPLATE_LABEL, selected_view_rows)

    # =========================================================================
    # [G] RENAME VIEWS
    # =========================================================================

    def UIe_btn_rename_click(self, sender, e):
        """Opens the Rename dialog; supports name edit + prefix/suffix + live preview."""
        selected_rows = list(self.UI_views_grid.SelectedItems)
        if not selected_rows:
            self._alert('Select one or more views to rename first.')
            return

        view_names = [str(dr['ViewName']) for dr in selected_rows]

        try:
            dlg = OA_RenameDialog(view_names)
        except Exception:
            output.print_md('**[ERROR] [6-G] Could not open Rename dialog:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            return

        if not dlg.ShowDialog():
            return

        prefix   = dlg.get_prefix()
        new_name = dlg.get_new_name()   # None when multi-select
        suffix   = dlg.get_suffix()

        # Nothing changed guard
        unchanged_single = (new_name is not None and new_name == view_names[0]
                            and not prefix and not suffix)
        if unchanged_single or (new_name is None and not prefix and not suffix):
            self._alert('Change the name, prefix, or suffix.')
            return

        source_views = []
        for dr in selected_rows:
            eid = int(dr['ElementId'])
            v   = doc.GetElement(ElementId(eid))
            if v:
                source_views.append(v)

        output.print_md('**[6-G] Renaming {0} view(s)...**'.format(len(source_views)))

        t = Transaction(doc, 'OA-Tools: View Manager -- Rename Views')
        try:
            t.Start()
            renamed, errors = rename_views(doc, source_views, prefix, suffix, new_name)
            t.Commit()
            output.print_md('**[6-G] Transaction committed -- OK**')
        except Exception as ex:
            try:
                t.RollBack()
                output.print_md('**[6-G] Transaction rolled back.**')
            except Exception as rb_ex:
                output.print_md('**[WARN] RollBack failed: {0}**'.format(str(rb_ex)))
            output.print_md('**[ERROR] [6-G]:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('OA-Tools Error [Rename]', str(ex))
            return

        self._rebuild_views_grid()
        output.print_md('---')
        output.print_md(
            '## Rename Summary\n| | |\n|---|---|\n'
            '| Renamed | {0} |\n| Errors  | {1} |'.format(renamed, errors))

    # =========================================================================
    # [I] APPLY / CANCEL BUTTONS
    # =========================================================================

    def UIe_btn_apply_click(self, sender, e):
        """Commits all pending changes to the model in a single bulk Transaction."""
        success = self._apply_all_changes()
        if success:
            self._rebuild_views_grid()

    def UIe_btn_cancel_click(self, sender, e):
        self.Close()

    # =========================================================================
    # [H] CSV EXPORT / IMPORT
    # =========================================================================

    # Columns included in export (in order). Read-only columns are exported
    # for reference but skipped during import.
    _CSV_EXPORT_COLS = [
        'ViewName', 'ViewTypeName', 'DetailLevelStr', 'DisciplineStr',
        'ScaleStr', 'ViewTemplateName', 'VisualStyleStr', 'WorksetName',
        'TitleOnSheet', 'AssociatedLevel', 'AnnotationCrop', 'CropView',
        'CropVisible', 'SectionBox', 'ScopeBoxName', 'FarClipping',
        'Author', 'EditedBy',
    ]
    # Subset that can be imported (skip identity + read-only columns)
    _CSV_IMPORT_COLS = {
        'DetailLevelStr', 'DisciplineStr', 'ScaleStr', 'ViewTemplateName',
        'VisualStyleStr', 'WorksetName', 'TitleOnSheet', 'AnnotationCrop',
        'CropView', 'CropVisible', 'SectionBox', 'ScopeBoxName', 'FarClipping',
    }

    def UIe_btn_export_csv_click(self, sender, e):
        """Exports the full views DataTable to a UTF-8 CSV (BOM for Excel)."""
        if self._dt_views is None:
            self._alert('No data loaded.')
            return
        try:
            from System.Windows.Forms import SaveFileDialog
            from System.Windows.Forms import DialogResult as WinDialogResult
            import codecs
            dlg        = SaveFileDialog()
            dlg.Filter = 'CSV (*.csv)|*.csv'
            dlg.Title  = 'Export Views -- CSV'
            if dlg.ShowDialog() != WinDialogResult.OK:
                return
            with codecs.open(dlg.FileName, 'w', encoding='utf-8-sig') as f:
                f.write(','.join(self._CSV_EXPORT_COLS) + '\n')
                for dr in self._dt_views.Rows:
                    row = []
                    for col in self._CSV_EXPORT_COLS:
                        val = str(dr[col]).replace('"', '""')
                        row.append('"{0}"'.format(val))
                    f.write(','.join(row) + '\n')
            count = self._dt_views.Rows.Count
            output.print_md('**[6-H] Exported {0} rows to: {1}**'.format(count, dlg.FileName))
        except Exception as ex:
            output.print_md('**[ERROR] [6-H] Export failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('OA-Tools Error [Export CSV]', str(ex))

    def UIe_btn_import_csv_click(self, sender, e):
        """
        Imports editable columns from a previously exported CSV.
        Matches rows by ViewName; updates editable columns and marks rows dirty.
        """
        if self._dt_views is None:
            self._alert('No data loaded.')
            return
        try:
            from System.Windows.Forms import OpenFileDialog
            from System.Windows.Forms import DialogResult as WinDialogResult
            import codecs
            dlg        = OpenFileDialog()
            dlg.Filter = 'CSV (*.csv)|*.csv'
            dlg.Title  = 'Import Views -- CSV'
            if dlg.ShowDialog() != WinDialogResult.OK:
                return

            with codecs.open(dlg.FileName, 'r', encoding='utf-8-sig') as f:
                lines = f.readlines()

            if not lines:
                self._alert('The file is empty.')
                return

            # Parse header
            headers = [h.strip().strip('"') for h in lines[0].rstrip('\n').split(',')]

            # Build index of import-eligible header columns
            import_col_indices = {
                h: i for i, h in enumerate(headers)
                if h in self._CSV_IMPORT_COLS
            }
            if 'ViewName' not in headers:
                self._alert('CSV missing ViewName column -- cannot match rows.')
                return
            name_idx = headers.index('ViewName')

            # Build lookup: ViewName -> DataRow for the current DataTable
            row_by_name = {}
            for dr in self._dt_views.Rows:
                row_by_name[str(dr['ViewName'])] = dr

            updated = 0
            skipped = 0
            for line in lines[1:]:
                line = line.rstrip('\n')
                if not line.strip():
                    continue
                # Simple CSV parse (handles quoted fields with internal commas)
                fields = self._parse_csv_line(line)
                if len(fields) <= name_idx:
                    skipped += 1
                    continue
                view_name = fields[name_idx]
                if view_name not in row_by_name:
                    output.print_md('&nbsp;&nbsp;&nbsp;[SKIP] Not found: {0}'.format(view_name))
                    skipped += 1
                    continue
                dr = row_by_name[view_name]
                for col, idx in import_col_indices.items():
                    if idx < len(fields):
                        try:
                            dr[col] = fields[idx]
                        except Exception:
                            pass
                try:
                    dr['_IsDirty'] = True
                    self._dirty_ids.add(int(dr['ElementId']))
                except Exception:
                    pass
                updated += 1

            self._update_status()
            output.print_md('**[6-H] Import done -- updated: {0} | skipped: {1}**'.format(
                updated, skipped))
        except Exception as ex:
            output.print_md('**[ERROR] [6-H] Import failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('OA-Tools Error [Import CSV]', str(ex))

    @staticmethod
    def _parse_csv_line(line):
        """Minimal RFC-4180-compatible CSV field parser (handles double-quoted fields)."""
        fields = []
        i      = 0
        while i < len(line):
            if line[i] == '"':
                i += 1   # skip opening quote
                buf = []
                while i < len(line):
                    if line[i] == '"':
                        if i + 1 < len(line) and line[i + 1] == '"':
                            buf.append('"')
                            i += 2
                        else:
                            i += 1   # skip closing quote
                            break
                    else:
                        buf.append(line[i])
                        i += 1
                fields.append(''.join(buf))
                if i < len(line) and line[i] == ',':
                    i += 1
            else:
                end = line.find(',', i)
                if end == -1:
                    fields.append(line[i:])
                    break
                else:
                    fields.append(line[i:end])
                    i = end + 1
        return fields

    # =========================================================================
    # [J] HEADER (drag + close)
    # =========================================================================

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()

    def UIe_header_btn_minimize(self, sender, e):
        self.WindowState = WindowState.Minimized

    def UIe_header_btn_maximize(self, sender, e):
        if self.WindowState == WindowState.Maximized:
            self.WindowState = WindowState.Normal
            self.UI_btn_maximize.Content = u'\u25A1'   # □
        else:
            self.WindowState = WindowState.Maximized
            self.UI_btn_maximize.Content = u'\u2750'   # ❐

    def UIe_header_btn_close(self, sender, e):
        self.Close()

    # =========================================================================
    # [K] TRANSACTION -- bulk apply all dirty rows
    # =========================================================================

    def _apply_all_changes(self):
        """
        One bulk Transaction over every dirty row.
        Returns True on success (or nothing to apply), False on transaction failure.
        """
        if not self._dirty_ids:
            self._alert('No pending changes to apply.')
            output.print_md('**[6-K] No pending changes.**')
            return False

        rows_to_apply = []
        for dr in self._dt_views.Rows:
            eid = int(dr['ElementId'])
            if eid in self._dirty_ids:
                rows_to_apply.append((eid, dr))

        output.print_md('**[6-K] Applying {0} modified view(s)...**'.format(len(rows_to_apply)))

        success_count = 0
        error_count   = 0

        t = Transaction(doc, 'OA-Tools: View Manager -- Batch Apply')
        try:
            t.Start()
            output.print_md('**[6-K] Transaction started -- OK**')

            for eid, dr in rows_to_apply:
                view_elem = doc.GetElement(ElementId(eid))
                if view_elem is None:
                    output.print_md('**[WARN] View ID {0} not found -- skipped.**'.format(eid))
                    error_count += 1
                    continue
                try:
                    apply_row_to_view(
                        view_elem, dr,
                        self._template_dict,
                        self._workset_dict,
                        self._scope_box_dict
                    )
                    output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0}'.format(str(dr['ViewName'])))
                    success_count += 1
                except Exception as row_ex:
                    output.print_md('**[WARN] {0} -- {1}**'.format(
                        str(dr['ViewName']), str(row_ex)))
                    error_count += 1

            t.Commit()
            output.print_md('**[6-K] Transaction committed -- OK**')

        except Exception as ex:
            try:
                t.RollBack()
                output.print_md('**[6-K] Transaction rolled back.**')
            except Exception as rb_ex:
                output.print_md('**[WARN] RollBack also failed: {0}**'.format(str(rb_ex)))
            output.print_md('**[ERROR] [6-K] Bulk apply failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('OA-Tools Error [View Manager]', str(ex))
            return False

        self._dirty_ids.clear()
        output.print_md('---')
        output.print_md(
            '## Apply Summary\n'
            '| | |\n|---|---|\n'
            '| Applied OK       | {0} |\n'
            '| Errors / skipped | {1} |'.format(success_count, error_count)
        )
        return True

    # =========================================================================
    # [L] TRANSACTION -- template apply (separate from bulk apply)
    # =========================================================================

    def _apply_template_to_selected(self, template_name, selected_data_rows):
        """
        Dedicated Transaction to assign (or clear) a view template on selected views.
        Kept separate from bulk apply so both workflows coexist cleanly on the undo stack.
        """
        count = len(selected_data_rows)
        output.print_md('**[6-L] Applying template "{0}" to {1} view(s)...**'.format(
            template_name, count))

        success_count = 0
        error_count   = 0

        t = Transaction(doc, 'OA-Tools: View Manager -- Apply Template')
        try:
            t.Start()
            output.print_md('**[6-L] Transaction started -- OK**')

            for dr in selected_data_rows:
                try:
                    eid       = int(dr['ElementId'])
                    view_elem = doc.GetElement(ElementId(eid))
                    if view_elem is None:
                        error_count += 1
                        continue
                    write_view_template(view_elem, template_name, self._template_dict)
                    output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0}'.format(str(dr['ViewName'])))
                    success_count += 1
                except Exception as row_ex:
                    output.print_md('**[WARN] {0} -- {1}**'.format(
                        str(dr['ViewName']), str(row_ex)))
                    error_count += 1

            t.Commit()
            output.print_md('**[6-L] Transaction committed -- OK**')

        except Exception as ex:
            try:
                t.RollBack()
                output.print_md('**[6-L] Transaction rolled back.**')
            except Exception as rb_ex:
                output.print_md('**[WARN] RollBack also failed: {0}**'.format(str(rb_ex)))
            output.print_md('**[ERROR] [6-L] Template apply failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('OA-Tools Error [View Manager]', str(ex))
            return

        self._rebuild_views_grid()
        output.print_md('---')
        output.print_md(
            '## Template Summary\n'
            '| | |\n|---|---|\n'
            '| Applied OK       | {0} |\n'
            '| Errors / skipped | {1} |'.format(success_count, error_count)
        )
