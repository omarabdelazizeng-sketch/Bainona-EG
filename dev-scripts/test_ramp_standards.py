# -*- coding: utf-8 -*-
"""Offline tests for Ramp Builder's compliance checks.

    python dev-scripts/test_ramp_standards.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLE = os.path.join(
    HERE, '..', 'Bainona-EG.extension', 'Bainona.tab', 'model.panel',
    'col1.stack', 'RampBuilder.pushbutton')
sys.path.insert(0, os.path.abspath(BUNDLE))

import ramp_standards as RS   # noqa: E402


_failures = []
_passes = [0]


def check(label, condition, detail=''):
    if condition:
        _passes[0] += 1
    else:
        _failures.append('{0}{1}'.format(label, ('  --  ' + detail) if detail else ''))


def std(**kw):
    data = {'name': 'T', 'code_name': 'Test', 'max_slope': 0.15,
            'min_width': 3.0, 'max_rise': 100.0}
    data.update(kw)
    return RS.RampStandard(data, 'memory')


def named(results, prefix):
    return [r for r in results if r.name.startswith(prefix)]


# =============================================================================
# Per-segment slope: a steep middle must not hide behind shallow transitions
# =============================================================================

vehicular = std(max_transition_slope=0.075)

# 2 m at 7.5%, 12 m at 15%, 2 m at 7.5% -- a legal car ramp.
good = [(2.0, 0.075), (12.0, 0.15), (2.0, 0.075)]
ok, res = vehicular.check_ramp_profile(good, 3.5, 2.1, 'm')
check('car ramp passes', ok, '; '.join(r.detail for r in res if not r.passed))
check('one slope row per segment', len(named(res, 'Slope - segment')) == 3)
check('two transition rows', len(named(res, 'Transition')) == 2)

# Same ramp, main run too steep.
steep = [(2.0, 0.075), (12.0, 0.20), (2.0, 0.075)]
ok, res = vehicular.check_ramp_profile(steep, 3.5, 2.7, 'm')
check('steep main fails overall', not ok)
seg2 = named(res, 'Slope - segment 2')
check('segment 2 is the one that fails', seg2 and not seg2[0].passed)
check('segments 1 and 3 still pass',
      named(res, 'Slope - segment 1')[0].passed and
      named(res, 'Slope - segment 3')[0].passed)

# The case per-segment checking exists for: 2 m at 2%, 12 m at 17%, 2 m at 2%.
# Total rise 2.12 m over 16 m averages 13.3%, which slips under the 15% limit
# even though the main run is over it. The whole-ramp check passes this; the
# per-segment check must not.
hidden = [(2.0, 0.02), (12.0, 0.17), (2.0, 0.02)]
hidden_rise = sum(L * m for L, m in hidden)
avg_ok, _ = vehicular.check_ramp(16.0, hidden_rise, 3.5, 'm')
check('whole-ramp average passes the hidden steep run', avg_ok,
      'avg {0:.4f}'.format(hidden_rise / 16.0))

ok, res = vehicular.check_ramp_profile(hidden, 3.5, hidden_rise, 'm')
check('per-segment check catches the hidden steep run', not ok)
check('and names segment 2',
      not named(res, 'Slope - segment 2')[0].passed and
      named(res, 'Slope - segment 1')[0].passed)

# Transitions too steep, main fine.
harsh = [(2.0, 0.15), (12.0, 0.15), (2.0, 0.15)]
ok, res = vehicular.check_ramp_profile(harsh, 3.5, 2.4, 'm')
check('harsh transitions fail', not ok)
check('both transition rows fail',
      all(not r.passed for r in named(res, 'Transition')))

# Fewer than three segments: there is no transition to judge.
ok, res = vehicular.check_ramp_profile([(10.0, 0.1)], 3.5, 1.0, 'm')
check('no transition rows on a single-slope ramp',
      len(named(res, 'Transition')) == 0)

# An accessibility standard rejects the same car ramp.
ada = std(max_slope=0.0833, min_width=0.9, max_rise=0.76)
ok, res = ada.check_ramp_profile(good, 3.5, 2.1, 'm')
check('accessibility standard fails a car ramp', not ok)
check('accessibility flags the main run',
      not named(res, 'Slope - segment 2')[0].passed)


# =============================================================================
# Units -- the bug where a millimetre model was compared against metres
# =============================================================================

# 2500 mm wide against a 3.0 m minimum: must fail.
ok, res = vehicular.check_ramp_profile(
    [(2000.0, 0.075), (12000.0, 0.15), (2000.0, 0.075)], 2500.0, 2100.0, 'mm')
w = named(res, 'Width')
check('narrow mm ramp fails on width', w and not w[0].passed,
      w[0].detail if w else 'no width row')
check('mm limit shown as 3000', w and '3000.00' in w[0].detail,
      w[0].detail if w else '')

# 3500 mm wide passes.
ok, res = vehicular.check_ramp_profile(
    [(2000.0, 0.075), (12000.0, 0.15), (2000.0, 0.075)], 3500.0, 2100.0, 'mm')
check('wide mm ramp passes on width', named(res, 'Width')[0].passed)

# Feet: 8 ft against 3.0 m (9.84 ft) must fail.
ok, res = vehicular.check_ramp_profile([(50.0, 0.15)], 8.0, 7.5, 'ft')
check('imperial ramp fails on width', not named(res, 'Width')[0].passed)
ok, res = vehicular.check_ramp_profile([(50.0, 0.15)], 11.0, 7.5, 'ft')
check('wide imperial ramp passes on width', named(res, 'Width')[0].passed)

# The single-slope path also has to compare like with like now.
acc = std(max_slope=0.0833, min_width=1.5, max_rise=0.75)
ok, res = acc.check_ramp(12000.0, 900.0, 1200.0, 'mm')
check('check_ramp catches a narrow mm ramp',
      not [r for r in res if r.name == 'Width'][0].passed)
ok, res = acc.check_ramp(12000.0, 900.0, 1600.0, 'mm')
check('check_ramp passes a wide mm ramp',
      [r for r in res if r.name == 'Width'][0].passed)

# Unmeasurable width reports rather than silently passing a real check.
ok, res = vehicular.check_ramp_profile(good, None, 2.1, 'm')
check('unmeasured width cannot pass compliance',
      not ok and not named(res, 'Width')[0].passed)
check('unmeasured width says so',
      'could not be measured' in named(res, 'Width')[0].detail)


# =============================================================================
# Run length between landings
# =============================================================================

landing_std = std(max_slope=0.15, max_run_length=9.0)

ok, res = landing_std.check_ramp_profile([(10.0, 0.1)], 3.5, 1.0, 'm')
run = named(res, 'Run Between Landings')
check('long unbroken run fails', run and not run[0].passed)

# A level segment in the middle resets the run.
ok, res = landing_std.check_ramp_profile(
    [(5.0, 0.1), (2.0, 0.0), (5.0, 0.1)], 3.5, 1.0, 'm')
check('a landing resets the run',
      named(res, 'Run Between Landings')[0].passed)

# Consecutive sloped segments accumulate into one run.
ok, res = landing_std.check_ramp_profile(
    [(5.0, 0.05), (5.0, 0.1)], 3.5, 0.75, 'm')
check('consecutive slopes accumulate',
      not named(res, 'Run Between Landings')[0].passed)

# A standard without the key skips the check entirely.
ok, res = std().check_ramp_profile([(50.0, 0.1)], 3.5, 5.0, 'm')
check('missing max_run_length skips the check',
      len(named(res, 'Run Between Landings')) == 0)
check('missing max_transition_slope skips the check',
      len(named(res, 'Transition')) == 0)


# =============================================================================
# Shipped standards parse, and the vehicular default exists
# =============================================================================

all_std = RS.get_all_standards()
check('standards load', len(all_std) >= 4, str([s.Name for s in all_std]))
names = [s.Name for s in all_std]
for expected in ('ADA', 'BS 8300', 'ECP 201', 'Vehicular Generic'):
    check('standard present: {0}'.format(expected), expected in names, str(names))

veh = [s for s in all_std if s.Name == 'Vehicular Generic']
check('vehicular has a transition limit',
      veh and veh[0].max_transition_slope is not None)
check('vehicular is not an accessibility slope',
      veh and veh[0].max_slope > 0.10)


# =============================================================================

print('')
if _failures:
    print('FAILED {0} of {1} checks:'.format(len(_failures),
                                             len(_failures) + _passes[0]))
    for f in _failures:
        print('  x  {0}'.format(f))
    sys.exit(1)

print('ramp_standards: all {0} checks passed.'.format(_passes[0]))
sys.exit(0)
