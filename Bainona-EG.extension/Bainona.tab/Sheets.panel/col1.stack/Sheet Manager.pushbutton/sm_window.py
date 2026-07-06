# -*- coding: utf-8 -*-
# Sheet Manager -- WPF window class (data collection only, no Revit writes).
# Author: Omar Abdelaziz
#
# Manage EXISTING sheets in one editable grid: swap the title block per row
# (cascades across a highlighted range) and add/remove project revisions on the
# ticked rows. Creating new sheets lives in the separate Sheet Creator button.
#
# As with every Bainona WPF tool, NO Revit writes happen here. Apply only
# stashes the user's choices into self.result_* and closes the window;
# script.py does all Revit API work after ShowDialog() returns.

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System import Action
from System.Windows import MessageBox, MessageBoxButton
from System.Windows.Threading import DispatcherPriority
from System.Collections.ObjectModel import ObservableCollection

from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'SheetManagerUI.xaml')

# Placeholder labels shown in the grid. Never valid swap targets -- selecting
# either as a row's Target means "leave this sheet's title block alone".
NONE_LABEL  = u'— none —'   # sheet currently has no title block
MULTI_LABEL = u'Multiple'             # sheet carries more than one title block


# =============================================================================
# DATA CLASS  (plain object -- IronPython INotifyPropertyChanged is unreliable)
# =============================================================================

class SheetRow(object):
    """One sheet row: title-block target (editable) + additional revisions
    (editable via the toolbar). One IsSelected drives both cascade edits and
    the revision add/remove-to-ticked actions."""

    def __init__(self, sheet_id, number, name, current_tb, available_tbs,
                 rev_ids, label_by_id):
        self.Id                   = sheet_id      # ViewSheet ElementId.IntegerValue
        self.SheetNumber          = number
        self.SheetName            = name
        self.CurrentTitleBlock    = current_tb    # "Family : Type" / NONE / MULTI
        self.TargetTitleBlock     = current_tb    # editable; defaults to current
        self.AvailableTitleBlocks = available_tbs # list[str] for the row combo
        self.IsSelected           = False
        # revisions (additional-revision set the tool controls)
        self._label_by_id = label_by_id           # {rev_id_int: label}
        self._rev_ids     = set(rev_ids)          # current (editable) set
        self._orig_revs   = set(rev_ids)          # for change detection
        self.RevisionsLabel = u''
        self.recompute_label()

    # ---- title block --------------------------------------------------------
    def tb_changed(self):
        return (self.TargetTitleBlock != self.CurrentTitleBlock
                and self.TargetTitleBlock not in (NONE_LABEL, MULTI_LABEL))

    # ---- revisions ----------------------------------------------------------
    def recompute_label(self):
        if not self._rev_ids:
            self.RevisionsLabel = u'—'   # em dash = none
            return
        labels = [self._label_by_id.get(rid, str(rid)) for rid in self._rev_ids]
        self.RevisionsLabel = u' · '.join(sorted(labels))

    def add_rev(self, rev_id):
        self._rev_ids.add(rev_id)
        self.recompute_label()

    def remove_rev(self, rev_id):
        self._rev_ids.discard(rev_id)
        self.recompute_label()

    def rev_changed(self):
        return self._rev_ids != self._orig_revs

    def rev_id_list(self):
        return sorted(self._rev_ids)


# =============================================================================
# WINDOW CLASS
# =============================================================================

