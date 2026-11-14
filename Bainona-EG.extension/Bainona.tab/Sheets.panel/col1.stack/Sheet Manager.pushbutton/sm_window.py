# -*- coding: utf-8 -*-
# Sheet Manager -- WPF window class (data collection only, no Revit writes).
# Author: Omar Abdelaziz
#
# Manage sheets: staged numbers / names / parameters, CSV round-trip, title
# blocks, revisions, duplication, and placeholder create / edit / delete /
# conversion. New sheets from views or CSV live in Sheet Creator.
#
# As with every Bainona WPF tool, NO Revit writes happen here. Apply only
# stashes the user's choices into self.result_* and closes the window;
# script.py does all Revit API work after ShowDialog() returns.

import os
import re
import json
import traceback
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Windows.Forms')

import wpf
from System import Action, Object, String
from System.Collections.Generic import Dictionary
from System.Windows import MessageBox, MessageBoxButton
from System.Windows.Controls import DataGridTextColumn, DataGridLength
from System.Windows.Data import Binding, BindingMode, UpdateSourceTrigger
from System.Windows.Forms import OpenFileDialog, SaveFileDialog, DialogResult
from System.Windows.Threading import DispatcherPriority
from System.Collections.ObjectModel import ObservableCollection

from bainona.wpf import OABaseWindow
from pyrevit import script as pyscript
import bec_sheet_csv

PATH_XAML       = os.path.join(os.path.dirname(__file__), 'SheetManagerUI.xaml')
PATH_DUP_XAML   = os.path.join(os.path.dirname(__file__), 'SheetDuplicateUI.xaml')
PATH_BUILD_XAML = os.path.join(os.path.dirname(__file__), 'SheetBuildUI.xaml')
PATH_CONV_XAML  = os.path.join(os.path.dirname(__file__), 'SheetConvertUI.xaml')

# {token} pattern for Build Number / Build Name (v4.2).
_TOKEN_RE = re.compile(r'\{([^{}]+)\}')

# Same cleaning as script.py before writing a sheet number.
_FORBIDDEN = u'\\:{}[]|;<>?`~'


def build_pattern_values(rows, pattern, start, step, pad):
    """Resolve a token pattern per SheetRow (STAGED values, pure Python).

    Tokens: {#} counter · {Number} staged number · {Name} staged name ·
    {<param name>} staged parameter value (unknown names resolve to '').
    Returns one string per row, counter advancing row by row.
    """
    out = []
    counter = start
    for r in rows:
        def _sub(match):
            key = match.group(1).strip()
            if key == '#':
                text = u'{0}'.format(counter)
                return text.zfill(pad) if pad > 0 else text
            low = key.lower()
            if low == 'number':
                return r.SheetNumber or u''
            if low == 'name':
                return r.SheetName or u''
            return r._param_value(key)
        out.append(_TOKEN_RE.sub(_sub, pattern))
        counter += step
    return out

# Placeholder labels shown in the grid. Never valid swap targets -- selecting
# either as a row's Target means "leave this sheet's title block alone".
NONE_LABEL  = u'— none —'   # sheet currently has no title block
MULTI_LABEL = u'Multiple'             # sheet carries more than one title block


# =============================================================================
# DATA CLASS  (plain object -- IronPython INotifyPropertyChanged is unreliable)
# =============================================================================

# Dirty-map keys for the two built-in editable columns. Parameter columns use
# the parameter name itself as the key.
DIRTY_NUMBER = 'BEC_Number'
DIRTY_NAME   = 'BEC_Name'


