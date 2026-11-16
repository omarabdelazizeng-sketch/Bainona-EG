# -*- coding: utf-8 -*-
"""Sheet Studio P5: New Sheets and Placeholders UI and pure helpers.

Provides OA_NewSheetsWindow (dialog for creating sheets from templates, views,
Excel workbooks, or placeholders) and OA_ConvertPlaceholdersWindow (dialog for
converting placeholders into real sheets).
"""
import copy
import os
import sys

try:
    from pyrevit import script as _pyrevit_paths  # noqa: F401
except ImportError:
    pass
try:
    import wpf
    from System import TimeSpan
    from System.Collections.ObjectModel import ObservableCollection
    from System.Windows import Visibility, Thickness, HorizontalAlignment, VerticalAlignment
    from System.Windows.Controls import CheckBox, TextBlock
    from System.Windows.Threading import DispatcherTimer
    from bainona.wpf import OABaseWindow
except (ImportError, Exception):
    wpf = None
    class OABaseWindow(object):
        pass

from bainona.ids import id_int
from bainona.new_sheets import plan_new_sheets, validate_planned_rows
from bainona.sheet_studio_logic import natural_sort_key, visible_text

HERE = os.path.dirname(__file__)

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)


# =============================================================================
# 1. PURE LOGIC HELPERS
# =============================================================================

def format_number_preview(prefix, start, step, pad, count=5):
    """Generate preview string of numbers: e.g. 'A-101, A-102 … A-105'.

    Parameters
    ----------
    prefix : str
    start : int or str
    step : int or str
    pad : int or str
    count : int

    Returns
    -------
    str
    """
    prefix = text_type(prefix or '')
    try:
        start_val = int(start)
    except (ValueError, TypeError):
        start_val = 1
    try:
        step_val = int(step)
    except (ValueError, TypeError):
        step_val = 1
    try:
        pad_val = max(0, int(pad))
    except (ValueError, TypeError):
        pad_val = 0
    try:
        count_val = max(1, int(count))
    except (ValueError, TypeError):
        count_val = 1

    def fmt(n):
        num_str = text_type(n)
        if len(num_str) < pad_val:
            num_str = num_str.zfill(pad_val)
        return prefix + num_str

    if count_val == 1:
        return fmt(start_val)
    elif count_val <= 3:
        items = [fmt(start_val + i * step_val) for i in range(count_val)]
        return u', '.join(items)
    else:
        first = fmt(start_val)
        second = fmt(start_val + step_val)
        last = fmt(start_val + (count_val - 1) * step_val)
        return u'{0}, {1} \u2026 {2}'.format(first, second, last)


def create_blank_excel_template(file_path):
    """Save an empty workbook template with standard Sheet Studio columns.

    Columns: Sheet Number, Sheet Name, Title Block, Views
    """
    from bainona.xlsx_core import write_workbook, WorksheetSpec
    headers = [u'Sheet Number', u'Sheet Name', u'Title Block', u'Views']
    sample_rows = [
        [u'A-101', u'Ground Floor Plan', u'', u''],
        [u'A-102', u'First Floor Plan', u'', u''],
    ]
    spec = WorksheetSpec('Sheets', headers=headers, rows=sample_rows)
    write_workbook(file_path, [spec])
    return True


# =============================================================================
# 2. VIEW-MODELS
# =============================================================================

class PlannedSheetRow(object):
    """Row model for UI_pending_grid live preview."""

    def __init__(self, raw):
        self._raw = raw
        self.Number = text_type(raw.get('number', ''))
        self.Name = text_type(raw.get('name', ''))
        self.TitleBlock = text_type(raw.get('title_block_label', ''))
        self.TitleBlockTypeId = raw.get('title_block_type_id')
        self.Views = list(raw.get('views', []))
        self.ViewsText = text_type(len(self.Views)) if self.Views else u'—'
        self.TemplateSheetId = raw.get('template_sheet_id')
        self.LevelId = raw.get('level_id')
        self.Placeholder = bool(raw.get('placeholder'))
        self.CollectionId = raw.get('collection_id')
        self.Problems = list(raw.get('problems') or [])
        self.HasProblems = bool(self.Problems)
        self.ProblemsTooltip = u'\n'.join(self.Problems) if self.Problems else u'Ready to create'
        self.Tooltip = self.ProblemsTooltip
        self.StatusText = self.Problems[0] if self.Problems else (u'Placeholder' if self.Placeholder else u'Ready')

    def to_dict(self):
        return {
            'number': self.Number,
            'name': self.Name,
            'title_block_type_id': self.TitleBlockTypeId,
            'views': self.Views,
            'template_sheet_id': self.TemplateSheetId,
            'level_id': self.LevelId,
            'placeholder': self.Placeholder,
            'collection_id': self.CollectionId,
            'problems': self.Problems,
        }


