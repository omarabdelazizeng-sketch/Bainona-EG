# -*- coding: utf-8 -*-
"""Panel Filling -- Revit READS only (no transactions, no writes).

Safe to call from a WPF handler. Rules live in panel_filling_logic.py.
"""

from collections import OrderedDict

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    Domain,
    ElementId,
    FilteredElementCollector,
    Level,
    LocationCurve,
    LocationPoint,
    RevitLinkInstance,
    StorageType,
    UnitTypeId,
    UnitUtils,
    XYZ,
)

from bainona.electrical import (
    collect_electrical_equipment,
    get_branch_circuits,
    get_panel_name,
)
from bainona.data_link_collect import can_clear
from bainona.ids import id_int
from bainona.panel_filling_logic import (
    FT,
    LIGHT_STOREY_DROP_M,
    LOAD_PARAMS,
    P_LOCATION,
    SCAN_STEP_M,
    all_param_names,
    cct_key,
    hold_unclearable,
    plan_circuit,
    plan_values,
    type_code,
)

_LIGHT_CAT = int(BuiltInCategory.OST_LightingFixtures)


# ----------------------------------------------------------------- panels
def list_panels(doc):
    """OrderedDict key -> panel, sorted by key. Duplicate names get ' [id]'."""
    by_name = OrderedDict()
    for pn in collect_electrical_equipment(doc):
        try:
            name = get_panel_name(pn) or pn.Name
        except Exception:
            name = '?'
        by_name.setdefault(name, []).append(pn)
    out = {}
    for name, items in by_name.items():
        if len(items) == 1:
            out[name] = items[0]
        else:
            for pn in items:
                out[u'{0} [{1}]'.format(name, id_int(pn.Id))] = pn
    return OrderedDict((k, out[k]) for k in sorted(out.keys()))


def panel_circuits(panel):
    """Branch circuits of the panel (CircuitType Circuit), sorted by number."""
    pid = id_int(panel.Id)
    out = []
    for c in get_branch_circuits(panel):
        try:
            base = c.BaseEquipment
            if base is None or id_int(base.Id) != pid:
                continue
            if str(c.CircuitType) != 'Circuit':
                continue
        except Exception:
            continue
        out.append(c)
    out.sort(key=lambda c: cct_key(c.CircuitNumber))
    return out


def missing_params(doc, circuits):
    """BEC parameter names the first circuit lacks ([] if no circuits)."""
    if not circuits:
        return []
    c = circuits[0]
    return [n for n in all_param_names() if c.LookupParameter(n) is None]


# ----------------------------------------------------------------- geometry
def is_light(el):
    cat = el.Category
    return cat is not None and id_int(cat.Id) == _LIGHT_CAT


def elem_point(el):
    loc = el.Location
    if isinstance(loc, LocationPoint):
        return loc.Point
    if isinstance(loc, LocationCurve):
        return loc.Curve.Evaluate(0.5, True)
    bb = el.get_BoundingBox(None)
    return (bb.Min + bb.Max) * 0.5 if bb else None


def name_of(spatial):
    p = spatial.get_Parameter(BuiltInParameter.ROOM_NAME)
    n = p.AsString() if p else None
    return n.strip().upper() if n and n.strip() else None