class SheetRow(object):
    """One sheet row: number / name / parameter values (editable, staged),
    title-block target (editable) + additional revisions (editable via the
    toolbar). One IsSelected drives both cascade edits and the revision
    add/remove-to-ticked actions.

    Params and Dirty are .NET dictionaries so WPF indexer bindings
    (Params[Drawn By], Dirty[BEC_Number]) resolve on them.
    """

    def __init__(self, sheet_id, number, name, current_tb, available_tbs,
                 rev_ids, label_by_id, param_values=None):
        self.Id                   = sheet_id      # ViewSheet ElementId.IntegerValue
        self.SheetNumber          = number        # editable (staged)
        self.SheetName            = name          # editable (staged)
        self.OrigNumber           = number
        self.OrigName             = name
        self.CurrentTitleBlock    = current_tb    # "Family : Type" / NONE / MULTI
        self.TargetTitleBlock     = current_tb    # editable; defaults to current
        self.AvailableTitleBlocks = available_tbs # list[str] for the row combo
        self.IsSelected           = False
        # parameter values (editable, staged) -- only the columns the user has
        # added are shown, but the full writable snapshot lives here.
        self._orig_params = dict(param_values or {})
        self.Params = Dictionary[String, Object]()
        for k, v in self._orig_params.items():
            self.Params[k] = v
        self.Dirty = Dictionary[String, Object]()
        # revisions (additional-revision set the tool controls)
        self._label_by_id = label_by_id           # {rev_id_int: label}
        self._rev_ids     = set(rev_ids)          # current (editable) set
        self._orig_revs   = set(rev_ids)          # for change detection
        self.RevisionsLabel = u''
        self.recompute_label()
        self.recompute_dirty()

    # ---- staged number / name / params ---------------------------------------
    def _param_value(self, name):
        try:
            return self.Params[name] or u''
        except Exception:
            return u''

    def recompute_dirty(self):
        self.Dirty[DIRTY_NUMBER] = (self.SheetNumber or u'') != (self.OrigNumber or u'')
        self.Dirty[DIRTY_NAME]   = (self.SheetName or u'')   != (self.OrigName or u'')
        for k in self._orig_params:
            self.Dirty[k] = self._param_value(k) != (self._orig_params.get(k) or u'')

    def dirty_count(self):
        n = 0
        for k in self.Dirty.Keys:
            try:
                if self.Dirty[k]:
                    n += 1
            except Exception:
                pass
        return n

    def cell_changes(self):
        """{'number': str} / {'name': str} / {'params': {name: value}} --
        only what actually changed. Empty dict = no staged cell edits."""
        out = {}
        if (self.SheetNumber or u'') != (self.OrigNumber or u''):
            out['number'] = (self.SheetNumber or u'').strip()
        if (self.SheetName or u'') != (self.OrigName or u''):
            out['name'] = (self.SheetName or u'').strip()
        params = {}
        for k in self._orig_params:
            cur = self._param_value(k)
            if cur != (self._orig_params.get(k) or u''):
                params[k] = cur
        if params:
            out['params'] = params
        return out

    def reset_edits(self):
        self.SheetNumber = self.OrigNumber
        self.SheetName   = self.OrigName
        for k, v in self._orig_params.items():
            self.Params[k] = v
        self.recompute_dirty()

    def stage_param(self, name, value):
        if name in self._orig_params:
            self.Params[name] = value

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


class PlaceholderRow(object):
    """One placeholder row (v4.3). Same Dirty keys as SheetRow so the shared
    tint styles apply. IsNew rows are created on Apply; deletions are staged
    by moving the row out of the grid into the window's _ph_deleted list."""

    def __init__(self, ph_id, number, name, is_new=False):
        self.Id          = ph_id       # None for staged-new rows
        self.SheetNumber = number
        self.SheetName   = name
        self.OrigNumber  = number
        self.OrigName    = name
        self.IsSelected  = False
        self.IsNew       = is_new
        self.StatusLabel = u''
        self.Dirty = Dictionary[String, Object]()
        self.recompute_dirty()

    def recompute_dirty(self):
        num_dirty  = self.IsNew or (self.SheetNumber or u'') != (self.OrigNumber or u'')
        name_dirty = self.IsNew or (self.SheetName or u'')   != (self.OrigName or u'')
        self.Dirty[DIRTY_NUMBER] = num_dirty
        self.Dirty[DIRTY_NAME]   = name_dirty
        if self.IsNew:
            self.StatusLabel = u'to create'
        elif num_dirty or name_dirty:
            self.StatusLabel = u'edited'
        else:
            self.StatusLabel = u''

    def dirty_count(self):
        if self.IsNew:
            return 1
        n = 0
        if (self.SheetNumber or u'') != (self.OrigNumber or u''):
            n += 1
        if (self.SheetName or u'') != (self.OrigName or u''):
            n += 1
        return n

    def cell_changes(self):
        out = {}
        if (self.SheetNumber or u'') != (self.OrigNumber or u''):
            out['number'] = (self.SheetNumber or u'').strip()
        if (self.SheetName or u'') != (self.OrigName or u''):
            out['name'] = (self.SheetName or u'').strip()
        return out

    def reset_edits(self):
        self.SheetNumber = self.OrigNumber
        self.SheetName   = self.OrigName
        self.recompute_dirty()


# =============================================================================
# CONVERT PLACEHOLDERS DIALOG  (data collection only, no Revit writes)
# =============================================================================

