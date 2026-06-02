# -*- coding: utf-8 -*-
# Batch Renamer -- WPF window class. NO Revit writes happen here.
# Author: Omar Abdelaziz

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import (
    CornerRadius, FontWeights, Style, Setter,
    TextWrapping, Thickness, Visibility, Window,
)
from System.Windows.Controls import (
    Border, Button, DataGrid, DataGridCheckBoxColumn,
    DataGridGridLinesVisibility, DataGridHeadersVisibility,
    DataGridLength, DataGridLengthUnitType, DataGridSelectionMode,
    DataGridTextColumn, Orientation, StackPanel, TabItem, TextBlock,
)
from System.Windows.Data import Binding, BindingMode, UpdateSourceTrigger
from System.Windows.Input import Cursors
from System.Windows.Media import Brushes, Color, SolidColorBrush
from Microsoft.Win32 import OpenFileDialog, SaveFileDialog

PATH_XAML = os.path.join(os.path.dirname(__file__), 'UI.xaml')

# ---------------------------------------------------------------------------
# Brand colour singletons (created once, frozen so WPF doesn't copy them)
# ---------------------------------------------------------------------------
_NAVY  = SolidColorBrush(Color.FromRgb(0x1A, 0x3A, 0x6B))
_GOLD  = SolidColorBrush(Color.FromRgb(0xC9, 0xA2, 0x27))
_MUTED = SolidColorBrush(Color.FromRgb(0x6B, 0x7A, 0x99))
_NAVY.Freeze(); _GOLD.Freeze(); _MUTED.Freeze()

# ---------------------------------------------------------------------------
# Category display order for tabs
# ---------------------------------------------------------------------------
CATEGORY_ORDER = [
    ('shared_params',  'Shared Params'),
    ('project_params', 'Project Params'),
    ('line_patterns',  'Line Patterns'),
    ('fill_patterns',  'Fill Patterns'),
    ('families',       'Families'),
    ('view_templates', 'View Templates'),
]


# =============================================================================
# DATA CLASS
# =============================================================================

class RenameRow(object):
    """
    Plain Python row — no INotifyPropertyChanged (unreliable in IronPython).
    IsSelected is TwoWay-bound to the DataGrid checkbox column.
    Arrow is a static display string. _element holds the Revit API object.
    """
    def __init__(self, element, current, new, cat_key=''):
        self.IsSelected = True
        self.Current    = current
        self.New        = new
        self.Arrow      = u'→'   # →
        self._element   = element
        self._cat_key   = cat_key


# =============================================================================
# WINDOW CLASS  (follows exact Link Manager pattern)
# =============================================================================

