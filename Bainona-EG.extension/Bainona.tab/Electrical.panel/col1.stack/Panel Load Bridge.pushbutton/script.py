# -*- coding: utf-8 -*-
"""Version = 1.7.0.0
Date    = 01.01.2027

Panel Load Bridge -- feed one board (an MDP or an SMDP) with the SMDPs, DPs,
D.S and busbars of this model and of its links.

Electrical circuits cannot cross a link boundary: ElectricalSystem.Create()
needs every element in one document, and Revit's electrical engine does not
evaluate linked elements at all. A panel's load is computed purely from what
is circuited downstream of it, and its load parameters are read-only -- so a
DP pasted into a federated model with nothing wired into it reports zero.
That is why a federated panel schedule comes out empty, and why a host-side
stand-in is the only route to a native one.

How-To:

    1. Pick the board to feed: a host MDP or SMDP. Pick where to look:
       "This level only" (default for an SMDP) or "All levels" (default for
       an MDP), and the workset for new elements.
    2. One grid lists everything that board can take. An MDP takes SMDPs,
       DPs, D.S and busbars; an SMDP takes SMDPs, DPs and D.S. Use the chips
       above the grid to show or hide a kind, or Host / Links rows.
       - Host boards and D.S are connected to the board. One fed by another
         board starts unticked; ticking it moves it.
       - Linked SMDPs and busbars are copied in with the DPs they feed.
       - Linked DPs get a stand-in with carrier families (naming pattern
         and tower/link filter work as before).
       - Linked D.S are copied in and given a circuit from the board.
       A row that already feeds the board, directly or higher up, is
       greyed out: connecting it would make a loop.
    3. If a kind is wrong, change it in the Kind column. The choice is
       remembered for that family and type; press Rescan to read again.
    4. Tick what you want and Build. Read the "Compare with source" table
       at the end: every copy next to the linked panel it copies. Running
       it again updates the loads of boards already copied and leaves their
       name, feeder, position and circuits alone.

Since 1.3.0.0 the tool copies only the board out of the link and carries
the load on tiny geometry-free families that ship with the tool. A linked
D.S is the one device copied whole: it is a single fixture whose own power
connector carries its load.

No real device is copied for a board. Before 1.3.0.0 the tool borrowed one per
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
- [01.01.2027] 1.7.0.0 -- Leftover loads: deleting a copied board in Revit leaves its small load families behind, on a circuit with no panel, and pasting a board or its loads brings in loads with no circuit; copying the board again then doubled them. The tool now counts them when it starts and offers to delete them with their empty circuits. Loads on a panel are never touched. Confirmed in Revit 2024.2 on the live FDM model: 866 loads deleted, 289 copied boards unchanged.
- [31.12.2026] 1.6.3.0 -- Running it again on boards already copied changes only their loads: the carriers' load and power factor are written and carriers are added for a load type that is new in the source; the name, feeder, position, workset and circuits the team set are left alone. A load type that left the source no longer stops the run. A linked SMDP's direct load gets its own diversity (without the DPs it feeds), so the copy matches the source's demand. A circuit that ends at an empty control panel is counted (45 kW was missing on ESMDB-B2). A failed update rolls back that board only and the run goes on. Carrier families renamed in the model (BEC_Load_...) are reused instead of loading a second set, and a real device wired to a board is never treated as a carrier. Compare with source gets a Load after diversity column. Tested in Revit 2024.2 on a copy of the FDM model. Shared lib files changed, full Revit restart required.
- [02.12.2026] 1.6.2.0 -- Theme: thin divider under the grid toolbar; the workset box matches the board box (Field Atlas Blue, Light and Dark).
- [09.12.2026] 1.6.1.0 -- Duplicate distribution systems merged: every Build ends by pointing each board that uses a renamed copy ("230/400V-3PH 37", one was made per copied DP; 242 in the FDM model) at the model's own system of that name, then deleting the copies. Only exact copies (same phase, wires and voltages) are merged; the whole step rolls back if a board would lose a circuit. The filter chips use the shared OAFilterChip style. Confirmed live on the FDM model: 232 boards moved, 242 copies deleted, 3827 circuits before and after, 7 systems left.
- [10.12.2026] 1.6.0.0 -- One "feed this board" flow replaces the two modes: pick a host MDP or SMDP and This level only / All levels, then one grid with kind and Host/Links filter chips offers host and linked SMDPs, DPs, D.S and busbars (an SMDP may feed another SMDP, a loop is refused), a Kind dropdown remembered per family and type with Rescan, D.S circuits created or moved, linked D.S copied on the model's own type and tagged OA_PANEL_BRIDGE|DS|, and busbar copies tagged |BUSBAR|. Tested in Revit on the FDM model: host SMDP, busbar and D.S into MDB-01, linked SMDP and linked D.S copied (160 kW checked), SMDP into SMDP, loop refused, This level only, Kind override with Rescan, linked-DP update. Not tried yet: connecting a host DP, a linked busbar, re-running on an existing D.S copy.
- [09.12.2026] 1.5.2.0 -- Copied boards no longer bring a renamed duplicate family (IBA_DB1, DB-EP 2, ...SURFACE1, 06 WAY SMDB 2): when the model already has the same family and type name, the copy is switched to the model's own type before it is wired, and the renamed family is deleted once nothing uses it. When the model's type of that name has different numbers or switching to it changes the connector voltage (06 WAY SMDB is 415 V in the FDM model, 400 V in the podium link; its Voltage parameter is text) the copy keeps the link's family and the report says why. Copies made before this keep their family.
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
import re
import traceback

import clr

from System.Collections.Generic import List

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    CheckoutStatus,
    CopyPasteOptions,
    DuplicateTypeAction,
    Element,
    ElementId,
    ElementTransformUtils,
    FailureProcessingResult,
    FailureSeverity,
    Family,
    FamilyInstance,
    FamilyInstanceFilter,
    FamilySource,
    FamilySymbol,
    FilteredElementCollector,
    IDuplicateTypeNamesHandler,
    IFailuresPreprocessor,
    IFamilyLoadOptions,
    ModelUpdatesStatus,
    StorageType,
    SubTransaction,
    Transaction,
    Transform,
    TransactionGroup,
    UnitTypeId,
    UnitUtils,
    Workset,
    WorksharingUtils,
    XYZ,
)
from Autodesk.Revit.DB.Electrical import (
    DistributionSysType,
    ElectricalSystem,
    PanelScheduleView,
)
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
    connect_run_order,
    distribute_classification_load,
    parse_slots,
    round_robin_order,
    slot_fit,
)
from bainona.panel_roles import (
    ROLE_LABELS,
    final_kind,
    kind_key,
    load_kind_overrides,
    role_with_override,
    tower_code,
)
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
LOAD_FAMILY_NAME = re.compile(r'^(PLB|BEC)_Load_', re.I)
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

# The user's remembered kinds ({"<family> : <type>": "SMDP" | "DP" | "D.S" |
# "Busbar" | "Ignore"}), read from %APPDATA% by main() before every scan and
# applied before the name guess wherever a kind is decided.
_KIND_OVERRIDES = {}

# What each board takes, as panel_roles roles.
ALLOWED_KINDS = {
    'MDP': ('SMDP', 'DP', 'DS', 'BUSBAR'),
    'SMDP': ('SMDP', 'DP', 'DS'),
}


def _set_kind_overrides(overrides):
    _KIND_OVERRIDES.clear()
    _KIND_OVERRIDES.update(overrides or {})


def _log_override_problem(message):
    output.print_md(u'&nbsp;&nbsp;&nbsp;[WARN] {0}'.format(message))


def _is_fixture(elem):
    try:
        cat = elem.Category
        return (cat is not None and
                id_int(cat.Id) == int(BuiltInCategory.OST_ElectricalFixtures))
    except Exception:
        return False


def _family_and_type(elem):
    family_name = ''
    try:
        family_name = elem.Symbol.Family.Name or ''
    except Exception:
        pass
    return (family_name, _type_name(elem))


def _element_kind(elem):
    """SMDP, MDP, BUSBAR, DS, DP, IGNORE, or None for one placed element.

    A saved override for its family : type wins over the name guess; then
    the category decides: a busbar only from Electrical Equipment, a D.S from
    Fixtures or Equipment, and a fixture that is not a D.S is never offered.
    """
    family_name, type_name = _family_and_type(elem)
    role = role_with_override(family_name, type_name, _KIND_OVERRIDES)
    return final_kind(role, elec.is_electrical_equipment(elem),
                      _is_fixture(elem))


def _collect_electrical_fixtures(document):
    """Every placed OST_ElectricalFixtures instance (D.S candidates)."""
    try:
        return list(FilteredElementCollector(document)
                    .OfCategory(BuiltInCategory.OST_ElectricalFixtures)
                    .WhereElementIsNotElementType()
                    .ToElements())
    except Exception:
        return []


def _panel_role(elem):
    """The element's kind (see _element_kind); None for Ignore."""
    kind = _element_kind(elem)
    return None if kind == 'IGNORE' else kind


def _type_name(elem):
    """Best-effort type name (kind detection and the no-board diagnostic)."""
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


def collect_mdp_choices(levels):
    """Host panels named as MDP, regardless of whether they have circuits.

    The level is worked out as for an SMDP (_level_of), so "This level only"
    works for an MDP too.
    """
    choices = []
    for equip in elec.collect_electrical_equipment(doc):
        if _is_standin(equip):
            continue
        if _panel_role(equip) != 'MDP':
            continue
        ds_name, located = elec.distribution_system_info(equip)
        if not located:
            ds_name = '(not reported by this family)'
        level_id, level_name = _level_of(equip, levels)
        choices.append(SmdbChoice(
            id_int(equip.Id), elec.get_panel_name(equip) or _elem_name(equip),
            level_id, level_name, elec.get_max_slots(equip), ds_name,
            role='MDP'))
    choices.sort(key=lambda choice: choice.Name)
    return choices


def _is_standin(elem):
    """True for a Fill stand-in (tag OA_PANEL_BRIDGE|<link inst>|<dp>)."""
    tag = _comments(elem)
    return tag.startswith(COMMENTS_TAG + '|') and len(tag.split('|')) == 3