class TemplateSheetItem(object):
    def __init__(self, sheet_row):
        self.Id = sheet_row.get('id')
        num = text_type(sheet_row.get('number', ''))
        nm = text_type(sheet_row.get('name', ''))
        self.DisplayName = u'{0} — {1}'.format(num, nm) if num and nm else (num or nm or u'(Untitled)')
        tb = sheet_row.get('title_block', '')
        views = sheet_row.get('views', 0)
        self.Detail = u'{0} · {1} views'.format(tb or u'No title block', views)
        blocks = sheet_row.get('title_blocks') or []
        self.TitleBlockTypeId = blocks[0].get('type_id') if blocks else None


class UnplacedViewItem(object):
    def __init__(self, view_row):
        self.Id = view_row.get('id')
        self.Name = text_type(view_row.get('name', ''))
        self.ViewType = text_type(view_row.get('view_type', ''))
        self.IsSelected = False


class LevelItem(object):
    def __init__(self, lvl):
        self.Id = lvl.get('id')
        self.Name = text_type(lvl.get('name', ''))
        self.Elevation = lvl.get('elevation', 0.0)
        self.IsSelected = True


# =============================================================================
# 3. NEW SHEETS WINDOW
# =============================================================================

def _guard(method):
    def wrapped(*args, **kwargs):
        try:
            return method(*args, **kwargs)
        except Exception as ex:
            import traceback
            sys.stderr.write(u'NewSheets error: {0}\n{1}\n'.format(ex, traceback.format_exc()))
    return wrapped