class RoomLocator(object):
    """Finds the space / room name of an element. Precomputes once per run."""

    def __init__(self, doc):
        self.doc = doc
        # link type id int -> (link doc, [inverse transforms])
        self.links = OrderedDict()
        for li in FilteredElementCollector(doc).OfClass(RevitLinkInstance):
            try:
                ld = li.GetLinkDocument()
            except Exception:
                ld = None
            if ld is None:
                continue
            key = id_int(li.GetTypeId())
            entry = self.links.setdefault(key, (ld, []))
            entry[1].append(li.GetTotalTransform().Inverse)
        self.has_spaces = FilteredElementCollector(doc).OfCategory(
            BuiltInCategory.OST_MEPSpaces).GetElementCount() > 0
        self.has_rooms = FilteredElementCollector(doc).OfCategory(
            BuiltInCategory.OST_Rooms).GetElementCount() > 0
        # Linked rooms count only if tagged in their model; a link with no
        # room tags at all accepts every named room.
        self.tagged = set()
        self.untagged_links = set()
        for key, (ld, _invs) in self.links.items():
            n = 0
            for tg in FilteredElementCollector(ld).OfCategory(
                    BuiltInCategory.OST_RoomTags).WhereElementIsNotElementType():
                try:
                    self.tagged.add((key, id_int(tg.Room.Id)))
                    n += 1
                except Exception:
                    pass   # tag without a room (orphaned): ignored as in source
            if n == 0:
                self.untagged_links.add(key)
        self.levels = sorted(lv.ProjectElevation for lv in
                             FilteredElementCollector(doc).OfClass(Level))

    def summary(self):
        if not self.has_spaces and not self.has_rooms and not self.links:
            return (u"No MEP spaces, no rooms and no loaded links in this "
                    u"model: every Location will be '-'.")
        return None

    def _room_ok(self, key, rm):
        return key in self.untagged_links or (key, id_int(rm.Id)) in self.tagged

    def _ref_level_elev(self, el):
        for bip in (BuiltInParameter.INSTANCE_SCHEDULE_ONLY_LEVEL_PARAM,
                    BuiltInParameter.FAMILY_LEVEL_PARAM,
                    BuiltInParameter.INSTANCE_REFERENCE_LEVEL_PARAM):
            p = el.get_Parameter(bip)
            if p and p.AsElementId() != ElementId.InvalidElementId:
                lv = self.doc.GetElement(p.AsElementId())
                if isinstance(lv, Level):
                    return lv.ProjectElevation
        return None

    def _storey_floor(self, z):
        below = [e for e in self.levels if e <= z]
        return below[-1] if below else None

    def _work_point(self, el):
        p = elem_point(el)
        if p is None:
            return None, None
        if is_light(el):                          # ceiling light -> storey below
            z = p.Z - LIGHT_STOREY_DROP_M * FT
            return XYZ(p.X, p.Y, z), self._storey_floor(z)
        ref = self._ref_level_elev(el)
        floor = ref if ref is not None and ref <= p.Z else self._storey_floor(p.Z)
        return p, floor

    def name_at(self, el):
        """Host space / room or accepted linked room name, scanning down to
        the element's own storey floor; None if none."""
        p, floor = self._work_point(el)
        if p is None:
            return None
        doc = self.doc
        z = p.Z + (0.0 if is_light(el) else 0.3 * FT)
        z_min = (floor + 0.3 * FT) if floor is not None else z - 3.0 * FT
        while z >= z_min:
            q = XYZ(p.X, p.Y, z)
            if self.has_spaces:
                sp = doc.GetSpaceAtPoint(q)
                if sp and name_of(sp):
                    return name_of(sp)
            if self.has_rooms:
                rm = doc.GetRoomAtPoint(q)
                if rm and name_of(rm):
                    return name_of(rm)
            for key, (ld, invs) in self.links.items():
                for inv in invs:
                    try:
                        rm = ld.GetRoomAtPoint(inv.OfPoint(q))
                    except Exception:
                        rm = None
                    if rm and name_of(rm) and self._room_ok(key, rm):
                        return name_of(rm)
            z -= SCAN_STEP_M * FT
        return None


# ----------------------------------------------------------------- elements
def _type_name(et):
    p = et.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
    name = p.AsString() if p is not None else None
    if name:
        return name
    try:
        return et.Name
    except Exception:
        return '?'


def type_label(doc, el):
    et = doc.GetElement(el.GetTypeId())
    if et is None:
        return "?"
    p = et.get_Parameter(BuiltInParameter.ALL_MODEL_TYPE_MARK)
    mark = p.AsString() if p is not None else None
    fam = getattr(et, "FamilyName", "") or ""
    return type_code(mark, fam, _type_name(et))


