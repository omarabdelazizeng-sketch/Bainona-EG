# -*- coding: utf-8 -*-
"""WPF Window controller for the Bainona Excel Table tool.

Inherits from OABaseWindow (Field Atlas Blue theme).
Handles user interaction, file selection, sheet & range parsing, 30-row preview,
styling options, and link management.

CRITICAL RULE:
No Revit document writes occur inside this window or its event handlers.
Choices are stashed in result_action and result_payload, and the window closes.
All Revit transactions and API writes execute in script.py.
"""

from __future__ import division

import collections
import io
import os
import sys
import traceback

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')
clr.AddReference('System.Data')
clr.AddReference('System.Windows.Forms')

from System import Uri, UriKind
from System.Collections.ObjectModel import ObservableCollection
from System.Data import DataTable
from System.Windows import Visibility
from System.Windows.Controls import DataGridLength, DataGridTextColumn
from System.Windows.Data import Binding
from System.Windows.Forms import OpenFileDialog, DialogResult

from pyrevit import script
from pyrevit.framework import wpf

from bainona.wpf import OABaseWindow
from bainona.ids import id_int, make_id
from bainona import excel_table_logic as et
from bainona.xlsx_core import read_workbook

try:
    text_type = unicode
except NameError:
    text_type = str

PATH_XAML = os.path.join(os.path.dirname(__file__), 'ExcelTableUI.xaml')


class LinkedTableItem(object):
    """Row item for the Linked Tables DataGrid."""

    def __init__(self, record, view_name, status):
        self.record = record
        self.ViewName = text_type(view_name)
        source = record.get('source_path', '')
        self.FileName = text_type(os.path.basename(source))
        self.FullPath = text_type(source)
        sheet = record.get('sheet', '')
        rng = record.get('range', '')
        self.SheetRange = u'{0}!{1}'.format(sheet, rng if rng else u'All')
        self.LastSync = text_type(record.get('last_sync', ''))
        self.LastSyncFormatted = self._format_date(self.LastSync)
        self.Status = text_type(status)

    @staticmethod
    def _format_date(iso_str):
        if not iso_str:
            return u''
        try:
            # E.g. '2026-11-21T23:00:00Z' -> '2026-11-21 23:00'
            clean = iso_str.replace('T', ' ').replace('Z', '')
            return clean[:16]
        except Exception:
            return iso_str


