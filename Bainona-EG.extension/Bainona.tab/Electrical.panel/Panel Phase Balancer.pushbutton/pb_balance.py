# -*- coding: utf-8 -*-
"""
pb_balance.py -- Pure-Python phase balancing algorithm for electrical panels.

NO Revit API imports. Safe to run under IronPython 2.7 and CPython 3.

Egyptian Code of Practice (ECP 203) & IEC unbalance threshold:
Unbalance % = (MaxDev / L_avg) * 100.0 <= 10.0% (default target).

Balancing Algorithm: Greedy Largest-First with Minimal-Move Refinement (GLF-MMR)
1. Stage 0: Already balanced check (unbalance <= target -> 0 moves).
2. Stage 1: Single-move check (1 circuit moved into an empty slot on another phase).
3. Stage 2: Pairwise swap check (2 circuits swapped across phases via an empty buffer slot).
4. Stage 3: Greedy Largest-First (LPT) multi-circuit partitioning with minimal-move trimming
   (reverting moves that are not strictly necessary to keep unbalance <= target).
5. Physical Slot Sequencing:
   - Direct moves: into empty slots on the target phase.
   - Swaps / cycles: routed through a temporary empty buffer slot.
   - If a needed move has no empty slot to pass through, skip that move and say so:
     "panel has no free slot -- add a space/spare to balance further".
"""

PHASES = ('A', 'B', 'C')
DEFAULT_TARGET_UNBALANCE = 10.0
NO_FREE_SLOT_MSG = 'panel has no free slot -- add a space/spare to balance further'


class CircuitItem(object):
    """Represents one circuit or slot on a panel."""

    def __init__(self, circuit_id, number, name, load, phase, slot,
                 poles=1, is_locked=False, is_spare=False, is_space=False):
        self.id = circuit_id
        self.number = str(number) if number is not None else ''
        self.name = str(name or '')
        self.load = float(load) if load is not None else 0.0
        self.phase = str(phase).upper() if phase else 'A'
        self.slot = int(slot) if slot is not None else 0
        self.poles = int(poles) if poles is not None else 1
        self.is_locked = bool(is_locked)
        self.is_spare = bool(is_spare)
        self.is_space = bool(is_space)

    @property
    def is_movable(self):
        """Only 1-pole, unlocked, non-spare, non-space circuits can move."""
        return (self.poles == 1 and not self.is_locked and
                not self.is_spare and not self.is_space and self.load > 0.0)


class SlotMove(object):
    """Represents a proposed circuit move operation."""

    def __init__(self, circuit_id, circuit_number, circuit_name, load,
                 from_phase, from_slot, to_phase, to_slot=None,
                 action='Relocate', steps=None, skipped=False, skip_reason=''):
        self.circuit_id = circuit_id
        self.circuit_number = str(circuit_number)
        self.circuit_name = str(circuit_name or '')
        self.load = float(load)
        self.from_phase = str(from_phase)
        self.from_slot = int(from_slot)
        self.to_phase = str(to_phase)
        self.to_slot = int(to_slot) if to_slot is not None else None
        self.action = str(action)  # 'Relocate', 'Swap', 'Stay', 'Skipped'
        self.steps = list(steps or [])  # physical (from_slot, to_slot) tuples in Revit
        self.skipped = bool(skipped)
        self.skip_reason = str(skip_reason or '')


class BalanceResult(object):
    """Encapsulates the result of phase balancing."""

    def __init__(self, initial_loads, projected_loads,
                 initial_unbalance, projected_unbalance,
                 moves=None, skipped_moves=None, notes=None):
        self.initial_loads = dict(initial_loads)
        self.projected_loads = dict(projected_loads)
        self.initial_unbalance = float(initial_unbalance)
        self.projected_unbalance = float(projected_unbalance)
        self.moves = list(moves or [])
        self.skipped_moves = list(skipped_moves or [])
        self.notes = list(notes or [])

    @property
    def is_improved(self):
        return self.projected_unbalance < (self.initial_unbalance - 1e-4)

    @property
    def executable_moves(self):
        return [m for m in self.moves if not m.skipped and len(m.steps) > 0]


