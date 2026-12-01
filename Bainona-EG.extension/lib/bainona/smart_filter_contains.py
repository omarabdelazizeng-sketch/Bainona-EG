# -*- coding: utf-8 -*-
"""Smart Filter Contains pure geometry and container assignment logic.

Pure Python module without Revit/WPF imports, executable under IronPython 2.7
and CPython 3. Handles 2D point-in-polygon (Area boundary loops with holes),
transformed 3D bounding box containment (Scope boxes), element test point
geometry, and token formatting for parameter writing.
"""
from __future__ import print_function

import re
import unicodedata

from bainona import name_tokens

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


NONE_CONTAINER = u'(none)'


def _text(val):
    return u'' if val is None else text_type(val)


# =============================================================================
# 2D POINT-IN-POLYGON (FOR AREA BOUNDARIES)
# =============================================================================

def point_in_polygon_2d(pt_2d, polygon):
    """Ray-casting crossing algorithm for 2D point (x, y) in polygon [(x, y), ...].

    Returns True if pt_2d is strictly inside or on edge, False otherwise.
    """
    if not polygon or len(polygon) < 3:
        return False

    px, py = float(pt_2d[0]), float(pt_2d[1])
    n = len(polygon)
    inside = False

    p1x, p1y = float(polygon[0][0]), float(polygon[0][1])
    for i in range(1, n + 1):
        p2 = polygon[i % n]
        p2x, p2y = float(p2[0]), float(p2[1])

        # Check edge intersection with horizontal ray to +X
        if (p1y > py) != (p2y > py):
            dy = p2y - p1y
            if abs(dy) > 1e-12:
                x_intersection = (py - p1y) * (p2x - p1x) / dy + p1x
                if px <= x_intersection:
                    inside = not inside

        p1x, p1y = p2x, p2y

    return inside


def point_in_area_loops(pt_2d, outer_loops, inner_loops=None):
    """Test if point is inside at least one outer loop and NOT inside any inner hole loop."""
    if not outer_loops:
        return False

    inside_outer = False
    for loop in outer_loops:
        if len(loop) >= 3 and point_in_polygon_2d(pt_2d, loop):
            inside_outer = True
            break

    if not inside_outer:
        return False

    if inner_loops:
        for hole in inner_loops:
            if len(hole) >= 3 and point_in_polygon_2d(pt_2d, hole):
                return False

    return True


# =============================================================================
# 3D BOUNDING BOX & TRANSFORM (FOR SCOPE BOXES)
# =============================================================================

def dot_product(v1, v2):
    """Compute dot product of two 3D vectors."""
    return v1[0] * v2[0] + v1[1] * v2[1] + v1[2] * v2[2]


def transform_point_inverse(pt, origin, basis_x, basis_y, basis_z):
    """Transform point from world coordinates into local orthonormal frame coordinates."""
    # Local point = R^T * (P - O)
    dx = pt[0] - origin[0]
    dy = pt[1] - origin[1]
    dz = pt[2] - origin[2]
    d = (dx, dy, dz)
    lx = dot_product(d, basis_x)
    ly = dot_product(d, basis_y)
    lz = dot_product(d, basis_z)
    return (lx, ly, lz)


def point_in_box(point, box_min, box_max, transform=None, tol=1e-6):
    """Check if 3D point is inside box bounds [box_min, box_max].

    If transform is given as a dict with 'origin', 'basis_x', 'basis_y', 'basis_z',
    point is mapped to local coordinates before checking.
    """
    if transform:
        origin = transform.get('origin', (0.0, 0.0, 0.0))
        bx = transform.get('basis_x', (1.0, 0.0, 0.0))
        by = transform.get('basis_y', (0.0, 1.0, 0.0))
        bz = transform.get('basis_z', (0.0, 0.0, 1.0))
        px, py, pz = transform_point_inverse(point, origin, bx, by, bz)
    else:
        px, py, pz = point[0], point[1], point[2]

    min_x, min_y, min_z = box_min[0] - tol, box_min[1] - tol, box_min[2] - tol
    max_x, max_y, max_z = box_max[0] + tol, box_max[1] + tol, box_max[2] + tol

    return (min_x <= px <= max_x and
            min_y <= py <= max_y and
            min_z <= pz <= max_z)


