# -*- coding: utf-8 -*-
"""Minimal fakes for the Revit API, so Revit-importing modules can be tested
offline in CPython.

Modules under `Bainona-EG.extension/lib/` import `Autodesk.Revit.DB` at module
level, so they cannot be imported outside Revit as they stand. Rather than
reshape shipped code to suit a test, `install()` registers fake modules in
`sys.modules` first -- the real functions then run against these.

Only the API surface the code under test actually touches is modelled; the rest
exist as bare names so the `from Autodesk.Revit.DB import (...)` line resolves.

    import revit_stubs
    revit_stubs.install()
    import bainona.links          # now importable

The geometry fakes follow Revit's own semantics: XYZ is an immutable 3-vector,
Transform maps a point as `Origin + BasisX*p.X + BasisY*p.Y + BasisZ*p.Z`, and
`a.Multiply(b)` composes so that `b` applies first. Plane and
ElementTransformUtils.MirrorElements reflect about the plane
(p - 2((p - origin).n) n), giving a determinant -1 transform, which is what
Transform.HasReflection reports on a real mirrored link instance.
"""

import math
import sys
import types


# =============================================================================
# GEOMETRY
# =============================================================================

class XYZ(object):
    """Immutable 3-vector, mirroring Autodesk.Revit.DB.XYZ."""

    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.X = float(x)
        self.Y = float(y)
        self.Z = float(z)

    # Revit exposes these as static members on the type itself; they are
    # attached below the class body because they are XYZ instances.
    BasisX = None
    BasisY = None
    BasisZ = None
    Zero = None

    def __add__(self, other):
        return XYZ(self.X + other.X, self.Y + other.Y, self.Z + other.Z)

    def __sub__(self, other):
        return XYZ(self.X - other.X, self.Y - other.Y, self.Z - other.Z)

    def Multiply(self, value):
        return XYZ(self.X * value, self.Y * value, self.Z * value)

    def Negate(self):
        return XYZ(-self.X, -self.Y, -self.Z)

    def GetLength(self):
        return math.sqrt(self.X ** 2 + self.Y ** 2 + self.Z ** 2)

    def DotProduct(self, other):
        return self.X * other.X + self.Y * other.Y + self.Z * other.Z

    def CrossProduct(self, other):
        return XYZ(self.Y * other.Z - self.Z * other.Y,
                   self.Z * other.X - self.X * other.Z,
                   self.X * other.Y - self.Y * other.X)

    def DistanceTo(self, other):
        return (self - other).GetLength()

    def AngleTo(self, other):
        la, lb = self.GetLength(), other.GetLength()
        if la == 0.0 or lb == 0.0:
            return 0.0
        # Clamped: floating error can push the quotient just past +-1, and
        # math.acos raises there where Revit returns 0 or pi.
        return math.acos(max(-1.0, min(1.0, self.DotProduct(other) / (la * lb))))

    def IsAlmostEqualTo(self, other, tolerance=1e-9):
        return (self - other).GetLength() <= tolerance

    def Normalize(self):
        length = self.GetLength()
        return XYZ(0.0, 0.0, 0.0) if length == 0.0 else self.Multiply(1.0 / length)

    def __repr__(self):
        return 'XYZ({0:.6f}, {1:.6f}, {2:.6f})'.format(self.X, self.Y, self.Z)


XYZ.BasisX = XYZ(1.0, 0.0, 0.0)
XYZ.BasisY = XYZ(0.0, 1.0, 0.0)
XYZ.BasisZ = XYZ(0.0, 0.0, 1.0)
XYZ.Zero = XYZ(0.0, 0.0, 0.0)


class _TransformIdentityDescriptor(object):
    """`Transform.Identity` hands back a FRESH instance on every access.

    The shipped code relies on this -- it reads `Transform.Identity` and then
    assigns Origin/BasisX/BasisY/BasisZ onto the result. A shared singleton here
    would let one caller's mutation leak into the next and mask a real bug.
    """

    def __get__(self, obj, objtype=None):
        t = Transform()
        t.Origin = XYZ(0.0, 0.0, 0.0)
        t.BasisX = XYZ(1.0, 0.0, 0.0)
        t.BasisY = XYZ(0.0, 1.0, 0.0)
        t.BasisZ = XYZ(0.0, 0.0, 1.0)
        return t