def compute_unbalance(phase_loads):
    """Compute unbalance percentage according to Egyptian Code / IEC standards.

    L_avg = (L_A + L_B + L_C) / 3.0
    MaxDev = max(|L_A - L_avg|, |L_B - L_avg|, |L_C - L_avg|)
    Unbalance % = (MaxDev / L_avg) * 100.0
    """
    la = float(phase_loads.get('A', 0.0))
    lb = float(phase_loads.get('B', 0.0))
    lc = float(phase_loads.get('C', 0.0))
    total = la + lb + lc
    if total <= 1e-6:
        return 0.0
    lavg = total / 3.0
    max_dev = max(abs(la - lavg), abs(lb - lavg), abs(lc - lavg))
    return (max_dev / lavg) * 100.0


def default_slot_phase(slot, configuration='TwoColumnsCircuitsAcross'):
    """Return the phase ('A', 'B', 'C') for a given 1-based slot number."""
    if slot <= 0:
        return 'A'
    if configuration in ('TwoColumnsCircuitsDown', 'OneColumn'):
        return PHASES[(slot - 1) % 3]
    # TwoColumnsCircuitsAcross: rows are pairs (1,2)->A, (3,4)->B, (5,6)->C...
    row = (slot - 1) // 2
    return PHASES[row % 3]


def get_slot_phase_func(circuits, configuration='TwoColumnsCircuitsAcross'):
    """Return a callable slot -> phase.

    If circuits are provided with known slot and phase, verifies consistency
    or uses them to map known slots, falling back to default geometry.
    """
    known = {}
    for c in circuits:
        if c.slot > 0 and c.phase in PHASES and c.poles == 1:
            known[c.slot] = c.phase

    def _resolve(slot):
        if slot in known:
            return known[slot]
        return default_slot_phase(slot, configuration)

    return _resolve