class OA_SheetConvertDialog(OABaseWindow):
    """Options for Convert Ticked... -- title block + optional template.
    Read result_ok / result_tb_label / result_template_label / result_opts
    after ShowDialog()."""

    def __init__(self, tb_labels, template_labels):
        wpf.LoadComponent(self, PATH_CONV_XAML)
        super(OA_SheetConvertDialog, self).__init__()   # injects OAStyles
        self.result_ok             = False
        self.result_tb_label       = None
        self.result_template_label = None
        self.result_opts           = {}
        self.UI_combo_tb.Items.Add(NONE_LABEL)
        for lbl in tb_labels:
            self.UI_combo_tb.Items.Add(lbl)
        self.UI_combo_tb.SelectedIndex = 1 if tb_labels else 0
        self.UI_combo_template.Items.Add(NONE_LABEL)
        for lbl in template_labels:
            self.UI_combo_template.Items.Add(lbl)
        self.UI_combo_template.SelectedIndex = 0

    def UIe_btn_cancel(self, sender, e):
        self.result_ok = False
        self.Close()

    def UIe_btn_ok(self, sender, e):
        tb_label = self.UI_combo_tb.SelectedItem
        t_label  = self.UI_combo_template.SelectedItem
        self.result_ok             = True
        self.result_tb_label       = None if tb_label is None else str(tb_label)
        self.result_template_label = None if t_label is None else str(t_label)
        self.result_opts = {
            'duplicate_views': bool(self.UI_chk_views.IsChecked),
            'keep_legends':    bool(self.UI_chk_legends.IsChecked),
            'keep_schedules':  bool(self.UI_chk_schedules.IsChecked),
        }
        self.Close()


# =============================================================================
# DUPLICATE OPTIONS DIALOG  (data collection only, no Revit writes)
# =============================================================================

class OA_SheetDuplicateDialog(OABaseWindow):
    """Options for Duplicate... -- copies count + what to carry over.

    Read result_ok / result_opts after ShowDialog(); opts keys mirror
    bec_sheet_engine.duplicate_sheet plus 'copies'."""

    def __init__(self):
        wpf.LoadComponent(self, PATH_DUP_XAML)
        super(OA_SheetDuplicateDialog, self).__init__()   # injects OAStyles
        self.result_ok   = False
        self.result_opts = {}

    def UIe_btn_cancel(self, sender, e):
        self.result_ok = False
        self.Close()

    def UIe_btn_ok(self, sender, e):
        try:
            copies = int((self.UI_copies.Text or '').strip())
        except Exception:
            copies = 0
        if copies < 1 or copies > 50:
            MessageBox.Show('Copies must be a whole number between 1 and 50.',
                            self.Title, MessageBoxButton.OK)
            return
        self.result_ok   = True
        self.result_opts = {
            'copies':          copies,
            'duplicate_views': bool(self.UI_chk_views.IsChecked),
            'keep_legends':    bool(self.UI_chk_legends.IsChecked),
            'keep_schedules':  bool(self.UI_chk_schedules.IsChecked),
            'copy_revisions':  bool(self.UI_chk_revisions.IsChecked),
            'copy_tb_params':  bool(self.UI_chk_tbparams.IsChecked),
        }
        self.Close()


# =============================================================================
# BUILD NUMBER / BUILD NAME DIALOG  (v4.2 -- pure Python, stages only)
# =============================================================================

