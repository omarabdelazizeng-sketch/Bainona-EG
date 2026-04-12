# -*- coding: ascii -*-
# View Manager -- property writers (one function per view property)
# Author: Omar Abdelaziz

from Autodesk.Revit.DB import (
    BuiltInParameter,
    ElementId,
    ViewType,
)
from vm_constants import (
    DETAIL_LEVEL_MAP_INV,
    DISCIPLINE_MAP_INV,
    VISUAL_STYLE_MAP_INV,
    NO_TEMPLATE_LABEL,
    NO_WORKSET_LABEL,
    NO_SCOPE_BOX_LABEL,
)


def write_detail_level(view, level_str):
    """Sets the view's DetailLevel from a display string. Silent on no-match."""
    if level_str in DETAIL_LEVEL_MAP_INV:
        view.DetailLevel = DETAIL_LEVEL_MAP_INV[level_str]


def write_discipline(view, disc_str):
    """Sets the view's Discipline from a display string. Silent on no-match."""
    if disc_str in DISCIPLINE_MAP_INV:
        view.Discipline = DISCIPLINE_MAP_INV[disc_str]


def write_scale(view, scale_str):
    """
    Sets the view's Scale from a '1:N' display string.
    Silently skips if the string cannot be parsed or denominator <= 0.
    """
    try:
        parts = scale_str.split(':')
        if len(parts) == 2:
            denom = int(parts[1].strip())
            if denom > 0:
                view.Scale = denom
    except Exception:
        pass


def write_view_template(view, template_name, template_dict):
    """
    Assigns the named template to the view.
    Passing NO_TEMPLATE_LABEL removes the template (sets InvalidElementId).
    """
    if template_name == NO_TEMPLATE_LABEL:
        view.ViewTemplateId = ElementId.InvalidElementId
        return
    if template_name in template_dict:
        view.ViewTemplateId = template_dict[template_name]


def write_visual_style(view, style_str):
    """Sets the view's DisplayStyle from a display string. Silent on failure."""
    if style_str in VISUAL_STYLE_MAP_INV:
        try:
            view.DisplayStyle = VISUAL_STYLE_MAP_INV[style_str]
        except Exception:
            pass  # some view types do not support DisplayStyle changes


def write_workset(view, workset_name, workset_dict):
    """
    Moves the view to a different workset via ELEM_PARTITION_PARAM.
    Silently skips if the parameter is read-only or workset not found.
    """
    if workset_name == NO_WORKSET_LABEL:
        return
    if workset_name not in workset_dict:
        return
    try:
        param = view.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
        if param and not param.IsReadOnly:
            ws_id = workset_dict[workset_name]
            param.Set(ws_id.IntegerValue)
    except Exception:
        pass


def write_title_on_sheet(view, title):
    """Sets the 'Title on Sheet' parameter. Silently skips if read-only."""
    try:
        param = view.LookupParameter('Title on Sheet')
        if param and not param.IsReadOnly:
            param.Set(title)
    except Exception:
        pass


def write_crop_view(view, yn_str):
    """Sets CropBoxActive from a 'Yes'/'No' string. Silently skips unsupported views."""
    try:
        view.CropBoxActive = (yn_str == 'Yes')
    except Exception:
        pass


def write_crop_visible(view, yn_str):
    """Sets CropBoxVisible from a 'Yes'/'No' string. Silently skips unsupported views."""
    try:
        view.CropBoxVisible = (yn_str == 'Yes')
    except Exception:
        pass


def write_section_box(view, yn_str):
    """Sets IsSectionBoxActive on 3D views only from a 'Yes'/'No' string."""
    try:
        if view.ViewType == ViewType.ThreeD:
            view.IsSectionBoxActive = (yn_str == 'Yes')
    except Exception:
        pass


def write_annotation_crop(view, yn_str):
    """Sets Annotation Crop from a 'Yes'/'No' string. Silently skips if read-only."""
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_ANNOTATION_CROP_ACTIVE)
        if param and not param.IsReadOnly:
            param.Set(1 if yn_str == 'Yes' else 0)
    except Exception:
        pass


def write_far_clipping(view, yn_str):
    """Sets the Far Clipping Active state from a 'Yes'/'No' string. Silently skips if read-only."""
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_BOUND_ACTIVE_FAR)
        if param and not param.IsReadOnly:
            param.Set(1 if yn_str == 'Yes' else 0)
    except Exception:
        pass


def write_scope_box(view, scope_box_name, scope_box_dict):
    """
    Assigns the named Scope Box to the view via VIEWER_VOLUME_OF_INTEREST_CROP.
    Passing NO_SCOPE_BOX_LABEL removes the scope box (sets InvalidElementId).
    Silently skips if parameter is read-only or scope box not found.
    """
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
        if param is None or param.IsReadOnly:
            return
        if scope_box_name == NO_SCOPE_BOX_LABEL:
            param.Set(ElementId.InvalidElementId)
        elif scope_box_name in scope_box_dict:
            param.Set(scope_box_dict[scope_box_name])
    except Exception:
        pass


def write_far_clipping(view, yn_str):
    """Sets Far Clipping Active from a 'Yes'/'No' string. Silently skips if read-only."""
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_BOUND_ACTIVE_FAR)
        if param and not param.IsReadOnly:
            param.Set(1 if yn_str == 'Yes' else 0)
    except Exception:
        pass


def apply_row_to_view(view, data_row, template_dict, workset_dict, scope_box_dict):
    """
    Master writer -- applies every editable DataTable column value to the view.
    Must be called inside an open Transaction.
    Each individual write_* function handles its own errors silently.
    """
    write_detail_level(view,    str(data_row['DetailLevelStr']))
    write_discipline(view,      str(data_row['DisciplineStr']))
    write_scale(view,           str(data_row['ScaleStr']))
    write_view_template(view,   str(data_row['ViewTemplateName']), template_dict)
    write_visual_style(view,    str(data_row['VisualStyleStr']))
    write_workset(view,         str(data_row['WorksetName']), workset_dict)
    write_title_on_sheet(view,  str(data_row['TitleOnSheet']))
    write_annotation_crop(view, str(data_row['AnnotationCrop']))
    write_crop_view(view,       str(data_row['CropView']))
    write_crop_visible(view,    str(data_row['CropVisible']))
    write_section_box(view,     str(data_row['SectionBox']))
    write_scope_box(view,       str(data_row['ScopeBoxName']), scope_box_dict)
    write_far_clipping(view,    str(data_row['FarClipping']))
