# -*- coding: utf-8 -*-
"""Version = 2.1

Panel Load Bridge -- build host stand-in DPs from linked DP panels.

Electrical circuits cannot cross a link boundary: ElectricalSystem.Create()
needs every element in one document, and Revit's electrical engine does not
evaluate linked elements at all. A panel's load is computed purely from what
is circuited downstream of it, and its load parameters are read-only -- so a
DP pasted into a federated model with nothing wired into it reports zero.
That is why a federated panel schedule comes out empty, and why a host-side
stand-in is the only route to a native one.

v2.0 borrows every part it needs out of the linked model; v2.1 makes the
result phase-accurate:

    1. pick the SMDB to fill
    2. for each linked DP on that board's level (the highest level at or
       below the panel, not the nearest), copy the DP itself plus real
       devices out of the link -- three per load classification, one per
       phase, when the source DP reports per-phase loads; otherwise one
    3. wire the devices into the copied DP, and the DP into the board
    4. write each classification's connected load onto its devices, split in
       the source panel's own phase ratio

Borrowing a real device rather than authoring a carrier family matters for
one specific reason: a connector's load classification is baked in at
family-authoring time and cannot be set from a project document. A device
that already serves that classification in the source model already has it
right, and its voltage and poles already agree with the DP it was designed
alongside.

The catch is that a real socket may have its load hard-coded rather than
parameter-driven, in which case writing a value changes nothing and the board
would report a plausible but wrong total. So one panel is built first and
checked against what Revit actually computes.

Which parameter drives a device's load is never guessed from its name. Every
plausible one is written and the PANEL is then re-read; a parameter that does
not move the panel is put back. If none of them does, the family really does
hard-code its load, and the tool saves an adjustable copy of that family
(EditFamily, an instance parameter hung off the connector's load) and builds
the panel again. Only if that also fails does the run stop.

All Revit writes live in this file. plb_window.py is pure UI.
"""

__title__ = 'Panel Load Bridge'
__author__ = 'Omar Abdelaziz'

import os
import tempfile
import traceback

import clr

from System.Collections.Generic import List

from Autodesk.Revit.DB import (
    BuiltInParameter,
    ConnectorElement,
    CopyPasteOptions,
    DuplicateTypeAction,
    Element,
    ElementId,
    ElementTransformUtils,
    FailureProcessingResult,
    FailureSeverity,
    FamilySource,
    FilteredElementCollector,
    GroupTypeId,
    IDuplicateTypeNamesHandler,
    IFailuresPreprocessor,
    IFamilyLoadOptions,
    SaveAsOptions,
    SpecTypeId,
    StorageType,
    Transaction,
    Transform,
    TransactionGroup,
    Workset,
    XYZ,
)
from Autodesk.Revit.DB.Electrical import ElectricalSystem
from Autodesk.Revit.UI import TaskDialog

from pyrevit import script as pyscript

from bainona import electrical as elec
from bainona.links import get_loaded_link_instances_by_type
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

# Stand-ins are tagged in Comments as OA_PANEL_BRIDGE|<link_inst_id>|<dp_id>.
# Encoding the source identity in the tag itself means re-runs can match an
# existing stand-in to its linked DP with no shared parameter and no separate
# bookkeeping file.
COMMENTS_TAG = 'OA_PANEL_BRIDGE'

# Parameter names tried, in order, when detecting which parameter on a
# borrowed device drives its connector's apparent load.
LOAD_PARAM_CANDIDATES = (
    'Apparent Load',
    'Apparent Power',
    'Load',
    'Electrical Load',
)

# How far apart borrowed carriers are spread, so they are individually
# selectable instead of stacked in one spot.
CARRIER_SPACING_FT = 0.5

# One carrier per phase. A borrowed device is single-pole, so its whole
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

class _SwallowWarnings(IFailuresPreprocessor):
    """Delete warnings so a large batch does not stall on modal dialogs.

    Errors are left alone -- they still surface and roll the transaction back,
    which is what we want. Only advisory warnings are suppressed.
    """

    def PreprocessFailures(self, failuresAccessor):
        try:
            for failure in failuresAccessor.GetFailureMessages():
                if failure.GetSeverity() == FailureSeverity.Warning:
                    failuresAccessor.DeleteWarning(failure)
        except Exception:
            pass
        return FailureProcessingResult.Continue


class _UseDestinationTypes(IDuplicateTypeNamesHandler):
    """Answer the duplicate-type prompt without a dialog.

    Copying a device out of a link brings its family and type. On the second
    and every later copy the type already exists in the host, and without
    this handler Revit stops the batch with a modal question every time.
    Reusing the destination type is also what we want -- one family per
    device kind, not two hundred near-identical copies of it.
    """

    def OnDuplicateTypeNamesFound(self, args):
        return DuplicateTypeAction.UseDestinationTypes


def _quiet(transaction):
    """Attach the warning-swallowing preprocessor to a transaction."""
    try:
        opts = transaction.GetFailureHandlingOptions()
        opts.SetFailuresPreprocessor(_SwallowWarnings())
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
        return (ElementId.InvalidElementId.IntegerValue, '')
    lvl = _host_level(pt.Z, levels)
    if lvl is None:
        return (ElementId.InvalidElementId.IntegerValue, '')
    return (lvl.Id.IntegerValue, _elem_name(lvl))


# =============================================================================
# BOARD + WORKSET COLLECTION
# =============================================================================

