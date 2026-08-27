# -*- coding: utf-8 -*-
"""Panel Load Bridge -- build host stand-in DPs from linked DP panels.

Electrical circuits cannot cross a link boundary: ElectricalSystem.Create()
needs every element in one document, and Revit's electrical engine does not
evaluate linked elements at all. So a linked DP can never be circuited to a
host SMDB directly. The only way to get a native panel schedule in a
federated model is a host-side stand-in per linked DP.

That is already the manual workflow. This tool automates it: read each linked
DP's per-classification connected load, replicate a hand-built template DP
(plus its load carriers), write the loads in, and circuit it to the SMDB on
its level. Revit then does all the electrical maths itself.

All Revit writes live in this file. plb_window.py is pure UI.
"""

__title__ = 'Panel Load Bridge'
__author__ = 'Omar Abdelaziz'

import traceback

import clr

from System.Collections.Generic import List

from Autodesk.Revit.DB import (
    BuiltInParameter,
    Element,
    ElementId,
    ElementTransformUtils,
    FailureProcessingResult,
    FailureSeverity,
    IFailuresPreprocessor,
    StorageType,
    Transaction,
    TransactionGroup,
)
from Autodesk.Revit.DB.Electrical import ElectricalSystem
from Autodesk.Revit.UI import TaskDialog

from pyrevit import script as pyscript

from bainona import electrical as elec
from bainona.links import get_loaded_link_instances_by_type
from bainona.params import set_param
from oa_utils import get_all_levels, iter_with_progress, nearest_level

from plb_window import (
    STATUS_ERROR,
    STATUS_OK,
    STATUS_WARN,
    BridgeRow,
    OA_PanelBridgeSetupWindow,
    OA_PanelBridgeWindow,
    SmdbChoice,
    TemplateChoice,
)

doc = __revit__.ActiveUIDocument.Document          # noqa: F821
output = pyscript.get_output()

# Stand-ins are tagged in Comments as OA_PANEL_BRIDGE|<link_inst_id>|<dp_id>.
# Encoding the source identity in the tag itself means re-runs can match an
# existing stand-in to its linked DP with no shared parameter and no separate
# bookkeeping file.
COMMENTS_TAG = 'OA_PANEL_BRIDGE'

# Parameter names tried, in order, when detecting which parameter on a load
# carrier drives its connector's apparent load.
LOAD_PARAM_CANDIDATES = (
    'Apparent Load',
    'Apparent Power',
    'Load',
    'Electrical Load',
)


# =============================================================================
# FAILURE HANDLING
# =============================================================================

class _SwallowWarnings(IFailuresPreprocessor):
    """Delete warnings so a 200-panel batch does not stall on modal dialogs.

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


def _quiet(transaction):
    """Attach the warning-swallowing preprocessor to a transaction."""
    try:
        opts = transaction.GetFailureHandlingOptions()
        opts.SetFailuresPreprocessor(_SwallowWarnings())
        opts.SetClearAfterRollback(True)
        transaction.SetFailureHandlingOptions(opts)
    except Exception:
        pass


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


def _is_type_level_param(elem, param_name):
    """True if this parameter name resolves on the element's TYPE.

    A type-level load parameter would make every copied carrier share one
    value, so the whole batch would silently collapse to a single load. Worth
    detecting up front rather than discovering it in the schedule.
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
    """Name of the writable parameter driving this carrier's apparent load.

    Tries the conventional names first, then any writable Double parameter
    whose name mentions 'load'. Returns None if nothing plausible is found.
    """
    for name in LOAD_PARAM_CANDIDATES:
        try:
            p = elem.LookupParameter(name)
        except Exception:
            p = None
        if p is not None and not p.IsReadOnly and p.StorageType == StorageType.Double:
            return name
    try:
        for p in elem.Parameters:
            if p.IsReadOnly or p.StorageType != StorageType.Double:
                continue
            pname = p.Definition.Name
            if 'load' in pname.lower():
                return pname
    except Exception:
        pass
    return None


