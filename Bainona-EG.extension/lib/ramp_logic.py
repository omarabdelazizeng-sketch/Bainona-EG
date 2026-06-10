# -*- coding: utf-8 -*-
import clr
import math

from Autodesk.Revit.DB import (
    FilteredElementCollector,
    FloorType,
    Floor,
    Transaction,
    CurveLoop,
    Line,
    XYZ,
    Transform,
    CurveExtents,
    Curve,
    BuiltInParameter,
    ElementId,
    Point
)
from Autodesk.Revit.UI.Selection import ObjectType, ISelectionFilter
from pyrevit import forms

class LineSelectionFilter(ISelectionFilter):
    def AllowElement(self, elem):
        # Allow lines (Model curves or detail curves)
        if hasattr(elem, "GeometryCurve") and isinstance(elem.GeometryCurve, Curve):
            return True
        return False
        
    def AllowReference(self, ref, pos):
        return True

def get_floor_types(doc):
    types = FilteredElementCollector(doc).OfClass(FloorType).ToElements()
    return sorted(types, key=lambda x: x.Name)

def pick_lines(uidoc):
    doc = uidoc.Document
    try:
        references = uidoc.Selection.PickObjects(ObjectType.Element, LineSelectionFilter(), "Select lines for ramp path")
        lines = []
        for ref in references:
            elem = doc.GetElement(ref)
            if hasattr(elem, "GeometryCurve"):
                lines.append(elem.GeometryCurve)
        return lines
    except Exception as e:
        # User canceled or error
        return []

def sort_curves(curves):
    """
    Sorts a list of connected curves into a continuous path.
    Assumes curves form a single continuous chain.
    """
    if not curves: return []
    if len(curves) == 1: return curves
    
    # Very simple sorting assuming they are mostly connected end-to-end
    # In a robust production script, a proper graph traversal is needed.
    # For now, just try to order them.
    sorted_curves = [curves[0]]
    remaining = curves[1:]
    
    while remaining:
        current_end = sorted_curves[-1].GetEndPoint(1)
        current_start = sorted_curves[0].GetEndPoint(0)
        
        found = False
        for i, c in enumerate(remaining):
            start = c.GetEndPoint(0)
            end = c.GetEndPoint(1)
            
            # Check if it connects to the end
            if start.IsAlmostEqualTo(current_end):
                sorted_curves.append(c)
                remaining.pop(i)
                found = True
                break
            elif end.IsAlmostEqualTo(current_end):
                sorted_curves.append(c.CreateReversed())
                remaining.pop(i)
                found = True
                break
            # Check if it connects to the start
            elif start.IsAlmostEqualTo(current_start):
                sorted_curves.insert(0, c.CreateReversed())
                remaining.pop(i)
                found = True
                break
            elif end.IsAlmostEqualTo(current_start):
                sorted_curves.insert(0, c)
                remaining.pop(i)
                found = True
                break
                
        if not found:
            # Not fully connected? Just append to avoid infinite loop
            sorted_curves.append(remaining.pop(0))
            
    return sorted_curves