def collect_smdb_choices(levels):
    """Every host panel offered as a board to fill.

    Panels this tool built are excluded -- a stand-in must never become a
    target.
    """
    choices = []
    for equip in elec.collect_electrical_equipment(doc):
        if _comments(equip).startswith(COMMENTS_TAG):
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
            equip.Id.IntegerValue,
            elec.get_panel_name(equip) or _elem_name(equip),
            level_id,
            level_name,
            elec.get_max_slots(equip),
            ds_name,
        ))
    choices.sort(key=lambda s: (s.LevelName, s.Name))
    return choices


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
        out.append(WorksetChoice(existing[name].IntegerValue, name))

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
        created['id'] = ws.Id.IntegerValue
        t.Commit()
    except Exception as ex:
        if t.HasStarted():
            try:
                t.RollBack()
            except Exception:
                pass
        output.print_md('&nbsp;&nbsp;&nbsp;[WARN] Could not create workset '
                        '"{0}": {1}'.format(choice.CreateName, ex))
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
    """{(link_instance_id, linked_dp_id): host element} already built by us."""
    found = {}
    for equip in elec.collect_electrical_equipment(doc):
        tag = _comments(equip)
        if not tag.startswith(COMMENTS_TAG):
            continue
        parts = tag.split('|')
        if len(parts) != 3:
            continue
        try:
            key = (int(parts[1]), int(parts[2]))
        except ValueError:
            continue
        found[key] = equip
    return found


# =============================================================================
# LINK SCANNING  (scoped to the chosen board's level)
# =============================================================================

