# -*- coding: utf-8 -*-
# bainona/links.py  --  Revit link utility functions.
# Moved from oa_utils.py. Import from here in new tools.

from Autodesk.Revit.DB import (
    BuiltInParameter,
    FilteredElementCollector,
    RevitLinkInstance,
    RevitLinkType,
)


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
