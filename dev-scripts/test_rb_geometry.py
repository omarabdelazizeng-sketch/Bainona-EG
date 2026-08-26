# -*- coding: utf-8 -*-
"""Offline tests for the pure-maths layer of Ramp Builder's rb_geometry.

Runs in CPython -- rb_geometry keeps every Revit import inside a function, so
the station / profile / rib maths can be checked without opening Revit.

    python dev-scripts/test_rb_geometry.py
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLE = os.path.join(
    HERE, '..', 'Bainona-EG.extension', 'Bainona.tab', 'model.panel',
    'col1.stack', 'RampBuilder.pushbutton')
sys.path.insert(0, os.path.abspath(BUNDLE))

import rb_geometry as G   # noqa: E402


_failures = []
_passes = [0]


def check(label, condition, detail=''):
    if condition:
        _passes[0] += 1
    else:
        _failures.append('{0}{1}'.format(label, ('  --  ' + detail) if detail else ''))


def close(a, b, tol=1e-9):
    return abs(a - b) <= tol


def rotate(poly, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(x * c - y * s, x * s + y * c) for x, y in poly]


# =============================================================================
# parse_slope / format_slope
# =============================================================================

check('parse_slope percent', close(G.parse_slope('12%'), 0.12))
check('parse_slope negative percent', close(G.parse_slope('-6%'), -0.06))
check('parse_slope ratio', close(G.parse_slope('1:8'), 0.125))
check('parse_slope negative ratio', close(G.parse_slope('-1:8'), -0.125))
check('parse_slope decimal', close(G.parse_slope('0.125'), 0.125))
check('parse_slope comma decimal', close(G.parse_slope('0,125'), 0.125))
check('parse_slope spaces', close(G.parse_slope('  15% '), 0.15))
check('parse_slope inner space', close(G.parse_slope('15 %'), 0.15))
check('parse_slope junk', G.parse_slope('abc') is None)
check('parse_slope empty', G.parse_slope('') is None)
check('parse_slope none', G.parse_slope(None) is None)
check('parse_slope zero divisor', G.parse_slope('1:0') is None)
check('format_slope flat', G.format_slope(0.0) == '0.0%  (flat)')
check('format_slope 1:8', G.format_slope(0.125) == '12.5%  (1:8.0)')


# =============================================================================
# Profile -- the car-ramp case: 6% transitions, solved main slope
# =============================================================================

seg = [2.0, 12.0, 2.0]
target = 3.0
auto_slope, err = G.solve_auto_slope(seg, [0.06, 0.0, 0.06], 1, target)
check('solve_auto_slope no error', err is None, str(err))
check('solve_auto_slope value', close(auto_slope, 0.23),
      'got {0}'.format(auto_slope))

p = G.Profile(seg, [0.06, auto_slope, 0.06], 0.0)
check('profile breaks', p.breaks == [0.0, 2.0, 14.0, 16.0], str(p.breaks))
check('profile lands on target', close(p.total_rise, target, 1e-12),
      'got {0}'.format(p.total_rise))
check('profile total length', close(p.total_length, 16.0))
check('profile interior breaks', p.interior_breaks() == [2.0, 14.0])
check('profile z at start', close(p.z_at(0.0), 0.0))
check('profile z at first break', close(p.z_at(2.0), 0.12))
check('profile z mid transition', close(p.z_at(1.0), 0.06))
check('profile z mid main', close(p.z_at(8.0), 0.12 + 6.0 * 0.23))
check('profile z at last break', close(p.z_at(14.0), 0.12 + 12.0 * 0.23))
check('profile z at end', close(p.z_at(16.0), 3.0, 1e-12))

# Extrapolation vs clamping past the ends.
check('profile extrapolates before start', close(p.z_at(-1.0), -0.06))
check('profile extrapolates past end', close(p.z_at(17.0), 3.06, 1e-12))
pc = G.Profile(seg, [0.06, auto_slope, 0.06], 0.0, clamp_outside=True)
check('profile clamps before start', close(pc.z_at(-1.0), 0.0))
check('profile clamps past end', close(pc.z_at(17.0), 3.0, 1e-12))

# Monotonic climb across the whole run.
zs = [p.z_at(s / 10.0) for s in range(0, 161)]
check('profile is monotonic', all(zs[i] <= zs[i + 1] + 1e-12
                                  for i in range(len(zs) - 1)))

# Solver guards.
_, err = G.solve_auto_slope(seg, [0.06, 0.0, 0.06], 9, target)
check('solve_auto_slope rejects bad index', err is not None)
_, err = G.solve_auto_slope([2.0, 0.0], [0.06, 0.0], 1, target)
check('solve_auto_slope rejects zero-length auto', err is not None)

# A single-segment ramp is the degenerate but legal case.
one = G.Profile([10.0], [0.1], 5.0)
check('single segment rise', close(one.total_rise, 1.0))
check('single segment has no interior breaks', one.interior_breaks() == [])


# =============================================================================
# station / offset
# =============================================================================

for deg in (0.0, 30.0, 90.0, 217.5):
    d = (math.cos(math.radians(deg)), math.sin(math.radians(deg)))
    o = (3.0, -7.0)
    # A point 5 along and 2 across should read back exactly that.
    px = o[0] + d[0] * 5.0 - d[1] * 2.0
    py = o[1] + d[1] * 5.0 + d[0] * 2.0
    check('station at {0} deg'.format(deg),
          close(G.station(px, py, o, d), 5.0, 1e-9))
    check('offset at {0} deg'.format(deg),
          close(G.offset(px, py, o, d), 2.0, 1e-9))


# =============================================================================
# point_in_polygon
# =============================================================================

square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
check('pip inside', G.point_in_polygon(5.0, 5.0, square))
check('pip outside right', not G.point_in_polygon(15.0, 5.0, square))
check('pip outside left', not G.point_in_polygon(-1.0, 5.0, square))
check('pip outside above', not G.point_in_polygon(5.0, 11.0, square))

# L-shape: the notch must read as outside.
lshape = [(0.0, 0.0), (10.0, 0.0), (10.0, 4.0), (4.0, 4.0),
          (4.0, 10.0), (0.0, 10.0)]
check('pip L inside lower arm', G.point_in_polygon(8.0, 2.0, lshape))
check('pip L inside upper arm', G.point_in_polygon(2.0, 8.0, lshape))
check('pip L in the notch', not G.point_in_polygon(8.0, 8.0, lshape))


# =============================================================================
# rib_spans -- constant width, any axis rotation
# =============================================================================

rect = [(0.0, 0.0), (20.0, 0.0), (20.0, 6.0), (0.0, 6.0)]
o, d = (0.0, 0.0), (1.0, 0.0)
spans = G.rib_spans(rect, o, d, 10.0)
check('rib_spans one span', len(spans) == 1, str(spans))
check('rib_spans width 6', close(spans[0][1] - spans[0][0], 6.0, 1e-9),
      str(spans))

for deg in (17.0, 45.0, 90.0, 143.0, 270.0):
    rr = rotate(rect, deg)
    dd = (math.cos(math.radians(deg)), math.sin(math.radians(deg)))
    sp = G.rib_spans(rr, (0.0, 0.0), dd, 10.0)
    check('rib_spans rotated {0} count'.format(deg), len(sp) == 1, str(sp))
    if sp:
        check('rib_spans rotated {0} width'.format(deg),
              close(sp[0][1] - sp[0][0], 6.0, 1e-8), str(sp))

# A vertex sitting exactly on the rib must be counted once, not twice.
sp_end = G.rib_spans(rect, o, d, 0.0)
check('rib_spans at the very start is one span or none', len(sp_end) <= 1,
      str(sp_end))

# A ramp split by a central void: one rib must report two disjoint spans.
split = [(0.0, 0.0), (20.0, 0.0), (20.0, 6.0), (0.0, 6.0),
         (0.0, 4.0), (12.0, 4.0), (12.0, 2.0), (0.0, 2.0)]
sp2 = G.rib_spans(split, o, d, 6.0)
check('rib_spans finds two bays', len(sp2) == 2, str(sp2))
if len(sp2) == 2:
    check('rib_spans bay widths',
          close(sp2[0][1] - sp2[0][0], 2.0, 1e-9) and
          close(sp2[1][1] - sp2[1][0], 2.0, 1e-9), str(sp2))


# =============================================================================
# insert_break_points
# =============================================================================

broken = G.insert_break_points(rect, o, d, [8.0])
check('insert_break_points adds two points', len(broken) == len(rect) + 2,
      str(broken))
at_break = [pt for pt in broken if close(G.station(pt[0], pt[1], o, d), 8.0, 1e-9)]
check('insert_break_points lands on the station', len(at_break) == 2,
      str(at_break))
check('insert_break_points spans the width',
      close(abs(at_break[0][1] - at_break[1][1]), 6.0, 1e-9), str(at_break))

# Two breaks -> four inserted points, original ring order preserved.
broken2 = G.insert_break_points(rect, o, d, [4.0, 16.0])
check('insert_break_points two stations', len(broken2) == len(rect) + 4,
      str(len(broken2)))

# A break outside the ramp changes nothing.
untouched = G.insert_break_points(rect, o, d, [40.0])
check('insert_break_points ignores out-of-range', untouched == rect)
check('insert_break_points ignores empty list',
      G.insert_break_points(rect, o, d, []) == rect)


# =============================================================================
# collect_interior_points
# =============================================================================

pts, min_w = G.collect_interior_points(rect, o, d, [])
check('interior points produced', len(pts) > 0, str(len(pts)))
check('constant width measured', close(min_w, 6.0, 1e-9), str(min_w))
check('interior points are inside',
      all(G.point_in_polygon(x, y, rect) for x, y, _s in pts))
check('interior points respect keepout',
      all(G.EDGE_KEEPOUT - 1e-9 <= y <= 6.0 - G.EDGE_KEEPOUT + 1e-9
          for _x, y, _s in pts))
check('interior point stations match position',
      all(close(G.station(x, y, o, d), s, 1e-9) for x, y, s in pts))

# Trapezoid narrowing 6 -> 3: the measured minimum must sit between the
# narrowest rib and the true narrow end.
trap = [(0.0, 0.0), (20.0, 1.5), (20.0, 4.5), (0.0, 6.0)]
tpts, tmin = G.collect_interior_points(trap, o, d, [])
check('trapezoid width measured', tmin is not None)
if tmin is not None:
    check('trapezoid min width between 3 and 6', 3.0 <= tmin <= 6.0,
          'got {0}'.format(tmin))
check('trapezoid interior points inside',
      all(G.point_in_polygon(x, y, trap) for x, y, _s in tpts))

# Break stations must appear as rib rows.
bpts, _ = G.collect_interior_points(rect, o, d, [8.0])
check('break station gets a rib row',
      any(close(s, 8.0, 1e-9) for _x, _y, s in bpts))

# A short ramp still gets at least one interior rib.
short = [(0.0, 0.0), (2.0, 0.0), (2.0, 6.0), (0.0, 6.0)]
spts, smin = G.collect_interior_points(short, o, d, [])
check('short ramp still measured', smin is not None and close(smin, 6.0, 1e-9),
      str(smin))

# A rotated ramp must measure the same width as the axis-aligned one.
for deg in (23.0, 61.0, 128.0):
    rr = rotate(rect, deg)
    dd = (math.cos(math.radians(deg)), math.sin(math.radians(deg)))
    _rp, rmin = G.collect_interior_points(rr, (0.0, 0.0), dd, [])
    check('rotated {0} width still 6'.format(deg), close(rmin, 6.0, 1e-8),
          str(rmin))


# =============================================================================
# End to end: elevation is a pure function of station
# =============================================================================

prof = G.Profile([4.0, 12.0, 4.0], [0.06, 0.2, 0.06], 100.0)
poly = G.insert_break_points(rect, o, d, prof.interior_breaks())
ipts, _ = G.collect_interior_points(rect, o, d, prof.interior_breaks())

# Every boundary point at the same station must land at the same elevation.
buckets = {}
for x, y in poly:
    s = round(G.station(x, y, o, d), 6)
    buckets.setdefault(s, []).append(prof.z_at(s))
check('same station means same elevation',
      all(max(v) - min(v) < 1e-12 for v in buckets.values()))

# Cross-sections stay horizontal: two points on one rib share an elevation.
rib = [(x, y, s) for x, y, s in ipts if close(s, ipts[0][2], 1e-9)]
check('cross-section is level',
      len(rib) >= 2 and
      max(prof.z_at(s) for _x, _y, s in rib) -
      min(prof.z_at(s) for _x, _y, s in rib) < 1e-12)


# =============================================================================
# Reversing the axis -- what script.py does when "runs the other way" is ticked
# =============================================================================

def reverse_axis(origin, direction, seg_lengths):
    total = sum(seg_lengths)
    o2 = (origin[0] + direction[0] * total, origin[1] + direction[1] * total)
    d2 = (-direction[0], -direction[1])
    return o2, d2, list(reversed(seg_lengths))


for deg in (0.0, 37.0, 195.0):
    dd = (math.cos(math.radians(deg)), math.sin(math.radians(deg)))
    oo = (2.0, 5.0)
    lens = [2.0, 12.0, 2.0]
    total = sum(lens)
    o2, d2, lens2 = reverse_axis(oo, dd, lens)

    check('reverse keeps segment lengths', sorted(lens2) == sorted(lens))
    check('reverse flips segment order', lens2 == list(reversed(lens)))

    # A point's station must mirror about the middle of the axis.
    for s_in in (0.0, 3.5, 8.0, total):
        px = oo[0] + dd[0] * s_in + (-dd[1]) * 1.7
        py = oo[1] + dd[1] * s_in + (dd[0]) * 1.7
        check('reverse mirrors station at {0} deg s={1}'.format(deg, s_in),
              close(G.station(px, py, o2, d2), total - s_in, 1e-8),
              'got {0}'.format(G.station(px, py, o2, d2)))

# Building the same physical ramp from either end must give the same surface.
lens = [2.0, 12.0, 2.0]
slopes = [0.06, 0.23, 0.06]
oo, dd = (0.0, 0.0), (1.0, 0.0)
fwd = G.Profile(lens, slopes, 100.0)
o2, d2, lens2 = reverse_axis(oo, dd, lens)
# Walking from the top end: start at the top elevation, descending.
rev = G.Profile(lens2, [-m for m in reversed(slopes)], fwd.elevs[-1])
for s_in in (0.0, 1.0, 2.0, 8.0, 14.0, 16.0):
    px = oo[0] + s_in
    check('same elevation from either end at s={0}'.format(s_in),
          close(fwd.z_at(s_in), rev.z_at(G.station(px, 0.0, o2, d2)), 1e-9),
          '{0} vs {1}'.format(fwd.z_at(s_in),
                              rev.z_at(G.station(px, 0.0, o2, d2))))


# =============================================================================

print('')
if _failures:
    print('FAILED {0} of {1} checks:'.format(len(_failures),
                                             len(_failures) + _passes[0]))
    for f in _failures:
        print('  x  {0}'.format(f))
    sys.exit(1)

print('rb_geometry: all {0} checks passed.'.format(_passes[0]))
sys.exit(0)
