# -*- coding: utf-8 -*-
# align_viewports_logic.py -- Pure geometry & eligibility math for Align Viewports.
# Author: Omar Abdelaziz
#
# Part of the Bainona-EG pyRevit extension.
# Runs under both IronPython 2.7 (Revit runtime) and CPython 3 (offline test suite).
# No Autodesk.Revit dependencies -- uses pure Python floats, math, and tuples.
#
# Coordinates and Units
# ---------------------
# - Model space: Revit internal units are FEET. Model points M = (x, y) represent
#   coordinates in the model's XY plane (elevations/Z are handled separately).
# - Sheet space: Revit internal units for viewports on a ViewSheet are also FEET.
#   Viewport.GetBoxCenter() and Viewport.SetBoxCenter() operate in feet.
# - Units in comments:
#   1 foot = 304.8 mm exactly.
#   Sheet positions are in feet in the API; user-facing offsets and distances
#   are displayed in millimetres (mm).
#
# View Scale & Orientation
# ------------------------
# - Scale: View.Scale integer ratio (e.g. 100 for 1:100). A 1-foot vector in
#   model space measures (1.0 / scale) feet on the sheet.
# - Rotation & RightDirection:
#   For plan views (FloorPlan, CeilingPlan, AreaPlan, EngineeringPlan), the view's
#   RightDirection vector (rx, ry, rz) defines the model vector that corresponds
#   to horizontal (+X) on the printed sheet.
#   True North vs. Project North:
#   Whether a view's orientation parameter is set to Project North or True North,
#   view.RightDirection directly reflects the actual rotation of the view's
#   projection in model space. True North and Project North do NOT need separate
#   handling -- the RightDirection vector and its derived view angle completely
#   account for view orientation.
#
# Formula
# -------
# Given:
#   ref_sheet_anchor   = reference viewport's sheet-space centre (feet)
#   M_ref              = reference view's model-space crop/outline centre (feet)
#   M_target           = target view's model-space crop/outline centre (feet)
#   scale              = view scale ratio (e.g. 100)
#   view_angle         = angle of view's RightDirection with model X-axis (radians)
#
# The target viewport sheet-space centre S_target is:
#   S_target = ref_sheet_anchor + R(view_angle) * (M_target - M_ref) / scale
#
# Where R(theta) maps a model displacement vector (dx_m, dy_m) into sheet coordinates:
#   dx_sheet = ( dx_m * cos(theta) + dy_m * sin(theta) ) / scale
#   dy_sheet = (-dx_m * sin(theta) + dy_m * cos(theta) ) / scale

from __future__ import division
import math

FEET_TO_MM = 304.8
MM_TO_FEET = 1.0 / 304.8

ELIGIBLE_VIEW_TYPES = (
    'FloorPlan',
    'CeilingPlan',
    'AreaPlan',
    'EngineeringPlan',
)


# =============================================================================
# UNIT CONVERSIONS
# =============================================================================

def feet_to_mm(val_ft):
    """Convert feet (Revit internal length) to millimetres."""
    if val_ft is None:
        return None
    return float(val_ft) * FEET_TO_MM


def mm_to_feet(val_mm):
    """Convert millimetres to feet (Revit internal length)."""
    if val_mm is None:
        return None
    return float(val_mm) * MM_TO_FEET


# =============================================================================
# VIEW ANGLE & ROTATION
# =============================================================================

def compute_view_angle(right_direction):
    """Return the angle in radians of RightDirection relative to model +X.

    right_direction: tuple (rx, ry) or (rx, ry, rz).
    Returns float in range [-pi, pi].
    """
    rx = float(right_direction[0])
    ry = float(right_direction[1])
    return math.atan2(ry, rx)


def rotate_vector_to_sheet(vec_model, view_angle):
    """Map a 2D model displacement vector (dx, dy) into sheet axes.

    vec_model : tuple (dx_model, dy_model) in feet
    view_angle: angle of RightDirection in radians

    On the sheet:
    - +X aligns with RightDirection (cos(theta), sin(theta))
    - +Y aligns with UpDirection   (-sin(theta), cos(theta))

    Returns:
    tuple (dx_sheet, dy_sheet) in feet (unscaled).
    """
    dx = float(vec_model[0])
    dy = float(vec_model[1])
    cos_a = math.cos(view_angle)
    sin_a = math.sin(view_angle)

    dx_sheet = dx * cos_a + dy * sin_a
    dy_sheet = -dx * sin_a + dy * cos_a
    return (dx_sheet, dy_sheet)


# =============================================================================
# VIEWPORT SHEET-SPACE POSITION
# =============================================================================

