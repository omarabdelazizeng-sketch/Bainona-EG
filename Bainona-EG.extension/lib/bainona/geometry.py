# -*- coding: utf-8 -*-
# bainona/geometry.py  --  Geometry and transform utilities.
# Moved from oa_utils.py. Import from here in new tools.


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
