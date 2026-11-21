# -*- coding: utf-8 -*-
__title__ = '3D Ruler'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Date    = 22.11.2026

Measure true 3D distance between two picked points in any view (3D, plan, section).
Inspect dX, dY, dZ, horizontal distance, slope percentage and angle, and coordinates in Internal, Project, or Shared systems.
Works on host and linked elements. Optionally draw a 3D model curve between the points.

How-To:
1. Click 'Measure' to pick two points on host or linked elements in any view.
2. Inspect 3D distance, deltas (dX, dY, dZ), horizontal distance, slope, and coordinates.
3. Change units (mm, cm, m, ft, ft-in) or coordinate system (Internal, Project, Shared).
4. Click 'Copy' to copy measurement details to the clipboard.
5. Optionally click 'Draw line' to generate a 3D model curve between the picked points.

Last Updates:
- [22.11.2026] pending test -- First build: 3D Ruler true distance between picked points, host or linked
"""

from Autodesk.Revit.DB import (
    BuiltInCategory,
    FilteredElementCollector,
    Line,
    Plane,
    SketchPlane,
    Transaction,
    XYZ,
)
from Autodesk.Revit.UI.Selection import ObjectType
from Autodesk.Revit.Exceptions import OperationCanceledException

from bainona.transactions import commit, safe_rollback, CommitFailed
from bainona.ids import id_int
from bainona.links import project_location_transform
from bainona import ruler_logic as RL

from ruler_window import RulerWindow


def get_project_base_point(doc):
    """Retrieve the internal coordinates (bx, by, bz) of the Project Base Point."""
    try:
        col = FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_ProjectBasePoint)
        bp = col.FirstElement()
        if bp is not None:
            if hasattr(bp, 'Position'):
                return (bp.Position.X, bp.Position.Y, bp.Position.Z)
            # Fallback to bounding box or origin
            bbox = bp.get_BoundingBox(None)
            if bbox is not None:
                min_pt = bbox.Min
                return (min_pt.X, min_pt.Y, min_pt.Z)
    except Exception:
        pass
    return (0.0, 0.0, 0.0)


def resolve_pick_point(doc, ref, is_linked):
    """Extract host internal coordinates from a picked Reference.

    Coordinate Space for Linked References:
    ---------------------------------------
    In the Revit API, Reference.GlobalPoint on a Reference returned by
    PickObject(ObjectType.LinkedElement) or PickObject(ObjectType.PointOnElement)
    is ALREADY in the active host document's world coordinates (the raycast
    hit occurs directly in the host view coordinate space).

    If geometry elements were queried from the linked element inside the linked
    document's local space, link_instance.GetTotalTransform().OfPoint() would
    be required. For ref.GlobalPoint, the point is already located on the link
    geometry in host space. Applying GetTotalTransform() again would
    double-transform the coordinates if the link instance has a translation
    or rotation. Therefore, ref.GlobalPoint is used directly in host coordinates.
    """
    if ref is None:
        return None
    try:
        pt = ref.GlobalPoint
        if pt is not None:
            return (pt.X, pt.Y, pt.Z)
    except Exception:
        pass
    return None


def pick_two_points(uidoc, doc, pick_mode):
    """Prompt the user to pick two points in the active view outside any window.

    Returns (p1_tuple, p2_tuple, canceled_bool); on a pick error (not a cancel)
    returns (None, error_text, False).
    """
    is_linked = (pick_mode == 'linked')
    obj_type = ObjectType.LinkedElement if is_linked else ObjectType.PointOnElement

    # Pick first point
    try:
        ref1 = uidoc.Selection.PickObject(
            obj_type,
            "3D Ruler: Pick first point on {0} element (Esc to cancel)".format(
                "linked" if is_linked else "host"))
    except OperationCanceledException:
        return (None, None, True)
    except Exception as ex:
        # Not a cancel (e.g. picking not allowed in this view): report it.
        return (None, str(ex), False)

    p1 = resolve_pick_point(doc, ref1, is_linked)
    if p1 is None:
        return (None, None, False)

    # Pick second point
    try:
        ref2 = uidoc.Selection.PickObject(
            obj_type,
            "3D Ruler: Pick second point on {0} element (Esc to cancel)".format(
                "linked" if is_linked else "host"))
    except OperationCanceledException:
        return (None, None, True)
    except Exception as ex:
        # Not a cancel (e.g. picking not allowed in this view): report it.
        return (None, str(ex), False)

    p2 = resolve_pick_point(doc, ref2, is_linked)
    if p2 is None:
        return (None, None, False)

    return (p1, p2, False)


def draw_line(doc, p1_xyz, p2_xyz):
    """Create a 3D model curve between p1 and p2.

    Returns (success_bool, message_str).
    """
    length = p1_xyz.DistanceTo(p2_xyz)
    short_tol = doc.Application.ShortCurveTolerance
    if length < short_tol:
        return (False, "Line length ({0:.5f} ft) is below Revit tolerance ({1:.5f} ft). Skipped.".format(
            length, short_tol))

    v = p2_xyz - p1_xyz
    # A line is vertical when horizontal component is negligible
    is_vertical = (abs(v.X) < 1e-9 and abs(v.Y) < 1e-9)
    if is_vertical:
        p3 = p1_xyz + XYZ.BasisX
    else:
        p3 = p1_xyz + XYZ.BasisZ

    t = Transaction(doc, '3D Ruler: draw line')
    try:
        t.Start()
        plane = Plane.CreateByThreePoints(p1_xyz, p2_xyz, p3)
        sketch_plane = SketchPlane.Create(doc, plane)
        geom_line = Line.CreateBound(p1_xyz, p2_xyz)
        model_curve = doc.Create.NewModelCurve(geom_line, sketch_plane)
        commit(t)
        eid = id_int(model_curve.Id)
        return (True, "Created Model Curve (Element ID: {0})".format(eid))
    except CommitFailed as cf:
        safe_rollback(t)
        return (False, "Transaction commit failed: {0}".format(cf))
    except Exception as ex:
        safe_rollback(t)
        return (False, "Failed to create line: {0}".format(ex))


def main():
    uidoc = __revit__.ActiveUIDocument  # noqa: F821
    doc = uidoc.Document

    pbp = get_project_base_point(doc)
    shared_tf = None
    try:
        if doc.ActiveProjectLocation is not None:
            shared_tf = project_location_transform(doc.ActiveProjectLocation)
    except Exception:
        shared_tf = None

    def to_shared(pt):
        if shared_tf is not None:
            p = XYZ(float(pt[0]), float(pt[1]), float(pt[2]))
            res = shared_tf.OfPoint(p)
            return (res.X, res.Y, res.Z)
        return pt

    state = RL.load_settings()
    history = RL.SessionHistory()
    current_measurement = None
    status_msg = "Ready. Click 'Measure' to pick two points."

    # Modal dialog and picking loop
    while True:
        window = RulerWindow(
            state=state,
            current_measurement=current_measurement,
            history=history,
            pbp=pbp,
            shared_fn=to_shared,
            status_msg=status_msg
        )
        window.ShowDialog()
        action = window.result_action

        # Update and persist settings
        state.update(window.get_settings())
        RL.save_settings(state)

        if action == 'measure':
            pick_mode = state.get('pick_mode', 'host')
            p1, p2, canceled = pick_two_points(uidoc, doc, pick_mode)
            if canceled:
                status_msg = "Picking cancelled."
            elif p1 is None and isinstance(p2, str):
                status_msg = "Picking failed: {0}".format(p2)
            elif p1 is not None and p2 is not None:
                current_measurement = RL.measure(p1, p2)
                history.add(current_measurement)
                formatted_dist = RL.format_length(
                    current_measurement['total'],
                    unit=state.get('unit', 'mm'),
                    decimals=state.get('decimals', 2))
                status_msg = "Measured: {0}".format(formatted_dist)
            else:
                status_msg = "Could not resolve picked point."
        elif action == 'draw_line':
            if current_measurement is not None:
                p1_xyz = XYZ(current_measurement['p1'][0], current_measurement['p1'][1], current_measurement['p1'][2])
                p2_xyz = XYZ(current_measurement['p2'][0], current_measurement['p2'][1], current_measurement['p2'][2])
                ok, msg = draw_line(doc, p1_xyz, p2_xyz)
                status_msg = msg
            else:
                status_msg = "No measurement available to draw."
        else:
            # User clicked Close, X, or closed the window
            break


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
