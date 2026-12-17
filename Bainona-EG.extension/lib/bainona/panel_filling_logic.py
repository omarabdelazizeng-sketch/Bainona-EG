# -*- coding: utf-8 -*-
"""Panel Filling -- pure rules (no Revit imports, testable offline).

Ported from the BEC "Panel Filling" button, confirmed on DB-B1 (14.12.2026).
The Revit reads live in panel_filling_revit.py; writes live in the tool's
script.py.
"""

from collections import OrderedDict

# ----------------------------------------------------------------- settings
P_LOCATION = "Location"
P_NUMBER = "Number %d"
P_TYPE = "Type %d"
P_POWER = "Power-T%d"
MAX_TYPES = 4
SEPARATOR = " / "
NOT_FOUND = "-"          # unknown space -> "-", filled manually (user rule)
FT = 3.28084

# Type codes for families without a Type Mark. All words must appear in
# "family + type" (uppercase); first match wins. A Type Mark always wins.
KEYWORD_CODES = [
    (("INDUSTRIAL", "SOCKET"), "IND SOCKET"),
    (("TWIN", "SOCKET"), "TSSO"),
    (("SINGLE", "SOCKET"), "SSO"),
    (("COOKER",), "CCU"),
    (("WATER HEATER",), "WH"),
    (("WH OUTLET",), "WH"),
    (("WASHING",), "WM"),
    (("DISH",), "DW"),
    (("HOOD",), "KH"),
    (("CURTAIN",), "EO"),
    (("NATURAL GAS",), "NG"),
]
WP_SUFFIXES = ("-W.P", "-WP", " W.P", " WP", "_WP", "(WP)", "(W.P)")
LOAD_PARAMS = ["Apparent Load", "APPARENT LOAD", "POWER"]

LIGHT_STOREY_DROP_M = 1.0   # soffit-hosted lights sit above the next FFL
SCAN_STEP_M = 0.5

try:
    _TEXT = (str, unicode)  # noqa: F821  (IronPython 2.7)
except NameError:
    _TEXT = (str,)


def all_param_names():
    """Location, Number 1-4, Type 1-4, Power-T1-4 in write order."""
    names = [P_LOCATION]
    for n in range(1, MAX_TYPES + 1):
        names.extend([P_NUMBER % n, P_TYPE % n, P_POWER % n])
    return names


# ----------------------------------------------------------------- labels
def strip_wp(label):
    """Remove W.P suffixes (repeatedly) from a type label."""
    s = label.strip()
    changed = True
    while changed:
        changed = False
        for suf in WP_SUFFIXES:
            if s.upper().endswith(suf):
                s = s[:-len(suf)].rstrip(" -_")
                changed = True
    return s


def type_code(mark, family_name, type_name):
    """Type Mark, else KEYWORD_CODES on 'family type', else the type name."""
    if mark and mark.strip():
        return strip_wp(mark)
    name = strip_wp(type_name or "")
    text = ((family_name or "") + " " + name).upper()
    for words, code in KEYWORD_CODES:
        if all(w in text for w in words):
            return code
    return name


def fmt(v):
    """Number as text, up to 3 decimals, no trailing zeros."""
    return ("%.3f" % v).rstrip("0").rstrip(".")


def cct_key(number):
    """Sort key of a circuit number, as in the source ('A12' -> ('A', 12))."""
    n = number or ""
    try:
        return (n[0], int(n[1:]))
    except Exception:
        return (n, 0)


# ----------------------------------------------------------------- location
def merge_locations(names_in_order, current_text):
    """(Location text, kept note or None).

    Names are deduped in order, unknowns (None / "" / "-") go last as "-".
    A hand-typed current value is kept when the result contains "-".
    """
    locs = OrderedDict()
    for n in names_in_order:
        locs[n or NOT_FOUND] = True
    names = [n for n in locs if n != NOT_FOUND]
    if NOT_FOUND in locs:
        names.append(NOT_FOUND)
    loc = SEPARATOR.join(names)
    cur = (current_text or "").strip()
    if NOT_FOUND in names and cur and cur != loc:
        return cur, u"kept manual Location '{0}' (computed '{1}')".format(cur, loc)
    return loc, None