# =============================================================================
# TEMPLATE DISCOVERY
# =============================================================================

class TemplateSpec(object):
    """Everything needed to replicate one hand-built stand-in DP.

    carriers maps a load classification name to the template element that
    carries it, so a copied DP can have each classification's load written to
    the right carrier. The mapping is derived from the template's own
    circuits -- classification lives in the carrier's family type and is not
    settable from a project document, so reading it back off the circuit is
    the only reliable way to know which carrier is which.
    """

    def __init__(self, dp_elem):
        self.dp = dp_elem
        self.dp_id = dp_elem.Id
        self.carriers = {}          # classification -> {'id', 'load_param', 'type_level'}
        self.feeder_panel_name = ''
        self.has_dist_system = elec.has_distribution_system(dp_elem)
        self.problems = []

    def carrier_ids(self):
        return [info['id'] for info in self.carriers.values()]

    def describe(self):
        parts = []
        for name in sorted(self.carriers):
            info = self.carriers[name]
            flag = ' [TYPE PARAM]' if info['type_level'] else ''
            parts.append(u'{0}->{1}{2}'.format(
                name, info['load_param'] or '?', flag))
        return u', '.join(parts)

    def any_type_level(self):
        return any(i['type_level'] for i in self.carriers.values())


def carriers_by_classification(dp_elem):
    """{load classification name: carrier element} for one panel.

    Derived from the panel's OWN circuits rather than from family types.
    Classification is baked into the carrier's family and is not settable
    from a project document, so the circuit is the only authoritative source
    -- and unlike a type-id match it stays correct even if two
    classifications happen to share a family type.
    """
    found = {}
    for circuit in elec.get_branch_circuits(dp_elem):
        names = elec.circuit_classifications(circuit)
        if not names:
            continue
        try:
            elements = list(circuit.Elements)
        except Exception:
            continue
        if not elements:
            continue
        found[names[0]] = elements[0]
    return found


def discover_template(dp_elem):
    """Read a hand-built stand-in DP and work out how to replicate it."""
    spec = TemplateSpec(dp_elem)

    mapped = carriers_by_classification(dp_elem)
    if not mapped:
        spec.problems.append(
            'no classified circuits found on the template')

    for classification, carrier in mapped.items():
        load_param = _detect_load_param(carrier)
        if load_param is None:
            spec.problems.append(
                'no writable load parameter found on the {0} carrier'.format(
                    classification))
        spec.carriers[classification] = {
            'id': carrier.Id,
            'load_param': load_param,
            'type_level': (load_param is not None
                           and _is_type_level_param(carrier, load_param)),
        }

    feeder = elec.get_feeder_circuit(dp_elem)
    if feeder is not None:
        try:
            spec.feeder_panel_name = feeder.PanelName or ''
        except Exception:
            spec.feeder_panel_name = ''

    return spec


def collect_template_choices():
    """Every host panel that could serve as a template, with its structure."""
    choices = []
    specs = {}
    for equip in elec.collect_electrical_equipment(doc):
        if not elec.is_panel(equip):
            continue
        spec = discover_template(equip)
        if not spec.carriers:
            continue
        name = elec.get_panel_name(equip) or _elem_name(equip)
        label = u'{0}  [{1}]'.format(name, _elem_name(equip))
        choices.append(TemplateChoice(
            equip.Id.IntegerValue,
            label,
            spec.carrier_ids(),
            spec.describe(),
            spec.has_dist_system,
            spec.feeder_panel_name,
            spec.any_type_level(),
            ', '.join(sorted(set(
                i['load_param'] for i in spec.carriers.values()
                if i['load_param']))),
        ))
        specs[equip.Id.IntegerValue] = spec
    return (choices, specs)


# =============================================================================
# SMDB COLLECTION
# =============================================================================

