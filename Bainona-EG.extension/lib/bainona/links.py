# -*- coding: utf-8 -*-
# bainona/links.py  --  Revit link utility functions.
# Moved from oa_utils.py. Import from here in new tools.

import math
import os

from Autodesk.Revit.DB import (
    BuiltInParameter,
    Element,
    ElementId,
    ElementTransformUtils,
    FailureProcessingResult,
    FilteredElementCollector,
    IFailuresPreprocessor,
    Line,
    ModelPathUtils,
    Plane,
    RevitLinkInstance,
    RevitLinkType,
    Transform,
    XYZ,
)
from System.Collections.Generic import List


def get_link_type_name_map(doc, output):
    """
    Returns a dict { ElementId.IntegerValue --> type name string }
    for every RevitLinkType in the document.

    Falls back through three parameter reads before giving up on a type.
    Logs a warning for any type whose name cannot be resolved.
    """
    name_map = {}

    try:
        link_types = (
            FilteredElementCollector(doc)
            .OfClass(RevitLinkType)
            .ToElements()
        )
    except Exception as ex:
        output.print_md(
            '[ERROR] get_link_type_name_map -- collector failed: {0}'.format(str(ex))
        )
        return name_map

    for lt in link_types:
        key  = lt.Id.IntegerValue
        name = None

        try:
            name = lt.Name
        except Exception:
            pass

        if not name:
            try:
                param = lt.get_Parameter(BuiltInParameter.ALL_MODEL_TYPE_NAME)
                if param and param.HasValue:
                    name = param.AsString()
            except Exception:
                pass

        if not name:
            try:
                param = lt.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
                if param and param.HasValue:
                    name = param.AsString()
            except Exception:
                pass

        if name:
            name_map[key] = name
        else:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] Could not resolve name for link type id {0}'.format(key)
            )

    return name_map


def get_link_type_name(name_map, link_instance, output):
    """
    Returns the type name string for a RevitLinkInstance using a pre-built map.
    Returns None if the lookup fails.
    """
    try:
        type_id = link_instance.GetTypeId()
        return name_map.get(type_id.IntegerValue, None)
    except Exception as ex:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[ERROR] get_link_type_name: {0}'.format(str(ex))
        )
        return None


def get_link_instances_by_name(doc, name_map, target_name, output):
    """
    Returns all RevitLinkInstances whose type name matches target_name.
    Comparison is case-insensitive and ignores the .rvt extension.
    """
    clean_target = target_name.replace('.rvt', '').lower()

    try:
        all_instances = (
            FilteredElementCollector(doc)
            .OfClass(RevitLinkInstance)
            .ToElements()
        )
    except Exception as ex:
        output.print_md(
            '[ERROR] get_link_instances_by_name -- collector failed: {0}'.format(str(ex))
        )
        return []

    result = []
    for inst in all_instances:
        name = get_link_type_name(name_map, inst, output)
        if name is None:
            continue
        if name.replace('.rvt', '').lower() == clean_target:
            result.append(inst)
    return result


def get_loaded_link_instances_by_type(doc):
    """
    Group every LOADED RevitLinkInstance by its RevitLinkType id.

    Returns (grouped, unloaded) where:
        grouped  -- { RevitLinkType id int : [RevitLinkInstance, ...] }
        unloaded -- [RevitLinkInstance, ...] whose document is not available

    Why group by type: one link FILE placed N times shares a single
    Document, so reading its contents once per type instead of once per
    instance turns an O(N) document sweep into O(1). The instance list length
    is then the placement multiplier for that file.

    A link is treated as unloaded when GetLinkDocument() returns None -- that
    single null test is the reliable gate; there is no need to inspect
    RevitLinkType load status separately.
    """
    grouped = {}
    unloaded = []

    try:
        instances = (
            FilteredElementCollector(doc)
            .OfClass(RevitLinkInstance)
            .ToElements()
        )
    except Exception:
        return (grouped, unloaded)

    for inst in instances:
        try:
            link_doc = inst.GetLinkDocument()
        except Exception:
            link_doc = None
        if link_doc is None:
            unloaded.append(inst)
            continue
        try:
            key = inst.GetTypeId().IntegerValue
        except Exception:
            continue
        grouped.setdefault(key, []).append(inst)

    return (grouped, unloaded)


