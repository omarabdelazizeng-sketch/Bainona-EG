# -*- coding: utf-8 -*-
"""Offline tests for the shared-coordinate maths in lib/bainona/links.py.

Runs in CPython. The module imports Autodesk.Revit.DB at module level, so
revit_stubs fakes that namespace first -- the REAL shipped functions then run
against the fakes, so this tests the code that ships, not a copy of it.

    python dev-scripts/test_link_coords.py

Why this exists: v1.1 of Link to All Sites rebuilt a site's placement from
ProjectPosition.Angle using one sign convention for its rotation and the
opposite one for its translation. Every rotated site came out 2*A_S off -- a
90 degree site landed 180 degrees out, which reads as a mirrored apartment --
and the tool then published that wrong placement back INTO the linked file.
It survived testing because every test model had Project North = True North
and unrotated sites, where the error is exactly zero.

None of that is reachable by validate.py or pyflakes. It is reachable here.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import revit_stubs  # noqa: E402

revit_stubs.install()

LIB = os.path.abspath(os.path.join(HERE, '..', 'Bainona-EG.extension', 'lib'))
sys.path.insert(0, LIB)

from Autodesk.Revit.DB import XYZ, Transform, ElementTransformUtils  # noqa: E402
from bainona.links import (  # noqa: E402
    apply_transform,
    project_location_transform,
    site_transforms,
    transform_angle_degrees,
    verify_placement,
)
from oa_utils import transforms_are_distinct  # noqa: E402


_failures = []
_passes = [0]


def check(label, condition, detail=''):
    if condition:
        _passes[0] += 1
    else:
        _failures.append('{0}{1}'.format(label, ('  --  ' + detail) if detail else ''))


def close(a, b, tol=1e-9):
    return abs(a - b) <= tol


def angle_gap_deg(t_a, t_b):
    """Smallest angle between two transforms' X axes, in degrees."""
    return math.degrees(t_a.BasisX.AngleTo(t_b.BasisX))


# =============================================================================
# FAKE PROJECT LOCATION
#
# Ground truth: a site maps project-internal point p to shared coordinates as
#     M(p) = Rz(theta) * p + T
# and GetProjectPosition(p) reports M(p) plus the scalar angle.
#
# `angle_sign` controls whether the reported Angle is +theta or -theta. Revit's
# own convention is not asserted here on purpose: the shipped code never reads
# Angle, so every test below except the v1.1 regression is convention-free --
# and the regression is run under BOTH conventions, because the claim being
# pinned is that v1.1 was wrong either way.
# =============================================================================

class FakeProjectPosition(object):
    def __init__(self, east_west, north_south, elevation, angle):
        self.EastWest = east_west
        self.NorthSouth = north_south
        self.Elevation = elevation
        self.Angle = angle


class FakeProjectLocation(object):
    def __init__(self, name, angle_deg, translation, fail_at=(), angle_sign=1.0):
        self.Name = name
        self.theta = math.radians(angle_deg)
        self.T = translation
        self.angle_sign = angle_sign
        self._fail_at = set(fail_at)

    def to_shared(self, p):
        """The ground-truth map, as an XYZ."""
        c, s = math.cos(self.theta), math.sin(self.theta)
        return XYZ(c * p.X - s * p.Y + self.T[0],
                   s * p.X + c * p.Y + self.T[1],
                   p.Z + self.T[2])

    def GetProjectPosition(self, pt):
        key = (round(pt.X, 9), round(pt.Y, 9), round(pt.Z, 9))
        if key in self._fail_at:
            raise Exception('GetProjectPosition unavailable at {0}'.format(key))
        s = self.to_shared(pt)
        return FakeProjectPosition(s.X, s.Y, s.Z, self.theta * self.angle_sign)


class FakeDocument(object):
    def __init__(self, active_location=None, locations=None):
        self.ActiveProjectLocation = active_location
        self.ProjectLocations = locations or []
        self._elements = {}

    def add_element(self, element):
        self._elements[element.Id] = element
        return element

    def get_element(self, element_id):
        return self._elements[element_id]


