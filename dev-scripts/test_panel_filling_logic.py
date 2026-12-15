#!/usr/bin/env python3
"""Offline checks for bainona.panel_filling_logic (Panel Filling rules)."""

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from bainona.panel_filling_logic import (  # noqa: E402
    all_param_names,
    cct_key,
    fmt,
    group_elements,
    hold_unclearable,
    merge_locations,
    plan_circuit,
    plan_values,
    strip_wp,
    type_code,
    value_for_param,
)


def _raises(fn, *args):
    try:
        fn(*args)
    except ValueError as ex:
        return str(ex)
    raise AssertionError('no ValueError for {0!r}'.format(args))


def test_strip_wp():
    assert strip_wp('SSO-W.P') == 'SSO'
    assert strip_wp('SSO W.P') == 'SSO'
    assert strip_wp('sso_wp') == 'sso'
    assert strip_wp('TSSO (WP)') == 'TSSO'
    assert strip_wp('SSO-WP W.P') == 'SSO'           # repeated suffix
    assert strip_wp('  F1  ') == 'F1'
    assert strip_wp('SWP') == 'SWP'                  # no separator: kept


def test_type_code():
    assert type_code('F1', 'Single Socket', 'x') == 'F1'          # mark wins
    assert type_code('F2-W.P', '', '') == 'F2'
    assert type_code('  ', 'Industrial Socket', 'Single') == 'IND SOCKET'
    assert type_code(None, 'Socket Outlet', 'Single 13A') == 'SSO'
    assert type_code(None, 'Socket', 'Twin 13A') == 'TSSO'
    assert type_code(None, 'Hood Point', 'x') == 'KH'
    assert type_code(None, 'Generic', 'Fan Coil-W.P') == 'Fan Coil'
    assert type_code(None, 'Generic', 'WP Box W.P') == 'WP Box'


def test_fmt_and_cct_key():
    assert fmt(0.05) == '0.05'
    assert fmt(10) == '10'
    assert fmt(0) == '0'
    assert fmt(1.23456) == '1.235'
    assert cct_key('L12') == ('L', 12)
    assert cct_key('P3') == ('P', 3)
    assert cct_key('') == ('', 0)
    assert cct_key(None) == ('', 0)
    assert cct_key('1,3,5') == ('1,3,5', 0)
    keys = sorted(['L10', 'L2', 'P1', 'L1'], key=cct_key)
    assert keys == ['L1', 'L2', 'L10', 'P1'], keys


def test_merge_locations():
    assert merge_locations(['KITCHEN', None, 'HALL', 'KITCHEN'], '') == \
        ('KITCHEN / HALL / -', None)
    assert merge_locations(['A', 'B'], 'MANUAL') == ('A / B', None)  # no "-"
    text, note = merge_locations([None, 'A'], 'Store')
    assert text == 'Store'
    assert note == "kept manual Location 'Store' (computed 'A / -')"
    assert merge_locations(['A', None], 'A / -') == ('A / -', None)  # same
    assert merge_locations([None], '  ') == ('-', None)
    assert merge_locations([], '') == ('', None)


def test_group_elements_counts_and_linear():
    recs = [
        {'label': 'SSO', 'linear_m': None, 'kw': 0.2},
        {'label': 'SSO', 'linear_m': None, 'kw': 0.5},   # first kW kept
        {'label': 'L1', 'linear_m': 2.5, 'kw': 0.03},
        {'label': 'L1', 'linear_m': 1.25, 'kw': 0.015},
        {'label': 'L2', 'linear_m': 3.0, 'kw': None},
    ]
    g = group_elements(recs)
    assert g[0] == ('SSO', 2, 0.2), g
    assert g[1] == ('L1/m', 3.75, 0.012), g             # 0.045 / 3.75
    assert g[2] == ('L2/m', 3.0, None), g


def test_group_elements_linear_rate_unknown_if_any_load_missing():
    recs = [
        {'label': 'L3', 'linear_m': 2.0, 'kw': 0.03},
        {'label': 'L3', 'linear_m': 2.0, 'kw': None},    # load missing
    ]
    assert group_elements(recs) == [('L3/m', 4.0, None)]
    for r in recs:
        r.update(location='ROOM', load_class='Lighting')
    p = plan_circuit('L9', '', '', recs)
    assert 'L9: no load found for type L3/m' in p.warnings, p.warnings


def test_plan_circuit_warnings():
    recs = [{'label': 'T%d' % i, 'linear_m': None, 'kw': 0.1,
             'location': 'ROOM', 'load_class': 'Power'} for i in range(5)]
    recs[0]['load_class'] = 'Lighting'
    p = plan_circuit('L4', 'OLD', '', recs)
    assert p.new_load_name == 'Lighting / Power'
    assert p.load_name_text() == 'OLD -> Lighting / Power'
    assert p.load_name_changes()
    assert len(p.items) == 4
    assert p.warnings == ['L4: 5 types, only first 4 filled'], p.warnings
    assert p.group_text(0) == '1 x T0 @ 0.1'


