# -*- coding: utf-8 -*-
"""Offline tests for Align Viewports geometry, math, and eligibility rules.

Runs under standard CPython 3 or IronPython 2.7 (no Revit needed):
    python dev-scripts/test_align_viewports.py
"""

from __future__ import division, print_function
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, '..', 'Bainona-EG.extension', 'lib')
sys.path.insert(0, os.path.abspath(LIB))

from bainona import align_viewports_logic as L  # noqa: E402

_failures = []
_passes = [0]


def check(label, condition, detail=''):
    if condition:
        _passes[0] += 1
    else:
        msg = '{0}{1}'.format(label, ('  --  ' + str(detail)) if detail else '')
        _failures.append(msg)


def close_tuple(a, b, tol=1e-7):
    if len(a) != len(b):
        return False
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def close_float(a, b, tol=1e-7):
    return abs(a - b) <= tol


# =============================================================================
# TEST 1: Units (mm / feet round-trip)
# =============================================================================

test_values_mm = [0.0, 1.0, 100.0, 304.8, 1250.5, 5000.0]
for mm in test_values_mm:
    ft = L.mm_to_feet(mm)
    round_trip_mm = L.feet_to_mm(ft)
    check('mm_to_feet / feet_to_mm round trip for {0} mm'.format(mm),
          close_float(round_trip_mm, mm),
          'got {0}'.format(round_trip_mm))

test_values_ft = [0.0, 1.0, 3.28084, 10.0, 50.25]
for ft in test_values_ft:
    mm = L.feet_to_mm(ft)
    round_trip_ft = L.mm_to_feet(mm)
    check('feet_to_mm / mm_to_feet round trip for {0} ft'.format(ft),
          close_float(round_trip_ft, ft),
          'got {0}'.format(round_trip_ft))


# =============================================================================
# TEST 2: Identity mapping
# =============================================================================
# When target model center == ref model center, target sheet center must exactly
# equal ref sheet anchor, regardless of scale or angle.

ref_sheet_anchor = (1.5, 2.0)  # feet on sheet
ref_model_center = (100.0, 250.0)  # feet in model
target_model_center_same = (100.0, 250.0)

for scale in [50, 100, 200]:
    for angle in [0.0, math.pi / 4.0, math.pi / 2.0, math.pi]:
        computed = L.compute_target_sheet_center(
            ref_sheet_anchor, ref_model_center, target_model_center_same,
            scale, angle
        )
        check('Identity mapping scale={0} angle={1:.2f}'.format(scale, angle),
              close_tuple(computed, ref_sheet_anchor),
              'got {0}'.format(computed))


# =============================================================================
# TEST 3: Pure translation (angle = 0)
# =============================================================================
# Model shifted by dx_m=50 ft, dy_m=-20 ft at 1:100 scale:
# Expected sheet offset: dx_s = 50 / 100 = 0.5 ft, dy_s = -20 / 100 = -0.2 ft.

target_model_center_trans = (150.0, 230.0)  # +50, -20
scale = 100
angle = 0.0
expected_sheet = (1.5 + 0.5, 2.0 - 0.2)  # (2.0, 1.8)

computed = L.compute_target_sheet_center(
    ref_sheet_anchor, ref_model_center, target_model_center_trans,
    scale, angle
)
check('Pure translation angle=0 scale=100',
      close_tuple(computed, expected_sheet),
      'expected {0}, got {1}'.format(expected_sheet, computed))

# Move distance in mm:
dist_ft = math.sqrt(0.5 ** 2 + (-0.2) ** 2)
expected_dist_mm = dist_ft * 304.8
computed_dist_mm = L.calculate_move_distance_mm(ref_sheet_anchor, computed)
check('Move distance mm calculation',
      close_float(computed_dist_mm, expected_dist_mm),
      'expected {0}, got {1}'.format(expected_dist_mm, computed_dist_mm))


# =============================================================================
# TEST 4: 90° rotated view (view_angle = pi / 2)
# =============================================================================
# RightDirection = (0, 1) -> view_angle = pi / 2 (90 deg CCW).
# Model +X maps to sheet -Y; model +Y maps to sheet +X.

angle_90 = math.pi / 2.0

# 4a. Model displacement along +X only: dM = (100.0, 0.0), scale = 100
# Expected sheet displacement: dx_s = 0.0, dy_s = -1.0 ft
target_model_x = (200.0, 250.0)  # dx_m = +100
computed_x = L.compute_target_sheet_center(
    ref_sheet_anchor, ref_model_center, target_model_x,
    scale=100, view_angle=angle_90
)
expected_x = (ref_sheet_anchor[0], ref_sheet_anchor[1] - 1.0)
check('90 deg rotated view: model +X maps to sheet -Y',
      close_tuple(computed_x, expected_x),
      'expected {0}, got {1}'.format(expected_x, computed_x))