class Transform(object):
    """Affine transform: p -> Origin + BasisX*p.X + BasisY*p.Y + BasisZ*p.Z."""

    Identity = _TransformIdentityDescriptor()

    def __init__(self):
        self.Origin = XYZ(0.0, 0.0, 0.0)
        self.BasisX = XYZ(1.0, 0.0, 0.0)
        self.BasisY = XYZ(0.0, 1.0, 0.0)
        self.BasisZ = XYZ(0.0, 0.0, 1.0)

    def OfPoint(self, p):
        return (self.Origin
                + self.BasisX.Multiply(p.X)
                + self.BasisY.Multiply(p.Y)
                + self.BasisZ.Multiply(p.Z))

    @property
    def Determinant(self):
        bx, by, bz = self.BasisX, self.BasisY, self.BasisZ
        return bx.DotProduct(by.CrossProduct(bz))

    @property
    def HasReflection(self):
        return self.Determinant < 0.0

    @property
    def Inverse(self):
        """Inverse by cofactors -- valid for any invertible basis, not just
        rotations, so a reflected or scaled transform still inverts correctly."""
        bx, by, bz = self.BasisX, self.BasisY, self.BasisZ
        det = self.Determinant
        if abs(det) < 1e-12:
            raise Exception('Transform is singular; cannot invert.')

        # Rows of the inverse matrix.
        r0 = by.CrossProduct(bz).Multiply(1.0 / det)
        r1 = bz.CrossProduct(bx).Multiply(1.0 / det)
        r2 = bx.CrossProduct(by).Multiply(1.0 / det)

        inv = Transform()
        inv.BasisX = XYZ(r0.X, r1.X, r2.X)
        inv.BasisY = XYZ(r0.Y, r1.Y, r2.Y)
        inv.BasisZ = XYZ(r0.Z, r1.Z, r2.Z)
        o = self.Origin
        inv.Origin = XYZ(-(r0.DotProduct(o)), -(r1.DotProduct(o)), -(r2.DotProduct(o)))
        return inv

    def Multiply(self, right):
        """`self * right` -- right applies first, matching the Revit API."""
        out = Transform()
        out.BasisX = self._rotate(right.BasisX)
        out.BasisY = self._rotate(right.BasisY)
        out.BasisZ = self._rotate(right.BasisZ)
        out.Origin = self.OfPoint(right.Origin)
        return out

    def _rotate(self, v):
        """Apply the linear part only, leaving Origin out of it."""
        return (self.BasisX.Multiply(v.X)
                + self.BasisY.Multiply(v.Y)
                + self.BasisZ.Multiply(v.Z))

    def __repr__(self):
        return 'Transform(O={0}, X={1})'.format(self.Origin, self.BasisX)


def rotation_z(angle_rad, origin=None):
    """A Z-rotation about `origin` (default: the model origin)."""
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    t = Transform()
    t.BasisX = XYZ(c, s, 0.0)
    t.BasisY = XYZ(-s, c, 0.0)
    t.BasisZ = XYZ(0.0, 0.0, 1.0)
    t.Origin = origin if origin is not None else XYZ(0.0, 0.0, 0.0)
    return t


def reflection(normal, origin=None):
    """Mirror about the plane through `origin` with the given normal:
    p -> p - 2((p - origin).n) n. Linear part is I - 2nn^T, so it has
    determinant -1 -- exactly what Transform.HasReflection reports."""
    n = normal.Normalize()
    o = origin if origin is not None else XYZ(0.0, 0.0, 0.0)
    t = Transform()
    t.BasisX = XYZ.BasisX - n.Multiply(2.0 * n.X)
    t.BasisY = XYZ.BasisY - n.Multiply(2.0 * n.Y)
    t.BasisZ = XYZ.BasisZ - n.Multiply(2.0 * n.Z)
    t.Origin = n.Multiply(2.0 * o.DotProduct(n))
    return t