class FakeLinkInstance(object):
    """Its transform is really mutated by the fake ElementTransformUtils, so a
    test can assert where it ENDED UP rather than which calls were made."""

    def __init__(self, element_id='inst-1', transform=None):
        self.Id = element_id
        self.Pinned = False
        self._t = transform if transform is not None else Transform.Identity

    def GetTotalTransform(self):
        return self._t

    def apply(self, op, translation):
        if translation is not None:
            move = Transform.Identity
            move.Origin = translation
            self._t = move.Multiply(self._t)
        else:
            self._t = op.Multiply(self._t)


ANGLES = [0.0, 90.0, 180.0, 270.0, 37.0, -113.0]
PROBES = [XYZ(0, 0, 0), XYZ(1, 0, 0), XYZ(0, 1, 0), XYZ(0, 0, 1),
          XYZ(123.5, -67.25, 9.75), XYZ(-1000.0, 2500.0, -3.5)]


# =============================================================================
# 1  project_location_transform recovers the ground truth exactly
# =============================================================================

for theta in ANGLES:
    for T in [(0.0, 0.0, 0.0), (1234.5, -987.25, 12.0)]:
        loc = FakeProjectLocation('S', theta, T)
        t = project_location_transform(loc)
        tag = 'theta={0} T={1}'.format(theta, T)
        c, s = math.cos(math.radians(theta)), math.sin(math.radians(theta))

        check('[1] origin ' + tag,
              t.Origin.DistanceTo(XYZ(*T)) < 1e-9, repr(t.Origin))
        check('[1] BasisX ' + tag,
              t.BasisX.DistanceTo(XYZ(c, s, 0.0)) < 1e-9, repr(t.BasisX))
        check('[1] BasisY ' + tag,
              t.BasisY.DistanceTo(XYZ(-s, c, 0.0)) < 1e-9, repr(t.BasisY))
        check('[1] BasisZ ' + tag,
              t.BasisZ.DistanceTo(XYZ(0.0, 0.0, 1.0)) < 1e-9, repr(t.BasisZ))
        check('[1] angle_degrees ' + tag,
              close(math.sin(math.radians(transform_angle_degrees(t))),
                    math.sin(math.radians(theta)), 1e-9)
              and close(math.cos(math.radians(transform_angle_degrees(t))),
                        math.cos(math.radians(theta)), 1e-9),
              '{0} vs {1}'.format(transform_angle_degrees(t), theta))

        # The derived transform must reproduce GetProjectPosition everywhere,
        # not just at the points it was built from.
        worst = max(t.OfPoint(p).DistanceTo(loc.to_shared(p)) for p in PROBES)
        check('[1] reproduces GetProjectPosition ' + tag, worst < 1e-9,
              'max error {0}'.format(worst))


# =============================================================================
# 2  probe fallback + origin back-substitution
#
# The only test that exercises
#     origin = s_base - bx*b.X - by*b.Y - bz*b.Z
# with a non-zero base. Get that line wrong and it is invisible everywhere else.
# =============================================================================

BLOCK_FIRST_THREE = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
                     (2.0, 0.0, 0.0), (1.0, 1.0, 0.0), (1.0, 0.0, 1.0),
                     (0.0, 2.0, 0.0), (0.0, 1.0, 1.0)]

for theta in ANGLES:
    T = (500.0, -250.0, 7.5)
    clean = project_location_transform(FakeProjectLocation('clean', theta, T))
    fell_back = project_location_transform(
        FakeProjectLocation('blocked', theta, T, fail_at=BLOCK_FIRST_THREE))
    tag = 'theta={0}'.format(theta)
    check('[2] fallback origin matches ' + tag,
          fell_back.Origin.DistanceTo(clean.Origin) < 1e-9,
          '{0} vs {1}'.format(fell_back.Origin, clean.Origin))
    check('[2] fallback basis matches ' + tag,
          fell_back.BasisX.DistanceTo(clean.BasisX) < 1e-9)

