#!/usr/bin/env python3
"""Offline checks for Panel Load Bridge board capacity estimates."""

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from bainona.panel_bridge_logic import parse_slots, slot_fit


def test_parse_slots():
    assert parse_slots('1,3,5') == [1, 3, 5]
    assert parse_slots('7') == [7]
    assert parse_slots('') == []
    assert parse_slots(None) == []


def test_free_poles_but_no_side_by_side_room():
    # Live SMDP-P01 copy after two DPs: carriers 1,2,3; feeders 5,7,9 and
    # 4,6,8. Three poles free (10, 11, 12) but no 3-pole run in a column;
    # Revit refused the third DP with "not enough slots".
    occupied = [[1], [2], [3], [5, 7, 9], [4, 6, 8]]
    fit = slot_fit(12, occupied, [3])
    assert fit['free'] == 3 and fit['needed'] == 3, fit
    assert not fit['fits'] and fit['unplaced'] == [3], fit


def test_two_feeders_fit_after_three_carriers():
    fit = slot_fit(12, [[1], [2], [3]], [3, 3])
    assert fit['fits'] and fit['free'] == 9 and fit['needed'] == 6, fit


def test_more_poles_than_free():
    fit = slot_fit(12, [[1], [2], [3]], [3, 3, 3, 3])
    assert not fit['fits'] and fit['needed'] == 12 and fit['free'] == 9, fit


def test_single_pole_carriers_use_any_free_slot():
    fit = slot_fit(12, [[1, 3, 5], [2, 4, 6]], [1] * 6)
    assert fit['fits'], fit
    fit = slot_fit(12, [[1, 3, 5], [2, 4, 6]], [1] * 7)
    assert fit['unplaced'] == [1], fit


def test_one_column_layout_is_read_from_existing_circuit():
    fit = slot_fit(6, [[1, 2, 3]], [3])
    assert fit['fits'], fit


if __name__ == '__main__':
    test_parse_slots()
    test_free_poles_but_no_side_by_side_room()
    test_two_feeders_fit_after_three_carriers()
    test_more_poles_than_free()
    test_single_pole_carriers_use_any_free_slot()
    test_one_column_layout_is_read_from_existing_circuit()
    print('Panel Bridge slot fit checks passed')
