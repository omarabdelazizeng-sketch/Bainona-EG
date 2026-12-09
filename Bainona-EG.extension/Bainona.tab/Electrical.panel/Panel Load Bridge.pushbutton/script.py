# -*- coding: utf-8 -*-
"""Version = 1.5.1.0
Date    = 09.12.2026

Panel Load Bridge -- connect linked SMDPs to the MDP, then fill each SMDP
with linked DP stand-ins.

Electrical circuits cannot cross a link boundary: ElectricalSystem.Create()
needs every element in one document, and Revit's electrical engine does not
evaluate linked elements at all. A panel's load is computed purely from what
is circuited downstream of it, and its load parameters are read-only -- so a
DP pasted into a federated model with nothing wired into it reports zero.
That is why a federated panel schedule comes out empty, and why a host-side
stand-in is the only route to a native one.

Workflow:

    1. Connect SMDPs to the MDP. Host SMDPs are connected directly; linked
       SMDPs are copied into the host with direct loads carried by geometry-
       free families, and every DP a linked SMDP feeds in its own link gets
       a stand-in under the copy, so the copy totals like its source.
    2. Fill each SMDP with DPs from other links. The existing run copies
       linked DPs, writes their connected load to carrier families, and
       connects them to that SMDP.

Since 1.3.0.0 the tool copies only the DP out of the link and carries the
load on tiny geometry-free families that ship with the tool:

    1. Connect SMDPs to the MDP.
    2. Fill each SMDP with DPs.

No real device is copied. Before 1.3.0.0 the tool borrowed one per
classification per DP, which made the federated model heavy and failed on
devices that were face-hosted under Copy/Monitor. A carrier has no geometry,
is not hosted, and already has the right load classification baked in (that
cannot be set from a project document, which is why there is one family per
classification).

Each carrier exposes three instance parameters wired to its connector: BEC
Bridge Load (apparent power), BEC Bridge Voltage and BEC Bridge PF. The load is
written to the first, the DP's line-to-ground voltage to the second.

The third carries the DIVERSITY. The board's panel schedule prints, per
stand-in, the connected load (apparent) AND a True Load per phase, and the
True Load is apparent x power factor. A stand-in's own diversity is computed
by the host from demand factors it does not have, so instead the source DP's
overall diversity (Total Estimated Demand / Total Connected) is written to
every one of that DP's carriers as their power factor. Apparent load stays the
connected load, so every demand total on the board is unchanged; the schedule's
True Load columns then read the source DP's Load After Diversity, phase by
phase, and its Overall Diversity column reads the diversity itself. This is a
deliberate use of the power factor as a carrier for the diversity -- the
carriers are bookkeeping, not real devices.

One panel is built first and checked against what Revit actually computes, so
a carrier that does not move the panel stops the run before the rest are
built.

All Revit writes live in this file. plb_window.py is pure UI.

_____________________________________________________________________
Last Updates:
- [09.12.2026] pending test -- Copied boards no longer bring a renamed duplicate family (IBA_DB1, DB-EP 2, ...SURFACE1, 06 WAY SMDB 2): when the model already has the same family and type name, the copy is switched to the model's own type before it is wired, and the renamed family is deleted once nothing uses it. When the model's type of that name has different numbers (06 WAY SMDB is 415 V in the FDM model, 400 V in the podium link) the copy keeps the link's family and the report says why. Copies made before this keep their family.
- [09.12.2026] 1.5.1.0 -- Confirmed from the ribbon on the live FDM model (Revit 2024.2, after a full restart): SMDB-RF now reads "feeder on selected MDP: yes", a second Connect lists it "already connected", and it has one feeder from MDB-01. Fix: a board that also sits on a circuit with no panel (made without picking one) is no longer reported as "feeder on selected MDP: no" after Connect, and is no longer offered as "will connect" again on a re-run (which could add a second feeder): the feeder is now the leftover circuit that HAS a panel. Shared electrical.py changed, full Revit restart required.
- [09.12.2026] 1.5.0.0 -- FEATURE. Connect SMDPs to the MDP confirmed from the ribbon on the live FDM electrical model (Revit 2024.2): 39 of 39 rows done; all 50 copies (19 podium SMDBs, 9 townhouse SMDBs, the 22 DPs they feed) match their source on connected load, estimated demand and phase A/B/C, in the tool's table and in an independent read; the phase split ran on new switchboards and on new branch DPs. Fill into SMDB-F1 updated 5 stand-ins. The four lines below are what was confirmed. Not exercised: MDP feeder moves, Fill moving a stand-in between boards, the board-capacity prompt. The MDP needs a distribution system set first.
- [08.12.2026] 1.5.0.0 -- Connect scans top-level Overlay links (only a nested Overlay link is skipped), and copies each linked SMDP together with the DPs it feeds in its own link (found by circuit, built under the copy), then prints each copy's total against the source board's total.
- [08.12.2026] 1.5.0.0 -- Phase split fixed on switchboards (carriers moved off phase R with Switch Phases) and on branch DPs with three classifications (carrier circuits re-made in phase order); each carrier's phase is read from its own circuit, so a DP feeder on the same board no longer corrupts it; an SMDP copy splits its direct load by the source's direct-only phases. Every Connect and Fill run ends with a "Compare with source" table (connected, estimated demand, phase A/B/C, copy / source).
- [02.12.2026] 1.5.0.0 -- Add Connect SMDPs to the MDP: link-wide host and linked SMDP scan, direct-load carriers, tagged copies, updates, MDP feeder moves, and per-row verification; linked SMDP host-level fallback for work-plane panels; distribute each classification over its actual carrier phases and warn on achievable panel phase differences; circuit new classification carriers round-robin by carrier index so each classification spans actual phases while existing update carriers stay put; Fill moves an existing stand-in fed by another board only when its row (unticked by default, status names the board) is ticked; board capacity (poles used and side-by-side slots) checked before building with a continue/stop prompt; Fill into an SMDP copy filters to the link it came from and warns when the copy exceeds its source; shared electrical.py changed, full Revit restart required.
- [02.12.2026] 1.5.0.0 -- Recognise DP/SMDP/MDP by family or type (DB counts as DP, SMDB as SMDP, MDB/MSMDB/EMDB as MDP), offer only SMDP host boards and DP link panels, show link ancestry, and filter buildable rows by tower.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [14.11.2026] pending test -- Revit 2026: element ids read via bainona.ids (64-bit safe)
- [14.11.2026] pending test -- Zero out old carriers for removed classifications on update; split same-phase carrier loads and verify totals against source connected load; verify every built and updated panel; place carriers for newly added classifications on update; report failed tag stamping as error; report uncircuited carriers and log preprocessor warnings; exclude omitted classifications from pilot phase verification.
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- AUDIT. Field Atlas Blue theme on both windows. Cancelling the
  build progress bar now reports "Cancelled after N of M" and the panels not built (they
  were already kept; only the report said "finished"). How-To: the workset is picked in
  the first window.
- [08.10.2026] 1.4.0.0 -- FEATURE (was v2.3, PR #133). Live-verified, all 9 stand-ins match their
                          source DPs. Each stand-in carries the source DP's overall diversity (Total
                          Estimated Demand / Total Connected) as its carriers' power factor, so the
                          board's native schedule shows the source's Load After Diversity in its
                          True Load columns. Connected load and every demand total are unchanged.
- [08.10.2026] 1.3.1.0 -- FIX (was v2.2, PR #132). A mixed-classification circuit keeps its load
                          when one of its carrier families is missing: the load is attributed whole
                          to the first classification that HAS a family, not blindly the first.
- [07.10.2026] 1.3.0.0 -- FEATURE (was v2.2, PR #131). Only the DP is copied out of the link. The
                          load is carried by tiny geometry-free PLB_Load_<CLASSIFICATION> carrier
                          families placed with NewFamilyInstance, replacing the borrowed real
                          devices (lighter model, no face-hosted copy failures).
- [01.09.2026] 1.2.1.0 -- FIX (was v2.1). A panel belongs to the level it stands on, panels left out
                          now say why, and a load write is never judged by reading it back.
- [01.09.2026] 1.2.0.0 -- FEATURE (was v2.1). The stand-in reproduces the source panel's phase
                          balance (verified in Revit).
- [01.09.2026] 1.1.2.0 -- FIX (was v2.0). The load parameter is found by measuring, a stubborn
                          family is repaired automatically, and family-load failures and a
                          _describe() NameError are fixed. At this point the tool still borrowed
                          real devices; the same-day refactor moved nothing.
- [31.08.2026] 1.1.1.0 -- FIX (was v2.0). The distribution system is resolved by ElementId, plus
                          circuit diagnostics (PRs #107, #110).
- [31.08.2026] 1.1.0.0 -- FEATURE (was v2.0). SMDB-first and level-scoped, first-panel verification,
                          workset choice, and {Panel}/{Link}/{Level}/{#} naming with a live grid
                          preview, nothing hand-built (PR #106).
- [27.08.2026] 1.0.0.0 -- Initial release (was v1.0). Builds host stand-in DP panels from the DP
                          panels inside a link and writes their load, so the board's native panel
                          schedule totals them (PRs #104, #105).

_____________________________________________________________________
"""

__title__ = 'Panel Load Bridge'
__author__ = 'Omar Abdelaziz'

from bainona.ids import id_int, make_id, INVALID_INT
from bainona.transactions import commit, assimilate, safe_rollback, CommitFailed
import os
import traceback

import clr

from System.Collections.Generic import List

from Autodesk.Revit.DB import (
    BuiltInParameter,
    CopyPasteOptions,
    DuplicateTypeAction,
    Element,
    ElementId,
    ElementTransformUtils,
    FailureProcessingResult,
    FailureSeverity,
    Family,
    FamilyInstanceFilter,
    FamilySource,
    FamilySymbol,
    FilteredElementCollector,
    IDuplicateTypeNamesHandler,
    IFailuresPreprocessor,
    IFamilyLoadOptions,
    StorageType,
    SubTransaction,
    Transaction,
    Transform,
    TransactionGroup,
    UnitTypeId,
    UnitUtils,
    Workset,
    XYZ,
)
from Autodesk.Revit.DB.Electrical import ElectricalSystem, PanelScheduleView
from Autodesk.Revit.DB.Structure import StructuralType
from Autodesk.Revit.UI import TaskDialog, TaskDialogCommonButtons, TaskDialogResult

from pyrevit import script as pyscript

from bainona import electrical as elec
from bainona.links import (
    LoggingFailuresPreprocessor,
    collect_nested_placements,
    get_loaded_link_instances_by_type,
)
from bainona.panel_bridge_logic import (
    distribute_classification_load,
    parse_slots,
    round_robin_order,
    slot_fit,
)
from bainona.panel_roles import role_from_names, tower_code
from bainona.params import set_param
from bainona.worksets import get_user_worksets
from oa_utils import get_all_levels, iter_with_progress, nearest_level

from plb_window import (
    STATUS_ERROR,
    STATUS_OK,
    STATUS_WARN,
    BridgeRow,
    OA_PanelBridgeSetupWindow,
    OA_PanelBridgeWindow,
    SmdbChoice,
    WorksetChoice,
    DEFAULT_WORKSET_NAME,
)

doc = __revit__.ActiveUIDocument.Document          # noqa: F821
output = pyscript.get_output()

# Stand-ins are tagged in Comments as DP or SMDP source identities.
# Encoding the source identity in the tag itself means re-runs can match an
# existing stand-in to its linked DP with no shared parameter and no separate
# bookkeeping file.
COMMENTS_TAG = 'OA_PANEL_BRIDGE'

# The carrier families shipped with the tool, one per load classification.
# The family name is FAMILY_PREFIX + the classification, letter for letter,
# so a classification the project spells oddly (LIGTHING) still matches.
FAMILY_DIR = os.path.join(os.path.dirname(__file__), 'families')
FAMILY_PREFIX = 'PLB_Load_'

# The instance parameters on each carrier that drive its connector's load and
# voltage. Both are on every carrier family, so no parameter has to be guessed.
CARRIER_LOAD_PARAM = 'BEC Bridge Load'
VOLTAGE_PARAM = 'BEC Bridge Voltage'

# Drives the connector's Power Factor. Holds the source DP's overall
# diversity (see the module docstring); 1.0 on a carrier that carries none.
# Added in v2.3, so a carrier family loaded by an earlier version lacks it and
# is reloaded on first use.
PF_PARAM = 'BEC Bridge PF'

# How far apart carriers are spread, so they are individually selectable
# instead of stacked in one spot.
CARRIER_SPACING_FT = 0.5

# One carrier per phase. A carrier is single-pole, so its whole
# classification lands on one phase; three of them let a classification be
# spread the way the source panel spreads it.
CARRIERS_PER_CLASSIFICATION = 3

# Base for the power-of-two values used to work out which phase each carrier
# landed on. Large enough that the smallest is a sane load rather than a
# fraction of a VA, and the doubling keeps every phase total uniquely
# decomposable.
PHASE_PROBE_BASE = 100.0

# Tolerance on the self-check. Generous enough for rounding and power-factor
# differences, tight enough that a load that simply did not stick is obvious.
VERIFY_TOLERANCE = 0.05

# How far below a level a panel may sit and still belong to it, in feet.
# Absorbs a panel modelled a little under its own floor without ever reaching
# the floor below.
LEVEL_TOLERANCE_FT = 0.5


# =============================================================================
# FAILURE / COPY HANDLING
# =============================================================================

class _UseDestinationTypes(IDuplicateTypeNamesHandler):
    """Answer the duplicate-type prompt without a dialog.

    Copying a DP out of a link brings its family and type. On the second and
    every later copy the type already exists in the host, and without this
    handler Revit stops the batch with a modal question every time. Reusing
    the destination type is also what we want -- one DP family, not two
    hundred near-identical copies of it.
    """

    def OnDuplicateTypeNamesFound(self, args):
        return DuplicateTypeAction.UseDestinationTypes


def _quiet(transaction):
    """Attach the failure-logging preprocessor to a transaction (PLB-6)."""
    try:
        opts = transaction.GetFailureHandlingOptions()
        opts.SetFailuresPreprocessor(LoggingFailuresPreprocessor(output))
        opts.SetClearAfterRollback(True)
        transaction.SetFailureHandlingOptions(opts)
    except Exception:
        pass


def _copy_options():
    opts = CopyPasteOptions()
    try:
        opts.SetDuplicateTypeNamesHandler(_UseDestinationTypes())
    except Exception:
        pass
    return opts


# =============================================================================
# SMALL READERS
# =============================================================================

def _elem_name(elem):
    """Best-effort element name, for display and reporting only.

    Plain `.Name` raises "Ambiguous match found" on FamilySymbol and
    FamilyInstance in IronPython 2.7. Worse, clr.Convert(...).Name returns an
    EMPTY STRING for some element types -- silently, with no exception. That
    empty result is what made a by-name search over DistributionSysType match
    nothing while six of them sat in the document, and it cost two debugging
    rounds. So try several routes and take the first that yields real text.

    Never rely on this for identity. Match on ElementId.
    """
    for reader in (lambda e: Element.Name.GetValue(e),
                   lambda e: clr.Convert(e, Element).Name,
                   lambda e: e.Name):
        try:
            value = reader(elem)
        except Exception:
            continue
        if value:
            return value
    for bip_name in ('SYMBOL_NAME_PARAM', 'ALL_MODEL_TYPE_NAME'):
        bip = getattr(BuiltInParameter, bip_name, None)
        if bip is None:
            continue
        try:
            p = elem.get_Parameter(bip)
            if p is not None and p.AsString():
                return p.AsString()
        except Exception:
            continue
    return '<unnamed>'


def _host_level(z, levels):
    """The level a panel stands on: the highest level at or below it.

    Deliberately NOT the nearest level. A panel is mounted above its own
    floor -- 1.8 m is typical -- so on a 3.6 m floor-to-floor it sits exactly
    halfway between two levels and "nearest" is decided by rounding. Mount it
    any higher and "nearest" confidently assigns it to the floor above, which
    is how a whole apartment link came to be reported on the 3rd floor while
    sitting on the 2nd.

    Falls back to the nearest level only for a panel below every level.
    """
    best = None
    best_elev = None
    for level in levels:
        try:
            elev = level.Elevation
        except Exception:
            continue
        if elev <= z + LEVEL_TOLERANCE_FT and (best is None or
                                               elev > best_elev):
            best, best_elev = level, elev
    if best is not None:
        return best
    return nearest_level(doc, z, levels)