# ----------------------------------------------------------------- grouping
def _rec(record, key):
    if isinstance(record, dict):
        return record.get(key)
    return getattr(record, key, None)


def group_elements(records):
    """[(label, count_or_metres, kw_per_unit)] in first-seen order.

    record: {label, linear_m or None, kw or None}. Linear lights group as
    "<label>/m": total metres (2 dp) and kW per metre (4 dp, from the summed
    kW). Other types: count, kW of the FIRST element of that label.
    If any light of a linear group has no load, its rate is None (unknown),
    so the preview warns instead of spreading the known kW over all metres.
    """
    groups = OrderedDict()   # label -> [count or metres, kW, linear?, sum kW, load missing?]
    for r in records:
        label = _rec(r, "label")
        length = _rec(r, "linear_m")
        kw = _rec(r, "kw")
        if length is not None:
            g = groups.setdefault(label + "/m", [0.0, None, True, 0.0, False])
            g[0] += length
            if kw is None:
                g[4] = True
            else:
                g[3] += kw
        else:
            g = groups.setdefault(label, [0, kw, False, 0.0, False])
            g[0] += 1
    for g in groups.values():
        if g[2]:
            known = g[0] and g[3] and not g[4]
            g[1] = round(g[3] / g[0], 4) if known else None
            g[0] = round(g[0], 2)
    return [(t, g[0], g[1]) for t, g in groups.items()]


# ----------------------------------------------------------------- plan
class CircuitPlan(object):
    """What will be written to one circuit."""

    def __init__(self, number, old_load_name, new_load_name, location,
                 items, warnings, kept):
        self.number = number
        self.old_load_name = old_load_name
        self.new_load_name = new_load_name
        self.location = location
        self.items = items          # [(label, count_or_metres, kw)] max 4
        self.warnings = warnings
        self.kept = kept
        self.circuit_id = None      # set by the Revit reader
        self.held_slots = []        # slots left as they are (1-based)

    def load_name_changes(self):
        return bool(self.new_load_name) and \
            self.new_load_name != (self.old_load_name or "")

    def load_name_text(self):
        old = self.old_load_name or ""
        if self.new_load_name in (None, old):
            return old
        return u"{0} -> {1}".format(old, self.new_load_name)

    def group_text(self, i):
        if (i + 1) in self.held_slots:
            return u"(left as it is)"
        if i >= len(self.items):
            return NOT_FOUND
        label, cnt, kw = self.items[i]
        return u"{0} x {1} @ {2}".format(
            fmt(cnt), label, fmt(kw) if kw is not None else "-")

    def notes(self):
        parts = list(self.warnings)
        if self.kept:
            parts.append(self.kept)
        return parts


def plan_circuit(number, old_load_name, current_location, records):
    """CircuitPlan for one circuit.

    record: {location, load_class, label, linear_m, kw}; location /
    load_class may be None.
    """
    warnings = []
    classes = OrderedDict()
    for r in records:
        lc = _rec(r, "load_class")
        if lc:
            classes[lc] = True
    loc, kept = merge_locations([_rec(r, "location") for r in records],
                                current_location)
    if kept:
        kept = u"{0}: {1}".format(number, kept)
    groups = group_elements(records)
    if len(groups) > MAX_TYPES:
        warnings.append(u"{0}: {1} types, only first {2} filled".format(
            number, len(groups), MAX_TYPES))
    items = groups[:MAX_TYPES]
    for t, cnt, kw in items:
        if kw is None:
            warnings.append(u"{0}: no load found for type {1}".format(number, t))
    load_name = SEPARATOR.join(classes.keys()) or None
    if load_name is None:
        warnings.append(
            u"{0}: no Load Classification found, Load Name kept".format(number))
    return CircuitPlan(number, old_load_name, load_name, loc, items,
                       warnings, kept)


