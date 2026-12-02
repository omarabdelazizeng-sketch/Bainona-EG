"""Pure load allocation rules for Panel Load Bridge."""

PANEL_PART_TYPES = frozenset((
    'PanelBoard', 'SwitchBoard', 'OtherPanel', 'Transformer'))


def feeds_panel_decision(part_type_name, panel_by_circuits=False):
    """Does the element count as a panel/transformer circuit destination?"""
    return bool(panel_by_circuits or part_type_name in PANEL_PART_TYPES)


def round_robin_order(groups):
    """Interleave grouped items by index, preserving group and item order.

    ``groups`` is an iterable of ``(classification, items)`` pairs. The result
    contains ``(classification, index, item)`` triples, taking item zero from
    every group before item one from any group.
    """
    groups = list(groups or [])
    ordered = []
    max_length = max([len(items or []) for _classification, items in groups]
                     or [0])
    for index in range(max_length):
        for classification, items in groups:
            items = items or []
            if index < len(items):
                ordered.append((classification, index, items[index]))
    return ordered


def parse_slots(slot_index):
    """'1,3,5' (ElectricalSystem.SlotIndex) -> [1, 3, 5]; junk is skipped."""
    out = []
    for part in str(slot_index or '').replace(';', ',').split(','):
        part = part.strip()
        if part.isdigit():
            out.append(int(part))
    return out


def slot_fit(max_slots, occupied, demands):
    """Estimate whether new circuits fit on a board.

    ``max_slots`` is the board's pole count, ``occupied`` a list of slot
    lists (one per existing circuit), ``demands`` the pole count of each new
    circuit. A multi-pole circuit needs its poles side by side in one column,
    so a board can refuse a 3-pole feeder with three free poles. The column
    layout is read from an existing multi-pole circuit (slots 1,3,5 = two
    columns, odd/even; 1,2,3 = one column); with none, two columns (Revit's
    default panelboard) is assumed.

    Returns a dict: needed, free, fits (bool), unplaced (pole counts that
    found no room).
    """
    used = set()
    step = 2
    for slots in occupied or []:
        slots = sorted(slots or [])
        used.update(slots)
        if len(slots) > 1 and slots[1] - slots[0] in (1, 2):
            step = slots[1] - slots[0]
    max_slots = int(max_slots or 0)
    needed = sum(int(d) for d in demands or [])
    free = max(0, max_slots - len([s for s in used if 1 <= s <= max_slots]))
    if step == 2:
        columns = [list(range(1, max_slots + 1, 2)),
                   list(range(2, max_slots + 1, 2))]
    else:
        columns = [list(range(1, max_slots + 1))]
    unplaced = []
    for poles in sorted([int(d) for d in demands or []], reverse=True):
        placed = False
        for column in columns:
            for start in range(0, len(column) - poles + 1):
                run = column[start:start + poles]
                if not any(s in used for s in run):
                    used.update(run)
                    placed = True
                    break
            if placed:
                break
        if not placed:
            unplaced.append(poles)
    return {'needed': needed, 'free': free, 'fits': not unplaced,
            'unplaced': unplaced}


def distribute_classification_load(total, source_phase_totals, carrier_phases):
    """Return one load per carrier, preserving total over available phases.

    Source proportions are restricted to phases that actually have a carrier
    for this classification. If those phases have no source load, split evenly
    across them. Carriers on the same phase share that phase's allocation.
    """
    phases = list(carrier_phases or [])
    if not phases:
        return []

    available = set(phase for phase in phases if phase is not None)
    if not available:
        available = set(['A'])
        phases = ['A' for _phase in phases]

    weights = {}
    for phase in available:
        try:
            weight = float((source_phase_totals or {}).get(phase, 0.0) or 0.0)
        except Exception:
            weight = 0.0
        weights[phase] = max(0.0, weight)
    weight_total = sum(weights.values())
    if weight_total <= 0.0:
        weights = dict((phase, 1.0) for phase in available)
        weight_total = float(len(available))

    counts = {}
    for phase in phases:
        counts[phase] = counts.get(phase, 0) + 1

    phase_loads = dict(
        (phase, float(total) * weights[phase] / weight_total)
        for phase in available)
    # Put floating point remainder on the last available phase so the phase
    # allocations sum exactly to the requested classification total.
    last_phase = sorted(available)[-1]
    phase_loads[last_phase] = float(total) - sum(
        value for phase, value in phase_loads.items() if phase != last_phase)

    result = []
    for phase in phases:
        if phase not in available:
            result.append(0.0)
            continue
        result.append(phase_loads[phase] / counts[phase])
    return result
