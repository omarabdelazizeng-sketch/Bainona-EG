# -*- coding: utf-8 -*-
"""Revit API collector for Family Health audit.

Reads families, types, instance counts (in one pass), parameters, and hosting.
Compatible with IronPython 2.7 in Revit and safe for offline import under CPython.
Read-only: never modifies the Revit document.
"""

from __future__ import print_function

try:
    text_type = unicode
except NameError:
    text_type = str

from bainona.ids import id_int
from bainona.family_health_logic import make_family_health_row, is_purge_candidate


def _unused_element_ids(doc):
    """One read-only Revit 2024+ purge query; None means unknown, not unused.

    Document.GetUnusedElements(ISet<ElementId>) -> ISet<ElementId>.
    An empty category set covers the whole document (Autodesk API reference):
    https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/dcb1f497-dfa6-bb3a-b9dd-f9a580f990f2.htm
    """
    try:
        get_unused = getattr(doc, 'GetUnusedElements', None)
        if get_unused is None:
            return None
        from System.Collections.Generic import HashSet
        from Autodesk.Revit.DB import ElementId
        return set(id_int(eid) for eid in get_unused(HashSet[ElementId]()))
    except Exception:
        # Only this optional query falls back. Instance/family collection errors
        # below must still surface instead of yielding false zero-instance rows.
        return None


def collect_project_families_health(doc):
    """Collect all families in the project and calculate health metrics.

    Uses a single pass over FilteredElementCollector(doc).OfClass(FamilyInstance)
    to count instances per symbol, guaranteeing O(N_instances + N_families) performance.

    Returns
    -------
    list of dict
        Family health row models ready for evaluate_families_health.
    """
    if not doc:
        return []

    try:
        from Autodesk.Revit.DB import (
            BuiltInParameter,
            Family,
            FamilyInstance,
            FilteredElementCollector,
        )
    except Exception:
        # Running offline without Revit API
        return []

    # -------------------------------------------------------------------------
    # PASS 1: Count instances in ONE pass over all FamilyInstance elements
    # -------------------------------------------------------------------------
    # No exception swallowing here: a partial count would mark families as
    # unused (purge candidates). Let a failure reach the caller instead.
    instance_counts = {}
    for fi in FilteredElementCollector(doc).OfClass(FamilyInstance):
        sym_id = id_int(fi.GetTypeId())
        instance_counts[sym_id] = instance_counts.get(sym_id, 0) + 1

    # -------------------------------------------------------------------------
    # PASS 2: Collect all Family elements in the document
    # -------------------------------------------------------------------------
    unused_ids = _unused_element_ids(doc)
    families = []
    skipped = []
    try:
        fam_collector = FilteredElementCollector(doc).OfClass(Family)
        for fam in fam_collector:
            try:
                fam_id = id_int(fam.Id)
                name = fam.Name
                cat_name = fam.FamilyCategory.Name if fam.FamilyCategory else u'(root)'
                is_in_place = bool(fam.IsInPlace)
                is_editable = bool(fam.IsEditable)

                # Collect types via GetFamilySymbolIds()
                sym_ids = list(fam.GetFamilySymbolIds())
                type_count = len(sym_ids)
                unused_types = 0
                fam_instances = 0
                type_names = []

                for s_id in sym_ids:
                    s_id_int = id_int(s_id)
                    cnt = instance_counts.get(s_id_int, 0)
                    fam_instances += cnt
                    if cnt == 0:
                        unused_types += 1

                    try:
                        sym_elem = doc.GetElement(s_id)
                        if sym_elem and sym_elem.Name:
                            type_names.append(sym_elem.Name)
                    except Exception:
                        pass

                # FAMILY_SHARED via get_Parameter (never LookupParameter)
                is_shared = False
                try:
                    param = fam.get_Parameter(BuiltInParameter.FAMILY_SHARED)
                    if param and param.HasValue:
                        is_shared = (param.AsInteger() == 1)
                except Exception:
                    is_shared = False

                # host_kind (wall/face/level/none when known)
                host_kind = 'none'
                try:
                    p_host = fam.get_Parameter(BuiltInParameter.FAMILY_HOSTING_BEHAVIOR)
                    if p_host and p_host.HasValue:
                        val = p_host.AsInteger()
                        # 0: None, 1: Wall, 2: Floor, 3: Ceiling, 4: Roof, 5: Face
                        host_map = {0: 'none', 1: 'wall', 2: 'floor', 3: 'ceiling', 4: 'roof', 5: 'face'}
                        host_kind = host_map.get(val, 'none')
                    elif hasattr(fam, 'FamilyPlacementType'):
                        fpt = fam.FamilyPlacementType
                        fpt_str = str(fpt)
                        if 'WorkPlane' in fpt_str:
                            host_kind = 'face'
                        elif 'Level' in fpt_str:
                            host_kind = 'level'
                        elif 'Hosted' in fpt_str:
                            host_kind = 'wall'
                        else:
                            host_kind = 'none'
                except Exception:
                    host_kind = 'none'

                row = make_family_health_row(
                    id=fam_id,
                    name=name,
                    category=cat_name,
                    is_in_place=is_in_place,
                    is_editable=is_editable,
                    type_count=type_count,
                    unused_type_count=unused_types,
                    instance_count=fam_instances,
                    nested_family_count=None,  # Opening each family is too slow
                    is_shared=is_shared,
                    host_kind=host_kind,
                    type_names=type_names,
                    purge_candidate=is_purge_candidate(
                        fam_id, [id_int(sid) for sid in sym_ids], unused_ids),
                )
                families.append(row)
            except Exception:
                skipped.append(fam_id if 'fam_id' in locals() else None)
    except Exception:
        raise
    if skipped:
        # Surface skipped families as a row so the report is never silently short.
        families.append(make_family_health_row(
            id=-1, name=u'({0} families could not be read)'.format(len(skipped)),
            category=u'(unreadable)', is_in_place=False, is_editable=False,
            type_count=0, unused_type_count=0, instance_count=None,
            nested_family_count=None, is_shared=False, host_kind='none', type_names=[]))

    families.sort(key=lambda x: (x.get('category', u'').lower(), x.get('name', u'').lower()))
    return families


def collect_instance_ids_for_families(doc, family_ids):
    """Collect all FamilyInstance ElementIds belonging to the given family IDs.

    Runs in a single collector pass over all instances in the document.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    family_ids : collection of int

    Returns
    -------
    list of Autodesk.Revit.DB.ElementId
    """
    if not doc or not family_ids:
        return []

    try:
        from Autodesk.Revit.DB import FilteredElementCollector, FamilyInstance, Family
    except Exception:
        return []

    target_family_ids = set(int(fid) for fid in family_ids)

    # First, collect symbol IDs belonging to target families
    target_symbol_ids = set()
    try:
        fam_collector = FilteredElementCollector(doc).OfClass(Family)
        for fam in fam_collector:
            if id_int(fam.Id) in target_family_ids:
                for sid in fam.GetFamilySymbolIds():
                    target_symbol_ids.add(id_int(sid))
    except Exception:
        pass

    # Single pass over FamilyInstance
    matched_element_ids = []
    try:
        fi_collector = FilteredElementCollector(doc).OfClass(FamilyInstance)
        for fi in fi_collector:
            try:
                sym_id = id_int(fi.GetTypeId())
                if sym_id in target_symbol_ids:
                    matched_element_ids.append(fi.Id)
            except Exception:
                pass
    except Exception:
        pass

    return matched_element_ids
