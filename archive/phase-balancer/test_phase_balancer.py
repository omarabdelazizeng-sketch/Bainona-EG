# -*- coding: utf-8 -*-
"""Offline tests for the pure-Python phase balancer module (pb_balance.py).

Runs in standard CPython 3 or IronPython 2.7 (no Revit needed):
    python archive/phase-balancer/test_phase_balancer.py

ARCHIVED: the Phase Balancer button was removed from the ribbon. This test is
no longer part of dev-scripts/run_checks.py; see README.md in this folder.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLE = os.path.join(HERE, 'Panel Phase Balancer')
sys.path.insert(0, os.path.abspath(BUNDLE))

import pb_balance as B  # noqa: E402

_failures = []
_passes = [0]


def check(label, condition, detail=''):
    if condition:
        _passes[0] += 1
    else:
        _failures.append('{0}{1}'.format(label, ('  --  ' + detail) if detail else ''))


def close(a, b, tol=1e-4):
    return abs(a - b) <= tol


# =============================================================================
# TEST 1: Unbalance formula (Egyptian Code / IEC standards)
# =============================================================================
# Equal loads: 0% unbalance
loads_equal = {'A': 1000.0, 'B': 1000.0, 'C': 1000.0}
check('equal loads give 0% unbalance', close(B.compute_unbalance(loads_equal), 0.0))

# 0 loads: 0% unbalance
loads_zero = {'A': 0.0, 'B': 0.0, 'C': 0.0}
check('zero loads give 0% unbalance', close(B.compute_unbalance(loads_zero), 0.0))

# A=12000, B=10000, C=8000 -> Avg = 10000, MaxDev = 2000 -> Unbalance = 20%
loads_20 = {'A': 12000.0, 'B': 10000.0, 'C': 8000.0}
check('known loads give 20% unbalance', close(B.compute_unbalance(loads_20), 20.0))


# =============================================================================
# TEST 2: Already balanced -> 0 moves (TC-PB-01)
# =============================================================================
# Panel with loads within 10%
circuits_bal = [
    B.CircuitItem(1, '1', 'Ltg 1', 3000.0, 'A', 1),
    B.CircuitItem(2, '2', 'Ltg 2', 3100.0, 'B', 3),
    B.CircuitItem(3, '3', 'Ltg 3', 2950.0, 'C', 5),
]
res_bal = B.balance_panel(circuits_bal, empty_slots=[7, 8, 9], target_unbalance=10.0)
check('already balanced generates 0 moves', len(res_bal.moves) == 0)
check('already balanced initial unbalance under 10', res_bal.initial_unbalance <= 10.0)
check('already balanced notes reflect status', 'already balanced' in res_bal.notes[0].lower())


# =============================================================================
# TEST 3: One heavy phase -> few moves (TC-PB-02: 1-move solution)
# =============================================================================
# Phase A has 2 circuits (3000 + 3000 = 6000), Phase B has 3000, Phase C has 0.
# Empty slots exist on C (slot 5).
# Moving 1 circuit (3000) from A to C balances perfectly (3000 / 3000 / 3000).
circuits_1move = [
    B.CircuitItem(1, '1', 'Ltg A1', 3000.0, 'A', 1),
    B.CircuitItem(2, '2', 'Ltg A2', 3000.0, 'A', 2),
    B.CircuitItem(3, '3', 'Ltg B1', 3000.0, 'B', 3),
]
# Slot 5 is Phase C in standard Across layout (row 2, slot 5)
res_1move = B.balance_panel(circuits_1move, empty_slots=[5, 6], target_unbalance=10.0)
check('1-move solution found exactly 1 move', len(res_1move.moves) == 1)
check('1-move solution projected unbalance <= 10%', res_1move.projected_unbalance <= 10.0)
check('1-move destination is Phase C', res_1move.moves[0].to_phase == 'C')
check('1-move step points to empty slot 5', res_1move.moves[0].steps == [(2, 5)] or res_1move.moves[0].steps == [(1, 5)])


# =============================================================================
# TEST 4: Full panel with no empty slots -> moves skipped (TC-PB-03)
# =============================================================================
# Heavy Phase A, but 0 empty slots available on the panel.
circuits_full = [
    B.CircuitItem(1, '1', 'Power A1', 6000.0, 'A', 1),
    B.CircuitItem(2, '2', 'Power A2', 6000.0, 'A', 2),
    B.CircuitItem(3, '3', 'Power B1', 1000.0, 'B', 3),
    B.CircuitItem(4, '4', 'Power C1', 1000.0, 'C', 5),
]
res_full = B.balance_panel(circuits_full, empty_slots=[], target_unbalance=10.0)
check('full panel cannot execute moves without buffer', len(res_full.executable_moves) == 0)
check('full panel has skipped moves', len(res_full.skipped_moves) > 0)
check('full panel skip reason mentions no free slot',
      all(B.NO_FREE_SLOT_MSG in m.skip_reason for m in res_full.skipped_moves))
check('full panel notes mention no free slot',
      any(B.NO_FREE_SLOT_MSG in n for n in res_full.notes))
check('full panel unbalance remains initial',
      close(res_full.projected_unbalance, res_full.initial_unbalance))


# =============================================================================
# TEST 5: Pairwise swap with 1 buffer slot
# =============================================================================
# Phase A: C1 (3000 VA, slot 1) + C2 (2000 VA, slot 2) = 5000 VA
# Phase B: C3 (1000 VA, slot 3) + C4 (2000 VA, slot 4) = 3000 VA
# Phase C: C5 (2000 VA, slot 5) + C6 (2000 VA, slot 6) = 4000 VA
# Total = 12000 VA, Target per phase = 4000 VA. Initial unbalance = 25%.
# Swapping C2 (2000 VA on A) with C3 (1000 VA on B):
# Phase A -> 5000 - 2000 + 1000 = 4000 VA.
# Phase B -> 3000 - 1000 + 2000 = 4000 VA.
# Phase C -> 4000 VA. Resulting unbalance = 0.0%!
# Buffer slot 7 is empty.
circuits_swap = [
    B.CircuitItem(1, '1', 'Load A1', 3000.0, 'A', 1),
    B.CircuitItem(2, '2', 'Load A2', 2000.0, 'A', 2),
    B.CircuitItem(3, '3', 'Load B1', 1000.0, 'B', 3),
    B.CircuitItem(4, '4', 'Load B2', 2000.0, 'B', 4),
    B.CircuitItem(5, '5', 'Load C1', 2000.0, 'C', 5),
    B.CircuitItem(6, '6', 'Load C2', 2000.0, 'C', 6),
]
res_swap = B.balance_panel(circuits_swap, empty_slots=[7], target_unbalance=10.0)
check('swap solution produces 2 moves', len(res_swap.moves) == 2)
check('swap solution achieves target unbalance', res_swap.projected_unbalance <= 10.0)
check('swap moves are marked Swap', all(m.action == 'Swap' for m in res_swap.moves))
# Check that buffer slot was used in steps
all_steps = []
for m in res_swap.moves:
    all_steps.extend(m.steps)
check('buffer slot 7 used in physical steps', any(7 in step for step in all_steps))


# =============================================================================
# TEST 6: Multi-pole circuits stay untouched (TC-PB-04)
# =============================================================================
# 3-pole circuit (9000 VA -> 3000 per phase) + 2-pole circuit (4000 VA) + 1-pole circuits.
circuits_multipole = [
    B.CircuitItem(100, '3P-1', 'AHU', 9000.0, 'A', 1, poles=3),
    B.CircuitItem(200, '2P-1', 'Heater', 4000.0, 'A', 3, poles=2),
    B.CircuitItem(1, '1', 'Ltg A', 4000.0, 'A', 7, poles=1),
    B.CircuitItem(2, '2', 'Ltg B', 1000.0, 'B', 9, poles=1),
]
res_mp = B.balance_panel(circuits_multipole, empty_slots=[11, 13], target_unbalance=10.0)
check('multi-pole circuits never in moves',
      not any(m.circuit_id in (100, 200) for m in res_mp.moves))


# =============================================================================
# TEST 7: User-locked slots stay untouched (TC-PB-05)
# =============================================================================
circuits_locked = [
    B.CircuitItem(1, '1', 'Locked Load', 5000.0, 'A', 1, is_locked=True),
    B.CircuitItem(2, '2', 'Movable Load', 5000.0, 'A', 2, is_locked=False),
    B.CircuitItem(3, '3', 'Normal B', 1000.0, 'B', 3),
]
res_lock = B.balance_panel(circuits_locked, empty_slots=[5, 6], target_unbalance=15.0)
check('locked circuit never in moves',
      not any(m.circuit_id == 1 for m in res_lock.moves))


# =============================================================================
# TEST 8: Spares stay untouched, spaces can be used as destination (TC-PB-06)
# =============================================================================
circuits_spare_space = [
    B.CircuitItem(1, '1', 'Spare 1', 1500.0, 'A', 1, is_spare=True),
    B.CircuitItem(2, '2', 'Space 1', 0.0, 'B', 3, is_space=True),
    B.CircuitItem(3, '3', 'Load A', 4000.0, 'A', 2),
    B.CircuitItem(4, '4', 'Load C', 1000.0, 'C', 5),
]
# Slot 3 (Space 1) is empty and can accept a circuit
res_ss = B.balance_panel(circuits_spare_space, empty_slots=[3], target_unbalance=15.0)
check('spare circuit never in moves',
      not any(m.circuit_id == 1 for m in res_ss.moves))
check('space slot 3 can be destination',
      any(m.to_slot == 3 for m in res_ss.moves))


# =============================================================================
# Summary
# =============================================================================
print('')
if _failures:
    print('FAILED {0} of {1} checks:'.format(len(_failures), len(_failures) + _passes[0]))
    for f in _failures:
        print('  x  {0}'.format(f))
    sys.exit(1)

print('test_phase_balancer: all {0} checks passed.'.format(_passes[0]))
sys.exit(0)