class OA_SheetBuildDialog(OABaseWindow):
    """Token-pattern builder for the ticked rows. Computes result_values
    (parallel to `rows`) from the pattern + counter; the MAIN window stages
    them -- this dialog never touches the rows or the doc."""

    def __init__(self, rows, mode):
        wpf.LoadComponent(self, PATH_BUILD_XAML)
        super(OA_SheetBuildDialog, self).__init__()   # injects OAStyles
        self._rows = rows                    # ticked SheetRows, grid order
        self._mode = mode                    # 'number' / 'name'
        self.result_ok     = False
        self.result_values = []
        title = 'Build Number' if mode == 'number' else 'Build Name'
        self.UI_header_title.Text = title
        self.Title = title
        self.UI_pattern.Text = u'{Number}' if mode == 'number' else u'{Name}'
        self._ui_ready = True
        self._refresh_preview()

    def _read_inputs(self):
        pattern = self.UI_pattern.Text or u''
        try:
            start = int((self.UI_start.Text or '').strip())
        except Exception:
            start = None
        try:
            step = int((self.UI_step.Text or '').strip())
        except Exception:
            step = None
        try:
            pad = int((self.UI_pad.Text or '').strip())
        except Exception:
            pad = None
        return pattern, start, step, pad

    def _refresh_preview(self):
        pattern, start, step, pad = self._read_inputs()
        if start is None or step is None or pad is None:
            self.UI_preview.Text = 'Counter start / step / pad must be whole numbers.'
            return
        if not pattern.strip():
            self.UI_preview.Text = 'Enter a pattern.'
            return
        values = build_pattern_values(self._rows, pattern, start, step, pad)
        lines = []
        for r, v in list(zip(self._rows, values))[:8]:
            src = r.SheetNumber if self._mode == 'number' else r.SheetName
            lines.append(u'{0}  ->  {1}'.format(src, v))
        if len(values) > 8:
            lines.append(u'... and {0} more'.format(len(values) - 8))
        self.UI_preview.Text = u'\n'.join(lines)

    def UIe_inputs_changed(self, sender, e):
        if not getattr(self, '_ui_ready', False):
            return
        self._refresh_preview()

    def UIe_btn_cancel(self, sender, e):
        self.result_ok = False
        self.Close()

    def UIe_btn_ok(self, sender, e):
        pattern, start, step, pad = self._read_inputs()
        if start is None or step is None or pad is None or not pattern.strip():
            MessageBox.Show('Fix the pattern / counter inputs first.',
                            self.Title, MessageBoxButton.OK)
            return
        values = build_pattern_values(self._rows, pattern, start, step, pad)
        if self._mode == 'number':
            dupes = set()
            seen = set()
            for v in values:
                if v in seen:
                    dupes.add(v)
                seen.add(v)
            if dupes:
                MessageBox.Show(
                    'Pattern produces duplicate numbers: {0}\n\n'
                    'Add a {{#}} counter token to make them unique.'.format(
                        u', '.join(sorted(dupes)[:5])),
                    self.Title, MessageBoxButton.OK)
                return
        self.result_ok     = True
        self.result_values = values
        self.Close()


# =============================================================================
# WINDOW CLASS
# =============================================================================