def scan_links(smdb_choice, levels, existing):
    """Read every linked DP on this board's level, and the devices to borrow.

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
        for equip in elec.collect_electrical_equipment(link_doc):
            if not elec.is_panel(equip):
                continue
            panel_count += 1
            loads, panel_notes = elec.loads_by_classification(equip)
            if not loads:
                excluded.add('{0}: "{1}" carries no circuited load'.format(
                    link_name, elec.get_panel_name(equip)
                    or _elem_name(equip)))
                continue
            devices = elec.representative_devices(equip)
            device_ids = {}
            for cls, dev in devices.items():
                try:
                    device_ids[cls] = dev.Id.IntegerValue
                except Exception:
                    continue
            phase_totals = elec.phase_loads(equip)
            panels.append((equip, loads, panel_notes, device_ids,
                           phase_totals))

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
            for equip, loads, panel_notes, device_ids, phases in panels:
                row = _make_row(inst, transform, equip, loads, panel_notes,
                                link_name, levels, existing, device_ids,
                                phases)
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


def _make_row(link_inst, transform, linked_dp, loads, panel_notes, link_name,
              levels, existing, device_ids, phase_totals):
    pt = _location_point(linked_dp)
    if pt is None:
        return None
    host_pt = transform.OfPoint(pt)

    lvl = _host_level(host_pt.Z, levels)
    level_id = lvl.Id.IntegerValue if lvl is not None \
        else ElementId.InvalidElementId.IntegerValue
    level_name = _elem_name(lvl) if lvl is not None else ''

    display = {}
    for name, value in loads.items():
        display[name] = elec.format_apparent(doc, value)

    key = (link_inst.Id.IntegerValue, linked_dp.Id.IntegerValue)
    existing_elem = existing.get(key)

    row = BridgeRow(
        link_name=link_name,
        link_instance_id=link_inst.Id.IntegerValue,
        linked_dp_id=linked_dp.Id.IntegerValue,
        dp_name=elec.get_panel_name(linked_dp) or _elem_name(linked_dp),
        level_id=level_id,
        level_name=level_name,
        loads_internal=loads,
        load_display=display,
        notes=panel_notes,
        device_ids=device_ids,
        existing_id=(existing_elem.Id.IntegerValue
                     if existing_elem is not None else None),
        phase_totals=phase_totals,
    )
    row.host_point = host_pt
    return row


# =============================================================================
# PRE-FLIGHT VALIDATION
# =============================================================================

def validate_rows(rows):
    """Annotate every row with a Status / Severity before anything is built."""
    for r in rows:
        problems = []
        severity = STATUS_OK

        missing = r.missing_devices()
        if missing:
            problems.append(
                'no device to borrow for {0} -- that load will be '
                'dropped'.format(', '.join(missing)))
            severity = STATUS_WARN

        if not r.device_ids:
            problems.append('nothing to borrow from this DP at all')
            severity = STATUS_ERROR

        if r.notes:
            problems.extend(r.notes)
            if severity != STATUS_ERROR:
                severity = STATUS_WARN

        if r.existing_id is not None:
            problems.append('exists -- will be updated in place')

        r.Severity = severity
        r.Status = u'; '.join(problems) if problems else u'ready'


# =============================================================================
# BUILD
# =============================================================================

def build_one(row, target_smdb, workset_id):
    """Create or update one stand-in DP. Assumes an open transaction.

    Returns (created_bool, message, panel_element). Raises on a failure
    worth aborting for.
    """
    if row.existing_id is not None:
        existing = doc.GetElement(ElementId(row.existing_id))
        if existing is not None:
            problems = _write_loads(existing, row)
            name_problem = _write_name(existing, row)
            if name_problem:
                problems.append(name_problem)
            return (False, '; '.join(problems) if problems else 'updated',
                    existing)

    link_inst = doc.GetElement(ElementId(row.link_instance_id))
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

    _tag(new_dp, row)
    name_problem = _write_name(new_dp, row)
    _set_workset(new_dp, workset_id)

    ds_problem = _apply_distribution_system(link_doc, row.linked_dp_id, new_dp)
    if ds_problem:
        raise Exception(
            '{0}. Revit refuses every circuit on a panel with no '
            'distribution system, so nothing was wired.'.format(ds_problem))

    # A copied DP arrives with no circuits: circuits are separate elements
    # referencing devices that were not part of the copy. That is exactly
    # what we want -- we rebuild them from borrowed carriers instead.
    # Three carriers per classification when the source reports a phase
    # balance to reproduce, one otherwise. Created in a fixed order so the
    # slots Revit gives them -- and therefore their phases -- come out the
    # same on a re-run.
    per_classification = (CARRIERS_PER_CLASSIFICATION
                          if row.phase_totals else 1)
    carriers = {}
    ordered = []
    offset = 0
    for classification in sorted(row.loads_internal.keys()):
        dev_id = row.device_ids.get(classification)
        if dev_id is None:
            continue
        for _copy in range(per_classification):
            carrier = _copy_one(link_doc, dev_id, transform, opts,
                                want_equipment=False)
            if carrier is None:
                continue
            offset += 1
            try:
                ElementTransformUtils.MoveElement(
                    doc, carrier.Id, XYZ(CARRIER_SPACING_FT * offset, 0, 0))
            except Exception:
                pass
            _set_workset(carrier, workset_id)
            _swap_if_prepared(carrier)
            carriers.setdefault(classification, []).append(carrier)
            ordered.append(carrier)

    if not carriers:
        raise Exception('no load carriers could be copied out of the link')

    doc.Regenerate()

    _circuit_carriers(new_dp, ordered)
    doc.Regenerate()

    problems = _write_loads(new_dp, row, carriers)
    if name_problem:
        problems.append(name_problem)
    _circuit_feeder(new_dp, target_smdb)

    if problems:
        return (True, '; '.join(problems), new_dp)
    return (True, 'created', new_dp)


def _copy_one(link_doc, source_id_int, transform, opts, want_equipment):
    """Copy a single element out of a linked document into the host.

    Returns the copied element, or None. A copy can bring dependents along,
    so the result is filtered by category rather than assumed to be one id.
    """
    ids = List[ElementId]()
    ids.Add(ElementId(source_id_int))
    try:
        copied = ElementTransformUtils.CopyElements(
            link_doc, ids, doc, transform, opts)
    except Exception as ex:
        raise Exception('copy out of the link failed: {0}'.format(ex))

    fallback = None
    for eid in copied:
        elem = doc.GetElement(eid)
        if elem is None:
            continue
        is_equip = elec.is_electrical_equipment(elem)
        if is_equip == want_equipment:
            return elem
        if fallback is None:
            fallback = elem
    return fallback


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
        src = link_doc.GetElement(ElementId(linked_dp_id))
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
            continue
        try:
            connectors = list(mep.ConnectorManager.UnusedConnectors)
        except Exception:
            continue
        # Exactly ONE circuit per carrier. A device with several connectors
        # would otherwise get a circuit each, all carrying the same
        # classification, and that classification's load would be counted
        # once per connector.
        for conn in connectors:
            try:
                circuit = ElectricalSystem.Create(
                    conn, conn.ElectricalSystemType)
            except Exception:
                continue
            if circuit is None:
                continue
            _guard_voltage(circuit)
            try:
                circuit.SelectPanel(new_dp)
            except Exception as ex:
                raise Exception(
                    'could not connect a carrier to its DP: {0} [{1}]'.format(
                        ex, _describe(new_dp, carrier, circuit)))
            break


def _circuit_feeder(new_dp, target_smdb):
    """Circuit the stand-in DP to the chosen board."""
    mep = elec.get_mep_model(new_dp)
    if mep is None:
        raise Exception('stand-in DP has no MEP model')
    try:
        connectors = list(mep.ConnectorManager.UnusedConnectors)
    except Exception:
        connectors = []
    for conn in connectors:
        try:
            circuit = ElectricalSystem.Create(conn, conn.ElectricalSystemType)
        except Exception:
            continue
        if circuit is None:
            continue
        _guard_voltage(circuit)
        try:
            circuit.SelectPanel(target_smdb)
            return
        except Exception as ex:
            raise Exception('could not connect DP to the board: {0} [{1}]'
                            .format(ex, _describe(target_smdb, new_dp, circuit)))
    raise Exception('no free connector on the stand-in DP to feed it from')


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
    bits = []
    try:
        ds, located = elec.distribution_system_info(new_dp)
        bits.append('DP distribution system: {0}'.format(
            ds if ds else ('(unset)' if located else '(unreadable)')))
    except Exception:
        bits.append('DP distribution system: (error reading)')
    for label, elem in (('DP', new_dp), ('carrier', carrier)):
        try:
            bits.append('{0}: {1}'.format(label, _elem_name(elem)))
        except Exception:
            continue
    for label, attr in (('circuit voltage', 'Voltage'),
                        ('circuit poles', 'PolesNumber'),
                        ('circuit classification', 'LoadClassifications')):
        try:
            bits.append('{0}: {1}'.format(label, getattr(circuit, attr)))
        except Exception:
            bits.append('{0}: (unreadable)'.format(label))
    try:
        slots = elec.get_max_slots(new_dp)
        used = len(elec.get_branch_circuits(new_dp))
        bits.append('DP slots: {0} declared, {1} already used'.format(
            slots if slots is not None else '(not reported)', used))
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
    apply diversity twice.

    `carriers` is {classification: [carrier, ...]}: three per classification
    when the source panel reports a phase balance worth reproducing, one
    otherwise.

    Returns a list of human-readable problems, empty on full success.
    """
    problems = []
    if carriers is None:
        carriers = _carriers_of(dp_elem)

    # Which parameter drives each carrier's load, resolved once per family.
    # Classifications with no drivable parameter at all are recorded on the
    # row: those, and ONLY those, are worth opening a family to repair. A
    # panel that merely fails to add up is a different problem, and repairing
    # a family Omar has already unlocked wastes a minute per family and
    # leaves a duplicate behind.
    resolved = {}
    unresolved = []
    for classification, group in carriers.items():
        if not group:
            continue
        answer, problem = _resolve_load_param(
            dp_elem, row, classification, group[0], 0)
        if answer is None:
            problems.append('{0}: {1}'.format(classification, problem))
            unresolved.append(classification)
            continue
        resolved[classification] = answer
    row.unresolved = unresolved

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
        group = carriers.get(classification) or []
        answer = resolved.get(classification)
        if not group or answer is None:
            continue
        shares = targets.get(classification)
        for index, carrier in enumerate(group):
            wanted = shares[index] if shares else (value if index == 0
                                                   else 0.0)
            ok, reason = _set_carrier_load(carrier, row, classification,
                                           index, answer, wanted)
            if not ok:
                problems.append('{0}: load not written ({1})'.format(
                    classification, reason))
                break
    return problems