# =============================================================================
# SHARED COORDINATES
# =============================================================================
#
# Everything below is deliberately READ-ONLY with respect to the linked file.
#
# Revit stores a link's named shared sites as ProjectLocations INSIDE the linked
# document. `Document.PublishCoordinates()` is the API form of the Publish
# Coordinates command: it takes wherever a link instance currently sits in the
# host and OVERWRITES the named ProjectLocation in the linked file with it. It
# is a destructive write, it is not covered by the host's undo stack, and it
# propagates to every other project that links that file.
#
# These helpers only ever CONSUME existing sites. Do not add a write path here.

_PROBE_BASES = (
    XYZ(0.0, 0.0, 0.0),
    XYZ(1.0, 0.0, 0.0),
    XYZ(0.0, 1.0, 0.0),
    XYZ(100.0, 100.0, 0.0),
)


def _shared_point(proj_loc, pt):
    """Shared-coordinate position of project point `pt`, as an XYZ."""
    pp = proj_loc.GetProjectPosition(pt)
    return XYZ(pp.EastWest, pp.NorthSouth, pp.Elevation)


def project_location_transform(proj_loc, tolerance=1e-6):
    """
    Returns the project-internal --> shared-coordinates Transform of a
    ProjectLocation.

    Derived by probing four points rather than by reading ProjectPosition.Angle.
    GetProjectPosition(p) returns the shared coordinates of project point p, so
    differencing a base point against base+X / base+Y / base+Z gives the basis
    vectors directly:

        BasisX = pos(b + X) - pos(b)
        BasisY = pos(b + Y) - pos(b)
        BasisZ = pos(b + Z) - pos(b)
        Origin = pos(b) - (BasisX*b.X + BasisY*b.Y + BasisZ*b.Z)

    There is no angle and therefore no sign convention to get wrong. A previous
    implementation reconstructed the transform from ProjectPosition.Angle and
    used opposite conventions for the rotation and the translation, which put
    every rotated site out by twice its own angle -- a 90 degree site landed
    180 degrees out, which reads as a mirrored placement.

    GetProjectPosition can throw for some points on detached workshared files,
    so several base points are tried before giving up.

    Raises if no base point works, or if the resulting basis is not orthonormal.
    """
    last_ex = None
    try:
        loc_name = proj_loc.Name or '(unnamed)'
    except Exception:
        loc_name = '(unnamed)'

    for base in _PROBE_BASES:
        try:
            s_base = _shared_point(proj_loc, base)
            bx = _shared_point(proj_loc, base + XYZ.BasisX) - s_base
            by = _shared_point(proj_loc, base + XYZ.BasisY) - s_base
            bz = _shared_point(proj_loc, base + XYZ.BasisZ) - s_base
        except Exception as ex:
            last_ex = ex
            continue

        for axis, vec in (('X', bx), ('Y', by), ('Z', bz)):
            length = vec.GetLength()
            if abs(length - 1.0) > tolerance:
                raise Exception(
                    'Basis{0} of project location "{1}" is not a unit vector '
                    '(length {2:.9f}). The shared coordinate data looks '
                    'corrupt.'.format(axis, loc_name, length)
                )
        for pair, dot in (('X.Y', bx.DotProduct(by)),
                          ('X.Z', bx.DotProduct(bz)),
                          ('Y.Z', by.DotProduct(bz))):
            if abs(dot) > tolerance:
                raise Exception(
                    'Basis vectors {0} of project location "{1}" are not '
                    'perpendicular (dot {2:.9f}). The shared coordinate data '
                    'looks corrupt.'.format(pair, loc_name, dot)
                )

        origin = (s_base
                  - bx.Multiply(base.X)
                  - by.Multiply(base.Y)
                  - bz.Multiply(base.Z))

        t = Transform.Identity
        t.Origin = origin
        t.BasisX = bx
        t.BasisY = by
        t.BasisZ = bz
        return t

    raise Exception(
        'GetProjectPosition failed for project location "{0}" at every probe '
        'point. Last error: {1}'.format(loc_name, str(last_ex))
    )


