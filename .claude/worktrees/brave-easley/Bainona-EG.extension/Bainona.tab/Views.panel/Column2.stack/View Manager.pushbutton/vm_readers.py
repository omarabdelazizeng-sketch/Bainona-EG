# -*- coding: ascii -*-
# View Manager -- property readers (one function per view property)
# Author: Omar Abdelaziz

from Autodesk.Revit.DB import (
    BuiltInParameter,
    ElementId,
    ViewType,
    WorksetId,
)
from vm_constants import (
    DETAIL_LEVEL_MAP,
    DISCIPLINE_MAP,
    VISUAL_STYLE_MAP,
    VIEW_TYPE_LABELS,
    NO_TEMPLATE_LABEL,
    NO_WORKSET_LABEL,
    NO_SCOPE_BOX_LABEL,
    NO_LEVEL_LABEL,
)


def read_view_type_label(view):
    """Returns a human-readable label for the view type."""
    key = str(view.ViewType)
    return VIEW_TYPE_LABELS.get(key, key)


def read_detail_level(view):
    """Returns the display string for the view's DetailLevel enum."""
    try:
        return DETAIL_LEVEL_MAP.get(view.DetailLevel, 'Medium')
    except Exception:
        return 'Medium'


def read_discipline(view):
    """Returns the display string for the view's Discipline enum."""
    try:
        return DISCIPLINE_MAP.get(view.Discipline, 'Coordination')
    except Exception:
        return 'Coordination'


def read_scale(view):
    """Returns the view scale as a '1:N' string, or '1:100' on failure."""
    try:
        s = view.Scale
        if s and s > 0:
            return '1:{0}'.format(s)
    except Exception:
        pass
    return '1:100'


def read_view_template_name(view):
    """Returns the name of the applied view template, or NO_TEMPLATE_LABEL."""
    try:
        tid = view.ViewTemplateId
        if tid == ElementId.InvalidElementId:
            return NO_TEMPLATE_LABEL
        tmpl = view.Document.GetElement(tid)
        if tmpl:
            return tmpl.Name
    except Exception:
        pass
    return NO_TEMPLATE_LABEL


def read_visual_style(view):
    """
    Returns the display string for the view's DisplayStyle enum.
    Falls back to the first available style if the value is not in the map.
    """
    try:
        label = VISUAL_STYLE_MAP.get(view.DisplayStyle)
        if label:
            return label
        if VISUAL_STYLE_MAP:
            return list(VISUAL_STYLE_MAP.values())[0]
    except Exception:
        pass
    return 'Wireframe'


def read_workset_name(view):
    """Returns the name of the workset the view belongs to, or NO_WORKSET_LABEL."""
    try:
        param = view.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
        if param:
            wid_int  = param.AsInteger()
            ws_table = view.Document.GetWorksetTable()
            ws       = ws_table.GetWorkset(WorksetId(wid_int))
            return ws.Name
    except Exception:
        pass
    return NO_WORKSET_LABEL


def read_title_on_sheet(view):
    """Returns the 'Title on Sheet' parameter value, or empty string."""
    try:
        param = view.LookupParameter('Title on Sheet')
        if param:
            val = param.AsString()
            return val if val is not None else ''
    except Exception:
        pass
    return ''


def read_associated_level(view):
    """Returns the associated level name for plan/section views, or NO_LEVEL_LABEL."""
    try:
        param = view.get_Parameter(BuiltInParameter.PLAN_VIEW_LEVEL)
        if param:
            val = param.AsString()
            return val if val else NO_LEVEL_LABEL
    except Exception:
        pass
    return NO_LEVEL_LABEL


def read_crop_view(view):
    """Returns 'Yes' if Crop View is active, else 'No'."""
    try:
        return 'Yes' if view.CropBoxActive else 'No'
    except Exception:
        return 'No'


def read_crop_visible(view):
    """Returns 'Yes' if Crop Region is visible, else 'No'."""
    try:
        return 'Yes' if view.CropBoxVisible else 'No'
    except Exception:
        return 'No'


def read_section_box(view):
    """Returns 'Yes' if Section Box is active on 3D views, else 'No'."""
    try:
        if view.ViewType == ViewType.ThreeD:
            return 'Yes' if view.IsSectionBoxActive else 'No'
    except Exception:
        pass
    return 'No'


def read_annotation_crop(view):
    """Returns 'Yes' if Annotation Crop is enabled, else 'No'."""
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_ANNOTATION_CROP_ACTIVE)
        if param:
            return 'Yes' if param.AsInteger() == 1 else 'No'
    except Exception:
        pass
    return 'No'


def read_scope_box_name(view):
    """Returns the name of the applied Scope Box, or NO_SCOPE_BOX_LABEL if none."""
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
        if param:
            sb_id = param.AsElementId()
            if sb_id and sb_id != ElementId.InvalidElementId:
                sb_elem = view.Document.GetElement(sb_id)
                if sb_elem:
                    return sb_elem.Name
    except Exception:
        pass
    return NO_SCOPE_BOX_LABEL


def read_far_clipping(view):
    """Returns 'Yes' if Far Clipping is active on the view, else 'No'."""
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_BOUND_ACTIVE_FAR)
        if param:
            return 'Yes' if param.AsInteger() == 1 else 'No'
    except Exception:
        pass
    return 'No'


def read_author(view):
    """
    Returns the Author parameter value, or em-dash if unavailable.
    Uses LookupParameter('Author') -- present on most view types.
    """
    try:
        param = view.LookupParameter('Author')
        if param:
            val = param.AsString()
            return val if val else u'\u2014'
    except Exception:
        pass
    return u'\u2014'


def read_edited_by(view):
    """
    Returns the Edited By parameter value (worksharing only), or em-dash.
    Uses BuiltInParameter.EDITED_BY -- blank in non-workshared models.
    """
    try:
        param = view.get_Parameter(BuiltInParameter.EDITED_BY)
        if param:
            val = param.AsString()
            return val if val else u'\u2014'
    except Exception:
        pass
    return u'\u2014'