def _phase_targets(dp_elem, row, carriers, resolved):
    """How much of each classification each of its carriers must take.

    Returns ({classification: [value_for_carrier_0, ...]}, problem).

    A dummy device is single-pole, so its whole load lands on ONE phase.
    With one dummy per classification the panel's total came out exactly
    right and its phase balance was nonsense -- 5.1 / 14.1 / 1.3 against a
    real apartment's 7.2 / 5.7 / 7.6, and phase currents to match. Three
    dummies per classification fix that, but only if each one's phase is
    known, and Revit decides that when it circuits them.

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
        for index, carrier in enumerate(carriers[classification]):
            ordered.append((classification, index, carrier))
    if not ordered:
        return ({}, None)

    for slot, (classification, index, carrier) in enumerate(ordered):
        ok, reason = _set_carrier_load(carrier, row, classification, index,
                                       resolved[classification],
                                       PHASE_PROBE_BASE * (1 << slot))
        if not ok:
            return ({}, 'phase split skipped: a carrier for {0} would not '
                        'take a test value ({1})'.format(classification,
                                                         reason))

    _regen()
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

    targets = {}
    for classification, value in row.loads_internal.items():
        if classification not in resolved:
            continue
        share = elec.split_across_phases(value, row.phase_totals)
        row_values = []
        for slot, (cls, _index, _carrier) in enumerate(ordered):
            if cls == classification:
                row_values.append(share.get(phase_of[slot], 0.0))
        if row_values:
            targets[classification] = row_values
    return (targets, None)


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


def _resolve_load_param(dp_elem, row, classification, carrier, index):
    """Find the parameter that actually drives this carrier's load.

    Picking it by name is what broke here originally. A real device can carry
    a perfectly writable parameter called 'Load' that its connector ignores
    completely: the write succeeds, reading that parameter back agrees, and
    the panel goes on reporting the family's built-in figure. A name match is
    a guess; the only thing that settles it is the panel.

    The test is a DELTA, not an absolute. A classification now has three
    carriers, so the panel's total for it is the sum of all three and no
    single write can be checked against it. Instead the carrier is zeroed,
    the total read, the probe written, and the total read again: if the
    parameter drives the load the total moves by exactly the probe.

    The answer is cached per family, so only the first carrier of the first
    panel pays for the search.

    Returns ((scope, name), problem).
    """
    key = _family_key(carrier)
    if key in _LOAD_PARAM_CACHE:
        return (_LOAD_PARAM_CACHE[key], None)

    probe = 1000.0
    tried = []
    for scope, name in _load_param_candidates(carrier):
        target = _write_target(carrier, row, classification, index, scope,
                               name)
        if target is None:
            tried.append('{0} (type): could not duplicate the type'.format(
                name))
            continue

        ok, reason = _raw_set(target, name, 0.0)
        if not ok:
            tried.append('{0} ({1}): {2}'.format(name, scope, reason))
            continue
        base = _panel_load(dp_elem, classification)

        ok, reason = _raw_set(target, name, probe)
        if not ok:
            tried.append('{0} ({1}): {2}'.format(name, scope, reason))
            continue

        moved = _panel_load(dp_elem, classification) - base
        if abs(moved - probe) <= probe * VERIFY_TOLERANCE:
            _LOAD_PARAM_CACHE[key] = (scope, name)
            return ((scope, name), None)

        tried.append('{0} ({1}): written, but the panel did not '
                     'change'.format(name, scope))
        _raw_set(target, name, 0.0)

    if not tried:
        return (None, 'the borrowed device has no writable load parameter')
    return (None, 'no parameter drove the load. Tried -- {0}'.format(
        '; '.join(tried)))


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


def _write_target(carrier, row, classification, index, scope, name):
    """The element to write a load onto: the carrier, or its private type.

    A type-level load is shared by every instance of that type, so each
    carrier gets its own duplicate -- INCLUDING the index, because a
    classification now has three carriers and one shared type would give all
    three the same value.
    """
    if scope != 'type':
        return carrier
    return _private_type(carrier, row, classification, index)


def _set_carrier_load(carrier, row, classification, index, resolved, value):
    """Write one value onto one carrier. Returns (ok, reason)."""
    scope, name = resolved
    target = _write_target(carrier, row, classification, index, scope, name)
    if target is None:
        return (False, 'could not duplicate the type for {0}'.format(name))
    return _raw_set(target, name, value)


# Which parameter turned out to drive the load, per family. Panel 1 pays for
# the search; every panel after it goes straight to the answer.
_LOAD_PARAM_CACHE = {}


def _family_key(carrier):
    """Family name of a carrier, as both caches key on it.

    Read through _elem_name so this agrees exactly with the key
    prepare_adjustable_family stores under -- two different name routes
    would silently miss each other.
    """
    try:
        return _elem_name(carrier.Symbol.Family)
    except Exception:
        return None


def _load_param_candidates(carrier):
    """Every (scope, name) pair that might drive this device's apparent load.

    Ordered by how likely and how cheap each is: the parameter already proven
    to work on this family first, then conventional instance names, then any
    instance parameter that mentions load, then the same two at type level.
    Type-level writes come last because each one costs a duplicated type.
    """
    found = []
    seen = set()

    def add(scope, name):
        if name and (scope, name) not in seen:
            seen.add((scope, name))
            found.append((scope, name))

    cached = _LOAD_PARAM_CACHE.get(_family_key(carrier))
    if cached:
        add(cached[0], cached[1])

    # The parameter that exists for exactly this purpose, whether the tool
    # added it or Omar did by hand. Trying it first is not just faster: it
    # keeps a decoy like ApparentLoadPhase1 -- writable, plausible, wired to
    # nothing -- from being tested ahead of the one that works.
    add('instance', PREPARED_PARAM)

    for scope, holder in (('instance', carrier), ('type', _symbol_of(carrier))):
        if holder is None:
            continue
        for name in LOAD_PARAM_CANDIDATES:
            try:
                p = holder.LookupParameter(name)
            except Exception:
                p = None
            if p is not None and p.StorageType == StorageType.Double:
                add(scope, name)
        try:
            for p in holder.Parameters:
                if p.StorageType != StorageType.Double or p.IsReadOnly:
                    continue
                pname = p.Definition.Name
                low = pname.lower()
                if 'load' in low or 'apparent' in low or 'va' == low:
                    add(scope, pname)
        except Exception:
            pass
    return found


def _symbol_of(carrier):
    try:
        return carrier.Symbol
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


def _private_type(carrier, row, classification, index):
    """Give this carrier its own type so writing its load affects nothing else.

    Real device families often hold apparent load on the TYPE. Writing that
    directly would change every socket of that type across the whole model,
    so each carrier gets a private duplicate instead.
    """
    try:
        symbol = carrier.Symbol
        if symbol is None:
            return None
        new_name = 'PLB {0} {1} {2}'.format(
            row.PanelName, classification, index)
        # On a re-run this carrier already has its private type. Duplicating
        # again would throw on the name collision and the load would quietly
        # stop updating, so reuse it.
        if _elem_name(symbol) == new_name:
            return symbol
        try:
            dup = symbol.Duplicate(new_name)
        except Exception:
            # The name is taken by an earlier attempt in this same run -- the
            # pilot builds, is judged, and is rebuilt from scratch, and the
            # types it made the first time are still in the document. Reuse
            # rather than fail: an abandoned carrier's type is exactly the
            # type this carrier wants.
            dup = _existing_sibling_type(symbol, new_name)
            if dup is None:
                return None
        carrier.Symbol = dup
        doc.Regenerate()
        return dup
    except Exception:
        return None


def _existing_sibling_type(symbol, name):
    """A type of this symbol's family already carrying this name."""
    try:
        for sid in symbol.Family.GetFamilySymbolIds():
            other = doc.GetElement(sid)
            if other is not None and _elem_name(other) == name:
                return other
    except Exception:
        pass
    return None