class OA_SheetManagerWindow(OABaseWindow):
    """
    Data-collection window. No Revit writes happen here.

    Result contract read by script.py after ShowDialog():
      result_action == 'apply'
          result_tb_changes   = { sheet_id_int: target_symbol_id_int }
          result_rev_changes  = { sheet_id_int: [revision_id_int, ...] }
                               (full desired additional-revision set per changed sheet)
          result_cell_changes = { sheet_id_int: {'number': str, 'name': str,
                                                 'params': {name: value}} }
                               (only the keys that actually changed; v4.0)
      result_action == 'duplicate'   (v4.1)
          result_dup_ids  = [sheet_id_int] (the ticked rows)
          result_dup_opts = {copies, duplicate_views, keep_legends,
                             keep_schedules, copy_revisions, copy_tb_params}
      result_action == 'apply' also carries the placeholder staging (v4.3):
          result_ph_new    = [ {'number', 'name'} ] placeholders to create
          result_ph_delete = [ ph_id_int ] placeholders to delete
          (existing-placeholder number/name edits ride in result_cell_changes)
      result_action == 'convert_placeholders'   (v4.3)
          result_conv_ids  = [ph_id_int]
          result_conv_opts = {titleblock_id (int/None), template_id (int/None),
                              duplicate_views, keep_legends, keep_schedules}
      result_action is None    -> user cancelled
    """

    def __init__(self, sheet_infos, tb_name_to_id, revisions=None, sheet_rev_map=None,
                 param_data=None, ph_infos=None, template_name_to_id=None):
        """
        sheet_infos   : list of (id_int, number, name, current_tb, available_tbs)
        tb_name_to_id : { "Family : Type": symbol_id_int }
        revisions     : [ {id, label} ] ordered by sequence
        sheet_rev_map : { sheet_id_int: [rev_id_int, ...] } current additional revs
        param_data    : {'names': [param name], 'values': {sheet_id: {name: value}}}
                        writable-parameter snapshot for the Columns... feature
        ph_infos      : [(ph_id_int, number, name)] existing placeholder sheets
        template_name_to_id : {label: sheet_id_int} sheets usable as templates
        """
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_SheetManagerWindow, self).__init__()   # injects OAStyles

        # ---- results -------------------------------------------------------
        self.result_action       = None
        self.result_tb_changes   = {}
        self.result_rev_changes  = {}
        self.result_cell_changes = {}
        self.result_dup_ids      = []
        self.result_dup_opts     = {}
        self.result_ph_new       = []
        self.result_ph_delete    = []
        self.result_conv_ids     = []
        self.result_conv_opts    = {}

        self._tb_name_to_id       = tb_name_to_id
        self._template_name_to_id = template_name_to_id or {}
        param_data = param_data or {'names': [], 'values': {}}
        self._param_names  = list(param_data.get('names') or [])
        self._param_values = param_data.get('values') or {}
        self._param_columns = {}     # name -> DataGridTextColumn currently shown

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
                     sheet_rev_map.get(sid, []), self._rev_label_by_id,
                     self._param_values.get(sid, {}))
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

        # ---- restore saved parameter columns (v4.4) -------------------------
        # Unknown names (project differs from where the profile was saved)
        # are skipped silently -- _add_param_column also no-ops on repeats.
        for name in self._load_saved_columns():
            if name in self._param_names:
                self._add_param_column(name)

        # ---- placeholders tab (v4.3) ----------------------------------------
        self._ph_rows = [PlaceholderRow(pid, num, name)
                         for (pid, num, name) in (ph_infos or [])]
        self._ph_deleted = []                 # ids staged for deletion
        self._ph_collection = ObservableCollection[PlaceholderRow]()
        for r in self._ph_rows:
            self._ph_collection.Add(r)
        self.UI_ph_grid.ItemsSource = self._ph_collection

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

    # ---- staged cell edits (v4.0) --------------------------------------------
    def UIe_cell_edit_ending(self, sender, e):
        """Recompute dirty tints after any text-cell commit. Deferred: Refresh
        is not allowed while the grid is still inside its edit transaction."""
        try:
            self.Dispatcher.BeginInvoke(Action(self._after_cell_edit),
                                        DispatcherPriority.Background)
        except Exception:
            pass

    def _after_cell_edit(self):
        for r in self._rows:
            r.recompute_dirty()
        for r in self._ph_rows:
            r.recompute_dirty()
        self._refresh_in_place()
        try:
            self.UI_ph_grid.CommitEdit()
        except Exception:
            pass
        try:
            self.UI_ph_grid.Items.Refresh()
        except Exception:
            pass
        self._refresh_status_label()

    def _staged_cell_count(self):
        n = sum(r.dirty_count() for r in self._rows)
        n += sum(r.dirty_count() for r in self._ph_rows)
        n += len(self._ph_deleted)
        return n

    # ---- parameter columns (Columns...) --------------------------------------
    def _add_param_column(self, name):
        if name in self._param_columns:
            return
        col = DataGridTextColumn()
        col.Header = name
        col.Width  = DataGridLength(150)
        b = Binding('Params[{0}]'.format(name))
        b.Mode = BindingMode.TwoWay
        b.UpdateSourceTrigger = UpdateSourceTrigger.PropertyChanged
        col.Binding = b
        # insert before "Current Title Block" so number/name/params read together
        idx = len(self._fixed_left_columns()) + len(self._param_columns)
        self.UI_sheets_grid.Columns.Insert(idx, col)
        self._param_columns[name] = col

    def _fixed_left_columns(self):
        # Select / Sheet Number / Sheet Name
        return [self.UI_sheets_grid.Columns[0],
                self.UI_sheets_grid.Columns[1],
                self.UI_sheets_grid.Columns[2]]

    def _remove_param_column(self, name):
        col = self._param_columns.pop(name, None)
        if col is not None:
            try:
                self.UI_sheets_grid.Columns.Remove(col)
            except Exception:
                pass

    # ---- persisted column selection (v4.4) ------------------------------------
    def _load_saved_columns(self):
        """Read the last-used parameter-column names from
        %APPDATA%\\Bainona\\sheet_manager_columns.json. Returns [] on any
        problem (no APPDATA, missing file, corrupt JSON, wrong shape) -- this
        is a convenience restore, never a hard requirement."""
        try:
            appdata = os.environ.get('APPDATA')
            if not appdata:
                return []
            path = os.path.join(appdata, 'Bainona', 'sheet_manager_columns.json')
            with open(path, 'r') as f:
                data = json.load(f)
            cols = data.get('columns')
            if not isinstance(cols, list):
                return []
            return [c for c in cols if isinstance(c, basestring)]
        except Exception:
            return []

    def _save_columns(self):
        """Persist the currently-shown parameter columns so the next Sheet
        Manager session reopens with the same set. Plain JSON -- a column
        profile can be shared between machines."""
        try:
            appdata = os.environ.get('APPDATA')
            if not appdata:
                return
            folder = os.path.join(appdata, 'Bainona')
            if not os.path.isdir(folder):
                os.makedirs(folder)
            path = os.path.join(folder, 'sheet_manager_columns.json')
            data = {'version': 1, 'columns': list(self._param_columns.keys())}
            with open(path, 'w') as f:
                json.dump(data, f, indent=2)
        except Exception:
            pass

    def UIe_btn_columns(self, sender, e):
        if not self._param_names:
            MessageBox.Show(
                'No writable sheet parameters found in this project.',
                self.Title, MessageBoxButton.OK)
            return
        try:
            from pyrevit import forms
            picked = forms.SelectFromList.show(
                self._param_names, multiselect=True,
                title='Parameter columns to show (ticked set replaces the current one)',
                button_name='Apply columns')
        except Exception:
            pyscript.get_output().print_md('```\n{0}\n```'.format(traceback.format_exc()))
            picked = None
        if picked is None:
            return
        picked = set(picked)
        for name in list(self._param_columns.keys()):
            if name not in picked:
                self._remove_param_column(name)
        for name in self._param_names:
            if name in picked:
                self._add_param_column(name)
        self._refresh_in_place()
        self._save_columns()

    # ---- CSV round-trip (v4.0) ------------------------------------------------
    def UIe_btn_import_csv(self, sender, e):
        """Stage values from a CSV into the grid (nothing touches the model
        until Apply). Rows match by SheetNumber against the ORIGINAL numbers."""
        dlg = OpenFileDialog()
        dlg.Title  = 'Sheet Manager -- import CSV (stages edits)'
        dlg.Filter = 'CSV files (*.csv)|*.csv|All files (*.*)|*.*'
        if dlg.ShowDialog() != DialogResult.OK:
            return
        try:
            headers, rows = bec_sheet_csv.parse(dlg.FileName)
        except Exception as ex:
            MessageBox.Show('Could not read CSV:\n{0}'.format(str(ex)),
                            self.Title, MessageBoxButton.OK)
            return

        by_number = {}
        for r in self._rows:
            by_number[(r.OrigNumber or u'').strip()] = r

        param_headers = [h for h in headers
                         if h and not bec_sheet_csv.is_reserved(h)
                         and h in self._param_names]
        skipped_cols = [h for h in headers
                        if h and not bec_sheet_csv.is_reserved(h)
                        and h not in self._param_names]

        staged, unknown = 0, 0
        seen = set()
        duplicates = set()
        for row in rows:
            number = self._row_reserved(row, 'sheetnumber')
            if number in seen:
                duplicates.add(number)
                continue
            seen.add(number)
            target = by_number.get(number)
            if target is None:
                unknown += 1
                continue
            name = self._row_reserved(row, 'sheetname')
            if name:
                target.SheetName = name
            for h in param_headers:
                value = (row.get(h) or u'').strip()
                if value:
                    target.stage_param(h, value)
            target.recompute_dirty()
            staged += 1

        for h in param_headers:
            self._add_param_column(h)
        self._save_columns()
        self._refresh_in_place()
        self._refresh_status_label()

        msg = 'Staged edits for {0} sheet(s).'.format(staged)
        if unknown:
            msg += ('\n{0} row(s) had unknown sheet numbers -- Sheet Manager '
                    'never creates sheets; use Sheet Creator for those.'.format(unknown))
        if duplicates:
            msg += '\nDuplicate sheet numbers ignored (first row kept): {0}'.format(
                u', '.join(sorted(duplicates)))
        if skipped_cols:
            msg += '\nIgnored column(s): {0}'.format(u', '.join(skipped_cols))
        msg += '\n\nReview the tinted cells, then click Apply Changes.'
        MessageBox.Show(msg, self.Title, MessageBoxButton.OK)

    def _row_reserved(self, row, key):
        for h in row.keys():
            if bec_sheet_csv._norm_header(h) == key:
                return (row.get(h) or u'').strip()
        return u''

    def UIe_btn_export_csv(self, sender, e):
        """Write the grid AS DISPLAYED (staged values included) to a CSV."""
        headers = [u'SheetNumber', u'SheetName'] + sorted(self._param_columns.keys())
        out = []
        for r in self._rows:
            row = {u'SheetNumber': r.SheetNumber, u'SheetName': r.SheetName}
            for name in self._param_columns:
                row[name] = r._param_value(name)
            out.append(row)
        dlg = SaveFileDialog()
        dlg.Title    = 'Sheet Manager -- export sheets to CSV'
        dlg.Filter   = 'CSV files (*.csv)|*.csv'
        dlg.FileName = 'sheets.csv'
        if dlg.ShowDialog() != DialogResult.OK:
            return
        try:
            bec_sheet_csv.write_csv(dlg.FileName, headers, out)
        except Exception as ex:
            MessageBox.Show('Export failed:\n{0}'.format(str(ex)),
                            self.Title, MessageBoxButton.OK)
            return
        MessageBox.Show('Exported {0} sheet(s).\n\n{1}'.format(len(out), dlg.FileName),
                        self.Title, MessageBoxButton.OK)

    # ---- Build Number / Build Name (v4.2) --------------------------------------
    def _build_into(self, mode):
        rows = [r for r in self._rows if r.IsSelected]
        if not rows:
            MessageBox.Show('Tick one or more sheets first.',
                            self.Title, MessageBoxButton.OK)
            return
        dlg = OA_SheetBuildDialog(rows, mode)
        try:
            dlg.Owner = self
        except Exception:
            pass
        dlg.ShowDialog()
        if not dlg.result_ok:
            return
        for r, value in zip(rows, dlg.result_values):
            if mode == 'number':
                r.SheetNumber = value
            else:
                r.SheetName = value
            r.recompute_dirty()
        self._refresh_in_place()
        self._refresh_status_label()

    def UIe_btn_build_number(self, sender, e):
        self._build_into('number')

    def UIe_btn_build_name(self, sender, e):
        self._build_into('name')

    # ---- duplicate (v4.1) ------------------------------------------------------
    def _has_pending_changes(self):
        if self._staged_cell_count():
            return True
        for r in self._rows:
            if r.tb_changed() or r.rev_changed():
                return True
        return False           # _staged_cell_count already covers placeholders

    def UIe_btn_duplicate(self, sender, e):
        rows = [r for r in self._rows if r.IsSelected]
        if not rows:
            MessageBox.Show('Tick one or more sheets first.',
                            self.Title, MessageBoxButton.OK)
            return
        if self._has_pending_changes():
            MessageBox.Show(
                'You have staged edits (tinted cells, title block targets or '
                'revision changes).\n\nApply them first, then duplicate -- '
                'duplication runs on its own and would discard the staging.',
                self.Title, MessageBoxButton.OK)
            return
        dlg = OA_SheetDuplicateDialog()
        try:
            dlg.Owner = self
        except Exception:
            pass
        dlg.ShowDialog()
        if not dlg.result_ok:
            return
        self.result_action   = 'duplicate'
        self.result_dup_ids  = [r.Id for r in rows]
        self.result_dup_opts = dlg.result_opts
        self.Close()

    def UIe_btn_clear_edits(self, sender, e):
        n = self._staged_cell_count()
        if not n:
            return
        for r in self._rows:
            r.reset_edits()
        # placeholders: restore staged deletions, drop staged creations
        for r in self._ph_deleted:
            self._ph_rows.append(r)
            self._ph_collection.Add(r)
        self._ph_deleted = []
        for r in [x for x in self._ph_rows if x.IsNew]:
            self._ph_rows.remove(r)
            self._ph_collection.Remove(r)
        for r in self._ph_rows:
            r.reset_edits()
        self._refresh_in_place()
        try:
            self.UI_ph_grid.Items.Refresh()
        except Exception:
            pass
        self._refresh_status_label()

    # ---- placeholders tab (v4.3) -----------------------------------------------
    def _refresh_ph_grid(self):
        try:
            self.UI_ph_grid.CommitEdit()
        except Exception:
            pass
        try:
            self.UI_ph_grid.Items.Refresh()
        except Exception:
            pass
        self._refresh_status_label()

    def UIe_btn_ph_all(self, sender, e):
        for r in self._ph_rows:
            r.IsSelected = True
        self._refresh_ph_grid()

    def UIe_btn_ph_none(self, sender, e):
        for r in self._ph_rows:
            r.IsSelected = False
        self._refresh_ph_grid()

    def UIe_btn_ph_new(self, sender, e):
        row = PlaceholderRow(None, u'', u'', is_new=True)
        self._ph_rows.append(row)
        self._ph_collection.Add(row)
        self._refresh_ph_grid()

    def UIe_btn_ph_delete(self, sender, e):
        rows = [r for r in self._ph_rows if r.IsSelected]
        if not rows:
            MessageBox.Show('Tick one or more placeholder rows first.',
                            self.Title, MessageBoxButton.OK)
            return
        for r in rows:
            self._ph_rows.remove(r)
            self._ph_collection.Remove(r)
            if not r.IsNew:
                self._ph_deleted.append(r)   # staged; deleted on Apply
        self._refresh_ph_grid()

    def UIe_btn_ph_convert(self, sender, e):
        rows = [r for r in self._ph_rows if r.IsSelected and not r.IsNew]
        if not rows:
            MessageBox.Show(
                'Tick one or more EXISTING placeholder rows first '
                '(rows staged "to create" must be applied before converting).',
                self.Title, MessageBoxButton.OK)
            return
        if self._has_pending_changes():
            MessageBox.Show(
                'You have staged edits pending.\n\nApply them first, then '
                'convert -- conversion runs on its own and would discard the '
                'staging.',
                self.Title, MessageBoxButton.OK)
            return
        tb_labels = sorted(self._tb_name_to_id.keys())
        t_labels  = sorted(self._template_name_to_id.keys())
        dlg = OA_SheetConvertDialog(tb_labels, t_labels)
        try:
            dlg.Owner = self
        except Exception:
            pass
        dlg.ShowDialog()
        if not dlg.result_ok:
            return
        tb_id = self._tb_name_to_id.get(dlg.result_tb_label)
        template_id = self._template_name_to_id.get(dlg.result_template_label)
        opts = dict(dlg.result_opts)
        opts['titleblock_id'] = tb_id
        opts['template_id']   = template_id
        self.result_action    = 'convert_placeholders'
        self.result_conv_ids  = [r.Id for r in rows]
        self.result_conv_opts = opts
        self.Close()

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
        staged   = self._staged_cell_count()
        text = '{0} sheet(s) - {1} selected'.format(total, selected)
        if staged:
            text += ' - {0} staged cell edit(s)'.format(staged)
        self.UI_status_label.Text = text

    # =========================================================================
    # APPLY / CLOSE
    # =========================================================================
    def UIe_btn_apply(self, sender, e):
        try:
            self.UI_sheets_grid.CommitEdit()
        except Exception:
            pass
        try:
            self.UI_ph_grid.CommitEdit()
        except Exception:
            pass
        for r in self._rows:
            r.recompute_dirty()
        for r in self._ph_rows:
            r.recompute_dirty()

        tb_changes   = {}
        rev_changes  = {}
        cell_changes = {}
        for item in self._rows:
            if item.tb_changed():
                sym_id = self._tb_name_to_id.get(item.TargetTitleBlock)
                if sym_id is not None:
                    tb_changes[item.Id] = sym_id
            if item.rev_changed():
                rev_changes[item.Id] = item.rev_id_list()
            cells = item.cell_changes()
            if cells:
                cell_changes[item.Id] = cells

        # placeholders (v4.3): edits fold into cell_changes; creates/deletes
        # travel on their own result keys.
        ph_new    = []
        ph_delete = [r.Id for r in self._ph_deleted]
        for item in self._ph_rows:
            if item.IsNew:
                ph_new.append({'number': (item.SheetNumber or u'').strip(),
                               'name':   (item.SheetName or u'').strip()})
            else:
                cells = item.cell_changes()
                if cells:
                    cell_changes[item.Id] = cells

        if (not tb_changes and not rev_changes and not cell_changes
                and not ph_new and not ph_delete):
            MessageBox.Show(
                'No changes detected.\n\n'
                '- Edit Sheet Number / Name / a parameter column directly in '
                'the grid (or Import CSV), and/or\n'
                '- Pick a different Target Title Block on a row (highlight rows '
                'first to change several at once), and/or\n'
                '- Tick sheets, pick a revision, and use Add / Remove to ticked, '
                'and/or\n'
                '- Stage placeholder rows on the Placeholders tab.',
                self.Title, MessageBoxButton.OK)
            return

        # Fast-fail duplicate numbers before the window closes. Sheets and
        # placeholders share one number namespace; staged-deleted placeholders
        # free theirs; a truly blank new row keeps Revit's default number.
        final = {}
        blank = []
        all_rows = list(self._rows) + list(self._ph_rows)
        for r in all_rows:
            raw = (r.SheetNumber or u'').strip()
            num = u''.join(c for c in raw if c not in _FORBIDDEN)
            label = u'{0} - {1} (id {2})'.format(
                r.OrigNumber or '<new>', r.SheetName or '', r.Id)
            if not num:
                if raw or not getattr(r, 'IsNew', False):
                    blank.append(label)
                continue
            final.setdefault(num, []).append(label)
        dupes = [u'{0}: {1}'.format(num, u'; '.join(labels))
                 for num, labels in sorted(final.items()) if len(labels) > 1]
        if dupes or blank:
            msg = ''
            if dupes:
                msg += 'Duplicate sheet numbers after cleaning:\n{0}\n'.format(
                    u'\n'.join(dupes))
            if blank:
                msg += 'Blank sheet numbers after cleaning:\n{0}\n'.format(
                    u'\n'.join(sorted(blank)))
            MessageBox.Show(msg + '\nFix them before applying.',
                            self.Title, MessageBoxButton.OK)
            return

        self.result_action       = 'apply'
        self.result_tb_changes   = tb_changes
        self.result_rev_changes  = rev_changes
        self.result_cell_changes = cell_changes
        self.result_ph_new       = ph_new
        self.result_ph_delete    = ph_delete
        self.Close()

    def UIe_header_btn_close(self, sender, e):
        self.result_action = None
        self.Close()
