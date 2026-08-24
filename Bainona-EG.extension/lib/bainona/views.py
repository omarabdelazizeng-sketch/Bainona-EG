# -*- coding: utf-8 -*-
# bainona/views.py  --  View, level, template, scope-box, and plan-type utilities.
# Moved from oa_utils.py. Import from here in new tools.

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    FilteredElementCollector,
    Level,
    View,
    ViewFamily,
    ViewFamilyType,
    ViewType,
)


def get_all_views(doc):
    """
    Returns a list of all non-template, displayable View elements in the model.
    Excludes ViewType.Undefined (internal Revit views not shown in the UI).
    """
    collector = FilteredElementCollector(doc).OfClass(View)
    result = []
    for v in collector:
        if v.IsTemplate:
            continue
        if v.ViewType == ViewType.Undefined:
            continue
        result.append(v)
    return result


def get_placeable_views(doc):
    """
    Returns the list of views that can still be dropped onto a new sheet:
    non-template, non-Undefined, and NOT already placed on a sheet.

    "Already placed" is detected via the VIEWPORT_SHEET_NUMBER parameter -- a
    view that sits on a sheet reports that sheet's number there; an unplaced
    view reports an empty string. Sheets themselves (ViewType.DrawingSheet) are
    excluded. Legends are intentionally kept even when placed, since the same
    legend can be reused on many sheets.
    """
    result = []
    for v in get_all_views(doc):
        if v.ViewType in (ViewType.DrawingSheet, ViewType.SystemBrowser,
                           ViewType.ProjectBrowser, ViewType.Internal):
            continue
        if v.ViewType == ViewType.Legend:
            result.append(v)
            continue
        try:
            param = v.get_Parameter(BuiltInParameter.VIEWPORT_SHEET_NUMBER)
            placed = bool(param and param.AsString())
        except Exception:
            placed = False
        if not placed:
            result.append(v)
    return result


def get_view_templates(doc):
    """
    Returns a dict { template_name: ElementId } for every view template
    in the model.
    """
    collector = FilteredElementCollector(doc).OfClass(View)
    return {v.Name: v.Id for v in collector if v.IsTemplate}


def get_scope_boxes(doc, output):
    """
    Returns a dict { name: ElementId } for every Scope Box in the model.
    Returns an empty dict if none exist or the collector fails.
    """
    try:
        collector = FilteredElementCollector(doc).OfCategory(
            BuiltInCategory.OST_VolumeOfInterest)
        return {sb.Name: sb.Id for sb in collector if sb.Name}
    except Exception as ex:
        output.print_md('&nbsp;&nbsp;&nbsp;[WARN] Could not read scope boxes: {0}'.format(str(ex)))
        return {}


def get_scope_box_elements(doc):
    """
    Returns a list of every Scope Box Element in the model, sorted by name.

    get_scope_boxes() returns { name: ElementId } and so silently collapses
    duplicate names -- the wrong shape for any tool where a name collision is
    the thing being reasoned about. This returns the elements themselves so
    callers can read geometry and detect duplicates.
    Returns an empty list if none exist or the collector fails.
    """
    try:
        collector = FilteredElementCollector(doc).OfCategory(
            BuiltInCategory.OST_VolumeOfInterest).WhereElementIsNotElementType()
        boxes = [sb for sb in collector if sb is not None]
    except Exception:
        return []

    boxes.sort(key=lambda sb: (get_element_name(sb) or '').lower())
    return boxes


def get_element_name(elem):
    """
    Safe Element.Name read. Returns '' when the property throws (some Revit
    element types raise rather than returning None).
    """
    try:
        return elem.Name or ''
    except Exception:
        return ''


def make_unique_view_name(doc, desired_name):
    """
    Returns desired_name if no view already uses it.
    Otherwise appends (2), (3), ... until a free name is found.
    Works for both views and view templates.
    """
    existing  = set()
    collector = FilteredElementCollector(doc).OfClass(View)
    for v in collector:
        try:
            existing.add(v.Name)
        except Exception:
            pass
    if desired_name not in existing:
        return desired_name
    counter = 2
    while True:
        candidate = '{0} ({1})'.format(desired_name, counter)
        if candidate not in existing:
            return candidate
        counter += 1


def get_all_levels(doc):
    """
    Returns a list of all Level elements in the model sorted by elevation
    (lowest first).
    """
    levels = FilteredElementCollector(doc).OfClass(Level).ToElements()
    return sorted(levels, key=lambda lv: lv.Elevation)


def get_plan_view_types(doc):
    """
    Returns a dict { ViewFamily: ViewFamilyType } with the first available
    ViewFamilyType for each of the three plan families:
      ViewFamily.FloorPlan, ViewFamily.CeilingPlan, ViewFamily.StructuralPlan.
    Only includes families present in the model.
    """
    targets = [ViewFamily.FloorPlan, ViewFamily.CeilingPlan, ViewFamily.StructuralPlan]
    result  = {}
    for vft in FilteredElementCollector(doc).OfClass(ViewFamilyType):
        if vft.ViewFamily in targets and vft.ViewFamily not in result:
            result[vft.ViewFamily] = vft
        if len(result) == len(targets):
            break
    return result