def _location_point(elem):
    try:
        loc = elem.Location
        return getattr(loc, 'Point', None)
    except Exception:
        return None


def _comments(elem):
    try:
        p = elem.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
        if p is None:
            return ''
        return p.AsString() or ''
    except Exception:
        return ''


def _level_of(elem, levels):
    """(level id int, level name) for a host element, by nearest elevation."""
    pt = _location_point(elem)
    if pt is None:
        return (INVALID_INT, '')
    lvl = _host_level(pt.Z, levels)
    if lvl is None:
        return (INVALID_INT, '')
    return (id_int(lvl.Id), _elem_name(lvl))


# =============================================================================
# BOARD + WORKSET COLLECTION
# =============================================================================

HOST_EQUIPMENT_DIAGNOSTICS = []


def _panel_role(elem):
    """Read family and type names defensively, then classify the panel."""
    family_name = ''
    type_name = ''
    symbol = None
    try:
        symbol = elem.Symbol
    except Exception:
        pass
    try:
        family_name = symbol.Family.Name or ''
    except Exception:
        pass
    if symbol is not None:
        try:
            type_name = Element.Name.GetValue(symbol) or ''
        except Exception:
            type_name = ''
        if not type_name:
            for bip_name in ('SYMBOL_NAME_PARAM', 'ALL_MODEL_TYPE_NAME'):
                try:
                    param = symbol.get_Parameter(getattr(BuiltInParameter, bip_name))
                    if param is not None:
                        type_name = param.AsString() or param.AsValueString() or ''
                    if type_name:
                        break
                except Exception:
                    pass
    return role_from_names(family_name, type_name)


def _type_name(elem):
    """Best-effort type label used only in the no-SMDP diagnostic."""
    try:
        symbol = elem.Symbol
        try:
            value = Element.Name.GetValue(symbol) or ''
            if value:
                return value
        except Exception:
            pass
        for bip_name in ('SYMBOL_NAME_PARAM', 'ALL_MODEL_TYPE_NAME'):
            try:
                param = symbol.get_Parameter(getattr(BuiltInParameter, bip_name))
                if param is not None:
                    value = param.AsString() or param.AsValueString() or ''
                    if value:
                        return value
            except Exception:
                pass
    except Exception:
        pass
    return ''


def _instance_display_name(inst):
    try:
        return Element.Name.GetValue(inst) or _elem_name(inst)
    except Exception:
        return _elem_name(inst)


def board_panel_names(board_id_int):
    """{panel name: set of element id ints} of host panels fed by this board.

    Read-only. Lets the grid refuse a new stand-in name that another panel
    on the same board already uses (e.g. a second Tower batch restarting
    the {#} counter).
    """
    names = {}
    for equip in elec.collect_electrical_equipment(doc):
        try:
            feeder = elec.feeder_circuit(equip)
            if feeder is None or feeder.BaseEquipment is None:
                continue
            if id_int(feeder.BaseEquipment.Id) != board_id_int:
                continue
        except Exception:
            continue
        name = (elec.get_panel_name(equip) or u'').strip()
        if name:
            names.setdefault(name, set()).add(id_int(equip.Id))
    return names


def collect_smdb_choices(levels):
    """Only host SMDP panels offered as a board to fill.

    Panels this tool built are excluded -- a stand-in must never become a
    target.
    """
    del HOST_EQUIPMENT_DIAGNOSTICS[:]
    choices = []
    for equip in elec.collect_electrical_equipment(doc):
        tag = _comments(equip)
        tag_parts = tag.split('|')
        if tag.startswith(COMMENTS_TAG + '|') and len(tag_parts) == 3:
            continue
        family_name = ''
        try:
            family_name = equip.Symbol.Family.Name or ''
        except Exception:
            pass
        type_name = _type_name(equip)
        role = _panel_role(equip)
        HOST_EQUIPMENT_DIAGNOSTICS.append(
            u'{0} : {1} -> {2}'.format(
                family_name or u'(unknown family)',
                type_name or u'(unknown type)', role or u'none'))
        if role != 'SMDP':
            continue
        level_id, level_name = _level_of(equip, levels)

        # Three states, not two. An unreadable parameter is NOT the same as
        # an unset system, and treating it as one produced a false warning
        # on a correctly-configured board. Only a located-and-empty result
        # is reported as missing; unreadable shows what happened and does
        # not block.
        ds_name, ds_located = elec.distribution_system_info(equip)
        if not ds_located:
            ds_name = '(not reported by this family)'

        choices.append(SmdbChoice(
            id_int(equip.Id),
            elec.get_panel_name(equip) or _elem_name(equip),
            level_id,
            level_name,
            elec.get_max_slots(equip),
            ds_name,
        ))
    choices.sort(key=lambda s: (s.LevelName, s.Name))
    return choices


def collect_mdp_choices():
    """Host panels named as MDP, regardless of whether they have circuits."""
    choices = []
    for equip in elec.collect_electrical_equipment(doc):
        if _panel_role(equip) != 'MDP':
            continue
        ds_name, located = elec.distribution_system_info(equip)
        if not located:
            ds_name = '(not reported by this family)'
        choices.append(SmdbChoice(
            id_int(equip.Id), elec.get_panel_name(equip) or _elem_name(equip),
            INVALID_INT, '', elec.get_max_slots(equip), ds_name, role='MDP'))
    choices.sort(key=lambda choice: choice.Name)
    return choices


def scan_smdps_for_mdp(mdp_choice, existing):
    """Scan all host and linked SMDPs, retaining every real placement."""
    rows = []
    notes = []
    classifications = set()
    target = doc.GetElement(make_id(mdp_choice.Id))
    grouped, unloaded = get_loaded_link_instances_by_type(doc)
    placements_by_id = {}
    try:
        placements, placement_notes = collect_nested_placements(doc)
        for placement in placements:
            placements_by_id[id_int(placement.leaf_id)] = placement
        notes.extend(placement_notes or [])
    except Exception as ex:
        notes.append('Nested link ancestry unavailable: {0}'.format(ex))

    # Host SMDPs are target-side panels and are never level filtered.
    for equip in elec.collect_electrical_equipment(doc):
        if _panel_role(equip) != 'SMDP':
            continue
        feeder = elec.feeder_circuit(equip)
        base = None
        try:
            base = feeder.BaseEquipment if feeder is not None else None
        except Exception:
            pass
        if feeder is None or base is None:
            status, selected, tickable = 'will connect', True, True
        elif id_int(base.Id) == mdp_choice.Id:
            status, selected, tickable = 'already connected', False, False
        else:
            old = elec.get_panel_name(base) or _elem_name(base)
            status = 'fed by {0}; selecting this row moves it to {1}'.format(
                old, mdp_choice.Name)
            selected, tickable = False, True
        row = BridgeRow(
            link_name='Federated host', link_instance_id=0,
            linked_dp_id=id_int(equip.Id),
            dp_name=elec.get_panel_name(equip) or _elem_name(equip),
            level_id=INVALID_INT, level_name='', loads_internal={},
            load_display={}, notes=[], kind='Host SMDP',
            tickable=tickable, status=status)
        row.IsSelected = selected
        row.existing_id = id_int(equip.Id)
        rows.append(row)

    # Linked SMDPs are read once per type, then projected to every placement.
    host_name_counts = {}
    for host_panel in elec.collect_electrical_equipment(doc):
        if _panel_role(host_panel) == 'SMDP':
            host_key = _panel_name(host_panel).lower()
            host_name_counts[host_key] = host_name_counts.get(host_key, 0) + 1
    planned_names = set()
    host_levels = get_all_levels(doc)
    for type_id, instances in grouped.items():
        if any(_is_nested_overlay_link(inst) for inst in instances):
            notes.append('nested overlay link skipped: {0}'.format(
                _instance_display_name(instances[0])))
            continue
        link_doc = None
        for inst in instances:
            try:
                link_doc = inst.GetLinkDocument()
            except Exception:
                pass
            if link_doc is not None:
                break
        if link_doc is None:
            continue
        link_name = getattr(link_doc, 'Title', 'link {0}'.format(type_id))
        panels = [e for e in elec.collect_electrical_equipment(link_doc)
                  if _panel_role(e) == 'SMDP']
        if not panels:
            continue
        instance_sources = [_instance_display_name(i) for i in instances]
        for inst in instances:
            try:
                transform = inst.GetTotalTransform()
            except Exception as ex:
                notes.append('skipped placement {0}: transform unavailable ({1})'.format(
                    _instance_display_name(inst), ex))
                continue
            source = _instance_display_name(inst)
            placement = placements_by_id.get(id_int(inst.Id))
            if placement is not None and placement.hops:
                parents = [hop.label for hop in placement.hops[:-1]]
                parents.reverse()
                if parents:
                    source = u'{0}  <  {1}'.format(source, u'  <  '.join(parents))
            for panel in panels:
                loads, load_notes = elec.loads_by_classification_direct(panel)
                key = ('SMDP', id_int(inst.Id), id_int(panel.Id))
                old_copy = existing.get(key)
                status = ('copy exists -> update' if old_copy is not None
                          else 'will copy')
                selected = True
                if old_copy is not None:
                    feeder = elec.feeder_circuit(old_copy)
                    try:
                        old_parent = feeder.BaseEquipment if feeder is not None else None
                    except Exception:
                        old_parent = None
                    if old_parent is not None and id_int(old_parent.Id) != mdp_choice.Id:
                        old_name = _panel_name(old_parent)
                        status += '; fed by {0}; selecting this row moves it to {1}'.format(
                            old_name, mdp_choice.Name)
                        selected = False
                    elif old_parent is not None:
                        status += '; already connected'
                if len(instances) > 1:
                    others = [v for v in instance_sources if v != _instance_display_name(inst)]
                    if others:
                        status += '; same file also placed at {0}'.format(
                            ', '.join(others))
                name = elec.get_panel_name(panel) or _elem_name(panel)
                linked_point = _location_point(panel)
                host_point = (transform.OfPoint(linked_point)
                              if linked_point is not None else None)
                level = (_host_level(host_point.Z, host_levels)
                         if host_point is not None else None)
                name_key = name.lower()
                host_count = host_name_counts.get(name_key, 0)
                if ((old_copy is None and host_count > 0) or
                        (old_copy is not None and host_count > 1) or
                        name_key in planned_names):
                    status += '; duplicate host panel name'
                planned_names.add(name_key)
                child_rows, child_notes = _child_dp_rows(
                    inst, transform, panel, name, link_name, host_levels,
                    existing, source)
                if child_rows:
                    status += '; + {0} DP(s) it feeds: {1}'.format(
                        len(child_rows),
                        ', '.join(c.PanelName for c in child_rows))
                display = dict((name, elec.format_apparent(doc, value))
                               for name, value in loads.items())
                row = BridgeRow(
                    link_name=link_name, link_instance_id=id_int(inst.Id),
                    linked_dp_id=id_int(panel.Id), dp_name=name,
                    level_id=(id_int(level.Id) if level is not None
                              else INVALID_INT),
                    level_name=_elem_name(level) if level is not None else '',
                    loads_internal=loads, load_display=display,
                    notes=load_notes, existing_id=(id_int(old_copy.Id)
                                                   if old_copy is not None else None),
                    phase_totals=_direct_phase_totals(panel),
                    diversity=elec.panel_diversity(panel), source=source,
                    kind='Linked SMDP', status=status)
                row.PanelName = name
                row.host_point = host_point
                row.IsSelected = selected
                row.child_rows = child_rows
                rows.append(row)
                classifications.update(loads.keys())
                direct_total = sum(loads.values())
                output.print_md(
                    '&nbsp;&nbsp;&nbsp;{0} / {1}: direct load {2}; DPs it '
                    'feeds, copied with it: {3}.'.format(
                        source, name, elec.format_apparent(doc, direct_total),
                        ', '.join('{0} ({1})'.format(
                            c.PanelName,
                            elec.format_apparent(doc, c.total_internal()))
                            for c in child_rows) or 'none'))
                for note in load_notes + child_notes:
                    output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;{0}'.format(note))

    # A tagged copy of a linked SMDP is listed by its Linked SMDP row; drop
    # its Host SMDP row. An orphan copy (no link row) stays as a host row.
    linked_copy_ids = set(r.existing_id for r in rows
                          if r.Kind == 'Linked SMDP' and r.existing_id is not None)
    rows = [r for r in rows
            if not (r.Kind == 'Host SMDP' and r.existing_id in linked_copy_ids)]

    for inst in unloaded:
        notes.append('skipped unloaded link: {0}'.format(
            getattr(inst, 'Name', 'unloaded link')))
    return (rows, sorted(classifications), notes)


def _child_dp_rows(link_inst, transform, smdp, smdp_name, link_name, levels,
                   existing, source):
    """The DPs a linked SMDP feeds inside its own link, as Fill-style rows.

    A linked SMDP copy carries only the load wired straight to it; a board
    whose load all goes through DPs (podium SMDB-B2 only feeds DB-B2) came
    out at zero. These rows are built under the copy in the same run, so the
    copy's schedule has one line per DP like the source and its total matches.
    The DPs are found by circuit, not by level, so a DP of the neighbouring
    board on the same level (EDB-B2 next to DB-B2) is never picked up.

    Returns (rows, notes). A fed panel that is not a DP, carries no load or
    has no usable carrier family is named in notes and not built.
    """
    rows = []
    notes = []
    seen = set()
    for circuit in elec.get_branch_circuits(smdp):
        for element in elec._safe_circuit_elements(circuit):
            try:
                if not elec._element_feeds_panel(element):
                    continue
            except Exception:
                continue
            key = id_int(element.Id)
            if key in seen:
                continue
            seen.add(key)
            dp_name = elec.get_panel_name(element) or _elem_name(element)
            role = _panel_role(element)
            if role != 'DP':
                notes.append(u'{0} feeds {1} ({2}); only DPs are copied with '
                             u'it'.format(smdp_name, dp_name, role or 'other'))
                continue
            loads, dp_notes = elec.loads_by_classification(
                element, has_carrier=has_carrier_family)
            if not loads:
                notes.append(u'{0} feeds {1}, which carries no circuited load; '
                             u'not copied'.format(smdp_name, dp_name))
                continue
            row = _make_row(link_inst, transform, element, loads, dp_notes,
                            link_name, levels, existing,
                            elec.phase_loads(element),
                            elec.panel_diversity(element), source)
            if row is None:
                notes.append(u'{0} feeds {1}, which has no location to place '
                             u'a stand-in at; not copied'.format(
                                 smdp_name, dp_name))
                continue
            validate_rows([row])
            if row.Severity == STATUS_ERROR:
                notes.append(u'{0} feeds {1}; not copied: {2}'.format(
                    smdp_name, dp_name, row.Status))
                continue
            rows.append(row)
    return (rows, notes)


def _direct_phase_totals(panel):
    """A linked SMDP's phase loads WITHOUT its circuits that only feed panels.

    The copy's carriers carry the direct load alone; the DPs it feeds come
    across as stand-ins with their own phase split. Splitting the direct
    load by the panel's full phase totals would count each DP's phases twice.
    Returns None when the panel reports no per-phase load.
    """
    totals = elec.phase_loads(panel)
    if totals is None:
        return None
    out = dict(totals)
    for circuit in elec.get_branch_circuits(panel):
        elements = elec._safe_circuit_elements(circuit)
        if not elements or not all(elec._element_feeds_panel(e)
                                   for e in elements):
            continue
        for phase in out.keys():
            try:
                out[phase] -= float(getattr(circuit, 'ApparentLoadPhase' + phase))
            except Exception:
                pass
    for phase in out.keys():
        if out[phase] < 0.0:
            out[phase] = 0.0
    return out