def collect_smdbs(template_dp_id, levels):
    """Host panels that can receive stand-in DPs, keyed for level matching.

    The template DP itself and anything this tool previously built are
    excluded -- a stand-in must never become a target.
    """
    out = []
    for equip in elec.collect_electrical_equipment(doc):
        if equip.Id.IntegerValue == template_dp_id:
            continue
        if _comments(equip).startswith(COMMENTS_TAG):
            continue
        pt = _location_point(equip)
        level_id = ElementId.InvalidElementId
        level_name = ''
        if pt is not None:
            lvl = nearest_level(doc, pt.Z, levels)
            if lvl is not None:
                level_id = lvl.Id
                level_name = _elem_name(lvl)
        name = elec.get_panel_name(equip) or _elem_name(equip)
        out.append(SmdbChoice(equip.Id.IntegerValue, name,
                              level_id.IntegerValue, level_name,
                              elec.get_max_slots(equip)))
    out.sort(key=lambda s: (s.LevelName, s.Name))
    return out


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
# LINK SCANNING
# =============================================================================

def scan_links(smdbs, levels, existing):
    """Read every linked DP once per link TYPE and build the mapping rows.

    Reading per link type rather than per placement is the whole performance
    story: one apartment file placed 40 times is one document sweep, not 40.
    """
    grouped, unloaded = get_loaded_link_instances_by_type(doc)

    rows = []
    classifications = set()
    scan_notes = []

    smdb_by_level = {}
    for s in smdbs:
        smdb_by_level.setdefault(s.LevelId, []).append(s)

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
            loads, notes = elec.loads_by_classification(equip)
            if not loads:
                continue
            panels.append((equip, loads, notes))
            classifications.update(loads.keys())

        if not panels:
            continue

        # Then project that reading onto every placement of the file.
        for inst in instances:
            try:
                transform = inst.GetTotalTransform()
            except Exception:
                continue
            for equip, loads, notes in panels:
                rows.append(_make_row(
                    inst, transform, equip, loads, notes, link_name,
                    smdb_by_level, smdbs, levels, existing))

    for inst in unloaded:
        try:
            scan_notes.append('skipped unloaded link: {0}'.format(inst.Name))
        except Exception:
            scan_notes.append('skipped an unloaded link')

    return (rows, sorted(classifications), scan_notes)


def _make_row(link_inst, transform, linked_dp, loads, notes, link_name,
              smdb_by_level, all_smdbs, levels, existing):
    pt = _location_point(linked_dp)
    host_pt = transform.OfPoint(pt) if pt is not None else None

    level_id = ElementId.InvalidElementId.IntegerValue
    level_name = ''
    if host_pt is not None:
        lvl = nearest_level(doc, host_pt.Z, levels)
        if lvl is not None:
            level_id = lvl.Id.IntegerValue
            level_name = _elem_name(lvl)

    # Auto-match by level. With more than one SMDB on a level there is no way
    # to guess correctly, so pick the first and flag it -- a silent wrong
    # guess would be worse than an obvious one the user can override.
    candidates = smdb_by_level.get(level_id, [])
    target = candidates[0] if candidates else None
    ambiguous = len(candidates) > 1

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
        notes=notes,
        available_smdbs=all_smdbs,
        target_smdb=target,
        existing_id=(existing_elem.Id.IntegerValue
                     if existing_elem is not None else None),
    )
    row.host_point = host_pt
    row.ambiguous_target = ambiguous
    return row


# =============================================================================
# PRE-FLIGHT VALIDATION
# =============================================================================