class OA_BatchRenamerWindow(Window):
    """
    Data-collection window for the Batch Renamer.
    No Revit API writes happen here — handlers stash choices into
    self.result_* and Close(). script.py reads result_* after ShowDialog().

    Pass scan_results + settings to open directly on Screen 2.
    """

    SCREEN_SETUP   = 'setup'
    SCREEN_REVIEW  = 'review'
    SCREEN_RESULTS = 'results'

    def __init__(self, start_screen=SCREEN_SETUP,
                 scan_results=None, settings=None,
                 log_lines=None, counts=None, error_count=0):
        wpf.LoadComponent(self, PATH_XAML)

        # result_* read by script.py after ShowDialog() returns
        self.result_action   = None
        self.result_settings = None   # dict from Screen 1
        self.result_rows     = None   # list[RenameRow] selected on Screen 2

        # Per-category storage built by _build_review_screen()
        self._tab_rows        = {}    # cat_key → [RenameRow]
        self._tab_collections = {}    # cat_key → ObservableCollection[RenameRow]

        self._wire_events()
        self._sync_sp_card()

        if log_lines is not None:
            self._populate_results(log_lines, counts or {}, error_count)
            self._show_screen(self.SCREEN_RESULTS)
        elif scan_results is not None and settings is not None:
            self._restore_screen1(settings)
            self._build_review_screen(scan_results, settings)
            self._show_screen(self.SCREEN_REVIEW)
        else:
            self._show_screen(start_screen)

    # =========================================================================
    # EVENT WIRING
    # =========================================================================
    def _wire_events(self):
        # Mode radio group (Screen 1)
        self.UI_rb_find_replace.Checked += self.UIe_mode_changed
        self.UI_rb_prefix.Checked        += self.UIe_mode_changed
        self.UI_rb_suffix.Checked        += self.UIe_mode_changed

        # Shared Parameters checkbox → SP file card visibility
        self.UI_cb_cat_shared.Checked   += self.UIe_sp_cat_changed
        self.UI_cb_cat_shared.Unchecked += self.UIe_sp_cat_changed

        # SP file dialogs
        self.UI_btn_browse_sp.Click  += self.UIe_btn_browse_sp
        self.UI_btn_save_as_sp.Click += self.UIe_btn_save_as_sp

        # Screen 1 action
        self.UI_btn_scan.Click += self.UIe_btn_scan

        # Screen 2 actions
        self.UI_btn_back.Click += self.UIe_btn_back
        self.UI_btn_run.Click  += self.UIe_btn_run

        # Screen 3 action
        self.UI_btn_close.Click += self.UIe_btn_close

    # =========================================================================
    # SCREEN SWITCHING
    # =========================================================================
    def _show_screen(self, screen_id):
        self.UI_screen_setup.Visibility   = (
            Visibility.Visible if screen_id == self.SCREEN_SETUP   else Visibility.Collapsed)
        self.UI_screen_review.Visibility  = (
            Visibility.Visible if screen_id == self.SCREEN_REVIEW  else Visibility.Collapsed)
        self.UI_screen_results.Visibility = (
            Visibility.Visible if screen_id == self.SCREEN_RESULTS else Visibility.Collapsed)

    # =========================================================================
    # SCREEN 1 — MODE TOGGLE
    # =========================================================================
    def UIe_mode_changed(self, sender, e):
        # Guard: Checked fires during LoadComponent before all controls are ready
        if not hasattr(self, 'UI_panel_fr'):
            return
        self.UI_panel_fr.Visibility     = (
            Visibility.Visible if self.UI_rb_find_replace.IsChecked else Visibility.Collapsed)
        self.UI_panel_prefix.Visibility = (
            Visibility.Visible if self.UI_rb_prefix.IsChecked       else Visibility.Collapsed)
        self.UI_panel_suffix.Visibility = (
            Visibility.Visible if self.UI_rb_suffix.IsChecked       else Visibility.Collapsed)

    # =========================================================================
    # SCREEN 1 — SP CARD VISIBILITY
    # =========================================================================
    def _sync_sp_card(self):
        visible = bool(self.UI_cb_cat_shared.IsChecked)
        self.UI_panel_sp_file.Visibility = (
            Visibility.Visible if visible else Visibility.Collapsed)

    def UIe_sp_cat_changed(self, sender, e):
        self._sync_sp_card()

    # =========================================================================
    # SCREEN 1 — SP FILE DIALOGS
    # =========================================================================
    def UIe_btn_browse_sp(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title  = 'Select Shared Parameter File'
        dlg.Filter = 'Shared Parameter Files (*.txt)|*.txt|All Files (*.*)|*.*'
        if dlg.ShowDialog():
            self.UI_tb_sp_path.Text = dlg.FileName

    def UIe_btn_save_as_sp(self, sender, e):
        dlg = SaveFileDialog()
        dlg.Title      = 'Save Reconstructed Shared Parameter File'
        dlg.Filter     = 'Shared Parameter Files (*.txt)|*.txt'
        dlg.DefaultExt = 'txt'
        if dlg.ShowDialog():
            self.UI_tb_sp_save_path.Text = dlg.FileName

    # =========================================================================
    # SCREEN 1 — VALIDATION & SCAN
    # =========================================================================
    def _show_error(self, msg):
        self.UI_lbl_error.Text       = msg
        self.UI_lbl_error.Visibility = Visibility.Visible

    def _clear_error(self):
        self.UI_lbl_error.Visibility = Visibility.Collapsed

    def _validate_setup(self):
        """Returns (ok: bool, error_msg: str|None)."""
        if self.UI_rb_find_replace.IsChecked:
            if not (self.UI_tb_find.Text or '').strip():
                return False, 'Please enter the text to find.'
        elif self.UI_rb_prefix.IsChecked:
            if not (self.UI_tb_prefix.Text or '').strip():
                return False, 'Please enter a prefix to add.'
        elif self.UI_rb_suffix.IsChecked:
            if not (self.UI_tb_suffix.Text or '').strip():
                return False, 'Please enter a suffix to add.'

        cats = [self.UI_cb_cat_shared, self.UI_cb_cat_line, self.UI_cb_cat_fill,
                self.UI_cb_cat_families, self.UI_cb_cat_vt, self.UI_cb_cat_project]
        if not any(bool(c.IsChecked) for c in cats):
            return False, 'Please select at least one category to include.'

        if self.UI_cb_cat_shared.IsChecked:
            if self.UI_rb_sp_have.IsChecked:
                if not (self.UI_tb_sp_path.Text or '').strip():
                    return False, 'Please browse to the Shared Parameter .txt file.'
            else:
                if not (self.UI_tb_sp_save_path.Text or '').strip():
                    return False, 'Please choose where to save the reconstructed .txt file.'

        return True, None

    def UIe_btn_scan(self, sender, e):
        self._clear_error()
        ok, msg = self._validate_setup()
        if not ok:
            self._show_error(msg)
            return

        mode    = ('find_replace' if self.UI_rb_find_replace.IsChecked else
                   'add_prefix'   if self.UI_rb_prefix.IsChecked       else 'add_suffix')
        sp_mode = 'have' if self.UI_rb_sp_have.IsChecked else 'reconstruct'

        self.result_action   = 'scan'
        self.result_settings = {
            'mode':           mode,
            'find':           (self.UI_tb_find.Text    or '').strip(),
            'replace':        (self.UI_tb_replace.Text or '').strip(),
            'case_sensitive': bool(self.UI_cb_case.IsChecked),
            'prefix':         (self.UI_tb_prefix.Text  or '').strip(),
            'suffix':         (self.UI_tb_suffix.Text  or '').strip(),
            'cat_shared':     bool(self.UI_cb_cat_shared.IsChecked),
            'cat_line':       bool(self.UI_cb_cat_line.IsChecked),
            'cat_fill':       bool(self.UI_cb_cat_fill.IsChecked),
            'cat_families':   bool(self.UI_cb_cat_families.IsChecked),
            'cat_vt':         bool(self.UI_cb_cat_vt.IsChecked),
            'cat_project':    bool(self.UI_cb_cat_project.IsChecked),
            'sp_mode':        sp_mode,
            'sp_txt_path':    (self.UI_tb_sp_path.Text      or '').strip(),
            'sp_save_path':   (self.UI_tb_sp_save_path.Text or '').strip(),
        }
        self.Close()

    # =========================================================================
    # SCREEN 1 — RESTORE INPUTS (used when window re-opens for Screen 2)
    # =========================================================================
    def _restore_screen1(self, settings):
        """Pre-populate Screen 1 controls so Back → re-SCAN works correctly."""
        mode = settings.get('mode', 'find_replace')
        self.UI_rb_find_replace.IsChecked = (mode == 'find_replace')
        self.UI_rb_prefix.IsChecked       = (mode == 'add_prefix')
        self.UI_rb_suffix.IsChecked       = (mode == 'add_suffix')

        self.UI_tb_find.Text      = settings.get('find',    '')
        self.UI_tb_replace.Text   = settings.get('replace', '')
        self.UI_cb_case.IsChecked = settings.get('case_sensitive', False)
        self.UI_tb_prefix.Text    = settings.get('prefix',  '')
        self.UI_tb_suffix.Text    = settings.get('suffix',  '')

        self.UI_cb_cat_shared.IsChecked   = settings.get('cat_shared',   True)
        self.UI_cb_cat_line.IsChecked     = settings.get('cat_line',     True)
        self.UI_cb_cat_fill.IsChecked     = settings.get('cat_fill',     True)
        self.UI_cb_cat_families.IsChecked = settings.get('cat_families', True)
        self.UI_cb_cat_vt.IsChecked       = settings.get('cat_vt',       True)
        self.UI_cb_cat_project.IsChecked  = settings.get('cat_project',  True)

        sp_mode = settings.get('sp_mode', 'have')
        self.UI_rb_sp_have.IsChecked        = (sp_mode == 'have')
        self.UI_rb_sp_reconstruct.IsChecked = (sp_mode == 'reconstruct')
        self.UI_tb_sp_path.Text      = settings.get('sp_txt_path',  '')
        self.UI_tb_sp_save_path.Text = settings.get('sp_save_path', '')

        self._sync_sp_card()
        self._clear_error()

    # =========================================================================
    # SCREEN 2 — BUILD REVIEW TABS
    # =========================================================================
    def _build_review_screen(self, scan_results, settings):
        self._tab_rows        = {}
        self._tab_collections = {}
        self.UI_tabs.Items.Clear()

        total = sum(len(v) for v in scan_results.values())
        self.UI_lbl_count.Text = str(total)

        if total == 0:
            self.UI_lbl_empty.Visibility = Visibility.Visible
            self.UI_tabs.Visibility      = Visibility.Collapsed
            self.UI_btn_run.IsEnabled    = False
            return

        self.UI_lbl_empty.Visibility = Visibility.Collapsed
        self.UI_tabs.Visibility      = Visibility.Visible

        for cat_key, cat_label in CATEGORY_ORDER:
            rows_raw = scan_results.get(cat_key, [])
            if not rows_raw:
                continue

            row_objs = [RenameRow(r['element'], r['current'], r['new'], cat_key)
                        for r in rows_raw]
            self._tab_rows[cat_key] = row_objs

            coll = ObservableCollection[RenameRow]()
            for row in row_objs:
                coll.Add(row)
            self._tab_collections[cat_key] = coll

            tab         = TabItem()
            tab.Header  = '{0}  ({1})'.format(cat_label, len(rows_raw))
            tab.Content = self._make_tab_content(cat_key, coll, settings)
            self.UI_tabs.Items.Add(tab)

        self._refresh_run_button()

    # ---- tab content -------------------------------------------------------

    def _make_tab_content(self, cat_key, coll, settings):
        panel = StackPanel()
        panel.Margin = Thickness(0, 8, 0, 4)

        # Warning banners
        if cat_key == 'shared_params':
            panel.Children.Add(self._banner(
                u'⚠  The .txt shared parameter file will be updated first. '
                u'A backup will be saved alongside it as *.bak.',
                bg=(0xFE, 0xE2, 0xE2), fg=(0x99, 0x1B, 0x1B)))
            if settings.get('sp_mode') == 'reconstruct':
                panel.Children.Add(self._banner(
                    u'ℹ  A new .txt file will be generated from model GUIDs, '
                    u'preserving all existing parameter data.',
                    bg=(0xFF, 0xED, 0xC2), fg=(0x92, 0x40, 0x09)))

        # DataGrid
        panel.Children.Add(self._make_data_grid(cat_key, coll))

        # Family note
        if cat_key == 'families':
            panel.Children.Add(self._banner(
                u'ℹ  Renaming a loaded family does not rename the .rfa file '
                u'on disk. Rename the source file in your library manually.',
                bg=(0xFE, 0xF3, 0xC7), fg=(0x78, 0x35, 0x0F)))

        # Select / Deselect bar
        panel.Children.Add(self._make_select_bar(cat_key))
        return panel

    def _make_data_grid(self, cat_key, coll):
        grid = DataGrid()
        grid.AutoGenerateColumns      = False
        grid.CanUserAddRows           = False
        grid.CanUserDeleteRows        = False
        grid.CanUserSortColumns       = False
        grid.CanUserResizeRows        = False
        grid.HeadersVisibility        = DataGridHeadersVisibility.Column
        grid.GridLinesVisibility      = DataGridGridLinesVisibility.Horizontal
        grid.HorizontalGridLinesBrush = SolidColorBrush(Color.FromRgb(0xE2, 0xE7, 0xF0))
        grid.RowBackground            = Brushes.White
        grid.AlternatingRowBackground = SolidColorBrush(Color.FromRgb(0xF7, 0xF9, 0xFC))
        grid.BorderBrush              = SolidColorBrush(Color.FromRgb(0xD1, 0xD9, 0xE6))
        grid.BorderThickness          = Thickness(1)
        grid.SelectionMode            = DataGridSelectionMode.Extended
        grid.RowHeight                = 24
        grid.ColumnHeaderHeight       = 28
        grid.MaxHeight                = 340
        grid.ItemsSource              = coll

        # CheckBox column
        b_chk = Binding('IsSelected')
        b_chk.Mode = BindingMode.TwoWay
        b_chk.UpdateSourceTrigger = UpdateSourceTrigger.PropertyChanged
        col_chk         = DataGridCheckBoxColumn()
        col_chk.Header  = ''
        col_chk.Width   = DataGridLength(40)
        col_chk.Binding = b_chk

        # Current Name column (muted text)
        muted_style = Style(TextBlock)
        muted_style.Setters.Add(Setter(TextBlock.ForegroundProperty, _MUTED))
        col_cur              = DataGridTextColumn()
        col_cur.Header       = 'Current Name'
        col_cur.Width        = DataGridLength(1, DataGridLengthUnitType.Star)
        col_cur.IsReadOnly   = True
        col_cur.Binding      = Binding('Current')
        col_cur.ElementStyle = muted_style

        # Arrow column
        col_arr            = DataGridTextColumn()
        col_arr.Header     = ''
        col_arr.Width      = DataGridLength(28)
        col_arr.IsReadOnly = True
        col_arr.Binding    = Binding('Arrow')

        # New Name column (gold + semibold)
        gold_style = Style(TextBlock)
        gold_style.Setters.Add(Setter(TextBlock.ForegroundProperty, _GOLD))
        gold_style.Setters.Add(Setter(TextBlock.FontWeightProperty, FontWeights.SemiBold))
        col_new              = DataGridTextColumn()
        col_new.Header       = 'New Name'
        col_new.Width        = DataGridLength(1, DataGridLengthUnitType.Star)
        col_new.IsReadOnly   = True
        col_new.Binding      = Binding('New')
        col_new.ElementStyle = gold_style

        grid.Columns.Add(col_chk)
        grid.Columns.Add(col_cur)
        grid.Columns.Add(col_arr)
        grid.Columns.Add(col_new)

        # Refresh Run button after each checkbox commit
        def _on_cell_edit(s, e, ck=cat_key):
            self._refresh_run_button()
        grid.CellEditEnding += _on_cell_edit

        return grid

    def _banner(self, text, bg, fg):
        bdr              = Border()
        bdr.Background   = SolidColorBrush(Color.FromRgb(*bg))
        bdr.CornerRadius = CornerRadius(4)
        bdr.Padding      = Thickness(10, 8, 10, 8)
        bdr.Margin       = Thickness(0, 0, 0, 6)
        tb               = TextBlock()
        tb.Text          = text
        tb.Foreground    = SolidColorBrush(Color.FromRgb(*fg))
        tb.FontWeight    = FontWeights.SemiBold
        tb.TextWrapping  = TextWrapping.Wrap
        bdr.Child        = tb
        return bdr

    def _make_select_bar(self, cat_key):
        bar             = StackPanel()
        bar.Orientation = Orientation.Horizontal
        bar.Margin      = Thickness(0, 4, 0, 0)

        def on_all(s, e, ck=cat_key):
            for row in self._tab_rows.get(ck, []):
                row.IsSelected = True
            self._rebuild_collection(ck)
            self._refresh_run_button()

        def on_none(s, e, ck=cat_key):
            for row in self._tab_rows.get(ck, []):
                row.IsSelected = False
            self._rebuild_collection(ck)
            self._refresh_run_button()

        bar.Children.Add(self._link_btn('Select All',   on_all))
        bar.Children.Add(self._link_btn('Deselect All', on_none))
        return bar

    def _link_btn(self, text, handler):
        btn                 = Button()
        btn.Content         = text
        btn.Background      = Brushes.Transparent
        btn.BorderThickness = Thickness(0)
        btn.Foreground      = _NAVY
        btn.FontWeight      = FontWeights.SemiBold
        btn.Cursor          = Cursors.Hand
        btn.Padding         = Thickness(0, 2, 12, 2)
        btn.Click          += handler
        return btn

    # ---- collection helpers ------------------------------------------------

    def _rebuild_collection(self, cat_key):
        """Re-sync ObservableCollection after Python-side IsSelected changes."""
        coll = self._tab_collections.get(cat_key)
        if coll is None:
            return
        coll.Clear()
        for row in self._tab_rows.get(cat_key, []):
            coll.Add(row)

    def _refresh_run_button(self):
        total = sum(
            sum(1 for row in rows if row.IsSelected)
            for rows in self._tab_rows.values()
        )
        self.UI_btn_run.IsEnabled = (total > 0)

    # =========================================================================
    # SCREEN 2 — BACK / RUN
    # =========================================================================
    def UIe_btn_back(self, sender, e):
        self._clear_error()
        self._show_screen(self.SCREEN_SETUP)

    def UIe_btn_run(self, sender, e):
        selected = [row for rows in self._tab_rows.values()
                    for row in rows if row.IsSelected]
        if not selected:
            return
        self.result_action = 'run'
        self.result_rows   = selected
        self.Close()

    # =========================================================================
    # SCREEN 3 — POPULATE & CLOSE
    # =========================================================================
    def _populate_results(self, log_lines, counts, error_count):
        """Fill Screen 3 controls from the transaction results."""
        has_errors = error_count > 0

        if has_errors:
            self.UI_lbl_result_icon.Text       = u'⚠'
            self.UI_lbl_result_icon.Foreground = SolidColorBrush(
                Color.FromRgb(0xF5, 0x9E, 0x0B))   # amber
            self.UI_lbl_result_title.Text      = 'Completed with Errors'
        else:
            self.UI_lbl_result_icon.Text       = u'✓'
            self.UI_lbl_result_icon.Foreground = SolidColorBrush(
                Color.FromRgb(0x27, 0xAE, 0x60))   # green
            self.UI_lbl_result_title.Text      = 'Rename Complete'

        self.UI_tb_log.Text = u'\n'.join(log_lines)

        # Compact summary bar
        patterns = counts.get('line_patterns', 0) + counts.get('fill_patterns', 0)
        self.UI_lbl_summary.Text = (
            u'Shared Params: {0}  |  Project Params: {1}  |  '
            u'Patterns: {2}  |  Families: {3}  |  '
            u'View Templates: {4}  |  Errors: {5}'
        ).format(
            counts.get('shared_params',  0),
            counts.get('project_params', 0),
            patterns,
            counts.get('families',       0),
            counts.get('view_templates', 0),
            error_count,
        )

    def UIe_btn_close(self, sender, e):
        self.Close()
