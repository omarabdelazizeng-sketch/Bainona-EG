# -*- coding: utf-8 -*-
# Shared WPF window controller for the BEC Project Rebrand Toolkit.
# Instantiated by each button's script.py with its own categories list.
# NO Revit writes here — result_* read by script.py after ShowDialog().

import os

# Must run before `import wpf` (which happens lazily in __init__) so PyRevit
# wires up its module paths — otherwise `wpf.py` fails with `No module named
# _wpf`. See LESSONS_LEARNED.md → "PyRevit `import wpf` Initialization Order".
from pyrevit import script as _pyscript_init  # noqa: F401

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

# Only Window is needed at module level (class base). All other .NET imports
# are deferred to __init__ — see _lazy_init_dotnet_imports below — because the
# bec_rename_ui module is loaded from lib/ before PyRevit has fully wired up
# every assembly. Once __init__ runs (button click time), `import wpf` finishes
# bootstrapping WindowsBase + PresentationFramework and ALL the symbols below
# are safe to import.
from System.Windows import Window

from bec_rename_engine import (
    ALL_CATEGORIES, CATEGORY_LABELS,
    CAT_SHARED_PARAMS, CAT_FAMILIES,
    scan_model, execute_rename,
    apply_transform,
)

PATH_XAML = os.path.join(os.path.dirname(__file__), 'bec_rename_ui.xaml')

# Screen identifiers
_SCREEN_SETUP   = 'setup'
_SCREEN_REVIEW  = 'review'
_SCREEN_RESULTS = 'results'

# Flag: set True after the first __init__ promotes .NET symbols to module globals.
_DOTNET_READY = False


def _lazy_init_dotnet_imports():
    """
    Import every .NET symbol the window needs and stash each into this
    module's globals so methods written against `Visibility`, `_NAVY`, etc.
    keep working unchanged.

    Safe to call repeatedly — subsequent calls are no-ops.
    """
    global _DOTNET_READY
    if _DOTNET_READY:
        return

    import wpf  # noqa: F401 — required side effect: finishes loading WPF assemblies

    from System.Collections.ObjectModel import ObservableCollection
    from System.Windows import (
        CornerRadius, TextWrapping, Thickness, Visibility,
    )
    from System.Windows.Controls import (
        Border, Button, CheckBox,
        DataGrid, DataGridCheckBoxColumn,
        DataGridLength, DataGridLengthUnitType, DataGridSelectionMode,
        DataGridTextColumn, Orientation, StackPanel,
        TabItem, TextBlock,
    )
    from System.Windows.Data import Binding, BindingMode
    from System.Windows.Input import Cursors
    from System.Windows.Media import Color, SolidColorBrush
    from Microsoft.Win32 import OpenFileDialog, SaveFileDialog

    g = globals()
    g['ObservableCollection']      = ObservableCollection
    g['CornerRadius']              = CornerRadius
    g['TextWrapping']              = TextWrapping
    g['Thickness']                 = Thickness
    g['Visibility']                = Visibility
    g['Border']                    = Border
    g['Button']                    = Button
    g['CheckBox']                  = CheckBox
    g['DataGrid']                  = DataGrid
    g['DataGridCheckBoxColumn']    = DataGridCheckBoxColumn
    g['DataGridLength']            = DataGridLength
    g['DataGridLengthUnitType']    = DataGridLengthUnitType
    g['DataGridSelectionMode']     = DataGridSelectionMode
    g['DataGridTextColumn']        = DataGridTextColumn
    g['Orientation']               = Orientation
    g['StackPanel']                = StackPanel
    g['TabItem']                   = TabItem
    g['TextBlock']                 = TextBlock
    g['Binding']                   = Binding
    g['BindingMode']               = BindingMode
    g['Cursors']                   = Cursors
    g['Color']                     = Color
    g['SolidColorBrush']           = SolidColorBrush
    g['OpenFileDialog']            = OpenFileDialog
    g['SaveFileDialog']            = SaveFileDialog

    # Brush singletons — frozen for WPF performance
    _NAVY  = SolidColorBrush(Color.FromRgb(0x1A, 0x3A, 0x6B))
    _GOLD  = SolidColorBrush(Color.FromRgb(0xC9, 0xA2, 0x27))
    _MUTED = SolidColorBrush(Color.FromRgb(0x6B, 0x7A, 0x99))
    _GREEN = SolidColorBrush(Color.FromRgb(0x27, 0xAE, 0x60))
    _AMBER = SolidColorBrush(Color.FromRgb(0xE6, 0x7E, 0x22))
    for _b in (_NAVY, _GOLD, _MUTED, _GREEN, _AMBER):
        _b.Freeze()
    g['_NAVY']  = _NAVY
    g['_GOLD']  = _GOLD
    g['_MUTED'] = _MUTED
    g['_GREEN'] = _GREEN
    g['_AMBER'] = _AMBER

    _DOTNET_READY = True