def _build_child_dps(row, smdp_copy, workset_id):
    """Build or update the DPs a linked SMDP feeds, under its host copy.

    Runs inside the SMDP row's transaction; each DP gets its own
    SubTransaction so one DP that cannot be copied does not lose the SMDP
    copy or its other DPs. Returns (log lines, built DP panels).
    """
    lines = []
    panels = []
    for child in getattr(row, 'child_rows', None) or []:
        sub = SubTransaction(doc)
        try:
            sub.Start()
            created, msg, dp = build_one(child, smdp_copy, workset_id)
            commit(sub)
            if dp is not None:
                panels.append(dp)
            lines.append(u'{0} > DP {1}: {2}'.format(
                row.PanelName, child.PanelName,
                msg if msg not in ('created', 'updated')
                else ('copied' if created else 'updated')))
        except Exception as ex:
            safe_rollback(sub)
            lines.append(u'FAIL {0} > DP {1}: {2}'.format(
                row.PanelName, child.PanelName, ex))
    return (lines, panels)


def _source_of_standin(panel):
    """The linked panel a tagged stand-in or SMDP copy was made from, or None.

    Tags: OA_PANEL_BRIDGE|<link inst>|<dp> and OA_PANEL_BRIDGE|SMDP|<link inst>|<panel>.
    """
    parts = _comments(panel).split('|')
    if not parts or parts[0] != COMMENTS_TAG:
        return None
    try:
        if len(parts) == 3:
            inst_id, src_id = int(parts[1]), int(parts[2])
        elif len(parts) == 4 and parts[1] == 'SMDP':
            inst_id, src_id = int(parts[2]), int(parts[3])
        else:
            return None
        inst = doc.GetElement(make_id(inst_id))
        link_doc = inst.GetLinkDocument() if inst is not None else None
        return link_doc.GetElement(make_id(src_id)) if link_doc else None
    except Exception:
        return None


def compare_with_source(panels):
    """Print every built panel's numbers against the linked panel it copies.

    Connected load, estimated demand and the load on each phase, copy /
    source, as Revit computes them on each side -- the same figures the two
    panel schedules print. A cell off by more than 0.01 kVA and 0.5 % is
    marked. Returns the number of panels with a difference.
    """
    seen = set()
    rows = []
    bad = 0
    _regen()
    for panel in panels:
        if panel is None or id_int(panel.Id) in seen:
            continue
        seen.add(id_int(panel.Id))
        source = _source_of_standin(panel)
        if source is None:
            continue
        pairs = [
            ('Connected', _read_double(panel, 'RBS_ELEC_PANEL_TOTALLOAD_PARAM'),
             _read_double(source, 'RBS_ELEC_PANEL_TOTALLOAD_PARAM')),
            ('Est. demand', _read_double(panel, 'RBS_ELEC_PANEL_TOTALESTLOAD_PARAM'),
             _read_double(source, 'RBS_ELEC_PANEL_TOTALESTLOAD_PARAM')),
        ]
        got_phases = elec.phase_loads(panel) or {}
        src_phases = elec.phase_loads(source) or {}
        for phase in ('A', 'B', 'C'):
            if phase in got_phases or phase in src_phases:
                pairs.append(('Phase ' + phase, got_phases.get(phase),
                              src_phases.get(phase)))
        cells = []
        off = False
        for _label, got, want in pairs:
            if got is None or want is None:
                cells.append('n/a')
                continue
            differs = abs(got - want) > max(
                _va_internal(10.0), abs(want) * 0.005)
            off = off or differs
            cells.append('{0}{1} / {2}{3}'.format(
                '**' if differs else '',
                elec.format_apparent(doc, got),
                elec.format_apparent(doc, want),
                '**' if differs else ''))
        if off:
            bad += 1
        rows.append((_panel_name(panel), cells, off))
    if not rows:
        return 0
    output.print_md('### Compare with source (copy / source)')
    header = ['Panel', 'Connected', 'Est. demand', 'Phase A', 'Phase B',
              'Phase C', 'Result']
    lines = ['| ' + ' | '.join(header) + ' |',
             '|' + '---|' * len(header)]
    for name, cells, off in sorted(rows, key=lambda r: r[0]):
        cells = (cells + ['n/a'] * 5)[:5]
        lines.append(u'| {0} | {1} | {2} |'.format(
            name, ' | '.join(cells), '**DIFF**' if off else 'OK'))
    output.print_md('\n'.join(lines))
    output.print_md('{0} of {1} panel(s) match their source{2}'.format(
        len(rows) - bad, len(rows),
        '; differences are in bold.' if bad else '.'))
    return bad


def _va_internal(va):
    """VA -> Revit internal apparent-power units."""
    return UnitUtils.ConvertToInternalUnits(va, UnitTypeId.VoltAmperes)


def _panel_name(element):
    return elec.get_panel_name(element) or _elem_name(element)


def _feeder_board(panel):
    """The board whose circuit feeds this panel, or None."""
    if panel is None:
        return None
    feeder = elec.feeder_circuit(panel)
    try:
        return feeder.BaseEquipment if feeder is not None else None
    except Exception:
        return None


# =============================================================================
# BOARD CAPACITY  (estimated before anything is built)
# =============================================================================

def _occupied_slots(panel):
    """One slot list per circuit the board feeds (ElectricalSystem.SlotIndex)."""
    out = []
    for circuit in elec.get_branch_circuits(panel):
        slots = []
        try:
            slots = parse_slots(circuit.SlotIndex)
        except Exception:
            pass
        if not slots:
            try:
                start = int(circuit.StartSlot)
                slots = [start + 2 * k for k in range(int(circuit.PolesNumber))]
            except Exception:
                slots = []
        out.append(slots)
    return out


def _panel_feeder_poles(panel, owner_doc=None):
    """Poles of the circuit that feeds (or would feed) this panel.

    An existing feeder answers directly. Otherwise the panel's distribution
    system decides: three-phase = 3 poles, single-phase = wires - 1. Falls
    back to 3, the usual DP feeder.
    """
    feeder = elec.feeder_circuit(panel) if owner_doc is None else None
    if feeder is not None:
        try:
            return int(feeder.PolesNumber)
        except Exception:
            pass
    try:
        ds = (owner_doc or doc).GetElement(elec.get_distribution_system_id(panel))
        if 'three' in str(ds.ElectricalPhase).lower():
            return 3
        return max(1, int(ds.NumWires) - 1)
    except Exception:
        return 3


def _new_carrier_count(row, existing_panel):
    """How many single-pole carriers the build will add to this stand-in."""
    have = _carriers_of(existing_panel) if existing_panel is not None else {}
    per = CARRIERS_PER_CLASSIFICATION if row.phase_totals else 1
    count = 0
    for classification, value in row.loads_internal.items():
        if value > 0 and has_carrier_family(classification) \
                and not have.get(classification):
            count += per
    return count


def _source_panel(row):
    try:
        link_inst = doc.GetElement(make_id(row.link_instance_id))
        link_doc = link_inst.GetLinkDocument() if link_inst else None
        if link_doc is None:
            return (None, None)
        return (link_doc.GetElement(make_id(row.linked_dp_id)), link_doc)
    except Exception:
        return (None, None)


def _board_label(panel):
    name = _panel_name(panel)
    parts = _comments(panel).split('|')
    if len(parts) == 4 and parts[1] == 'SMDP':
        return u'{0} copy'.format(name)
    return name


def estimate_capacity(rows, target):
    """Warning lines for every board the selected rows will not fit on.

    Boards: the target (one feeder per new or moved child panel) and each
    child panel itself (one pole per new carrier). Pole counts are compared
    with the board's declared max poles minus the poles its circuits already
    use, and multi-pole feeders must also find free slots side by side.
    """
    boards = []
    target_demands = []
    for row in rows:
        child = (doc.GetElement(make_id(row.existing_id))
                 if row.existing_id is not None else None)
        source, link_doc = _source_panel(row)
        if child is None:
            if source is not None:
                target_demands.append(_panel_feeder_poles(source, link_doc))
            else:
                target_demands.append(3)
            child_slots = (elec.get_max_slots(source)
                           if source is not None else None)
            child_occupied = []
        else:
            board = _feeder_board(child)
            if board is None or id_int(board.Id) != id_int(target.Id):
                target_demands.append(_panel_feeder_poles(child))
            child_slots = elec.get_max_slots(child)
            child_occupied = _occupied_slots(child)
        carriers = _new_carrier_count(row, child)
        if carriers:
            boards.append((u'{0} stand-in'.format(row.PanelName), child_slots,
                           child_occupied, [1] * carriers))
    boards.insert(0, (_board_label(target), elec.get_max_slots(target),
                      _occupied_slots(target), target_demands))

    warnings = []
    for label, max_slots, occupied, demands in boards:
        if not demands or not max_slots:
            continue
        fit = slot_fit(max_slots, occupied, demands)
        if fit['fits']:
            continue
        line = u'{0}: needs {1} more poles, {2} free'.format(
            label, fit['needed'], fit['free'])
        if fit['needed'] <= fit['free']:
            line += (u'; no free slots side by side for {0} x {1}-pole '
                     u'circuit(s)'.format(len(fit['unplaced']),
                                          max(fit['unplaced'])))
        warnings.append(line)
    return warnings


def _is_nested_overlay_link(instance):
    """True only for an Overlay link nested inside another link.

    A top-level Overlay link is fully loaded in the host -- Overlay only
    stops a link from travelling on when THIS file is linked elsewhere -- so
    it must be scanned. A federated model usually attaches its links as
    Overlay; skipping them left Connect with no linked SMDP to copy (live:
    the podium electrical link's 19 SMDPs were never offered). Same rule as
    bainona.links (nested and overlay).
    """
    try:
        link_type = doc.GetElement(instance.GetTypeId())
        value = getattr(link_type, 'AttachmentType', None)
        nested = bool(getattr(link_type, 'IsNestedLink', False))
        return nested and value is not None and 'overlay' in str(value).lower()
    except Exception:
        return False


def _read_double(element, bip_name):
    try:
        bip = getattr(BuiltInParameter, bip_name)
        param = element.get_Parameter(bip)
        return float(param.AsDouble()) if param is not None else None
    except Exception:
        return None


def _carrier_total(carriers):
    total = 0.0
    for group in carriers.values():
        for carrier in group:
            try:
                total += elec._connector_apparent_load(carrier) or 0.0
            except Exception:
                pass
    return total


def _verify_linked_smdp_copy(row, panel, target_mdp):
    problems = []
    if panel is None:
        return ['copy is missing after build']
    if not elec.has_distribution_system(panel):
        problems.append('distribution system is not set')
    feeder = elec.feeder_circuit(panel)
    try:
        base = feeder.BaseEquipment if feeder is not None else None
    except Exception:
        base = None
    if base is None or id_int(base.Id) != id_int(target_mdp.Id):
        problems.append('feeder BaseEquipment is not the selected MDP')
    own_carriers = _carriers_of(panel)
    got_direct = _carrier_total(own_carriers)
    wanted_direct = sum(row.loads_internal.values())
    if abs(got_direct - wanted_direct) > max(0.05, wanted_direct * VERIFY_TOLERANCE):
        problems.append('direct carriers: expected {0}, got {1}'.format(
            elec.format_apparent(doc, wanted_direct),
            elec.format_apparent(doc, got_direct)))
    for classification, wanted in row.loads_internal.items():
        if wanted <= 0:
            continue
        got = _carrier_total({classification: own_carriers.get(classification, [])})
        if abs(got - wanted) > max(0.05, wanted * VERIFY_TOLERANCE):
            problems.append('{0} carriers: expected {1}, got {2}'.format(
                classification, elec.format_apparent(doc, wanted),
                elec.format_apparent(doc, got)))
    link_inst = doc.GetElement(make_id(row.link_instance_id))
    link_doc = link_inst.GetLinkDocument() if link_inst is not None else None
    source = link_doc.GetElement(make_id(row.linked_dp_id)) if link_doc else None
    total = _read_double(panel, 'RBS_ELEC_PANEL_TOTALLOAD_PARAM')
    if total is None:
        problems.append('panel Total Load could not be read')
    else:
        # The link may have panel-feeding circuits whose DPs have not yet
        # been bridged. Compare the copy's total to its direct carrier load;
        # once DPs are bridged, Revit's own connected total includes them.
        child_total = sum(
            elec.circuit_apparent_load(circuit)
            for circuit in elec.get_branch_circuits(panel)
            if any(elec._element_feeds_panel(e)
                   for e in elec._safe_circuit_elements(circuit)))
        expected_total = wanted_direct + child_total
        if abs(total - expected_total) > max(0.05, expected_total * VERIFY_TOLERANCE):
            problems.append('total connected load differs from direct carriers')
    phases = elec.phase_loads(panel)
    if phases is None:
        problems.append('panel phase loads could not be read')
    elif source is not None and not row.notes:
        # Any note (feeding circuit, Space circuit, unread part) means the
        # copy deliberately carries less than the source; skip the check.
        wanted_phases = elec.phase_loads(source)
        if wanted_phases:
            for phase, wanted in wanted_phases.items():
                got = phases.get(phase, 0.0)
                if abs(got - wanted) > max(0.05, wanted * VERIFY_TOLERANCE):
                    output.print_md(
                        '&nbsp;&nbsp;&nbsp;WARN {0}: phase {1} differs from '
                        'linked SMDP: expected {2}, panel reports {3}'.format(
                            row.PanelName, phase,
                            elec.format_apparent(doc, wanted),
                            elec.format_apparent(doc, got)))
    return problems


def collect_workset_choices():
    """User worksets, with an offer to create the default one if absent.

    Putting the stand-ins on their own workset is what lets the whole set be
    hidden in one click and kept out of schedules -- which matters because a
    schedule with "Include elements in links" ticked would otherwise see both
    the linked DPs and the stand-ins.
    """
    if not doc.IsWorkshared:
        return []
    existing = get_user_worksets(doc, output)
    out = []
    for name in sorted(existing.keys()):
        out.append(WorksetChoice(existing[name].IntegerValue, name))  # workset id

    if DEFAULT_WORKSET_NAME in existing:
        for index, choice in enumerate(out):
            if choice.Name == DEFAULT_WORKSET_NAME:
                out.insert(0, out.pop(index))
                break
    else:
        out.insert(0, WorksetChoice(None, DEFAULT_WORKSET_NAME,
                                    create_name=DEFAULT_WORKSET_NAME))
    return out


def ensure_workset(choice):
    """Create the chosen workset if it does not exist. Returns its id int."""
    if choice is None:
        return None
    if not choice.CreateName:
        return choice.Id

    created = {'id': None}
    t = Transaction(doc, 'Panel Load Bridge -- create workset')
    _quiet(t)
    try:
        t.Start()
        ws = Workset.Create(doc, choice.CreateName)
        created['id'] = ws.Id.IntegerValue  # workset id
        commit(t)
    except Exception as ex:
        safe_rollback(t)
        output.print_md('&nbsp;&nbsp;&nbsp;[WARN] Could not create workset '
                        '"{0}": {1}'.format(choice.CreateName, ex))
        if isinstance(ex, CommitFailed):
            raise
        return None
    return created['id']


def _set_workset(elem, workset_id):
    """Move one element onto the chosen workset. Best-effort."""
    if workset_id is None:
        return
    try:
        p = elem.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
        if p is not None and not p.IsReadOnly:
            p.Set(workset_id)
    except Exception:
        pass


def collect_existing_standins():
    """Index legacy DP and new SMDP stand-ins by source identity."""
    found = {}
    for equip in elec.collect_electrical_equipment(doc):
        tag = _comments(equip)
        if not tag.startswith(COMMENTS_TAG):
            continue
        parts = tag.split('|')
        try:
            if len(parts) == 3:  # T7 DP tag
                key = (int(parts[1]), int(parts[2]))
            elif len(parts) == 4 and parts[1] == 'SMDP':
                key = ('SMDP', int(parts[2]), int(parts[3]))
            else:
                continue
        except ValueError:
            continue
        found[key] = equip
    return found


# =============================================================================
# LINK SCANNING  (scoped to the chosen board's level)
# =============================================================================

