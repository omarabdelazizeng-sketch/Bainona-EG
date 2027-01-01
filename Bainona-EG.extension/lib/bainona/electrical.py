# -*- coding: utf-8 -*-
"""
bainona.electrical -- Read-only helpers for Revit MEP electrical data.

Every function here is a pure DB read.  Nothing opens a Transaction, so all of
it is safe to call from inside a WPF handler AND safe to call against a LINKED
document (RevitLinkInstance.GetLinkDocument()).

Usage::

    from bainona.electrical import loads_by_classification, get_branch_circuits

    loads, notes = loads_by_classification(panel_instance)
    # loads -> {'PWR': 1937.5, 'LTG': 430.5, ...}   internal units


Verified API behaviour this module depends on
----------------------------------------------
1. MEPModel.GetAssignedElectricalSystems()
       -> the circuits this panel FEEDS (its own panel-schedule rows).
   MEPModel.GetElectricalSystems()
       -> parents AND children.
   The panel's own feeder is therefore the set difference of the two.
   Getting these the wrong way round inflates a panel by its own feeder load,
   which produces a plausible-looking wrong number.  Confirmed on the Autodesk
   Revit API forum (PerryLackowski, "Retrieve upstream electrical system").

2. ElectricalSystem.LoadClassifications is a read-only STRING, semicolon
   delimited when a circuit carries more than one classification.  It is NOT
   an ElementId and there is no singular LoadClassification property.

3. Loads are in Revit internal units, which for apparent power is NOT volt-
   amperes: 180 VA stores as 1937.50387...  (factor 1/0.3048^2 = 10.7639104).
   Read internal, write internal, and the units cancel with no conversion.
   Convert ONLY for display -- see to_va() / format_apparent().
"""

from bainona.ids import id_int, cat_id_equals
from bainona.panel_bridge_logic import feeds_panel_decision as _feeds_panel_decision
from bainona.panel_bridge_logic import direct_diversity
from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    ElementId,
    FilteredElementCollector,
    SpecTypeId,
    StorageType,
    UnitFormatUtils,
    UnitTypeId,
    UnitUtils,
)


# Revit internal apparent-power unit -> VA.  Used only as a fallback if the
# UnitUtils conversion is unavailable; see to_va().
_VA_PER_INTERNAL = 0.3048 * 0.3048


def _bip(name):
    """BuiltInParameter enum member by name, or None if this Revit build has
    no such member.

    Several electrical BuiltInParameter names are poorly documented and vary
    across versions.  Referencing a missing one raises AttributeError at
    attribute-access time -- which, if it happens while building an argument
    list, escapes the surrounding try block and kills the tool with an
    unhelpful error.  Every lookup in this module goes through here so a
    wrong or version-specific name degrades to "not available" instead.
    """
    return getattr(BuiltInParameter, name, None)


def _read_param(element, bip_names, storage_type):
    """First readable value among several candidate BuiltInParameter names.

    Returns None if none of the names exist on this build or resolve on this
    element.
    """
    for name in bip_names:
        bip = _bip(name)
        if bip is None:
            continue
        try:
            p = element.get_Parameter(bip)
        except Exception:
            continue
        if p is None or p.StorageType != storage_type:
            continue
        try:
            if storage_type == StorageType.Double:
                return float(p.AsDouble())
            if storage_type == StorageType.Integer:
                return int(p.AsInteger())
            if storage_type == StorageType.ElementId:
                return p.AsElementId()
            return p.AsString()
        except Exception:
            continue
    return None


# =============================================================================
# UNITS  (display only -- never convert on the read/write path)
# =============================================================================

def to_va(internal_value):
    """Convert an internal apparent-power value to volt-amperes.

    For DISPLAY ONLY.  Do not use this on the read-from-link ->
    write-to-carrier path: both ends are internal units and cancel out.
    """
    try:
        return UnitUtils.ConvertFromInternalUnits(
            internal_value, UnitTypeId.VoltAmperes)
    except Exception:
        return internal_value * _VA_PER_INTERNAL


def format_apparent(doc, internal_value):
    """Format an internal apparent-power value using the project's own units.

    Falls back to a plain VA string if UnitFormatUtils is unavailable.
    """
    try:
        return UnitFormatUtils.Format(
            doc.GetUnits(), SpecTypeId.ApparentPower, internal_value, False)
    except Exception:
        return '{0:.1f} VA'.format(to_va(internal_value))