def _plb_copy_marker(elem):
    """'SMDP' / 'BUSBAR' / 'DS' for a tagged copy of a linked element, else None."""
    parts = _comments(elem).split('|')
    if len(parts) == 4 and parts[0] == COMMENTS_TAG and \
            parts[1] in ('SMDP', 'BUSBAR', 'DS'):
        return parts[1]
    return None


# =============================================================================
# ONE SCAN  --  everything the chosen board can feed
# =============================================================================

def _feeder_ancestors(target):
    """Id ints of the target and of every board above it.

    Walks BaseEquipment of each feeder circuit upward, at most 50 hops, so a
    board can never be fed by something it already (indirectly) feeds.
    """
    out = set()
    if target is None:
        return out
    out.add(id_int(target.Id))
    current = target
    for _hop in range(50):
        board = _feeder_board(current)
        if board is None:
            break
        board_id = id_int(board.Id)
        if board_id in out:
            break
        out.add(board_id)
        current = board
    return out


def _loop_status(target_choice, elem_id):
    if elem_id == target_choice.Id:
        return u'this is {0} itself -- would make a loop'.format(
            target_choice.Name)
    return u'feeds {0} already -- would make a loop'.format(target_choice.Name)


def _host_feed_status(elem, target_choice, ancestors):
    """(status, selected, tickable) for a host element the target may feed."""
    elem_id = id_int(elem.Id)
    if elem_id in ancestors:
        return (_loop_status(target_choice, elem_id), False, False)
    base = _feeder_board(elem)
    if base is None:
        return ('will connect', True, True)
    if id_int(base.Id) == target_choice.Id:
        return ('already connected', False, False)
    return (u'fed by {0}; selecting this row moves it to {1}'.format(
        _panel_name(base), target_choice.Name), False, True)


def _copy_feed_status(old_copy, target_choice, ancestors):
    """(status suffix, selected, tickable) for a linked row's existing copy."""
    copy_id = id_int(old_copy.Id)
    if copy_id in ancestors:
        return (u'; ' + _loop_status(target_choice, copy_id), False, False)
    parent = _feeder_board(old_copy)
    if parent is not None and id_int(parent.Id) != target_choice.Id:
        return (u'; fed by {0}; selecting this row moves it to {1}'.format(
            _panel_name(parent), target_choice.Name), False, True)
    if parent is not None:
        return (u'; already connected', True, True)
    return (u'', True, True)


def _finish_row(row, elem, kind):
    """Display kind, Kind dropdown and the override key for one row."""
    label = ROLE_LABELS.get(kind, kind)
    row.Kind = label
    row.KindChoice = label
    if _is_fixture(elem):
        # A fixture is only ever a D.S (category rule); offer just that.
        row.KindOptions = ['D.S', 'Ignore']
    family_name, type_name = _family_and_type(elem)
    row.type_key = kind_key(family_name, type_name)
    return row


def _display_load(elem, loads=None):
    """Load column text for a board: its connected total, else the carried sum."""
    total = _read_double(elem, 'RBS_ELEC_PANEL_TOTALLOAD_PARAM')
    if total is None and loads:
        total = sum(loads.values())
    return elec.format_apparent(doc, total) if total is not None else u''


def _ds_load(elem):
    """(apparent load in internal units or None, Load column text) of a D.S.

    The connector's apparent load is what a circuit will carry. The POWER
    parameter is shown only when the connector cannot be read, and only for
    display (its units are the family's, not checked here).
    """
    try:
        value = elec._connector_apparent_load(elem)
    except Exception:
        value = None
    if value is not None:
        return (value, elec.format_apparent(doc, value))
    owners = [elem]
    try:
        owners.append(elem.Symbol)
    except Exception:
        pass
    for owner in owners:
        for name in ('POWER', 'Power'):
            try:
                param = owner.LookupParameter(name)
                if param is not None and param.HasValue:
                    return (None, u'{0} (POWER)'.format(
                        param.AsValueString() or u'?'))
            except Exception:
                continue
    return (None, u'')


def _ds_poles(elem, type_name):
    """Poles of a D.S circuit: its own circuit if it has one, else 1 for a
    1PH type name, else 3. Used only for the capacity estimate."""
    feeder = elec.feeder_circuit(elem)
    if feeder is not None:
        try:
            return int(feeder.PolesNumber)
        except Exception:
            pass
    if '1PH' in (type_name or u'').upper().replace(' ', ''):
        return 1
    return 3


def _ds_name(elem):
    """A D.S has no panel name: Mark plus type name, or the type name."""
    name = elec.get_panel_name(elem)
    if name:
        return name
    mark = u''
    try:
        param = elem.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)
        mark = (param.AsString() or u'') if param is not None else u''
    except Exception:
        mark = u''
    type_name = _type_name(elem) or _elem_name(elem)
    return u'{0}  ({1})'.format(mark, type_name) if mark else type_name


def scan_candidates(target_choice, level_scope, existing, kind_overrides):
    """Every SMDP, DP, D.S and busbar the chosen board can feed, as grid rows.

    MDP takes SMDP, DP, D.S, Busbar; SMDP takes SMDP, DP, D.S. Sources:
        host SMDP / busbar / DP / D.S   -> route host_panel / host_ds
            (connect, or move a feeder: unticked, the status names the board)
        linked SMDP / busbar            -> route linked_panel
            (copied with the DPs it feeds, as Connect always did)
        linked DP                       -> route linked_dp (the old Fill rows)
        linked D.S                      -> route linked_ds (copied, then circuited)
    level_scope 'level' keeps only candidates on the target's level (host
    element level, or the transformed linked point's host level). A
    candidate that already feeds the target, directly or higher up, is shown
    disabled: connecting it would make a loop.

    Returns (rows, classifications, notes); notes end with one line per
    reason a candidate was dropped, with its count.
    """
    _set_kind_overrides(kind_overrides)
    allowed = ALLOWED_KINDS.get(target_choice.Role, ALLOWED_KINDS['SMDP'])
    target = doc.GetElement(make_id(target_choice.Id))
    ancestors = _feeder_ancestors(target)
    levels = get_all_levels(doc)
    rows = []
    dp_rows = []
    classifications = set()
    notes = []
    dropped = {}

    def drop(reason):
        dropped[reason] = dropped.get(reason, 0) + 1

    def not_taken(where, kind):
        drop(u'{0} {1}: not fed by an {2}'.format(
            where, ROLE_LABELS.get(kind, kind), target_choice.Role))

    only_level = level_scope == 'level'
    target_level = target_choice.LevelId
    if only_level and target_level == INVALID_INT:
        notes.append(u'the level of {0} could not be worked out; looking on '
                     u'all levels'.format(target_choice.Name))
        only_level = False

    # ---- host ---------------------------------------------------------------
    host_name_counts = {}
    host_elems = (elec.collect_electrical_equipment(doc) +
                  _collect_electrical_fixtures(doc))
    for elem in host_elems:
        if _is_standin(elem):
            continue  # a DP stand-in is listed by its linked DP row
        kind = _element_kind(elem)
        if kind in ('SMDP', 'BUSBAR'):
            host_key = _panel_name(elem).lower()
            host_name_counts[host_key] = host_name_counts.get(host_key, 0) + 1
        if kind is None:
            if elec.is_electrical_equipment(elem):
                drop(u'host equipment: no SMDP / MDP / DP / D.S / busbar in '
                     u'its family or type name')
            continue
        if kind == 'IGNORE':
            drop(u'host: kind set to Ignore')
            continue
        if kind not in allowed:
            not_taken(u'host', kind)
            continue
        level_id, level_name = _level_of(elem, levels)
        if only_level and level_id != target_level:
            drop(u'host {0}: not on level {1}'.format(
                ROLE_LABELS.get(kind, kind), target_choice.LevelName or '?'))
            continue
        status, selected, tickable = _host_feed_status(
            elem, target_choice, ancestors)
        is_ds = kind == 'DS'
        row = BridgeRow(
            link_name='Federated host', link_instance_id=0,
            linked_dp_id=id_int(elem.Id),
            dp_name=_ds_name(elem) if is_ds else _panel_name(elem),
            level_id=level_id, level_name=level_name, loads_internal={},
            load_display={}, notes=[], source='Host', tickable=tickable,
            status=status, route='host_ds' if is_ds else 'host_panel')
        row.IsSelected = selected
        row.existing_id = id_int(elem.Id)
        if is_ds:
            row.ds_load, row.LoadText = _ds_load(elem)
            row.ds_poles = _ds_poles(elem, _type_name(elem))
        else:
            row.LoadText = _display_load(elem)
        rows.append(_finish_row(row, elem, kind))

    # ---- links: read each file once, project onto every placement -----------
    grouped, unloaded = get_loaded_link_instances_by_type(doc)
    nested_by_id = {}
    try:
        placements, placement_notes = collect_nested_placements(doc)
        for placement in placements:
            nested_by_id[id_int(placement.leaf_id)] = placement
        notes.extend(placement_notes or [])
    except Exception as ex:
        notes.append(u'Nested link ancestry unavailable; Source shows only '
                     u'the link instance name ({0}).'.format(ex))
    planned_names = set()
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
        link_name = getattr(link_doc, 'Title', 'link {0}'.format(type_id))
        # Copies are never taken out of an Overlay link nested in another
        # link (as Connect did); its DPs are still offered (as Fill did).
        nested_overlay = any(_is_nested_overlay_link(i) for i in instances)
        if nested_overlay:
            notes.append(u'nested overlay link: only its DPs are offered: '
                         u'{0}'.format(_instance_display_name(instances[0])))

        boards = []
        dps = []
        switches = []
        for elem in (elec.collect_electrical_equipment(link_doc) +
                     _collect_electrical_fixtures(link_doc)):
            kind = _element_kind(elem)
            if kind is None:
                if elec.is_electrical_equipment(elem):
                    drop(u'linked equipment: no SMDP / MDP / DP / D.S / '
                         u'busbar in its family or type name')
                continue
            if kind == 'IGNORE':
                drop(u'linked: kind set to Ignore')
                continue
            if kind not in allowed:
                not_taken(u'linked', kind)
                continue
            if kind == 'DP':
                if not elec.is_panel(elem):
                    drop(u'linked DP: has no circuits')
                    continue
                loads, panel_notes = elec.loads_by_classification(
                    elem, has_carrier=has_carrier_family)
                if not loads:
                    drop(u'linked DP: carries no circuited load')
                    continue
                dps.append((elem, loads, panel_notes, elec.phase_loads(elem),
                            elec.panel_diversity(elem)))
            elif nested_overlay:
                drop(u'linked {0}: in a nested overlay link'.format(
                    ROLE_LABELS.get(kind, kind)))
            elif kind == 'DS':
                switches.append(elem)
            else:
                loads, load_notes = elec.loads_by_classification_direct(elem)
                boards.append((elem, kind, loads, load_notes))
        if not (boards or dps or switches):
            continue

        instance_sources = [_instance_display_name(i) for i in instances]
        for inst in instances:
            try:
                transform = inst.GetTotalTransform()
            except Exception as ex:
                notes.append(u'skipped placement {0}: transform unavailable '
                             u'({1})'.format(_instance_display_name(inst), ex))
                continue
            source = _source_text(inst, nested_by_id)
            others = [v for v in instance_sources
                      if v != _instance_display_name(inst)]

            for panel, kind, loads, load_notes in boards:
                row = _linked_board_row(
                    inst, transform, panel, kind, loads, load_notes,
                    link_name, source, others, existing, target_choice,
                    ancestors, levels, host_name_counts, planned_names)
                if only_level and row.level_id != target_level:
                    drop(u'linked {0}: not on level {1}'.format(
                        row.Kind, target_choice.LevelName or '?'))
                    continue
                rows.append(row)
                classifications.update(loads.keys())

            for elem in switches:
                row = _linked_ds_row(inst, transform, elem, link_name,
                                     source, existing, target_choice,
                                     ancestors, levels)
                if only_level and row.level_id != target_level:
                    drop(u'linked D.S: not on level {0}'.format(
                        target_choice.LevelName or '?'))
                    continue
                rows.append(row)

            for elem, loads, panel_notes, phases, diversity in dps:
                row = _make_row(inst, transform, elem, loads, panel_notes,
                                link_name, levels, existing, phases,
                                diversity, source)
                if row is None:
                    drop(u'linked DP: no location to place a stand-in at')
                    continue
                if only_level and row.level_id != target_level:
                    drop(u'linked DP: not on level {0}'.format(
                        target_choice.LevelName or '?'))
                    continue
                dp_rows.append(_finish_row(row, elem, 'DP'))
                classifications.update(loads.keys())

    # Linked DP rows: the old Fill statuses, then the loop guard. A DP that
    # an offered linked SMDP / busbar feeds is built under that copy.
    validate_rows(dp_rows, target_choice)
    with_board = set()
    for row in rows:
        for child in getattr(row, 'child_rows', None) or []:
            with_board.add((child.link_instance_id, child.linked_dp_id))
    for row in dp_rows:
        if (row.link_instance_id, row.linked_dp_id) in with_board:
            drop(u'linked DP: copied with the SMDP / busbar that feeds it')
            continue
        if row.existing_id is not None and row.existing_id in ancestors:
            row.Status = _loop_status(target_choice, row.existing_id)
            row.IsSelected = False
            row.IsTickable = False
        _set_dp_load_text(row)
        rows.append(row)

    # A tagged copy of a linked board or D.S is listed by its linked row;
    # drop its host row. An orphan copy (no link row) stays a host row.
    linked_copy_ids = set(r.existing_id for r in rows
                          if r.route in ('linked_panel', 'linked_ds') and
                          r.existing_id is not None)
    rows = [r for r in rows
            if not (r.IsHost and r.existing_id in linked_copy_ids)]

    for inst in unloaded:
        notes.append(u'skipped unloaded link: {0}'.format(
            getattr(inst, 'Name', 'unloaded link')))
    for reason in sorted(dropped):
        notes.append(u'{0} x {1}'.format(dropped[reason], reason))
    return (rows, sorted(classifications), notes)