def balance_panel(circuits, empty_slots=None, base_loads=None,
                  target_unbalance=DEFAULT_TARGET_UNBALANCE,
                  configuration='TwoColumnsCircuitsAcross'):
    """Balance 1-pole circuits across phases A/B/C using GLF-MMR.

    Args:
        circuits: list of CircuitItem
        empty_slots: list of int slot numbers that are empty or spaces
        base_loads: dict {'A': float, 'B': float, 'C': float} of external base loads
        target_unbalance: float percentage threshold (default 10.0)
        configuration: template layout ('TwoColumnsCircuitsAcross', etc.)

    Returns:
        BalanceResult
    """
    empty_slots = list(empty_slots or [])
    slot_phase = get_slot_phase_func(circuits, configuration)

    # Calculate base loads and movable circuits
    loads = {'A': 0.0, 'B': 0.0, 'C': 0.0}
    if base_loads:
        for p in PHASES:
            loads[p] += float(base_loads.get(p, 0.0))

    movable = []
    for c in circuits:
        if c.is_movable:
            movable.append(c)
            loads[c.phase] += c.load
        else:
            # Fixed circuits: 3-pole, 2-pole, locked 1-pole, spares
            if c.poles == 3:
                share = c.load / 3.0
                loads['A'] += share
                loads['B'] += share
                loads['C'] += share
            elif c.poles == 2:
                # 2-pole circuit splits across its connected phases
                p1 = c.phase
                p2 = PHASES[(PHASES.index(p1) + 1) % 3]
                share = c.load / 2.0
                loads[p1] += share
                loads[p2] += share
            else:
                if c.phase in PHASES:
                    loads[c.phase] += c.load

    initial_unbalance = compute_unbalance(loads)

    # Group empty slots by phase
    empty_by_phase = {'A': [], 'B': [], 'C': []}
    for s in empty_slots:
        p = slot_phase(s)
        empty_by_phase[p].append(s)

    # -------------------------------------------------------------------------
    # STAGE 0: Already Balanced
    # -------------------------------------------------------------------------
    if initial_unbalance <= target_unbalance:
        return BalanceResult(
            initial_loads=loads,
            projected_loads=loads,
            initial_unbalance=initial_unbalance,
            projected_unbalance=initial_unbalance,
            moves=[],
            skipped_moves=[],
            notes=['Panel is already balanced ({0:.1f}% <= {1:.1f}%). No moves needed.'.format(
                initial_unbalance, target_unbalance)]
        )

    if not movable:
        return BalanceResult(
            initial_loads=loads,
            projected_loads=loads,
            initial_unbalance=initial_unbalance,
            projected_unbalance=initial_unbalance,
            moves=[],
            skipped_moves=[],
            notes=['No movable 1-pole circuits found on panel.']
        )

    # -------------------------------------------------------------------------
    # STAGE 1: Single-Move Check (1 circuit moved into an empty slot)
    # -------------------------------------------------------------------------
    best_1move = None
    best_1move_u = initial_unbalance

    for c in movable:
        src = c.phase
        for dst in PHASES:
            if dst == src:
                continue
            if not empty_by_phase[dst]:
                continue
            test_loads = dict(loads)
            test_loads[src] -= c.load
            test_loads[dst] += c.load
            u = compute_unbalance(test_loads)
            if u < best_1move_u:
                best_1move_u = u
                best_1move = (c, dst, test_loads)

    if best_1move and best_1move_u <= target_unbalance:
        c, dst, final_loads = best_1move
        target_slot = empty_by_phase[dst][0]
        move_op = SlotMove(
            circuit_id=c.id,
            circuit_number=c.number,
            circuit_name=c.name,
            load=c.load,
            from_phase=c.phase,
            from_slot=c.slot,
            to_phase=dst,
            to_slot=target_slot,
            action='Relocate',
            steps=[(c.slot, target_slot)]
        )
        return BalanceResult(
            initial_loads=loads,
            projected_loads=final_loads,
            initial_unbalance=initial_unbalance,
            projected_unbalance=best_1move_u,
            moves=[move_op],
            notes=['Balanced with 1 direct move to an empty slot.']
        )

    # -------------------------------------------------------------------------
    # STAGE 2: Pairwise Swap Check (2 circuits swapped across phases)
    # -------------------------------------------------------------------------
    best_swap = None
    best_swap_u = initial_unbalance

    for i in range(len(movable)):
        c1 = movable[i]
        for j in range(i + 1, len(movable)):
            c2 = movable[j]
            if c1.phase == c2.phase:
                continue
            p1, p2 = c1.phase, c2.phase
            test_loads = dict(loads)
            test_loads[p1] = test_loads[p1] - c1.load + c2.load
            test_loads[p2] = test_loads[p2] - c2.load + c1.load
            u = compute_unbalance(test_loads)
            if u < best_swap_u:
                best_swap_u = u
                best_swap = (c1, c2, test_loads)

    if best_swap and best_swap_u <= target_unbalance:
        c1, c2, final_loads = best_swap
        if empty_slots:
            s_buf = empty_slots[0]
            # 3-step physical swap through buffer slot:
            # 1. c1 -> s_buf
            # 2. c2 -> c1.slot
            # 3. s_buf -> c2.slot
            m1 = SlotMove(
                circuit_id=c1.id, circuit_number=c1.number, circuit_name=c1.name,
                load=c1.load, from_phase=c1.phase, from_slot=c1.slot,
                to_phase=c2.phase, to_slot=c2.slot, action='Swap',
                steps=[(c1.slot, s_buf), (s_buf, c2.slot)]
            )
            m2 = SlotMove(
                circuit_id=c2.id, circuit_number=c2.number, circuit_name=c2.name,
                load=c2.load, from_phase=c2.phase, from_slot=c2.slot,
                to_phase=c1.phase, to_slot=c1.slot, action='Swap',
                steps=[(c2.slot, c1.slot)]
            )
            return BalanceResult(
                initial_loads=loads,
                projected_loads=final_loads,
                initial_unbalance=initial_unbalance,
                projected_unbalance=best_swap_u,
                moves=[m1, m2],
                notes=['Balanced with 1 pairwise swap between slots {0} and {1}.'.format(
                    c1.slot, c2.slot)]
            )
        else:
            # Full panel with no buffer slot: cannot execute swap without buffer!
            m1 = SlotMove(
                circuit_id=c1.id, circuit_number=c1.number, circuit_name=c1.name,
                load=c1.load, from_phase=c1.phase, from_slot=c1.slot,
                to_phase=c2.phase, to_slot=c2.slot, action='Swap',
                skipped=True, skip_reason=NO_FREE_SLOT_MSG
            )
            m2 = SlotMove(
                circuit_id=c2.id, circuit_number=c2.number, circuit_name=c2.name,
                load=c2.load, from_phase=c2.phase, from_slot=c2.slot,
                to_phase=c1.phase, to_slot=c1.slot, action='Swap',
                skipped=True, skip_reason=NO_FREE_SLOT_MSG
            )
            return BalanceResult(
                initial_loads=loads,
                projected_loads=loads,
                initial_unbalance=initial_unbalance,
                projected_unbalance=initial_unbalance,
                moves=[m1, m2],
                skipped_moves=[m1, m2],
                notes=[NO_FREE_SLOT_MSG]
            )

    # -------------------------------------------------------------------------
    # STAGE 3: Greedy Largest-First (LPT) Partitioning with Trimming
    # -------------------------------------------------------------------------
    # Calculate capacity per phase
    fixed_counts = {'A': 0, 'B': 0, 'C': 0}
    for c in circuits:
        if not c.is_movable and c.phase in PHASES and c.poles == 1:
            fixed_counts[c.phase] += 1

    current_movable_counts = {'A': 0, 'B': 0, 'C': 0}
    for c in movable:
        current_movable_counts[c.phase] += 1

    # Capacity = fixed + current movable + empty slots on that phase
    capacity = {}
    for p in PHASES:
        capacity[p] = (current_movable_counts[p] + len(empty_by_phase[p]))

    # Base accumulator without movable circuits
    base_acc = dict(loads)
    for c in movable:
        base_acc[c.phase] -= c.load

    # Sort descending by load
    sorted_movable = sorted(movable, key=lambda x: x.load, reverse=True)

    assigned_phases = {}
    phase_acc = dict(base_acc)
    phase_counts = {'A': 0, 'B': 0, 'C': 0}

    for c in sorted_movable:
        # Choose valid phase with space and lowest current load
        valid = [p for p in PHASES if phase_counts[p] < capacity[p]]
        if not valid:
            valid = list(PHASES)
        best_p = min(valid, key=lambda p: phase_acc[p])
        assigned_phases[c.id] = best_p
        phase_acc[best_p] += c.load
        phase_counts[best_p] += 1

    # Minimal-Move Trimming Pass:
    # If unbalance is within target, test reverting moves back to original phase
    current_u = compute_unbalance(phase_acc)
    if current_u <= target_unbalance:
        for c in sorted_movable:
            tgt = assigned_phases[c.id]
            orig = c.phase
            if tgt != orig:
                test_acc = dict(phase_acc)
                test_acc[tgt] -= c.load
                test_acc[orig] += c.load
                test_u = compute_unbalance(test_acc)
                if test_u <= target_unbalance:
                    phase_acc = test_acc
                    assigned_phases[c.id] = orig

    final_u = compute_unbalance(phase_acc)

    # If greedy partitioning did not improve unbalance, do nothing
    if final_u >= initial_unbalance - 1e-4:
        return BalanceResult(
            initial_loads=loads,
            projected_loads=loads,
            initial_unbalance=initial_unbalance,
            projected_unbalance=initial_unbalance,
            moves=[],
            skipped_moves=[],
            notes=['No moves found that improve phase balance.']
        )

    # -------------------------------------------------------------------------
    # STAGE 4: Physical Slot Sequencing & Safety Checks
    # -------------------------------------------------------------------------
    moves, skipped, actual_loads = sequence_moves(
        movable=movable,
        assigned_phases=assigned_phases,
        empty_slots=empty_slots,
        slot_phase=slot_phase,
        initial_loads=loads
    )

    actual_unbalance = compute_unbalance(actual_loads)
    notes = []
    if skipped:
        notes.append(NO_FREE_SLOT_MSG)
    else:
        notes.append('Balancing plan computed with {0} move(s).'.format(len(moves)))

    return BalanceResult(
        initial_loads=loads,
        projected_loads=actual_loads,
        initial_unbalance=initial_unbalance,
        projected_unbalance=actual_unbalance,
        moves=moves + skipped,
        skipped_moves=skipped,
        notes=notes
    )


