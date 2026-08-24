# -*- coding: utf-8 -*-
# bainona/geometry.py  --  Geometry and transform utilities.
# Moved from oa_utils.py. Import from here in new tools.

import math

from Autodesk.Revit.DB import Transform, XYZ


def transforms_are_distinct(transforms, threshold=0.01):
    """
    Returns True if at least two transforms have meaningfully different origins.
    Default threshold: 0.01 ft (~3 mm).
    A single-element list is always considered distinct (nothing to compare).
    """
    if len(transforms) <= 1:
        return True
    first_origin = transforms[0].Origin
    for t in transforms[1:]:
        if first_origin.DistanceTo(t.Origin) > threshold:
            return True
    return False


# Positions are considered identical below these thresholds.
_POS_TOL   = 0.01       # ft (~3 mm)
_ANGLE_TOL = 0.00001    # radians (~0.0006 deg)


def shared_coords_transform(source_doc, target_doc):
    """
    Returns (Transform, warning_or_None).

    The Transform maps a point from source_doc INTERNAL coordinates to
    target_doc INTERNAL coordinates such that the point keeps the same
    SHARED (survey) coordinates. Use it when two models were set up on
    different internal origins and later acquired shared coordinates --
    copying at Transform.Identity would land the geometry in the wrong place.

    `warning` is a human-readable string when the two project positions
    differ (so the caller can tell the user the copy will NOT land at
    identical internal coordinates), and None when they match, in which case
    the returned Transform is effectively the identity.

    Derivation (same as Place Link All Coords' _compute_transform):
      EastWest / NorthSouth / Elevation are the geographic offsets of each
      model's internal origin, in feet. Angle is the rotation of Project
      North from True North, in radians CCW. Rotate the geographic delta
      into target project space, then apply the relative angle.
    """
    try:
        tgt_pp = target_doc.ActiveProjectLocation.GetProjectPosition(XYZ.Zero)
        src_pp = source_doc.ActiveProjectLocation.GetProjectPosition(XYZ.Zero)
    except Exception as ex:
        return Transform.Identity, (
            'Could not read project locations ({0}); '
            'falling back to internal origin.'.format(str(ex)))

    dE = src_pp.EastWest   - tgt_pp.EastWest
    dN = src_pp.NorthSouth - tgt_pp.NorthSouth
    dZ = src_pp.Elevation  - tgt_pp.Elevation

    # Rotate the geographic (True-East, True-North) delta into target
    # project coordinates.
    a_t   = tgt_pp.Angle
    cos_t = math.cos(a_t)
    sin_t = math.sin(a_t)
    tx =  cos_t * dE + sin_t * dN
    ty = -sin_t * dE + cos_t * dN
    tz = dZ

    delta = tgt_pp.Angle - src_pp.Angle
    cos_d = math.cos(delta)
    sin_d = math.sin(delta)

    t        = Transform.Identity
    t.Origin = XYZ(tx, ty, tz)
    t.BasisX = XYZ( cos_d, sin_d, 0)
    t.BasisY = XYZ(-sin_d, cos_d, 0)
    t.BasisZ = XYZ.BasisZ

    offset  = math.sqrt(tx * tx + ty * ty + tz * tz)
    rotated = abs(delta) > _ANGLE_TOL
    if offset <= _POS_TOL and not rotated:
        return t, None

    bits = []
    if offset > _POS_TOL:
        bits.append('offset by {0:.2f} ft'.format(offset))
    if rotated:
        bits.append('rotated by {0:.3f} deg'.format(math.degrees(delta)))
    return t, 'Shared coordinates differ -- geometry will be {0}.'.format(
        ' and '.join(bits))
