# -*- coding: utf-8 -*-
"""
plb_window.py -- WPF windows and row models for Panel Load Bridge.

Two windows, two phases (see CLAUDE.md "no Revit writes inside ShowDialog"):
    OA_PanelBridgeSetupWindow -- pick the SMDB and the workset
    OA_PanelBridgeWindow      -- review the DPs on that SMDB's level, then build

script.py scans the links between the two ShowDialog() calls and does every
Revit write after the second one returns.

The workflow is SMDB-first and level-scoped: you pick one board, the tool
detects its template from whatever stand-in DP is already circuited to it,
and only offers linked DPs on that board's level.  That removes the template
picker entirely and, because the target is fixed before the grid opens, there
is no per-row target to get wrong.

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

    Deliberately NOT reusing Sheet Manager's build_pattern_values: its token
    vocabulary is sheet-specific ({Number}/{Name}/parameter names) and
    generalising it would mean editing a shipped, working tool for no gain
    here.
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

class TemplateInfo(object):
    """What was detected about the stand-in DP already sitting on an SMDB.

    Every field is pre-read by script.py; the window only displays them.
    """

    def __init__(self, elem_id, name, carrier_count, carrier_desc,
                 has_dist_system, voltage_is_instance, load_param_name,
                 problems):
        self.Id = elem_id
        self.Name = name
        self.CarrierCount = carrier_count
        self.CarrierDesc = carrier_desc or ''
        self.HasDistSystem = has_dist_system
        self.VoltageIsInstance = voltage_is_instance
        self.LoadParamName = load_param_name or ''
        self.Problems = problems or []

    def structure_text(self):
        """Summary shown under the SMDB picker.

        A wrong template read is the cheapest mistake to make and the most
        expensive to find later, so this spells out what was detected rather
        than just confirming something was.
        """
        lines = [u'Template DP   : {0}'.format(self.Name)]
        lines.append(u'Carriers      : {0} element(s), one per classification'
                     .format(self.CarrierCount))
        if self.CarrierDesc:
            lines.append(u'                {0}'.format(self.CarrierDesc))
        lines.append(u'Dist. system  : {0}'.format(
            u'assigned' if self.HasDistSystem
            else u'MISSING -- circuiting will fail'))
        lines.append(u'Load param    : {0}'.format(
            self.LoadParamName or u'(not detected)'))
        if self.VoltageIsInstance:
            lines.append(u'Voltage/Poles : INSTANCE parameters -- only an '
                         u'issue below Revit 2024.2')
        for problem in self.Problems:
            lines.append(u'  !  {0}'.format(problem))
        return u'\n'.join(lines)


class SmdbChoice(object):
    """A host SMDB, with the template detected from what is already on it."""

    def __init__(self, elem_id, name, level_id, level_name, slot_count,
                 template):
        self.Id = elem_id
        self.Name = name
        self.LevelId = level_id
        self.LevelName = level_name
        self.SlotCount = slot_count
        self.Template = template           # TemplateInfo or None

    def is_usable(self):
        return self.Template is not None

    def ToString(self):
        label = self.Name
        if self.LevelName:
            label = u'{0}  ({1})'.format(label, self.LevelName)
        if self.Template is None:
            label += u'   -- no stand-in DP on it yet'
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

    There is no per-row target: the SMDB is chosen before the grid opens and
    the rows are scoped to its level, so every row goes to the same board.

    Loads is a .NET Dictionary so the dynamic classification columns can bind
    to it by indexer (Loads[PWR]); loads_internal keeps the raw internal-unit
    values that actually get written, untouched by any display formatting.
    """

    def __init__(self, link_name, link_instance_id, linked_dp_id, dp_name,
                 level_id, level_name, loads_internal, load_display, notes,
                 existing_id=None, is_template_source=False):
        self.IsSelected = not is_template_source
        self.LinkName = link_name
        self.DpName = dp_name
        self.LevelName = level_name
        self.PanelName = dp_name
        self.Status = u''
        self.Severity = STATUS_OK

        # payload -- not shown in the grid
        self.link_instance_id = link_instance_id
        self.linked_dp_id = linked_dp_id
        self.level_id = level_id
        self.loads_internal = loads_internal or {}
        self.notes = notes or []
        self.existing_id = existing_id
        self.is_template_source = is_template_source
        # Filled in by script.py once the link transform is known.
        self.host_point = None

        self.Loads = Dictionary[String, Object]()
        for key, val in (load_display or {}).items():
            self.Loads[key] = val

    def total_internal(self):
        return sum(self.loads_internal.values())


# =============================================================================
# SETUP WINDOW  --  pick the SMDB and the workset
# =============================================================================