def plan_values(plan):
    """[(parameter name, value)] for Location and the 4 slots; None blanks.
    Slots in plan.held_slots are left out (not written at all)."""
    out = [(P_LOCATION, plan.location)]
    for i in range(MAX_TYPES):
        n = i + 1
        if n in plan.held_slots:
            continue
        if i < len(plan.items):
            typ, cnt, kw = plan.items[i]
            out.extend([(P_NUMBER % n, cnt), (P_TYPE % n, typ),
                        (P_POWER % n, kw)])
        else:
            out.extend([(P_NUMBER % n, None), (P_TYPE % n, None),
                        (P_POWER % n, None)])
    return out


def hold_unclearable(plan, stuck):
    """Adjust a plan for values Revit cannot blank.

    stuck: names plan_values() would blank (None) that already hold a value
    and cannot be cleared (Parameter.ClearValue works only on a shared
    parameter set to hide when it has no value). No substitute value such
    as 0 is written. A slot with any stuck name is left whole, used or not,
    so a slot never mixes new values with an old one (a new type's count
    beside the previous type's power). Each held slot is a warning, shown
    in the preview before Write.
    """
    stuck = set(stuck)
    if not stuck:
        return
    for i in range(MAX_TYPES):
        n = i + 1
        names = [P_NUMBER % n, P_TYPE % n, P_POWER % n]
        hit = [x for x in names if x in stuck]
        if not hit:
            continue
        plan.held_slots.append(n)
        plan.warnings.append(
            u"{0}: slot {1} left as it is, {2} cannot be cleared; "
            u"clear it by hand".format(plan.number, n, u", ".join(hit)))


# ----------------------------------------------------------------- units
def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        or type(value).__name__ in ("long", "Int64", "Double")


def _spec_parts(spec):
    """('autodesk.spec.aec.electrical', 'apparentpower') from a spec TypeId
    such as 'autodesk.spec.aec.electrical:apparentPower-2.0.0' (lower case).
    Exact parts, so powerDensity is never read as power."""
    low = (spec or "").strip().lower()
    if ":" not in low:
        return low, ""
    group, rest = low.split(":", 1)
    return group, rest.split("-", 1)[0]


def value_for_param(spec_type_id, storage, value):
    """(value_to_set, note) for a parameter, or ValueError(reason).

    storage: 'String' / 'Integer' / 'Double' (str(StorageType) works).
    Double values that need a unit come back as ('convert', unit, float)
    with unit 'kVA', 'kW' or 'm'; script.py converts to internal units.
    None -> (None, None): blank the slot.
    """
    if value is None:
        return None, None
    st = str(storage).split(".")[-1]
    is_num = _is_number(value)
    if st == "String":
        return (fmt(value) if is_num else value), None
    if not is_num:
        raise ValueError(u"text '{0}' for a {1} parameter".format(value, st))
    if st == "Integer":
        n = int(round(value))
        note = None
        if float(value) != float(n):
            note = u"rounded {0} to {1}".format(fmt(value), n)
        return n, note
    if st == "Double":
        spec = (spec_type_id or "").strip()
        group, name = _spec_parts(spec)
        if not spec or name == "number":
            return float(value), None
        if group == "autodesk.spec.aec.electrical" and name == "apparentpower":
            return ("convert", "kVA", float(value)), None
        if group == "autodesk.spec.aec.electrical" and name == "power":
            return ("convert", "kW", float(value)), None
        if group == "autodesk.spec.aec" and name == "length":
            return ("convert", "m", float(value)), None
        raise ValueError(u"unsupported unit {0}".format(spec))
    raise ValueError(u"unsupported storage {0}".format(st))