def sequence_moves(movable, assigned_phases, empty_slots, slot_phase, initial_loads):
    """Sequence physical slot moves and handle buffer slots."""
    circuits_to_move = [c for c in movable if assigned_phases.get(c.id, c.phase) != c.phase]
    if not circuits_to_move:
        return ([], [], dict(initial_loads))

    avail_empty = list(empty_slots)
    moves = []
    skipped = []
    current_loads = dict(initial_loads)

    # 1. Direct moves into empty slots
    unresolved = []
    for c in circuits_to_move:
        dst = assigned_phases[c.id]
        # Look for an available empty slot on dst phase
        target_slot = None
        for s in avail_empty:
            if slot_phase(s) == dst:
                target_slot = s
                break
        if target_slot is not None:
            avail_empty.remove(target_slot)
            moves.append(SlotMove(
                circuit_id=c.id,
                circuit_number=c.number,
                circuit_name=c.name,
                load=c.load,
                from_phase=c.phase,
                from_slot=c.slot,
                to_phase=dst,
                to_slot=target_slot,
                action='Relocate',
                steps=[(c.slot, target_slot)]
            ))
            current_loads[c.phase] -= c.load
            current_loads[dst] += c.load
            # The vacated slot c.slot is now empty and can be reused
            avail_empty.append(c.slot)
        else:
            unresolved.append(c)

    # 2. Pairwise swaps among unresolved
    unresolved_swaps = []
    paired_ids = set()
    for i in range(len(unresolved)):
        c1 = unresolved[i]
        if c1.id in paired_ids:
            continue
        dst1 = assigned_phases[c1.id]
        # Look for complementary circuit c2 currently on dst1 wanting to move to c1.phase
        c2 = None
        for j in range(i + 1, len(unresolved)):
            cand = unresolved[j]
            if cand.id in paired_ids:
                continue
            if cand.phase == dst1 and assigned_phases[cand.id] == c1.phase:
                c2 = cand
                break

        if c2 is not None:
            paired_ids.add(c1.id)
            paired_ids.add(c2.id)
            if avail_empty:
                s_buf = avail_empty[0]
                # 3-step physical swap:
                # c1 -> s_buf
                # c2 -> c1.slot
                # s_buf -> c2.slot
                moves.append(SlotMove(
                    circuit_id=c1.id, circuit_number=c1.number, circuit_name=c1.name,
                    load=c1.load, from_phase=c1.phase, from_slot=c1.slot,
                    to_phase=c2.phase, to_slot=c2.slot, action='Swap',
                    steps=[(c1.slot, s_buf), (s_buf, c2.slot)]
                ))
                moves.append(SlotMove(
                    circuit_id=c2.id, circuit_number=c2.number, circuit_name=c2.name,
                    load=c2.load, from_phase=c2.phase, from_slot=c2.slot,
                    to_phase=c1.phase, to_slot=c1.slot, action='Swap',
                    steps=[(c2.slot, c1.slot)]
                ))
                current_loads[c1.phase] = current_loads[c1.phase] - c1.load + c2.load
                current_loads[c2.phase] = current_loads[c2.phase] - c2.load + c1.load
            else:
                # No buffer slot available -- must skip!
                skipped.append(SlotMove(
                    circuit_id=c1.id, circuit_number=c1.number, circuit_name=c1.name,
                    load=c1.load, from_phase=c1.phase, from_slot=c1.slot,
                    to_phase=c2.phase, to_slot=c2.slot, action='Swap',
                    skipped=True, skip_reason=NO_FREE_SLOT_MSG
                ))
                skipped.append(SlotMove(
                    circuit_id=c2.id, circuit_number=c2.number, circuit_name=c2.name,
                    load=c2.load, from_phase=c2.phase, from_slot=c2.slot,
                    to_phase=c1.phase, to_slot=c1.slot, action='Swap',
                    skipped=True, skip_reason=NO_FREE_SLOT_MSG
                ))
        else:
            unresolved_swaps.append(c1)

    # 3. Remaining unresolved moves (no empty slot on target phase, no direct swap)
    for c in unresolved_swaps:
        if c.id in paired_ids:
            continue
        dst = assigned_phases[c.id]
        # Check if an empty slot became available during earlier moves
        target_slot = None
        for s in avail_empty:
            if slot_phase(s) == dst:
                target_slot = s
                break
        if target_slot is not None:
            avail_empty.remove(target_slot)
            moves.append(SlotMove(
                circuit_id=c.id,
                circuit_number=c.number,
                circuit_name=c.name,
                load=c.load,
                from_phase=c.phase,
                from_slot=c.slot,
                to_phase=dst,
                to_slot=target_slot,
                action='Relocate',
                steps=[(c.slot, target_slot)]
            ))
            current_loads[c.phase] -= c.load
            current_loads[dst] += c.load
            avail_empty.append(c.slot)
        else:
            # Cannot move without an empty slot on destination phase
            skipped.append(SlotMove(
                circuit_id=c.id,
                circuit_number=c.number,
                circuit_name=c.name,
                load=c.load,
                from_phase=c.phase,
                from_slot=c.slot,
                to_phase=dst,
                to_slot=None,
                action='Relocate',
                skipped=True,
                skip_reason=NO_FREE_SLOT_MSG
            ))

    return (moves, skipped, current_loads)
