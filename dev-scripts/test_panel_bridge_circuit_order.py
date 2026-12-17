#!/usr/bin/env python3
"""Offline checks for Panel Load Bridge carrier circuit ordering."""

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from bainona.panel_bridge_logic import round_robin_order


def test_round_robin_order_interleaves_classification_groups():
    ordered = round_robin_order((
        ('LIGHTING', ['L0', 'L1', 'L2']),
        ('SOCKET', ['S0', 'S1', 'S2']),
    ))
    assert ordered == [
        ('LIGHTING', 0, 'L0'),
        ('SOCKET', 0, 'S0'),
        ('LIGHTING', 1, 'L1'),
        ('SOCKET', 1, 'S1'),
        ('LIGHTING', 2, 'L2'),
        ('SOCKET', 2, 'S2'),
    ], ordered


def test_each_classification_spans_phases_for_supported_slot_layouts():
    groups = (
        ('LIGHTING', ['L0', 'L1', 'L2']),
        ('SOCKET', ['S0', 'S1', 'S2']),
    )
    ordered = round_robin_order(groups)
    slot_layouts = (
        ['A', 'A', 'B', 'B', 'C', 'C'],
        ['A', 'B', 'C', 'A', 'B', 'C'],
    )
    for slots in slot_layouts:
        phases_by_classification = {}
        for slot, (classification, _index, _item) in enumerate(ordered):
            phases_by_classification.setdefault(classification, set()).add(
                slots[slot])
        assert phases_by_classification == {
            'LIGHTING': set(('A', 'B', 'C')),
            'SOCKET': set(('A', 'B', 'C')),
        }, (slots, phases_by_classification)


if __name__ == '__main__':
    test_round_robin_order_interleaves_classification_groups()
    test_each_classification_spans_phases_for_supported_slot_layouts()
    print('Panel Bridge carrier circuit order checks passed')