def scan_links(smdb_choice, levels, existing):
    """Read every linked DP on this board's level.

    Reads once per link TYPE rather than per placement: one apartment file
    placed forty times is one document sweep, not forty.

    Every panel that is found but NOT offered is reported. This tool is
    level-scoped, so a DP sitting on another level is dropped on purpose --
    but dropping it silently makes "my link is not in the list" impossible to
    explain without reading the source, and a link inserted origin-to-origin
    rather than by shared coordinates lands on the wrong level in exactly
    this way.
    """
    grouped, unloaded = get_loaded_link_instances_by_type(doc)

    rows = []
    classifications = set()
    notes = []
    target_level = smdb_choice.LevelId
    nested_by_id = {}
    try:
        placements, placement_notes = collect_nested_placements(doc)
        for placement in placements:
            nested_by_id[int(placement.leaf_id)] = placement
    except Exception as ex:
        notes.append(u'Nested link ancestry unavailable; Source shows only '
                     u'the link instance name ({0}).'.format(ex))

    for type_id, instances in grouped.items():
        link_doc = None
        for inst in instances:
            try:
                link_doc = inst.GetLinkDocument()
            except Exception:
                link_doc = None
            if link_doc is not None:
                break
        if link_doc is None:
            continue

        try:
            link_name = link_doc.Title
        except Exception:
            link_name = 'link {0}'.format(type_id)

        excluded = set()

        # Read the panels ONCE for this link file.
        panels = []
        panel_count = 0
        skipped_roles = {'SMDP': 0, 'MDP': 0, 'other': 0}
        for equip in elec.collect_electrical_equipment(link_doc):
            if not elec.is_panel(equip):
                continue
            panel_count += 1
            role = _panel_role(equip)
            if role != 'DP':
                key = role if role in ('SMDP', 'MDP') else 'other'
                skipped_roles[key] += 1
                continue
            loads, panel_notes = elec.loads_by_classification(
                equip, has_carrier=has_carrier_family)
            if not loads:
                excluded.add('{0}: "{1}" carries no circuited load'.format(
                    link_name, elec.get_panel_name(equip)
                    or _elem_name(equip)))
                continue
            phase_totals = elec.phase_loads(equip)
            diversity = elec.panel_diversity(equip)
            panels.append((equip, loads, panel_notes, phase_totals,
                           diversity))

        skipped_total = sum(skipped_roles.values())
        if skipped_total:
            excluded.add(
                u'{0}: skipped {1} panel(s) that are not DPs '
                u'(SMDP {2}, MDP {3}, other {4})'.format(
                    link_name, skipped_total, skipped_roles['SMDP'],
                    skipped_roles['MDP'], skipped_roles['other']))

        if not panels:
            if not panel_count:
                excluded.add('{0}: no electrical panels in this link'.format(
                    link_name))
            notes.extend(sorted(excluded))
            continue

        # Then project that reading onto every placement of the file.
        for inst in instances:
            try:
                transform = inst.GetTotalTransform()
            except Exception:
                continue
            source = _source_text(inst, nested_by_id)
            for equip, loads, panel_notes, phases, diversity in panels:
                row = _make_row(inst, transform, equip, loads, panel_notes,
                                link_name, levels, existing, phases,
                                diversity, source)
                if row is None:
                    excluded.add('{0}: "{1}" has no location to place a '
                                 'stand-in at'.format(
                                     link_name,
                                     elec.get_panel_name(equip)
                                     or _elem_name(equip)))
                    continue
                if row.level_id != target_level:
                    excluded.add(
                        '{0}: "{1}" sits on level "{2}" (at {3:.2f} m), not '
                        '"{4}"'.format(
                            link_name, row.DpName, row.LevelName or '?',
                            row.host_point.Z * 0.3048,
                            smdb_choice.LevelName or '?'))
                    continue
                rows.append(row)
                classifications.update(loads.keys())

        notes.extend(sorted(excluded))

    for inst in unloaded:
        try:
            notes.append('skipped unloaded link: {0}'.format(inst.Name))
        except Exception:
            notes.append('skipped an unloaded link')

    return (rows, sorted(classifications), notes)


def _nested_by_id():
    """{leaf link instance id int: NestedPlacement}; empty on failure."""
    out = {}
    try:
        placements, _notes = collect_nested_placements(doc)
        for placement in placements:
            out[int(placement.leaf_id)] = placement
    except Exception:
        pass
    return out


def _source_text(inst, nested_by_id):
    """The Source column text: the instance name, then its parent links."""
    source = _instance_display_name(inst)
    try:
        placement = nested_by_id.get(id_int(inst.Id))
        if placement is not None and placement.hops:
            parent_labels = [hop.label for hop in placement.hops[:-1]]
            parent_labels.reverse()
            if parent_labels:
                source = u'{0}  <  {1}'.format(
                    source, u'  <  '.join(parent_labels))
    except Exception:
        pass
    return source


def _smdp_copy_link(panel):
    """The link instance an SMDP copy came from (tag OA_PANEL_BRIDGE|SMDP|<inst>|<panel>), or None."""
    parts = _comments(panel).split('|')
    if len(parts) != 4 or parts[1] != 'SMDP':
        return None
    try:
        return doc.GetElement(make_id(int(parts[2])))
    except Exception:
        return None


def _make_row(link_inst, transform, linked_dp, loads, panel_notes, link_name,
              levels, existing, phase_totals, diversity, source=''):
    pt = _location_point(linked_dp)
    if pt is None:
        return None
    host_pt = transform.OfPoint(pt)

    lvl = _host_level(host_pt.Z, levels)
    level_id = id_int(lvl.Id) if lvl is not None \
        else INVALID_INT
    level_name = _elem_name(lvl) if lvl is not None else ''

    display = {}
    for name, value in loads.items():
        display[name] = elec.format_apparent(doc, value)

    key = (id_int(link_inst.Id), id_int(linked_dp.Id))
    existing_elem = existing.get(key)

    row = BridgeRow(
        link_name=link_name,
        link_instance_id=id_int(link_inst.Id),
        linked_dp_id=id_int(linked_dp.Id),
        dp_name=elec.get_panel_name(linked_dp) or _elem_name(linked_dp),
        level_id=level_id,
        level_name=level_name,
        loads_internal=loads,
        load_display=display,
        notes=panel_notes,
        existing_id=(id_int(existing_elem.Id)
                     if existing_elem is not None else None),
        phase_totals=phase_totals,
        diversity=diversity,
        source=source,
    )
    row.host_point = host_pt
    return row


# =============================================================================
# PRE-FLIGHT VALIDATION
# =============================================================================

def family_name(classification):
    return FAMILY_PREFIX + classification


def family_path(classification):
    return os.path.join(FAMILY_DIR, family_name(classification) + '.rfa')


def has_carrier_family(classification):
    return os.path.isfile(family_path(classification))


def validate_rows(rows, target_choice=None):
    """Annotate every row with a Status / Severity before anything is built.

    A stand-in that already exists but is fed by ANOTHER board starts
    unticked: ticking it moves its feeder to the target (as Connect mode does
    for host SMDPs), so the move is always a deliberate choice.

    A classification with load but no carrier family file is a warning, not
    an error: the rest of the panel can still be built, and the dropped load
    is named so it cannot be mistaken for a complete result. Only a DP with
    no usable family at all is an error.
    """
    for r in rows:
        problems = []
        severity = STATUS_OK

        loaded = [c for c, v in r.loads_internal.items() if v > 0]
        missing = sorted(c for c in loaded
                         if not has_carrier_family(c))
        if missing and len(missing) == len(loaded):
            problems.append(
                'no carrier family file for {0} (families/{1}<NAME>.rfa)'
                .format(', '.join(missing), FAMILY_PREFIX))
            severity = STATUS_ERROR
        elif missing:
            problems.append(
                'no carrier family file for {0} -- that load will be '
                'dropped'.format(', '.join(missing)))
            severity = STATUS_WARN
        elif not loaded:
            problems.append('this DP carries no load to place')
            severity = STATUS_ERROR

        if r.notes:
            problems.extend(r.notes)
            if severity != STATUS_ERROR:
                severity = STATUS_WARN

        r.move_from = None
        if r.existing_id is not None:
            board = _feeder_board(doc.GetElement(make_id(r.existing_id)))
            if (board is not None and target_choice is not None
                    and id_int(board.Id) != target_choice.Id):
                r.move_from = _panel_name(board)
                problems.append(
                    u'exists on {0} -- ticking moves it to {1}'.format(
                        r.move_from, target_choice.Name))
                r.IsSelected = False
            else:
                problems.append('exists -- will be updated in place')

        r.Severity = severity
        r.Status = u'; '.join(problems) if problems else u'ready'


# =============================================================================
# BUILD
# =============================================================================

def _ensure_carriers_placed(dp_elem, row, workset_id, existing_carriers=None):
    """Ensure carriers exist and are circuited for each source classification.

    For a new panel, places all carriers fresh. For an update, keeps existing
    carriers and places new ones only for source classifications that lack them
    (PLB-4).

    Returns (carriers_dict, new_ordered, skipped, voltage_problem).
    """
    carriers = dict(existing_carriers) if existing_carriers else {}
    per_classification = (CARRIERS_PER_CLASSIFICATION
                          if row.phase_totals else 1)
    level = doc.GetElement(make_id(row.level_id))
    if level is None:
        try:
            level_id = dp_elem.LevelId
            if id_int(level_id) != INVALID_INT:
                level = doc.GetElement(level_id)
        except Exception:
            level = None
    if level is None:
        point = _location_point(dp_elem)
        if point is None:
            point = getattr(row, 'host_point', None)
        if point is not None:
            level = _host_level(point.Z, get_all_levels(doc))
    if level is None:
        raise Exception('the level this DP sits on could not be resolved')
    voltage = _dp_ground_voltage_internal(dp_elem)
    voltage_problem = None
    new_ordered = []
    skipped = []
    base_offset = sum(len(g) for g in carriers.values())
    offset = base_offset
    carrier_groups = []
    for classification in sorted(row.loads_internal.keys()):
        if row.loads_internal[classification] <= 0:
            continue
        if carriers.get(classification):
            continue
        symbol, why = ensure_carrier_family(classification)
        if symbol is None:
            skipped.append('{0} ({1})'.format(classification, why))
            continue
        carrier_groups.append((classification, [symbol] * per_classification))

    # Revit assigns the next free circuit slot as each carrier is circuited.
    # Interleaving classifications makes each one span phases even when slots
    # are allocated in phase pairs (A A B B C C). Existing carriers are never
    # included here, so update runs leave them where they already landed.
    for classification, _index, symbol in round_robin_order(carrier_groups):
        offset += 1
        point = row.host_point.Add(
            XYZ(CARRIER_SPACING_FT * offset, 0, 0))
        carrier = doc.Create.NewFamilyInstance(
            point, symbol, level, StructuralType.NonStructural)
        _set_workset(carrier, workset_id)
        if voltage is not None:
            ok, reason = _raw_set(carrier, VOLTAGE_PARAM, voltage)
            if not ok and voltage_problem is None:
                voltage_problem = (
                    'carrier voltage not set ({0}); circuits keep the '
                    "family's default voltage".format(reason))
        carriers.setdefault(classification, []).append(carrier)
        new_ordered.append(carrier)

    if new_ordered:
        doc.Regenerate()
        _circuit_carriers(dp_elem, new_ordered)
        doc.Regenerate()

    return (carriers, new_ordered, skipped, voltage_problem)


def build_one(row, target_smdb, workset_id):
    """Create or update one stand-in DP. Assumes an open transaction.

    Returns (created_bool, message, panel_element). Raises on a failure
    worth aborting for.
    """
    if row.existing_id is not None:
        existing = doc.GetElement(make_id(row.existing_id))
        if existing is not None:
            tag_err = _tag(existing, row)
            if tag_err:
                raise Exception(tag_err)
            ws_param = existing.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
            panel_workset_id = (ws_param.AsInteger()
                                if (ws_param and not ws_param.IsReadOnly)
                                else workset_id)
            existing_carriers = _carriers_of(existing)
            carriers, new_ordered, skipped, voltage_problem = (
                _ensure_carriers_placed(
                    existing, row, panel_workset_id,
                    existing_carriers=existing_carriers))
            problems = _write_loads(existing, row, carriers)
            problems.extend(_write_diversity(existing, row, carriers))
            name_problem = _write_name(existing, row)
            if name_problem:
                problems.append(name_problem)
            if voltage_problem:
                problems.append(voltage_problem)
            for item in skipped:
                problems.append(
                    'load dropped, no carrier family for {0}'.format(item))
            # Only a ticked row reaches here, so a stand-in fed by another
            # board was deliberately chosen to move (validate_rows left it
            # unticked). After the carrier update, like Connect mode.
            feeder_result = _circuit_to_panel(existing, target_smdb,
                                              allow_move=True)
            if feeder_result != 'already connected':
                problems.append(feeder_result)
            return (False, '; '.join(problems) if problems else 'updated',
                    existing)

    link_inst = doc.GetElement(make_id(row.link_instance_id))
    if link_inst is None:
        raise Exception('link instance no longer in the model')
    link_doc = link_inst.GetLinkDocument()
    if link_doc is None:
        raise Exception('link is no longer loaded')
    transform = link_inst.GetTotalTransform()
    opts = _copy_options()

    # --- the DP itself -------------------------------------------------
    new_dp = _copy_one(link_doc, row.linked_dp_id, transform, opts,
                       want_equipment=True)
    if new_dp is None:
        raise Exception('could not copy the DP out of the link')

    tag_err = _tag(new_dp, row)
    if tag_err:
        raise Exception(tag_err)
    name_problem = _write_name(new_dp, row)
    _set_workset(new_dp, workset_id)

    ds_problem = _apply_distribution_system(link_doc, row.linked_dp_id, new_dp)
    if ds_problem:
        raise Exception(
            '{0}. Revit refuses every circuit on a panel with no '
            'distribution system, so nothing was wired.'.format(ds_problem))

    carriers, ordered, skipped, voltage_problem = _ensure_carriers_placed(
        new_dp, row, workset_id, existing_carriers=None)

    if not carriers:
        raise Exception('no carrier families could be placed: {0}'.format(
            '; '.join(skipped) if skipped else 'this DP carries no load'))

    problems = _write_loads(new_dp, row, carriers)
    problems.extend(_write_diversity(new_dp, row, carriers))
    if name_problem:
        problems.append(name_problem)
    if voltage_problem:
        problems.append(voltage_problem)
    for item in skipped:
        problems.append('load dropped, no carrier family for {0}'.format(item))
    _circuit_feeder(new_dp, target_smdb)

    if problems:
        return (True, '; '.join(problems), new_dp)
    return (True, 'created', new_dp)


def build_linked_smdp(row, target_mdp, workset_id):
    """Copy or update one linked SMDP and connect it to the chosen MDP."""
    panel = (doc.GetElement(make_id(row.existing_id))
             if row.existing_id is not None else None)
    created = panel is None
    if panel is None:
        link_inst = doc.GetElement(make_id(row.link_instance_id))
        if link_inst is None:
            raise Exception('linked SMDP source placement no longer exists')
        link_doc = link_inst.GetLinkDocument()
        if link_doc is None:
            raise Exception('linked SMDP source is no longer loaded')
        panel = _copy_one(link_doc, row.linked_dp_id,
                          link_inst.GetTotalTransform(), _copy_options(), True)
        if panel is None:
            raise Exception('could not copy the linked SMDP')
        _set_workset(panel, workset_id)
        tag_error = _tag(panel, row)
        if tag_error:
            raise Exception(tag_error)
        ds_problem = _apply_distribution_system(
            link_doc, row.linked_dp_id, panel)
        if ds_problem:
            raise Exception('could not set copied SMDP distribution system: '
                            '{0}'.format(ds_problem))
        _regen()

    name_problem = _write_name(panel, row)
    if name_problem:
        raise Exception('could not preserve linked SMDP panel name: {0}'.format(
            name_problem))

    # Carriers are placed beside the host copy (new or updated), as build_one
    # places them beside the stand-in DP.
    row.host_point = _location_point(panel)
    if row.host_point is None:
        raise Exception('the host SMDP copy has no location point to place '
                        'carriers at')
    carriers, ordered, skipped, voltage_problem = _ensure_carriers_placed(
        panel, row, workset_id, existing_carriers=_carriers_of(panel))
    problems = _write_loads(panel, row, carriers) if carriers else []
    if carriers:
        problems.extend(_write_diversity(panel, row, carriers))
    if voltage_problem:
        problems.append(voltage_problem)
    for item in skipped:
        problems.append('direct load dropped, no carrier family for {0}'.format(item))
    feeder_result = _circuit_to_panel(panel, target_mdp,
                                      allow_move=bool(row.IsSelected))
    if problems:
        raise Exception('; '.join(problems))
    return (created, feeder_result, panel)