class OA_PanelBridgeSetupWindow(OABaseWindow):
    """Phase 1: choose which board to fill, and where to put the new panels."""

    def __init__(self, smdb_choices, workset_choices, is_workshared,
                 link_summary):
        wpf.LoadComponent(self, PATH_SETUP_XAML)
        super(OA_PanelBridgeSetupWindow, self).__init__()

        # result_action : 'scan' or None (cancelled)
        self.result_action = None
        self.result_smdb_id = None
        self.result_workset = None

        self._smdbs = list(smdb_choices)

        self.UI_smdb_combo.ItemsSource = self._smdbs
        first_usable = 0
        for index, choice in enumerate(self._smdbs):
            if choice.is_usable():
                first_usable = index
                break
        if self._smdbs:
            self.UI_smdb_combo.SelectedIndex = first_usable

        if is_workshared and workset_choices:
            self.UI_workset_combo.ItemsSource = list(workset_choices)
            self.UI_workset_combo.SelectedIndex = 0
        else:
            self.UI_workset_row.Visibility = Visibility.Collapsed
            self.UI_workset_note.Text = (
                'This model is not workshared, so the new panels go on the '
                'active workset.')

        self.UI_link_summary.Text = link_summary
        self._refresh_structure()

    # ---- handlers --------------------------------------------------------

    def UIe_smdb_changed(self, sender, e):
        self._refresh_structure()

    def UIe_btn_scan(self, sender, e):
        choice = self.UI_smdb_combo.SelectedItem
        if choice is None:
            self._alert('Pick an SMDB first.')
            return
        if not choice.is_usable():
            self._alert(
                'This SMDB has no stand-in DP circuited to it yet, so there '
                'is nothing to copy.\n\n'
                'Build one DP on this board by hand the way you want them '
                'all -- with its load carriers circuited into it -- then run '
                'the tool again.')
            return
        if not choice.Template.HasDistSystem:
            if not self._confirm(
                    'The stand-in DP on this board has no Distribution '
                    'System assigned.\n\n'
                    'Circuiting will fail for every panel copied from it.\n\n'
                    'Continue anyway?'):
                return

        self.result_action = 'scan'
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

    def _refresh_structure(self):
        choice = self.UI_smdb_combo.SelectedItem
        if choice is None:
            self.UI_structure.Text = (
                u'No electrical equipment found in this model.')
            return
        if choice.Template is None:
            self.UI_structure.Text = (
                u'No stand-in DP is circuited to this board yet.\n\n'
                u'Build one by hand first -- a DP with its load carriers '
                u'circuited into it, fed from this SMDB. The tool reads that '
                u'one and copies it for every linked DP on this level.')
            return
        self.UI_structure.Text = choice.Template.structure_text()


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

    def __init__(self, rows, classifications, smdb_choice, workset_label):
        wpf.LoadComponent(self, PATH_MAIN_XAML)
        super(OA_PanelBridgeWindow, self).__init__()

        self.result_action = None

        self._all_rows = list(rows)
        self._classifications = list(classifications)
        self._smdb = smdb_choice
        self._ui_ready = False

        self._collection = ObservableCollection[BridgeRow]()
        self._add_classification_columns()
        self._rebuild_collection()
        self.UI_grid.ItemsSource = self._collection

        self.UI_target_label.Text = u'Building into: {0}   ·   Level: {1}' \
                                    u'   ·   Workset: {2}'.format(
            smdb_choice.Name, smdb_choice.LevelName or u'?', workset_label)

        skipped = [r for r in self._all_rows if r.is_template_source]
        if skipped:
            self.UI_banner.Text = (
                u'{0} row unticked automatically: it is the flat your '
                u'template DP already represents on this board. Building it '
                u'again would count that flat twice.'.format(len(skipped)))
            self.UI_banner_row.Visibility = Visibility.Visible
        else:
            self.UI_banner_row.Visibility = Visibility.Collapsed

        self._ui_ready = True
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

        Build · Link · DP Name · Panel Name
        """
        return 4

    # ---- handlers --------------------------------------------------------

    def UIe_pattern_changed(self, sender, e):
        if not self._ui_ready:
            return
        self._apply_names()

    def UIe_btn_select_all(self, sender, e):
        self._set_all(True)

    def UIe_btn_select_none(self, sender, e):
        self._set_all(False)

    def UIe_btn_build(self, sender, e):
        selected = [r for r in self._all_rows if r.IsSelected]
        if not selected:
            self._alert('Tick at least one panel to build.')
            return

        template_rows = [r for r in selected if r.is_template_source]
        if template_rows:
            if not self._confirm(
                    'You have ticked the flat your template DP already '
                    'represents on this board.\n\n'
                    'Building it will put that flat\'s load on the SMDB '
                    'twice.\n\nBuild it anyway?'):
                return

        # Slot budget is advisory, not blocking: the count is what the board
        # family declares, and we cannot see how many slots are already taken,
        # so refusing outright would be wrong as often as it was right.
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
                'unique -- duplicate panel names make the SMDB schedule '
                'unreadable.'.format(', '.join(sorted(dupes)[:6])))
            return

        self.result_action = 'build'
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
        for r in self._all_rows:
            # Select All must not re-arm the template's own flat -- that is
            # the one row where ticking it silently doubles a load.
            if value and r.is_template_source:
                continue
            r.IsSelected = value
        self._rebuild_collection()
        self._refresh_status_label()

    def _rebuild_collection(self):
        """Re-sync after Python-side IsSelected edits (Select All / None).

        NOT needed for user checkbox clicks -- TwoWay binding handles those.
        """
        self._collection.Clear()
        for r in self._all_rows:
            self._collection.Add(r)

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
        names = build_panel_names(self._all_rows, pattern, start, step, pad)
        for row, name in zip(self._all_rows, names):
            row.PanelName = name
        self._refresh_in_place()
        self._refresh_status_label()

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
        total = len(self._all_rows)
        picked = len([r for r in self._all_rows if r.IsSelected])
        errors = len([r for r in self._all_rows
                      if r.IsSelected and r.Severity == STATUS_ERROR])
        warns = len([r for r in self._all_rows
                     if r.IsSelected and r.Severity == STATUS_WARN])
        text = u'{0} linked DP(s) on this level - {1} ticked'.format(
            total, picked)
        if self._smdb.SlotCount is not None:
            text += u' - board has {0} slots'.format(self._smdb.SlotCount)
        if errors:
            text += u' - {0} BLOCKED'.format(errors)
        if warns:
            text += u' - {0} warning(s)'.format(warns)
        self.UI_status.Text = text