class OA_SheetManagerWindow(OABaseWindow):
    """
    Data-collection window. No Revit writes happen here.

    Result contract read by script.py after ShowDialog():
      result_action == 'apply'
          result_tb_changes  = { sheet_id_int: target_symbol_id_int }
          result_rev_changes = { sheet_id_int: [revision_id_int, ...] }
                               (full desired additional-revision set per changed sheet)
      result_action is None    -> user cancelled
    """

    def __init__(self, sheet_infos, tb_name_to_id, revisions=None, sheet_rev_map=None):
        """
        sheet_infos   : list of (id_int, number, name, current_tb, available_tbs)
        tb_name_to_id : { "Family : Type": symbol_id_int }
        revisions     : [ {id, label} ] ordered by sequence
        sheet_rev_map : { sheet_id_int: [rev_id_int, ...] } current additional revs
        """
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_SheetManagerWindow, self).__init__()   # injects OAStyles

        # ---- results -------------------------------------------------------
        self.result_action      = None
        self.result_tb_changes  = {}
        self.result_rev_changes = {}

        self._tb_name_to_id = tb_name_to_id

        # ---- revisions map -------------------------------------------------
        revisions     = revisions or []
        sheet_rev_map = sheet_rev_map or {}
        self._rev_label_by_id = {}              # rev_id_int -> label
        self._rev_id_by_label = {}              # label -> rev_id_int
        for r in revisions:
            self._rev_label_by_id[r['id']]    = r['label']
            self._rev_id_by_label[r['label']] = r['id']
            self.UI_combo_revision.Items.Add(r['label'])
        if revisions:
            self.UI_combo_revision.SelectedIndex = 0

        # ---- rows ----------------------------------------------------------
        self._rows = [
            SheetRow(sid, num, name, cur, avail,
                     sheet_rev_map.get(sid, []), self._rev_label_by_id)
            for (sid, num, name, cur, avail) in sheet_infos
        ]

        # selection snapshot captured on mouse-down (for the cascade edit), and
        # a guard that ignores combo SelectionChanged fired by programmatic
        # refreshes rather than by the user.
        self._snapshot = []
        self._suppress = False

        self._collection = ObservableCollection[SheetRow]()
        self._apply_filter()
        self.UI_sheets_grid.ItemsSource = self._collection
        self._suppress_then_clear()

        self._refresh_status_label()

    # =========================================================================
    # COMBO-EVENT GUARD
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

    # =========================================================================
    # GRID REFRESH / FILTER
    # =========================================================================
    def _apply_filter(self):
        try:
            needle = (self.UI_txt_search.Text or '').strip().lower()
        except Exception:
            needle = ''
        self._collection.Clear()
        for item in self._rows:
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
        """Re-read bindings (checkboxes, target combos, revision label) without
        clearing the collection, so scroll position is preserved."""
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

    # =========================================================================
    # SELECTION SNAPSHOT  (captured on mouse-down, before it collapses)
    # =========================================================================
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

    # =========================================================================
    # ROW EDIT HANDLERS  (checkbox + title-block target cascade)
    # =========================================================================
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

    # =========================================================================
    # TOOLBAR HANDLERS
    # =========================================================================
    def UIe_btn_select_all(self, sender, e):
        for item in self._rows:
            item.IsSelected = True
        self._rebuild_collection()
        self._refresh_status_label()

    def UIe_btn_select_none(self, sender, e):
        for item in self._rows:
            item.IsSelected = False
        self._rebuild_collection()
        self._refresh_status_label()

    def UIe_search_changed(self, sender, e):
        self._rebuild_collection()

    # ---- revisions (add / remove to ticked rows) ----------------------------
    def _selected_revision_id(self):
        label = self.UI_combo_revision.SelectedItem
        if label is None:
            return None
        return self._rev_id_by_label.get(str(label))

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
        rows = [r for r in self._rows if r.IsSelected]
        if not rows:
            MessageBox.Show('Tick one or more sheets first.',
                            self.Title, MessageBoxButton.OK)
            return
        for r in rows:
            if add:
                r.add_rev(rev_id)
            else:
                r.remove_rev(rev_id)
        self._refresh_in_place()

    # =========================================================================
    # STATUS
    # =========================================================================
    def _refresh_status_label(self):
        total    = len(self._rows)
        selected = sum(1 for item in self._rows if item.IsSelected)
        self.UI_status_label.Text = '{0} sheet(s) - {1} selected'.format(total, selected)

    # =========================================================================
    # APPLY / CLOSE
    # =========================================================================
    def UIe_btn_apply(self, sender, e):
        tb_changes  = {}
        rev_changes = {}
        for item in self._rows:
            if item.tb_changed():
                sym_id = self._tb_name_to_id.get(item.TargetTitleBlock)
                if sym_id is not None:
                    tb_changes[item.Id] = sym_id
            if item.rev_changed():
                rev_changes[item.Id] = item.rev_id_list()

        if not tb_changes and not rev_changes:
            MessageBox.Show(
                'No changes detected.\n\n'
                '- Pick a different Target Title Block on a row (highlight rows '
                'first to change several at once), and/or\n'
                '- Tick sheets, pick a revision, and use Add / Remove to ticked.',
                self.Title, MessageBoxButton.OK)
            return

        self.result_action      = 'apply'
        self.result_tb_changes  = tb_changes
        self.result_rev_changes = rev_changes
        self.Close()

    def UIe_header_btn_close(self, sender, e):
        self.result_action = None
        self.Close()