# Every probe point blocked -> a clear failure, not a wrong answer.
ALL_BLOCKED = BLOCK_FIRST_THREE + [(100.0, 100.0, 0.0), (101.0, 100.0, 0.0),
                                   (100.0, 101.0, 0.0), (100.0, 100.0, 1.0)]
try:
    project_location_transform(FakeProjectLocation('dead', 0.0, (0, 0, 0),
                                                   fail_at=ALL_BLOCKED))
    check('[2] all probes blocked raises', False, 'returned instead of raising')
except Exception as ex:
    check('[2] all probes blocked raises', 'every probe' in str(ex), str(ex))


# =============================================================================
# 3  site_transforms invariant -- the one that actually matters
#
#     host_M( M(p) ) == site_M(p)     for every p
#
# i.e. placing the link with transform M puts each of its points exactly where
# the site says it belongs. Stated with no angle algebra to get backwards.
# =============================================================================

def placement_error(m, host_loc, site_loc):
    return max(host_loc.to_shared(m.OfPoint(p)).DistanceTo(site_loc.to_shared(p))
               for p in PROBES)


for host_theta in ANGLES:
    for site_theta in ANGLES:
        host = FakeProjectLocation('host', host_theta, (10.0, -20.0, 1.0))
        site = FakeProjectLocation('site', site_theta, (3000.0, 450.0, 30.0))
        doc = FakeDocument(active_location=host)
        sites, errors = site_transforms(doc, FakeDocument(locations=[site]))

        tag = 'host={0} site={1}'.format(host_theta, site_theta)
        check('[3] no read errors ' + tag, not errors, repr(errors))
        check('[3] one site returned ' + tag, len(sites) == 1)
        if len(sites) == 1:
            err = placement_error(sites[0][1], host, site)
            check('[3] placement exact ' + tag, err < 1e-8,
                  'max error {0} ft'.format(err))

# A site that cannot be read is reported, not silently dropped or fatal.
host = FakeProjectLocation('host', 0.0, (0.0, 0.0, 0.0))
good = FakeProjectLocation('good', 45.0, (1.0, 2.0, 3.0))
bad = FakeProjectLocation('bad', 0.0, (0.0, 0.0, 0.0), fail_at=ALL_BLOCKED)
sites, errors = site_transforms(FakeDocument(active_location=host),
                                FakeDocument(locations=[good, bad]))
check('[3] good site still returned', len(sites) == 1 and sites[0][0] == 'good')
check('[3] bad site reported', len(errors) == 1 and errors[0][0] == 'bad')


# =============================================================================
# 4  regression: the v1.1 formula, reproduced verbatim from d0e3cac
#
# Its rotation used R(A_H - A_S) while its translation used R(-A_H) -- opposite
# conventions for the same angle, so one of them had to be wrong no matter which
# convention Revit itself uses. That is pinned here by running it under BOTH
# possible meanings of ProjectPosition.Angle.
# =============================================================================

def v1_1_compute_transform(host_pp, site_pp):
    dE = site_pp.EastWest - host_pp.EastWest
    dN = site_pp.NorthSouth - host_pp.NorthSouth
    dZ = site_pp.Elevation - host_pp.Elevation

    A_H = host_pp.Angle
    cos_H = math.cos(A_H)
    sin_H = math.sin(A_H)
    tx = cos_H * dE + sin_H * dN
    ty = -sin_H * dE + cos_H * dN

    delta = host_pp.Angle - site_pp.Angle
    cos_d = math.cos(delta)
    sin_d = math.sin(delta)

    t = Transform.Identity
    t.Origin = XYZ(tx, ty, dZ)
    t.BasisX = XYZ(cos_d, sin_d, 0)
    t.BasisY = XYZ(-sin_d, cos_d, 0)
    t.BasisZ = XYZ.BasisZ
    return t


def v1_1_placement(host_loc, site_loc):
    zero = XYZ(0, 0, 0)
    return v1_1_compute_transform(host_loc.GetProjectPosition(zero),
                                  site_loc.GetProjectPosition(zero))