# =============================================================================
# PANEL IDENTIFICATION
# =============================================================================

def collect_electrical_equipment(document):
    """Every placed OST_ElectricalEquipment FamilyInstance in `document`.

    Works on a linked document as well as the host.
    """
    try:
        return list(FilteredElementCollector(document)
                    .OfCategory(BuiltInCategory.OST_ElectricalEquipment)
                    .WhereElementIsNotElementType()
                    .ToElements())
    except Exception:
        return []


def get_mep_model(family_instance):
    """MEPModel of a FamilyInstance, or None if it has none.

    Non-MEP families raise or return None here, so every caller must guard.
    """
    try:
        return family_instance.MEPModel
    except Exception:
        return None


def is_electrical_equipment(element):
    """True if this element is in the Electrical Equipment category."""
    try:
        cat = element.Category
        if cat is None:
            return False
        return cat_id_equals(cat.Id, BuiltInCategory.OST_ElectricalEquipment)
    except Exception:
        return False


def is_panel(family_instance):
    """True if this instance behaves like a distribution panel.

    A panel is an electrical-equipment instance that FEEDS at least one
    circuit.  Equipment with no assigned circuits (a lone transformer, an
    un-circuited board) is not useful to this module and returns False.
    """
    return len(get_branch_circuits(family_instance)) > 0


def get_panel_name(family_instance):
    """Panel Name of an electrical-equipment instance, or '' if unavailable."""
    name = _read_param(family_instance,
                       ('RBS_ELEC_PANEL_NAME',), StorageType.String)
    if name:
        return name
    return _lookup_string(family_instance, 'Panel Name')


def find_distribution_system_param(family_instance):
    """The Distribution System Parameter object on this instance, or None.

    Tries the built-in enums first, then falls back to scanning every
    parameter for one named "Distribution System". The fallback matters: the
    BuiltInParameter name for this is poorly documented and varies, and
    relying on it alone made the tool report a correctly-configured board as
    unset.
    """
    for name in ('RBS_FAMILY_CONTENT_DISTRIBUTION_SYSTEM',
                 'RBS_ELEC_DISTRIBUTION_SYSTEM'):
        bip = _bip(name)
        if bip is None:
            continue
        try:
            p = family_instance.get_Parameter(bip)
        except Exception:
            continue
        if p is not None:
            return p
    try:
        for p in family_instance.Parameters:
            try:
                if 'distribution system' in p.Definition.Name.strip().lower():
                    return p
            except Exception:
                continue
    except Exception:
        pass
    return None


def distribution_system_info(family_instance):
    """(display name, located) for the instance's Distribution System.

    `located` is False when the parameter could not be found at all, which is
    NOT the same as the system being unset. Callers must not warn in that
    case -- see has_distribution_system().

    Read through AsValueString() rather than AsElementId() so it works
    whatever storage type the parameter turns out to use, and so the value
    can be compared across documents by name.
    """
    p = find_distribution_system_param(family_instance)
    if p is None:
        return ('', False)
    text = ''
    try:
        text = p.AsValueString() or ''
    except Exception:
        text = ''
    if not text:
        try:
            eid = p.AsElementId()
            if eid is not None and id_int(eid) > 0:
                text = '(set)'
        except Exception:
            pass
    if text.strip().lower() in ('', 'none', '<none>'):
        return ('', True)
    return (text, True)


def get_distribution_system_id(family_instance):
    """ElementId of the instance's Distribution System, or InvalidElementId."""
    p = find_distribution_system_param(family_instance)
    if p is None:
        return ElementId.InvalidElementId
    try:
        eid = p.AsElementId()
        if eid is not None:
            return eid
    except Exception:
        pass
    return ElementId.InvalidElementId


def has_distribution_system(family_instance):
    """True unless we positively determined the system is unset.

    Defaults to True when the parameter cannot be located. A false warning
    that stops someone using a correctly-configured board is worse than a
    missing one, because a genuinely unset system fails loudly at circuiting
    anyway with "the panel and circuit do not match".
    """
    name, located = distribution_system_info(family_instance)
    if not located:
        return True
    return bool(name)