# =============================================================================
# MAKING A STUBBORN FAMILY ADJUSTABLE
# =============================================================================
#
# Some real device families hard-code the connector's apparent load. On a
# socket borrowed out of a link the project sees 'Apparent Load' as READ-ONLY,
# and the writable-looking 'ApparentLoadPhase1' / 'Apparent Load PH.A' are the
# author's own scheduling parameters, wired to nothing. The probe proves this
# rather than assuming it -- it writes each one and watches the panel refuse to
# move.
#
# When that happens the only remaining route is to change the family itself:
# open it, hang an instance parameter off the connector's load, and save it
# under a new name. The original content in the model is never touched, and
# the load classification, voltage and poles all come along because it is a
# copy of a device that already served that classification.

# original family name -> prepared FamilySymbol with a settable load.
_ADJUSTABLE = {}

PREPARED_PARAM = 'BEC Bridge Load'
PREPARED_SUFFIX = '_BEC Bridge'


class _OverwriteFamily(IFamilyLoadOptions):
    """Load the prepared family without a modal question.

    IronPython hands each `out` parameter in as a reference object: set its
    .Value and return the bool. Returning a tuple instead -- which is the
    convention for out params in some other IronPython contexts -- makes
    LoadFamily quietly return False the moment the family already exists,
    which is exactly what happens on the second run. Pattern taken from
    pyRevit's own FamilyLoaderOptionsHandler.
    """

    def OnFamilyFound(self, familyInUse, overwriteParameterValues):
        overwriteParameterValues.Value = True
        return True

    def OnSharedFamilyFound(self, sharedFamily, familyInUse, source,
                            overwriteParameterValues):
        source.Value = FamilySource.Family
        overwriteParameterValues.Value = True
        return True


def _forge(holder, names):
    """First ForgeTypeId on `holder` that exists under any of these names.

    The spec and group identifiers were renamed across versions, so ask
    rather than hard-code one.
    """
    for name in names:
        value = getattr(holder, name, None)
        if value is not None:
            return value
    return None


def _can_associate(fm, param):
    """Whether a family parameter may be bound to this element parameter.

    NOT the same question as IsReadOnly, and conflating them is what stalled
    this tool: a connector's "Apparent Load" reports read-only -- nothing can
    type a value into it -- yet it is precisely the parameter Revit expects a
    family parameter to drive. Ask Revit rather than infer it.
    """
    checker = getattr(fm, 'CanElementParameterBeAssociated', None)
    if checker is None:
        return not param.IsReadOnly
    try:
        return checker(param)
    except Exception:
        return False


def _connector_load_params(conn, fm):
    """Connector load parameters that a family parameter can drive.

    Prefers the ones already carrying a value: on a three-phase connector the
    load is split across phases, and driving a phase that currently reads
    zero would leave the real load untouched.
    """
    hot, cold = [], []
    try:
        params = list(conn.Parameters)
    except Exception:
        return []
    for p in params:
        try:
            if p.StorageType != StorageType.Double:
                continue
            low = p.Definition.Name.lower()
            if 'load' not in low and 'apparent' not in low:
                continue
            if not _can_associate(fm, p):
                continue
            (hot if p.AsDouble() > 0 else cold).append(p)
        except Exception:
            continue
    return hot or cold


