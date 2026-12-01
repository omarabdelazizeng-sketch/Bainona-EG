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

# Only OABaseWindow is needed at module level (class base) — it subclasses
# System.Windows.Window and provides the shared chrome (drag/close/minimize,
# OAStyles.xaml injection) used by every other tool window. All other .NET
# imports are deferred to __init__ — see _lazy_init_dotnet_imports below —
# because the bec_rename_ui module is loaded from lib/ before PyRevit has
# fully wired up every assembly. Once __init__ runs (button click time),
# `import wpf` finishes bootstrapping WindowsBase + PresentationFramework and
# ALL the symbols below are safe to import.
from bainona.wpf import OABaseWindow

from bec_rename_engine import (
    CATEGORY_LABELS,
    CAT_SHARED_PARAMS, CAT_FAMILIES, CAT_FAMILY_TYPES,
    CAT_SHEETS, CAT_ROOM_NAMES, CAT_OBJECT_STYLES, CAT_ANNO_STYLES, CAT_WORKSETS,
    scan_model,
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
    module's globals so methods written against `Visibility`, etc.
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
        Border, Button,
        DataGrid, DataGridCheckBoxColumn,
        DataGridHeadersVisibility,
        DataGridLength, DataGridLengthUnitType, DataGridSelectionMode,
        DataGridTextColumn, Orientation, StackPanel,
        TabItem, TextBlock,
    )
    from System.Windows.Data import Binding, BindingMode, UpdateSourceTrigger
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
    g['DataGrid']                  = DataGrid
    g['DataGridCheckBoxColumn']    = DataGridCheckBoxColumn
    g['DataGridHeadersVisibility'] = DataGridHeadersVisibility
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
    g['UpdateSourceTrigger']       = UpdateSourceTrigger
    g['Cursors']                   = Cursors
    g['Color']                     = Color
    g['SolidColorBrush']           = SolidColorBrush
    g['OpenFileDialog']            = OpenFileDialog
    g['SaveFileDialog']            = SaveFileDialog

    _DOTNET_READY = True


# =============================================================================
# DATA CLASS
# =============================================================================

class _RenameRow(object):
    """One row in the Review DataGrid. IsSelected is TwoWay-bound to the checkbox."""
    def __init__(self, item_dict, cat_key=None, on_selection_changed=None):
        self._is_selected = item_dict.get("selected", True)
        self._on_selection_changed = on_selection_changed
        self.Current    = item_dict["current"]
        self.New        = item_dict["new"]
        self.Arrow      = u"→"
        self._item      = item_dict
        self.Context    = ""
        extra = item_dict.get("extra", {})
        if cat_key in (CAT_SHEETS, CAT_ROOM_NAMES):
            self.Context = extra.get("number", "")
        elif cat_key == CAT_FAMILY_TYPES:
            self.Context = extra.get("family", "")
        elif cat_key == CAT_OBJECT_STYLES:
            try:
                parent = extra["category"].Parent
                self.Context = parent.Name if parent is not None else ""
            except Exception:
                pass
        elif cat_key == CAT_ANNO_STYLES:
            try:
                self.Context = item_dict["element"].GetType().Name
            except Exception:
                pass

    @property
    def IsSelected(self):
        return self._is_selected

    @IsSelected.setter
    def IsSelected(self, value):
        self._is_selected = bool(value)
        if self._on_selection_changed is not None:
            self._on_selection_changed()


# =============================================================================
# WINDOW
# =============================================================================

