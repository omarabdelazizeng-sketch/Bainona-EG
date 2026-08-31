# -*- coding: utf-8 -*-
"""Panel Load Bridge -- build host stand-in DPs from linked DP panels.

Electrical circuits cannot cross a link boundary: ElectricalSystem.Create()
needs every element in one document, and Revit's electrical engine does not
evaluate linked elements at all. A panel's load is computed purely from what
is circuited downstream of it, and its load parameters are read-only -- so a
DP pasted into a federated model with nothing wired into it reports zero.
That is why a federated panel schedule comes out empty, and why a host-side
stand-in is the only route to a native one.

v2.0 borrows every part it needs out of the linked model:

    1. pick the SMDB to fill
    2. for each linked DP on that board's level, copy the DP itself plus one
       real device per load classification out of the link
    3. wire the devices into the copied DP, and the DP into the board
    4. write each classification's connected load onto its device

Borrowing a real device rather than authoring a carrier family matters for
one specific reason: a connector's load classification is baked in at
family-authoring time and cannot be set from a project document. A device
that already serves that classification in the source model already has it
right, and its voltage and poles already agree with the DP it was designed
alongside.

The catch is that a real socket may have its load hard-coded rather than
parameter-driven, in which case writing a value changes nothing and the board
would report a plausible but wrong total. So the first panel built is
verified against what Revit actually computes, and the run stops if it does
not agree.

All Revit writes live in this file. plb_window.py is pure UI.
"""

__title__ = 'Panel Load Bridge'
__author__ = 'Omar Abdelaziz'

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
    FilteredElementCollector,
    IDuplicateTypeNamesHandler,
    IFailuresPreprocessor,
    StorageType,
    Transaction,
    Transform,
    TransactionGroup,
    Workset,
    XYZ,
)
from Autodesk.Revit.DB.Electrical import DistributionSysType, ElectricalSystem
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

# Tolerance on the self-check. Generous enough for rounding and power-factor
# differences, tight enough that a load that simply did not stick is obvious.
VERIFY_TOLERANCE = 0.05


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
    """Element.Name via clr.Convert -- plain .Name raises 'Ambiguous match
    found' on FamilySymbol/FamilyInstance in IronPython 2.7."""
    try:
        return clr.Convert(elem, Element).Name
    except Exception:
        try:
            return elem.Name
        except Exception:
            return '<unnamed>'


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
    lvl = nearest_level(doc, pt.Z, levels)
    if lvl is None:
        return (ElementId.InvalidElementId.IntegerValue, '')
    return (lvl.Id.IntegerValue, _elem_name(lvl))


def _is_type_level_param(elem, param_name):
    """True if this parameter name resolves on the element's TYPE.

    A type-level load parameter is shared by every instance of that type, so
    writing one panel's load would change every other panel using it. Where
    this is true the tool duplicates the type per carrier instead.
    """
    try:
        symbol = elem.Symbol
    except Exception:
        return False
    if symbol is None:
        return False
    try:
        return symbol.LookupParameter(param_name) is not None
    except Exception:
        return False


def _detect_load_param(elem):
    """Name of the writable parameter driving this device's apparent load.

    Tries the conventional names first, then any writable Double parameter
    whose name mentions 'load'. Checks the type as well as the instance,
    because on real device families the load is often type-level.
    """
    for name in LOAD_PARAM_CANDIDATES:
        try:
            p = elem.LookupParameter(name)
        except Exception:
            p = None
        if p is not None and p.StorageType == StorageType.Double:
            return name
    try:
        for p in elem.Parameters:
            if p.StorageType != StorageType.Double:
                continue
            pname = p.Definition.Name
            if 'load' in pname.lower():
                return pname
    except Exception:
        pass
    try:
        symbol = elem.Symbol
        if symbol is not None:
            for name in LOAD_PARAM_CANDIDATES:
                p = symbol.LookupParameter(name)
                if p is not None and p.StorageType == StorageType.Double:
                    return name
    except Exception:
        pass
    return None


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


def find_distribution_system(name):
    """Host DistributionSysType matching `name`, or None.

    Matched by name because a distribution system is a project-level element
    whose ElementId is meaningless across documents.
    """
    if not name:
        return None
    for e in _distribution_systems(doc):
        if _elem_name(e) == name:
            return e
    return None


def _distribution_systems(document):
    """Every DistributionSysType in a document.

    Names must be read with _elem_name(), never e.Name: on an ElementType
    IronPython raises 'Ambiguous match found', and when that happened inside
    a try/except-continue every system was silently skipped and the search
    reported nothing found -- while the system sat right there in the link.
    """
    try:
        return list(FilteredElementCollector(document)
                    .OfClass(DistributionSysType)
                    .ToElements())
    except Exception:
        return []


