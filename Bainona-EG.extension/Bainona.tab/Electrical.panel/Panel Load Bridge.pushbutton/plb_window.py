# -*- coding: utf-8 -*-
"""
plb_window.py -- WPF windows and row models for Panel Load Bridge.

Two windows, two phases (see CLAUDE.md "no Revit writes inside ShowDialog"):
    OA_PanelBridgeSetupWindow -- pick the SMDB and the workset
    OA_PanelBridgeWindow      -- review the DPs on that board's level, then build

script.py scans the links between the two ShowDialog() calls and does every
Revit write after the second one returns.

Nothing has to be hand-built. At build time the tool copies the DP out of the
linked model and places one small geometry-free carrier family per load
classification (shipped in the families/ folder) to hold that classification's
load.

NOTHING in this module touches the Revit API. Every value it needs is
pre-read by script.py and handed in as plain data, which is what keeps the
"no Revit writes in a WPF handler" rule impossible to break by accident.
"""

import os
import re

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

import wpf

from System import String, Object
from System.Windows import Visibility
from System.Collections.Generic import Dictionary
from System.Collections.ObjectModel import ObservableCollection
from System.Windows.Controls import DataGridTextColumn, DataGridLength
from System.Windows.Data import Binding, BindingMode, UpdateSourceTrigger

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick

_TOWER_CODE_RE = re.compile(u'^t[0-9]{1,3}$')


PATH_SETUP_XAML = os.path.join(os.path.dirname(__file__),
                               'PanelBridgeSetupUI.xaml')
PATH_MAIN_XAML = os.path.join(os.path.dirname(__file__),
                              'PanelBridgeUI.xaml')

# {token} pattern for the panel-name builder.
_TOKEN_RE = re.compile(r'\{([^{}]+)\}')

# Status severities. Only 'error' blocks the build.
STATUS_OK = 'ok'
STATUS_WARN = 'warn'
STATUS_ERROR = 'error'

# Default name for the workset the stand-ins are created on, so they can be
# hidden in one click and kept out of schedules.
DEFAULT_WORKSET_NAME = 'OA_Panel Bridge'


# =============================================================================
# NAME BUILDER  (pure Python -- no Revit, no WPF)
# =============================================================================

def build_panel_names(rows, pattern, start, step, pad):
    """Resolve a token pattern per row. Returns one name per row, in order.

    Tokens:  {Panel} linked DP name  ·  {Link} link file name
             {Level} level name      ·  {#} counter
    Everything outside braces is literal. An unknown token resolves to '' so
    a typo degrades to missing text rather than throwing.
    """
    out = []
    counter = start
    for r in rows:
        def _sub(match):
            key = match.group(1).strip().lower()
            if key == '#':
                text = u'{0}'.format(counter)
                return text.zfill(pad) if pad > 0 else text
            if key == 'panel':
                return r.DpName or u''
            if key == 'link':
                return r.LinkName or u''
            if key == 'level':
                return r.LevelName or u''
            return u''
        out.append(_TOKEN_RE.sub(_sub, pattern))
        counter += step
    return out


# =============================================================================
# DATA CLASSES  (plain objects -- IronPython INotifyPropertyChanged is unreliable)
# =============================================================================

class SmdbChoice(object):
    """A host panel offered as the board to fill."""

    def __init__(self, elem_id, name, level_id, level_name, slot_count,
                 dist_system, role='SMDP'):
        self.Id = elem_id
        self.Name = name
        self.LevelId = level_id
        self.LevelName = level_name
        self.SlotCount = slot_count
        self.DistSystem = dist_system or ''
        self.Role = role

    def ToString(self):
        label = self.Name
        if self.LevelName:
            label = u'{0}  ({1})'.format(label, self.LevelName)
        if not self.DistSystem:
            label += u'   -- no distribution system set'
        return label


class WorksetChoice(object):
    """A workset the new stand-ins can be created on.

    create_name is set when the workset does not exist yet; script.py makes
    it inside a transaction before building.
    """

    def __init__(self, workset_id, name, create_name=None):
        self.Id = workset_id
        self.Name = name
        self.CreateName = create_name

    def ToString(self):
        if self.CreateName:
            return u'{0}   (will be created)'.format(self.CreateName)
        return self.Name