def _set_dp_load_text(row):
    row.LoadText = elec.format_apparent(doc, row.total_internal())


def _linked_board_row(inst, transform, panel, kind, loads, load_notes,
                      link_name, source, others, existing, target_choice,
                      ancestors, levels, host_name_counts, planned_names):
    """One linked SMDP / busbar placement, copied with the DPs it feeds.

    Same row as Connect SMDPs to the MDP built; a busbar copy is tagged
    OA_PANEL_BRIDGE|BUSBAR|<link inst>|<panel> instead of |SMDP|.
    """
    # A copy made while the kind was the other one (kind changed since) is
    # still this board's copy: update it rather than copy a second one.
    other = 'SMDP' if kind == 'BUSBAR' else 'BUSBAR'
    old_copy = (existing.get((kind, id_int(inst.Id), id_int(panel.Id))) or
                existing.get((other, id_int(inst.Id), id_int(panel.Id))))
    status = 'copy exists -> update' if old_copy is not None else 'will copy'
    selected, tickable = True, True
    if old_copy is not None:
        suffix, selected, tickable = _copy_feed_status(
            old_copy, target_choice, ancestors)
        status += suffix
    if others:
        status += u'; same file also placed at {0}'.format(', '.join(others))
    name = elec.get_panel_name(panel) or _elem_name(panel)
    linked_point = _location_point(panel)
    host_point = (transform.OfPoint(linked_point)
                  if linked_point is not None else None)
    level = (_host_level(host_point.Z, levels)
             if host_point is not None else None)
    name_key = name.lower()
    host_count = host_name_counts.get(name_key, 0)
    if ((old_copy is None and host_count > 0) or
            (old_copy is not None and host_count > 1) or
            name_key in planned_names):
        status += '; duplicate host panel name'
    planned_names.add(name_key)
    child_rows, child_notes = _child_dp_rows(
        inst, transform, panel, name, link_name, levels, existing, source)
    if child_rows:
        status += u'; + {0} DP(s) it feeds: {1}'.format(
            len(child_rows), ', '.join(c.PanelName for c in child_rows))
    display = dict((cls, elec.format_apparent(doc, value))
                   for cls, value in loads.items())
    row = BridgeRow(
        link_name=link_name, link_instance_id=id_int(inst.Id),
        linked_dp_id=id_int(panel.Id), dp_name=name,
        level_id=(id_int(level.Id) if level is not None else INVALID_INT),
        level_name=_elem_name(level) if level is not None else '',
        loads_internal=loads, load_display=display,
        notes=load_notes, existing_id=(id_int(old_copy.Id)
                                       if old_copy is not None else None),
        phase_totals=_direct_phase_totals(panel),
        # The carriers hold only the direct load; each fed DP brings its own.
        diversity=elec.direct_panel_diversity(panel), source=source,
        status=status, tickable=tickable, route='linked_panel')
    # An existing copy keeps the name the team gave it; the source name
    # above still drives the duplicate-host-name check.
    row.PanelName = (_panel_name(old_copy) if old_copy is not None
                     else name)
    row.host_point = host_point
    row.IsSelected = selected
    row.child_rows = child_rows
    row.LoadText = _display_load(panel, loads)
    _finish_row(row, panel, kind)
    direct_total = sum(loads.values())
    output.print_md(
        '&nbsp;&nbsp;&nbsp;{0} / {1} ({2}): direct load {3}; DPs it '
        'feeds, copied with it: {4}.'.format(
            source, name, row.Kind, elec.format_apparent(doc, direct_total),
            ', '.join('{0} ({1})'.format(
                c.PanelName, elec.format_apparent(doc, c.total_internal()))
                for c in child_rows) or 'none'))
    for note in load_notes + child_notes:
        output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;{0}'.format(note))
    return row