def get_max_slots(family_instance):
    """Declared breaker-slot count of a panel, or None if not exposed.

    Used by the pre-flight slot-budget check.  Returns None rather than 0 when
    unknown, so callers can tell "no limit reported" from "zero slots".
    """
    val = _read_param(family_instance,
                      ('RBS_ELEC_PANEL_MAX_1POLE_BREAKERS',
                       'RBS_ELEC_PANEL_TOTAL_SLOTS_PARAM',
                       'RBS_ELEC_MAX_POLE_BREAKERS'),
                      StorageType.Integer)
    if val is not None and val > 0:
        return val
    for name in ('Max #1 Pole Breakers', 'Number of Slots'):
        try:
            p = family_instance.LookupParameter(name)
            if p is not None and p.StorageType == StorageType.Integer:
                val = p.AsInteger()
                if val > 0:
                    return val
        except Exception:
            continue
    return None


# =============================================================================
# PHASES
# =============================================================================

PHASES = ('A', 'B', 'C')


def phase_loads(family_instance):
    """{'A': load, 'B': load, 'C': load} on a panel, internal units.

    Returns None when the panel does not report per-phase loads at all --
    a single-phase board, or a family that does not expose them.

    This is what makes a stand-in reproduce the source's phase balance
    instead of merely its total. A dummy device is single-pole, so its whole
    classification lands on ONE phase: four dummies on a 20.5 kW panel gave
    5.1 / 14.1 / 1.3 where the real apartment, spread over forty circuits,
    gave 7.2 / 5.7 / 7.6. The totals matched exactly and the phase currents
    were nonsense.
    """
    out = {}
    for phase in PHASES:
        value = _read_param(
            family_instance,
            ('RBS_ELEC_APPARENT_LOAD_PHASE{0}'.format(phase),
             'RBS_ELEC_APPARENT_LOAD_PHASE_{0}'.format(phase)),
            StorageType.Double)
        if value is None:
            value = _lookup_double(
                family_instance, 'Apparent Load Phase {0}'.format(phase))
        if value is None:
            return None
        out[phase] = value
    return out


def panel_diversity(family_instance):
    """A panel's overall diversity: Total Estimated Demand / Total Connected.

    This is the figure the panel schedule prints as "Overall Diversity", and
    the one its Load After Diversity is built from (uniform across phases).
    Returns a float, or None when the panel has no connected load or reports
    no usable demand -- the caller then leaves the stand-in undiversified
    rather than guessing.

    Falls back to the panel's Total Demand Factor when the two totals are not
    both readable.
    """
    connected = _read_param(
        family_instance, ('RBS_ELEC_PANEL_TOTALLOAD_PARAM',),
        StorageType.Double)
    demand = _read_param(
        family_instance, ('RBS_ELEC_PANEL_TOTALESTLOAD_PARAM',),
        StorageType.Double)
    if connected is not None and connected > 0 \
            and demand is not None and demand > 0:
        return demand / connected
    factor = _read_param(
        family_instance, ('RBS_ELEC_PANEL_TOTAL_DEMAND_FACTOR_PARAM',),
        StorageType.Double)
    if factor is not None and factor > 0:
        return factor
    return None


def direct_panel_diversity(family_instance):
    """Diversity of the load wired straight to a board, without its fed panels.

    A copied SMDP's carriers hold only its direct load, while every DP it
    feeds is copied with its own diversity, so the board's overall factor
    applied to the direct load gets the total wrong (ESMDB-B1: 214.72 against
    216.861). Each fed panel's demand is taken as its connected load times
    its own diversity capped at 1 (what its copy carries), or times its
    feeder's power factor when it reports no diversity.

    Same as panel_diversity() when the board feeds no panel or its totals
    cannot be read.
    """
    connected = _read_param(
        family_instance, ('RBS_ELEC_PANEL_TOTALLOAD_PARAM',),
        StorageType.Double)
    demand = _read_param(
        family_instance, ('RBS_ELEC_PANEL_TOTALESTLOAD_PARAM',),
        StorageType.Double)
    if connected is None or demand is None:
        return panel_diversity(family_instance)
    fed = []
    seen = set()
    for circuit in get_branch_circuits(family_instance):
        for element in _safe_circuit_elements(circuit):
            try:
                if not passes_load_on(element):
                    continue
            except Exception:
                continue
            key = id_int(element.Id)
            if key in seen:
                continue
            seen.add(key)
            fed_connected = _read_param(
                element, ('RBS_ELEC_PANEL_TOTALLOAD_PARAM',),
                StorageType.Double)
            if fed_connected is None:
                fed_connected = circuit_apparent_load(circuit)
            diversity = panel_diversity(element)
            if diversity is not None:
                fed_demand = fed_connected * min(1.0, diversity)
            else:
                pf = circuit_power_factor(circuit)
                fed_demand = fed_connected * (pf if pf is not None else 1.0)
            fed.append((fed_connected, fed_demand))
    if not fed:
        return panel_diversity(family_instance)
    result = direct_diversity(connected, demand, fed)
    return result if result is not None else panel_diversity(family_instance)