class BridgeRow(object):
    """One linked DP -> one host stand-in to build.

    There is no per-row target: the board is chosen before the grid opens and
    the rows are scoped to its level, so every row goes to the same board.

    Loads is a .NET Dictionary so the dynamic classification columns can bind
    to it by indexer (Loads[PWR]); loads_internal keeps the raw internal-unit
    values that actually get written, untouched by display formatting.
    """

    def __init__(self, link_name, link_instance_id, linked_dp_id, dp_name,
                 level_id, level_name, loads_internal, load_display, notes,
                 existing_id=None, phase_totals=None, diversity=None,
                 source='', kind='Linked DP', tickable=True, status=''):
        self.IsSelected = True
        self.IsTickable = tickable
        self.LinkName = link_name
        self.Source = source or link_name or u''
        self.DpName = dp_name
        self.LevelName = level_name
        self.PanelName = dp_name
        self.Status = status or u''
        self.Kind = kind
        self.Severity = STATUS_OK

        # payload -- not shown in the grid
        self.link_instance_id = link_instance_id
        self.linked_dp_id = linked_dp_id
        self.level_id = level_id
        self.loads_internal = loads_internal or {}
        self.notes = notes or []
        self.existing_id = existing_id
        # {'A': load, 'B': ..., 'C': ...} off the LINKED panel, or None on a
        # single-phase board. The stand-in reproduces this split so the
        # federated board's phase currents are not fiction.
        self.phase_totals = phase_totals
        # The LINKED panel's overall diversity (Total Estimated Demand /
        # Total Connected), or None. Carried onto the stand-in as the power
        # factor of its carriers so the board's native schedule prints the
        # source's Load After Diversity.
        self.diversity = diversity
        self.host_point = None

        self.Loads = Dictionary[String, Object]()
        for key, val in (load_display or {}).items():
            self.Loads[key] = val

    def total_internal(self):
        return sum(self.loads_internal.values())


# =============================================================================
# SETUP WINDOW  --  pick the board and the workset
# =============================================================================