class Plane(object):
    """Only CreateByNormalAndOrigin is modelled -- the one the shipped code
    uses. Normal is stored unit-length, as Revit does."""

    def __init__(self, normal, origin):
        self.Normal = normal
        self.Origin = origin

    @staticmethod
    def CreateByNormalAndOrigin(normal, origin):
        if normal.GetLength() < 1e-9:
            raise Exception('Plane.CreateByNormalAndOrigin: zero-length normal.')
        return Plane(normal.Normalize(), origin)


class Line(object):
    """Only CreateBound is used, and only to describe a rotation axis."""

    def __init__(self, start, end):
        self.Start = start
        self.End = end

    @property
    def Direction(self):
        return (self.End - self.Start).Normalize()

    @staticmethod
    def CreateBound(start, end):
        if start.DistanceTo(end) < 1e-12:
            raise Exception('Line.CreateBound: start and end coincide.')
        return Line(start, end)


# =============================================================================
# ELEMENT TRANSFORM UTILS -- records calls AND applies them
# =============================================================================

class _ElementTransformUtils(object):
    """Applies moves/rotations/mirrors to the fake element so a test can assert
    where it ended up, not merely that a call was made. `calls` keeps the
    sequence."""

    def __init__(self):
        self.calls = []

    def reset(self):
        self.calls = []

    def CanMirrorElements(self, doc, element_ids):
        """Revit decides per element. Here the fake element decides, through an
        optional `can_mirror` attribute (default True), so a test can model an
        instance Revit refuses to mirror."""
        return all(getattr(doc.get_element(i), 'can_mirror', True)
                   for i in element_ids)

    def MirrorElements(self, doc, element_ids, plane, mirror_copies):
        """Reflect each element IN PLACE about `plane`: new total transform =
        Reflection * current. Only `mirror_copies=False` is modelled -- a copy
        would need the fake document to mint new elements, and the shipped code
        never asks for one."""
        if mirror_copies:
            raise Exception('Fake MirrorElements only models mirror_copies=False.')
        self.calls.append(('mirror', plane))
        refl = reflection(plane.Normal, plane.Origin)
        for element_id in element_ids:
            doc.get_element(element_id).apply(refl, None)

    def MoveElement(self, doc, element_id, translation):
        self.calls.append(('move', translation))
        doc.get_element(element_id).apply(Transform.Identity, translation)

    def RotateElement(self, doc, element_id, axis, angle):
        self.calls.append(('rotate', angle))
        pivot = axis.Start
        direction = axis.Direction
        if abs(direction.Z) < 1.0 - 1e-9:
            raise Exception('Fake RotateElement only models rotation about Z.')
        # Rotation about a vertical line through `pivot`: translate to the
        # origin, rotate, translate back -- composed on the LEFT of the
        # element's current transform, which is what Revit does.
        sign = 1.0 if direction.Z > 0 else -1.0
        rot = rotation_z(angle * sign)
        rot.Origin = pivot - rot._rotate(pivot)
        doc.get_element(element_id).apply(rot, None)


ElementTransformUtils = _ElementTransformUtils()


# =============================================================================
# FAILURE HANDLING
# =============================================================================

class IFailuresPreprocessor(object):
    pass


class FailureProcessingResult(object):
    Continue = 'Continue'
    ProceedWithCommit = 'ProceedWithCommit'
    ProceedWithRollBack = 'ProceedWithRollBack'


class FailureSeverity(object):
    Warning = 'Warning'
    Error = 'Error'


class _ModelPathUtils(object):
    @staticmethod
    def ModelPathToUserVisiblePath(model_path):
        return str(model_path)


ModelPathUtils = _ModelPathUtils()