def site_transforms(host_doc, linked_doc):
    """
    Returns (sites, errors) for every shared site in linked_doc.

        sites  -- [(site_name, Transform), ...]
        errors -- [(site_name, message), ...] for sites that could not be read

    Each Transform maps link-internal coordinates to HOST-internal coordinates,
    i.e. it is exactly the placement transform a link instance needs in order to
    sit at that shared site:

        M = host_location^-1 . link_location

    (Transform.Multiply applies its right operand first.)

    Purely a read. Nothing in the linked document is modified.
    """
    t_host_inv = project_location_transform(host_doc.ActiveProjectLocation).Inverse

    sites = []
    errors = []
    for proj_loc in linked_doc.ProjectLocations:
        try:
            name = proj_loc.Name or '(unnamed)'
        except Exception:
            name = '(unnamed)'
        try:
            sites.append((name, t_host_inv.Multiply(project_location_transform(proj_loc))))
        except Exception as ex:
            errors.append((name, str(ex)))

    return (sites, errors)


def link_doc_for_type(doc, link_type_id):
    """
    The in-memory Document behind a RevitLinkType, or None when it is unloaded
    or has no instance placed in the host.

    Resolved through RevitLinkInstance.GetLinkDocument() -- never by matching
    document titles. Title matching is ambiguous (a link named "APT-A" matches
    the title of "APT-A10" by substring in either direction) and an ElementId
    taken from the wrong document is meaningless in the right one.
    """
    grouped, _unloaded = get_loaded_link_instances_by_type(doc)
    for inst in grouped.get(link_type_id.IntegerValue, []):
        try:
            link_doc = inst.GetLinkDocument()
        except Exception:
            continue
        if link_doc is not None:
            return link_doc

    # No instance placed yet: fall back to the open documents, matched on the
    # file PATH. Still unambiguous -- unlike a title, a path identifies exactly
    # one file.
    try:
        link_type = doc.GetElement(link_type_id)
        ref = link_type.GetExternalFileReference()
        wanted = _normalised_path(
            ModelPathUtils.ConvertModelPathToUserVisiblePath(ref.GetAbsolutePath())
        )
    except Exception:
        return None
    if not wanted:
        return None

    for open_doc in doc.Application.Documents:
        try:
            if not open_doc.IsLinked:
                continue
            if _normalised_path(open_doc.PathName) == wanted:
                return open_doc
        except Exception:
            continue
    return None


def _normalised_path(path):
    """Case- and separator-insensitive absolute path, or '' when unusable."""
    if not path:
        return ''
    try:
        return os.path.normcase(os.path.abspath(path))
    except Exception:
        return ''


def transform_angle_degrees(transform):
    """Rotation of a transform about Z, in degrees, in the range (-180, 180]."""
    bx = transform.BasisX
    return math.degrees(math.atan2(bx.Y, bx.X))


def is_reflected(transform):
    """True when a transform mirrors, i.e. flips handedness."""
    try:
        return transform.HasReflection
    except Exception:
        return transform.Determinant < 0


def _is_upright(transform, tolerance=1e-6):
    """True when a transform leaves the vertical axis alone (BasisZ == +Z)."""
    return transform.BasisZ.IsAlmostEqualTo(XYZ.BasisZ, tolerance)


