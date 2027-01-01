#!/usr/bin/env python3
"""Offline checks for Panel Load Bridge update-in-place decisions."""

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from bainona.panel_bridge_logic import (
    connect_run_order,
    direct_diversity,
    keep_existing_names,
    name_problems,
)


def close(a, b, tol=1e-6):
    return a is not None and abs(a - b) <= tol


def test_direct_diversity_esmdb_b1():
    # Live case: ESMDB-B1 254.781 / 216.861 feeds EDB-B1 10.281 / 6.611.
    value = direct_diversity(254.781, 216.861, [(10.281, 6.611)])
    assert close(value, 0.859918, 1e-6), value
    total = (254.781 - 10.281) * value + 6.611
    assert close(total, 216.861, 1e-9), total


def test_direct_diversity_no_fed_panels():
    assert close(direct_diversity(200.0, 150.0, []), 0.75)
    assert close(direct_diversity(200.0, 150.0, None), 0.75)


def test_direct_diversity_all_load_through_fed_panels():
    # Nothing is left as direct load: fall back to the overall factor.
    value = direct_diversity(100.0, 80.0, [(60.0, 50.0), (40.0, 30.0)])
    assert close(value, 0.8), value


def test_direct_diversity_missing_totals():
    assert direct_diversity(None, 80.0, [(10.0, 8.0)]) is None
    assert direct_diversity(100.0, None, [(10.0, 8.0)]) is None
    assert direct_diversity(0.0, 80.0, []) is None
    assert direct_diversity(100.0, -5.0, []) is None


def test_direct_diversity_negative_remainder():
    # Fed demand exceeds the board's demand: overall factor instead.
    value = direct_diversity(100.0, 50.0, [(40.0, 60.0)])
    assert close(value, 0.5), value


def test_direct_diversity_above_one_returned_as_is():
    value = direct_diversity(100.0, 95.0, [(50.0, 30.0)])
    assert close(value, 1.3), value


def test_existing_rows_keep_names_and_use_up_counter():
    generated = ['DP-01', 'DP-02', 'DP-03']
    current = ['DP-01', 'Kitchen DB', 'DP-03']
    fixed = [False, True, False]
    assert keep_existing_names(generated, current, fixed) == [
        'DP-01', 'Kitchen DB', 'DP-03']


def test_name_problems_only_new_rows():
    # A new name equal to a ticked existing row's name is refused.
    assert name_problems(['DP-01', 'DP-02'], ['DP-02']) == set(['DP-02'])
    assert name_problems(['DP-01', 'DP-01'], []) == set(['DP-01'])
    assert name_problems(['', 'DP-01'], None) == set([u'(blank)'])
    # Existing rows sharing a name never block: they are not checked.
    assert name_problems(['DP-03'], ['DP-02', 'DP-02']) == set()


class Row(object):
    def __init__(self, name, route, existing_id=None):
        self.name = name
        self.route = route
        self.existing_id = existing_id


def test_run_order_updates_first_then_new_pilot():
    host = Row('host', 'host_panel', 1)
    upd1 = Row('upd1', 'linked_panel', 10)
    new1 = Row('new1', 'linked_panel')
    ds = Row('ds', 'linked_ds')
    upd2 = Row('upd2', 'linked_panel', 11)
    new2 = Row('new2', 'linked_panel')
    order, pilot = connect_run_order([host, upd1, new1, ds, upd2, new2])
    assert pilot is new1
    assert [r.name for r in order] == [
        'upd1', 'upd2', 'new1', 'host', 'ds', 'new2'], [r.name for r in order]


def test_run_order_without_new_copy_has_no_pilot():
    upd = Row('upd', 'linked_panel', 10)
    host = Row('host', 'host_panel', 1)
    order, pilot = connect_run_order([host, upd])
    assert pilot is None
    assert [r.name for r in order] == ['upd', 'host']


if __name__ == '__main__':
    test_direct_diversity_esmdb_b1()
    test_direct_diversity_no_fed_panels()
    test_direct_diversity_all_load_through_fed_panels()
    test_direct_diversity_missing_totals()
    test_direct_diversity_negative_remainder()
    test_direct_diversity_above_one_returned_as_is()
    test_existing_rows_keep_names_and_use_up_counter()
    test_name_problems_only_new_rows()
    test_run_order_updates_first_then_new_pilot()
    test_run_order_without_new_copy_has_no_pilot()
    print('Panel Bridge update-in-place checks passed')