def _host_symbol_like(link_doc, source_id_int):
    """The host's own type with the linked element's family and type name.

    Returns (host_symbol, family_name, type_name, differences);
    host_symbol is None when the host has no such type, and differences
    lists the type numbers that disagree (see _type_number_differences).
    Must be read BEFORE the copy: afterwards a renamed copy of the family
    sits beside the original.
    """
    try:
        src = link_doc.GetElement(make_id(source_id_int))
        src_type = link_doc.GetElement(src.GetTypeId()) if src is not None else None
        fam_name = src_type.FamilyName if src_type is not None else None
        type_name = Element.Name.GetValue(src_type) if src_type is not None else None
        cat_id = src.Category.Id if src.Category is not None else None
    except Exception:
        return (None, None, None, [])
    if not fam_name or not type_name:
        return (None, fam_name, type_name, [])
    for sym in FilteredElementCollector(doc).OfClass(FamilySymbol):
        try:
            if (sym.FamilyName == fam_name and
                    Element.Name.GetValue(sym) == type_name and
                    (cat_id is None or (sym.Category is not None and
                                        sym.Category.Id == cat_id))):
                return (sym, fam_name, type_name,
                        _type_number_differences(src_type, sym))
        except Exception:
            continue
    return (None, fam_name, type_name, [])


def _type_numbers(elem_type):
    numbers = {}
    for p in elem_type.Parameters:
        try:
            if id_int(p.Id) == int(BuiltInParameter.ELEM_PARTITION_PARAM):
                continue  # the workset differs file to file and means nothing here
            if p.StorageType == StorageType.Double:
                numbers[p.Definition.Name] = p.AsDouble()
            elif p.StorageType == StorageType.Integer:
                numbers[p.Definition.Name] = p.AsInteger()
        except Exception:
            continue
    return numbers


def _type_number_differences(link_type, host_type):
    """Names of the type numbers (voltage, breakers, poles, sizes) that differ.

    Same family and type name is not enough: the FDM model's own
    "06 WAY SMDB" is 415 V while the podium link's is 400 V, and switching
    the copy to it made Revit refuse the 400 V MDP feeder. Only parameters
    both types have are compared, since each file binds its own project
    parameters; text and element-id parameters are ignored.
    """
    a = _type_numbers(link_type)
    b = _type_numbers(host_type)
    diffs = []
    for name in sorted(a):
        if name in b and abs(float(a[name]) - float(b[name])) > 1e-6:
            diffs.append(name)
    return diffs


def _family_in_use(family):
    for sid in family.GetFamilySymbolIds():
        if FilteredElementCollector(doc).WherePasses(
                FamilyInstanceFilter(doc, sid)).GetElementCount() > 0:
            return True
    return False


def _use_host_type(elem, host_sym, fam_name, type_name, differences):
    """Put a fresh copy on the host's own type when Revit renamed the family.

    A board family edited in the linked file differs from the host's family
    of the same name, so CopyElements renames the incoming one ("IBA_DB" ->
    "IBA_DB1", type "DB-EP" -> "DB-EP 2"). The UseDestinationTypes handler
    never sees it: Revit only offers same-named TYPES of the SAME family. So
    the copy is switched to the host's type here, before any circuit or
    distribution system touches it, and the renamed family is deleted once
    nothing uses it. The board's loads live on the carriers, not on its
    family, so the switch changes no load. A host type whose numbers differ
    (another voltage, breaker count or size) is a genuinely different board,
    so the link's own family is kept and the run says so.
    """
    if host_sym is None or elem is None:
        return
    try:
        if elem.GetTypeId() == host_sym.Id:
            return
        if differences:
            output.print_md(
                u'&nbsp;&nbsp;&nbsp;kept the link\'s own "{0} : {1}": the model\'s '
                u'type of that name differs in {2}'.format(
                    fam_name, type_name, ', '.join(differences[:6])))
            return
        incoming = doc.GetElement(elem.GetTypeId())
        incoming_family = getattr(incoming, 'Family', None)
        elem.ChangeTypeId(host_sym.Id)
        _regen()
    except Exception as ex:
        output.print_md(
            u'&nbsp;&nbsp;&nbsp;[WARN] kept the link\'s copy of "{0} : {1}" '
            u'(could not switch to the model\'s own: {2})'.format(
                fam_name, type_name, ex))
        return
    removed = ''
    try:
        if (incoming_family is not None and
                incoming_family.Id != host_sym.Family.Id and
                not _family_in_use(incoming_family)):
            removed_name = _elem_name(incoming_family)
            doc.Delete(incoming_family.Id)
            removed = u'; removed the renamed copy "{0}"'.format(removed_name)
    except Exception as ex:
        removed = u'; the renamed copy could not be removed ({0})'.format(ex)
    output.print_md(
        u'&nbsp;&nbsp;&nbsp;used the model\'s own "{0} : {1}"{2}'.format(
            fam_name, type_name, removed))


def _copy_one(link_doc, source_id_int, transform, opts, want_equipment):
    """Copy a single element out of a linked document into the host.

    Returns the copied element, or None. A copy can bring dependents along,
    so the result is filtered by category rather than assumed to be one id.
    The copy is put on the host's own family type when one with the same
    family and type name exists (see _use_host_type).
    """
    host_sym, fam_name, type_name, differences = _host_symbol_like(
        link_doc, source_id_int)
    ids = List[ElementId]()
    ids.Add(make_id(source_id_int))
    try:
        copied = ElementTransformUtils.CopyElements(
            link_doc, ids, doc, transform, opts)
        _regen()
    except Exception as ex:
        raise Exception('copy out of the link failed: {0}'.format(ex))

    chosen = None
    fallback = None
    for eid in copied:
        elem = doc.GetElement(eid)
        if elem is None:
            continue
        is_equip = elec.is_electrical_equipment(elem)
        if is_equip == want_equipment:
            chosen = elem
            break
        if fallback is None:
            fallback = elem
    chosen = chosen if chosen is not None else fallback
    if want_equipment and chosen is not None:
        _use_host_type(chosen, host_sym, fam_name, type_name, differences)
    return chosen


def _ensure_distribution_system(link_doc, linked_dp):
    """Bring the linked DP's own distribution system into the host.

    Returns (element, problem).

    Identified by ElementId inside the link, never by name. Name matching
    failed here twice: DistributionSysType names read back EMPTY through
    every Element.Name route, so a by-name search silently matched nothing
    even with six systems sitting in the link. The DP already points at the
    exact element, so ask it rather than go looking.

    CopyElements is called unconditionally. With the UseDestinationTypes
    handler an already-present system resolves to the host's existing one,
    so this both imports a missing system and finds an existing one, in a
    single call and with no string comparison anywhere.
    """
    ds_id = elec.get_distribution_system_id(linked_dp)
    if ds_id is None or ds_id == ElementId.InvalidElementId:
        return (None, 'the DP has no distribution system in the link either')

    try:
        ids = List[ElementId]()
        ids.Add(ds_id)
        copied = ElementTransformUtils.CopyElements(
            link_doc, ids, doc, Transform.Identity, _copy_options())
        doc.Regenerate()
    except Exception as ex:
        return (None, 'could not bring the distribution system across from '
                      'the link: {0}'.format(ex))

    for eid in copied:
        elem = doc.GetElement(eid)
        if elem is not None:
            return (elem, None)
    return (None, 'the distribution system did not arrive from the link')


def _apply_distribution_system(link_doc, linked_dp_id, new_dp):
    """Give the copied DP the same distribution system it had in the link.

    Returns a problem string, or None. Every failure path used to return
    silently, which left the panel unset and surfaced later as Revit's
    opaque "the panel and circuit do not match".
    """
    try:
        src = link_doc.GetElement(make_id(linked_dp_id))
    except Exception:
        src = None
    if src is None:
        return 'could not re-read the DP in the link'

    match, problem = _ensure_distribution_system(link_doc, src)
    if match is None:
        return problem

    p = elec.find_distribution_system_param(new_dp)
    if p is None:
        return 'the copied DP has no Distribution System parameter'
    if p.IsReadOnly:
        return "the copied DP's Distribution System is read-only"
    try:
        p.Set(match.Id)
        _regen()
    except Exception as ex:
        return 'could not set the distribution system: {0}'.format(ex)

    # Confirm it actually took. Revit will reject an incompatible system
    # without raising, and an unset panel refuses every circuit later with a
    # message that says nothing about why.
    if not elec.has_distribution_system(new_dp):
        return ('the distribution system would not attach to the copied DP '
                '(voltage or poles incompatible with its connector)')
    return None


def _circuit_carriers(new_dp, carriers):
    """Circuit each carrier to the stand-in DP, once.

    Exactly one circuit per carrier, never one per connector: a device with
    several connectors would put its classification on each of them, and the
    panel would count that load once per connector.
    """
    for carrier in carriers:
        mep = elec.get_mep_model(carrier)
        if mep is None:
            raise Exception('carrier has no MEP model and cannot be circuited')
        connectors = _power_connectors(mep)
        last_err = 'no unused electrical power connectors'
        circuited = False
        for conn in connectors:
            try:
                circuit = ElectricalSystem.Create(
                    conn, conn.ElectricalSystemType)
            except Exception as ex:
                last_err = str(ex)
                continue
            if circuit is None:
                last_err = 'ElectricalSystem.Create returned None'
                continue
            _guard_voltage(circuit)
            try:
                circuit.SelectPanel(new_dp)
                circuited = True
                break
            except Exception as ex:
                raise Exception(
                    'could not connect a carrier to its DP: {0} [{1}]'.format(
                        ex, _describe(new_dp, carrier, circuit)))
        if not circuited:
            raise Exception(
                'a carrier could not be circuited to the stand-in DP: {0}'
                .format(last_err))


def _power_connectors(mep):
    """Unused electrical power connectors only; ignore data/control ports."""
    try:
        connectors = list(mep.ConnectorManager.UnusedConnectors)
    except Exception:
        return []
    out = []
    for conn in connectors:
        try:
            kind = conn.ElectricalSystemType
            if 'power' in str(kind).lower():
                out.append(conn)
        except Exception:
            continue
    return out


def _circuit_to_panel(child, parent, allow_move=True):
    """Ensure child is fed by parent, moving its feeder only when selected."""
    feeder = elec.feeder_circuit(child)
    if feeder is not None:
        try:
            current = feeder.BaseEquipment
        except Exception:
            current = None
        if current is not None and id_int(current.Id) == id_int(parent.Id):
            return 'already connected'
        if current is not None:
            current_name = elec.get_panel_name(current) or _elem_name(current)
            if not allow_move:
                return 'fed by {0}; not moved'.format(current_name)
            try:
                feeder.SelectPanel(parent)
                return 'moved from {0}'.format(current_name)
            except Exception as ex:
                raise Exception('could not move feeder from {0}: {1}'.format(
                    current_name, ex))
    mep = elec.get_mep_model(child)
    if mep is None:
        raise Exception('child panel has no MEP model')
    for conn in _power_connectors(mep):
        try:
            circuit = ElectricalSystem.Create(conn, conn.ElectricalSystemType)
        except Exception:
            continue
        if circuit is None:
            continue
        _guard_voltage(circuit)
        try:
            circuit.SelectPanel(parent)
            return 'connected'
        except Exception as ex:
            raise Exception('could not connect child to parent: {0} [{1}]'
                            .format(ex, _describe(parent, child, circuit)))
    raise Exception('no unused electrical power connector on child panel')


def _circuit_feeder(new_dp, target_smdb):
    """Compatibility wrapper for the existing DP build path."""
    return _circuit_to_panel(new_dp, target_smdb, allow_move=True)


def _guard_voltage(circuit):
    """Abort if a created circuit came out at 0 V.

    REVIT-180706: on Revit 2024.0 / 2024.1, ElectricalSystem.Create() yields
    0 V / 1 pole circuits when the family's Voltage and Poles are INSTANCE
    parameters. Voltage is read-only, so the circuit cannot be repaired --
    and it will fail SelectPanel anyway.
    """
    try:
        voltage = circuit.Voltage
    except Exception:
        return
    if voltage is not None and abs(voltage) < 1e-9:
        raise Exception(
            'circuit was created at 0 V (Revit defect REVIT-180706). '
            'Upgrade to Revit 2024.2 or later, or re-author the family so '
            'Voltage and Number of Poles are TYPE parameters.')


def _describe(new_dp, carrier, circuit):
    """Everything relevant to a "panel and circuit do not match" failure.

    Revit reports every incompatibility -- voltage, poles, distribution
    system, slot exhaustion, panel configuration -- through one opaque
    message, and offers no API to ask which. So when a connection is refused
    we print the numbers on both sides and let the reader see which pair
    disagrees, instead of guessing at it from the outside.
    """
    # new_dp is the BOARD the circuit is being connected to (a stand-in DP
    # for carriers, an SMDP/MDP for a panel feeder); carrier is what is
    # being connected.
    bits = []
    try:
        bits.append('board: {0}'.format(_panel_name(new_dp)))
    except Exception:
        pass
    try:
        ds, located = elec.distribution_system_info(new_dp)
        bits.append('board distribution system: {0}'.format(
            ds if ds else ('(unset)' if located else '(unreadable)')))
    except Exception:
        bits.append('board distribution system: (error reading)')
    try:
        bits.append('connecting: {0}'.format(_elem_name(carrier)))
    except Exception:
        pass
    try:
        bits.append('circuit voltage: {0:.0f} V'.format(
            UnitUtils.ConvertFromInternalUnits(circuit.Voltage,
                                               UnitTypeId.Volts)))
    except Exception:
        bits.append('circuit voltage: (unreadable)')
    try:
        bits.append('circuit poles: {0}'.format(circuit.PolesNumber))
    except Exception:
        bits.append('circuit poles: (unreadable)')
    try:
        bits.append('circuit classification: {0}'.format(
            circuit.LoadClassifications or '(none -- a panel feeder has none)'))
    except Exception:
        bits.append('circuit classification: (unreadable)')
    try:
        slots = elec.get_max_slots(new_dp)
        occupied = _occupied_slots(new_dp)
        used = sum(len(s) for s in occupied)
        bits.append('board poles: {0} declared, {1} used by {2} circuit(s)'
                    .format(slots if slots is not None else '(not reported)',
                            used, len(occupied)))
    except Exception:
        pass
    return ' | '.join(bits)


def _write_name(new_dp, row):
    """Set the stand-in's panel name. Returns a problem string, or None.

    Deliberately does NOT fall back to Mark. An earlier version did, which
    meant that when the panel-name parameter could not be found the tool
    quietly wrote the name into a different field -- the schedule kept
    showing the old name and Mark was overwritten without anyone noticing.
    Reporting the failure is far better than writing somewhere plausible.
    """
    bip = getattr(BuiltInParameter, 'RBS_ELEC_PANEL_NAME', None)
    if bip is not None:
        try:
            p = new_dp.get_Parameter(bip)
            if p is not None and not p.IsReadOnly:
                p.Set(row.PanelName)
                return None
        except Exception:
            pass

    ok, _reason = set_param(new_dp, 'Panel Name', row.PanelName)
    if ok:
        return None

    try:
        for p in new_dp.Parameters:
            try:
                if p.IsReadOnly:
                    continue
                if p.Definition.Name.strip().lower() == 'panel name':
                    p.Set(row.PanelName)
                    return None
            except Exception:
                continue
    except Exception:
        pass

    return 'panel name could not be set (no writable "Panel Name")'