class OA_ExcelTableWindow(OABaseWindow):
    """Modal WPF Window for the Bainona Excel Table tool."""

    def __init__(self, doc, initial_status=None, initial_tab=0):
        wpf.LoadComponent(self, PATH_XAML)
        OABaseWindow.__init__(self)

        self._doc = doc
        self.result_action = None
        self.result_payload = {}

        self._workbook_data = None
        self._current_file_path = None
        self._current_sheet_matrix = None
        self._existing_view_names = set()

        # Cache existing Revit types & styles
        self._text_note_types = []  # [(name, type_elem)]
        self._line_styles = []      # [(name, subcat_cat)]
        self._linked_items = []

        # Load Revit elements & link records
        self._collect_revit_data()
        self._populate_options_combos()
        self._load_linked_tables()

        # Set initial status message
        if initial_status:
            self._set_status(initial_status)
        else:
            self._set_status(u'Ready. Browse for an Excel .xlsx workbook to begin.')

        # Set initial tab if requested
        if initial_tab and initial_tab < self.UI_tabs.Items.Count:
            self.UI_tabs.SelectedIndex = initial_tab

    # =========================================================================
    # REVI DATA READS (Read-only inside dialog)
    # =========================================================================

    def _collect_revit_data(self):
        """Read text note types, line styles, and drafting views from active doc."""
        from Autodesk.Revit.DB import (
            BuiltInCategory,
            FilteredElementCollector,
            TextNoteType,
            ViewDrafting,
        )

        # 1. Text Note Types
        try:
            coll = FilteredElementCollector(self._doc).OfClass(TextNoteType)
            for tnt in coll:
                name = tnt.get_Parameter(
                    from_db_param=None
                ) if hasattr(tnt, 'Name') else None
                try:
                    tname = tnt.Name
                except Exception:
                    from Autodesk.Revit.DB import Element
                    tname = Element.Name.GetValue(tnt)
                if tname:
                    self._text_note_types.append((tname, tnt))
            self._text_note_types.sort(key=lambda x: x[0].lower())
        except Exception:
            pass

        # 2. Line Styles (subcategories of OST_Lines)
        try:
            lines_cat = self._doc.Settings.Categories.get_Item(BuiltInCategory.OST_Lines)
            if lines_cat:
                for sub in lines_cat.SubCategories:
                    self._line_styles.append((sub.Name, sub))
                self._line_styles.sort(key=lambda x: x[0].lower())
        except Exception:
            pass

        # 3. Existing drafting view names (for unique-name check)
        try:
            for v in FilteredElementCollector(self._doc).OfClass(ViewDrafting):
                self._existing_view_names.add(v.Name.strip().lower())
        except Exception:
            pass

    def _populate_options_combos(self):
        """Populate Text Note Type, Line Styles, and default values."""
        # Text Note Types
        self.UI_combo_text_type.Items.Clear()
        selected_text_idx = 0
        for idx, (name, _) in enumerate(self._text_note_types):
            self.UI_combo_text_type.Items.Add(name)
            if '2.5' in name or 'schedule' in name.lower():
                selected_text_idx = idx
        if self.UI_combo_text_type.Items.Count > 0:
            self.UI_combo_text_type.SelectedIndex = selected_text_idx

        # Line Styles for grid lines
        self.UI_combo_line_style.Items.Clear()
        self.UI_combo_border_style.Items.Clear()

        grid_idx = 0
        border_idx = 0
        for idx, (name, _) in enumerate(self._line_styles):
            self.UI_combo_line_style.Items.Add(name)
            self.UI_combo_border_style.Items.Add(name)
            nl = name.lower()
            if 'thin' in nl:
                grid_idx = idx
            if 'medium' in nl or 'wide' in nl:
                border_idx = idx

        if self.UI_combo_line_style.Items.Count > 0:
            self.UI_combo_line_style.SelectedIndex = grid_idx
        if self.UI_combo_border_style.Items.Count > 0:
            self.UI_combo_border_style.SelectedIndex = border_idx

    def _load_linked_tables(self):
        """Load link records from links.json and populate Linked Tables tab and replace combo."""
        records = et.load_link_records()
        self._linked_items = []
        self.UI_combo_existing_views.Items.Clear()

        collection = ObservableCollection[LinkedTableItem]()

        for uid, rec in records.items():
            # Resolve view name from Revit doc
            view_elem = None
            view_name = u'Unknown View'
            try:
                view_elem = self._doc.GetElement(uid)
                if view_elem is not None:
                    view_name = view_elem.Name
            except Exception:
                pass

            status = et.get_link_status(rec, doc=self._doc)
            item = LinkedTableItem(rec, view_name, status)
            self._linked_items.append(item)
            collection.Add(item)

            if view_elem is not None:
                self.UI_combo_existing_views.Items.Add(
                    u'{0} ({1})'.format(view_name, os.path.basename(rec.get('source_path', '')))
                )

        self.UI_links_grid.ItemsSource = collection
        count = len(self._linked_items)
        self.UI_links_count.Text = u'{0} linked table{1}'.format(count, u's' if count != 1 else u'')
        self.UI_links_empty.Visibility = Visibility.Collapsed if count > 0 else Visibility.Visible

        if self.UI_combo_existing_views.Items.Count > 0:
            self.UI_combo_existing_views.SelectedIndex = 0

    # =========================================================================
    # STATUS & INLINE MESSAGING
    # =========================================================================

    def _set_status(self, message, is_warning=False, is_error=False):
        """Display an inline status message in the footer."""
        self.UI_status_message.Text = text_type(message)
        if is_error:
            self.UI_status_icon.Text = u'\u26A0'  # Warning/error triangle
            self.UI_status_icon.SetResourceReference(
                self.UI_status_icon.ForegroundProperty, 'BrandWarning'
            )
            self.UI_status_message.SetResourceReference(
                self.UI_status_message.ForegroundProperty, 'BrandWarning'
            )
        elif is_warning:
            self.UI_status_icon.Text = u'\u26A0'
            self.UI_status_icon.SetResourceReference(
                self.UI_status_icon.ForegroundProperty, 'BrandCaution'
            )
            self.UI_status_message.SetResourceReference(
                self.UI_status_message.ForegroundProperty, 'BrandCaution'
            )
        else:
            self.UI_status_icon.Text = u'\u2139'  # Info icon
            self.UI_status_icon.SetResourceReference(
                self.UI_status_icon.ForegroundProperty, 'BrandAccent'
            )
            self.UI_status_message.SetResourceReference(
                self.UI_status_message.ForegroundProperty, 'TextSecondary'
            )

    # =========================================================================
    # PREVIEW & RANGE LOGIC
    # =========================================================================

    def _update_preview(self):
        """Slice the currently loaded sheet matrix according to range controls and display."""
        if not self._current_sheet_matrix:
            self._clear_preview()
            self._validate_create_ready()
            return

        is_whole = bool(self.UI_chk_whole_sheet.IsChecked)
        range_text = self.UI_txt_range.Text.strip() if not is_whole else None

        try:
            sliced = et.extract_range(self._current_sheet_matrix, range_text)
            trimmed = et.trim_trailing_empty(sliced, keep_min_1x1=True)
            self._render_preview_grid(trimmed)
            self._validate_create_ready()
        except ValueError as ex:
            self._clear_preview()
            self._set_status(str(ex), is_warning=True)
            self.UI_btn_create.IsEnabled = False
        except Exception as ex:
            self._clear_preview()
            self._set_status(u'Preview error: {0}'.format(ex), is_error=True)
            self.UI_btn_create.IsEnabled = False

    def _render_preview_grid(self, rows):
        """Populate preview DataGrid with the first 30 rows."""
        if not rows or not rows[0]:
            self._clear_preview()
            return

        self.UI_preview_empty.Visibility = Visibility.Collapsed
        num_rows = len(rows)
        self.UI_preview_count.Text = u'{0} row{1}'.format(num_rows, u's' if num_rows != 1 else u'')

        preview_rows = rows[:30]
        num_cols = max(len(r) for r in preview_rows) if preview_rows else 0
        if num_cols == 0:
            self._clear_preview()
            return

        dt = DataTable()
        for c in range(num_cols):
            dt.Columns.Add(et.col_to_letter(c))

        for r in range(len(preview_rows)):
            row_arr = [preview_rows[r][c] if c < len(preview_rows[r]) else u'' for c in range(num_cols)]
            dt.Rows.Add(*row_arr)

        self.UI_preview_grid.Columns.Clear()
        for c in range(num_cols):
            col = DataGridTextColumn()
            col.Header = et.col_to_letter(c)
            col.Binding = Binding(et.col_to_letter(c))
            col.IsReadOnly = True
            col.Width = DataGridLength(110)
            self.UI_preview_grid.Columns.Add(col)

        self.UI_preview_grid.ItemsSource = dt.DefaultView

    def _clear_preview(self):
        """Reset preview grid."""
        self.UI_preview_grid.ItemsSource = None
        self.UI_preview_grid.Columns.Clear()
        self.UI_preview_empty.Visibility = Visibility.Visible
        self.UI_preview_count.Text = u'0 rows'

    def _validate_create_ready(self):
        """Check whether inputs are valid to enable the Create table button."""
        if not self._current_file_path or not self._current_sheet_matrix:
            self.UI_btn_create.IsEnabled = False
            return

        # Check scale
        try:
            scale_val = float(self.UI_txt_scale.Text.strip())
            if scale_val <= 0.0:
                self._set_status(u'Scale must be greater than 0.0 mm/char.', is_warning=True)
                self.UI_btn_create.IsEnabled = False
                return
        except ValueError:
            self._set_status(u'Scale must be a valid number (e.g. 2.5).', is_warning=True)
            self.UI_btn_create.IsEnabled = False
            return

        # Check target view
        if self.UI_radio_target_new.IsChecked:
            view_name = self.UI_txt_view_name.Text.strip()
            if not view_name:
                self._set_status(u'Enter a name for the new drafting view.', is_warning=True)
                self.UI_btn_create.IsEnabled = False
                return
            if view_name.lower() in self._existing_view_names:
                self._set_status(
                    u"A view named '{0}' already exists in this model. Choose a unique name.".format(view_name),
                    is_warning=True
                )
                self.UI_btn_create.IsEnabled = False
                return
        else:
            if self.UI_combo_existing_views.SelectedIndex < 0:
                self._set_status(u'Select an existing linked table view to replace.', is_warning=True)
                self.UI_btn_create.IsEnabled = False
                return

        self._set_status(u'Ready to create table.')
        self.UI_btn_create.IsEnabled = True

    # =========================================================================
    # EVENT HANDLERS (UIe_*)
    # =========================================================================

    def UIe_browse_file(self, sender, e):
        """Browse for an Excel .xlsx workbook."""
        dlg = OpenFileDialog()
        dlg.Title = 'Select Excel Workbook'
        dlg.Filter = 'Excel Workbooks (*.xlsx;*.xls;*.xlsm)|*.xlsx;*.xls;*.xlsm|All Files (*.*)|*.*'
        dlg.Multiselect = False

        if dlg.ShowDialog() != DialogResult.OK:
            return

        chosen_path = dlg.FileName
        ext = os.path.splitext(chosen_path)[1].lower()

        # Reject .xls / .xlsm with required inline instruction
        if ext in ('.xls', '.xlsm'):
            self._set_status(
                u'Please save as .xlsx first (.xls and .xlsm formats are not supported).',
                is_warning=True
            )
            return

        if ext != '.xlsx':
            self._set_status(u'Selected file must be an .xlsx workbook.', is_warning=True)
            return

        try:
            wb_data = read_workbook(chosen_path)
            if not wb_data:
                self._set_status(u'Workbook contains no readable worksheets.', is_warning=True)
                return

            self._current_file_path = chosen_path
            self._workbook_data = wb_data
            self.UI_txt_file_path.Text = chosen_path

            # Populate sheets
            self.UI_combo_sheet.Items.Clear()
            sheet_names = sorted(wb_data.keys())
            for sname in sheet_names:
                self.UI_combo_sheet.Items.Add(sname)

            if sheet_names:
                self.UI_combo_sheet.SelectedIndex = 0
                self._current_sheet_matrix = wb_data[sheet_names[0]]

            # Default view name based on sheet
            base_name = os.path.splitext(os.path.basename(chosen_path))[0]
            cand_name = u'{0} - {1}'.format(base_name, sheet_names[0] if sheet_names else u'Table')
            self.UI_txt_view_name.Text = cand_name

            self._update_preview()
            self._set_status(
                u"Loaded '{0}' with {1} worksheet(s).".format(
                    os.path.basename(chosen_path), len(sheet_names)
                )
            )
        except Exception as ex:
            self._set_status(u'Failed to read workbook: {0}'.format(ex), is_error=True)

    def UIe_sheet_changed(self, sender, e):
        """Worksheet dropdown selection changed."""
        if not self._workbook_data or self.UI_combo_sheet.SelectedIndex < 0:
            return
        selected_sheet = self.UI_combo_sheet.SelectedItem
        if selected_sheet in self._workbook_data:
            self._current_sheet_matrix = self._workbook_data[selected_sheet]
            if self._current_file_path:
                base_name = os.path.splitext(os.path.basename(self._current_file_path))[0]
                self.UI_txt_view_name.Text = u'{0} - {1}'.format(base_name, selected_sheet)
            self._update_preview()

    def UIe_whole_sheet_click(self, sender, e):
        """Toggle Whole sheet checkbox."""
        is_whole = bool(self.UI_chk_whole_sheet.IsChecked)
        self.UI_txt_range.IsEnabled = not is_whole
        self._update_preview()

    def UIe_range_text_changed(self, sender, e):
        """Range textbox text changed."""
        if not self.UI_chk_whole_sheet.IsChecked:
            self._update_preview()

    def UIe_scale_changed(self, sender, e):
        """Scale text changed."""
        self._validate_create_ready()

    def UIe_header_bold_click(self, sender, e):
        """Header bold checkbox clicked."""
        pass  # Handled during create dispatch

    def UIe_target_mode_changed(self, sender, e):
        """Target drafting view radio button switched."""
        is_new = bool(self.UI_radio_target_new.IsChecked)
        self.UI_txt_view_name.IsEnabled = is_new
        self.UI_combo_existing_views.IsEnabled = not is_new
        self._validate_create_ready()

    def UIe_view_name_changed(self, sender, e):
        """Drafting view name text changed."""
        self._validate_create_ready()

    def UIe_existing_view_changed(self, sender, e):
        """Existing view combo selection changed."""
        self._validate_create_ready()

    def UIe_tabs_changed(self, sender, e):
        """Tab switched."""
        # XAML SelectedIndex fires this inside LoadComponent, before the window's
        # fields exist; and inner ComboBox/DataGrid selections bubble up here too.
        if not hasattr(self, 'UI_btn_create') or not hasattr(self, '_doc'):
            return
        if e is not None and getattr(e, 'OriginalSource', None) is not self.UI_tabs:
            return
        if self.UI_tabs.SelectedIndex == 1:
            # Linked Tables tab
            self.UI_btn_create.Visibility = Visibility.Collapsed
            self._set_status(u'Select a linked table above to update or unlink.')
        else:
            # Create Table tab
            self.UI_btn_create.Visibility = Visibility.Visible
            self._validate_create_ready()

    def UIe_link_selection_changed(self, sender, e):
        """Linked tables grid row selected."""
        selected = self.UI_links_grid.SelectedItem
        if selected is None:
            self.UI_btn_update.IsEnabled = False
            self.UI_btn_open_view.IsEnabled = False
            self.UI_btn_unlink.IsEnabled = False
            return

        is_deleted = (selected.Status == u'View deleted')
        self.UI_btn_update.IsEnabled = not is_deleted
        self.UI_btn_open_view.IsEnabled = not is_deleted
        self.UI_btn_unlink.IsEnabled = True

        if is_deleted:
            self._set_status(
                u"Drafting view '{0}' was deleted in Revit. Click Unlink to forget record.".format(
                    selected.ViewName
                ),
                is_warning=True
            )
        elif selected.Status == u'Source missing':
            self._set_status(
                u"Source workbook missing: '{0}'".format(selected.FullPath),
                is_warning=True
            )
        elif selected.Status == u'Source changed':
            self._set_status(
                u"Workbook has changed since last sync. Click 'Update selected' to re-sync.",
                is_warning=False
            )
        else:
            self._set_status(
                u"Table is up to date with '{0}'.".format(selected.FileName)
            )

    def UIe_btn_create(self, sender, e):
        """Submit Create Table action."""
        if not self._current_file_path or not self._current_sheet_matrix:
            return

        sheet = text_type(self.UI_combo_sheet.SelectedItem)
        is_whole = bool(self.UI_chk_whole_sheet.IsChecked)
        range_str = u'' if is_whole else self.UI_txt_range.Text.strip()

        # Text note type
        text_type_name = text_type(self.UI_combo_text_type.SelectedItem)
        text_type_id = None
        for name, elem in self._text_note_types:
            if name == text_type_name:
                text_type_id = id_int(elem.Id)
                break

        # Line styles
        line_style_name = text_type(self.UI_combo_line_style.SelectedItem)
        border_style_name = text_type(self.UI_combo_border_style.SelectedItem)

        # Scale & Bold
        scale_val = float(self.UI_txt_scale.Text.strip())
        header_bold = bool(self.UI_chk_header_bold.IsChecked)

        # Target mode
        is_new = bool(self.UI_radio_target_new.IsChecked)
        target_mode = 'new' if is_new else 'replace'
        view_name = self.UI_txt_view_name.Text.strip() if is_new else u''
        replace_uid = None

        if not is_new and self.UI_combo_existing_views.SelectedIndex >= 0:
            idx = self.UI_combo_existing_views.SelectedIndex
            if idx < len(self._linked_items):
                replace_uid = self._linked_items[idx].record.get('view_unique_id')

        # Extract cells
        cells = et.extract_range(self._current_sheet_matrix, range_str if not is_whole else None)
        cells = et.trim_trailing_empty(cells, keep_min_1x1=True)

        self.result_action = 'create'
        self.result_payload = {
            'source_path': self._current_file_path,
            'sheet': sheet,
            'range': range_str,
            'whole_sheet': is_whole,
            'text_type_id': text_type_id,
            'text_type_name': text_type_name,
            'line_style_name': line_style_name,
            'border_style_name': border_style_name,
            'scale': scale_val,
            'header_bold': header_bold,
            'target_mode': target_mode,
            'view_name': view_name,
            'replace_unique_id': replace_uid,
            'cells': cells
        }
        self.Close()

    def UIe_btn_update(self, sender, e):
        """Submit Update (re-sync) action for selected linked table."""
        selected = self.UI_links_grid.SelectedItem
        if selected is None:
            return

        self.result_action = 'update'
        self.result_payload = {
            'link_record': selected.record,
            'view_name': selected.ViewName
        }
        self.Close()

    def UIe_btn_open_view(self, sender, e):
        """Submit Open view action."""
        selected = self.UI_links_grid.SelectedItem
        if selected is None:
            return

        self.result_action = 'open_view'
        self.result_payload = {
            'view_unique_id': selected.record.get('view_unique_id'),
            'view_name': selected.ViewName
        }
        self.Close()

    def UIe_btn_unlink(self, sender, e):
        """Submit Unlink action."""
        selected = self.UI_links_grid.SelectedItem
        if selected is None:
            return

        self.result_action = 'unlink'
        self.result_payload = {
            'view_unique_id': selected.record.get('view_unique_id'),
            'view_name': selected.ViewName
        }
        self.Close()

    def UIe_btn_close(self, sender, e):
        """Close window."""
        self.result_action = 'close'
        self.result_payload = {}
        self.Close()