def compute_target_sheet_center(ref_sheet_anchor, ref_model_center, target_model_center,
                                scale, view_angle):
    """Compute the sheet-space centre for a target viewport.

    Given the reference viewport's sheet-space centre, the reference view's
    model-space crop centre, and the target view's model-space crop centre,
    compute the target viewport's sheet-space centre such that the reference
    model point M_ref appears at the exact same sheet position as on the
    reference sheet.

    Formula:
        sheet = ref_sheet_anchor + R(view_angle) * (M_target - M_ref) / scale

    All coordinates in feet.
    scale: integer or float ratio (e.g. 100 for 1:100).
    view_angle: radians.

    Returns:
        tuple (sheet_x, sheet_y) in feet.
    """
    scale = float(scale)
    if abs(scale) < 1e-9:
        raise ValueError('scale must be non-zero')

    dx_m = float(target_model_center[0]) - float(ref_model_center[0])
    dy_m = float(target_model_center[1]) - float(ref_model_center[1])

    rot_dx, rot_dy = rotate_vector_to_sheet((dx_m, dy_m), view_angle)

    sheet_x = float(ref_sheet_anchor[0]) + (rot_dx / scale)
    sheet_y = float(ref_sheet_anchor[1]) + (rot_dy / scale)

    return (sheet_x, sheet_y)


def calculate_move_distance(point_a, point_b):
    """Euclidean distance between two (x, y) points in feet."""
    dx = float(point_b[0]) - float(point_a[0])
    dy = float(point_b[1]) - float(point_a[1])
    return math.sqrt(dx * dx + dy * dy)


def calculate_move_distance_mm(point_a, point_b):
    """Euclidean distance between two (x, y) sheet points in millimetres."""
    dist_ft = calculate_move_distance(point_a, point_b)
    return feet_to_mm(dist_ft)


# =============================================================================
# ELIGIBILITY CHECKS
# =============================================================================

def normalize_view_type(view_type):
    """Extract string view type from a string or Revit ViewType enum."""
    if view_type is None:
        return ''
    s = str(view_type).strip()
    if '.' in s:
        s = s.split('.')[-1]
    return s


def is_view_type_eligible(view_type):
    """Check if the view type is in {FloorPlan, CeilingPlan, AreaPlan, EngineeringPlan}."""
    return normalize_view_type(view_type) in ELIGIBLE_VIEW_TYPES


def check_eligibility(ref_info, target_info, tol_direction=1e-6):
    """Check if target view can be aligned to ref view.

    ref_info, target_info are dicts or objects with keys/attributes:
      - 'view_type': str or ViewType
      - 'scale': int or float
      - 'right_direction': tuple (rx, ry) or (rx, ry, rz)

    Eligibility rules:
    - Target view type in {FloorPlan, CeilingPlan, AreaPlan, EngineeringPlan}
    - Same view scale required (else skip "scale differs")
    - Same view direction (RightDirection within 1e-6) required (else skip "rotated differently")

    Returns:
        tuple (is_eligible: bool, reason: str or None)
    """
    def _get(obj, key, default=None):
        if isinstance(obj, dict):
            return obj.get(key, default)
        return getattr(obj, key, default)

    ref_vt = normalize_view_type(_get(ref_info, 'view_type'))
    tgt_vt = normalize_view_type(_get(target_info, 'view_type'))

    if not is_view_type_eligible(tgt_vt):
        return False, 'unsupported view type'

    if not is_view_type_eligible(ref_vt):
        return False, 'reference view type not eligible'

    ref_scale = _get(ref_info, 'scale')
    tgt_scale = _get(target_info, 'scale')

    if ref_scale is None or tgt_scale is None:
        return False, 'scale missing'

    if abs(float(ref_scale) - float(tgt_scale)) > 1e-6:
        return False, 'scale differs'

    ref_dir = _get(ref_info, 'right_direction')
    tgt_dir = _get(target_info, 'right_direction')

    if ref_dir is None or tgt_dir is None:
        return False, 'view direction missing'

    rx1 = float(ref_dir[0])
    ry1 = float(ref_dir[1])
    rz1 = float(ref_dir[2]) if len(ref_dir) > 2 else 0.0

    rx2 = float(tgt_dir[0])
    ry2 = float(tgt_dir[1])
    rz2 = float(tgt_dir[2]) if len(tgt_dir) > 2 else 0.0

    dist_dir = math.sqrt((rx1 - rx2) ** 2 + (ry1 - ry2) ** 2 + (rz1 - rz2) ** 2)
    if dist_dir > tol_direction:
        return False, 'rotated differently'

    return True, None