def _write_loads(dp_elem, row, carriers=None):
    """Write each classification's connected load onto its carriers.

    Values stay in Revit internal units end to end -- read internal from the
    link, written internal here -- so the VA conversion factor never enters
    the picture and cannot be applied twice or missed.

    CONNECTED load is written, never post-diversity: the board applies its
    own diversity factors, and pushing an already diversified figure would
    apply diversity twice. The source's diversity travels separately, as the
    carriers' power factor (see _write_diversity).

    `carriers` is {classification: [carrier, ...]}: three per classification
    when the source panel reports a phase balance worth reproducing, one
    otherwise.

    Returns a list of human-readable problems, empty on full success.
    """
    problems = []
    if carriers is None:
        carriers = _carriers_of(dp_elem)

    # PLB-1 (L1): On a re-run, zero out carriers for any classification no longer
    # in the source DP (or whose load dropped to <= 0) and report on this panel.
    for classification in sorted(carriers.keys()):
        if classification not in row.loads_internal or row.loads_internal[classification] <= 0:
            for carrier in carriers[classification]:
                ok, reason = _raw_set(carrier, CARRIER_LOAD_PARAM, 0.0)
                if not ok:
                    problems.append(
                        '{0}: could not zero carrier load ({1})'.format(
                            classification, reason))
            problems.append(
                '{0}: classification no longer in source, carriers zeroed'.format(
                    classification))

    # Prove once per family that its load parameter really moves the panel.
    resolved = set()
    for classification, group in carriers.items():
        if not group:
            continue
        if classification not in row.loads_internal or row.loads_internal[classification] <= 0:
            continue
        problem = _check_load_param(dp_elem, classification, group[0])
        if problem:
            problems.append('{0}: {1}'.format(classification, problem))
            continue
        resolved.add(classification)

    # A classification with no load needs no carrier -- Spare is normally
    # 0 kW, and flagging it on every panel would bury the warnings worth
    # reading.
    for classification, value in row.loads_internal.items():
        if value > 0 and not carriers.get(classification):
            problems.append('no carrier for {0}'.format(classification))

    targets, phase_problem = _phase_targets(dp_elem, row, carriers, resolved)
    if phase_problem:
        problems.append(phase_problem)

    for classification, value in row.loads_internal.items():
        if value <= 0:
            continue
        group = carriers.get(classification) or []
        if not group or classification not in resolved:
            continue
        shares = targets.get(classification)
        written_total = 0.0
        for index, carrier in enumerate(group):
            wanted = shares[index] if shares else (value if index == 0
                                                   else 0.0)
            ok, reason = _raw_set(carrier, CARRIER_LOAD_PARAM, wanted)
            if not ok:
                problems.append('{0}: load not written ({1})'.format(
                    classification, reason))
                break
            written_total += wanted
        else:
            # Check carrier total equals source connected load (PLB-2)
            if abs(written_total - value) > 1e-4:
                problems.append(
                    '{0}: carrier total {1} does not match source {2}'.format(
                        classification,
                        elec.format_apparent(doc, written_total),
                        elec.format_apparent(doc, value)))
    return problems


def _phase_targets(dp_elem, row, carriers, resolved):
    """How much of each classification each of its carriers must take.

    Returns ({classification: [value_for_carrier_0, ...]}, problem).

    A carrier is single-pole, so its whole load lands on ONE phase. With one
    carrier per classification the panel's total came out exactly right and
    its phase balance was nonsense -- 5.1 / 14.1 / 1.3 against a real
    apartment's 7.2 / 5.7 / 7.6, and phase currents to match. Three carriers
    per classification fix that, but only if each one's phase is known, and
    Revit decides that when it circuits them.

    So ask. Every carrier is given a distinct power-of-two value and the
    panel is read ONCE: each phase total decomposes into exactly the values
    sitting on it, which identifies every carrier's phase in a single
    regeneration instead of one per carrier.
    """
    if not row.phase_totals:
        return ({}, None)

    ordered = []
    for classification in sorted(carriers.keys()):
        if classification not in resolved:
            continue
        # PLB-1: Do not probe classifications not in source
        if classification not in row.loads_internal or row.loads_internal[classification] <= 0:
            continue
        for index, carrier in enumerate(carriers[classification]):
            ordered.append((classification, index, carrier))
    if not ordered:
        return ({}, None)

    phase_of, problem = _probe_phases(dp_elem, ordered)
    if problem:
        return ({}, problem)

    # Revit picks each carrier's phase when it circuits it, and on two kinds
    # of board that pick defeats the split: a switchboard puts EVERY
    # single-pole circuit on phase A (R), and a one-column branch board fed
    # three classifications round-robin puts all three carriers of each
    # classification on the same phase. Either way the totals matched and the
    # phase loads did not (live 2026-12-08: SMDB-RETAIL 80/0/0 against the
    # source's 26.7/26.7/26.7). Move the carriers until every classification
    # sits on every loaded phase, then probe again.
    wanted = [p for p in sorted(row.phase_totals.keys())
              if (row.phase_totals.get(p) or 0.0) > 0.0]
    # Reported, not returned: a returned problem fails a linked SMDP row, and
    # a phase split that could not be reached still leaves correct totals.
    # The compare-with-source table at the end of the run shows the phases.
    if _needs_rephase(ordered, phase_of, wanted):
        note = _rephase_carriers(dp_elem, ordered, phase_of, wanted)
        phase_of, problem = _probe_phases(dp_elem, ordered)
        if problem:
            return ({}, problem)
        still = _needs_rephase(ordered, phase_of, wanted)
        output.print_md('&nbsp;&nbsp;&nbsp;{0}{1}: {2}{3}'.format(
            'WARN ' if still else '', _panel_name(dp_elem), note or 'phase split',
            '; carriers still do not cover every loaded phase, so its phase '
            'loads will differ from the source' if still else ''))

    targets = {}
    phase_mismatches = []
    for classification, value in row.loads_internal.items():
        if classification not in resolved or value <= 0:
            continue
        carrier_phases = [
            phase_of.get(slot)
            for slot, (cls, _index, _carrier) in enumerate(ordered)
            if cls == classification]
        row_values = distribute_classification_load(
            value, row.phase_totals, carrier_phases)

        if row_values:
            targets[classification] = row_values
            carrier_total = sum(row_values)
            if abs(carrier_total - value) > 1e-4:
                phase_mismatches.append(
                    '{0}: carrier phase total {1} does not match source {2}'.format(
                        classification,
                        elec.format_apparent(doc, carrier_total),
                        elec.format_apparent(doc, value)))
    mismatch_note = '; '.join(phase_mismatches) if phase_mismatches else None
    return (targets, mismatch_note)


def _probe_phases(dp_elem, ordered):
    """Which phase each carrier sits on. Returns ({slot: phase}, problem).

    Every carrier is given a distinct power-of-two value, then each carrier's
    OWN circuit is read for the phase carrying it. Reading the panel's phase
    totals instead (the earlier method) breaks as soon as the board feeds
    anything else: an SMDP copy's DP feeder added ~3 kVA per phase and the
    decode put two carriers of one classification on the same phase (live
    2026-12-08, ESMDB-B1 HVAC 40/40/81 against 65/65/64). The panel decode
    is kept only as a fallback for a circuit that cannot be read.
    """
    for slot, (classification, _index, carrier) in enumerate(ordered):
        ok, reason = _raw_set(carrier, CARRIER_LOAD_PARAM,
                              PHASE_PROBE_BASE * (1 << slot))
        if not ok:
            return ({}, 'phase split skipped: a carrier for {0} would not '
                        'take a test value ({1})'.format(classification,
                                                         reason))
    _regen()
    phase_of = {}
    for slot, (_classification, _index, carrier) in enumerate(ordered):
        circuit = _carrier_circuit(carrier, dp_elem)
        phase = _circuit_phase(circuit) if circuit is not None else None
        if phase is None:
            break
        phase_of[slot] = phase
    if len(phase_of) == len(ordered):
        return (phase_of, None)
    actual = elec.phase_loads(dp_elem)
    if actual is None:
        return ({}, 'phase split skipped: this panel reports no per-phase '
                    'load')
    phase_of = {}
    for phase, total in actual.items():
        remaining = total
        for slot in range(len(ordered) - 1, -1, -1):
            value = PHASE_PROBE_BASE * (1 << slot)
            if remaining >= value - PHASE_PROBE_BASE * 0.5:
                phase_of[slot] = phase
                remaining -= value
    if len(phase_of) != len(ordered):
        return ({}, 'phase split skipped: could not tell which phase {0} of '
                    '{1} carriers landed on'.format(
                        len(ordered) - len(phase_of), len(ordered)))
    return (phase_of, None)


def _wanted_carrier_phases(ordered, wanted):
    """{slot: phase} each carrier should sit on: a classification's carriers
    take the loaded phases in turn (A, B, C, A, ...)."""
    out = {}
    seen = {}
    for slot, (classification, _index, _carrier) in enumerate(ordered):
        n = seen.get(classification, 0)
        seen[classification] = n + 1
        out[slot] = wanted[n % len(wanted)] if wanted else None
    return out


def _needs_rephase(ordered, phase_of, wanted):
    """True when some classification does not sit on as many loaded phases as
    it has carriers for."""
    if len(wanted) < 2:
        return False
    groups = {}
    for slot, (classification, _index, _carrier) in enumerate(ordered):
        groups.setdefault(classification, []).append(phase_of.get(slot))
    for phases in groups.values():
        covered = len(set(p for p in phases if p in wanted))
        if covered < min(len(phases), len(wanted)):
            return True
    return False


def _carrier_circuit(carrier, board):
    """The circuit that connects a carrier to this board, or None."""
    mep = elec.get_mep_model(carrier)
    if mep is None:
        return None
    try:
        systems = list(mep.GetElectricalSystems() or [])
    except Exception:
        return None
    for circuit in systems:
        try:
            base = circuit.BaseEquipment
            if base is not None and id_int(base.Id) == id_int(board.Id):
                return circuit
        except Exception:
            continue
    return systems[0] if systems else None


def _circuit_phase(circuit):
    """The phase ('A'/'B'/'C') a single-pole circuit carries load on, or None.
    Only meaningful while its carrier holds a non-zero (probe) load."""
    best = None
    best_value = 0.0
    for phase in ('A', 'B', 'C'):
        try:
            value = float(getattr(circuit, 'ApparentLoadPhase' + phase))
        except Exception:
            value = 0.0
        if value > best_value:
            best, best_value = phase, value
    return best


def _schedule_view(board):
    """(PanelScheduleView, created) for a board; creates one if none exists."""
    for view in FilteredElementCollector(doc).OfClass(PanelScheduleView):
        try:
            if (not view.IsPanelScheduleTemplate()
                    and id_int(view.GetPanel()) == id_int(board.Id)):
                return (view, False)
        except Exception:
            continue
    view = PanelScheduleView.CreateInstanceView(doc, board.Id)
    _regen()
    return (view, True)


def _rephase_carriers(dp_elem, ordered, phase_of, wanted):
    """Put each classification's carriers on different loaded phases.

    A switchboard lets a circuit's phase be switched (Switch Phases, R -> Y
    -> B), so each carrier whose phase is wrong is switched until it is
    right. A branch board fixes the phase by slot, so the carriers' circuits
    are deleted and re-made in an order that gives every classification one
    slot of each phase, read from the slots they had. Returns a note, or None.
    """
    target = _wanted_carrier_phases(ordered, wanted)
    view, created = None, False
    try:
        view, created = _schedule_view(dp_elem)
    except Exception as ex:
        view = None
        view_error = str(ex)
    else:
        view_error = None
    try:
        if view is not None:
            switched = _switch_phases(view, dp_elem, ordered, phase_of, target)
            if switched is not None:
                return switched
        return _reslot_carriers(dp_elem, ordered, phase_of, target)
    except Exception as ex:
        return 'phase split: could not move carriers to their phases ({0}{1})'.format(
            ex, '; no panel schedule: {0}'.format(view_error) if view_error else '')
    finally:
        if created and view is not None:
            try:
                doc.Delete(view.Id)
            except Exception:
                pass


def _switch_phases(view, dp_elem, ordered, phase_of, target):
    """Switchboard path. Returns a note ('' when done), or None when the board
    is not a switchboard."""
    moved = 0
    for slot, (classification, _index, carrier) in enumerate(ordered):
        want = target.get(slot)
        if want is None or phase_of.get(slot) == want:
            continue
        circuit = _carrier_circuit(carrier, dp_elem)
        if circuit is None:
            continue
        cells = view.GetCellsBySlotNumber(circuit.StartSlot)
        rows, cols = list(cells[0]), list(cells[1])
        if not rows:
            continue
        for _attempt in range(2):
            try:
                view.SwitchPhases(rows[0], cols[0])
            except Exception as ex:
                if 'switchboard' in str(ex).lower():
                    return None
                raise
            _regen()
            if _circuit_phase(circuit) == want:
                moved += 1
                break
    return 'phase split: switched {0} carrier circuit(s) to other phases'.format(
        moved) if moved else ''


def _reslot_carriers(dp_elem, ordered, phase_of, target):
    """Branch-board path: re-make the carriers' circuits in a phase-aware
    order over the slots they already used."""
    slots = []
    for slot, (_classification, _index, carrier) in enumerate(ordered):
        circuit = _carrier_circuit(carrier, dp_elem)
        if circuit is None:
            return 'phase split: a carrier has no circuit to move'
        slots.append((circuit.StartSlot, phase_of.get(slot), circuit))
    buckets = {}
    for start, phase, _circuit in sorted(slots, key=lambda s: s[0]):
        buckets.setdefault(phase, []).append(start)
    assigned = {}
    for slot in range(len(ordered)):
        want = target.get(slot)
        if buckets.get(want):
            assigned[slot] = buckets[want].pop(0)
    for slot in range(len(ordered)):
        if slot in assigned:
            continue
        fullest = max(buckets.keys(), key=lambda k: len(buckets[k]))
        assigned[slot] = buckets[fullest].pop(0)
    doc.Delete(List[ElementId]([c.Id for _s, _p, c in slots]))
    _regen()
    order = sorted(range(len(ordered)), key=lambda s: assigned[s])
    _circuit_carriers(dp_elem, [ordered[s][2] for s in order])
    _regen()
    return 'phase split: re-made {0} carrier circuit(s) in phase order'.format(
        len(ordered))


def _wanted_power_factor(row):
    """(power_factor, note) to put on a row's carriers.

    The source's overall diversity, as a power factor. A power factor cannot
    exceed 1, so a diversity above 1 (a demand larger than the connected load)
    is clamped and the note says so. No diversity read from the source means
    1.0: the stand-in is left undiversified.
    """
    if row.diversity is None:
        return (1.0, None)
    if row.diversity > 1.0:
        return (1.0, 'overall diversity {0:.3f} is above 1 and cannot be '
                     'carried as a power factor; left at 1.0'.format(
                         row.diversity))
    return (row.diversity, None)


def _write_diversity(dp_elem, row, carriers=None):
    """Carry the source DP's overall diversity in its carriers' power factor.

    Every carrier of a stand-in gets the same value. A circuit's True Load is
    apparent x power factor, so with the apparent load left at the connected
    load the board's schedule reads Connected = the source's connected load
    and True Load = connected x diversity -- the source's Load After
    Diversity, phase by phase. Apparent-based totals (connected, estimated
    demand, demand factors) do not move with power factor, so nothing else on
    the board changes.

    A carrier from a family loaded by an earlier version has no PF parameter.
    The family is reloaded once and the write retried; reloading with
    overwrite keeps its instances, circuits and loads.

    Returns a list of human-readable problems, empty on full success.
    """
    problems = []
    wanted, note = _wanted_power_factor(row)
    if note:
        problems.append(note)
    if carriers is None:
        carriers = _carriers_of(dp_elem)

    for classification in sorted(carriers.keys()):
        group = list(carriers[classification])
        reloaded = False
        for index in range(len(group)):
            ok, reason = _raw_set(group[index], PF_PARAM, wanted)
            if not ok and reason == 'not found' and wanted < 1.0 \
                    and not reloaded:
                reloaded = True
                why = reload_carrier_family(classification)
                if why:
                    problems.append('{0}: diversity not applied ({1})'.format(
                        classification, why))
                    break
                # The reload may have replaced the instances' wrappers.
                group = [doc.GetElement(c.Id) for c in group]
                ok, reason = _raw_set(group[index], PF_PARAM, wanted)
            if ok:
                continue
            if reason == 'not found' and wanted >= 1.0:
                # An older family already runs at power factor 1.0, which is
                # exactly what is wanted: nothing to write, nothing to reload.
                continue
            problems.append('{0}: diversity not applied ({1} {2})'.format(
                classification, PF_PARAM, reason))
            break
    return problems