def _lookup_double(element, name):
    """A Double parameter read by display name, or None."""
    try:
        p = element.LookupParameter(name)
    except Exception:
        return None
    if p is None or p.StorageType != StorageType.Double:
        return None
    try:
        return float(p.AsDouble())
    except Exception:
        return None


def split_across_phases(classification_total, phase_totals):
    """Spread one classification's load over the phases, in the panel's ratio.

    Both margins come out exact: each classification still sums to its own
    total, and each phase still sums to the source panel's phase total. The
    per-classification-per-phase split is not necessarily how the source
    arranged it -- that cannot be read from a panel -- but nothing upstream
    consumes that detail; the panel schedule reads classification totals and
    phase totals, and both are reproduced exactly.
    """
    grand = sum(phase_totals.values())
    if grand <= 0:
        share = 1.0 / len(PHASES)
        return dict((p, classification_total * share) for p in PHASES)
    return dict((p, classification_total * phase_totals[p] / grand)
                for p in PHASES)


# =============================================================================
# CIRCUITS
# =============================================================================

def get_branch_circuits(family_instance):
    """Circuits this panel FEEDS -- i.e. the rows of its own panel schedule.

    This is the set to sum when you want the panel's connected load.
    Returns [] for anything that is not a panel.
    """
    mep = get_mep_model(family_instance)
    if mep is None:
        return []
    try:
        systems = mep.GetAssignedElectricalSystems()
    except Exception:
        return []
    if systems is None:
        return []
    try:
        return list(systems)
    except Exception:
        return []


def feeder_circuit(family_instance):
    """The circuit that FEEDS this panel (its row on the upstream board).

    GetElectricalSystems() returns parents and children; the children are
    what get_branch_circuits() returns, so the feeder is what is left over.
    None for a panel that has not been circuited to anything yet.

    A panel can also sit on a circuit that has no panel of its own (made
    without picking a panel; the live FDM model has 123 of them), next to its
    real feeder. A leftover circuit WITH a BaseEquipment wins, so that empty
    circuit is never mistaken for the feeder; it is returned only when it is
    the only leftover, and callers treat a None BaseEquipment as unfed.
    """
    mep = get_mep_model(family_instance)
    if mep is None:
        return None
    try:
        everything = list(mep.GetElectricalSystems() or [])
    except Exception:
        return None
    fed = set(id_int(c.Id) for c in get_branch_circuits(family_instance))
    panel_less = None
    for circuit in everything:
        if id_int(circuit.Id) in fed:
            continue
        try:
            base = circuit.BaseEquipment
        except Exception:
            base = None
        if base is not None:
            return circuit
        if panel_less is None:
            panel_less = circuit
    return panel_less


def circuit_power_factor(circuit):
    """A circuit's power factor, or None if it cannot be read."""
    try:
        return float(circuit.PowerFactor)
    except Exception:
        return None


def circuit_classifications(circuit):
    """Load classification names on a circuit, as a list.

    LoadClassifications is a semicolon-delimited string; a circuit serving
    devices of more than one classification returns more than one name.
    """
    try:
        raw = circuit.LoadClassifications
    except Exception:
        return []
    if not raw:
        return []
    return [part.strip() for part in raw.split(';') if part.strip()]


def circuit_apparent_load(circuit):
    """Apparent load of a circuit in internal units, or 0.0."""
    try:
        return float(circuit.ApparentLoad)
    except Exception:
        return 0.0


# =============================================================================
# THE MAIN READ  --  per-classification connected load
# =============================================================================

