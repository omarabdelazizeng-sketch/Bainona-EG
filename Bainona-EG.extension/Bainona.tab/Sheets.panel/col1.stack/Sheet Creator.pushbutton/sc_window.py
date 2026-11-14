# -*- coding: utf-8 -*-
# Sheet Creator -- WPF window class (data collection only, no Revit writes).
# Author: Omar Abdelaziz
#
# Two tabs:
#   From Views -- drag unplaced views onto sheet cards + a fast
#                 "one sheet per ticked view" path.
#   From CSV   -- round-trip upsert: update known numbers, create new sheets.
#
# As with every Bainona WPF tool, NO Revit writes happen here. Each handler
# only stashes the user's choice into self.result_* and closes the window;
# script.py does all Revit API work after ShowDialog() returns.

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Windows.Forms')
clr.AddReference('System.Data')

import wpf
from System.Windows import (
    MessageBox, MessageBoxButton,
    Visibility, Thickness, CornerRadius,
    DragDropEffects, DataObject, DragDrop,
)
from System.Windows.Controls import (
    ListBoxItem, TextBlock, TextBox, StackPanel, DockPanel, Border, CheckBox, Dock,
)
from System.Windows.Input import Cursors
from System.Windows.Media import VisualTreeHelper
from System.Windows.Forms import OpenFileDialog, SaveFileDialog, DialogResult
from System.Data import DataTable

from Autodesk.Revit.DB import ViewType
from bainona.wpf import OABaseWindow
import bec_sheet_csv

PATH_XAML = os.path.join(os.path.dirname(__file__), 'SheetCreatorUI.xaml')