# =============================================================================
# ELEMENT TEST POINT COMPUTATION
# =============================================================================

def compute_element_test_point(loc_point=None, loc_curve_endpoints=None, bbox_min_max=None):
    """Compute the representative test point for an element.

    Priority:
    1. LocationPoint (loc_point)
    2. LocationCurve midpoint ((start + end) / 2)
    3. BoundingBox centre ((min + max) / 2)
    Returns (x, y, z) or None if no geometry.
    """
    if loc_point is not None:
        return (float(loc_point[0]), float(loc_point[1]), float(loc_point[2]))

    if loc_curve_endpoints is not None:
        p0, p1 = loc_curve_endpoints
        return ((float(p0[0]) + float(p1[0])) * 0.5,
                (float(p0[1]) + float(p1[1])) * 0.5,
                (float(p0[2]) + float(p1[2])) * 0.5)

    if bbox_min_max is not None:
        bmin, bmax = bbox_min_max
        return ((float(bmin[0]) + float(bmax[0])) * 0.5,
                (float(bmin[1]) + float(bmax[1])) * 0.5,
                (float(bmin[2]) + float(bmax[2])) * 0.5)

    return None


# =============================================================================
# TOKEN RENDERING FOR WRITE-TO-PARAMETER
# =============================================================================

def format_container_value(pattern, container_number, container_name):
    """Format token string like '{Number} {Name}' using name_tokens.render_tokens.

    Supports {Number}, {Name}, {Container Number}, {Container Name}.
    If container is (none) or empty, returns empty string or literal text.
    """
    pattern = _text(pattern).strip()
    if not pattern:
        pattern = u'{Number} {Name}'

    cnum = _text(container_number).strip()
    cname = _text(container_name).strip()

    row = {
        'number': cnum,
        'name': cname,
        'token_values': {
            'Number': cnum,
            'Name': cname,
            'Container Number': cnum,
            'Container Name': cname,
            'Sheet Number': cnum,
            'Sheet Name': cname,
        }
    }
    try:
        return name_tokens.render_tokens(pattern, row).strip()
    except Exception:
        # Fallback simple replacement if pattern has unknown tokens
        res = pattern.replace(u'{Number}', cnum).replace(u'{Name}', cname)
        res = res.replace(u'{Container Number}', cnum).replace(u'{Container Name}', cname)
        return res.strip()


# =============================================================================
# CONTAINER MATCHING (PURE LOGIC)
# =============================================================================

def match_point_to_area(test_point, areas):
    """Find the matching Area dict for a 3D test_point.

    Each area in areas is expected to have:
      'id': id, 'number': str, 'name': str,
      'outer_loops': list of polygons, 'inner_loops': list of polygons (optional),
      'elevation': float (optional), 'height': float (optional)
    """
    if test_point is None or not areas:
        return None

    pt_2d = (test_point[0], test_point[1])
    candidates = []
    for area in areas:
        outers = area.get('outer_loops', [])
        inners = area.get('inner_loops', [])
        if point_in_area_loops(pt_2d, outers, inners):
            candidates.append(area)

    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]

    # If multiple areas overlap in 2D (e.g. different levels), match closest elevation
    pz = test_point[2]
    best_area = None
    min_dist = float('inf')
    for a in candidates:
        elev = a.get('elevation')
        if elev is not None:
            dist = abs(pz - float(elev))
            if dist < min_dist:
                min_dist = dist
                best_area = a
    return best_area or candidates[0]


def match_point_to_scope_box(test_point, scope_boxes):
    """Find the matching Scope Box dict for a 3D test_point.

    Each scope box in scope_boxes is expected to have:
      'id': id, 'name': str, 'box_min': (x,y,z), 'box_max': (x,y,z),
      'transform': dict (optional)
    """
    if test_point is None or not scope_boxes:
        return None

    for sb in scope_boxes:
        bmin = sb.get('box_min')
        bmax = sb.get('box_max')
        trans = sb.get('transform')
        if bmin and bmax and point_in_box(test_point, bmin, bmax, trans):
            return sb
    return None