class OA_NewSheetsWindow(OABaseWindow):
    def __init__(self, snapshot, unplaced_views, owner=None, initial_source=0):
        self._ready = False
        self.result_action = None
        self.result_payload = None

        self._snapshot = snapshot or {}
        self._all_sheets = list(self._snapshot.get('rows', []))
        self._title_blocks = list(self._snapshot.get('title_block_types', []))
        self._levels = list(self._snapshot.get('levels', []))
        self._unplaced_views = [UnplacedViewItem(v) for v in unplaced_views]

        self._tb_name_to_id = dict((tb['label'], tb['id']) for tb in self._title_blocks)
        self._tb_id_to_name = dict((tb['id'], tb['label']) for tb in self._title_blocks)

        wpf.LoadComponent(self, os.path.join(HERE, 'NewSheetsUI.xaml'))
        super(OA_NewSheetsWindow, self).__init__()

        from ss_window import initialise_dialog
        if owner is not None:
            initialise_dialog(self, owner)

        self.UI_project_title.Text = text_type(self._snapshot.get('title') or 'Sheet Studio')

        # Populate Title Block combos
        for combo in (self.UI_template_title_block, self.UI_view_title_block):
            combo.Items.Clear()
            for tb in self._title_blocks:
                combo.Items.Add(tb['label'])
            if self._title_blocks:
                combo.SelectedIndex = 0

        # Populate Template Sheet List
        self._template_items = [TemplateSheetItem(s) for s in self._all_sheets if not s.get('is_placeholder')]
        self._filter_templates('')

        # Populate Levels list
        self._level_items = [LevelItem(lvl) for lvl in self._levels]
        self._build_levels_checkboxes()

        # Populate Unplaced Views
        self._filter_views('')

        # Tab selection
        source_idx = 0
        if initial_source in (0, 1, 2, 3):
            source_idx = initial_source
        elif text_type(initial_source).lower() in ('placeholders', 'placeholder', '3'):
            source_idx = 3
        self.UI_tabs_source.SelectedIndex = source_idx

        # Search debounce timer
        self._view_timer = DispatcherTimer()
        self._view_timer.Interval = TimeSpan.FromMilliseconds(250)
        self._view_timer.Tick += self._on_view_timer_tick

        self._template_timer = DispatcherTimer()
        self._template_timer.Interval = TimeSpan.FromMilliseconds(250)
        self._template_timer.Tick += self._on_template_timer_tick

        self._ready = True
        self._sync_template_title_block()
        self._refresh_number_previews()
        self._refresh_planned()

    def _sync_template_title_block(self):
        """New sheets copied from a template default to the template's own
        title block (it defaulted to the first type in the list -- seen live)."""
        item = self.UI_template_list.SelectedItem
        type_id = getattr(item, 'TitleBlockTypeId', None)
        if type_id is None:
            return
        for index, block in enumerate(self._title_blocks):
            if block.get('id') == type_id:
                self.UI_template_title_block.SelectedIndex = index
                return

    def _build_levels_checkboxes(self):
        panel = self.UI_template_levels_list
        panel.Children.Clear()
        for lvl in self._level_items:
            cb = CheckBox()
            cb.Content = lvl.Name
            cb.IsChecked = True
            cb.Tag = lvl
            cb.Margin = Thickness(0, 0, 0, 4)
            cb.Click += self.UIe_level_toggled
            panel.Children.Add(cb)

    def _filter_templates(self, text):
        query = text_type(text or '').strip().lower()
        filtered = [t for t in self._template_items if not query or query in t.DisplayName.lower()]
        self.UI_template_list.ItemsSource = filtered
        if filtered:
            self.UI_template_list.SelectedIndex = 0

    def _filter_views(self, text):
        query = text_type(text or '').strip().lower()
        filtered = [v for v in self._unplaced_views if not query or query in v.Name.lower() or query in v.ViewType.lower()]
        self.UI_view_list.ItemsSource = filtered

    def _on_view_timer_tick(self, sender, e):
        self._view_timer.Stop()
        self._filter_views(self.UI_view_search.Text)

    def _on_template_timer_tick(self, sender, e):
        self._template_timer.Stop()
        self._filter_templates(self.UI_template_search.Text)

    def _refresh_number_previews(self):
        # Template
        p = format_number_preview(self.UI_template_prefix.Text, self.UI_template_start.Text,
                                  self.UI_template_step.Text, self.UI_template_pad.Text,
                                  self.UI_template_count.Text)
        self.UI_template_num_preview.Text = p

        # Views
        ticked_views_count = sum(1 for v in self._unplaced_views if v.IsSelected)
        p = format_number_preview(self.UI_view_prefix.Text, self.UI_view_start.Text,
                                  self.UI_view_step.Text, self.UI_view_pad.Text,
                                  max(1, ticked_views_count))
        self.UI_view_num_preview.Text = p

        # Placeholders
        p = format_number_preview(self.UI_placeholder_prefix.Text, self.UI_placeholder_start.Text,
                                  self.UI_placeholder_step.Text, self.UI_placeholder_pad.Text,
                                  self.UI_placeholder_count.Text)
        self.UI_placeholder_num_preview.Text = p

    def _view_name_map(self):
        """Excel 'Views' cells name views: map names of views not yet on a sheet
        to ids. Names used by more than one view are left out (ambiguous), so the
        planner reports them instead of guessing (names were never resolved before)."""
        counts = {}
        for v in self._unplaced_views:
            counts[v.Name] = counts.get(v.Name, 0) + 1
        return dict((v.Name, v.Id) for v in self._unplaced_views if counts[v.Name] == 1)

    def _selected_tb_id(self, combo):
        idx = combo.SelectedIndex
        if idx >= 0 and idx < len(self._title_blocks):
            return self._title_blocks[idx]['id']
        return None

    def _refresh_planned(self):
        if not self._ready:
            return

        tab_idx = self.UI_tabs_source.SelectedIndex
        spec = {}

        if tab_idx == 0:  # From Template Sheet
            selected_tmpl = self.UI_template_list.SelectedItem
            tmpl_id = selected_tmpl.Id if selected_tmpl is not None else None
            tb_id = self._selected_tb_id(self.UI_template_title_block)
            by_levels = bool(self.UI_template_by_levels.IsChecked)

            prefix = self.UI_template_prefix.Text
            num_pattern = u'{0}{{#}}'.format(prefix)
            name_pattern = self.UI_name_pattern.Text

            spec = {
                'source': 'template',
                'template_sheet_id': tmpl_id,
                'title_block_type_id': tb_id,
                'number_pattern': num_pattern,
                'name_pattern': name_pattern,
                'start': self._parse_int(self.UI_template_start.Text, 1),
                'step': self._parse_int(self.UI_template_step.Text, 1),
                'pad': self._parse_int(self.UI_template_pad.Text, 0),
            }
            if by_levels:
                selected_lvls = [lvl.Id for lvl in self._level_items if lvl.IsSelected]
                spec['levels'] = [{'id': lvl.Id, 'name': lvl.Name} for lvl in self._level_items if lvl.IsSelected]
            else:
                spec['count'] = self._parse_int(self.UI_template_count.Text, 1)

        elif tab_idx == 1:  # From Views
            ticked_views = [v for v in self._unplaced_views if v.IsSelected]
            tb_id = self._selected_tb_id(self.UI_view_title_block)
            prefix = self.UI_view_prefix.Text
            num_pattern = u'{0}{{#}}'.format(prefix)
            name_pattern = self.UI_view_name_pattern.Text

            spec = {
                'source': 'views',
                'views': [{'id': v.Id, 'name': v.Name, 'type': v.ViewType} for v in ticked_views],
                'title_block_type_id': tb_id,
                'number_pattern': num_pattern,
                'name_pattern': name_pattern,
                'start': self._parse_int(self.UI_view_start.Text, 1),
                'step': self._parse_int(self.UI_view_step.Text, 1),
                'pad': self._parse_int(self.UI_view_pad.Text, 0),
            }

        elif tab_idx == 2:  # From Excel
            excel_path = self.UI_import_path.Text.strip()
            if excel_path and os.path.isfile(excel_path):
                spec = {
                    'source': 'excel',
                    'path': excel_path,
                    'title_block_name_to_id': self._tb_name_to_id,
                    'view_names_to_ids': self._view_name_map(),
                }
            else:
                spec = {'source': 'excel', 'rows': []}

        elif tab_idx == 3:  # From Placeholders
            prefix = self.UI_placeholder_prefix.Text
            num_pattern = u'{0}{{#}}'.format(prefix)
            name_pattern = self.UI_placeholder_name_pattern.Text

            spec = {
                'source': 'placeholders',
                'count': self._parse_int(self.UI_placeholder_count.Text, 1),
                'number_pattern': num_pattern,
                'name_pattern': name_pattern,
                'start': self._parse_int(self.UI_placeholder_start.Text, 1),
                'step': self._parse_int(self.UI_placeholder_step.Text, 1),
                'pad': self._parse_int(self.UI_placeholder_pad.Text, 0),
            }

        # Run pure planner
        planned = plan_new_sheets(
            spec,
            existing_rows=self._all_sheets,
            has_collections=bool(self._snapshot.get('has_collections', False))
        )

        # Attach title block display label
        for p in planned:
            tbid = p.get('title_block_type_id')
            p['title_block_label'] = self._tb_id_to_name.get(tbid, u'(None)' if p.get('placeholder') else u'—')

        self._current_planned = [PlannedSheetRow(p) for p in planned]

        # ObservableCollection for UI_pending_grid
        obs = ObservableCollection[PlannedSheetRow]()
        for row in self._current_planned:
            obs.Add(row)
        self.UI_pending_grid.ItemsSource = obs

        valid_count = sum(1 for r in self._current_planned if not r.HasProblems)
        if tab_idx == 0 and bool(self.UI_template_by_levels.IsChecked) and not any(lvl.IsSelected for lvl in self._level_items):
            self.UI_pending_status.Text = u'No levels selected. Tick one or more levels to plan sheets.'
        elif not self._current_planned:
            self.UI_pending_status.Text = u'No sheets planned.'
        else:
            self.UI_pending_status.Text = u'{0} sheets ready to create'.format(valid_count)
        btn_label = u'Create {0} Sheets'.format(valid_count) if valid_count != 1 else u'Create 1 Sheet'
        self.UI_btn_create_sheets.Content = btn_label
        self.UI_btn_create_sheets.IsEnabled = (valid_count > 0)

    def _parse_int(self, text, default):
        try:
            return int(text)
        except (ValueError, TypeError):
            return default

    # -------------------------------------------------------------------------
    # Event Handlers
    # -------------------------------------------------------------------------
    @_guard
    def UIe_header_drag(self, sender, e):
        self.DragMove()

    @_guard
    def UIe_header_btn_minimize(self, sender, e):
        from System.Windows import WindowState
        self.WindowState = WindowState.Minimized

    @_guard
    def UIe_header_btn_maximize(self, sender, e):
        from System.Windows import WindowState
        self.WindowState = WindowState.Normal if self.WindowState == WindowState.Maximized else WindowState.Maximized

    @_guard
    def UIe_header_btn_close(self, sender, e):
        self.Close()

    @_guard
    def UIe_source_tab_changed(self, sender, e):
        if self._ready:
            self._refresh_number_previews()
            self._refresh_planned()

    @_guard
    def UIe_template_search_changed(self, sender, e):
        if self._ready:
            self._template_timer.Stop()
            self._template_timer.Start()

    @_guard
    def UIe_template_selected(self, sender, e):
        if self._ready:
            self._sync_template_title_block()
            self._refresh_planned()

    @_guard
    def UIe_template_option_changed(self, sender, e):
        if self._ready:
            self._refresh_planned()

    @_guard
    def UIe_template_by_levels_changed(self, sender, e):
        if self._ready:
            by_levels = bool(self.UI_template_by_levels.IsChecked)
            self.UI_template_levels_container.Visibility = Visibility.Visible if by_levels else Visibility.Collapsed
            self.UI_template_count_container.Visibility = Visibility.Collapsed if by_levels else Visibility.Visible
            self._refresh_planned()

    @_guard
    def UIe_level_toggled(self, sender, e):
        if self._ready:
            cb = sender
            lvl = cb.Tag
            lvl.IsSelected = bool(cb.IsChecked)
            self._refresh_planned()

    @_guard
    def UIe_template_count_changed(self, sender, e):
        if self._ready:
            self._refresh_number_previews()
            self._refresh_planned()

    @_guard
    def UIe_template_number_changed(self, sender, e):
        if self._ready:
            self._refresh_number_previews()
            self._refresh_planned()

    @_guard
    def UIe_template_name_changed(self, sender, e):
        if self._ready:
            self._refresh_planned()

    @_guard
    def UIe_template_tb_changed(self, sender, e):
        if self._ready:
            self._refresh_planned()

    @_guard
    def UIe_view_search_changed(self, sender, e):
        if self._ready:
            self._view_timer.Stop()
            self._view_timer.Start()

    @_guard
    def UIe_view_toggled(self, sender, e):
        if self._ready:
            self._refresh_number_previews()
            self._refresh_planned()

    @_guard
    def UIe_view_option_changed(self, sender, e):
        if self._ready:
            self._refresh_planned()

    @_guard
    def UIe_view_number_changed(self, sender, e):
        if self._ready:
            self._refresh_number_previews()
            self._refresh_planned()

    @_guard
    def UIe_view_name_changed(self, sender, e):
        if self._ready:
            self._refresh_planned()

    @_guard
    def UIe_view_tb_changed(self, sender, e):
        if self._ready:
            self._refresh_planned()

    @_guard
    def UIe_placeholder_count_changed(self, sender, e):
        if self._ready:
            self._refresh_number_previews()
            self._refresh_planned()

    @_guard
    def UIe_placeholder_number_changed(self, sender, e):
        if self._ready:
            self._refresh_number_previews()
            self._refresh_planned()

    @_guard
    def UIe_placeholder_name_changed(self, sender, e):
        if self._ready:
            self._refresh_planned()

    @_guard
    def UIe_btn_import_browse(self, sender, e):
        from Microsoft.Win32 import OpenFileDialog
        dlg = OpenFileDialog()
        dlg.Filter = 'Excel Workbook (*.xlsx)|*.xlsx|All Files (*.*)|*.*'
        dlg.Title = 'Select Excel Sheet Schedule'
        if dlg.ShowDialog() == True:
            self.UI_import_path.Text = dlg.FileName
            from bainona.new_sheets import _parse_excel_source
            rows = _parse_excel_source({
                'path': dlg.FileName,
                'title_block_name_to_id': self._tb_name_to_id,
                'view_names_to_ids': self._view_name_map(),
            })
            self.UI_import_status.Text = u'Loaded {0} rows from {1}'.format(len(rows), os.path.basename(dlg.FileName))
            # Populate UI_import_preview_grid
            obs = ObservableCollection[PlannedSheetRow]()
            for r in rows:
                tbid = r.get('title_block_type_id')
                r['title_block_label'] = self._tb_id_to_name.get(tbid, u'—')
                obs.Add(PlannedSheetRow(r))
            self.UI_import_preview_grid.ItemsSource = obs
            self._refresh_planned()

    @_guard
    def UIe_btn_export_import_template(self, sender, e):
        from Microsoft.Win32 import SaveFileDialog
        dlg = SaveFileDialog()
        dlg.Filter = 'Excel Workbook (*.xlsx)|*.xlsx'
        dlg.FileName = 'Sheet-Creation-Template.xlsx'
        dlg.Title = 'Save Blank Sheet Creation Template'
        if dlg.ShowDialog() == True:
            create_blank_excel_template(dlg.FileName)
            from pyrevit import forms
            forms.alert('Saved blank template:\n' + dlg.FileName, title='New Sheets')

    def _revalidate_planned(self):
        has_collections = bool(self._snapshot.get('has_collections', False))
        rows_data = [r.to_dict() for r in self._current_planned]
        validate_planned_rows(rows_data, existing_rows=self._all_sheets, has_collections=has_collections)
        for r, d in zip(self._current_planned, rows_data):
            r.Problems = list(d.get('problems') or [])
            r.HasProblems = bool(r.Problems)
            r.ProblemsTooltip = u'\n'.join(r.Problems) if r.Problems else u'Ready to create'
            r.Tooltip = r.ProblemsTooltip
            r.StatusText = r.Problems[0] if r.Problems else (u'Placeholder' if r.Placeholder else u'Ready')
        if hasattr(self, 'UI_pending_grid') and self.UI_pending_grid is not None:
            try:
                self.UI_pending_grid.Items.Refresh()
            except Exception:
                pass
        valid_count = sum(1 for r in self._current_planned if not r.HasProblems)
        self.UI_pending_status.Text = u'{0} sheets ready to create'.format(valid_count)
        btn_label = u'Create {0} Sheets'.format(valid_count) if valid_count != 1 else u'Create 1 Sheet'
        self.UI_btn_create_sheets.Content = btn_label
        self.UI_btn_create_sheets.IsEnabled = (valid_count > 0)

    @_guard
    def UIe_pending_cell_edit_ending(self, sender, e):
        # After editing cell in UI_pending_grid, commit edit and re-validate
        if hasattr(e, 'EditAction'):
            from System.Windows.Controls import DataGridEditAction, TextBox
            if e.EditAction == DataGridEditAction.Commit:
                row = e.Row.Item
                header = str(e.Column.Header) if e.Column else ''
                if isinstance(e.EditingElement, TextBox):
                    new_val = e.EditingElement.Text
                    if header == 'Number':
                        row.Number = new_val
                    elif header == 'Name':
                        row.Name = new_val
                self._revalidate_planned()
                if hasattr(self, 'Dispatcher'):
                    from System import Action
                    from System.Windows.Threading import DispatcherPriority
                    self.Dispatcher.BeginInvoke(Action(self._revalidate_planned), DispatcherPriority.Background)
        else:
            self._revalidate_planned()

    @_guard
    def UIe_btn_create_sheets(self, sender, e):
        valid = [r for r in self._current_planned if not r.HasProblems]
        if not valid:
            return

        tab_idx = self.UI_tabs_source.SelectedIndex
        options = {
            'keep_legends': bool(self.UI_template_legends.IsChecked),
            'keep_schedules': bool(self.UI_template_schedules.IsChecked),
            'copy_template_extras': bool(self.UI_template_legends.IsChecked or self.UI_template_schedules.IsChecked),
            'duplicate_views': bool(self.UI_template_views.IsChecked),
            'copy_tb_params': bool(self.UI_template_tb_params.IsChecked),
        }

        self.result_action = 'new_sheets'
        self.result_payload = {
            'planned': [r.to_dict() for r in valid],
            'options': options,
        }
        self.Close()

    @_guard
    def UIe_btn_cancel(self, sender, e):
        self.Close()