# =============================================================================
# DATA CLASS
# =============================================================================

class _RenameRow(object):
    """One row in the Review DataGrid. IsSelected is TwoWay-bound to the checkbox."""
    def __init__(self, item_dict):
        self.IsSelected = item_dict.get("selected", True)
        self.Current    = item_dict["current"]
        self.New        = item_dict["new"]
        self.Arrow      = u"→"
        self._item      = item_dict


# =============================================================================
# WINDOW
# =============================================================================

class RenameToolWindow(Window):
    """
    Three-screen rename window shared by all BEC renaming buttons.

    doc:          Revit Document
    categories:   list of CAT_* constants this button handles
    button_title: e.g. "Parameter Renamer"
    """

    def __init__(self, doc, categories, button_title):
        # Bootstrap all .NET / WPF symbols (also imports wpf as a side effect)
        _lazy_init_dotnet_imports()
        import wpf
        wpf.LoadComponent(self, PATH_XAML)

        # Result fields read by script.py after ShowDialog() returns
        self.result_action    = None   # "run" when user confirms; None = cancelled
        self.result_selected  = None   # { cat_key: [item_dict, ...] }
        self.result_sp_config = None   # shared-parameter txt mode config

        self._doc          = doc
        self._categories   = categories
        self._button_title = button_title

        # Per-category storage built during scan
        self._scan_results    = {}    # { cat_key: [item_dict, ...] }
        self._tab_rows        = {}    # cat_key → [_RenameRow]
        self._tab_collections = {}    # cat_key → ObservableCollection[_RenameRow]

        # Category checkbox controls (built in _build_category_checkboxes)
        self._cat_checkboxes = {}     # cat_key → CheckBox

        self.Title = "{0} — BEC Tools".format(button_title)
        self.UI_lbl_title.Text = button_title

        # Screen 1: populate categories and wire events
        self._build_category_checkboxes()
        self._sync_sp_section()
        self._wire_events()

        self._show_screen(_SCREEN_SETUP)

    # =========================================================================
    # SCREEN SWITCHING
    # =========================================================================

    def _show_screen(self, screen_id):
        self.UI_screen_setup.Visibility   = (
            Visibility.Visible if screen_id == _SCREEN_SETUP   else Visibility.Collapsed)
        self.UI_screen_review.Visibility  = (
            Visibility.Visible if screen_id == _SCREEN_REVIEW  else Visibility.Collapsed)
        self.UI_screen_results.Visibility = (
            Visibility.Visible if screen_id == _SCREEN_RESULTS else Visibility.Collapsed)

    # =========================================================================
    # EVENT WIRING
    # =========================================================================

    def _wire_events(self):
        # Mode radios → toggle input panels
        self.UI_rb_find_replace.Checked += self.UIe_mode_changed
        self.UI_rb_prefix.Checked       += self.UIe_mode_changed
        self.UI_rb_suffix.Checked       += self.UIe_mode_changed

        # SP file section
        if CAT_SHARED_PARAMS in self._categories:
            self.UI_rb_sp_txt.Checked          += self.UIe_sp_mode_changed
            self.UI_rb_sp_reconstruct.Checked  += self.UIe_sp_mode_changed
            self.UI_btn_browse_sp.Click        += self.UIe_btn_browse_sp
            self.UI_btn_save_as_sp.Click       += self.UIe_btn_save_as_sp
            # Mirror shared-params checkbox → SP section visibility
            cb = self._cat_checkboxes.get(CAT_SHARED_PARAMS)
            if cb is not None:
                cb.Checked   += self.UIe_sp_cat_changed
                cb.Unchecked += self.UIe_sp_cat_changed

        # Screen 1 — scan
        self.UI_btn_scan.Click += self.UIe_btn_scan

        # Screen 2 — back / run are wired in XAML via Click="UIe_btn_back" /
        # Click="UIe_btn_run". Attribute wiring is the reliable path in
        # IronPython's wpf.LoadComponent; the Python += form was leaving the
        # screen-2 buttons dead. Do NOT re-add += here — it would double-fire.

        # Screen 3 — close
        self.UI_btn_close.Click += self.UIe_btn_close

    # =========================================================================
    # SCREEN 1 — CATEGORY CHECKBOXES
    # =========================================================================

    def _build_category_checkboxes(self):
        """Populate UI_panel_categories with one CheckBox per button category."""
        for cat_key in self._categories:
            label = CATEGORY_LABELS.get(cat_key, cat_key)
            cb = CheckBox()
            cb.Content    = label
            cb.IsChecked  = True
            cb.FontSize   = 13
            cb.Foreground = _NAVY
            cb.Margin     = Thickness(0, 0, 0, 4)
            cb.Tag        = cat_key
            self.UI_panel_categories.Children.Add(cb)
            self._cat_checkboxes[cat_key] = cb

    def _checked_categories(self):
        """Return list of CAT_* keys whose checkboxes are currently checked."""
        return [
            cat_key for cat_key, cb in self._cat_checkboxes.items()
            if cb.IsChecked
        ]

    # =========================================================================
    # SCREEN 1 — SP SECTION VISIBILITY
    # =========================================================================

    def _sync_sp_section(self):
        """Show SP file section only when this button owns shared params AND the checkbox is on."""
        if CAT_SHARED_PARAMS not in self._categories:
            self.UI_panel_sp_file.Visibility = Visibility.Collapsed
            return
        cb = self._cat_checkboxes.get(CAT_SHARED_PARAMS)
        checked = cb is not None and bool(cb.IsChecked)
        self.UI_panel_sp_file.Visibility = (
            Visibility.Visible if checked else Visibility.Collapsed)

    def UIe_sp_cat_changed(self, sender, e):
        self._sync_sp_section()

    def UIe_sp_mode_changed(self, sender, e):
        if not hasattr(self, 'UI_panel_sp_browse'):
            return
        txt_mode = bool(self.UI_rb_sp_txt.IsChecked)
        self.UI_panel_sp_browse.Visibility  = (
            Visibility.Visible if txt_mode     else Visibility.Collapsed)
        self.UI_panel_sp_saveas.Visibility  = (
            Visibility.Collapsed if txt_mode   else Visibility.Visible)

    # =========================================================================
    # SCREEN 1 — MODE TOGGLE
    # =========================================================================

    def UIe_mode_changed(self, sender, e):
        if not hasattr(self, 'UI_panel_fr'):
            return
        fr     = bool(self.UI_rb_find_replace.IsChecked)
        prefix = bool(self.UI_rb_prefix.IsChecked)
        suffix = bool(self.UI_rb_suffix.IsChecked)
        self.UI_panel_fr.Visibility     = Visibility.Visible if fr     else Visibility.Collapsed
        self.UI_panel_prefix.Visibility = Visibility.Visible if prefix else Visibility.Collapsed
        self.UI_panel_suffix.Visibility = Visibility.Visible if suffix else Visibility.Collapsed

    # =========================================================================
    # SCREEN 1 — SP FILE DIALOGS
    # =========================================================================

    def UIe_btn_browse_sp(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title  = "Select Shared Parameter .txt file"
        dlg.Filter = "Text files (*.txt)|*.txt|All files (*.*)|*.*"
        if dlg.ShowDialog():
            self.UI_lbl_sp_path.Text = dlg.FileName

    def UIe_btn_save_as_sp(self, sender, e):
        dlg = SaveFileDialog()
        dlg.Title      = "Save reconstructed Shared Parameter file"
        dlg.Filter     = "Text files (*.txt)|*.txt"
        dlg.DefaultExt = "txt"
        if dlg.ShowDialog():
            self.UI_lbl_sp_save_path.Text = dlg.FileName

    # =========================================================================
    # SCREEN 1 — BUILD CONFIG
    # =========================================================================

    def _build_config(self):
        """Return transform config dict from current Screen 1 inputs."""
        if bool(self.UI_rb_find_replace.IsChecked):
            return {
                "mode": "find_replace",
                "find": self.UI_txt_find.Text,
                "replace": self.UI_txt_replace.Text,
                "case_sensitive": bool(self.UI_cb_case_sensitive.IsChecked),
            }
        elif bool(self.UI_rb_prefix.IsChecked):
            return {"mode": "add_prefix", "prefix": self.UI_txt_prefix.Text}
        else:
            return {"mode": "add_suffix", "suffix": self.UI_txt_suffix.Text}

    def _build_sp_config(self):
        """Return shared-parameter config dict, or None if SP not in scope."""
        if CAT_SHARED_PARAMS not in self._categories:
            return None
        cb = self._cat_checkboxes.get(CAT_SHARED_PARAMS)
        if cb is None or not cb.IsChecked:
            return None
        if bool(self.UI_rb_sp_txt.IsChecked):
            return {"mode": "txt_file", "txt_path": self.UI_lbl_sp_path.Text}
        else:
            return {"mode": "reconstruct", "save_path": self.UI_lbl_sp_save_path.Text}

    # =========================================================================
    # SCREEN 1 — VALIDATION
    # =========================================================================

    def _validate(self):
        """Return (valid, error_message)."""
        config = self._build_config()
        mode   = config["mode"]

        if mode == "find_replace" and not config.get("find", "").strip():
            return False, "Please enter a search term in the Find field."
        if mode == "add_prefix" and not config.get("prefix", "").strip():
            return False, "Please enter a prefix."
        if mode == "add_suffix" and not config.get("suffix", "").strip():
            return False, "Please enter a suffix."

        if not self._checked_categories():
            return False, "Please select at least one category to scan."

        sp_config = self._build_sp_config()
        if sp_config is not None:
            if sp_config["mode"] == "txt_file":
                path = sp_config.get("txt_path", "")
                if not path or path == "No file selected":
                    return False, "Please select the Shared Parameter .txt file."
            elif sp_config["mode"] == "reconstruct":
                path = sp_config.get("save_path", "")
                if not path or path == "No save path selected":
                    return False, "Please choose a save path for the reconstructed .txt file."

        return True, ""

    # =========================================================================
    # SCREEN 1 — SCAN
    # =========================================================================

    def UIe_btn_scan(self, sender, e):
        valid, msg = self._validate()
        if not valid:
            self.UI_lbl_validation.Text       = msg
            self.UI_lbl_validation.Visibility = Visibility.Visible
            return
        self.UI_lbl_validation.Visibility = Visibility.Collapsed

        config = self._build_config()
        cats   = self._checked_categories()
        self._scan_results = scan_model(self._doc, cats, config)
        self._sp_config    = self._build_sp_config()

        self._build_review_screen()
        self._show_screen(_SCREEN_REVIEW)

    # =========================================================================
    # SCREEN 2 — BUILD
    # =========================================================================

    def _build_review_screen(self):
        """Populate the TabControl from self._scan_results."""
        self.UI_tab_control.Items.Clear()
        self._tab_rows.clear()
        self._tab_collections.clear()

        total = sum(len(v) for v in self._scan_results.values())
        self.UI_lbl_found_count.Text = str(total)

        # Preserve category order from self._categories
        for cat_key in self._categories:
            items = self._scan_results.get(cat_key)
            if not items:
                continue

            rows = [_RenameRow(it) for it in items]
            col  = ObservableCollection[_RenameRow]()
            for r in rows:
                col.Add(r)

            self._tab_rows[cat_key]        = rows
            self._tab_collections[cat_key] = col

            tab = TabItem()
            label = CATEGORY_LABELS.get(cat_key, cat_key)
            tab.Header = "{0} ({1})".format(label, len(rows))
            tab.Content = self._build_tab_content(cat_key, col)
            self.UI_tab_control.Items.Add(tab)

        self._update_run_button()

    def _build_tab_content(self, cat_key, collection):
        """Return a StackPanel with optional banners + DataGrid + toolbar."""
        panel = StackPanel()
        panel.Margin = Thickness(12, 10, 12, 10)

        # ── Banners ────────────────────────────────────────────────────────
        if cat_key == CAT_SHARED_PARAMS:
            panel.Children.Add(
                self._make_banner(
                    u"⚠ The .txt file will be modified first. "
                    u"A .bak backup will be saved alongside it.",
                    "danger"
                )
            )
            if self._sp_config and self._sp_config.get("mode") == "reconstruct":
                panel.Children.Add(
                    self._make_banner(
                        u"ℹ A new .txt will be generated from model GUIDs. "
                        u"Existing parameter data is preserved.",
                        "warning"
                    )
                )

        if cat_key == CAT_FAMILIES:
            panel.Children.Add(
                self._make_banner(
                    u"ℹ Renaming loaded families does not rename the .rfa file on disk. "
                    u"Manually rename the source file in your library after running.",
                    "info"
                )
            )

        # ── DataGrid ───────────────────────────────────────────────────────
        grid = DataGrid()
        grid.ItemsSource              = collection
        grid.AutoGenerateColumns      = False
        grid.CanUserSortColumns       = False
        grid.CanUserReorderColumns    = False
        grid.IsReadOnly               = False
        grid.HeadersVisibility        = DataGridHeadersVisibility.Column
        grid.SelectionMode            = DataGridSelectionMode.Single
        grid.RowBackground            = SolidColorBrush(Color.FromRgb(0xFF, 0xFF, 0xFF))
        grid.AlternatingRowBackground = SolidColorBrush(Color.FromRgb(0xF7, 0xF9, 0xFD))
        grid.BorderBrush              = SolidColorBrush(Color.FromRgb(0xD1, 0xD9, 0xE6))
        grid.BorderThickness          = Thickness(1)
        grid.MaxHeight                = 480
        grid.Margin                   = Thickness(0, 0, 0, 6)

        # Checkbox column
        chk_col                     = DataGridCheckBoxColumn()
        chk_col.Header              = ""
        chk_col.Width               = DataGridLength(36)
        chk_binding                 = Binding("IsSelected")
        chk_binding.Mode            = BindingMode.TwoWay
        chk_col.Binding             = chk_binding
        grid.Columns.Add(chk_col)

        # Current Name column
        cur_col        = DataGridTextColumn()
        cur_col.Header = "Current Name"
        cur_col.Width  = DataGridLength(1, DataGridLengthUnitType.Star)
        cur_binding    = Binding("Current")
        cur_col.Binding = cur_binding
        cur_col.IsReadOnly = True
        grid.Columns.Add(cur_col)

        # Arrow column
        arr_col        = DataGridTextColumn()
        arr_col.Header = ""
        arr_col.Width  = DataGridLength(30)
        arr_col.Binding = Binding("Arrow")
        arr_col.IsReadOnly = True
        grid.Columns.Add(arr_col)

        # New Name column
        new_col        = DataGridTextColumn()
        new_col.Header = "New Name"
        new_col.Width  = DataGridLength(1, DataGridLengthUnitType.Star)
        new_col.Binding = Binding("New")
        new_col.IsReadOnly = True
        grid.Columns.Add(new_col)

        panel.Children.Add(grid)

        # ── Select / Deselect toolbar ──────────────────────────────────────
        toolbar = StackPanel()
        toolbar.Orientation = Orientation.Horizontal
        toolbar.Margin = Thickness(0, 2, 0, 0)

        btn_all = self._make_link_button(u"Select All",   lambda s, e: self._select_all(cat_key, True))
        btn_none = self._make_link_button(u"Deselect All", lambda s, e: self._select_all(cat_key, False))
        sep = TextBlock()
        sep.Text     = "  |  "
        sep.Foreground = _MUTED

        toolbar.Children.Add(btn_all)
        toolbar.Children.Add(sep)
        toolbar.Children.Add(btn_none)
        panel.Children.Add(toolbar)

        return panel

    # =========================================================================
    # SCREEN 2 — HELPERS
    # =========================================================================

    def _make_banner(self, text, style):
        """Return a styled Border with a TextBlock inside."""
        border = None
        fg     = _NAVY
        if style == "danger":
            border = Border()
            border.Background      = SolidColorBrush(Color.FromRgb(0xFD, 0xEC, 0xEA))
            border.BorderBrush     = SolidColorBrush(Color.FromRgb(0xC0, 0x39, 0x2B))
            border.BorderThickness = Thickness(1)
            border.CornerRadius    = CornerRadius(4)
            border.Padding         = Thickness(10, 8, 10, 8)
            border.Margin          = Thickness(0, 0, 0, 8)
            fg = SolidColorBrush(Color.FromRgb(0xC0, 0x39, 0x2B))
        elif style == "warning":
            border = Border()
            border.Background      = SolidColorBrush(Color.FromRgb(0xFE, 0xF3, 0xE2))
            border.BorderBrush     = SolidColorBrush(Color.FromRgb(0xE6, 0x7E, 0x22))
            border.BorderThickness = Thickness(1)
            border.CornerRadius    = CornerRadius(4)
            border.Padding         = Thickness(10, 8, 10, 8)
            border.Margin          = Thickness(0, 0, 0, 8)
            fg = SolidColorBrush(Color.FromRgb(0x92, 0x55, 0x0A))
        else:  # info
            border = Border()
            border.Background      = SolidColorBrush(Color.FromRgb(0xFE, 0xF9, 0xE7))
            border.BorderBrush     = SolidColorBrush(Color.FromRgb(0xC9, 0xA2, 0x27))
            border.BorderThickness = Thickness(1)
            border.CornerRadius    = CornerRadius(4)
            border.Padding         = Thickness(10, 8, 10, 8)
            border.Margin          = Thickness(0, 0, 0, 8)
            fg = SolidColorBrush(Color.FromRgb(0x7D, 0x60, 0x08))

        tb = TextBlock()
        tb.Text        = text
        tb.Foreground  = fg
        tb.FontSize    = 12
        tb.TextWrapping = TextWrapping.Wrap
        border.Child   = tb
        return border

    def _make_link_button(self, label, handler):
        btn = Button()
        btn.Content         = label
        btn.FontSize        = 12
        btn.Foreground      = _NAVY
        btn.Background      = SolidColorBrush(Color.FromArgb(0, 0, 0, 0))
        btn.BorderThickness = Thickness(0)
        btn.Cursor          = Cursors.Hand
        btn.Click          += handler
        return btn

    def _select_all(self, cat_key, value):
        rows = self._tab_rows.get(cat_key, [])
        col  = self._tab_collections.get(cat_key)
        for row in rows:
            row.IsSelected = value
        if col is not None:
            col.Clear()
            for row in rows:
                col.Add(row)
        self._update_run_button()

    def _update_run_button(self):
        """Enable RUN button only when at least one item is selected."""
        for rows in self._tab_rows.values():
            for row in rows:
                if row.IsSelected:
                    self.UI_btn_run.IsEnabled = True
                    return
        self.UI_btn_run.IsEnabled = False

    # =========================================================================
    # SCREEN 2 — BACK / RUN
    # =========================================================================

    def UIe_btn_back(self, sender, e):
        self._show_screen(_SCREEN_SETUP)

    def UIe_btn_run(self, sender, e):
        # Stash user choices into result_* fields and close. The actual rename
        # runs in script.py AFTER ShowDialog returns — Revit transactions
        # silently fail inside a WPF event handler (CLAUDE.md → Critical WPF rule).
        try:
            from Autodesk.Revit.UI import TaskDialog
            TaskDialog.Show("BEC debug", "UIe_btn_run fired — entering handler")
        except Exception:
            pass
        print("[BEC ui] UIe_btn_run fired")
        try:
            selected = {}
            for cat_key, rows in self._tab_rows.items():
                kept = []
                for row in rows:
                    row._item["selected"] = bool(row.IsSelected)
                    kept.append(row._item)
                if kept:
                    selected[cat_key] = kept

            total_selected = sum(
                sum(1 for it in items if it.get("selected", True))
                for items in selected.values()
            )
            print("[BEC ui] result_action=run, selected categories={0}, "
                  "total selected rows={1}".format(list(selected.keys()), total_selected))

            self.result_action    = "run"
            self.result_selected  = selected
            self.result_sp_config = self._sp_config
            self.Close()
        except Exception:
            import traceback
            tb = traceback.format_exc()
            print("[BEC ui] UIe_btn_run CRASHED:\n" + tb)
            try:
                from Autodesk.Revit.UI import TaskDialog
                TaskDialog.Show("BEC error", tb)
            except Exception:
                pass

    # =========================================================================
    # SCREEN 3 — CLOSE
    # =========================================================================

    def UIe_btn_close(self, sender, e):
        self.Close()