for sign in (1.0, -1.0):
    label = 'Angle=+theta' if sign > 0 else 'Angle=-theta'
    worst = 0.0
    for host_theta in ANGLES:
        for site_theta in ANGLES:
            host = FakeProjectLocation('h', host_theta, (10.0, -20.0, 1.0),
                                       angle_sign=sign)
            site = FakeProjectLocation('s', site_theta, (3000.0, 450.0, 30.0),
                                       angle_sign=sign)
            worst = max(worst, placement_error(v1_1_placement(host, site), host, site))
    check('[4] v1.1 is wrong under {0}'.format(label), worst > 1.0,
          'max error only {0} ft'.format(worst))

# The headline symptom, under the convention where v1.1's translation was right:
# rotation off by exactly 2x the relative site angle.
for site_theta, expected_gap, why in [(0.0, 0.0, 'agrees -- why testing missed it'),
                                      (180.0, 0.0, 'agrees -- why some flats looked fine'),
                                      (90.0, 180.0, 'the mirrored symptom'),
                                      (270.0, 180.0, 'the mirrored symptom'),
                                      (37.0, 74.0, 'off by 2x the site angle')]:
    host = FakeProjectLocation('h', 0.0, (0.0, 0.0, 0.0))
    site = FakeProjectLocation('s', site_theta, (100.0, 200.0, 0.0))
    good = site_transforms(FakeDocument(active_location=host),
                           FakeDocument(locations=[site]))[0][0][1]
    gap = angle_gap_deg(v1_1_placement(host, site), good)
    check('[4] site at {0} deg: v1.1 rotation off by {1} ({2})'.format(
        site_theta, expected_gap, why), close(gap, expected_gap, 1e-6),
        'actual gap {0}'.format(gap))

# And the new code is right under BOTH conventions, because it never reads Angle.
for sign in (1.0, -1.0):
    host = FakeProjectLocation('h', 30.0, (10.0, -20.0, 1.0), angle_sign=sign)
    site = FakeProjectLocation('s', 120.0, (3000.0, 450.0, 30.0), angle_sign=sign)
    m = site_transforms(FakeDocument(active_location=host),
                        FakeDocument(locations=[site]))[0][0][1]
    check('[4] new code unaffected by Angle sign ({0})'.format(sign),
          placement_error(m, host, site) < 1e-8)


# =============================================================================
# 5  apply_transform lands the instance ON the target
# =============================================================================

for theta in ANGLES:
    target = revit_stubs.rotation_z(math.radians(theta), XYZ(150.0, -75.0, 4.0))
    doc = FakeDocument()
    inst = doc.add_element(FakeLinkInstance())
    ElementTransformUtils.reset()
    apply_transform(doc, inst, target, 'site-{0}'.format(theta))

    final = inst.GetTotalTransform()
    tag = 'theta={0}'.format(theta)
    check('[5] origin on target ' + tag,
          final.Origin.DistanceTo(target.Origin) < 1e-9, repr(final.Origin))
    check('[5] rotation on target ' + tag,
          final.BasisX.DistanceTo(target.BasisX) < 1e-9,
          '{0} vs {1}'.format(final.BasisX, target.BasisX))

    ok, d_origin, d_angle = verify_placement(inst, target)
    check('[5] verify_placement agrees ' + tag, ok,
          'd_origin={0} d_angle={1}'.format(d_origin, d_angle))

# Already on target -> no move, no rotate.
target = revit_stubs.rotation_z(math.radians(45.0), XYZ(5.0, 5.0, 0.0))
doc = FakeDocument()
inst = doc.add_element(FakeLinkInstance(transform=target))
ElementTransformUtils.reset()
apply_transform(doc, inst, target, 'noop')
check('[5] no-op when already aligned', ElementTransformUtils.calls == [],
      repr(ElementTransformUtils.calls))

# Pure translation -> move only, no rotate.
target = Transform.Identity
target.Origin = XYZ(12.0, 34.0, 5.0)
doc = FakeDocument()
inst = doc.add_element(FakeLinkInstance())
ElementTransformUtils.reset()
apply_transform(doc, inst, target, 'translate')
check('[5] translation issues exactly one move',
      [c[0] for c in ElementTransformUtils.calls] == ['move'],
      repr(ElementTransformUtils.calls))