def connector_kw(el):
    """Apparent load on the element's electrical connector (kVA), or None."""
    try:
        for c in el.MEPModel.ConnectorManager.Connectors:
            if c.Domain != Domain.DomainElectrical:
                continue
            v = c.GetMEPConnectorInfo().GetConnectorParameterValue(
                ElementId(BuiltInParameter.RBS_ELEC_APPARENT_LOAD))
            if v is not None and v.Value > 0:
                return round(UnitUtils.ConvertFromInternalUnits(
                    v.Value, UnitTypeId.KilovoltAmperes), 3)
    except Exception:
        pass   # no MEP model / connector info: same as the source, no load
    return None


def load_kw(doc, el):
    """Load of one element: lights -> connector; else LOAD_PARAMS type first."""
    if is_light(el):
        kw = connector_kw(el)
        if kw is not None:
            return kw
    et = doc.GetElement(el.GetTypeId())
    for src in (et, el):
        if src is None:
            continue
        cands = [src.LookupParameter(n) for n in LOAD_PARAMS]
        cands.append(src.get_Parameter(BuiltInParameter.RBS_ELEC_APPARENT_LOAD))
        for p in cands:
            if p and p.HasValue and p.StorageType == StorageType.Double \
                    and p.AsDouble() > 0:
                return round(UnitUtils.ConvertFromInternalUnits(
                    p.AsDouble(), UnitTypeId.KilovoltAmperes), 3)
    return None


def linear_length_m(el):
    """Metres of a length-driven linear light (instance Length + POWER)."""
    if not is_light(el):
        return None
    lp = el.LookupParameter("Length")
    pp = el.LookupParameter("POWER")
    if lp is None or pp is None or not lp.HasValue or not pp.HasValue \
            or lp.StorageType != StorageType.Double:
        return None
    m = lp.AsDouble() / FT
    return m if m > 0 else None


def load_class(doc, el):
    """Load Classification of the element's family (type, then instance)."""
    et = doc.GetElement(el.GetTypeId())
    for src in (et, el):
        if src is None:
            continue
        p = src.LookupParameter("Load Classification")
        if p is None or not p.HasValue:
            continue
        if p.StorageType == StorageType.ElementId:
            v = p.AsValueString()
        else:
            v = p.AsString()
        if v and v.strip():
            return v.strip()
    return None


# ----------------------------------------------------------------- plans
def element_record(doc, el, locator):
    length = linear_length_m(el)
    return {
        'location': locator.name_at(el),
        'load_class': load_class(doc, el),
        'label': type_label(doc, el),
        'linear_m': length,
        'kw': load_kw(doc, el),
    }


def build_plans(doc, panel, locator, circuits=None):
    """CircuitPlan per branch circuit of the panel, in circuit order."""
    if circuits is None:
        circuits = panel_circuits(panel)
    plans = []
    for c in circuits:
        records = [element_record(doc, el, locator) for el in c.Elements]
        cur_p = c.LookupParameter(P_LOCATION)
        cur = (cur_p.AsString() or "") if cur_p else ""
        plan = plan_circuit(c.CircuitNumber, c.LoadName or "", cur, records)
        plan.circuit_id = id_int(c.Id)
        hold_unclearable(plan, unclearable(doc, c, plan))
        plans.append(plan)
    return plans


def unclearable(doc, circuit, plan):
    """Names the plan would blank that hold a value Revit cannot clear.
    Text is blanked with Set(''), so only non-text parameters count."""
    out = []
    for name, value in plan_values(plan):
        if value is not None:
            continue
        p = circuit.LookupParameter(name)
        if p is None or p.StorageType == StorageType.String or not p.HasValue:
            continue
        if not can_clear(doc, p):
            out.append(name)
    return out