def _regen():
    """Regenerate, but only when a transaction is actually open.

    Committing a transaction already regenerates the document, and calling
    Regenerate() with nothing open throws "Modification of the document is
    forbidden". The self-check now runs after its transaction has committed,
    so it has to ask rather than assume.
    """
    if doc.IsModifiable:
        doc.Regenerate()


def _panel_load(dp_elem, classification):
    """What the panel itself currently computes for one classification."""
    _regen()
    actual, _ = elec.loads_by_classification(dp_elem)
    return actual.get(classification, 0.0)


def _check_load_param(dp_elem, classification, carrier):
    """Prove this carrier family's load parameter really drives the panel.

    A parameter that accepts a write proves nothing: a connector can ignore a
    perfectly writable parameter and go on reporting its own figure. Only the
    panel settles it.

    The test is a DELTA, not an absolute. A classification has several
    carriers, so the panel's total for it is their sum and no single write can
    be checked against it. Instead the carrier is zeroed, the total read, the
    probe written, and the total read again: if the parameter drives the load
    the total moves by exactly the probe.

    Done once per family; every panel after the first goes straight through.

    Returns a problem string, or None when the family is proven.
    """
    key = _family_key(carrier)
    if key in _PROVEN_FAMILIES:
        return None

    probe = 1000.0
    ok, reason = _raw_set(carrier, CARRIER_LOAD_PARAM, 0.0)
    if not ok:
        return '{0} {1}'.format(CARRIER_LOAD_PARAM, reason)
    base = _panel_load(dp_elem, classification)

    ok, reason = _raw_set(carrier, CARRIER_LOAD_PARAM, probe)
    if not ok:
        return '{0} {1}'.format(CARRIER_LOAD_PARAM, reason)

    moved = _panel_load(dp_elem, classification) - base
    if abs(moved - probe) <= probe * VERIFY_TOLERANCE:
        _PROVEN_FAMILIES.add(key)
        return None

    _raw_set(carrier, CARRIER_LOAD_PARAM, 0.0)
    return ('{0} was written, but the panel did not change -- is the family '
            'in families/ the one that shipped with the tool?'.format(
                CARRIER_LOAD_PARAM))


def _raw_set(elem, name, value):
    """Set a Double parameter without reading it back. Returns (ok, reason).

    set_param verifies by reading the parameter straight after writing it,
    which is exactly wrong for these. A connector load driven by a family
    parameter does not report its new value until the document regenerates,
    so a read-back one instruction later returns the PREVIOUS value: writing
    0 to a 1500 VA water heater read 1500 back, and the write after it read 0.
    Both were reported as "value did not stick" and the real parameter was
    skipped.

    The panel is the oracle here, as everywhere else in this tool -- the
    caller writes, regenerates, and asks the panel what changed. Only a
    genuine refusal is worth reporting from this side.
    """
    try:
        p = elem.LookupParameter(name)
    except Exception as ex:
        return (False, 'could not be read ({0})'.format(ex))
    if p is None:
        return (False, 'not found')
    if p.IsReadOnly:
        return (False, 'read-only')
    try:
        p.Set(float(value))
    except Exception as ex:
        return (False, 'Set raised {0}'.format(ex))
    return (True, '')


# Families whose load parameter has been shown to move the panel. The first
# panel pays for the check; every panel after it goes straight through.
_PROVEN_FAMILIES = set()


def _family_key(carrier):
    """Family name of a carrier, as _PROVEN_FAMILIES keys on it."""
    try:
        return _elem_name(carrier.Symbol.Family)
    except Exception:
        return None


def _carriers_of(dp_elem):
    """{classification: [carrier, ...]} read back off a panel's own circuits.

    Order follows the panel's own circuit order, which is the order they were
    created in, so a re-run lines the same carriers up with the same phases.
    """
    found = {}
    for circuit in elec.get_branch_circuits(dp_elem):
        names = elec.circuit_classifications(circuit)
        if len(names) != 1:
            continue
        try:
            elements = list(circuit.Elements)
        except Exception:
            continue
        for elem in elements:
            if elec.is_electrical_equipment(elem):
                continue
            found.setdefault(names[0], []).append(elem)
            break
    return found


# =============================================================================
# CARRIER FAMILIES
# =============================================================================
#
# One geometry-free family per load classification ships in families/ (see
# families/FAMILY_SPEC.md). Each is loaded into the host the first time it is
# needed and placed fresh for every DP, so no real device is ever copied.


class _OverwriteFamily(IFamilyLoadOptions):
    """Load a carrier family without a modal question.

    IronPython hands each `out` parameter in as a reference object: set its
    .Value and return the bool. Returning a tuple instead -- which is the
    convention for out params in some other IronPython contexts -- makes
    LoadFamily quietly return False. Pattern taken from pyRevit's own
    FamilyLoaderOptionsHandler.
    """

    def OnFamilyFound(self, familyInUse, overwriteParameterValues):
        overwriteParameterValues.Value = True
        return True

    def OnSharedFamilyFound(self, sharedFamily, familyInUse, source,
                            overwriteParameterValues):
        source.Value = FamilySource.Family
        overwriteParameterValues.Value = True
        return True


# Carrier symbol ids by classification. Held as ids and re-checked on use:
# the pilot panel's transaction can roll back, and a FamilySymbol kept across
# that would point at an element that no longer exists.
_SYMBOL_IDS = {}


def _find_family(name):
    for fam in FilteredElementCollector(doc).OfClass(Family):
        if _elem_name(fam) == name:
            return fam
    return None


def _first_symbol(family):
    for symbol_id in family.GetFamilySymbolIds():
        symbol = doc.GetElement(symbol_id)
        if symbol is not None:
            return symbol
    return None


def ensure_carrier_family(classification):
    """The carrier FamilySymbol for a load classification, loaded if needed.

    Returns (symbol, why): symbol is None when there is no usable family and
    `why` says so. Needs an open transaction, because loading and activating
    a family are both writes.

    A family already in the project is reused as it is. It is reloaded only
    by reload_carrier_family, when a carrier turns out to lack BEC Bridge PF
    (a family loaded by an earlier version of the tool).
    """
    symbol = None
    cached = _SYMBOL_IDS.get(classification)
    if cached is not None:
        found = doc.GetElement(make_id(cached))
        if isinstance(found, FamilySymbol):
            symbol = found

    if symbol is None:
        name = family_name(classification)
        family = _find_family(name)
        if family is None:
            path = family_path(classification)
            if not os.path.isfile(path):
                return (None, 'families/{0}.rfa is missing'.format(name))
            try:
                doc.LoadFamily(path, _OverwriteFamily())
            except Exception as ex:
                return (None, 'Revit could not load {0}: {1}'.format(name, ex))
            family = _find_family(name)
            if family is None:
                return (None, 'Revit did not load {0}'.format(name))
        symbol = _first_symbol(family)
        if symbol is None:
            return (None, '{0} has no type'.format(name))

    try:
        if not symbol.IsActive:
            symbol.Activate()
            doc.Regenerate()
    except Exception as ex:
        return (None, 'could not activate {0}: {1}'.format(
            family_name(classification), ex))

    _SYMBOL_IDS[classification] = id_int(symbol.Id)
    return (symbol, '')


def reload_carrier_family(classification):
    """Reload a carrier family over the copy already in the project.

    Upgrades a family loaded by an earlier version of the tool (one without
    BEC Bridge PF). The overwrite keeps every instance, its circuit and its
    BEC Bridge Load / Voltage values; the new parameter arrives at 1.0.
    Needs an open transaction. Returns a problem string, or None on success.
    """
    name = family_name(classification)
    path = family_path(classification)
    if not os.path.isfile(path):
        return 'families/{0}.rfa is missing'.format(name)
    try:
        doc.LoadFamily(path, _OverwriteFamily())
    except Exception as ex:
        return 'Revit could not reload {0}: {1}'.format(name, ex)
    return None


def _dp_ground_voltage_internal(new_dp):
    """The DP's line-to-ground voltage in internal units, or None.

    A carrier is single-pole, so its circuit runs line to ground and has to
    come out at this voltage for the DP to accept it. A system with no
    line-to-ground voltage (single-phase two-wire) falls back to line-to-line.

    VoltageType.ActualValue is raw volts, not internal units: converting it
    FROM internal units read 21.4 for a 230 V system.
    """
    try:
        system_id = elec.get_distribution_system_id(new_dp)
        if system_id is None or system_id == ElementId.InvalidElementId:
            return None
        system = doc.GetElement(system_id)
        for attr in ('VoltageLineToGround', 'VoltageLineToLine'):
            voltage_type = getattr(system, attr, None)
            if voltage_type is None:
                continue
            volts = voltage_type.ActualValue
            if volts and volts > 0:
                return UnitUtils.ConvertToInternalUnits(
                    volts, UnitTypeId.Volts)
    except Exception:
        pass
    return None


def _tag(new_dp, row):
    """Stamp the source identity so re-runs update instead of duplicating (PLB-5).

    Returns an error message string if stamping fails, or None on success.
    """
    p = new_dp.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
    if p is None:
        return 'Comments parameter not found'
    if p.IsReadOnly:
        return 'Comments parameter is read-only'
    try:
        if getattr(row, 'Kind', '') == 'Linked SMDP':
            tag_val = '{0}|SMDP|{1}|{2}'.format(
                COMMENTS_TAG, row.link_instance_id, row.linked_dp_id)
        else:
            tag_val = '{0}|{1}|{2}'.format(
                COMMENTS_TAG, row.link_instance_id, row.linked_dp_id)
        if not p.Set(tag_val):
            return 'failed to write Comments parameter'
    except Exception as ex:
        return 'could not set identity tag: {0}'.format(ex)
    return None


# =============================================================================
# THE SELF-CHECK
# =============================================================================

def verify_panel(new_dp, row):
    """Does Revit agree with the load we thought we wrote?

    A carrier whose load did not take would leave the board reporting a
    plausible but wrong total. Reading the panel's own computed loads back
    through the same code used on the link makes that impossible to miss.

    Returns the list of mismatches, empty when the panel adds up.
    """
    _regen()
    actual, _ = elec.loads_by_classification(new_dp)

    # Only judge classifications this panel actually got a carrier for.
    # Ones with no carrier family were never written and are already
    # reported as warnings -- counting them here would abort a run that is
    # behaving exactly as designed.
    carried = set(_carriers_of(new_dp).keys())

    problems = []

    if row.phase_totals:
        got_phases = elec.phase_loads(new_dp)
        if got_phases is not None:
            # PLB-7 (L3): Only expect phase load for classifications that were
            # actually carried. Deliberately omitted classifications (no family)
            # must not cause a phase mismatch that aborts the pilot.
            for phase, total_phase in sorted(row.phase_totals.items()):
                wanted_phase = sum(
                    elec.split_across_phases(
                        row.loads_internal[c], row.phase_totals).get(phase, 0.0)
                    for c in carried
                    if c in row.loads_internal and row.loads_internal[c] > 0
                )
                got = got_phases.get(phase, 0.0)
                if abs(got - wanted_phase) > max(
                        0.05, wanted_phase * VERIFY_TOLERANCE):
                    output.print_md(
                        '&nbsp;&nbsp;&nbsp;WARN {0}: phase {1} differs from '
                        'source split: expected {2}, panel reports {3}'.format(
                            row.PanelName, phase,
                            elec.format_apparent(doc, wanted_phase),
                            elec.format_apparent(doc, got)))

    for classification, wanted in row.loads_internal.items():
        if wanted <= 0 or classification not in carried:
            continue
        got = actual.get(classification, 0.0)
        if abs(got - wanted) > wanted * VERIFY_TOLERANCE:
            problems.append('{0}: expected {1}, panel reports {2}'.format(
                classification,
                elec.format_apparent(doc, wanted),
                elec.format_apparent(doc, got)))

    # The diversity rides on the carriers' power factor, and the stand-in's
    # feeder is where the board's schedule reads it back.
    wanted_pf, _note = _wanted_power_factor(row)
    feeder = elec.feeder_circuit(new_dp)
    got_pf = elec.circuit_power_factor(feeder) if feeder is not None else None
    if got_pf is not None \
            and abs(got_pf - wanted_pf) > wanted_pf * VERIFY_TOLERANCE:
        problems.append(
            'diversity: expected power factor {0:.3f} on the feeder, panel '
            'reports {1:.3f}'.format(wanted_pf, got_pf))
    return problems


# =============================================================================
# THE PILOT PANEL -- build one and prove it before the rest
# =============================================================================

def build_pilot(row, target_smdb, workset_id):
    """Build the first panel and make Revit agree with it before the rest.

    The panel is committed first and judged afterwards, so what is checked is
    what Revit really computes for it. A pilot that does not add up is left in
    the model for inspection and nothing further is built.

    Returns (abort_message_or_None, panel, log_lines).
    """
    notes = []
    panel, msg, err = _build_in_transaction(row, target_smdb, workset_id)
    if panel is None:
        return ('The first panel could not be built.\n\n{0}'.format(err),
                None, notes)

    if msg not in ('created', 'updated', None):
        notes.append(u'{0}: {1}'.format(row.PanelName, msg))

    mismatches = verify_panel(panel, row)
    if mismatches:
        return (_pilot_abort(mismatches, msg), panel, notes)
    return (None, panel, notes)


def _pilot_abort(mismatches, msg):
    """The message shown when the first panel cannot be made to add up."""
    parts = ['The first panel does not add up.',
             '',
             '\n'.join(mismatches[:6]),
             '']
    if msg not in ('created', 'updated', None):
        parts.extend(['Notes from the build:', msg, ''])
    parts.append('Nothing further was built. The first panel was left in the '
                 'model so you can look at it.')
    return '\n'.join(parts)


def _build_in_transaction(row, target_smdb, workset_id):
    """Build one panel in its own transaction. Returns (panel, msg, error)."""
    t = Transaction(doc, 'Panel Load Bridge -- {0}'.format(row.PanelName))
    _quiet(t)
    try:
        t.Start()
        _created, msg, panel = build_one(row, target_smdb, workset_id)
        commit(t)
        return (panel, msg, None)
    except Exception as ex:
        safe_rollback(t)
        return (None, None, str(ex))


