# -*- coding: utf-8 -*-
"""
plb_window.py -- WPF windows and row models for Panel Load Bridge.

Two windows, two phases (see CLAUDE.md "no Revit writes inside ShowDialog"):
    OA_PanelBridgeSetupWindow -- pick the template DP to replicate
    OA_PanelBridgeWindow      -- mapping grid: name, target SMDB, pre-flight

script.py scans the links between the two ShowDialog() calls and does every
Revit write after the second one returns.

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


# =============================================================================
# NAME BUILDER  (pure Python -- no Revit, no WPF, safe to unit-reason about)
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

class TemplateChoice(object):
    """A hand-built stand-in DP offered as the structure to replicate.

    Every field is pre-read by script.py; the window only displays them.
    """

    def __init__(self, elem_id, name, carrier_ids, carrier_desc,
                 has_dist_system, feeder_panel_name, voltage_is_instance,
                 load_param_name):
        self.Id = elem_id
        self.Name = name
        self.CarrierIds = carrier_ids or []
        self.CarrierDesc = carrier_desc or ''
        self.HasDistSystem = has_dist_system
        self.FeederPanelName = feeder_panel_name or ''
        self.VoltageIsInstance = voltage_is_instance
        self.LoadParamName = load_param_name or ''

    def structure_text(self):
        """Human-readable summary shown under the template picker.

        A wrong template pick is the cheapest mistake to make and the most
        expensive to discover later, so this spells out exactly what was
        detected rather than just confirming a selection was made.
        """
        lines = []
        if self.CarrierIds:
            lines.append(u'Carriers      : {0} element(s) circuited into it'
                         .format(len(self.CarrierIds)))
            if self.CarrierDesc:
                lines.append(u'                {0}'.format(self.CarrierDesc))
        else:
            lines.append(u'Carriers      : none -- loads live on the DP '
                         u'family\'s own connectors')
        lines.append(u'Feeds into    : {0}'.format(
            self.FeederPanelName or u'(no feeder circuit found)'))
        lines.append(u'Dist. system  : {0}'.format(
            u'assigned' if self.HasDistSystem
            else u'MISSING -- circuiting will fail'))
        lines.append(u'Load param    : {0}'.format(
            self.LoadParamName or u'(not detected)'))
        if self.VoltageIsInstance:
            lines.append(u'Voltage/Poles : INSTANCE parameters -- see '
                         u'REVIT-180706 warning')
        return u'\n'.join(lines)

    def ToString(self):
        return self.Name


class SmdbChoice(object):
    """A host SMDB a stand-in DP can be circuited to."""

    def __init__(self, elem_id, name, level_id, level_name, slot_count):
        self.Id = elem_id
        self.Name = name
        self.LevelId = level_id
        self.LevelName = level_name
        self.SlotCount = slot_count

    def ToString(self):
        if self.LevelName:
            return u'{0}  ({1})'.format(self.Name, self.LevelName)
        return self.Name


class BridgeRow(object):
    """One linked DP -> one host stand-in to build.

    Loads is a .NET Dictionary so the dynamic classification columns can bind
    to it by indexer (Loads[PWR]); loads_internal keeps the raw internal-unit
    values that actually get written, untouched by any display formatting.
    """

    def __init__(self, link_name, link_instance_id, linked_dp_id, dp_name,
                 level_id, level_name, loads_internal, load_display, notes,
                 available_smdbs, target_smdb, existing_id=None):
        self.IsSelected = True
        self.LinkName = link_name
        self.DpName = dp_name
        self.LevelName = level_name
        self.PanelName = dp_name
        self.AvailableSmdbs = available_smdbs
        self.TargetSmdb = target_smdb
        self.Status = u''
        self.Severity = STATUS_OK

        # payload -- not shown in the grid
        self.link_instance_id = link_instance_id
        self.linked_dp_id = linked_dp_id
        self.level_id = level_id
        self.loads_internal = loads_internal or {}
        self.notes = notes or []
        self.existing_id = existing_id
        # Filled in by script.py once the link transform is known.
        self.host_point = None
        self.ambiguous_target = False

        self.Loads = Dictionary[String, Object]()
        for key, val in (load_display or {}).items():
            self.Loads[key] = val

    def total_internal(self):
        return sum(self.loads_internal.values())


# =============================================================================
# SETUP WINDOW  --  pick the template DP
# =============================================================================

class OA_PanelBridgeSetupWindow(OABaseWindow):
    """Phase 1: choose the hand-built stand-in DP whose structure to copy."""

    def __init__(self, template_choices, link_summary):
        wpf.LoadComponent(self, PATH_SETUP_XAML)
        super(OA_PanelBridgeSetupWindow, self).__init__()

        # result_action : 'scan' or None (cancelled)
        self.result_action = None
        self.result_template_id = None

        self._templates = list(template_choices)

        self.UI_template_combo.ItemsSource = self._templates
        if self._templates:
            self.UI_template_combo.SelectedIndex = 0
        self.UI_link_summary.Text = link_summary
        self._refresh_structure()

    # ---- handlers --------------------------------------------------------

    def UIe_template_changed(self, sender, e):
        self._refresh_structure()

    def UIe_btn_scan(self, sender, e):
        choice = self.UI_template_combo.SelectedItem
        if choice is None:
            self._alert('Pick a template DP first.\n\n'
                        'Build one stand-in DP by hand the way you want them '
                        'all, then run this tool and select it here.')
            return
        if not choice.HasDistSystem:
            if not self._confirm(
                    'The template DP has no Distribution System assigned.\n\n'
                    'Circuiting will fail for every panel built from it.\n\n'
                    'Continue anyway?'):
                return
        self.result_action = 'scan'
        self.result_template_id = choice.Id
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
        choice = self.UI_template_combo.SelectedItem
        if choice is None:
            self.UI_structure.Text = u'No electrical equipment in this model ' \
                                     u'has circuits assigned to it.'
            return
        self.UI_structure.Text = choice.structure_text()


# =============================================================================
# MAIN WINDOW  --  mapping grid
# =============================================================================

class OA_PanelBridgeWindow(OABaseWindow):
    """Phase 2: review the linked DP -> host SMDB mapping, then build.

    Result contract read by script.py after ShowDialog() returns:
        result_action == 'build'  -> build the ticked rows
        the rows themselves carry IsSelected / TargetSmdb / PanelName,
        mutated in place by TwoWay binding.
    """

    def __init__(self, rows, classifications, template_choice):
        wpf.LoadComponent(self, PATH_MAIN_XAML)
        super(OA_PanelBridgeWindow, self).__init__()

        self.result_action = None

        self._all_rows = list(rows)
        self._classifications = list(classifications)
        self._template = template_choice
        self._ui_ready = False

        self._collection = ObservableCollection[BridgeRow]()
        self._add_classification_columns()
        self._rebuild_collection()
        self.UI_grid.ItemsSource = self._collection

        self.UI_template_label.Text = u'Template: {0}'.format(
            template_choice.Name)

        self._ui_ready = True
        self._apply_names()
        self._refresh_status_label()

    # ---- dynamic columns -------------------------------------------------

    def _add_classification_columns(self):
        """One column per load classification found in the links.

        Built in code because the classification set is whatever the source
        models actually use -- it is not knowable at XAML-authoring time.
        """
        insert_at = self._fixed_left_column_count()
        for offset, name in enumerate(self._classifications):
            col = DataGridTextColumn()
            col.Header = name
            col.Width = DataGridLength(78)
            col.IsReadOnly = True
            b = Binding('Loads[{0}]'.format(name))
            b.Mode = BindingMode.OneWay
            b.UpdateSourceTrigger = UpdateSourceTrigger.PropertyChanged
            col.Binding = b
            self.UI_grid.Columns.Insert(insert_at + offset, col)

    def _fixed_left_column_count(self):
        """Columns declared in XAML before the classification block.

        Build · Link · DP Name · Level · Panel Name · Target SMDB
        """
        return 6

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

        missing_target = [r for r in selected if r.TargetSmdb is None]
        if missing_target:
            self._alert(
                '{0} ticked row(s) have no target SMDB. Pick one in the '
                'Target SMDB column, or untick them.'.format(
                    len(missing_target)))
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
        text = u'{0} linked panel(s) - {1} ticked'.format(total, picked)
        if errors:
            text += u' - {0} BLOCKED'.format(errors)
        if warns:
            text += u' - {0} warning(s)'.format(warns)
        self.UI_status.Text = text