def _linked_ds_row(inst, transform, elem, link_name, source, existing,
                   target_choice, ancestors, levels):
    """One linked D.S placement: copied into the host, then circuited.

    A D.S its link feeds from an SMDP, busbar or DP starts unticked: a copy
    of that board already carries this load as direct carrier load, so
    copying the D.S too would count it twice.
    """
    key = ('DS', id_int(inst.Id), id_int(elem.Id))
    old_copy = existing.get(key)
    status = 'copy exists -> update' if old_copy is not None else 'will copy'
    selected, tickable = True, True
    if old_copy is not None:
        suffix, selected, tickable = _copy_feed_status(
            old_copy, target_choice, ancestors)
        status += suffix
    link_board = _feeder_board(elem)
    if link_board is not None:
        status += u'; in its link fed by {0}'.format(_panel_name(link_board))
        if _panel_role(link_board) in ('SMDP', 'BUSBAR', 'DP'):
            status += (u' -- a copy of that board already carries this load; '
                       u'tick only if that board is not copied')
            selected = False
    point = _location_point(elem)
    host_point = transform.OfPoint(point) if point is not None else None
    level = (_host_level(host_point.Z, levels)
             if host_point is not None else None)
    row = BridgeRow(
        link_name=link_name, link_instance_id=id_int(inst.Id),
        linked_dp_id=id_int(elem.Id), dp_name=_ds_name(elem),
        level_id=(id_int(level.Id) if level is not None else INVALID_INT),
        level_name=_elem_name(level) if level is not None else '',
        loads_internal={}, load_display={}, notes=[],
        existing_id=(id_int(old_copy.Id) if old_copy is not None else None),
        source=source, status=status, tickable=tickable, route='linked_ds')
    row.host_point = host_point
    row.IsSelected = selected
    row.ds_load, row.LoadText = _ds_load(elem)
    row.ds_poles = _ds_poles(elem, _type_name(elem))
    return _finish_row(row, elem, 'DS')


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
                if not elec.is_panel(element):
                    # Feeds nothing: its load is on this board's carriers.
                    continue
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
        if not elements or not all(elec.passes_load_on(e)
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
            # A child DP the team re-fed to another board stays there.
            created, msg, dp = build_one(child, smdp_copy, workset_id,
                                         allow_move=False)
            commit(sub)
            if dp is not None:
                panels.append(dp)
            lines.append(u'{0} > DP {1}: {2}'.format(
                row.PanelName, child.PanelName,
                msg if msg not in ('created', 'updated')
                else ('copied' if created else 'updated')))
        except Exception as ex:
            safe_rollback(sub)
            if 'REVIT-180706' in str(ex):
                # Every circuit would come out at 0 V: stop, as for a board.
                raise
            lines.append(u'FAIL {0} > DP {1}: {2}'.format(
                row.PanelName, child.PanelName, ex))
    return (lines, panels)


def _source_of_standin(panel):
    """The linked panel a tagged stand-in or SMDP copy was made from, or None.

    Tags: OA_PANEL_BRIDGE|<link inst>|<dp> and
    OA_PANEL_BRIDGE|SMDP|<link inst>|<panel> (|BUSBAR| for a busbar). A D.S
    copy (|DS|) is a fixture with no panel totals and is checked on its own.
    """
    parts = _comments(panel).split('|')
    if not parts or parts[0] != COMMENTS_TAG:
        return None
    try:
        if len(parts) == 3:
            inst_id, src_id = int(parts[1]), int(parts[2])
        elif len(parts) == 4 and parts[1] in ('SMDP', 'BUSBAR'):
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

    Connected load, estimated demand, load after diversity (the copy's
    feeder against the source's estimated demand) and the load on each
    phase, copy / source, as Revit computes them on each side -- the same
    figures the two panel schedules print. A cell off by more than 0.01 kVA and 0.5 % is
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
        # Load after diversity: what the board above reads off the copy's
        # feeder (apparent x the power factor that carries the diversity).
        feeder = elec.feeder_circuit(panel)
        feeder_pf = (elec.circuit_power_factor(feeder)
                     if feeder is not None else None)
        after_diversity = (elec.circuit_apparent_load(feeder) * feeder_pf
                           if feeder_pf is not None else None)
        pairs = [
            ('Connected', _read_double(panel, 'RBS_ELEC_PANEL_TOTALLOAD_PARAM'),
             _read_double(source, 'RBS_ELEC_PANEL_TOTALLOAD_PARAM')),
            ('Est. demand', _read_double(panel, 'RBS_ELEC_PANEL_TOTALESTLOAD_PARAM'),
             _read_double(source, 'RBS_ELEC_PANEL_TOTALESTLOAD_PARAM')),
            ('Load after diversity', after_diversity,
             _read_double(source, 'RBS_ELEC_PANEL_TOTALESTLOAD_PARAM')),
        ]
        got_phases = elec.phase_loads(panel) or {}
        src_phases = elec.phase_loads(source) or {}
        # Always three phase cells, so a missing phase cannot shift columns.
        for phase in ('A', 'B', 'C'):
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
    header = ['Panel', 'Connected', 'Est. demand', 'Load after diversity',
              'Phase A', 'Phase B', 'Phase C', 'Result']
    lines = ['| ' + ' | '.join(header) + ' |',
             '|' + '---|' * len(header)]
    value_columns = len(header) - 2
    for name, cells, off in sorted(rows, key=lambda r: r[0]):
        cells = (cells + ['n/a'] * value_columns)[:value_columns]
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
    if _plb_copy_marker(panel) in ('SMDP', 'BUSBAR'):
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
        if getattr(row, 'route', '') in ('host_ds', 'linked_ds'):
            # A D.S takes one feeder of its own poles and has no carriers.
            board = _feeder_board(child) if child is not None else None
            if board is None or id_int(board.Id) != id_int(target.Id):
                target_demands.append(getattr(row, 'ds_poles', 3) or 3)
            continue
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
        problems.append('feeder BaseEquipment is not the selected board')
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

    # Feeding runs the connect part and the linked-DP part one after the
    # other; the second must reuse the workset the first created.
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
    choice.Id = created['id']
    choice.CreateName = None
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
    """Index DP stand-ins and SMDP / busbar / D.S copies by source identity.

    Keys: (link inst, dp) for a DP stand-in, (marker, link inst, source) for
    a copy, marker SMDP, BUSBAR or DS. D.S copies are usually Electrical
    Fixtures, so fixtures are read too.
    """
    found = {}
    for equip in (elec.collect_electrical_equipment(doc) +
                  _collect_electrical_fixtures(doc)):
        tag = _comments(equip)
        if not tag.startswith(COMMENTS_TAG):
            continue
        parts = tag.split('|')
        try:
            if len(parts) == 3:  # T7 DP tag
                key = (int(parts[1]), int(parts[2]))
            elif len(parts) == 4 and parts[1] in ('SMDP', 'BUSBAR', 'DS'):
                key = (parts[1], int(parts[2]), int(parts[3]))
            else:
                continue
        except ValueError:
            continue
        found[key] = equip
    return found


# =============================================================================
# LINK HELPERS
# =============================================================================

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
    if existing_elem is not None:
        # Show the stand-in's current name: an update never renames it.
        row.PanelName = _panel_name(existing_elem)
    row.host_point = host_pt
    return row


# =============================================================================
# PRE-FLIGHT VALIDATION
# =============================================================================

def family_name(classification):
    return FAMILY_PREFIX + classification


def family_path(classification):
    return os.path.join(FAMILY_DIR, family_name(classification) + '.rfa')


# Classification -> bool, kept for one run: asked for every mixed circuit.
_HAS_CARRIER = {}


def has_carrier_family(classification):
    """True when the .rfa ships with the tool or the model has the family,
    under its own or a renamed name."""
    if classification not in _HAS_CARRIER:
        _HAS_CARRIER[classification] = (
            os.path.isfile(family_path(classification)) or
            _model_carrier_family(classification) is not None)
    return _HAS_CARRIER[classification]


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


def build_one(row, target_smdb, workset_id, allow_move=True):
    """Create or update one stand-in DP. Assumes an open transaction.

    An update writes only the carriers' load and power factor and adds
    carriers for a classification that is new in the source: the team works
    on a stand-in after it is copied (name, circuits, position, workset), so
    nothing else is touched. A failed load or diversity write raises, so the
    row's transaction rolls back and the old values stay. allow_move=False
    leaves a stand-in fed by another board where it is.

    Returns (created_bool, message, panel_element). Raises on a failure
    worth aborting for.
    """
    if row.existing_id is not None:
        existing = doc.GetElement(make_id(row.existing_id))
        if existing is not None:
            if _comments(existing) != _tag_value(row):
                tag_err = _tag(existing, row)
                if tag_err:
                    raise Exception(tag_err)
            ws_param = existing.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
            panel_workset_id = (ws_param.AsInteger()
                                if (ws_param and not ws_param.IsReadOnly)
                                else workset_id)
            # New carriers go beside the stand-in where it stands now.
            point = _location_point(existing)
            if point is not None:
                row.host_point = point
            existing_carriers = _carriers_of(existing)
            carriers, new_ordered, skipped, voltage_problem = (
                _ensure_carriers_placed(
                    existing, row, panel_workset_id,
                    existing_carriers=existing_carriers))
            notes = []
            problems = _write_loads(
                existing, row, carriers, notes=notes,
                movable_ids=set(id_int(c.Id) for c in new_ordered))
            problems.extend(_write_diversity(existing, row, carriers,
                                             notes=notes))
            if problems:
                raise Exception('; '.join(problems))
            messages = list(notes)
            if voltage_problem:
                messages.append(voltage_problem)
            for item in skipped:
                messages.append(
                    'load dropped, no carrier family for {0}'.format(item))
            # Only a ticked row reaches here, so a stand-in fed by another
            # board was deliberately chosen to move (validate_rows left it
            # unticked). A child DP of a linked SMDP passes allow_move=False.
            feeder_result = _circuit_to_panel(existing, target_smdb,
                                              allow_move=allow_move)
            if feeder_result != 'already connected':
                messages.append(feeder_result)
            return (False, '; '.join(messages) if messages else 'updated',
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

    notes = []
    problems = _write_loads(new_dp, row, carriers, notes=notes)
    problems.extend(_write_diversity(new_dp, row, carriers, notes=notes))
    problems.extend(notes)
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
        # Only a new copy is named; an existing one keeps the team's name.
        name_problem = _write_name(panel, row)
        if name_problem:
            raise Exception('could not preserve linked SMDP panel name: '
                            '{0}'.format(name_problem))

    # Carriers are placed beside the host copy (new or updated), as build_one
    # places them beside the stand-in DP.
    row.host_point = _location_point(panel)
    if row.host_point is None:
        raise Exception('the host SMDP copy has no location point to place '
                        'carriers at')
    carrier_workset_id = workset_id
    if not created:
        # New carriers join the copy on the workset the team keeps it on.
        ws_param = panel.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
        if ws_param and not ws_param.IsReadOnly:
            carrier_workset_id = ws_param.AsInteger()
    carriers, ordered, skipped, voltage_problem = _ensure_carriers_placed(
        panel, row, carrier_workset_id, existing_carriers=_carriers_of(panel))
    # On an update only the carriers added now may have their circuits moved.
    movable_ids = (None if created
                   else set(id_int(c.Id) for c in ordered))
    notes = []
    problems = (_write_loads(panel, row, carriers, notes=notes,
                             movable_ids=movable_ids)
                if carriers else [])
    if carriers:
        problems.extend(_write_diversity(panel, row, carriers, notes=notes))
    if voltage_problem:
        problems.append(voltage_problem)
    for item in skipped:
        problems.append('direct load dropped, no carrier family for {0}'.format(item))
    feeder_result = _circuit_to_panel(panel, target_mdp,
                                      allow_move=bool(row.IsSelected))
    if problems:
        raise Exception('; '.join(problems))
    return (created, '; '.join([feeder_result] + notes), panel)


def _connect_ds(ds, target):
    """Put a D.S on a circuit from the target board. Assumes an open transaction.

    No circuit: one is created on its power connector and given the target.
    A circuit with no board (made without picking a panel): that circuit is
    given the target. A circuit from another board: moved (only ticked rows
    get here). Revit's refusal (voltage, poles, no free slot) comes back as
    an exception naming both sides, so the row fails and the run goes on.
    """
    feeder = elec.feeder_circuit(ds)
    base = None
    if feeder is not None:
        try:
            base = feeder.BaseEquipment
        except Exception:
            base = None
    try:
        if feeder is not None and base is None:
            _guard_voltage(feeder)
            try:
                feeder.SelectPanel(target)
            except Exception as ex:
                raise Exception('{0} [{1}]'.format(
                    ex, _describe(target, ds, feeder)))
            return 'connected (its circuit had no board)'
        return _circuit_to_panel(ds, target, allow_move=True)
    except Exception as ex:
        if 'REVIT-180706' in str(ex):
            raise
        raise Exception(
            'Revit refused to put this D.S on {0} -- usually its voltage or '
            'number of poles does not match the board, or the board has no '
            'free slot: {1}'.format(_panel_name(target), ex))


def build_linked_ds(row, target, workset_id):
    """Copy (or reuse the copy of) one linked D.S and circuit it to the target.

    Assumes an open transaction. The copy is the fixture itself (the
    category it has in the link), switched to the model's own type of the
    same family and type name, tagged OA_PANEL_BRIDGE|DS|<link inst>|<src>
    and put on the chosen workset. Returns (created, message, element).
    """
    ds = (doc.GetElement(make_id(row.existing_id))
          if row.existing_id is not None else None)
    created = ds is None
    if ds is None:
        link_inst = doc.GetElement(make_id(row.link_instance_id))
        if link_inst is None:
            raise Exception('linked D.S source placement no longer exists')
        link_doc = link_inst.GetLinkDocument()
        if link_doc is None:
            raise Exception('linked D.S source is no longer loaded')
        source = link_doc.GetElement(make_id(row.linked_dp_id))
        if source is None:
            raise Exception('the D.S is no longer in its link')
        ds = _copy_one(link_doc, row.linked_dp_id,
                       link_inst.GetTotalTransform(), _copy_options(),
                       elec.is_electrical_equipment(source),
                       reuse_host_type=True)
        if ds is None:
            raise Exception('could not copy the D.S out of the link')
        _set_workset(ds, workset_id)
        tag_error = _tag(ds, row)
        if tag_error:
            raise Exception(tag_error)
        _regen()
    result = _connect_ds(ds, target)
    return (created, result, ds)


def _verify_ds_copy(row, ds):
    """A copied D.S circuit must carry what its source connector carries.

    Returns a problem line, or None when they agree within 1 VA.
    """
    feeder = elec.feeder_circuit(ds) if ds is not None else None
    if feeder is None:
        return 'load check: the copy has no circuit'
    got = elec.circuit_apparent_load(feeder)
    source, _link_doc = _source_panel(row)
    want = None
    if source is not None:
        try:
            want = elec._connector_apparent_load(source)
        except Exception:
            want = None
    if want is None:
        return 'load check: the source D.S connector load could not be read'
    if abs(got - want) > _va_internal(1.0):
        return 'load mismatch: circuit {0}, source connector {1}'.format(
            elec.format_apparent(doc, got), elec.format_apparent(doc, want))
    return None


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


# Revit's internal unit of electric potential: 1 V = 10.7639... internal
# (ft-based), read off a 400 V board whose connector reports 4305.56.
_INTERNAL_PER_VOLT = 10.763910416709722


def _connector_voltage(elem):
    """Voltage on the element's first electrical connector (internal units),
    or None. The type's "Voltage" parameter can be plain text that drives
    nothing; the connector is what a circuit is checked against."""
    try:
        connectors = list(elem.MEPModel.ConnectorManager.Connectors)
    except Exception:
        return None
    for conn in connectors:
        try:
            info = conn.GetMEPConnectorInfo()
            if info is None:
                continue
            value = info.GetConnectorParameterValue(
                ElementId(BuiltInParameter.RBS_ELEC_VOLTAGE))
            if value is not None:
                return float(value.Value)
        except Exception:
            continue
    return None


def _volts(internal):
    return int(round(internal / _INTERNAL_PER_VOLT))


def _use_host_type(elem, host_sym, fam_name, type_name, differences,
                   source_voltage=None):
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
    so the link's own family is kept and the run says so. The same holds
    when the switch changes the connector voltage: the FDM model's own
    "06 WAY SMDB" gives 415 V where the podium link's gives 400 V (its
    "Voltage" parameter is text, so the type comparison cannot see it), and
    Revit then refuses the 400 V MDP feeder. The copy is switched back.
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
        now = _connector_voltage(elem)
        if (source_voltage is not None and now is not None and
                abs(now - source_voltage) > 0.5 * _INTERNAL_PER_VOLT):
            elem.ChangeTypeId(incoming.Id)
            _regen()
            output.print_md(
                u'&nbsp;&nbsp;&nbsp;kept the link\'s own "{0} : {1}": the '
                u'model\'s type of that name is {2} V, the link\'s is {3} V'
                .format(fam_name, type_name, _volts(now),
                        _volts(source_voltage)))
            return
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


def _copy_one(link_doc, source_id_int, transform, opts, want_equipment,
              reuse_host_type=None):
    """Copy a single element out of a linked document into the host.

    Returns the copied element, or None. A copy can bring dependents along,
    so the result is filtered by category rather than assumed to be one id.
    The copy is put on the host's own family type when one with the same
    family and type name exists (see _use_host_type). reuse_host_type None
    means "same as want_equipment" (boards); a D.S copy passes True so a
    fixture also lands on the model's own BEC-ELE-ISO type.
    """
    if reuse_host_type is None:
        reuse_host_type = want_equipment
    host_sym, fam_name, type_name, differences = _host_symbol_like(
        link_doc, source_id_int)
    try:
        source_voltage = _connector_voltage(
            link_doc.GetElement(make_id(source_id_int)))
    except Exception:
        source_voltage = None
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
    if reuse_host_type and chosen is not None:
        _use_host_type(chosen, host_sym, fam_name, type_name, differences,
                       source_voltage)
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


_DS_SUFFIX_RE = re.compile(r'^(.*\S)\s+(\d+)$')


def _dsys_name(ds):
    try:
        return Element.Name.GetValue(ds) or ''
    except Exception:
        return ''


def _ds_signature(ds):
    """What makes two distribution systems interchangeable for a panel."""
    def volts(vt):
        return round(vt.ActualValue, 3) if vt is not None else None
    try:
        config = str(ds.ElectricalPhaseConfiguration)
    except Exception:
        config = None
    return (str(ds.ElectricalPhase), config, str(ds.NumWires),
            volts(ds.VoltageLineToLine), volts(ds.VoltageLineToGround))


def _duplicate_distribution_systems():
    """{duplicate id int: original} for "<name> <N>" copies of "<name>".

    Copying a DP out of a link brings the link's distribution system with it,
    and Revit renames it ("230/400V-3PH 37") instead of reusing the model's
    own, so every stand-in ended up with a private copy (242 in the FDM
    model). A copy counts as a duplicate only when the model has a system
    with the base name AND phase, configuration, wires and both voltages are
    equal. Two differently named systems with the same numbers (220/400V-3PH
    and 230/400V-3PH) are never merged: the name is the designer's choice.
    """
    systems = list(FilteredElementCollector(doc).OfClass(DistributionSysType))
    by_name = {}
    for ds in systems:
        name = _dsys_name(ds)
        if name:
            by_name.setdefault(name, []).append(ds)
    found = {}
    for ds in systems:
        match = _DS_SUFFIX_RE.match(_dsys_name(ds))
        if not match or match.group(1) not in by_name:
            continue
        original = sorted(by_name[match.group(1)], key=lambda d: id_int(d.Id))[0]
        if original.Id == ds.Id:
            continue
        if _ds_signature(original) == _ds_signature(ds):
            found[id_int(ds.Id)] = original
    return found


def _feeds(elem):
    try:
        return len(list(elem.MEPModel.GetAssignedElectricalSystems() or []))
    except Exception:
        return None


def merge_duplicate_distribution_systems():
    """Point every board at the original system, then delete the copies.

    Runs at the end of every build, so it also tidies copies made by earlier
    versions. One transaction, rolled back whole if a board loses a circuit
    or deleting a copy would take anything else with it.
    """
    duplicates = _duplicate_distribution_systems()
    if not duplicates:
        return
    boards = list(FilteredElementCollector(doc)
                  .OfCategory(BuiltInCategory.OST_ElectricalEquipment)
                  .WhereElementIsNotElementType())
    t = Transaction(doc, 'Panel Load Bridge -- merge duplicate distribution systems')
    _quiet(t)
    try:
        t.Start()
        moved = 0
        for board in boards:
            p = elec.find_distribution_system_param(board)
            if p is None:
                continue
            original = duplicates.get(id_int(p.AsElementId()))
            if original is None or p.IsReadOnly:
                continue
            before = _feeds(board)
            p.Set(original.Id)
            doc.Regenerate()
            if _feeds(board) != before:
                raise Exception('{0} lost a circuit when its distribution system '
                                'was swapped'.format(_panel_name(board)))
            moved += 1
        still_used = set()
        for board in boards:
            p = elec.find_distribution_system_param(board)
            if p is not None:
                still_used.add(id_int(p.AsElementId()))
        doomed = [k for k in duplicates if k not in still_used]
        ids = List[ElementId]()
        for k in doomed:
            ids.Add(make_id(k))
        deleted = set(id_int(e) for e in doc.Delete(ids)) if doomed else set()
        extra = deleted - set(doomed)
        if extra:
            raise Exception('deleting the copies would also delete {0} other '
                            'element(s)'.format(len(extra)))
        commit(t)
        output.print_md('Distribution systems: {0} board(s) moved to the '
                        "model's own system, {1} duplicate(s) deleted "
                        '("230/400V-3PH 37" and the like).'.format(moved, len(doomed)))
    except Exception as ex:
        safe_rollback(t)
        output.print_md('**[WARN] Duplicate distribution systems left as they '
                        'were: {0}**'.format(ex))


# =============================================================================
# LEFTOVER LOADS
# =============================================================================
#
# Revit keeps a board's carriers when somebody deletes the board: they stay on
# a circuit with no panel. Pasting a board or its carriers brings in carriers
# with no circuit at all. Either way no panel uses them, and the next run
# places new ones.

def _panel_less_circuits(carrier):
    """The carrier's circuits when none has a panel; None when one has, or
    when they cannot be read (a load is never deleted on doubt)."""
    try:
        circuits = list(carrier.MEPModel.GetElectricalSystems() or [])
        if any(c.BaseEquipment is not None for c in circuits):
            return None
        return circuits
    except Exception:
        return None


def _is_shipped_load(inst):
    """True only for the tool's own load families (PLB_Load_* / BEC_Load_*).

    Stricter than _is_carrier, because these get deleted: a project parameter
    called BEC Bridge Load would make every real fixture look like a carrier.
    """
    return (_is_carrier(inst) and
            inst.LookupParameter(VOLTAGE_PARAM) is not None and
            LOAD_FAMILY_NAME.match(_elem_name(inst.Symbol.Family)) is not None)


def _loose_carriers():
    """{carrier id int: (carrier, [circuit id ints])} for loads no panel uses.

    Left out: pinned, grouped or nested carriers, and any whose circuit also
    holds something that stays (a real device waiting for a panel).
    """
    is_carrier_family = {}
    found = {}
    members = {}
    for inst in (FilteredElementCollector(doc)
                 .OfCategory(BuiltInCategory.OST_ElectricalFixtures)
                 .OfClass(FamilyInstance)
                 .WhereElementIsNotElementType()):
        family_id = id_int(inst.Symbol.Family.Id)
        if family_id not in is_carrier_family:
            is_carrier_family[family_id] = _is_shipped_load(inst)
        if not is_carrier_family[family_id]:
            continue
        if (inst.Pinned or id_int(inst.GroupId) != INVALID_INT or
                inst.SuperComponent is not None):
            continue
        circuits = _panel_less_circuits(inst)
        if circuits is None:
            continue
        for circuit in circuits:
            members[id_int(circuit.Id)] = [id_int(e.Id) for e in circuit.Elements]
        found[id_int(inst.Id)] = (inst, [id_int(c.Id) for c in circuits])
    # A load left out keeps its circuit, which keeps the other loads on it.
    while True:
        shared = set(c for c, elems in members.items()
                     if any(e not in found for e in elems))
        out = [k for k, v in found.items() if any(c in shared for c in v[1])]
        if not out:
            return found
        for k in out:
            del found[k]


def _not_editable(elem_id):
    """Why this user cannot delete the element, or None.

    A detached copy has no other users, and asking Revit there took minutes.
    """
    if not doc.IsWorkshared or doc.IsDetached:
        return None
    if (WorksharingUtils.GetCheckoutStatus(doc, elem_id) ==
            CheckoutStatus.OwnedByOtherUser):
        info = WorksharingUtils.GetWorksharingTooltipInfo(doc, elem_id)
        return 'borrowed by {0}'.format(info.Owner or 'another user')
    if (WorksharingUtils.GetModelUpdatesStatus(doc, elem_id) in
            (ModelUpdatesStatus.UpdatedInCentral,
             ModelUpdatesStatus.DeletedInCentral)):
        return 'changed in the central file (reload latest first)'
    return None


def offer_leftover_cleanup():
    """Ask to delete the loads no panel uses. Silent when there are none."""
    try:
        loose = _loose_carriers()
    except Exception as ex:
        output.print_md('**[WARN] Leftover loads were not checked: '
                        '{0}**'.format(ex))
        return
    if not loose:
        return
    answer = TaskDialog.Show(
        __title__,
        '{0} Panel Load Bridge load(s) in this model are not connected to any '
        'panel. This happens when a copied board is deleted or pasted.\n\n'
        'No panel uses them, so no total changes. Press No if you '
        'disconnected a board on purpose and will connect it again.\n\n'
        'Delete them?'.format(len(loose)),
        TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No,
        TaskDialogResult.No)
    if answer != TaskDialogResult.Yes:
        output.print_md('{0} leftover load(s) kept: no panel uses '
                        'them.'.format(len(loose)))
        return
    try:
        delete_leftover_loads(loose)
    except Exception as ex:
        output.print_md('**[ERROR] Leftover loads were not deleted: '
                        '{0}**'.format(ex))


def delete_leftover_loads(loose):
    """Delete the loose carriers and their empty circuits in one undo step.

    Rolled back whole if Revit would take a board, another fixture or another
    circuit with them.
    """
    skipped = {}
    doomed = {}
    for key, (carrier, circuit_ids) in loose.items():
        why = _not_editable(carrier.Id)
        for circuit_id in circuit_ids:
            why = why or _not_editable(make_id(circuit_id))
        if why:
            skipped[why] = skipped.get(why, 0) + 1
        else:
            doomed[key] = circuit_ids
    for why in sorted(skipped):
        output.print_md('**[SKIP] {0} leftover load(s) {1}.**'.format(
            skipped[why], why))
    if not doomed:
        return
    circuits = set(c for ids in doomed.values() for c in ids)
    # A skipped load may share its circuit with a deleted one: keep that one.
    kept_circuits = set(c for key, (_e, ids) in loose.items()
                        if key not in doomed for c in ids)
    circuits -= kept_circuits
    keep = set()
    for category in (BuiltInCategory.OST_ElectricalEquipment,
                     BuiltInCategory.OST_ElectricalFixtures,
                     BuiltInCategory.OST_ElectricalCircuit):
        for elem_id in (FilteredElementCollector(doc).OfCategory(category)
                        .WhereElementIsNotElementType().ToElementIds()):
            keep.add(id_int(elem_id))
    keep -= set(doomed)
    keep -= circuits

    t = Transaction(doc, 'Panel Load Bridge -- remove leftover loads')
    _quiet(t)
    try:
        t.Start()
        # Circuits go in the same call: on their own, each emptied one
        # raises a warning.
        ids = List[ElementId]()
        for key in list(doomed) + list(circuits):
            ids.Add(make_id(key))
        deleted = set(id_int(e) for e in doc.Delete(ids))
        lost = deleted & keep
        if lost:
            raise Exception('{0} other electrical element(s) would be deleted '
                            'too'.format(len(lost)))
        commit(t)
    except Exception:
        safe_rollback(t)
        raise
    output.print_md('**[OK] {0} leftover load(s) deleted, with {1} empty '
                    'circuit(s).**'.format(len(doomed), len(deleted & circuits)))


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
        # The feeder circuit has no panel (disconnected, or made without
        # picking one). It holds the board's only power connector, so it is
        # given the parent instead of creating a second circuit. Only an
        # existing copy gets here; its loads must still update if Revit
        # refuses.
        try:
            feeder.SelectPanel(parent)
            return 'connected'
        except Exception as ex:
            return ('WARN its feeder circuit has no panel and could not be '
                    'connected to {0}: {1}'.format(_panel_name(parent), ex))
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


def _param_double(elem, name):
    """A Double instance parameter's value, or None when unreadable."""
    try:
        p = elem.LookupParameter(name)
        return float(p.AsDouble()) if p is not None else None
    except Exception:
        return None


def _write_loads(dp_elem, row, carriers=None, notes=None, movable_ids=None):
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

    `notes` (optional list) receives harmless information: carriers zeroed
    for a classification that left the source, and a classification with no
    carrier (the caller already reports that load as dropped). Without it
    those lines are returned with the problems, as before.

    `movable_ids` (set of carrier id ints) limits which carriers' circuits
    the phase split may re-make or switch: on an update only the carriers
    added in this run. None = all (a new board).

    Returns a list of human-readable problems, empty on full success.
    """
    problems = []
    if notes is None:
        notes = problems
    if carriers is None:
        carriers = _carriers_of(dp_elem)

    # PLB-1 (L1): On a re-run, zero out carriers for any classification no
    # longer in the source DP (or whose load dropped to <= 0). They stay in
    # place, to be reused if the classification comes back. Noted only when
    # one still held a load, so later re-runs stay quiet.
    for classification in sorted(carriers.keys()):
        if classification not in row.loads_internal or row.loads_internal[classification] <= 0:
            held_load = False
            for carrier in carriers[classification]:
                before = _param_double(carrier, CARRIER_LOAD_PARAM)
                if before is not None and abs(before) > 1e-9:
                    held_load = True
                ok, reason = _raw_set(carrier, CARRIER_LOAD_PARAM, 0.0)
                if not ok:
                    problems.append(
                        '{0}: could not zero carrier load ({1})'.format(
                            classification, reason))
            if held_load:
                notes.append(
                    '{0}: classification no longer in source, carriers '
                    'zeroed'.format(classification))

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
            notes.append('no carrier for {0}'.format(classification))

    targets, phase_problem = _phase_targets(dp_elem, row, carriers, resolved,
                                            movable_ids)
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


def _phase_targets(dp_elem, row, carriers, resolved, movable_ids=None):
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
    # On an update only the carriers added in this run may be moved: the
    # team's existing circuits (numbers, slots, phases) are left alone.
    if movable_ids is None:
        movable = list(range(len(ordered)))
    else:
        movable = [slot for slot, (_cls, _index, carrier) in enumerate(ordered)
                   if id_int(carrier.Id) in movable_ids]
        fixed = [slot for slot in range(len(ordered)) if slot not in movable]
        fixed_ordered = [ordered[slot] for slot in fixed]
        fixed_phase_of = dict((k, phase_of.get(slot))
                              for k, slot in enumerate(fixed))
        if _needs_rephase(fixed_ordered, fixed_phase_of, wanted):
            output.print_md(
                '&nbsp;&nbsp;&nbsp;WARN {0}: existing carriers do not cover '
                'every loaded phase, so its phase split will differ from the '
                'source; existing circuits were left alone'.format(
                    _panel_name(dp_elem)))
    sub_ordered = [ordered[slot] for slot in movable]
    sub_phase_of = dict((k, phase_of.get(slot))
                        for k, slot in enumerate(movable))
    if _needs_rephase(sub_ordered, sub_phase_of, wanted):
        note = _rephase_carriers(dp_elem, sub_ordered, sub_phase_of, wanted)
        phase_of, problem = _probe_phases(dp_elem, ordered)
        if problem:
            return ({}, problem)
        sub_phase_of = dict((k, phase_of.get(slot))
                            for k, slot in enumerate(movable))
        still = _needs_rephase(sub_ordered, sub_phase_of, wanted)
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
    except _ReslotFailed:
        # Circuits are already gone: committing would lose their loads.
        raise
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
    # From here on a failure leaves carriers with no circuit; it must roll
    # the row back, never come back as a note.
    try:
        _regen()
        order = sorted(range(len(ordered)), key=lambda s: assigned[s])
        _circuit_carriers(dp_elem, [ordered[s][2] for s in order])
        _regen()
    except Exception as ex:
        raise _ReslotFailed(
            'phase split: carrier circuits were deleted but could not be '
            're-made ({0})'.format(ex))
    return 'phase split: re-made {0} carrier circuit(s) in phase order'.format(
        len(ordered))


class _ReslotFailed(Exception):
    """Re-making carrier circuits failed after the old ones were deleted."""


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


def _write_diversity(dp_elem, row, carriers=None, notes=None):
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

    `notes` (optional list) receives the "diversity above 1, left at 1.0"
    note; without it the note is returned with the problems, as before.

    Returns a list of human-readable problems, empty on full success.
    """
    problems = []
    if notes is None:
        notes = problems
    wanted, note = _wanted_power_factor(row)
    if note:
        notes.append(note)
    if carriers is None:
        carriers = _carriers_of(dp_elem)

    for classification in sorted(carriers.keys()):
        if (row.loads_internal.get(classification) or 0.0) <= 0.0:
            # Zeroed: a power factor on no load changes nothing, and a family
            # without the parameter must not fail the board over it.
            continue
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

    Only an element with the BEC Bridge Load parameter is a carrier: a real
    device or fixture somebody wired to the board must never be zeroed,
    written or counted.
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
            if elec.is_electrical_equipment(elem) or not _is_carrier(elem):
                continue
            found.setdefault(names[0], []).append(elem)
    return found


def _is_carrier(elem):
    try:
        return elem.LookupParameter(CARRIER_LOAD_PARAM) is not None
    except Exception:
        return False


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


# Classification -> family id int of the carriers already in the model, from
# one scan per run (see _carrier_families_in_use). Re-checked on use.
_CARRIER_FAMILY_IDS = {}
_CARRIER_SCAN_DONE = []


def _carrier_families_in_use():
    """Fill _CARRIER_FAMILY_IDS once per run from the placed carriers.

    The team renamed the shipped families (PLB_Load_<CLS> -> BEC_Load_<CLS>,
    LIGTHING -> LIGHTING), so a carrier family is found by what its
    instances are: Electrical Fixtures with BEC Bridge Load, whose own
    circuit reports one classification. The parameter is checked once per
    family, and a family is read once, because the model has thousands of
    fixtures.
    """
    if _CARRIER_SCAN_DONE:
        return
    _CARRIER_SCAN_DONE.append(True)
    is_carrier_family = {}
    done_families = set()
    try:
        instances = (FilteredElementCollector(doc)
                     .OfCategory(BuiltInCategory.OST_ElectricalFixtures)
                     .OfClass(FamilyInstance)
                     .WhereElementIsNotElementType())
    except Exception:
        return
    for inst in instances:
        try:
            family = inst.Symbol.Family
            family_id = id_int(family.Id)
        except Exception:
            continue
        if family_id in done_families:
            continue
        if family_id not in is_carrier_family:
            is_carrier_family[family_id] = _is_carrier(inst)
        if not is_carrier_family[family_id]:
            done_families.add(family_id)
            continue
        mep = elec.get_mep_model(inst)
        try:
            circuits = list(mep.GetElectricalSystems() or []) if mep else []
        except Exception:
            circuits = []
        for circuit in circuits:
            names = elec.circuit_classifications(circuit)
            if len(names) == 1:
                _CARRIER_FAMILY_IDS.setdefault(names[0], family_id)
                done_families.add(family_id)
                break


def _model_carrier_family(classification):
    """The carrier Family the model already has for a classification, or None.

    Looked up as PLB_Load_<cls>, then BEC_Load_<cls>, then the family of the
    carriers already placed for that classification.
    """
    for name in (family_name(classification),
                 'BEC_Load_' + classification):
        family = _find_family(name)
        if family is not None:
            return family
    _carrier_families_in_use()
    family_id = _CARRIER_FAMILY_IDS.get(classification)
    if family_id is None:
        return None
    family = doc.GetElement(make_id(family_id))
    return family if isinstance(family, Family) else None


def ensure_carrier_family(classification):
    """The carrier FamilySymbol for a load classification, loaded if needed.

    Returns (symbol, why): symbol is None when there is no usable family and
    `why` says so. Needs an open transaction, because loading and activating
    a family are both writes.

    A family already in the project is reused as it is, even renamed (see
    _model_carrier_family); the .rfa is loaded only when the model has none,
    so a second family set is never added. It is reloaded only by
    reload_carrier_family, when a carrier turns out to lack BEC Bridge PF
    (a family loaded by an earlier version of the tool).
    """
    symbol = None
    cached, cached_name = _SYMBOL_IDS.get(classification, (None, None))
    if cached is not None:
        found = doc.GetElement(make_id(cached))
        # A family loaded in a transaction that rolled back is gone, and its
        # id may belong to another carrier family by now: check the name too.
        if (isinstance(found, FamilySymbol) and
                _elem_name(found.Family) == cached_name):
            symbol = found

    if symbol is None:
        family = _model_carrier_family(classification)
        name = (_elem_name(family) if family is not None
                else family_name(classification))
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

    _SYMBOL_IDS[classification] = (id_int(symbol.Id),
                                   _elem_name(symbol.Family))
    return (symbol, '')


def reload_carrier_family(classification):
    """Reload a carrier family over the copy already in the project.

    Upgrades a family loaded by an earlier version of the tool (one without
    BEC Bridge PF). The overwrite keeps every instance, its circuit and its
    BEC Bridge Load / Voltage values; the new parameter arrives at 1.0.
    Needs an open transaction. Returns a problem string, or None on success.

    A model whose carrier family for this classification was renamed is not
    reloaded: the .rfa would arrive as a second family beside it.
    """
    name = family_name(classification)
    current = _model_carrier_family(classification)
    if current is not None and _elem_name(current) != name:
        return ('the model uses the renamed carrier family "{0}"; '
                'families/{1}.rfa was not loaded, as it would add a second '
                'family -- add {2} to "{0}" by hand'.format(
                    _elem_name(current), name, PF_PARAM))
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
        if not p.Set(_tag_value(row)):
            return 'failed to write Comments parameter'
    except Exception as ex:
        return 'could not set identity tag: {0}'.format(ex)
    return None


def _tag_value(row):
    """The Comments tag a row's copy carries (an update compares against it)."""
    route = getattr(row, 'route', '')
    marker = None
    if route == 'linked_panel':
        marker = 'BUSBAR' if row.Kind == 'Busbar' else 'SMDP'
    elif route == 'linked_ds':
        marker = 'DS'
    if marker is not None:
        return '{0}|{1}|{2}|{3}'.format(
            COMMENTS_TAG, marker, row.link_instance_id, row.linked_dp_id)
    return '{0}|{1}|{2}'.format(
        COMMENTS_TAG, row.link_instance_id, row.linked_dp_id)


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
    """Build every ticked row except linked DPs into the chosen board.

    Host SMDP / busbar / DP: connect or move its feeder. Linked SMDP /
    busbar: copy with the DPs it feeds. Host D.S: create or move its power
    circuit. Linked D.S: copy, then circuit. One transaction per row inside
    one TransactionGroup; a failing row rolls back alone.

    Returns (built panels for compare_with_source, carry_on). carry_on is
    False when the run was cancelled or stopped, so the linked-DP part is
    not started.
    """
    target_mdp = doc.GetElement(make_id(mdp_choice.Id))
    if target_mdp is None:
        output.print_md('**[ERROR] Target board no longer exists.**')
        return ([], False)
    selected = [row for row in rows if row.IsSelected and row.IsTickable]
    if not selected:
        return ([], True)
    host_routes = ('host_panel', 'host_ds')
    connect_count = sum(1 for row in selected
                        if row.route in host_routes and
                        row.Status == 'will connect')
    move_count = sum(1 for row in selected
                     if 'selecting this row moves' in row.Status)
    copy_count = sum(1 for row in selected
                     if row.route == 'linked_panel' and row.existing_id is None)
    ds_copy_count = sum(1 for row in selected
                        if row.route == 'linked_ds' and row.existing_id is None)
    update_count = sum(1 for row in selected
                       if row.route in ('linked_panel', 'linked_ds') and
                       row.existing_id is not None)
    dp_count = sum(len(getattr(row, 'child_rows', None) or [])
                   for row in selected if row.route == 'linked_panel')
    prompt = ('Feed {0} ({1}):\n\n'
              '  connect {2} host board(s) / D.S\n'
              '  move {3} from another board\n'
              '  copy {4} linked SMDP(s) / busbar(s), with the {5} DP(s) '
              'they feed\n'
              '  copy {6} linked D.S\n'
              '  update {7} existing copy/copies\n\n'
              'Rows marked fed by another board will be MOVED. Confirm each '
              'moved feeder in the grid before continuing.'
              .format(mdp_choice.Name, mdp_choice.Role, connect_count,
                      move_count, copy_count, dp_count, ds_copy_count,
                      update_count))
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
        output.print_md('**[SKIP] Cancelled before connecting; nothing was '
                        'built.**')
        return ([], False)

    workset_id = ensure_workset(workset_choice)

    group = TransactionGroup(doc, 'Panel Load Bridge -- Feed {0}'.format(
        mdp_choice.Name))
    group.Start()
    log = []
    succeeded = failed = 0
    stopped = None
    processed_rows = []
    compare_panels = []
    try:
        # The first NEW linked SMDP / busbar copy is the pilot: committed and
        # verified before any later row, and its failure stops the run.
        # Updates of existing copies go first; one that fails rolls back
        # alone and the run carries on.
        order, pilot = connect_run_order(selected)
        for index, row in enumerate(order):
            tx = Transaction(doc, 'Panel Load Bridge -- {0}'.format(row.PanelName))
            _quiet(tx)
            try:
                tx.Start()
                child_log, child_panels = [], []
                if row.route == 'host_panel':
                    result = _circuit_to_panel(
                        doc.GetElement(make_id(row.existing_id)), target_mdp,
                        allow_move=bool(row.IsSelected))
                    panel = doc.GetElement(make_id(row.existing_id))
                elif row.route == 'host_ds':
                    panel = doc.GetElement(make_id(row.existing_id))
                    if panel is None:
                        raise Exception('the D.S is no longer in the model')
                    result = _connect_ds(panel, target_mdp)
                elif row.route == 'linked_ds':
                    created, result, panel = build_linked_ds(
                        row, target_mdp, workset_id)
                    if created:
                        result = 'copied; {0}'.format(result)
                else:
                    created, result, panel = build_linked_smdp(
                        row, target_mdp, workset_id)
                    child_log, child_panels = _build_child_dps(
                        row, panel, workset_id)
                commit(tx)
                succeeded += 1
                processed_rows.append((row, panel))
                if row.route not in ('host_ds', 'linked_ds'):
                    compare_panels.append(panel)
                compare_panels.extend(child_panels)
                log.append('{0}: {1}'.format(row.PanelName, result))
                log.extend(child_log)
            except Exception as ex:
                safe_rollback(tx)
                failed += 1
                log.append('FAIL {0}: {1}'.format(row.PanelName, ex))
                if row is pilot:
                    stopped = 'First linked {0} failed; run stopped: {1}'.format(
                        row.Kind, ex)
                    break
                if 'REVIT-180706' in str(ex):
                    stopped = str(ex)
                    break
                continue
            if row is pilot:
                mismatches = _verify_linked_smdp_copy(row, panel, target_mdp)
                if mismatches:
                    stopped = 'First linked {0} verification failed: {1}'.format(
                        row.Kind, '; '.join(mismatches))
                    log.append('{0}: {1}'.format(row.PanelName, stopped))
                    break
            elif row.route == 'linked_panel' and row.existing_id is not None:
                for mismatch in _verify_linked_smdp_copy(row, panel,
                                                         target_mdp):
                    log.append('WARN {0}: {1}'.format(row.PanelName,
                                                      mismatch))
        assimilate(group)
    except Exception as ex:
        safe_rollback(group)
        output.print_md('**[ERROR] Run aborted, nothing kept:** {0}'.format(ex))
        return ([], False)

    output.print_md('## Feed {0} -- boards and D.S summary'.format(
        mdp_choice.Name))
    output.print_md('| Result | Count |\n|---|---:|\n| Completed | {0} |\n| Failed | {1} |'
                    .format(succeeded, failed))
    for row, panel in processed_rows:
        base = _feeder_board(panel)
        fed = base is not None and id_int(base.Id) == mdp_choice.Id
        output.print_md('&nbsp;&nbsp;&nbsp;{0} ({1}): feeder on {2}: {3}'.format(
            row.PanelName, row.Kind, mdp_choice.Name, 'yes' if fed else 'no'))
        if row.route == 'linked_panel':
            direct = _carrier_total(_carriers_of(panel))
            wanted = sum(row.loads_internal.values())
            output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;direct load check: {0} / {1}'
                            .format(elec.format_apparent(doc, direct),
                                    elec.format_apparent(doc, wanted)))
        elif row.route == 'linked_ds':
            problem = _verify_ds_copy(row, panel)
            output.print_md('&nbsp;&nbsp;&nbsp;&nbsp;{0}'.format(
                '**[WARN]** {0}'.format(problem) if problem
                else 'load check: circuit matches the source D.S'))
    for line in log:
        output.print_md('&nbsp;&nbsp;&nbsp;{0}'.format(line))
    if stopped:
        output.print_md('**[STOPPED] {0}**'.format(stopped))
        TaskDialog.Show(__title__, stopped)
        return (compare_panels, False)
    return (compare_panels, True)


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

    levels = get_all_levels(doc)
    _set_kind_overrides(load_kind_overrides(log=_log_override_problem))

    output.print_md('**[1] Reading host boards...**')
    smdb_choices = collect_smdb_choices(levels)
    mdp_choices = collect_mdp_choices(levels)
    board_choices = mdp_choices + smdb_choices
    if not board_choices:
        output.print_md('**Host electrical equipment inspected (up to 30):**')
        for item in HOST_EQUIPMENT_DIAGNOSTICS[:30]:
            output.print_md('&nbsp;&nbsp;&nbsp;{0}'.format(item))
        TaskDialog.Show(
            __title__,
            'No SMDP or MDP panel was found. The family or type name must '
            'contain SMDP (or SMDB) or MDP (or MDB, MSMDB, EMDB).\n\n'
            'Place or rename the SMDP or MDP board, then run the tool again.')
        return

    offer_leftover_cleanup()

    workset_choices = collect_workset_choices()

    grouped, unloaded = get_loaded_link_instances_by_type(doc)
    link_summary = '{0} loaded link file(s), {1} placement(s)'.format(
        len(grouped), sum(len(v) for v in grouped.values()))
    if unloaded:
        link_summary += '\n{0} unloaded link(s) will be skipped'.format(
            len(unloaded))

    setup = OA_PanelBridgeSetupWindow(
        board_choices, workset_choices, doc.IsWorkshared, link_summary)
    setup.ShowDialog()
    if setup.result_action != 'scan':
        output.print_md('**[SKIP] Cancelled.**')
        return

    target_choice = None
    for choice in board_choices:
        if choice.Id == setup.result_smdb_id:
            target_choice = choice
            break
    if target_choice is None:
        output.print_md('**[ERROR] Board no longer available.**')
        return

    level_scope = setup.result_level_scope
    if level_scope == 'level' and not levels:
        TaskDialog.Show(__title__, 'This model has no levels, so "This level '
                                   'only" cannot be used. Pick "All levels".')
        return
    scope_label = ('this level ({0})'.format(target_choice.LevelName or '?')
                   if level_scope == 'level' else 'all levels')
    workset_label = (setup.result_workset.Name
                     if setup.result_workset is not None else 'active')

    # An SMDP copy is filled from the link it came from (e.g. the podium
    # apartments), so the linked-DP filter starts on that link's Source
    # text; a host tower SMDP starts on its tower code. The user can clear
    # either. The filter never hides host rows or other kinds.
    target_board = doc.GetElement(make_id(target_choice.Id))
    copy_link = _smdp_copy_link(target_board) if target_board is not None else None
    if copy_link is not None:
        default_filter = _instance_display_name(copy_link)
    else:
        default_filter = tower_code(target_choice.Name) or u''
    allowed_labels = [ROLE_LABELS[k] for k in
                      ALLOWED_KINDS.get(target_choice.Role,
                                        ALLOWED_KINDS['SMDP'])]

    # Scan, show, and scan again whenever the grid closes with Rescan (a
    # Kind was changed and saved in the window).
    while True:
        overrides = load_kind_overrides(log=_log_override_problem)
        output.print_md('**[2] Scanning the model and its links for what '
                        '{0} can feed ({1})...**'.format(target_choice.Name,
                                                         scope_label))
        if overrides:
            output.print_md('&nbsp;&nbsp;&nbsp;{0} saved kind override(s) '
                            'applied.'.format(len(overrides)))
        existing = collect_existing_standins()
        rows, classifications, notes = scan_candidates(
            target_choice, level_scope, existing, overrides)
        for note in notes:
            output.print_md('&nbsp;&nbsp;&nbsp;[SKIP] {0}'.format(note))
        if not rows:
            TaskDialog.Show(
                __title__,
                'Nothing {0} can feed was found on {1}.\n\nThe report lists '
                'what was found and why it was left out. Try "All levels", '
                'or check the family / type names.'.format(
                    target_choice.Name, scope_label))
            return
        counts = {}
        for row in rows:
            counts[row.Kind] = counts.get(row.Kind, 0) + 1
        output.print_md('&nbsp;&nbsp;&nbsp;{0} row(s): {1}; {2} '
                        'classification(s): {3}'.format(
                            len(rows), ', '.join('{0} {1}'.format(k, counts[k])
                                                 for k in sorted(counts)),
                            len(classifications), ', '.join(classifications)))

        window = OA_PanelBridgeWindow(
            rows, classifications, target_choice, workset_label,
            default_filter, board_panel_names(target_choice.Id),
            allowed_kinds=allowed_labels, scope_label=scope_label)
        window.ShowDialog()
        if window.result_action == 'rescan':
            output.print_md('**Rescan: kinds changed in the grid.**')
            continue
        break

    if window.result_action != 'build':
        output.print_md('**[SKIP] Cancelled at the grid.**')
        return

    selected = list(window.result_rows)
    fill_rows = [r for r in selected if r.route == 'linked_dp']
    other_rows = [r for r in selected if r.route != 'linked_dp']
    built = []
    carry_on = True
    if other_rows:
        output.print_md('**[3] Connecting and copying {0} board(s) / D.S '
                        'into {1}...**'.format(len(other_rows),
                                               target_choice.Name))
        panels, carry_on = run_connect_mode(other_rows, target_choice,
                                            setup.result_workset)
        built.extend(panels)
    if fill_rows and carry_on:
        built.extend(run_fill_rows(
            fill_rows, [r for r in rows if r.route == 'linked_dp'],
            target_choice, setup.result_workset))
    elif fill_rows:
        output.print_md('**[SKIP] {0} linked DP(s) not built: the run above '
                        'was cancelled or stopped.**'.format(len(fill_rows)))
    compare_with_source(built)
    # Only a new copy brings a renamed distribution system; a run that only
    # updated existing copies must not re-point the team's boards.
    linked_routes = ('linked_panel', 'linked_dp', 'linked_ds')
    new_copy = any(
        (r.route in linked_routes and r.existing_id is None) or
        any(c.existing_id is None for c in getattr(r, 'child_rows', None) or [])
        for r in selected)
    if new_copy:
        merge_duplicate_distribution_systems()
    output.print_md('**[4] Done.**')


def run_fill_rows(selected, all_rows, target_choice, workset_choice):
    """Build linked-DP stand-ins under the target (the old Fill run).

    Same pilot, capacity prompt, one transaction per stand-in in one
    TransactionGroup, summary and SMDP-copy comparison as before; the
    "Compare with source" table is printed once by main() for the whole
    run. Returns the panels built or updated.
    """
    smdb_choice = target_choice
    rows = all_rows
    target_smdb = doc.GetElement(make_id(smdb_choice.Id))
    if target_smdb is None:
        output.print_md('**[ERROR] Target board no longer exists.**')
        return []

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
            return []
    workset_id = ensure_workset(workset_choice)
    output.print_md('**[3] Building {0} linked DP stand-in(s) into '
                    '{1}...**'.format(len(selected), smdb_choice.Name))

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
        return []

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

    return built_panels


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