def validate_rows(rows, spec, smdbs):
    """Annotate every row with a Status / Severity before anything is built.

    Hard errors block the build. Warnings are advisory and let it proceed --
    the distinction matters because most real models have a few odd panels
    and refusing the whole run over them helps nobody.
    """
    smdb_by_id = dict((s.Id, s) for s in smdbs)

    # Slot budget: how many stand-ins each SMDB is about to receive.
    demand = {}
    for r in rows:
        if r.TargetSmdb is not None:
            demand[r.TargetSmdb.Id] = demand.get(r.TargetSmdb.Id, 0) + 1

    for r in rows:
        problems = []
        severity = STATUS_OK

        if r.TargetSmdb is None:
            problems.append('no SMDB on level "{0}"'.format(
                r.LevelName or '?'))
            severity = STATUS_ERROR
        else:
            smdb = smdb_by_id.get(r.TargetSmdb.Id)
            if smdb is not None and smdb.SlotCount is not None:
                needed = demand.get(smdb.Id, 0)
                if needed > smdb.SlotCount:
                    problems.append(
                        '{0} needs {1} slots, has {2}'.format(
                            smdb.Name, needed, smdb.SlotCount))
                    severity = STATUS_ERROR

        if getattr(r, 'ambiguous_target', False):
            problems.append('several SMDBs on this level -- check the target')
            if severity != STATUS_ERROR:
                severity = STATUS_WARN

        missing = [c for c in r.loads_internal if c not in spec.carriers]
        if missing:
            problems.append(
                'template has no carrier for {0}'.format(', '.join(missing)))
            if severity != STATUS_ERROR:
                severity = STATUS_WARN

        if r.notes:
            problems.extend(r.notes)
            if severity != STATUS_ERROR:
                severity = STATUS_WARN

        if r.existing_id is not None:
            problems.append('exists -- will be updated in place')

        if r.host_point is None:
            problems.append('linked panel has no location point')
            severity = STATUS_ERROR

        r.Severity = severity
        r.Status = u'; '.join(problems) if problems else u'ready'


# =============================================================================
# BUILD
# =============================================================================

def build_one(row, spec, template_pt):
    """Create or update one stand-in DP. Assumes an open transaction.

    Returns (created_bool, message). Raises on a failure worth aborting for.
    """
    if row.existing_id is not None:
        existing = doc.GetElement(ElementId(row.existing_id))
        if existing is not None:
            problems = _write_loads(existing, row, spec)
            _write_name(existing, row)
            return (False, '; '.join(problems) if problems else 'updated')

    translation = row.host_point - template_pt

    ids = List[ElementId]()
    ids.Add(spec.dp_id)
    for cid in spec.carrier_ids():
        ids.Add(cid)

    copied = ElementTransformUtils.CopyElements(doc, ids, translation)
    doc.Regenerate()

    new_dp, new_carriers = _sort_copies(copied, spec)
    if new_dp is None:
        raise Exception('copy did not produce a panel element')

    _tag(new_dp, row)
    _write_name(new_dp, row)

    # Did the copy bring the carrier circuits with it? If so we never have to
    # call ElectricalSystem.Create for them, which sidesteps the whole
    # REVIT-180706 0 V defect class for everything except the feeder.
    preserved = len(elec.get_branch_circuits(new_dp)) > 0
    if not preserved:
        _circuit_carriers(new_dp, new_carriers)
        doc.Regenerate()

    problems = _write_loads(new_dp, row, spec)

    target = doc.GetElement(ElementId(row.TargetSmdb.Id))
    _circuit_feeder(new_dp, target)

    if problems:
        return (True, '; '.join(problems))
    return (True, 'created' if preserved else 'created (circuits rebuilt)')


def _sort_copies(copied_ids, spec):
    """Split the copied ids into the DP and its carriers.

    Matched by type id rather than by position, because CopyElements does not
    document its return order.
    """
    new_dp = None
    carriers = []
    try:
        template_type = spec.dp.GetTypeId().IntegerValue
    except Exception:
        raise Exception('could not read the template DP type')

    for eid in copied_ids:
        elem = doc.GetElement(eid)
        if elem is None:
            continue
        try:
            this_type = elem.GetTypeId().IntegerValue
        except Exception:
            this_type = None
        if new_dp is None and this_type == template_type:
            new_dp = elem
        else:
            carriers.append(elem)
    return (new_dp, carriers)