# A mirrored target is refused -- it cannot be produced by move + rotate about Z,
# and placing an unmirrored copy of a handed unit would be silently wrong.
mirrored = Transform.Identity
mirrored.BasisY = XYZ(0.0, -1.0, 0.0)
doc = FakeDocument()
inst = doc.add_element(FakeLinkInstance())
try:
    apply_transform(doc, inst, mirrored, 'mirrored-site')
    check('[5] mirrored target raises', False, 'no exception')
except Exception as ex:
    check('[5] mirrored target raises', 'mirrored' in str(ex).lower(), str(ex))
    check('[5] mirrored message names the site', 'mirrored-site' in str(ex), str(ex))


# =============================================================================
# 6  verify_placement rejects what it should
# =============================================================================

target = revit_stubs.rotation_z(math.radians(20.0), XYZ(10.0, 10.0, 0.0))

off_origin = revit_stubs.rotation_z(math.radians(20.0), XYZ(10.01, 10.0, 0.0))
ok, d_origin, d_angle = verify_placement(FakeLinkInstance(transform=off_origin), target)
check('[6] rejects a 0.01 ft origin offset', not ok)
check('[6] reports the origin delta', close(d_origin, 0.01, 1e-9), str(d_origin))

off_angle = revit_stubs.rotation_z(math.radians(20.1), XYZ(10.0, 10.0, 0.0))
ok, d_origin, d_angle = verify_placement(FakeLinkInstance(transform=off_angle), target)
check('[6] rejects a 0.1 degree rotation offset', not ok)
check('[6] reports the angle delta', close(d_angle, 0.1, 1e-6), str(d_angle))

ok, _, _ = verify_placement(FakeLinkInstance(transform=target), target)
check('[6] accepts an exact match', ok)


# =============================================================================
# 7  transforms_are_distinct -- rotation awareness and the all-pairs threshold
# =============================================================================

def v1_transforms_are_distinct(transforms, threshold=0.01):
    """The pre-1.28.0 version: every transform compared against [0] only, and
    rotation ignored entirely."""
    if len(transforms) <= 1:
        return True
    first_origin = transforms[0].Origin
    for t in transforms[1:]:
        if first_origin.DistanceTo(t.Origin) > threshold:
            return True
    return False


def at(x, y, deg=0.0):
    return revit_stubs.rotation_z(math.radians(deg), XYZ(x, y, 0.0))


check('[7] single transform is distinct', transforms_are_distinct([at(0, 0)]))
check('[7] identical transforms are not distinct',
      not transforms_are_distinct([at(0, 0), at(0, 0), at(0, 0)]))
check('[7] clearly separated origins are distinct',
      transforms_are_distinct([at(0, 0), at(50, 0)]))

# Same origin, different rotation. The old check called these identical and the
# tool aborted on a perfectly valid set; rotation is now counted.
same_origin_diff_angle = [at(0, 0, 0.0), at(0, 0, 90.0)]
check('[7] same origin + different rotation is distinct (new)',
      transforms_are_distinct(same_origin_diff_angle))
check('[7] ... and the old check missed exactly that',
      not v1_transforms_are_distinct(same_origin_diff_angle))

# All within threshold of [0], but not of each other: B = A + 0.9t, C = A - 0.9t.
t = 0.01
spread = [at(0.0, 0.0), at(0.9 * t, 0.0), at(-0.9 * t, 0.0)]
check('[7] all-pairs catches a spread the first-element check missed (new)',
      transforms_are_distinct(spread))
check('[7] ... and the old check falsely aborted on it',
      not v1_transforms_are_distinct(spread))


# =============================================================================

print('')
if _failures:
    print('FAILED {0} of {1} checks:'.format(len(_failures),
                                             len(_failures) + _passes[0]))
    for f in _failures:
        print('  x  {0}'.format(f))
    sys.exit(1)

print('link coords: all {0} checks passed.'.format(_passes[0]))
sys.exit(0)