# 4b. Model displacement along +Y only: dM = (0.0, 100.0), scale = 100
# Expected sheet displacement: dx_s = +1.0 ft, dy_s = 0.0
target_model_y = (100.0, 350.0)  # dy_m = +100
computed_y = L.compute_target_sheet_center(
    ref_sheet_anchor, ref_model_center, target_model_y,
    scale=100, view_angle=angle_90
)
expected_y = (ref_sheet_anchor[0] + 1.0, ref_sheet_anchor[1])
check('90 deg rotated view: model +Y maps to sheet +X',
      close_tuple(computed_y, expected_y),
      'expected {0}, got {1}'.format(expected_y, computed_y))


# =============================================================================
# TEST 5: compute_view_angle from RightDirection
# =============================================================================

check('RightDirection (1, 0) gives angle 0',
      close_float(L.compute_view_angle((1.0, 0.0, 0.0)), 0.0))

check('RightDirection (0, 1) gives angle pi/2',
      close_float(L.compute_view_angle((0.0, 1.0, 0.0)), math.pi / 2.0))

check('RightDirection (-1, 0) gives angle pi',
      close_float(abs(L.compute_view_angle((-1.0, 0.0, 0.0))), math.pi))

check('RightDirection (0, -1) gives angle -pi/2',
      close_float(L.compute_view_angle((0.0, -1.0, 0.0)), -math.pi / 2.0))


# =============================================================================
# TEST 6: Eligibility rules
# =============================================================================

ref_view = {
    'view_type': 'FloorPlan',
    'scale': 100,
    'right_direction': (1.0, 0.0, 0.0),
}

# 6a. Matching target -> eligible
tgt_ok = {
    'view_type': 'FloorPlan',
    'scale': 100,
    'right_direction': (1.0, 0.0, 0.0),
}
ok, reason = L.check_eligibility(ref_view, tgt_ok)
check('Identical view eligible', ok and reason is None)

# 6b. Other plan types eligible when scale and direction match
for vt in ['CeilingPlan', 'AreaPlan', 'EngineeringPlan']:
    tgt_plan = {
        'view_type': vt,
        'scale': 100,
        'right_direction': (1.0, 0.0, 0.0),
    }
    ok, _ = L.check_eligibility(ref_view, tgt_plan)
    check('Plan view type {0} eligible'.format(vt), ok)

# 6c. Different scale skipped ("scale differs")
tgt_diff_scale = {
    'view_type': 'FloorPlan',
    'scale': 50,
    'right_direction': (1.0, 0.0, 0.0),
}
ok, reason = L.check_eligibility(ref_view, tgt_diff_scale)
check('Different scale skipped with "scale differs"',
      (not ok) and reason == 'scale differs',
      'got ({0}, {1})'.format(ok, reason))

# 6d. Rotated differently skipped ("rotated differently")
tgt_diff_rot = {
    'view_type': 'FloorPlan',
    'scale': 100,
    'right_direction': (0.0, 1.0, 0.0),
}
ok, reason = L.check_eligibility(ref_view, tgt_diff_rot)
check('Different rotation skipped with "rotated differently"',
      (not ok) and reason == 'rotated differently',
      'got ({0}, {1})'.format(ok, reason))

# Slight rotation within tolerance 1e-6 passes
tgt_tiny_rot = {
    'view_type': 'FloorPlan',
    'scale': 100,
    'right_direction': (1.0, 1e-7, 0.0),
}
ok, _ = L.check_eligibility(ref_view, tgt_tiny_rot)
check('Direction within 1e-6 tolerance passes', ok)

# 6e. Unsupported view type (e.g. 3D, Elevation, Section)
for bad_vt in ['ThreeD', 'Section', 'Elevation', 'DraftingView', 'Schedule']:
    tgt_bad_vt = {
        'view_type': bad_vt,
        'scale': 100,
        'right_direction': (1.0, 0.0, 0.0),
    }
    ok, reason = L.check_eligibility(ref_view, tgt_bad_vt)
    check('Unsupported view type {0} rejected'.format(bad_vt),
          (not ok) and reason == 'unsupported view type',
          'got ({0}, {1})'.format(ok, reason))


# =============================================================================
# SUMMARY
# =============================================================================

print('')
if _failures:
    print('FAILED {0} of {1} checks:'.format(len(_failures),
                                             len(_failures) + _passes[0]))
    for f in _failures:
        print('  x  {0}'.format(f))
    sys.exit(1)

print('test_align_viewports: all {0} checks passed.'.format(_passes[0]))
sys.exit(0)