class OA_PanelBridgeSetupWindow(OABaseWindow):
    """Phase 1: choose which board to fill, and where to put the new panels."""

    def __init__(self, smdb_choices, workset_choices, is_workshared,
                 link_summary, mdp_choices=None):
        wpf.LoadComponent(self, PATH_SETUP_XAML)
        super(OA_PanelBridgeSetupWindow, self).__init__()

        # result_action : 'scan' or None (cancelled)
        self.result_action = None
        self.result_smdb_id = None
        self.result_workset = None
        self.result_mode = 'fill_dp'

        self._smdbs = list(smdb_choices)
        self._mdps = list(mdp_choices or [])
        self.UI_mode_fill.Checked += self.UIe_mode_changed
        self.UI_mode_connect.Checked += self.UIe_mode_changed

        self.UI_smdb_combo.ItemsSource = self._smdbs
        if self._smdbs:
            self.UI_smdb_combo.SelectedIndex = 0

        if is_workshared and workset_choices:
            self.UI_workset_combo.ItemsSource = list(workset_choices)
            self.UI_workset_combo.SelectedIndex = 0
        else:
            self.UI_workset_row.Visibility = Visibility.Collapsed
            self.UI_workset_note.Text = (
                'This model is not workshared, so the new panels go on the '
                'active workset.')

        self.UI_link_summary.Text = link_summary
        self._refresh_board_info()
        self._set_mode()

    # ---- handlers --------------------------------------------------------

    def UIe_smdb_changed(self, sender, e):
        self._refresh_board_info()

    def UIe_mode_changed(self, sender, e):
        self._set_mode()

    def UIe_btn_scan(self, sender, e):
        self._set_mode()
        choice = self.UI_smdb_combo.SelectedItem
        if choice is None:
            self._alert('Pick a board first.')
            return
        if not choice.DistSystem:
            if not self._confirm(
                    'This board has no Distribution System assigned.\n\n'
                    'Revit will refuse to connect anything to it, so every '
                    'panel will fail.\n\nCarry on anyway?'):
                return

        self.result_action = 'scan'
        self.result_mode = ('connect_smdp' if self.UI_mode_connect.IsChecked
                            else 'fill_dp')
        self.result_smdb_id = choice.Id
        self.result_workset = self.UI_workset_combo.SelectedItem
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.Close()

    def UIe_header_btn_close(self, sender, e):
        """Override: the base class only closes; we must null the action."""
        self.result_action = None
        self.Close()

    # ---- private ---------------------------------------------------------

    def _refresh_board_info(self):
        choice = self.UI_smdb_combo.SelectedItem
        if choice is None:
            self.UI_board_info.Text = (
                u'No electrical equipment found in this model.')
            return
        lines = [u'Board          : {0}'.format(choice.Name)]
        lines.append(u'Level          : {0}'.format(
            choice.LevelName or u'(could not be determined)'))
        lines.append(u'Dist. system   : {0}'.format(
            choice.DistSystem or u'NOT SET -- connecting will fail'))
        lines.append(u'Breaker slots  : {0}'.format(
            choice.SlotCount if choice.SlotCount is not None
            else u'(not reported by the family)'))
        lines.append(u'')
        if self.UI_mode_connect.IsChecked:
            lines.append(u'The tool will connect host SMDPs and copy linked SMDPs')
            lines.append(u'with their direct loads to this MDP.')
        else:
            lines.append(u'The tool will look for DP panels on this level inside')
            lines.append(u'your links, copy each one, and add carrier families for the load.')
        self.UI_board_info.Text = u'\n'.join(lines)

    def _set_mode(self):
        connect = bool(self.UI_mode_connect.IsChecked)
        choices = self._mdps if connect else self._smdbs
        self.UI_smdb_combo.ItemsSource = choices
        if self.UI_smdb_combo.SelectedItem not in choices:
            self.UI_smdb_combo.SelectedIndex = 0 if choices else -1
        self.UI_board_label.Text = 'MDP to connect to' if connect else 'SMDP to fill'
        self.UI_btn_scan.Content = 'Find SMDPs' if connect else 'Find DPs'
        self.UI_intro.Text = (
            'Pick the host MDP. The run connects host SMDPs and copies linked '
            'SMDPs with their direct loads.' if connect else
            'Pick the SMDP you want to fill. The tool copies linked DPs, '
            'adds carrier families for their loads, and wires them up.')
        self.UI_empty_mdp.Visibility = (Visibility.Visible
                                        if connect and not choices
                                        else Visibility.Collapsed)
        self.UI_empty_smdp.Visibility = (Visibility.Visible
                                         if not connect and not choices
                                         else Visibility.Collapsed)
        self.UI_btn_scan.IsEnabled = bool(choices)
        self._refresh_board_info()


# =============================================================================
# MAIN WINDOW  --  the DPs on this board's level
# =============================================================================

