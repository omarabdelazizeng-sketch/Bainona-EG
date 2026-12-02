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