def create_ramp(doc, curves, width, start_elev, end_elev, alignment, floor_type_id, level_id):
    """
    alignment: 0 = center, -1 = left, 1 = right
    """
    # 1. Sort curves to form a continuous path
    sorted_curves = sort_curves(curves)
    if not sorted_curves:
        return None, 0.0, "No curves provided."
        
    # Calculate total length for checking
    total_length = sum([c.Length for c in sorted_curves])
    
    # 2. Offset curves to get boundaries
    offset_dist1 = width / 2.0
    offset_dist2 = -width / 2.0
    
    if alignment == -1: # Left Edge
        offset_dist1 = 0
        offset_dist2 = -width
    elif alignment == 1: # Right Edge
        offset_dist1 = width
        offset_dist2 = 0
        
    try:
        left_curves = []
        right_curves = []
        
        # Flatten curves into Z=0 plane for offsetting (assuming they are 2D lines in XY plane)
        flattened_curves = []
        for c in sorted_curves:
            p0 = XYZ(c.GetEndPoint(0).X, c.GetEndPoint(0).Y, 0)
            p1 = XYZ(c.GetEndPoint(1).X, c.GetEndPoint(1).Y, 0)
            flattened_curves.append(Line.CreateBound(p0, p1))
            
        # Create continuous CurveLoops for offset
        path_loop = CurveLoop()
        for c in flattened_curves:
            path_loop.Append(c)
            
        if abs(offset_dist1) < 0.001:
            offset_loop_right = path_loop
        else:
            offset_loop_right = CurveLoop.CreateViaOffset(path_loop, offset_dist1, XYZ.BasisZ)
            
        if abs(offset_dist2) < 0.001:
            offset_loop_left = path_loop
        else:
            offset_loop_left = CurveLoop.CreateViaOffset(path_loop, offset_dist2, XYZ.BasisZ)
        
        right_curves = list(offset_loop_right)
        left_curves = list(offset_loop_left)
        
        # Combine into a single closed boundary for the floor
        boundary_loop = CurveLoop()
        # Add right offset
        for c in right_curves:
            boundary_loop.Append(c)
        # Add closing line at the end
        p_end_right = right_curves[-1].GetEndPoint(1)
        p_end_left = left_curves[-1].GetEndPoint(1)
        boundary_loop.Append(Line.CreateBound(p_end_right, p_end_left))
        # Add left offset (reversed)
        for c in reversed(left_curves):
            boundary_loop.Append(c.CreateReversed())
        # Add closing line at the start
        p_start_left = left_curves[0].GetEndPoint(0)
        p_start_right = right_curves[0].GetEndPoint(0)
        boundary_loop.Append(Line.CreateBound(p_start_left, p_start_right))

    except Exception as e:
        return None, total_length, "Failed to offset curves. Please ensure lines are continuous and form a valid path. Details: " + str(e)
        
    # 3. Create the Floor
    from System.Collections.Generic import List
    loops = List[CurveLoop]()
    loops.Add(boundary_loop)
    
    t = Transaction(doc, "Create Ramp Floor")
    t.Start()
    
    try:
        # Create Floor
        if hasattr(Floor, "Create"): # Revit 2022+
            floor = Floor.Create(doc, loops, floor_type_id, level_id)
        else: # Older Revit
            return None, 0.0, "Revit API version not supported for Floor.Create with CurveLoops."
            
        doc.Regenerate()
        
        # 4. Modify shape
        editor = floor.SlabShapeEditor
        if editor:
            editor.Enable()
            
            # Modify all vertices to create a smooth slope
            # We need to project each vertex onto the flattened_curves path to find its distance from the start
            
            for vertex in editor.SlabShapeVertices:
                pos = vertex.Position
                pos_2d = XYZ(pos.X, pos.Y, 0)
                
                # Find length along path to the projected point
                length_to_point = 0.0
                accumulated_length = 0.0
                min_dist = float('inf')
                best_length = 0.0
                
                for c in flattened_curves:
                    res = c.Project(pos_2d)
                    if res:
                        # Distance from vertex to curve
                        dist = res.Distance
                        if dist < min_dist:
                            min_dist = dist
                            # Calculate length along this curve up to the projected point
                            # Approximation for lines/arcs
                            p_on_curve = res.XYZPoint
                            # We can split the curve to get the exact length
                            try:
                                param = res.Parameter
                                # Revit 2022+ might not allow splitting by parameter easily without Curve.Clone, 
                                # but we can approximate for most curves by distance to start point
                                # A better way for curves is to evaluate parameter:
                                # But we'll use a simple approximation for now: distance from curve start
                                p_start = c.GetEndPoint(0)
                                partial_len = p_start.DistanceTo(p_on_curve)
                                best_length = accumulated_length + partial_len
                            except Exception:
                                best_length = accumulated_length
                    accumulated_length += c.Length
                    
                # Interpolate elevation
                if total_length > 0:
                    ratio = best_length / total_length
                    # Clamp ratio
                    ratio = max(0.0, min(1.0, ratio))
                    new_elev = start_elev + (end_elev - start_elev) * ratio
                    editor.ModifySubElement(vertex, new_elev)
                        
        t.Commit()
        return floor, total_length, "Success"
    except Exception as e:
        if t.HasStarted():
            t.RollBack()
        return None, total_length, str(e)