def loads_by_classification(family_instance, has_carrier=None):
    """Connected load per load classification for one panel.

    Returns (loads, notes) where:
        loads -- {classification_name: internal apparent-power value}
        notes -- list of human-readable warnings about anything approximated

    Values are CONNECTED load, deliberately not post-diversity.  Pushing a
    diversified figure downstream would let the receiving panel apply its own
    diversity factors on top, applying diversity twice.

    Mixed-classification circuits are the awkward case: a circuit reporting
    "Power;Lighting" has a single ApparentLoad that cannot be split from the
    circuit alone.  This resolves them per-connector where possible and, when
    that fails, attributes the whole load to the first classification and
    records a note.  Nothing is ever silently dropped.

    has_carrier -- optional callable(classification) -> bool.  When given, an
    unsplittable mixed circuit goes to the first of its classifications that
    this returns True for, so the load lands somewhere that can hold it
    instead of on a classification the caller has no carrier for.  Falls back
    to the first classification when none qualify.
    """
    loads = {}
    notes = []

    for circuit in get_branch_circuits(family_instance):
        names = circuit_classifications(circuit)
        total = circuit_apparent_load(circuit)

        if not names:
            # An empty circuit (no devices, 0 VA) loses nothing: stay silent.
            if to_va(total) >= 0.05:
                notes.append('circuit {0} has no load classification; '
                             '{1:.1f} VA not attributed'.format(
                                 _circuit_label(circuit), to_va(total)))
            continue

        if len(names) == 1:
            _add(loads, names[0], total)
            continue

        # Mixed classification -- try to split it per connected element.
        split, ok = _split_mixed_circuit(circuit, names)
        if ok:
            for name, value in split.items():
                _add(loads, name, value)
        else:
            target = names[0]
            if has_carrier is not None:
                for name in names:
                    if has_carrier(name):
                        target = name
                        break
            _add(loads, target, total)
            notes.append('circuit {0} mixes {1}; could not split per '
                         'connector, attributed all {2:.1f} VA to {3}'.format(
                             _circuit_label(circuit), ' + '.join(names),
                             to_va(total), target))

    return (loads, notes)


def loads_by_classification_direct(family_instance):
    """Loads carried directly by a panel, excluding circuits feeding panels.

    Returns (loads, skipped), where skipped contains readable circuit
    diagnostics. Mixed panel/device circuits keep their device portion only
    when the connector split can identify it; otherwise the circuit is
    reported as unread. This intentionally does not change the DP reader.
    """
    loads = {}
    skipped = []
    for circuit in get_branch_circuits(family_instance):
        label = _circuit_label(circuit)
        if _is_space_circuit(circuit):
            skipped.append('{0}: Space circuit skipped'.format(label))
            continue
        names = circuit_classifications(circuit)
        total = circuit_apparent_load(circuit)
        elements = _safe_circuit_elements(circuit)
        panels = [e for e in elements if passes_load_on(e)]
        devices = [e for e in elements if e not in panels]
        if panels:
            panel_names = [_panel_element_name(e) for e in panels]
            if not devices:
                skipped.append('{0}: feeds {1}'.format(
                    label, ', '.join(panel_names)))
                continue
            split, ok = _split_mixed_circuit(circuit, names)
            if ok:
                # The split is by per-element connectors. Retain only the
                # classifications actually belonging to non-panel elements.
                for elem in devices:
                    cls = _element_classification(elem, names)
                    value = _connector_apparent_load(elem)
                    if cls is not None and value is not None:
                        _add(loads, cls, value)
                skipped.append('{0}: mixed circuit feeds {1}; device part '
                               'was split and kept'.format(
                                   label, ', '.join(panel_names)))
            else:
                skipped.append('{0}: mixed circuit feeds {1}; device part '
                               'unread and omitted'.format(
                                   label, ', '.join(panel_names)))
            continue
        if not names:
            if to_va(total) >= 0.05:
                skipped.append('{0}: no load classification; {1:.1f} VA '
                               'unread'.format(label, to_va(total)))
            continue
        if len(names) == 1:
            _add(loads, names[0], total)
            continue
        split, ok = _split_mixed_circuit(circuit, names)
        if ok:
            for name, value in split.items():
                _add(loads, name, value)
        else:
            _add(loads, names[0], total)
            skipped.append('{0}: mixed load could not be split; all load '
                           'attributed to {1}'.format(label, names[0]))
    return (loads, skipped)


def _safe_circuit_elements(circuit):
    try:
        return list(circuit.Elements or [])
    except Exception:
        return []


def _element_feeds_panel(element):
    return feeds_panel_decision(_family_part_type(element),
                                is_panel(element))


def passes_load_on(element):
    """True for a fed panel or transformer that has circuits of its own.

    A control panel family with nothing wired to it feeds no other board, so
    its circuit's load belongs to the board that feeds it. Counting it as a
    fed panel dropped a 45 kW fan sharing its circuit (podium ESMDB-B2,
    circuit 12).
    """
    return _element_feeds_panel(element) and is_panel(element)