def prepare_adjustable_family(carrier):
    """Save a copy of this device's family whose connector load is settable.

    Returns (FamilySymbol, note). Must run with NO transaction and NO
    transaction group open: Document.EditFamily drives its own transaction
    and refuses to start while any API transaction phase is open.
    """
    symbol = _symbol_of(carrier)
    if symbol is None:
        return (None, 'no family type on the carrier')
    try:
        family = symbol.Family
    except Exception:
        family = None
    if family is None:
        return (None, 'the carrier has no editable family')

    orig_family = _elem_name(family)
    if orig_family in _ADJUSTABLE:
        return (_ADJUSTABLE[orig_family], '')

    symbol_name = _elem_name(symbol)
    new_family = '{0}{1}'.format(orig_family, PREPARED_SUFFIX)

    try:
        fam_doc = doc.EditFamily(family)
    except Exception as ex:
        return (None, '{0}: could not be opened for editing ({1})'.format(
            orig_family, ex))
    if fam_doc is None:
        return (None, '{0}: could not be opened for editing'.format(
            orig_family))

    # A fresh directory each time, keeping the file name -- and so the family
    # name -- stable. Saving over a path Revit has already loaded from is one
    # of the ways this step failed.
    path = os.path.join(tempfile.mkdtemp(prefix='plb_'), new_family + '.rfa')
    prepared = None
    try:
        associated, problem = _associate_load(fam_doc)
        if associated:
            opts = SaveAsOptions()
            opts.OverwriteExistingFile = True
            fam_doc.SaveAs(path, opts)
            prepared, problem = _load_prepared(fam_doc, symbol_name)
    except Exception as ex:
        problem = 'preparing the family failed ({0})'.format(ex)
    finally:
        # Closed only after the load: _load_prepared needs it open.
        try:
            fam_doc.Close(False)
        except Exception:
            pass

    if prepared is None:
        return (None, '{0}: {1}'.format(orig_family, problem))

    _ADJUSTABLE[orig_family] = prepared
    return (prepared, '{0}: made adjustable via "{1}"'.format(
        orig_family, PREPARED_PARAM))


def _associate_load(fam_doc):
    """Hang an instance parameter off the connector's load.

    Returns (True, '') or (False, a reason specific enough to act on).

    Four quite different things can go wrong here and an earlier version
    reported all of them as "no connector load could be made adjustable",
    which says nothing about what to do next. Each is now named, and the
    no-candidate case lists what the connector actually exposes -- if a
    family specifies its load as voltage x current rather than as an
    apparent load, that listing is what will show it.
    """
    conns = [c for c in FilteredElementCollector(fam_doc)
             .OfClass(ConnectorElement).ToElements()
             if _is_electrical(c)]
    if not conns:
        return (False, 'the family has no electrical connector to drive')

    group = _forge(GroupTypeId, ('Electrical', 'ElectricalLoads', 'General'))
    spec = _forge(SpecTypeId, ('ApparentPower', 'ElectricalApparentPower',
                               'ElectricalPower'))
    if group is None or spec is None:
        return (False, 'this Revit build exposes no apparent-power parameter '
                       'type to create')

    fm = fam_doc.FamilyManager
    candidates = []
    for conn in conns:
        candidates.extend(_connector_load_params(conn, fm))
    if not candidates:
        return (False, 'no load parameter on the connector can be driven by '
                       'a family parameter. It has: {0}'.format(
                           _connector_param_summary(conns, fm)))

    refusals = []
    done = False
    t = Transaction(fam_doc, 'Make load adjustable')
    try:
        t.Start()
        fam_param = None
        for existing in fm.Parameters:
            if existing.Definition.Name == PREPARED_PARAM:
                fam_param = existing
                break
        if fam_param is None:
            fam_param = fm.AddParameter(PREPARED_PARAM, group, spec, True)

        for p in candidates:
            try:
                fm.AssociateElementParameterToFamilyParameter(p, fam_param)
                done = True
            except Exception as ex:
                refusals.append('{0} ({1})'.format(p.Definition.Name, ex))
        if done:
            t.Commit()
        else:
            t.RollBack()
    except Exception as ex:
        if t.HasStarted():
            try:
                t.RollBack()
            except Exception:
                pass
        return (False, 'editing the family failed ({0})'.format(ex))

    if not done:
        return (False, 'Revit refused every association -- {0}'.format(
            '; '.join(refusals)))
    return (True, '')


def _connector_param_summary(conns, fm):
    """Every parameter on these connectors, for a failure report.

    Deliberately unfiltered, and it reports associability alongside
    read-only, because those are the two different questions that matter
    here and only one of them decides whether a family can be repaired.
    """
    seen = []
    for conn in conns:
        try:
            params = list(conn.Parameters)
        except Exception:
            continue
        for p in params:
            try:
                flags = ''
                if p.IsReadOnly:
                    flags += ' [ro]'
                if _can_associate(fm, p):
                    flags += ' [associable]'
                label = '{0}{1}'.format(p.Definition.Name, flags)
            except Exception:
                continue
            if label not in seen:
                seen.append(label)
    return ', '.join(seen) if seen else '(nothing readable)'


def _is_electrical(conn):
    try:
        return str(conn.Domain) == 'DomainElectrical'
    except Exception:
        return False


def _load_prepared(fam_doc, symbol_name):
    """Load the still-open family document into the project, return one type.

    Loads from the OPEN DOCUMENT, not from the file it was just saved to.
    Going back through the path made Revit refuse the load outright on a
    second run -- returning a bare False with no reason -- while the very
    same code had worked the run before. Revit tracks the paths it has
    loaded families from, and re-loading over one it already knows is a
    fight not worth having.

    The document is saved first purely to RENAME it: a family loaded under
    its original name would overwrite the host's copy, and it would then no
    longer match the version inside the link, so the next copy out of the
    link would arrive as a second family with a "1" on the end. That is
    exactly what happened to the socket family in the federated model.

    Returns (symbol, problem).
    """
    try:
        family = fam_doc.LoadFamily(doc, _OverwriteFamily())
    except Exception as ex:
        return (None, 'the prepared family would not load ({0})'.format(ex))
    if family is None:
        return (None, 'the prepared family would not load')

    try:
        symbol_ids = list(family.GetFamilySymbolIds())
    except Exception as ex:
        return (None, 'the prepared family loaded but could not be read '
                      '({0})'.format(ex))
    if not symbol_ids:
        return (None, 'the prepared family loaded with no types in it')

    fallback = None
    for sid in symbol_ids:
        sym = doc.GetElement(sid)
        if sym is None:
            continue
        if _elem_name(sym) == symbol_name:
            return (sym, '')
        if fallback is None:
            fallback = sym
    if fallback is None:
        return (None, 'the prepared family loaded but none of its types '
                      'could be read')
    return (fallback, '')