class OA_SheetCreatorWindow(OABaseWindow):
    """
    Data-collection window. No Revit writes happen here.

    Result contract read by script.py after ShowDialog():
      result_action == 'create_from_views'
          result_cards         = [ {number, name, view_ids:[int]} ]
          result_views_tb_id   = title block symbol id (int)
          result_layout_mode   = 'stack' / 'template'
          result_template_id   = template sheet id (int) / None
          result_keep_legends  = bool (template mode only)
          result_keep_schedules= bool (template mode only)
      result_action == 'create_from_csv'
          result_csv_rows      = [ {header: value} ] (bec_sheet_csv.parse rows)
          result_csv_headers   = [header] in file order
          result_csv_tb_id     = title block symbol id (int)
          result_csv_placeholders = bool (new CSV rows only)
      result_action is None    -> user cancelled

    csv_export_data (optional ctor arg) powers "Export Sheets to CSV..." --
    a read-only snapshot {'param_names': [...], 'rows': [{header: value}]}
    collected by script.py up front, so no Revit calls happen in handlers.
    """

    def __init__(self, tb_name_to_id, placeable_views, template_name_to_id=None,
                 csv_export_data=None):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_SheetCreatorWindow, self).__init__()   # applies OAStyles + theme

        # ---- results -------------------------------------------------------
        self.result_action      = None
        self.result_cards        = []
        self.result_views_tb_id  = None
        self.result_csv_rows     = []
        self.result_csv_headers  = []
        self.result_csv_tb_id    = None
        self.result_csv_placeholders = False
        self.result_layout_mode   = 'stack'
        self.result_template_id   = None
        self.result_keep_legends  = True
        self.result_keep_schedules = True

        # ---- shared data ---------------------------------------------------
        self._tb_name_to_id       = tb_name_to_id
        self._template_name_to_id = template_name_to_id or {}
        self._csv_export_data     = csv_export_data or {'param_names': [], 'rows': []}

        # ---- title block combos -------------------------------------------
        labels = sorted(self._tb_name_to_id.keys())
        for lbl in labels:
            self.UI_combo_views_tb.Items.Add(lbl)
            self.UI_combo_csv_tb.Items.Add(lbl)
        if labels:
            self.UI_combo_views_tb.SelectedIndex = 0
            self.UI_combo_csv_tb.SelectedIndex   = 0

        # ---- template sheet combo (layout bar) ------------------------------
        t_labels = sorted(self._template_name_to_id.keys())
        for lbl in t_labels:
            self.UI_combo_template.Items.Add(lbl)
        if t_labels:
            self.UI_combo_template.SelectedIndex = 0
        else:
            # no sheet in the project has a viewport yet -> nothing to copy
            self.UI_rb_layout_template.IsEnabled = False
            self.UI_rb_layout_template.ToolTip = (
                'No sheet with placed views found -- create one sheet manually '
                'first to use it as a layout template.')

        # ---- From Views ----------------------------------------------------
        self._list_item_by_vid = {}   # view_id_int -> ListBoxItem
        self._view_label       = {}   # view_id_int -> "[Type] Name"
        self._used_view_ids    = set()
        self._ph_active        = set()  # id(textbox) currently showing placeholder
        self._ph_text          = {}     # id(textbox) -> placeholder string
        self._populate_views_list(placeable_views)
        self._add_tile = self._create_add_tile()
        self.UI_cards_host.Items.Add(self._add_tile)
        self._add_card('', '')          # start with one empty card

        # ---- From CSV ------------------------------------------------------
        self._csv_rows    = []       # [ {header: value} ]
        self._csv_headers = []

        self._ui_ready = True          # radio Checked fires during XAML parse
        self._sync_layout_controls()
        self._update_status()

    # =========================================================================
    # small helpers
    # =========================================================================
    def _brush(self, key):
        # theme lookup, resolved at the time of use so it follows light/dark
        return self.TryFindResource(key)

    def _find_ancestor(self, target_type, element):
        while element is not None and not isinstance(element, target_type):
            element = VisualTreeHelper.GetParent(element)
        return element

    def _is_legend(self, view):
        try:
            return view.ViewType == ViewType.Legend
        except Exception:
            return False

    def _va_center(self):
        from System.Windows import VerticalAlignment
        return VerticalAlignment.Center

    # =========================================================================
    # placeholder textboxes
    # =========================================================================
    def _make_box(self, placeholder):
        tb = TextBox()
        tb.Height          = 24
        tb.Text            = placeholder
        tb.Foreground      = self._brush('TextMuted')
        tb.Background      = self._brush('BgInput')
        tb.BorderBrush     = self._brush('BorderLight')
        self._ph_active.add(id(tb))
        self._ph_text[id(tb)] = placeholder
        tb.GotFocus  += self._tb_focus
        tb.LostFocus += self._tb_blur
        return tb

    def _tb_focus(self, sender, e):
        if id(sender) in self._ph_active:
            sender.Text       = ''
            sender.Foreground = self._brush('TextPrimary')
            self._ph_active.discard(id(sender))

    def _tb_blur(self, sender, e):
        if not (sender.Text or '').strip():
            sender.Text       = self._ph_text.get(id(sender), '')
            sender.Foreground = self._brush('TextMuted')
            self._ph_active.add(id(sender))

    def _set_box(self, tb, value):
        if value:
            tb.Text       = value
            tb.Foreground = self._brush('TextPrimary')
            self._ph_active.discard(id(tb))

    def _box_value(self, tb):
        return '' if id(tb) in self._ph_active else (tb.Text or '').strip()

    # =========================================================================
    # views list
    # =========================================================================
    def _populate_views_list(self, placeable_views):
        def label_of(v):
            try:
                return u'[{0}] {1}'.format(v.ViewType, v.Name)
            except Exception:
                return u'[View] {0}'.format(v.Id.IntegerValue)

        for v in sorted(placeable_views, key=label_of):
            if v.ViewType in (ViewType.Schedule, ViewType.PanelSchedule,
                              ViewType.ColumnSchedule):
                continue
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

    # =========================================================================
    # cards
    # =========================================================================
    def _create_add_tile(self):
        border = Border()
        border.Tag          = 'add'
        border.CornerRadius = CornerRadius(10)
        border.Background   = self._brush('BgCard')
        border.BorderBrush  = self._brush('BorderMedium')
        border.BorderThickness = Thickness(1)
        border.Margin       = Thickness(0, 0, 12, 12)
        border.MinHeight    = 150
        border.Cursor       = Cursors.Hand
        border.MouseLeftButtonUp += self.UIe_btn_add_card
        plus = TextBlock()
        plus.Text       = u'+'
        plus.FontSize   = 48
        plus.Foreground = self._brush('BorderMedium')
        from System.Windows import HorizontalAlignment, VerticalAlignment
        plus.HorizontalAlignment = HorizontalAlignment.Center
        plus.VerticalAlignment   = VerticalAlignment.Center
        border.Child = plus
        return border

    def _create_card(self, number, name, prefill_views=None):
        border = Border()
        border.Tag          = 'card'
        border.CornerRadius = CornerRadius(10)
        border.Background   = self._brush('BgAlt')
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
        inner.Background      = self._brush('BgCard')
        inner.BorderBrush     = self._brush('BorderMedium')
        inner.BorderThickness = Thickness(1)
        inner.Margin          = Thickness(8, 0, 8, 8)
        inner.MinHeight       = 120
        dz = StackPanel()
        dz.Margin     = Thickness(6)
        dz.MinHeight  = 110
        dz.Background = self._brush('BgCard')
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
            hint.Foreground = self._brush('TextMuted')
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
        chip.Background   = self._brush('BgSelected')
        chip.Foreground   = self._brush('TextPrimary')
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

    # ---- layout bar (v2.1) ---------------------------------------------------
    def _sync_layout_controls(self):
        is_template = bool(self.UI_rb_layout_template.IsChecked)
        self.UI_combo_template.IsEnabled     = is_template
        self.UI_chk_keep_legends.IsEnabled   = is_template
        self.UI_chk_keep_schedules.IsEnabled = is_template

    def UIe_layout_mode_changed(self, sender, e):
        if not getattr(self, '_ui_ready', False):
            return                      # fires during wpf.LoadComponent
        self._sync_layout_controls()

    # ---- auto-number (v2.3) ---------------------------------------------------
    def UIe_btn_autonumber(self, sender, e):
        """Fill every card's SheetNumber box: prefix + counter, in card order.
        Leading zeros on the start value set the zero-padding (001 -> 3 digits)."""
        prefix    = (self.UI_num_prefix.Text or u'').strip()
        start_txt = (self.UI_num_start.Text or u'').strip()
        step_txt  = (self.UI_num_step.Text or u'').strip() or u'1'
        try:
            start = int(start_txt)
            step  = int(step_txt)
        except Exception:
            MessageBox.Show('Start and Step must be whole numbers.',
                            self.Title, MessageBoxButton.OK)
            return
        width = len(start_txt) if start_txt.startswith(u'0') else 0
        n, count = start, 0
        for it in self.UI_cards_host.Items:
            if not (isinstance(it, Border) and it.Tag == 'card'):
                continue
            if not self._read_card(it)[2]:
                continue
            main   = it.Child
            dock   = main.Children[0]
            tb_num = dock.Children[0]
            num = u'{0}'.format(n)
            if width:
                num = num.zfill(width)
            self._set_box(tb_num, prefix + num)
            n += step
            count += 1
        if count == 0:
            MessageBox.Show('Add at least one card first.',
                            self.Title, MessageBoxButton.OK)
            return
        self._update_status()

    # ---- fast path ----------------------------------------------------------
    def UIe_btn_one_per_view(self, sender, e):
        made = 0
        for item in self.UI_views_list.Items:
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

        layout_mode = 'template' if self.UI_rb_layout_template.IsChecked else 'stack'
        template_id = None
        if layout_mode == 'template':
            t_label = self.UI_combo_template.SelectedItem
            template_id = self._template_name_to_id.get(str(t_label)) \
                if t_label is not None else None
            if template_id is None:
                MessageBox.Show(
                    'Pick a template sheet first (or switch back to Simple stack).',
                    self.Title, MessageBoxButton.OK)
                return

        self.result_action     = 'create_from_views'
        self.result_cards       = cards_out
        self.result_views_tb_id = tb_id
        self.result_layout_mode   = layout_mode
        self.result_template_id   = template_id
        self.result_keep_legends  = bool(self.UI_chk_keep_legends.IsChecked)
        self.result_keep_schedules = bool(self.UI_chk_keep_schedules.IsChecked)
        self.Close()

    # =========================================================================
    # From CSV
    # =========================================================================
    def UIe_btn_browse_csv(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title  = 'Sheet Creator -- pick a CSV'
        dlg.Filter = 'CSV files (*.csv)|*.csv|All files (*.*)|*.*'
        if dlg.ShowDialog() != DialogResult.OK:
            return
        path = dlg.FileName
        try:
            headers, rows = bec_sheet_csv.parse(path)
        except Exception as ex:
            self.UI_csv_path.Text = ''
            self._csv_rows = []
            self._csv_headers = []
            self._show_csv_preview([], [])
            self._update_status()
            MessageBox.Show('Could not read CSV:\n{0}'.format(str(ex)),
                            self.Title, MessageBoxButton.OK)
            return
        self.UI_csv_path.Text = path
        self._csv_headers = headers
        self._csv_rows    = rows
        self._show_csv_preview(headers, rows)
        self._update_status()

    def _show_csv_preview(self, headers, rows):
        """Bind the parsed CSV to the preview grid via a DataTable so the
        columns mirror the file's header row."""
        table = DataTable('csv')
        seen = set()
        cols = []
        for h in headers:
            name = h or 'Column'
            while name in seen:
                name += ' (2)'
            seen.add(name)
            cols.append((name, h))
            table.Columns.Add(name)
        for row in rows:
            dr = table.NewRow()
            for name, h in cols:
                dr[name] = row.get(h, u'')
            table.Rows.Add(dr)
        self.UI_csv_preview.ItemsSource = table.DefaultView

    def UIe_btn_create_csv(self, sender, e):
        if not self._csv_rows:
            MessageBox.Show('Pick a CSV with at least one data row first.',
                            self.Title, MessageBoxButton.OK)
            return
        if not any(bec_sheet_csv._norm_header(h) == 'sheetnumber'
                   for h in self._csv_headers):
            MessageBox.Show(
                'CSV needs a SheetNumber header. A ; separated file with an '
                'incorrect delimiter may be the cause.',
                self.Title, MessageBoxButton.OK)
            return
        as_placeholders = bool(self.UI_chk_csv_placeholders.IsChecked)
        tb_label = self.UI_combo_csv_tb.SelectedItem
        tb_id = self._tb_name_to_id.get(str(tb_label)) if tb_label is not None else None
        if tb_id is None and not as_placeholders:
            MessageBox.Show('Pick a title block first.', self.Title, MessageBoxButton.OK)
            return
        self.result_action     = 'create_from_csv'
        self.result_csv_rows    = list(self._csv_rows)
        self.result_csv_headers = list(self._csv_headers)
        self.result_csv_tb_id   = tb_id
        self.result_csv_placeholders = as_placeholders
        self.Close()

    def UIe_btn_export_csv(self, sender, e):
        """Write the project's existing sheets to a CSV for round-trip
        editing. Pure Python on the snapshot passed in by script.py -- the
        window never touches the Revit doc."""
        data = self._csv_export_data
        if not data.get('rows'):
            MessageBox.Show('This project has no sheets to export yet.',
                            self.Title, MessageBoxButton.OK)
            return
        param_names = list(data.get('param_names') or [])
        chosen = []
        if param_names:
            try:
                from pyrevit import forms
                picked = forms.SelectFromList.show(
                    param_names, multiselect=True,
                    title='Sheet parameters to export as columns',
                    button_name='Export')
            except Exception:
                picked = None
            if picked is None:
                return                      # user cancelled the picker
            chosen = list(picked)
        headers = [u'SheetNumber', u'SheetName'] + chosen

        dlg = SaveFileDialog()
        dlg.Title    = 'Sheet Creator -- export sheets to CSV'
        dlg.Filter   = 'CSV files (*.csv)|*.csv'
        dlg.FileName = 'sheets.csv'
        if dlg.ShowDialog() != DialogResult.OK:
            return
        try:
            bec_sheet_csv.write_csv(dlg.FileName, headers, data['rows'])
        except Exception as ex:
            MessageBox.Show('Export failed:\n{0}'.format(str(ex)),
                            self.Title, MessageBoxButton.OK)
            return
        MessageBox.Show(
            'Exported {0} sheet(s) with {1} parameter column(s).\n\n{2}'.format(
                len(data['rows']), len(chosen), dlg.FileName),
            self.Title, MessageBoxButton.OK)

    # =========================================================================
    # FOOTER / STATUS + CLOSE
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

    def _update_status(self):
        cards, views = self._count_cards_views()
        self.UI_status_label.Text = '{0} card(s) placing {1} view(s)'.format(cards, views)

    def UIe_header_btn_close(self, sender, e):
        self.result_action = None
        self.Close()
