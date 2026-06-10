# -*- coding: utf-8 -*-
# Sheet Manager -- WPF window class (data collection only, no Revit writes).
# Author: Omar Abdelaziz
#
# Three tabs share one window:
#   Tab 1 "Title Blocks" -- bulk swap/place (the original Title Block Manager).
#   Tab 2 "From Views"    -- drag unplaced views onto sheet cards + a fast
#                            "one sheet per ticked view" path.
#   Tab 3 "From CSV"      -- create one blank sheet per CSV row.
#
# As with every Bainona WPF tool, NO Revit writes happen here. Each tab's
# action handler only stashes the user's choice into self.result_* and closes
# the window; script.py does all Revit API work after ShowDialog() returns.

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Windows.Forms')

import wpf
from System import Action
from System.Windows import (
    MessageBox, MessageBoxButton,
    Visibility, Thickness, CornerRadius,
    DragDropEffects, DataObject, DragDrop,
)
from System.Windows.Threading import DispatcherPriority
from System.Windows.Controls import (
    ListBoxItem, TextBlock, TextBox, StackPanel, DockPanel, Border, CheckBox, Dock,
)
from System.Windows.Input import Cursors
from System.Windows.Media import VisualTreeHelper, SolidColorBrush, ColorConverter
from System.Windows.Forms import OpenFileDialog, DialogResult
from System.Collections.ObjectModel import ObservableCollection

from Autodesk.Revit.DB import ViewType
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'SheetManagerUI.xaml')

# Placeholder labels shown in the Title Blocks grid. Never valid swap targets --
# selecting either as a row's Target means "leave this sheet alone".
NONE_LABEL  = u'— none —'   # sheet currently has no title block
MULTI_LABEL = u'Multiple'             # sheet carries more than one title block

# Colour tokens (mirrors lib/OAStyles.xaml -- the light corporate theme).
_C_CARD_BG   = '#EEF1F6'   # BgAlt
_C_DROP_BG   = '#FFFFFF'   # BgCard
_C_BORDER    = '#D1D9E6'   # BorderLight
_C_BORDER_MD = '#B0BECF'   # BorderMedium
_C_CHIP_BG   = '#D3E0F5'   # BgSelected
_C_CHIP_BD   = '#2A5298'   # BrandNavyLight
_C_TEXT      = '#1A2433'   # TextPrimary
_C_MUTED     = '#9AA7B8'   # placeholder grey
_C_NAVY      = '#1A3A6B'   # BrandNavy


# =============================================================================
# DATA CLASSES  (plain objects -- IronPython INotifyPropertyChanged is unreliable)
# =============================================================================

class SheetData(object):
    """One row of the Title Blocks tab."""
    def __init__(self, sheet_id, number, name, current_tb, available_tbs):
        self.Id                   = sheet_id      # ViewSheet ElementId.IntegerValue
        self.SheetNumber          = number
        self.SheetName            = name
        self.CurrentTitleBlock    = current_tb    # "Family : Type" / NONE / MULTI
        self.TargetTitleBlock     = current_tb    # editable; defaults to current
        self.AvailableTitleBlocks = available_tbs # list[str] for the row combo
        self.IsSelected           = False


class CsvRow(object):
    """One previewed row of the From CSV tab."""
    def __init__(self, number, name):
        self.Number = number
        self.Name   = name


class RevSheetData(object):
    """One row of the Revisions tab. Tracks the set of *additional* revision
    ids assigned to a sheet (the ones SetAdditionalRevisionIds controls)."""
    def __init__(self, sheet_id, number, name, rev_ids, label_by_id):
        self.Id          = sheet_id          # ViewSheet ElementId.IntegerValue
        self.SheetNumber = number
        self.SheetName   = name
        self.IsSelected  = False
        self._label_by_id = label_by_id       # {rev_id_int: label}
        self._rev_ids = set(rev_ids)          # current (editable) set
        self._orig    = set(rev_ids)          # for change detection
        self.RevisionsLabel = u''
        self.recompute_label()

    def recompute_label(self):
        if not self._rev_ids:
            self.RevisionsLabel = u'—'   # em dash = none
            return
        labels = [self._label_by_id.get(rid, str(rid)) for rid in self._rev_ids]
        self.RevisionsLabel = u' · '.join(sorted(labels))

    def add(self, rev_id):
        self._rev_ids.add(rev_id)
        self.recompute_label()

    def remove(self, rev_id):
        self._rev_ids.discard(rev_id)
        self.recompute_label()

    def is_changed(self):
        return self._rev_ids != self._orig

    def id_list(self):
        return sorted(self._rev_ids)