def mirror_instance(doc, link_inst, label=''):
    """
    Mirrors link_inst in place about a vertical plane through its own origin.

    Flips the instance's handedness and nothing else -- the origin is on the
    mirror plane, so it does not move. Orientation is not corrected here;
    apply_transform's rigid alignment does that afterwards.

    link_inst must already be unpinned. Must run inside an open transaction.
    """
    tag = ' ({0})'.format(label) if label else ''

    try:
        origin = link_inst.GetTotalTransform().Origin
    except Exception as ex:
        raise Exception('GetTotalTransform failed{0}: {1}'.format(tag, str(ex)))

    ids = List[ElementId]()
    ids.Add(link_inst.Id)

    try:
        can_mirror = ElementTransformUtils.CanMirrorElements(doc, ids)
    except Exception as ex:
        raise Exception('CanMirrorElements failed{0}: {1}'.format(tag, str(ex)))
    if not can_mirror:
        raise Exception(
            'Revit will not mirror this link instance{0}. A mirrored placement '
            'cannot be reproduced without it, and an unmirrored copy of a '
            'handed unit would be silently wrong, so nothing was placed.'.format(tag)
        )

    # Any vertical plane works -- the rotation that follows takes the instance
    # the rest of the way. Putting it through the instance's own origin keeps
    # the element where it already is instead of flinging it across the model.
    try:
        plane = Plane.CreateByNormalAndOrigin(XYZ.BasisX, origin)
        ElementTransformUtils.MirrorElements(doc, ids, plane, False)
    except Exception as ex:
        raise Exception('MirrorElements failed{0}: {1}'.format(tag, str(ex)))


def _align_rigid(doc, link_inst, target_transform, tag):
    """
    Moves and rotates link_inst onto target_transform, assuming the two already
    agree on handedness.

    Rotation is about the vertical axis through the instance's own total origin.
    RotateElement composes on the left, so rotating the instance about that
    point leaves the total origin where the move put it.

    Aligning BasisX is enough to align the whole frame: both frames keep
    BasisZ = +Z, so BasisY is fixed at +/-(BasisZ x BasisX) with the sign
    decided by handedness alone. Same handedness plus matching BasisX therefore
    forces matching BasisY.
    """
    try:
        current = link_inst.GetTotalTransform()
    except Exception as ex:
        raise Exception('GetTotalTransform failed{0}: {1}'.format(tag, str(ex)))

    try:
        translation = target_transform.Origin - current.Origin
        if translation.GetLength() > 1e-6:
            ElementTransformUtils.MoveElement(doc, link_inst.Id, translation)
            current = link_inst.GetTotalTransform()
    except Exception as ex:
        raise Exception('MoveElement failed{0}: {1}'.format(tag, str(ex)))

    try:
        if not current.BasisX.IsAlmostEqualTo(target_transform.BasisX, 1e-6):
            angle = current.BasisX.AngleTo(target_transform.BasisX)
            cross = current.BasisX.CrossProduct(target_transform.BasisX)
            if cross.Z < 0:
                angle = -angle
            if abs(angle) > 1e-6:
                pivot = link_inst.GetTotalTransform().Origin
                rot_line = Line.CreateBound(pivot, pivot + XYZ.BasisZ)
                ElementTransformUtils.RotateElement(doc, link_inst.Id, rot_line, angle)
    except Exception as ex:
        raise Exception('RotateElement failed{0}: {1}'.format(tag, str(ex)))


def apply_transform(doc, link_inst, target_transform, label='', allow_mirror=False):
    """
    Moves, mirrors and rotates link_inst so its total transform matches
    target_transform.

    link_inst must already be unpinned. Must run inside an open transaction.

    A mirrored target needs allow_mirror=True. It defaults to False because
    dropping a reflection silently is exactly the bug this guards: a move plus
    a rotation about Z cannot reproduce a mirror, so the instance would land at
    the right spot the wrong way round, and on a handed flat type nobody would
    notice until it was built. With allow_mirror=True the instance is mirrored
    first and then aligned, which reproduces the target exactly.
    """
    tag = ' ({0})'.format(label) if label else ''

    if is_reflected(target_transform):
        if not allow_mirror:
            raise Exception(
                'Target placement{0} is mirrored. A mirrored link placement '
                'cannot be produced by a move plus a rotation about Z, and '
                'this tool will not place an unmirrored copy in its '
                'place.'.format(tag)
            )
        if not _is_upright(target_transform):
            raise Exception(
                'Target placement{0} is mirrored about a plane that is not '
                'vertical. Only mirroring in plan is supported.'.format(tag)
            )
        if not is_reflected(link_inst.GetTotalTransform()):
            mirror_instance(doc, link_inst, label)

    _align_rigid(doc, link_inst, target_transform, tag)


