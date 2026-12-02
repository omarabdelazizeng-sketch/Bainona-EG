#!/usr/bin/env python3
"""Offline checks for the Panel Load Bridge feeder classification boundary."""

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from bainona.panel_bridge_logic import feeds_panel_decision


def test_part_types_that_feed_panels():
    for name in ('PanelBoard', 'SwitchBoard', 'OtherPanel', 'Transformer'):
        assert feeds_panel_decision(name) is True, name


def test_devices_and_circuit_panels():
    assert feeds_panel_decision('Lighting') is False
    assert feeds_panel_decision('', panel_by_circuits=True) is True


if __name__ == '__main__':
    test_part_types_that_feed_panels()
    test_devices_and_circuit_panels()
    print('Panel Bridge direct-load checks passed')