# =============================================================================
# WINDOW CLASS
# =============================================================================

class OA_SheetManagerWindow(OABaseWindow):
    """
    Data-collection window. No Revit writes happen here.

    Result contract read by script.py after ShowDialog():
      result_action == 'apply_titleblocks'
          result_changes      = { sheet_id_int: target_symbol_id_int }
      result_action == 'create_from_views'
          result_cards         = [ {number, name, view_ids:[int]} ]
          result_views_tb_id   = title block symbol id (int)
      result_action == 'create_from_csv'
          result_csv_rows      = [ {number, name} ]
          result_csv_tb_id     = title block symbol id (int)
      result_action == 'assign_revisions'
          result_revisions     = { sheet_id_int: [revision_id_int, ...] }
                                 (the full desired additional-revision set per
                                  changed sheet)
      result_action is None    -> user cancelled
    """

    def __init__(self, sheet_data_list, tb_name_to_id, placeable_views,
                 revisions=None, sheet_rev_map=None):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_SheetManagerWindow, self).__init__()   # injects OAStyles

        # ---- results -------------------------------------------------------
        self.result_action     = None
        self.result_changes    = {}
        self.result_cards       = []
        self.result_views_tb_id = None
        self.result_csv_rows    = []
        self.result_csv_tb_id   = None
        self.result_revisions   = {}

        # ---- shared data ---------------------------------------------------
        self._tb_name_to_id = tb_name_to_id

        # ---- Tab 1 (Title Blocks) -----------------------------------------
        self._all_sheets = list(sheet_data_list)
        self._snapshot   = []      # selection snapshot captured on mouse-down
        self._suppress   = False   # ignore programmatic combo SelectionChanged
        self._collection = ObservableCollection[SheetData]()
        self._apply_filter()
        self.UI_sheets_grid.ItemsSource = self._collection
        self._suppress_then_clear()

        # ---- title block combos (Tabs 2 & 3) ------------------------------
        labels = sorted(self._tb_name_to_id.keys())
        for lbl in labels:
            self.UI_combo_views_tb.Items.Add(lbl)
            self.UI_combo_csv_tb.Items.Add(lbl)
        if labels:
            self.UI_combo_views_tb.SelectedIndex = 0
            self.UI_combo_csv_tb.SelectedIndex   = 0

        # ---- Tab 2 (From Views) -------------------------------------------
        self._list_item_by_vid = {}   # view_id_int -> ListBoxItem
        self._view_label       = {}   # view_id_int -> "[Type] Name"
        self._used_view_ids    = set()
        self._ph_active        = set()  # id(textbox) currently showing placeholder
        self._ph_text          = {}     # id(textbox) -> placeholder string
        self._populate_views_list(placeable_views)
        self._add_tile = self._create_add_tile()
        self.UI_cards_host.Items.Add(self._add_tile)
        self._add_card('', '')          # start with one empty card

        # ---- Tab 3 (From CSV) ---------------------------------------------
        self._csv_rows       = []
        self._csv_collection = ObservableCollection[CsvRow]()
        self.UI_csv_preview.ItemsSource = self._csv_collection

        # ---- Tab 4 (Revisions) --------------------------------------------
        revisions     = revisions or []        # [ {id, label} ] ordered
        sheet_rev_map = sheet_rev_map or {}     # {sheet_id_int: [rev_id_int]}
        self._rev_label_by_id = {}              # rev_id_int -> label
        self._rev_id_by_label = {}              # label -> rev_id_int
        for r in revisions:
            self._rev_label_by_id[r['id']]    = r['label']
            self._rev_id_by_label[r['label']] = r['id']
            self.UI_combo_revision.Items.Add(r['label'])
        if revisions:
            self.UI_combo_revision.SelectedIndex = 0

        self._rev_rows = [
            RevSheetData(sd.Id, sd.SheetNumber, sd.SheetName,
                         sheet_rev_map.get(sd.Id, []), self._rev_label_by_id)
            for sd in self._all_sheets
        ]
        self._rev_collection = ObservableCollection[RevSheetData]()
        self._apply_rev_filter()
        self.UI_rev_grid.ItemsSource = self._rev_collection

        self._refresh_status_label()

    # =========================================================================
    # small helpers
    # =========================================================================
    def _brush(self, hexstr):
        return SolidColorBrush(ColorConverter.ConvertFromString(hexstr))

    def _find_ancestor(self, target_type, element):
        while element is not None and not isinstance(element, target_type):
            element = VisualTreeHelper.GetParent(element)
        return element

    def _is_legend(self, view):
        try:
            return view.ViewType == ViewType.Legend
        except Exception:
            return False

    # =========================================================================
    # ============ TAB 1 -- TITLE BLOCKS (unchanged behaviour) ===============
    # =========================================================================
    def _suppress_then_clear(self):
        self._suppress = True
        try:
            self.Dispatcher.BeginInvoke(Action(self._clear_suppress),
                                        DispatcherPriority.Background)
        except Exception:
            self._suppress = False

    def _clear_suppress(self):
        self._suppress = False

    def _apply_filter(self):
        try:
            needle = (self.UI_txt_search.Text or '').strip().lower()
        except Exception:
            needle = ''
        self._collection.Clear()
        for item in self._all_sheets:
            if needle:
                hay_num  = (item.SheetNumber or '').lower()
                hay_name = (item.SheetName or '').lower()
                if needle not in hay_num and needle not in hay_name:
                    continue
            self._collection.Add(item)

    def _rebuild_collection(self):
        self._suppress = True
        self._apply_filter()
        self._suppress_then_clear()

    def _refresh_in_place(self):
        self._suppress = True
        try:
            self.UI_sheets_grid.CommitEdit()
        except Exception:
            pass
        try:
            self.UI_sheets_grid.Items.Refresh()
        except Exception:
            self._apply_filter()
        self._suppress_then_clear()

    def _grid_selection(self):
        out = []
        try:
            for it in self.UI_sheets_grid.SelectedItems:
                out.append(it)
        except Exception:
            pass
        return out

    def UIe_snapshot_selection(self, sender, e):
        try:
            if getattr(sender, 'IsDropDownOpen', False):
                return
        except Exception:
            pass
        self._snapshot = self._grid_selection()

    def _cascade_rows(self, clicked):
        rows = list(self._snapshot)
        seen = set(id(r) for r in rows)
        if clicked is not None and id(clicked) not in seen:
            rows.append(clicked)
        if not rows and clicked is not None:
            rows = [clicked]
        self._snapshot = []
        return rows

    def UIe_row_check_clicked(self, sender, e):
        clicked = sender.DataContext
        try:
            new_state = bool(sender.IsChecked)
        except Exception:
            new_state = True
        rows = self._cascade_rows(clicked)
        for it in rows:
            it.IsSelected = new_state
        if len(rows) > 1:
            self._refresh_in_place()
        self._refresh_status_label()

    def UIe_target_changed(self, sender, e):
        if self._suppress:
            return
        clicked = sender.DataContext
        value   = sender.SelectedItem
        if clicked is None or value is None:
            return
        value = str(value)
        rows = self._cascade_rows(clicked)
        for it in rows:
            it.TargetTitleBlock = value
        if len(rows) > 1:
            self._refresh_in_place()

    def UIe_btn_select_all(self, sender, e):
        for item in self._all_sheets:
            item.IsSelected = True
        self._rebuild_collection()
        self._refresh_status_label()

    def UIe_btn_select_none(self, sender, e):
        for item in self._all_sheets:
            item.IsSelected = False
        self._rebuild_collection()
        self._refresh_status_label()

    def UIe_search_changed(self, sender, e):
        self._rebuild_collection()

    def UIe_btn_apply(self, sender, e):
        """Pack every row whose Target differs from its Current into result_changes."""
        changes = {}
        for item in self._all_sheets:
            target = item.TargetTitleBlock
            if target == item.CurrentTitleBlock:
                continue
            if target in (NONE_LABEL, MULTI_LABEL):
                continue
            sym_id = self._tb_name_to_id.get(target)
            if sym_id is None:
                continue
            changes[item.Id] = sym_id

        if not changes:
            MessageBox.Show(
                'No changes detected. Highlight one or more sheets, then pick a '
                'different title block in the Target column to change them all.',
                self.Title, MessageBoxButton.OK)
            return

        self.result_action  = 'apply_titleblocks'
        self.result_changes = changes
        self.Close()

    # =========================================================================
    # ============ TAB 2 -- FROM VIEWS (drag-drop + fast path) ===============
    # =========================================================================

    # ---- placeholder textboxes ---------------------------------------------
    def _make_box(self, placeholder):
        tb = TextBox()
        tb.Height          = 24
        tb.Text            = placeholder
        tb.Foreground      = self._brush(_C_MUTED)
        tb.Background      = self._brush(_C_DROP_BG)
        tb.BorderBrush     = self._brush(_C_BORDER)
        self._ph_active.add(id(tb))
        self._ph_text[id(tb)] = placeholder
        tb.GotFocus  += self._tb_focus
        tb.LostFocus += self._tb_blur
        return tb

    def _tb_focus(self, sender, e):
        if id(sender) in self._ph_active:
            sender.Text       = ''
            sender.Foreground = self._brush(_C_TEXT)
            self._ph_active.discard(id(sender))

    def _tb_blur(self, sender, e):
        if not (sender.Text or '').strip():
            sender.Text       = self._ph_text.get(id(sender), '')
            sender.Foreground = self._brush(_C_MUTED)
            self._ph_active.add(id(sender))

    def _set_box(self, tb, value):
        """Force a real (non-placeholder) value into a box."""
        if value:
            tb.Text       = value
            tb.Foreground = self._brush(_C_TEXT)
            self._ph_active.discard(id(tb))

    def _box_value(self, tb):
        return '' if id(tb) in self._ph_active else (tb.Text or '').strip()

    # ---- views list ---------------------------------------------------------
    def _populate_views_list(self, placeable_views):
        def label_of(v):
            try:
                return u'[{0}] {1}'.format(v.ViewType, v.Name)
            except Exception:
                return u'[View] {0}'.format(v.Id.IntegerValue)

        for v in sorted(placeable_views, key=label_of):
            label = label_of(v)
            item  = ListBoxItem()
            item.Tag    = v
            item.Cursor = Cursors.Hand
            dock = DockPanel()
            cb   = CheckBox()
            cb.VerticalAlignment = self._va_center()
            cb.Margin = Thickness(0, 0, 8, 0)
            DockPanel.SetDock(cb, Dock.Left)
            txt = TextBlock()
            txt.Text = label
            txt.VerticalAlignment = self._va_center()
            dock.Children.Add(cb)
            dock.Children.Add(txt)
            item.Content = dock
            self.UI_views_list.Items.Add(item)
            self._list_item_by_vid[v.Id.IntegerValue] = item
            self._view_label[v.Id.IntegerValue]       = label

    def _va_center(self):
        from System.Windows import VerticalAlignment
        return VerticalAlignment.Center

    def UIe_view_filter_changed(self, sender, e):
        self._apply_view_filter()

    def _apply_view_filter(self):
        try:
            needle = (self.UI_view_filter.Text or '').strip().lower()
        except Exception:
            needle = ''
        for vid, item in self._list_item_by_vid.items():
            view = item.Tag
            if (vid in self._used_view_ids) and not self._is_legend(view):
                item.Visibility = Visibility.Collapsed
                continue
            label = self._view_label.get(vid, '').lower()
            if needle and needle not in label:
                item.Visibility = Visibility.Collapsed
            else:
                item.Visibility = Visibility.Visible

    # ---- drag from / drop onto the views list -------------------------------
    def UIe_views_list_PreviewMouseLeftButtonDown(self, sender, e):
        src = e.OriginalSource
        if self._find_ancestor(CheckBox, src) is not None:
            return                      # let the checkbox toggle, don't drag
        item = self._find_ancestor(ListBoxItem, src)
        if item is not None and item.Tag is not None and item.Visibility == Visibility.Visible:
            DragDrop.DoDragDrop(item, DataObject(item), DragDropEffects.Move)

    def UIe_views_list_Drop(self, sender, e):
        """Drop a chip back onto the list -> remove it from its card."""
        if e.Data.GetDataPresent(TextBlock):
            chip = e.Data.GetData(TextBlock)
            dz = self._find_ancestor(StackPanel, chip)
            if dz is not None:
                dz.Children.Remove(chip)
            self._restore_list_item(chip.Tag)
            self._update_status()

    # ---- cards --------------------------------------------------------------
    def _create_add_tile(self):
        border = Border()
        border.Tag          = 'add'
        border.CornerRadius = CornerRadius(10)
        border.Background   = self._brush(_C_DROP_BG)
        border.BorderBrush  = self._brush(_C_BORDER_MD)
        border.BorderThickness = Thickness(1)
        border.Margin       = Thickness(0, 0, 12, 12)
        border.MinHeight    = 150
        border.Cursor       = Cursors.Hand
        border.MouseLeftButtonUp += self.UIe_btn_add_card
        plus = TextBlock()
        plus.Text       = u'+'
        plus.FontSize   = 48
        plus.Foreground = self._brush(_C_BORDER_MD)
        from System.Windows import HorizontalAlignment, VerticalAlignment
        plus.HorizontalAlignment = HorizontalAlignment.Center
        plus.VerticalAlignment   = VerticalAlignment.Center
        border.Child = plus
        return border

    def _create_card(self, number, name, prefill_views=None):
        border = Border()
        border.Tag          = 'card'
        border.CornerRadius = CornerRadius(10)
        border.Background   = self._brush(_C_CARD_BG)
        border.Margin       = Thickness(0, 0, 12, 12)

        main = StackPanel()
        border.Child = main

        dock = DockPanel()
        dock.Margin = Thickness(8, 8, 8, 6)
        tb_num = self._make_box('SheetNumber')
        tb_num.Width  = 100
        tb_num.Margin = Thickness(0, 0, 6, 0)
        DockPanel.SetDock(tb_num, Dock.Left)
        tb_name = self._make_box('SheetName')
        self._set_box(tb_num, number)
        self._set_box(tb_name, name)
        dock.Children.Add(tb_num)
        dock.Children.Add(tb_name)
        main.Children.Add(dock)

        inner = Border()
        inner.CornerRadius    = CornerRadius(8)
        inner.Background      = self._brush(_C_DROP_BG)
        inner.BorderBrush     = self._brush(_C_BORDER_MD)
        inner.BorderThickness = Thickness(1)
        inner.Margin          = Thickness(8, 0, 8, 8)
        inner.MinHeight       = 120
        dz = StackPanel()
        dz.Margin     = Thickness(6)
        dz.MinHeight  = 110
        dz.Background = self._brush(_C_DROP_BG)
        dz.AllowDrop  = True
        dz.Drop += self.UIe_card_drop
        inner.Child = dz
        main.Children.Add(inner)

        self._set_hint(dz)
        if prefill_views:
            for v in prefill_views:
                self._add_chip(dz, v)
        return border

    def _add_card(self, number, name, prefill_views=None):
        card = self._create_card(number, name, prefill_views)
        idx = self.UI_cards_host.Items.Count - 1     # position of the "+" tile
        if idx < 0:
            idx = 0
        self.UI_cards_host.Items.Insert(idx, card)
        return card

    def UIe_btn_add_card(self, sender, e):
        self._add_card('', '')
        self._update_status()

    # ---- drop zone hint -----------------------------------------------------
    def _set_hint(self, dz):
        if dz.Children.Count == 0:
            hint = TextBlock()
            hint.Text       = u'drag views here'
            hint.Foreground = self._brush(_C_MUTED)
            hint.FontSize   = 11.5
            from System.Windows import HorizontalAlignment
            hint.HorizontalAlignment = HorizontalAlignment.Center
            hint.Margin = Thickness(0, 36, 0, 0)
            hint.Tag = None
            dz.Children.Add(hint)

    def _remove_hint(self, dz):
        to_remove = [c for c in dz.Children
                     if isinstance(c, TextBlock) and c.Tag is None]
        for c in to_remove:
            dz.Children.Remove(c)

    # ---- chips --------------------------------------------------------------
    def _add_chip(self, dz, view):
        vid = view.Id.IntegerValue
        # no duplicate of the same view in one card
        for c in dz.Children:
            if isinstance(c, TextBlock) and c.Tag is not None:
                try:
                    if c.Tag.Id.IntegerValue == vid:
                        return
                except Exception:
                    pass
        self._remove_hint(dz)
        chip = TextBlock()
        chip.Text         = self._view_label.get(vid, view.Name)
        chip.Tag          = view
        chip.Background   = self._brush(_C_CHIP_BG)
        chip.Foreground   = self._brush(_C_TEXT)
        chip.Padding      = Thickness(6, 3, 6, 3)
        chip.Margin       = Thickness(0, 0, 0, 5)
        chip.Cursor       = Cursors.Hand
        chip.ToolTip      = u'Drag to move · right-click to remove'
        chip.MouseLeftButtonDown  += self._chip_mouse_down
        chip.MouseRightButtonDown += self._chip_right_click
        dz.Children.Add(chip)
        if not self._is_legend(view):
            self._used_view_ids.add(vid)
            item = self._list_item_by_vid.get(vid)
            if item is not None:
                item.Visibility = Visibility.Collapsed

    def _chip_mouse_down(self, sender, e):
        DragDrop.DoDragDrop(sender, DataObject(sender), DragDropEffects.Move)

    def _chip_right_click(self, sender, e):
        chip = sender
        dz = self._find_ancestor(StackPanel, chip)
        if dz is not None:
            dz.Children.Remove(chip)
            self._set_hint(dz)
        self._restore_list_item(chip.Tag)
        self._update_status()

    def _restore_list_item(self, view):
        try:
            vid = view.Id.IntegerValue
        except Exception:
            return
        self._used_view_ids.discard(vid)
        self._apply_view_filter()

    def UIe_card_drop(self, sender, e):
        dz = sender
        if e.Data.GetDataPresent(ListBoxItem):
            item = e.Data.GetData(ListBoxItem)
            view = item.Tag
            if view is not None:
                self._add_chip(dz, view)
        elif e.Data.GetDataPresent(TextBlock):
            chip = e.Data.GetData(TextBlock)
            src_zone = self._find_ancestor(StackPanel, chip)
            if src_zone is not None and src_zone is not dz:
                # prevent a duplicate landing in the target zone
                vid = None
                try:
                    vid = chip.Tag.Id.IntegerValue
                except Exception:
                    pass
                dup = False
                for c in dz.Children:
                    if isinstance(c, TextBlock) and c.Tag is not None:
                        try:
                            if c.Tag.Id.IntegerValue == vid:
                                dup = True
                                break
                        except Exception:
                            pass
                if not dup:
                    src_zone.Children.Remove(chip)
                    self._set_hint(src_zone)
                    self._remove_hint(dz)
                    dz.Children.Add(chip)
        self._update_status()

    # ---- fast path ----------------------------------------------------------
    def UIe_btn_one_per_view(self, sender, e):
        made = 0
        for vid, item in list(self._list_item_by_vid.items()):
            if item.Visibility != Visibility.Visible:
                continue
            dock = item.Content
            cb   = dock.Children[0]
            try:
                ticked = bool(cb.IsChecked)
            except Exception:
                ticked = False
            if not ticked:
                continue
            view = item.Tag
            self._add_card('', view.Name, prefill_views=[view])
            cb.IsChecked = False
            made += 1
        if made == 0:
            MessageBox.Show(
                'Tick one or more views in the list first, then click '
                '"One sheet per ticked view".',
                self.Title, MessageBoxButton.OK)
            return
        self._update_status()

    # ---- read cards back ----------------------------------------------------
    def _read_card(self, border):
        """Return (number, name, [view_id_int, ...]) for a card border."""
        main  = border.Child
        dock  = main.Children[0]
        inner = main.Children[1]
        dz    = inner.Child
        number = self._box_value(dock.Children[0])
        name   = self._box_value(dock.Children[1])
        view_ids = []
        for c in dz.Children:
            if isinstance(c, TextBlock) and c.Tag is not None:
                try:
                    view_ids.append(c.Tag.Id.IntegerValue)
                except Exception:
                    pass
        return number, name, view_ids

    def UIe_btn_generate_views(self, sender, e):
        cards_out = []
        for it in self.UI_cards_host.Items:
            if not (isinstance(it, Border) and it.Tag == 'card'):
                continue
            number, name, view_ids = self._read_card(it)
            if not view_ids:
                continue
            cards_out.append({'number': number, 'name': name, 'view_ids': view_ids})

        if not cards_out:
            MessageBox.Show(
                'Drag at least one view onto a card (or tick views and use '
                '"One sheet per ticked view") before generating.',
                self.Title, MessageBoxButton.OK)
            return

        tb_label = self.UI_combo_views_tb.SelectedItem
        tb_id = self._tb_name_to_id.get(str(tb_label)) if tb_label is not None else None
        if tb_id is None:
            MessageBox.Show('Pick a title block first.', self.Title, MessageBoxButton.OK)
            return

        self.result_action     = 'create_from_views'
        self.result_cards       = cards_out
        self.result_views_tb_id = tb_id
        self.Close()

    # =========================================================================
    # ============ TAB 3 -- FROM CSV =========================================
    # =========================================================================
    def UIe_btn_browse_csv(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title  = 'Sheet Manager -- pick a CSV'
        dlg.Filter = 'CSV files (*.csv)|*.csv|All files (*.*)|*.*'
        if dlg.ShowDialog() != DialogResult.OK:
            return
        path = dlg.FileName
        self.UI_csv_path.Text = path
        try:
            rows = self._read_csv(path)
        except Exception as ex:
            MessageBox.Show('Could not read CSV:\n{0}'.format(str(ex)),
                            self.Title, MessageBoxButton.OK)
            return
        self._csv_rows = rows
        self._csv_collection.Clear()
        for num, name in rows:
            self._csv_collection.Add(CsvRow(num, name))
        self._update_status()

    def _read_csv(self, path):
        import csv
        with open(path, 'rb') as f:
            raw = list(csv.reader(f))
        if not raw:
            return []
        start = 0
        joined = ' '.join(raw[0]).lower()
        if 'sheet' in joined and ('number' in joined or 'name' in joined):
            start = 1
        out = []
        for row in raw[start:]:
            if not row:
                continue
            num  = self._dec(row[0]) if len(row) > 0 else ''
            name = self._dec(row[1]) if len(row) > 1 else ''
            num, name = num.strip(), name.strip()
            if not num and not name:
                continue
            out.append((num, name))
        return out

    def _dec(self, s):
        try:
            return s.decode('utf-8')
        except Exception:
            try:
                return s.decode('latin-1')
            except Exception:
                return s

    def UIe_btn_create_csv(self, sender, e):
        if not self._csv_rows:
            MessageBox.Show('Pick a CSV with at least one data row first.',
                            self.Title, MessageBoxButton.OK)
            return
        tb_label = self.UI_combo_csv_tb.SelectedItem
        tb_id = self._tb_name_to_id.get(str(tb_label)) if tb_label is not None else None
        if tb_id is None:
            MessageBox.Show('Pick a title block first.', self.Title, MessageBoxButton.OK)
            return
        self.result_action   = 'create_from_csv'
        self.result_csv_rows  = [{'number': n, 'name': m} for (n, m) in self._csv_rows]
        self.result_csv_tb_id = tb_id
        self.Close()

    # =========================================================================
    # ============ TAB 4 -- REVISIONS ========================================
    # =========================================================================
    def _apply_rev_filter(self):
        try:
            needle = (self.UI_rev_search.Text or '').strip().lower()
        except Exception:
            needle = ''
        self._rev_collection.Clear()
        for row in self._rev_rows:
            if needle:
                hay_num  = (row.SheetNumber or '').lower()
                hay_name = (row.SheetName or '').lower()
                if needle not in hay_num and needle not in hay_name:
                    continue
            self._rev_collection.Add(row)

    def _rebuild_rev_collection(self):
        self._apply_rev_filter()

    def UIe_rev_search_changed(self, sender, e):
        self._apply_rev_filter()

    def UIe_rev_select_all(self, sender, e):
        for row in self._rev_rows:
            row.IsSelected = True
        self._rebuild_rev_collection()

    def UIe_rev_select_none(self, sender, e):
        for row in self._rev_rows:
            row.IsSelected = False
        self._rebuild_rev_collection()

    def _selected_revision_id(self):
        label = self.UI_combo_revision.SelectedItem
        if label is None:
            return None
        return self._rev_id_by_label.get(str(label))

    def _ticked_rev_rows(self):
        return [r for r in self._rev_rows if r.IsSelected]

    def UIe_btn_rev_add(self, sender, e):
        self._rev_change(add=True)

    def UIe_btn_rev_remove(self, sender, e):
        self._rev_change(add=False)

    def _rev_change(self, add):
        if not self._rev_id_by_label:
            MessageBox.Show(
                'This project has no revisions yet. Create one in Revit '
                '(Manage > Revisions), then reopen Sheet Manager.',
                self.Title, MessageBoxButton.OK)
            return
        rev_id = self._selected_revision_id()
        if rev_id is None:
            MessageBox.Show('Pick a revision in the dropdown first.',
                            self.Title, MessageBoxButton.OK)
            return
        rows = self._ticked_rev_rows()
        if not rows:
            MessageBox.Show('Tick one or more sheets first.',
                            self.Title, MessageBoxButton.OK)
            return
        for r in rows:
            if add:
                r.add(rev_id)
            else:
                r.remove(rev_id)
        try:
            self.UI_rev_grid.Items.Refresh()
        except Exception:
            self._apply_rev_filter()

    def UIe_btn_apply_revisions(self, sender, e):
        changes = {}
        for r in self._rev_rows:
            if r.is_changed():
                changes[r.Id] = r.id_list()
        if not changes:
            MessageBox.Show(
                'No revision changes. Tick sheets, pick a revision, then use '
                '"Add to ticked" / "Remove from ticked" before applying.',
                self.Title, MessageBoxButton.OK)
            return
        self.result_action   = 'assign_revisions'
        self.result_revisions = changes
        self.Close()

    # =========================================================================
    # FOOTER / STATUS
    # =========================================================================
    def _count_cards_views(self):
        cards, views = 0, 0
        for it in self.UI_cards_host.Items:
            if isinstance(it, Border) and it.Tag == 'card':
                _, _, vids = self._read_card(it)
                if vids:
                    cards += 1
                    views += len(vids)
        return cards, views

    def _refresh_status_label(self):
        total    = len(self._all_sheets)
        selected = sum(1 for item in self._all_sheets if item.IsSelected)
        self.UI_status_label.Text = '{0} sheet(s) - {1} selected'.format(total, selected)

    def _update_status(self):
        cards, views = self._count_cards_views()
        total    = len(self._all_sheets)
        selected = sum(1 for item in self._all_sheets if item.IsSelected)
        self.UI_status_label.Text = (
            '{0} sheet(s) - {1} selected   |   {2} card(s) placing {3} view(s)'
            .format(total, selected, cards, views))

    # =========================================================================
    # CANCEL / CLOSE
    # =========================================================================
    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.Close()

    def UIe_header_btn_close(self, sender, e):
        self.result_action = None
        self.Close()