# =============================================================================
# 4. CONVERT PLACEHOLDERS WINDOW
# =============================================================================

class OA_ConvertPlaceholdersWindow(OABaseWindow):
    def __init__(self, placeholders, all_sheets, title_block_types, owner=None):
        self._placeholders = list(placeholders or [])
        self._all_sheets = list(all_sheets or [])
        self._title_blocks = list(title_block_types or [])

        self.result_action = None
        self.result_payload = None

        wpf.LoadComponent(self, os.path.join(HERE, 'ConvertPlaceholdersUI.xaml'))
        super(OA_ConvertPlaceholdersWindow, self).__init__()

        from ss_window import initialise_dialog
        if owner is not None:
            initialise_dialog(self, owner)

        self.UI_scope.Text = u'Convert {0} placeholders into real sheets'.format(len(self._placeholders))

        # Title blocks (required)
        self.UI_title_block.Items.Clear()
        for tb in self._title_blocks:
            self.UI_title_block.Items.Add(tb['label'])
        if self._title_blocks:
            self.UI_title_block.SelectedIndex = 0

        # Template sheets (optional)
        self.UI_template_sheet.Items.Clear()
        self.UI_template_sheet.Items.Add(u'<None>')
        def is_pl(item):
            if hasattr(item, 'State'):
                return item.State == 'Placeholder'
            return bool(item.get('is_placeholder'))
        def item_prop(item, key, attr):
            if hasattr(item, attr):
                return getattr(item, attr)
            return item.get(key, '')
        def item_id(item):
            if hasattr(item, 'Id'):
                return item.Id
            return item.get('id')

        self._templates = [s for s in self._all_sheets if not is_pl(s)]
        for s in self._templates:
            self.UI_template_sheet.Items.Add(u'{0} \u2014 {1}'.format(
                item_prop(s, 'number', 'Number'), item_prop(s, 'name', 'Name')))
        self.UI_template_sheet.SelectedIndex = 0
        self.UI_template_extras_panel.Visibility = Visibility.Collapsed

        self.UI_btn_convert.Content = u'Convert ({0})'.format(len(self._placeholders))

    @_guard
    def UIe_header_drag(self, sender, e):
        self.DragMove()

    @_guard
    def UIe_header_btn_close(self, sender, e):
        self.Close()

    @_guard
    def UIe_title_block_changed(self, sender, e):
        self.UI_validation_error.Visibility = Visibility.Collapsed

    @_guard
    def UIe_template_sheet_changed(self, sender, e):
        idx = self.UI_template_sheet.SelectedIndex
        has_template = (idx > 0)
        self.UI_template_extras_panel.Visibility = Visibility.Visible if has_template else Visibility.Collapsed

    @_guard
    def UIe_btn_convert(self, sender, e):
        tb_idx = self.UI_title_block.SelectedIndex
        if tb_idx < 0 or tb_idx >= len(self._title_blocks):
            self.UI_validation_error.Text = 'A Title Block is required to convert placeholders.'
            self.UI_validation_error.Visibility = Visibility.Visible
            return

        tb_id = self._title_blocks[tb_idx]['id']
        tmpl_idx = self.UI_template_sheet.SelectedIndex
        tmpl_id = None
        if tmpl_idx > 0 and (tmpl_idx - 1) < len(self._templates):
            t_obj = self._templates[tmpl_idx - 1]
            tmpl_id = t_obj.Id if hasattr(t_obj, 'Id') else t_obj.get('id')

        options = {
            'keep_legends': bool(self.UI_keep_legends.IsChecked),
            'keep_schedules': bool(self.UI_keep_schedules.IsChecked),
            'duplicate_views': bool(self.UI_duplicate_views.IsChecked),
            'copy_template_extras': bool(self.UI_keep_legends.IsChecked or self.UI_keep_schedules.IsChecked),
        }

        self.result_action = 'convert_placeholders'
        self.result_payload = {
            'sheet_ids': [p.Id if hasattr(p, 'Id') else p['id'] for p in self._placeholders],
            'title_block_type_id': tb_id,
            'template_sheet_id': tmpl_id,
            'options': options,
        }
        self.Close()

    @_guard
    def UIe_btn_cancel(self, sender, e):
        self.Close()