def _swap_if_prepared(carrier):
    """Point a freshly copied carrier at the prepared family, if there is one.

    Done before circuiting: changing the family under a live circuit is a
    different and far more fragile operation.
    """
    key = _family_key(carrier)
    prepared = _ADJUSTABLE.get(key)
    if prepared is None:
        return
    try:
        if not prepared.IsActive:
            prepared.Activate()
        carrier.Symbol = prepared
    except Exception:
        pass


def _tag(new_dp, row):
    """Stamp the source identity so re-runs update instead of duplicating."""
    try:
        p = new_dp.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
        if p is not None and not p.IsReadOnly:
            p.Set('{0}|{1}|{2}'.format(
                COMMENTS_TAG, row.link_instance_id, row.linked_dp_id))
    except Exception:
        pass


# =============================================================================
# THE SELF-CHECK
# =============================================================================

def verify_panel(new_dp, row):
    """Does Revit agree with the load we thought we wrote?

    This is the whole reason the tool can be trusted with a borrowed device.
    A real socket may have its load hard-coded rather than parameter-driven,
    in which case every write silently does nothing and the board reports a
    plausible but wrong total. Reading the panel's own computed loads back
    through the same code used on the link makes that impossible to miss.

    Returns (mismatches, failing classification names).
    """
    _regen()
    actual, _ = elec.loads_by_classification(new_dp)

    # Only judge classifications this panel actually got a carrier for.
    # Ones with no borrowable device were never written and are already
    # reported as warnings -- counting them here would abort a run that is
    # behaving exactly as designed.
    carried = set(_carriers_of(new_dp).keys())

    problems = []
    failing = []

    # Phase balance is judged as well as the totals, but never counted as a
    # failing classification: a phase that does not add up is a distribution
    # problem, not a family that refuses to take a load, and repairing a
    # family would do nothing for it.
    if row.phase_totals:
        got_phases = elec.phase_loads(new_dp)
        if got_phases is not None:
            for phase, wanted_phase in sorted(row.phase_totals.items()):
                if wanted_phase <= 0:
                    continue
                got = got_phases.get(phase, 0.0)
                if abs(got - wanted_phase) > wanted_phase * VERIFY_TOLERANCE:
                    problems.append(
                        'phase {0}: expected {1}, panel reports {2}'.format(
                            phase,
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
            failing.append(classification)
    return (problems, failing)


# =============================================================================
# THE PILOT PANEL -- build one, prove it, repair the families if it fails
# =============================================================================

def build_pilot(row, target_smdb, workset_id):
    """Build the first panel and make Revit agree with it before the rest.

    Runs OUTSIDE the TransactionGroup deliberately. When the borrowed devices
    turn out to hard-code their load the repair is Document.EditFamily, and
    that refuses to start while any API transaction phase is open -- a
    TransactionGroup counts as one.

    Returns (abort_message_or_None, panel, log_lines).
    """
    notes = []
    panel, msg, err = _build_in_transaction(row, target_smdb, workset_id)
    if panel is None:
        return ('The first panel could not be built.\n\n{0}'.format(err),
                None, notes)

    mismatches, failing = verify_panel(panel, row)
    if not mismatches:
        if msg not in ('created', 'updated'):
            notes.append(u'{0}: {1}'.format(row.PanelName, msg))
        return (None, panel, notes)

    # The panel disagrees with what the link says. Every load parameter was
    # already written and measured, so the load is baked into these families.
    # Give them an adjustable copy, then build the panel again from scratch
    # and judge it a second time.
    if not getattr(row, 'unresolved', None):
        # Every classification had a parameter that demonstrably drives the
        # panel, so the numbers are wrong for some other reason and opening
        # families would not help.
        return (_pilot_abort(mismatches, msg, []), panel, notes)

    output.print_md('    [FIX] borrowed devices hard-code their load -- '
                    'preparing adjustable copies...')
    repairs = []
    carriers = _carriers_of(panel)
    for classification in getattr(row, 'unresolved', None) or failing:
        group = carriers.get(classification) or []
        if not group:
            continue
        _prepared, note = prepare_adjustable_family(group[0])
        if note:
            repairs.append(note)

    if _ADJUSTABLE:
        panel2, msg2, err2 = _build_in_transaction(
            row, target_smdb, workset_id, replacing=panel)
        if panel2 is not None:
            panel, msg = panel2, msg2
            mismatches, failing = verify_panel(panel, row)
        else:
            repairs.append('rebuild failed: {0}'.format(err2))

    # Collected after the rebuild, so its outcome lands in them too.
    notes.extend(repairs)
    if msg not in ('created', 'updated', None):
        notes.append(u'{0}: {1}'.format(row.PanelName, msg))

    if not mismatches:
        notes.append('Prepared adjustable families: {0}'.format(
            ', '.join(sorted(_ADJUSTABLE.keys()))))
        return (None, panel, notes)

    return (_pilot_abort(mismatches, msg, repairs), panel, notes)


def _pilot_abort(mismatches, msg, repairs):
    """The message shown when the first panel cannot be made to add up."""
    parts = ['The first panel does not add up.',
             '',
             '\n'.join(mismatches[:6]),
             '',
             'What was tried on the borrowed devices:',
             msg if msg not in ('created', 'updated', None)
             else 'every load parameter was written and measured']
    if repairs:
        parts.extend(['', 'Making their families adjustable:',
                      '\n'.join(repairs)])
    parts.extend(['', 'Nothing further was built.'])
    return '\n'.join(parts)


def _build_in_transaction(row, target_smdb, workset_id, replacing=None):
    """Build one panel in its own transaction. Returns (panel, msg, error).

    `replacing` is a stand-in from an earlier attempt: it and its carriers are
    deleted first, so the retry goes through exactly the same build path as a
    first run rather than a patched-up variant of it.
    """
    t = Transaction(doc, 'Panel Load Bridge -- {0}'.format(row.PanelName))
    _quiet(t)
    try:
        t.Start()
        if replacing is not None:
            _delete_stand_in(replacing)
            doc.Regenerate()
        _created, msg, panel = build_one(row, target_smdb, workset_id)
        t.Commit()
        return (panel, msg, None)
    except Exception as ex:
        if t.HasStarted():
            try:
                t.RollBack()
            except Exception:
                pass
        return (None, None, str(ex))


def _delete_stand_in(panel):
    """Remove a stand-in and the carriers wired to it."""
    ids = List[ElementId]()
    for group in _carriers_of(panel).values():
        for carrier in group:
            ids.Add(carrier.Id)
    ids.Add(panel.Id)
    try:
        doc.Delete(ids)
    except Exception:
        pass


# =============================================================================
# MAIN
# =============================================================================

def main():
    output.print_md('# Panel Load Bridge')

    levels = get_all_levels(doc)
    if not levels:
        TaskDialog.Show(__title__, 'This model has no levels, so linked '
                                   'panels cannot be matched to a board.')
        return

    output.print_md('**[1] Reading host panels...**')
    smdb_choices = collect_smdb_choices(levels)
    if not smdb_choices:
        TaskDialog.Show(
            __title__,
            'No electrical equipment found in this model.\n\n'
            'Place the board you want to fill first, then run the tool.')
        return

    workset_choices = collect_workset_choices()

    grouped, unloaded = get_loaded_link_instances_by_type(doc)
    link_summary = '{0} loaded link file(s), {1} placement(s)'.format(
        len(grouped), sum(len(v) for v in grouped.values()))
    if unloaded:
        link_summary += '\n{0} unloaded link(s) will be skipped'.format(
            len(unloaded))

    setup = OA_PanelBridgeSetupWindow(
        smdb_choices, workset_choices, doc.IsWorkshared, link_summary)
    setup.ShowDialog()
    if setup.result_action != 'scan':
        output.print_md('**[SKIP] Cancelled.**')
        return

    smdb_choice = None
    for choice in smdb_choices:
        if choice.Id == setup.result_smdb_id:
            smdb_choice = choice
            break
    if smdb_choice is None:
        output.print_md('**[ERROR] Board no longer available.**')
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

    validate_rows(rows)
    output.print_md('&nbsp;&nbsp;&nbsp;{0} linked DP(s), '
                    '{1} classification(s): {2}'.format(
                        len(rows), len(classifications),
                        ', '.join(classifications)))

    workset_id = ensure_workset(setup.result_workset)
    workset_label = (setup.result_workset.Name
                     if setup.result_workset is not None else 'active')

    window = OA_PanelBridgeWindow(
        rows, classifications, smdb_choice, workset_label)
    window.ShowDialog()
    if window.result_action != 'build':
        output.print_md('**[SKIP] Cancelled at the grid.**')
        return

    target_smdb = doc.GetElement(ElementId(smdb_choice.Id))
    if target_smdb is None:
        output.print_md('**[ERROR] Target board no longer exists.**')
        return

    selected = [r for r in rows if r.IsSelected]
    output.print_md('**[3] Building {0} panel(s) into {1}...**'.format(
        len(selected), smdb_choice.Name))

    created = 0
    updated = 0
    failed = 0
    log = []
    aborted = None

    # Prove one panel before trusting the rest. This runs before the
    # TransactionGroup opens because the repair path calls EditFamily, which
    # refuses to start while any transaction phase is open.
    pilot = None
    for row in selected:
        if row.existing_id is None:
            pilot = row
            break

    # Counted before the pilot is taken out of the list, or the summary
    # would report one extra skipped panel.
    skipped = len(rows) - len(selected)

    if pilot is not None:
        aborted, pilot_panel, pilot_notes = build_pilot(
            pilot, target_smdb, workset_id)
        log.extend(pilot_notes)
        if pilot_panel is not None:
            created += 1
        else:
            failed += 1
        # On an abort the pilot has already been reported; leaving the list
        # empty walks the group open-and-assimilate with nothing to do.
        selected = [] if aborted else [r for r in selected if r is not pilot]

    group = TransactionGroup(doc, 'Panel Load Bridge')
    group.Start()
    try:
        for row in iter_with_progress(selected, 'Building stand-in panels'):
            t = Transaction(doc, 'Panel Load Bridge -- {0}'.format(
                row.PanelName))
            _quiet(t)
            try:
                t.Start()
                was_created, msg, panel = build_one(
                    row, target_smdb, workset_id)
                t.Commit()
                if was_created:
                    created += 1
                else:
                    updated += 1
                if msg not in ('created', 'updated'):
                    log.append(u'{0}: {1}'.format(row.PanelName, msg))
            except Exception as ex:
                if t.HasStarted():
                    try:
                        t.RollBack()
                    except Exception:
                        pass
                failed += 1
                log.append(u'FAIL {0}: {1}'.format(row.PanelName, ex))
                if 'REVIT-180706' in str(ex):
                    aborted = str(ex)
                    break
        group.Assimilate()
    except Exception as ex:
        try:
            group.RollBack()
        except Exception:
            pass
        output.print_md('**[ERROR] Build aborted:** {0}'.format(ex))
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return

    output.print_md('---')
    output.print_md(
        '## Summary -- {0}\n'
        '| Result | Count |\n'
        '|---|---|\n'
        '| [OK]    Created | {1} |\n'
        '| [OK]    Updated | {2} |\n'
        '| [SKIP]  Not ticked | {3} |\n'
        '| [ERROR] Failed  | {4} |'.format(
            smdb_choice.Name, created, updated, skipped, failed))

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
    else:
        TaskDialog.Show(
            __title__,
            'Panel Load Bridge finished.\n\n'
            'Board: {0}\nCreated: {1}\nUpdated: {2}\nFailed: {3}\n\n'
            'Open that board\'s panel schedule to check the totals.'.format(
                smdb_choice.Name, created, updated, failed))

    output.print_md('**[4] Done.**')


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