def verify_placement(link_inst, target_transform, origin_tol=1e-4, angle_tol_deg=1e-4):
    """
    Reads the placement back and compares it against what was asked for.

    Returns (ok, origin_delta_ft, angle_delta_deg).

    Handedness is compared as well as position and angle. Without that check a
    mirrored and an unmirrored placement look identical here whenever their
    BasisX happens to line up -- which is precisely the pair this is meant to
    tell apart -- and a mismatch is reported as a 180 degree error so it can
    never read as a pass.

    Worth the extra read: the whole failure this replaces was a wrong transform
    that nothing ever checked, so every caller should treat `ok == False` as a
    reason to roll the transaction back rather than commit a bad placement.
    """
    actual = link_inst.GetTotalTransform()
    d_origin = actual.Origin.DistanceTo(target_transform.Origin)
    d_angle = math.degrees(actual.BasisX.AngleTo(target_transform.BasisX))

    if is_reflected(actual) != is_reflected(target_transform):
        return (False, d_origin, max(d_angle, 180.0))

    return ((d_origin <= origin_tol and d_angle <= angle_tol_deg), d_origin, d_angle)


# =============================================================================
# NESTED LINKS -- read-only
# =============================================================================
#
# A link attached INSIDE a linked project is still a real RevitLinkInstance of
# the host: Revit loads it and lists it in the host's own collector, with a
# loaded GetLinkDocument() and a GetTotalTransform() already in HOST
# coordinates. Its RevitLinkType reports IsNestedLink and names the link type
# it sits under (GetParentId()).
#
# Those host instances ARE the real placements. Walking the linked documents'
# own instances instead (what v2.3-v2.6 did) also follows routes Revit never
# loads -- a project that links its sibling, which links it back -- and lists
# one placement per route: 189 rows for a file that is placed 42 times.
#
# What the host does not say is WHICH instance of the parent a nested one
# belongs to. That is recovered geometrically: the right parent P satisfies
#     P.total^-1 . N.total  ==  the transform of one of P's own link instances
#                               of N's file
# The match was exact for every nested instance of the test model (549 of 549,
# no ties). It also yields the nested link's placement INSIDE its parent
# (`local`), which is what the saved sites of the nested file are compared with.
#
# A nested link can be a SOURCE (read its placement) but never a TARGET -- Revit
# will not move or create an instance that lives inside another linked file.
#
# Everything here only reads. Nothing is written to any document.

# Two frames are the same when their origins are within ~0.3 mm and their axes
# within 1e-5. Used only to tell which parent instance a nested one belongs to.
_PARENT_ORIGIN_TOL = 1e-3
_PARENT_BASIS_TOL = 1e-5


class NestedHop(object):
    """
    One link on the way from the host down to a nested placement.

        label      -- the instance's display name
        local      -- its transform inside the document that owns it
        owner_doc  -- that document (the host for the first hop)
        child_doc  -- the linked document it places; None when not loaded
        key        -- (owner type id, child type id) as ints, 0 for the host;
                      names the document pair, for caching
    """

    def __init__(self, label, local, owner_doc, child_doc, key):
        self.label = label
        self.local = local
        self.owner_doc = owner_doc
        self.child_doc = child_doc
        self.key = key