class _NetList(list):
    """System.Collections.Generic.List<T>: iterable, with .Add and .Count."""

    def Add(self, item):
        self.append(item)

    @property
    def Count(self):
        return len(self)


class _GenericList(object):
    """`List[ElementId]()` -- the subscript picks the element type, which a
    fake has no use for, so it just hands back the one list class."""

    def __getitem__(self, _element_type):
        return _NetList

    def __call__(self, *args):
        return _NetList(*args)


List = _GenericList()


# =============================================================================
# NAMES THAT ONLY NEED TO EXIST FOR THE IMPORT TO RESOLVE
# =============================================================================

class _Placeholder(object):
    def __init__(self, name):
        self._name = name

    def __call__(self, *args, **kwargs):
        raise NotImplementedError(
            '{0} is a stub with no behaviour; the code under test should not '
            'be calling it.'.format(self._name))


_PLACEHOLDER_NAMES = (
    'BuiltInCategory', 'BuiltInParameter', 'CheckoutStatus', 'Element',
    'ElementId', 'Family', 'FilteredElementCollector',
    'FilteredWorksetCollector', 'LinkedFileStatus', 'RevitLinkInstance',
    'RevitLinkType', 'SaveOptions', 'SynchronizeWithCentralOptions',
    'TransactWithCentralOptions', 'Transaction', 'View', 'ViewType',
    'WorksetKind', 'WorksharingUtils',
)


# =============================================================================
# INSTALL
# =============================================================================

def _module(name, **members):
    mod = types.ModuleType(name)
    for key, value in members.items():
        setattr(mod, key, value)
    sys.modules[name] = mod
    return mod


def install():
    """Register the fake modules in sys.modules. Safe to call more than once."""
    if 'Autodesk.Revit.DB' in sys.modules:
        return

    db_members = {
        'XYZ': XYZ,
        'Transform': Transform,
        'Line': Line,
        'Plane': Plane,
        'ElementTransformUtils': ElementTransformUtils,
        'ModelPathUtils': ModelPathUtils,
        'IFailuresPreprocessor': IFailuresPreprocessor,
        'FailureProcessingResult': FailureProcessingResult,
        'FailureSeverity': FailureSeverity,
    }
    for name in _PLACEHOLDER_NAMES:
        db_members[name] = _Placeholder(name)

    autodesk = _module('Autodesk')
    revit = _module('Autodesk.Revit')
    db = _module('Autodesk.Revit.DB', **db_members)
    autodesk.Revit = revit
    revit.DB = db

    _module('Autodesk.Revit.UI', TaskDialog=_Placeholder('TaskDialog'))
    revit.UI = sys.modules['Autodesk.Revit.UI']

    # oa_utils reaches for these at import time too.
    _module('clr', AddReference=lambda *a, **k: None)
    system = _module('System',
                     Uri=_Placeholder('Uri'),
                     UriKind=_Placeholder('UriKind'),
                     String=str,
                     Object=object,
                     Action=_Placeholder('Action'),
                     Array=_Placeholder('Array'),
                     TimeSpan=_Placeholder('TimeSpan'))
    collections = _module('System.Collections')
    generic = _module('System.Collections.Generic', List=List)
    system.Collections = collections
    collections.Generic = generic
    windows = _module('System.Windows',
                      Window=_Placeholder('Window'),
                      Visibility=_Placeholder('Visibility'),
                      Thickness=_Placeholder('Thickness'),
                      HorizontalAlignment=_Placeholder('HorizontalAlignment'),
                      VerticalAlignment=_Placeholder('VerticalAlignment'))
    forms_ns = _module('System.Windows.Forms',
                       OpenFileDialog=_Placeholder('OpenFileDialog'),
                       DialogResult=_Placeholder('DialogResult'))
    system.Windows = windows
    windows.Forms = forms_ns

    _module('pyrevit',
            forms=_Placeholder('pyrevit.forms'),
            script=_Placeholder('pyrevit.script'),
            HOST_APP=_Placeholder('HOST_APP'))
