# -*- coding: utf-8 -*-
"""Mapping between IFC GlobalIds and Revit elements.

Maps Revit elements back from IFC GlobalIds using:
1. Primary: Built-in parameter IFC_GUID (get_Parameter(BuiltInParameter.IFC_GUID)),
   populated by Revit when 'Store the IFC GUID' is enabled.
2. Secondary: ExportUtils.GetExportId(doc, element.Id) converted via bainona.ifc_guid
   (standard buildingSMART base64 algorithm). This matches how the Autodesk Revit IFC
   exporter derives GlobalIds when no IFC_GUID parameter value is stored.

Note:
Type objects (IfcTypeProduct), spatial structure containers (IfcProject, IfcSite,
IfcBuilding, IfcBuildingStorey), and certain aggregated entities (e.g. curtain wall panels
or stair sub-components derived via custom exporter rules) use alternate GUID derivations
and will be reported as 'not found'.

Scope:
Built over FilteredElementCollector(doc).WhereElementIsNotElementType() across the whole model.
Why whole model:
- IFC exports may be exported from whole model or from specific 3D views.
- Failures can occur on elements outside the currently active view's crop, visibility, or phase.
- FilteredElementCollector over the whole model without element types is fast (<100ms) and
  ensures that all valid physical/spatial model elements are discoverable.

Imports cleanly in both IronPython 2.7 (inside Revit) and CPython 3 (unit tests).
"""
from __future__ import print_function

from bainona.ids import id_int
from bainona.ifc_guid import guid_to_ifc, is_valid_ifc_guid

try:
    from Autodesk.Revit.DB import (
        FilteredElementCollector,
        BuiltInParameter,
        ExportUtils,
    )
except ImportError:
    # CPython unit test mock fallback
    FilteredElementCollector = None
    BuiltInParameter = None
    ExportUtils = None


def build_ifc_element_map(doc):
    """Build a dictionary mapping IFC GlobalId (22 chars) -> Revit element integer ID.

    Parameters:
        doc: Autodesk.Revit.DB.Document

    Returns:
        dict: {ifc_global_id (str): element_id (int)}
    """
    if doc is None or FilteredElementCollector is None:
        return {}

    elem_map = {}
    collector = FilteredElementCollector(doc).WhereElementIsNotElementType()

    for elem in collector:
        try:
            eid = id_int(elem.Id)
        except Exception:
            continue

        # 1. Primary: IFC_GUID built-in parameter
        try:
            param = elem.get_Parameter(BuiltInParameter.IFC_GUID)
            if param is not None and param.HasValue:
                val = param.AsString()
                if val:
                    val = val.strip()
                    if is_valid_ifc_guid(val):
                        elem_map[val] = eid
                    elif len(val.replace('-', '')) == 32:
                        try:
                            elem_map[guid_to_ifc(val)] = eid
                        except Exception:
                            pass
        except Exception:
            pass

        # 2. Secondary: ExportUtils.GetExportId(doc, elem.Id)
        try:
            if ExportUtils is not None and hasattr(ExportUtils, 'GetExportId'):
                export_guid = ExportUtils.GetExportId(doc, elem.Id)
                if export_guid is not None:
                    ifc_id = guid_to_ifc(export_guid)
                    if ifc_id and ifc_id not in elem_map:
                        elem_map[ifc_id] = eid
        except Exception:
            pass

    return elem_map


def match_ids_failures(failures, element_map):
    """Annotate a list of IDS failure records with matched Revit element IDs.

    Parameters:
        failures: list of failure dicts (from ids_check run_check result).
                  Each failure has: 'global_id', 'entity_type', 'facet', 'expected', 'actual'.
        element_map: dict of {ifc_global_id: int_element_id}.

    Returns:
        tuple: (annotated_failures, found_count, not_found_count)
    """
    if not isinstance(element_map, dict):
        element_map = {}

    annotated = []
    found_count = 0
    not_found_count = 0

    for fail in (failures or []):
        gid = fail.get('global_id') or ''
        eid = element_map.get(gid)
        is_found = (eid is not None)

        if is_found:
            found_count += 1
            disp = u"Yes (Id: {0})".format(eid)
        else:
            not_found_count += 1
            disp = u"No (not found)"

        item = {
            'specification': fail.get('specification') or u'Specification',
            'facet': fail.get('facet') or u'',
            'expected': fail.get('expected') or u'',
            'actual': fail.get('actual') or u'',
            'global_id': gid,
            'step_id': fail.get('step_id') or u'',
            'entity_type': fail.get('entity_type') or u'',
            'element_id': eid,
            'is_found': is_found,
            'element_display': disp,
            'is_selected': is_found,  # Default ticked if found
        }
        annotated.append(item)

    return annotated, found_count, not_found_count