class NestedPlacement(object):
    """
    One attachment link instance found inside a linked project, as the host
    itself lists it.

    The Documents held here (`doc`, and those inside `hops`) are only good while
    the links stay loaded; read them while the window is open.

        leaf_id          -- host id (int) of the nested instance
        type_name        -- its RevitLinkType name, e.g. "2BT3-AR.rvt"
        group_key        -- identifies the linked FILE (its type name), so one
                            AR file nested under several parents groups together
        display_name     -- instance display name
        via              -- parent chain, host-most first, joined with ' > '
        top_label        -- display name of the top-level link it sits under
        transform        -- nested link -> host (the instance's own
                            GetTotalTransform(); nothing is composed)
        parent_transform -- parent instance -> host, None when the parent could
                            not be identified
        local_transform  -- nested instance's own transform inside its parent,
                            None when the parent could not be identified
        doc              -- the nested file's Document; None when not loaded
        hops             -- one NestedHop per link on the way down, host-most
                            first; the last hop is the nested instance itself.
                            Empty when the parent could not be identified.
    """

    def __init__(self, leaf_id, type_name, group_key, display_name, via,
                 top_label, transform, parent_transform, local_transform,
                 doc=None, hops=()):
        self.leaf_id = leaf_id
        self.type_name = type_name
        self.group_key = group_key
        self.display_name = display_name
        self.via = via
        self.top_label = top_label
        self.transform = transform
        self.parent_transform = parent_transform
        self.local_transform = local_transform
        self.doc = doc
        self.hops = hops


def _instance_label(inst):
    try:
        return Element.Name.GetValue(inst) or '(unnamed)'
    except Exception:
        return '(unnamed)'


def _type_name(link_type):
    try:
        return Element.Name.GetValue(link_type) or ''
    except Exception:
        return ''


def _doc_label(doc):
    try:
        return doc.Title or '(untitled)'
    except Exception:
        return '(untitled)'


def _is_overlay(link_type):
    try:
        return str(link_type.AttachmentType) == 'Overlay'
    except Exception:
        return False


def _same_frame(a, b):
    """True when two transforms place the same frame (position, axes, hand)."""
    if a.Origin.DistanceTo(b.Origin) > _PARENT_ORIGIN_TOL:
        return False
    return (a.BasisX.IsAlmostEqualTo(b.BasisX, _PARENT_BASIS_TOL)
            and a.BasisY.IsAlmostEqualTo(b.BasisY, _PARENT_BASIS_TOL)
            and a.BasisZ.IsAlmostEqualTo(b.BasisZ, _PARENT_BASIS_TOL))


class _HostLink(object):
    """One RevitLinkInstance of the host, read once."""

    def __init__(self, inst, link_type):
        self.id = inst.Id.IntegerValue
        self.label = _instance_label(inst)
        self.type_id = inst.GetTypeId().IntegerValue
        self.type_name = _type_name(link_type) or self.label
        self.overlay = _is_overlay(link_type)
        self.nested = False
        self.parent_type_id = 0
        if link_type is not None:
            try:
                self.nested = bool(link_type.IsNestedLink)
            except Exception:
                self.nested = False
            if self.nested:
                try:
                    self.parent_type_id = link_type.GetParentId().IntegerValue
                except Exception:
                    self.parent_type_id = 0
        try:
            self.doc = inst.GetLinkDocument()
        except Exception:
            self.doc = None
        try:
            self.total = inst.GetTotalTransform()
        except Exception:
            self.total = None