def run_connect_mode(rows, mdp_choice, workset_choice):
    target_mdp = doc.GetElement(make_id(mdp_choice.Id))
    if target_mdp is None:
        output.print_md('**[ERROR] Target MDP no longer exists.**')
        return
    selected = [row for row in rows if row.IsSelected and row.IsTickable]
    if not selected:
        TaskDialog.Show(__title__, 'No SMDP rows are selected.')
        return
    connect_count = sum(1 for row in selected
                        if row.Kind == 'Host SMDP' and
                        row.Status == 'will connect')
    move_count = sum(1 for row in selected
                     if 'selecting this row moves' in row.Status)
    copy_count = sum(1 for row in selected
                     if row.Kind == 'Linked SMDP' and row.existing_id is None)
    update_count = sum(1 for row in selected
                       if row.Kind == 'Linked SMDP' and row.existing_id is not None)
    dp_count = sum(len(getattr(row, 'child_rows', None) or [])
                   for row in selected if row.Kind == 'Linked SMDP')
    prompt = ('Connect {0} SMDP(s), move {1} from another panel, copy {2} '
              'linked SMDP(s), and update {3} existing copy/copies to MDP '
              '"{4}"?\n\nThe {5} DP(s) those linked SMDPs feed are copied '
              'under them.\n\nRows marked fed by another panel will be MOVED. '
              'Confirm each moved feeder in the grid before continuing.'
              .format(connect_count, move_count, copy_count, update_count,
                      mdp_choice.Name, dp_count))
    capacity = estimate_capacity(selected, target_mdp)
    if capacity:
        for line in capacity:
            output.print_md('**[WARN] Capacity:** {0}'.format(line))
        prompt += ('\n\nThese boards may not have room; Revit refuses a '
                   'circuit that does not fit and that row comes back as a '
                   'failure:\n{0}\n\nYes = continue anyway, No = stop.'.format(
                       '\n'.join(capacity)))
    answer = TaskDialog.Show(__title__, prompt,
                             TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No)
    if answer != TaskDialogResult.Yes:
        output.print_md('**[SKIP] Cancelled before connecting.**')
        return

    workset_id = ensure_workset(workset_choice)

    group = TransactionGroup(doc, 'Panel Load Bridge -- Connect SMDPs')
    group.Start()
    log = []
    succeeded = failed = 0
    stopped = None
    processed_rows = []
    compare_panels = []
    try:
        # The first linked SMDP is committed and verified before any later row.
        pilot = next((r for r in selected if r.Kind == 'Linked SMDP'), None)
        order = ([pilot] if pilot is not None else []) + [
            r for r in selected if r is not pilot]
        for index, row in enumerate(order):
            tx = Transaction(doc, 'Panel Load Bridge -- {0}'.format(row.PanelName))
            _quiet(tx)
            try:
                tx.Start()
                if row.Kind == 'Host SMDP':
                    result = _circuit_to_panel(
                        doc.GetElement(make_id(row.existing_id)), target_mdp,
                        allow_move=bool(row.IsSelected))
                    panel = doc.GetElement(make_id(row.existing_id))
                    child_log, child_panels = [], []
                else:
                    created, result, panel = build_linked_smdp(
                        row, target_mdp, workset_id)
                    child_log, child_panels = _build_child_dps(
                        row, panel, workset_id)
                commit(tx)
                succeeded += 1
                processed_rows.append((row, panel))
                compare_panels.append(panel)
                compare_panels.extend(child_panels)
                log.append('{0}: {1}'.format(row.PanelName, result))
                log.extend(child_log)
            except Exception as ex:
                safe_rollback(tx)
                failed += 1
                log.append('FAIL {0}: {1}'.format(row.PanelName, ex))
                if row is pilot:
                    stopped = 'First linked SMDP failed; run stopped: {0}'.format(ex)
                    break
                continue
            if row is pilot:
                mismatches = _verify_linked_smdp_copy(row, panel, target_mdp)
                if mismatches:
                    stopped = 'First linked SMDP verification failed: {0}'.format(
                        '; '.join(mismatches))
                    log.append('{0}: {1}'.format(row.PanelName, stopped))
                    break
        assimilate(group)
    except Exception as ex:
        safe_rollback(group)
        output.print_md('**[ERROR] MDP run aborted:** {0}'.format(ex))
        return

    output.print_md('## Connect SMDPs summary')
    output.print_md('| Result | Count |\n|---|---:|\n| Completed | {0} |\n| Failed | {1} |'
                    .format(succeeded, failed))
    for row, panel in processed_rows:
        feeder = elec.feeder_circuit(panel)
        try:
            base = feeder.BaseEquipment if feeder is not None else None
            fed = base is not None and id_int(base.Id) == mdp_choice.Id
        except Exception:
            fed = False
        output.print_md('&nbsp;&nbsp;&nbsp;{0}: feeder on selected MDP: {1}'.format(
            row.PanelName, 'yes' if fed else 'no'))
        if row.Kind == 'Linked SMDP':
            direct = _carrier_total(_carriers_of(panel))
            wanted = sum(row.loads_internal.values())
            output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;direct load check: {0} / {1}'
                            .format(elec.format_apparent(doc, direct),
                                    elec.format_apparent(doc, wanted)))
    for line in log:
        output.print_md('&nbsp;&nbsp;&nbsp;{0}'.format(line))
    compare_with_source(compare_panels)
    if stopped:
        output.print_md('**[STOPPED] {0}**'.format(stopped))
        TaskDialog.Show(__title__, stopped)


def _find_linked_smdp_total_for_host_copy(panel):
    tag = _comments(panel).split('|')
    if len(tag) != 4 or tag[1] != 'SMDP':
        return None
    try:
        link_inst = doc.GetElement(make_id(int(tag[2])))
        link_doc = link_inst.GetLinkDocument() if link_inst else None
        source = link_doc.GetElement(make_id(int(tag[3]))) if link_doc else None
        return _read_double(source, 'RBS_ELEC_PANEL_TOTALLOAD_PARAM') if source else None
    except Exception:
        return None


# =============================================================================
# MAIN
# =============================================================================

def main():
    output.print_md('# Panel Load Bridge')

    # The MDP cascade is not level-scoped; a model with no levels only stops
    # the Fill run, after the setup window.
    levels = get_all_levels(doc)

    output.print_md('**[1] Reading host panels...**')
    smdb_choices = collect_smdb_choices(levels)
    mdp_choices = collect_mdp_choices()
    if not smdb_choices:
        output.print_md('**Host electrical equipment inspected (up to 30):**')
        for item in HOST_EQUIPMENT_DIAGNOSTICS[:30]:
            output.print_md('&nbsp;&nbsp;&nbsp;{0}'.format(item))
        if not mdp_choices:
            TaskDialog.Show(
                __title__,
                'No SMDP or MDP panel was found. The family or type name must '
                'contain SMDP (or SMDB) or MDP (or MDB, MSMDB, EMDB).\n\n'
                'Place or rename the tower SMDP or MDP board, then run the '
                'tool again.')
            return

    workset_choices = collect_workset_choices()

    grouped, unloaded = get_loaded_link_instances_by_type(doc)
    link_summary = '{0} loaded link file(s), {1} placement(s)'.format(
        len(grouped), sum(len(v) for v in grouped.values()))
    if unloaded:
        link_summary += '\n{0} unloaded link(s) will be skipped'.format(
            len(unloaded))

    setup = OA_PanelBridgeSetupWindow(
        smdb_choices, workset_choices, doc.IsWorkshared, link_summary,
        mdp_choices=mdp_choices)
    setup.ShowDialog()
    if setup.result_action != 'scan':
        output.print_md('**[SKIP] Cancelled.**')
        return

    mode = setup.result_mode
    available_choices = mdp_choices if mode == 'connect_smdp' else smdb_choices
    smdb_choice = None
    for choice in available_choices:
        if choice.Id == setup.result_smdb_id:
            smdb_choice = choice
            break
    if smdb_choice is None:
        output.print_md('**[ERROR] Board no longer available.**')
        return

    if mode == 'connect_smdp':
        output.print_md('**[2] Scanning every host and linked SMDP...**')
        existing = collect_existing_standins()
        rows, classifications, notes = scan_smdps_for_mdp(
            smdb_choice, existing)
        for note in notes:
            output.print_md('&nbsp;&nbsp;&nbsp;[SKIP] {0}'.format(note))
        if not rows:
            TaskDialog.Show(__title__, 'No SMDPs were found in the host or loaded links.')
            return
        workset_label = (setup.result_workset.Name
                         if setup.result_workset is not None else 'active')
        window = OA_PanelBridgeWindow(
            rows, classifications, smdb_choice, workset_label,
            mode='connect_smdp')
        window.ShowDialog()
        if window.result_action != 'build':
            output.print_md('**[SKIP] Cancelled at the SMDP grid.**')
            return
        run_connect_mode(list(window.result_rows), smdb_choice,
                         setup.result_workset)
        return

    if not levels:
        TaskDialog.Show(__title__, 'This model has no levels, so linked '
                                   'panels cannot be matched to a board.')
        return

    output.print_md('**[2] Scanning links on level "{0}"...**'.format(
        smdb_choice.LevelName or '?'))
    existing = collect_existing_standins()
    rows, classifications, notes = scan_links(smdb_choice, levels, existing)
    for note in notes:
        output.print_md('&nbsp;&nbsp;&nbsp;[SKIP] {0}'.format(note))

    if not rows:
        TaskDialog.Show(
            __title__,
            'No circuited panels were found in any loaded link on level '
            '"{0}".\n\n'
            'This tool is level-scoped: it only offers linked DPs sitting on '
            'the same level as the board you picked.\n\n'
            'The report lists every panel that was found and why it was left '
            'out.'.format(smdb_choice.LevelName or '?'))
        return

    validate_rows(rows, smdb_choice)
    output.print_md('&nbsp;&nbsp;&nbsp;{0} linked DP(s), '
                    '{1} classification(s): {2}'.format(
                        len(rows), len(classifications),
                        ', '.join(classifications)))

    workset_id = ensure_workset(setup.result_workset)
    workset_label = (setup.result_workset.Name
                     if setup.result_workset is not None else 'active')

    # An SMDP copy is filled from the link it came from (e.g. the podium
    # apartments), so the filter starts on that link's Source text; a host
    # tower SMDP starts on its tower code. The user can clear either.
    target_smdb = doc.GetElement(make_id(smdb_choice.Id))
    copy_link = _smdp_copy_link(target_smdb) if target_smdb is not None else None
    if copy_link is not None:
        default_filter = _instance_display_name(copy_link)
    else:
        default_filter = tower_code(smdb_choice.Name) or u''

    window = OA_PanelBridgeWindow(
        rows, classifications, smdb_choice, workset_label,
        default_filter, board_panel_names(smdb_choice.Id))
    window.ShowDialog()
    if window.result_action != 'build':
        output.print_md('**[SKIP] Cancelled at the grid.**')
        return

    target_smdb = doc.GetElement(make_id(smdb_choice.Id))
    if target_smdb is None:
        output.print_md('**[ERROR] Target board no longer exists.**')
        return

    selected = list(window.result_rows)

    capacity = estimate_capacity(selected, target_smdb)
    if capacity:
        for line in capacity:
            output.print_md('**[WARN] Capacity:** {0}'.format(line))
        answer = TaskDialog.Show(
            __title__,
            'These boards may not have room for what you ticked:\n\n{0}\n\n'
            'Revit refuses a circuit that does not fit, and that panel comes '
            'back as a failure.\n\nYes = build anyway, No = stop and change '
            'the selection.'.format('\n'.join(capacity)),
            TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No)
        if answer != TaskDialogResult.Yes:
            output.print_md('**[SKIP] Stopped before building: not enough '
                            'room on the board(s) above.**')
            return
    output.print_md('**[3] Building {0} panel(s) into {1}...**'.format(
        len(selected), smdb_choice.Name))

    created = 0
    updated = 0
    moved = 0
    failed = 0
    log = []
    aborted = None

    # Prove one panel before trusting the rest. It is committed on its own,
    # before the TransactionGroup opens, so a failed pilot stays in the model
    # to be looked at.
    pilot = None
    for row in selected:
        if row.existing_id is None:
            pilot = row
            break

    # Counted before the pilot is taken out of the list, or the summary
    # would report one extra skipped panel.
    skipped = len(rows) - len(selected)
    built_panels = []

    if pilot is not None:
        aborted, pilot_panel, pilot_notes = build_pilot(
            pilot, target_smdb, workset_id)
        log.extend(pilot_notes)
        if pilot_panel is not None:
            built_panels.append(pilot_panel)
            created += 1
        else:
            failed += 1
        # On an abort the pilot has already been reported; leaving the list
        # empty walks the group open-and-assimilate with nothing to do.
        selected = [] if aborted else [r for r in selected if r is not pilot]

    group = TransactionGroup(doc, 'Panel Load Bridge')
    group.Start()
    processed = 0
    try:
        for row in iter_with_progress(selected, 'Building stand-in panels'):
            processed += 1
            t = Transaction(doc, 'Panel Load Bridge -- {0}'.format(
                row.PanelName))
            _quiet(t)
            try:
                t.Start()
                was_created, msg, panel = build_one(
                    row, target_smdb, workset_id)
                commit(t)
                if was_created:
                    created += 1
                else:
                    updated += 1
                    if 'moved from ' in (msg or ''):
                        moved += 1
                if msg not in ('created', 'updated'):
                    log.append(u'{0}: {1}'.format(row.PanelName, msg))
                if panel is not None:
                    built_panels.append(panel)
                    mismatches = verify_panel(panel, row)
                    if mismatches:
                        for mm in mismatches:
                            log.append(u'{0}: mismatch -- {1}'.format(
                                row.PanelName, mm))
            except Exception as ex:
                safe_rollback(t)
                failed += 1
                log.append(u'FAIL {0}: {1}'.format(row.PanelName, ex))
                if 'REVIT-180706' in str(ex):
                    aborted = str(ex)
                    break
        assimilate(group)
    except Exception as ex:
        safe_rollback(group)
        output.print_md('**[ERROR] Build aborted:** {0}'.format(ex))
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return

    # The progress bar's Cancel ends the loop early without an error; panels
    # already built are complete (one transaction each) and are kept.
    not_built = 0 if aborted else len(selected) - processed

    output.print_md('---')
    output.print_md(
        '## Summary -- {0}\n'
        '| Result | Count |\n'
        '|---|---|\n'
        '| [OK]    Created | {1} |\n'
        '| [OK]    Updated | {2} |\n'
        '| [OK]    of which moved from another board | {6} |\n'
        '| [SKIP]  Not ticked | {3} |\n'
        '| [ERROR] Failed  | {4} |\n'
        '| [STOP]  Cancelled, not built | {5} |'.format(
            smdb_choice.Name, created, updated, skipped, failed, not_built,
            moved))

    if log:
        output.print_md('### Details')
        for line in log[:80]:
            output.print_md('&nbsp;&nbsp;&nbsp;{0}'.format(line))
        if len(log) > 80:
            output.print_md('&nbsp;&nbsp;&nbsp;... and {0} more'.format(
                len(log) - 80))

    compare_with_source(built_panels)

    if aborted:
        output.print_md('**[STOPPED]** {0}'.format(aborted))
        TaskDialog.Show(__title__, 'Build stopped.\n\n{0}'.format(aborted))
    elif not_built:
        TaskDialog.Show(
            __title__,
            'Cancelled after {0} of {1} panel(s).\n\n'
            'Board: {2}\nCreated: {3}\nUpdated: {4}\nFailed: {5}\n'
            'Not built: {6}\n\n'
            'The panels already built are complete and were kept. Re-run to '
            'build the rest; existing stand-ins are updated, not duplicated.'.format(
                processed, len(selected), smdb_choice.Name, created, updated,
                failed, not_built))
    else:
        TaskDialog.Show(
            __title__,
            'Panel Load Bridge finished.\n\n'
            'Board: {0}\nCreated: {1}\nUpdated: {2}\nFailed: {3}\n\n'
            'Open that board\'s panel schedule to check the totals.'.format(
                smdb_choice.Name, created, updated, failed))

    target_tag = _comments(target_smdb).split('|')
    if len(target_tag) == 4 and target_tag[1] == 'SMDP':
        copy_total = _read_double(target_smdb, 'RBS_ELEC_PANEL_TOTALLOAD_PARAM')
        source_total = _find_linked_smdp_total_for_host_copy(target_smdb)
        bridged = 0
        foreign = []
        copy_link = _smdp_copy_link(target_smdb)
        link_text = (_instance_display_name(copy_link).lower()
                     if copy_link is not None else None)
        nested = _nested_by_id()
        for candidate in elec.collect_electrical_equipment(doc):
            if not _comments(candidate).startswith(COMMENTS_TAG + '|'):
                continue
            candidate_tag = _comments(candidate).split('|')
            if len(candidate_tag) != 3:
                continue
            board = _feeder_board(candidate)
            if board is None or id_int(board.Id) != id_int(target_smdb.Id):
                continue
            bridged += 1
            # Same test as the grid's default filter: the stand-in's Source
            # text names the link the SMDP copy came from.
            try:
                inst = doc.GetElement(make_id(int(candidate_tag[1])))
                source = _source_text(inst, nested) if inst is not None else u''
            except Exception:
                source = u''
            if link_text and link_text not in source.lower():
                foreign.append(u'{0} ({1})'.format(
                    _panel_name(candidate), source or 'source link not found'))
        output.print_md('**SMDP copy comparison:** copy total now {0}; source '
                        'SMDP total in link {1}; DP stand-ins bridged into it {2}.'.format(
                            elec.format_apparent(doc, copy_total) if copy_total is not None else 'unavailable',
                            elec.format_apparent(doc, source_total) if source_total is not None else 'unavailable',
                            bridged))
        if (copy_total is not None and source_total is not None and
                copy_total - source_total > max(0.05, source_total * VERIFY_TOLERANCE)):
            output.print_md(
                '**[WARN]** {0} copy now holds more than its source SMDP '
                '({1} vs {2}). Stand-ins fed by it that did not come from '
                '{3}: {4}'.format(
                    smdb_choice.Name,
                    elec.format_apparent(doc, copy_total),
                    elec.format_apparent(doc, source_total),
                    _instance_display_name(copy_link) if copy_link is not None else 'its link',
                    ', '.join(foreign) if foreign else 'none'))

    output.print_md('**[4] Done.**')


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
