# -*- coding: utf-8 -*-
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
    NO_SCOPE_BOX_LABEL,
)


def write_detail_level(view, level_str):
    """
    Sets the view's DetailLevel from a display string. Silent on no-match.
    Some view types (Sheets, Schedules, Legends) do not support DetailLevel
    and raise on the setter -- caught here so it doesn't abort the rest of
    apply_row_to_view for that row.
    """
    if not level_str:
        return
    if level_str in DETAIL_LEVEL_MAP_INV:
        try:
            view.DetailLevel = DETAIL_LEVEL_MAP_INV[level_str]
        except Exception as ex:
            return 'Detail Level: {0}'.format(str(ex))


def write_discipline(view, disc_str):
    """
    Sets the view's Discipline from a display string. Silent on no-match.
    Some view types (Sheets, Schedules, Legends) do not support Discipline
    and raise on the setter -- caught here so it doesn't abort the rest of
    apply_row_to_view for that row.
    """
    if not disc_str:
        return
    if disc_str in DISCIPLINE_MAP_INV:
        try:
            view.Discipline = DISCIPLINE_MAP_INV[disc_str]
        except Exception as ex:
            return 'Discipline: {0}'.format(str(ex))


def write_scale(view, scale_str):
    """
    Sets the view's Scale from a '1:N' display string.
    Silently skips if the string cannot be parsed or denominator <= 0.
    """
    if not scale_str:
        return
    try:
        parts = scale_str.split(':')
        if len(parts) == 2:
            denom = int(parts[1].strip())
            if denom > 0:
                view.Scale = denom
    except Exception as ex:
        return 'Scale: {0}'.format(str(ex))


def write_view_template(view, template_name, template_dict):
    """
    Assigns the named template to the view.
    Passing NO_TEMPLATE_LABEL removes the template (sets InvalidElementId).
    """
    if not template_name:
        return
    try:
        if template_name == NO_TEMPLATE_LABEL:
            view.ViewTemplateId = ElementId.InvalidElementId
        elif template_name in template_dict:
            template_id = template_dict[template_name]
            if not view.IsValidViewTemplate(template_id):
                return 'View Template: template "{0}" does not fit this view type'.format(template_name)
            view.ViewTemplateId = template_id
    except Exception as ex:
        return 'View Template: {0}'.format(str(ex))


def write_visual_style(view, style_str):
    """Sets the view's DisplayStyle from a display string. Returns a reason on failure."""
    if not style_str:
        return
    if style_str in VISUAL_STYLE_MAP_INV:
        try:
            view.DisplayStyle = VISUAL_STYLE_MAP_INV[style_str]
        except Exception as ex:
            return 'Visual Style: {0}'.format(str(ex))  # some view types do not support DisplayStyle changes


def write_title_on_sheet(view, title):
    """Sets Title on Sheet, including a blank to clear it. Returns a failure reason."""
    try:
        param = view.LookupParameter('Title on Sheet')
        if param and not param.IsReadOnly:
            param.Set(title)
    except Exception as ex:
        return 'Title on Sheet: {0}'.format(str(ex))


def write_crop_view(view, yn_str):
    """Sets CropBoxActive from a 'Yes'/'No' string. Returns a reason on failure."""
    if not yn_str:
        return
    try:
        view.CropBoxActive = (yn_str == 'Yes')
    except Exception as ex:
        return 'Crop View: {0}'.format(str(ex))


def write_crop_visible(view, yn_str):
    """Sets CropBoxVisible from a 'Yes'/'No' string. Returns a reason on failure."""
    if not yn_str:
        return
    try:
        view.CropBoxVisible = (yn_str == 'Yes')
    except Exception as ex:
        return 'Crop Region Visible: {0}'.format(str(ex))


def write_section_box(view, yn_str):
    """Sets IsSectionBoxActive on 3D views only from a 'Yes'/'No' string."""
    if not yn_str:
        return
    try:
        if view.ViewType == ViewType.ThreeD:
            view.IsSectionBoxActive = (yn_str == 'Yes')
    except Exception as ex:
        return 'Section Box: {0}'.format(str(ex))