class _NestedReader(object):
    def __init__(self, host_doc):
        self.host_doc = host_doc
        self.notes = []
        self.trace = []
        self.links = []
        self._by_type = {}      # host type id -> [_HostLink, ...]
        self._noted = set()
        self._own = {}          # parent type id -> {type name: [Transform, ...]}
        self._inverse = {}      # link id -> Transform.Inverse
        self._parent = {}       # link id -> (parent _HostLink, local) or (None, None)
        self._ancestry = {}     # link id -> ([labels, host-most first], root link)
        self._hops = {}         # link id -> (NestedHop, ...)
        self._matched = self._ambiguous = self._unmatched = 0

    def note(self, kind, message):
        if message in self._noted:
            return
        self._noted.add(message)
        self.notes.append((kind, message))

    def read(self):
        try:
            instances = list(
                FilteredElementCollector(self.host_doc).OfClass(RevitLinkInstance).ToElements()
            )
        except Exception as ex:
            self.note('unreadable', 'Could not list the links in this model: {0}'.format(str(ex)))
            return

        types = {}
        tops = 0
        for inst in instances:
            type_id = inst.GetTypeId()
            key = type_id.IntegerValue
            if key not in types:
                try:
                    types[key] = self.host_doc.GetElement(type_id)
                except Exception:
                    types[key] = None
            link = _HostLink(inst, types[key])

            if link.total is None:
                self.note('unreadable',
                          'Could not read the placement of "{0}".'.format(link.label))
                continue
            if link.nested and link.overlay:
                self.note('unloaded',
                          '"{0}" is an overlay link (Revit does not carry overlays '
                          'through a linked project) -- skipped.'.format(link.label))
                continue
            if link.doc is None:
                # Still listed: only the file's saved sites cannot be read.
                if link.nested:
                    self.note('unloaded',
                              '"{0}" has no open document (unloaded?) -- listed, but its '
                              'saved sites cannot be read.'.format(link.label))
                else:
                    self.note('unloaded',
                              '"{0}" is not loaded -- any links nested inside it cannot be '
                              'listed.'.format(link.label))
            if not link.nested:
                tops += 1
            self.links.append(link)
            self._by_type.setdefault(link.type_id, []).append(link)

        self.trace.append(
            '{0} link instance(s) in this model: {1} top-level, {2} nested'.format(
                len(instances), tops, len(self.links) - tops))

    def _own_links(self, parent_type_id):
        """{link type name: [Transform, ...]} of the links INSIDE a parent link's file."""
        if parent_type_id in self._own:
            return self._own[parent_type_id]

        own = {}
        parents = self._by_type.get(parent_type_id, ())
        doc = None
        for p in parents:
            if p.doc is not None:
                doc = p.doc
                break
        if doc is not None:
            where = parents[0].type_name
            try:
                found = list(
                    FilteredElementCollector(doc).OfClass(RevitLinkInstance).ToElements()
                )
            except Exception as ex:
                found = []
                self.note('unreadable',
                          'Could not list the links inside "{0}": {1}'.format(where, str(ex)))
            for inst in found:
                try:
                    name = _type_name(doc.GetElement(inst.GetTypeId()))
                    own.setdefault(name, []).append(inst.GetTotalTransform())
                except Exception:
                    continue
            self.trace.append('"{0}": {1} link instance(s) of its own'.format(where, len(found)))
        self._own[parent_type_id] = own
        return own

    def parent_of(self, link):
        """
        (parent _HostLink, the nested link's transform inside it), or (None, None)
        when no instance of the parent link accounts for the nested placement.
        """
        if link.id in self._parent:
            return self._parent[link.id]

        parents = self._by_type.get(link.parent_type_id, ())
        wanted = self._own_links(link.parent_type_id).get(link.type_name, ()) if parents else ()

        hits = []
        for p in parents:
            if not wanted or p.total is None:
                continue
            try:
                if p.id not in self._inverse:
                    self._inverse[p.id] = p.total.Inverse
                local = self._inverse[p.id].Multiply(link.total)
            except Exception:
                continue
            for own in wanted:
                if _same_frame(local, own):
                    hits.append((p, own))
                    break

        if hits:
            result = hits[0]
            if len(hits) > 1:
                self._ambiguous += 1
            else:
                self._matched += 1
        else:
            result = (None, None)
            self._unmatched += 1
        self._parent[link.id] = result
        return result

    def ancestry(self, link, depth=0):
        """
        ([display names, host-most first, ending with `link`], root link).

        The root is the top-level link the chain starts from; None when a
        parent on the way could not be identified (the chain then starts at the
        parent's link type name).
        """
        if link.id in self._ancestry:
            return self._ancestry[link.id]

        if not link.nested:
            result = ([link.label], link)
        else:
            parent, local = self.parent_of(link) if depth < 16 else (None, None)
            if parent is None:
                siblings = self._by_type.get(link.parent_type_id, ())
                start = siblings[0].type_name if siblings else '(parent link)'
                result = ([start, link.label], None)
            else:
                labels, root = self.ancestry(parent, depth + 1)
                result = (labels + [link.label], root)
        self._ancestry[link.id] = result
        return result

    def hops(self, link, depth=0):
        """NestedHop per link from the host down to `link`; () when a parent is unknown."""
        if link.id in self._hops:
            return self._hops[link.id]

        if not link.nested:
            result = (NestedHop(link.label, link.total, self.host_doc, link.doc,
                                (0, link.type_id)),)
        else:
            parent, local = self.parent_of(link) if depth < 16 else (None, None)
            above = self.hops(parent, depth + 1) if parent is not None else ()
            if above:
                result = above + (NestedHop(link.label, local, parent.doc, link.doc,
                                            (parent.type_id, link.type_id)),)
            else:
                result = ()
        self._hops[link.id] = result
        return result

    def placements(self):
        out = []
        for link in self.links:
            if not link.nested:
                continue
            parent, local = self.parent_of(link)
            labels, root = self.ancestry(link)
            out.append(NestedPlacement(
                link.id, link.type_name, 'file:' + link.type_name.lower(), link.label,
                ' > '.join(labels[:-1]), labels[0], link.total,
                parent.total if parent is not None else None, local,
                link.doc, self.hops(link)))

        self.trace.append(
            'nested placements: {0} matched to a parent instance, {1} ambiguous, '
            '{2} unmatched'.format(self._matched, self._ambiguous, self._unmatched))
        return out