# =============================================================================
# LINK SCANNING  (scoped to the chosen board's level)
# =============================================================================

def scan_links(smdb_choice, levels, existing):
    """Read every linked DP on this board's level, and the devices to borrow.

    Reads once per link TYPE rather than per placement: one apartment file
    placed forty times is one document sweep, not forty.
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

        # Read the panels ONCE for this link file.
        panels = []
        for equip in elec.collect_electrical_equipment(link_doc):
            if not elec.is_panel(equip):
                continue
            loads, panel_notes = elec.loads_by_classification(equip)
            if not loads:
                continue
            devices = elec.representative_devices(equip)
            device_ids = {}
            for cls, dev in devices.items():
                try:
                    device_ids[cls] = dev.Id.IntegerValue
                except Exception:
                    continue
            panels.append((equip, loads, panel_notes, device_ids))

        if not panels:
            continue

        # Then project that reading onto every placement of the file.
        for inst in instances:
            try:
                transform = inst.GetTotalTransform()
            except Exception:
                continue
            for equip, loads, panel_notes, device_ids in panels:
                row = _make_row(inst, transform, equip, loads, panel_notes,
                                link_name, levels, existing, device_ids)
                if row is None or row.level_id != target_level:
                    continue
                rows.append(row)
                classifications.update(loads.keys())

    for inst in unloaded:
        try:
            notes.append('skipped unloaded link: {0}'.format(inst.Name))
        except Exception:
            notes.append('skipped an unloaded link')

    return (rows, sorted(classifications), notes)


def _make_row(link_inst, transform, linked_dp, loads, panel_notes, link_name,
              levels, existing, device_ids):
    pt = _location_point(linked_dp)
    if pt is None:
        return None
    host_pt = transform.OfPoint(pt)

    lvl = nearest_level(doc, host_pt.Z, levels)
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
    carriers = {}
    offset = 0
    for classification in sorted(row.loads_internal.keys()):
        dev_id = row.device_ids.get(classification)
        if dev_id is None:
            continue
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
        carriers[classification] = carrier

    if not carriers:
        raise Exception('no load carriers could be copied out of the link')

    doc.Regenerate()

    _circuit_carriers(new_dp, carriers.values())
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


def _ensure_distribution_system(link_doc, name):
    """Host DistributionSysType called `name`, borrowed from the link if absent.

    Returns (element, problem). A distribution system is a project-level
    element, so copying a DP does not bring one -- and the federated model
    usually has only the board's own system, not the single-phase one an
    apartment DP runs on. Rather than give up, borrow it the same way every
    other part is borrowed.
    """
    match = find_distribution_system(name)
    if match is not None:
        return (match, None)

    src = None
    available = []
    for e in _distribution_systems(link_doc):
        found = _elem_name(e)
        available.append(found)
        if found == name:
            src = e
            break
    if src is None:
        return (None, 'distribution system "{0}" not found in the link. '
                      'The link has: {1}'.format(
                          name, ', '.join(sorted(available)) or '(none)'))

    try:
        ids = List[ElementId]()
        ids.Add(src.Id)
        ElementTransformUtils.CopyElements(
            link_doc, ids, doc, Transform.Identity, _copy_options())
        doc.Regenerate()
    except Exception as ex:
        return (None, 'could not copy distribution system "{0}" out of the '
                      'link: {1}'.format(name, ex))

    match = find_distribution_system(name)
    if match is None:
        return (None, 'distribution system "{0}" did not arrive from the '
                      'link'.format(name))
    return (match, None)


def _apply_distribution_system(link_doc, linked_dp_id, new_dp):
    """Give the copied DP the same distribution system it had in the link.

    Returns a problem string, or None. Every failure path used to return
    silently, which left the panel unset and surfaced later as Revit's
    opaque "the panel and circuit do not match" -- with nothing to say which
    of five different things had gone wrong.
    """
    try:
        src = link_doc.GetElement(ElementId(linked_dp_id))
    except Exception:
        src = None
    if src is None:
        return 'could not re-read the DP in the link'

    name = elec.get_distribution_system_name(link_doc, src)
    if not name:
        return 'the DP has no distribution system in the link either'

    match, problem = _ensure_distribution_system(link_doc, name)
    if match is None:
        return problem

    # Set through the same parameter lookup used to read it, rather than a
    # BuiltInParameter name -- the enum name for this is poorly documented
    # and getting it wrong silently leaves the panel unset.
    p = elec.find_distribution_system_param(new_dp)
    if p is None:
        return 'the copied DP has no Distribution System parameter'
    if p.IsReadOnly:
        return "the copied DP's Distribution System is read-only"
    try:
        p.Set(match.Id)
    except Exception as ex:
        return 'could not set distribution system "{0}": {1}'.format(name, ex)
    return None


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
    try:
        bits.append('DP: {0}'.format(_elem_name(new_dp)))
    except Exception:
        pass
    try:
        bits.append('carrier: {0}'.format(_elem_name(carrier)))
    except Exception:
        pass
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


def _circuit_carriers(new_dp, carriers):
    """Create one circuit per unused electrical connector on each carrier."""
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
    """Write each classification's connected load onto its carrier.

    Values stay in Revit internal units end to end -- read internal from the
    link, written internal here -- so the VA conversion factor never enters
    the picture and cannot be applied twice or missed.

    CONNECTED load is written, never post-diversity: the board applies its
    own diversity factors, and pushing an already diversified figure would
    apply diversity twice.

    Returns a list of human-readable problems, empty on full success.
    """
    problems = []
    if carriers is None:
        carriers = _carriers_of(dp_elem)

    for classification, value in row.loads_internal.items():
        carrier = carriers.get(classification)
        if carrier is None:
            problems.append('no carrier for {0}'.format(classification))
            continue
        param = _detect_load_param(carrier)
        if param is None:
            problems.append('{0}: no writable load parameter'.format(
                classification))
            continue
        target = carrier
        if _is_type_level_param(carrier, param):
            target = _private_type(carrier, row, classification)
            if target is None:
                problems.append('{0}: load is a type parameter and the type '
                                'could not be duplicated'.format(
                                    classification))
                continue
        ok, reason = set_param(target, param, value)
        if not ok:
            problems.append('{0} load not written ({1})'.format(
                classification, reason))
    return problems


def _carriers_of(dp_elem):
    """{classification: carrier element} read back off a panel's own circuits."""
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
            found[names[0]] = elem
            break
    return found