def feeds_panel_decision(part_type_name, panel_by_circuits=False):
    """Pure decision: does an element count as a panel/transformer feeder?"""
    return _feeds_panel_decision(part_type_name, panel_by_circuits)


def _family_part_type(element):
    """Return the family's PartType name if it is a panel/transformer type.

    FAMILY_CONTENT_PART_TYPE is a parameter of the Family element, not of the
    instance, so read the instance first and then its Symbol.Family. PartType
    lives in Autodesk.Revit.DB; enum members are compared as integers.
    """
    try:
        from Autodesk.Revit.DB import PartType
    except Exception:
        return ''
    bip = getattr(BuiltInParameter, 'FAMILY_CONTENT_PART_TYPE', None)
    if bip is None:
        return ''
    owners = [element]
    try:
        owners.append(element.Symbol.Family)
    except Exception:
        pass
    for owner in owners:
        try:
            param = owner.get_Parameter(bip)
            if param is None or not param.HasValue:
                continue
            value = param.AsInteger()
        except Exception:
            continue
        for name in ('PanelBoard', 'SwitchBoard', 'OtherPanel',
                     'Transformer'):
            member = getattr(PartType, name, None)
            try:
                if member is not None and int(member) == value:
                    return name
            except Exception:
                pass
    return ''


def _is_space_circuit(circuit):
    for attr in ('CircuitType', 'SystemType'):
        try:
            value = getattr(circuit, attr)
            if 'space' in str(value).lower():
                return True
        except Exception:
            pass
    return False


def _panel_element_name(element):
    try:
        return get_panel_name(element) or _lookup_string(
            element, 'Panel Name') or _lookup_string(element, 'Mark') or '?'
    except Exception:
        return '?'


def _split_mixed_circuit(circuit, names):
    """Attempt to attribute a mixed circuit's load per connected element.

    Returns ({classification: value}, True) on success, ({}, False) if the
    per-connector read is unavailable -- which it may well be in IronPython,
    since MEPFamilyConnectorInfo downcasting is not guaranteed.
    """
    result = {}
    try:
        elements = list(circuit.Elements)
    except Exception:
        return ({}, False)
    if not elements:
        return ({}, False)

    found_any = False
    for elem in elements:
        value = _connector_apparent_load(elem)
        name = _element_classification(elem, names)
        if value is None or name is None:
            continue
        found_any = True
        _add(result, name, value)

    if not found_any:
        return ({}, False)
    return (result, True)


def _connector_apparent_load(element):
    """Apparent load read off an element's electrical connectors, or None.

    Connector itself is not an Element and carries no parameters; the load
    lives on MEPFamilyConnectorInfo, reachable via GetMEPConnectorInfo().
    """
    mep = get_mep_model(element)
    if mep is None:
        return None
    try:
        connectors = list(mep.ConnectorManager.Connectors)
    except Exception:
        return None

    total = 0.0
    hit = False
    for conn in connectors:
        try:
            info = conn.GetMEPConnectorInfo()
            if info is None:
                continue
            load_bip = _bip('RBS_ELEC_APPARENT_LOAD')
            if load_bip is None:
                return None
            pval = info.GetConnectorParameterValue(ElementId(load_bip))
            if pval is None:
                continue
            total += float(pval.Value)
            hit = True
        except Exception:
            continue
    if not hit:
        return None
    return total


def _element_classification(element, candidate_names):
    """Best-guess load classification name for one connected element.

    Only names already seen on the circuit are considered, so a stray value
    cannot invent a classification that is not really there.
    """
    for name in ('Load Classification', 'Panel Schedule Load Classification'):
        val = _lookup_string(element, name)
        if val and val in candidate_names:
            return val
    return None


def _add(mapping, key, value):
    mapping[key] = mapping.get(key, 0.0) + value


# =============================================================================
# CROSS-CHECK AGAINST THE PANEL'S OWN SCHEDULE
# =============================================================================

# =============================================================================
# SMALL PRIVATE READERS
# =============================================================================

def _lookup_string(element, name):
    try:
        p = element.LookupParameter(name)
        if p is None:
            return ''
        if p.StorageType == StorageType.String:
            return p.AsString() or ''
        return p.AsValueString() or ''
    except Exception:
        return ''


def _circuit_label(circuit):
    """Short human-readable identifier for a circuit, for report lines."""
    try:
        num = circuit.CircuitNumber
        if num:
            return num
    except Exception:
        pass
    try:
        return str(id_int(circuit.Id))
    except Exception:
        return '?'