def collect_nested_placements(host_doc, trace=None):
    """
    Every link attached INSIDE a loaded top-level link of host_doc, read from the
    host's own link instances (see the section comment above).

    Returns (placements, notes):
        placements -- [NestedPlacement, ...], sorted by type name, parent, name
        notes      -- [(kind, message), ...] for anything that makes the list
                      possibly incomplete or its sites unreadable. kind is
                      'unloaded' or 'unreadable'.

    trace -- optional list; a few lines saying how many links were read and how
             the nested ones were matched to their parents. It explains an empty
             result.

    A top-level link that is not loaded is reported -- whatever it contains is
    invisible, so a caller that treats this list as complete must treat any
    note as "possibly incomplete".

    Purely a read. Nothing in any document is modified.
    """
    reader = _NestedReader(host_doc)
    reader.read()
    placements = reader.placements()

    placements.sort(
        key=lambda p: ((p.type_name or '').lower(), (p.via or '').lower(),
                       (p.display_name or '').lower())
    )
    if trace is not None:
        trace.extend(reader.trace)
    return (placements, reader.notes)


class LoggingFailuresPreprocessor(IFailuresPreprocessor):
    """
    Records every failure Revit raises during a transaction and otherwise lets
    Revit handle it normally.

    Deliberately does NOT delete warnings and does NOT auto-resolve errors. The
    preprocessors this replaces did both, which swallowed Revit's own "the
    coordinate system of the linked file will be changed" guard-rail -- so
    shared sites were rewritten inside linked files with nobody being asked.
    """

    def __init__(self, output=None):
        self.messages = []
        self._output = output

    def PreprocessFailures(self, fa):  # noqa: N802
        try:
            for msg in list(fa.GetFailureMessages()):
                try:
                    text = msg.GetDescriptionText() or '(no description)'
                except Exception:
                    text = '(description unavailable)'
                try:
                    sev = str(msg.GetSeverity())
                except Exception:
                    sev = '?'
                entry = '[{0}] {1}'.format(sev, text)
                self.messages.append(entry)
                if self._output is not None:
                    self._output.print_md(
                        '&nbsp;&nbsp;&nbsp;[REVIT] {0}'.format(entry)
                    )
        except Exception:
            pass
        return FailureProcessingResult.Continue