class RenameToolWindow(OABaseWindow):
    """
    Setup and review window shared by all BEC renaming buttons.
    Button scripts report results after this window closes.

    doc:          Revit Document
    categories:   list of CAT_* constants this button handles
    button_title: e.g. "Parameter Renamer"
    """

    def __init__(self, doc, categories, button_title):
        # Bootstrap all .NET / WPF symbols (also imports wpf as a side effect)
        _lazy_init_dotnet_imports()
        import wpf
        wpf.LoadComponent(self, PATH_XAML)
        super(RenameToolWindow, self).__init__()   # injects OAStyles + chrome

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

        self.Title = "{0} — BEC Tools".format(button_title)
        self.UI_lbl_title.Text = button_title

        # Screen 1: wire events (each button always scans exactly one category —
        # see script.py — so there is no category checklist to build)
        self._sync_sp_section()
        self._wire_events()
        self._update_preview()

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
        # Operation mode inputs → live preview
        self.UI_txt_prefix.TextChanged        += self.UIe_config_changed
        self.UI_txt_find.TextChanged          += self.UIe_config_changed
        self.UI_txt_replace.TextChanged       += self.UIe_config_changed
        self.UI_txt_suffix.TextChanged        += self.UIe_config_changed
        self.UI_cb_case_sensitive.Checked     += self.UIe_config_changed
        self.UI_cb_case_sensitive.Unchecked   += self.UIe_config_changed

        # SP file section
        if CAT_SHARED_PARAMS in self._categories:
            self.UI_rb_sp_txt.Checked          += self.UIe_sp_mode_changed
            self.UI_rb_sp_reconstruct.Checked  += self.UIe_sp_mode_changed
            self.UI_btn_browse_sp.Click        += self.UIe_btn_browse_sp
            self.UI_btn_save_as_sp.Click       += self.UIe_btn_save_as_sp

        # Screen 1 — scan
        self.UI_btn_scan.Click += self.UIe_btn_scan

        # Screen 2 — back / run are wired in XAML via Click="UIe_btn_back" /
        # Click="UIe_btn_run". Attribute wiring is the reliable path in
        # IronPython's wpf.LoadComponent; the Python += form was leaving the
        # screen-2 buttons dead. Do NOT re-add += here — it would double-fire.

        # Screen 3 — close
        self.UI_btn_close.Click += self.UIe_btn_close

    # =========================================================================
    # SCREEN 1 — SP SECTION VISIBILITY
    # =========================================================================

    def _sync_sp_section(self):
        """Show the Shared Parameter File section only for the button that owns
        shared params (this button always scans exactly that one category)."""
        self.UI_panel_sp_file.Visibility = (
            Visibility.Visible if CAT_SHARED_PARAMS in self._categories
            else Visibility.Collapsed)

    def UIe_sp_mode_changed(self, sender, e):
        if not hasattr(self, 'UI_panel_sp_browse'):
            return
        txt_mode = bool(self.UI_rb_sp_txt.IsChecked)
        self.UI_panel_sp_browse.Visibility  = (
            Visibility.Visible if txt_mode     else Visibility.Collapsed)
        self.UI_panel_sp_saveas.Visibility  = (
            Visibility.Collapsed if txt_mode   else Visibility.Visible)

    # =========================================================================
    # SCREEN 1 — LIVE PREVIEW
    # =========================================================================

    _PREVIEW_SAMPLE = u"SampleName_01"

    def UIe_config_changed(self, sender, e):
        self._update_preview()

    def _update_preview(self):
        config = self._build_config()
        if not (config["prefix"] or config["find"] or config["suffix"]):
            self.UI_lbl_preview.Text = (
                u"Preview: enter a prefix, suffix, or Find value below.")
            return
        try:
            result = apply_transform(self._PREVIEW_SAMPLE, config)
        except Exception as ex:
            self.UI_lbl_preview.Text = u"Preview unavailable: {0}".format(ex)
            return
        self.UI_lbl_preview.Text = u"Preview: {0} → {1}".format(
            self._PREVIEW_SAMPLE, result)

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
        """Return transform config dict from current Screen 1 inputs.

        Prefix, Find/Replace, and Suffix are independent and combine: the
        result is prefix + find/replace(name) + suffix.
        """
        return {
            "prefix": self.UI_txt_prefix.Text,
            "find": self.UI_txt_find.Text,
            "replace": self.UI_txt_replace.Text,
            "suffix": self.UI_txt_suffix.Text,
            "case_sensitive": bool(self.UI_cb_case_sensitive.IsChecked),
        }

    def _build_sp_config(self):
        """Return shared-parameter config dict, or None if SP not in scope."""
        if CAT_SHARED_PARAMS not in self._categories:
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

        if CAT_WORKSETS in self._categories and not self._doc.IsWorkshared:
            return False, "Worksets need a workshared project"

        if not (config["prefix"].strip() or config["find"].strip() or config["suffix"].strip()):
            return False, "Please enter a prefix, suffix, or a Find value."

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
        self._scan_results = scan_model(self._doc, self._categories, config)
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

            rows = [_RenameRow(it, cat_key, self._update_run_button) for it in items]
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
            if self._sp_config and self._sp_config.get("mode") == "reconstruct":
                panel.Children.Add(
                    self._make_banner(
                        u"ℹ A new .txt will be generated from model GUIDs. "
                        u"A timestamped .bak backup is created if the file exists. "
                        u"Existing parameter data is preserved.",
                        "warning"
                    )
                )
            else:
                panel.Children.Add(
                    self._make_banner(
                        u"⚠ The .txt file will be modified first. "
                        u"A timestamped .bak backup will be saved alongside it.",
                        "danger"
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

        if cat_key == CAT_FAMILY_TYPES:
            panel.Children.Add(
                self._make_banner(
                    u"ℹ Type names must be unique within each family. "
                    u"A rename that collides with a sibling type is skipped and reported.",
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
        grid.RowBackground            = self.TryFindResource('BgCard')
        grid.AlternatingRowBackground = self.TryFindResource('BgAlt')
        grid.BorderBrush              = self.TryFindResource('BorderLight')
        grid.BorderThickness          = Thickness(1)
        grid.MaxHeight                = 480
        grid.Margin                   = Thickness(0, 0, 0, 6)

        # Checkbox column
        chk_col                     = DataGridCheckBoxColumn()
        chk_col.Header              = ""
        chk_col.Width               = DataGridLength(36)
        chk_binding                 = Binding("IsSelected")
        chk_binding.Mode            = BindingMode.TwoWay
        chk_binding.UpdateSourceTrigger = UpdateSourceTrigger.PropertyChanged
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

        # Context is display-only metadata from the scan.
        context_col = DataGridTextColumn()
        context_col.Header = "Context"
        context_col.Width = DataGridLength(1, DataGridLengthUnitType.Star)
        context_col.Binding = Binding("Context")
        context_col.IsReadOnly = True
        grid.Columns.Add(context_col)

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
        sep.Foreground = self.TryFindResource('TextMuted')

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
        fg     = self.TryFindResource('BrandNavyLight')
        if style == "danger":
            border = Border()
            border.Background      = self.TryFindResource('BrandDangerSoft')
            border.BorderBrush     = self.TryFindResource('BrandDanger')
            border.BorderThickness = Thickness(1)
            border.CornerRadius    = CornerRadius(4)
            border.Padding         = Thickness(10, 8, 10, 8)
            border.Margin          = Thickness(0, 0, 0, 8)
            fg = self.TryFindResource('BrandDanger')
        elif style == "warning":
            border = Border()
            border.Background      = self.TryFindResource('BrandCautionSoft')
            border.BorderBrush     = self.TryFindResource('BrandCaution')
            border.BorderThickness = Thickness(1)
            border.CornerRadius    = CornerRadius(4)
            border.Padding         = Thickness(10, 8, 10, 8)
            border.Margin          = Thickness(0, 0, 0, 8)
            fg = self.TryFindResource('BrandCaution')
        else:  # info
            border = Border()
            border.Background      = self.TryFindResource('BrandAccentSoft')
            border.BorderBrush     = self.TryFindResource('BrandAccent')
            border.BorderThickness = Thickness(1)
            border.CornerRadius    = CornerRadius(4)
            border.Padding         = Thickness(10, 8, 10, 8)
            border.Margin          = Thickness(0, 0, 0, 8)
            fg = self.TryFindResource('TextPrimary')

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
        btn.Foreground      = self.TryFindResource('BrandNavyLight')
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
            self._update_run_button()
            if not self.UI_btn_run.IsEnabled:
                return
            selected = {}
            for cat_key, rows in self._tab_rows.items():
                kept = []
                for row in rows:
                    row._item["selected"] = bool(row.IsSelected)
                    kept.append(row._item)
                if kept:
                    selected[cat_key] = kept

            self.result_action    = "run"
            self.result_selected  = selected
            self.result_sp_config = self._sp_config
            self.Close()
        except Exception:
            import traceback
            from Autodesk.Revit.UI import TaskDialog
            TaskDialog.Show("Rename Tool — Error",
                            "Could not collect selections:\n\n"
                            + traceback.format_exc())

    # =========================================================================
    # SCREEN 3 — CLOSE
    # =========================================================================

    def UIe_btn_close(self, sender, e):
        self.Close()