def _circuit_carriers(new_dp, carriers):
    """Create one circuit per unused electrical connector on each carrier.

    Uses the Connector overload of Create, not the ElementId overload: with
    several connectors on one carrier the ElementId form gives no control
    over which connector is circuited.
    """
    for carrier in carriers:
        mep = elec.get_mep_model(carrier)
        if mep is None:
            continue
        try:
            connectors = list(mep.ConnectorManager.UnusedConnectors)
        except Exception:
            continue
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
                    'could not connect carrier to its DP: {0}'.format(ex))


def _circuit_feeder(new_dp, target_smdb):
    """Circuit the stand-in DP to its target SMDB."""
    if len(elec.get_all_circuits(new_dp)) > len(elec.get_branch_circuits(new_dp)):
        feeder = elec.get_feeder_circuit(new_dp)
        if feeder is not None:
            try:
                feeder.SelectPanel(target_smdb)
                return
            except Exception as ex:
                raise Exception('could not re-point feeder: {0}'.format(ex))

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
            raise Exception('could not connect DP to SMDB: {0}'.format(ex))
    raise Exception('no free connector on the stand-in DP to feed it from')


def _guard_voltage(circuit):
    """Abort the whole run if a created circuit came out at 0 V.

    REVIT-180706: on Revit 2024.0 / 2024.1, ElectricalSystem.Create() yields
    0 V / 1 pole circuits when the family's Voltage and Poles are INSTANCE
    parameters. Voltage is read-only, so the circuit cannot be repaired --
    and it will fail SelectPanel anyway. Better to stop at the first one than
    build two hundred broken circuits.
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
    for name in ('Panel Name', 'Mark'):
        ok, _ = set_param(new_dp, name, row.PanelName)
        if ok:
            return
    try:
        p = new_dp.get_Parameter(BuiltInParameter.RBS_ELEC_PANEL_NAME)
        if p is not None and not p.IsReadOnly:
            p.Set(row.PanelName)
    except Exception:
        pass


def _write_loads(dp_elem, row, spec):
    """Write each classification's connected load onto its carrier.

    Values stay in Revit internal units end to end -- read internal from the
    link, written internal here -- so the VA conversion factor never enters
    the picture and cannot be applied twice or missed.

    The load written is CONNECTED load, deliberately not post-diversity: the
    receiving SMDB applies its own diversity factors, and pushing an already
    diversified figure would apply diversity twice.

    Returns a list of human-readable problems, empty on full success.
    """
    problems = []
    mapped = carriers_by_classification(dp_elem)

    for classification, value in row.loads_internal.items():
        info = spec.carriers.get(classification)
        if info is None or not info['load_param']:
            problems.append('no carrier for {0}'.format(classification))
            continue
        carrier = mapped.get(classification)
        if carrier is None:
            problems.append('{0} carrier missing on the copy'.format(
                classification))
            continue
        ok, reason = set_param(carrier, info['load_param'], value)
        if not ok:
            problems.append('{0} load not written ({1})'.format(
                classification, reason))
    return problems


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
# MAIN
# =============================================================================

def main():
    output.print_md('# Panel Load Bridge')

    levels = get_all_levels(doc)
    if not levels:
        TaskDialog.Show(__title__, 'This model has no levels, so linked '
                                   'panels cannot be matched to an SMDB.')
        return

    output.print_md('**[1] Reading host panels...**')
    template_choices, specs = collect_template_choices()
    if not template_choices:
        TaskDialog.Show(
            __title__,
            'No electrical equipment in this model has circuits assigned '
            'to it.\n\n'
            'Build one stand-in DP by hand first -- with its load carriers '
            'circuited into it -- then run this tool and pick it as the '
            'template.')
        return

    grouped, unloaded = get_loaded_link_instances_by_type(doc)
    link_summary = '{0} loaded link file(s), {1} placement(s)'.format(
        len(grouped), sum(len(v) for v in grouped.values()))
    if unloaded:
        link_summary += '\n{0} unloaded link(s) will be skipped'.format(
            len(unloaded))

    setup = OA_PanelBridgeSetupWindow(template_choices, link_summary)
    setup.ShowDialog()
    if setup.result_action != 'scan':
        output.print_md('**[SKIP] Cancelled.**')
        return

    spec = specs.get(setup.result_template_id)
    template_choice = None
    for choice in template_choices:
        if choice.Id == setup.result_template_id:
            template_choice = choice
            break
    if spec is None or template_choice is None:
        output.print_md('**[ERROR] Template no longer available.**')
        return

    template_pt = _location_point(spec.dp)
    if template_pt is None:
        TaskDialog.Show(__title__,
                        'The template DP has no location point, so copies '
                        'cannot be positioned.')
        return

    output.print_md('**[2] Scanning links...**')
    smdbs = collect_smdbs(setup.result_template_id, levels)
    if not smdbs:
        TaskDialog.Show(__title__,
                        'No SMDB found. This model needs at least one '
                        'electrical panel to receive the stand-in DPs.')
        return

    existing = collect_existing_standins()
    rows, classifications, scan_notes = scan_links(smdbs, levels, existing)
    for note in scan_notes:
        output.print_md('&nbsp;&nbsp;&nbsp;[SKIP] {0}'.format(note))

    if not rows:
        TaskDialog.Show(__title__,
                        'No circuited panels were found in any loaded link.')
        return

    validate_rows(rows, spec, smdbs)
    output.print_md('&nbsp;&nbsp;&nbsp;{0} linked panel(s), '
                    '{1} classification(s): {2}'.format(
                        len(rows), len(classifications),
                        ', '.join(classifications)))

    window = OA_PanelBridgeWindow(rows, classifications, template_choice)
    window.ShowDialog()
    if window.result_action != 'build':
        output.print_md('**[SKIP] Cancelled at the mapping grid.**')
        return

    selected = [r for r in rows if r.IsSelected]
    output.print_md('**[3] Building {0} panel(s)...**'.format(len(selected)))

    created = 0
    updated = 0
    failed = 0
    log = []
    aborted = None

    group = TransactionGroup(doc, 'Panel Load Bridge')
    group.Start()
    try:
        for row in iter_with_progress(selected, 'Building stand-in panels'):
            t = Transaction(doc, 'Panel Load Bridge -- {0}'.format(
                row.PanelName))
            _quiet(t)
            try:
                t.Start()
                was_created, msg = build_one(row, spec, template_pt)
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
        '## Summary -- Panel Load Bridge\n'
        '| Result | Count |\n'
        '|---|---|\n'
        '| [OK]    Created | {0} |\n'
        '| [OK]    Updated | {1} |\n'
        '| [SKIP]  Not ticked | {2} |\n'
        '| [ERROR] Failed  | {3} |'.format(
            created, updated, len(rows) - len(selected), failed))

    if log:
        output.print_md('### Details')
        for line in log[:80]:
            output.print_md('&nbsp;&nbsp;&nbsp;{0}'.format(line))
        if len(log) > 80:
            output.print_md('&nbsp;&nbsp;&nbsp;... and {0} more'.format(
                len(log) - 80))

    if aborted:
        TaskDialog.Show(__title__,
                        'Build stopped early.\n\n{0}'.format(aborted))
    else:
        TaskDialog.Show(
            __title__,
            'Panel Load Bridge finished.\n\n'
            'Created: {0}\nUpdated: {1}\nFailed: {2}\n\n'
            'Open an SMDB panel schedule to check the totals.'.format(
                created, updated, failed))

    output.print_md('**[4] Done.**')


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
