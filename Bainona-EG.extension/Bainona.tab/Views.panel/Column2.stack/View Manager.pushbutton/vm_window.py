# -*- coding: utf-8 -*-
# View Manager -- main window class
# Author: Omar Abdelaziz

from bainona.transactions import commit, safe_rollback
import codecs
import os
import re
import traceback

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Windows.Forms')

import wpf
from System import Action
from System.Windows.Forms import (
    SaveFileDialog,
    OpenFileDialog,
    DialogResult as WinDialogResult,
)

from Autodesk.Revit.DB import ElementId, Transaction
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from bainona.ids import make_id

from oa_utils import (
    get_all_views,
    get_view_templates,
    get_scope_boxes,
)
from vm_constants import (
    NO_TEMPLATE_LABEL,
    NO_SCOPE_BOX_LABEL,
    VIEW_SCALES,
    YES_NO,
    DETAIL_LEVEL_MAP,
    DISCIPLINE_MAP,
    VISUAL_STYLE_MAP,
)
from vm_writers import apply_row_to_view
from vm_operations import rename_views
from vm_tables import build_views_datatable
from vm_dialogs import OA_RenameDialog
from bainona.wpf import OABaseWindow

output    = pyscript.get_output()
uidoc     = __revit__.ActiveUIDocument   # noqa: F821
doc       = uidoc.Document
PATH_XAML = os.path.join(os.path.dirname(__file__), 'ViewManagerUI.xaml')

# Columns exported to / imported from CSV (ordered)
_EXPORT_COLS = [
    'ElementId', 'ViewName', 'ViewTypeName', 'DetailLevelStr', 'DisciplineStr',
    'ScaleStr', 'ViewTemplateName', 'VisualStyleStr',
    'TitleOnSheet', 'AssociatedLevel', 'AnnotationCrop', 'CropView',
    'CropVisible', 'SectionBox', 'ScopeBoxName', 'FarClipping',
]

# Columns that can be updated by CSV import (read-only columns excluded)
_IMPORT_EDITABLE = {
    'DetailLevelStr', 'DisciplineStr', 'ScaleStr', 'ViewTemplateName',
    'VisualStyleStr', 'TitleOnSheet', 'AnnotationCrop',
    'CropView', 'CropVisible', 'SectionBox', 'ScopeBoxName', 'FarClipping',
}