def _private_type(carrier, row, classification):
    """Give this carrier its own type so writing its load affects nothing else.

    Real device families often hold apparent load on the TYPE. Writing that
    directly would change every socket of that type across the whole model,
    so each carrier gets a private duplicate instead.
    """
    try:
        symbol = carrier.Symbol
        if symbol is None:
            return None
        new_name = 'PLB {0} {1}'.format(row.PanelName, classification)
        # On a re-run this carrier already has its private type. Duplicating
        # again would throw on the name collision and the load would quietly
        # stop updating, so reuse it.
        if _elem_name(symbol) == new_name:
            return symbol
        dup = symbol.Duplicate(new_name)
        carrier.Symbol = dup
        doc.Regenerate()
        return dup
    except Exception:
        return None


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

    Returns a list of mismatches, empty when it agrees.
    """
    doc.Regenerate()
    actual, _ = elec.loads_by_classification(new_dp)

    # Only judge classifications this panel actually got a carrier for.
    # Ones with no borrowable device were never written and are already
    # reported as warnings -- counting them here would abort a run that is
    # behaving exactly as designed.
    carried = set(_carriers_of(new_dp).keys())

    problems = []
    for classification, wanted in row.loads_internal.items():
        if wanted <= 0 or classification not in carried:
            continue
        got = actual.get(classification, 0.0)
        if abs(got - wanted) > wanted * VERIFY_TOLERANCE:
            problems.append('{0}: expected {1}, panel reports {2}'.format(
                classification,
                elec.format_apparent(doc, wanted),
                elec.format_apparent(doc, got)))
    return problems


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
            'the same level as the board you picked.'.format(
                smdb_choice.LevelName or '?'))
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
    verified = False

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

                # Check the FIRST panel we actually build before trusting the
                # rest. A borrowed device whose load is hard-coded rather than
                # parameter-driven would produce a wrong total on every panel.
                if was_created and not verified and panel is not None:
                    mismatches = verify_panel(panel, row)
                    verified = True
                    if mismatches:
                        t.Commit()
                        created += 1      # it was built; the run stops here
                        aborted = (
                            'The first panel does not add up.\n\n{0}\n\n'
                            'The borrowed devices are not accepting a new '
                            'load value -- their families most likely have '
                            'it hard-coded rather than adjustable. Nothing '
                            'further was built.'.format(
                                '\n'.join(mismatches[:5])))
                        break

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
            smdb_choice.Name, created, updated,
            len(rows) - len(selected), failed))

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
