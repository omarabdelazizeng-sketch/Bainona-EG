#!/usr/bin/env python3
"""Offline checks for the Panel Load Bridge feeder classification boundary."""

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from bainona.panel_bridge_logic import (
    distribute_classification_load,
    feeds_panel_decision,
)


def test_part_types_that_feed_panels():
    for name in ('PanelBoard', 'SwitchBoard', 'OtherPanel', 'Transformer'):
        assert feeds_panel_decision(name) is True, name


def test_devices_and_circuit_panels():
    assert feeds_panel_decision('Lighting') is False
    assert feeds_panel_decision('', panel_by_circuits=True) is True


def test_classification_distribution_uses_only_carrier_phases():
    values = distribute_classification_load(
        3000.0, {'A': 2500.0, 'B': 2500.0, 'C': 0.0}, ['B', 'C', 'C'])
    assert values == [3000.0, 0.0, 0.0], values
    assert sum(values) == 3000.0


def test_classification_distribution_preserves_available_phase_ratio():
    values = distribute_classification_load(
        6000.0, {'A': 2000.0, 'B': 3000.0, 'C': 1000.0}, ['A', 'A', 'C'])
    assert values == [2000.0, 2000.0, 2000.0], values
    assert sum(values) == 6000.0


def test_classification_distribution_falls_back_to_equal_phases():
    values = distribute_classification_load(
        900.0, {'A': 0.0, 'B': 0.0}, ['A', 'B', 'B'])
    assert values == [450.0, 225.0, 225.0], values
    assert sum(values) == 900.0


if __name__ == '__main__':
    test_part_types_that_feed_panels()
    test_devices_and_circuit_panels()
    test_classification_distribution_uses_only_carrier_phases()
    test_classification_distribution_preserves_available_phase_ratio()
    test_classification_distribution_falls_back_to_equal_phases()
    print('Panel Bridge direct-load checks passed')