class OA_ViewManagerWindow(OABaseWindow):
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
        super(OA_ViewManagerWindow, self).__init__()   # injects OAStyles

        self._dirty_ids          = set()   # int ElementIds with pending changes
        self._is_loading         = False   # True while populating DataTable (suppresses events)
        self._template_dict      = {}      # { name: ElementId }  -- loaded once
        self._scope_box_dict     = {}      # { name: ElementId }  -- loaded once
        self._all_views          = []      # cached view list
        self._dt_views           = None    # DataTable for Views grid
        self._original_values    = {}      # ElementId -> editable cells as loaded
        self._active_type_filter = ''      # '' = All; otherwise a ViewTypeName string
        self._search_text        = ''      # current search box text

        self.Closing += self._on_closing
        self._initial_load()

    # =========================================================================
    # [A] SETUP -- initial data load
    # =========================================================================

    def _initial_load(self):
        """Entry point: loads all model data and populates both grids."""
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
        self._update_status()

    def _load_supporting_data(self):
        """
        Reads templates and scope boxes.
        Sets ItemsSource on all dynamic combo columns in the views grid.
        """
        self._template_dict  = get_view_templates(doc)
        self._scope_box_dict = get_scope_boxes(doc, output)

        template_names  = [NO_TEMPLATE_LABEL] + sorted(self._template_dict.keys())
        scope_box_names = [NO_SCOPE_BOX_LABEL] + sorted(self._scope_box_dict.keys())

        # Dynamic combo columns -- accessed by Header string.
        # (x:Name on DataGridColumn is unreliable in IronPython; use _get_column instead)
        col_scale        = self._get_column(self.UI_views_grid, 'View Scale')
        col_template     = self._get_column(self.UI_views_grid, 'View Template')
        col_scope_box    = self._get_column(self.UI_views_grid, 'Scope Box')
        col_annot_crop   = self._get_column(self.UI_views_grid, 'Annotation Crop')
        col_crop_view    = self._get_column(self.UI_views_grid, 'Crop View')
        col_crop_visible = self._get_column(self.UI_views_grid, 'Crop Region Visible')
        col_section_box  = self._get_column(self.UI_views_grid, 'Section Box')
        col_far_clip     = self._get_column(self.UI_views_grid, 'Far Clipping')

        if col_scale:        col_scale.ItemsSource        = VIEW_SCALES
        if col_template:     col_template.ItemsSource     = template_names
        if col_scope_box:    col_scope_box.ItemsSource    = scope_box_names
        if col_annot_crop:   col_annot_crop.ItemsSource   = YES_NO
        if col_crop_view:    col_crop_view.ItemsSource    = YES_NO
        if col_crop_visible: col_crop_visible.ItemsSource = YES_NO
        if col_section_box:  col_section_box.ItemsSource  = YES_NO
        if col_far_clip:     col_far_clip.ItemsSource     = YES_NO

        output.print_md('&nbsp;&nbsp;&nbsp;[OK] Templates: {0} | Scope Boxes: {1}'.format(
            len(self._template_dict), len(self._scope_box_dict)))

    def _load_views_grid(self):
        """
        Builds and binds the views DataTable. Caches the view list in
        self._all_views for reuse.
        """
        self._is_loading = True
        try:
            self._all_views = get_all_views(doc)
            self._dt_views  = build_views_datatable(self._all_views)
            self._original_values = dict(
                (int(row['ElementId']), dict((col, str(row[col]))
                                            for col in _IMPORT_EDITABLE))
                for row in self._dt_views.Rows)
            self.UI_views_grid.ItemsSource = self._dt_views.DefaultView
            output.print_md('&nbsp;&nbsp;&nbsp;[OK] Loaded {0} views'.format(len(self._all_views)))
        finally:
            self._is_loading = False

    def _rebuild_views_grid(self):
        """
        Rebuilds the views DataTable from the current model state.
        Called after any transaction that modifies views.
        Resets dirty tracking.

        Re-applies the active type filter + search text: _load_views_grid builds
        a fresh DataTable whose DefaultView.RowFilter is empty, so without this the
        grid would show all rows while a filter pill still looks active.
        """
        self._dirty_ids.clear()
        self._load_views_grid()
        self._apply_grid_filter()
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
    # _get_column, _confirm, and _alert are inherited from OABaseWindow.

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
                row_view['_IsDirty'] = True
                self.Dispatcher.BeginInvoke(Action(self._update_status))
            except Exception:
                pass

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
                child.Background = self.TryFindResource('BrandNavy' if is_active else 'BgAlt')
                child.Foreground = self.TryFindResource('TextOnNavy' if is_active else 'TextMuted')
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
            safe = ''.join({'[': '[[]', '*': '[*]', '%': '[%]',
                            "'": "''"}.get(c, c) for c in self._search_text)
            parts.append("ViewName LIKE '%{0}%'".format(safe))
        self._dt_views.DefaultView.RowFilter = ' AND '.join(parts)

    # =========================================================================
    # [G] RENAME VIEWS
    # =========================================================================

    def UIe_btn_rename_click(self, sender, e):
        """Opens the Rename dialog for selected views."""
        selected_rows = list(self.UI_views_grid.SelectedItems)
        if not selected_rows:
            self._alert('Select one or more views to rename first.')
            return

        if self._dirty_ids and not self._confirm(
                '{0} pending change(s) will be discarded. Continue?'.format(
                    len(self._dirty_ids))):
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

        if not prefix and not suffix and (new_name is None or new_name == view_names[0]):
            self._alert('Change the name, prefix, or suffix.')
            return

        source_views = []
        for dr in selected_rows:
            eid = int(dr['ElementId'])
            v   = doc.GetElement(make_id(eid))
            if v:
                source_views.append(v)

        output.print_md('**[6-G] Renaming {0} view(s)...**'.format(len(source_views)))

        t = Transaction(doc, 'OA-Tools: View Manager -- Rename Views')
        success_messages = []
        try:
            t.Start()
            renamed, errors = rename_views(doc, source_views, prefix, suffix, success_messages, new_name)
            commit(t)
            for message in success_messages:
                output.print_md(message)
            output.print_md('**[6-G] Transaction committed -- OK**')
        except Exception as ex:
            try:
                safe_rollback(t)
                output.print_md('**[6-G] Transaction rolled back.**')
            except Exception as rb_ex:
                output.print_md('**[WARN] RollBack failed: {0}**'.format(str(rb_ex)))
            output.print_md('**[ERROR] [6-G]:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('BEC Error [Rename]', str(ex))
            return

        self._rebuild_views_grid()
        output.print_md('---')
        output.print_md(
            '## Rename Summary\n| | |\n|---|---|\n'
            '| Renamed | {0} |\n| Errors  | {1} |'.format(renamed, errors))

    # =========================================================================
    # [H] CSV EXPORT / IMPORT
    # =========================================================================

    def UIe_btn_export_csv_click(self, sender, e):
        """Exports all rows from the views DataTable to a UTF-8 BOM CSV file."""
        if self._dt_views is None or self._dt_views.Rows.Count == 0:
            self._alert('No views loaded.')
            return
        dlg        = SaveFileDialog()
        dlg.Filter = 'CSV (*.csv)|*.csv'
        dlg.Title  = 'Export View Manager -- CSV'
        if dlg.ShowDialog() != WinDialogResult.OK:
            return
        try:
            with codecs.open(dlg.FileName, 'w', encoding='utf-8-sig') as f:
                f.write(','.join(_EXPORT_COLS) + '\n')
                for dr in self._dt_views.Rows:
                    row = []
                    for col in _EXPORT_COLS:
                        val = str(dr[col]).replace('"', '""')
                        row.append('"{0}"'.format(val))
                    f.write(','.join(row) + '\n')
            output.print_md('**[CSV] Exported {0} rows to: {1}**'.format(
                self._dt_views.Rows.Count, dlg.FileName))
        except Exception as ex:
            output.print_md('**[ERROR] CSV export: {0}**'.format(str(ex)))
            self._alert('Export failed:\n{0}'.format(str(ex)))

    def UIe_btn_import_csv_click(self, sender, e):
        """Stage valid edits by ElementId, then unique (ViewName, ViewTypeName)."""
        if self._dt_views is None:
            self._alert('No views loaded.')
            return
        dlg        = OpenFileDialog()
        dlg.Filter = 'CSV (*.csv)|*.csv'
        dlg.Title  = 'Import View Manager -- CSV'
        if dlg.ShowDialog() != WinDialogResult.OK:
            return
        try:
            with codecs.open(dlg.FileName, 'r', encoding='utf-8-sig') as f:
                lines = f.read().splitlines()
        except Exception as ex:
            output.print_md('**[ERROR] CSV read: {0}**'.format(str(ex)))
            self._alert('Could not read file:\n{0}'.format(str(ex)))
            return

        if not lines:
            self._alert('File is empty.')
            return

        headers = [c.strip() for c in self._parse_csv_line(lines[0])]

        by_id = {}
        by_name_type = {}
        for dr in self._dt_views.Rows:
            by_id[int(dr['ElementId'])] = dr
            key = (str(dr['ViewName']), str(dr['ViewTypeName']))
            by_name_type.setdefault(key, []).append(dr)
        allowed = {
            'DetailLevelStr': list(DETAIL_LEVEL_MAP.values()),
            'DisciplineStr': list(DISCIPLINE_MAP.values()),
            'VisualStyleStr': list(VISUAL_STYLE_MAP.values()),
            'ViewTemplateName': [NO_TEMPLATE_LABEL] + list(self._template_dict.keys()),
            'ScopeBoxName': [NO_SCOPE_BOX_LABEL] + list(self._scope_box_dict.keys()),
            'ScaleStr': VIEW_SCALES,
        }
        for col in ('AnnotationCrop', 'CropView', 'CropVisible',
                    'SectionBox', 'FarClipping'):
            allowed[col] = YES_NO

        updated, skipped, skipped_values = 0, 0, 0
        for row_no, line in enumerate(lines[1:], 2):
            if not line.strip():
                continue
            fields = self._parse_csv_line(line)
            csv_row = {}
            for i, h in enumerate(headers):
                csv_row[h] = fields[i].strip() if i < len(fields) else ''

            dr = None
            try:
                dr = by_id.get(int(csv_row.get('ElementId', '')))
            except ValueError:
                pass
            if dr is None:
                key = (csv_row.get('ViewName', ''), csv_row.get('ViewTypeName', ''))
                matches = by_name_type.get(key, [])
                if len(matches) != 1:
                    output.print_md('&nbsp;&nbsp;&nbsp;[SKIP] Row {0}: {1} / {2} -- {3}'.format(
                        row_no, key[0], key[1], 'ambiguous' if matches else 'unmatched'))
                    skipped += 1
                    continue
                dr = matches[0]

            changed = False
            for col in _EXPORT_COLS:
                if col not in _IMPORT_EDITABLE:
                    continue
                value = csv_row.get(col, '')
                if not value:
                    continue
                if ((col in allowed and value not in allowed[col]) or
                        (col == 'ScaleStr' and not re.match(r'^1:\d+$', value))):
                    output.print_md('&nbsp;&nbsp;&nbsp;[SKIP] Row {0}, {1}: "{2}" -- invalid value'.format(
                        row_no, col, value))
                    skipped_values += 1
                    continue
                if value == str(dr[col]):
                    continue
                try:
                    dr[col] = value
                    changed = True
                except Exception as ex:
                    output.print_md('&nbsp;&nbsp;&nbsp;[SKIP] Row {0}, {1}: "{2}" -- {3}'.format(
                        row_no, col, value, str(ex)))
                    skipped_values += 1

            if changed:
                eid = int(dr['ElementId'])
                self._dirty_ids.add(eid)
                dr['_IsDirty'] = True
                updated += 1

        self._update_status()
        output.print_md('**[CSV] Import complete -- {0} updated, {1} row(s) skipped, '
                        '{2} value(s) skipped.**'.format(updated, skipped, skipped_values))

    @staticmethod
    def _parse_csv_line(line):
        """RFC-4180 CSV parser: handles quoted fields with embedded commas and quotes."""
        fields = []
        field  = []
        in_quotes = False
        i = 0
        while i < len(line):
            ch = line[i]
            if in_quotes:
                if ch == '"':
                    if i + 1 < len(line) and line[i + 1] == '"':
                        field.append('"')
                        i += 2
                        continue
                    else:
                        in_quotes = False
                else:
                    field.append(ch)
            else:
                if ch == '"':
                    in_quotes = True
                elif ch == ',':
                    fields.append(''.join(field))
                    field = []
                else:
                    field.append(ch)
            i += 1
        fields.append(''.join(field))
        return fields

    # =========================================================================
    # [I] APPLY / CANCEL BUTTONS
    # =========================================================================

    def UIe_btn_apply_click(self, sender, e):
        """Commits all pending changes to the model in a single bulk Transaction."""
        success = self._apply_all_changes()
        if success:
            self._rebuild_views_grid()

    def _on_closing(self, sender, e):
        if self._dirty_ids and not self._confirm(
                '{0} pending change(s) will be discarded. Continue?'.format(
                    len(self._dirty_ids))):
            e.Cancel = True

    def UIe_btn_cancel_click(self, sender, e):
        self.Close()

    # =========================================================================
    # [J] HEADER (drag + close + minimize + maximize)
    # =========================================================================
    # UIe_header_drag, UIe_header_btn_close, UIe_header_btn_minimize,
    # and UIe_header_btn_maximize are inherited from OABaseWindow.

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
        warning_count = 0
        error_count   = 0

        t = Transaction(doc, 'OA-Tools: View Manager -- Batch Apply')
        success_messages = []
        try:
            t.Start()
            output.print_md('**[6-K] Transaction started -- OK**')

            for eid, dr in rows_to_apply:
                view_elem = doc.GetElement(make_id(eid))
                if view_elem is None:
                    output.print_md('**[WARN] View ID {0} not found -- skipped.**'.format(eid))
                    error_count += 1
                    continue
                try:
                    reasons = apply_row_to_view(
                        view_elem, dr,
                        self._template_dict,
                        self._scope_box_dict,
                        self._original_values[eid]
                    )
                    if reasons:
                        output.print_md('**[WARN] {0} -- {1}**'.format(
                            str(dr['ViewName']), '; '.join(reasons)))
                        warning_count += 1
                    else:
                        success_messages.append('&nbsp;&nbsp;&nbsp;[OK] {0}'.format(str(dr['ViewName'])))
                        success_count += 1
                except Exception as row_ex:
                    output.print_md('**[WARN] {0} -- {1}**'.format(
                        str(dr['ViewName']), str(row_ex)))
                    error_count += 1

            commit(t)
            for message in success_messages:
                output.print_md(message)
            output.print_md('**[6-K] Transaction committed -- OK**')

        except Exception as ex:
            try:
                safe_rollback(t)
                output.print_md('**[6-K] Transaction rolled back.**')
            except Exception as rb_ex:
                output.print_md('**[WARN] RollBack also failed: {0}**'.format(str(rb_ex)))
            output.print_md('**[ERROR] [6-K] Bulk apply failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('BEC Error [View Manager]', str(ex))
            return False

        self._dirty_ids.clear()
        output.print_md('---')
        output.print_md(
            '## Apply Summary\n'
            '| | |\n|---|---|\n'
            '| Applied OK       | {0} |\n'
            '| Warnings         | {1} |\n'
            '| Errors / skipped | {2} |'.format(success_count, warning_count, error_count)
        )
        return True