def test_plan_circuit_no_class_no_load_kept():
    recs = [{'label': 'X', 'linear_m': None, 'kw': None,
             'location': None, 'load_class': None}]
    p = plan_circuit('P1', 'SOCKETS', 'BED 1', recs)
    assert p.new_load_name is None
    assert p.load_name_text() == 'SOCKETS'
    assert not p.load_name_changes()
    assert p.warnings == ['P1: no load found for type X',
                          'P1: no Load Classification found, Load Name kept']
    assert p.location == 'BED 1'
    assert p.kept == "P1: kept manual Location 'BED 1' (computed '-')"
    assert p.group_text(0) == '1 x X @ -'
    assert p.group_text(1) == '-'
    vals = plan_values(p)
    assert [n for n, _ in vals] == all_param_names()
    assert vals[1:4] == [('Number 1', 1), ('Type 1', 'X'), ('Power-T1', None)]
    assert vals[-1] == ('Power-T4', None)


def test_hold_unclearable():
    recs = [{'label': 'A', 'linear_m': None, 'kw': None,
             'location': 'ROOM', 'load_class': 'Power'}]
    p = plan_circuit('P2', '', '', recs)
    base = list(p.warnings)
    hold_unclearable(p, [])
    assert p.held_slots == [] and p.warnings == base
    assert len(plan_values(p)) == 13
    # A slot with a value Revit cannot clear is left whole, used or unused:
    # never half-blanked (slot 3), never a new type beside the old power
    # (slot 1, whose new type X has no load).
    hold_unclearable(p, ['Number 3', 'Power-T3', 'Power-T1'])
    assert p.held_slots == [1, 3], p.held_slots
    assert p.warnings == base + [
        'P2: slot 1 left as it is, Power-T1 cannot be cleared; '
        'clear it by hand',
        'P2: slot 3 left as it is, Number 3, Power-T3 cannot be cleared; '
        'clear it by hand'], p.warnings
    names = [n for n, _ in plan_values(p)]
    for held in ('Number 1', 'Type 1', 'Power-T1',
                 'Number 3', 'Type 3', 'Power-T3'):
        assert held not in names, held
    assert ('Type 2', None) in plan_values(p)
    assert len(names) == 7
    assert p.group_text(0) == '(left as it is)'
    assert p.group_text(2) == '(left as it is)'
    assert p.group_text(1) == '-'


def test_value_for_param():
    assert value_for_param('', 'String', 3) == ('3', None)
    assert value_for_param('', 'String', 0.05) == ('0.05', None)
    assert value_for_param('', 'String', 'SSO') == ('SSO', None)
    assert value_for_param('', 'Integer', 3) == (3, None)
    assert value_for_param('', 'Integer', 3.75) == (4, 'rounded 3.75 to 4')
    assert value_for_param('autodesk.spec.aec.electrical:apparentPower-2.0.0',
                           'Double', 0.05) == (('convert', 'kVA', 0.05), None)
    assert value_for_param('autodesk.spec.aec.electrical:power-2.0.0',
                           'Double', 1) == (('convert', 'kW', 1.0), None)
    # Spec ids read from Revit 2024.2: near-miss specs are refused, never converted.
    for near_miss in ('autodesk.spec.aec.electrical:powerDensity-2.0.0',
                      'autodesk.spec.aec.hvac:power-2.0.0',
                      'autodesk.spec.aec.electrical:wattage-2.0.0',
                      'autodesk.spec.aec.electrical:current-2.0.0',
                      'autodesk.spec.aec.piping:pipeLength-2.0.0'):
        _raises(value_for_param, near_miss, 'Double', 1)
    assert value_for_param('autodesk.spec.aec:number-2.0.0',
                           'Double', 2) == (2.0, None)
    assert value_for_param('autodesk.spec:number', 'Double', 2) == (2.0, None)
    assert value_for_param('', 'Double', 2) == (2.0, None)
    assert value_for_param('autodesk.spec.aec:length-2.0.0',
                           'Double', 3.75) == (('convert', 'm', 3.75), None)
    assert value_for_param('Autodesk.Revit.DB.StorageType.Double', 'Double',
                           None) == (None, None)
    msg = _raises(value_for_param, 'autodesk.spec.aec:area-2.0.0', 'Double', 1)
    assert msg == 'unsupported unit autodesk.spec.aec:area-2.0.0', msg
    _raises(value_for_param, '', 'Double', 'SSO')
    _raises(value_for_param, '', 'Integer', 'SSO')
    _raises(value_for_param, '', 'ElementId', 1)


if __name__ == '__main__':
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_')]
    for t in tests:
        t()
    print('test_panel_filling_logic: {0} tests passed'.format(len(tests)))