def write_annotation_crop(view, yn_str):
    """Sets Annotation Crop from a 'Yes'/'No' string. Skips if read-only; returns a reason on failure."""
    if not yn_str:
        return
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_ANNOTATION_CROP_ACTIVE)
        if param and not param.IsReadOnly:
            param.Set(1 if yn_str == 'Yes' else 0)
    except Exception as ex:
        return 'Annotation Crop: {0}'.format(str(ex))


def write_scope_box(view, scope_box_name, scope_box_dict):
    """
    Assigns the named Scope Box to the view via VIEWER_VOLUME_OF_INTEREST_CROP.
    Passing NO_SCOPE_BOX_LABEL removes the scope box (sets InvalidElementId).
    Silently skips if parameter is read-only or scope box not found.
    """
    if not scope_box_name:
        return
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
        if param is None or param.IsReadOnly:
            return
        if scope_box_name == NO_SCOPE_BOX_LABEL:
            param.Set(ElementId.InvalidElementId)
        elif scope_box_name in scope_box_dict:
            param.Set(scope_box_dict[scope_box_name])
    except Exception as ex:
        return 'Scope Box: {0}'.format(str(ex))


def write_far_clipping(view, yn_str):
    """Sets Far Clipping Active from a 'Yes'/'No' string. Skips if read-only; returns a reason on failure."""
    if not yn_str:
        return
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_BOUND_ACTIVE_FAR)
        if param and not param.IsReadOnly:
            param.Set(1 if yn_str == 'Yes' else 0)
    except Exception as ex:
        return 'Far Clipping: {0}'.format(str(ex))


def apply_row_to_view(view, data_row, template_dict, scope_box_dict, original):
    """
    Write only cells changed from the load snapshot, with the template first.
    Must be called inside an open Transaction.
    Returns warning reasons from the individual writers.
    """
    reasons = []
    if str(data_row['ViewTemplateName']) != original['ViewTemplateName']:
        reasons.append(write_view_template(view, str(data_row['ViewTemplateName']), template_dict))
    if str(data_row['DetailLevelStr']) != original['DetailLevelStr']:
        reasons.append(write_detail_level(view, str(data_row['DetailLevelStr'])))
    if str(data_row['DisciplineStr']) != original['DisciplineStr']:
        reasons.append(write_discipline(view, str(data_row['DisciplineStr'])))
    if str(data_row['ScaleStr']) != original['ScaleStr']:
        reasons.append(write_scale(view, str(data_row['ScaleStr'])))
    if str(data_row['VisualStyleStr']) != original['VisualStyleStr']:
        reasons.append(write_visual_style(view, str(data_row['VisualStyleStr'])))
    if str(data_row['TitleOnSheet']) != original['TitleOnSheet']:
        reasons.append(write_title_on_sheet(view, str(data_row['TitleOnSheet'])))
    if str(data_row['AnnotationCrop']) != original['AnnotationCrop']:
        reasons.append(write_annotation_crop(view, str(data_row['AnnotationCrop'])))
    if str(data_row['CropView']) != original['CropView']:
        reasons.append(write_crop_view(view, str(data_row['CropView'])))
    if str(data_row['CropVisible']) != original['CropVisible']:
        reasons.append(write_crop_visible(view, str(data_row['CropVisible'])))
    if str(data_row['SectionBox']) != original['SectionBox']:
        reasons.append(write_section_box(view, str(data_row['SectionBox'])))
    if str(data_row['ScopeBoxName']) != original['ScopeBoxName']:
        reasons.append(write_scope_box(view, str(data_row['ScopeBoxName']), scope_box_dict))
    if str(data_row['FarClipping']) != original['FarClipping']:
        reasons.append(write_far_clipping(view, str(data_row['FarClipping'])))
    return [reason for reason in reasons if reason]