class OA_PanelBridgeWindow(OABaseWindow):
    """Phase 2: review the linked DPs for one board, then build.

    Result contract read by script.py after ShowDialog() returns:
        result_action == 'build'  -> build the ticked rows
        the rows themselves carry IsSelected / PanelName, mutated in place
        by TwoWay binding.
    """

    def __init__(self, rows, classifications, smdb_choice, workset_label,
                 tower_filter=u'', board_names=None, mode='fill_dp'):
        wpf.LoadComponent(self, PATH_MAIN_XAML)
        super(OA_PanelBridgeWindow, self).__init__()

        self.result_action = None
        self.result_rows = []
        self._board_names = dict(board_names or {})

        self._all_items = list(rows)
        self._all_rows = self._all_items
        self._classifications = list(classifications)
        self._smdb = smdb_choice
        self._mode = mode
        self._ui_ready = False
        self.UI_tower_filter.Text = tower_filter or u''
        if mode == 'connect_smdp':
            for control in (self.UI_pattern_label, self.UI_pattern,
                            self.UI_start_label, self.UI_start,
                            self.UI_step_label, self.UI_step,
                            self.UI_pad_label, self.UI_pad,
                            self.UI_pattern_tokens, self.UI_tower_label,
                            self.UI_tower_filter):
                control.Visibility = Visibility.Collapsed
            self.UI_btn_build.Content = 'Connect SMDPs'
            self.UI_grid.Columns[0].Header = 'Run'
            self.UI_grid.Columns[2].Header = 'Link / Host'
            self.UI_grid.Columns[4].Header = 'SMDP Name'
            self.UI_grid.Columns[5].Visibility = Visibility.Collapsed

        self._collection = ObservableCollection[BridgeRow]()
        self._add_classification_columns()
        self._rebuild_collection()
        self.UI_grid.ItemsSource = self._collection
        enable_range_tick(self.UI_grid, lambda item: item.IsSelected,
                          self._set_panel_ticks)

        self.UI_target_label.Text = u'Building into: {0}   ·   Level: {1}' \
                                    u'   ·   Workset: {2}'.format(
            smdb_choice.Name, smdb_choice.LevelName or u'?', workset_label)

        self.UI_banner_row.Visibility = Visibility.Collapsed
        self._ui_ready = True
        if mode != 'connect_smdp':
            self._apply_names()
        self._refresh_status_label()

    # ---- dynamic columns -------------------------------------------------

    def _add_classification_columns(self):
        """One column per load classification found in the links.

        Built in code because the classification set is whatever the source
        models actually use -- not knowable at XAML-authoring time.
        """
        insert_at = self._fixed_left_column_count()
        for offset, name in enumerate(self._classifications):
            col = DataGridTextColumn()
            col.Header = name
            col.Width = DataGridLength(80)
            col.IsReadOnly = True
            b = Binding('Loads[{0}]'.format(name))
            b.Mode = BindingMode.OneWay
            b.UpdateSourceTrigger = UpdateSourceTrigger.PropertyChanged
            col.Binding = b
            self.UI_grid.Columns.Insert(insert_at + offset, col)

    def _fixed_left_column_count(self):
        """Columns declared in XAML before the classification block.

        Build · Kind · Link · Source · DP Name · Panel Name
        """
        return 6

    # ---- handlers --------------------------------------------------------

    def UIe_pattern_changed(self, sender, e):
        if not self._ui_ready:
            return
        self._apply_names()

    def UIe_tower_filter_changed(self, sender, e):
        if not self._ui_ready:
            return
        self._rebuild_collection()
        self._apply_names()

    def UIe_row_tick(self, sender, e):
        """A mouse tick changes IsSelected through the binding only; refresh the count."""
        self._refresh_status_label()

    def UIe_btn_select_all(self, sender, e):
        self._set_all(True)

    def UIe_btn_select_none(self, sender, e):
        self._set_all(False)

    def UIe_btn_build(self, sender, e):
        visible = self._visible_rows()
        selected = [r for r in visible if r.IsSelected]
        if not selected:
            self._alert('Tick at least one panel to build.')
            return

        if self._mode == 'connect_smdp':
            self.result_action = 'build'
            self.result_rows = selected
            self.Close()
            return

        # Slot budget is advisory: the count is what the board family
        # declares, and we cannot see how many slots are already taken, so
        # refusing outright would be wrong as often as it was right.
        slots = self._smdb.SlotCount
        if slots is not None and len(selected) > slots:
            if not self._confirm(
                    '{0} has {1} breaker slots and you have ticked {2} '
                    'panels.\n\n'
                    'Revit will refuse the ones that do not fit, and those '
                    'rows will come back as failures.\n\nCarry on?'.format(
                        self._smdb.Name, slots, len(selected))):
                return

        blocked = [r for r in selected if r.Severity == STATUS_ERROR]
        if blocked:
            self._alert(
                '{0} ticked row(s) have blocking problems and cannot be '
                'built:\n\n{1}\n\nUntick them or fix the model first.'.format(
                    len(blocked),
                    '\n'.join(u'  {0} -- {1}'.format(r.PanelName, r.Status)
                              for r in blocked[:8])))
            return

        dupes = self._duplicate_names(selected)
        if dupes:
            self._alert(
                'These panel names are used more than once:\n\n{0}\n\n'
                'Add a {{#}} counter to the naming pattern to make them '
                'unique -- duplicate panel names make the board schedule '
                'unreadable.'.format(', '.join(sorted(dupes)[:6])))
            return

        clashes = self._board_name_clashes(selected)
        if clashes:
            self._alert(
                'These names are already used by other panels on this '
                'board:\n\n{0}\n\n'
                'Change the counter Start (or the pattern) so this batch '
                'continues after the panels already there.'.format(
                    ', '.join(sorted(clashes)[:6])))
            return

        self.result_action = 'build'
        self.result_rows = selected
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.Close()

    def UIe_header_btn_close(self, sender, e):
        """Override: the base class only closes; we must null the action."""
        self.result_action = None
        self.Close()

    # ---- private ---------------------------------------------------------

    def _set_all(self, value):
        self._set_panel_ticks(self._visible_rows(), value)

    def _set_panel_ticks(self, items, value):
        for item in items:
            if item.IsTickable:
                item.IsSelected = value
        self._rebuild_collection()
        self._refresh_status_label()

    def _rebuild_collection(self):
        """Re-sync after Python-side IsSelected edits (Select All / None).

        NOT needed for user checkbox clicks -- TwoWay binding handles those.
        """
        self._collection.Clear()
        for r in self._visible_rows():
            self._collection.Add(r)

    def _visible_rows(self):
        text = (self.UI_tower_filter.Text or u'').strip().lower()
        if not text:
            return list(self._all_items)
        if _TOWER_CODE_RE.match(text):
            # A tower code must match whole: T1 must not keep T10 or T11.
            bounded = re.compile(u'(?<![a-z0-9])' + re.escape(text) +
                                 u'(?![a-z0-9])')
            return [r for r in self._all_items
                    if bounded.search((r.Source or u'').lower())]
        return [r for r in self._all_items
                if text in (r.Source or u'').lower()]

    def _read_pattern_inputs(self):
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
        return (pattern, start, step, pad)

    def _apply_names(self):
        """Recompute the Panel Name column live from the pattern.

        The grid itself is the preview -- all rows at once, not a sample.
        """
        pattern, start, step, pad = self._read_pattern_inputs()
        if start is None or step is None or pad is None or not pattern.strip():
            self._refresh_status_label(
                u'Pattern and counter start / step / pad must be filled in.')
            return
        visible = self._visible_rows()
        names = build_panel_names(visible, pattern, start, step, pad)
        for row, name in zip(visible, names):
            row.PanelName = name
        self._refresh_in_place()
        self._refresh_status_label()

    def _board_name_clashes(self, rows):
        """Names another panel on the target board already uses.

        A row updating its own existing stand-in may keep that panel's name.
        """
        clashes = set()
        for r in rows:
            name = (r.PanelName or u'').strip()
            owners = self._board_names.get(name)
            if not owners:
                continue
            # Allowed only when this row's own stand-in is the name's sole owner.
            if r.existing_id is not None and owners == set([int(r.existing_id)]):
                continue
            clashes.add(name)
        return clashes

    def _duplicate_names(self, rows):
        seen = set()
        dupes = set()
        for r in rows:
            name = (r.PanelName or u'').strip()
            if not name:
                dupes.add(u'(blank)')
                continue
            if name in seen:
                dupes.add(name)
            seen.add(name)
        return dupes

    def _refresh_in_place(self):
        """Re-read bindings without clearing the collection, so the grid does
        not jump back to the top while the user is typing a pattern."""
        try:
            self.UI_grid.Items.Refresh()
        except Exception:
            self._rebuild_collection()

    def _refresh_status_label(self, override=None):
        if override:
            self.UI_status.Text = override
            return
        visible = self._visible_rows()
        total = len(self._all_items)
        shown = len(visible)
        picked = len([r for r in visible if r.IsSelected])
        errors = len([r for r in visible
                      if r.IsSelected and r.Severity == STATUS_ERROR])
        warns = len([r for r in visible
                     if r.IsSelected and r.Severity == STATUS_WARN])
        text = u'{0} of {1} shown, {2} ticked'.format(shown, total, picked)
        if self._smdb.SlotCount is not None:
            text += u' - board has {0} slots'.format(self._smdb.SlotCount)
        if errors:
            text += u' - {0} BLOCKED'.format(errors)
        if warns:
            text += u' - {0} warning(s)'.format(warns)
        self.UI_status.Text = text
